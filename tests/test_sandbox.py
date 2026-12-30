"""Resource limits, host access, and the promise about which exceptions escape."""

from __future__ import annotations

import contextlib
import os
import sys
import time

import pytest
from hypothesis import given
from hypothesis import strategies as st

from python_perl_tiny_vm import (
    ExecutionPolicy,
    ExpressionEngine,
    SafeExpressionCompileError,
    SafeExpressionError,
    SafeExpressionLimitError,
    SafeExpressionUnsupportedError,
    SafeExpressionVmError,
    compile_safe_expression,
    compile_safe_expression_or_raise,
    evaluate_program,
)
from python_perl_tiny_vm.vm.convert import EvaluateInputValue

SMALL = ExpressionEngine(
    policy=ExecutionPolicy(
        max_steps=10_000, max_string_length=10_000, max_list_length=1_000
    )
)


class TestLimits:
    @pytest.mark.parametrize(
        "source",
        [
            '"a" x 1_000_000_000_000',
            '"ab" x 9_999 . "c"',
            'my $s = "aa"; $s .= $s while 1; $s',
            'sprintf("%1000000000d", 1)',
            'sprintf("%.1000000000f", 1)',
            'sprintf("%*d", 1e18, 1)',
            'join("x" x 5000, 1, 2, 3, 4)',
            '"$val" . "b" x 9_999',
            'my $s = "a" x 5000; $s =~ s/a/bbb/g; $s',
            'pack("a1000000000", "x")',
            'pack("x1000000000")',
            "1..1_000_000_000_000",
            "my @a; $a[1_000_000_000] = 1",
            "my @a; push @a, 1 while 1",
            "my @a = (1, 2); @a = (@a, @a) while 1",
            "my $i = 0; $i += 1 while 1",
            "while (1) { }",
            "foreach (1..900) { foreach (1..900) { } }",
            "map { map { $_ } 1..900 } 1..900",
            'split(//, "ab" x 2000)',
            "my @a; $#a = 1_000_000_000",
            "unpack('(a0)1000000000', $val)",
            "unpack('((a0 X0)*)*', $val x 1000)",
            "pack('(a9)1000000000', $val)",
            "my $x = 1; pos($x) = 0 while $x =~ /1/g",
        ],
    )
    def test_runaway_programs_stop_promptly(self, source: str) -> None:
        started = time.monotonic()
        with pytest.raises(SafeExpressionLimitError):
            SMALL.evaluate(source, {"$val": "aaaa"})
        assert time.monotonic() - started < 2

    def test_perl_eval_cannot_swallow_a_limit(self) -> None:
        with pytest.raises(SafeExpressionLimitError):
            SMALL.evaluate("eval { while (1) { } } || 'escaped'", {})

    def test_default_policy_bounds_time(self) -> None:
        program = compile_safe_expression_or_raise('my $s = ""; $s .= "x" while 1; $s')
        started = time.monotonic()
        with pytest.raises(SafeExpressionLimitError):
            evaluate_program(program, {})
        assert time.monotonic() - started < 20

    def test_policy_rejects_nonsense(self) -> None:
        with pytest.raises(ValueError, match="max_steps"):
            ExecutionPolicy(max_steps=0)

    def test_oversized_and_deeply_nested_sources_are_refused(self) -> None:
        with pytest.raises(SafeExpressionCompileError, match="longer than"):
            compile_safe_expression_or_raise("1" * 70_000)
        with pytest.raises(SafeExpressionCompileError, match="nested too deeply"):
            compile_safe_expression_or_raise("+".join(["1"] * 20_000))
        assert SMALL.evaluate("(" * 20_000 + "1" + ")" * 20_000, {}) == 1


