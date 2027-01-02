from datetime import date, datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Double,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    PrimaryKeyConstraint,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from easehr.database.base import Base
from easehr.database.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Organisation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    onboarding_mode: Mapped[str] = mapped_column(
        Text, server_default=text("'disabled'")
    )
    onboarding_revision: Mapped[int] = mapped_column(server_default=text("1"))
    vacancy_ai_enabled: Mapped[bool] = mapped_column(server_default=text("true"))
    """Represent an organisation registered on EaseHR."""

    __tablename__ = "organisations"

    __table_args__ = (
        CheckConstraint(
            "name ~ '[^[:space:]]'",
            name="name_not_blank",
        ),
    )

    careers_id: Mapped[UUID] = mapped_column(
        unique=True, server_default=func.gen_random_uuid()
    )
    personal_workspace: Mapped[bool] = mapped_column(server_default=text("false"))
    require_join_keys: Mapped[bool] = mapped_column(server_default=text("false"))
    reviewer_established: Mapped[bool] = mapped_column(server_default=text("false"))
    domain: Mapped[str | None] = mapped_column(String(253), unique=True)
    name: Mapped[str] = mapped_column(
        String(255),
    )


class Membership(UUIDPrimaryKeyMixin, Base):
    site_epoch: Mapped[UUID] = mapped_column(server_default=text("gen_random_uuid()"))
    employment_version: Mapped[int] = mapped_column(server_default=text("1"))
    paused_by: Mapped[UUID | None]
    terminated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __tablename__ = "memberships"
    __table_args__ = (
        PrimaryKeyConstraint("organisation_id", "id"),
        UniqueConstraint("organisation_id", "user_id"),
        UniqueConstraint("organisation_id", "employee_number"),
        ForeignKeyConstraint(
            ["organisation_id", "position_id"],
            ["positions.organisation_id", "positions.id"],
        ),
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
    employee_number: Mapped[str | None] = mapped_column(String(18))
    position_id: Mapped[UUID | None]
    role: Mapped[str] = mapped_column(String(16))
    manager_id: Mapped[UUID | None]
    suspended: Mapped[bool] = mapped_column(server_default=text("false"))
    security_reviewer: Mapped[bool] = mapped_column(server_default=text("false"))


class CompanyEvent(UUIDPrimaryKeyMixin, Base):
    invitation_id: Mapped[UUID | None]
    operator_name: Mapped[str | None] = mapped_column(Text)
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


class Signup(Base):
    __tablename__ = "signups"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    fingerprint: Mapped[bytes] = mapped_column(unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    challenge: Mapped[UUID | None]
    seed: Mapped[bytes | None]
    attempts: Mapped[int] = mapped_column(server_default=text("0"))


class CompanyRequest(Base):
    __tablename__ = "company_requests"
    applicant: Mapped[UUID] = mapped_column(primary_key=True)
    owner_email: Mapped[str | None] = mapped_column(String(254))
    domain: Mapped[str] = mapped_column(String(253))
    name: Mapped[str] = mapped_column(String(150))
    display_name: Mapped[str] = mapped_column(String(100))
    fingerprint: Mapped[bytes] = mapped_column(unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Position(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "positions"
    __table_args__ = (
        UniqueConstraint("organisation_id", "id"),
        UniqueConstraint("organisation_id", "department", "title"),
    )
    organisation_id: Mapped[UUID] = mapped_column(ForeignKey("organisations.id"))
    department: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(100))
    active: Mapped[bool] = mapped_column(server_default=text("true"))


class Invitation(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "invitations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organisation_id", "position_id"],
            ["positions.organisation_id", "positions.id"],
        ),
        Index(
            "one_pending_invitation",
            "organisation_id",
            "email",
            unique=True,
            postgresql_where=text("state IN ('requested','sent')"),
        ),
    )
    organisation_id: Mapped[UUID]
    issuer: Mapped[UUID]
    approver: Mapped[UUID | None]
    email: Mapped[str] = mapped_column(String(254))
    display_name: Mapped[str] = mapped_column(String(100))
    position_id: Mapped[UUID]
    manager_id: Mapped[UUID | None]
    role: Mapped[str] = mapped_column(String(16))
    state: Mapped[str] = mapped_column(String(16))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    fingerprint: Mapped[bytes | None] = mapped_column(unique=True)


class EmploymentHistory(Base):
    __tablename__ = "employment_history"
    organisation_id: Mapped[UUID] = mapped_column(primary_key=True)
    member_id: Mapped[UUID] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    actor: Mapped[UUID | None]
    action: Mapped[str] = mapped_column(String(16))
    position_id: Mapped[UUID | None]
    manager_id: Mapped[UUID | None]
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class EmployeeDocument(Base):
    __tablename__ = "employee_documents"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organisation_id", "member_id"],
            ["memberships.organisation_id", "memberships.id"],
        ),
        Index("document_scope", "organisation_id", "member_id"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    organisation_id: Mapped[UUID]
    member_id: Mapped[UUID]
    category: Mapped[str] = mapped_column(String(16))
    expires_on: Mapped[date] = mapped_column(Date)
    sealed: Mapped[bytes]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DocumentReceipt(Base):
    __tablename__ = "document_receipts"
    __table_args__ = (
        Index("receipt_scope", "organisation_id", "storage_id", "state", "started_at"),
    )
    document_id: Mapped[UUID] = mapped_column(primary_key=True)
    organisation_id: Mapped[UUID]
    storage_id: Mapped[bytes]
    digest: Mapped[bytes]
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    state: Mapped[str] = mapped_column(String(12), server_default="pending")
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DocumentEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "document_events"
    actor: Mapped[UUID]
    organisation_id: Mapped[UUID]
    member_id: Mapped[UUID]
    document_id: Mapped[UUID | None]
    action: Mapped[str] = mapped_column(String(16))
    allowed: Mapped[bool]
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class LeavePolicy(Base):
    __tablename__ = "leave_policies"
    organisation_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id"), primary_key=True
    )
    year: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    annual: Mapped[int]
    sick: Mapped[int]
    parental: Mapped[int]
    weekdays: Mapped[list[int]] = mapped_column(ARRAY(Integer))
    holidays: Mapped[list[date]] = mapped_column(ARRAY(Date))
    author: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class LeaveRequest(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "leave_requests"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organisation_id", "year", "version"],
            [
                "leave_policies.organisation_id",
                "leave_policies.year",
                "leave_policies.version",
            ],
        ),
        ForeignKeyConstraint(
            ["organisation_id", "member_id"],
            ["memberships.organisation_id", "memberships.id"],
        ),
        ForeignKeyConstraint(
            ["organisation_id", "manager_id"],
            ["memberships.organisation_id", "memberships.id"],
        ),
        Index("leave_employee", "organisation_id", "year", "member_id"),
        Index("leave_manager", "organisation_id", "year", "manager_id"),
    )
    organisation_id: Mapped[UUID]
    member_id: Mapped[UUID]
    manager_id: Mapped[UUID]
    year: Mapped[int]
    version: Mapped[int]
    category: Mapped[str] = mapped_column(String(10))
    starts: Mapped[date]
    ends: Mapped[date]
    days: Mapped[int]
    state: Mapped[str] = mapped_column(String(12))
    requester: Mapped[UUID]
    decided_by: Mapped[UUID | None]
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class Location(Base):
    __tablename__ = "locations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organisation_id", "parent_code"],
            ["locations.organisation_id", "locations.code"],
        ),
        Index("location_children", "organisation_id", "parent_code", "code"),
    )
    organisation_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id"), primary_key=True
    )
    code: Mapped[str] = mapped_column(String(32, collation="C"), primary_key=True)
    parent_code: Mapped[str | None] = mapped_column(String(32, collation="C"))
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(20))
    zone: Mapped[str] = mapped_column(String(64))
    address: Mapped[str] = mapped_column(String(240))
    active: Mapped[bool] = mapped_column(server_default=text("true"))
    version: Mapped[int] = mapped_column(server_default=text("1"))


