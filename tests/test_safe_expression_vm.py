"""The VM as seen by callers who build or inspect bytecode themselves."""

from __future__ import annotations

import pickle
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from python_perl_tiny_vm import (
    ArrayReferenceValue,
    ExecutionPolicy,
    HashReferenceEntry,
    HashReferenceValue,
    SafeExpressionProgram,
    SafeExpressionVmError,
    ScalarReferenceValue,
    compile_safe_expression_or_raise,
    evaluate_program,
    perl_string,
)
from python_perl_tiny_vm.safe_expression.bytecode import (
    Compare,
    FlattenList,
    JoinString,
    LazyTernary,
    ListLength,
    ListPush,
    LoadConst,
    LoadIndex,
    LoadInput,
    NumericBinary,
    ReadBinaryValue,
    SpliceList,
    Sprintf,
    VmInstruction,
    VmValue,
    WhileLoop,
)
from python_perl_tiny_vm.vm.coerce import perl_truthy
from python_perl_tiny_vm.vm.convert import EvaluateInputValue


def run(source: str, value: EvaluateInputValue = None, **inputs: str) -> VmValue:
    named = {f"${name}": item for name, item in inputs.items()}
    program = compile_safe_expression_or_raise(source)
    return evaluate_program(program, {"$val": value, **named})


class TestHandBuiltPrograms:
    def test_index_arithmetic_and_sprintf(self) -> None:
        program = SafeExpressionProgram(
            [
                LoadInput("val", "$val"),
                LoadIndex("numerator", "val", 0),
                LoadIndex("denominator", "val", 1),
                NumericBinary("ratio", "numerator", "div", "denominator"),
                Sprintf("result", "%.2f", ["ratio"]),
            ],
            result="result",
        )

        assert evaluate_program(program, {"$val": [3, 2]}) == "1.50"

    def test_ternary_only_runs_the_selected_branch(self) -> None:
        program = SafeExpressionProgram(
            [
                LoadInput("condition", "$val"),
                LoadConst("zero", 0),
                LazyTernary(
                    "result",
                    "condition",
                    [LoadConst("yes", "enabled")],
                    "yes",
                    [NumericBinary("no", "zero", "div", "zero")],
                    "no",
                ),
            ],
            result="result",
        )

        assert evaluate_program(program, {"$val": 1}) == "enabled"
        with pytest.raises(SafeExpressionVmError, match="division by zero"):
            evaluate_program(program, {"$val": 0})

    def test_splice_push_and_while_loop(self) -> None:
        program = SafeExpressionProgram(
            [
                LoadInput("input", "$val"),
                FlattenList("source", ["input"]),
                LoadConst("pushed", []),
                LoadConst("two", 2),
                LoadConst("zero", 0),
                LoadConst("dot", "."),
                WhileLoop(
                    [
                        ListLength("remaining", "source"),
                        Compare("has_chunk", "remaining", "ge", "two"),
                    ],
                    "has_chunk",
                    [
                        SpliceList("chunk", "source", "zero", "two"),
                        JoinString("joined", "dot", "chunk"),
                        ListPush("count", "pushed", ["joined"]),
                    ],
                ),
            ],
            result="pushed",
        )

        value = evaluate_program(program, {"$val": ["a", "b", "c", "d", "tail"]})
        assert value == ["a.b", "c.d"]

    def test_running_a_program_does_not_change_it(self) -> None:
        """List constants are copied, so in-place operations cannot leak between runs."""
        program = compile_safe_expression_or_raise("my @a = qw(a b); push @a, $val; @a")

        assert evaluate_program(program, {"$val": 1}) == ["a", "b", 1]
        result = evaluate_program(program, {"$val": 2})
        assert result == ["a", "b", 2]
        assert isinstance(result, list)
        result.append("mutated")
        assert evaluate_program(program, {"$val": 3}) == ["a", "b", 3]

    def test_running_a_program_does_not_change_the_inputs(self) -> None:
        values: list[EvaluateInputValue] = [1, 2]
        assert run("$_ *= 2 foreach @val; push @val, 9; @val", values) == [2, 4, 9]
        assert values == [1, 2]

    def test_scalar_and_array_inputs_of_one_name_are_separate(self) -> None:
        program = compile_safe_expression_or_raise('$val .= "!"; "$val $val[1] @val"')
        inputs: dict[str, EvaluateInputValue] = {"$val": "a", "@val": ["b", "c"]}
        assert evaluate_program(program, inputs) == "a! c b c"
        assert run("push @val, 3; $val", [1, 2]) == [1, 2]

    def test_missing_registers_and_inputs_are_reported(self) -> None:
        with pytest.raises(SafeExpressionVmError, match="Missing VM register: nope"):
            evaluate_program(SafeExpressionProgram([], "nope"), {})
        with pytest.raises(SafeExpressionVmError, match=r"Missing VM input: \$val"):
            evaluate_program(compile_safe_expression_or_raise("$val + 1"), {})
        with pytest.raises(SafeExpressionVmError, match=r"Missing VM input: \$val"):
            evaluate_program(compile_safe_expression_or_raise("$val += 1; $val"), {})

    def test_unknown_instructions_are_reported(self) -> None:
        class Bogus:
            pass

        instructions: list[VmInstruction] = [Bogus()]  # type: ignore[list-item]
        with pytest.raises(SafeExpressionVmError, match="Unknown instruction: Bogus"):
            evaluate_program(SafeExpressionProgram(instructions, "r0"), {})


