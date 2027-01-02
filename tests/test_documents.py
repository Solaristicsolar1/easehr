import asyncio
import base64
import os
import secrets
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy import text
from workspace_ui import enter_company

from easehr.core.config import MfaSettings
from easehr.modules.authentication.account_app import app
from easehr.modules.authentication.sessions import COOKIE
from easehr.modules.organisations import documents

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def sample():
    data = b"%PDF-1.4\n% local training sample\n"
    entries = b"0000000000 65535 f \n"
    for i, obj in enumerate(
        (
            b"/Type /Catalog /Pages 2 0 R",
            b"/Type /Pages /Kids [3 0 R] /Count 1",
            b"/Type /Page /Parent 2 0 R /Resources <<>> /MediaBox [0 0 200 200]",
        ),
        1,
    ):
        entries += f"{len(data):010} 00000 n \n".encode()
        data += f"{i} 0 obj\n<< ".encode() + obj + b" >>\nendobj\n"
    return (
        data
        + b"xref\n0 4\n"
        + entries
        + b"trailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n"
        + str(len(data)).encode()
        + b"\n%%EOF\n"
    )


def upload():
    return {
        "category": "letter",
        "expires_on": str(datetime.now(UTC).date() + timedelta(days=10)),
        "content": base64.b64encode(sample()).decode(),
    }


@pytest.fixture
async def files(account, workforce, companies, monkeypatch, client):
    *_, tokens = workforce
    org, _, _, member = companies
    monkeypatch.setattr(
        app.state, "document_key", SecretStr(secrets.token_hex(32)), raising=False
    )

    async def clean(data):
        return data == sample()

    if not os.environ.get("EASEHR_TEST_CLAMD"):
        monkeypatch.setattr(documents, "scan", clean)

    async def post(role, action, **extra):
        return await client.post(
            "/documents/" + action,
            json={"organisation_id": str(org), "member_id": str(member), **extra},
            headers={"cookie": f"{COOKIE}={tokens[role]}"},
        )

    try:
        yield post
    finally:
        async with account[1].begin() as db:
            await db.execute(
                text("DELETE FROM employee_documents WHERE organisation_id=:org"),
                {"org": org},
            )


async def test_document_access(files, account, companies, mfa):
    for actor in ("self", "owner", "manager", "security", "weak"):
        assert (await files(actor, "upload", **upload())).status_code == 403
    result = await files("hr", "upload", **upload())
    assert result.status_code == 200
    doc = {"document_id": result.json()["id"]}
    for actor in ("manager", "owner", "security", "weak"):
        assert (await files(actor, "download", **doc)).status_code == 403
    assert (
        await files("self", "download", **doc, organisation_id=str(companies[1]))
    ).status_code == 403
    assert (
        await files("hr", "download", **doc, member_id=str(uuid4()))
    ).status_code == 403
    assert (await files("self", "revoke", **doc)).status_code == 403
    info = (await files("self", "list")).json()
    assert not info["manage"] and info["files"][0]["id"] == doc["document_id"]
    for actor in ("self", "hr"):
        response = await files(actor, "download", **doc)
        assert response.content == sample()
        assert "attachment" in response.headers["content-disposition"]
        assert response.headers["cache-control"] == "no-store"
    async with account[1].begin() as db:
        sealed = await db.scalar(
            text("SELECT sealed FROM employee_documents WHERE id=:document_id"), doc
        )
        assert b"local training" not in sealed
        assert (
            await db.scalar(
                text(
                    "SELECT count(*) FROM document_events WHERE document_id=:document_id AND action='download' AND allowed"
                ),
                doc,
            )
            == 2
        )
        assert (
            await db.scalar(
                text(
                    "SELECT count(*) FROM document_events WHERE document_id=:document_id AND NOT allowed"
                ),
                doc,
            )
            >= 6
        )
    for factory in (*account[2:], mfa[0].sessions):
        async with factory.begin() as db:
            for table in ("employee_documents", "document_events"):
                assert not await db.scalar(
                    text(
                        "SELECT has_table_privilege(current_user,CAST(:name AS text),'SELECT,UPDATE,INSERT,DELETE,TRUNCATE')"
                    ),
                    {"name": table},
                )
    assert (await files("hr", "revoke", **doc)).status_code == 200
    assert (await files("self", "download", **doc)).status_code == 403