class LocationEvent(Base):
    __tablename__ = "location_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organisation_id", "code"], ["locations.organisation_id", "locations.code"]
        ),
    )
    organisation_id: Mapped[UUID] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32, collation="C"), primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    actor: Mapped[UUID]
    action: Mapped[str] = mapped_column(String(10))
    snapshot: Mapped[dict] = mapped_column(JSONB)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class WorkerAgreement(Base):
    __tablename__ = "worker_agreements"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organisation_id", "member_id"],
            ["memberships.organisation_id", "memberships.id"],
        ),
    )
    organisation_id: Mapped[UUID] = mapped_column(primary_key=True)
    member_id: Mapped[UUID] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    actor: Mapped[UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    relationship: Mapped[str] = mapped_column(Text)
    term: Mapped[str] = mapped_column(Text)
    starts_on: Mapped[date]
    ends_on: Mapped[date | None]


class LeaveEvent(Base):
    """A request has exactly one deadline, keyed by its globally unique ID."""

    __tablename__ = "leave_events"
    __table_args__ = (
        Index(
            "leave_events_due",
            "due_on",
            "request_id",
            postgresql_where=text("completed_at IS NULL"),
        ),
    )
    request_id: Mapped[UUID] = mapped_column(
        ForeignKey("leave_requests.id", ondelete="CASCADE"), primary_key=True
    )
    due_on: Mapped[date]
    outcome: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ConfidentialCase(Base):
    __tablename__ = "confidential_cases"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    organisation_id: Mapped[UUID]
    reporter: Mapped[UUID]
    reviewer: Mapped[UUID]
    recipient: Mapped[UUID]
    urgent: Mapped[bool]
    sealed: Mapped[bytes]
    state: Mapped[str] = mapped_column(Text, server_default="queued")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    routed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


Index(
    "cases_pending",
    ConfidentialCase.urgent.desc(),
    ConfidentialCase.created_at,
    postgresql_where=text("state='queued'"),
)


class ContractReminder(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "contract_reminders"
    __table_args__ = (
        UniqueConstraint("organisation_id", "member_id"),
        ForeignKeyConstraint(
            ["organisation_id", "member_id", "version"],
            [
                "worker_agreements.organisation_id",
                "worker_agreements.member_id",
                "worker_agreements.version",
            ],
            ondelete="CASCADE",
        ),
        Index("contract_due", "stage", "ends_on"),
    )
    organisation_id: Mapped[UUID]
    member_id: Mapped[UUID]
    version: Mapped[int]
    ends_on: Mapped[date]
    stage: Mapped[str] = mapped_column(Text, server_default="waiting")


class AttendancePolicy(Base):
    __tablename__ = "attendance_policies"
    organisation_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id"), primary_key=True
    )
    version: Mapped[int] = mapped_column(primary_key=True)
    mode: Mapped[str] = mapped_column(Text)
    actor: Mapped[UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class AttendanceAssignment(Base):
    __tablename__ = "attendance_assignments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organisation_id", "member_id"],
            ["memberships.organisation_id", "memberships.id"],
        ),
        ForeignKeyConstraint(
            ["organisation_id", "policy_version"],
            ["attendance_policies.organisation_id", "attendance_policies.version"],
        ),
        ForeignKeyConstraint(
            ["organisation_id", "site", "site_version"],
            [
                "location_events.organisation_id",
                "location_events.code",
                "location_events.version",
            ],
        ),
    )
    organisation_id: Mapped[UUID] = mapped_column(primary_key=True)
    member_id: Mapped[UUID] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    policy_version: Mapped[int]
    arrangement: Mapped[str] = mapped_column(Text)
    site: Mapped[str | None] = mapped_column(String(32, collation="C"))
    site_version: Mapped[int | None]
    actor: Mapped[UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class LocationGroupEvent(Base):
    __tablename__ = "location_group_events"
    organisation_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id"), primary_key=True
    )
    code: Mapped[str] = mapped_column(String(32, collation="C"), primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    sites: Mapped[list] = mapped_column(JSONB)
    actor: Mapped[UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class SiteAccessEvent(Base):
    __tablename__ = "site_access_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organisation_id", "member_id"],
            ["memberships.organisation_id", "memberships.id"],
        ),
        ForeignKeyConstraint(
            ["organisation_id", "code", "site_version"],
            [
                "location_events.organisation_id",
                "location_events.code",
                "location_events.version",
            ],
        ),
    )
    organisation_id: Mapped[UUID] = mapped_column(primary_key=True)
    member_id: Mapped[UUID] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32, collation="C"), primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    site_version: Mapped[int]
    epoch: Mapped[UUID]
    until_date: Mapped[date | None]
    actor: Mapped[UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class GeofenceEvent(Base):
    __tablename__ = "geofence_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organisation_id", "code", "site_version"],
            [
                "location_events.organisation_id",
                "location_events.code",
                "location_events.version",
            ],
        ),
    )
    organisation_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id"), primary_key=True
    )
    version: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str | None] = mapped_column(String(32, collation="C"))
    site_version: Mapped[int | None]
    enabled: Mapped[bool]
    radius: Mapped[int | None]
    accuracy: Mapped[int | None]
    latitude: Mapped[float | None] = mapped_column(Double)
    longitude: Mapped[float | None] = mapped_column(Double)
    actor: Mapped[UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class ScheduleEvent(Base):
    __tablename__ = "schedule_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organisation_id", "member_id"],
            ["memberships.organisation_id", "memberships.id"],
        ),
        ForeignKeyConstraint(
            ["organisation_id", "member_id", "site", "grant_version"],
            [
                "site_access_events.organisation_id",
                "site_access_events.member_id",
                "site_access_events.code",
                "site_access_events.version",
            ],
        ),
    )
    organisation_id: Mapped[UUID] = mapped_column(primary_key=True)
    member_id: Mapped[UUID] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    epoch: Mapped[UUID]
    kind: Mapped[str] = mapped_column(Text)
    zone: Mapped[str | None] = mapped_column(Text)
    begins: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finishes: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    site: Mapped[str | None] = mapped_column(String(32, collation="C"))
    grant_version: Mapped[int | None]
    actor: Mapped[UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class ScheduleHoliday(Base):
    __tablename__ = "schedule_holidays"
    organisation_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id"), primary_key=True
    )
    day: Mapped[date] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    closed: Mapped[bool]
    actor: Mapped[UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class OfficialDuty(Base):
    __tablename__ = "official_duties"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organisation_id", "member_id"],
            ["memberships.organisation_id", "memberships.id"],
        ),
        Index("duty_employee", "organisation_id", "member_id", "begins"),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    organisation_id: Mapped[UUID]
    member_id: Mapped[UUID]
    epoch: Mapped[UUID]
    kind: Mapped[str] = mapped_column(Text)
    arrangement: Mapped[str] = mapped_column(Text)
    evidence: Mapped[str] = mapped_column(Text)
    zone: Mapped[str] = mapped_column(Text)
    begins: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finishes: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    requester: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    state: Mapped[str] = mapped_column(Text)
    decided_by: Mapped[UUID | None]
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by: Mapped[UUID | None]
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PartialLeave(Base):
    __tablename__ = "partial_leave_requests"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organisation_id", "member_id", "day", "shift_version"],
            [
                "schedule_events.organisation_id",
                "schedule_events.member_id",
                "schedule_events.day",
                "schedule_events.version",
            ],
        ),
        ForeignKeyConstraint(
            ["organisation_id", "manager_id"],
            ["memberships.organisation_id", "memberships.id"],
        ),
        ForeignKeyConstraint(
            ["organisation_id", "year", "policy_version"],
            [
                "leave_policies.organisation_id",
                "leave_policies.year",
                "leave_policies.version",
            ],
        ),
        Index("partial_employee", "organisation_id", "year", "member_id"),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    organisation_id: Mapped[UUID]
    member_id: Mapped[UUID]
    manager_id: Mapped[UUID]
    day: Mapped[date]
    year: Mapped[int]
    shift_version: Mapped[int]
    policy_version: Mapped[int]
    begins: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finishes: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    minutes: Mapped[int]
    shift_minutes: Mapped[int]
    requester: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    state: Mapped[str] = mapped_column(Text)
    decided_by: Mapped[UUID | None]
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AttendanceKeyEvent(Base):
    __tablename__ = "attendance_key_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organisation_id", "member_id"],
            ["memberships.organisation_id", "memberships.id"],
        ),
    )
    organisation_id: Mapped[UUID] = mapped_column(primary_key=True)
    member_id: Mapped[UUID] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    epoch: Mapped[UUID]
    assignment: Mapped[int]
    key_id: Mapped[UUID]
    ticket: Mapped[UUID]
    state: Mapped[str] = mapped_column(Text)
    actor: Mapped[UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class ClockEvent(Base):
    __tablename__ = "clock_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organisation_id", "member_id"],
            ["memberships.organisation_id", "memberships.id"],
        ),
    )
    organisation_id: Mapped[UUID] = mapped_column(primary_key=True)
    member_id: Mapped[UUID] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    direction: Mapped[str] = mapped_column(Text)
    context: Mapped[dict] = mapped_column(JSONB)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class VacancyDraftRun(Base):
    __tablename__ = "vacancy_draft_runs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organisation_id", "member_id"],
            ["memberships.organisation_id", "memberships.id"],
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    organisation_id: Mapped[UUID]
    member_id: Mapped[UUID]
    epoch: Mapped[UUID]
    session_id: Mapped[UUID]
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str] = mapped_column(Text)


