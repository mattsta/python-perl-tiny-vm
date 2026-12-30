"""End-to-end tests for the pluggable :class:`FunctionRegistry`.

These tests cover the four registered-function shapes the VM dispatches:

* ``scalar``    — one scalar in, one scalar out
* ``multi``     — list of scalars in, one scalar out, with min/max arity
* ``reference`` — list of full :data:`ExternalValue` (including arrays + hash refs) in,
                  any :data:`ExternalValue` out
* ``effect``    — like ``reference`` but returns :class:`ExternalEffectResult`, which can
                  carry context updates and found-tag emissions back to the caller

Each test registers handlers on a freshly constructed registry and runs both the
``compile_safe_expression`` path (where the registry's signatures are consulted at compile
time) and the ``evaluate_program``/``evaluate_program_with_effects`` path (where the
handlers actually run). Domain-specific helpers stay in caller code; the library carries
no domain knowledge.
"""

from __future__ import annotations

import pytest

from python_perl_tiny_vm.external_functions import (
    ExternalContextUpdate,
    ExternalEffectResult,
    ExternalFoundTag,
    ExternalFunctionSignature,
    ExternalHashEntry,
    ExternalHashReference,
    ExternalScalar,
    ExternalScalarReference,
    ExternalValue,
    FunctionRegistry,
)
from python_perl_tiny_vm.safe_expression.bytecode import (
    ExternalFunctionCall,
    ExternalScalarArgument,
    ExternalVariadicArgument,
    LoadConst,
    LoadInput,
    SafeExpressionProgram,
    ScalarReferenceValue,
)
from python_perl_tiny_vm.safe_expression_compiler import compile_safe_expression
from python_perl_tiny_vm.safe_expression_vm import (
    EvaluateInputs,
    SafeExpressionVmError,
    evaluate_program,
    evaluate_program_with_effects,
)


def scalar_args(
    *registers: str,
) -> list[ExternalScalarArgument | ExternalVariadicArgument]:
    return [ExternalScalarArgument(register) for register in registers]


def to_float(value: ExternalScalar) -> float:
    """`float(value)` defended against the None / bool members of ExternalScalar."""
    return float(value or 0)


# --- scalar handlers ---------------------------------------------------------


def test_compile_safe_expression_returns_none_when_function_not_registered() -> None:
    """An empty registry rejects external calls at compile time."""
    program = compile_safe_expression("My::App::DoubleIt($val)")

    assert program is None


def test_compile_safe_expression_resolves_registered_scalar_function() -> None:
    registry = FunctionRegistry()
    registry.register_scalar(
        "My::App::DoubleIt", lambda value: int(to_float(value)) * 2
    )

    program = compile_safe_expression("My::App::DoubleIt($val)", registry=registry)

    assert program is not None
    assert evaluate_program(program, {"$val": 3}, registry=registry) == 6
    assert evaluate_program(program, {"$val": 7.5}, registry=registry) == 14


def test_evaluate_program_dispatches_scalar_handler_via_program_construction() -> None:
    registry = FunctionRegistry()
    registry.register_scalar("uppercase", lambda value: str(value).upper())
    program = SafeExpressionProgram(
        instructions=[
            LoadInput("value", "$val"),
            ExternalFunctionCall("result", "uppercase", scalar_args("value")),
        ],
        result="result",
    )

    assert evaluate_program(program, {"$val": "hello"}, registry=registry) == "HELLO"


# --- multi-argument handlers -------------------------------------------------


def test_register_multi_validates_arity_at_compile_time() -> None:
    registry = FunctionRegistry()
    registry.register_multi(
        "Concat",
        lambda values: "+".join(str(v) for v in values),
        minimum_arguments=2,
        maximum_arguments=4,
    )

    in_range = compile_safe_expression('Concat($val, "x", "y")', registry=registry)
    too_few = compile_safe_expression("Concat($val)", registry=registry)
    too_many = compile_safe_expression("Concat($val, 1, 2, 3, 4)", registry=registry)

    assert in_range is not None
    assert too_few is None
    assert too_many is None
    assert evaluate_program(in_range, {"$val": 0}, registry=registry) == "0+x+y"


