"""Shared helpers for SQLAlchemy Enum columns."""

from collections.abc import Iterable
from enum import StrEnum
from typing import cast

from sqlalchemy import Enum


def enum_values(enum_class: type[StrEnum]) -> list[str]:
    """The member values of a StrEnum, for ``Enum(..., values_callable=...)``.

    SQLAlchemy stores enum member *names* by default; passing this stores the
    member *values* (e.g. ``"admin"`` for ``UserRole.ADMIN``) in the column.
    """
    return [member.value for member in cast(Iterable[StrEnum], enum_class)]


def text_enum(enum_class: type[StrEnum]) -> Enum:
    """A column that holds one of the enum's values as plain text.

    PostgreSQL has enum types of its own. Adding a value to one takes a special
    migration, and SQLite has nothing like them, so neither database uses them.
    """
    return Enum(enum_class, values_callable=enum_values, native_enum=False)
