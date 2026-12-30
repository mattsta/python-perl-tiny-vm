# Security

## Reporting a vulnerability

Please report privately through
[GitHub security advisories](https://github.com/mattsta/python-perl-tiny-vm/security/advisories/new),
not in a public issue. Include the expression, the inputs, and what it reaches or
exhausts. Fixes are made to the latest release.

## What the sandbox promises

An expression compiled and run by this package:

- cannot read or write files, open connections, start processes, or run Python code;
- cannot change its inputs, its registry, or later evaluations;
- stops with `SafeExpressionLimitError` if it exceeds its `ExecutionPolicy`;
- raises only `SafeExpressionError` and its subclasses.

A way around any of these is a vulnerability.

## What it does not promise

**Time spent in a regular expression.** Patterns run in Python's `re` module, which can
take exponential time on patterns such as `/^(a+)+$/` and cannot be interrupted. If
expressions, or the data they match, come from someone you do not trust, evaluate them in
a separate process and kill it after a timeout.

**An exact memory bound.** Limits apply to each string and list, not to their total. For
hostile input, also limit the process, for example with a container or `RLIMIT_AS`.

**Registered functions.** They are your code, called with values the expression chooses.
Validate arguments as you would any external input.

**Account names.** `getpwuid` and `getgrgid` look up names on the host. Turn this off with
`ExecutionPolicy(allow_host_lookups=False)`.

**Stored programs.** Unpickling can run arbitrary code. Load only pickles you made.

**Verification.** `perl-tiny-vm verify` and the `verification` module run expressions in a
real, unsandboxed Perl. Use them only on expressions you trust.

## Settings for untrusted expressions

```python
from python_perl_tiny_vm import ExecutionPolicy, ExpressionEngine

engine = ExpressionEngine(
    policy=ExecutionPolicy(
        max_steps=10_000,
        max_string_length=100_000,
        max_list_length=10_000,
        allow_host_lookups=False,
    )
)
```

Run it in a process that has a timeout and a memory limit.
