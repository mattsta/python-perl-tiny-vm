# Architecture

## Overview

```text
 source text
     │   safe_expression/grammar.py      Lark LALR grammar, contextual lexer
     │   safe_expression/transformer.py  builds nodes as the parser reduces
     ▼
    AST      safe_expression/ast.py
     │   safe_expression/compiler.py     CodeGenerator, guided by analysis.py
     ▼
  program    safe_expression/bytecode.py typed register instructions
     │   vm/interpreter.py               dispatch table, limits, side effects
     ▼
  result     value + context updates + found tags
```

Three properties shape the design.

1. **Right or refused.** Whatever cannot be reproduced faithfully is rejected, preferably
   at compile time. There is no best-effort path, no second parser, no fallback guess.
2. **Closed by construction.** The interpreter has a fixed set of instructions, none of
   which touch the host apart from the optional account lookup. Safety does not depend on
   filtering dangerous input.
3. **Programs are data.** Compiling yields an immutable value that can be cached, pickled,
   inspected, and run on many threads. Side effects are returned, never applied.

## Modules

| Module                                     | Responsibility                                                       |
| ------------------------------------------ | -------------------------------------------------------------------- |
| `engine.py`                                | `ExpressionEngine`: registry + policy + compile cache                |
| `external_functions.py`                    | `FunctionRegistry`, handler kinds, values handlers see               |
| `policy.py`, `errors.py`                   | `ExecutionPolicy`; the exception hierarchy                           |
| `safe_expression/facade.py`                | parse and compile entry points; syntax-error reporting               |
| `safe_expression/grammar.py`               | terminals, precedence, and the shared parser                         |
| `safe_expression/parser_tables.py`         | pre-built parser, used when it matches the grammar and Lark          |
| `safe_expression/literals.py`              | numbers, quoting, escapes, string interpolation                      |
| `safe_expression/transformer.py`           | grammar reductions to AST nodes                                      |
| `safe_expression/analysis.py`              | static questions about the AST, such as which variables are assigned |
| `safe_expression/compiler.py`              | AST to bytecode                                                      |
| `safe_expression/regex_translation.py`     | Perl patterns to Python patterns                                     |
| `safe_expression/pack_template.py`         | `pack` template parser, shared with the VM                           |
| `safe_expression/builtins.py`              | names and argument counts of built-in functions                      |
| `vm/interpreter.py`                        | runs programs, enforces limits                                       |
| `vm/coerce.py`                             | Perl's numeric, string, and boolean conversions; operators           |
| `vm/sprintf.py`, `strings.py`, `binary.py` | the behaviour of the built-in functions                              |
| `vm/containers.py`                         | hashes, arrays and cells that a running program changes              |
| `vm/convert.py`                            | caller values to VM values and back                                  |
| `vm/host.py`                               | account names; the only host access                                  |
| `disassembler.py`                          | readable bytecode                                                    |
| `verification.py`, `perl_harness.pl`       | compares the VM with a real Perl                                     |
| `cli.py`                                   | the `perl-tiny-vm` command                                           |

`safe_expression_compiler.py`, `safe_expression_vm.py`, and `safe_expression_context.py`
are thin modules that group the function API.

Dependencies point one way: `safe_expression` never imports `vm`. Both may import
`errors` and `bytecode`.

## Parsing

Perl cannot be tokenized without context. After a value `/` divides; elsewhere it starts a
regex. `x` may be an operator or a name. Lark's contextual lexer handles this directly: in
each parser state only the terminals that could legally come next are considered.

Terminals are a Python table of `(priority, pattern)` in `grammar.py`. Keywords and
variables are word-bounded, so `$value` can never be read as `$val` followed by `ue`.

The expression rules mirror the table in `perldoc perlop`, one rule per precedence level.
Shift/reduce conflicts resolve to shift. That is deliberate: it gives list operators
(`join ",", @a`) and named unary operators (`length $x . "y"`) the greedy operands they
have in Perl.

The transformer runs inside the parser. No parse tree is built, and nested parentheses do
not consume Python stack.

Double-quoted strings are split into literal text and variable expressions, and each
expression is parsed by the same parser. Substitution replacements work the same way.

## Compiling

`CodeGenerator` is one mutable object holding the current instruction list, the lexical
scope, and the register counter. A nested block swaps in a fresh list for the duration of
a `with self._nested()`:

```python
from python_perl_tiny_vm import compile_safe_expression_or_raise
from python_perl_tiny_vm.disassembler import disassemble

print(disassemble(compile_safe_expression_or_raise("$val ? 1 : 0")))
# r0 = LoadInput(name='$val')
# r3 = LazyTernary(condition='r0', true_result='r1', false_result='r2')
#   true:
#     r1 = LoadConst(value=1)
#   false:
#     r2 = LoadConst(value=0)
# => r3
```

**Registers.** Temporaries are `r0`, `r1`, and so on, each written once. A Perl variable
owns one register for its whole life, such as `$x.3`, and assignment is a `Move`. An input
that the program assigns is loaded into a register of the same name at the start; one that
is only read is loaded where it is used.

