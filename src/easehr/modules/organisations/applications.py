"""Fictional candidate intake. The public service has no inbox permissions."""

import base64
import hmac
import unicodedata
from hashlib import sha256
from secrets import token_bytes, token_urlsafe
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
from easehr.modules.organisations import (
    cv_evidence,
    documents,
    interview_notices,
    interviews,
)
from easehr.modules.organisations.workforce import Company


class IntakeSettings(EnvironmentSettings):
    candidate_cleanup: bool = False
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


class Recipient(BaseModel):
    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        str_strip_whitespace=True,
        hide_input_in_errors=True,
    )
    email: str = Field(min_length=3, max_length=254, repr=False)

    @field_validator("email")
    @classmethod
    def address(cls, value):
        return validate_email(value, check_deliverability=False).normalized


class Candidate(Recipient):
    name: str = Field(min_length=1, max_length=100, repr=False)
    note: str = Field(default="", max_length=1000, repr=False)
    consent: Literal["yes"]

    @field_validator("name", "note")
    @classmethod
    def clean(cls, value):
        value = value.replace("\r\n", "\n")
        if any(unicodedata.category(c).startswith("C") and c != "\n" for c in value):
            raise ValueError("Plain text only")
        return value


class Submission(Candidate):
    code: str = Field(pattern=r"^[A-Za-z0-9_-]{24}$", repr=False, exclude=True)


class IntakeParser(MultiPartParser):
    # The whole stream is bounded below. Never spool the CV to a temporary file.
    spool_max_size = documents.MAX_BYTES + 16385


async def parse(request, *, recipient=False):
    async def bounded():
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > (2048 if recipient else documents.MAX_BYTES + 16384):
                raise ValueError("Too large")
            yield chunk

    form = await IntakeParser(
        request.headers,
        bounded(),
        max_files=0 if recipient else 1,
        max_fields=1 if recipient else 5,
        max_part_size=5000,
    ).parse()
    try:
        if len(form.multi_items()) != len(form):
            raise ValueError("Duplicate field")
        values = dict(form)
        if recipient:
            return Recipient.model_validate(values).email
        upload = values.pop("cv", None)
        raw = None
        if upload is not None:
            if not isinstance(upload, UploadFile):
                raise ValueError("Expected a file")
            if upload.filename or upload.size:
                if upload.content_type != "application/pdf":
                    raise ValueError("Expected PDF")
                raw = await upload.read(documents.MAX_BYTES + 1)
        return Submission.model_validate(values), raw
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


def credentials(secret, listing, email, code):
    fingerprint = hmac.digest(
        secret,
        b"application-email:" + listing.bytes + email.casefold().encode(),
        "sha256",
    )
    proof = hmac.digest(
        secret,
        b"candidate-proof:v1:" + listing.bytes + email.encode() + b"\0" + code.encode(),
        "sha256",
    )
    return fingerprint, proof


async def issue(request, company, listing):
    secret = key()
    if not secret:
        return None
    email = await parse(request, recipient=True)
    code = token_urlsafe(18)
    fingerprint, proof = credentials(secret, listing, email, code)
    async with request.app.state.sessions.begin() as db:
        allowed = await db.scalar(
            text(
                "SELECT public.issue_candidate_code(:company,:listing,:tag,:fingerprint,:proof)"
            ),
            {
                "company": company,
                "listing": listing,
                "tag": tag(secret),
                "fingerprint": fingerprint,
                "proof": proof,
            },
        )
    if allowed:
        await request.app.state.send_code(email, SecretStr(code))
    return email


