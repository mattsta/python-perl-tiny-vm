# Language reference

The VM implements a subset of Perl 5, following the behaviour of Perl 5.42. The rule is
that a program either gives Perl's answer or is refused. The
[deliberate differences](#deliberate-differences) are listed below; anything else is a
bug.

## Supported syntax

| Area          | Supported                                                                                                                                  |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| Literals      | integers, `0x1f`, `0b101`, `017`, `1_000`, decimals, exponents, `'...'`, `"..."`, `q()`, `qq()`, `qw()`, `undef`                           |
| Interpolation | `$x`, `$x[1]`, `$x[$i]`, `@x`, `@x[0,1]`, `$$ref{key}`, `$ref->{key}`, `$h{key}`, `@h{...}`, `${x}`, `@{$ref}`, `$1`, `$&`                 |
| Escapes       | `\t \n \r \f \b \a \e`, `\x41`, `\x{263a}`, `\101`, `\o{}`, `\c[`, `\N{U+263A}`, `\$`, `\@`                                                |
| Variables     | `my $x`, `my @x`, `my %h`, `my ($a, %b, @c)`, `$_`, `$1`..., `$&`, `$^O`, `$#x`, `$$self{...}`, `$Pkg::name`; `$#x = 2` changes the length |
| Lists         | `(1, 2)`, `1..5`, `@x[1, 2]`, `(split /,/, $x)[0]`, list assignment, swapping, `(0) x 5`                                                   |
| Hashes        | `$h{key}`, `$h{a}{b}[1]`, `@h{...}`, `%h` as a list, a number or a condition, `{ %h, key => 1 }`, `delete`, `exists`, `each`               |
| References    | `\$x`, `\@x`, `\%h`, `$$ref`, `@$ref`, `%$ref`, `@{$ref}`, `$ref->[0]`, `$ref->{key}`, `$$ref{a}{b}`, `@$ref{...}`, `@$ref[0,1]`, `$#$ref` |
| Statements    | `if`/`elsif`/`else`, `unless`, `while`, `until`, `foreach`, bare blocks, and the `if`/`unless`/`while`/`until`/`foreach` modifiers         |
| Control       | `return`, `next`, `last`, `do { }`, `eval { }`, `die`                                                                                      |

### Operators

All of these have Perl's precedence and associativity, from tightest to loosest:

```text
->   ++ --   **   ! ~ \ unary+ unary-   =~ !~   * / % x   + - .   << >>
named unary operators   < > <= >= lt gt le ge   == != <=> eq ne cmp   &   | ^
&&   || //   ..   ?:   = += -= *= /= .= %= x= **= &= |= ^= <<= >>= &&= ||= //=   ,
not   and   or xor
```

So named unary functions take everything down to a comparison as their operand, exactly as
in Perl, which surprises people:

```console
$ perl-tiny-vm eval 'int $val / 2' --val 7
3
$ perl-tiny-vm eval 'int($val) / 2' --val 7
3.5
```

### Functions

| Kind    | Functions                                                                                                                |
| ------- | ------------------------------------------------------------------------------------------------------------------------ |
| Numeric | `abs atan2 cos exp hex int log oct sin sqrt`                                                                             |
| String  | `chr index join lc lcfirst length ord reverse rindex sprintf substr uc ucfirst`                                          |
| List    | `grep map pop push reverse scalar shift sort splice split unshift`; `sort` also with a block                             |
| Hash    | `delete each exists keys values`                                                                                         |
| Pattern | `m//`, `s///`, `tr///`, `split`, `pos`                                                                                   |
| Binary  | `pack unpack`                                                                                                            |
| Other   | `defined die getgrgid getpwuid ref undef`; `require` is accepted and ignored, and so is `warn` without a function for it |

`sprintf` supports `%c %s %d %i %u %o %x %X %b %B %e %E %f %F %g %G %%`, flags, width,
precision, `*`, and explicit positions such as `%2$s`.

`pack` and `unpack` support `a A Z H h B b`, `c C n N v V s S l L q Q f d` with `<` and
`>`, and `x X`, each with a count or `*`, and groups such as `(H2)6` and `(a2 n)*`. `pack`
also supports `U` and `W`.

### Hashes, arrays and references

Hashes, arrays and scalars change through elements, slices and references, and all references
to one thing see each change. `my` in a loop makes a new variable in each round. As in Perl,
an element that is missing on the way becomes a hash or an array, also when it is only read:

```console
$ perl-tiny-vm eval 'my %h; push @{$h{list}}, $_ foreach 1, 2; my $r = \%h; $$r{n} = 3; \%h'
{"hash_ref": {"list": {"array_ref": [1, 2]}, "n": 3}}
$ perl-tiny-vm eval 'my %h = (b => 2, a => 1); map { "$_=$h{$_}" } sort keys %h'
a=1
b=2
```

`keys`, `values`, `each` and `%h` as a list have the order in which the keys were added. In
Perl the order is random, so a program that depends on it has no right answer. Use `sort keys`.

**Data of the caller never changes.** A program may change its own variables, `@val` and `%val`
included. What it reaches from an input through a reference belongs to the caller, who would
not see a change. In Perl, the caller would. So `$$val{key} = 1` and `push @{$val[0]{list}}, 1`
raise `SafeExpressionUnsupportedError`. Copy the data first: `my %copy = %$val`. Fields of
`$self` are changed by their path, as in `$$self{Field}{key} = 1`, and `push @{$$self{List}}, 1`
works if the field was empty or the program itself put an array there.

**Results are copies.** Where two places of the data refer to one array, the result has two
separate arrays. Data that refers to itself can be used in a program, but as a result it
raises `SafeExpressionUnsupportedError`.

### Regular expressions

Patterns are translated to Python's `re` syntax. Flags `i m s x a` work everywhere, `g`,
`e`, and `r` work with `s///`, and `g` works with `m//`.

In scalar context, `m//g` finds one match after the other in a scalar variable. `pos($x)`
tells where the last one ended, `pos($x) = n` sets the place, and an assignment to the
variable resets it, all as in Perl:

```console
$ perl-tiny-vm eval 'my @ends; while ($val =~ /\d+/g) { push @ends, pos($val) } @ends' --val "10 mm x 7"
2
9
```

A pattern may contain `$x`, `${x}`, `@x`, `$1`, `$h{key}` and `$$self{Field}`. It is then
translated when it runs, and a value that is not a supported pattern raises
`SafeExpressionUnsupportedError`. Where a bracket follows a variable, as in `/$x[ab]/`, Perl
guesses whether it is an index. Write `/${x}[ab]/` instead.

Beyond the common core this includes `\A \z \Z \h \v \R \N`, lookaround, named groups
`(?<n>...)` with `\k<n>`, `\g1` and `\g{1}`, possessive and atomic groups, and POSIX classes
such as `[[:alpha:]]`.

### Metadata helpers

These functions are not part of Perl. They follow the conventions of Perl metadata tools.

| Function                                                                  | Result                                                                                                                                           |
| ------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| `IsInt($x)`                                                               | whether `$x` is written as an integer                                                                                                            |
| `IsFloat($x)`                                                             | whether `$x` is written as a number; a decimal comma in a variable becomes a point                                                               |
| `ToFloat($x, ...)`                                                        | converts variables in place to the first number they contain, or `undef`                                                                         |
| `Get8u Get16u Get16s Get32u Get32s GetFloat GetDouble` `($data, $offset)` | a number read from binary data                                                                                                                   |
| `Set16s($x)`                                                              | two bytes                                                                                                                                        |
| `GetByteOrder() SetByteOrder($o) ToggleByteOrder()`                       | the `$byte_order` used by the above. `$o` is `II`, `MM`, or begins with `Little` or `Big`; for anything else nothing changes and the result is 0 |

## Results and context

Perl evaluates code in scalar or list context. The value of a whole program is a mixture
that suits a Python caller: something that produces a list returns a list, while a match
returns true or false and `reverse $string` reverses the string.

```console
$ perl-tiny-vm eval 'split //, $val' --val abc
a
b
c
$ perl-tiny-vm eval 'reverse $val' --val abc
cba
$ perl-tiny-vm eval 'scalar(split //, $val)' --val abc
3
```

Without parentheses, a final `a, b` is Perl's comma operator and returns `b`.

If the code around an expression assigns it to a scalar, use
`ExpressionEngine(is_scalar=True)`, or the argument `is_scalar` of the compile functions. The
value is then what `scalar(...)` gives: the number of items of an array or a `split`, and the
last item of `(1, 2)`.

`m//g` as the value of a program is refused without `is_scalar`, because it finds one match
in one context, and all of them in the other.

## Deliberate differences

**Stricter than Perl.** These are errors here and not in Perl:

- Reading an input that was not supplied. Fields such as `$$self{Missing}` are `undef`.
- Reading `$_` where nothing in the program sets it, unless it is declared as an input with
  `variables=["_"]`.
- `pos`, or `m//g` in scalar context, for anything but a scalar variable. This includes the
  variable of a `foreach`, `map` or `grep` over an array, because the position would belong to
  the item of the array.
- Using an undeclared variable, including an unknown `@name` in a string. `"me@example.com"`
  must be written `"me\@example.com"`.
- Using a list or reference as a number or string. Only a match may have a reference: its text
  is like `ARRAY(0x0)`, with 0 for the address.
- `chr` of a value above `0x10FFFF`.

**Refused while compiling**, because the VM could not be sure to give Perl's answer:

- A reference to one element or loop item (`\$a[0]`) if elements may change afterwards. A
  reference to a whole array, hash or scalar variable has no such limit, except that `pos` of a
  scalar cannot be combined with a reference that may change it.
- `exists` and `delete` for elements of an array, `exists` for a field of `$self`, `keys` of an
  array, and several keys in one pair of braces (`$h{1, 2}`).
- `foreach`, `map` and `grep` that change their items, unless these are the items of one array or
  slice, or `foreach` has one variable.
- A slice as a target of a list assignment, unless it is the last one.
- An assignment whose value may remove the element that it is assigned to
  (`$h{a} .= delete $h{a}`), or whose list may contain it (`@{$a[0]} = @a`).
- `sort` with a block that does more than compare, or where `my $a` or `my $b` hides Perl's.
- `each` as a condition without a variable for the key.
- `$_[0] = ...`, which changes an argument for the caller of a subroutine. `my ($x) = @_` makes a copy to change.

**Refused while running**, as `SafeExpressionUnsupportedError`:

- Magical increment (`$x = "az"; $x++`), ranges of strings (`"a".."e"`), and hexadecimal float
  formats (`%a`).
- `& | ^ ~` on strings held in variables that the program also reads elsewhere. Perl then
  chooses between numbers and characters by how the variables were used before. Write
  `$x + 0` to combine them as numbers.
- Changing data of the caller through a reference.
- A result that refers to itself, or has a reference to a reference.
- A string used as a reference in data of the program, and changing something through it.
- `each` after keys were added to the hash, and changing a loop item after the loop moved the
  items of its array, as with `shift`.

**Looser than Perl:**

- As a whole expression, `$val mm` means `"$val mm"`.
- `require` and `use` do nothing. `warn` discards its message, unless the host registered a function
  named `warn`: then it gets the message.
- `$$x` and `@$x` on an input that is not a reference return it, so callers can pass either.
- `@$x` and `%$x` are empty if `$x` is `undef`, as without `use strict`.

**Different in detail:**

- Hashes keep the order in which their keys were added.
- A loop over `@_` that changes its items changes them for the program, but not for the caller of a subroutine.
- Reading `$$val{a}{b}` does not add `a` to an input, although Perl adds it.
- The items of a list are copied one after the other. Perl keeps the elements themselves until
  the list is complete, so it sees a change that a later item makes: `($h{a}, $h{a} = 5)` is
  `(5, 5)` in Perl.
- An assignment such as `$x[1] ||= shift @$r` finds its element again after it has the value. That
  matters only if `$r` refers to `@x`.
- A block of `sort` has to give one consistent order. If it does not, Perl's result is another.
- `$1` and friends keep their values when a block ends; Perl restores the outer ones.
- `[[:alpha:]]` and the other POSIX classes match ASCII only.
- Strings are character strings, so `\w`, `uc`, and `/i` use Unicode rules. With
  `ExecutionPolicy(byte_strings=True)` they are bytes, and only ASCII letters count.
- Perl before 5.42 sometimes prints more digits for doubles above 2^53.

## Not supported

`sub`, `sort` with the name of a function, `%h{...}` slices, `$ref->@*`, `local` for anything but
`$_`, `our`, objects, file and process functions, `print`, string `eval`, heredocs, formats,
`do { } while`, loop labels, chained comparisons (`1 < $x < 5`), `~~`, `wantarray`,
`sprintf "%v"`, `\Q` in strings and patterns, variables in the separator of `split`,
`\p{...}`, `\G`, `\K`, recursion and code blocks in patterns, and `m//gc`.

`perl-tiny-vm check FILE` tells you which of your own expressions are affected.
