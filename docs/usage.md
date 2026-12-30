# Usage guide

- [The two APIs](#the-two-apis)
- [Inputs](#inputs)
- [Results](#results)
- [Errors](#errors)
- [Registering functions](#registering-functions)
- [Side effects](#side-effects)
- [Limits](#limits)
- [Working with a corpus](#working-with-a-corpus)
- [Storing compiled programs](#storing-compiled-programs)
- [Inspecting programs](#inspecting-programs)
- [Command line](#command-line)

## The two APIs

`ExpressionEngine` bundles a function registry, an execution policy, and a compile cache.
Use it unless you have a reason not to.

```python
from python_perl_tiny_vm import ExpressionEngine

engine = ExpressionEngine()
engine.evaluate("$val * 2 + 1", {"$val": 20})  # => 41
engine.supports("$val * 2 + 1")  # => True
engine.supports("system($val)")  # => False
```

The functions underneath do the same work one step at a time. If you use a registry, pass
the same one to both.

```python
from python_perl_tiny_vm import compile_safe_expression, evaluate_program

program = compile_safe_expression("$val * 2 + 1")
evaluate_program(program, {"$val": 20})  # => 41
compile_safe_expression("system($val)") is None  # => True
```

`compile_safe_expression` returns `None` for unsupported source.
`compile_safe_expression_or_raise` raises `SafeExpressionCompileError` with the reason.

Engines, registries, and compiled programs may be shared between threads once they are set
up. Each evaluation has its own state.

## Inputs

Inputs are a mapping from Perl variable names to Python values.

| Input name                                                                       | Read in an expression as                                          |
| -------------------------------------------------------------------------------- | ----------------------------------------------------------------- |
| `"$val"`                                                                         | `$val`; if it is a list, `$val[0]` and `@val`                     |
| `"@val"`                                                                         | `@val` and `$val[0]`, when `$val` should differ                   |
| `"$prt"`, `"@raw"`                                                               | `$prt[0]`, `@raw`                                                 |
| `"$$self{Make}"`                                                                 | `$$self{Make}` or `$self->{Make}`                                 |
| `"$$self{A}{B}"`                                                                 | `$$self{A}{B}`                                                    |
| `"$self"`                                                                        | `$self` passed to a function; also the fallback for `$$self{...}` |
| `"$Some::Package::x"`                                                            | `$Some::Package::x`; if it is a `dict`, `$Some::Package::x{key}`  |
| `"$byte_order"`                                                                  | byte order (`"II"` or `"MM"`) for `Get16u` and friends            |
| `"$count"`, `"$format"`, `"$index"`, `"$valPt"`, `"$tag"`, `"$tagInfo"`, `"$^O"` | the variable of the same name                                     |

Declare any other scalar when you create the engine:

```python
sized = ExpressionEngine(variables=["width", "height"])
sized.evaluate("$width * $height", {"$width": 3, "$height": 4})  # => 12
```

An undeclared variable is a compile error, so a typo cannot silently read as `undef`.

An expression that Perl code assigns to a scalar should be compiled for that, so that an
array gives its length and not a list:

```python
counting = ExpressionEngine(is_scalar=True)
counting.evaluate("my @parts = split /,/, $val", {"$val": "a,b,c"})  # => 3
```

Python values map to Perl values like this:

| Python                        | Perl                                                 |
| ----------------------------- | ---------------------------------------------------- |
| `str`, `int`, `float`, `None` | string, integer, double, `undef`                     |
| `bool`                        | Perl's true (`1`) and false (`""`)                   |
| `list`                        | a list; inside another container, an array reference |
| `dict`, `tuple`               | a hash reference, an array reference                 |
| `ScalarReferenceValue(x)`     | a scalar reference                                   |

```python
engine.evaluate("$val->{sizes}[1]", {"$val": {"sizes": [10, 20]}})  # => 20
engine.evaluate("$val{width} * 2", {"%val": {"width": 21}})  # => 42
engine.evaluate('"@val[0,2]"', {"$val": ["a", "b", "c"]})  # => 'a c'
engine.evaluate("$$self{Make} || 'unknown'", {})  # => 'unknown'
```

A missing `$$self{...}` field is `undef`, as any missing hash key is in Perl. A missing
variable such as `$val`, or a missing entry of a package table such as `$My::Table{x}`, is
an error, because that is nearly always a wiring mistake.

Binary data is a string with one character per byte. Decode `bytes` with
`data.decode("latin-1")`.

```python
engine.evaluate(
    'unpack("N", $val)', {"$val": b"\x00\x00\x01\x00".decode("latin-1")}
)  # => 256
```

## Results

Results are plain Python values.

```python
engine.evaluate("$val / 4", {"$val": 10})  # => 2.5
engine.evaluate("$val / 5", {"$val": 10})  # => 2
engine.evaluate("$val == 10", {"$val": 10})  # => True
engine.evaluate("split /,/, $val", {"$val": "a,b"})  # => ['a', 'b']
engine.evaluate("undef", {})  # => None
```

- A number is an `int` whenever Perl would print it as one.
- Comparisons return `bool`. Inside an expression they behave as Perl's `1` and `""`.
- An expression that yields a list returns a `list`.
- References come back as copies of their data: `ScalarReferenceValue`, `ArrayReferenceValue`, or
  `HashReferenceValue`.

`perl_string` renders a result exactly as Perl's `print` would:

```python
from python_perl_tiny_vm import perl_string

perl_string(engine.evaluate("0.1 + 0.2", {}))  # => '0.3'
perl_string(engine.evaluate("$val == 1", {"$val": 2}))  # => ''
```

## Errors

```
SafeExpressionError                    everything below; a ValueError
├── SafeExpressionCompileError         the source is outside the subset
│   └── SafeExpressionSyntaxError      … because it does not parse
└── SafeExpressionVmError              the program failed while running
    ├── SafeExpressionUnsupportedError … on Perl behaviour the VM does not provide
    └── SafeExpressionLimitError       … by exceeding its ExecutionPolicy
```

Compile errors have `message`, `source`, and, for syntax errors, `line` and `column`.
`describe()` combines them into a report.

Perl's `eval { ... }` works inside expressions and turns ordinary run-time errors into
`undef`. It cannot catch limit errors or unsupported behaviour.

```python
engine.evaluate("eval { 100 / $val } // 'n/a'", {"$val": 0})  # => 'n/a'
```

## Registering functions

There are five kinds of function. Each has a decorator and a `register_*` method.

| Decorator             | Python signature                           | Use it when                         |
| --------------------- | ------------------------------------------ | ----------------------------------- |
| `@registry.scalar`    | `(scalar) -> scalar`                       | one value in, one value out         |
| `@registry.multi`     | `(list of scalars) -> scalar`              | several plain values in             |
| `@registry.reference` | `(list of values) -> value`                | arguments or results are references |
| `@registry.as_list`   | `(list of values) -> tuple of values`      | the function returns a Perl list    |
| `@registry.effect`    | `(list of values) -> ExternalEffectResult` | the function reports side effects   |

```python
from python_perl_tiny_vm import (
    ExternalFunctionError,
    ExternalHashReference,
    ExternalScalar,
    ExternalValue,
    FunctionRegistry,
)

registry = FunctionRegistry()


@registry.multi("Geo::Area", minimum_arguments=2, maximum_arguments=2)
def area(values: list[ExternalScalar]) -> ExternalScalar:
    width, height = (float(value or 0) for value in values)
    if width < 0 or height < 0:
        raise ExternalFunctionError("sides must not be negative")
    return width * height


@registry.reference("Meta::Field", minimum_arguments=2, maximum_arguments=2)
def field(values: list[ExternalValue]) -> ExternalValue:
    record, key = values
    return record.get(str(key)) if isinstance(record, ExternalHashReference) else None


shop = ExpressionEngine(registry)
shop.evaluate('sprintf("%d m2", Geo::Area(@val))', {"$val": [3, 4]})  # => '12 m2'
shop.evaluate(
    "Meta::Field($self, $val)", {"$self": {"Make": "Canon"}, "$val": "Make"}
)  # => 'Canon'
```

Rules worth knowing:

- Names look like Perl names: `helper` or `My::App::Helper`. Built-in names cannot be
  replaced.
- Registering a name twice is an error unless you pass `replace=True`.
- `$self->Method($x)` calls the function registered as `Method` with `$x` only.
- Lists expand into arguments. Counts are checked when compiling if they are known, and
  again when running.
- Raise `ExternalFunctionError` to report bad arguments; the message is passed on
  unchanged. Any other exception is reported as `Name raised Type: message`. Either way
  the caller sees `SafeExpressionVmError`, with the original as `__cause__`.
- Register everything before compiling. Engines cache programs by source.

Your functions run with your application's full privileges. The sandbox covers the
expression, not the Python you hand it.

## Side effects

An expression can assign to `$$self{...}` or a package variable. The VM applies nothing:
it reports what was asked for, and you decide.

```python
from python_perl_tiny_vm import apply_context_updates

result = engine.run("$$self{Width} = $val[0]; $val[0] * $val[1]", {"$val": [4, 3]})
result.value  # => 12
[
    (update.namespace, update.path, update.value) for update in result.context_updates
]  # => [('$$self', ['Width'], 4)]

inputs = apply_context_updates({"$val": 2}, result.context_updates)
engine.evaluate("$$self{Width} / $val", inputs)  # => 2
```

`delete $$self{Width}` is reported with the value `None` and with `is_deleted` set.

Later reads in the same expression see earlier writes. Effect functions add their own
updates, and can also report _found tags_, a list of named values:

```python
from python_perl_tiny_vm import (
    ExternalContextUpdate,
    ExternalEffectResult,
    ExternalFoundTag,
)


@registry.effect("Meta::Size", minimum_arguments=1, maximum_arguments=1)
def size(values: list[ExternalValue]) -> ExternalEffectResult:
    width, height = str(values[0]).split("x")
    return ExternalEffectResult(
        value=int(width) * int(height),
        context_updates=(ExternalContextUpdate("$$self", ("Width",), int(width)),),
        found_tags=(ExternalFoundTag("Size", f"{width} by {height}"),),
    )


outcome = ExpressionEngine(registry).run("Meta::Size($val)", {"$val": "4x3"})
outcome.found_tags[0].value  # => '4 by 3'
```

## Limits

`ExecutionPolicy` bounds each evaluation:

```python
from python_perl_tiny_vm import ExecutionPolicy, SafeExpressionLimitError

strict = ExpressionEngine(
    policy=ExecutionPolicy(max_steps=10_000, max_string_length=65_536)
)
try:
    strict.evaluate("my $n = 0; $n++ while 1", {})
except SafeExpressionLimitError as error:
    stopped = str(error)

stopped  # => 'The program exceeded 10000 steps.'
```

| Setting              | Default    | Bounds                                                                   |
| -------------------- | ---------- | ------------------------------------------------------------------------ |
| `max_steps`          | 1,000,000  | instructions, plus a charge for copying large data                       |
| `max_string_length`  | 16,777,216 | any string the VM builds                                                 |
| `max_list_length`    | 1,000,000  | any list the VM builds                                                   |
| `allow_host_lookups` | `True`     | whether `getpwuid` and `getgrgid` may read account names                 |
| `require_context`    | `False`    | whether an unsupplied `$$self{...}` field is an error instead of `undef` |

Sources longer than 65,536 characters do not compile. Time spent _inside one regular
expression match_ is not bounded; see [SECURITY.md](../SECURITY.md).

## Working with a corpus

Compile everything up front, and decide what to do about the rest:

```python
sources = ['sprintf("%.1f mm", $val)', "SomeModule::Convert($val)"]
fallbacks = {"SomeModule::Convert($val)": lambda inputs: f"converted {inputs['$val']}"}


def convert(source, inputs):
    if engine.supports(source):
        return engine.evaluate(source, inputs)
    return fallbacks[source](inputs)


[convert(source, {"$val": 50}) for source in sources]  # => ['50.0 mm', 'converted 50']
```

The [runbook](runbook.md#adopting-an-existing-corpus) describes how to measure a corpus
and check its answers against Perl.

## Storing compiled programs

Programs are immutable dataclasses and can be pickled:

```python
import pickle

stored = pickle.dumps(engine.compile("$val + 1"))
engine.evaluate(pickle.loads(stored), {"$val": 1})  # => 2
```

- A program records its bytecode version. A VM with a different version refuses it, so
  keep the source next to the pickle and recompile when that happens.
- Only unpickle data you trust: unpickling can run arbitrary code. That is a property of
  `pickle`, and the sandbox does not help.
- Compiling takes well under a millisecond for a typical one-liner. For a few hundred
  expressions a cache on disk is rarely worth having.

## Inspecting programs

```python
from python_perl_tiny_vm import parse_safe_expression
from python_perl_tiny_vm.disassembler import disassemble
from python_perl_tiny_vm.safe_expression.ast import FunctionCall, walk

tree = parse_safe_expression('sprintf("%d", length($val))')
[
    node.name for node in walk(tree) if isinstance(node, FunctionCall)
]  # => ['sprintf', 'length']
disassemble(engine.compile("$val + 1")).splitlines()[
    0
]  # => "r0 = LoadInput(name='$val')"
```

The public API is what you can import from `python_perl_tiny_vm` itself. AST nodes,
instructions, and the disassembly format are for tooling and may change in any release.

## Command line

`perl-tiny-vm` is installed with the package. In a checkout, run it with
`uv run perl-tiny-vm`.

```console
$ perl-tiny-vm eval '"$val[0] of $val[1]"' --val 3 --val 5
3 of 5
$ perl-tiny-vm eval '$width . $$self{Unit}' --set width=5 --set '$$self{Unit}=mm'
5mm
$ perl-tiny-vm eval '$$self{Seen} = 1; uc $val' --val abc
ABC
$$self{Seen} = 1
$ perl-tiny-vm disasm '$val || "none"'
r0 = LoadInput(name='$val')
r2 = LazyTruthyOr(left='r0', right_result='r1')
  right:
    r1 = LoadConst(value='none')
=> r2
```

The value goes to standard output and context updates to standard error. `--json` prints
everything as one object. Values that look like numbers are passed as numbers; use
`--inputs FILE` with a JSON object when types matter.

| Exit code | Meaning                                                       |
| --------- | ------------------------------------------------------------- |
| 0         | success                                                       |
| 1         | `check` found unsupported expressions, or `verify` mismatches |
| 2         | bad usage, unreadable input, or no Perl for `verify`          |
| 3         | the expression did not compile                                |
| 4         | the expression failed while running                           |
