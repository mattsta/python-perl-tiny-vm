from __future__ import annotations

import math

from hypothesis import given
from hypothesis import strategies as st

from python_perl_tiny_vm.safe_expression.bytecode import VmScalar
from python_perl_tiny_vm.safe_expression_compiler import compile_safe_expression
from python_perl_tiny_vm.safe_expression_vm import evaluate_program, perl_string

finite_numbers = st.floats(
    min_value=-1_000_000,
    max_value=1_000_000,
    allow_nan=False,
    allow_infinity=False,
    width=32,
)
nonzero_finite_numbers = finite_numbers.filter(lambda value: value != 0)
perl_literal_characters = st.characters(exclude_characters="$@")
small_indices = st.integers(min_value=0, max_value=5)
bitwise_integers = st.integers(min_value=0, max_value=2**31 - 1)
shift_counts = st.integers(min_value=0, max_value=30)
nikon_picture_control_values = st.one_of(
    st.integers(min_value=-126, max_value=-1),
    st.integers(min_value=1, max_value=126),
)


class TestSafeExpressionCompilerProperties:
    @given(
        value=finite_numbers,
        divisor=nonzero_finite_numbers,
    )
    def test_scalar_division_matches_python_arithmetic(
        self, value: float, divisor: float
    ) -> None:
        program = compile_safe_expression(f"$val / {number_literal(divisor)}")

        assert program is not None
        result = evaluate_program(program, {"$val": value})
        assert isinstance(result, (int, float))
        assert math.isclose(result, value / divisor, rel_tol=1e-6, abs_tol=1e-6)

    @given(
        value=finite_numbers,
        multiplier=finite_numbers,
        offset=finite_numbers,
    )
    def test_scalar_multiply_offset_matches_python_arithmetic(
        self,
        value: float,
        multiplier: float,
        offset: float,
    ) -> None:
        multiplier_literal = number_literal(multiplier)
        offset_literal = number_literal(offset)
        program = compile_safe_expression(
            f"$val * {multiplier_literal} + {offset_literal}"
        )

        assert program is not None
        result = evaluate_program(program, {"$val": value})
        assert isinstance(result, (int, float))
        assert math.isclose(
            result,
            value * float(multiplier_literal) + float(offset_literal),
            rel_tol=1e-5,
            abs_tol=1e-5,
        )

    @given(
        values=st.lists(finite_numbers, min_size=6, max_size=6),
        index=small_indices,
    )
    def test_index_lookup_returns_selected_value(
        self, values: list[float], index: int
    ) -> None:
        program = compile_safe_expression(f"$val[{index}]")
        vm_values: list[VmScalar] = list(values)

        assert program is not None
        assert evaluate_program(program, {"$val": vm_values}) == values[index]

    @given(
        numerator=finite_numbers,
        denominator=finite_numbers,
    )
    def test_guarded_ratio_returns_none_for_false_denominator(
        self,
        numerator: float,
        denominator: float,
    ) -> None:
        program = compile_safe_expression("$val[1] ? $val[0] / $val[1] : undef")

        assert program is not None
        result = evaluate_program(program, {"$val": [numerator, denominator]})
        if denominator == 0:
            assert result is None
        else:
            assert isinstance(result, (int, float))
            assert math.isclose(
                result, numerator / denominator, rel_tol=1e-6, abs_tol=1e-6
            )

    @given(
        value=finite_numbers,
        precision=st.integers(min_value=0, max_value=6),
    )
    def test_sprintf_scalar_matches_python_percent_format(
        self,
        value: float,
        precision: int,
    ) -> None:
        template = f"%.{precision}f"
        program = compile_safe_expression(f'sprintf("{template}",$val)')

        assert program is not None
        assert evaluate_program(program, {"$val": value}) == template % value

    @given(value=finite_numbers)
    def test_int_function_matches_python_int(self, value: float) -> None:
        program = compile_safe_expression("int($val)")

        assert program is not None
        assert evaluate_program(program, {"$val": value}) == int(value)

    @given(
        value=st.floats(
            min_value=1e-6, max_value=1_000_000, allow_nan=False, allow_infinity=False
        )
    )
    def test_log_function_matches_python_log(self, value: float) -> None:
        program = compile_safe_expression("log($val)")

        assert program is not None
        result = evaluate_program(program, {"$val": value})
        assert isinstance(result, (int, float))
        assert math.isclose(result, math.log(value), rel_tol=1e-6, abs_tol=1e-6)

    @given(
        value=finite_numbers,
        sentinel=finite_numbers,
    )
    def test_numeric_equality_ternary_matches_python_comparison(
        self,
        value: float,
        sentinel: float,
    ) -> None:
        literal = number_literal(sentinel)
        literal_value = float(literal)
        program = compile_safe_expression(f"$val == {literal} ? undef : $val")

        assert program is not None
        result = evaluate_program(program, {"$val": value})
        if value == literal_value:
            assert result is None
        else:
            assert result == value

    @given(
        value=st.one_of(finite_numbers, st.text(alphabet=perl_literal_characters)),
        prefix=st.text(alphabet=perl_literal_characters, max_size=20),
        suffix=st.text(alphabet=perl_literal_characters, max_size=20),
    )
    def test_val_interpolation_matches_string_replacement(
        self,
        value: float | str,
        prefix: str,
        suffix: str,
    ) -> None:
        template = f"{prefix}$val {suffix}"
        program = compile_safe_expression(quoted_literal(template))

        assert program is not None
        assert evaluate_program(program, {"$val": value}) == template.replace(
            "$val", perl_string(value)
        )

    @given(
        value=st.one_of(finite_numbers, st.sampled_from(["", "0", "value"])),
        fallback=st.text(alphabet=perl_literal_characters, max_size=20),
    )
    def test_lazy_truthy_or_matches_perl_scalar_fallback(
        self,
        value: float | str,
        fallback: str,
    ) -> None:
        program = compile_safe_expression(f"$val || {quoted_literal(fallback)}")

        assert program is not None
        expected = value if value not in {0, "", "0"} else fallback
        assert evaluate_program(program, {"$val": value}) == expected

    @given(
        value=st.one_of(finite_numbers, st.text(alphabet=perl_literal_characters)),
        suffix=st.text(alphabet=perl_literal_characters, max_size=20),
    )
    def test_string_concat_matches_stringified_operands(
        self,
        value: float | str,
        suffix: str,
    ) -> None:
        program = compile_safe_expression(f"$val . {quoted_literal(suffix)}")

        assert program is not None
        assert evaluate_program(program, {"$val": value}) == perl_string(value) + suffix

    @given(
        value=bitwise_integers,
        mask=bitwise_integers,
        shift=shift_counts,
    )
    def test_bitwise_operations_match_python_integers(
        self,
        value: int,
        mask: int,
        shift: int,
    ) -> None:
        and_program = compile_safe_expression(f"$val & {mask}")
        right_shift_program = compile_safe_expression(f"$val >> {shift}")
        left_shift_program = compile_safe_expression(f"$val << {shift}")

        assert and_program is not None
        assert right_shift_program is not None
        assert left_shift_program is not None
        assert evaluate_program(and_program, {"$val": value}) == value & mask
        assert evaluate_program(right_shift_program, {"$val": value}) == value >> shift
        assert evaluate_program(left_shift_program, {"$val": value}) == value << shift

    @given(
        value=st.integers(min_value=-1_000_000, max_value=1_000_000),
        divisor=st.integers(min_value=1, max_value=10_000),
    )
    def test_modulo_operation_matches_python_numeric_remainder(
        self,
        value: int,
        divisor: int,
    ) -> None:
        program = compile_safe_expression(f"$val % {divisor}")

        assert program is not None
        assert evaluate_program(program, {"$val": value}) == value % divisor

    @given(value=st.text(alphabet=perl_literal_characters, max_size=100))
    def test_length_function_matches_python_len(self, value: str) -> None:
        program = compile_safe_expression("length($val)")

        assert program is not None
        assert evaluate_program(program, {"$val": value}) == len(value)

    @given(value=finite_numbers)
    def test_abs_function_matches_python_abs(self, value: float) -> None:
        program = compile_safe_expression("abs($val)")

        assert program is not None
        assert evaluate_program(program, {"$val": value}) == abs(value)

    @given(value=st.integers(min_value=0, max_value=0x10FFFF))
    def test_chr_function_matches_python_chr(self, value: int) -> None:
        program = compile_safe_expression("chr($val)")

        assert program is not None
        assert evaluate_program(program, {"$val": value}) == chr(value)

    @given(value=st.text(alphabet=perl_literal_characters, max_size=100))
    def test_case_functions_match_python_string_case(self, value: str) -> None:
        lower_program = compile_safe_expression("lc($val)")
        upper_program = compile_safe_expression("uc($val)")
        ucfirst_program = compile_safe_expression("ucfirst($val)")

        assert lower_program is not None
        assert upper_program is not None
        assert ucfirst_program is not None
        assert evaluate_program(lower_program, {"$val": value}) == value.lower()
        assert evaluate_program(upper_program, {"$val": value}) == value.upper()
        assert evaluate_program(ucfirst_program, {"$val": value}) == (
            value[:1].title() + value[1:]
        )

    @given(
        left=st.text(alphabet=perl_literal_characters, max_size=40),
        right=st.text(alphabet=perl_literal_characters, max_size=40),
    )
    def test_string_order_comparisons_match_python_lexical_order(
        self,
        left: str,
        right: str,
    ) -> None:
        lt_program = compile_safe_expression(f"{quoted_literal(left)} lt $val")
        le_program = compile_safe_expression(f"{quoted_literal(left)} le $val")
        gt_program = compile_safe_expression(f"{quoted_literal(left)} gt $val")
        ge_program = compile_safe_expression(f"{quoted_literal(left)} ge $val")

        assert lt_program is not None
        assert le_program is not None
        assert gt_program is not None
        assert ge_program is not None
        assert evaluate_program(lt_program, {"$val": right}) is (left < right)
        assert evaluate_program(le_program, {"$val": right}) is (left <= right)
        assert evaluate_program(gt_program, {"$val": right}) is (left > right)
        assert evaluate_program(ge_program, {"$val": right}) is (left >= right)

    @given(value=st.integers(min_value=0, max_value=0xFFFF_FFFF))
    def test_hex_function_matches_base_16_integer_parsing(self, value: int) -> None:
        program = compile_safe_expression("hex($val)")

        assert program is not None
        assert evaluate_program(program, {"$val": format(value, "x")}) == value

    @given(value=finite_numbers)
    def test_is_float_function_accepts_numeric_text(self, value: float) -> None:
        program = compile_safe_expression("IsFloat($val)")
        text = number_literal(value)

        assert program is not None
        assert evaluate_program(program, {"$val": text}) is True

    @given(
        whole=st.integers(min_value=-1_000, max_value=1_000),
        fraction=st.integers(min_value=0, max_value=999),
    )
    def test_is_float_function_accepts_decimal_comma_text(
        self,
        whole: int,
        fraction: int,
    ) -> None:
        program = compile_safe_expression("IsFloat($val) ? abs($val) : undef")
        text = f"{whole},{fraction:03d}"

        assert program is not None
        assert evaluate_program(program, {"$val": text}) == abs(
            float(text.replace(",", "."))
        )

    @given(
        base=st.floats(
            min_value=0.001,
            max_value=10,
            allow_nan=False,
            allow_infinity=False,
        ),
        exponent=st.floats(
            min_value=-8,
            max_value=8,
            allow_nan=False,
            allow_infinity=False,
        ),
    )
    def test_power_matches_python_exponentiation(
        self, base: float, exponent: float
    ) -> None:
        program = compile_safe_expression(f"{number_literal(base)} ** $val")

        assert program is not None
        result = evaluate_program(program, {"$val": exponent})
        assert isinstance(result, (int, float))
        assert math.isclose(result, base**exponent, rel_tol=1e-6, abs_tol=1e-6)

    @given(value=finite_numbers)
    def test_unary_negation_matches_python_negation(self, value: float) -> None:
        program = compile_safe_expression("-$val")

        assert program is not None
        assert evaluate_program(program, {"$val": value}) == -value

    @given(
        values=st.lists(finite_numbers, min_size=6, max_size=6),
        index=small_indices,
    )
    def test_dynamic_index_lookup_returns_selected_value(
        self,
        values: list[float],
        index: int,
    ) -> None:
        program = compile_safe_expression(f"$val[{index} + 0]")
        vm_values: list[VmScalar] = list(values)

        assert program is not None
        assert evaluate_program(program, {"$val": vm_values}) == values[index]

    @given(
        values=st.lists(finite_numbers, min_size=6, max_size=6),
        index=small_indices,
    )
    def test_prt_index_lookup_returns_selected_rendered_value(
        self,
        values: list[float],
        index: int,
    ) -> None:
        program = compile_safe_expression(f"$prt[{index}]")
        vm_values: list[VmScalar] = list(values)

        assert program is not None
        assert evaluate_program(program, {"$prt": vm_values}) == values[index]

    @given(
        left=st.text(alphabet=perl_literal_characters, max_size=30),
        right=st.text(alphabet=perl_literal_characters, max_size=30),
    )
    def test_indexed_interpolation_renders_selected_values(
        self,
        left: str,
        right: str,
    ) -> None:
        program = compile_safe_expression('"$val[0]::$val[1]"')

        assert program is not None
        assert evaluate_program(program, {"$val": [left, right]}) == f"{left}::{right}"

    @given(value=st.one_of(finite_numbers, st.none()))
    def test_defined_function_matches_none_boundary(self, value: float | None) -> None:
        program = compile_safe_expression("defined($val)")

        assert program is not None
        assert evaluate_program(program, {"$val": value}) is (value is not None)

    @given(
        value=st.text(alphabet=perl_literal_characters, max_size=100),
        start=st.integers(min_value=0, max_value=20),
    )
    def test_substr_without_length_matches_python_suffix(
        self, value: str, start: int
    ) -> None:
        program = compile_safe_expression(f"substr($val,{start})")

        assert program is not None
        # Perl returns undef when the offset is past the end of the string.
        expected = value[start:] if start <= len(value) else None
        assert evaluate_program(program, {"$val": value}) == expected

    @given(
        parts=st.lists(st.text(alphabet="abc123", min_size=1), min_size=2, max_size=6)
    )
    def test_split_whitespace_flattens_into_sprintf_arguments(
        self, parts: list[str]
    ) -> None:
        template = "%s" + "-%s" * (len(parts) - 1)
        program = compile_safe_expression(f'sprintf("{template}", split(" ",$val))')

        assert program is not None
        assert evaluate_program(program, {"$val": "  ".join(parts)}) == "-".join(parts)


def number_literal(value: float) -> str:
    return format(value, ".8g")


def quoted_literal(value: str) -> str:
    """Write ``value`` as a double-quoted Perl literal, leaving ``$val`` interpolated."""

    def escaped(text: str) -> str:
        return "".join(f"\\x{{{ord(character):x}}}" for character in text)

    return '"' + "$val".join(map(escaped, value.split("$val"))) + '"'