def test_register_multi_dispatches_full_argument_list() -> None:
    def weighted_sum(values: list[ExternalScalar]) -> float:
        return sum(to_float(v) for v in values)

    registry = FunctionRegistry()
    registry.register_multi(
        "WeightedSum",
        weighted_sum,
        minimum_arguments=1,
        maximum_arguments=8,
    )

    program = compile_safe_expression(
        "WeightedSum($val, 10, 100, 1000)", registry=registry
    )
    assert program is not None
    assert evaluate_program(program, {"$val": 1}, registry=registry) == 1111


# --- variadic argument lowering ----------------------------------------------


def test_register_multi_handler_receives_variadic_array_arguments_flattened() -> None:
    registry = FunctionRegistry()
    registry.register_multi(
        "First",
        lambda values: values[0] if values else None,
        minimum_arguments=1,
        maximum_arguments=99,
    )
    program = SafeExpressionProgram(
        instructions=[
            LoadInput("values", "$val"),
            ExternalFunctionCall(
                "result", "First", [ExternalVariadicArgument("values")]
            ),
        ],
        result="result",
    )

    assert evaluate_program(program, {"$val": [42, 43, 44]}, registry=registry) == 42
    assert evaluate_program(program, {"$val": ["a", "b"]}, registry=registry) == "a"


# --- reference handlers (hashes, arrays, scalar refs) ------------------------


def test_register_reference_handler_receives_hash_and_array_references() -> None:
    registry = FunctionRegistry()

    def lookup_field(values: list[ExternalValue]) -> ExternalValue:
        hash_ref = values[0]
        key = values[1]
        assert isinstance(hash_ref, ExternalHashReference)
        for entry in hash_ref.entries:
            if entry.key == key:
                return entry.value
        return None

    registry.register_reference(
        "LookupField",
        lookup_field,
        minimum_arguments=2,
        maximum_arguments=2,
    )
    program = SafeExpressionProgram(
        instructions=[
            LoadInput("self", "$self"),
            LoadInput("name", "$val"),
            ExternalFunctionCall("result", "LookupField", scalar_args("self", "name")),
        ],
        result="result",
    )
    self_ref = ExternalHashReference(
        entries=(
            ExternalHashEntry(key="Make", value="Canon"),
            ExternalHashEntry(key="Model", value="EOS"),
        )
    )

    assert evaluate_program(
        program, {"$self": self_ref, "$val": "Make"}, registry=registry
    ) == ("Canon")
    assert evaluate_program(
        program, {"$self": self_ref, "$val": "Model"}, registry=registry
    ) == ("EOS")
    assert (
        evaluate_program(
            program, {"$self": self_ref, "$val": "Missing"}, registry=registry
        )
        is None
    )


def test_register_reference_handler_can_emit_scalar_reference() -> None:
    def wrap_as_ref(values: list[ExternalValue]) -> ExternalValue:
        first = values[0]
        assert isinstance(first, (str, int, float, bool)) or first is None
        return ExternalScalarReference(first)

    registry = FunctionRegistry()
    registry.register_reference(
        "WrapAsRef",
        wrap_as_ref,
        minimum_arguments=1,
        maximum_arguments=1,
    )
    program = SafeExpressionProgram(
        instructions=[
            LoadInput("value", "$val"),
            ExternalFunctionCall("result", "WrapAsRef", scalar_args("value")),
        ],
        result="result",
    )

    result = evaluate_program(program, {"$val": "payload"}, registry=registry)
    assert result == ScalarReferenceValue("payload")


# --- effect handlers (context updates + found tags) --------------------------


