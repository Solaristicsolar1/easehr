"""Local supervised replacement. Recovery never issues a login session."""

from datetime import timedelta
from secrets import compare_digest, token_hex
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import delete, select, text, update

from easehr.modules.authentication.models import (
    LoginSession,
    MfaFactor,
    PasskeyChallenge,
    RecoveryCase,
)
from easehr.modules.authentication.passwords import verify_password
from easehr.modules.authentication.sessions import authenticate, digest


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    organisation_id: UUID
    member_id: UUID
    evidence: Literal["in_person"]


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    case_id: UUID
    organisation_id: UUID
    member_id: UUID
    evidence: Literal["verified_callback", "supervised_handoff", "cancel"]


class Dispute(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    case_id: UUID
    password: SecretStr = Field(min_length=1, max_length=512)


class Redeem(Dispute):
    code: SecretStr = Field(min_length=64, max_length=64)


async def scope(db, org, member, hr, reviewer):
    return await db.scalar(
        text("SELECT public.recovery_scope(:org,:member,:hr,:reviewer)"),
        {"org": org, "member": member, "hr": hr, "reviewer": reviewer},
    )


async def event(db, case, actor, action):
    await db.execute(
        text("SELECT public.recovery_event(:cid,:actor,:action)"),
        {"cid": case.id, "actor": actor, "action": action},
    )


async def now(db):
    return await db.scalar(text("SELECT clock_timestamp()"))


async def recipient(db, uid):
    return await db.scalar(text("SELECT public.lock_passkey_user(:uid)"), {"uid": uid})


async def locked(db, cid):
    return await db.scalar(
        select(RecoveryCase).where(RecoveryCase.id == cid).with_for_update()
    )


async def clear(db, case):
    case.token_hash = case.first_id = case.first_key = case.first_counter = None
    await db.execute(
        delete(PasskeyChallenge).where(PasskeyChallenge.user_id == case.user_id)
    )


async def stop(db, case, actor):
    if case.state not in (
        "requested",
        "rechecking",
        "waiting",
        "released",
        "enrolling",
    ):
        return None
    if case.state == "requested":
        case.state = "cancelled"
    else:
        case.state = "disputed"
        await clear(db, case)
    await event(db, case, actor, case.state)
    return {"state": case.state}


async def review(service, cookie, request: Request | Review):
    async with service.sessions.begin() as db:
        identity = await authenticate(db, cookie)
        if not identity:
            return None
        current, _, stamp = identity
        if current.method != "totp" or stamp >= current.created_at + timedelta(
            minutes=5
        ):
            return None
        actor = current.user_id
        org, member = request.organisation_id, request.member_id
        if isinstance(request, Request):
            uid = await scope(db, org, member, actor, None)
            if not uid or not (address := await recipient(db, uid)):
                return None
            existing = await db.scalar(
                select(RecoveryCase)
                .where(
                    RecoveryCase.user_id == uid,
                    RecoveryCase.state.not_in(("complete", "cancelled")),
                )
                .with_for_update()
            )
            state = "requested"
            if existing:
                if existing.state == "disputed" or stamp < existing.deadline:
                    return None
                if existing.state != "requested":
                    state = "rechecking"
                    await clear(db, existing)
                existing.state = "cancelled"
                await event(db, existing, actor, "expired")
                await db.flush()
            case = RecoveryCase(
                id=uuid4(),
                organisation_id=org,
                member_id=member,
                user_id=uid,
                hr=actor,
                state=state,
                deadline=stamp + timedelta(hours=24),
            )
            db.add(case)
            await db.flush()
            await event(db, case, actor, "in_person")
            await service.alert_recovery(address, "assisted_requested", case.id)
            return {"case_id": str(case.id), "state": case.state}
        case = await locked(db, request.case_id)
        if not case or (case.organisation_id, case.member_id) != (org, member):
            return None
        if request.evidence == "cancel" and actor not in (case.hr, case.reviewer):
            return None
        reviewer = actor if request.evidence == "verified_callback" else case.reviewer
        if await scope(db, org, member, case.hr, reviewer) != case.user_id:
            return None
        address = await recipient(db, case.user_id)
        stamp = await now(db)
        if not address:
            return None
        if request.evidence == "cancel":
            return await stop(db, case, actor)
        if request.evidence == "verified_callback":
            if case.state not in ("requested", "rechecking") or stamp >= case.deadline:
                return None
            await clear(db, case)
            await db.execute(
                delete(LoginSession).where(LoginSession.user_id == case.user_id)
            )
            await db.execute(
                update(MfaFactor)
                .where(MfaFactor.user_id == case.user_id)
                .values(pending_id=None, pending_seed=None, expires_at=None)
            )
            # Mailpit must accept the warning before starting the clock.
            await service.alert_recovery(address, "assisted_waiting", case.id)
            case.ready_at = await now(db) + timedelta(hours=24)
            case.reviewer = actor
            case.state = "waiting"
            case.deadline = case.ready_at + timedelta(hours=24)
            await event(db, case, actor, "verified_callback")
            return {"state": case.state, "ready_at": case.ready_at.isoformat()}
        if (
            actor != case.hr
            or case.state != "waiting"
            or not case.ready_at <= stamp < case.deadline
        ):
            return None
        await service.alert_recovery(address, "assisted_release", case.id)
        code = token_hex(32)
        case.token_hash = digest(code)
        case.state = "released"
        case.deadline = min(case.deadline, stamp + timedelta(minutes=10))
        await event(db, case, actor, "supervised_handoff")
        return {"state": case.state, "code": code}


async def claim(service, request: Dispute):
    async with service.sessions.begin() as db:
        case = await locked(db, request.case_id)
        if not case or case.state not in (
            "requested",
            "rechecking",
            "waiting",
            "released",
            "enrolling",
        ):
            return None
        uid = case.user_id
        account = (
            await db.execute(
                text("SELECT * FROM public.lock_mfa_account(:uid)"), {"uid": uid}
            )
        ).one_or_none()
        if not account or not await verify_password(
            request.password, SecretStr(account.credential)
        ):
            await event(db, case, uid, "claim_denied")
            return None
        if not isinstance(request, Redeem):
            return await stop(db, case, uid)
        if (
            case.state != "released"
            or await now(db) >= case.deadline
            or not case.token_hash
            or not compare_digest(
                case.token_hash, digest(request.code.get_secret_value()) or b""
            )
            or await scope(
                db, case.organisation_id, case.member_id, case.hr, case.reviewer
            )
            != uid
        ):
            await event(db, case, uid, "claim_denied")
            return None
        case.token_hash = None
        case.state = "enrolling"
        row = await db.get(MfaFactor, uid)
        if row is None:
            row = MfaFactor(user_id=uid, recovery_hashes=[])
            db.add(row)
        enrollment = service._start(row, await now(db))
        ticket = token_hex(32)
        case.token_hash = digest(ticket)
        await event(db, case, uid, "enrolling")
        return {"ticket": ticket, "uri": enrollment.uri.get_secret_value()}


class Confirm(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    case_id: UUID
    ticket: SecretStr = Field(min_length=64, max_length=64)
    code: SecretStr = Field(min_length=6, max_length=6)


async def finish_recovery(service, request: Confirm):
    """A single supervised attempt replaces the authenticator without signing in."""
    async with service.sessions.begin() as db:
        case = await locked(db, request.case_id)
        if (
            not case
            or case.state != "enrolling"
            or not case.token_hash
            or not compare_digest(
                case.token_hash, digest(request.ticket.get_secret_value()) or b""
            )
        ):
            return None
        uid = case.user_id
        if (
            await scope(
                db, case.organisation_id, case.member_id, case.hr, case.reviewer
            )
            != uid
        ):
            return None
        address = await recipient(db, uid)
        row = await db.get(MfaFactor, uid)
        stamp = await now(db)
        if not address or stamp >= case.deadline or not row or not row.pending_id:
            return None
        activation = service._activate(
            row, row.pending_id, request.code.get_secret_value(), stamp
        )
        if not activation:
            await stop(db, case, uid)
            return None
        await db.execute(delete(LoginSession).where(LoginSession.user_id == uid))
        case.token_hash = None
        case.state = "complete"
        await db.flush()
        await event(db, case, uid, "complete")
        await service.alert_recovery(address, "assisted_complete", case.id)
        return {
            "state": "complete",
            "backups": [code.get_secret_value() for code in activation.recovery_codes],
        }
