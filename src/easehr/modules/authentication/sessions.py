"""Account-scoped sessions. Only issue while holding the authenticated user lock."""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from secrets import token_hex
from uuid import UUID, uuid4

from pydantic import Field, SecretStr
from sqlalchemy import delete, insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from easehr.modules.authentication.models import (
    LoginSession,
    MfaEvent,
    PasskeyChallenge,
)
from easehr.modules.users.schemas import UserCreate

COOKIE = "__Host-easehr"
IDLE = timedelta(minutes=15)
LIFETIME = timedelta(hours=8)


class SessionChanged(Exception):
    """The browser page belongs to a different or expired session."""


class Login(UserCreate):
    password: SecretStr = Field(min_length=1, max_length=512, repr=False)
    code: SecretStr = Field(default=SecretStr(""), max_length=6, repr=False)


@dataclass(frozen=True, repr=False)
class Grant:
    secret: SecretStr


def browser_name(agent: str) -> str:
    for marker, name in (
        ("Edg/", "Edge"),
        ("Firefox/", "Firefox"),
        ("Chrome/", "Chrome"),
        ("Safari/", "Safari"),
    ):
        if marker in agent:
            return name
    return "Other browser"


def digest(secret: str) -> bytes | None:
    if not re.fullmatch("[0-9a-f]{64}", secret):
        return None
    return sha256(secret.encode("ascii")).digest()


async def record(db: AsyncSession, uid: UUID, action: str) -> None:
    await db.execute(
        insert(MfaEvent.__table__).values(id=uuid4(), user_id=uid, action=action)
    )


async def active(db: AsyncSession, uid: UUID, now: datetime) -> list[LoginSession]:
    rows = await db.scalars(
        select(LoginSession)
        .where(LoginSession.user_id == uid)
        .order_by(LoginSession.created_at.desc())
    )
    valid = []
    for row in rows:
        if now >= row.created_at + LIFETIME or now >= row.last_seen + IDLE:
            await db.delete(row)
        else:
            valid.append(row)
    return valid


async def issue(
    db: AsyncSession,
    uid: UUID,
    method: str,
    agent: str,
    previous: str,
    *,
    bound_pair: bool = False,
    signer_id: UUID | None = None,
) -> Grant:
    now = await db.scalar(text("SELECT clock_timestamp()"))
    old = digest(previous)
    kept = 0
    for row in await active(db, uid, now):
        if row.token_hash == old or kept >= 9:
            await db.delete(row)
        else:
            kept += 1
    raw = token_hex(32)
    db.add(
        LoginSession(
            id=uuid4(),
            user_id=uid,
            token_hash=digest(raw),
            method=method,
            bound_pair=bound_pair,
            signer_id=signer_id,
            browser=browser_name(agent),
            created_at=now,
            last_seen=now,
        )
    )
    await record(db, uid, "login_" + method)
    return Grant(SecretStr(raw))


async def authenticate(
    db: AsyncSession, secret: str
) -> tuple[LoginSession, list[LoginSession], datetime] | None:
    fingerprint = digest(secret)
    if fingerprint is None:
        return None
    uid = await db.scalar(
        select(LoginSession.user_id).where(LoginSession.token_hash == fingerprint)
    )
    if uid is None:
        return None
    # All issuance and revocation paths lock the account before changing sessions.
    if not await db.scalar(text("SELECT public.lock_passkey_user(:uid)"), {"uid": uid}):
        return None
    now = await db.scalar(text("SELECT clock_timestamp()"))
    rows = await active(db, uid, now)
    current = next((r for r in rows if r.token_hash == fingerprint), None)
    if current is None:
        return None
    return current, rows, now


async def manage(
    db: AsyncSession, secret: str, action: str, target: UUID | None = None
) -> dict | None:
    identity = await authenticate(db, secret)
    if identity is None:
        return None
    current, rows, now = identity
    uid = current.user_id
    if action == "logout-all":
        await db.execute(delete(LoginSession).where(LoginSession.user_id == uid))
        await db.execute(
            delete(PasskeyChallenge).where(PasskeyChallenge.user_id == uid)
        )
        await record(db, uid, "logout_all")
        return {"signed_out": True}
    if action in {"logout", "revoke"}:
        row = (
            current
            if action == "logout"
            else next((r for r in rows if r.id == target), None)
        )
        if row is None:
            return {"removed": False}
        await db.delete(row)
        await record(db, uid, "logout" if row is current else "session_revoked")
        return {"signed_out": row is current, "removed": True}
    if action != "sessions":
        raise ValueError("Unknown operation")
    current.last_seen = max(current.last_seen, now)
    return {
        "sessions": [
            {
                "id": str(r.id),
                "current": r is current,
                "method": r.method,
                "browser": r.browser,
                "created": r.created_at.isoformat(),
                "last_seen": r.last_seen.isoformat(),
                "expires": min(r.created_at + LIFETIME, r.last_seen + IDLE).isoformat(),
            }
            for r in rows
        ]
    }
