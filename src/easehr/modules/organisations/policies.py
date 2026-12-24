"""Encrypted company-wide policy text, with version-bound approval."""

import base64
import unicodedata
from secrets import token_bytes
from typing import Annotated, Literal, Self
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    field_validator,
    model_validator,
)
from sqlalchemy import text

from easehr.modules.authentication.sessions import SessionChanged, authenticate
from easehr.modules.organisations.workforce import Company


class PolicyIntegrityError(Exception):
    """Roll back the entire operation if the stored version cannot be opened."""


class Content(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)
    title: str = Field(min_length=1, max_length=120, repr=False)
    body: str = Field(min_length=1, max_length=4000, repr=False)

    @field_validator("title", "body")
    @classmethod
    def plain(cls, value, info):
        value = value.strip()
        if not value or any(
            unicodedata.category(c) in {"Cc", "Cf", "Cs"}
            and not (info.field_name == "body" and c == "\n")
            for c in value
        ):
            raise ValueError("Use plain text")
        return value


class Listing(Company):
    action: Literal["list"]


class History(Company):
    action: Literal["history"]
    policy_id: UUID


class Submit(Company):
    action: Literal["submit"]
    policy_id: UUID | None = None
    version: int = Field(ge=1, le=50)
    content: Content

    @model_validator(mode="after")
    def new_or_revision(self) -> Self:
        if (self.policy_id is None) != (self.version == 1):
            raise ValueError("Use the next version of an existing policy")
        return self


class Review(Company):
    action: Literal["approve", "return", "withdraw"]
    policy_id: UUID
    version: int = Field(ge=1, le=50)
    file_id: UUID


INPUT = TypeAdapter(
    Annotated[Listing | History | Submit | Review, Field(discriminator="action")]
)


def binding(org, series, version, asset):
    return org.bytes + series.bytes + version.to_bytes(4, "big") + asset.bytes


async def operate(service, cookie, body, key, expected_session):
    request = INPUT.validate_json(body)
    if key is None or expected_session is None:
        return None
    org = request.organisation_id
    cipher = AESGCM(
        HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=org.bytes,
            info=b"easehr/company-policy/v1",
        ).derive(bytes.fromhex(key.get_secret_value()))
    )
    series = getattr(request, "policy_id", None)
    asset = getattr(request, "file_id", None)
    version = getattr(request, "version", None)
    payload = None
    if isinstance(request, Submit):
        series = series or uuid4()
        asset = uuid4()
        nonce = token_bytes(12)
        payload = nonce + cipher.encrypt(
            nonce,
            request.content.model_dump_json().encode(),
            binding(org, series, version, asset),
        )
    async with service.sessions.begin() as db:
        identity = await authenticate(db, cookie)
        if not identity or identity[0].id != expected_session:
            raise SessionChanged
        result = await db.scalar(
            text(
                "SELECT public.company_policies(:sid,:org,:step,:series,:version,:asset,:payload)"
            ),
            {
                "sid": expected_session,
                "org": org,
                "step": request.action,
                "series": series,
                "version": version,
                "asset": asset,
                "payload": payload,
            },
        )
        if result is None:
            return None
        # Authenticate every revision before committing a decision. Any failure rolls back.
        for row in result["items"]:
            sealed = base64.b64decode(row.pop("sealed"))
            try:
                data = cipher.decrypt(
                    sealed[:12],
                    sealed[12:],
                    binding(
                        org,
                        UUID(row["policy_id"]),
                        row["version"],
                        UUID(row["file_id"]),
                    ),
                )
            except InvalidTag:
                raise PolicyIntegrityError from None
            row["content"] = Content.model_validate_json(data).model_dump()
        identity[0].last_seen = max(identity[0].last_seen, identity[2])
        return result
