"""06 — every kind of input the VM accepts.

The VM's inputs are a mapping from names such as ``"$val"`` to Python values. A value is either a scalar (``int | float | str | bool | None``) or a list of
scalars, where a "scalar" can also be one of three reference wrappers:
:class:`ScalarReferenceValue`, :class:`ArrayReferenceValue`, :class:`HashReferenceValue`.

This example shows each value shape, how to construct it in Python, and how to read it
from inside a Perl expression.

Run with::

    uv run examples/06_input_types.py
"""

from __future__ import annotations

from python_perl_tiny_vm import (
    ArrayReferenceValue,
    EvaluateInputs,
    HashReferenceEntry,
    HashReferenceValue,
    ScalarReferenceValue,
    VmValue,
    compile_safe_expression,
    evaluate_program,
)


def show(label: str, source: str, inputs: EvaluateInputs) -> None:
    program = compile_safe_expression(source)
    if program is None:
        result: VmValue = None
    else:
        result = evaluate_program(program, inputs)
    print(f"  {label.ljust(28)}  ->  {result!r}")


def section(title: str) -> None:
    print()
    print(f"## {title}")


def main() -> None:
    # ---- 1. plain scalars ---------------------------------------------------
    section("plain scalars (int / float / str / bool / None)")
    show("integer add", "$val + 1", {"$val": 41})
    show("float divide", "$val / 2", {"$val": 7.0})
    show("string length", "length $val", {"$val": "hello"})
    show("bool truthy", "$val ? 'y' : 'n'", {"$val": True})
    show("None is falsy", "$val ? 'y' : 'n'", {"$val": None})

    # ---- 2. list inputs (positional indexing) -------------------------------
    section("list inputs ($val[N])")
    show("indexed read", "$val[0] + $val[1]", {"$val": [10, 32]})
    show("ratio guarded", "$val[1] ? $val[0]/$val[1] : undef", {"$val": [9, 4]})
    show("sprintf over list", 'sprintf("%d/%d", $val[0], $val[1])', {"$val": [3, 4]})
    show("join split", 'join "/", split " ", $val', {"$val": "2024 03 05"})

    # ---- 3. $$self{Field} -- flat hash-style context inputs -----------------
    # The compiler treats $$self{Field} as a NAMED input "$$self{Field}". You write the
    # field name as a string key in the inputs dict.
    section("$$self{Field} context reads")
    show(
        "field equality",
        "$$self{Make} eq 'Canon' ? 'C' : 'X'",
        {"$$self{Make}": "Canon"},
    )
    show(
        "guarded numeric",
        "$$self{Width} && $$self{Height}"
        " ? sprintf('%dx%d', $$self{Width}, $$self{Height}) : 'unknown'",
        {"$$self{Width}": 1920, "$$self{Height}": 1080},
    )

    # ---- 4. ScalarReferenceValue ($$valPt-style) ----------------------------
    # When you'd write `\$x` in Perl, you pass a ScalarReferenceValue around. The
    # `${...}` and `$$valPt` syntax in expressions dereferences these.
    section("ScalarReferenceValue (Perl \\$scalar refs)")
    show(
        "deref $$val",
        "ref $val ? $$val : $val",
        {"$val": ScalarReferenceValue("payload")},
    )
    show(
        "deref via ${...}",
        "${$val[0]} . ' bytes'",
        {"$val": [ScalarReferenceValue("inline"), 512]},
    )

    # ---- 5. ArrayReferenceValue ($$arr-style) -------------------------------
    section("ArrayReferenceValue (Perl \\@array refs)")
    show(
        "ref kind",
        "ref $val",
        {"$val": ArrayReferenceValue([1, 2, 3])},
    )

    # ---- 6. HashReferenceValue ----------------------------------------------
    # Read fields with `$$val{Key}` or `$val->{Key}`, or pass the whole reference to a
    # registered handler (see examples/03_registry.py). Plain Python dicts work too.
    section("HashReferenceValue (Perl \\%hash refs)")
    config = HashReferenceValue(
        entries=(
            HashReferenceEntry("Make", "Canon"),
            HashReferenceEntry("Model", "EOS"),
        )
    )
    show("ref kind", "ref $val", {"$val": config})
    show("read a field", "$$val{Model}", {"$val": config})
    show("nested Python dict", "$val->{a}{b}[1]", {"$val": {"a": {"b": [5, 6]}}})

    # ---- 7. byte_order: a special named input -------------------------------
    # The Get16u / Get32u family reads its byte order from a `$byte_order` input: "II"
    # (little-endian) or "MM" (big-endian). `pack` / `unpack` templates state their own.
    section("$byte_order input for typed binary reads")
    show(
        "Get16u little-endian",
        "Get16u($val, 0)",
        {"$val": "\x01\x02", "$byte_order": "II"},
    )
    show(
        "unpack NN big-endian",
        'join "/", unpack "NN", $val',
        {"$val": "\x00\x00\x00\x07\x00\x00\x00\x0a"},
    )

    # ---- 8. summary ---------------------------------------------------------
    print()
    print("Summary of input shapes used above:")
    print("  scalar:                int | float | str | bool | None")
    print("  list:                  list[scalar]")
    print("  scalar reference:      ScalarReferenceValue(value=...)")
    print("  array reference:       ArrayReferenceValue(values=[...])")
    print(
        "  hash reference:        HashReferenceValue(entries=(HashReferenceEntry, ...))"
    )
    print("  context field:         '$$self{FieldName}': any scalar")
    print("  binary read order:      '$byte_order': 'II' or 'MM'")


if __name__ == "__main__":
    main()
