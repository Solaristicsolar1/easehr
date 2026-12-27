import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def posting():
    return {
        "vacancy_id": str(uuid4()),
        "version": 1,
        "reviewed": True,
        "closes_on": str(datetime.now(UTC).date() + timedelta(days=20)),
        "content": {
            "title": "Python developer",
            "summary": "Build inventory tools.",
            "responsibilities": ["Maintain APIs."],
            "requirements": ["Python"],
            "arrangement": "hybrid",
            "location": "Lagos",
            "engagement": "contractor",
        },
    }


def reference(row):
    return {k: row[k] for k in ("vacancy_id", "version", "receipt")}


async def test_vacancy_review_cycle(vacancy_review, companies, account):
    call, _ = vacancy_review
    data = posting()
    for actor in ("self", "weak", "manager", "security"):
        assert (await call(actor)).status_code == 403
    assert (await call("owner", "submit", **data)).status_code == 403
    for invalid in (
        {"reviewed": False},
        {"publish": True},
        {"content": data["content"] | {"title": "name@example.com"}},
        {"content": data["content"] | {"questions": ["Salary?"]}},
    ):
        assert (await call("hr", "submit", **(data | invalid))).status_code == 400
    for days in (0, 366):
        assert (
            await call(
                "hr",
                "submit",
                **(
                    data
                    | {
                        "closes_on": str(
                            datetime.now(UTC).date() + timedelta(days=days)
                        )
                    }
                ),
            )
        ).status_code == 403
    result = await call("hr", "submit", **data)
    assert result.status_code == 200
    assert result.headers["cache-control"] == "no-store"
    first = result.json()["items"][0]
    assert first["status"] == "pending" and first["content"] == data["content"]
    assert not {"sealed", "author", "reviewer"} & first.keys()
    assert (await call("hr", "submit", **data)).status_code == 403
    other = {"organisation_id": str(companies[1])}
    assert (await call("owner", **other)).json()["items"] == []
    ref = reference(first)
    assert (await call("owner", "approve", **ref, **other)).status_code == 403
    assert (await call("hr", "approve", **ref)).status_code == 403
    assert (
        await call("owner", "approve", **ref, content=data["content"])
    ).status_code == 400
    assert (await call("owner", "return", **ref, reason="terms")).status_code == 200
    data["version"] = 2
    data["content"]["location"] = "Abuja"
    second = (await call("hr", "submit", **data)).json()["items"][0]
    assert (await call("owner", "approve", **ref)).status_code == 403
    assert (await call("owner", "approve", **(ref | {"version": 2}))).status_code == 403
    ref = reference(second)
    attempts = await asyncio.gather(
        *(call("owner", "approve", **ref) for _ in range(2))
    )
    assert sorted(a.status_code for a in attempts) == [200, 403]
    assert (await call("hr")).json()["items"][0]["status"] == "approved"
    assert (await call("hr", "submit", **(data | {"version": 3}))).status_code == 403
    assert (await call("owner", "withdraw", **ref)).status_code == 200
    history = (await call("hr", "history", vacancy_id=data["vacancy_id"])).json()[
        "items"
    ]
    assert [r["status"] for r in history] == ["withdrawn", "returned"]
    assert history[1]["reason"] == "terms"
    async with account[2].begin() as db:
        assert not await db.scalar(
            text(
                "SELECT has_table_privilege(current_user,'vacancy_versions','SELECT,UPDATE,DELETE,INSERT')"
            )
        )


async def test_vacancy_review_integrity(vacancy_review, account):
    call, _ = vacancy_review
    row = (await call("hr", "submit", **posting())).json()["items"][0]
    async with account[1].begin() as db:
        raw = await db.scalar(
            text(
                "UPDATE vacancy_versions SET closes_on=closes_on+1 WHERE receipt=:id RETURNING sealed"
            ),
            {"id": row["receipt"]},
        )
        assert b"Python developer" not in raw
    assert (await call("owner", "approve", **reference(row))).status_code == 503
    async with account[1].begin() as db:
        assert (
            await db.scalar(
                text("SELECT status FROM vacancy_versions WHERE receipt=:id"),
                {"id": row["receipt"]},
            )
            == "pending"
        )


