# Contributing

Bug reports and changes are welcome from individuals. Please read the
[license](LICENSE) first; contributions are accepted under the same terms.

## Reporting a wrong answer

The most useful report is a difference from Perl:

```bash
echo '{"expression": "YOUR EXPRESSION", "inputs": {"$val": 1}}' | perl-tiny-vm verify -
```

Include the output and `perl -v`. (`verify` runs the expression in a real Perl.)

## Making a change

```bash
uv sync
uv run pytest -n auto
uv run ruff check . && uv run ruff format . && uv run mypy
```

- **Let Perl decide.** For language behaviour, add lines to `tests/data/perl_corpus.txt`
  in preference to writing expected values by hand.
- **Refuse what you cannot reproduce.** An error is better than an answer that is nearly
  right.
- **Bound the work.** Anything whose cost grows with its input must charge the step budget
  and check sizes before allocating.
- **Update the documents.** The test suite runs their examples.
- Add a line under _Unreleased_ in the [changelog](CHANGELOG.md).

[docs/architecture.md](docs/architecture.md) explains the design and how to add functions
and syntax. [docs/runbook.md](docs/runbook.md#development) lists the test commands.
