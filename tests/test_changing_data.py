"""Hashes, arrays and references that a program changes, where Perl cannot be asked.

The answers themselves are in ``data/perl_corpus.txt``. Here is what concerns the caller:
inputs, results, updates of ``$self``, limits, and what is refused.
"""

from __future__ import annotations

import time

import pytest

from python_perl_tiny_vm import (
    ArrayReferenceValue,
    ExecutionPolicy,
    ExpressionEngine,
    ExternalScalar,
    ExternalValue,
    HashReferenceEntry,
    HashReferenceValue,
    SafeExpressionCompileError,
    SafeExpressionLimitError,
    SafeExpressionUnsupportedError,
    SafeExpressionVmError,
    ScalarReferenceValue,
)
from python_perl_tiny_vm.vm.convert import EvaluateInputValue

ENGINE = ExpressionEngine(variables=["_", "r"])
SMALL = ExpressionEngine(
    policy=ExecutionPolicy(
        max_steps=20_000, max_string_length=10_000, max_list_length=1_000
    )
)


def hash_of(**items: str | int) -> HashReferenceValue:
    return HashReferenceValue(
        tuple(HashReferenceEntry(*item) for item in items.items())
    )


class TestInputs:
    @pytest.mark.parametrize(
        ("source", "value"),
        [
            ("$$r{a} = 1", {"a": 0}),
            ("$$r{new}{b} = 1", {"a": 0}),
            ("$$r{list}[0] = 1", {"list": [0]}),
            ("push @{$$r{list}}, 1", {"list": [0]}),
            ("push @{$$r{new}}, 1", {"list": [0]}),
            ("delete $$r{a}", {"a": 0}),
            ("%$r = ()", {"a": 0}),
            ("@$r{'a', 'b'} = (1, 2)", {"a": 0}),
            ("@$r = (1, 2)", (3, 4)),
            ("$$r[0] = 1", (3, 4)),
            ("@$r[0, 1] = (1, 2)", (3, 4)),
            ("shift @$r", (3, 4)),
            ("$#$r = 0", (3, 4)),
            ("$_ = 1 foreach @$r", (3, 4)),
            ("my @x = map { s/3/4/; $_ } @$r", (3, 4)),
            ("$$_{x} = 1 foreach @$r", ({"a": 1},)),
            ("my $copy = $r; $$copy[0] = 1", (3, 4)),
            ("my %h = (r => $r); $h{r}[0] = 1", (3, 4)),
            ("my ($x) = @_; $$x[0] = 1", (3, 4)),
            ("eval { $$r[0] = 1 }; 1", (3, 4)),
            ("$$r = 1", ScalarReferenceValue(3)),
            ("$$r .= 'x'", ScalarReferenceValue(3)),
        ],
    )
    def test_data_of_the_caller_cannot_change_through_a_reference(
        self, source: str, value: EvaluateInputValue
    ) -> None:
        with pytest.raises(SafeExpressionUnsupportedError, match="data of its caller"):
            ENGINE.evaluate(source, {"$r": value, "@_": [value]})

    def test_reading_never_fills_in_data_of_the_caller(self) -> None:
        source = (
            "my $x = $$r{a}{b}; my @k = keys %$r; $_ && $$_{x} foreach @{$$r{l}}; @k"
        )
        given = HashReferenceValue(
            (HashReferenceEntry("l", ArrayReferenceValue([None])),)
        )
        assert ENGINE.evaluate(source, {"$r": given}) == ["l"]
        assert given.entries[0].value == ArrayReferenceValue([None])

    def test_variables_that_are_inputs_change_only_in_the_program(self) -> None:
        engine = ExpressionEngine()
        items: list[EvaluateInputValue] = [1, 2]
        given: dict[str, EvaluateInputValue] = {"a": 1}
        source = (
            "$val[0] = 5; my $r = \\@val; push @$r, 6; $val{b} = 2; (@val, keys %val)"
        )
        inputs: dict[str, EvaluateInputValue] = {"@val": items, "%val": given}
        assert engine.evaluate(source, inputs) == [5, 2, 6, "a", "b"]
        assert (items, given) == ([1, 2], {"a": 1})
        reference = hash_of(a=1)
        assert engine.evaluate("$val{b} = 2; %val", {"%val": reference}) == [
            "a", 1, "b", 2,
        ]  # fmt: skip
        assert reference == hash_of(a=1)


