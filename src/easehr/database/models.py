"""Import mapped classes here so Alembic sees their tables."""

from easehr.database.base import Base
from easehr.modules.organisations.models import Organisation
from easehr.modules.users.models import User

__all__ = [
    "Base",
    "Organisation",
    "User",
]
