"""10 — real-world Perl one-liners translated for the VM.

This is the "is it actually useful?" example. Each block below picks a Perl idiom you'd
realistically encounter in a tag-table-style data file and shows the VM expression that
expresses the same intent. Each one is fully runnable.

Sections:

1. Date / time normalization
2. Conditional formatting (Perl ternaries with side conditions)
3. List reductions (sum, max, min, average, frequency count)
4. Regex extraction with capture-group substitution
5. Lookup tables (qw + map)
6. Bitfield decoding
7. Multi-stage assembly (parse → derive → render)

Run with::

    uv run examples/10_perl_idioms.py
"""

from __future__ import annotations

from python_perl_tiny_vm import (
    VmInputs,
    VmValue,
    compile_safe_expression,
    evaluate_program,
)


def run(
    label: str, source: str, inputs: VmInputs, expected: VmValue | None = None
) -> None:
    program = compile_safe_expression(source)
    if program is None:
        raise SystemExit(f"{label}: did not compile")
    result = evaluate_program(program, inputs)
    tag = "ok  " if expected is None or result == expected else "FAIL"
    print(f"  [{tag}]  {label.ljust(38)}  ->  {result!r}")
    if tag == "FAIL":
        raise SystemExit(f"{label}: expected {expected!r}")


def section(title: str) -> None:
    print()
    print(f"## {title}")


def main() -> None:
    # ------------------------------------------------------------------------
    section("1. date / time normalization")
    run(
        "ISO from yyyy-mm-dd",
        'my @a = split /-/, $val; sprintf("%04d:%02d:%02d", $a[0], $a[1], $a[2])',
        {"$val": "2024-03-05"},
        "2024:03:05",
    )
    run(
        "ISO from yyyymmdd",
        '$val =~ /^(\\d{4})(\\d{2})(\\d{2})$/ ? "$1-$2-$3" : undef',
        {"$val": "20240305"},
        "2024-03-05",
    )
    run(
        "two-digit year +2000",
        "$val < 70 ? $val + 2000 : $val + 1900",
        {"$val": 24},
        2024,
    )

    # ------------------------------------------------------------------------
    section("2. conditional formatting")
    run(
        "f-stop sprintf",
        '$val < 1 ? sprintf("%.2f", $val) : sprintf("%.1f", $val)',
        {"$val": 0.95},
        "0.95",
    )
    run(
        "exposure 1/N",
        '$val < 0.25001 ? sprintf("1/%d", int(0.5 + 1/$val)) : sprintf("%g", $val)',
        {"$val": 0.125},
        "1/8",
    )
    run(
        "size in B/KiB/MiB",
        '$val < 1024 ? sprintf("%dB", $val)'
        ' : ($val < 1048576 ? sprintf("%.1fKiB", $val/1024)'
        ' : sprintf("%.1fMiB", $val/1048576))',
        {"$val": 5_242_880},
        "5.0MiB",
    )

    # ------------------------------------------------------------------------
    section("3. list transforms (in-place mutation)")
    run(
        "scale all by 1000",
        "my @a = split ' ', $val; $_ *= 1000 foreach @a; \"@a\"",
        {"$val": "1.5 2.0 0.25"},
        "1500 2000 250",
    )
    run(
        "format each with sprintf",
        'my @a = split " ", $val; $_ = sprintf("%.3f", $_) foreach @a; join "/", @a',
        {"$val": "1 2.5 3"},
        "1.000/2.500/3.000",
    )
    run(
        "indexed slice update",
        "my @a = split ' ', $val; $_ /= 100 foreach @a[0,2]; \"@a\"",
        {"$val": "200 5 400 7"},
        "2 5 4 7",
    )

    # ------------------------------------------------------------------------
    section("4. regex extraction")
    run(
        "captured numeric",
        "$val =~ /^(\\d+)/ ? $1 : undef",
        {"$val": "123 mm focal length"},
        "123",
    )
    run(
        "regex match guard",
        "$val =~ /^[A-Z]/ ? 'upper' : 'lower'",
        {"$val": "Hello"},
        "upper",
    )

    # ------------------------------------------------------------------------
    section("5. lookup tables (qw + map)")
    run(
        "indexed names",
        "my @names = qw(zero one two three); $names[$val] || 'unknown'",
        {"$val": 2},
        "two",
    )
    run(
        "color decoding",
        "my @cols = qw(R G B); join('+', map { $cols[$_] || '?' } split(' ', $val))",
        {"$val": "0 2 1"},
        "R+B+G",
    )

    # ------------------------------------------------------------------------
    section("6. bitfield decoding")
    run(
        "low/high nibbles",
        'sprintf("%d|%d", $val & 0xf, ($val >> 4) & 0xf)',
        {"$val": 0xAB},
        "11|10",
    )
    run(
        "flag check",
        "($val & 0x80) ? 'set' : 'clear'",
        {"$val": 0xC0},
        "set",
    )
    run(
        "rgb565 unpack",
        'sprintf("R=%d G=%d B=%d",'
        " ($val >> 11) & 0x1f, ($val >> 5) & 0x3f, $val & 0x1f)",
        {"$val": 0xF800},
        "R=31 G=0 B=0",
    )

    # ------------------------------------------------------------------------
    section("7. multi-stage assembly")
    run(
        "parse ratio + label",
        "my @a = split /:/, $val;"
        " $a[1] ? sprintf('%s = %.2f', $val, $a[0] / $a[1]) : 'undef'",
        {"$val": "16:9"},
        "16:9 = 1.78",
    )


if __name__ == "__main__":
    main()
