from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from easehr.database.base import Base
from easehr.database.mixins import TimestampMixin


class PasswordCredential(TimestampMixin, Base):
    """Store an optional local password credential for a user."""

    __tablename__ = "password_credentials"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id"),
        primary_key=True,
    )

    password_hash: Mapped[str] = mapped_column(
        String(256),
    )

    password_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.statement_timestamp(),
    )

    __table_args__ = (
        CheckConstraint(
            "password_hash ~ '^[$]argon2id[$]v=19[$]m=[0-9]+,t=[0-9]+,p=[0-9]+"
            "[$][A-Za-z0-9+/]{22}[$][A-Za-z0-9+/]{43}$'",
            name="argon2id_format",
        ),
    )


class EmailVerification(Base):
    """Store a single pending email verification per user."""

    __tablename__ = "email_verifications"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "users.id",
            ondelete="CASCADE",
        ),
        primary_key=True,
    )

    token_hash: Mapped[bytes] = mapped_column(
        unique=True,
    )

    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
    )

    __table_args__ = (
        CheckConstraint(
            "octet_length(token_hash) = 32",
            name="digest_size",
        ),
        CheckConstraint(
            "expires_at > issued_at",
            name="expiry",
        ),
    )
