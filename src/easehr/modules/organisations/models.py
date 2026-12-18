from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    PrimaryKeyConstraint,
    String,
    UniqueConstraint,
    func,
    text,
)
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


class Membership(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "memberships"
    __table_args__ = (
        PrimaryKeyConstraint("organisation_id", "id"),
        UniqueConstraint("organisation_id", "user_id"),
        ForeignKeyConstraint(
            ["organisation_id", "manager_id"],
            ["memberships.organisation_id", "memberships.id"],
        ),
        Index(
            "one_root_owner",
            "organisation_id",
            unique=True,
            postgresql_where=text("role='root_owner'"),
        ),
    )
    organisation_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    display_name: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(16))
    manager_id: Mapped[UUID | None]
    suspended: Mapped[bool] = mapped_column(server_default=text("false"))
    security_reviewer: Mapped[bool] = mapped_column(server_default=text("false"))


class CompanyEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "company_events"
    actor: Mapped[UUID]
    organisation_id: Mapped[UUID | None]
    action: Mapped[str] = mapped_column(String(16))
    allowed: Mapped[bool]
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.statement_timestamp()
    )


class OwnershipPlan(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "ownership_plans"
    __table_args__ = (
        Index(
            "one_ownership_plan",
            "organisation_id",
            unique=True,
            postgresql_where=text("state IN ('planned','standby','review','holding')"),
        ),
    )
    organisation_id: Mapped[UUID]
    incumbent: Mapped[UUID]
    successor: Mapped[UUID]
    hr: Mapped[UUID | None]
    reviewer: Mapped[UUID | None]
    state: Mapped[str] = mapped_column(String(16))
    ready_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class OwnershipEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "ownership_events"
    organisation_id: Mapped[UUID]
    plan_id: Mapped[UUID | None]
    actor: Mapped[UUID]
    subject: Mapped[UUID]
    action: Mapped[str] = mapped_column(String(24))
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
