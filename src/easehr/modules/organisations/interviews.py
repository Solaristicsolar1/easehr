"""Private HR reviews. The approval action cannot supply or change invitation text."""

import base64
import unicodedata
from hashlib import sha256
from secrets import token_bytes
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import text

from easehr.modules.organisations.workforce import Company


class Content(BaseModel):
    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        hide_input_in_errors=True,
        str_strip_whitespace=True,
    )
    note: str = Field(min_length=1, max_length=500, repr=False)
    invitation: str | None = Field(
        default=None, min_length=1, max_length=1200, repr=False
    )

    @field_validator("note", "invitation")
    @classmethod
    def plain(cls, value):
        if value is None:
            return value
        value = value.replace("\r\n", "\n")
        if any(unicodedata.category(c).startswith("C") and c != "\n" for c in value):
            raise ValueError("Plain text only")
        return value


class Change(Company):
    listing_id: UUID
    application_id: UUID
    version: int = Field(ge=0, lt=2147483647)


class Save(Change):
    action: Literal["review"]
    stage: Literal["reviewed", "hold", "draft"]
    content: Content

    @model_validator(mode="after")
    def check_invitation(self):
        if (self.stage == "draft") != (self.content.invitation is not None):
            raise ValueError("Only a draft may contain an invitation")
        return self


class Approve(Change):
    action: Literal["approve"]
    receipt: str = Field(pattern=r"^[0-9a-f]{64}$", repr=False)
    confirmed: bool

    @field_validator("confirmed")
    @classmethod
    def confirm(cls, value):
        if not value:
            raise ValueError("Check the saved invitation first")
        return value


def binding(app_id, version, stage):
    return app_id.bytes + b"review/v1/" + version.to_bytes(4, "big") + stage.encode()


def open_review(box, app_id, row):
    stage = row["stage"]
    version = row["version"]
    if stage == "approved":
        stage = "draft"
        version -= 1
    sealed = base64.b64decode(row.pop("sealed"))
    if row["stage"] in {"draft", "approved"}:
        row["receipt"] = sha256(sealed).hexdigest()
    raw = box.decrypt(sealed[:12], sealed[12:], binding(app_id, version, stage))
    row["content"] = Content.model_validate_json(raw).model_dump()
    return row


async def record(db, sid, request, box, key_tag):
    stage = "approved"
    payload = None
    if isinstance(request, Save):
        stage = request.stage
        nonce = token_bytes(12)
        payload = nonce + box.encrypt(
            nonce,
            request.content.model_dump_json().encode(),
            binding(request.application_id, request.version + 1, stage),
        )
    result = await db.scalar(
        text(
            "SELECT public.record_candidate_review(:sid,:org,:listing,:app,:expected,:stage,:payload,:key_tag,:receipt)"
        ),
        {
            "sid": sid,
            "org": request.organisation_id,
            "listing": request.listing_id,
            "app": request.application_id,
            "expected": request.version,
            "stage": stage,
            "payload": payload,
            "key_tag": key_tag,
            "receipt": bytes.fromhex(request.receipt)
            if isinstance(request, Approve)
            else None,
        },
    )
    return open_review(box, request.application_id, result) if result else None


class Send(Approve):
    action: Literal["send"]
    attempt: int = Field(ge=1, le=3)


async def claim(db, sid, request, box, key_tag):
    row = await db.scalar(
        text(
            "SELECT public.claim_interview(:sid,:org,:listing,:app,:version,:attempt,:receipt,:key_tag)"
        ),
        {
            "sid": sid,
            "org": request.organisation_id,
            "listing": request.listing_id,
            "app": request.application_id,
            "version": request.version,
            "attempt": request.attempt,
            "receipt": bytes.fromhex(request.receipt),
            "key_tag": key_tag,
        },
    )
    if not row:
        return None
    sealed = base64.b64decode(row.pop("details"))
    details = box.decrypt(
        sealed[:12], sealed[12:], request.application_id.bytes + b"details"
    )
    content = open_review(box, request.application_id, row)["content"]
    return UUID(row["claim"]), details, content["invitation"]


async def deliver(sessions, sender, token, email, invitation):
    # The claim is durable. An interruption here must never release a retry.
    try:
        outcome = await sender(email, invitation)
    except OSError:
        outcome = "unknown"
    async with sessions.begin() as db:
        return await db.scalar(
            text("SELECT public.finish_interview(:token,:result)"),
            {"token": token, "result": outcome},
        )