class TestResults:
    def test_results_have_the_classes_for_callers(self) -> None:
        result = ENGINE.evaluate("my %h = (a => [1, \\'x']); $h{b} = 2; \\%h", {})
        nested = ArrayReferenceValue([1, ScalarReferenceValue("x")])
        assert result == HashReferenceValue(
            (HashReferenceEntry("a", nested), HashReferenceEntry("b", 2))
        )
        assert type(result) is HashReferenceValue
        assert isinstance(result, HashReferenceValue)
        assert type(result.entries[0].value) is ArrayReferenceValue

    def test_parts_of_a_result_are_not_connected(self) -> None:
        result = ENGINE.evaluate("my @a = (1); $$self{X} = \\@a; (\\@a, \\@a)", {})
        assert isinstance(result, list)
        first, second = result
        assert isinstance(first, ArrayReferenceValue)
        first.values.append(2)
        assert second == ArrayReferenceValue([1])

    @pytest.mark.parametrize(
        "source",
        [
            "my %h; $h{me} = \\%h; \\%h",
            "my @a = (1); push @a, \\@a; \\@a",
            "my @a = (1); push @a, \\@a; @a",
            "my @a; my %h = (a => \\@a); push @a, \\%h, \\%h; \\%h",
            "my %h; $h{me} = \\%h; $$self{X} = \\%h; 1",
            "my %h; $h{me} = \\%h; Seen(\\%h)",
        ],
    )
    def test_a_result_that_refers_to_itself_is_refused(self, source: str) -> None:
        engine = ExpressionEngine()
        engine.registry.register_reference(
            "Seen", lambda values: None, minimum_arguments=1, maximum_arguments=1
        )
        with pytest.raises(SafeExpressionUnsupportedError, match="refers to itself"):
            engine.evaluate(source, {})

    def test_data_that_refers_to_itself_can_be_used(self) -> None:
        source = "my %h = (n => 1); $h{me} = \\%h; $h{me}{me}{n} + ($h =~ /x/ ? 1 : 0)"
        engine = ExpressionEngine(variables=["h"])
        assert engine.evaluate(source, {"$h": "x"}) == 2

    def test_functions_get_what_the_data_is_at_the_call(self) -> None:
        engine = ExpressionEngine()
        seen: list[ExternalValue] = []

        @engine.registry.reference("Seen", minimum_arguments=1, maximum_arguments=9)
        def see(values: list[ExternalValue]) -> ExternalValue:
            seen.extend(values)
            return None

        engine.evaluate("my @a = (1); Seen(\\@a); push @a, 2; Seen(\\@a, @a)", {})
        assert seen == [(1,), (1, 2), 1, 2]


class TestSelf:
    def test_updates_have_the_data_at_the_end(self) -> None:
        source = "my @a = (1); $$self{X} = \\@a; push @a, 2; $$self{X}[0]"
        result = ENGINE.run(source, {})
        assert result.value == 1
        assert [(u.path, u.value) for u in result.context_updates] == [
            (["X"], ArrayReferenceValue([1, 2]))
        ]

    def test_a_field_gets_the_array_that_is_missing(self) -> None:
        source = "push @{$$self{List}}, $_ foreach 1, 2; scalar(@{$$self{List}})"
        result = ENGINE.run(source, {})
        assert result.value == 2
        assert [(u.path, u.value) for u in result.context_updates] == [
            (["List"], ArrayReferenceValue([1, 2]))
        ]

    def test_a_field_inside_data_of_the_program(self) -> None:
        source = "my %h; $$self{X} = \\%h; $$self{X}{a} = 1; $$self{X}{l}[1] = 2; \\%h"
        result = ENGINE.run(source, {})
        assert result.value == result.context_updates[0].value
        assert "a" in repr(result.value)
        assert ENGINE.evaluate("$$self{A} = { B => 1 }; $$self{A}{B}", {}) == 1

    def test_a_field_of_the_caller_is_refused(self) -> None:
        with pytest.raises(SafeExpressionUnsupportedError, match="data of its caller"):
            ENGINE.run("push @{$$self{List}}, 1", {"$$self{List}": (1, 2)})


