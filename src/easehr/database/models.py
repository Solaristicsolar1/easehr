"""Register SQLAlchemy models for metadata discovery."""

from easehr.database.base import Base
from easehr.modules.authentication.models import (
    EmailVerification,
    MfaEvent,
    MfaFactor,
    Passkey,
    PasskeyChallenge,
    PasswordCredential,
    VerificationLimit,
    VerificationOutbox,
)
from easehr.modules.organisations.models import Organisation
from easehr.modules.users.models import User

__all__ = [
    "Base",
    "EmailVerification",
    "MfaEvent",
    "MfaFactor",
    "Organisation",
    "Passkey",
    "PasskeyChallenge",
    "PasswordCredential",
    "User",
    "VerificationLimit",
    "VerificationOutbox",
]
