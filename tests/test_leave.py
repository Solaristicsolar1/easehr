import asyncio
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

from easehr.modules.authentication.sessions import COOKIE

pytestmark = pytest.mark.anyio
YEAR = datetime.now(UTC).year + 1
JAN = date(YEAR, 1, 1)
MONDAY = JAN + timedelta(days=7 - JAN.weekday())


def day(offset):
    return (MONDAY + timedelta(days=offset)).isoformat()


POLICY = {
    "annual": 4,
    "sick": 2,
    "parental": 30,
    "weekdays": [1, 2, 3, 4, 5],
    "holidays": [day(1)],
    "version": 0,
}
APPLICATION = {"category": "annual", "starts": day(0), "ends": day(6), "version": 1}


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def leave(client, workforce, companies, account):
    change, manager, job, _, tokens = workforce
    org = companies[0]
    assert (
        await change("hr", "assign", position_id=job, manager_id=manager, version=1)
    ).status_code == 200

    async def post(actor, action="list", **kw):
        data = {"action": action, "organisation_id": str(org), "year": YEAR, **kw}
        return await client.post(
            "/leave", json=data, headers={"cookie": f"{COOKIE}={tokens[actor]}"}
        )

    try:
        yield post
    finally:
        async with account[1].begin() as db:
            await db.execute(
                text("DELETE FROM partial_leave_requests WHERE organisation_id=:org"),
                {"org": org},
            )
            await db.execute(
                text("DELETE FROM leave_requests WHERE organisation_id=:org"),
                {"org": org},
            )
            await db.execute(
                text("DELETE FROM leave_policies WHERE organisation_id=:org"),
                {"org": org},
            )


async def configure(post):
    result = await post("owner", "configure", **POLICY)
    assert result.status_code == 200 and result.json() == {"version": 1}


async def test_leave_calendar_and_decision(leave, companies, account):
    assert (await leave("self", "submit", **APPLICATION)).status_code == 403
    await configure(leave)
    result = await leave("self", "submit", **APPLICATION)
    assert result.status_code == 200
    ticket = result.json()["id"]
    assert result.json()["days"] == 4
    assert (await leave("self")).json()["balances"]["annual"] == {
        "allowance": 4,
        "pending": 4,
        "approved": 0,
        "available": 0,
    }
    review = (await leave("manager")).json()
    assert review["balances"] is None and "category" not in review["requests"][0]
    assert (await leave("owner")).json()["requests"] == []
    for actor in ("self", "hr", "owner", "security"):
        assert (await leave(actor, "approve", request_id=ticket)).status_code == 403
    assert (
        await leave(
            "manager", "approve", request_id=ticket, organisation_id=str(companies[1])
        )
    ).status_code == 403
    assert (await leave("manager", "approve", request_id=ticket)).status_code == 200
    assert (await leave("manager", "reject", request_id=ticket)).status_code == 403
    assert (await leave("self", "withdraw", request_id=ticket)).status_code == 403
    own = (await leave("self")).json()
    assert (
        own["balances"]["annual"]["approved"] == 4
        and own["balances"]["annual"]["pending"] == 0
    )
    assert own["requests"][0]["closed_at"] and own["requests"][0]["state"] == "approved"
    async with account[1].begin() as db:
        assert await db.scalar(
            text("SELECT decided_by<>requester FROM leave_requests WHERE id=:id"),
            {"id": ticket},
        )


async def test_leave_reservations(leave):
    await configure(leave)
    responses = await asyncio.gather(
        *(leave("self", "submit", **APPLICATION) for _ in range(2))
    )
    assert sorted(r.status_code for r in responses) == [200, 403]
    ticket = next(r.json()["id"] for r in responses if r.status_code == 200)
    for change in ({"starts": day(7), "ends": day(7)}, {"category": "parental"}):
        assert (
            await leave("self", "submit", **{**APPLICATION, **change})
        ).status_code == 403
    assert (await leave("manager", "reject", request_id=ticket)).status_code == 200
    sick = {**APPLICATION, "category": "sick", "ends": day(2)}
    ticket = (await leave("self", "submit", **sick)).json()["id"]
    assert (await leave("self")).json()["balances"]["sick"]["available"] == 0
    assert (await leave("self", "withdraw", request_id=ticket)).status_code == 200
    assert (await leave("manager", "approve", request_id=ticket)).status_code == 403
    assert (await leave("self")).json()["balances"]["sick"]["available"] == 2
    assert (
        await leave("self", "submit", **{**APPLICATION, "category": "parental"})
    ).status_code == 200


