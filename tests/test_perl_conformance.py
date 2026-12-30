"""Differential tests: the VM must give the same answers as a real Perl interpreter.

These are the tests that define correctness. They run ``perl``, or the interpreter named
by the ``PERL`` environment variable, and are skipped when it is missing — except in CI,
where ``REQUIRE_PERL=1`` turns the skip into a failure.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from collections.abc import Iterable
from functools import cache
from itertools import product
from pathlib import Path
from random import Random

import pytest

from python_perl_tiny_vm import ExpressionEngine
from python_perl_tiny_vm.verification import (
    CaseScalar,
    VerificationCase,
    VerificationReport,
    VerificationResult,
    parse_corpus,
)
from python_perl_tiny_vm.verification import verify as verify_with

CORPUS = Path(__file__).parent / "data" / "perl_corpus.txt"

PERL = os.environ.get("PERL", "perl")

pytestmark = pytest.mark.skipif(
    shutil.which(PERL) is None and os.environ.get("REQUIRE_PERL") != "1",
    reason="perl is not installed",
)

NUMERIC_EDGES: tuple[CaseScalar, ...] = (
    None,
    True,
    False,
    0,
    1,
    -1,
    2,
    3,
    -7,
    10,
    63,
    64,
    255,
    2**31,
    2**53 - 1,
    2**53,
    2**53 + 1,
    2**63 - 1,
    2**63,
    2**64 - 1,
    -(2**63),
    0.5,
    -0.5,
    1.5,
    -2.5,
    1e-7,
    1e15,
    1e15 + 0.5,
    1e16,
    1e17,
    -1e17,
    1e19,
    1e20,
    1e300,
    "",
    "0",
    "3",
    "-4",
    "2.5",
    "1e3",
    "0x10",
    "abc",
    " 5 ",
    "1e17",
    "9223372036854775808",
    "99999999999999999999",
)
BINARY_OPERATORS = [
    "+",
    "-",
    "*",
    "/",
    "%",
    "**",
    "&",
    "|",
    "^",
    "<<",
    ">>",
    "==",
    "!=",
    "<",
    "<=",
    ">",
    ">=",
    "<=>",
    "eq",
    "lt",
    "cmp",
    ".",
    "&&",
    "||",
    "//",
]
UNARY_EXPRESSIONS = (
    "-$val",
    "~$val",
    "!$val",
    "int($val)",
    "abs($val)",
    "sqrt(abs($val))",
    "$val . ''",
    "$val x 2",
    "$val ? 1 : 0",
    "length($val)",
    "hex($val)",
    "oct($val)",
    "$val++; $val",
    "$val--; $val",
    "my $old = $val++; $old",
    "my @a = (1, 2, 3); $a[$val & 3]",
)
SPRINTF_FORMATS = tuple(
    f"%{flags}{width}{precision}{conversion}"
    for flags, width, precision, conversion in product(
        ("", "-", "0", "+", " ", "#", "+0", "-0#"),
        ("", "8"),
        ("", ".0", ".3"),
        "sdiuoxXbBeEfgG",
    )
)


def verify(
    cases: Iterable[VerificationCase], engine: ExpressionEngine | None = None
) -> VerificationReport:
    return verify_with(cases, engine, executable=PERL)


def is_same_double(result: VerificationResult) -> bool:
    """Whether the results are one double that older Perls print with more digits.

    Before 5.42, Perl kept some differences of doubles beyond 2**53 as integers, so it
    prints ``1e16 - 0`` as ``10000000000000000``. The VM follows current Perl.
    """
    try:
        perl, vm = (float(text.strip("'")) for text in (result.perl, result.vm))
    except ValueError:
        return False
    return perl == vm and abs(vm) >= 1e15 and perl_version() < (5, 42)


@cache
def perl_version() -> tuple[int, int]:
    output = subprocess.run(
        [PERL, "-e", "print $]"], capture_output=True, text=True, check=True
    ).stdout
    major, minor = output.split(".")
    return int(major), int(minor[:3])


def assert_conforms(
    report: VerificationReport, *, allow_refusals: bool = False
) -> None:
    """Require agreement; ``allow_refusals`` accepts explicit run-time refusals."""
    accepted = {"match", "unsupported"} if allow_refusals else {"match"}
    problems = [
        f"{result.case.source}  with {dict(result.case.inputs)!r}\n"
        f"    status: {result.status}\n"
        f"    perl:   {result.perl}\n"
        f"    vm:     {result.vm}"
        for result in report.results
        if result.status not in accepted and not is_same_double(result)
    ]
    if problems:
        shown = "\n".join(problems[:25])
        pytest.fail(f"{len(problems)} of {len(report.results)} differ:\n{shown}")


def is_beyond_iv(value: CaseScalar) -> bool:
    """Integer exponents from 2**63 up overflow a counter inside Perl's own ``**``."""
    return value in {2**63, 2**64 - 1, "9223372036854775808"}


