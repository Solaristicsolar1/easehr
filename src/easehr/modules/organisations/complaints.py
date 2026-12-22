"""Session-bound named reports for a single chosen reviewer."""

import base64
from secrets import token_bytes
from typing import Annotated, Literal
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import BaseModel, ConfigDict, Field, SecretStr, TypeAdapter
from sqlalchemy import text

from easehr.modules.authentication.sessions import SessionChanged, authenticate


class Scope(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)
    organisation_id: UUID


class Listing(Scope):
    action: Literal["options", "inbox"]


class Submit(Scope):
    action: Literal["submit"]
    reviewer: UUID
    independent: Literal[True]
    urgent: bool
    message: SecretStr = Field(min_length=1, max_length=4000, repr=False)


class Review(Scope):
    action: Literal["read", "ack"]
    id: UUID


REQUEST = TypeAdapter(
    Annotated[Listing | Submit | Review, Field(discriminator="action")]
)


async def operate(service, cookie, body, key, expected_session):
    request = REQUEST.validate_json(body)
    if key is None or expected_session is None:
        return None
    cipher = AESGCM(bytes.fromhex(key.get_secret_value()))
    org = request.organisation_id
    ticket = getattr(request, "id", None)
    payload = None
    if isinstance(request, Submit):
        message = request.message.get_secret_value().strip()
        if not message:
            return None
        ticket = uuid4()
        nonce = token_bytes(12)
        payload = nonce + cipher.encrypt(
            nonce, message.encode(), org.bytes + ticket.bytes + request.reviewer.bytes
        )
    async with service.sessions.begin() as db:
        identity = await authenticate(db, cookie)
        if not identity or identity[0].id != expected_session:
            raise SessionChanged
        result = await db.scalar(
            text(
                "SELECT public.private_case(:sid,:org,:step,:ticket,:target,:urgent,:payload)"
            ),
            {
                "sid": expected_session,
                "org": org,
                "step": request.action,
                "ticket": ticket,
                "target": getattr(request, "reviewer", None),
                "urgent": getattr(request, "urgent", None),
                "payload": payload,
            },
        )
        if result and request.action == "read":
            sealed = base64.b64decode(result["sealed"])
            try:
                raw = cipher.decrypt(
                    sealed[:12],
                    sealed[12:],
                    org.bytes + ticket.bytes + UUID(result["recipient"]).bytes,
                )
            except InvalidTag:
                return None
            return {"message": raw.decode()}
        return result