async def test_leave_policy(leave, account, mfa):
    for actor in ("weak", "hr", "self", "manager", "security"):
        assert (await leave(actor, "configure", **POLICY)).status_code == 403
    for change in (
        {"weekdays": [1, 1]},
        {"holidays": [day(1), day(1)]},
        {"holidays": [str(date(YEAR + 1, 1, 1))]},
    ):
        assert (
            await leave("owner", "configure", **{**POLICY, **change})
        ).status_code == 403
    await configure(leave)
    assert (await leave("owner", "configure", **POLICY)).status_code == 403
    assert (await leave("self", "submit", **APPLICATION, days=1)).status_code == 400
    for change in (
        {"starts": day(1), "ends": day(1)},
        {"starts": day(5)},
        {"starts": day(8)},
        {"ends": str(date(YEAR + 1, 1, 1))},
    ):
        assert (
            await leave("self", "submit", **{**APPLICATION, **change})
        ).status_code == 403
    assert (await leave("self", "submit", **APPLICATION)).status_code == 200
    assert (
        await leave("owner", "configure", **{**POLICY, "version": 1, "annual": 3})
    ).status_code == 403
    assert (
        await leave(
            "owner",
            "configure",
            **{**POLICY, "version": 1, "annual": 6, "weekdays": [6]},
        )
    ).status_code == 200
    assert (await leave("self")).json()["balances"]["annual"]["available"] == 2
    newer = {**APPLICATION, "starts": day(12), "ends": day(12)}
    assert (await leave("self", "submit", **newer)).status_code == 403
    assert (await leave("self", "submit", **{**newer, "version": 2})).json()[
        "days"
    ] == 1
    for factory in (*account[2:], mfa[0].sessions):
        async with factory.begin() as db:
            for table in ("leave_policies", "leave_requests"):
                assert not await db.scalar(
                    text(
                        "SELECT has_table_privilege(current_user,CAST(:table AS text),'SELECT,UPDATE,DELETE,INSERT,TRUNCATE')"
                    ),
                    {"table": table},
                )


@pytest.mark.parametrize("stop", ["reassign", "suspend"])
async def test_leave_access_change(leave, workforce, stop):
    await configure(leave)
    ticket = (await leave("self", "submit", **APPLICATION)).json()["id"]
    change, manager, job, *_ = workforce
    if stop == "reassign":
        assert (
            await change("hr", "assign", version=2, position_id=job, manager_id=None)
        ).status_code == 200
        assert (await leave("self", "submit", **APPLICATION)).status_code == 403
        assert (
            await change("hr", "assign", version=3, position_id=job, manager_id=manager)
        ).status_code == 200
        assert (await leave("self")).json()["requests"][0]["state"] == "cancelled"
    else:
        assert (await change("hr", "suspend", version=2)).status_code == 200
        assert (await leave("self")).status_code == 403
    assert (await leave("manager", "approve", request_id=ticket)).status_code == 403
    assert (
        await leave("manager", "approve", request_id=str(uuid4()))
    ).status_code == 403


