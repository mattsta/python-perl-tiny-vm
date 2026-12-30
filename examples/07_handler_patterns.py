"""07 — production patterns for writing handlers.

Five recipes that come up over and over when wiring registered functions into a real
codebase:

1. **Closure-captured config** — handler reads a Python dict frozen at registration time
   (lookup tables, unit-conversion factors, etc).
2. **Class-method delegation** — handler is a bound method on a long-lived service
   object; useful when the handler needs database connections or caches.
3. **Third-party library wrapper** — handler defers to ``datetime`` / ``re`` /
   ``hashlib`` and exposes that as a Perl-callable name.
4. **Input validation + typed errors** — handler defends against malformed inputs and
   raises :class:`ExternalFunctionError` so the VM surfaces a clean message.
5. **Composable registries** — build a registry from multiple registration functions
   so different feature areas can register independently.

Run with::

    uv run examples/07_handler_patterns.py
"""

from __future__ import annotations

import hashlib
import math
import re
from datetime import UTC, datetime

from python_perl_tiny_vm import (
    ExternalFunctionError,
    ExternalScalar,
    FunctionRegistry,
    SafeExpressionVmError,
    compile_safe_expression,
    evaluate_program,
)

# ---- 1. closure-captured config ---------------------------------------------


def make_unit_converter(factors: dict[str, float]) -> FunctionRegistry:
    """Captures `factors` at construction. Each handler call reads it without args."""

    def to_meters(value: ExternalScalar) -> ExternalScalar:
        text = str(value or "")
        match = re.match(r"([+-]?[\d.]+)\s*(\w+)$", text)
        if match is None:
            return None
        magnitude, unit = float(match.group(1)), match.group(2)
        factor = factors.get(unit)
        if factor is None:
            return None
        return magnitude * factor

    registry = FunctionRegistry()
    registry.register_scalar("Acme::ToMeters", to_meters)
    return registry


# ---- 2. class-method delegation ---------------------------------------------


class TagDictionary:
    """A long-lived service. Holds an in-memory lookup table."""

    def __init__(self, mapping: dict[int, str]) -> None:
        self._mapping = mapping

    def lookup(self, value: ExternalScalar) -> ExternalScalar:
        return self._mapping.get(int(value or 0), f"unknown-{value}")


def register_tag_dictionary(
    registry: FunctionRegistry, dictionary: TagDictionary
) -> None:
    registry.register_scalar("Acme::TagName", dictionary.lookup)


# ---- 3. third-party library wrapper -----------------------------------------


def utc_iso(value: ExternalScalar) -> ExternalScalar:
    """Wrap stdlib datetime parsing as a Perl-callable helper."""
    if not isinstance(value, (int, float)):
        return None
    return datetime.fromtimestamp(float(value), tz=UTC).isoformat()


def md5_hex(value: ExternalScalar) -> ExternalScalar:
    return hashlib.md5(str(value or "").encode("utf-8")).hexdigest()


# ---- 4. input validation + typed errors -------------------------------------


def safe_log10(value: ExternalScalar) -> ExternalScalar:
    """Validates inputs and surfaces typed errors. The VM wraps ExternalFunctionError
    into SafeExpressionVmError so the caller sees a clean message."""
    if isinstance(value, bool) or value is None:
        raise ExternalFunctionError("Acme::Log10 requires a numeric value")
    try:
        numeric = float(value)
    except (TypeError, ValueError) as error:
        raise ExternalFunctionError(
            f"Acme::Log10 input is not numeric: {value!r}"
        ) from error
    if numeric <= 0:
        raise ExternalFunctionError(
            f"Acme::Log10 needs a positive value, got {numeric}"
        )
    return math.log10(numeric)


# ---- 5. composable registry assembly ----------------------------------------


def register_time_helpers(registry: FunctionRegistry) -> None:
    registry.register_scalar("Acme::UTCISO", utc_iso)


def register_hash_helpers(registry: FunctionRegistry) -> None:
    registry.register_scalar("Acme::MD5Hex", md5_hex)


def register_math_helpers(registry: FunctionRegistry) -> None:
    registry.register_scalar("Acme::Log10", safe_log10)


def build_app_registry(
    tags: TagDictionary, units: dict[str, float]
) -> FunctionRegistry:
    """A single entry point that pulls in every feature area's handlers."""
    registry = make_unit_converter(units)
    register_tag_dictionary(registry, tags)
    register_time_helpers(registry)
    register_hash_helpers(registry)
    register_math_helpers(registry)
    return registry


# ---- demo -------------------------------------------------------------------


def main() -> None:
    units = {"m": 1.0, "cm": 0.01, "mm": 0.001, "ft": 0.3048, "in": 0.0254}
    tags = TagDictionary({0: "Off", 1: "On", 2: "Auto"})
    registry = build_app_registry(tags, units)

    cases: list[tuple[str, str, dict[str, ExternalScalar]]] = [
        ("closure-captured config", "Acme::ToMeters($val)", {"$val": "12 in"}),
        ("class-method delegate", "Acme::TagName($val)", {"$val": 2}),
        ("stdlib wrapper (datetime)", "Acme::UTCISO($val)", {"$val": 0}),
        ("stdlib wrapper (hashlib)", "Acme::MD5Hex($val)", {"$val": "hello"}),
        ("validated math", 'sprintf("%.4f", Acme::Log10($val))', {"$val": 1000}),
    ]

    for label, source, inputs in cases:
        program = compile_safe_expression(source, registry=registry)
        if program is None:
            print(f"  [skip]  {label.ljust(30)}  did not compile")
            continue
        result = evaluate_program(program, inputs, registry=registry)
        print(f"  [ok]    {label.ljust(30)}  ->  {result!r}")

    # Negative case: validated handler raises a clean error. ExternalFunctionError
    # raised inside a handler is wrapped by the VM into SafeExpressionVmError so the
    # caller catches a single exception type regardless of which handler failed.
    bad_program = compile_safe_expression("Acme::Log10($val)", registry=registry)
    assert bad_program is not None
    try:
        evaluate_program(bad_program, {"$val": -1}, registry=registry)
    except SafeExpressionVmError as error:
        print()
        print(f"  validation rejected: {error}")


if __name__ == "__main__":
    main()
