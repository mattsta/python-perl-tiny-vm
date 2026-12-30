from __future__ import annotations

import io
import json
import shutil
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

import pytest

from python_perl_tiny_vm import __version__
from python_perl_tiny_vm.cli import (
    EXIT_COMPILE,
    EXIT_FINDINGS,
    EXIT_OK,
    EXIT_RUNTIME,
    EXIT_USAGE,
    main,
)

type Capture = pytest.CaptureFixture[str]


def run(capsys: Capture, *arguments: str) -> tuple[int, str, str]:
    code = main(arguments)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_eval_prints_the_value(capsys: Capture) -> None:
    assert run(capsys, "eval", "$val + 1", "--val", "41") == (EXIT_OK, "42\n", "")
    assert run(capsys, "eval", "undef")[1] == "undef\n"
    assert run(capsys, "eval", "split /,/, $val", "--val", "a,b")[1] == "a\nb\n"


def test_eval_keeps_text_that_is_not_a_canonical_number(capsys: Capture) -> None:
    for text in ("007", "1e3", "1.50", " 5", "nan", "inf"):
        assert run(capsys, "eval", "$val", f"--val={text}")[1] == f"{text}\n"


def test_eval_accepts_lists_named_inputs_and_json(
    capsys: Capture, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, out, _ = run(
        capsys,
        "eval",
        "$val[0] . $val[1] . $w",
        "--val",
        "a",
        "--val",
        "b",
        "--set",
        "w=3",
    )
    assert (code, out) == (EXIT_OK, "ab3\n")
    context = run(capsys, "eval", "$$self{Make}", "--set", "$$self{Make}=Canon")
    assert context[1] == "Canon\n"

    path = tmp_path / "inputs.json"
    path.write_text('{"$val": {"a": [1, 2]}}')
    assert run(capsys, "eval", "$val->{a}[1]", "--inputs", str(path))[1] == "2\n"
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"$val": 5}'))
    assert run(capsys, "eval", "$val", "--inputs", "-")[1] == "5\n"


def test_eval_json_includes_side_effects(capsys: Capture) -> None:
    code, out, _ = run(
        capsys, "eval", r"$$self{A}{B} = 1; \$val", "--val", "x", "--json"
    )
    assert code == EXIT_OK
    assert json.loads(out) == {
        "value": {"scalar_ref": "x"},
        "context_updates": [{"namespace": "$$self", "path": ["A", "B"], "value": 1}],
        "found_tags": [],
    }
    assert "$$self{X} = 2" in run(capsys, "eval", "$$self{X} = 2; 1")[2]


@pytest.mark.parametrize(
    ("arguments", "code", "message"),
    [
        (["eval", "1 +"], EXIT_COMPILE, "compile error: Syntax error"),
        (["eval", "1 / 0"], EXIT_RUNTIME, "runtime error: Illegal division"),
        (["eval", "1 while 1", "--max-steps", "9"], EXIT_RUNTIME, "exceeded 9 steps"),
        (["eval", "1", "--max-steps", "0"], EXIT_USAGE, "max_steps must be"),
        (["eval", "1", "--set", "oops"], EXIT_USAGE, "--set needs NAME=VALUE"),
        (["eval", "1", "--inputs", "/no/such/file"], EXIT_USAGE, "cannot read"),
        (["check", "/no/such/file"], EXIT_USAGE, "cannot read"),
        (["disasm", "nope()"], EXIT_COMPILE, "Unsupported function: nope"),
    ],
)
def test_failures_have_distinct_exit_codes(
    capsys: Capture, arguments: list[str], code: int, message: str
) -> None:
    actual, out, err = run(capsys, *arguments)
    assert (actual, out) == (code, "")
    assert message in err


def test_check_reports_each_refusal(capsys: Capture, tmp_path: Path) -> None:
    corpus = tmp_path / "corpus.txt"
    corpus.write_text("# comment\n$val + 1\n\nnope($val)\n")
    code, out, _ = run(capsys, "check", str(corpus))
    assert code == EXIT_FINDINGS
    assert out.splitlines() == [
        "nope($val)",
        "    Unsupported function: nope (not built in, not registered)",
        "1 of 2 expressions supported",
    ]
    report = json.loads(run(capsys, "check", str(corpus), "--json")[1])
    assert (report["total"], report["supported"]) == (2, 1)
    assert report["unsupported"][0]["expression"] == "nope($val)"


def test_corpus_errors_are_usage_errors(capsys: Capture, tmp_path: Path) -> None:
    corpus = tmp_path / "corpus.txt"
    corpus.write_text('{"inputs": {}}\n')
    assert run(capsys, "check", str(corpus))[0] == EXIT_USAGE
    corpus.write_text("# nothing\n")
    assert "no expressions found" in run(capsys, "check", str(corpus))[2]


def test_disasm_shows_nested_blocks(capsys: Capture) -> None:
    out = run(capsys, "disasm", "$val ? 1 : 2")[1]
    assert "LazyTernary" in out
    assert "  true:\n" in out
    assert out.splitlines()[-1].startswith("=> r")


@pytest.mark.skipif(shutil.which("perl") is None, reason="perl is not installed")
def test_verify_compares_with_perl(capsys: Capture, tmp_path: Path) -> None:
    corpus = tmp_path / "corpus.txt"
    corpus.write_text('$val . "x"\nIsInt($val)\nnope()\n{"expression": "1 / 0"}\n')
    code, out, _ = run(capsys, "verify", str(corpus))
    assert code == EXIT_OK
    assert out == "44 matched, 0 mismatched, 22 unsupported, 22 skipped\n"

    corpus.write_text('{"expression": "$val mm", "inputs": {"$val": 1}}\n')
    code, out, _ = run(capsys, "verify", str(corpus))
    assert code == EXIT_FINDINGS
    assert "MISMATCH $val mm" in out
    report = json.loads(run(capsys, "verify", str(corpus), "--json")[1])
    assert report["passed"] is False
    assert report["mismatches"][0]["vm"] == "'1 mm'"


def test_verify_without_perl_is_a_usage_error(capsys: Capture, tmp_path: Path) -> None:
    corpus = tmp_path / "corpus.txt"
    corpus.write_text("$val\n")
    code, _, err = run(capsys, "verify", str(corpus), "--perl", "no-such-perl")
    assert code == EXIT_USAGE
    assert "Perl interpreter not found" in err


def test_version_matches_the_package_metadata() -> None:
    assert __version__ == version("python-perl-tiny-vm")


def test_installed_command() -> None:
    completed = subprocess.run(
        [str(Path(sys.executable).with_name("perl-tiny-vm")), "--version"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert completed.stdout == f"perl-tiny-vm {__version__}\n"