async def test_leave_browser(leave, client, workforce, companies):
    import shutil

    from playwright.async_api import async_playwright

    from easehr.modules.authentication.login import ORIGIN

    tokens = workforce[-1]
    async with async_playwright() as runner:
        browser = await runner.chromium.launch(
            executable_path=shutil.which("google-chrome") or shutil.which("chromium")
        )
        try:

            async def open_calendar(actor):
                page = await browser.new_page(viewport={"width": 390, "height": 800})
                page.set_default_timeout(8000)

                async def serve(route):
                    request = route.request
                    headers = await request.all_headers()
                    headers["cookie"] = f"{COOKIE}={tokens[actor]}"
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
                await page.goto(ORIGIN + "/leave")
                ready = page.locator("#workspace:not([inert]) #content:not([hidden])")
                await ready.wait_for()
                await page.select_option("#company", str(companies[0]))
                await ready.wait_for()
                await page.select_option("#year", str(YEAR))
                await ready.wait_for()
                assert await page.evaluate(
                    "document.documentElement.scrollWidth<=innerWidth"
                )
                return page

            owner = await open_calendar("owner")
            for kind in ("annual", "sick", "parental"):
                await owner.fill("#" + kind, str(POLICY[kind]))
            await owner.fill("#holidays", day(1))
            await owner.click("#policy button")
            await owner.get_by_text("Policy saved.", exact=True).wait_for()
            employee = await open_calendar("self")
            await employee.fill("#starts", day(0))
            await employee.fill("#ends", day(6))
            await employee.get_by_text("4 working day(s)", exact=False).wait_for()
            await employee.click("#apply button")
            await employee.get_by_text("Annual · Pending").wait_for()
            manager = await open_calendar("manager")
            assert "Annual" not in await manager.locator("#history").inner_text()
            await manager.get_by_role("button", name="Approve").click()
            await manager.get_by_text("Decision saved.").wait_for()
            await employee.click("#reload")
            await employee.get_by_text("Annual · Approved").wait_for()
            assert "4 approved" in await employee.locator("#balances").inner_text()
        finally:
            await browser.close()


async def test_leave_competing_decisions(leave):
    await configure(leave)
    ticket = (await leave("self", "submit", **APPLICATION)).json()["id"]
    approve, withdraw = await asyncio.gather(
        leave("manager", "approve", request_id=ticket),
        leave("self", "withdraw", request_id=ticket),
    )
    assert sorted([approve.status_code, withdraw.status_code]) == [200, 403]
    result = (await leave("self")).json()
    approved = approve.status_code == 200
    assert result["requests"][0]["state"] == ("approved" if approved else "withdrawn")
    assert result["balances"]["annual"]["available"] == (0 if approved else 4)


async def test_leave_stale_or_weak_manager(leave, workforce, companies, account, mfa):
    from easehr.modules.authentication.sessions import issue

    await configure(leave)
    ticket = (await leave("self", "submit", **APPLICATION)).json()["id"]
    async with account[1].begin() as db:
        uid = await db.scalar(
            text(
                "SELECT user_id FROM memberships WHERE organisation_id=:org AND role='manager'"
            ),
            {"org": companies[0]},
        )
        await db.execute(
            text(
                "UPDATE login_sessions SET created_at=now()-interval '6 minutes' WHERE user_id=:uid"
            ),
            {"uid": uid},
        )
    async with mfa[0].sessions.begin() as db:
        workforce[-1]["legacy"] = (
            await issue(db, uid, "passkey", "", "")
        ).secret.get_secret_value()
    for token in ("manager", "legacy"):
        assert (await leave(token)).status_code == 403
        assert (await leave(token, "approve", request_id=ticket)).status_code == 403
    assert (await leave("self")).json()["requests"][0]["state"] == "pending"