async def test_vacancy_publication(vacancy_review, account, companies):
    import json
    import runpy
    from pathlib import Path

    import httpx

    portal = runpy.run_path(
        str(Path(__file__).resolve().parents[1] / "scripts/serve_careers.py")
    )["app"]
    portal.state.sessions = account[2]
    call, _ = vacancy_review
    draft = posting()
    draft["content"]["summary"] = "Develop tools for R&D."
    row = (await call("hr", "submit", **draft)).json()["items"][0]
    ref = reference(row)
    request = ref | {"country": "NG", "confirmed": True}
    assert (await call("owner", "publish", **request)).status_code == 403
    assert (await call("owner", "approve", **ref)).status_code == 200
    async with account[1].begin() as db:
        company = await db.scalar(
            text("SELECT careers_id FROM organisations WHERE id=:org"),
            {"org": companies[0]},
        )
        other = await db.scalar(
            text("SELECT careers_id FROM organisations WHERE id=:org"),
            {"org": companies[1]},
        )
    assert (
        await call("owner", "publish", **(request | {"country": "ZZ"}))
    ).status_code == 400
    path = f"/careers/{company}"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=portal), base_url="http://127.0.0.1:8001"
    ) as api:
        assert (await api.get(path)).status_code == 404
        assert (await api.get("/companies")).status_code == 404
        assert (await api.get(path, headers={"host": "example.com"})).status_code == 403
        assert (await call("hr", "publish", **request)).status_code == 403
        assert (
            await call("owner", "publish", organisation_id=str(companies[1]), **request)
        ).status_code == 403
        assert (
            await call("owner", "publish", **(request | {"confirmed": False}))
        ).status_code == 400
        assert (
            await call("owner", "publish", **request, content=draft["content"])
        ).status_code == 400
        assert (
            await call("owner", "publish", **(request | {"receipt": str(uuid4())}))
        ).status_code == 403
        attempts = await asyncio.gather(
            *(call("owner", "publish", **request) for _ in range(2))
        )
        assert sorted(a.status_code for a in attempts) == [200, 403]
        pub = (await call("hr")).json()["items"][0]["publication"]
        assert pub["company"] == str(company)
        listing = pub["listing"]
        link = path + "/" + listing
        assert (await api.get(f"/careers/{other}/{listing}")).status_code == 404
        assert (await api.get(path + "/" + row["receipt"])).status_code == 404
        page = await api.get(path)
        assert (
            page.status_code == 200
            and link in page.text
            and "JobPosting" not in page.text
        )
        detail = await api.get(link)
        assert detail.status_code == 200
        assert detail.headers["cache-control"] == "no-store"
        assert "noindex" in detail.headers["x-robots-tag"]
        assert "R&amp;D" in detail.text
        for private in [
            row["receipt"],
            row["vacancy_id"],
            str(companies[0]),
            "sealed",
            "reviewer",
        ]:
            assert private not in page.text + detail.text
        schema = json.loads(
            detail.text.split('application/ld+json">')[1].split("</script>")[0]
        )
        assert (
            schema["@type"] == "JobPosting" and schema["employmentType"] == "CONTRACTOR"
        )
        assert schema["validThrough"] == draft["closes_on"] + "T23:59:59Z"
        assert schema["jobLocation"]["address"]["addressCountry"] == "NG"
        assert (await call("owner", "withdraw", **ref)).status_code == 200
        assert (await api.get(link)).status_code == 404
        assert (await api.get(path)).status_code == 404
        assert (await call("owner", "publish", **request)).status_code == 403


async def test_vacancy_public_expiry(vacancy_review, account):
    call, _ = vacancy_review
    row = (await call("hr", "submit", **posting())).json()["items"][0]
    ref = reference(row)
    assert (await call("owner", "approve", **ref)).status_code == 200
    publication = (
        await call("owner", "publish", **ref, country="NG", confirmed=True)
    ).json()["items"][0]["publication"]
    async with account[1].begin() as db:
        for table in ("vacancy_versions", "careers_listings"):
            await db.execute(
                text(
                    f"UPDATE {table} SET closes_on=(now() AT TIME ZONE 'UTC')::date-1 WHERE receipt=:token"
                ),
                {"token": row["receipt"]},
            )
    async with account[2].begin() as db:
        assert (
            await db.scalar(
                text("SELECT public.careers_page(:company,:listing,NULL)"), publication
            )
            is None
        )
        assert not await db.scalar(
            text(
                "SELECT has_table_privilege(current_user,'careers_listings','SELECT,UPDATE,INSERT,DELETE')"
            )
        )


