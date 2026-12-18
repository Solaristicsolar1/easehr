import asyncio
import os
import smtplib
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from easehr.core.config import MailerSettings, MigrationSettings, Settings
from easehr.database.session import create_database_engine, create_session_factory
from easehr.integrations.email.config import LocalEmailSettings
from easehr.integrations.email.smtp import LocalSmtpTransport
from easehr.modules.authentication.email_verification import consume_verification
from easehr.modules.authentication.outbox import enqueue_verification, process_one

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def account(migrated_db, monkeypatch):
    for role, field in (("RUNTIME", "DB"), ("MAILER", "MAILER")):
        monkeypatch.setenv(
            f"EASEHR_{field}_PASSWORD", os.environ[f"EASEHR_TEST_{role}_PASSWORD"]
        )
    engines = [
        create_database_engine(s.database_url)
        for s in (MigrationSettings(), Settings(), MailerSettings())
    ]
    owner, app, worker = map(create_session_factory, engines)
    uid = uuid4()
    try:
        async with owner.begin() as db:
            await db.execute(
                text("INSERT INTO public.users(id,email) VALUES (:id,:email)"),
                {"id": uid, "email": f"{uid}@example.com"},
            )
        yield uid, owner, app, worker
    finally:
        async with owner.begin() as db:
            await db.execute(text("DELETE FROM public.users WHERE id=:id"), {"id": uid})
        for engine in engines:
            await engine.dispose()


async def queue(account):
    uid, _, app, _ = account
    async with app.begin() as db:
        await enqueue_verification(db, uid)


async def advance(account):
    uid, owner, _, _ = account
    async with owner.begin() as db:
        await db.execute(
            text(
                "UPDATE public.verification_outbox SET due_at=now()-interval '1 second' WHERE user_id=:uid"
            ),
            {"uid": uid},
        )
        await db.execute(
            text(
                "UPDATE public.email_verifications SET issued_at=issued_at-interval '10 minutes', expires_at=expires_at-interval '10 minutes' WHERE user_id=:uid"
            ),
            {"uid": uid},
        )


async def unexpected(mail):
    pytest.fail("Unexpected delivery")


async def test_rollback_and_duplicate_requests(account):
    uid, _, app, worker = account
    async with app() as db:
        await enqueue_verification(db, uid)
        await db.rollback()
    assert await process_one(worker, unexpected) == "idle"
    await asyncio.gather(queue(account), queue(account))
    messages = []

    async def send(mail):
        messages.append(mail)
        async with app.begin() as db:
            assert await consume_verification(db, mail.token)

    # Consumption deletes the job even if it beats the SMTP acknowledgement.
    results = await asyncio.gather(process_one(worker, send), process_one(worker, send))
    assert sorted(results) == ["idle", "stale"]
    assert len(messages) == 1
    await queue(account)
    assert await process_one(worker, unexpected) == "idle"


async def test_crash_recovery(account):
    _, _, app, worker = account
    await queue(account)
    messages = []

    async def crash(mail):
        messages.append(mail)
        raise asyncio.CancelledError

    async def send(mail):
        messages.append(mail)

    with pytest.raises(asyncio.CancelledError):
        await process_one(worker, crash)
    assert await process_one(worker, unexpected) == "idle"
    await advance(account)
    assert await process_one(worker, send) == "sent"
    await queue(account)
    assert await process_one(worker, unexpected) == "idle"
    async with app.begin() as db:
        assert not await consume_verification(db, messages[0].token)
        assert await consume_verification(db, messages[1].token)


async def test_late_completion(account):
    worker = account[3]
    await queue(account)

    async def reject(mail):
        raise smtplib.SMTPDataError(550, b"rejected")

    async def slow(mail):
        await advance(account)
        assert await process_one(worker, reject) == "dead"

    assert await process_one(worker, slow) == "stale"
    assert await process_one(worker, unexpected) == "idle"


async def test_retry_limits(account):
    uid, owner, _, worker = account
    await queue(account)

    async def timeout(mail):
        raise TimeoutError

    for delay in (60, 120, 240, 480):
        assert await process_one(worker, timeout) == "queued"
        await queue(account)
        assert await process_one(worker, unexpected) == "idle"
        async with owner.begin() as db:
            remaining = await db.scalar(
                text(
                    "SELECT extract(epoch FROM due_at-now()) FROM public.verification_outbox WHERE user_id=:uid"
                ),
                {"uid": uid},
            )
            assert delay - 10 < remaining <= delay
        await advance(account)
    assert await process_one(worker, timeout) == "dead"
    assert await process_one(worker, unexpected) == "idle"


@pytest.mark.parametrize("change", ["email", "disabled"])
async def test_cancel(account, change):
    uid, owner, _, worker = account
    await queue(account)
    async with owner.begin() as db:
        stmt = (
            "UPDATE public.users SET email=:email WHERE id=:uid"
            if change == "email"
            else "UPDATE public.users SET disabled_at=now() WHERE id=:uid"
        )
        await db.execute(text(stmt), {"uid": uid, "email": f"{uuid4()}@example.com"})
    assert await process_one(worker, unexpected) == "idle"


async def test_permissions(account):
    uid, _, app, worker = account
    for sessions in (worker, app):
        async with sessions.begin() as db:
            assert await db.scalar(
                text("""
                SELECT NOT has_table_privilege(current_user,'public.verification_outbox',
                    'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
            """)
            )
    with pytest.raises(DBAPIError) as denied:
        await process_one(app, unexpected)
    assert denied.value.orig.sqlstate == "42501"
    with pytest.raises(DBAPIError) as denied:
        async with worker.begin() as db:
            await enqueue_verification(db, uid)
    assert denied.value.orig.sqlstate == "42501"


async def test_outbox_mailpit(account):
    uid, _, _, worker = account
    await queue(account)
    sender = LocalSmtpTransport(
        LocalEmailSettings(smtp_port=int(os.environ["EASEHR_TEST_MAILPIT_PORT"]))
    )
    assert await process_one(worker, sender) == "sent"
    async with httpx.AsyncClient(
        base_url=os.environ["EASEHR_TEST_MAILPIT_URL"], trust_env=False
    ) as client:
        response = await client.get("/api/v1/messages")
        response.raise_for_status()
        assert any(
            recipient["Address"] == f"{uid}@example.com"
            for message in response.json()["messages"]
            for recipient in message["To"]
        )


async def test_final_crash_stops_retries(account):
    uid, owner, _, worker = account
    await queue(account)

    async def crash(mail):
        raise asyncio.CancelledError

    for _ in range(5):
        with pytest.raises(asyncio.CancelledError):
            await process_one(worker, crash)
        await advance(account)

    assert await process_one(worker, unexpected) == "dead"
    async with owner.begin() as db:
        assert (
            await db.scalar(
                text("SELECT state FROM public.verification_outbox WHERE user_id=:uid"),
                {"uid": uid},
            )
            == "dead"
        )


async def test_changed_address_invalidates_in_flight_link(account):
    uid, owner, app, worker = account
    await queue(account)

    async def change_address(mail):
        async with owner.begin() as db:
            await db.execute(
                text("UPDATE public.users SET email=:email WHERE id=:uid"),
                {"email": f"{uuid4()}@example.com", "uid": uid},
            )
        async with app.begin() as db:
            assert not await consume_verification(db, mail.token)

    assert await process_one(worker, change_address) == "stale"
    assert await process_one(worker, unexpected) == "idle"
