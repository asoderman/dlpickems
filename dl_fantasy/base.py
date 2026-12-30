from datetime import datetime
from typing import Any, ClassVar

from sqlalchemy.orm import DeclarativeBase

from dl_fantasy.utc import UtcDateTime


class Base(DeclarativeBase):
    # The column type for each `Mapped[...]` that doesn't name one.
    type_annotation_map: ClassVar[dict[Any, Any]] = {datetime: UtcDateTime}