@pytest.mark.parametrize("remote", [True, False])
async def test_candidate_intake(
    practice_cv,
    vacancy_review,
    account,
    companies,
    schedule_api,
    attendance_api,
    monkeypatch,
    remote,
):
    import runpy
    import secrets
    from pathlib import Path

    import httpx

    from easehr.core.integration_config import StorageSettings
    from easehr.integrations.r2 import DocumentStore
    from easehr.modules.organisations import documents

    monkeypatch.setenv("EASEHR_APPLICATION_KEY", secrets.token_hex(32))
    portal = runpy.run_path(
        str(Path(__file__).resolve().parents[1] / "scripts/serve_careers.py")
    )["app"]
    portal.state.sessions = account[2]
    pdf = practice_cv
    objects = {}

    def handle(request):
        path = request.url.path
        assert path.startswith("/private-demo/candidate-cv/v1/")
        if request.method == "PUT":
            assert pdf not in request.content
            objects[path] = request.content
            return httpx.Response(200)
        if request.method == "DELETE":
            assert request.headers["If-Match"] == '"' + 32 * "a" + '"'
            del objects[path]
            return httpx.Response(204)
        if path not in objects:
            return httpx.Response(404, headers={"x-amz-error-code": "NoSuchKey"})
        return httpx.Response(
            200, content=objects[path], headers={"etag": '"' + 32 * "a" + '"'}
        )

    if remote:
        store = DocumentStore(
            StorageSettings(
                r2_document_companies={companies[0]},
                r2_account_id=secrets.token_hex(16),
                r2_access_key_id=secrets.token_hex(16),
                r2_secret_access_key=secrets.token_hex(32),
                r2_bucket_name="private-demo",
            ),
            transport=httpx.MockTransport(handle),
            category="candidate-cv",
        )
        portal.state.cv_store = store
        monkeypatch.setattr(
            attendance_api._transport.app.state, "cv_store", store, raising=False
        )

    call, _ = vacancy_review
    row = (await call("hr", "submit", **posting())).json()["items"][0]
    ref = reference(row)
    assert (await call("owner", "approve", **ref)).status_code == 200

    async def publish():
        return await call(
            "owner",
            "publish",
            **ref,
            country="NG",
            confirmed=True,
            cv_mode="required",
            note_required=True,
        )

    assert (await publish()).status_code == 403

    async def permission(version, cvs):
        assert (
            await schedule_api(
                "owner",
                "configure",
                "file-access",
                version=version,
                cvs=cvs,
                policies=False,
                policy_search=False,
                photos=False,
                directory_photos=False,
            )
        ).status_code == 200

    await permission(0, True)
    pub = (await publish()).json()["items"][0]["publication"]
    path = f"/careers/{pub['company']}/{pub['listing']}"

    async def inbox(actor="hr", **extra):
        return await schedule_api(
            actor, "list", "applications", listing_id=pub["listing"], **extra
        )

    async def download(id):
        return await schedule_api(
            "hr",
            "download",
            "applications",
            listing_id=pub["listing"],
            application_id=id,
        )

    origin = "http://127.0.0.1:8001"
    clean = False

    async def scan(data):
        assert data == pdf
        return clean

    monkeypatch.setattr(documents, "scan", scan)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=portal), base_url=origin
    ) as api:
        codes = []

        async def deliver(email, code):
            codes.append(code.get_secret_value())

        portal.state.send_code = deliver

        async def issue(email="Ada@example.com"):
            reply = await api.post(
                path + "/code",
                headers={"origin": origin},
                files={"email": (None, email)},
            )
            assert reply.status_code == 200 and "Submit application" in reply.text
            assert codes[-1] not in reply.text
            return codes[-1]

        code = await issue()

        async def apply(file=pdf, source=origin, **fields):
            body = {
                "name": "Demo Ada",
                "code": code,
                "email": "Ada@example.com",
                "note": "I enjoy Python.",
                "consent": "yes",
            } | fields
            files = {k: (None, v) for k, v in body.items()}
            if file is not None:
                files["cv"] = ("hidden.pdf", file, "application/pdf")
            return await api.post(
                path + "/apply", headers={"origin": source}, files=files
            )

        assert "Send application code" in (await api.get(path)).text
        assert (await apply(source="https://example.com")).status_code == 403
        for result in (
            await apply(code="z" * 24),
            await apply(email="other@example.com"),
            await apply(None),
            await apply(b"bad"),
            await apply(note=""),
            await apply(consent="no"),
            await apply(),
            await apply(reviewer="me"),
        ):
            assert result.status_code == 400
        assert not objects
        clean = True
        if remote:

            async def unavailable(*args):
                return False

            with monkeypatch.context() as patch:
                patch.setattr(DocumentStore, "put", unavailable)
                assert (await apply()).status_code == 503
                assert not (await inbox()).json()["items"]
        second = await issue("ada@example.com")
        a, b = await asyncio.gather(
            apply(), apply(email="ada@example.com", code=second)
        )
        assert (await apply()).status_code == 400
        expired = await issue()
        await issue()
        assert len(codes) == 3
        async with account[1].begin() as db:
            await db.execute(
                text(
                    "UPDATE candidate_codes SET expires_at=now() WHERE listing_id=:listing"
                ),
                {"listing": pub["listing"]},
            )
        assert (await apply(code=expired)).status_code == 400
        assert a.status_code == b.status_code == 200 and a.text == b.text
        assert "Ada" not in a.text and "Ada" not in (await api.get(path)).text
        assert len(objects) == int(remote)
        for actor in ("owner", "self", "security", "weak", "manager"):
            assert (await inbox(actor)).status_code == 403
        assert (await inbox(organisation_id=str(companies[1]))).status_code == 403
        response = await inbox()
        assert response.headers["cache-control"] == "no-store"
        (item,) = response.json()["items"]
        assert item["name"] == "Demo Ada" and item["has_cv"]
        assert "details" not in item

        async def evidence(actor="hr", **fields):
            params = {
                "listing_id": pub["listing"],
                "application_id": item["id"],
            } | fields
            return await schedule_api(actor, "evidence", "applications", **params)

        for actor in ("owner", "manager", "self", "weak", "security"):
            assert (await evidence(actor)).status_code == 403
        assert (await evidence(organisation_id=str(companies[1]))).status_code == 403
        assert (await evidence(listing_id=str(uuid4()))).status_code == 403
        assert (await evidence(application_id=str(uuid4()))).status_code == 403
        assert (await evidence(requirements=["Fake"])).status_code != 200
        report = await evidence()
        assert report.headers["cache-control"] == "no-store"
        assert report.json()["items"] == [
            {
                "requirement": "Python",
                "source": {
                    "kind": "terms",
                    "page": 1,
                    "quote": "Built inventory tools with Python.",
                },
            }
        ]
        assert "Ada" not in report.text and "rank me" not in report.text
        assert (await download(item["id"])).content == pdf
        assert (await download(str(uuid4()))).status_code == 403
        async with account[1].begin() as db:
            saved = (
                await db.execute(
                    text("SELECT details,cv FROM candidate_applications WHERE id=:id"),
                    {"id": item["id"]},
                )
            ).one()
            assert (
                b"Demo Ada" not in saved.details
                and b"@example.com" not in saved.details
            )
            assert pdf not in saved.cv

        from easehr.modules.organisations import cv_evidence

        async def revoke_after_read(pdf, requirements):
            await permission(1, False)
            return {"mode": "manual", "items": []}

        with monkeypatch.context() as patch:
            patch.setattr(cv_evidence, "coordinate", revoke_after_read)
            assert (await evidence()).status_code == 403
        await permission(2, True)

        async def revoke(data):
            await permission(3, False)
            return True

        monkeypatch.setattr(documents, "scan", revoke)
        assert (await download(item["id"])).status_code == 403
        assert not (await inbox()).json()["items"][0]["has_cv"]
        assert (await apply(email="new@example.com")).status_code == 400
        await permission(4, True)
        assert (await call("owner", "withdraw", **ref)).status_code == 200
        assert (await apply(email="new@example.com")).status_code == 400
        async with account[1].begin() as db:
            await db.execute(
                text(
                    "UPDATE memberships SET site_epoch=gen_random_uuid() WHERE role='hr' AND organisation_id=:org"
                ),
                {"org": companies[0]},
            )
        assert (await inbox()).status_code == 403
        from easehr.modules.organisations import applications

        async with account[1].begin() as db:
            await db.execute(
                text(
                    "UPDATE candidate_applications SET submitted_at=now()-interval '91 days' WHERE id=:id"
                ),
                {"id": item["id"]},
            )
            await db.execute(
                text(
                    "UPDATE candidate_objects SET retry_at=now() WHERE organisation_id=:org"
                ),
                {"org": companies[0]},
            )
        await applications.cleanup(account[2], None)
        assert len(objects) == int(remote)
        await applications.cleanup(account[2], store if remote else None)
        async with account[1].begin() as db:
            assert not await db.scalar(
                text("SELECT 1 FROM candidate_applications WHERE id=:id"),
                {"id": item["id"]},
            )
            assert not await db.scalar(
                text("SELECT 1 FROM file_scopes WHERE file_id=:id"), {"id": item["id"]}
            )
            await db.execute(
                text(
                    "UPDATE candidate_objects SET retry_at=now() WHERE organisation_id=:org"
                ),
                {"org": companies[0]},
            )
        await applications.cleanup(account[2], store if remote else None)
        assert not objects


