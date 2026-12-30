"""02 — what the Perl subset can express.

Tour through every Perl construct the VM accepts out of the box. Each entry is a real
shape you'd see in one-liner code: arithmetic, regex, lists, ``map`` / ``grep``,
``sprintf``, hash-style ``$$self{Field}`` reads, and so on.

The point of this example is to give you a feel for which expressions compile to a
program and which return ``None``. ``compile_safe_expression`` returning ``None`` is the
contract for "this construct isn't supported" — design your caller to fall back when it
sees ``None``.

Run with::

    uv run examples/02_perl_features.py
"""

from __future__ import annotations

from python_perl_tiny_vm import (
    VmInputs,
    VmValue,
    compile_safe_expression,
    evaluate_program,
)

CASES: list[tuple[str, str, VmInputs, VmValue]] = [
    # ---- arithmetic + comparison
    (
        "arithmetic + ternary",
        "($val[0] + 3) * 2 >= $val[1] ? 'ok' : 'no'",
        {"$val": [4, 14]},
        "ok",
    ),
    # ---- bitwise + hex / shift
    ("bitwise low byte", "$val & 0xff", {"$val": 0x1234}, 0x34),
    ("bitwise high byte", "($val >> 8) & 0xff", {"$val": 0x1234}, 0x12),
    # ---- lazy logical, Perl truthy
    ("lazy && / ||", "$val[0] && !$val[1] || $val[2]", {"$val": [1, 0, 0]}, True),
    (
        "lazy short-circuit",
        "$val[0] && !$val[1] || $val[2]",
        {"$val": [1, 1, "fb"]},
        "fb",
    ),
    # ---- string ops
    ("concat + repeat", '"ID-" . ($val x 2)', {"$val": "ab"}, "ID-abab"),
    ("uc", "uc $val", {"$val": "hello"}, "HELLO"),
    ("length", "length $val", {"$val": "hello"}, 5),
    # ---- regex
    ("regex match guard", "$val =~ /^\\d+$/ ? $val + 0 : undef", {"$val": "42"}, 42),
    (
        "regex match returns False",
        "$val =~ /^\\d+$/ ? $val + 0 : undef",
        {"$val": "abc"},
        None,
    ),
    # ---- split / join / map
    ("simple split + join", "join ',', split ' ', $val", {"$val": "a b c"}, "a,b,c"),
    (
        "map sprintf hex",
        'join "-", map sprintf("%.4x",$_), split / /, $val',
        {"$val": "10 20 30"},
        "000a-0014-001e",
    ),
    (
        "map hex builtin",
        "join(' ', map hex, split /[. ]+/, $val)",
        {"$val": "0a.14 1e"},
        "10 20 30",
    ),
    # ---- qw, map, hash-as-list lookup
    (
        "qw + map + lookup",
        "my @cols = qw(Red Green Blue); "
        "my @vals = map { $cols[$_] || \"Unknown($_)\" } split(' ', $val); "
        "return join(',', @vals);",
        {"$val": "0 2 5"},
        "Red,Blue,Unknown(5)",
    ),
    # ---- sprintf format strings
    ("sprintf %d / %d", 'sprintf("%d/%d", $val[0], $val[1])', {"$val": [3, 4]}, "3/4"),
    ("sprintf %.3f", 'sprintf("%.3f", $val)', {"$val": 1.0 / 3.0}, "0.333"),
    # ---- $$self{} hash field reads (no helper functions; just a named input)
    (
        "$$self{Field} read",
        "$$self{Make} eq 'Canon' ? 'C' : 'X'",
        {"$$self{Make}": "Canon"},
        "C",
    ),
    # ---- captures, substitution, transliteration
    (
        "capture groups",
        '$val =~ /(\\d+):(\\d+)/ ? "$2-$1" : undef',
        {"$val": "3:45"},
        "45-3",
    ),
    ("substitution", "$val =~ s/(\\w+) (\\w+)/$2 $1/; $val", {"$val": "a b"}, "b a"),
    ("transliteration", "$val =~ tr/a-c/A-C/r", {"$val": "abcd"}, "ABCd"),
    # ---- statements
    ("grep", "join ',', grep { $_ > 1 } split / /, $val", {"$val": "1 2 3"}, "2,3"),
    (
        "loop with early exit",
        "foreach my $i (1..9) { return $i if $i * $i > $val } undef",
        {"$val": 20},
        5,
    ),
    ("eval catches errors", "eval { 10 / $val } // 'n/a'", {"$val": 0}, "n/a"),
    # ---- a function the VM does not know — returns None at compile time
    ("unsupported (unknown function)", "complicated_perl($val)", {}, None),
]


def main() -> int:
    failures = 0
    width = max(len(label) for label, _, _, _ in CASES)
    for label, source, inputs, expected in CASES:
        program = compile_safe_expression(source)
        if program is None:
            actual: VmValue = None
            tag = "skip"  # compile_safe_expression said no
        else:
            actual = evaluate_program(program, inputs)
            tag = "ok" if actual == expected else "FAIL"
            failures += tag == "FAIL"
        print(f"[{tag:4}]  {label.ljust(width)}  ->  {actual!r}")
    return failures


if __name__ == "__main__":
    raise SystemExit(main())
