"""Encrypted policy text, with version-bound approval."""

import base64
import json
import unicodedata
from datetime import date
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
from easehr.modules.organisations import embeddings, policy_answers, policy_impact
from easehr.modules.organisations.file_access import can_retrieve_policy
from easehr.modules.organisations.passages import Search, Source, retrieve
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
    action: Literal["list", "queue", "reminders"]


class History(Company):
    action: Literal["history"]
    policy_id: UUID


class Schedule(Company):
    starts_on: date | None = None
    expires_on: date | None = None

    @model_validator(mode="after")
    def dates(self) -> Self:
        if self.starts_on and self.expires_on and self.expires_on <= self.starts_on:
            raise ValueError("Expiry must follow the start date")
        return self


class Restore(Schedule):
    action: Literal["restore"]
    policy_id: UUID
    version: int = Field(ge=2, le=50)
    restored_from: int = Field(ge=1, le=49)


Code = Annotated[str, Field(pattern=r"^[A-Z0-9][A-Z0-9_-]{0,31}$")]


class Facts(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)
    country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    jurisdiction: Code | None = None
    site: Code | None = None
    arrangement: Literal["onsite", "hybrid", "remote", "field"] | None = None

    @model_validator(mode="after")
    def check_country(self) -> Self:
        if self.jurisdiction and not self.country:
            raise ValueError("Select a country for this jurisdiction")
        return self


class Audience(Facts):
    topic: Code | None = None
    department: str | None = Field(default=None, min_length=1, max_length=80)
    relationship: Literal["employee", "contractor", "agency"] | None = None
    term: Literal["open", "fixed", "project"] | None = None


class Profile(Company):
    action: Literal["profile"]
    member_id: UUID


class Assign(Company):
    epoch: UUID
    action: Literal["assign"]
    member_id: UUID
    version: int = Field(ge=0, lt=2147483647)
    facts: Facts


class Submit(Schedule):
    audience: Audience = Field(default_factory=Audience)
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
    action: Literal["decline", "endorse", "approve", "return", "withdraw", "cancel"]
    policy_id: UUID
    version: int = Field(ge=1, le=50)
    file_id: UUID


class Impact(Review):
    action: Literal["impact"]


class Acknowledge(Review):
    action: Literal["acknowledge"]


class Receipts(Review):
    action: Literal["receipts"]
    after: UUID | None = None


class Emergency(Review):
    action: Literal["emergency"]
    reason: Literal["safety", "outage", "legal"]
    incident: str = Field(pattern=r"^[A-Z0-9][A-Z0-9_-]{2,31}$")


class Workflow(Company):
    action: Literal["workflow"]
    version: int = Field(ge=0, lt=2147483647)
    route: Literal["owner", "security", "urgent"]


INPUT = TypeAdapter(
    Annotated[
        Listing
        | Search
        | policy_answers.Ask
        | Source
        | Profile
        | Assign
        | History
        | Submit
        | Restore
        | Review
        | Impact
        | Acknowledge
        | Receipts
        | Emergency
        | Workflow,
        Field(discriminator="action"),
    ]
)


def binding(org, series, version, asset, starts, expires, source, audience):
    prefix = org.bytes + series.bytes + version.to_bytes(4, "big") + asset.bytes
    # Preserve the original binding for undated versions created before migration 42.
    if starts is not None or expires is not None or source is not None:
        prefix += f"|{starts}|{expires}|{source}".encode("ascii")
    if audience:
        prefix += (
            b"|audience|"
            + json.dumps(audience, sort_keys=True, separators=(",", ":")).encode()
        )
    return prefix


