# Runbook

For people who run this package in something else, or who maintain it.

- [Adopting an existing corpus](#adopting-an-existing-corpus)
- [Going to production](#going-to-production)
- [Tuning limits](#tuning-limits)
- [Troubleshooting](#troubleshooting)
- [Upgrading](#upgrading)
- [Development](#development)
- [Releasing](#releasing)

## Adopting an existing corpus

Put one expression on each line of a text file. For expressions that span lines or need
particular inputs, use a JSON object per line instead:

```json
{ "expression": "$val[0] / $val[1]", "inputs": { "$val": [9, 4] } }
```

**1. See what is supported.** This only compiles; nothing runs.

```bash
perl-tiny-vm check corpus.txt
perl-tiny-vm check corpus.txt --json > support.json
```

Each refusal comes with a reason. The usual ones:

| Reason                    | What to do                                             |
| ------------------------- | ------------------------------------------------------ |
| `Unsupported function: X` | register `X`, or supply a fallback                     |
| `Unknown variable: $x`    | declare it with `variables=["x"]`                      |
| `Syntax error near ...`   | see [what is not supported](language.md#not-supported) |
| `Perl guesses what '['`   | write `${x}[...]` in the pattern instead of `$x[...]`  |

`check` knows only built-in functions. To include your registry, use
`engine.supports(source)` in a short script.

**2. Check the answers.** This runs each expression in both Perl and the VM, with a range
of values for `$val` unless you gave inputs.

```bash
perl-tiny-vm verify corpus.txt
```

> `verify` executes your expressions in a real Perl with your privileges. Do not use it on
> expressions from an untrusted source.

A mismatch is a bug: please report it. The exception is an expression that needs inputs
the default probe does not supply; these show up as `Missing VM input`, and a JSON line
with proper inputs settles them. Expressions that call registered functions or the
[metadata helpers](language.md#metadata-helpers) are skipped, because Perl does not have
them.

**3. Keep it that way.** Run both commands in CI. They exit with 1 if anything changed for
the worse.

## Going to production

- [ ] Compile every expression at startup, and fail or fall back then instead of on first
      use.
- [ ] Catch `SafeExpressionVmError` around evaluation. Nothing else escapes it.
- [ ] Set an `ExecutionPolicy` that fits your data.
- [ ] Set `allow_host_lookups=False` unless you need account names.
- [ ] If the expressions are not yours, read [SECURITY.md](../SECURITY.md) and run them in
      a separate process with a timeout.
- [ ] Log the expression with each failure. The exception describes the problem, not the
      source.

A quick health check for a deployment:

```console
$ perl-tiny-vm eval 'sprintf("%.2f", $val * 100)' --val 0.125
12.50
```

**What to monitor.** Count compile refusals, run-time errors, and limit errors separately.
Refusals should change only when the corpus does. Limit errors in normal traffic mean the
policy is too tight or an expression is running away.

**Threads and processes.** Share one engine between threads. The parser is built on first
use, which takes a few hundred milliseconds with the import; compile something during
startup so that no request pays for it.

## Tuning limits

Start with the defaults. If `SafeExpressionLimitError` appears for legitimate work, the
message says which limit was hit.

| Message                                                  | Setting             | Consider                                             |
| -------------------------------------------------------- | ------------------- | ---------------------------------------------------- |
| `exceeded N steps`                                       | `max_steps`         | a loop over long input needs about 10 steps per item |
| `string of N characters exceeds`, `too long`, `too wide` | `max_string_length` | binary payloads count one character per byte         |
| `list of N items exceeds`                                | `max_list_length`   | `split //` creates one item per character            |

For untrusted input, go the other way. Ordinary one-liners need fewer than 1,000 steps and
strings of a few thousand characters.

## Troubleshooting

Reproduce the problem on the command line first:

```bash
perl-tiny-vm eval 'EXPRESSION' --val VALUE          # what happens
perl-tiny-vm disasm 'EXPRESSION'                    # how it was understood
perl -e 'my $val = VALUE; print scalar(EXPRESSION)' # what Perl does
```

| Symptom                                     | Cause and remedy                                                           |
| ------------------------------------------- | -------------------------------------------------------------------------- |
| `Missing VM input: $x`                      | The caller did not pass `"$x"`. Input names include the sigil.             |
| `Expected a list, got str`                  | `$val[0]` or `@val` was used, but `$val` is not a Python list.             |
| `A list cannot be used as a string`         | `$val` is a list and was used alone. Use `$val[0]` or `"@val"`.            |
| `No registered external function`           | `evaluate_program` was called without the registry. Use an engine.         |
| `was passed a list where it takes a scalar` | Write `@val`, not `$val`, to expand a list into arguments.                 |
| `Name raised TypeError: ...`                | A registered function failed. The original exception is `error.__cause__`. |
| `Unsupported input type: bytes`             | Decode with `.decode("latin-1")`.                                          |
| `Wide character ... in binary data`         | Text was passed to `unpack` or a `Get...` function. Encode it first.       |
| `The program uses bytecode version ...`     | A stored program is from another release. Recompile it.                    |
| `int $x / 2` gives an odd result            | Perl reads this as `int($x / 2)`. Add parentheses.                         |
| One expression is slow                      | Look for nested quantifiers such as `(a+)+` in a regex.                    |
| The result differs from Perl                | Run `verify` on the expression and report the output.                      |

## Upgrading

1. Read [CHANGELOG.md](../CHANGELOG.md).
2. Run `check` on your corpus with the old and new versions and compare the JSON.
3. Run `verify` with the new version.
4. Delete stored programs, or let the version check reject them and recompile.

## Development

Requires [uv](https://docs.astral.sh/uv/). It installs Python if necessary.

```bash
git clone https://github.com/mattsta/python-perl-tiny-vm
cd python-perl-tiny-vm
uv sync
uv run pytest -n auto            # everything, a few seconds
uv run ruff check . && uv run ruff format --check . && uv run mypy
```

| Command                                        | Purpose                                   |
| ---------------------------------------------- | ----------------------------------------- |
| `uv run pytest tests/test_perl_conformance.py` | compare with `perl` from `PATH`           |
| `PERL=/path/to/perl uv run pytest ...`         | compare with another Perl                 |
| `REQUIRE_PERL=1 uv run pytest`                 | fail, instead of skipping, without Perl   |
| `PYTEST_PROFILE=full uv run pytest -n auto`    | 2,000 examples per property instead of 50 |
| `uv run pytest --cov`                          | coverage                                  |
| `uv run scripts/measure-speed.py --help`       | time to compile and run a corpus          |

**When CI fails.** A conformance failure prints the expression, the inputs, and both
answers. If it fails on one Perl version only, check `perldoc perldelta` before changing
the VM, which follows Perl 5.42. A Hypothesis failure prints a minimal example; add it as
an ordinary test before fixing the bug.

## Releasing

The public repository has one commit without the history of the development. That commit is the local branch
`public-release`, and is the `main` of the public repository. The local `main` has the full history and stays local.

Only the newest version is public. Each release replaces the one before it: the commit, the tag, and the files on GitHub.

> Never push the local `main`, or a tag on one of its commits: a tag uploads all the history behind it. This also rules out
> `git push --tags`, `--all` and `--mirror`.

1. Check that all tests pass on `main`, also with `PYTEST_PROFILE=full`.
2. In `CHANGELOG.md`, move the entries from _Unreleased_ to the new version and date.
3. Set the version: `uv version 0.2.0`, and the same in `__version__`. It uses semantic versioning. Before 1.0, a minor
   release may contain breaking changes.
4. If stored programs would be misread, increase `BYTECODE_VERSION`.
5. Commit on `main`, and stay on it. Make the public commit from its files, or replace it. The last command prints
   nothing, because the files are the same:

   ```bash
   git branch --force public-release \
     "$(git commit-tree 'main^{tree}' -m 'python-perl-tiny-vm 0.2.0')"
   git diff --stat main public-release
   ```

6. Replace the public `main` with it: `git push --force-with-lease origin public-release:main`.
7. When CI is green on GitHub, tag the public commit and push only that tag:
   `git tag v0.2.0 public-release && git push origin v0.2.0`.
8. Remove the release before it: delete it on the releases page of GitHub, and then its tag with
   `git push origin --delete v0.1.0`.

The tag starts the release workflow. It checks that the tag matches the version, runs the
tests, builds the packages, tests the wheel in a clean environment, and creates a GitHub
release with both files attached.

The workflow does not publish to PyPI. To add that, configure a
[trusted publisher](https://docs.pypi.org/trusted-publishers/) and a job that runs
`uv publish`.

**A bad release.** Correct it on `main`, and replace it with a new patch version in the same steps.