def test_register_effect_handler_emits_context_updates_and_found_tags() -> None:
    registry = FunctionRegistry()

    def parse_and_emit(values: list[ExternalValue]) -> ExternalEffectResult:
        text = str(values[0])
        width, height = (int(part) for part in text.split("x"))
        return ExternalEffectResult(
            value=text,
            context_updates=(
                ExternalContextUpdate(namespace="$$self", path=("Width",), value=width),
                ExternalContextUpdate(
                    namespace="$$self", path=("Height",), value=height
                ),
            ),
            found_tags=(ExternalFoundTag(name="ImageSize", value=f"{width}x{height}"),),
        )

    registry.register_effect(
        "ParseSize",
        parse_and_emit,
        minimum_arguments=1,
        maximum_arguments=1,
    )
    program = SafeExpressionProgram(
        instructions=[
            LoadInput("value", "$val"),
            ExternalFunctionCall("result", "ParseSize", scalar_args("value")),
        ],
        result="result",
    )

    result = evaluate_program_with_effects(
        program, {"$val": "640x480"}, registry=registry
    )

    assert result.value == "640x480"
    assert len(result.context_updates) == 2
    assert result.context_updates[0].namespace == "$$self"
    assert result.context_updates[0].path == ["Width"]
    assert result.context_updates[0].value == 640
    assert result.context_updates[1].path == ["Height"]
    assert result.context_updates[1].value == 480
    assert len(result.found_tags) == 1
    assert result.found_tags[0].name == "ImageSize"
    assert result.found_tags[0].value == "640x480"


# --- error paths -------------------------------------------------------------


def test_evaluate_program_raises_when_program_calls_unregistered_function() -> None:
    registry = FunctionRegistry()  # empty
    program = SafeExpressionProgram(
        instructions=[
            LoadConst("v", 1),
            ExternalFunctionCall("result", "nope", scalar_args("v")),
        ],
        result="result",
    )

    with pytest.raises(SafeExpressionVmError, match="No registered external function"):
        evaluate_program(program, {}, registry=registry)


def test_register_scalar_rejects_reference_arguments_at_runtime() -> None:
    registry = FunctionRegistry()
    registry.register_scalar("Stringify", lambda value: str(value))
    program = SafeExpressionProgram(
        instructions=[
            LoadInput("value", "$val"),
            ExternalFunctionCall("result", "Stringify", scalar_args("value")),
        ],
        result="result",
    )
    hash_ref = ExternalHashReference(entries=())

    with pytest.raises(
        SafeExpressionVmError, match="does not accept reference arguments"
    ):
        evaluate_program(program, {"$val": hash_ref}, registry=registry)


# --- multi-program reuse and look-up surface ---------------------------------


def test_function_registry_signature_lookup_round_trips_perl_and_vm_names() -> None:
    registry = FunctionRegistry()
    registry.register_scalar(
        "My::App::Twice",
        lambda value: int(to_float(value)) * 2,
        vm_function="twice",
    )

    by_perl = registry.signature_or_none("My::App::Twice")
    by_vm = registry.signature_for_vm_function("twice")

    assert by_perl is not None
    assert by_vm is not None
    assert by_perl is by_vm
    assert by_perl.minimum_arguments == 1
    assert by_perl.maximum_arguments == 1
    assert by_perl.kind == "scalar"


def test_compile_safe_expression_threads_registry_through_full_program() -> None:
    registry = FunctionRegistry()

    def hypotenuse(values: list[ExternalScalar]) -> float:
        return float((to_float(values[0]) ** 2 + to_float(values[1]) ** 2) ** 0.5)

    registry.register_scalar("Square", lambda value: to_float(value) ** 2)
    registry.register_multi(
        "Hypotenuse",
        hypotenuse,
        minimum_arguments=2,
        maximum_arguments=2,
    )

    side_program = compile_safe_expression("Square($val) * 2", registry=registry)
    combined_program = compile_safe_expression(
        'sprintf("%.2f", Hypotenuse($val[0], $val[1]))',
        registry=registry,
    )

    assert side_program is not None
    assert combined_program is not None
    assert evaluate_program(side_program, {"$val": 3}, registry=registry) == 18
    assert (
        evaluate_program(combined_program, {"$val": [3, 4]}, registry=registry)
        == "5.00"
    )
    assert (
        evaluate_program(combined_program, {"$val": [5, 12]}, registry=registry)
        == "13.00"
    )


