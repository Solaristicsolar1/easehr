"""Durable verification delivery. SMTP runs outside database transactions."""

import asyncio
import logging
import smtplib
from collections.abc import Awaitable, Callable
from hashlib import sha256
from secrets import token_hex
from uuid import UUID

from asyncpg import PostgresError
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from easehr.core.config import MailerSettings
from easehr.database.session import create_database_engine, create_session_factory
from easehr.integrations.email.config import LocalEmailSettings
from easehr.integrations.email.smtp import LocalSmtpTransport
from easehr.modules.authentication.email_verification import VerificationMail

logger = logging.getLogger(__name__)


async def enqueue_verification(session: AsyncSession, user_id: UUID) -> None:
    """Request delivery inside the caller's transaction without disclosing eligibility."""
    await session.execute(
        text("SELECT public.enqueue_verification(:uid)"), {"uid": user_id}
    )


def classify_failure(error: Exception) -> str:
    """Discard message bodies, addresses and server responses."""
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        codes = [code for code, _ in error.recipients.values()]
        if codes and all(500 <= code < 600 for code in codes):
            return "dead"
    if (
        isinstance(error, smtplib.SMTPResponseException)
        and 500 <= error.smtp_code < 600
    ):
        return "dead"
    if isinstance(error, ValueError):
        return "dead"
    return "retry"


async def process_one(
    sessions: async_sessionmaker[AsyncSession],
    send: Callable[[VerificationMail], Awaitable[None]],
) -> str:
    raw = token_hex(32)
    async with sessions.begin() as session:
        job = (
            await session.execute(
                text("SELECT * FROM public.claim_verification(:digest)"),
                {"digest": sha256(raw.encode("ascii")).digest()},
            )
        ).one_or_none()

    if job is None:
        return "idle"
    if job.lease is None:
        return "dead"

    try:
        await send(VerificationMail(job.recipient, SecretStr(raw)))
    except (OSError, ValueError) as error:
        outcome = classify_failure(error)
    else:
        outcome = "sent"

    async with sessions.begin() as session:
        return (
            await session.scalar(
                text("SELECT public.finish_verification(:uid,:lease,:outcome)"),
                {"uid": job.uid, "lease": job.lease, "outcome": outcome},
            )
            or "stale"
        )


async def deliver_notice(
    sessions: async_sessionmaker[AsyncSession],
    send: Callable[[str, str, str], Awaitable[None]],
) -> str:
    # Claim with a retry delay before SMTP. A worker crash leaves a retryable job.
    async with sessions.begin() as db:
        job = (
            await db.execute(text("SELECT * FROM public.next_security_notice()"))
        ).one_or_none()
    if job is None:
        return "idle"
    try:
        await send(job.address, job.reason, job.stage)
    except (OSError, ValueError):
        logger.warning("Security notice failed. Check delivery queue.")
        return "failed"
    async with sessions.begin() as db:
        await db.execute(
            text("SELECT public.sent_security_notice(:entry,:recipient)"),
            {"entry": job.entry_id, "recipient": job.recipient_id},
        )
    return "sent"


async def run_worker() -> None:
    settings = MailerSettings()
    if settings.environment not in {"development", "testing"}:
        raise ValueError("Only local email delivery is supported")
    send = LocalSmtpTransport(LocalEmailSettings())
    engine = create_database_engine(settings.database_url)
    sessions = create_session_factory(engine)
    try:
        while True:
            try:
                notice = await deliver_notice(sessions, send.notify_security)
                status = await process_one(sessions, send)
            except (OSError, PostgresError, SQLAlchemyError):
                # An uncertain commit or send must recover via the database lease.
                logger.error("Verification worker error. Retrying after a pause.")
                await asyncio.sleep(5)
                continue
            if status == "idle" and notice == "idle":
                await asyncio.sleep(1)
            elif status != "idle":
                logger.info("Verification delivery status=%s", status)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run_worker())
