from collections.abc import Awaitable, Callable
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from easehr.modules.authentication.email_verification import (
    VerificationMail,
    issue_verification,
)


async def deliver_verification(
    sessions: async_sessionmaker[AsyncSession],
    user_id: UUID,
    send: Callable[[VerificationMail], Awaitable[None]],
) -> bool:
    """Issue a verification token and deliver it after commit."""

    async with sessions.begin() as session:
        message = await issue_verification(
            session,
            user_id,
        )

    if message is None:
        return False

    await send(message)

    return True