class TestHostAccess:
    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX accounts")
    def test_account_lookups_can_be_disabled(self) -> None:
        source = "eval { getpwuid($val) } || $val"
        program = compile_safe_expression_or_raise(source)
        inputs = {"$val": os.getuid()}

        assert evaluate_program(program, inputs) != os.getuid()
        closed = ExecutionPolicy(allow_host_lookups=False)
        assert evaluate_program(program, inputs, policy=closed) == os.getuid()

    @pytest.mark.parametrize(
        "source",
        [
            "system('id')",
            "`id`",
            "exec 'id'",
            "open(F, '/etc/passwd')",
            "<STDIN>",
            "eval $val",
            "do 'file.pl'",
            "unlink $val",
            "$ENV{HOME}",
            "print 'x'",
            "sub f { 1 }",
            "&f()",
            "*STDOUT",
            "__import__('os')",
            "$val->system('id')",
            "sprintf('%s', `id`)",
            "$val =~ /(?{ system('id') })/",
            "$val =~ s/x/system('id')/ee",
            '"${\\ system(1)}"',
            "'@{[ system(1) ]}' . \"@{[ system(1) ]}\"",
        ],
    )
    def test_host_facilities_do_not_compile(self, source: str) -> None:
        assert compile_safe_expression(source) is None


class TestErrorContract:
    def test_run_time_refusals_are_distinguishable(self) -> None:
        engine = ExpressionEngine()
        with pytest.raises(SafeExpressionUnsupportedError, match="Magical"):
            engine.evaluate("$val++; $val", {"$val": "az"})
        with pytest.raises(SafeExpressionUnsupportedError, match="Ranges of strings"):
            engine.evaluate("'a'..'e'", {})
        with pytest.raises(SafeExpressionUnsupportedError):
            engine.evaluate("eval { my @a = 'a'..'e'; 1 } || 1", {})
        for pattern in ("", "(?R)", r"\p{L}", "("):
            with pytest.raises(SafeExpressionUnsupportedError):
                engine.evaluate("eval { 'a' =~ /$val/ }; 1", {"$val": pattern})

    def test_eval_catches_ordinary_errors_and_keeps_side_effects(self) -> None:
        engine = ExpressionEngine()
        result = engine.run("eval { $$self{X} = 1; 1 / 0 } // 'recovered'", {})
        assert result.value == "recovered"
        assert [update.path for update in result.context_updates] == [["X"]]

    @given(
        source=st.lists(
            st.sampled_from(
                [
                    *"$@%&*()[]{}<>=~!|^+-./\\,;:?'\"#_ \nx0179abemsqty",
                    "$val",
                    "@a",
                    "$_",
                    "my ",
                    "=~",
                    "tr/",
                    "foreach ",
                    "map{",
                    "pack(",
                    "pos ",
                    "my %h",
                    "%h",
                    "$h{a}",
                    "@h{'a', 0}",
                    "$$r{a}[0]",
                    "@$r",
                    "%$r",
                    "my $r = ",
                    "push @$r, ",
                    "keys ",
                    "each ",
                    "delete ",
                    "exists ",
                    "undef ",
                    "sort {",
                    " ||= ",
                    "/g",
                ]
            ),
            max_size=25,
        ).map("".join),
        value=st.one_of(st.none(), st.integers(), st.floats(), st.text(max_size=8)),
    )
    def test_arbitrary_text_never_leaks_an_exception(
        self, source: str, value: str | int | float | None
    ) -> None:
        try:
            program = compile_safe_expression_or_raise(source)
            evaluate_program(program, {"$val": value}, policy=SMALL.policy)
        except SafeExpressionError:
            pass

    @given(
        operands=st.lists(
            st.sampled_from(
                [
                    "$val", "$val[0]", "@val", "$_", "$1", "1e400", "-1", "'ab'", '"$val"',
                    "undef", "(1, 2)", "\\$val", "qw(a b)", "9**9**9", "$$self{K}",
                ]
            ),
            min_size=2,
            max_size=2,
        ),
        template=st.sampled_from(
            [
                "{} + {}", "{} . {}", "{} x {}", "{} << {}", "{} & {}", "{} ** {}",
                "{} % {}", "{} / {}", "{} <=> {}", "{} .. {}", "substr({}, {})",
                "join({}, {})", "sprintf('%d%s%c%*x', {}, {})", "split(/,/, {}, {})",
                "chr({}) . ord({})", "hex({}) + oct({})", "log({}) + sqrt({})",
                "unpack('N*a*', {}) . {}", "pack('w0nNd', {}, {})", "pack('nNdH*', {}, {})",
                "map {{ {} }} {}", "my @a = {}; $a[{}] = 1; @a", "splice(@val, {}, {})",
                "{} =~ s/a/b/r . {}", "index({}, {})", "exp({}) . sin({})", "$val = {}; {}",
            ]
        ),
        value=st.one_of(
            st.none(),
            st.booleans(),
            st.integers(-(2**70), 2**70),
            st.floats(),
            st.text(max_size=5),
            st.lists(st.one_of(st.none(), st.floats(), st.text(max_size=3)), max_size=3),
        ),
    )  # fmt: skip
    def test_valid_programs_never_leak_an_exception(
        self,
        template: str,
        operands: list[str],
        value: str | int | float | None | list[str | float | None],
    ) -> None:
        program = compile_safe_expression(template.format(*operands))
        if program is None:
            return
        with contextlib.suppress(SafeExpressionVmError):
            evaluate_program(program, {"$val": value}, policy=SMALL.policy)

    @given(
        parts=st.lists(
            st.sampled_from(
                [
                    "$r", "$$r", "@$r", "%$r", "$$r{k}", "$$r[0]", "$$r{k}[1]{k}", "@$r{'k', 1}",
                    "@$r[0, -2]", "$#$r", "@{$$r{k}}", "$h{k}", "%h", "@a", "$a[-1]", "$val", "$val[0]",
                    "$$val{k}", "@$val", "\\%h", "\\@a", "\\$x", "\\$r", "$x", "[$r]", "{ k => $r }", "undef", "-1",
                    "$$self{K}", "$$self{K}{k}", "@{$$self{K}}",
                ]
            ),
            min_size=8,
            max_size=8,
        ),
        templates=st.lists(
            st.sampled_from(
                [
                    "{} = {}", "({}, {}) = ({}, {})", "{} .= {}", "{} ||= {}", "++{}", "push {}, {}",
                    "shift {}", "splice({}, {}, 1)", "delete {}", "exists {}", "keys {}", "each {}",
                    "undef {}", "foreach my $e ({}) {{ $e = {} }}", "map {{ $$_{{k}} = {} }} {}",
                    "sort {{ $a <=> $b }} {}", "{} =~ s/1/2/g", "foreach (1, 2) {{ {} = {} }}", "{} x {}",
                ]
            ),
            min_size=4,
            max_size=4,
        ),
        value=st.sampled_from([None, 0, "text", (1, (2,)), {"k": {"k": 1}}, [(1,), {"k": (2,)}]]),
    )  # fmt: skip
    def test_changing_data_never_leaks_an_exception(
        self, templates: list[str], parts: list[str], value: EvaluateInputValue
    ) -> None:
        lines = ["my ($r, $x, %h, @a)", *templates, "($r, $x, \\%h, \\@a)"]
        used = [
            line.format(*parts[i:], *parts) if i % 5 else line
            for i, line in enumerate(lines)
        ]
        with contextlib.suppress(SafeExpressionError):
            program = compile_safe_expression_or_raise("; ".join(used))
            evaluate_program(program, {"$val": value}, policy=SMALL.policy)