async def test_rejected_upload(files, account, monkeypatch):
    today = datetime.now(UTC).date()
    for change in (
        {"content": "!"},
        {"content": base64.b64encode(b"not a PDF").decode()},
        {"expires_on": str(today)},
        {"expires_on": str(today + timedelta(days=400))},
    ):
        assert (
            await files("hr", "upload", **{**upload(), **change})
        ).status_code == 403
    assert (
        await files("hr", "upload", **upload(), filename="../file.pdf")
    ).status_code == 400

    async def infected(data):
        return False

    monkeypatch.setattr(documents, "scan", infected)
    assert (await files("hr", "upload", **upload())).status_code == 403
    app.state.document_key = None
    assert (await files("hr", "upload", **upload())).status_code == 403
    async with account[1].begin() as db:
        assert not await db.scalar(text("SELECT count(*) FROM employee_documents"))


@pytest.mark.parametrize(
    "stop", ["expiry", "tamper", "metadata", "withdraw", "suspend", "scanner"]
)
async def test_download_stops(files, account, stop, monkeypatch, workforce):
    result = await files("hr", "upload", **upload())
    doc = {"document_id": result.json()["id"]}
    if stop in ("expiry", "tamper", "metadata"):
        changes = {
            "expiry": "expires_on=current_date-1",
            "tamper": "sealed=set_byte(sealed,0,255-get_byte(sealed,0))",
            "metadata": "category='contract'",
        }
        async with account[1].begin() as db:
            await db.execute(
                text(
                    "UPDATE employee_documents SET "
                    + changes[stop]
                    + " WHERE id=:document_id"
                ),
                doc,
            )
    else:

        async def during_scan(data):
            if stop == "withdraw":
                assert (await files("hr", "revoke", **doc)).status_code == 200
            if stop == "suspend":
                assert (
                    await workforce[0]("hr", "suspend", version=1)
                ).status_code == 200
            return stop != "scanner"

        monkeypatch.setattr(documents, "scan", during_scan)
    assert (await files("self", "download", **doc)).status_code == 403


async def test_scanner_protocol(tmp_path, monkeypatch):
    path = tmp_path / "scan"
    monkeypatch.setattr(documents, "SOCKET", path)
    assert not await documents.scan(sample())
    responses = iter(
        (b"stream: Test FOUND\0", b"stream: ERROR\0", b"stream: OK", b"stream: OK\0")
    )

    async def serve(reader, writer):
        assert await reader.readuntil(b"\0") == b"zINSTREAM\0"
        data = bytearray()
        while size := int.from_bytes(await reader.readexactly(4), "big"):
            data.extend(await reader.readexactly(size))
        assert data == sample()
        writer.write(next(responses))
        await writer.drain()
        writer.close()

    async with await asyncio.start_unix_server(serve, path):
        assert [await documents.scan(sample()) for _ in range(4)] == [
            False,
            False,
            False,
            True,
        ]


async def test_document_validation():
    assert documents.valid_pdf(sample())
    for data in (
        sample() + b"other",
        sample().replace(b"/Page ", b"/JavaScript "),
        sample().replace(b"xref\n0", b"fake\n0"),
        bytes(documents.MAX_BYTES + 1),
    ):
        assert not documents.valid_pdf(data)
    key = secrets.token_hex(32)
    with pytest.raises(ValidationError):
        MfaSettings(
            _env_file=None,
            EASEHR_MFA_PASSWORD="test",
            mfa_key=key,
            document_key=key.upper(),
        )


