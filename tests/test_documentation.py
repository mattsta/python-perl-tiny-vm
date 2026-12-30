"""Run the documentation: examples, Python code blocks, and console transcripts.

In Markdown, a ``python`` block is executed; blocks in one file share a namespace. A line
ending in ``# => value`` must evaluate to something whose ``repr`` is ``value``. In a
``console`` block, ``$ perl-tiny-vm …`` lines run and must print the lines that follow.
"""

from __future__ import annotations

import re
import runpy
import shlex
from pathlib import Path

import pytest

from python_perl_tiny_vm.cli import main

ROOT = Path(__file__).parent.parent
EXAMPLES = sorted((ROOT / "examples").glob("*.py"))
PAGES = [
    ROOT / "README.md",
    ROOT / "SECURITY.md",
    *sorted((ROOT / "docs").glob("*.md")),
]
_BLOCK_RE = re.compile(r"^```(\w+)\n(.*?)^```$", re.MULTILINE | re.DOTALL)
_FENCE_RE = re.compile(r"^```.*?^```$", re.MULTILINE | re.DOTALL)
_CHECK_RE = re.compile(r"^(?P<code>\S.*?)\s+# => (?P<expected>.+)$")


def blocks(page: Path, language: str) -> list[str]:
    return [
        body
        for kind, body in _BLOCK_RE.findall(page.read_text("utf-8"))
        if kind == language
    ]


def is_expression(code: str) -> bool:
    try:
        compile(code.strip(), "example", "eval")
    except SyntaxError:
        return False
    return True


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda path: path.stem)
def test_example_runs(example: Path, capsys: pytest.CaptureFixture[str]) -> None:
    exit_code: object = None
    try:
        runpy.run_path(str(example), run_name="__main__")
    except SystemExit as error:
        exit_code = error.code
    assert not exit_code, exit_code
    assert "FAIL" not in capsys.readouterr().out


@pytest.mark.parametrize("page", PAGES, ids=lambda path: path.stem)
def test_python_blocks_run(
    page: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    namespace: dict[str, object] = {"__name__": "documentation"}
    for body in blocks(page, "python"):
        pending: list[str] = []
        for line in body.splitlines():
            check = _CHECK_RE.match(line)
            if check is None:
                pending.append(line)
                continue
            code = check["code"]
            while not is_expression(code):
                # the call began on an earlier line
                code = f"{pending.pop()}\n{code}"
            exec("\n".join(pending), namespace)
            pending.clear()
            assert repr(eval(code, namespace)) == check["expected"], line
        exec("\n".join(pending), namespace)


@pytest.mark.parametrize("page", PAGES, ids=lambda path: path.stem)
def test_console_blocks_match(page: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for body in blocks(page, "console"):
        for transcript in re.split(r"^\$ ", body, flags=re.MULTILINE)[1:]:
            command, _, expected = transcript.partition("\n")
            program, *arguments = shlex.split(command)
            assert program == "perl-tiny-vm", command
            main(arguments)
            captured = capsys.readouterr()
            assert (captured.out + captured.err).rstrip() == expected.rstrip(), command


def anchors(page: Path) -> set[str]:
    """GitHub's anchors for the headings of a page."""
    prose = _FENCE_RE.sub("", page.read_text("utf-8"))
    headings = re.findall(r"^#+ (.+)$", prose, re.MULTILINE)
    return {
        re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")
        for heading in headings
    }


def test_relative_links_resolve() -> None:
    for page in {*PAGES, *ROOT.glob("*.md")}:
        prose = _FENCE_RE.sub("", page.read_text("utf-8"))
        for target, anchor in re.findall(r"\]\(([^)#:]*)(?:#([^)]*))?\)", prose):
            linked = page.parent / target if target else page
            assert linked.exists(), f"{page.name}: {target}"
            if anchor:
                assert anchor in anchors(linked), f"{page.name}: {target}#{anchor}"
