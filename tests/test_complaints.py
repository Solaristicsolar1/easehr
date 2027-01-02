import asyncio
import os
import runpy
import secrets
import shutil
from pathlib import Path

import httpx
import pytest
from playwright.async_api import async_playwright, expect
from pydantic import SecretStr
from sqlalchemy import text
from workspace_ui import enter_company

from easehr.modules.authentication.login import ORIGIN
from easehr.modules.authentication.sessions import COOKIE
from easehr.modules.organisations.supervisor import route_one

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(
        os.getenv("EASEHR_TEST_WEB") != "1", reason="requires built dashboard"
    ),
]


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def reports(client, workforce, companies, mfa, account):
    server = runpy.run_path(
        str(Path(__file__).resolve().parents[1] / "scripts/serve_accounts.py")
    )["app"]
    server.state.service = mfa[0]
    server.state.case_key = SecretStr(secrets.token_hex(32))
    tokens = workforce[-1]
    org = companies[0]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=server), base_url=ORIGIN
    ) as api:

        async def call(actor, action, **fields):
            headers = {"origin": ORIGIN, "cookie": f"{COOKIE}={tokens[actor]}"}
            response = await api.post("/api/v1/auth/sessions", json={}, headers=headers)
            headers["x-easehr-session"] = next(
                row["id"] for row in response.json()["sessions"] if row["current"]
            )
            return await api.post(
                "/api/v1/companies/cases",
                headers=headers,
                json={"organisation_id": str(org), "action": action, **fields},
            )

        try:
            yield call, api, tokens
        finally:
            async with account[1].begin() as db:
                await db.execute(
                    text("DELETE FROM confidential_cases WHERE organisation_id=:org"),
                    {"org": org},
                )


async def test_case_supervisor(reports, account, companies, mfa):
    call, _, _ = reports
    reviewers = (await call("self", "options")).json()["reviewers"]
    hr = next(r["id"] for r in reviewers if r["role"] == "hr")
    data = {
        "reviewer": hr,
        "urgent": True,
        "message": "fictional private details",
        "independent": True,
    }
    assert (
        await call("self", "submit", **(data | {"independent": False}))
    ).status_code == 400
    assert (await call("hr", "submit", **data)).status_code == 403
    assert (
        await call("self", "submit", organisation_id=str(companies[1]), **data)
    ).status_code == 403
    ticket = (await call("self", "submit", **data)).json()
    assert (await call("hr", "read", **ticket)).status_code == 403
    assert sorted(
        await asyncio.gather(route_one(account[2]), route_one(account[2]))
    ) == [False, True]
    assert (await call("hr", "ack", **ticket)).status_code == 403
    for actor in ("self", "security", "owner", "manager", "weak"):
        assert (await call(actor, "read", **ticket)).status_code == 403
    assert (await call("hr", "inbox")).json()["cases"] == [
        ticket | {"state": "priority"}
    ]
    assert (await call("hr", "read", **ticket)).json() == {"message": data["message"]}
    assert (await call("hr", "ack", **ticket)).status_code == 200
    assert (await call("hr", "ack", **ticket)).status_code == 403
    assert (await call("self", "options")).json()["mine"] == [
        ticket | {"state": "acknowledged"}
    ]
    assert (await call("self", "submit", **data)).status_code == 200
    async with account[1].begin() as db:
        assert data["message"].encode() not in await db.scalar(
            text("SELECT sealed FROM confidential_cases WHERE id=:id"), ticket
        )
        await db.execute(
            text(
                "UPDATE memberships SET suspended=true WHERE organisation_id=:org AND id=:hr"
            ),
            {"org": companies[0], "hr": hr},
        )
    assert not await route_one(account[2])
    assert (await call("self", "options")).json()["mine"][0]["state"] == "held"
    assert not (await call("security", "inbox")).json()["cases"]
    for factory in (*account[2:], mfa[0].sessions):
        async with factory.begin() as db:
            assert not await db.scalar(
                text(
                    "SELECT has_table_privilege(current_user,'confidential_cases','SELECT,INSERT,UPDATE,DELETE,TRUNCATE')"
                )
            )