async def test_document_browser(files, client, workforce, tmp_path, companies):
    import shutil

    from playwright.async_api import async_playwright

    from easehr.modules.authentication.login import ORIGIN

    *_, tokens = workforce
    async with async_playwright() as runner:
        browser = await runner.chromium.launch(
            executable_path=shutil.which("google-chrome") or shutil.which("chromium")
        )
        try:
            page = await browser.new_page(viewport={"width": 390, "height": 800})
            page.set_default_timeout(12000)

            async def serve(route):
                request = route.request
                headers = await request.all_headers()
                headers["cookie"] = f"{COOKIE}={tokens['hr']}"
                response = await client.request(
                    request.method,
                    request.url,
                    headers=headers,
                    content=request.post_data_buffer,
                )
                await route.fulfill(
                    status=response.status_code,
                    headers=dict(response.headers),
                    body=response.content,
                )

            await page.route(ORIGIN + "/**", serve)
            page.on("dialog", lambda dialog: dialog.accept())
            await page.goto(ORIGIN + "/workforce")
            await page.locator(f'#people button[data-id="{companies[-1]}"]').click()
            await page.get_by_text("View documents").click()
            await page.get_by_label("Document type").select_option("letter")
            await page.locator("input[type=date]").fill(upload()["expires_on"])
            await page.get_by_label("PDF file").set_input_files(
                {
                    "name": "private.pdf",
                    "mimeType": "application/pdf",
                    "buffer": sample(),
                }
            )
            await page.get_by_text("Scan and upload").click()
            await page.get_by_text("Document scanned and stored.").wait_for()
            assert await page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            )
            async with page.expect_download() as result:
                await page.get_by_role("button", name="Download").click()
            download = await result.value
            assert "private" not in download.suggested_filename
            target = tmp_path / "test.pdf"
            await download.save_as(target)
            assert target.read_bytes() == sample()
            await page.get_by_text("Withdraw", exact=True).click()
            await page.get_by_text("No active files.").wait_for()
        finally:
            await browser.close()


async def test_fresh_document_session(files, workforce, account, companies, mfa):
    from easehr.modules.authentication.sessions import issue

    tokens = workforce[-1]
    async with mfa[0].sessions.begin() as db:
        tokens["legacy"] = (
            await issue(db, account[0], "passkey", "", "")
        ).secret.get_secret_value()
    assert (await files("legacy", "list")).status_code == 403
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE login_sessions SET created_at=now()-interval '6 minutes' WHERE user_id=:uid"
            ),
            {"uid": account[0]},
        )
    assert (await files("self", "list")).status_code == 403
    assert (
        await files("hr", "list", organisation_id=str(companies[2]))
    ).status_code == 403


async def test_upload_limits(files, client):
    assert (
        await client.post(
            "/documents/upload",
            content=b"x" * (documents.MAX_REQUEST + 1),
            headers={"content-type": "application/json"},
        )
    ).status_code == 413
    assert (
        await client.post(
            "/documents/list",
            content=b"x" * 65537,
            headers={"content-type": "application/json"},
        )
    ).status_code == 413
    assert (
        await files(
            "hr",
            "upload",
            **{
                **upload(),
                "content": base64.b64encode(b"x" * (documents.MAX_BYTES + 1)).decode(),
            },
        )
    ).status_code == 403