**Context.** Every expression is compiled in a context. `"scalar"` and `"list"` are
Perl's. `"result"` applies to the program's value: lists stay lists, and matches give a
boolean. See the [language reference](language.md#results-and-context). The option
`is_scalar` replaces it with `"scalar"`.

**Match positions.** Perl keeps `pos` with a scalar. Here it belongs to the register of the
variable, and lives in a table of the interpreter. `variables_with_position()` finds the
variables that `m//g` or `pos` mentions, and the compiler emits `StoreMatchPosition` wherever
one of them gets a value, because that resets the position in Perl.

**Patterns with variables.** Such a pattern is put together in a register and translated when it
is used. The text around the variables is checked when the source is compiled, with a letter in
the place of each variable.

**Places.** An element is a register, the keys from there, and whether the register is that of a
variable (`_place`). One set of instructions reads, stores, deletes and tests an element that way,
so `$h{a}`, `$$r{a}[1]` and `$x[0]{a}` need no code of their own. `_container` gives the array,
hash or cell that a reference points to, in a register, and all instructions for arrays then
work on it: `push @{$$r{list}}, 1` is `LoadContainer` and `ListPush`.

**References to scalars.** A scalar variable normally lives in its register, and a reference is a
copy of it. `VariableUses` in `analysis.py` finds the variables that may change while there is a
reference to them. Only these live in a `Cell`, which the variable and its references share.
Elements have no cells, so a reference to one is refused if it could show the difference.

**Aliasing.** Perl's `foreach` aliases its variable to each element. For the items of one array,
`ForEach` keeps note of which element the item register stands for. `StoreItem` copies a new
value to the element, and a new value of the element shows in the register. If the body has moved
the items, a change is refused at run time. For other lists, bodies that assign the variable
are refused.

## Values

Python values stand in for Perl scalars.

| Perl               | Python                                      |
| ------------------ | ------------------------------------------- |
| integer (IV, UV)   | `int` within 64 bits                        |
| double (NV)        | `float`                                     |
| string             | `str`                                       |
| `undef`            | `None`                                      |
| comparison results | `bool`: number 1 or 0, string `"1"` or `""` |

`vm/coerce.py` holds the subtle part. As Perl does, arithmetic uses integers when both
operands are integral and the result fits in 64 bits, and doubles otherwise. A double below
2^53 counts as integral if it is whole. `undef` and partly numeric strings always force
doubles. Doubles print with 15 significant digits.

Arrays live in registers as Python lists, and hashes as a `Hash` from `vm/containers.py`. The value of
a reference is an `Array`, which has the list itself, a `Hash`, or a `Cell`. All of them change in
place, so an assignment to `@x` replaces the contents of the list and never the list, while `my @x`
makes a new one.

These classes derive from `ArrayReferenceValue`, `HashReferenceValue` and `ScalarReferenceValue`, which
callers use. A value of exactly one of the latter came from the caller, and storing in it raises an
error. That is how inputs stay unchanged without a copy of each. At the end, `Exporter` in
`vm/convert.py` makes values for the caller, for the result as well as for updates of `$self` and
arguments of functions. It limits depth and total size, and refuses data that refers to itself.

## Running

Each `Interpreter` runs one program once. A table maps instruction classes to methods.
Structured control flow uses a small signal enum: a handler returns `NEXT`, `LAST`, or
`RETURN` to unwind to the enclosing loop or program, and `None` to continue.

**Limits.** Each block charges its length to the step budget. Operations on large data
charge extra, so copying cannot be used to hide work. Sizes are checked _before_ the
result is built. `SafeExpressionLimitError` passes through Perl's `eval {}`.

**Errors.** Running a program raises `SafeExpressionVmError` or a subclass and nothing
else. Two fuzz tests hold it to that.

**Versions.** Programs carry `BYTECODE_VERSION`, and the interpreter refuses others.
Increase it when a stored program could be misunderstood: when an instruction changes its
fields or meaning. Adding an instruction does not need it.

## How correctness is tested

| Test                                          | What it establishes                                                                                                                      |
| --------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| `test_perl_conformance.py`                    | agreement with real Perl: a corpus, all operators over all pairs of edge values, and grids for `sprintf`, `split`, `substr`, and `index` |
| `test_sandbox.py`                             | limits, closed host access, and the error contract, with fuzzing                                                                         |
| `test_safe_expression_compiler_properties.py` | properties that must hold for generated values                                                                                           |
| `test_engine.py`                              | refusals and their messages; past regressions                                                                                            |
| `test_documentation.py`                       | everything these documents show                                                                                                          |
| the rest                                      | the registry, the CLI, bytecode, and larger idioms                                                                                       |

The conformance tests carry the most weight, because expected values written by hand record
what the author believed. To check a construct, add a line to `tests/data/perl_corpus.txt`;
it runs with 22 different values of `$val`, and Perl supplies the answers.

## Extending the language

To add a built-in function:

1. Add its name and argument count to `builtins.py`. If it is a named unary operator in
   Perl, add it to `NAMED_UNARY_FUNCTIONS` in `grammar.py`.
2. Implement the behaviour in `vm/`. For one argument, an entry in
   `strings.SCALAR_FUNCTIONS` and one in the compiler's `_SCALAR_FUNCTIONS` are enough.
   Otherwise add an instruction to `bytecode.py`, a handler to the interpreter's table, and
   a case to the compiler.
3. Charge for any work that grows with the size of the data.
4. Add corpus lines, including `undef`, empty, and out-of-range arguments.
5. Update the [language reference](language.md).

To add syntax, start in `grammar.py` with the right precedence level, add a node to
`ast.py` and its union, and follow the type checker: `mypy` in strict mode reports most of
what is missing.

If a case cannot be made to agree with Perl, refuse it: at compile time with
`SafeExpressionCompileError`, or at run time with `SafeExpressionUnsupportedError`.