async def test_company_dashboard_respects_leave_permissions(
    leave, workforce, mfa, companies, account
):
    import os
    import runpy
    import shutil
    from pathlib import Path

    import httpx
    from playwright.async_api import async_playwright, expect

    from easehr.modules.authentication.login import ORIGIN

    if os.getenv("EASEHR_TEST_WEB") != "1":
        pytest.skip("requires npm run build")
    await configure(leave)
    assert (await leave("self", "submit", **APPLICATION)).status_code == 200
    path = Path(__file__).resolve().parents[1] / "scripts/serve_accounts.py"
    app = runpy.run_path(str(path))["app"]
    app.state.service = mfa[0]
    endpoint = "/api/v1/companies/leave-summary"
    body = {"organisation_id": str(companies[0]), "year": YEAR}
    tokens = workforce[-1]

    async with (
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=ORIGIN
        ) as api,
        async_playwright() as runner,
    ):

        async def authorised(actor):
            headers = {"origin": ORIGIN, "cookie": f"{COOKIE}={tokens[actor]}"}
            response = await api.post("/api/v1/auth/sessions", headers=headers, json={})
            sessions = response.json()["sessions"]
            return {
                **headers,
                "x-easehr-session": next(
                    row["id"] for row in sessions if row["current"]
                ),
            }

        employee = await authorised("self")
        manager = await authorised("manager")
        owner = await authorised("owner")
        weak = await authorised("weak")
        hr = await authorised("hr")
        for headers in (weak, hr):
            assert (
                await api.post(endpoint, headers=headers, json=body)
            ).status_code == 403
        assert (
            await api.post(
                endpoint,
                headers=manager,
                json={**body, "organisation_id": str(companies[1])},
            )
        ).status_code == 403
        assert (
            await api.post(
                endpoint, headers=owner, json={**body, "action": "configure"}
            )
        ).status_code == 400
        summary = (await api.post(endpoint, headers=employee, json=body)).json()
        assert summary["annual_available"] == 0
        assert summary["requests"][0]["state"] == "pending"
        review = (await api.post(endpoint, headers=manager, json=body)).json()
        assert review["annual_available"] is None
        assert set(review["requests"][0]) == {
            "employee",
            "starts",
            "ends",
            "days",
            "state",
        }
        policy = (await api.post(endpoint, headers=owner, json=body)).json()
        assert policy["policy_version"] == 1 and policy["requests"] == []

        browser = await runner.chromium.launch(
            executable_path=shutil.which("google-chrome") or shutil.which("chromium")
        )
        page = await browser.new_page(viewport={"width": 360, "height": 780})
        await page.emulate_media(color_scheme="dark")
        errors = []
        page.on("pageerror", lambda error: errors.append(type(error).__name__))
        actor = "manager"

        async def bridge(route):
            request = route.request
            assert request.url.startswith(ORIGIN + "/")
            response = await api.request(
                request.method,
                request.url,
                headers={
                    **await request.all_headers(),
                    "cookie": f"{COOKIE}={tokens[actor]}",
                },
                content=request.post_data_buffer,
            )
            await route.fulfill(
                status=response.status_code,
                headers=dict(response.headers),
                body=response.content,
            )

        try:
            await page.route("**/*", bridge)
            await page.goto(ORIGIN + "/companies")
            await page.get_by_role("button", name="Green Farm", exact=False).click()
            await page.get_by_label("Year").select_option(str(YEAR))
            await expect(
                page.get_by_role("list", name="Leave requests")
            ).to_contain_text("pending")
            assert await page.evaluate(
                "document.documentElement.scrollWidth<=innerWidth"
            )
            await page.get_by_role("link", name="Review team requests").click()
            await expect(page.get_by_label("Calendar year")).to_have_value(str(YEAR))
            await expect(
                page.get_by_role("combobox", name="Company", exact=True)
            ).to_be_disabled()
            page.on("dialog", lambda dialog: dialog.accept())
            await page.get_by_role("button", name="Approve", exact=True).click()
            await expect(page.get_by_text("Decision saved.")).to_be_visible()
            await page.get_by_role("link", name="Back to companies").click()
            await page.get_by_role("button", name="Green Farm", exact=False).click()
            await expect(
                page.get_by_role("link", name="Review team requests")
            ).to_be_visible()
            actor = "self"
            await page.get_by_label("Year").select_option(str(YEAR))
            await expect(page.get_by_role("heading", level=1)).to_have_text(
                "Check your session"
            )
            await expect(page.get_by_role("list", name="Leave requests")).to_have_count(
                0
            )
            await page.reload()
            await page.get_by_role("button", name="Green Farm", exact=False).click()
            await page.get_by_role("button", name="Ada", exact=False).click()
            await expect(
                page.get_by_role("heading", name="Ada · Agreement history")
            ).to_be_visible()
            await expect(page.get_by_text("No agreement recorded yet.")).to_be_visible()
            assert not errors
        finally:
            await browser.close()


