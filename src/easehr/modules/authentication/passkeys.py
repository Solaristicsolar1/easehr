"""WebAuthn operations for the isolated local MFA service."""

import json
import logging
from datetime import timedelta
from hashlib import sha256
from secrets import token_bytes, token_hex
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import delete, insert, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import (
    parse_authentication_credential_json,
    parse_client_data_json,
    parse_registration_credential_json,
)
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    CredentialDeviceType,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from easehr.modules.authentication.mfa import MfaService, quarantined
from easehr.modules.authentication.models import (
    MfaEvent,
    MfaFactor,
    Passkey,
    PasskeyChallenge,
)
from easehr.modules.authentication.passwords import hash_password, verify_password
from easehr.modules.authentication.sessions import Grant, Login, issue

RP = "localhost"
ORIGIN = "http://localhost:8765"
UV = UserVerificationRequirement.REQUIRED
logger = logging.getLogger(__name__)


class Start(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    uid: UUID
    password: SecretStr = Field(min_length=1, max_length=512)
    code: SecretStr = Field(default=SecretStr(""), max_length=6)
    action: Literal["add", "verify", "rename", "revoke"]
    target: UUID | None = None
    name: str = Field(default="", max_length=48, pattern=r"^[a-zA-Z0-9 ._()-]*$")


class AddByEmail(Login):
    name: str = Field(min_length=1, max_length=48, pattern=r"^[a-zA-Z0-9 ._()-]*$")
    action: Literal["add"]


class Finish(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    ticket: SecretStr = Field(min_length=64, max_length=64)
    credential: dict


async def _devices(db: AsyncSession, uid: UUID):
    return list(
        await db.scalars(
            select(Passkey).where(Passkey.user_id == uid).order_by(Passkey.created_at)
        )
    )


def _options(flow: PasskeyChallenge, keys: list[Passkey]) -> dict:
    ticket = token_hex(32)
    flow.ticket_hash = sha256(ticket.encode()).digest()
    flow.challenge = token_bytes(32)
    ids = [
        k.credential_id for k in keys if flow.action != "revoke" or k.id != flow.target
    ]
    if flow.stage == "prove":
        ids = [flow.credential_id]
    descriptors = [PublicKeyCredentialDescriptor(id=value) for value in ids]
    if flow.stage == "create":
        options = generate_registration_options(
            rp_id=RP,
            rp_name="EaseHR Local",
            user_id=flow.user_id.bytes,
            user_name=str(flow.user_id),
            challenge=flow.challenge,
            exclude_credentials=descriptors,
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.PREFERRED, user_verification=UV
            ),
        )
    else:
        options = generate_authentication_options(
            rp_id=RP,
            challenge=flow.challenge,
            allow_credentials=descriptors,
            user_verification=UV,
        )
    return {
        "ticket": ticket,
        "stage": flow.stage,
        "options": json.loads(options_to_json(options)),
    }


def _audit(db: AsyncSession, uid: UUID, event: str):
    return db.execute(
        insert(MfaEvent.__table__).values(id=uuid4(), user_id=uid, action=event)
    )


async def begin(
    service: MfaService,
    request: Start | AddByEmail,
    *,
    require_bound_pair: bool = False,
) -> dict | None:
    """Only the trusted caller may require a pair of non-syncable credentials."""
    async with service.sessions.begin() as db:
        if isinstance(request, AddByEmail):
            account = (
                await db.execute(
                    text("SELECT * FROM public.login_account(:email)"),
                    {"email": request.email},
                )
            ).one_or_none()
            if account is None:
                await hash_password(SecretStr(token_hex(32)))
                return None
            request = Start(
                uid=account.uid,
                password=request.password,
                code=request.code,
                name=request.name,
                action="add",
            )
        else:
            account = (
                await db.execute(
                    text("SELECT * FROM public.lock_mfa_account(:uid)"),
                    {"uid": request.uid},
                )
            ).one_or_none()
        uid = request.uid
        if account is None or await quarantined(db, uid):
            return None
        if not await verify_password(request.password, SecretStr(account.credential)):
            await _audit(db, uid, "passkey_denied")
            return None
        keys = await _devices(db, uid)
        if require_bound_pair:
            keys = [k for k in keys if not k.backup_eligible]
            if request.action != "verify" or len(keys) < 2:
                await _audit(db, uid, "passkey_policy_denied")
                return None
        if request.action in {"rename", "revoke"} and not any(
            k.id == request.target for k in keys
        ):
            return None
        if request.action == "revoke" and len(keys) < 2:
            return None
        if request.action in {"add", "rename"} and not request.name.strip():
            return None
        if request.action == "add" and len(keys) >= 10:
            return None
        now = await db.scalar(text("SELECT clock_timestamp()"))
        if not keys:
            # A password or backup code alone cannot bootstrap a stronger factor.
            factor = await db.get(MfaFactor, uid)
            if request.action != "add" or factor is None or factor.active_id is None:
                return None
            verified, _ = service._apply(
                factor, "verify", request.code.get_secret_value(), None, now, False
            )
            if verified is not True:
                await _audit(db, uid, "passkey_denied")
                return None
        await db.execute(
            delete(PasskeyChallenge).where(PasskeyChallenge.user_id == uid)
        )
        flow = PasskeyChallenge(
            user_id=uid,
            action="bound_verify" if require_bound_pair else request.action,
            target=request.target,
            name=request.name.strip(),
            stage="authorize" if keys else "create",
            expires_at=now + timedelta(minutes=3),
        )
        options = _options(flow, keys)
        db.add(flow)
        await _audit(db, uid, "passkey_started")
        return options


def _register(flow: PasskeyChallenge, response: dict):
    cred = parse_registration_credential_json(response)
    if parse_client_data_json(cred.response.client_data_json).cross_origin:
        raise ValueError
    result = verify_registration_response(
        credential=cred,
        expected_challenge=flow.challenge,
        expected_rp_id=RP,
        expected_origin=ORIGIN,
        require_user_verification=True,
    )
    if (
        not 1 <= len(result.credential_id) <= 1023
        or len(result.credential_public_key) > 1024
    ):
        raise ValueError
    flow.credential_id = result.credential_id
    flow.public_key = result.credential_public_key
    flow.counter = result.sign_count
    flow.backup_eligible = (
        result.credential_device_type == CredentialDeviceType.MULTI_DEVICE
    )


def _verify(flow: PasskeyChallenge, keys: list[Passkey], response: dict):
    cred = parse_authentication_credential_json(response)
    if parse_client_data_json(cred.response.client_data_json).cross_origin:
        raise ValueError
    if cred.response.user_handle not in (None, flow.user_id.bytes):
        raise ValueError
    if flow.action == "bound_verify":
        keys = [k for k in keys if not k.backup_eligible]
        if len(keys) < 2:
            raise ValueError
    candidates = [flow] if flow.stage == "prove" else keys
    key = next((k for k in candidates if k.credential_id == cred.raw_id), None)
    if key is None or (flow.action == "revoke" and key.id == flow.target):
        raise ValueError
    result = verify_authentication_response(
        credential=cred,
        expected_challenge=flow.challenge,
        expected_rp_id=RP,
        expected_origin=ORIGIN,
        credential_public_key=key.public_key,
        credential_current_sign_count=key.counter,
        require_user_verification=True,
    )
    if key.backup_eligible != (
        result.credential_device_type == CredentialDeviceType.MULTI_DEVICE
    ):
        raise ValueError
    key.counter = result.new_sign_count
    return key


async def _advance(db, flow, keys, response):
    if flow.stage == "create":
        _register(flow, response)
        flow.stage = "prove"
        return _options(flow, keys), "passkey_created"
    _verify(flow, keys, response)
    if flow.stage == "prove":
        # With no attestation, require a fresh signature before trusting the key.
        added = await db.scalar(
            pg_insert(Passkey)
            .values(
                id=uuid4(),
                user_id=flow.user_id,
                credential_id=flow.credential_id,
                public_key=flow.public_key,
                counter=flow.counter,
                backup_eligible=flow.backup_eligible,
                name=flow.name,
            )
            .on_conflict_do_nothing()
            .returning(Passkey.id)
        )
        if not added:
            return None, "passkey_denied"
        factor = await db.get(MfaFactor, flow.user_id)
        if factor is not None:
            factor.pending_id = factor.pending_seed = factor.expires_at = None
        event = "passkey_added"
    elif flow.action == "add":
        flow.stage = "create"
        return _options(flow, keys), "passkey_authorized"
    elif flow.action in {"rename", "revoke"}:
        target = next((k for k in keys if k.id == flow.target), None)
        if target is None:
            return None, "passkey_denied"
        if flow.action == "rename":
            target.name = flow.name
            event = "passkey_renamed"
        else:
            if len(keys) < 2:
                return None, "passkey_denied"
            await db.delete(target)
            event = "passkey_revoked"
    else:
        event = (
            "passkey_bound_verified"
            if flow.action == "bound_verify"
            else "passkey_verified"
        )
    await db.flush()
    devices = await _devices(db, flow.user_id)
    return {
        "event": event,
        "devices": [
            {"id": str(k.id), "name": k.name, "backupEligible": k.backup_eligible}
            for k in devices
        ],
    }, event


async def start_login(
    service: MfaService, login: Login, agent: str, previous: str
) -> Grant | dict | None:
    """Choose the required factor on the server, regardless of submitted code."""
    async with service.sessions.begin() as db:
        account = (
            await db.execute(
                text("SELECT * FROM public.login_account(:email)"),
                {"email": login.email},
            )
        ).one_or_none()
        if account is None:
            # Keep an Argon2 work cost for unknown, blocked and ineligible accounts.
            await hash_password(SecretStr(token_hex(32)))
            return None
        uid = account.uid
        if await quarantined(db, uid):
            await hash_password(SecretStr(token_hex(32)))
            return None
        if not await verify_password(login.password, SecretStr(account.credential)):
            await _audit(db, uid, "login_denied")
            return None
        now = await db.scalar(text("SELECT clock_timestamp()"))
        keys = await _devices(db, uid)
        if keys:
            await db.execute(
                delete(PasskeyChallenge).where(PasskeyChallenge.user_id == uid)
            )
            flow = PasskeyChallenge(
                user_id=uid,
                action="login",
                stage="authorize",
                name="",
                expires_at=now + timedelta(minutes=3),
            )
            options = _options(flow, keys)
            db.add(flow)
            await _audit(db, uid, "login_challenge")
            return options
        factor = await db.get(MfaFactor, uid)
        if factor is not None and factor.active_id is not None:
            verified, _ = service._apply(
                factor, "verify", login.code.get_secret_value(), None, now, False
            )
            if verified is True:
                return await issue(db, uid, "totp", agent, previous)
        await _audit(db, uid, "login_denied")
        return None


async def finish(
    service: MfaService,
    request: Finish,
    *,
    login: bool = False,
    enrollment_only: bool = False,
    agent: str = "",
    previous: str = "",
) -> dict | Grant | None:
    digest = sha256(request.ticket.get_secret_value().encode()).digest()
    async with service.sessions.begin() as db:
        uid = await db.scalar(
            select(PasskeyChallenge.user_id).where(
                PasskeyChallenge.ticket_hash == digest
            )
        )
        if uid is None:
            return None
        # Recheck the ticket after waiting for the same user lock as start and TOTP.
        recipient = await db.scalar(
            text("SELECT public.lock_passkey_user(:uid)"), {"uid": uid}
        )
        flow = await db.scalar(
            select(PasskeyChallenge)
            .where(
                PasskeyChallenge.user_id == uid, PasskeyChallenge.ticket_hash == digest
            )
            .with_for_update()
        )
        if (
            flow is None
            or recipient is None
            or flow.action == "recovery"
            or (enrollment_only and flow.action != "add")
            or await quarantined(db, uid)
        ):
            return None
        result, event = None, "passkey_denied"
        if (flow.action == "login") == login and flow.expires_at > await db.scalar(
            text("SELECT clock_timestamp()")
        ):
            keys = await _devices(db, uid)
            try:
                if login:
                    signer = _verify(flow, keys, request.credential)
                    bound_pair = (
                        not signer.backup_eligible
                        and sum(not k.backup_eligible for k in keys) >= 2
                    )
                    await db.delete(flow)
                    return await issue(
                        db,
                        uid,
                        "passkey",
                        agent,
                        previous,
                        bound_pair=bound_pair,
                        signer_id=signer.id,
                    )
                result, event = await _advance(db, flow, keys, request.credential)
            except (
                WebAuthnException,
                ValueError,
                TypeError,
                KeyError,
                IndexError,
                OverflowError,
            ):
                # Commit the denial so an invalid proof cannot reuse this ticket.
                result, event = None, "passkey_denied"
        if not result or "ticket" not in result:
            await db.delete(flow)
        await _audit(db, uid, event)
    if event in {"passkey_added", "passkey_revoked", "passkey_renamed"}:
        try:
            await service.notify(recipient, event)
        except (OSError, ValueError):
            logger.error("passkey.notification_failed")
    return result
