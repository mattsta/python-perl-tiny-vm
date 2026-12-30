# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions
follow [Semantic Versioning](https://semver.org/).

## Unreleased

## 0.2.0 - 2026-12-30

### Added

- Hashes, arrays and scalars change through elements, slices and references, with Perl's autovivification: `$h{a}{b} = 1`,
  `push @{$$r{list}}, \%h`, `@h{'a', 'b'} = ...`, `@$r = ...`, `delete $h{a}`, `exists $h{a}`.
- `keys`, `values`, `each`, and `%h` as a list, a number or a condition. Hashes keep the order in which keys were added.
- `Get32s` reads a signed number of 32 bits in the byte order that the program has set.
- `sort` with a block, `$#$ref`, `undef @x`, `undef %h`, `my (%a, @b)`, slices as targets, and `for ($x) { s/a/b/ }`.
- `map` and `grep` may change `$_` if it is an item of one array.
- `require 'file.pl'` is ignored like `require Module`, and `shift` without an argument takes from `@_`.
- `verify` compares the contents of hashes and nested data, and accepts nested inputs.

### Changed

- References share data with the variable instead of having a copy of it. Changing data of the caller through one raises
  `SafeExpressionUnsupportedError`; inputs never change.
- A result, or an argument of a function, that refers to itself raises `SafeExpressionUnsupportedError`, and one that is
  nested more than 200 levels deep raises `SafeExpressionLimitError`.
- The bytecode version is 4. Stored programs have to be compiled again.
- Compiling is about a tenth faster.

### Fixed

- `Get8u`, `Get16u` and `Get32u` after the end of the data fail with the message of Perl.
- `$x[$i++] += 1`, `$x[$i++] =~ s/a/b/` and the like computed the index twice.
- `(@x, shift @x)` lost the first item, and `my (@x, $y) = (1, 2)` gave `$y` a value.
- `$x--` gave 0 and not `undef` for an undefined variable.
- A program that ends with a loop returns what Perl returns: an empty text for `foreach`, and the last value of the condition for
  `while` and `until`. It returned `undef`.
- `shift` and `pop` without an array are refused if the arguments of the subroutine were not given.
- `foreach (@x)` visits items that its body adds, and shows changes of the array in the loop variable.
- `@{$x}[0]` and `@{$x}` in strings, `map { { a => 1 } } ...`, `{ 'a', 1 }`, and `@$x` for an undefined `$x`.
- Filling an array one element at a time used steps that grew with the square of its size.

## 0.1.0 - 2026-12-26

First public release.

### Added

- A compiler and sandboxed VM for a subset of Perl 5, tested against real Perl.
- Statements: `if`/`elsif`/`else`, `while` and `foreach` blocks, C-style `for (;;)` loops, and statement modifiers.
- Regular expressions with captures, `s///e` and `tr///`, and `map`, `grep`, `sort` without a block, `split`, `sprintf`, `pack` and
  `unpack`.
- Numbers and text as in Perl: number formatting, numeric strings, operator precedence, and results of comparisons.
- Hashes: `my %h = (...)`, `$h{key}`, `{ key => value }`, `[ ... ]`, and a `%val` input.
- Groups in `pack` and `unpack` templates, such as `(H2)6` and `(a2 n)*`.
- `m//g` in scalar context, `pos($x)`, and `pos($x) = n`.
- Variables in patterns: `/^$x/`, `/[${x}]/`, `/$$self{Field}/`.
- `$#x = n`, and `delete $$self{Field}`, which `ContextUpdate.is_deleted` reports.
- `is_scalar`, for programs that give what Perl's `scalar(...)` gives.
- `$_` as a declared input.
- Classes whose methods are made on first use, so that importing the package is faster.
- `ExpressionEngine`, which combines a function registry, limits, and a compile cache.
- `FunctionRegistry` with five kinds of function and decorators for each.
- `ExecutionPolicy` limits on steps, string length, list length, and host lookups.
- `\u`, `\l`, `\U`, `\L` and `\E` in strings and replacements, and `split` of `$_`.
- `ExecutionPolicy(byte_strings=True)`, for code that works on bytes: only ASCII has letters
  and spaces.
- `ExecutionPolicy(require_context=True)`, which makes an unsupplied `$$self{...}` field an
  error instead of `undef`.
- `implicit_inputs`, for functions that read state such as the current byte order.
- Parser tables built ahead of time, which halve the time to the first result.
- `compile_safe_expression_or_raise`, and errors that give a reason and a position.
- The `perl-tiny-vm` command: `eval`, `check`, `disasm`, and `verify`.
- `verification`, for comparing any corpus with a real Perl.
