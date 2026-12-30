from __future__ import annotations

import pytest

from python_perl_tiny_vm import (
    EvaluateInputs,
    ExecutionPolicy,
    ExpressionEngine,
    ExternalScalar,
    FunctionRegistry,
    SafeExpressionCompileError,
    SafeExpressionLimitError,
    SafeExpressionSyntaxError,
    compile_safe_expression,
    compile_safe_expression_or_raise,
)


def test_engine_uses_one_registry_for_compiling_and_running() -> None:
    engine = ExpressionEngine()

    @engine.registry.scalar("My::Double")
    def double(value: ExternalScalar) -> ExternalScalar:
        return float(value or 0) * 2

    assert engine.evaluate("My::Double($val) + 1", {"$val": 4}) == 9


def test_engine_caches_programs_by_source() -> None:
    engine = ExpressionEngine()
    assert engine.compile("$val + 1") is engine.compile("$val + 1")
    assert engine.evaluate(engine.compile("$val + 1"), {"$val": 1}) == 2


def test_engine_reports_support_and_applies_its_policy() -> None:
    engine = ExpressionEngine(policy=ExecutionPolicy(max_steps=50))
    assert engine.supports("$val + 1")
    assert not engine.supports("nope($val)")
    with pytest.raises(SafeExpressionLimitError):
        engine.evaluate("my $i = 0; $i++ while 1", {})


def test_extra_variables_must_be_declared() -> None:
    assert compile_safe_expression("$width * 2") is None
    engine = ExpressionEngine(variables=["width", "sizes"])
    assert engine.evaluate("$width * 2", {"$width": 4}) == 8
    assert engine.evaluate('"$sizes[1]:@sizes"', {"$sizes": [1, 2]}) == "2:1 2"


def test_the_topic_can_be_an_input() -> None:
    engine = ExpressionEngine(variables=["_"])
    assert engine.evaluate("join '-', split ' '", {"$_": "a b"}) == "a-b"
    assert engine.evaluate("s/a/b/; $_", {"$_": "a b"}) == "b b"


def test_scalar_context_gives_what_scalar_gives() -> None:
    source = "my @a = split /,/, $val"
    assert ExpressionEngine().evaluate(source, {"$val": "a,b"}) == ["a", "b"]
    engine = ExpressionEngine(is_scalar=True)
    assert engine.evaluate(source, {"$val": "a,b"}) == 2
    assert engine.evaluate("return ($val, 7)", {"$val": 1}) == 7
    assert engine.evaluate("my @a = eval { return (5, 6) }; $a[0]", {}) == 5


def test_delete_reports_what_to_remove() -> None:
    engine = ExpressionEngine()
    source = "my $old = delete $$self{A}; ($old, defined $$self{A} ? 1 : 0)"
    result = engine.run(source, {"$self": {"A": 5}})
    assert result.value == [5, 0]
    [update] = result.context_updates
    assert (update.path, update.value, update.is_deleted) == (["A"], None, True)


