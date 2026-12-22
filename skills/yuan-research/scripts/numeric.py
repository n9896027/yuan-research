"""Shared, dependency-free checks for financial and chart inputs."""
from __future__ import annotations

import math
from typing import Any


def number(value: Any, field: str = "number", *, minimum: float | None = None,
           maximum: float | None = None, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError(f"INVALID_NUMBER: {field}")
    try:
        n = float(value)
    except (ValueError, OverflowError):
        raise ValueError(f"INVALID_NUMBER: {field}") from None
    if not math.isfinite(n):
        raise ValueError(f"NON_FINITE: {field}")
    if positive and n <= 0:
        raise ValueError(f"OUT_OF_RANGE: {field} must be positive")
    if minimum is not None and n < minimum or maximum is not None and n > maximum:
        raise ValueError(f"OUT_OF_RANGE: {field} outside [{minimum}, {maximum}]")
    return n


def rate(value: Any, field: str) -> float:
    return number(value, field, minimum=0, maximum=1)


def retained(value: Any, field: str) -> float:
    fraction = rate(value, field)
    if fraction == 1:
        raise ValueError(f"OUT_OF_RANGE: {field} must be < 1")
    return 1 - fraction


def count(value: Any, field: str, minimum: int = 1) -> int:
    n = number(value, field, minimum=minimum)
    if not n.is_integer() or n >= 2**53:
        raise ValueError(f"INVALID_COUNT: {field}")
    return int(n)


def items(value: Any, field: str) -> list:
    if not isinstance(value, list) or not value:
        raise ValueError(f"EMPTY_OR_INVALID_LIST: {field}")
    return value


def labels(value: Any, field: str) -> list[str]:
    names = items(value, field)
    if any(not isinstance(s, str) or not s.strip() for s in names):
        raise ValueError(f"INVALID_LABEL: {field}")
    if len({s.strip() for s in names}) != len(names):
        raise ValueError(f"DUPLICATE_LABEL: {field}")
    return names


def check_finite(value: Any) -> None:
    if isinstance(value, dict):
        for child in value.values():
            check_finite(child)
    elif isinstance(value, list):
        for child in value:
            check_finite(child)
    elif isinstance(value, float) and not math.isfinite(value):
        raise ValueError("NON_FINITE: invalid input or overflow")