class FileRule(Base):
    __tablename__ = "file_rules"
    organisation_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id"), primary_key=True
    )
    version: Mapped[int] = mapped_column(primary_key=True)
    actor: Mapped[UUID]
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    policies: Mapped[bool]
    policy_search: Mapped[bool]
    policy_monitor: Mapped[bool] = mapped_column(server_default=text("false"))
    policy_ai: Mapped[bool] = mapped_column(server_default=text("false"))
    cvs: Mapped[bool]
    photos: Mapped[bool]
    directory_photos: Mapped[bool]


class FileScope(Base):
    __tablename__ = "file_scopes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organisation_id", "member_id"],
            ["memberships.organisation_id", "memberships.id"],
        ),
    )
    organisation_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id"), primary_key=True
    )
    file_id: Mapped[UUID] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(12))
    audience: Mapped[str] = mapped_column(String(12))
    member_id: Mapped[UUID | None]
    member_epoch: Mapped[UUID | None]
    application_id: Mapped[UUID | None]
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PolicyVersion(Base):
    guidance: Mapped[str | None] = mapped_column(Text)
    guided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    guidance_revision: Mapped[int | None]
    review_route: Mapped[str] = mapped_column(Text, server_default=text("'owner'"))
    endorsed_by: Mapped[UUID | None]
    endorsed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    endorsed_epoch: Mapped[UUID | None]
    emergency_reason: Mapped[str | None] = mapped_column(Text)
    incident: Mapped[str | None] = mapped_column(Text)
    __tablename__ = "policy_versions"
    __table_args__ = (
        Index(
            "policy_one_pending",
            "organisation_id",
            "policy_id",
            unique=True,
            postgresql_where=text("status='pending'"),
        ),
    )
    organisation_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id"), primary_key=True
    )
    policy_id: Mapped[UUID] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    file_id: Mapped[UUID] = mapped_column(unique=True)
    sealed: Mapped[bytes]
    author: Mapped[UUID]
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    status: Mapped[str] = mapped_column(String(12))
    reviewer: Mapped[UUID | None]
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_by: Mapped[UUID | None]
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    starts_on: Mapped[date | None]
    expires_on: Mapped[date | None]
    restored_from: Mapped[int | None]
    replaced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    audience: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))


