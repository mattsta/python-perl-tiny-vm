# Start here

A small, sandboxed VM for Perl-style expressions, in pure Python. The promise to users: the answer is Perl's, or there is no
answer.

## What to read

1. `README.md`: what it does for users.
2. `docs/architecture.md`: how source text becomes a program, and how to add syntax and functions.
3. `docs/language.md`: what is supported, and where it differs from Perl. Keep it true with each change.
4. `CONTRIBUTING.md` and `docs/runbook.md`: tests, releases, and the public branch with one commit.

## Commands

| Command                                                              | Purpose                                         |
| -------------------------------------------------------------------- | ----------------------------------------------- |
| `uv run pytest -q -n 4`                                              | all tests, 15 seconds. They need `perl`         |
| `uv run ruff check . && uv run ruff format --check . && uv run mypy` | style and types                                 |
| `uv run perl-tiny-vm eval 'EXPRESSION' --val VALUE`                  | run one expression                              |
| `uv run perl-tiny-vm verify tests/data/perl_corpus.txt`              | compare all expressions of the corpus with Perl |

## Rules

- **Perl decides.** For a new feature or a wrong answer, add lines to `tests/data/perl_corpus.txt`, not values typed by hand.
- **Refuse what cannot be the same.** An error when compiling is better than an answer that is nearly right.
- **Nothing may reach files, processes, the network or Python.** Work that grows with its input counts against the limits.
- Everything runs as `uv run NAME`, without `python -m` and `python -c`.
- Increase `BYTECODE_VERSION` if stored programs would be misread.
- Changes that users notice get a line under _Unreleased_ in `CHANGELOG.md`.

## The largest user

`../exifmodern` has a generated copy of `src/`, and runs 3,891 expressions of ExifTool with it. After a change here, run these
there: `uv run scripts/sync-perl-vm.py`, `uv run scripts/build-tag-programs.py` and `uv run parity expressions`.