async def test_case_browser(reports, account):
    _, api, tokens = reports
    actor = "self"

    async def bridge(route):
        req = route.request
        assert req.url.startswith(ORIGIN + "/")
        reply = await api.request(
            req.method,
            req.url,
            headers={**await req.all_headers(), "cookie": f"{COOKIE}={tokens[actor]}"},
            content=req.post_data_buffer,
        )
        await route.fulfill(
            status=reply.status_code, headers=dict(reply.headers), body=reply.content
        )

    async with async_playwright() as runner:
        browser = await runner.chromium.launch(
            executable_path=shutil.which("google-chrome") or shutil.which("chromium")
        )
        try:
            page = await browser.new_page(viewport={"width": 390, "height": 844})
            page.set_default_timeout(8000)
            await page.route("**/*", bridge)

            async def open_company():
                await page.goto(ORIGIN + "/companies")
                await enter_company(page, "Settings")

            await open_company()
            await page.get_by_text("Report or check status").click()
            reviewer = page.get_by_label("Independent reviewer")
            option = reviewer.locator("option").filter(has_text="Security")
            await reviewer.select_option(await option.get_attribute("value"))
            await page.get_by_label("What happened?").fill("Fictional report")
            await page.get_by_label("I confirm this reviewer", exact=False).check()
            await page.get_by_text("Submit confidential report").click()
            await expect(
                page.get_by_text("Report received.", exact=False)
            ).to_be_visible()
            assert await route_one(account[2])
            actor = "security"
            await open_company()
            await page.get_by_text("Reviewer inbox").click()
            await page.get_by_text("Awaiting human review", exact=False).click()
            await expect(page.get_by_text("Fictional report")).to_be_visible()
            await page.get_by_text("Acknowledge receipt").click()
            await expect(
                page.get_by_text("Receipt acknowledged.", exact=False)
            ).to_be_visible()
            assert await page.evaluate(
                "document.documentElement.scrollWidth<=innerWidth"
            )
        finally:
            await browser.close()


async def test_agent_activity(
    reports, schedule_api, account, attendance_api, monkeypatch, companies
):
    call, _, _ = reports

    async def brief(role, **fields):
        return await schedule_api(role, "briefing", "agent-activity", **fields)

    for role in ("manager", "self", "security", "weak"):
        assert (await brief(role)).status_code == 403
    assert (await brief("hr", organisation_id=str(companies[1]))).status_code == 403
    assert (await brief("hr", reviewer="other")).status_code == 400
    assert "reports" not in (await brief("hr")).json()
    monkeypatch.setattr(
        attendance_api._transport.app.state,
        "case_key",
        SecretStr(secrets.token_hex(32)),
        raising=False,
    )
    reviewers = (await call("self", "options")).json()["reviewers"]
    hr = next(r["id"] for r in reviewers if r["role"] == "hr")
    other = next(r["id"] for r in reviewers if r["role"] == "admin")

    async def submit(target):
        return (
            await call(
                "self",
                "submit",
                reviewer=target,
                urgent=True,
                message="fictional private details",
                independent=True,
            )
        ).json()

    ticket = await submit(hr)
    await submit(other)
    assert (await brief("hr")).json()["reports"] == {"priority": 0, "routine": 0}
    assert await route_one(account[2])
    assert await route_one(account[2])
    response = await brief("hr")
    assert response.headers["cache-control"] == "no-store"
    assert set(response.json()) == {"as_of", "contracts", "reports"}
    assert response.json()["reports"] == {"priority": 1, "routine": 0}
    assert "reports" not in (await brief("owner")).json()
    assert (
        "reports"
        not in (await brief("owner", organisation_id=str(companies[1]))).json()
    )
    assert (await call("hr", "ack", **ticket)).status_code == 403
    assert (await call("hr", "read", **ticket)).status_code == 200
    assert (await call("hr", "ack", **ticket)).status_code == 200
    assert (await brief("hr")).json()["reports"] == {"priority": 0, "routine": 0}
