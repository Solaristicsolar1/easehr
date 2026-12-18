import asyncio
import os
import secrets
import time
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pyotp
import pytest
from cryptography.exceptions import InvalidTag
from pydantic import SecretStr
from sqlalchemy import text

from easehr.core.config import MfaSettings
from easehr.integrations.email.config import LocalEmailSettings
from easehr.integrations.email.smtp import LocalSmtpTransport
from easehr.modules.authentication.mfa import MfaService

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def authenticator(pending):
    uri = pending.uri.get_secret_value()
    assert urlsplit(uri).scheme == "otpauth"
    seed = parse_qs(urlsplit(uri).query)["secret"][0]
    assert seed not in repr(pending)
    return pyotp.TOTP(seed)


async def enroll(mfa):
    service, uid, password, _ = mfa
    pending = await service.begin(uid, password)
    otp = authenticator(pending)
    code = SecretStr(otp.now())
    activation = await service.confirm(uid, password, pending.challenge, code)
    assert activation is not None
    return activation, otp


async def test_parallel_replay(mfa, account):
    service, uid, password, events = mfa
    activated, otp = await enroll(mfa)
    assert len(activated.recovery_codes) == 10
    live = SecretStr(otp.at(int(time.time()) + 30))
    results = await asyncio.gather(
        *(service.verify(uid, password, live) for _ in range(2))
    )
    assert sorted(results) == [False, True]
    assert events == ["enrollment_started", "activated"]
    async with account[1].begin() as db:
        row = (
            await db.execute(
                text("SELECT * FROM mfa_factors WHERE user_id=:uid"), {"uid": uid}
            )
        ).one()
        assert otp.secret.encode() not in row.encrypted_seed
        assert row.pending_seed is None
        assert len(set(row.recovery_hashes)) == 10
        assert (
            activated.recovery_codes[0].get_secret_value().encode()
            not in row.recovery_hashes
        )
        assert (
            await db.scalar(
                text("SELECT count(*) FROM mfa_events WHERE user_id=:uid"), {"uid": uid}
            )
            == 4
        )


async def test_confirmation_is_required(mfa):
    service, uid, password, _ = mfa
    pending = await service.begin(uid, password)
    proof = SecretStr(authenticator(pending).now())
    assert not await service.verify(uid, password, proof)
    assert not await service.confirm(uid, password, uuid4(), proof)
    assert await service.confirm(uid, password, pending.challenge, proof)
    assert not await service.verify(uid, password, proof)


async def test_recovery_is_single_use_and_restricted(mfa):
    service, uid, password, events = mfa
    activation, _ = await enroll(mfa)
    backup = activation.recovery_codes[0]
    assert not await service.verify(uid, password, backup)
    results = await asyncio.gather(
        *(service.begin(uid, password, backup) for _ in range(2))
    )
    assert sum(r is not None for r in results) == 1
    assert events.count("recovery_started") == 1


async def test_replace_rotates_backups(mfa):
    service, uid, password, _ = mfa
    old, otp = await enroll(mfa)
    new = await service.begin(uid, password, SecretStr(otp.at(int(time.time()) + 30)))
    result = await service.confirm(
        uid, password, new.challenge, SecretStr(authenticator(new).now())
    )
    assert result is not None
    assert not await service.begin(uid, password, old.recovery_codes[1])


@pytest.mark.parametrize("change", ["expiry", "password", "disabled", "email"])
async def test_pending_invalidated(mfa, account, change):
    service, uid, password, _ = mfa
    pending = await service.begin(uid, password)
    statement = {
        "expiry": "UPDATE mfa_factors SET expires_at=now() WHERE user_id=:uid",
        "password": "UPDATE password_credentials SET password_changed_at=now() WHERE user_id=:uid",
        "disabled": "UPDATE users SET disabled_at=now() WHERE id=:uid",
        "email": "UPDATE users SET email=:email WHERE id=:uid",
    }[change]
    async with account[1].begin() as db:
        await db.execute(
            text(statement), {"uid": uid, "email": f"{uuid4()}@example.com"}
        )
    assert not await service.confirm(
        uid, password, pending.challenge, SecretStr(authenticator(pending).now())
    )


async def test_preverification_password_rejected(mfa, account):
    service, uid, password, _ = mfa
    async with account[1].begin() as db:
        await db.execute(
            text("UPDATE users SET email_verified_at=clock_timestamp() WHERE id=:uid"),
            {"uid": uid},
        )
    assert await service.begin(uid, password) is None


async def test_attempt_limit(mfa):
    service, uid, password, events = mfa
    for _ in range(5):
        assert not await service.begin(uid, SecretStr("wrong"))
    assert not await service.begin(uid, password)
    assert not events


async def test_tamper_rejected(mfa, account):
    service, uid, password, _ = mfa
    pending = await service.begin(uid, password)
    async with account[1].begin() as db:
        await db.execute(
            text("UPDATE mfa_factors SET pending_id=:new WHERE user_id=:uid"),
            {"new": uid, "uid": uid},
        )
    with pytest.raises(InvalidTag):
        await service.confirm(
            uid, password, uid, SecretStr(authenticator(pending).now())
        )