async def cleanup(sessions, store):
    async with sessions.begin() as db:
        batch = (
            await db.execute(text("SELECT * FROM public.expire_candidates()"))
        ).all()
    for asset, company, digest in batch:
        if store is None or company not in store.companies:
            continue
        if await store.remove_orphan(company, asset, digest) in {"removed", "missing"}:
            async with sessions.begin() as db:
                await db.execute(
                    text("SELECT public.finish_candidate_cleanup(:id,:digest)"),
                    {"id": asset, "digest": digest},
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
    org = UUID(rules["org"])
    app_id = uuid4()
    box = cipher(secret, org, listing)

    def encrypt(data, purpose):
        nonce = token_bytes(12)
        return nonce + box.encrypt(nonce, data, app_id.bytes + purpose)

    details = encrypt(person.model_dump_json().encode(), b"details")
    cv = encrypt(raw, b"cv") if raw else None
    store = getattr(request.app.state, "cv_store", None)
    remote = cv is not None and store is not None and org in store.companies
    record = documents.REFERENCE + sha256(cv).digest() if remote else cv
    fingerprint, proof = credentials(secret, listing, person.email, person.code)

    async def prepare(checksum=None):
        async with sessions.begin() as db:
            return await db.scalar(
                text(
                    "SELECT public.prepare_candidate(:listing,:fingerprint,:proof,:id,:org,:checksum)"
                ),
                {
                    "listing": listing,
                    "fingerprint": fingerprint,
                    "proof": proof,
                    "id": app_id,
                    "org": org,
                    "checksum": checksum,
                },
            )

    if not await prepare():
        return False
    if raw is not None and (
        rules["mode"] == "none"
        or not documents.valid_pdf(raw)
        or not await documents.scan(raw)
    ):
        return False
    if remote and not await prepare(sha256(cv).digest()):
        return False
    async with sessions.begin() as db:
        outcome = await db.scalar(
            text(
                """SELECT public.submit_verified(:company,:listing,:tag,:id,:fingerprint,:details,:note,:cv,:proof)"""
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
                "proof": proof,
            },
        )
        if outcome == "accepted" and remote and not await store.put(org, app_id, cv):
            raise OSError("Storage unavailable")
    return outcome in ("accepted", "duplicate")


class InvalidRecipient(Exception):
    pass


class Inbox(Company):
    action: Literal["list"]
    listing_id: UUID
    after: UUID | None = None


class Download(Company):
    action: Literal["download"]
    listing_id: UUID
    application_id: UUID


class Evidence(Company):
    action: Literal["evidence"]
    listing_id: UUID
    application_id: UUID


INPUT = TypeAdapter(
    Annotated[
        Inbox
        | Download
        | Evidence
        | interviews.Save
        | interviews.Approve
        | interviews.Send
        | interviews.Book
        | interviews.Adjust,
        Field(discriminator="action"),
    ]
)


async def review(service, cookie, body, sid, store, sender=None):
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
            if isinstance(request, interviews.ScheduleChange):
                return await interview_notices.coordinate(db, sid, request, box)
            if isinstance(request, interviews.Send):
                if sender is None:
                    return None
                claim = await interviews.claim(db, sid, request, box, tag(secret))
                if not claim:
                    return None
                token, details, invitation = claim
                email = Candidate.model_validate_json(details).email
                if (
                    email.rsplit("@", 1)[-1]
                    not in {"example.com", "example.org", "example.net"}
                    or not invitation
                ):
                    raise InvalidRecipient
                return token, email, invitation
            if isinstance(request, interviews.Change):
                return await interviews.record(db, sid, request, box, tag(secret))
            return await db.scalar(
                text(
                    "SELECT public.review_inbox(:sid,:org,:listing,:cursor)"
                    if isinstance(request, Inbox)
                    else "SELECT public.cv_evidence(:sid,:org,:listing,:app)"
                    if isinstance(request, Evidence)
                    else "SELECT public.review_candidates(:sid,:org,:listing,:app,:cursor)"
                ),
                {
                    "sid": sid,
                    "org": org,
                    "listing": listing,
                    "app": getattr(request, "application_id", None),
                    "cursor": getattr(request, "after", None),
                },
            )

    try:
        result = await fetch()
        if result and isinstance(request, interviews.Send):
            return await interviews.deliver(service.sessions, sender, *result)
        if not result or isinstance(request, interviews.Change):
            return result
        if isinstance(request, Inbox):
            for row in result["items"]:
                if row["review"]:
                    interviews.open_review(box, UUID(row["id"]), row["review"])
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
            if isinstance(request, Evidence):
                report = await cv_evidence.coordinate(raw, result["requirements"])
                return report if await fetch() == result else None
            return raw
    except InvalidRecipient:
        return None
    except InvalidTag:
        raise OSError("Application integrity check failed") from None
    return None
