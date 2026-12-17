from sqlalchemy import CheckConstraint, String
from sqlalchemy.orm import Mapped, mapped_column

from easehr.database.base import Base
from easehr.database.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Organisation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Represent an organisation registered on EaseHR."""

    __tablename__ = "organisations"

    __table_args__ = (
        CheckConstraint(
            "name ~ '[^[:space:]]'",
            name="name_not_blank",
        ),
    )

    name: Mapped[str] = mapped_column(
        String(255),
    )