@pytest.mark.parametrize("is_scalar", [False, True], ids=["result", "scalar"])
def test_corpus_matches_perl(is_scalar: bool) -> None:
    engine = ExpressionEngine(is_scalar=is_scalar)
    report = verify(parse_corpus(CORPUS.read_text("utf-8")), engine)
    assert_conforms(report)


@pytest.mark.parametrize("operator", BINARY_OPERATORS)
def test_binary_operator_matches_perl_on_numeric_edges(operator: str) -> None:
    assert_conforms(
        verify(
            VerificationCase(f"$val[0] {operator} $val[1]", {"$val": [left, right]})
            for left, right in product(NUMERIC_EDGES, repeat=2)
            if not (operator == "**" and is_beyond_iv(right))
        )
    )


def test_unary_expressions_match_perl_on_numeric_edges() -> None:
    assert_conforms(
        verify(
            VerificationCase(source, {"$val": value})
            for source, value in product(UNARY_EXPRESSIONS, NUMERIC_EDGES)
        ),
        allow_refusals=True,
    )


def test_sprintf_matches_perl_across_formats() -> None:
    # "inf" and "nan" reach sprintf as strings because JSON cannot carry the numbers.
    values: tuple[CaseScalar, ...] = (
        "inf",
        "-inf",
        "nan",
        0, 5, -42, 3.14159, -0.5, 1e10, 1e19, 1e20, 2**63, 2**64 - 1, "12abc", "", None,
    )  # fmt: skip
    assert_conforms(
        verify(
            VerificationCase(f"sprintf('{template}|', $val)", {"$val": value})
            for template, value in product(SPRINTF_FORMATS, values)
        )
    )


def test_substr_and_index_match_perl_across_offsets() -> None:
    offsets = range(-6, 8)
    cases = [
        VerificationCase("substr('abcde', $val[0], $val[1])", {"$val": [start, length]})
        for start, length in product(offsets, repeat=2)
    ]
    cases += [
        VerificationCase(f"{function}('abcabc', '{needle}', $val)", {"$val": start})
        for function, needle, start in product(
            ("index", "rindex"), ("", "a", "bc", "zz"), offsets
        )
    ]
    assert_conforms(verify(cases))


def test_split_matches_perl_across_patterns_and_limits() -> None:
    patterns = (
        "/,/", "/,+/", "/,*/", "/(,)/", "/(,)|(-)/", "//", "/b/", "/^/", "/$/",
        "/\\s*/", "' '", "/ /", "/(?=b)/", "','", "/a|,/",
    )  # fmt: skip
    texts = ("", ",", "a", "a,b", ",a,,b,,", "a-b,c", " a  b ", "ab", "a\nb\n", ",,,")
    assert_conforms(
        verify(
            VerificationCase(f"split({pattern}, $val, {limit})", {"$val": text})
            for pattern, text, limit in product(patterns, texts, (0, 1, 2, 3, 9, -1))
        )
    )


ARITHMETIC = [
    "+",
    "-",
    "*",
    "/",
    "%",
    "**",
    "&",
    "|",
    "^",
    "<<",
    ">>",
    "==",
    "!=",
    "<",
    ">",
    "<=",
    ">=",
    "<=>",
    "&&",
    "||",
    "//",
    "and",
    "or",
    "xor",
]
TEXTUAL = [".", "x", "eq", "ne", "lt", "gt", "cmp", "+", "&&", "||", "//", "and", "or"]
OPERANDS = ("$val", "2", "3", "0", "1.5", "'7'", "10")
WORDS = ("$val", "'ab'", "''", "'0'", "2", "'3x'", '"<$val>"')
PREFIXES = ("", "", "", "", "-", "!", "+", "int ", "abs ", "length ", "defined ", "- -")


def random_expression(
    random: Random, operators: list[str], operands: tuple[str, ...], depth: int = 0
) -> str:
    """Chain operands with few parentheses, so precedence decides the result."""
    parts: list[str] = []
    for position in range(random.randint(2, 5)):
        if position:
            parts.append(random.choice(operators))
        prefix = random.choice(PREFIXES)
        if depth < 2 and random.random() < 0.15:
            inner = random_expression(random, operators, operands, depth + 1)
            parts.append(f"{prefix}({inner})")
        else:
            parts.append(prefix + random.choice(operands))
    chain = " ".join(parts)
    if random.random() < 0.15:
        other = random.choice(operands)
        return f"{chain} ? {other} : {random.choice(operands)}"
    return f"not {chain}" if random.random() < 0.1 else chain


@pytest.mark.parametrize(
    ("operators", "operands"),
    [(ARITHMETIC, OPERANDS), (TEXTUAL, WORDS)],
    ids=["arithmetic", "textual"],
)
@pytest.mark.parametrize("seed", range(3))
def test_random_operator_chains_match_perl(
    operators: list[str], operands: tuple[str, ...], seed: int
) -> None:
    random = Random(seed)
    report = verify(
        VerificationCase(
            random_expression(random, operators, operands), {"$val": value}
        )
        for _ in range(1_500)
        for value in (5, "4b")
    )
    # Perl chains some comparisons (1 < 2 < 3); the VM refuses those.
    assert report.counts["match"] > len(report.results) / 2
    assert_conforms(report, allow_refusals=True)