async def test_deadline_follows_request(leave, account, mfa):
    from easehr.modules.organisations.deadlines import process_one

    await configure(leave)
    ticket = (await leave("self", "submit", **APPLICATION)).json()["id"]
    assert not await process_one(account[2])
    lookup = text(
        "SELECT due_on,outcome,completed_at FROM leave_events WHERE request_id=:id"
    )
    async with account[1].begin() as db:
        event = (await db.execute(lookup, {"id": ticket})).one()
        assert event.due_on == MONDAY + timedelta(days=1)
        assert event.outcome is None and event.completed_at is None
    assert (await leave("manager", "approve", request_id=ticket)).status_code == 200
    async with account[1].begin() as db:
        event = (await db.execute(lookup, {"id": ticket})).one()
        assert event.outcome == "superseded" and event.completed_at
    for factory in (*account[2:], mfa[0].sessions):
        async with factory.begin() as db:
            assert not await db.scalar(
                text(
                    "SELECT has_table_privilege(current_user,'leave_events','SELECT,INSERT,UPDATE,DELETE,TRUNCATE')"
                )
            )
            assert await db.scalar(
                text(
                    "SELECT has_function_privilege(current_user,'public.process_leave_deadline()','EXECUTE')"
                )
            ) == (factory is account[2])


async def test_deadline_rollback_restart_and_competing_workers(leave, account):
    from easehr.modules.organisations.deadlines import process_one

    await configure(leave)
    ticket = (await leave("self", "submit", **APPLICATION)).json()["id"]
    # Use an earlier policy year so this works even on January 1.
    previous = YEAR - 2
    params = {"source": ticket, "year": previous, "id": uuid4()}
    insert = text("""
        INSERT INTO leave_requests(id,organisation_id,member_id,manager_id,year,version,
            category,starts,ends,days,state,requester)
        SELECT :id,organisation_id,member_id,manager_id,:year,version,category,
            make_date(:year,1,1),make_date(:year,1,1),1,'pending',requester
        FROM leave_requests WHERE id=:source
    """)
    async with account[1].begin() as db:
        await db.execute(
            text("""
            INSERT INTO leave_policies(organisation_id,year,version,annual,sick,parental,weekdays,holidays,author)
            SELECT organisation_id,:year,version,annual,sick,parental,weekdays,'{}',requester
            FROM leave_requests JOIN leave_policies USING (organisation_id,year,version)
            WHERE id=:source
        """),
            params,
        )
        savepoint = await db.begin_nested()
        await db.execute(insert, params)
        await savepoint.rollback()
        assert not await db.scalar(
            text("SELECT EXISTS(SELECT FROM leave_events WHERE request_id=:id)"), params
        )
        await db.execute(insert, params)
    runtime = account[2]
    async with runtime() as interrupted:
        assert await interrupted.scalar(text("SELECT public.process_leave_deadline()"))
        assert not await process_one(runtime)
        await interrupted.rollback()
    results = await asyncio.gather(process_one(runtime), process_one(runtime))
    assert sorted(results) == [False, True]
    assert not await process_one(runtime)
    async with account[1].begin() as db:
        row = (
            await db.execute(
                text("""
            SELECT state,decided_by,outcome,closed_at,completed_at FROM leave_requests r
            JOIN leave_events e ON e.request_id=r.id WHERE r.id=:id
        """),
                params,
            )
        ).one()
        assert row.state == row.outcome == "expired"
        assert row.decided_by is None and row.closed_at and row.completed_at


