"""Shared helpers for SQLAlchemy Enum columns."""

from collections.abc import Iterable
from enum import StrEnum
from typing import cast


def enum_values(enum_class: type[StrEnum]) -> list[str]:
    """The member values of a StrEnum, for ``Enum(..., values_callable=...)``.

    SQLAlchemy stores enum member *names* by default; passing this stores the
    member *values* (e.g. ``"admin"`` for ``UserRole.ADMIN``) in the column.
    """
    return [member.value for member in cast(Iterable[StrEnum], enum_class)]