@pytest.mark.parametrize("outcome", ["accepted", "unknown", "failed"])
async def test_interview_review(
    vacancy_review,
    schedule_api,
    account,
    companies,
    monkeypatch,
    attendance_api,
    outcome,
):
    import os
    import runpy
    import secrets
    from pathlib import Path

    import httpx

    from easehr.integrations.email.config import LocalEmailSettings
    from easehr.integrations.email.smtp import LocalSmtpTransport
    from easehr.modules.organisations import applications

    mailpit = os.getenv("EASEHR_TEST_MAILPIT_URL") if outcome == "accepted" else None

    monkeypatch.setenv("EASEHR_APPLICATION_KEY", secrets.token_hex(32))
    portal = runpy.run_path(
        str(Path(__file__).resolve().parents[1] / "scripts/serve_careers.py")
    )["app"]
    portal.state.sessions = account[2]
    call, _ = vacancy_review
    ref = reference((await call("hr", "submit", **posting())).json()["items"][0])
    assert (await call("owner", "approve", **ref)).status_code == 200
    pub = (
        await call(
            "owner",
            "publish",
            **ref,
            country="NG",
            confirmed=True,
            cv_mode="none",
            note_required=False,
        )
    ).json()["items"][0]["publication"]
    path = f"/careers/{pub['company']}/{pub['listing']}"
    codes = []

    async def deliver(email, code):
        codes.append(code.get_secret_value())

    portal.state.send_code = deliver

    async def inbox():
        return await schedule_api(
            "hr", "list", "applications", listing_id=pub["listing"]
        )

    origin = "http://127.0.0.1:8001"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=portal),
        base_url=origin,
        headers={"origin": origin},
    ) as api:
        address = f"{uuid4().hex}@example.com"
        assert (
            await api.post(path + "/code", files={"email": (None, address)})
        ).status_code == 200
        fields = {
            "name": "Sample Ada",
            "email": address,
            "code": codes[0],
            "consent": "yes",
        }
        assert (
            await api.post(
                path + "/apply", files={k: (None, v) for k, v in fields.items()}
            )
        ).status_code == 200
        item = (await inbox()).json()["items"][0]

        async def change(version, stage="reviewed", actor="hr", **extra):
            fields = {
                "application_id": item["id"],
                "listing_id": pub["listing"],
                "version": version,
            }
            if stage == "approved":
                return await schedule_api(
                    actor,
                    "approve",
                    "applications",
                    **(fields | {"confirmed": True} | extra),
                )
            return await schedule_api(
                actor,
                "review",
                "applications",
                **(
                    fields
                    | {"stage": stage, "content": {"note": "Private evidence"}}
                    | extra
                ),
            )

        assert item["review"] is None
        for actor in ("owner", "manager", "self", "security", "weak"):
            assert (await change(0, actor=actor)).status_code == 403
        assert (await change(0, organisation_id=str(companies[1]))).status_code == 403
        assert (await change(0, listing_id=str(uuid4()))).status_code == 403
        assert (await change(0, application_id=str(uuid4()))).status_code == 403
        assert (await change(0, content={"note": "  "})).status_code != 200
        draft = {"note": "Private evidence", "invitation": "Please choose a time."}
        assert (await change(0, "draft", content=draft)).status_code == 403
        assert (await change(0, "approved", receipt="0" * 64)).status_code == 403
        assert (await change(0, "hold")).status_code == 200
        assert (await change(1, "draft", content=draft)).status_code == 403
        assert (await change(1)).status_code == 200
        replies = await asyncio.gather(
            change(2, "draft", content=draft), change(2, "draft", content=draft)
        )
        assert sorted(r.status_code for r in replies) == [200, 403]
        old = next(r.json()["receipt"] for r in replies if r.status_code == 200)
        updated = draft | {"invitation": "Please send two available times."}
        new = (await change(3, "draft", content=updated)).json()
        assert (await change(3, "approved", receipt=old)).status_code == 403
        assert (await change(4, "approved", receipt=old)).status_code == 403
        assert (
            await change(4, "approved", receipt=new["receipt"], confirmed=False)
        ).status_code != 200
        assert (
            await change(4, "approved", receipt=new["receipt"], content=draft)
        ).status_code != 200
        async with account[1].begin() as db:
            await db.execute(
                text("""UPDATE login_sessions SET created_at=now()-interval '6 minutes'
                WHERE user_id=(SELECT m.user_id FROM memberships m JOIN careers_listings l
                ON l.reviewer_id=m.id WHERE l.listing_id=:listing)"""),
                {"listing": pub["listing"]},
            )
        assert (await change(4, "approved", receipt=new["receipt"])).status_code == 403
        async with account[1].begin() as db:
            await db.execute(
                text("""UPDATE login_sessions SET created_at=last_seen
                WHERE user_id=(SELECT m.user_id FROM memberships m JOIN careers_listings l
                ON l.reviewer_id=m.id WHERE l.listing_id=:listing)"""),
                {"listing": pub["listing"]},
            )
        approved = await change(4, "approved", receipt=new["receipt"])
        assert approved.status_code == 200
        assert (await change(4, "approved", receipt=new["receipt"])).status_code == 403
        saved_review = (await inbox()).json()["items"][0]["review"]
        assert saved_review == approved.json()
        assert (
            saved_review["content"] == updated and saved_review["stage"] == "approved"
        )
        assert [h["stage"] for h in saved_review["history"]] == [
            "approved",
            "draft",
            "draft",
            "reviewed",
            "hold",
        ]
        async with account[1].begin() as db:
            rows = (
                await db.execute(
                    text(
                        "SELECT sealed,reviewer_id FROM candidate_reviews WHERE application_id=:id ORDER BY version"
                    ),
                    {"id": item["id"]},
                )
            ).all()
            assert len(rows) == 5 and rows[-1].sealed == rows[-2].sealed
            assert all(
                b"Private evidence" not in r.sealed and b"Please" not in r.sealed
                for r in rows
            )
        sent = []

        async def capture(recipient, body):
            sent.append((recipient, body))
            if len(sent) == 1:
                return "failed"
            if outcome == "unknown":
                raise TimeoutError
            if mailpit:
                settings = LocalEmailSettings(
                    environment="testing",
                    smtp_port=int(os.environ["EASEHR_TEST_MAILPIT_PORT"]),
                )
                return await LocalSmtpTransport(settings).interview(recipient, body)
            return outcome

        monkeypatch.setattr(
            attendance_api._transport.app.state,
            "interview_sender",
            capture,
            raising=False,
        )

        async def send(attempt, actor="hr", **extra):
            fields = {
                "listing_id": pub["listing"],
                "application_id": item["id"],
                "version": 5,
                "attempt": attempt,
                "confirmed": True,
                "receipt": saved_review["receipt"],
            }
            return await schedule_api(actor, "send", "applications", **(fields | extra))

        assert (await send(1, "owner")).status_code == 403
        assert (await send(1, organisation_id=str(companies[1]))).status_code == 403
        assert (await send(1, version=4)).status_code == 403
        assert (await send(1, receipt="0" * 64)).status_code == 403
        assert (await send(1, confirmed=False)).status_code == 400
        assert (await send(1, email="other@example.com")).status_code == 400
        assert not sent
        pair = await asyncio.gather(send(1), send(1))
        assert sorted(r.status_code for r in pair) == [200, 403]
        assert len(sent) == 1
        assert (await send(1)).status_code == 403
        reply = await send(2)
        assert reply.status_code == 200
        attempts = reply.json()["deliveries"]
        assert [row["outcome"] for row in attempts] == [outcome, "failed"]
        assert "claim" not in reply.text and "Private evidence" not in reply.text
        assert (await inbox()).json()["items"][0]["review"]["deliveries"] == attempts
        if outcome == "failed":
            assert (await send(3)).status_code == 200
            assert (await send(4)).status_code == 400
        else:
            assert (await send(3)).status_code == 403
        assert len(sent) == (3 if outcome == "failed" else 2)
        assert all(
            to == address
            and body.startswith(updated["invitation"] + "\n\nReply within")
            for to, body in sent
        )
        code = sent[1][1].splitlines()[-1]
        first = (datetime.now(UTC) + timedelta(days=2)).replace(second=0, microsecond=0)
        times = {
            "first": first.strftime("%Y-%m-%dT%H:%M"),
            "second": (first + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"),
            "zone": "Africa/Lagos",
        }

        async def respond(choice="accept", **fields):
            return await api.post(
                "/interviews", data={"code": code, "choice": choice, **times, **fields}
            )

        assert (await respond(code=sent[0][1].splitlines()[-1])).status_code == 400
        assert (await respond("status")).status_code == (
            200 if outcome == "accepted" else 400
        )
        if outcome == "accepted":
            assert (await respond(second=times["first"])).status_code == 400
            assert (await respond(zone="../etc")).status_code == 400
            assert (await respond(first="2020-01-01T09:30")).status_code == 400
            pair = await asyncio.gather(respond(), respond())
            assert sorted(r.status_code for r in pair) == [200, 400]
            assert (await respond("decline")).status_code == 400
            proposal = (await inbox()).json()["items"][0]["review"]["schedule"]
            assert proposal["state"] == "proposed" and datetime.fromisoformat(
                proposal["first"]
            ) == first - timedelta(hours=1)

            async def book(actor="hr", **extra):
                args = {
                    "application_id": item["id"],
                    "listing_id": pub["listing"],
                    "version": 5,
                    "confirmed": True,
                    "chosen": proposal["first"],
                    "generation": 0,
                }
                return await schedule_api(
                    actor, "book", "applications", **(args | extra)
                )

            assert (await book("owner")).status_code == 403
            assert (await book(organisation_id=str(companies[1]))).status_code == 403
            assert (
                await book(chosen=(first + timedelta(minutes=15)).isoformat())
            ).status_code == 403
            assert (await book(confirmed=False)).status_code == 400
            assert (await book()).json()["schedule"]["state"] == "confirmed"
            assert (await book()).status_code == 403
            status = await respond("status")
            assert "Interview confirmed" in status.text and code not in status.text
        if mailpit:
            async with httpx.AsyncClient(base_url=mailpit, trust_env=False) as client:
                matches = [
                    m
                    for m in (await client.get("/api/v1/messages")).json()["messages"]
                    if any(r["Address"] == address for r in m["To"])
                ]
                assert len(matches) == 1
                message = (
                    await client.get(f"/api/v1/message/{matches[0]['ID']}")
                ).json()
                assert message["Text"].strip().splitlines() == sent[1][1].splitlines()
                assert "Private evidence" not in message["Text"]
        held = (await change(5, "hold")).json()
        assert (await respond("status")).status_code == 400
        assert held["stage"] == "hold" and held["deliveries"][0]["outcome"] == outcome

        assert (await call("owner", "withdraw", **ref)).status_code == 200
        assert (await change(6)).status_code == 403
        async with account[1].begin() as db:
            await db.execute(
                text(
                    "UPDATE candidate_applications SET submitted_at=now()-interval '91 days' WHERE id=:id"
                ),
                {"id": item["id"]},
            )
        await applications.cleanup(account[2], None)
        async with account[1].begin() as db:
            assert not await db.scalar(
                text("SELECT 1 FROM interview_deliveries WHERE application_id=:id"),
                {"id": item["id"]},
            )
            assert not await db.scalar(
                text("SELECT 1 FROM candidate_reviews WHERE application_id=:id"),
                {"id": item["id"]},
            )


def test_interview_timezone():
    from easehr.modules.organisations.interviews import local_slot

    for wall in ("2026-03-08T02:30", "2026-11-01T01:30"):
        with pytest.raises(ValueError):
            local_slot(wall, "America/New_York")
    assert local_slot("2026-12-08T12:00", "Asia/Kathmandu") == datetime(
        2026, 12, 8, 6, 15, tzinfo=UTC
    )


async def test_interview_conflict(
    vacancy_review, schedule_api, account, monkeypatch, attendance_api, mfa, companies
):
    import os
    import runpy
    import secrets
    from pathlib import Path

    import httpx

    monkeypatch.setenv("EASEHR_APPLICATION_KEY", secrets.token_hex(32))
    portal = runpy.run_path(
        str(Path(__file__).resolve().parents[1] / "scripts/serve_careers.py")
    )["app"]
    portal.state.sessions = account[2]
    call, _ = vacancy_review
    ref = reference((await call("hr", "submit", **posting())).json()["items"][0])
    assert (await call("owner", "approve", **ref)).status_code == 200
    pub = (
        await call(
            "owner",
            "publish",
            **ref,
            country="NG",
            confirmed=True,
            cv_mode="none",
            note_required=False,
        )
    ).json()["items"][0]["publication"]
    listing = pub["listing"]
    path = f"/careers/{pub['company']}/{listing}"
    codes = []

    async def deliver(email, code):
        codes.append(code.get_secret_value())

    async def invite(email, body):
        codes.append(body.splitlines()[-1])
        return "accepted"

    portal.state.send_code = deliver
    monkeypatch.setattr(
        attendance_api._transport.app.state, "interview_sender", invite, raising=False
    )

    async def hr(action, **fields):
        return await schedule_api(
            "hr", action, "applications", listing_id=listing, **fields
        )

    origin = "http://127.0.0.1:8001"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=portal),
        base_url=origin,
        headers={"origin": origin},
    ) as api:

        async def candidate():
            email = f"{uuid4().hex}@example.com"
            assert (
                await api.post(path + "/code", files={"email": (None, email)})
            ).status_code == 200
            fields = {
                "name": "Practice",
                "email": email,
                "code": codes[-1],
                "consent": "yes",
            }
            assert (
                await api.post(
                    path + "/apply", files={k: (None, v) for k, v in fields.items()}
                )
            ).status_code == 200
            item = next(
                r for r in (await hr("list")).json()["items"] if r["email"] == email
            )
            common = {"application_id": item["id"]}
            assert (
                await hr(
                    "review",
                    **common,
                    version=0,
                    stage="reviewed",
                    content={"note": "Practice"},
                )
            ).status_code == 200
            draft = (
                await hr(
                    "review",
                    **common,
                    version=1,
                    stage="draft",
                    content={"note": "Practice", "invitation": "Please reply."},
                )
            ).json()
            approved = (
                await hr(
                    "approve",
                    **common,
                    version=2,
                    confirmed=True,
                    receipt=draft["receipt"],
                )
            ).json()
            assert (
                await hr(
                    "send",
                    **common,
                    version=3,
                    attempt=1,
                    receipt=approved["receipt"],
                    confirmed=True,
                )
            ).status_code == 200
            return item["id"], codes[-1]

        one, other, decline = await candidate(), await candidate(), await candidate()
        answer = {"choice": "decline", "code": decline[1]}
        assert (
            await api.post(
                "/interviews", data=answer, headers={"origin": "https://example.org"}
            )
        ).status_code == 403
        assert (
            "Invitation declined" in (await api.post("/interviews", data=answer)).text
        )
        assert (await api.post("/interviews", data=answer)).status_code == 400
        start = (datetime.now(UTC) + timedelta(days=1)).replace(second=0, microsecond=0)
        for (_, code), offset in [(one, 0), (other, 10)]:
            data = {
                "choice": "accept",
                "code": code,
                "zone": "UTC",
                "first": (start + timedelta(minutes=offset)).strftime("%Y-%m-%dT%H:%M"),
                "second": (start + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"),
            }
            assert (await api.post("/interviews", data=data)).status_code == 200

        async def book(item, offset):
            return await hr(
                "book",
                application_id=item[0],
                version=3,
                confirmed=True,
                chosen=(start + timedelta(minutes=offset)).isoformat(),
                generation=0,
            )

        pair = await asyncio.gather(book(one, 0), book(other, 10))
        assert sum(r.json().get("conflict", False) for r in pair) == 1
        loser = one if pair[0].json().get("conflict") else other
        assert (await book(loser, 60)).json()["schedule"]["state"] == "confirmed"

        from easehr.integrations.email.config import LocalEmailSettings
        from easehr.integrations.email.smtp import LocalSmtpTransport
        from easehr.modules.organisations import applications, interview_notices

        sent = []
        mailpit = os.getenv("EASEHR_TEST_MAILPIT_URL")

        async def sender(email, body, notice):
            sent.append((email, body, notice))
            if mailpit:
                settings = LocalEmailSettings(
                    environment="testing",
                    smtp_port=int(os.environ["EASEHR_TEST_MAILPIT_PORT"]),
                )
                return await LocalSmtpTransport(settings).interview(
                    email, body, notice=notice
                )
            return "accepted"

        async def process():
            return await interview_notices.process_one(
                mfa[0].sessions, applications.key(), sender
            )

        async def adjust(
            person, generation, action="alternatives", actor="hr", **fields
        ):
            params = {
                "listing_id": listing,
                "application_id": person[0],
                "version": 3,
                "generation": generation,
                "confirmed": True,
            }
            return await schedule_api(
                actor, action, "applications", **(params | fields)
            )

        assert (await adjust(one, 1, actor="owner")).status_code == 403
        assert (
            await adjust(one, 1, organisation_id=str(companies[1]))
        ).status_code == 403
        assert (await adjust(decline, 0)).status_code == 403
        assert (await adjust(one, 1, confirmed=False)).status_code == 400
        assert (await adjust(one, 0)).status_code == 403
        assert (await adjust(one, 1)).json()["schedule"]["state"] == "waiting"
        assert (await adjust(one, 1)).status_code == 403
        assert (
            await api.post("/interviews", data={"code": one[1], "choice": "status"})
        ).status_code == 400
        await asyncio.gather(process(), process(), process())
        assert sorted(x[2] for x in sent) == ["alternatives", "confirmation"]
        replacement = next(
            x[1].splitlines()[-1] for x in sent if x[2] == "alternatives"
        )
        assert not await process()
        async with account[1].begin() as db:
            await db.execute(
                text(
                    "UPDATE interview_schedules SET expires_at=now()+interval '4 days' WHERE application_id=:id"
                ),
                {"id": one[0]},
            )
            await db.execute(
                text(
                    "UPDATE interview_notices SET due_at=now() WHERE kind='reminder' AND application_id IN (:a,:b)"
                ),
                {"a": one[0], "b": other[0]},
            )
        from easehr.modules.organisations.recruitment_monitor import (
            MonitorSettings,
            RecruitmentMonitor,
        )

        monitor = RecruitmentMonitor(
            MonitorSettings(recruitment_companies=frozenset([companies[0]]))
        )
        monkeypatch.setattr(
            attendance_api._transport.app.state, "recruitment", monitor, raising=False
        )
        await monitor.scan(mfa[0].sessions, secrets.token_bytes(32))
        assert monitor.snapshot == {}

        async def briefing(actor="hr"):
            return (await schedule_api(actor, "briefing", "agent-activity")).json()

        assert not (await briefing())["recruitment"]["items"]
        await asyncio.gather(
            *(
                monitor.scan(mfa[0].sessions, applications.tag(applications.key()))
                for _ in range(2)
            )
        )
        activity = (await briefing())["recruitment"]
        assert activity["pending"] == 1 and activity["approvals"] == 0
        assert len(activity["items"]) == 1
        item = activity["items"][0]
        assert item == {
            "title": "Python developer",
            "total": 1,
            "seen": item["seen"],
            "outcome": "pending",
            "step": "check_reply",
        }
        assert "recruitment" not in await briefing("owner")
        row = (await call("hr")).json()["items"][0]
        assert row["guidance"] == "check_reply"
        assert "guidance" not in (await call("owner")).json()["items"][0]
        dashboard = row["summary"]
        assert monitor.advice(companies[1], ref["receipt"], dashboard) is None
        assert dashboard == {
            "applications": 3,
            "unreviewed": 0,
            "drafts": 0,
            "proposals": 0,
            "overdue": 1,
            "upcoming": 1,
            "next_start": dashboard["next_start"],
        }
        assert dashboard["next_start"]
        assert "summary" not in (await call("owner")).json()["items"][0]
        pending = (await hr("list")).json()["items"]
        assert [r["id"] for r in pending if r["review"]["schedule"]["overdue"]] == [
            one[0]
        ]

        async def failed(*args, **kwargs):
            return "failed"

        assert await interview_notices.process_one(
            mfa[0].sessions, applications.key(), failed
        )
        assert not await process()
        async with account[1].begin() as db:
            await db.execute(
                text(
                    "UPDATE interview_notices SET due_at=now() WHERE kind='reminder' AND application_id=:id"
                ),
                {"id": other[0]},
            )
        assert await process() and sent[-1][2] == "reminder"
        assert not await process()
        data.update(
            code=replacement,
            first=(start + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M"),
        )
        assert (await api.post("/interviews", data=data)).status_code == 200
        assert (
            await hr(
                "book",
                application_id=one[0],
                version=3,
                generation=2,
                confirmed=True,
                chosen=(start + timedelta(hours=3)).isoformat(),
            )
        ).json()["schedule"]["state"] == "confirmed"
        assert (await adjust(one, 3, "cancel")).json()["schedule"][
            "state"
        ] == "cancelled"
        assert (await adjust(one, 4, "cancel")).status_code == 403
        assert await process() and sent[-1][2] == "cancellation"
        assert not await process()
        assert (
            await api.post(
                "/interviews", data={"code": replacement, "choice": "status"}
            )
        ).status_code == 200

        assert (
            "Interview cancelled"
            in (
                await api.post(
                    "/interviews", data={"code": replacement, "choice": "status"}
                )
            ).text
        )
        if mailpit:
            async with httpx.AsyncClient(base_url=mailpit, trust_env=False) as client:
                messages = (await client.get("/api/v1/messages")).json()["messages"]
                recipients = {email for email, _, _ in sent}
                captured = [
                    msg
                    for msg in messages
                    if any(r["Address"] in recipients for r in msg["To"])
                ]
                assert len(captured) == 4
                assert {msg["Subject"] for msg in captured} == {
                    "EaseHR practice interview " + label
                    for label in (
                        "confirmed",
                        "reminder",
                        "new times requested",
                        "cancelled",
                    )
                }
        assert (await adjust(other, 1, "cancel")).status_code == 200

        async def interrupted(*args, **kwargs):
            raise TimeoutError

        assert await interview_notices.process_one(
            mfa[0].sessions, applications.key(), interrupted
        )
        assert not await process()
        async with account[1].begin() as db:
            row = (
                await db.execute(
                    text(
                        "SELECT outcome,envelope FROM interview_notices WHERE application_id=:id AND kind='cancellation'"
                    ),
                    {"id": other[0]},
                )
            ).one()
            assert row.outcome == "unknown" and row.envelope is None
        current = (await call("hr")).json()["items"][0]
        assert "guidance" not in current
        await monitor.scan(mfa[0].sessions, applications.tag(applications.key()))
        assert not monitor.snapshot
        restarted = RecruitmentMonitor(
            MonitorSettings(recruitment_companies=frozenset([companies[0]]))
        )
        attendance_api._transport.app.state.recruitment = restarted
        after = (await briefing())["recruitment"]
        assert after["pending"] == 0 and after["items"] == [
            item | {"outcome": "cancelled"}
        ]
        async with mfa[0].sessions.begin() as db:
            assert not await db.scalar(
                text(
                    "SELECT has_table_privilege(current_user,'recruitment_observations','SELECT,INSERT,UPDATE,DELETE')"
                )
            )
        cleared = current["summary"]
        assert cleared["upcoming"] == cleared["overdue"] == 0
        assert cleared["next_start"] is None
        async with account[1].begin() as db:
            sid = await db.scalar(
                text("""
                SELECT s.id FROM login_sessions s JOIN vacancy_versions v ON v.author=s.user_id
                WHERE v.receipt=:receipt AND s.bound_pair AND s.method='passkey'
                ORDER BY s.created_at DESC LIMIT 1
            """),
                {"receipt": ref["receipt"]},
            )
            query = text(
                "SELECT public.recruitment_summary(:sid,:org,ARRAY[CAST(:receipt AS uuid)])"
            )
            params = {"sid": sid, "org": companies[0], "receipt": ref["receipt"]}
            assert (await db.scalar(query, params))[ref["receipt"]] == cleared
            assert await db.scalar(query, params | {"org": companies[1]}) == {}
            history = text("SELECT public.recruitment_activity(:sid,:org,:tag)")
            scope = {
                "sid": sid,
                "org": companies[0],
                "tag": applications.tag(applications.key()),
            }
            assert await db.scalar(history, scope) == after
            assert not await db.scalar(history, scope | {"org": companies[1]})
            assert not (
                await db.scalar(history, scope | {"tag": secrets.token_bytes(32)})
            )["items"]
            await db.execute(
                text("DELETE FROM candidate_applications WHERE id=:id"), {"id": one[0]}
            )
            assert not await db.scalar(
                text(
                    "SELECT count(*) FROM recruitment_observations WHERE application_id=:id"
                ),
                {"id": one[0]},
            )
