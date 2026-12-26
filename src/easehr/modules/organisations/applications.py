"""Fictional candidate intake. The public service has no inbox permissions."""

import base64
import hmac
import unicodedata
from hashlib import sha256
from secrets import token_bytes
from typing import Annotated, Literal
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from email_validator import validate_email
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    TypeAdapter,
    field_validator,
)
from pydantic_settings import SettingsConfigDict
from sqlalchemy import text
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartParser

from easehr.core.config import EnvironmentSettings
from easehr.core.integration_config import StorageSettings
from easehr.integrations.r2 import DocumentStore
from easehr.modules.authentication.sessions import SessionChanged, authenticate
from easehr.modules.organisations import documents
from easehr.modules.organisations.workforce import Company


class IntakeSettings(EnvironmentSettings):
    application_key: SecretStr | None = Field(default=None, repr=False, exclude=True)
    cv_r2_document_companies: frozenset[UUID] = Field(
        default_factory=frozenset, max_length=100
    )


class CVStorage(StorageSettings):
    model_config = SettingsConfigDict(env_prefix="EASEHR_CV_")


def cv_store():
    settings = IntakeSettings()
    if not settings.cv_r2_document_companies:
        return None
    if settings.environment != "development":
        raise RuntimeError("CV storage is for local practice only")
    return DocumentStore(CVStorage(), category="candidate-cv")


def key():
    secret = IntakeSettings().application_key
    if not secret:
        return None
    raw = bytes.fromhex(secret.get_secret_value())
    if len(raw) != 32:
        raise ValueError("Check the application key")
    return raw


def tag(secret):
    return hmac.digest(secret, b"easehr/intake/check/v1", "sha256")


def cipher(secret, org, listing):
    return AESGCM(
        HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=org.bytes + listing.bytes,
            info=b"easehr/intake/v1",
        ).derive(secret)
    )


class Candidate(BaseModel):
    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        str_strip_whitespace=True,
        hide_input_in_errors=True,
    )
    name: str = Field(min_length=1, max_length=100, repr=False)
    email: str = Field(min_length=3, max_length=254, repr=False)
    note: str = Field(default="", max_length=1000, repr=False)
    consent: Literal["yes"]

    @field_validator("email")
    @classmethod
    def address(cls, value):
        return validate_email(value, check_deliverability=False).normalized

    @field_validator("name", "note")
    @classmethod
    def clean(cls, value):
        value = value.replace("\r\n", "\n")
        if any(unicodedata.category(c).startswith("C") and c != "\n" for c in value):
            raise ValueError("Plain text only")
        return value


class IntakeParser(MultiPartParser):
    # The whole stream is bounded below. Never spool the CV to a temporary file.
    spool_max_size = documents.MAX_BYTES + 16385


async def parse(request):
    async def bounded():
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > documents.MAX_BYTES + 16384:
                raise ValueError("Too large")
            yield chunk

    form = await IntakeParser(
        request.headers, bounded(), max_files=1, max_fields=4, max_part_size=5000
    ).parse()
    try:
        if len(form.multi_items()) != len(form):
            raise ValueError("Duplicate field")
        values = dict(form)
        upload = values.pop("cv", None)
        raw = None
        if upload is not None:
            if not isinstance(upload, UploadFile):
                raise ValueError("Expected a file")
            if upload.filename or upload.size:
                if upload.content_type != "application/pdf":
                    raise ValueError("Expected PDF")
                raw = await upload.read(documents.MAX_BYTES + 1)
        return Candidate.model_validate(values), raw
    finally:
        await form.close()


async def gate(sessions, company, listing, secret, reserve=False):
    if not secret:
        return None
    async with sessions.begin() as db:
        return await db.scalar(
            text("SELECT public.intake_gate(:company,:listing,:tag,:reserve)"),
            {
                "company": company,
                "listing": listing,
                "tag": tag(secret),
                "reserve": reserve,
            },
        )


