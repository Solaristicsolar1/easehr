"""Password plus authenticator checks for trusted server-side callers."""

import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from secrets import compare_digest, token_bytes, token_hex
from uuid import UUID, uuid4

import pyotp
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from easehr.modules.authentication.models import MfaEvent, MfaFactor, Passkey
from easehr.modules.authentication.passwords import verify_password
from easehr.modules.authentication.sessions import authenticate, record

logger = logging.getLogger(__name__)


@dataclass(frozen=True, repr=False)
class Enrollment:
    challenge: UUID
    uri: SecretStr


@dataclass(frozen=True, repr=False)
class Activation:
    recovery_codes: tuple[SecretStr, ...]


def _recovery_hash(uid: UUID, factor: UUID, code: str) -> bytes:
    return sha256(uid.bytes + factor.bytes + code.encode("ascii")).digest()


def _match(seed: str, code: str, now: datetime, last: int | None) -> int | None:
    if not re.fullmatch(r"[0-9]{6}", code):
        return None
    otp = pyotp.TOTP(seed)
    step = int(now.timestamp()) // otp.interval
    for counter in (step, step - 1, step + 1):
        if compare_digest(otp.generate_otp(counter), code):
            return counter if last is None or counter > last else None
    return None


class ReplaceCodes(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    session: UUID
    password: SecretStr = Field(min_length=1, max_length=512)
    code: SecretStr = Field(min_length=6, max_length=6)


def _new_codes(row: MfaFactor, challenge: UUID):
    codes = tuple(SecretStr(token_hex(16)) for _ in range(10))
    row.recovery_hashes = [
        _recovery_hash(row.user_id, challenge, c.get_secret_value()) for c in codes
    ]
    return codes


class MfaService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        key: SecretStr,
        notify: Callable[[str, str], Awaitable[None]],
        recovery_notice: Callable[[str, str, UUID], Awaitable[None]] | None = None,
    ):
        self.sessions = sessions
        if not re.fullmatch("[0-9a-fA-F]{64}", key.get_secret_value()):
            raise ValueError("MFA requires a 256-bit hexadecimal key.")
        self.cipher = AESGCM(bytes.fromhex(key.get_secret_value()))
        self.notify = notify
        self.recovery_notice = recovery_notice

    async def alert_recovery(self, address: str, event: str, case_id: UUID) -> None:
        if self.recovery_notice is not None:
            await self.recovery_notice(address, event, case_id)
        else:
            await self.notify(address, event)

    def _open(self, uid: UUID, factor: UUID, data: bytes) -> str:
        return self.cipher.decrypt(
            data[:12], data[12:], uid.bytes + factor.bytes
        ).decode("ascii")

    def _start(self, row: MfaFactor, now: datetime) -> Enrollment:
        challenge = uuid4()
        seed = pyotp.random_base32()
        nonce = token_bytes(12)
        row.pending_seed = nonce + self.cipher.encrypt(
            nonce, seed.encode("ascii"), row.user_id.bytes + challenge.bytes
        )
        row.pending_id = challenge
        row.expires_at = now + timedelta(minutes=10)
        uri = pyotp.TOTP(seed).provisioning_uri(
            name=str(row.user_id), issuer_name="EaseHR"
        )
        return Enrollment(challenge, SecretStr(uri))

    def _activate(
        self, row: MfaFactor, challenge: UUID, code: str, now: datetime
    ) -> Activation | None:
        if (
            row.pending_id != challenge
            or row.expires_at is None
            or now >= row.expires_at
        ):
            return None
        seed = self._open(row.user_id, challenge, row.pending_seed)
        step = _match(seed, code, now, None)
        if step is None:
            return None
        codes = _new_codes(row, challenge)
        row.active_id, row.encrypted_seed, row.last_step = (
            challenge,
            row.pending_seed,
            step,
        )
        row.pending_id = row.pending_seed = row.expires_at = None
        row.phone_blocked = False
        return Activation(codes)

    async def begin(
        self, uid: UUID, password: SecretStr, current: SecretStr | None = None
    ) -> Enrollment | None:
        """Replacement requires a fresh authenticator or single-use backup code."""
        result = await self._attempt(uid, password, "begin", current)
        return result if isinstance(result, Enrollment) else None

    async def confirm(
        self, uid: UUID, password: SecretStr, challenge: UUID, code: SecretStr
    ) -> Activation | None:
        result = await self._attempt(uid, password, "confirm", code, challenge)
        return result if isinstance(result, Activation) else None

    async def verify(self, uid: UUID, password: SecretStr, code: SecretStr) -> bool:
        """Recovery codes cannot grant normal access."""
        return await self._attempt(uid, password, "verify", code) is True

    async def _attempt(
        self,
        uid: UUID,
        password: SecretStr,
        action: str,
        proof: SecretStr | None,
        challenge: UUID | None = None,
    ) -> Enrollment | Activation | bool | None:
        result = None
        event = "denied"
        async with self.sessions.begin() as db:
            account = (
                await db.execute(
                    text("SELECT * FROM public.lock_mfa_account(:uid)"), {"uid": uid}
                )
            ).one_or_none()
            if account is None or await quarantined(db, uid):
                logger.info("mfa.unavailable_or_limited")
                return None
            if await verify_password(password, SecretStr(account.credential)):
                row = await db.get(MfaFactor, uid)
                # A legacy key-only account is not a first-time enrollment.
                # Never let the operator CLI replace its MFA using just a password.
                if (row is None or row.active_id is None) and await db.scalar(
                    select(Passkey.id).where(Passkey.user_id == uid).limit(1)
                ):
                    await record(db, uid, "denied")
                    return None
                if row is None and action == "begin" and account.eligible:
                    row = MfaFactor(user_id=uid, recovery_hashes=[])
                    db.add(row)
                if row is not None:
                    now = await db.scalar(text("SELECT clock_timestamp()"))
                    code = proof.get_secret_value() if proof is not None else ""
                    result, event = self._apply(
                        row, action, code, challenge, now, account.eligible
                    )
            await db.execute(
                insert(MfaEvent.__table__).values(id=uuid4(), user_id=uid, action=event)
            )
        if event not in {"verified", "denied"}:
            try:
                await self.notify(account.recipient, event)
            except (OSError, ValueError):
                logger.error("mfa.notification_failed")
        return result

    async def replace_codes(self, cookie: str, request: ReplaceCodes) -> dict | None:
        """Rotate only with the current authenticator. The DB invalidates sessions."""
        async with self.sessions.begin() as db:
            identity = await authenticate(db, cookie)
            if (
                not identity
                or identity[0].id != request.session
                or identity[0].method != "totp"
            ):
                return None
            uid = identity[0].user_id
            account = (
                await db.execute(
                    text("SELECT * FROM public.lock_mfa_account(:uid)"), {"uid": uid}
                )
            ).one_or_none()
            if not account or await quarantined(db, uid):
                return None
            row = await db.get(MfaFactor, uid)
            if (
                not row
                or not row.active_id
                or row.phone_blocked
                or not await verify_password(
                    request.password, SecretStr(account.credential)
                )
            ):
                await record(db, uid, "codes_denied")
                return None
            now = await db.scalar(text("SELECT clock_timestamp()"))
            verified, _ = self._apply(
                row, "verify", request.code.get_secret_value(), None, now, False
            )
            if verified is not True:
                await record(db, uid, "codes_denied")
                return None
            row.pending_id = row.pending_seed = row.expires_at = None
            codes = _new_codes(row, row.active_id)
            await record(db, uid, "codes_replaced")
        try:
            await self.notify(account.recipient, "codes_replaced")
        except (OSError, ValueError):
            logger.error("mfa.notification_failed")
        return {"backups": [c.get_secret_value() for c in codes]}

    def _apply(
        self,
        row: MfaFactor,
        action: str,
        code: str,
        challenge: UUID | None,
        now: datetime,
        eligible: bool,
    ) -> tuple[Enrollment | Activation | bool | None, str]:
        """Mutate only while the caller holds the account lock."""
        denied = (None, "denied")
        if action == "confirm":
            if challenge is None:
                return denied
            activation = self._activate(row, challenge, code, now)
            return (activation, "activated") if activation else denied

        if row.active_id is None:
            if action == "begin" and eligible:
                return self._start(row, now), "enrollment_started"
            return denied

        step = None
        if not row.phone_blocked and re.fullmatch(r"[0-9]{6}", code):
            seed = self._open(row.user_id, row.active_id, row.encrypted_seed)
            step = _match(seed, code, now, row.last_step)
        if step is not None:
            row.last_step = step
            if action == "verify":
                return True, "verified"
            if action == "begin":
                return self._start(row, now), "replacement_started"

        if action != "begin" or not re.fullmatch("[0-9a-f]{32}", code):
            return denied
        digest = _recovery_hash(row.user_id, row.active_id, code)
        remaining = [h for h in row.recovery_hashes if not compare_digest(h, digest)]
        if len(remaining) == len(row.recovery_hashes):
            return denied
        # Persist independently of QR expiry. Only activation clears this block.
        row.phone_blocked = True
        row.recovery_hashes = remaining
        return self._start(row, now), "recovery_started"


async def quarantined(db: AsyncSession, uid: UUID) -> bool:
    """Call after taking the account lock, including on login and device setup."""
    return bool(
        await db.scalar(
            text("""
        SELECT EXISTS (SELECT FROM public.recovery_cases WHERE user_id=:uid
        AND state IN ('rechecking','waiting','released','enrolling','disputed'))
    """),
            {"uid": uid},
        )
    )
