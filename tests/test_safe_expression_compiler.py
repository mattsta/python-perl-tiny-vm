from __future__ import annotations

import math
import os

from python_perl_tiny_vm.safe_expression.ast import (
    FunctionCall,
    NumericExpression,
    PrtReference,
    RequiredModule,
    ScalarReferenceExpression,
    StatementProgram,
    TagReference,
    TernaryExpression,
    UnitSuffixExpression,
    ValInterpolatedString,
    ValReference,
)
from python_perl_tiny_vm.safe_expression.bytecode import (
    ArrayReferenceValue,
    ScalarReferenceValue,
)
from python_perl_tiny_vm.safe_expression_compiler import (
    SAFE_EXPRESSION_GRAMMAR,
    compile_safe_expression,
    parse_safe_expression,
)
from python_perl_tiny_vm.safe_expression_context import apply_context_updates
from python_perl_tiny_vm.safe_expression_vm import (
    evaluate_program,
    evaluate_program_with_effects,
)


def binary_text(values: list[int]) -> str:
    return "".join(chr(value) for value in values)


def big_endian_uint32_text(values: list[int]) -> str:
    bytes_values: list[int] = []
    for value in values:
        bytes_values.extend(
            [
                (value >> 24) & 0xFF,
                (value >> 16) & 0xFF,
                (value >> 8) & 0xFF,
                value & 0xFF,
            ]
        )
    return binary_text(bytes_values)