async def test_company_document_flow(files, workforce, companies, mfa):
    import runpy
    import shutil
    from pathlib import Path

    import httpx
    from playwright.async_api import async_playwright, expect

    from easehr.modules.authentication.login import ORIGIN

    if os.getenv("EASEHR_TEST_WEB") != "1":
        pytest.skip("requires npm run build")
    server = runpy.run_path(
        str(Path(__file__).resolve().parents[1] / "scripts/serve_accounts.py")
    )["app"]
    server.state.document_key = app.state.document_key
    server.state.service = mfa[0]
    tokens = workforce[-1]
    scope = {"organisation_id": str(companies[0]), "member_id": str(companies[3])}
    actor = "hr"
    async with (
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=server), base_url=ORIGIN
        ) as api,
        async_playwright() as runner,
    ):

        def headers(role):
            return {"origin": ORIGIN, "cookie": f"{COOKIE}={tokens[role]}"}

        async def session(role):
            result = await api.post(
                "/api/v1/auth/sessions", headers=headers(role), json={}
            )
            return next(
                row["id"] for row in result.json()["sessions"] if row["current"]
            )

        hr_session = await session("hr")
        doc_url = "/api/v1/companies/document-"
        # A second authorised HR browser or worker must not inherit the first tab's context.
        for action, body in (
            ("list", scope),
            ("download", {**scope, "document_id": str(uuid4())}),
            ("upload", {**scope, **upload()}),
            ("revoke", {**scope, "document_id": str(uuid4())}),
        ):
            assert (
                await api.post(
                    doc_url + action,
                    json=body,
                    headers={**headers("self"), "x-easehr-session": hr_session},
                )
            ).status_code == 401
        assert (
            await api.post(
                doc_url + "list",
                json=scope,
                headers={
                    **headers("manager"),
                    "x-easehr-session": await session("manager"),
                },
            )
        ).status_code == 403

        async def bridge(route):
            req = route.request
            assert req.url.startswith(ORIGIN + "/")
            reply = await api.request(
                req.method,
                req.url,
                headers={**await req.all_headers(), **headers(actor)},
                content=req.post_data_buffer,
            )
            await route.fulfill(
                status=reply.status_code,
                headers=dict(reply.headers),
                body=reply.content,
            )

        browser = await runner.chromium.launch(
            executable_path=shutil.which("google-chrome") or shutil.which("chromium")
        )
        try:
            page = await browser.new_page(viewport={"width": 390, "height": 844})
            page.set_default_timeout(8000)
            await page.route("**/*", bridge)
            page.on("dialog", lambda dialog: dialog.accept())

            async def open_company():
                await page.goto(ORIGIN + "/companies")
                await enter_company(page, "Documents")

            await open_company()
            await page.get_by_role("combobox", name="Worker", exact=True).select_option(
                str(companies[3])
            )
            await page.get_by_role("button", name="View worker documents").click()
            await page.get_by_label("Document type").select_option("letter")
            await page.get_by_label("Expiry date").fill(upload()["expires_on"])
            await page.get_by_label("PDF file", exact=False).set_input_files(
                {
                    "name": "fictional.pdf",
                    "mimeType": "application/pdf",
                    "buffer": sample(),
                }
            )
            await page.get_by_role("button", name="Scan and share").click()
            await expect(
                page.get_by_text("Document scanned and shared.")
            ).to_be_visible()
            actor = "self"
            await open_company()
            await page.get_by_role("button", name="View my documents").click()
            await expect(page.get_by_role("button", name="Withdraw")).to_have_count(0)
            async with page.expect_download() as received:
                await page.get_by_role("button", name="Download").click()
            download = await received.value
            assert (await download.path()).read_bytes() == sample()
            assert await page.evaluate(
                "document.documentElement.scrollWidth<=innerWidth"
            )
            actor = "hr"
            await open_company()
            await page.get_by_role("combobox", name="Worker", exact=True).select_option(
                str(companies[3])
            )
            await page.get_by_role("button", name="View worker documents").click()
            await page.get_by_role("button", name="Withdraw").click()
            await expect(page.get_by_text("No active documents.")).to_be_visible()
        finally:
            await browser.close()


