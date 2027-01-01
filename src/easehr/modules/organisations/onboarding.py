"""Local onboarding. A mailbox proof can create a new identity, never replace one."""

import json
from datetime import timedelta
from hashlib import sha256
from secrets import token_bytes, token_hex
from typing import Annotated, Literal
from uuid import UUID, uuid4

import pyotp
import segno
from cryptography.exceptions import InvalidTag
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints
from sqlalchemy import delete, select, text

from easehr.database.models import MfaFactor, Signup
from easehr.modules.authentication import passkeys
from easehr.modules.authentication.models import Passkey, PasskeyChallenge
from easehr.modules.authentication.passwords import hash_password
from easehr.modules.authentication.sessions import SessionChanged, authenticate, record
from easehr.modules.users.schemas import UserCreate

# UI hint only. Migration 0066 enforces delivery independently.
PERSONAL_HOSTS = [
    "gmail.com",
    "googlemail.com",
    "outlook.com",
    "hotmail.com",
    "live.com",
    "msn.com",
    "yahoo.com",
    "yahoo.co.uk",
    "ymail.com",
    "icloud.com",
    "me.com",
    "proton.me",
    "protonmail.com",
    "aol.com",
]

Name = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=100,
        pattern=r"^[\p{L}\p{M}\p{N} .,'&()/_-]+$",
    ),
]
Role = Literal["employee", "manager", "hr", "admin", "security"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, strict=True)


class Proof(Input):
    code: SecretStr = Field(min_length=64, max_length=64, repr=False)


class KeySetup(Proof):
    password: SecretStr = Field(min_length=15, max_length=128, repr=False)
    method: Literal["passkey", "security-key"]


class Complete(Proof):
    password: SecretStr = Field(min_length=15, max_length=128, repr=False)
    otp: SecretStr = Field(min_length=6, max_length=6, repr=False)


class Company(Input):
    personal: bool = False
    name: Name
    display_name: Name


class Scoped(Input):
    organisation_id: UUID


class JoinPolicy(Scoped):
    required: bool


class Position(Scoped):
    department: Name = Field(max_length=80)
    title: Name


class Item(Scoped):
    id: UUID


class Invite(UserCreate):
    organisation_id: UUID
    display_name: Name
    position_id: UUID
    role: Role
    manager_id: UUID | None = None


MODELS = {
    "key-setup": KeySetup,
    "key-confirm": passkeys.Finish,
    "add-position": Position,
    "signup": UserCreate,
    "employee": UserCreate,
    "join-policy": JoinPolicy,
    "setup": Proof,
    "complete": Complete,
    "register": Company,
    "verify": Proof,
    "preview": Proof,
    "accept": Proof,
    "position": Position,
    "list": Scoped,
    "archive": Item,
    "invite": Invite,
    "approve": Item,
    "cancel": Item,
}


def fingerprint(purpose, secret):
    return sha256((purpose + ":" + secret.get_secret_value()).encode()).digest()


def signup_context(pending):
    return (
        b"signup-key:" + pending.id.bytes + pending.fingerprint + pending.email.encode()
    )


async def signup_key(service, db, pending, request, now):
    """Reuse the locked, expiring signup row. Keep the secret ticket off disk."""
    if isinstance(request, KeySetup):
        try:
            encoded = (await hash_password(request.password)).get_secret_value()
        except ValueError:
            return None
        pending.challenge = uuid4()
        pending.expires_at = now + timedelta(minutes=5)
        state = {"password": encoded, "method": request.method, "stage": "create"}
    else:
        try:
            state = json.loads(
                service.cipher.decrypt(
                    pending.seed[:12], pending.seed[12:], signup_context(pending)
                )
            )
        except InvalidTag:
            await db.delete(pending)
            return None
    flow = PasskeyChallenge(user_id=pending.id, action="add", stage=state["stage"])
    if isinstance(request, passkeys.Finish):
        proving = flow.stage == "prove"
        flow.challenge = bytes.fromhex(state["challenge"])
        try:
            if flow.stage == "create":
                passkeys._register(flow, request.credential)
                state.update(
                    stage="prove",
                    credential=flow.credential_id.hex(),
                    public_key=flow.public_key.hex(),
                    counter=flow.counter,
                    backup=flow.backup_eligible,
                )
                flow.stage = "prove"
            else:
                flow.credential_id = bytes.fromhex(state["credential"])
                flow.public_key = bytes.fromhex(state["public_key"])
                flow.counter = state["counter"]
                flow.backup_eligible = state["backup"]
                passkeys._verify(flow, [], request.credential)
        except (
            passkeys.WebAuthnException,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            OverflowError,
        ):
            await db.delete(pending)
            return None
        if proving:
            if not await db.scalar(
                text("SELECT public.finish_signup(:id,:proof,:encoded)"),
                {
                    "id": pending.id,
                    "proof": pending.fingerprint,
                    "encoded": state["password"],
                },
            ):
                return None
            # A duplicate credential must roll the entire signup transaction back.
            db.add(
                Passkey(
                    id=uuid4(),
                    user_id=pending.id,
                    credential_id=flow.credential_id,
                    public_key=flow.public_key,
                    counter=flow.counter,
                    backup_eligible=flow.backup_eligible,
                    name="Security key"
                    if state["method"] == "security-key"
                    else "Passkey",
                )
            )
            await db.flush()
            await record(db, pending.id, "signup_complete")
            await record(db, pending.id, "passkey_added")
            return {"created": True}
    result = passkeys._options(flow, [])
    if flow.stage == "create" and state["method"] == "security-key":
        result["options"]["authenticatorSelection"]["authenticatorAttachment"] = (
            "cross-platform"
        )
        result["options"]["hints"] = ["security-key"]
    state["challenge"] = flow.challenge.hex()
    pending.fingerprint = fingerprint("key-confirm", SecretStr(result["ticket"]))
    nonce = token_bytes(12)
    pending.seed = nonce + service.cipher.encrypt(
        nonce, json.dumps(state).encode(), signup_context(pending)
    )
    return result


