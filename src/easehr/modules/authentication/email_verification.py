import re
from dataclasses import dataclass
from hashlib import sha256
from secrets import token_hex
from uuid import UUID

from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True, repr=False)
class VerificationMail:
    """Internal email delivery information."""

    recipient: str
    token: SecretStr


async def issue_verification(
    session: AsyncSession,
    user_id: UUID,
) -> VerificationMail | None:
    """For a trusted mail worker. Send only after commit."""

    raw = token_hex(32)

    recipient = await session.scalar(
        text("SELECT public.issue_email_verification(:uid, :digest)"),
        {
            "uid": user_id,
            "digest": sha256(raw.encode("ascii")).digest(),
        },
    )

    if recipient is None:
        return None

    return VerificationMail(
        recipient,
        SecretStr(raw),
    )


async def consume_verification(
    session: AsyncSession,
    token: SecretStr,
) -> bool:
    """Verify email ownership using a single-use token."""

    raw = token.get_secret_value()

    if not re.fullmatch(r"[0-9a-f]{64}", raw):
        return False

    return (
        await session.scalar(
            text("SELECT public.consume_email_verification(:proof)"),
            {
                "proof": raw.encode("ascii"),
            },
        )
        is True
    )