class TestProgramLifecycle:
    def test_programs_survive_pickling(self) -> None:
        program = compile_safe_expression_or_raise(
            'my @a = split /,/, $val; join "-", map { $_ * 2 } grep { $_ } @a'
        )
        restored = pickle.loads(pickle.dumps(program))

        assert restored == program
        assert evaluate_program(restored, {"$val": "1,0,3"}) == "2-6"

    def test_programs_from_another_bytecode_version_are_refused(self) -> None:
        program = compile_safe_expression_or_raise("$val")

        with pytest.raises(SafeExpressionVmError, match="recompile"):
            evaluate_program(replace(program, version=0), {"$val": 1})

    def test_one_program_can_run_on_many_threads(self) -> None:
        program = compile_safe_expression_or_raise(
            r'my @a = split /,/, $val; $_ *= 2 foreach @a; "@a" =~ /(\d+)$/ ? $1 : 0'
        )
        with ThreadPoolExecutor(8) as pool:
            results = pool.map(
                lambda n: evaluate_program(program, {"$val": f"1,{n}"}), range(500)
            )
        assert list(results) == [str(n * 2) for n in range(500)]


class TestValues:
    def test_numbers_come_back_as_int_when_perl_prints_an_integer(self) -> None:
        assert repr(run("$val / 2", 10)) == "5"
        assert repr(run("$val * 0.5", 4)) == "2"
        assert repr(run("$val / 4", 10)) == "2.5"
        assert repr(run("$val + 0", 2**63)) == str(2**63)

    def test_comparisons_return_python_booleans_that_print_like_perl(self) -> None:
        assert run("$val == 1", 1) is True
        assert run("$val == 1", 2) is False
        assert perl_string(True) == "1"
        assert perl_string(False) == ""
        assert perl_string(None) == ""
        assert perl_string(0.1 + 0.2) == "0.3"
        assert perl_string([1, "a", 2.5]) == "1a2.5"

    def test_truthiness(self) -> None:
        falsy: list[VmValue] = [None, False, 0, 0.0, "", "0", []]
        truthy: list[VmValue] = [
            True,
            1,
            "0.0",
            "00",
            " ",
            [0],
            ScalarReferenceValue(0),
        ]
        assert not any(map(perl_truthy, falsy))
        assert all(map(perl_truthy, truthy))

    def test_references_round_trip(self) -> None:
        assert run(r"\$val", "x") == ScalarReferenceValue("x")
        assert run(r"my @a = (1, 2); \@a") == ArrayReferenceValue([1, 2])
        assert run("$$val", ScalarReferenceValue("inner")) == "inner"
        assert run("ref $val", {"a": 1}) == "HASH"
        assert run("$val->{a}{b}[1]", {"a": {"b": [5, 6]}}) == 6
        assert run("$$val{missing}{deeper}", {"a": 1}) is None

    def test_python_containers_become_references(self) -> None:
        nested = HashReferenceValue(
            (HashReferenceEntry("k", ArrayReferenceValue([1])),)
        )
        assert run("$val", {"k": [1]}) == nested
        assert run("$val[0]", [(1, 2)]) == ArrayReferenceValue([1, 2])
        assert run("$val", (1, 2)) == ArrayReferenceValue([1, 2])

    def test_self_hash_supplies_context_fields(self) -> None:
        program = compile_safe_expression_or_raise("$$self{A}{B} . $$self{C}")
        inputs: dict[str, EvaluateInputValue] = {
            "$self": {"A": {"B": "nested"}, "C": "hidden"},
            "$$self{C}": "explicit",
        }
        assert evaluate_program(program, inputs) == "nestedexplicit"

    def test_unknown_package_tables_are_refused(self) -> None:
        """A field of $self may be unset, but a missing table means missing data."""
        program = compile_safe_expression_or_raise("$My::Table{$val} || 'none'")
        with pytest.raises(SafeExpressionVmError, match=r"\$My::Table\{7\}"):
            evaluate_program(program, {"$val": 7})
        assert evaluate_program(program, {"$val": 7, "$My::Table{7}": "x"}) == "x"
        table: EvaluateInputValue = {"7": "seven"}
        assert evaluate_program(program, {"$val": 7, "$My::Table": table}) == "seven"
        assert evaluate_program(program, {"$val": 8, "$My::Table": table}) == "none"

    def test_unsupported_input_types_are_refused(self) -> None:
        with pytest.raises(SafeExpressionVmError, match=r"bytes.*latin-1"):
            run("$val", b"raw")
        with pytest.raises(SafeExpressionVmError, match="Unsupported input type: set"):
            run("$val", {1, 2})  # type: ignore[arg-type]

    def test_lists_and_references_do_not_silently_become_scalars(self) -> None:
        with pytest.raises(SafeExpressionVmError, match="list cannot be used"):
            run("$val + 1", [1, 2])
        with pytest.raises(SafeExpressionVmError, match="reference cannot be used"):
            run("$val . 'x'", ScalarReferenceValue(1))
        with pytest.raises(SafeExpressionVmError, match="Expected a list, got int"):
            run("$val[0]", 5)