class TestLimits:
    @pytest.mark.parametrize(
        "source",
        [
            "my %h; my $i = 0; $h{$i++} = 1 while 1",
            "my %h; $h{$_} = [1..900] foreach 1..900; 1",
            "my $r; $$r[1_000_000_000] = 1",
            "my $r; $$r{a}[1_000_000_000]{b}",
            "my $r = []; push @$r, 1 while 1",
            "my @a = (1); foreach (@a) { push @a, 1 }",
            "my $r = [1]; $r = [$r, $r] foreach 1..900; $r",
            "my $r = [1]; $r = [$r, $r] foreach 1..40; $$self{X} = $r",
            "my $r = [1]; $r = { a => $r } foreach 1..900; $r",
            "my %h = map { $_ => 1 } 1..900; keys %h while 1",
            "my %h = map { $_ => 1 } 1..900; my @l = (%h, %h)",
            "sort { while (1) { } } 1, 2",
            "sort { $a <=> $b } reverse(1..900), 1..900",
        ],
    )
    def test_runaway_programs_stop_promptly(self, source: str) -> None:
        started = time.monotonic()
        with pytest.raises(SafeExpressionLimitError):
            SMALL.evaluate(source, {})
        assert time.monotonic() - started < 2

    def test_steps_do_not_grow_with_the_square_of_the_data(self) -> None:
        engine = ExpressionEngine(policy=ExecutionPolicy(max_steps=400_000))
        for source in (
            "my @a; $a[$_] = $_ foreach 0..19_999; scalar(@a)",
            "my %h; $h{$_} = $_ foreach 0..19_999; scalar(%h)",
            "my $r; $$r{list}[$_] = $_ foreach 0..19_999; scalar(@{$$r{list}})",
            "my $r; push @{$$r{list}}, $_ foreach 0..19_999; scalar(@{$$r{list}})",
        ):
            assert engine.evaluate(source, {}) == 20_000

    def test_nested_loops_do_not_take_long_to_compile(self) -> None:
        source = "foreach (1) { " * 40 + "$_ = 1; " + "}" * 40
        started = time.monotonic()
        ENGINE.compile(source)
        ENGINE.compile("my $x; my @r = (" + "\\$x, " * 3_000 + "1); $x = 1; 1")
        assert time.monotonic() - started < 5


@pytest.mark.parametrize(
    ("source", "reason"),
    [
        ("my @a = (1); my $r = \\$a[0]; $a[0] = 2; $$r", "if the element may change"),
        ("my @a = (1); my $r = \\$a[0]; $$r = 2; @a", "if the element may change"),
        ("my @r; foreach my $x (1, 2) { $x++; push @r, \\$x } @r", "item of the loop"),
        ("my @a = (1); exists $a[0]", "exists is only supported"),
        ("exists $$self{X}", "exists is only supported"),
        ("my @a = (1); delete $a[0]", "delete is only supported"),
        ("my @a = (1); keys @a", "keys needs a hash"),
        ("my %h; while (each %h) { }", "needs a variable for the key"),
        ("my %h; my ($x, $y); (@h{'a', 'b'}, $x) = (1, 2, 3)", "last target"),
        ("my %h; $h{1, 2}", "Several keys"),
        ("my %h; defined %h", "defined needs a scalar"),
        ("my %h; $_ = 1 foreach values %h", "may only modify"),
        ("my @a; my @b; $_ = 1 foreach @a, @b", "may only modify"),
        ("my $a = 1; sort { $a <=> $b } 1, 2", "hides those of sort"),
        ("sort { return $a <=> $b } 1, 2", "may only compare"),
        ("sort { $a++ } 1, 2", "may only compare"),
        ("scalar(sort { $a <=> $b } 1, 2)", "needs list context"),
        (
            "my $x = 'aa'; $x =~ /a/g; my $r = \\$x; $x = 1; pos($x)",
            "pos of a variable",
        ),
        ("my $r = \\'x'; $$r = 1", "reference to a constant"),
        ("my %h; $h{a} .= delete $h{a}", "take the element away"),
        ("my @a = (undef); @{$a[0]} = @a", "may be in the list"),
        ("map { { 1; 2 } } 1", "start of a hash"),
        ("$_[0] = 1", "changed for the caller"),
        ("$_[1] =~ tr/,/./; 1", "changed for the caller"),
        ("$_[0]++", "changed for the caller"),
    ],
)
def test_refusals_when_compiling(source: str, reason: str) -> None:
    with pytest.raises(SafeExpressionCompileError) as caught:
        ENGINE.compile(source)
    assert reason in caught.value.message


