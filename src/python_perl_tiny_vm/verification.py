"""Check the VM against a real Perl interpreter.

The VM's contract is "the answer Perl gives, or a refusal". This module tests that
directly: it runs the same expressions and inputs through ``perl`` and the VM and compares
results. The test suite uses it, and so does ``perl-tiny-vm verify``.

.. warning::
   Verification **executes the expressions in a real Perl interpreter**, with all the
   access that implies. Only verify expressions you trust.
"""

from __future__ import annotations

import json
import re
import shutil
import struct
import subprocess
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import field
from importlib import resources
from typing import Literal

from python_perl_tiny_vm.engine import ExpressionEngine
from python_perl_tiny_vm.errors import (
    SafeExpressionCompileError,
    SafeExpressionLimitError,
    SafeExpressionUnsupportedError,
    SafeExpressionVmError,
)
from python_perl_tiny_vm.safe_expression.ast import FunctionCall, walk
from python_perl_tiny_vm.safe_expression.builtins import EXTENSION_BUILTINS
from python_perl_tiny_vm.safe_expression.bytecode import (
    ArrayReferenceValue,
    HashReferenceValue,
    ScalarReferenceValue,
    VmScalar,
    VmValue,
)
from python_perl_tiny_vm.safe_expression.facade import parse_safe_expression
from python_perl_tiny_vm.safe_expression.records import dataclass
from python_perl_tiny_vm.vm.coerce import to_string

type CaseScalar = str | int | float | bool | None
type CaseValue = CaseScalar | Sequence[CaseValue] | Mapping[str, CaseValue]
type Json = str | int | float | bool | None | Sequence[Json] | Mapping[str, Json]
type Rendered = str | None | tuple[Rendered, ...]
type Status = Literal["match", "mismatch", "unsupported", "skipped"]

DEFAULT_PROBE_VALUES: tuple[CaseScalar, ...] = (
    0,
    1,
    -1,
    7,
    255,
    65535,
    0.125,
    -2.5,
    1e15,
    "",
    "0",
    "0.0",
    "abc",
    "12abc",
    " 42 ",
    "1.50",
    "1 2 3",
    "10:20:30",
    "a,,b,,",
    "0x1F",
    "Line\n",
    None,
)
"""Values tried for ``$val`` when a corpus supplies expressions without inputs."""


class PerlUnavailableError(RuntimeError):
    """No usable Perl interpreter was found, or it failed to run the harness."""


@dataclass(frozen=True, slots=True)
class VerificationCase:
    source: str
    inputs: Mapping[str, CaseValue] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class PerlOutcome:
    """What Perl produced in scalar and list context."""

    scalar: Rendered
    values: tuple[Rendered, ...]
    error: str | None


@dataclass(frozen=True, slots=True)
class VerificationResult:
    case: VerificationCase
    status: Status
    perl: str
    vm: str


@dataclass(frozen=True, slots=True)
class VerificationReport:
    results: tuple[VerificationResult, ...]

    @property
    def counts(self) -> Counter[Status]:
        return Counter(result.status for result in self.results)

    @property
    def mismatches(self) -> tuple[VerificationResult, ...]:
        return tuple(r for r in self.results if r.status == "mismatch")

    @property
    def passed(self) -> bool:
        return not self.mismatches


