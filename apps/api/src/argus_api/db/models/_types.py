"""Tiện ích kiểu cột dùng chung cho các model."""

from __future__ import annotations

from enum import StrEnum

from sqlalchemy import CheckConstraint


def enum_check(column: str, enum_cls: type[StrEnum], name: str | None = None) -> CheckConstraint:
    """CHECK (column IN (...)) sinh từ StrEnum — giá trị hợp lệ được CSDL bảo vệ."""
    values = ", ".join(f"'{m.value}'" for m in enum_cls)
    return CheckConstraint(f"{column} IN ({values})", name=name or f"{column}_valid")


def values_check(column: str, values: list[str], name: str | None = None) -> CheckConstraint:
    joined = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(f"{column} IN ({joined})", name=name or f"{column}_valid")
