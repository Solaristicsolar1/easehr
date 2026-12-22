"""Local HR documents. No original filenames, filesystem uploads or public links."""

import asyncio
import base64
import binascii
import re
from datetime import date
from hashlib import sha256
from pathlib import Path
from secrets import token_bytes
from typing import Literal
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import BaseModel, ConfigDict, Field, SecretStr, TypeAdapter
from sqlalchemy import text

from easehr.modules.authentication.sessions import SessionChanged, authenticate

MAX_BYTES = 2 * 1024 * 1024
MAX_REQUEST = 4 * ((MAX_BYTES + 2) // 3) + 1024
SOCKET = Path(".clamav/clamd.sock").absolute()


class Scope(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)
    organisation_id: UUID
    member_id: UUID


class Upload(Scope):
    category: Literal["letter", "certificate", "contract"]
    expires_on: date
    content: SecretStr = Field(max_length=4 * ((MAX_BYTES + 2) // 3), repr=False)


class File(Scope):
    document_id: UUID


INPUTS = {
    "upload": TypeAdapter(Upload),
    "list": TypeAdapter(Scope),
    "download": TypeAdapter(File),
    "revoke": TypeAdapter(File),
}


def valid_pdf(data: bytes) -> bool:
    # Conservative shape checks for classic PDFs. This is not a PDF renderer or sanitizer.
    if len(data) > MAX_BYTES or not re.match(rb"%PDF-1\.[0-7][\r\n]", data):
        return False
    end = re.search(rb"startxref\s+([0-9]{1,8})\s+%%EOF\s*\Z", data[-256:])
    if not end or not data.startswith(b"xref", int(end[1])):
        return False
    index = data[int(end[1]) :]
    if (
        data.count(b"%%EOF") != 1
        or not re.match(rb"xref\s+0\s+[0-9]{1,7}\s+[0-9]{10}\s+[0-9]{5}\s+f\b", index)
        or b"trailer" not in index
        or not re.search(rb"/Root\s+\d{1,8}\s+\d{1,5}\s+R\b", index)
        or not re.search(rb"/Type\s*/Catalog\b", data)
        or not re.search(rb"/Type\s*/Page\b", data)
    ):
        return False
    return not re.search(
        rb"/[^\s()<>\[\]{}/%#]*#[a-fA-F0-9]{2}|/(?:JS|JavaScript|OpenAction|AA|Launch|EmbeddedFile|Filespec|AcroForm|RichMedia|Encrypt|ObjStm|XFA|URI|SubmitForm|GoToR|Link|EmbeddedFiles|XRefStm|Prev)\b",
        data,
    )


async def scan(data: bytes) -> bool:
    """Clamd INSTREAM. Only a complete clean reply allows release."""
    try:
        async with asyncio.timeout(10):
            reader, writer = await asyncio.open_unix_connection(SOCKET, limit=512)
            try:
                writer.write(b"zINSTREAM\0")
                for offset in range(0, len(data), 65536):
                    chunk = data[offset : offset + 65536]
                    writer.write(len(chunk).to_bytes(4, "big") + chunk)
                    await writer.drain()
                writer.write(bytes(4))
                await writer.drain()
                return await reader.readuntil(b"\0") == b"stream: OK\0"
            finally:
                writer.close()
                await writer.wait_closed()
    except (OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        return False


def context(request, doc, category, expiry):
    return (
        b"easehr-file-v1"
        + request.organisation_id.bytes
        + request.member_id.bytes
        + doc.bytes
        + expiry.isoformat().encode()
        + category.encode()
    )


async def operate(
    service, cookie, action, body, key, *, expected_session: UUID | None = None
):
    request = INPUTS[action].validate_json(body)
    doc = getattr(request, "document_id", None)

    async def decision(step, category=None, expiry=None, payload=None):
        async with service.sessions.begin() as db:
            identity = await authenticate(db, cookie)
            if expected_session is not None and (
                not identity or identity[0].id != expected_session
            ):
                raise SessionChanged
            if not identity:
                return None
            return await db.scalar(
                text(
                    "SELECT public.documents(:sid,:org,:member,:step,:doc,:kind,:expiry,:payload)"
                ),
                {
                    "sid": identity[0].id,
                    "org": request.organisation_id,
                    "member": request.member_id,
                    "step": step,
                    "doc": doc,
                    "kind": category,
                    "expiry": expiry,
                    "payload": payload,
                },
            )

    if action in ("list", "revoke"):
        return await decision(action)
    if key is None:
        return await decision("blocked")
    cipher = AESGCM(bytes.fromhex(key.get_secret_value()))
    if isinstance(request, Upload):
        doc = uuid4()
        category, expiry = request.category, request.expires_on
        if not await decision("prepare", category, expiry):
            return None
        try:
            raw = base64.b64decode(request.content.get_secret_value(), validate=True)
        except (binascii.Error, ValueError):
            return await decision("blocked")
        if not valid_pdf(raw) or not await scan(raw):
            return await decision("blocked")
        nonce = token_bytes(12)
        sealed = nonce + cipher.encrypt(
            nonce, raw, context(request, doc, category, expiry)
        )
        return await decision("upload", category, expiry, sealed)

    stored = await decision("read")
    if not stored:
        return None
    expiry = date.fromisoformat(stored["expires_on"])
    category = stored["category"]
    sealed = base64.b64decode(stored["sealed"])
    try:
        raw = cipher.decrypt(
            sealed[:12], sealed[12:], context(request, doc, category, expiry)
        )
    except InvalidTag:
        return await decision("blocked")
    if not valid_pdf(raw) or not await scan(raw):
        return await decision("blocked")
    # Scanner runs outside database locks. Bind final authorization to the exact bytes.
    if await decision("download", category, expiry, sha256(sealed).digest()):
        return raw
    return None
