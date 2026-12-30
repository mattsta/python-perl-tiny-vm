"""05 — running a corpus of expressions with caching and graceful fallback.

The original motivating use case for this VM was bulk evaluation: thousands of one-line
Perl expressions imported from a tag table, each compiled once and run many times. This
example shows the practical pattern:

* Compile every expression once, up front.
* Cache the compiled :class:`SafeExpressionProgram` (it's a frozen dataclass — pickle it,
  ship it across processes, etc).
* When ``compile_safe_expression`` returns ``None``, fall back to a Python implementation
  you provide. That's the contract for "the VM doesn't yet handle this expression".

Run with::

    uv run examples/05_corpus.py
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from python_perl_tiny_vm import (
    ExternalScalar,
    FunctionRegistry,
    SafeExpressionProgram,
    SafeExpressionVmError,
    VmInputs,
    VmValue,
    compile_safe_expression,
    evaluate_program,
)

type Fallback = Callable[[VmInputs], VmValue]


@dataclass(frozen=True)
class CompiledEntry:
    """One entry of the compiled expression cache."""

    source: str
    program: SafeExpressionProgram | None
    fallback: Fallback | None


def build_cache(
    expressions: list[str],
    registry: FunctionRegistry,
    fallbacks: Mapping[str, Fallback],
) -> list[CompiledEntry]:
    cache: list[CompiledEntry] = []
    for source in expressions:
        program = compile_safe_expression(source, registry=registry)
        cache.append(
            CompiledEntry(
                source=source,
                program=program,
                fallback=fallbacks.get(source),
            )
        )
    return cache


def evaluate_entry(
    entry: CompiledEntry,
    inputs: VmInputs,
    registry: FunctionRegistry,
) -> VmValue:
    if entry.program is not None:
        return evaluate_program(entry.program, inputs, registry=registry)
    if entry.fallback is not None:
        return entry.fallback(inputs)
    raise RuntimeError(
        f"no fallback registered for unsupported expression: {entry.source!r}"
    )


def main() -> None:
    def hex_nibble(value: ExternalScalar) -> ExternalScalar:
        return f"{int(value or 0):x}"

    registry = FunctionRegistry()
    registry.register_scalar("Acme::Convert::HexNibble", hex_nibble)

    # A corpus of expressions. Most compile cleanly; one needs a fallback because it
    # calls a function that is neither built in nor registered.
    corpus = [
        'sprintf("%.2f s", $val)',
        "$val =~ /^\\d+$/ ? $val + 0 : 0",
        'Acme::Convert::HexNibble($val) . "h"',
        "complicated_perl($val)",  # not supported -> fallback
    ]
    fallbacks = {
        "complicated_perl($val)": lambda inputs: f"FALLBACK({inputs.get('$val')!r})",
    }

    cache = build_cache(corpus, registry, fallbacks)

    print("--- compile pass ---")
    for entry in cache:
        kind = "compiled" if entry.program is not None else "fallback"
        print(f"[{kind:8}]  {entry.source}")

    # Run each cached entry against a few inputs.
    print()
    print("--- evaluation pass ---")
    inputs_list: list[VmInputs] = [
        {"$val": 0.5},
        {"$val": 3},
        {"$val": "42"},
    ]
    for entry in cache:
        print(f"  {entry.source}")
        for inputs in inputs_list:
            try:
                value = evaluate_entry(entry, inputs, registry)
            except SafeExpressionVmError as error:
                print(f"    {inputs!r:>20}  ->  <vm error: {error}>")
                continue
            print(f"    {inputs!r:>20}  ->  {value!r}")

    # Programs are frozen dataclasses, so the cache is happy to live across processes.
    # In real use you'd persist `entry.program` (e.g., pickle to disk) and reload on
    # startup, skipping the parse/compile cost for already-known expressions.


if __name__ == "__main__":
    main()