@pytest.mark.parametrize(
    "source",
    [
        "my %h = (a => 1); while (my ($k, $v) = each %h) { $h{$k . 'x'} = 1 } 1",
        "my $x = 'name'; $$x{a} = 1",
        "my $x = 'name'; push @$x, 1",
        "my ($p, $q); foreach my $x ($p, $q) { $$x{a} = 1 } 1",
        "my @a = (1, 2); foreach (@a) { shift @a; $_ = 5 } @a",
    ],
)
def test_refusals_at_run_time(source: str) -> None:
    program = ENGINE.compile(source)
    with pytest.raises(SafeExpressionUnsupportedError):
        ENGINE.evaluate(program, {})
    with pytest.raises(SafeExpressionUnsupportedError):
        ENGINE.evaluate(f"eval {{ {source} }}; 1", {})


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("2 * shift", 10),
        ("return 2 * shift;", 10),
        ("my $x = lc(shift); $x", "5"),
        ("my $x = shift; my $y = shift; $x - $y", 2),
        ("shift() + pop", 8),
        ("shift || 1", 5),
    ],
)
def test_shift_takes_an_argument(source: str, expected: ExternalScalar) -> None:
    assert ENGINE.evaluate(source, {"@_": [5, 3]}) == expected


def test_a_loop_changes_the_arguments_for_the_program() -> None:
    arguments = ["1.5 mm", "f/8"]
    source = r"foreach (@_) { /([\d.]+)/ and $_ = $1 } $_[0] + $_[1]"
    assert ENGINE.evaluate(source, {"@_": arguments}) == 9.5
    assert arguments == ["1.5 mm", "f/8"]


def test_a_reference_to_a_reference_stays_in_the_program() -> None:
    source = "my $x = 1; my $r = \\$x; my $s = \\$r; "
    assert ENGINE.evaluate(source + "ref($s) . ${$$s}", {}) == "REF1"
    with pytest.raises(SafeExpressionUnsupportedError, match="to references"):
        ENGINE.evaluate(source + "$s", {})


