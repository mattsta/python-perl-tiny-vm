"""04 — effects: context updates and found-tags fed back into a new run.

Programs can mutate ``$$self{Field}`` slots, emit found-tags, and chain together. The VM
never actually mutates anything — it surfaces the proposed changes as data on
:class:`SafeExpressionResult` and the caller decides what to do.

This example shows the canonical loop:

1. Run a program that emits context updates.
2. Feed those updates back into the input dict via :func:`apply_context_updates`.
3. Run a follow-up program that reads the now-populated context.

That pattern is how you compose multi-stage extractions while keeping each individual
program pure and inspectable.

Run with::

    uv run examples/04_effects.py
"""

from __future__ import annotations

from python_perl_tiny_vm import (
    EvaluateInputs,
    ExternalContextUpdate,
    ExternalEffectResult,
    ExternalFoundTag,
    ExternalValue,
    FunctionRegistry,
    apply_context_updates,
    compile_safe_expression,
    evaluate_program,
    evaluate_program_with_effects,
)


def parse_dimensions(values: list[ExternalValue]) -> ExternalEffectResult:
    """Decode "640x480" into Width/Height context fields and a found-tag."""
    text = str(values[0])
    width, height = (int(part) for part in text.split("x"))
    return ExternalEffectResult(
        value=text,
        context_updates=(
            ExternalContextUpdate("$$self", ("Width",), width),
            ExternalContextUpdate("$$self", ("Height",), height),
        ),
        found_tags=(ExternalFoundTag("ImageSize", f"{width}x{height}"),),
    )


def build_registry() -> FunctionRegistry:
    registry = FunctionRegistry()
    registry.register_effect(
        "Acme::ParseDimensions",
        parse_dimensions,
        minimum_arguments=1,
        maximum_arguments=1,
    )
    return registry


def main() -> None:
    registry = build_registry()

    # Stage 1: parse the dimensions string. The program returns the original text
    # AND emits two context updates and a found-tag as side-effect data.
    parse_program = compile_safe_expression(
        "Acme::ParseDimensions($val)", registry=registry
    )
    assert parse_program is not None

    inputs: EvaluateInputs = {"$val": "1920x1080"}
    stage1 = evaluate_program_with_effects(parse_program, inputs, registry=registry)

    print("--- stage 1: ParseDimensions ---")
    print(f"value          = {stage1.value!r}")
    print(f"context updates= {[(u.path, u.value) for u in stage1.context_updates]}")
    print(f"found tags     = {[(t.name, t.value) for t in stage1.found_tags]}")

    # Stage 2: fold the updates back into a fresh inputs dict.
    next_inputs = apply_context_updates(inputs, stage1.context_updates)
    print()
    print("--- merged inputs after stage 1 ---")
    for key, value in sorted(next_inputs.items()):
        print(f"  {key} = {value!r}")

    # Stage 3: a follow-up expression reads $$self{Width} / $$self{Height}.
    aspect_program = compile_safe_expression(
        '$$self{Height} ? sprintf("%.3f", $$self{Width} / $$self{Height}) : "?"'
    )
    assert aspect_program is not None
    print()
    print("--- stage 2: derive aspect ratio ---")
    print(f"aspect ratio   = {evaluate_program(aspect_program, next_inputs)!r}")

    # The whole loop is pure data — no global state, no shared registries, no hidden
    # mutation. You can run stage 1 many times concurrently with different inputs and
    # only merge the updates into the input dict you control.


if __name__ == "__main__":
    main()