def test_default_registry_argument_omitted_means_no_external_functions() -> None:
    """If the caller omits the registry, calls to registered helpers don't carry over."""
    private = FunctionRegistry()
    private.register_scalar("Triple", lambda value: int(to_float(value)) * 3)

    program = compile_safe_expression("Triple($val)", registry=private)
    assert program is not None
    assert evaluate_program(program, {"$val": 4}, registry=private) == 12

    with pytest.raises(SafeExpressionVmError, match="No registered external function"):
        evaluate_program(program, {"$val": 4})  # default empty registry


# --- registration rules --------------------------------------------------------


def test_decorators_register_every_kind() -> None:
    registry = FunctionRegistry()

    @registry.scalar("S")
    def scalar(value: ExternalScalar) -> ExternalScalar:
        return value

    @registry.multi("M", minimum_arguments=0, maximum_arguments=3)
    def multi(values: list[ExternalScalar]) -> ExternalScalar:
        return len(values)

    @registry.reference("R", minimum_arguments=1, maximum_arguments=1)
    def reference(values: list[ExternalValue]) -> ExternalValue:
        return values[0]

    @registry.effect("E", minimum_arguments=0, maximum_arguments=0)
    def effect(values: list[ExternalValue]) -> ExternalEffectResult:
        return ExternalEffectResult(value="done")

    assert [signature.kind for signature in registry] == [
        "scalar",
        "multi",
        "reference",
        "effect",
    ]
    assert len(registry) == 4
    assert "M" in registry
    assert "missing" not in registry
    program = compile_safe_expression("M() . M(1, 2) . E()", registry)
    assert program is not None
    assert evaluate_program(program, {}, registry) == "02done"


@pytest.mark.parametrize("name", ["1bad", "a b", "", "A::", "$x", "sprintf", "IsInt"])
def test_invalid_and_builtin_names_are_rejected(name: str) -> None:
    with pytest.raises(ValueError, match=r"valid Perl function name|is built in"):
        FunctionRegistry().register_scalar(name, lambda value: value)


def test_duplicate_names_need_replace() -> None:
    registry = FunctionRegistry()
    registry.register_scalar("F", lambda value: "old")
    with pytest.raises(ValueError, match="already registered"):
        registry.register_scalar("F", lambda value: "new")
    registry.register_scalar("F", lambda value: "new", replace=True)

    program = compile_safe_expression("F(1)", registry)
    assert program is not None
    assert evaluate_program(program, {}, registry) == "new"


def test_argument_bounds_are_validated() -> None:
    with pytest.raises(ValueError, match="minimum <= maximum"):
        FunctionRegistry().register_multi(
            "F", lambda values: None, minimum_arguments=3, maximum_arguments=1
        )


def test_lists_expand_into_arguments_and_are_counted_at_run_time() -> None:
    registry = FunctionRegistry()
    registry.register_multi(
        "Sum",
        lambda values: sum(to_float(value) for value in values),
        minimum_arguments=1,
        maximum_arguments=3,
    )
    program = compile_safe_expression("Sum(split /,/, $val)", registry)
    assert program is not None

    assert evaluate_program(program, {"$val": "1,2,3"}, registry) == 6
    with pytest.raises(SafeExpressionVmError, match="expects 1 to 3 argument"):
        evaluate_program(program, {"$val": "1,2,3,4"}, registry)