async def submit(request, company, listing):
    sessions = request.app.state.sessions
    secret = key()
    rules = await gate(sessions, company, listing, secret, True)
    if not rules:
        return False
    person, raw = await parse(request)
    if rules["note"] and not person.note or rules["mode"] == "required" and raw is None:
        return False
    if raw is not None and (
        rules["mode"] == "none"
        or not documents.valid_pdf(raw)
        or not await documents.scan(raw)
    ):
        return False
    org = UUID(rules["org"])
    app_id = uuid4()
    box = cipher(secret, org, listing)

    def encrypt(data, purpose):
        nonce = token_bytes(12)
        return nonce + box.encrypt(nonce, data, app_id.bytes + purpose)

    details = encrypt(person.model_dump_json().encode(), b"details")
    cv = encrypt(raw, b"cv") if raw else None
    fingerprint = hmac.digest(
        secret,
        b"application-email:" + listing.bytes + person.email.casefold().encode(),
        "sha256",
    )
    store = getattr(request.app.state, "cv_store", None)
    remote = cv is not None and store is not None and org in store.companies
    record = documents.REFERENCE + sha256(cv).digest() if remote else cv
    async with sessions.begin() as db:
        outcome = await db.scalar(
            text(
                """SELECT public.accept_candidate(:company,:listing,:tag,:id,:fingerprint,:details,:note,:cv)"""
            ),
            {
                "company": company,
                "listing": listing,
                "tag": tag(secret),
                "id": app_id,
                "fingerprint": fingerprint,
                "details": details,
                "note": bool(person.note),
                "cv": record,
            },
        )
        if outcome == "accepted" and remote and not await store.put(org, app_id, cv):
            raise OSError("Storage unavailable")
    return outcome in ("accepted", "duplicate")


class Inbox(Company):
    action: Literal["list"]
    listing_id: UUID
    after: UUID | None = None


class Download(Company):
    action: Literal["download"]
    listing_id: UUID
    application_id: UUID


INPUT = TypeAdapter(Annotated[Inbox | Download, Field(discriminator="action")])


async def review(service, cookie, body, sid, store):
    request = INPUT.validate_json(body)
    secret = key()
    if not secret or not sid:
        return None
    org = request.organisation_id
    listing = request.listing_id
    box = cipher(secret, org, listing)

    async def fetch():
        async with service.sessions.begin() as db:
            identity = await authenticate(db, cookie)
            if not identity or identity[0].id != sid:
                raise SessionChanged
            return await db.scalar(
                text(
                    "SELECT public.review_candidates(:sid,:org,:listing,:app,:cursor)"
                ),
                {
                    "sid": sid,
                    "org": org,
                    "listing": listing,
                    "app": getattr(request, "application_id", None),
                    "cursor": getattr(request, "after", None),
                },
            )

    result = await fetch()
    if not result:
        return None
    try:
        if isinstance(request, Inbox):
            for row in result["items"]:
                sealed = base64.b64decode(row.pop("details"))
                raw = box.decrypt(
                    sealed[:12], sealed[12:], UUID(row["id"]).bytes + b"details"
                )
                row.update(
                    Candidate.model_validate_json(raw).model_dump(exclude={"consent"})
                )
            return result
        app_id = request.application_id
        record = base64.b64decode(result["cv"])
        sealed = record
        if len(record) == 36 and record.startswith(documents.REFERENCE):
            if store is None or org not in store.companies:
                return None
            sealed = await store.get(org, app_id)
            if not sealed or documents.REFERENCE + sha256(sealed).digest() != record:
                return None
        raw = box.decrypt(sealed[:12], sealed[12:], app_id.bytes + b"cv")
        if (
            documents.valid_pdf(raw)
            and await documents.scan(raw)
            and await fetch() == result
        ):
            return raw
    except InvalidTag:
        raise OSError("Application integrity check failed") from None
    return None
