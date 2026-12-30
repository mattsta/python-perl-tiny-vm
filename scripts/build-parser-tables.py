"""Write the pre-built parser tables. Run after changing the grammar or upgrading Lark."""

from __future__ import annotations

from python_perl_tiny_vm.safe_expression.parser_tables import TABLES_PATH, write_tables

if __name__ == "__main__":
    write_tables()
    print(f"wrote {TABLES_PATH}")
