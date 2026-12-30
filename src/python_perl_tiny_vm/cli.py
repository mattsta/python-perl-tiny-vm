"""Command-line interface: ``perl-tiny-vm eval|check|disasm|verify``.

Exit codes are part of the interface:

==  ==========================================================
0   success
1   ``check`` found unsupported expressions, or ``verify`` found mismatches
2   bad usage or unreadable input
3   the expression did not compile
4   the expression failed while running
==  ==========================================================
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from python_perl_tiny_vm import __version__
from python_perl_tiny_vm.disassembler import disassemble
from python_perl_tiny_vm.engine import ExpressionEngine
from python_perl_tiny_vm.errors import (
    SafeExpressionCompileError,
    SafeExpressionVmError,
)
from python_perl_tiny_vm.policy import DEFAULT_POLICY, ExecutionPolicy
from python_perl_tiny_vm.safe_expression.bytecode import (
    ArrayReferenceValue,
    HashReferenceValue,
    SafeExpressionResult,
    ScalarReferenceValue,
    VmValue,
)
from python_perl_tiny_vm.safe_expression_vm import perl_string
from python_perl_tiny_vm.verification import (
    Json,
    PerlUnavailableError,
    VerificationCase,
    VerificationReport,
    parse_corpus,
    verify,
)
from python_perl_tiny_vm.vm.convert import EvaluateInputValue

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2
EXIT_COMPILE = 3
EXIT_RUNTIME = 4


class UsageError(Exception):
    """Bad command-line input; reported without a traceback."""


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line and return an exit code."""
    arguments = _parser().parse_args(argv)
    try:
        handler = {
            "eval": _run_eval,
            "check": _run_check,
            "disasm": _run_disasm,
            "verify": _run_verify,
        }[arguments.command]
        return handler(arguments)
    except SafeExpressionCompileError as error:
        print(f"compile error: {error.describe()}", file=sys.stderr)
        return EXIT_COMPILE
    except SafeExpressionVmError as error:
        print(f"runtime error: {error}", file=sys.stderr)
        return EXIT_RUNTIME
    except (UsageError, PerlUnavailableError) as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_USAGE


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="perl-tiny-vm",
        description="Compile and run a sandboxed subset of Perl expressions.",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    evaluate = commands.add_parser(
        "eval",
        help="run one expression",
        description="Run one expression. Values that look like numbers are passed as "
        "numbers; use --inputs for exact types.",
    )
    evaluate.add_argument("expression")
    evaluate.add_argument(
        "--val",
        action="append",
        metavar="VALUE",
        help="value for $val; repeat it to pass a list ($val[0], $val[1], ...)",
    )
    evaluate.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="set another input, for example --set '$$self{Make}=Canon' or --set width=3",
    )
    evaluate.add_argument(
        "--inputs", metavar="FILE", help="JSON object of inputs; - reads stdin"
    )
    evaluate.add_argument(
        "--json",
        action="store_true",
        help="print a JSON object with the value and side effects",
    )
    evaluate.add_argument(
        "--max-steps",
        type=int,
        default=DEFAULT_POLICY.max_steps,
        help="instruction budget (default: %(default)s)",
    )

    check = commands.add_parser(
        "check",
        help="report which expressions in a corpus are supported",
        description="Compile every expression in a corpus and explain each refusal.",
    )
    _add_corpus_arguments(check)

    disasm = commands.add_parser("disasm", help="show the bytecode for an expression")
    disasm.add_argument("expression")

    verification = commands.add_parser(
        "verify",
        help="compare results with a real Perl interpreter",
        description="Run a corpus through both Perl and the VM and report differences. "
        "WARNING: this executes the expressions in a real, unsandboxed Perl. Only use "
        "it on expressions you trust.",
    )
    _add_corpus_arguments(verification)
    verification.add_argument(
        "--perl", default="perl", help="Perl executable (default: %(default)s)"
    )
    verification.add_argument(
        "--timeout", type=float, default=60.0, help="seconds to allow Perl"
    )
    return parser


def _add_corpus_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "corpus",
        help="file with one expression per line, or JSON Lines of "
        '{"expression": ..., "inputs": {...}}; - reads stdin',
    )
    parser.add_argument("--json", action="store_true", help="print a JSON report")


# --- commands ----------------------------------------------------------------


def _run_eval(arguments: argparse.Namespace) -> int:
    inputs, variables = _collect_inputs(arguments)
    try:
        policy = ExecutionPolicy(max_steps=arguments.max_steps)
    except ValueError as error:
        raise UsageError(str(error)) from error
    engine = ExpressionEngine(policy=policy, variables=variables)
    result = engine.run(arguments.expression, inputs)
    if arguments.json:
        print(json.dumps(_result_record(result), ensure_ascii=False, indent=2))
        return EXIT_OK
    value = result.value
    for item in value if isinstance(value, list) else [value]:
        print(_show(item))
    for update in result.context_updates:
        path = "".join(f"{{{key}}}" for key in update.path)
        print(f"{update.namespace}{path} = {_show(update.value)}", file=sys.stderr)
    return EXIT_OK