class PolicyProfile(Base):
    __tablename__ = "policy_profiles"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organisation_id", "member_id"],
            ["memberships.organisation_id", "memberships.id"],
        ),
    )
    organisation_id: Mapped[UUID] = mapped_column(primary_key=True)
    member_id: Mapped[UUID] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    epoch: Mapped[UUID]
    actor: Mapped[UUID]
    facts: Mapped[dict] = mapped_column(JSONB)
    site_version: Mapped[int | None]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class PolicyWorkflow(Base):
    __tablename__ = "policy_workflows"
    organisation_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id"), primary_key=True
    )
    version: Mapped[int] = mapped_column(primary_key=True)
    route: Mapped[str] = mapped_column(Text)
    actor: Mapped[UUID]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class PolicyReceipt(Base):
    __tablename__ = "policy_receipts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organisation_id", "member_id"],
            ["memberships.organisation_id", "memberships.id"],
        ),
    )
    organisation_id: Mapped[UUID] = mapped_column(primary_key=True)
    file_id: Mapped[UUID] = mapped_column(
        ForeignKey("policy_versions.file_id"), primary_key=True
    )
    member_id: Mapped[UUID] = mapped_column(primary_key=True)
    actor: Mapped[UUID] = mapped_column(primary_key=True)
    acknowledged_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class VacancyVersion(Base):
    __tablename__ = "vacancy_versions"
    organisation_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id"), primary_key=True
    )
    vacancy_id: Mapped[UUID] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    receipt: Mapped[UUID] = mapped_column(unique=True)
    sealed: Mapped[bytes]
    closes_on: Mapped[date]
    author: Mapped[UUID]
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    status: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    reviewer: Mapped[UUID | None]
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_by: Mapped[UUID | None]
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CareersListing(Base):
    __tablename__ = "careers_listings"
    receipt: Mapped[UUID] = mapped_column(
        ForeignKey("vacancy_versions.receipt", ondelete="CASCADE"), primary_key=True
    )
    listing_id: Mapped[UUID] = mapped_column(
        unique=True, server_default=func.gen_random_uuid()
    )
    published_by: Mapped[UUID]
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    country: Mapped[str] = mapped_column(Text)
    closes_on: Mapped[date]
    posting: Mapped[dict] = mapped_column(JSONB)
    cv_mode: Mapped[str | None] = mapped_column(Text)
    note_required: Mapped[bool] = mapped_column(server_default=text("false"))
    reviewer_id: Mapped[UUID | None]
    reviewer_epoch: Mapped[UUID | None]
    intake_tag: Mapped[bytes | None]


