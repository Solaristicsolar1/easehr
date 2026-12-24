"""Private R2 access for sealed employee PDFs. No user-supplied paths."""

import asyncio
import re
from hashlib import sha256
from uuid import UUID

import httpx
from botocore.auth import S3SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.credentials import Credentials
from pydantic import ValidationError
from pydantic_settings import SettingsError

from easehr.core.integration_config import StorageScope, StorageSettings

MAX_SEALED = 2 * 1024 * 1024 + 28


def configured(environment: str):
    try:
        if not StorageScope().r2_document_companies:
            return None
        settings = StorageSettings()
        if environment == settings.environment == "development":
            return DocumentStore(settings)
    except (ValidationError, SettingsError):
        pass
    raise RuntimeError("Check private R2 document settings")


class DocumentStore:
    def __init__(self, settings: StorageSettings, *, transport=None):
        self.companies = settings.r2_document_companies
        self._transport = transport
        self._root = f"https://{settings.r2_account_id}.r2.cloudflarestorage.com/{settings.r2_bucket_name}"
        access = settings.r2_access_key_id.get_secret_value()
        if not re.fullmatch("[a-zA-Z0-9_-]{1,128}", access):
            raise ValueError("Invalid R2 access key ID")
        self._credentials = Credentials(
            access, settings.r2_secret_access_key.get_secret_value()
        )

    async def put(self, company: UUID, document: UUID, sealed: bytes) -> bool:
        if not 29 <= len(sealed) <= MAX_SEALED:
            return False
        return await self._send("PUT", company, document, sealed) == b""

    async def get(self, company: UUID, document: UUID) -> bytes | None:
        return await self._send("GET", company, document)

    async def discard(self, company: UUID, document: UUID):
        # Only after a confirmed write and a definitive database rejection.
        await self._send("DELETE", company, document)

    async def _send(
        self, method: str, company: UUID, document: UUID, body: bytes = b""
    ) -> bytes | None:
        if company not in self.companies or not isinstance(document, UUID):
            return None
        prefix = sha256(b"employee-pdf:" + company.bytes).hexdigest()
        url = f"{self._root}/employee-pdf/v1/{prefix}/{document.hex}"
        headers = {"Accept-Encoding": "identity"}
        if method == "PUT":
            headers.update(
                {"If-None-Match": "*", "Content-Type": "application/octet-stream"}
            )
        request = AWSRequest(method=method, url=url, headers=headers, data=body)
        S3SigV4Auth(self._credentials, "s3", "auto").add_auth(request)
        try:
            async with (
                asyncio.timeout(10),
                httpx.AsyncClient(
                    trust_env=False, follow_redirects=False, transport=self._transport
                ) as client,
                client.stream(
                    method, url, headers=dict(request.headers), content=body
                ) as response,
            ):
                if response.status_code != (204 if method == "DELETE" else 200):
                    return None
                if method != "GET":
                    return b""
                size = int(response.headers.get("content-length", "0"))
                if (
                    not 29 <= size <= MAX_SEALED
                    or response.headers.get("content-encoding", "identity")
                    != "identity"
                ):
                    return None
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(data) + len(chunk) > size:
                        return None
                    data.extend(chunk)
                return bytes(data) if len(data) == size else None
        except (httpx.HTTPError, TimeoutError, ValueError):
            return None
