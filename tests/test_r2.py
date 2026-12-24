import json
import secrets
from uuid import uuid4

import httpx
import pytest

from easehr.core.integration_config import StorageSettings
from easehr.integrations.r2 import MAX_SEALED, DocumentStore, configured

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def settings(clean_env):
    return StorageSettings(
        r2_document_companies={uuid4(), uuid4()},
        r2_account_id=secrets.token_hex(16),
        r2_access_key_id=secrets.token_hex(16),
        r2_secret_access_key=secrets.token_hex(32),
        r2_bucket_name="private-demo",
    )


async def test_local_opt_in(settings, monkeypatch):
    assert configured("development") is None
    monkeypatch.setenv("EASEHR_ENVIRONMENT", "development")
    monkeypatch.setenv(
        "EASEHR_R2_DOCUMENT_COMPANIES",
        json.dumps(list(map(str, settings.r2_document_companies))),
    )
    with pytest.raises(RuntimeError):
        configured("development")
    monkeypatch.setenv("EASEHR_R2_ACCOUNT_ID", settings.r2_account_id)
    monkeypatch.setenv(
        "EASEHR_R2_ACCESS_KEY_ID", settings.r2_access_key_id.get_secret_value()
    )
    monkeypatch.setenv(
        "EASEHR_R2_SECRET_ACCESS_KEY", settings.r2_secret_access_key.get_secret_value()
    )
    monkeypatch.setenv("EASEHR_R2_BUCKET_NAME", settings.r2_bucket_name)
    assert configured("development").companies == settings.r2_document_companies
    for env in ["testing", "production", "staging"]:
        with pytest.raises(RuntimeError):
            configured(env)


async def test_scoped_keys(settings):
    a, b = settings.r2_document_companies
    doc = uuid4()
    paths = []

    def handle(request):
        paths.append(request.url.path)
        return httpx.Response(200, content=bytes(40))

    store = DocumentStore(settings, transport=httpx.MockTransport(handle))
    assert await store.get(uuid4(), doc) is None
    assert not await store.put(a, doc, bytes(MAX_SEALED + 1))
    assert not paths
    assert await store.get(a, doc) == await store.get(b, doc) == bytes(40)
    assert paths[0] != paths[1]


@pytest.mark.parametrize(
    "case",
    [
        "timeout",
        "redirect",
        "server",
        "compressed",
        "oversize",
        "truncated",
        "overflow",
    ],
)
async def test_untrusted_response(settings, case):
    calls = []

    def handle(request):
        calls.append(request.url.host)
        if case == "timeout":
            raise httpx.ReadTimeout("private")
        if case == "redirect":
            return httpx.Response(307, headers={"Location": "https://example.invalid/"})
        if case == "server":
            return httpx.Response(500, content=b"secret failure")
        headers = {
            "compressed": {"content-encoding": "br"},
            "oversize": {"content-length": str(MAX_SEALED + 1)},
            "truncated": {"content-length": "51"},
            "overflow": {"content-length": "49"},
        }
        return httpx.Response(
            200, headers=headers[case], stream=httpx.ByteStream(bytes(50))
        )

    store = DocumentStore(settings, transport=httpx.MockTransport(handle))
    assert await store.get(next(iter(store.companies)), uuid4()) is None
    assert len(calls) == 1
