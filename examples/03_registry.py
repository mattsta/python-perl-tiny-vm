"""03 — plug your own functions in through a :class:`FunctionRegistry`.

The VM ships with no domain helpers — anything that's not a Perl builtin (sprintf,
length, regex, list ops, etc.) you register yourself. This example walks through all
four handler shapes:

* ``register_scalar``    — one scalar in, one scalar out
* ``register_multi``     — list of scalars in, one scalar out
* ``register_reference`` — list of full :data:`ExternalValue` (hashes, arrays, scalar
                           refs) in, any :data:`ExternalValue` out
* ``register_effect``    — like reference, but returns
                           :class:`ExternalEffectResult` carrying context updates and
                           found-tags alongside the value

Run with::

    uv run examples/03_registry.py
"""

from __future__ import annotations

import re

from python_perl_tiny_vm import (
    ExternalContextUpdate,
    ExternalEffectResult,
    ExternalFoundTag,
    ExternalHashEntry,
    ExternalHashReference,
    ExternalScalar,
    ExternalValue,
    FunctionRegistry,
    compile_safe_expression,
    evaluate_program,
    evaluate_program_with_effects,
)


def slugify(value: ExternalScalar) -> ExternalScalar:
    return re.sub(r"[^a-z0-9]+", "-", str(value).lower()).strip("-")


def hypotenuse(values: list[ExternalScalar]) -> ExternalScalar:
    a, b = float(values[0] or 0), float(values[1] or 0)
    return float((a * a + b * b) ** 0.5)


def lookup_field(values: list[ExternalValue]) -> ExternalValue:
    hash_ref, key = values[0], values[1]
    if not isinstance(hash_ref, ExternalHashReference):
        raise TypeError("first argument to Acme::Lookup must be a hash reference")
    for entry in hash_ref.entries:
        if entry.key == str(key):
            return entry.value
    return None


def parse_size(values: list[ExternalValue]) -> ExternalEffectResult:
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
    registry.register_scalar("Acme::Convert::Slugify", slugify)
    registry.register_multi(
        "Acme::Math::Hypotenuse",
        hypotenuse,
        minimum_arguments=2,
        maximum_arguments=2,
    )
    registry.register_reference(
        "Acme::Lookup",
        lookup_field,
        minimum_arguments=2,
        maximum_arguments=2,
    )
    registry.register_effect(
        "Acme::ParseSize",
        parse_size,
        minimum_arguments=1,
        maximum_arguments=1,
    )
    return registry


def main() -> None:
    registry = build_registry()

    # scalar
    program = compile_safe_expression("Acme::Convert::Slugify($val)", registry=registry)
    assert program is not None
    print(
        "slugify:    ",
        evaluate_program(program, {"$val": "Hello, World!"}, registry=registry),
    )

    # multi (also note: the VM-builtin sprintf wraps the multi result)
    program = compile_safe_expression(
        'sprintf("%.2f", Acme::Math::Hypotenuse($val[0], $val[1]))',
        registry=registry,
    )
    assert program is not None
    print(
        "hypotenuse: ", evaluate_program(program, {"$val": [3, 4]}, registry=registry)
    )

    # reference — pass a hash reference as an input
    program = compile_safe_expression("Acme::Lookup($self, $val)", registry=registry)
    assert program is not None
    self_ref = ExternalHashReference(
        entries=(
            ExternalHashEntry("Make", "Canon"),
            ExternalHashEntry("Model", "EOS"),
        )
    )
    print(
        "lookup Make: ",
        evaluate_program(
            program, {"$self": self_ref, "$val": "Make"}, registry=registry
        ),
    )
    print(
        "lookup Model:",
        evaluate_program(
            program, {"$self": self_ref, "$val": "Model"}, registry=registry
        ),
    )

    # effect — read out side effects
    program = compile_safe_expression("Acme::ParseSize($val)", registry=registry)
    assert program is not None
    result = evaluate_program_with_effects(
        program, {"$val": "640x480"}, registry=registry
    )
    print("size value: ", result.value)
    print("context updates:")
    for update in result.context_updates:
        print(f"  {update.namespace}{list(update.path)} = {update.value}")
    print("found tags:")
    for tag in result.found_tags:
        print(f"  {tag.name} = {tag.value}")

    # unknown function -> compile None
    print(
        "unknown:    ",
        compile_safe_expression("Acme::Unknown($val)", registry=registry),
    )


if __name__ == "__main__":
    main()