# Statements that change data, and what may stand in the places of them that have a name.
CHOICES = {
    "scalar": (
        "$x", "$h{<key>}", "$a[<index>]", "$$r{<key>}", "$$s[<index>]", "$h{<key>}{<key>}",
        "$a[<index>][<index>]", "$$r{<key>}[<index>]", "$s->[<index>]{<key>}", "$$t",
    ),
    "array": ("@a", "@a", "@$s", "@$s", "@{$h{<key>}}", "@{$$r{<key>}}", "@{$a[<index>]}"),
    "hash": ("%h", "%h", "%$r", "%$r", "%{$h{<key>}}", "%{$a[<index>]}"),
    "value": (
        "1", "'v'", "$x", "$h{<key>}", "$a[<index>]", "$$r{<key>}", "[1, $i]",
        "{ <key> => $i }", "{ $k => 1 }", "\\@a", "\\%h", "[@a]", "{ %h }", "undef",
        "scalar(@$s)", "scalar(%$r)", "$i++", "delete $h{<key>}", "shift @a",
        "exists $$r{<key>} ? 1 : 0", "$h{<key>}{<key>}", "$#$s", "[@$s[0, 1]]",
    ),
    "key": ("a", "b", "$k", "$i"),
    "index": ("0", "1", "$i", "-1"),
    "statement": (
        *("<scalar> = <value>",) * 6,
        "<scalar> ||= <value>", "<scalar> //= <value>", "<scalar> = <scalar> = <value>",
        "push <array>, <value>, <value>", "unshift <array>, <value>", "pop <array>",
        "splice(<array>, 0, 1)", "<array> = (<value>, <value>)", "<array> = <array>",
        "<hash> = (<key> => <value>)", "<hash> = (<hash>, <key> => <value>)",
        "(<scalar>, <scalar>) = (<scalar>, <scalar>)",
        "(<scalar>, <array>) = (<value>, <value>, <value>)", "$r = \\<hash>",
        "$s = \\<array>", "@h{'a', $k} = (<value>, <value>)", "@$r{'b', $i} = @h{'a', 'b'}",
        "@$s[<index>, <index>] = (<value>)", "delete $$r{<key>}", "delete @h{'a', $k}",
        "undef <array>", "undef <hash>", "$#$s = <index>", "++$i",
        "foreach my $e (<array>) { $e = <value> }",
        "foreach my $e (<array>) { $a[<index>] = $e }",
        "foreach my $e (<array>) { $$e{<key>} = 1 if ref $e eq 'HASH' }",
        "foreach my $e (@$s[0, 1]) { $e = <value> }",
        "foreach $k (sort keys <hash>) { <scalar> = $k }",
        "foreach my $n (1, 2) { my @l = ($n, <value>); push @a, \\@l; push @l, $n }",
        "foreach my $n (1, 2) { my %l = (n => $n); <scalar> = \\%l; $l{m} = <value> }",
        "my @m = map { <value> } <array>; <scalar> = \\@m",
        "my @m = map { $_ = <value>; $_ } <array>; <scalar> = \\@m",
        "<scalar> = <value> if <array> > 1", "<scalar> = <value> if <hash>",
    ),
}  # fmt: skip


def random_changes(random: Random) -> str:
    """Make a program of changes to a few variables that refer to each other."""

    def filled(match: re.Match[str]) -> str:
        return re.sub("<([a-z]+)>", filled, random.choice(CHOICES[match[1]]))

    lines = [
        "my %h = (a => 1, b => [2, 3]); my @a = (4, { a => 5 });",
        "my ($x, $k, $i) = (6, 'b', 0); my ($r, $s, $t) = (\\%h, \\@a, \\$x);",
    ]
    lines += [re.sub("<([a-z]+)>", filled, "<statement>;") for _ in range(5)]
    return " ".join(lines) + " (\\%h, \\@a, $x, $i, $r, $s)"


@pytest.mark.parametrize("seed", range(4))
def test_random_changes_of_data_match_perl(seed: int) -> None:
    random = Random(seed)
    sources = [random_changes(random) for _ in range(1_000)]
    supported = [s for s in sources if ExpressionEngine().supports(s)]
    assert len(supported) > 900
    report = verify(map(VerificationCase, supported))
    assert report.counts["match"] > len(report.results) / 3
    # Data that refers to itself cannot be a result here. If Perl has such data and the VM has
    # not, then both sides of an assignment had the same element: see docs/language.md.
    results = tuple(r for r in report.results if "'CYCLE'" not in r.perl)
    assert_conforms(VerificationReport(results), allow_refusals=True)