class TestMetadataHelpers:
    """Helpers Perl itself lacks, so the conformance tests cannot cover them."""

    def test_typed_binary_reads_follow_byte_order(self) -> None:
        data = "\x01\x02\x03\x04\x00\x00\x80\x3f"
        assert run("Get8u($val, 1)", data) == 2
        assert run("Get16u($val, 0)", data, byte_order="MM") == 0x0102
        assert run("Get16u($val, 0)", data, byte_order="II") == 0x0201
        assert run("Get32u($val, 0)", data, byte_order="MM") == 0x01020304
        assert run("Get16s($val, 0)", "\xff\xfe", byte_order="MM") == -2
        negative = "\xff\xff\xff\xfe"
        assert run("Get32s($val, 0)", negative, byte_order="MM") == -2
        assert run("Get32s($val, 1)", negative, byte_order="MM") is None
        # a program that sets the order reads with it from there on
        swapped = "SetByteOrder('MM'); Get32s($val, 0)"
        assert run(swapped, negative, byte_order="II") == -2
        assert run("GetFloat($val, 4)", data, byte_order="II") == 1.0
        double = "\x40\x09\x21\xfb\x54\x44\x2d\x18"
        assert run("GetDouble($val, 0)", double, byte_order="MM") == pytest.approx(
            3.141592653589793
        )

    def test_binary_reads_accept_references_and_check_bounds(self) -> None:
        assert run("Get8u($val, 0)", ScalarReferenceValue("A")) == 65
        assert run("Get32u($val, 0)", "ab", byte_order="MM") is None
        with pytest.raises(
            SafeExpressionVmError, match="'x' outside of string in unpack"
        ):
            run("Get32u($val, 3)", "ab", byte_order="MM")
        assert run("GetFloat($val, 3)", "ab", byte_order="MM") is None
        with pytest.raises(SafeExpressionVmError, match="Offset -1"):
            run("Get8u($val, -1)", "ab")
        with pytest.raises(SafeExpressionVmError, match="must be 'II' or 'MM'"):
            run("Get16u($val, 0)", "ab", byte_order="??")
        with pytest.raises(SafeExpressionVmError, match=r"Wide character U\+263A"):
            run("Get8u($val, 0)", "\u263a")

    @pytest.mark.parametrize(
        ("name", "known", "order"),
        [
            ("MM", 1, "MM"),
            ("BigEndian", 1, "MM"),
            ("little", 1, "II"),
            ("II", 1, "II"),
            ("Unknown", 0, "II"),
            ("", 0, "II"),
        ],
    )
    def test_byte_order_has_names(self, name: str, known: int, order: str) -> None:
        source = "my $known = SetByteOrder($val); $known . GetByteOrder()"
        assert run(source, name, byte_order="II") == f"{known}{order}"

    def test_byte_order_can_be_changed_by_the_expression(self) -> None:
        source = "SetByteOrder('MM'); my $x = Get16u($val, 0); ToggleByteOrder(); "
        assert run(source + "$x - Get16u($val, 0)", "\x01\x00") == 255
        assert (
            run("ToggleByteOrder() if $val; GetByteOrder()", 1, byte_order="II") == "MM"
        )
        assert (
            run("ToggleByteOrder() if $val; GetByteOrder()", 0, byte_order="II") == "II"
        )

    def test_set16s_packs_with_byte_order(self) -> None:
        assert run("Set16s($val)", -2, byte_order="II") == "\xfe\xff"
        assert run("Set16s($val)", 258, byte_order="MM") == "\x01\x02"

    @pytest.mark.parametrize(
        ("value", "is_int", "is_float"),
        [
            (12, True, True),
            ("+12", True, True),
            ("12.5", False, True),
            ("12,5", False, True),
            ("1e5", False, True),
            ("12 px", False, False),
            ("", False, False),
            (None, False, False),
        ],
    )
    def test_number_predicates(
        self, value: EvaluateInputValue, is_int: bool, is_float: bool
    ) -> None:
        assert run("IsInt($val)", value) is is_int
        assert run("IsFloat($val)", value) is is_float

    def test_isfloat_normalizes_a_decimal_comma_in_place(self) -> None:
        assert run("IsFloat($val) ? $val * 2 : 'no'", "12,5") == 25
        assert run("IsFloat($val[1]) and $val[1] + 1", [0, "2,5"]) == 3.5
        assert run("IsFloat($val[5]); scalar(@val)", [1, 2]) == 2

    def test_tofloat_converts_in_place_and_returns_the_last(self) -> None:
        assert run("ToFloat($val) / 100", "125 mm") == 1.25
        assert run("ToFloat($val); $val + 1", "f/2.8") == 3.8
        assert run("ToFloat(@val); $val[0] + $val[1]", ["2.5 mm", "10 mm"]) == 12.5
        assert run("ToFloat($val)", "no digits") is None
        assert run("ToFloat($val)", None) is None

    def test_hand_built_binary_read(self) -> None:
        program = SafeExpressionProgram(
            [
                LoadConst("data", "\x00\x07"),
                LoadConst("offset", 0),
                LoadConst("order", "MM"),
                ReadBinaryValue("result", "data", "offset", "uint16", "order"),
            ],
            result="result",
        )
        assert evaluate_program(program, {}) == 7


@pytest.mark.parametrize(
    ("source", "value", "expected"),
    [
        (r"$val =~ s/\s+$//; $val", "a\x85\xa0 ", "a\x85\xa0"),
        (r"$val =~ s/\W//g; $val", "caf\xe9 au", "cafau"),
        (r"$val =~ /\xc9/i ? 1 : 0", "\xe9", 0),
        ("uc $val", "caf\xe9", "CAF\xe9"),
        ("ucfirst $val", "\xe9a", "\xe9a"),
        ("lc $val", "CAF\xc9", "caf\xc9"),
        ("join '|', split(' ', $val)", " a\xa0b c", "a\xa0b|c"),
    ],
)
def test_byte_strings_have_only_ascii_letters_and_spaces(
    source: str, value: str, expected: str | int
) -> None:
    program = compile_safe_expression_or_raise(source)
    policy = ExecutionPolicy(byte_strings=True)
    assert evaluate_program(program, {"$val": value}, policy=policy) == expected
