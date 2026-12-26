"""Private vacancy review. No model tools or external publishing permissions."""

import base64
from datetime import date
from secrets import token_bytes
from typing import Annotated, Literal
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator
from sqlalchemy import text

from easehr.modules.authentication.sessions import SessionChanged, authenticate
from easehr.modules.organisations.vacancy_drafts import Line
from easehr.modules.organisations.workforce import Company


class Posting(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)
    title: Line = Field(max_length=100)
    summary: Line
    responsibilities: list[Line] = Field(min_length=1, max_length=5)
    requirements: list[Line] = Field(max_length=5)
    location: Line = Field(max_length=100)
    arrangement: Literal["onsite", "hybrid", "remote", "field"]
    engagement: Literal["permanent", "fixed", "contractor", "internship"]


class Listing(Company):
    action: Literal["list"]
    after: UUID | None = None


class History(Company):
    action: Literal["history"]
    vacancy_id: UUID


class Submit(History):
    action: Literal["submit"]
    version: int = Field(ge=1, le=25)
    closes_on: date
    content: Posting
    reviewed: bool

    @field_validator("reviewed")
    @classmethod
    def confirm(cls, value):
        if not value:
            raise ValueError("Review the fictional vacancy first")
        return value


class Decision(History):
    action: Literal["approve", "withdraw"]
    version: int = Field(ge=1, le=25)
    receipt: UUID


class Return(Decision):
    action: Literal["return"]
    reason: Literal["duties", "criteria", "terms", "deadline"]


INPUT = TypeAdapter(
    Annotated[
        Listing | History | Submit | Decision | Return, Field(discriminator="action")
    ]
)
QUERY = text(
    """SELECT public.vacancy_review(:sid,:org,:action,:job,:rev,:token,:payload,:closing,:feedback,:cursor)"""
)


def binding(org, job, version, receipt, closing):
    return (
        org.bytes
        + job.bytes
        + version.to_bytes(4, "big")
        + receipt.bytes
        + str(closing).encode("ascii")
    )


async def operate(service, cookie, body, key, sid):
    request = INPUT.validate_json(body)
    if sid is None or key is None:
        return None
    org = request.organisation_id
    cipher = AESGCM(
        HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=org.bytes,
            info=b"easehr/vacancy/v1",
        ).derive(bytes.fromhex(key.get_secret_value()))
    )
    job = getattr(request, "vacancy_id", None)
    rev = getattr(request, "version", None)
    receipt = getattr(request, "receipt", None)
    closing = getattr(request, "closes_on", None)
    payload = None
    if isinstance(request, Submit):
        receipt = uuid4()
        nonce = token_bytes(12)
        payload = nonce + cipher.encrypt(
            nonce,
            request.content.model_dump_json().encode(),
            binding(org, job, rev, receipt, closing),
        )
    async with service.sessions.begin() as db:
        identity = await authenticate(db, cookie)
        if not identity or identity[0].id != sid:
            raise SessionChanged
        result = await db.scalar(
            QUERY,
            {
                "sid": sid,
                "org": org,
                "action": request.action,
                "job": job,
                "rev": rev,
                "token": receipt,
                "payload": payload,
                "closing": closing,
                "feedback": getattr(request, "reason", None),
                "cursor": getattr(request, "after", None),
            },
        )
        if result is None:
            return None
        # A damaged or substituted record must also roll back a pending decision.
        for row in result["items"]:
            sealed = base64.b64decode(row.pop("sealed"))
            try:
                raw = cipher.decrypt(
                    sealed[:12],
                    sealed[12:],
                    binding(
                        org,
                        UUID(row["vacancy_id"]),
                        row["version"],
                        UUID(row["receipt"]),
                        row["closes_on"],
                    ),
                )
            except InvalidTag:
                raise OSError("Vacancy integrity check failed") from None
            row["content"] = Posting.model_validate_json(raw).model_dump()
        identity[0].last_seen = max(identity[0].last_seen, identity[2])
        return result
