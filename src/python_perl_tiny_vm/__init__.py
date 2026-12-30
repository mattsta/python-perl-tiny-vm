"""Compile and run a useful subset of Perl expressions in pure Python.

Most applications need one class::

    from python_perl_tiny_vm import ExpressionEngine

    engine = ExpressionEngine()
    engine.evaluate('sprintf("%.2f", $val * 100)', {"$val": 0.125})  # '12.50'

The function API underneath it — :func:`compile_safe_expression` and
:func:`evaluate_program` — is equally public. Register your own Perl-callable helpers on a
:class:`FunctionRegistry`, bound resource use with :class:`ExecutionPolicy`, and catch
:class:`SafeExpressionError` for every failure the package raises.
"""

from __future__ import annotations

from python_perl_tiny_vm.engine import ExpressionEngine
from python_perl_tiny_vm.errors import (
    SafeExpressionCompileError,
    SafeExpressionError,
    SafeExpressionLimitError,
    SafeExpressionSyntaxError,
    SafeExpressionUnsupportedError,
    SafeExpressionVmError,
)
from python_perl_tiny_vm.external_functions import (
    ExternalContextUpdate,
    ExternalEffectResult,
    ExternalFoundTag,
    ExternalFunction,
    ExternalFunctionError,
    ExternalFunctionSignature,
    ExternalHashEntry,
    ExternalHashReference,
    ExternalScalar,
    ExternalScalarReference,
    ExternalValue,
    FunctionRegistry,
)
from python_perl_tiny_vm.policy import ExecutionPolicy
from python_perl_tiny_vm.safe_expression.bytecode import (
    ArrayReferenceValue,
    ContextUpdate,
    FoundTagUpdate,
    HashReferenceEntry,
    HashReferenceValue,
    InputName,
    SafeExpressionProgram,
    SafeExpressionResult,
    ScalarReferenceValue,
    VmInputs,
    VmScalar,
    VmValue,
)
from python_perl_tiny_vm.safe_expression.facade import (
    compile_safe_expression,
    compile_safe_expression_or_raise,
    parse_safe_expression,
)
from python_perl_tiny_vm.safe_expression_context import apply_context_updates
from python_perl_tiny_vm.safe_expression_vm import (
    evaluate_program,
    evaluate_program_with_effects,
    perl_string,
)
from python_perl_tiny_vm.vm.convert import EvaluateInputs, EvaluateInputValue

__version__ = "0.2.0"

__all__ = [
    "ArrayReferenceValue",
    "ContextUpdate",
    "EvaluateInputValue",
    "EvaluateInputs",
    "ExecutionPolicy",
    "ExpressionEngine",
    "ExternalContextUpdate",
    "ExternalEffectResult",
    "ExternalFoundTag",
    "ExternalFunction",
    "ExternalFunctionError",
    "ExternalFunctionSignature",
    "ExternalHashEntry",
    "ExternalHashReference",
    "ExternalScalar",
    "ExternalScalarReference",
    "ExternalValue",
    "FoundTagUpdate",
    "FunctionRegistry",
    "HashReferenceEntry",
    "HashReferenceValue",
    "InputName",
    "SafeExpressionCompileError",
    "SafeExpressionError",
    "SafeExpressionLimitError",
    "SafeExpressionProgram",
    "SafeExpressionResult",
    "SafeExpressionSyntaxError",
    "SafeExpressionUnsupportedError",
    "SafeExpressionVmError",
    "ScalarReferenceValue",
    "VmInputs",
    "VmScalar",
    "VmValue",
    "__version__",
    "apply_context_updates",
    "compile_safe_expression",
    "compile_safe_expression_or_raise",
    "evaluate_program",
    "evaluate_program_with_effects",
    "parse_safe_expression",
    "perl_string",
]
