"""08 — persist compiled programs across processes.

A :class:`SafeExpressionProgram` is a frozen dataclass made of frozen dataclasses. That
means it pickles cleanly, hashes by structural identity, and can be shipped across
processes (or to disk) without losing fidelity.

The flow:

1. Compile every expression once at startup (or in a separate "compile" job).
2. Pickle the programs to disk so reloading is fast.
3. On the hot path, ``pickle.load`` and call :func:`evaluate_program` directly — no
   parser, no Lark, no compiler.

This example demonstrates the full round-trip with a tempfile, and confirms the
reloaded program produces identical output to the freshly-compiled one.

Run with::

    uv run examples/08_persisting.py
"""

from __future__ import annotations

import pickle
import tempfile
from pathlib import Path

from python_perl_tiny_vm import (
    SafeExpressionProgram,
    VmInputs,
    VmValue,
    compile_safe_expression,
    evaluate_program,
)

SOURCES: list[str] = [
    'sprintf("%.2f", $val * 100)',
    "$val[1] ? $val[0] / $val[1] : undef",
    "$val =~ /^\\d+$/ ? $val + 0 : undef",
    'join "-", map sprintf("%.4x",$_), split / /, $val',
]


def compile_corpus(sources: list[str]) -> dict[str, SafeExpressionProgram]:
    cache: dict[str, SafeExpressionProgram] = {}
    for source in sources:
        program = compile_safe_expression(source)
        if program is None:
            raise RuntimeError(f"failed to compile: {source!r}")
        cache[source] = program
    return cache


def save_cache(cache: dict[str, SafeExpressionProgram], path: Path) -> int:
    """Pickle the cache to disk and return the file size in bytes."""
    with path.open("wb") as fh:
        pickle.dump(cache, fh, protocol=pickle.HIGHEST_PROTOCOL)
    return path.stat().st_size


def load_cache(path: Path) -> dict[str, SafeExpressionProgram]:
    with path.open("rb") as fh:
        loaded = pickle.load(fh)
    if not isinstance(loaded, dict):
        raise TypeError(f"unexpected cache shape: {type(loaded).__name__}")
    return loaded


def evaluate_all(
    cache: dict[str, SafeExpressionProgram],
    inputs_per_source: dict[str, VmInputs],
) -> dict[str, VmValue]:
    return {
        source: evaluate_program(program, inputs_per_source[source])
        for source, program in cache.items()
    }


def main() -> None:
    print("--- compile pass ---")
    fresh = compile_corpus(SOURCES)
    for source, program in fresh.items():
        print(f"  {len(program.instructions):3} instructions  {source}")

    inputs_per_source: dict[str, VmInputs] = {
        SOURCES[0]: {"$val": 0.5},
        SOURCES[1]: {"$val": [9, 4]},
        SOURCES[2]: {"$val": "42"},
        SOURCES[3]: {"$val": "10 20 30"},
    }

    print()
    print("--- evaluate fresh ---")
    fresh_results = evaluate_all(fresh, inputs_per_source)
    for source, value in fresh_results.items():
        print(f"  {value!r:>30}  {source}")

    # Round-trip through pickle.
    with tempfile.TemporaryDirectory() as tmp:
        cache_path = Path(tmp) / "programs.pickle"
        size = save_cache(fresh, cache_path)
        print()
        print(
            f"--- pickled {len(fresh)} programs ({size} bytes) to {cache_path.name} ---"
        )

        reloaded = load_cache(cache_path)
        reloaded_results = evaluate_all(reloaded, inputs_per_source)

    print()
    print("--- evaluate reloaded ---")
    for source, value in reloaded_results.items():
        print(f"  {value!r:>30}  {source}")

    # Sanity check: identical output.
    assert fresh_results == reloaded_results
    print()
    print("OK: reloaded programs produced byte-identical output.")


if __name__ == "__main__":
    main()
