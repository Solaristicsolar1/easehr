"""Register SQLAlchemy models for metadata discovery."""

from easehr.database.base import Base
from easehr.modules.authentication.models import (
    EmailVerification,
    LoginSession,
    MfaEvent,
    MfaFactor,
    Passkey,
    PasskeyChallenge,
    PasswordCredential,
    RecoveryCase,
    RecoveryEvent,
    SecurityLog,
    SecurityNotice,
    VerificationLimit,
    VerificationOutbox,
)
from easehr.modules.organisations.models import (
    CompanyEvent,
    CompanyRequest,
    EmploymentHistory,
    Invitation,
    Membership,
    Organisation,
    OwnershipEvent,
    OwnershipPlan,
    Position,
    Signup,
)
from easehr.modules.users.models import User

__all__ = [
    "Base",
    "CompanyEvent",
    "CompanyRequest",
    "EmailVerification",
    "EmploymentHistory",
    "Invitation",
    "LoginSession",
    "Membership",
    "MfaEvent",
    "MfaFactor",
    "Organisation",
    "OwnershipEvent",
    "OwnershipPlan",
    "Passkey",
    "PasskeyChallenge",
    "PasswordCredential",
    "Position",
    "RecoveryCase",
    "RecoveryEvent",
    "SecurityLog",
    "SecurityNotice",
    "Signup",
    "User",
    "VerificationLimit",
    "VerificationOutbox",
]
