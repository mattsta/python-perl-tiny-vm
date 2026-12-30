"""Measure how long a corpus takes to compile and to run, to compare two versions of the VM.

The best round counts, because all else that the computer does can only make a round slower.
Perl does not run. Compare versions with the same corpus file, one after the other.
"""

from __future__ import annotations

import argparse
import contextlib
import cProfile
import pstats
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from python_perl_tiny_vm import (
    SafeExpressionVmError,
    compile_safe_expression,
    evaluate_program,
)
from python_perl_tiny_vm.verification import parse_corpus

CORPUS = Path(__file__).parent.parent / "tests" / "data" / "perl_corpus.txt"


def best_time(work: Callable[[], None], rounds: int) -> float:
    """Return the milliseconds of the fastest round."""
    times = []
    for _ in range(rounds):
        started = time.perf_counter()
        work()
        times.append(time.perf_counter() - started)
    return min(times) * 1000


def show_profile(work: Callable[[], None], count: int) -> None:
    profile = cProfile.Profile()
    profile.runcall(work)
    pstats.Stats(profile).strip_dirs().sort_stats("tottime").print_stats(count)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "corpus",
        nargs="?",
        type=Path,
        default=CORPUS,
        help="file as for `perl-tiny-vm verify` (default: the corpus of the tests)",
    )
    parser.add_argument(
        "--rounds", type=int, default=15, help="how often to repeat (default: 15)"
    )
    parser.add_argument(
        "--profile",
        type=int,
        metavar="N",
        help="also list the N functions that take the most time",
    )
    arguments = parser.parse_args(argv)
    if arguments.rounds < 1:
        parser.error("--rounds must be at least 1")

    cases = parse_corpus(arguments.corpus.read_text("utf-8"))
    sources = list(dict.fromkeys(case.source for case in cases))
    programs = {source: compile_safe_expression(source) for source in sources}
    runs = [
        (program, case.inputs)
        for case in cases
        if (program := programs[case.source]) is not None
    ]

    def compile_all() -> None:
        for source in sources:
            compile_safe_expression(source)

    def run_all() -> None:
        for program, inputs in runs:
            with contextlib.suppress(SafeExpressionVmError):
                evaluate_program(program, inputs)

    compiling = best_time(compile_all, arguments.rounds)
    running = best_time(run_all, arguments.rounds)
    print(f"compile: {compiling:7.1f} ms for {len(sources)} expressions")
    print(f"run:     {running:7.1f} ms for {len(runs)} runs")
    if arguments.profile:
        for work in (compile_all, run_all):
            show_profile(work, arguments.profile)


if __name__ == "__main__":
    main()