def run_perl(
    cases: Sequence[VerificationCase],
    *,
    executable: str = "perl",
    timeout: float = 60.0,
) -> list[PerlOutcome]:
    """Evaluate ``cases`` in one Perl process."""
    path = shutil.which(executable)
    if path is None:
        raise PerlUnavailableError(f"Perl interpreter not found: {executable}")
    harness = (
        resources.files(__package__).joinpath("perl_harness.pl").read_text("utf-8")
    )
    payload = json.dumps(
        [
            {
                "source": case.source,
                "inputs": {name: _encode(v) for name, v in case.inputs.items()},
            }
            for case in cases
        ]
    )
    try:
        completed = subprocess.run(
            [path, "-e", harness],
            input=payload,
            capture_output=True,
            text=True,
            encoding="ascii",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise PerlUnavailableError(f"Perl did not finish in {timeout:g}s.") from error
    if completed.returncode != 0:
        raise PerlUnavailableError(f"The Perl harness failed: {completed.stderr[:500]}")
    try:
        outcomes = json.loads(completed.stdout)
    except json.JSONDecodeError as error:
        raise PerlUnavailableError(
            "The Perl harness produced no result; an expression may have crashed Perl."
        ) from error
    return [
        PerlOutcome(
            scalar=_decode(item["scalar"]),
            values=tuple(_decode(value) for value in item["list"]),
            error=item["error"],
        )
        for item in outcomes
    ]


def verify(
    cases: Iterable[VerificationCase],
    engine: ExpressionEngine | None = None,
    *,
    executable: str = "perl",
    timeout: float = 60.0,
) -> VerificationReport:
    """Run ``cases`` through Perl and the VM and compare the outcomes.

    Expressions the VM refuses to compile are ``unsupported``, not failures. Expressions
    that call functions Perl does not have (registered handlers or the VM's metadata
    helpers) are ``skipped``. A runtime error matches a Perl ``die``.
    """
    active_engine = engine if engine is not None else ExpressionEngine()
    results: list[VerificationResult] = []
    runnable: list[VerificationCase] = []
    exclusions: dict[str, tuple[Status, str] | None] = {}
    for case in cases:
        if case.source not in exclusions:
            exclusions[case.source] = _exclusion(case.source, active_engine)
        reason = exclusions[case.source]
        if reason is None:
            runnable.append(case)
        else:
            results.append(VerificationResult(case, reason[0], "", reason[1]))
    outcomes = run_perl(runnable, executable=executable, timeout=timeout)
    for case, outcome in zip(runnable, outcomes, strict=True):
        results.append(_compare(case, outcome, active_engine))
    return VerificationReport(tuple(results))


def _exclusion(source: str, engine: ExpressionEngine) -> tuple[Status, str] | None:
    try:
        engine.compile(source)
    except SafeExpressionCompileError as error:
        return "unsupported", error.message
    called = {
        node.name
        for node in walk(parse_safe_expression(source))
        if isinstance(node, FunctionCall)
    }
    foreign = sorted(
        name for name in called if name in EXTENSION_BUILTINS or name in engine.registry
    )
    if foreign:
        return "skipped", f"calls {', '.join(foreign)}, which Perl does not provide"
    return None


def _compare(
    case: VerificationCase, outcome: PerlOutcome, engine: ExpressionEngine
) -> VerificationResult:
    perl_failed = outcome.error is not None
    try:
        value = engine.evaluate(case.source, case.inputs)
    except SafeExpressionLimitError as error:
        return VerificationResult(case, "skipped", "", f"limit: {error}")
    except SafeExpressionUnsupportedError as error:
        return VerificationResult(case, "unsupported", "", str(error))
    except SafeExpressionVmError as error:
        status: Status = "match" if perl_failed else "mismatch"
        return VerificationResult(
            case, status, _show_outcome(outcome), f"error: {error}"
        )
    rendered = _render(value)
    if perl_failed:
        matches = False
    elif isinstance(value, list):
        matches = rendered == outcome.values
    else:
        matches = rendered == outcome.scalar
    return VerificationResult(
        case,
        "match" if matches else "mismatch",
        _show_outcome(outcome),
        repr(rendered),
    )


def _show_outcome(outcome: PerlOutcome) -> str:
    if outcome.error is not None:
        return f"error: {outcome.error}"
    if outcome.values == (outcome.scalar,):
        return repr(outcome.scalar)
    return f"scalar {outcome.scalar!r}, list {outcome.values!r}"


def _render(value: VmValue) -> Rendered:
    if isinstance(value, list):
        return tuple(_render_scalar(item) for item in value)
    return _render_scalar(value)


def _render_scalar(value: VmScalar) -> Rendered:
    if value is None:
        return None
    if isinstance(value, ScalarReferenceValue):
        return ("SCALAR", _render_scalar(value.value))
    if isinstance(value, ArrayReferenceValue):
        return ("ARRAY", *map(_render_scalar, value.values))
    if isinstance(value, HashReferenceValue):
        entries = sorted(value.entries, key=lambda entry: entry.key)
        pairs = ((entry.key, _render_scalar(entry.value)) for entry in entries)
        return ("HASH", *(part for pair in pairs for part in pair))
    return to_string(value)


def _encode(value: CaseValue) -> Json:
    if isinstance(value, bool):
        return {"boolean": int(value)}
    if isinstance(value, float):
        # Send the exact bits: JSON::PP turns large integral doubles into integers.
        return {"double": struct.pack(">d", value).hex()}
    if isinstance(value, Mapping):
        return {"hash": {key: _encode(item) for key, item in value.items()}}
    if isinstance(value, Sequence) and not isinstance(value, str):
        return [_encode(item) for item in value]
    return value


def _decode(value: Json) -> Rendered:
    """Read what the harness made of a value: text, nothing, or a list with a type."""
    if isinstance(value, list):
        return tuple(map(_decode, value))
    return None if value is None else str(value)


def parse_corpus(text: str) -> list[VerificationCase]:
    """Read a corpus: one expression per line, or JSON Lines with inputs.

    A JSON line looks like ``{"expression": "$val + 1", "inputs": {"$val": 41}}``. Plain
    lines, and JSON lines without inputs, are tried with :data:`DEFAULT_PROBE_VALUES`.
    Blank lines and lines starting with ``#`` are ignored.
    """
    cases: list[VerificationCase] = []
    for number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        source, inputs = stripped, None
        if re.match(r'\{\s*"', stripped):
            try:
                record = json.loads(stripped)
                source, inputs = record["expression"], record.get("inputs")
            except (json.JSONDecodeError, KeyError) as error:
                raise ValueError(
                    f"Line {number}: invalid corpus record: {error}"
                ) from (error)
        if inputs is not None:
            cases.append(VerificationCase(source, inputs))
        else:
            cases.extend(probe_cases(source))
    return cases


def probe_cases(source: str) -> list[VerificationCase]:
    """Pair an expression with every default probe value."""
    if re.search(r"[$@]val\[|@val\b", source):
        rows: list[CaseValue] = [
            [first, second, 3]
            for first, second in zip(
                DEFAULT_PROBE_VALUES, reversed(DEFAULT_PROBE_VALUES), strict=True
            )
        ]
        return [VerificationCase(source, {"$val": row}) for row in rows]
    return [VerificationCase(source, {"$val": v}) for v in DEFAULT_PROBE_VALUES]