async def signup(service, action, request, send):
    async with service.sessions.begin() as db:
        now = await db.scalar(text("SELECT clock_timestamp()"))
        if action in ("signup", "employee"):
            address = request.email.lower()
            if not await db.scalar(
                text("SELECT public.signup_allowed(:address)"), {"address": address}
            ):
                return {"requested": True}
            if action == "employee" and not await db.scalar(
                text("SELECT public.invited_email(:address)"), {"address": address}
            ):
                return {"requested": True}
            await db.execute(delete(Signup).where(Signup.expires_at <= now))
            if await db.scalar(
                select(Signup.id).where(
                    Signup.email == address, Signup.challenge.is_not(None)
                )
            ):
                return {"requested": True}
            await db.execute(delete(Signup).where(Signup.email == address))
            secret = SecretStr(token_hex(32))
            db.add(
                Signup(
                    id=uuid4(),
                    email=address,
                    fingerprint=fingerprint("setup", secret),
                    expires_at=now + timedelta(minutes=15),
                )
            )
            await db.flush()
            await send(address, "signup", secret, {})
            return {"requested": True}
        if action == "key-confirm":
            proof = fingerprint(action, request.ticket)
        else:
            proof = fingerprint(
                "setup" if action == "key-setup" else action, request.code
            )
        pending = await db.scalar(
            select(Signup).where(Signup.fingerprint == proof).with_for_update()
        )
        if not pending or pending.expires_at <= now or pending.attempts >= 5:
            return None
        if action in ("key-setup", "key-confirm"):
            return await signup_key(service, db, pending, request, now)
        factor = MfaFactor(user_id=pending.id, recovery_hashes=[])
        if action == "setup":
            enrollment = service._start(factor, now)
            secret = SecretStr(token_hex(32))
            pending.challenge = enrollment.challenge
            pending.seed = factor.pending_seed
            pending.expires_at = factor.expires_at
            pending.fingerprint = fingerprint("complete", secret)
            uri = enrollment.uri.get_secret_value()
            # Keep the provisioning URI local. The matrix is as sensitive as the key.
            qr = segno.make_qr(uri, error="m")
            return {
                "ticket": secret.get_secret_value(),
                "key": pyotp.parse_uri(uri).secret,
                "qr": ["".join(map(str, row)) for row in qr.matrix],
                "ttl": int((pending.expires_at - now).total_seconds()),
            }
        factor.pending_id = pending.challenge
        factor.pending_seed = pending.seed
        factor.expires_at = pending.expires_at
        activation = service._activate(
            factor, pending.challenge, request.otp.get_secret_value(), now
        )
        if not activation:
            pending.attempts += 1
            return None
        try:
            password = await hash_password(request.password)
        except ValueError:
            return None
        if not await db.scalar(
            text("SELECT public.finish_signup(:id,:proof,:encoded)"),
            {"id": pending.id, "proof": proof, "encoded": password.get_secret_value()},
        ):
            return None
        db.add(factor)
        await record(db, pending.id, "signup_complete")
        return {
            "user_id": str(pending.id),
            "backups": [c.get_secret_value() for c in activation.recovery_codes],
        }


async def operate(
    service, cookie, action, data, send, *, expected_session: UUID | None = None
):
    request = MODELS[action].model_validate_json(data)
    if action in (
        "signup",
        "employee",
        "setup",
        "complete",
        "key-setup",
        "key-confirm",
    ):
        return await signup(service, action, request, send)
    params = {
        "action": action,
        "org": getattr(request, "organisation_id", None),
        "item": getattr(request, "id", getattr(request, "position_id", None)),
        "label": getattr(request, "display_name", None),
        "dept": getattr(request, "department", None),
        "job": getattr(request, "name", getattr(request, "title", None)),
        "email": request.email.lower() if action == "invite" else None,
        "role": getattr(request, "role", None),
        "manager": getattr(request, "manager_id", None),
        "proof": None,
    }
    if action == "register" and request.personal:
        params["role"] = "personal"
    if action == "join-policy":
        params["label"] = "required" if request.required else "standard"
    if action in ("register", "approve"):
        secret = SecretStr(token_hex(32))
        params["proof"] = fingerprint(
            "verify" if action == "register" else "accept", secret
        )
    if isinstance(request, Proof):
        params["proof"] = fingerprint(
            "accept" if action == "preview" else action, request.code
        )
    async with service.sessions.begin() as db:
        identity = await authenticate(db, cookie)
        if expected_session is not None and (
            not identity or identity[0].id != expected_session
        ):
            raise SessionChanged
        if not identity:
            return None
        current, _, _ = identity
        if action == "add-position":
            return await db.scalar(
                text("SELECT public.owner_workspace(:sid,:org,:dept,:job)"),
                {
                    "sid": current.id,
                    "org": request.organisation_id,
                    "dept": request.department,
                    "job": request.title,
                },
            )
        result = await db.scalar(
            text(
                """SELECT public.onboard(:sid,:action,:org,:item,:label,:dept,:job,:email,:role,:manager,:proof)"""
            ),
            {"sid": current.id, **params},
        )
        if result and action in ("register", "approve"):
            await send(result.pop("send_to"), action, secret, result)
            return {"sent": True}
        return result