async def test_permissions(mfa, account):
    for factory in account[2:]:
        async with factory.begin() as db:
            assert not await db.scalar(
                text("""SELECT
              has_function_privilege(current_user,'public.lock_mfa_account(uuid)','EXECUTE')
              OR has_table_privilege(current_user,'public.mfa_factors','SELECT,UPDATE,INSERT,DELETE')
              OR has_table_privilege(current_user,'public.mfa_events','SELECT,UPDATE,INSERT,DELETE')""")
            )
    async with mfa[0].sessions.begin() as db:
        assert not await db.scalar(
            text("""SELECT
              has_table_privilege(current_user,'public.password_credentials','SELECT,UPDATE')
              OR has_table_privilege(current_user,'public.mfa_events','SELECT,UPDATE,DELETE')""")
        )


async def test_security_notification(mfa):
    service, uid, password, _ = mfa
    service.notify = LocalSmtpTransport(
        LocalEmailSettings(smtp_port=int(os.environ["EASEHR_TEST_MAILPIT_PORT"]))
    ).notify_mfa
    pending = await service.begin(uid, password)
    async with httpx.AsyncClient(
        base_url=os.environ["EASEHR_TEST_MAILPIT_URL"], trust_env=False
    ) as client:
        items = (await client.get("/api/v1/messages")).json()["messages"]
        item = next(m for m in items if m["To"][0]["Address"] == f"{uid}@example.com")
        body = (await client.get("/api/v1/message/" + item["ID"])).json()["Text"]
    assert "Authenticator setup started" in body
    assert authenticator(pending).secret not in body


async def test_notification_outage(mfa, caplog):
    service, uid, password, _ = mfa

    async def offline(address, event):
        raise TimeoutError("private SMTP detail")

    service.notify = offline
    pending = await service.begin(uid, password)
    activation = await service.confirm(
        uid, password, pending.challenge, SecretStr(authenticator(pending).now())
    )
    assert activation is not None
    assert "mfa.notification_failed" in caplog.text
    assert "private SMTP detail" not in caplog.text
    assert authenticator(pending).secret not in caplog.text
    assert activation.recovery_codes[0].get_secret_value() not in caplog.text
    assert not await service.begin(uid, password)


async def test_wrong_password_cannot_spend_recovery(mfa):
    service, uid, password, _ = mfa
    active, _ = await enroll(mfa)
    code = active.recovery_codes[0]
    assert not await service.begin(uid, SecretStr("wrong"), code)
    assert await service.begin(uid, password, code)


async def test_mfa_settings_do_not_export_secrets(clean_env, monkeypatch):
    value = secrets.token_hex(32)
    monkeypatch.setenv("EASEHR_MFA_PASSWORD", secrets.token_hex(32))
    monkeypatch.setenv("EASEHR_MFA_KEY", value)
    settings = MfaSettings()
    assert value not in repr(settings)
    assert "mfa_key" not in settings.model_dump()
    assert "db_password" not in settings.model_dump()
    with pytest.raises(ValueError, match="256-bit"):
        MfaService(None, SecretStr(" " * 64), None)


async def test_lost_phone_stays_blocked_after_timeout(mfa, account, setup_key):
    from easehr.modules.authentication.passkeys import begin

    service, uid, password, _ = mfa
    start, backup = setup_key
    assert await service.begin(uid, password, backup)
    async with account[1].begin() as db:
        await db.execute(
            text("UPDATE mfa_factors SET expires_at=now() WHERE user_id=:uid"),
            {"uid": uid},
        )
    assert not await service.verify(uid, password, start.code)
    assert not await begin(service, start)


async def test_recovery_cancels_key_setup(mfa, account, setup_key):
    from easehr.modules.authentication.passkeys import begin

    service, uid, password, _ = mfa
    start, backup = setup_key
    assert await begin(service, start)
    assert await service.begin(uid, password, backup)
    async with account[1].begin() as db:
        assert not await db.scalar(
            text("SELECT count(*) FROM passkey_challenges WHERE user_id=:uid"),
            {"uid": uid},
        )


async def test_restart_after_lost_phone(mfa, account):
    service, uid, password, _ = mfa
    old, _ = await enroll(mfa)
    first = await service.begin(uid, password, old.recovery_codes[0])
    second = await service.begin(uid, password, old.recovery_codes[1])
    assert first.challenge != second.challenge
    activated = await service.confirm(
        uid, password, second.challenge, SecretStr(authenticator(second).now())
    )
    assert activated and len(activated.recovery_codes) == 10
    async with account[1].begin() as db:
        assert (
            await db.scalar(
                text("SELECT phone_blocked FROM mfa_factors WHERE user_id=:uid"),
                {"uid": uid},
            )
            is False
        )
