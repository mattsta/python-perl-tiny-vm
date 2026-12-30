"""The pre-built parser tables must be current, and must never be required."""

from __future__ import annotations

from pathlib import Path

from python_perl_tiny_vm.safe_expression.ast import NumericExpression
from python_perl_tiny_vm.safe_expression.parser_tables import (
    TABLES_PATH,
    load_parser,
    tables_key,
    write_tables,
)
from python_perl_tiny_vm.safe_expression.transformer import (
    SafeExpressionAstTransformer,
)


def test_shipped_tables_match_the_grammar_and_lark() -> None:
    with TABLES_PATH.open("rb") as file:
        key = file.readline()
    assert key.rpartition(b" ")[2] == tables_key().rpartition(b" ")[2], (
        "Run: uv run scripts/build-parser-tables.py"
    )


def test_tables_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "tables.bin"
    write_tables(path)
    parser = load_parser(SafeExpressionAstTransformer(), path)
    assert parser is not None
    assert isinstance(parser.parse("$val + 1"), NumericExpression)


def test_missing_or_stale_tables_are_ignored(tmp_path: Path) -> None:
    transformer = SafeExpressionAstTransformer()
    path = tmp_path / "tables.bin"
    assert load_parser(transformer, path) is None
    path.write_bytes(b"lark 0.0 grammar 0\nnot a pickle")
    assert load_parser(transformer, path) is None
