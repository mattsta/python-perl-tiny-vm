"""09 — introspect parsed ASTs and compiled bytecode.

Two layers of inspection are useful in production:

* **AST walking** — :func:`parse_safe_expression` returns a tree of frozen dataclasses.
  Useful for static analysis: which functions does this expression call? Which inputs
  does it read?

* **Bytecode walking** — a :class:`SafeExpressionProgram` is a sequence of instruction
  dataclasses, some of which own nested blocks. Useful for debugging and cost estimates.

Run with::

    uv run examples/09_introspection.py
"""

from __future__ import annotations

from collections import Counter

from python_perl_tiny_vm import (
    SafeExpressionProgram,
    compile_safe_expression_or_raise,
    parse_safe_expression,
)
from python_perl_tiny_vm.disassembler import disassemble, walk_instructions
from python_perl_tiny_vm.safe_expression.ast import (
    AstNode,
    FunctionCall,
    ValReference,
    walk,
)
from python_perl_tiny_vm.safe_expression.bytecode import LoadInput


def called_functions(root: AstNode) -> list[str]:
    return [node.name for node in walk(root) if isinstance(node, FunctionCall)]


def val_indexes(root: AstNode) -> list[int]:
    indexes = {node.index for node in walk(root) if isinstance(node, ValReference)}
    return sorted(index for index in indexes if index is not None)


def inputs_read(program: SafeExpressionProgram) -> list[str]:
    return sorted(
        {
            instruction.name
            for instruction in walk_instructions(program)
            if isinstance(instruction, LoadInput)
        }
    )


def main() -> None:
    source = '$val[1] ? sprintf("%.2f bps (%dx)", $val[0] / $val[1], length($val[2])) : $prt[0]'
    print(f"--- AST: {source} ---")
    ast = parse_safe_expression(source)
    print(f"  root type       = {type(ast).__name__}")
    print(f"  total nodes     = {len(list(walk(ast)))}")
    print(f"  functions       = {called_functions(ast)}")
    print(f"  $val indexes    = {val_indexes(ast)}")

    program = compile_safe_expression_or_raise(source)
    print()
    print("--- bytecode ---")
    print(disassemble(program))

    print()
    print("--- statistics ---")
    kinds = Counter(type(item).__name__ for item in walk_instructions(program))
    for kind, count in kinds.most_common():
        print(f"  {count:3}  {kind}")
    print(f"  inputs read     = {inputs_read(program)}")


if __name__ == "__main__":
    main()