class CandidateApplication(Base):
    __tablename__ = "candidate_applications"
    __table_args__ = (UniqueConstraint("listing_id", "email_tag"),)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    listing_id: Mapped[UUID] = mapped_column(
        ForeignKey("careers_listings.listing_id", ondelete="CASCADE")
    )
    email_tag: Mapped[bytes]
    details: Mapped[bytes]
    cv: Mapped[bytes | None]
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class CandidateCode(Base):
    __tablename__ = "candidate_codes"
    proof: Mapped[bytes] = mapped_column(primary_key=True)
    listing_id: Mapped[UUID] = mapped_column(
        ForeignKey("careers_listings.listing_id", ondelete="CASCADE")
    )
    email_tag: Mapped[bytes]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CandidateObject(Base):
    __tablename__ = "candidate_objects"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    organisation_id: Mapped[UUID]
    digest: Mapped[bytes]
    retry_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CandidateReview(Base):
    __tablename__ = "candidate_reviews"
    application_id: Mapped[UUID] = mapped_column(
        ForeignKey("candidate_applications.id", ondelete="CASCADE"), primary_key=True
    )
    version: Mapped[int] = mapped_column(primary_key=True)
    reviewer_id: Mapped[UUID]
    stage: Mapped[str] = mapped_column(Text)
    sealed: Mapped[bytes]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class InterviewDelivery(Base):
    __tablename__ = "interview_deliveries"
    __table_args__ = (
        ForeignKeyConstraint(
            ["application_id", "review_version"],
            ["candidate_reviews.application_id", "candidate_reviews.version"],
            ondelete="CASCADE",
        ),
    )
    application_id: Mapped[UUID] = mapped_column(primary_key=True)
    attempt: Mapped[int] = mapped_column(primary_key=True)
    review_version: Mapped[int]
    reviewer_id: Mapped[UUID]
    claim_id: Mapped[UUID] = mapped_column(
        unique=True, server_default=func.gen_random_uuid()
    )
    outcome: Mapped[str] = mapped_column(Text, server_default="unknown")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InterviewSchedule(Base):
    __tablename__ = "interview_schedules"
    application_id: Mapped[UUID] = mapped_column(
        ForeignKey("candidate_applications.id", ondelete="CASCADE"), primary_key=True
    )
    proof: Mapped[bytes] = mapped_column(unique=True)
    review_version: Mapped[int]
    reviewer_id: Mapped[UUID]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    state: Mapped[str] = mapped_column(Text, server_default="waiting")
    zone: Mapped[str | None] = mapped_column(Text)
    first_slot: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    second_slot: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    generation: Mapped[int] = mapped_column(server_default=text("0"))