@pytest.fixture
def bucket(companies, monkeypatch):
    import httpx

    from easehr.core.integration_config import StorageSettings
    from easehr.integrations.r2 import DocumentStore

    objects = {}
    calls = []
    settings = StorageSettings(
        r2_document_companies={companies[0]},
        r2_account_id=secrets.token_hex(16),
        r2_access_key_id=secrets.token_hex(16),
        r2_secret_access_key=secrets.token_hex(32),
        r2_bucket_name="private-demo",
    )

    def handle(request):
        calls.append(request.method)
        path = request.url.path
        assert request.url.host == settings.r2_account_id + ".r2.cloudflarestorage.com"
        assert path.startswith("/private-demo/employee-pdf/v1/")
        assert not request.url.query and request.url.scheme == "https"
        assert all(str(value) not in path for value in companies)
        assert "/auto/s3/aws4_request" in request.headers["authorization"]
        if request.method == "PUT":
            assert request.headers["if-none-match"] == "*"
            assert (
                sample() not in request.content
                and b"local training" not in request.content
            )
            objects[path] = request.content
            return httpx.Response(200)
        if request.method == "DELETE":
            del objects[path]
            return httpx.Response(204)
        return httpx.Response(
            200, content=objects[path], headers={"ETag": '"' + "a" * 32 + '"'}
        )

    store = DocumentStore(settings, transport=httpx.MockTransport(handle))
    monkeypatch.setattr(app.state, "document_store", store, raising=False)
    return store, objects, calls


async def test_r2_private_documents(files, bucket, companies, account):
    store, objects, calls = bucket
    assert (await files("self", "upload", **upload())).status_code == 403
    assert not calls
    result = await files("hr", "upload", **upload())
    assert result.status_code == 200
    doc = {"document_id": result.json()["id"]}
    async with account[1].begin() as db:
        record = await db.scalar(
            text("SELECT sealed FROM employee_documents WHERE id=:document_id"), doc
        )
        assert len(record) == 36 and record.startswith(b"R2v1")
    assert (
        await files("self", "download", **doc, organisation_id=str(companies[1]))
    ).status_code == 403
    assert (await files("manager", "download", **doc)).status_code == 403
    assert calls == ["PUT"]
    response = await files("self", "download", **doc)
    assert (
        response.content == sample() and response.headers["cache-control"] == "no-store"
    )
    path = next(iter(objects))
    objects[path] = secrets.token_bytes(len(objects[path]))
    assert (await files("self", "download", **doc)).status_code == 403
    app.state.document_store = None
    assert (await files("hr", "download", **doc)).status_code == 403
    local = await files("hr", "upload", **upload())
    app.state.document_store = store
    assert (
        await files("self", "download", document_id=local.json()["id"])
    ).content == sample()
    assert (await files("hr", "revoke", **doc)).status_code == 200
    assert (await files("self", "download", **doc)).status_code == 403
    assert calls == ["PUT", "GET", "GET"]


async def test_r2_suspended_during_put(files, bucket, workforce, monkeypatch):
    store, objects, calls = bucket
    put = store.put

    async def suspend(*args):
        saved = await put(*args)
        assert (await workforce[0]("hr", "suspend", version=1)).status_code == 200
        return saved

    monkeypatch.setattr(store, "put", suspend)
    assert (await files("hr", "upload", **upload())).status_code == 403
    assert not objects and calls == ["PUT", "GET", "DELETE"]


async def test_r2_revoked_during_get(files, bucket, monkeypatch):
    store, _, calls = bucket
    result = await files("hr", "upload", **upload())
    doc = {"document_id": result.json()["id"]}
    get = store.get

    async def revoke(*args):
        data = await get(*args)
        assert (await files("hr", "revoke", **doc)).status_code == 200
        return data

    monkeypatch.setattr(store, "get", revoke)
    assert (await files("self", "download", **doc)).status_code == 403
    assert calls == ["PUT", "GET"]


async def test_r2_failure_no_fallback_and_quota(
    files, bucket, account, companies, monkeypatch
):
    store, _, calls = bucket

    async def fail(*args):
        calls.append("failed")
        return False

    monkeypatch.setattr(store, "put", fail)
    assert (await files("hr", "upload", **upload())).status_code == 403
    async with account[1].begin() as db:
        assert not await db.scalar(text("SELECT count(*) FROM employee_documents"))
        await db.execute(
            text(
                "UPDATE verification_limits SET hits=50 WHERE bucket=sha256('r2-document:'::bytea || uuid_send(:org))"
            ),
            {"org": companies[0]},
        )
    assert (await files("hr", "upload", **upload())).status_code == 403
    assert calls == ["failed"]