def test_handler_exceptions_are_wrapped_with_their_cause() -> None:
    registry = FunctionRegistry()

    def explode(value: ExternalScalar) -> ExternalScalar:
        raise RuntimeError("disk on fire")

    registry.register_scalar("Boom", explode)
    program = compile_safe_expression("Boom(1)", registry)
    caught_program = compile_safe_expression("eval { Boom(1) } // 'safe'", registry)
    assert program is not None
    assert caught_program is not None

    with pytest.raises(
        SafeExpressionVmError, match="Boom raised RuntimeError: disk on fire"
    ) as caught:
        evaluate_program(program, {}, registry)
    assert isinstance(caught.value.__cause__, RuntimeError)
    assert evaluate_program(caught_program, {}, registry) == "safe"


def test_handlers_returning_unsupported_types_are_reported() -> None:
    registry = FunctionRegistry()
    registry.register_scalar("Bad", lambda value: object())  # type: ignore[arg-type,return-value]
    registry.register_effect(
        "BadEffect",
        lambda values: "text",  # type: ignore[arg-type,return-value]
        minimum_arguments=0,
        maximum_arguments=0,
    )
    for source, message in {
        "Bad(1)": "Unsupported input type: object",
        "BadEffect()": "must return ExternalEffectResult, got str",
    }.items():
        program = compile_safe_expression(source, registry)
        assert program is not None
        with pytest.raises(SafeExpressionVmError, match=message):
            evaluate_program(program, {}, registry)


def test_implicit_inputs_are_appended_to_the_arguments() -> None:
    registry = FunctionRegistry()
    registry.register(
        ExternalFunctionSignature(
            perl_name="Describe",
            vm_function="Describe",
            minimum_arguments=1,
            maximum_arguments=1,
            kind="multi",
            handler=lambda values: "/".join(str(value) for value in values),
            implicit_inputs=("$byte_order", "$state"),
        )
    )
    program = compile_safe_expression("SetByteOrder('MM'); Describe($val)", registry)
    assert program is not None
    inputs: EvaluateInputs = {"$val": "x", "$byte_order": "II", "$state": 3}
    assert evaluate_program(program, inputs, registry) == "x/MM/3"
    assert compile_safe_expression("Describe(1, 2)", registry) is None


def test_a_registered_warn_gets_the_messages() -> None:
    source = '$val > 9 and warn("Too big: ", $val), return undef; warn "Fine\\n"; $val'
    silent = compile_safe_expression(source, FunctionRegistry())
    assert silent is not None
    assert evaluate_program(silent, {"$val": 5}, FunctionRegistry()) == 5

    heard: list[str] = []

    def hear(values: list[ExternalValue]) -> ExternalValue:
        heard.append("".join(str(value) for value in values))
        return 1

    registry = FunctionRegistry()
    registry.register_reference("warn", hear, minimum_arguments=0, maximum_arguments=99)
    program = compile_safe_expression(source, registry)
    assert program is not None
    assert evaluate_program(program, {"$val": 5}, registry) == 5
    assert evaluate_program(program, {"$val": 10}, registry) is None
    assert heard == ["Fine\n", "Too big: 10"]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("join(':', Parts($val))", "a:b"),
        ("my @x = Parts($val); scalar(@x)", 2),
        ("my ($x, $y) = Parts($val); $y . $x", "ba"),
        ("my $x = Parts($val); $x", "b"),
        ("Count(Parts($val), 1)", 3),
        ("Parts($val)", ["a", "b"]),
        ("Parts('')", []),
    ],
)
def test_register_list_returns_a_perl_list(source: str, expected: object) -> None:
    registry = FunctionRegistry()
    registry.register_list(
        "Parts",
        lambda values: tuple(str(values[0]).split()),
        minimum_arguments=1,
        maximum_arguments=1,
    )
    registry.register_multi("Count", len, minimum_arguments=1, maximum_arguments=9)
    program = compile_safe_expression(source, registry)
    assert program is not None
    assert evaluate_program(program, {"$val": "a b"}, registry) == expected