class InterviewNotice(Base):
    __tablename__ = "interview_notices"
    application_id: Mapped[UUID] = mapped_column(
        ForeignKey("interview_schedules.application_id", ondelete="CASCADE"),
        primary_key=True,
    )
    generation: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(Text, primary_key=True)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    envelope: Mapped[bytes | None]
    outcome: Mapped[str] = mapped_column(Text, server_default="queued")
    attempts: Mapped[int] = mapped_column(server_default=text("0"))
    claim: Mapped[UUID | None]
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class RecruitmentObservation(Base):
    __tablename__ = "recruitment_observations"
    application_id: Mapped[UUID] = mapped_column(
        ForeignKey("candidate_applications.id", ondelete="CASCADE"), primary_key=True
    )
    review_version: Mapped[int] = mapped_column(primary_key=True)
    generation: Mapped[int] = mapped_column(primary_key=True)
    step: Mapped[str] = mapped_column(Text, primary_key=True)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class AccessPolicy(Base):
    department: Mapped[str | None] = mapped_column(Text)
    site: Mapped[str | None] = mapped_column(Text)
    review: Mapped[bool] = mapped_column(server_default=text("false"))
    __tablename__ = "access_policies"
    __table_args__ = (UniqueConstraint("organisation_id", "label"),)
    organisation_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id"), primary_key=True
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    label: Mapped[str] = mapped_column(Text)
    rights: Mapped[list[str]] = mapped_column(ARRAY(Text))