class TestSafeExpressionCompiler:
    def test_parse_safe_expression_uses_inline_lark_grammar_and_transformer_ast(
        self,
    ) -> None:
        ast = parse_safe_expression('$val[1] ? sprintf("%.1f", $val[0] / 100) : undef')

        assert "?ternary:" in SAFE_EXPRESSION_GRAMMAR
        assert isinstance(ast, TernaryExpression)
        assert isinstance(ast.condition, ValReference)
        assert ast.condition.index == 1
        assert isinstance(ast.true_expression, FunctionCall)
        assert ast.true_expression.name == "sprintf"
        assert isinstance(ast.true_expression.arguments[1], NumericExpression)

    def test_parse_safe_expression_handles_prt_pseudo_input_references(self) -> None:
        ast = parse_safe_expression("$prt[0]")

        assert isinstance(ast, PrtReference)
        assert ast.index == 0

    def test_parse_safe_expression_handles_helper_only_tag_reference(self) -> None:
        ast = parse_safe_expression("My::App::Helper::Convert($self,$val,1,$tag)")

        assert isinstance(ast, FunctionCall)
        assert isinstance(ast.arguments[3], TagReference)
        assert compile_safe_expression("$tag") is None

    def test_compile_safe_expression_handles_bare_unit_suffix_printconv(self) -> None:
        ast = parse_safe_expression("$val m")
        program = compile_safe_expression("$val m")
        indexed_program = compile_safe_expression("$val[1] kg")

        assert isinstance(ast, UnitSuffixExpression)
        assert program is not None
        assert indexed_program is not None
        assert evaluate_program(program, {"$val": 12.5}) == "12.5 m"
        assert evaluate_program(indexed_program, {"$val": [1, 2]}) == "2 kg"

    def test_compile_safe_expression_handles_generic_expression_bytecode_helpers(
        self,
    ) -> None:
        arithmetic_program = compile_safe_expression(
            "($val[0] + 3) * 2 >= $val[1] ? 'ok' : 'no'"
        )
        string_program = compile_safe_expression('"ID-" . ($val x 2)')
        truthy_program = compile_safe_expression("$val[0] && !$val[1] || $val[2]")
        guarded_division_program = compile_safe_expression(
            "$val[1] ? $val[0] / $val[1] : undef"
        )

        assert arithmetic_program is not None
        assert string_program is not None
        assert truthy_program is not None
        assert guarded_division_program is not None
        assert evaluate_program(arithmetic_program, {"$val": [4, 14]}) == "ok"
        assert evaluate_program(arithmetic_program, {"$val": [3, 14]}) == "no"
        assert evaluate_program(string_program, {"$val": "ab"}) == "ID-abab"
        assert evaluate_program(truthy_program, {"$val": [1, 0, 0]}) is True
        assert (
            evaluate_program(truthy_program, {"$val": [1, 1, "fallback"]}) == "fallback"
        )
        assert evaluate_program(guarded_division_program, {"$val": [9, 3]}) == 3
        assert evaluate_program(guarded_division_program, {"$val": [9, 0]}) is None

    def test_compile_safe_expression_handles_scalar_reference_returns(self) -> None:
        ast = parse_safe_expression(r"length($val) > 32 ? \$val : $val")
        program = compile_safe_expression(r"length($val) > 32 ? \$val : $val")
        local_program = compile_safe_expression(
            r"my $v = $val . ' suffix'; return \$v;"
        )
        braced_deref_program = compile_safe_expression(r"length ${$val[0]}")
        assignment_program = compile_safe_expression(
            r"$val = substr($val, 0, -2); return length($val) > 2 ? \$val : $val;"
        )
        guarded_assignment_program = compile_safe_expression(
            r"$val = substr($val, 1) if length($val) > 3; return $val;"
        )
        guarded_and_assignment_reference_program = compile_safe_expression(
            r"length($val) > 0x1c and $val = substr($val, 0x1c); \$val"
        )
        guarded_append_program = compile_safe_expression(
            r'$val .= "\0" x (31 - length $val) if length $val < 31; $val'
        )
        guarded_numeric_and_program = compile_safe_expression(
            r"$val > 0 and $val -= 360; int(-$val * 10 + 0.5)"
        )
        numeric_assignment_program = compile_safe_expression(r'$val*=256;"$val 64"')

        assert isinstance(ast, TernaryExpression)
        assert isinstance(ast.true_expression, ScalarReferenceExpression)
        assert program is not None
        assert local_program is not None
        assert braced_deref_program is not None
        assert assignment_program is not None
        assert guarded_assignment_program is not None
        assert guarded_and_assignment_reference_program is not None
        assert guarded_append_program is not None
        assert guarded_numeric_and_program is not None
        assert numeric_assignment_program is not None
        assert evaluate_program(program, {"$val": "short"}) == "short"
        assert evaluate_program(program, {"$val": "x" * 33}) == ScalarReferenceValue(
            "x" * 33
        )
        assert evaluate_program(
            local_program, {"$val": "binary"}
        ) == ScalarReferenceValue("binary suffix")
        assert (
            evaluate_program(
                braced_deref_program,
                {"$val": [ScalarReferenceValue("payload")]},
            )
            == 7
        )
        assert evaluate_program(
            assignment_program, {"$val": "abcdef"}
        ) == ScalarReferenceValue("abcd")
        assert evaluate_program(assignment_program, {"$val": "abc"}) == "a"
        assert (
            evaluate_program(guarded_assignment_program, {"$val": "abcdef"}) == "bcdef"
        )
        assert evaluate_program(guarded_assignment_program, {"$val": "abc"}) == "abc"
        assert evaluate_program(
            guarded_and_assignment_reference_program, {"$val": ("x" * 28) + "payload"}
        ) == ScalarReferenceValue("payload")
        assert evaluate_program(
            guarded_and_assignment_reference_program, {"$val": "short"}
        ) == ScalarReferenceValue("short")
        assert evaluate_program(guarded_append_program, {"$val": "abc"}) == "abc" + (
            "\0" * 28
        )
        assert evaluate_program(guarded_append_program, {"$val": "x" * 31}) == "x" * 31
        assert evaluate_program(guarded_numeric_and_program, {"$val": 10}) == 3500
        assert evaluate_program(guarded_numeric_and_program, {"$val": -10}) == 100
        assert evaluate_program(numeric_assignment_program, {"$val": 2}) == "512 64"

    def test_compile_safe_expression_handles_scoped_split_array_statement(self) -> None:
        ast = parse_safe_expression(
            'my @c = split " ", $val; defined $c[2] ? abs($c[2]) : undef'
        )
        first_program = compile_safe_expression('my @c = split " ", $val; $c[0]')
        altitude_program = compile_safe_expression(
            'my @c = split " ", $val; defined $c[2] ? abs($c[2]) : undef'
        )
        bit_program = compile_safe_expression(
            'my @a=split " ",$val; (($a[0] & 0xff) << 8) + ($a[1] & 0xff)'
        )
        sprintf_program = compile_safe_expression(
            'my @a=split " ",$val; sprintf("%d.%d%c",@a)'
        )
        interpolated_array_program = compile_safe_expression(
            'my @v=split(" ",$val); "$v[1] $v[0]"'
        )
        joined_array_program = compile_safe_expression(
            'my @a=split(" ",$val); join(":",@a)'
        )
        rendered_array_program = compile_safe_expression('my @a=split " ",$val; "@a"')

        assert isinstance(ast, StatementProgram)
        assert first_program is not None
        assert altitude_program is not None
        assert bit_program is not None
        assert sprintf_program is not None
        assert interpolated_array_program is not None
        assert joined_array_program is not None
        assert rendered_array_program is not None
        assert evaluate_program(first_program, {"$val": "12.5 -45.25 -100"}) == "12.5"
        assert evaluate_program(altitude_program, {"$val": "12.5 -45.25 -100"}) == 100
        assert evaluate_program(altitude_program, {"$val": "12.5 -45.25"}) is None
        assert evaluate_program(bit_program, {"$val": "1 2"}) == 258
        assert evaluate_program(sprintf_program, {"$val": "1 2 N"}) == "1.2\0"
        assert (
            evaluate_program(interpolated_array_program, {"$val": "width height"})
            == "height width"
        )
        assert evaluate_program(joined_array_program, {"$val": "a b c"}) == "a:b:c"
        assert evaluate_program(rendered_array_program, {"$val": "a b c"}) == "a b c"

    def test_compile_safe_expression_rejects_unknown_arrays_in_strings(self) -> None:
        assert compile_safe_expression('"@A["') is None
        assert compile_safe_expression('"user@example.com"') is None

    def test_compile_safe_expression_handles_local_array_slice_multiply_transform(
        self,
    ) -> None:
        program = compile_safe_expression(
            """
            my @a = split ' ', $val;
            $_ *= 0x4000 foreach @a[2,5,8];
            return "@a";
            """
        )

        assert program is not None
        assert (
            evaluate_program(program, {"$val": "1 2 3 4 5 6 7 8 9"})
            == "1 2 49152 4 5 98304 7 8 147456"
        )

    def test_compile_safe_expression_handles_statement_program_list_transforms(
        self,
    ) -> None:
        divide_program = compile_safe_expression(
            'my @a=split " ",$val; $_/=1000 foreach @a; "@a"'
        )
        multiply_program = compile_safe_expression(
            'my @a=split(" ",$val); $_*=500 foreach @a; join(" ",@a)'
        )
        format_program = compile_safe_expression(
            'my @a = split " ", $val; $_ = sprintf("%.6f", $_) foreach @a; "@a"'
        )
        reverse_program = compile_safe_expression('my @v=reverse split(" ",$val);"@v"')
        map_format_program = compile_safe_expression(
            'join("-", map { sprintf("%.2f",$_) } split " ", $val)'
        )
        map_paren_format_program = compile_safe_expression(
            'join(" ",map({sprintf("%.5f",$_)} split(" ",$val)))'
        )
        map_unary_program = compile_safe_expression(
            "join(' ', map hex, split /[. ]+/, $val)"
        )
        map_function_program = compile_safe_expression(
            'join "-", map sprintf("%.4x",$_), split / /, $val'
        )
        qw_lookup_program = compile_safe_expression(
            """
            my @cols = qw(Red Green Blue);
            my @vals = map { $cols[$_] || "Unknown($_)" } split(' ', $val);
            return join(',', @vals);
            """
        )
        indexed_transform_program = compile_safe_expression(
            """
            my @v=split(" ",$val);
            $v[0]*=2, $v[1]/=2;
            return "@v";
            """
        )
        indexed_add_program = compile_safe_expression(
            """
            my @a = split ' ', $val;
            $a[0] += $a[0] < 70 ? 2000 : 1900;
            sprintf('%.4d:%.2d:%.2d %.2d:%.2d:%.2d', @a);
            """
        )
        array_ref_program = compile_safe_expression(r"my @a = split /,\s?/, $val; \@a")
        dereference_program = compile_safe_expression("ref $val ? $$val : $val")
        guarded_add_program = compile_safe_expression(
            "$val += 4294967296 if $val < 0 and $val >= -2147483648; $val * 1e-7"
        )
        chunked_program = compile_safe_expression(
            """
            my @a = split ' ', $val;
            my @v;
            push @v, join('.', map { sprintf('%.2x',$_) } splice(@a,0,8)) while @a >= 8;
            join ' ', @v;
            """
        )
        tuple_split_program = compile_safe_expression(
            'my ($y,$d) = split " ", $val; sprintf("%.4x:%.2x:%.2x",$y,$d>>8,$d&0xff)'
        )
        local_array_slice_program = compile_safe_expression(
            'my @a=split(" ",$val); sprintf("%x %.2x %.2x",@a[0,2,3])'
        )
        slice_transform_program = compile_safe_expression(
            """
            my @a = split ' ',$val;
            $_ /= 0x4000 foreach @a[2,5,8];
            return "@a";
            """
        )
        foreach_block_transform_program = compile_safe_expression(
            """
            my @a = split ' ',$val;
            foreach (@a) {
                $_ = 2048 / $_ if $_;
            }
            return join ' ', @a;
            """
        )
        signed_word_list_program = compile_safe_expression(
            'my @a=split " ",$val;$_>32767 and $_-=65536 foreach @a;join " ",@a'
        )
        focus_program = compile_safe_expression(
            """
            my ($a,$b) = split ' ',$val;
            return 'Off' unless $a;
            $b = ($b == 1) ? 'Full' : "1/$b";
            return "On ($b strength)";
            """
        )

        assert divide_program is not None
        assert multiply_program is not None
        assert format_program is not None
        assert reverse_program is not None
        assert map_format_program is not None
        assert map_paren_format_program is not None
        assert map_unary_program is not None
        assert map_function_program is not None
        assert qw_lookup_program is not None
        assert indexed_transform_program is not None
        assert indexed_add_program is not None
        assert array_ref_program is not None
        assert dereference_program is not None
        assert guarded_add_program is not None
        assert chunked_program is not None
        assert tuple_split_program is not None
        assert local_array_slice_program is not None
        assert slice_transform_program is not None
        assert foreach_block_transform_program is not None
        assert signed_word_list_program is not None
        assert focus_program is not None
        assert evaluate_program(divide_program, {"$val": "1000 2500"}) == "1 2.5"
        assert evaluate_program(multiply_program, {"$val": "1 2.5"}) == "500 1250"
        assert (
            evaluate_program(format_program, {"$val": "1 2.5"}) == "1.000000 2.500000"
        )
        assert (
            evaluate_program(reverse_program, {"$val": "red green blue"})
            == "blue green red"
        )
        assert evaluate_program(map_format_program, {"$val": "1 2.5"}) == "1.00-2.50"
        assert (
            evaluate_program(map_paren_format_program, {"$val": "1 2.5"})
            == "1.00000 2.50000"
        )
        assert evaluate_program(map_unary_program, {"$val": "0f.10 ff"}) == "15 16 255"
        assert (
            evaluate_program(map_function_program, {"$val": "1 15 255"})
            == "0001-000f-00ff"
        )
        assert (
            evaluate_program(qw_lookup_program, {"$val": "0 2 7"})
            == "Red,Blue,Unknown(7)"
        )
        assert (
            evaluate_program(indexed_transform_program, {"$val": "4 8 16"}) == "8 4 16"
        )
        assert (
            evaluate_program(indexed_add_program, {"$val": "24 12 31 23 59 58"})
            == "2024:12:31 23:59:58"
        )
        assert evaluate_program(array_ref_program, {"$val": "red, green, blue"}) == (
            ArrayReferenceValue(["red", "green", "blue"])
        )
        assert (
            evaluate_program(
                dereference_program,
                {"$val": ScalarReferenceValue("payload")},
            )
            == "payload"
        )
        guarded_add_result = evaluate_program(guarded_add_program, {"$val": -1})
        assert isinstance(guarded_add_result, int | float)
        assert not isinstance(guarded_add_result, bool)
        assert math.isclose(guarded_add_result, 429.4967295)
        assert evaluate_program(guarded_add_program, {"$val": 20}) == 0.000002
        assert (
            evaluate_program(
                chunked_program, {"$val": "0 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15"}
            )
            == "00.01.02.03.04.05.06.07 08.09.0a.0b.0c.0d.0e.0f"
        )
        assert (
            evaluate_program(tuple_split_program, {"$val": "2024 1234"}) == "07e8:04:d2"
        )
        assert (
            evaluate_program(local_array_slice_program, {"$val": "10 11 12 13"})
            == "a 0c 0d"
        )
        assert (
            evaluate_program(
                slice_transform_program,
                {"$val": "1 2 16384 4 5 32768 7 8 49152"},
            )
            == "1 2 1 4 5 2 7 8 3"
        )
        assert evaluate_program(
            foreach_block_transform_program, {"$val": "1 2 0 4"}
        ) == ("2048 1024 0 512")
        assert evaluate_program(
            signed_word_list_program, {"$val": "1 32768 65535"}
        ) == ("1 -32768 -1")
        assert evaluate_program(focus_program, {"$val": "0 4"}) == "Off"
        assert evaluate_program(focus_program, {"$val": "1 1"}) == "On (Full strength)"
        assert evaluate_program(focus_program, {"$val": "1 4"}) == "On (1/4 strength)"

    def test_compile_safe_expression_handles_condition_and_return_statement(
        self,
    ) -> None:
        program = compile_safe_expression(
            r'$val == 0xff and return "Variable"; return (($val & 0x7f) + 1);'
        )

        assert program is not None
        assert evaluate_program(program, {"$val": 0xFF}) == "Variable"
        assert evaluate_program(program, {"$val": 0x07}) == 8

    def test_compile_safe_expression_handles_current_item_regex_statement_pipeline(
        self,
    ) -> None:
        program = compile_safe_expression(
            r"$_=$val; /^[^\0-\x1f\x7f-\xff]+$/ ? $_ : undef"
        )

        assert program is not None
        assert evaluate_program(program, {"$val": "ASCII text"}) == "ASCII text"
        assert evaluate_program(program, {"$val": "bad\x00text"}) is None
        assert evaluate_program(program, {"$val": "\xff"}) is None

    def test_compile_safe_expression_handles_truthy_not_guards(self) -> None:
        program = compile_safe_expression(
            """
            my @v = split ' ', $val;
            return 'n/a' if $v[0] == 65535 or not $v[1] or not $v[3];
            sprintf "%.2g %.2g", $v[0]/$v[1], $v[2]/$v[3];
            """
        )

        assert program is not None
        assert evaluate_program(program, {"$val": "10 2 9 3"}) == "5 3"
        assert evaluate_program(program, {"$val": "65535 2 9 3"}) == "n/a"
        assert evaluate_program(program, {"$val": "10 0 9 3"}) == "n/a"
        assert evaluate_program(program, {"$val": "10 2 9 0"}) == "n/a"

    def test_compile_safe_expression_handles_local_scalar_postfix_while_mutation(
        self,
    ) -> None:
        program = compile_safe_expression(
            """
            my $d = ($val & 0xffc00) >> 10;
            $d += 0x40 while $d < 100;
            return $d*100;
            """
        )

        assert program is not None
        assert evaluate_program(program, {"$val": 0}) == 12800
        assert evaluate_program(program, {"$val": 100 << 10}) == 10000

    def test_compile_safe_expression_handles_tofloat_statement_and_unless_guard(
        self,
    ) -> None:
        program = compile_safe_expression(
            """
            ToFloat(@val);
            return undef unless $val[2] and $val[2] == 3 and $val[0] and $val[1];
            return $val[1] / $val[0];
            """
        )
        cfa_program = compile_safe_expression(
            """
            my @a = split / /, $val[0];
            my @b = split / /, $val[1];
            return '?' unless @a==2 and @b==$a[0]*$a[1];
            return "$a[0] $a[1] @b";
            """
        )

        assert program is not None
        assert cfa_program is not None
        assert evaluate_program(program, {"$val": ["2.5 mm", "10 mm", "3"]}) == 4
        assert evaluate_program(program, {"$val": ["2.5 mm", "10 mm", "2"]}) is None
        assert (
            evaluate_program(cfa_program, {"$val": ["2 2", "0 1 1 2"]}) == "2 2 0 1 1 2"
        )
        assert evaluate_program(cfa_program, {"$val": ["2 2", "0 1"]}) == "?"

    def test_compile_safe_expression_handles_foreach_conditional_return_pipeline(
        self,
    ) -> None:
        program = compile_safe_expression(
            """
            foreach (0,2) {
                next unless defined $val[$_] and IsFloat($val[$_]) and defined $val[$_+1];
                return $val[$_+1] ? -abs($val[$_]) : $val[$_];
            }
            return undef;
            """
        )

        assert program is not None
        assert evaluate_program(program, {"$val": [12.5, 0]}) == 12.5
        assert evaluate_program(program, {"$val": [12.5, 1]}) == -12.5
        assert evaluate_program(program, {"$val": [None, None, 99.5, 1]}) == -99.5
        assert evaluate_program(program, {"$val": [None, None]}) is None

    def test_compile_safe_expression_handles_local_scalar_append_and_guarded_return(
        self,
    ) -> None:
        fov_program = compile_safe_expression(
            """
            my @v = split(' ',$val);
            my $str = sprintf("%.1f deg", $v[0]);
            $str .= sprintf(" (%.2f m)", $v[1]) if $v[1];
            return $str;
            """
        )
        return_if_program = compile_safe_expression(
            """
            return $val[0] if $val[0];
            return undef unless $val[1] and $val[2];
            return $val[1] * $val[2] / 100;
            """
        )
        infix_return_program = compile_safe_expression(
            """
            my @v = split ' ', $val;
            $v[1] or return sprintf("inf (%.2f m - inf)", $v[0]);
            return $v[1] - $v[0];
            """
        )

        assert fov_program is not None
        assert return_if_program is not None
        assert infix_return_program is not None
        assert (
            evaluate_program(fov_program, {"$val": "45.25 12.5"})
            == "45.2 deg (12.50 m)"
        )
        assert evaluate_program(fov_program, {"$val": "45.25 0"}) == "45.2 deg"
        assert evaluate_program(return_if_program, {"$val": [8, 4, 25]}) == 8
        assert evaluate_program(return_if_program, {"$val": [0, 4, 25]}) == 1
        assert evaluate_program(return_if_program, {"$val": [0, 0, 25]}) is None
        assert evaluate_program(infix_return_program, {"$val": "12.5 20"}) == 7.5
        assert (
            evaluate_program(infix_return_program, {"$val": "12.5 0"})
            == "inf (12.50 m - inf)"
        )

    def test_compile_safe_expression_handles_tuple_scalars_and_numeric_assignment_guards(
        self,
    ) -> None:
        program = compile_safe_expression(
            """
            my ($d, $f) = ($val[3], $val[0]);
            $d += $f / 2 if $d > 0;
            return sprintf("%.4f", atan2($d, $f));
            """
        )

        assert program is not None
        assert evaluate_program(program, {"$val": [10, 0, 0, 20]}) == "1.1903"
        assert evaluate_program(program, {"$val": [10, 0, 0, 0]}) == "0.0000"

    def test_compile_safe_expression_handles_pairwise_indexed_array_transform(
        self,
    ) -> None:
        program = compile_safe_expression(
            """
            my @a = split ' ', $val[0];
            my @b = split ' ', $val[1];
            $a[$_] -= $b[$_] foreach 0..$#a;
            return "@a";
            """
        )

        assert program is not None
        assert evaluate_program(program, {"$val": ["10 20 30", "1 2 3"]}) == "9 18 27"

    def test_parse_safe_expression_handles_constrained_require_prefix_as_noop_statement(
        self,
    ) -> None:
        ast = parse_safe_expression(
            "require My::App::Helper; My::App::Helper::ConvertDate($val)"
        )

        assert isinstance(ast, StatementProgram)
        assert isinstance(ast.statements[0], RequiredModule)
        assert isinstance(ast.expression, FunctionCall)
        assert ast.expression.name == "My::App::Helper::ConvertDate"

    def test_compile_safe_expression_handles_return_wrappers_and_single_quoted_strings(
        self,
    ) -> None:
        return_program = compile_safe_expression("return uc $val;")
        single_quoted_program = compile_safe_expression("split ' ', $val")

        assert return_program is not None
        assert single_quoted_program is not None
        assert evaluate_program(return_program, {"$val": "abc"}) == "ABC"
        assert evaluate_program(single_quoted_program, {"$val": "a b"}) == ["a", "b"]

    def test_compile_safe_expression_handles_local_array_numeric_context(self) -> None:
        program = compile_safe_expression(
            'my @v=split(" ",$val); @v == 2 ? $v[0] + $v[1] : $val'
        )

        assert program is not None
        assert evaluate_program(program, {"$val": "12 30"}) == 42
        assert evaluate_program(program, {"$val": "12 30 5"}) == "12 30 5"

    def test_compile_safe_expression_handles_sprintf_scalar(self) -> None:
        program = compile_safe_expression('sprintf("%.1f",$val)')

        assert program is not None
        assert evaluate_program(program, {"$val": 1.25}) == "1.2"

    def test_compile_safe_expression_handles_bareword_function_calls(self) -> None:
        length_program = compile_safe_expression("length $val")
        int_program = compile_safe_expression("int $val")
        sprintf_program = compile_safe_expression('sprintf "%g", $val')
        to_float_program = compile_safe_expression("ToFloat($val) / 100")

        assert length_program is not None
        assert int_program is not None
        assert sprintf_program is not None
        assert to_float_program is not None
        assert evaluate_program(length_program, {"$val": ""}) == 0
        assert evaluate_program(length_program, {"$val": "abc"}) == 3
        assert evaluate_program(int_program, {"$val": 12.8}) == 12
        assert evaluate_program(sprintf_program, {"$val": 1.25}) == "1.25"
        assert evaluate_program(to_float_program, {"$val": "125 mm"}) == 1.25

    def test_compile_safe_expression_handles_direct_index(self) -> None:
        program = compile_safe_expression("$val[2]")

        assert program is not None
        assert evaluate_program(program, {"$val": [1, 2, "three"]}) == "three"

    def test_compile_safe_expression_handles_scalar_binary_arithmetic(self) -> None:
        divide_program = compile_safe_expression("$val / 100")
        multiply_program = compile_safe_expression("$val * 3.6")
        add_program = compile_safe_expression("$val + 128")
        subtract_program = compile_safe_expression("$val - -1900")

        assert divide_program is not None
        assert multiply_program is not None
        assert add_program is not None
        assert subtract_program is not None
        assert evaluate_program(divide_program, {"$val": 250}) == 2.5
        assert evaluate_program(multiply_program, {"$val": 10}) == 36
        assert evaluate_program(add_program, {"$val": 2}) == 130
        assert evaluate_program(subtract_program, {"$val": 26}) == 1926

    def test_compile_safe_expression_handles_scalar_multiply_offset_arithmetic(
        self,
    ) -> None:
        program = compile_safe_expression("$val * 1.8 + 32")

        assert program is not None
        assert evaluate_program(program, {"$val": 20}) == 68

    def test_compile_safe_expression_handles_unary_numeric_functions(self) -> None:
        int_program = compile_safe_expression("int($val)")
        log_program = compile_safe_expression("log($val) / log(2)")
        exp_program = compile_safe_expression("exp($val)")
        sqrt_program = compile_safe_expression("sqrt($val)")

        assert int_program is not None
        assert log_program is not None
        assert exp_program is not None
        assert sqrt_program is not None
        assert evaluate_program(int_program, {"$val": 12.8}) == 12
        assert evaluate_program(log_program, {"$val": 8}) == 3
        assert evaluate_program(exp_program, {"$val": 0}) == 1
        assert evaluate_program(sqrt_program, {"$val": 9}) == 3

    def test_compile_safe_expression_handles_numeric_comparison_ternaries(self) -> None:
        sentinel_program = compile_safe_expression("$val == 65535 ? undef : $val")
        positive_program = compile_safe_expression("$val > 0 ? log($val) / log(2) : 0")
        wrap_program = compile_safe_expression("$val < 0 ? $val + 256 : $val")

        assert sentinel_program is not None
        assert positive_program is not None
        assert wrap_program is not None
        assert evaluate_program(sentinel_program, {"$val": 65535}) is None
        assert evaluate_program(sentinel_program, {"$val": 12}) == 12
        assert evaluate_program(positive_program, {"$val": 8}) == 3
        assert evaluate_program(positive_program, {"$val": 0}) == 0
        assert evaluate_program(wrap_program, {"$val": -2}) == 254
        assert evaluate_program(wrap_program, {"$val": 2}) == 2

    def test_compile_safe_expression_handles_string_comparison_ternaries(self) -> None:
        program = compile_safe_expression('$val eq "n/a" ? 255 : $val')
        order_program = compile_safe_expression('$val lt "m" ? "early" : "late"')
        regex_program = compile_safe_expression('$val =~ /^SANYO/i ? "yes" : "no"')
        regex_not_program = compile_safe_expression('$val !~ /EOS/ ? "compact" : "eos"')
        indexed_regex_program = compile_safe_expression(
            "$val[1] =~ /^S/i ? -$val[0] : $val[0]"
        )

        assert program is not None
        assert order_program is not None
        assert regex_program is not None
        assert regex_not_program is not None
        assert indexed_regex_program is not None
        assert evaluate_program(program, {"$val": "n/a"}) == 255
        assert evaluate_program(program, {"$val": "42"}) == "42"
        assert evaluate_program(order_program, {"$val": "alpha"}) == "early"
        assert evaluate_program(order_program, {"$val": "zulu"}) == "late"
        assert evaluate_program(regex_program, {"$val": "sanyo"}) == "yes"
        assert evaluate_program(regex_program, {"$val": "sony"}) == "no"
        assert evaluate_program(regex_not_program, {"$val": "PowerShot"}) == "compact"
        assert evaluate_program(regex_not_program, {"$val": "EOS R5"}) == "eos"
        assert (
            evaluate_program(indexed_regex_program, {"$val": [12.5, "South"]}) == -12.5
        )
        assert (
            evaluate_program(indexed_regex_program, {"$val": [12.5, "North"]}) == 12.5
        )

    def test_compile_safe_expression_handles_val_interpolated_strings(self) -> None:
        ast = parse_safe_expression('"+$val"')
        program = compile_safe_expression('$val > 655.345 ? "inf" : "$val m"')
        indexed_program = compile_safe_expression('"$val[0]x$val[1]"')
        prt_program = compile_safe_expression('"$prt[0], $prt[1]"')
        local_scalar_program = compile_safe_expression(
            'my $sign = "Signed"; "8 Bits, $sign"'
        )

        assert isinstance(ast, ValInterpolatedString)
        assert program is not None
        assert indexed_program is not None
        assert prt_program is not None
        assert local_scalar_program is not None
        assert evaluate_program(program, {"$val": 700}) == "inf"
        assert evaluate_program(program, {"$val": 12}) == "12 m"
        assert evaluate_program(indexed_program, {"$val": [640, 480]}) == "640x480"
        assert (
            evaluate_program(prt_program, {"$prt": ["40 deg", "30 deg"]})
            == "40 deg, 30 deg"
        )
        assert (
            evaluate_program(local_scalar_program, {"$val": None}) == "8 Bits, Signed"
        )

    def test_compile_safe_expression_rejects_unsupported_interpolated_perl_strings(
        self,
    ) -> None:
        assert compile_safe_expression('"$value"') is None
        assert compile_safe_expression('"$val::"') is None

    def test_compile_safe_expression_interpolates_nested_subscripts(self) -> None:
        program = compile_safe_expression('"$val[$val[0]]"')

        assert program is not None
        assert evaluate_program(program, {"$val": [1, "nested"]}) == "nested"

    def test_compile_safe_expression_handles_jpeg2000_image_header_bits(self) -> None:
        program = compile_safe_expression(
            """
            $val == 0xff and return 'Variable';
            my $sign = ($val & 0x80) ? 'Signed' : 'Unsigned';
            return (($val & 0x7f) + 1) . " Bits, $sign";
            """
        )

        assert program is not None
        assert evaluate_program(program, {"$val": 0xFF}) == "Variable"
        assert evaluate_program(program, {"$val": 0x87}) == "8 Bits, Signed"
        assert evaluate_program(program, {"$val": 0x07}) == "8 Bits, Unsigned"

    def test_compile_safe_expression_handles_mid_program_require_noop(self) -> None:
        program = compile_safe_expression(
            """
            return undef unless $val;
            require My::App::Helper;
            return $val;
            """
        )

        assert program is not None
        assert evaluate_program(program, {"$val": 0}) is None
        assert evaluate_program(program, {"$val": 12}) == 12

    def test_compile_safe_expression_handles_index_value_ternary(self) -> None:
        program = compile_safe_expression("$val[0] ? $val[0] : undef")

        assert program is not None
        assert evaluate_program(program, {"$val": [5]}) == 5
        assert evaluate_program(program, {"$val": [0]}) is None

    def test_compile_safe_expression_handles_index_ratio_ternary_without_eager_division(
        self,
    ) -> None:
        program = compile_safe_expression("$val[1] ? $val[0] / $val[1] : undef")

        assert program is not None
        assert evaluate_program(program, {"$val": [10, 2]}) == 5
        assert evaluate_program(program, {"$val": [10, 0]}) is None

    def test_compile_safe_expression_handles_index_and_ratio_ternary(self) -> None:
        program = compile_safe_expression(
            "($val[0] and $val[1]) ? $val[1] / $val[0] : undef"
        )

        assert program is not None
        assert evaluate_program(program, {"$val": [2, 10]}) == 5
        assert evaluate_program(program, {"$val": [0, 10]}) is None
        assert evaluate_program(program, {"$val": [2, 0]}) is None

    def test_compile_safe_expression_handles_lazy_truthy_or_values(self) -> None:
        scalar_program = compile_safe_expression('$val || "inf"')
        undef_program = compile_safe_expression("$val or undef")
        index_program = compile_safe_expression("$val[0] || $val[1]")
        comparison_program = compile_safe_expression(
            "($val[0]==3 or $val[0]==4 or $val[0]==6) ? 1 : 0"
        )

        assert scalar_program is not None
        assert undef_program is not None
        assert index_program is not None
        assert comparison_program is not None
        assert evaluate_program(scalar_program, {"$val": 12}) == 12
        assert evaluate_program(scalar_program, {"$val": 0}) == "inf"
        assert evaluate_program(undef_program, {"$val": "0"}) is None
        assert evaluate_program(undef_program, {"$val": "value"}) == "value"
        assert evaluate_program(index_program, {"$val": [0, 9]}) == 9
        assert evaluate_program(index_program, {"$val": [8, 9]}) == 8
        assert evaluate_program(comparison_program, {"$val": [3]}) == 1
        assert evaluate_program(comparison_program, {"$val": [5]}) == 0

    def test_compile_safe_expression_handles_string_concat(self) -> None:
        null_suffix_program = compile_safe_expression(r'$val . "\0"')
        formatted_suffix_program = compile_safe_expression(
            'sprintf("%.2f s",$val) . ($val > 254.5/60 ? " or longer" : "")'
        )

        assert null_suffix_program is not None
        assert formatted_suffix_program is not None
        assert evaluate_program(null_suffix_program, {"$val": "abc"}) == "abc\0"
        assert (
            evaluate_program(formatted_suffix_program, {"$val": 5})
            == "5.00 s or longer"
        )
        assert evaluate_program(formatted_suffix_program, {"$val": 1}) == "1.00 s"

    def test_compile_safe_expression_handles_bitwise_and_multi_arg_sprintf(
        self,
    ) -> None:
        flag_program = compile_safe_expression("$val[0]&(1<<14)? 1 : 0")
        version_program = compile_safe_expression(
            'sprintf("%x-%.5d",$val>>16,$val&0xffff)'
        )
        concat_program = compile_safe_expression('($val >> 8) . " " . ($val & 0xff)')
        modulo_program = compile_safe_expression("$val % 3")
        repeated_template_program = compile_safe_expression(
            'sprintf("%.2X"." %.2X"x2, @raw)'
        )
        commented_trailing_comma_program = compile_safe_expression(
            """
            sprintf('%.4d:%.2d:%.2d',
                ($val >> 9)  + 1980, # year
                ($val >> 5)  & 0x0f, # month
                 $val        & 0x1f, # day
            );
            """
        )

        assert flag_program is not None
        assert version_program is not None
        assert concat_program is not None
        assert modulo_program is not None
        assert repeated_template_program is not None
        assert commented_trailing_comma_program is not None
        assert evaluate_program(flag_program, {"$val": [1 << 14]}) == 1
        assert evaluate_program(flag_program, {"$val": [0]}) == 0
        assert evaluate_program(version_program, {"$val": 0x12340005}) == "1234-00005"
        assert evaluate_program(concat_program, {"$val": 0x1234}) == "18 52"
        assert evaluate_program(modulo_program, {"$val": 14}) == 2
        assert (
            evaluate_program(repeated_template_program, {"@raw": [1, 2, 255]})
            == "01 02 FF"
        )
        assert (
            evaluate_program(commented_trailing_comma_program, {"$val": 0x5621})
            == "2023:01:01"
        )

    def test_compile_safe_expression_handles_unary_scalar_functions(self) -> None:
        length_program = compile_safe_expression("length($val) ? $val : undef")
        abs_program = compile_safe_expression("$val ? abs($val) : undef")
        chr_program = compile_safe_expression("chr($val & 0xff)")
        lower_program = compile_safe_expression('lc($val) eq "bulb" ? 0 : $val')
        upper_program = compile_safe_expression("uc($val)")
        ucfirst_program = compile_safe_expression("ucfirst(lc($val))")
        hex_program = compile_safe_expression("hex($val)")
        oct_program = compile_safe_expression("oct($val & 07777)")
        ord_program = compile_safe_expression("ord($val)")
        group_lookup_program = compile_safe_expression(
            "eval { getgrgid($val) } || $val"
        )
        user_lookup_program = compile_safe_expression("eval { getpwuid($val) } || $val")
        is_int_program = compile_safe_expression('IsInt($val) ? "$val C" : $val')
        is_float_program = compile_safe_expression(
            "IsFloat($val) && abs($val)<100 ? 1 : 0"
        )

        assert length_program is not None
        assert abs_program is not None
        assert chr_program is not None
        assert lower_program is not None
        assert upper_program is not None
        assert ucfirst_program is not None
        assert hex_program is not None
        assert oct_program is not None
        assert ord_program is not None
        assert group_lookup_program is not None
        assert user_lookup_program is not None
        assert is_int_program is not None
        assert is_float_program is not None
        assert evaluate_program(length_program, {"$val": "text"}) == "text"
        assert evaluate_program(length_program, {"$val": ""}) is None
        assert evaluate_program(abs_program, {"$val": -12}) == 12
        assert evaluate_program(abs_program, {"$val": 0}) is None
        assert evaluate_program(chr_program, {"$val": 0x41}) == "A"
        assert evaluate_program(lower_program, {"$val": "Bulb"}) == 0
        assert evaluate_program(lower_program, {"$val": "1/2"}) == "1/2"
        assert evaluate_program(upper_program, {"$val": "neutral"}) == "NEUTRAL"
        assert evaluate_program(ucfirst_program, {"$val": "sAMSUNG"}) == "Samsung"
        assert evaluate_program(hex_program, {"$val": "0f"}) == 15
        assert evaluate_program(oct_program, {"$val": "0777"}) == 0o777
        assert evaluate_program(ord_program, {"$val": "ABC"}) == 65
        assert (
            evaluate_program(group_lookup_program, {"$val": 2_147_483_647})
            == 2_147_483_647
        )
        assert (
            evaluate_program(user_lookup_program, {"$val": os.getuid()}) != os.getuid()
        )
        assert evaluate_program(is_int_program, {"$val": 12}) == "12 C"
        assert evaluate_program(is_int_program, {"$val": "12.5"}) == "12.5"
        assert evaluate_program(is_float_program, {"$val": "12,5"}) == 1
        assert evaluate_program(is_float_program, {"$val": "120"}) == 0
        assert evaluate_program(is_float_program, {"$val": "12 px"}) == 0

    def test_compile_safe_expression_handles_input_substitution_statements(
        self,
    ) -> None:
        decimal_truncation_program = compile_safe_expression(
            '$val=~s/\\.\\d+$//; IsInt($val) ? sprintf("%x",$val) : $val'
        )
        global_spacing_program = compile_safe_expression('$val=~s/ /x/g; "$val um"')
        current_item_substitution_program = compile_safe_expression(
            r"$_=$val;s/(\d+)(\d{4})/$1-$2/;$_"
        )
        current_item_comma_substitution_program = compile_safe_expression(
            r"$_=$val,s/(\d+)(\d{4})/$1-$2/,$_"
        )
        integer_ip_program = compile_safe_expression(
            'IsInt($val) ? join(".",unpack("C*", pack "N", $val)) : $val'
        )

        assert decimal_truncation_program is not None
        assert global_spacing_program is not None
        assert current_item_substitution_program is not None
        assert current_item_comma_substitution_program is not None
        assert integer_ip_program is not None
        assert evaluate_program(decimal_truncation_program, {"$val": "255.75"}) == "ff"
        assert evaluate_program(decimal_truncation_program, {"$val": "abc.75"}) == "abc"
        assert evaluate_program(global_spacing_program, {"$val": "1 2 3"}) == "1x2x3 um"
        assert (
            evaluate_program(current_item_substitution_program, {"$val": "1234567"})
            == "123-4567"
        )
        assert (
            evaluate_program(
                current_item_comma_substitution_program, {"$val": "7654321"}
            )
            == "765-4321"
        )
        assert evaluate_program(integer_ip_program, {"$val": 0x01020304}) == "1.2.3.4"
        assert evaluate_program(integer_ip_program, {"$val": "address"}) == "address"

    def test_compile_safe_expression_handles_power_and_unary_numeric_signs(
        self,
    ) -> None:
        half_stop_program = compile_safe_expression("2 ** ($val / 2)")
        negative_ev_program = compile_safe_expression(
            "abs($val)<100 ? 2**(-$val/6) : 0"
        )
        sqrt_power_program = compile_safe_expression("sqrt(2) ** $val")

        assert half_stop_program is not None
        assert negative_ev_program is not None
        assert sqrt_power_program is not None
        assert evaluate_program(half_stop_program, {"$val": 4}) == 4
        assert evaluate_program(negative_ev_program, {"$val": 6}) == 0.5
        assert evaluate_program(negative_ev_program, {"$val": 100}) == 0
        sqrt_power_result = evaluate_program(sqrt_power_program, {"$val": 2})
        assert isinstance(sqrt_power_result, (int, float))
        assert math.isclose(sqrt_power_result, 2, rel_tol=1e-12, abs_tol=1e-12)

    def test_compile_safe_expression_handles_defined_and_dynamic_val_indexes(
        self,
    ) -> None:
        defined_program = compile_safe_expression("defined($val[0]) ? $val[0] : 0")
        fallback_index_program = compile_safe_expression("$val[($val[0] || 0) + 2]")

        assert defined_program is not None
        assert fallback_index_program is not None
        assert evaluate_program(defined_program, {"$val": [None]}) == 0
        assert evaluate_program(defined_program, {"$val": [7]}) == 7
        assert (
            evaluate_program(fallback_index_program, {"$val": [0, "a", "zero"]})
            == "zero"
        )
        assert (
            evaluate_program(fallback_index_program, {"$val": [1, "a", "zero", "one"]})
            == "one"
        )

    def test_compile_safe_expression_handles_prt_pseudo_input_references(self) -> None:
        direct_program = compile_safe_expression("$prt[0]")
        ternary_program = compile_safe_expression("$val[0] ? $prt[0] : $prt[1]")
        dynamic_program = compile_safe_expression("$prt[$val[0]]")

        assert direct_program is not None
        assert ternary_program is not None
        assert dynamic_program is not None
        assert evaluate_program(direct_program, {"$prt": ["enabled"]}) == "enabled"
        assert (
            evaluate_program(
                ternary_program,
                {"$val": [1], "$prt": ["first", "second"]},
            )
            == "first"
        )
        assert (
            evaluate_program(
                ternary_program,
                {"$val": [0], "$prt": ["first", "second"]},
            )
            == "second"
        )
        assert (
            evaluate_program(
                dynamic_program,
                {"$val": [1], "$prt": ["zero", "one"]},
            )
            == "one"
        )

    def test_compile_safe_expression_handles_typed_self_context_reads(self) -> None:
        margin_program = compile_safe_expression("$val - $$self{LeftMargin} + 1")
        value_pointer_condition_program = compile_safe_expression("$$valPt =~ /x/")
        format_condition_program = compile_safe_expression('$format eq "undef"')
        count_condition_program = compile_safe_expression("$count > 1")

        assert margin_program is not None
        assert value_pointer_condition_program is not None
        assert format_condition_program is not None
        assert count_condition_program is not None
        assert (
            evaluate_program(margin_program, {"$val": 10, "$$self{LeftMargin}": 3}) == 8
        )
        assert (
            evaluate_program(value_pointer_condition_program, {"$valPt": "x"}) is True
        )
        assert (
            evaluate_program(value_pointer_condition_program, {"$valPt": "y"}) is False
        )
        assert evaluate_program(format_condition_program, {"$format": "undef"}) is True
        assert (
            evaluate_program(format_condition_program, {"$format": "int16u"}) is False
        )
        assert evaluate_program(count_condition_program, {"$count": 2}) is True
        assert evaluate_program(count_condition_program, {"$count": 1}) is False

    def test_compile_safe_expression_handles_typed_runtime_context_assignments(
        self,
    ) -> None:
        self_assignment_program = compile_safe_expression(
            "$$self{Compression} = $val; $$self{Compression}"
        )
        self_assignment_expression_program = compile_safe_expression(
            "return $$self{DNGVersion} = $val;"
        )
        guarded_self_assignment_program = compile_safe_expression(
            '$val eq "SBA" and $$self{HasSBA} = 1; $$self{HasSBA} || 0'
        )
        postfix_self_assignment_program = compile_safe_expression(
            '$$self{MinoltaPRD} = 1 if $$self{FILE_TYPE} eq "MRW"; $$self{MinoltaPRD} || 0'
        )
        nested_self_context_program = compile_safe_expression(
            "$$self{OPTIONS}{Unknown} ? $val : undef"
        )
        dynamic_self_assignment_program = compile_safe_expression(
            "$$self{TrackTypes}{$val} = 1; $$self{TrackType} = $val; $$self{TrackType}"
        )
        dynamic_indexed_self_assignment_program = compile_safe_expression(
            "$$self{RIFFStreamCodec}[$$self{RIFFStreamNum}-1] = $val; "
            "$$self{RIFFStreamCodec}[$$self{RIFFStreamNum}-1]"
        )
        dynamic_self_readback_program = compile_safe_expression(
            "$$self{TrackTypes}{$val} = 1; $$self{TrackTypes}{$val}"
        )
        single_tuple_context_program = compile_safe_expression(
            "my ($v) = split ' ', $val; $$self{FujiLayout} = $v & 0x80 ? 1 : 0; return $val;"
        )
        self_context_scalar_reference_program = compile_safe_expression(
            "my $copy = \\$$self{PaintImage}; \\$copy"
        )
        direct_context_scalar_reference_program = compile_safe_expression(
            "\\$$self{PaintImage}"
        )

        assert self_assignment_program is not None
        assert self_assignment_expression_program is not None
        assert guarded_self_assignment_program is not None
        assert postfix_self_assignment_program is not None
        assert nested_self_context_program is not None
        assert dynamic_self_assignment_program is not None
        assert dynamic_indexed_self_assignment_program is not None
        assert dynamic_self_readback_program is not None
        assert single_tuple_context_program is not None
        assert self_context_scalar_reference_program is not None
        assert direct_context_scalar_reference_program is not None
        assert evaluate_program(self_assignment_program, {"$val": 7}) == 7
        self_assignment_result = evaluate_program_with_effects(
            self_assignment_program,
            {"$val": 7},
        )
        assert self_assignment_result.value == 7
        assert len(self_assignment_result.context_updates) == 1
        assert self_assignment_result.context_updates[0].namespace == "$$self"
        assert self_assignment_result.context_updates[0].path == ["Compression"]
        assert self_assignment_result.context_updates[0].value == 7
        assert evaluate_program(
            self_assignment_expression_program, {"$val": "1 4 0 0"}
        ) == ("1 4 0 0")
        assert evaluate_program(guarded_self_assignment_program, {"$val": "SBA"}) == 1
        guarded_skip_result = evaluate_program_with_effects(
            guarded_self_assignment_program,
            {"$val": "ABC"},
        )
        assert guarded_skip_result.value == 0
        assert guarded_skip_result.context_updates == []
        assert (
            evaluate_program(
                postfix_self_assignment_program, {"$$self{FILE_TYPE}": "MRW"}
            )
            == 1
        )
        assert (
            evaluate_program(
                postfix_self_assignment_program, {"$$self{FILE_TYPE}": "TIFF"}
            )
            == 0
        )
        assert (
            evaluate_program(
                nested_self_context_program,
                {"$val": "visible", "$$self{OPTIONS}{Unknown}": True},
            )
            == "visible"
        )
        assert (
            evaluate_program(
                nested_self_context_program,
                {"$val": "hidden", "$$self{OPTIONS}{Unknown}": False},
            )
            is None
        )
        assert (
            evaluate_program(dynamic_self_assignment_program, {"$val": "video"})
            == "video"
        )
        assert (
            evaluate_program(
                dynamic_indexed_self_assignment_program,
                {"$val": "avc1", "$$self{RIFFStreamNum}": 2},
            )
            == "avc1"
        )
        assert evaluate_program(dynamic_self_readback_program, {"$val": "video"}) == 1
        single_tuple_result = evaluate_program_with_effects(
            single_tuple_context_program,
            {"$val": "128 extra"},
        )
        assert single_tuple_result.value == "128 extra"
        assert single_tuple_result.context_updates[0].namespace == "$$self"
        assert single_tuple_result.context_updates[0].path == ["FujiLayout"]
        assert single_tuple_result.context_updates[0].value == 1
        dynamic_assignment_result = evaluate_program_with_effects(
            dynamic_self_assignment_program,
            {"$val": "video"},
        )
        assert dynamic_assignment_result.value == "video"
        assert len(dynamic_assignment_result.context_updates) == 2
        assert dynamic_assignment_result.context_updates[0].namespace == "$$self"
        assert dynamic_assignment_result.context_updates[0].path == [
            "TrackTypes",
            "video",
        ]
        assert dynamic_assignment_result.context_updates[0].value == 1
        assert dynamic_assignment_result.context_updates[1].namespace == "$$self"
        assert dynamic_assignment_result.context_updates[1].path == ["TrackType"]
        assert dynamic_assignment_result.context_updates[1].value == "video"
        dynamic_indexed_assignment_result = evaluate_program_with_effects(
            dynamic_indexed_self_assignment_program,
            {"$val": "avc1", "$$self{RIFFStreamNum}": 2},
        )
        assert dynamic_indexed_assignment_result.value == "avc1"
        assert len(dynamic_indexed_assignment_result.context_updates) == 1
        assert (
            dynamic_indexed_assignment_result.context_updates[0].namespace == "$$self"
        )
        assert dynamic_indexed_assignment_result.context_updates[0].path == [
            "RIFFStreamCodec",
            "1",
        ]
        assert dynamic_indexed_assignment_result.context_updates[0].value == "avc1"
        updated_inputs = apply_context_updates(
            {"$val": "video"},
            dynamic_assignment_result.context_updates,
        )
        assert updated_inputs["$$self{TrackTypes}{video}"] == 1
        assert updated_inputs["$$self{TrackType}"] == "video"
        indexed_updated_inputs = apply_context_updates(
            {"$val": "avc1", "$$self{RIFFStreamNum}": 2},
            dynamic_indexed_assignment_result.context_updates,
        )
        assert indexed_updated_inputs["$$self{RIFFStreamCodec}{1}"] == "avc1"
        assert evaluate_program(dynamic_self_readback_program, updated_inputs) == 1
        assert evaluate_program(
            direct_context_scalar_reference_program,
            {"$$self{PaintImage}": "paint-bytes"},
        ) == ScalarReferenceValue("paint-bytes")

    def test_compile_safe_expression_handles_split_substr_and_sprintf_flattening(
        self,
    ) -> None:
        substr_program = compile_safe_expression(
            "length($val) > 4 ? substr($val,4) : $val"
        )
        negative_length_program = compile_safe_expression("substr($val, 4, -1)")
        split_sprintf_program = compile_safe_expression(
            'sprintf("%.3f x %.3f mm", split(" ",$val))'
        )
        split_scalar_reference_program = compile_safe_expression('split("\\0",$$val,1)')

        assert substr_program is not None
        assert negative_length_program is not None
        assert split_sprintf_program is not None
        assert split_scalar_reference_program is not None
        assert evaluate_program(substr_program, {"$val": "abcdef"}) == "ef"
        assert evaluate_program(substr_program, {"$val": "abc"}) == "abc"
        assert evaluate_program(negative_length_program, {"$val": "abcdef"}) == "e"
        assert (
            evaluate_program(split_sprintf_program, {"$val": "1.25 2.5"})
            == "1.250 x 2.500 mm"
        )
        assert evaluate_program(
            split_scalar_reference_program,
            {"$val": ScalarReferenceValue("name\0payload")},
        ) == ["name\0payload"]

    def test_compile_safe_expression_returns_none_for_unsupported_expression(
        self,
    ) -> None:
        assert compile_safe_expression("My::App::UnknownHelper($val)") is None