async def test_schedule_leave_conflict(leave, locations, schedule_api, companies):
    await configure(leave)
    base = {"member_id": str(companies[-1]), "first": day(0)}
    epoch = (await schedule_api("hr", **base)).json()["epoch"]
    shift = {
        **base,
        "epoch": epoch,
        "version": 0,
        "day": day(0),
        "start": "09:00",
        "end": "17:00",
        "kind": "remote",
        "zone": "UTC",
    }
    assert (await schedule_api("hr", "plan", **shift)).status_code == 200
    ticket = (await leave("self", "submit", **APPLICATION)).json()["id"]
    assert (await leave("manager", "approve", request_id=ticket)).status_code == 200
    view = (await schedule_api("self", first=day(0))).json()
    assert view["days"][0]["review"]
    assert "annual" not in str(view)
    shift.update(day=day(2))
    assert (await schedule_api("hr", "plan", **shift)).status_code == 403
    assert (await leave("self")).json()["balances"]["annual"]["approved"] == 4
    preview = (await schedule_api("hr", "preview", weeks=2, **shift)).json()
    assert preview["snapshot"] is None
    assert preview["rows"][0]["status"] == "Approved leave"
    shift.update(day=day(1))
    preview = (await schedule_api("hr", "preview", weeks=2, **shift)).json()
    assert preview["rows"][0]["status"] == "Skip holiday"
    assert view["holidays"] == [day(1)]


async def test_official_duty_leave_review(leave, locations, schedule_api, companies):
    await configure(leave)
    post = schedule_api
    member = str(companies[-1])
    base = {"member_id": member, "first": day(0)}
    epoch = (await post("hr", **base)).json()["epoch"]
    shift = {
        **base,
        "epoch": epoch,
        "version": 0,
        "day": day(0),
        "start": "09:00",
        "end": "17:00",
        "kind": "remote",
        "zone": "UTC",
    }
    assert (await post("hr", "plan", **shift)).status_code == 200
    proposal = {
        "first": day(0),
        "last": day(0),
        "start": "08:00",
        "end": "11:00",
        "kind": "training",
        "zone": "UTC",
        "arrangement": "offsite",
        "evidence": "register",
    }
    pending = await post("manager", "propose", "duties", member_id=member, **proposal)
    assert pending.status_code == 200, pending.text
    item = pending.json()["items"][0]
    assert item["source"] == "Manager"
    assert "duties" not in (await post("self", first=day(0))).json()["days"][0]
    assert (
        await post(
            "manager", "approve", "duties", member_id=member, ticket=item["ticket"]
        )
    ).status_code == 403
    assert (
        await post("hr", "approve", "duties", member_id=member, ticket=item["ticket"])
    ).status_code == 200
    before = (await post("self", first=day(0))).json()["days"][0]
    assert before["minutes"] == 480
    assert before["duties"] == [
        {
            "kind": "training",
            "arrangement": "offsite",
            "start": day(0) + " 09:00",
            "end": day(0) + " 11:00",
            "review": False,
        }
    ]
    other = await post(
        "self",
        "propose",
        "duties",
        **(proposal | {"start": "11:00", "end": "12:00", "kind": "errand"}),
    )
    ticket = other.json()["items"][0]["ticket"]
    request = (await leave("self", "submit", **APPLICATION)).json()["id"]
    assert (await leave("manager", "approve", request_id=request)).status_code == 200
    assert (
        await post("hr", "approve", "duties", member_id=member, ticket=ticket)
    ).status_code == 403
    after = (await post("self", first=day(0))).json()["days"][0]
    assert after["duties"][0]["review"]
    calendar = await post("manager", "view", "team-calendar", first=day(0))
    assert all(
        token not in calendar.text
        for token in ("annual", "training", "register", "errand", request, ticket)
    )
    blocks = calendar.json()["people"][0]["items"]
    assert all(b["kind"] == "leave" for b in blocks)
    assert [(b["start"], b["end"]) for b in blocks if b["review"]] == [
        ("08:00", "09:00"),
        ("09:00", "11:00"),
        ("11:00", "17:00"),
    ]
    assert (await leave("self")).json()["balances"]["annual"]["approved"] == 4
    result = (await post("self", "list", "duties")).json()
    assert all(row["review"] for row in result["items"])
    assert "annual" not in str(result)


