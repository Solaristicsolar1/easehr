from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    LargeBinary,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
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


class VerificationOutbox(Base):
    """One delivery slot per account, with no message or token payload."""

    __tablename__ = "verification_outbox"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    state: Mapped[str] = mapped_column(String(12))
    attempts: Mapped[int]
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claim_id: Mapped[UUID | None]

    __table_args__ = (
        CheckConstraint("attempts BETWEEN 0 AND 5", name="attempts"),
        CheckConstraint(
            "state IN ('queued','sending','sent','dead') "
            "AND (state = 'sending') = (claim_id IS NOT NULL) "
            "AND (state IN ('sending','queued')) = (due_at IS NOT NULL)",
            name="state",
        ),
        Index(
            "ix_verification_outbox_due_at",
            "due_at",
            postgresql_where=text("due_at IS NOT NULL"),
        ),
    )


class VerificationLimit(Base):
    """Short-lived counters shared by all API processes."""

    __tablename__ = "verification_limits"

    bucket: Mapped[bytes] = mapped_column(primary_key=True)
    hits: Mapped[int]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class MfaFactor(Base):
    """One active authenticator and at most one unfinished replacement."""

    __tablename__ = "mfa_factors"
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    active_id: Mapped[UUID | None]
    encrypted_seed: Mapped[bytes | None]
    last_step: Mapped[int | None] = mapped_column(BigInteger)
    phone_blocked: Mapped[bool] = mapped_column(server_default=text("false"))
    recovery_hashes: Mapped[list[bytes]] = mapped_column(ARRAY(LargeBinary))
    pending_id: Mapped[UUID | None]
    pending_seed: Mapped[bytes | None]
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MfaEvent(Base):
    """Security history without codes, seeds or email addresses."""

    __tablename__ = "mfa_events"
    __table_args__ = (
        Index("ix_mfa_events_user_id_occurred_at", "user_id", "occurred_at"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    action: Mapped[str] = mapped_column(String(32))
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.statement_timestamp()
    )


class Passkey(Base):
    """Public verification material. The private key stays with the authenticator."""

    __tablename__ = "passkeys"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    credential_id: Mapped[bytes] = mapped_column(unique=True)
    public_key: Mapped[bytes] = mapped_column(unique=True)
    counter: Mapped[int] = mapped_column(BigInteger)
    backup_eligible: Mapped[bool]
    name: Mapped[str] = mapped_column(String(48))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.statement_timestamp()
    )


class PasskeyChallenge(Base):
    """Only the latest short-lived operation for an account may finish."""

    __tablename__ = "passkey_challenges"
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    ticket_hash: Mapped[bytes] = mapped_column(unique=True)
    challenge: Mapped[bytes]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    action: Mapped[str] = mapped_column(String(16))
    stage: Mapped[str] = mapped_column(String(16))
    target: Mapped[UUID | None]
    name: Mapped[str] = mapped_column(String(48))
    credential_id: Mapped[bytes | None]
    public_key: Mapped[bytes | None]
    counter: Mapped[int | None] = mapped_column(BigInteger)
    backup_eligible: Mapped[bool | None]


class LoginSession(Base):
    """The browser holds the secret. This row holds only its fingerprint."""

    __tablename__ = "login_sessions"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[bytes] = mapped_column(unique=True)
    method: Mapped[str] = mapped_column(String(12))
    signer_id: Mapped[UUID | None]
    clock_proof: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    bound_pair: Mapped[bool] = mapped_column(server_default=text("false"))
    browser: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RecoveryCase(Base):
    __tablename__ = "recovery_cases"
    __table_args__ = (
        Index(
            "one_open_recovery",
            "user_id",
            unique=True,
            postgresql_where=text(
                "state IN ('requested','rechecking','waiting','released','enrolling')"
            ),
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    organisation_id: Mapped[UUID]
    member_id: Mapped[UUID]
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    hr: Mapped[UUID]
    reviewer: Mapped[UUID | None]
    state: Mapped[str] = mapped_column(String(16))
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    token_hash: Mapped[bytes | None]
    first_id: Mapped[bytes | None]
    first_key: Mapped[bytes | None]
    first_counter: Mapped[int | None] = mapped_column(BigInteger)


class RecoveryEvent(Base):
    __tablename__ = "recovery_events"
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    case_id: Mapped[UUID]
    actor: Mapped[UUID]
    action: Mapped[str] = mapped_column(String(24))
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class SecurityLog(Base):
    __tablename__ = "security_log"
    __table_args__ = (
        UniqueConstraint("incident_id", "phase"),
        Index("ix_security_log_organisation_id_seq", "organisation_id", "seq"),
        Index("ix_security_log_subject_seq", "subject", "seq"),
    )
    seq: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    incident_id: Mapped[UUID]
    organisation_id: Mapped[UUID | None]
    subject: Mapped[UUID]
    initiator: Mapped[UUID | None]
    reference: Mapped[UUID | None]
    kind: Mapped[str] = mapped_column(String(48))
    phase: Mapped[str] = mapped_column(String(16))
    responder: Mapped[UUID | None]
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class SecurityNotice(Base):
    __tablename__ = "security_notices"
    entry: Mapped[int] = mapped_column(ForeignKey("security_log.seq"), primary_key=True)
    recipient: Mapped[UUID] = mapped_column(primary_key=True)
    attempts: Mapped[int] = mapped_column(server_default=text("0"))
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
