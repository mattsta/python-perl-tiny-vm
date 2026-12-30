"""01 — quickstart.

Compile and run Perl expressions with :class:`ExpressionEngine`, then with the two
functions underneath it.

Run with::

    uv run examples/01_quickstart.py
"""

from __future__ import annotations

from python_perl_tiny_vm import (
    ExpressionEngine,
    SafeExpressionCompileError,
    compile_safe_expression,
    evaluate_program,
)


def main() -> None:
    engine = ExpressionEngine()

    # 1. Evaluate. Inputs are named after the Perl variables that read them. The engine
    #    compiles each distinct source once and caches the program.
    for value in (0.5, 0.125, 1.23456):
        print(engine.evaluate('sprintf("%.2f", $val * 100)', {"$val": value}))

    # 2. Truthiness follows Perl: 0, "0", "", and undef are false.
    for value_text in ("0", "", "0.0", "anything"):
        print(
            repr(value_text),
            engine.evaluate("$val ? 'yes' : 'no'", {"$val": value_text}),
        )

    # 3. A Python list is a Perl list.
    ratio = "$val[1] ? $val[0] / $val[1] : undef"
    print(engine.evaluate(ratio, {"$val": [9, 4]}))  # 2.25
    print(engine.evaluate(ratio, {"$val": [9, 0]}))  # None

    # 4. Refusals say why, and where.
    try:
        engine.compile("$val +* 2")
    except SafeExpressionCompileError as error:
        print(error.describe())

    # 5. The function API does the same without a cache. compile_safe_expression returns
    #    None for unsupported source, which suits bulk work with a fallback.
    program = compile_safe_expression("$val * 2 + 1")
    assert program is not None
    print(evaluate_program(program, {"$val": 20}))  # 41
    print(compile_safe_expression("unknown_function($val)"))  # None


if __name__ == "__main__":
    main()