async def test_partial_leave_balance_and_conflicts(
    leave, locations, schedule_api, companies
):
    await configure(leave)
    post = schedule_api
    base = {"member_id": str(companies[-1]), "first": day(0)}
    epoch = (await post("hr", **base)).json()["epoch"]
    shift = {
        **base,
        "epoch": epoch,
        "version": 0,
        "day": day(0),
        "start": "08:00",
        "end": "16:00",
        "kind": "remote",
        "zone": "UTC",
    }
    assert (await post("hr", "plan", **shift)).status_code == 200

    def request(role, action, **fields):
        return post(role, action, "partial-leave", year=YEAR, **fields)

    part = {
        "day": day(0),
        "first": day(0),
        "last": day(0),
        "start": "12:00",
        "end": "14:00",
        "zone": "UTC",
        "shift_version": 1,
        "policy_version": 1,
    }
    for role in ("manager", "owner", "hr", "weak"):
        assert (await request(role, "submit", **part)).status_code == 403
    for change in (
        {"start": "07:00"},
        {"start": "08:00", "end": "16:00"},
        {"shift_version": 2},
        {"policy_version": 2},
        {"organisation_id": str(companies[1])},
    ):
        assert (await request("self", "submit", **(part | change))).status_code == 403
    assert (await request("self", "submit", **part, minutes=1)).status_code == 400
    results = await asyncio.gather(
        *(request("self", "submit", **part) for _ in range(2))
    )
    assert sorted(r.status_code for r in results) == [200, 403]
    item = (await request("manager", "list")).json()["items"][0]
    ticket = item["ticket"]
    assert item["minutes"] == 120 and item["shift_minutes"] == 480
    assert (await leave("self")).json()["balances"]["annual"] == {
        "allowance": 4,
        "pending": 0.25,
        "available": 3.75,
        "approved": 0,
    }
    assert (await request("self", "approve", ticket=ticket)).status_code == 403
    assert (await leave("self", "submit", **APPLICATION)).status_code == 403
    assert (
        await leave(
            "self", "submit", **(APPLICATION | {"starts": day(7), "ends": day(10)})
        )
    ).status_code == 403
    assert (
        await leave("owner", "configure", **(POLICY | {"annual": 0, "version": 1}))
    ).status_code == 403
    assert (await post("hr", "plan", **(shift | {"version": 1}))).status_code == 403
    assert (await request("manager", "approve", ticket=ticket)).json()["items"][0][
        "state"
    ] == "approved"
    assert (await request("manager", "approve", ticket=ticket)).status_code == 403
    assert (await leave("self")).json()["balances"]["annual"] == {
        "allowance": 4,
        "pending": 0,
        "available": 3.75,
        "approved": 0.25,
    }
    row = (await post("self", first=day(0))).json()["days"][0]
    calendar = await post("manager", "view", "team-calendar", first=day(0))
    assert calendar.json()["people"][0]["items"] == [
        {"day": day(0), "start": start, "end": end, "kind": kind, "review": False}
        for start, end, kind in [
            ("08:00", "12:00", "remote"),
            ("12:00", "14:00", "leave"),
            ("14:00", "16:00", "remote"),
        ]
    ]
    assert row["time_off"] == [
        {"start": day(0) + " 12:00", "end": day(0) + " 14:00", "minutes": 120}
    ]
    assert not row["review"]
    duty = {
        "kind": "errand",
        "arrangement": "offsite",
        "evidence": "manager",
        "first": day(0),
        "last": day(0),
        "start": "13:00",
        "end": "15:00",
        "zone": "UTC",
    }
    assert (await post("self", "propose", "duties", **duty)).status_code == 403
    duty.update(start="14:00")
    assert (await post("self", "propose", "duties", **duty)).status_code == 200
    assert (
        await request("self", "submit", **(part | {"start": "14:00", "end": "15:00"}))
    ).status_code == 403
    for actor, decision in (("self", "withdraw"), ("manager", "reject")):
        result = await request(
            "self", "submit", **(part | {"start": "11:00", "end": "12:00"})
        )
        ticket = result.json()["items"][0]["ticket"]
        assert (await request(actor, decision, ticket=ticket)).status_code == 200
        assert (await leave("self")).json()["balances"]["annual"]["available"] == 3.75


