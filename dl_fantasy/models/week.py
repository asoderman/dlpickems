from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Date, String
from sqlalchemy.orm import Mapped, mapped_column

from dl_fantasy.base import Base


class Week(Base):
    """A week people have drafted for. Created when the first of them starts.

    Which events belong to it follows from their dates (see ``services/weeks``),
    so moving an event needs no change here.
    """

    __tablename__: str = "weeks"

    id: Mapped[int] = mapped_column(primary_key=True)
    # The Monday of the week, in UTC.
    starts_on: Mapped[date] = mapped_column(Date, unique=True)
    # What every team of this week started with, whatever the setting is now.
    budget: Mapped[int] = mapped_column()
    scored_at: Mapped[datetime | None] = mapped_column()
    # Scored with every region's results in, or closed by an admin without them. The
    # next draft waits for this, and it stays even if matches change later.
    closed: Mapped[bool] = mapped_column(default=False)


class DraftSettings(Base):
    """What admins can change about drafting.

    At most one row; ``weeks.settings`` has the defaults.
    """

    __tablename__: str = "draft_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    # For weeks nobody has drafted for yet.
    budget: Mapped[int] = mapped_column()
    # How long after the week's first event starts teams can still be changed.
    lock_minutes: Mapped[int] = mapped_column()
    twitch_channel: Mapped[str] = mapped_column(String(25))