def test_bitwise_strings_are_refused_when_perl_would_depend_on_history() -> None:
    engine = ExpressionEngine()
    inputs = {"$val": "12 10"}
    prefix = "my ($a, $b) = split / /, $val; "
    assert engine.evaluate(prefix + "$a & $b", inputs) == "10"
    for expression in ("$a > 5 ? $a & $b : 0", "abs $a; ~$a", "$a ^= $b; $a"):
        with pytest.raises(SafeExpressionUnsupportedError, match="Add 0"):
            engine.evaluate(prefix + expression, inputs)
    assert engine.evaluate(prefix + "$a > 5 ? ($a + 0) & $b : 0", inputs) == 8


def test_incomplete_context_can_be_an_error() -> None:
    lenient = ExpressionEngine()
    strict = ExpressionEngine(policy=ExecutionPolicy(require_context=True))
    source = "$$self{Make} !~ /^Asahi/ ? 'modern' : 'old'"

    assert lenient.evaluate(source, {}) == "modern"
    with pytest.raises(
        SafeExpressionVmError, match=r"Missing VM input: \$\$self\{Make\}"
    ):
        strict.evaluate(source, {})
    assert strict.evaluate(source, {"$$self{Make}": None}) == "modern"
    assert strict.evaluate(source, {"$self": {"Make": "Asahi"}}) == "old"
    # A field the program may set is known to it, whether or not that branch ran.
    guarded = "$$self{Seen} = 1 if $val; $$self{Seen} || 0"
    assert strict.evaluate(guarded, {"$val": 0}) == 0