class PolicyGrant(Base):
    __tablename__ = "policy_grants"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organisation_id", "member_id"],
            ["memberships.organisation_id", "memberships.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organisation_id", "policy_id"],
            ["access_policies.organisation_id", "access_policies.id"],
            ondelete="CASCADE",
        ),
    )
    organisation_id: Mapped[UUID] = mapped_column(primary_key=True)
    member_id: Mapped[UUID] = mapped_column(primary_key=True)
    policy_id: Mapped[UUID] = mapped_column(primary_key=True)


class PermissionLog(Base):
    request_id: Mapped[UUID | None]
    scope: Mapped[dict | None] = mapped_column(JSONB)
    rights: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    __tablename__ = "permission_log"
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    organisation_id: Mapped[UUID]
    actor: Mapped[UUID]
    operation: Mapped[str] = mapped_column(Text)
    member_id: Mapped[UUID | None]
    policy_id: Mapped[UUID | None]
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class PositionRequest(Base):
    __tablename__ = "position_requests"
    __table_args__ = (
        UniqueConstraint("organisation_id", "member_id", "department", "title"),
        ForeignKeyConstraint(
            ["organisation_id", "member_id", "policy_id"],
            [
                "policy_grants.organisation_id",
                "policy_grants.member_id",
                "policy_grants.policy_id",
            ],
            ondelete="CASCADE",
        ),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    organisation_id: Mapped[UUID]
    member_id: Mapped[UUID]
    policy_id: Mapped[UUID]
    department: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