async def test_cleanup_only_unlinked(
    files, bucket, companies, account, mfa, monkeypatch
):
    import httpx
    from sqlalchemy.exc import DBAPIError

    from easehr.document_cleanup import Retention, reconcile

    store, objects, calls = bucket
    org, other, _, member = companies
    sessions = mfa[0].sessions
    policy = Retention(r2_orphan_days={org: 7, other: 7})
    active = await files("hr", "upload", **upload())
    assert active.status_code == 200
    withdrawn = await files("hr", "upload", **upload())
    assert (
        await files("hr", "revoke", document_id=withdrawn.json()["id"])
    ).status_code == 200
    # A lost PUT response leaves encrypted bytes but no document.
    original = store.put

    async def lost(*args):
        assert await original(*args)
        return False

    monkeypatch.setattr(store, "put", lost)
    assert (await files("hr", "upload", **upload())).status_code == 403
    assert len(objects) == 3
    assert await reconcile(sessions, store, policy, org) == ("preview", [])
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE document_receipts SET started_at=now()-interval '8 days' WHERE organisation_id=:org"
            ),
            {"org": org},
        )
        orphan = await db.scalar(
            text(
                "SELECT document_id FROM document_receipts WHERE organisation_id=:org AND state='pending'"
            ),
            {"org": org},
        )
        await db.execute(
            text(
                "UPDATE employee_documents SET expires_on=current_date-1 WHERE id=:doc"
            ),
            {"doc": withdrawn.json()["id"]},
        )
    assert await reconcile(sessions, store, Retention(), org, orphan) == (
        "disabled",
        [],
    )
    assert await reconcile(sessions, store, policy, other, orphan) == ("disabled", [])
    assert await reconcile(
        sessions, store, Retention(r2_orphan_days={org: 30}), org
    ) == ("preview", [])
    with monkeypatch.context() as patch:
        patch.setattr(store, "storage_id", secrets.token_bytes(32))
        assert await reconcile(sessions, store, policy, org, orphan) == ("held", [])
    with monkeypatch.context() as patch:
        patch.setattr(store, "companies", frozenset({org, other}))
        assert await reconcile(sessions, store, policy, other, orphan) == ("held", [])
    status, rows = await reconcile(sessions, store, policy, org)
    assert status == "preview" and [row[0] for row in rows] == [orphan]
    assert calls == ["PUT"] * 3
    tag = '"' + "a" * 32 + '"'

    async def transfer(request):
        assert request.url.path.endswith(orphan.hex)
        calls.append(request.method)
        if request.method == "GET":
            # Claim committed before I/O. Even a late, matching insert must fail.
            async with account[1].begin() as db:
                with pytest.raises(DBAPIError, match="Missing live upload receipt"):
                    await db.execute(
                        text("""INSERT INTO employee_documents(id,organisation_id,member_id,category,expires_on,sealed)
                        SELECT document_id,organisation_id,:member,'letter',current_date+1,'R2v1'::bytea || digest
                        FROM document_receipts WHERE document_id=:doc"""),
                        {"doc": orphan, "member": member},
                    )
            assert await reconcile(sessions, store, policy, org, orphan) == ("held", [])
            return httpx.Response(
                200, content=objects[request.url.path], headers={"etag": tag}
            )
        assert request.method == "DELETE" and request.headers["if-match"] == tag
        del objects[request.url.path]
        return httpx.Response(204)

    monkeypatch.setattr(store, "_transport", httpx.MockTransport(transfer))
    assert await reconcile(sessions, store, policy, org, orphan) == ("removed", [])
    assert await reconcile(sessions, store, policy, org, orphan) == ("held", [])
    assert calls == ["PUT"] * 3 + ["GET", "DELETE"] and len(objects) == 2
    assert await reconcile(sessions, store, policy, org) == ("preview", [])
    for factory in (*account[2:], sessions):
        async with factory.begin() as db:
            assert not await db.scalar(
                text(
                    "SELECT has_table_privilege(current_user,'document_receipts','SELECT,INSERT,UPDATE,DELETE,TRUNCATE')"
                )
            )