def test_registered_functions_work_in_every_position() -> None:
    """Regression: the registry used to be lost inside lazily evaluated branches."""
    registry = FunctionRegistry()
    registry.register_scalar("F", lambda value: f"<{value}>")
    engine = ExpressionEngine(registry)
    for source, expected in {
        "$val ? F($val) : 0": "<7>",
        "!$val ? 0 : F($val)": "<7>",
        "$val && F($val)": "<7>",
        "0 || F($val)": "<7>",
        "undef // F($val)": "<7>",
        "join ',', map { F($_) } 1, 2": "<1>,<2>",
        "scalar(grep { F($_) } 1, 2)": 2,
        "return F($val) if $val; 0": "<7>",
        "foreach (1, 2) { return F($_) if $_ > 1 } 0": "<2>",
        "$val =~ s/7/F(8)/e; $val": "<8>",
        "eval { F($val) }": "<7>",
        "F $val": "<7>",
        "$self->F($val)": "<7>",
    }.items():
        assert engine.evaluate(source, {"$val": 7}) == expected, source


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("$val +* 2", r"Syntax error near '\* 2'"),
        ("($val", "unexpected end of expression"),
        ("", "expression is empty"),
        ("$foo + 1", r"Unknown variable: \$foo"),
        ("$value", r"Unknown variable: \$value"),
        ("nope(1)", "Unsupported function: nope"),
        ("length(1, 2)", r"length expects 1 argument\(s\), got 2"),
        ("$self", "only be passed to registered"),
        ("$_", r"\$_ is only set inside"),
        ("next", "next outside of a loop"),
        ("$val =~ /$x/", r"Unknown variable: \$x"),
        ("my @x = 1; $val =~ /$x[0]/", "Perl guesses what"),
        ("my @x = 1; $val =~ /@x[12]/", "Perl guesses what"),
        ("my $x = 1; $val =~ /$x::y/", "as a package name"),
        ("$val =~ /a$/b/", "Syntax error"),
        (r"$val =~ /[$]/", "variable in a regex"),
        ("my $x = 1; split /$x/, $val", "separator must be a constant"),
        ("$val =~ /(/", "Invalid regex"),
        (r"$val =~ /\p{L}/", r"Unsupported regex escape \\p"),
        ("$val =~ /a/g", "The result of m//g depends on the context"),
        ("$val[0] =~ /a/g ? 1 : 0", "need a scalar variable"),
        ("foreach (@val) { return pos if /a/g }", "would belong to an item"),
        ("pos($val[0])", "need a scalar variable"),
        ("my @a = (1); delete $a[0]", "delete is only supported"),
        ("$val =~ //", "empty pattern"),
        (r'"\Q$val"', "escape \\\\Q is not supported"),
        ('"$val\'s"', "package name"),
        ('"$h{a}"', "Unknown variable: %h"),
        ("my %h = (a => 1); lc($h{a}) = 2", "Cannot assign to this expression"),
        ("unpack('Y', $val)", "Unsupported pack template"),
        ("unpack('(H2', $val)", "No group ending character"),
        ("unpack('H2)', $val)", "Mismatched brackets"),
        ("unpack('(s)>2', $val)", "Unsupported pack modifier"),
        ("unpack('(W)2', $val)", "does not support U or W"),
        ("my $n = sort @val; $n", "sort needs list context"),
        ("split($val, 'a')", "separator must be a constant"),
        ("1 = 2", "Cannot assign to this expression"),
        ("push $val, 1", "push needs an array"),
        ("$val->frob()", r"Method calls are only supported on \$self"),
        ("map { s/a/b/; $_ } @val, 1", "map and grep may only modify"),
        ("$val =~ tr/a-z/b/x", "Unsupported tr flags"),
        ("$val =~ tr/z-a//", "Invalid tr range"),
        ("089", "Invalid number"),
    ],
)
def test_refusals_explain_themselves(source: str, message: str) -> None:
    with pytest.raises(SafeExpressionCompileError, match=message) as caught:
        compile_safe_expression_or_raise(source)
    assert caught.value.source is not None
    assert compile_safe_expression(source) is None


def test_syntax_errors_point_at_the_problem() -> None:
    with pytest.raises(SafeExpressionSyntaxError) as caught:
        compile_safe_expression_or_raise("my $x = 1;\n$x ++ + ;")
    error = caught.value
    assert (error.line, error.column) == (2, 9)
    assert error.describe().splitlines() == [
        "Syntax error near ';' (line 2, column 9)",
        "  $x ++ + ;",
        "          ^",
    ]


def test_variable_names_are_matched_whole() -> None:
    """Regression: ``$value`` used to compile as ``"$val ue"``."""
    assert compile_safe_expression("$value") is None
    assert compile_safe_expression("$valve + 1") is None
    program = compile_safe_expression("$val mm")
    assert program is not None  # the documented unit-suffix shorthand
    assert compile_safe_expression("$val mm + 1") is None


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("$val{0x10} + 1", 8),
        ("int(($val{2}+15)/16)", 2),
        ('"$val{name}-$val{sizes}[1]"', "x-20"),
        ("defined $val{missing} ? 1 : 0", 0),
    ],
)
def test_hash_input(source: str, expected: str | int) -> None:
    inputs: EvaluateInputs = {
        "%val": {"16": 7, "2": 17, "name": "x", "sizes": [10, 20]}
    }
    assert ExpressionEngine().evaluate(source, inputs) == expected


@pytest.mark.parametrize(
    "source",
    [
        "%h",
        "$h{x}",
        "sub { 1 }",
        "sort by_number @val",
        "my @a = (1); exists $a[0]",
        "%h{a}",
        "local $_ = 1",
        "our $x = 1",
        "bless {}, 'X'",
        "print $val",
        "eval '1'",
        "<<EOT\nEOT\n",
        "do { 1 } while $val",
        "OUTER: foreach (1..2) { next OUTER }",
        "1 < $val < 5",
        "$val ~~ 1",
        "wantarray",
        "pos($val[0])",
        r'"\Q$val"',
        r"$val =~ /\Q$val/",
        r"$val =~ /\G$val/",
        r"$val =~ /\p{L}/",
        r"$val =~ /a\Kb/",
        "$val =~ /(?R)/",
        "$val =~ /(?{ 1 })/",
        "$val =~ /a/g",
    ],
)
def test_everything_documented_as_unsupported_is_refused(source: str) -> None:
    assert compile_safe_expression(source) is None