class TestConfigurations:
    """What configuration files of ExifTool do with functions, which Perl does not have here."""

    def test_table_with_two_ways_to_find_an_entry(self) -> None:
        engine = ExpressionEngine()

        @engine.registry.scalar("_cleanup_name")
        def clean_up(value: ExternalScalar) -> ExternalScalar:
            return str(value).lower().replace(" ", "").replace("-", "")

        source = """
            my (@Ellipsoid, %Ellipsoid);
            @Ellipsoid =
              ( [ "Airy", 6377563, 0.00667054]
              , [ "Clarke 1866", 6378206, 0.006768658]
              , [ "WGS-84", 6378137, 0.00669438 ]
              );
            foreach my $el (@Ellipsoid)
            {   my ($name, $eqrad, $eccsq) = @$el;
                $Ellipsoid{$name} = $el;
                $Ellipsoid{_cleanup_name $name} = $el;
            }
            return (\\@Ellipsoid, \\%Ellipsoid);
        """
        result = engine.evaluate(source, {})
        assert isinstance(result, list)
        table, by_name = result
        assert isinstance(table, ArrayReferenceValue)
        assert isinstance(by_name, HashReferenceValue)
        assert len(table.values) == 3
        found = {entry.key: entry.value for entry in by_name.entries}
        names = ["Airy", "airy", "Clarke 1866", "clarke1866", "WGS-84", "wgs84"]
        assert list(found) == names
        assert found["wgs84"] == found["WGS-84"] == table.values[2]

    @pytest.mark.parametrize("call", ["twice(3)", "twice $_", "twice($_)"])
    def test_subroutines_that_run_as_programs(self, call: str) -> None:
        engine = ExpressionEngine(variables=["_"])

        def twice(arguments: list[ExternalValue]) -> ExternalValue:
            result = engine.evaluate("return 2 * shift;", {"@_": arguments})
            assert isinstance(result, int)
            return (result,)

        engine.registry.register_list(
            "twice", twice, minimum_arguments=0, maximum_arguments=9
        )
        source = f"my @list; $_ = 3; @list = map {{ {call} }} 3; $list[0]"
        assert engine.evaluate(source, {}) == 6

    def test_cleaning_up_an_argument(self) -> None:
        source = (
            "my $copy = lc(shift); for($copy) { s/\\([^)]+\\)//g; s/[\\s-]//g; } $copy;"
        )
        assert ENGINE.evaluate(source, {"@_": ["WGS-84 (new)"]}) == "wgs84"

    def test_notes_in_several_hashes(self) -> None:
        engine = ExpressionEngine()
        engine.registry.register_multi(
            "GetValue",
            lambda values: "7 second" if values == ["Label (1)"] else None,
            minimum_arguments=1,
            maximum_arguments=1,
        )
        source = """
            my (%lbl, %rgn, $pos, $i);
            for ($i=1; defined $val[1]; ++$i) {
                $lbl{$1} = $2 if $val[1] =~ /^(\\d+) (.*)/ and length $2;
                $val[1] = $self->GetValue("Label ($i)");
            }
            $rgn{7} = 5;
            my $buff = '';
            for ($pos=0; $pos+4<=length(${$val[0]}); $pos+=4) {
                my $n = Get32u($val[0], $pos);
                my (@lbl, $lbl);
                push @lbl, $lbl{$n} if defined $lbl{$n};
                my $lbl = join ' ', @lbl;
                $buff .= sprintf("%d:%s:%d;", $n, $lbl, $rgn{$n}||0);
            }
            return $buff;
        """
        data = ScalarReferenceValue("\0\0\0\1\0\0\0\7")
        inputs: dict[str, EvaluateInputValue] = {
            "$val": [data, "1 first"],
            "$byte_order": "MM",
        }
        assert engine.evaluate(source, inputs) == "1:first:0;7:second:5;"

    def test_points_counted_once(self) -> None:
        source = """
            my ($val, $self) = @_;
            my $count = 0;
            my $uniq = 0;
            my %uniq;
            foreach (@$val) {
                next unless defined $_;
                ++$count;
                my $len = length($$_) - 2;
                for ($pos=0; $pos<=$len; $pos+=2) {
                    next unless {1=>1,2=>1}->{Get8u($_, $pos)};
                    my $pt = substr($$_, $pos, 2);
                    $uniq{$pt} or ++$uniq, $uniq{$pt} = 1;
                }
            }
            $$self{UniquePathPoints} = $uniq;
            return $count;
        """
        texts = (
            ScalarReferenceValue("\1a\2b\1a\3c"),
            None,
            ScalarReferenceValue("\2b"),
        )
        result = ENGINE.run(source, {"@_": [texts, None]})
        assert result.value == 2
        assert result.context_updates[0].value == 2

    def test_errors_of_perl_stay_errors(self) -> None:
        with pytest.raises(SafeExpressionVmError, match="Not a HASH reference"):
            ENGINE.evaluate("my $r = [1]; $$r{a} = 1", {})


@pytest.mark.parametrize("source", ["shift", "2 * shift", "pop", "push @_, 1; $_[0]"])
def test_arguments_have_to_be_given(source: str) -> None:
    """Without them, a program would work on an empty list."""
    with pytest.raises(SafeExpressionCompileError, match="Unknown variable: @_"):
        ExpressionEngine().compile(source)