def _run_check(arguments: argparse.Namespace) -> int:
    engine = ExpressionEngine()
    sources = list(
        dict.fromkeys(case.source for case in _read_corpus(arguments.corpus))
    )
    refusals: list[tuple[str, SafeExpressionCompileError]] = []
    for source in sources:
        try:
            engine.compile(source)
        except SafeExpressionCompileError as error:
            refusals.append((source, error))
    supported = len(sources) - len(refusals)
    if arguments.json:
        report = {
            "total": len(sources),
            "supported": supported,
            "unsupported": [
                {
                    "expression": source,
                    "reason": refusal.message,
                    "line": refusal.line,
                    "column": refusal.column,
                }
                for source, refusal in refusals
            ],
        }
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for source, refusal in refusals:
            print(f"{source}\n    {refusal.message}")
        print(f"{supported} of {len(sources)} expressions supported")
    return EXIT_FINDINGS if refusals else EXIT_OK


def _run_disasm(arguments: argparse.Namespace) -> int:
    print(disassemble(ExpressionEngine().compile(arguments.expression)))
    return EXIT_OK


def _run_verify(arguments: argparse.Namespace) -> int:
    report = verify(
        _read_corpus(arguments.corpus),
        executable=arguments.perl,
        timeout=arguments.timeout,
    )
    if arguments.json:
        print(json.dumps(_verification_record(report), ensure_ascii=False, indent=2))
    else:
        _print_verification(report)
    return EXIT_OK if report.passed else EXIT_FINDINGS


# --- input -------------------------------------------------------------------


def _collect_inputs(
    arguments: argparse.Namespace,
) -> tuple[dict[str, EvaluateInputValue], list[str]]:
    inputs: dict[str, EvaluateInputValue] = {}
    variables: list[str] = []
    if arguments.inputs is not None:
        try:
            loaded = json.loads(_read_text(arguments.inputs))
        except json.JSONDecodeError as error:
            raise UsageError(f"{arguments.inputs}: invalid JSON: {error}") from error
        if not isinstance(loaded, dict):
            raise UsageError(f"{arguments.inputs}: expected a JSON object")
        inputs.update(loaded)
    for assignment in arguments.set:
        name, separator, text = assignment.partition("=")
        if not separator or not name:
            raise UsageError(f"--set needs NAME=VALUE, got {assignment!r}")
        inputs[name if name[0] in "$@" else f"${name}"] = _parse_value(text)
    if arguments.val:
        values = [_parse_value(text) for text in arguments.val]
        inputs["$val"] = values if len(values) > 1 else values[0]
    for name in inputs:
        if name[0] == "$" and name[1:].isidentifier():
            variables.append(name[1:])
    return inputs, variables


def _parse_value(text: str) -> str | int | float:
    """Read a value as a number only if converting it back gives the same text."""
    for convert in (int, float):
        try:
            number = convert(text)
        except ValueError:
            continue
        if str(number) == text and math.isfinite(number):
            return number
    return text


def _read_text(name: str) -> str:
    try:
        return sys.stdin.read() if name == "-" else Path(name).read_text("utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise UsageError(f"cannot read {name}: {error}") from error


def _read_corpus(name: str) -> list[VerificationCase]:
    try:
        cases = parse_corpus(_read_text(name))
    except ValueError as error:
        raise UsageError(f"{name}: {error}") from error
    if not cases:
        raise UsageError(f"{name}: no expressions found")
    return cases


# --- output ------------------------------------------------------------------


def _show(value: VmValue) -> str:
    if value is None:
        return "undef"
    if isinstance(
        value, (list, ScalarReferenceValue, ArrayReferenceValue, HashReferenceValue)
    ):
        return json.dumps(_jsonable(value), ensure_ascii=False)
    return perl_string(value)


def _jsonable(value: VmValue) -> Json:
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, ScalarReferenceValue):
        return {"scalar_ref": _jsonable(value.value)}
    if isinstance(value, ArrayReferenceValue):
        return {"array_ref": [_jsonable(item) for item in value.values]}
    if isinstance(value, HashReferenceValue):
        return {"hash_ref": {e.key: _jsonable(e.value) for e in value.entries}}
    if isinstance(value, float) and not math.isfinite(value):
        return perl_string(value)
    return value


def _result_record(result: SafeExpressionResult) -> Json:
    return {
        "value": _jsonable(result.value),
        "context_updates": [
            {
                "namespace": update.namespace,
                "path": update.path,
                "value": _jsonable(update.value),
            }
            for update in result.context_updates
        ],
        "found_tags": [
            {"name": tag.name, "value": _jsonable(tag.value)}
            for tag in result.found_tags
        ],
    }


def _verification_record(report: VerificationReport) -> Json:
    return {
        "counts": {str(status): count for status, count in report.counts.items()},
        "passed": report.passed,
        "mismatches": [
            {
                "expression": result.case.source,
                "inputs": dict(result.case.inputs),
                "perl": result.perl,
                "vm": result.vm,
            }
            for result in report.mismatches
        ],
        "unsupported": sorted(
            {r.case.source for r in report.results if r.status == "unsupported"}
        ),
    }


def _print_verification(report: VerificationReport) -> None:
    repeats = Counter(result.case.source for result in report.mismatches)
    shown: set[str] = set()
    for result in report.mismatches:
        source = result.case.source
        if source in shown:
            continue
        shown.add(source)
        print(f"MISMATCH {source}")
        print(f"    inputs: {dict(result.case.inputs)!r}")
        print(f"    perl:   {result.perl}")
        print(f"    vm:     {result.vm}")
        if repeats[source] > 1:
            print(f"    ({repeats[source] - 1} more inputs also differ)")
    counts = report.counts
    print(
        f"{counts['match']} matched, {counts['mismatch']} mismatched, "
        f"{counts['unsupported']} unsupported, {counts['skipped']} skipped"
    )


if __name__ == "__main__":
    sys.exit(main())
