# python-perl-tiny-vm

Run Perl one-liners from Python, without Perl.

This package compiles a useful subset of Perl — the expressions people actually put in
data files and conversion tables — to bytecode, and runs it in a small sandboxed VM
written in pure Python:

```perl
sprintf("%.2f", $val * 100)
$val =~ /^(\d+):(\d+)/ ? $1 * 60 + $2 : undef
my @c = qw(Red Green Blue); join ",", map { $c[$_] || "?" } split " ", $val
```

**The answer is Perl's, or there is no answer.** Every supported construct is tested
against a real `perl` interpreter, across tens of thousands of input combinations.
Anything outside the subset is refused when it compiles, with a reason, instead of being
quietly misread.

**It is a sandbox.** Expressions cannot reach the filesystem, the network, processes, or
Python. Steps, string sizes, and list sizes are bounded. (Read the
[security notes](SECURITY.md) before running hostile input; regular expressions need
extra care.)

**It is extensible.** Unknown functions such as `My::App::Helper(...)` can be supplied as
ordinary Python functions.

**It has a day job.** [exifmodern](https://github.com/mattsta/exifmodern), a port of ExifTool to Python, runs the Perl
in ExifTool's tag tables with this VM: 3,891 expressions and subroutines that nobody had to translate.

## Install

Requires Python 3.14 or newer. The only dependency is
[lark](https://github.com/lark-parser/lark).

```bash
uv add git+https://github.com/mattsta/python-perl-tiny-vm
# or
pip install git+https://github.com/mattsta/python-perl-tiny-vm
```

## Use it

```python
from python_perl_tiny_vm import ExpressionEngine

engine = ExpressionEngine()
engine.evaluate('sprintf("%.2f", $val * 100)', {"$val": 0.125})  # => '12.50'
engine.evaluate("$val[1] ? $val[0] / $val[1] : undef", {"$val": [9, 4]})  # => 2.25
engine.evaluate('join "-", reverse split /,/, $val', {"$val": "a,b,c"})  # => 'c-b-a'
```

Inputs are named after the Perl variable that reads them, sigil included. A Python list
is a Perl list. The engine compiles each distinct source once and caches it.

### Add your own functions

```python
from python_perl_tiny_vm import ExternalScalar


@engine.registry.scalar("My::Slug")
def slug(value: ExternalScalar) -> ExternalScalar:
    return "-".join(str(value or "").lower().split())


engine.evaluate(
    'My::Slug($val) . ".html"', {"$val": "Hello Perl World"}
)  # => 'hello-perl-world.html'
```

Functions can also take many arguments, accept references, and report side effects. See
[the usage guide](docs/usage.md#registering-functions).

### Handle refusals and failures

```python
from python_perl_tiny_vm import SafeExpressionCompileError, SafeExpressionVmError

try:
    engine.compile("$val +* 2")
except SafeExpressionCompileError as error:
    report = error.describe()

print(report)
# Syntax error near '* 2' (line 1, column 7)
#   $val +* 2
#         ^
```

Compiling raises `SafeExpressionCompileError`. Running raises `SafeExpressionVmError`, and
nothing else, even when one of your functions fails. For bulk work,
`compile_safe_expression` returns `None` instead of raising.

## Command line

```console
$ perl-tiny-vm eval '$val > 90 ? "hot" : "ok"' --val 97
hot
$ perl-tiny-vm eval 'split /,/, $val' --val a,b
a
b
$ perl-tiny-vm eval '1 / $val' --val 0
runtime error: Illegal division by zero.
```

| Command  | Purpose                                                                  |
| -------- | ------------------------------------------------------------------------ |
| `eval`   | Run one expression; `--json` includes side effects                       |
| `check`  | Report which expressions in a file are supported, and why others are not |
| `disasm` | Show the bytecode for an expression                                      |
| `verify` | Compare results with a real Perl and report every difference             |

`check` and `verify` answer the question that matters before adopting this for a corpus
you already have: _which of my expressions work, and are the answers right?_

## Documentation

- [Usage guide](docs/usage.md) — inputs, results, functions, effects, limits, caching
- [Language reference](docs/language.md) — what is supported, and where it differs from Perl
- [Architecture](docs/architecture.md) — how it works and how to extend it
- [Runbook](docs/runbook.md) — evaluating a corpus, operating it, troubleshooting, releasing
- [Examples](examples) — ten runnable tours, from quickstart to real idioms
- [Contributing](CONTRIBUTING.md), [security](SECURITY.md), [changelog](CHANGELOG.md)

Every example in this README and the guides is executed by the test suite.

## License

[The Sovereign Individual's Covenant License 1.0](LICENSE). This is a source-available
license, not an open-source one: individuals may use, modify, and share the software for
their own projects; companies and other commercial entities may not without a separate
agreement. Read it before you depend on this package.