async def operate(service, cookie, body, key, expected_session):
    request = INPUT.validate_json(body)
    if key is None or expected_session is None:
        return None
    org = request.organisation_id
    if isinstance(request, policy_answers.Ask):

        async def search(query):
            return await operate(
                service, cookie, query.model_dump_json(), key, expected_session
            )

        return await policy_answers.answer(
            service, cookie, expected_session, request, search
        )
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
    starts = getattr(request, "starts_on", None)
    expires = getattr(request, "expires_on", None)
    source = getattr(request, "restored_from", None)
    payload = None
    filters = {}
    if isinstance(request, (Emergency, Workflow)):
        filters = request.model_dump(include={"route", "reason", "incident"})
    if isinstance(request, (Assign, Profile)):
        series = request.member_id
        if isinstance(request, Assign):
            filters = request.facts.model_dump(exclude_none=True)
    if isinstance(request, (Submit, Restore)):
        if isinstance(request, Restore):
            # Only copy authenticated historical text. The write checks the
            # session, role, source status and new version number again.
            history = History(organisation_id=org, action="history", policy_id=series)
            previous = await operate(
                service, cookie, history.model_dump_json(), key, expected_session
            )
            if not previous:
                return None
            original = next(
                (r for r in previous["items"] if r["version"] == source), None
            )
            if original is None:
                return None
            filters = original["audience"]
            content = Content.model_validate(original["content"])
        else:
            filters = request.audience.model_dump(exclude_none=True)
            content = request.content
        series = series or uuid4()
        asset = uuid4()
        nonce = token_bytes(12)
        payload = nonce + cipher.encrypt(
            nonce,
            content.model_dump_json().encode(),
            binding(org, series, version, asset, starts, expires, source, filters),
        )
    async with service.sessions.begin() as db:
        identity = await authenticate(db, cookie)
        if not identity or identity[0].id != expected_session:
            raise SessionChanged
        if isinstance(request, (Search, Source)):
            query = "SELECT public.policy_sources(:sid,:org,:asset,false)"
        elif isinstance(request, Impact):
            query = "SELECT public.policy_impact(:sid,:org,:series,:version,:asset)"
        elif request.action in {"list", "acknowledge", "receipts", "reminders"}:
            query = "SELECT public.policy_inbox(:sid,:org,:step,:series,:version,:asset,:after)"
        else:
            query = "SELECT public.company_policies(:sid,:org,:step,:series,:version,:asset,:payload,:starts,:expires,:source,CAST(:filters AS jsonb),:epoch)"
        result = await db.scalar(
            text(query),
            {
                "sid": expected_session,
                "after": getattr(request, "after", None),
                "org": org,
                "step": "submit" if isinstance(request, Restore) else request.action,
                "starts": starts,
                "expires": expires,
                "source": source,
                "series": series,
                "version": version,
                "asset": asset,
                "payload": payload,
                "filters": json.dumps(filters),
                "epoch": getattr(request, "epoch", None),
            },
        )
        if (
            result is None
            or request.action == "reminders"
            or isinstance(request, (Profile, Assign))
        ):
            return result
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
                        row["starts_on"],
                        row["expires_on"],
                        row["restored_from"],
                        row["audience"],
                    ),
                )
            except InvalidTag:
                raise PolicyIntegrityError from None
            row["content"] = Content.model_validate_json(data).model_dump()
        if isinstance(request, (Search, Source)):
            if isinstance(request, Search) and request.semantic:
                if not await embeddings.available(db):
                    return None
                result = await embeddings.semantic_search(
                    db, request.query, result["items"]
                )
            else:
                result = retrieve(request, result["items"])
            if result is None:
                return None
            # Recheck the selected files immediately before releasing any quotes.
            hits = result["matches"] if isinstance(request, Search) else [result]
            for file_id in {hit["citation"]["file_id"] for hit in hits}:
                if not await can_retrieve_policy(
                    db, expected_session, org, UUID(file_id)
                ):
                    return None
        elif request.action in {"list", "workflow", "acknowledge"}:
            result["can_search"] = bool(
                await db.scalar(
                    text("SELECT public.policy_sources(:sid,:org,NULL,true)"),
                    {"sid": expected_session, "org": org},
                )
            )
            result["can_answer"] = result[
                "can_search"
            ] and await policy_answers.enabled(db, expected_session, org)
            result["can_search_semantically"] = result[
                "can_search"
            ] and await embeddings.available(db)
        if isinstance(request, Impact):
            result = await policy_impact.analyse(db, result)
        if request.action in {"list", "history", "submit", "restore"} and result.get(
            "workflow"
        ):
            activity = await db.scalar(
                text("SELECT public.policy_activity(:sid,:org)"),
                {"sid": expected_session, "org": org},
            )
            if activity is not None:
                for row in result["items"]:
                    if row["status"] == "pending":
                        row["supervisor"] = activity.get(row["file_id"])
        if isinstance(request, Receipts):
            result.pop("items")
        identity[0].last_seen = max(identity[0].last_seen, identity[2])
        return result