async def test_partial_overnight(leave, locations, schedule_api, companies):
    await configure(leave)
    post = schedule_api
    base = {"member_id": str(companies[-1]), "first": day(2)}
    epoch = (await post("hr", **base)).json()["epoch"]
    shift = {
        **base,
        "epoch": epoch,
        "version": 0,
        "day": day(2),
        "start": "22:00",
        "end": "02:00",
        "kind": "remote",
        "zone": "UTC",
    }
    assert (await post("hr", "plan", **shift)).status_code == 200
    part = {
        "year": YEAR,
        "day": day(2),
        "first": day(2),
        "last": day(3),
        "start": "23:00",
        "end": "01:00",
        "zone": "UTC",
        "shift_version": 1,
        "policy_version": 1,
    }
    item = (await post("self", "submit", "partial-leave", **part)).json()["items"][0]
    assert (await leave("self")).json()["balances"]["annual"]["pending"] == 0.5
    assert (
        await post("hr", "holiday", day=day(3), version=0, closed=True)
    ).status_code == 200
    assert (
        await post(
            "manager", "approve", "partial-leave", year=YEAR, ticket=item["ticket"]
        )
    ).status_code == 403


async def test_policy_library_leave_reminders(
    locations, leave, policy_library, companies, account, workforce
):
    call, enable, _ = policy_library
    await enable()
    item = (
        await call(
            "hr", "submit", version=1, content={"title": "Gate", "body": "Close it."}
        )
    ).json()["items"][0]
    ref = {k: item[k] for k in ("policy_id", "file_id", "version")}
    assert (await call("owner", "approve", **ref)).status_code == 200

    async def check(paused):
        assert (await call("self", "reminders")).json() == {
            "pending": 0 if paused else 1
        }
        report = (await call("hr", "receipts", **ref)).json()["people"][0]
        assert report["paused"] is paused and "category" not in report
        listing = (await call("self")).json()
        assert listing["paused"] is paused and len(listing["items"]) == 1

    await check(False)
    params = {
        "org": companies[0],
        "worker": companies[3],
        "manager": workforce[1],
        "actor": account[0],
    }

    async def run(sql):
        async with account[1].begin() as db:
            await db.execute(text(sql), params)

    await run("""INSERT INTO leave_policies(organisation_id,year,version,annual,sick,parental,weekdays,holidays,author)
        VALUES(:org,extract(year FROM current_date),1,20,5,10,ARRAY[1,2,3,4,5],'{}',:actor)""")
    await run("""INSERT INTO leave_requests(organisation_id,member_id,manager_id,year,version,category,starts,ends,days,state,requester,decided_by,closed_at)
        VALUES(:org,:worker,:manager,extract(year FROM current_date),1,'annual',current_date,current_date,1,'approved',:actor,gen_random_uuid(),now())""")
    await check(True)
    await run("UPDATE leave_requests SET state='cancelled' WHERE organisation_id=:org")
    await check(False)
    await run("""INSERT INTO schedule_events(organisation_id,member_id,day,version,epoch,kind,zone,begins,finishes,actor)
        SELECT :org,:worker,current_date,1,site_epoch,'remote','UTC',now()-interval '2 hours',now()+interval '6 hours',:actor FROM memberships WHERE id=:worker""")
    await run("""INSERT INTO partial_leave_requests(organisation_id,member_id,manager_id,day,year,shift_version,policy_version,begins,finishes,minutes,shift_minutes,requester,state,decided_by,closed_at)
        VALUES(:org,:worker,:manager,current_date,extract(year FROM current_date),1,1,now()-interval '1 hour',now()+interval '1 hour',120,480,:actor,'approved',gen_random_uuid(),now())""")
    await check(True)
    await run(
        """UPDATE partial_leave_requests SET begins=now()-interval '2 hours',finishes=now() WHERE organisation_id=:org"""
    )
    await check(False)
