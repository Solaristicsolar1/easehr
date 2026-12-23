import asyncio
from uuid import uuid4

import pytest
from sqlalchemy import text

from easehr.modules.authentication.sessions import COOKIE

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def site(code, parent=None, **changes):
    return {
        "code": code,
        "name": "Ikeja Office",
        "kind": "branch",
        "zone": "Africa/Lagos",
        "address": "Demo Street",
        "parent_code": parent,
        **changes,
    }


async def test_location_tree(locations, companies):
    post = locations
    blue = str(companies[1])
    assert (await post()).json() == {"locations": []}
    assert (
        await post("create", **site("NG", name="Nigeria", kind="country"))
    ).status_code == 200
    assert (await post("create", **site("NG"))).status_code == 403
    assert (
        await post("create", **site("LAG", "NG"), organisation_id=blue)
    ).status_code == 403
    assert (
        await post("create", **site("NG", name="Different"), organisation_id=blue)
    ).status_code == 200
    assert (await post("create", **site("LAG", "NG", kind="region"))).status_code == 200
    assert (await post("create", **site("IKJ", "LAG"))).status_code == 200
    assert (await post("edit", **site("NG", "IKJ"), version=1)).status_code == 403
    assert (await post("edit", **site("LAG", "LAG"), version=1)).status_code == 403
    assert (await post("close", code="LAG", version=1)).status_code == 403
    assert [
        r["code"] for r in (await post(children_only=True)).json()["locations"]
    ] == ["NG"]
    assert [
        r["code"]
        for r in (await post(children_only=True, parent_code="LAG")).json()["locations"]
    ] == ["IKJ"]
    assert (await post(search="nigeria")).json()["locations"][0]["code"] == "NG"
    assert (await post("history", code="NG", organisation_id=blue)).json()["events"][0][
        "snapshot"
    ]["name"] == "Different"
    assert (await post("close", code="IKJ", version=1)).status_code == 200
    assert (await post("close", code="LAG", version=1)).status_code == 200
    assert (await post("create", **site("NEW", "LAG"))).status_code == 403
    assert (await post("reopen", code="IKJ", version=2)).status_code == 403
    assert (await post("reopen", code="LAG", version=2)).status_code == 200
    assert (await post("reopen", code="IKJ", version=2)).status_code == 200
    assert (await post("edit", **site("IKJ", "NG"), version=3)).status_code == 200
    events = (await post("history", code="IKJ")).json()["events"]
    assert [e["action"] for e in events] == ["edit", "reopen", "close", "create"]
    assert (
        events[0]["snapshot"]["parent_code"] == "NG"
        and events[-1]["snapshot"]["parent_code"] == "LAG"
    )


async def test_location_locking(locations):
    post = locations
    for code in ["A", "B"]:
        assert (await post("create", **site(code))).status_code == 200
    edits = await asyncio.gather(
        post("edit", **site("A", "B"), version=1),
        post("edit", **site("B", "A"), version=1),
    )
    assert sorted(e.status_code for e in edits) == [200, 403]
    current = (await post()).json()["locations"][0]
    edits = await asyncio.gather(
        *(
            post("edit", **site("A", name=name), version=current["version"])
            for name in ("North", "South")
        )
    )
    assert sorted(e.status_code for e in edits) == [200, 403]


async def test_location_permissions(locations, account, companies, mfa):
    post = locations
    assert (await post("create", **site("A"))).status_code == 200
    for actor in ("weak", "manager", "hr", "security", "self"):
        assert (await post(actor=actor)).status_code == 403
        assert (await post("history", actor=actor, code="A")).status_code == 403
        assert (
            await post("close", actor=actor, code="A", version=1)
        ).status_code == 403
    assert (await post(organisation_id=str(uuid4()))).status_code == 403
    for change in (
        {"zone": "Invalid/Here"},
        {"name": "  "},
        {"code": "a/b"},
        {"active": True},
        {"name": "Bad\u202ename"},
        {"role": "root_owner"},
    ):
        assert (await post("create", **{**site("NEW"), **change})).status_code == 400
    for factory in (*account[2:], mfa[0].sessions):
        async with factory.begin() as db:
            for table in ("locations", "location_events"):
                assert not await db.scalar(
                    text(
                        "SELECT has_table_privilege(current_user,CAST(:t AS text),'SELECT,INSERT,DELETE,UPDATE,TRUNCATE')"
                    ),
                    {"t": table},
                )
            assert await db.scalar(
                text(
                    "SELECT has_function_privilege(current_user,'public.manage_locations(uuid,uuid,text,jsonb)','EXECUTE')"
                )
            ) is (factory is mfa[0].sessions)
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE memberships SET suspended=true WHERE organisation_id=:org AND role='root_owner'"
            ),
            {"org": companies[0]},
        )
    assert (await post()).status_code == 403


async def test_location_paging(locations, account, companies):
    async with account[1].begin() as db:
        await db.execute(
            text("""
            INSERT INTO locations(organisation_id,code,name,kind,zone,address)
            SELECT :org,'B-'||n,'Branch '||n,'branch','UTC','' FROM generate_series(1,524) n
        """),
            {"org": companies[0]},
        )
    codes = []
    for _ in range(11):
        rows = (await locations(after=codes[-1] if codes else None)).json()["locations"]
        assert 0 < len(rows) <= 50
        codes.extend(r["code"] for r in rows)
    assert len(set(codes)) == 524
    assert (await locations(search="b-524")).json()["locations"][0][
        "name"
    ] == "Branch 524"


async def test_location_browser(locations, client, workforce, companies):
    import shutil

    from playwright.async_api import async_playwright

    from easehr.modules.authentication.passkeys import ORIGIN

    async with async_playwright() as runner:
        browser = await runner.chromium.launch(
            executable_path=shutil.which("google-chrome") or shutil.which("chromium")
        )
        try:
            page = await browser.new_page(viewport={"width": 390, "height": 800})
            page.set_default_timeout(10000)

            async def serve(route):
                request = route.request
                headers = await request.all_headers()
                headers["cookie"] = f"{COOKIE}={workforce[-1]['owner']}"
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
            await page.goto(ORIGIN + "/locations")
            await page.locator("#panel").wait_for()
            await page.select_option("#company", str(companies[0]))
            await page.click("#new")
            await page.fill("#code", "lag")
            await page.fill("#name", "Lagos")
            await page.fill("#zone", "Africa/Lagos")
            await page.select_option("#kind", "region")
            await page.click(
                "#details button[type=submit], #details button:not([type])"
            )
            await page.get_by_role("button", name="Add child").click()
            assert await page.input_value("#parent") == "LAG"
            await page.fill("#code", "IKJ")
            await page.fill("#name", "<b>Ikeja</b>")
            await page.fill("#zone", "Africa/Lagos")
            await page.get_by_role("button", name="Save location").click()
            await page.get_by_text("<b>Ikeja</b> · IKJ", exact=True).wait_for()
            assert not await page.locator("#rows b").count()
            await page.click("#roots")
            await page.get_by_text("Lagos · LAG", exact=True).wait_for()
            await page.get_by_role("button", name="View children").click()
            await page.get_by_text("Under LAG", exact=True).wait_for()
            await page.get_by_role("button", name="Close", exact=True).click()
            await page.get_by_text("Closed", exact=True).wait_for()
            await page.get_by_role("button", name="History").click()
            await page.get_by_text("Version 2 · close", exact=False).wait_for()
            assert await page.evaluate(
                "document.documentElement.scrollWidth<=innerWidth"
            )
            await page.select_option("#company", str(companies[1]))
            await page.get_by_text("No locations here.").wait_for()
            assert "Ikeja" not in await page.locator("#rows").inner_text()
        finally:
            await browser.close()


async def test_location_stale_owner(locations, account, companies):
    async with account[1].begin() as db:
        await db.execute(
            text("""
            UPDATE login_sessions SET created_at=now()-interval '6 minutes'
            WHERE user_id=(SELECT user_id FROM memberships WHERE organisation_id=:org AND role='root_owner')
        """),
            {"org": companies[0]},
        )
    assert (await locations()).status_code == 403
    assert (await locations("create", **site("A"))).status_code == 403


async def test_location_owner_cannot_cross_companies(locations, companies, account):
    org, other, *_ = companies
    assert (await locations("create", **site("A"))).status_code == 200
    async with account[1].begin() as db:
        await db.execute(
            text("""
            INSERT INTO locations(organisation_id,code,name,kind,zone,address)
            VALUES(:org,'A','Private','branch','UTC','')
        """),
            {"org": other},
        )
        await db.execute(
            text(
                "UPDATE memberships SET role='employee' WHERE organisation_id=:org AND role='root_owner'"
            ),
            {"org": other},
        )
        await db.execute(
            text(
                "INSERT INTO memberships(organisation_id,user_id,role,display_name) VALUES(:org,:uid,'root_owner','Other owner')"
            ),
            {"org": other, "uid": account[0]},
        )
    assert (await locations(organisation_id=str(org))).status_code == 200
    assert (await locations(organisation_id=str(other))).status_code == 403
    assert (
        await locations("close", organisation_id=str(other), code="A", version=1)
    ).status_code == 403
    async with account[1].begin() as db:
        assert await db.scalar(
            text(
                "SELECT active FROM locations WHERE organisation_id=:org AND code='A'"
            ),
            {"org": other},
        )


@pytest.fixture
async def attendance_api(mfa):
    import runpy
    from pathlib import Path

    import httpx

    from easehr.modules.authentication.passkeys import ORIGIN

    app = runpy.run_path(
        str(Path(__file__).resolve().parents[1] / "scripts/serve_accounts.py")
    )["app"]
    app.state.service = mfa[0]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url=ORIGIN,
        headers={"origin": ORIGIN},
    ) as api:
        yield api


async def test_attendance_boundaries(
    locations, workforce, companies, client, attendance_api
):
    org, blue, _, member = companies
    tokens = workforce[-1]
    sessions = {}

    async def post(role, action="view", **fields):
        cookie = {"cookie": f"{COOKIE}={tokens[role]}"}
        if role not in sessions:
            reply = await client.post("/sessions", json={}, headers=cookie)
            sessions[role] = next(
                row["id"] for row in reply.json()["sessions"] if row["current"]
            )
        return await attendance_api.post(
            "/api/v1/companies/attendance",
            json={"organisation_id": str(org), "action": action, **fields},
            headers={**cookie, "x-easehr-session": sessions[role]},
        )

    sessions["self"] = str(uuid4())
    assert (await post("self")).status_code == 401
    sessions.clear()
    assert (await post("self")).json() == {"version": 0, "mode": "off"}
    for role in ("manager", "security", "weak"):
        assert (await post(role)).status_code == 403
    for role in ("self", "hr", "weak"):
        assert (
            await post(role, "policy", version=0, choice="required")
        ).status_code == 403
    assert (await post("hr", organisation_id=str(blue))).status_code == 403
    assert (await post("self", member_id=workforce[1])).status_code == 403
    assert (
        await post("owner", "policy", version=True, choice="required")
    ).status_code == 400
    assert (await post("self", latitude=0)).status_code == 400
    assert (
        await post("owner", "policy", version=0, choice="optional")
    ).status_code == 200
    assert (
        await post("owner", "policy", version=0, choice="required")
    ).status_code == 403
    assert (await post("self")).json()["review"]
    assert (await locations("create", **site("NG", kind="country"))).status_code == 200
    assert (await locations("create", **site("LAG", "NG"))).status_code == 200
    assert (await post("hr", "site", site="NG")).status_code == 403
    assert (await post("hr", "site", site="LAG")).json() == {
        "code": "LAG",
        "name": "Ikeja Office",
        "version": 1,
    }
    assert (await post("self", "site", site="LAG")).status_code == 403
    fields = {"member_id": str(member), "version": 1, "revision": 0, "choice": "hybrid"}
    assert (await post("hr", "assign", **fields)).status_code == 403
    fields.update(site="LAG", site_version=1)
    for role in ("self", "owner", "manager"):
        assert (await post(role, "assign", **fields)).status_code == 403
    for change in (
        {"member_id": workforce[1]},
        {"choice": "remote"},
        {"site_version": 2},
        {"site": "NG"},
        {"member_id": str(uuid4())},
    ):
        assert (await post("hr", "assign", **(fields | change))).status_code == 403
    assert (await post("hr", "assign", **fields)).status_code == 200
    assert (await post("hr", "assign", **fields)).status_code == 403
    assert (await post("self")).json() == {
        "version": 1,
        "mode": "optional",
        "revision": 1,
        "review": False,
        "arrangement": "hybrid",
        "site": "LAG",
    }
    assert (await locations("close", code="LAG", version=1)).status_code == 200
    assert (await post("self")).json()["review"]
    assert (await post("hr", "assign", **(fields | {"revision": 1}))).status_code == 403
    remote = {"member_id": str(member), "version": 1, "revision": 1, "choice": "remote"}
    assert (await post("hr", "assign", **remote)).json()["review"] is False
    assert (await post("owner", "policy", version=1, choice="off")).status_code == 200
    assert (await post("self")).json() == {"version": 2, "mode": "off"}
    remote.update(version=2, revision=2)
    assert (await post("hr", "assign", **remote)).status_code == 403
    assert (
        await post("owner", "policy", version=2, choice="required")
    ).status_code == 200
    assert (await post("self")).json()["review"]
    assert (await post("hr", "assign", **remote)).status_code == 403


async def test_location_groups(
    locations, workforce, companies, account, client, attendance_api
):
    org, blue, *_ = companies

    async def post(action, actor="owner", **fields):
        cookie = {"cookie": f"{COOKIE}={workforce[-1][actor]}"}
        sessions = (await client.post("/sessions", headers=cookie, json={})).json()[
            "sessions"
        ]
        sid = next(row["id"] for row in sessions if row["current"])
        return await attendance_api.post(
            "/api/v1/companies/location-groups",
            headers={**cookie, "x-easehr-session": sid},
            json={"organisation_id": str(org), "action": action, **fields},
        )

    assert (await locations("create", **site("A"))).status_code == 200
    assert (await locations("create", **site("B", kind="region"))).status_code == 200
    for role in ("hr", "self", "weak", "manager"):
        assert (await post("open", actor=role, group="WEST")).status_code == 403
    group = {"group": "WEST", "version": 0, "codes": ["A"]}
    bad = await post("preview", **(group | {"codes": ["A", "B", "X", "A"]}))
    assert [r["issue"] for r in bad.json()["rows"]] == [
        "Duplicate code",
        "Choose a physical site",
        "Unknown code",
        "Duplicate code",
    ]
    assert (
        await post("save", **(group | {"codes": ["A", "A"]}), versions=[1, 1])
    ).status_code == 403
    assert (await post("preview", **group, organisation_id=str(blue))).json()["rows"][
        0
    ]["issue"] == "Unknown code"
    assert (await post("preview", **group)).json()["rows"][0]["version"] == 1
    assert (await post("open", group="WEST")).json() == {"version": 0, "rows": []}
    assert (
        await locations("edit", **site("A", name="Renamed"), version=1)
    ).status_code == 200
    assert (await post("save", **group, versions=[1])).status_code == 403
    assert (await post("save", **group, versions=[2])).json()["version"] == 1
    assert (await post("save", **group, versions=[2])).status_code == 403
    assert (await post("open", group="WEST")).json()["rows"][0]["name"] == "Renamed"
    assert (await locations("close", code="A", version=2)).status_code == 200
    group["version"] = 1
    assert (await post("save", **group, versions=[3])).status_code == 403
    csv_text = 'code,name,kind,zone,parent_code\nC,"Lagos, West",branch,Africa/Lagos,B\nA,Used,branch,UTC,\nD,Dup,branch,UTC,\nD,Dup,branch,UTC,\nE,New,branch,UTC,A\nF,=SUM(),branch,UTC,\nG,New,branch,Bad,\nH,New,branch,UTC,H'
    assert (await post("import", actor="hr", csv_text=csv_text)).status_code == 403
    rows = (await post("import", csv_text=csv_text)).json()["rows"]
    assert rows[0] == {"code": "C", "name": "Lagos, West", "issue": None}
    assert [r["issue"] for r in rows[1:5]] == [
        "Code already in use",
        "Duplicate code",
        "Duplicate code",
        "Choose an existing active parent",
    ]
    assert all(row["issue"] for row in rows[5:])
    assert (await post("import", csv_text="bad")).status_code == 400
    assert (
        await post(
            "import",
            csv_text="code,name,kind,zone,parent_code\n" + "A,B,branch,UTC,\n" * 501,
        )
    ).status_code == 400
    async with account[1].begin() as db:
        assert (
            await db.scalar(
                text("SELECT count(*) FROM locations WHERE organisation_id=:org"),
                {"org": org},
            )
            == 2
        )
        assert (
            await db.scalar(
                text(
                    "SELECT count(*) FROM location_group_events WHERE organisation_id=:org"
                ),
                {"org": org},
            )
            == 1
        )


async def test_site_access(
    locations, workforce, companies, account, client, attendance_api
):
    from datetime import UTC, datetime, timedelta

    org, blue, _, member = companies
    manager = workforce[1]
    employee = str(member)
    today = datetime.now(UTC).date()
    last = (today + timedelta(days=10)).isoformat()
    sessions = {}

    async def post(role, action="list", **fields):
        cookie = {"cookie": f"{COOKIE}={workforce[-1][role]}"}
        if role not in sessions:
            reply = await client.post("/sessions", json={}, headers=cookie)
            sessions[role] = next(
                row["id"] for row in reply.json()["sessions"] if row["current"]
            )
        return await attendance_api.post(
            "/api/v1/companies/site-access",
            headers={**cookie, "x-easehr-session": sessions[role]},
            json={"organisation_id": str(org), "action": action, **fields},
        )

    async def check(role, target, code):
        result = await post(role, "check", member_id=target, site=code)
        assert result.status_code == 200, result.text
        return {
            "member_id": target,
            **{
                k: result.json()[k]
                for k in ("site", "version", "site_version", "epoch")
            },
        }

    for code in ("A", "B"):
        assert (await locations("create", **site(code))).status_code == 200
    for role in ("manager", "self", "weak", "security", "owner"):
        assert (
            await post(role, "check", member_id=employee, site="A")
        ).status_code == 403
    assert (await post("hr", "check", member_id=manager, site="A")).status_code == 403
    assert (
        await post("hr", "list", organisation_id=str(blue), member_id=employee)
    ).status_code == 403
    assert (await post("manager", member_id=employee)).status_code == 403
    async with account[1].begin() as db:
        await db.execute(
            text("UPDATE memberships SET manager_id=:manager WHERE id=:member"),
            {"manager": manager, "member": member},
        )
    a = await check("hr", employee, "A")
    for days in (-1, 365):
        assert (
            await post(
                "hr", "grant", **a, until=(today + timedelta(days=days)).isoformat()
            )
        ).status_code == 403
    assert (await post("self", "grant", **a, until=last)).status_code == 403
    assert (await post("hr", "grant", **a, until=last)).status_code == 200
    assert (await post("hr", "grant", **a, until=last)).status_code == 403
    b = await check("hr", employee, "B")
    assert (await post("hr", "grant", **b, until=last)).status_code == 200
    assert [r["site"] for r in (await post("self")).json()["sites"]] == ["A", "B"]
    assert (await post("manager", member_id=employee)).json() == {"sites": []}
    scope = await check("owner", manager, "A")
    assert (
        await post("owner", "grant", **scope, until=today.isoformat())
    ).status_code == 200
    assert (await post("manager", member_id=employee)).json() == {
        "sites": [{"site": "A", "name": "Ikeja Office", "until": today.isoformat()}]
    }
    assert (
        await post("owner", "revoke", **await check("owner", manager, "A"))
    ).json() == {"sites": []}
    assert (await post("manager", member_id=employee)).json() == {"sites": []}
    assert (
        await post("owner", "grant", **await check("owner", manager, "A"), until=last)
    ).status_code == 200
    async with account[1].begin() as db:
        for role in ("employee", "manager"):
            await db.execute(
                text("UPDATE memberships SET role=:role WHERE id=:manager"),
                {"manager": manager, "role": role},
            )
    assert (await post("manager")).json() == {"sites": []}
    assert (await locations("close", code="B", version=1)).status_code == 200
    assert (await locations("reopen", code="B", version=2)).status_code == 200
    assert len((await post("self")).json()["sites"]) == 1
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE site_access_events SET until_date=:past WHERE member_id=:member AND code='A'"
            ),
            {"member": member, "past": today - timedelta(days=1)},
        )
    assert (await post("self")).json() == {"sites": []}


async def test_geofences(locations, workforce, companies, client, attendance_api):
    org, blue, *_ = companies
    sessions = {}

    async def post(action="view", role="owner", company=org, **fields):
        cookie = {"cookie": f"{COOKIE}={workforce[-1][role]}"}
        if role not in sessions:
            reply = await client.post("/sessions", json={}, headers=cookie)
            sessions[role] = next(
                row["id"] for row in reply.json()["sessions"] if row["current"]
            )
        return await attendance_api.post(
            "/api/v1/companies/geofences",
            headers={**cookie, "x-easehr-session": sessions[role]},
            json={"organisation_id": str(company), "action": action, **fields},
        )

    for role in ("self", "hr", "weak", "manager", "security"):
        assert (await post(role=role)).status_code == 403
    assert (await post()).json()["defaults"]["enabled"] is False
    defaults = {"enabled": True, "radius": 200, "accuracy": 20}
    assert (await post("defaults", version=0, **defaults)).json()[
        "defaults"
    ] == defaults
    assert (await post("defaults", version=0, **defaults)).status_code == 403
    assert (await post(company=blue)).json()["defaults"]["enabled"] is False
    assert (
        await post(
            "defaults", company=blue, version=0, enabled=True, radius=50, accuracy=5
        )
    ).status_code == 200
    for company in (org, blue):
        assert (
            await locations("create", **site("A"), organisation_id=str(company))
        ).status_code == 200
    assert (await locations("create", **site("NG", kind="country"))).status_code == 200
    assert (await post(site="NG")).status_code == 403
    assert (await post(site="A")).json()["selected"]["version"] == 1
    fields = {
        "site": "A",
        "site_version": 1,
        "version": 1,
        "latitude": 0,
        "longitude": 0,
    }
    for change in (
        {"latitude": 91},
        {"longitude": -181},
        {"radius": 0},
        {"accuracy": -1},
        {"employee": "Ada"},
        {"radius": True},
    ):
        assert (await post("boundary", **(fields | change))).status_code == 400
    result = (await post("boundary", **fields)).json()
    assert result["defaults"] == defaults
    assert result["sites"][0]["radius"] is None
    assert (await post(company=blue)).json()["sites"] == []
    fields.update(version=2, radius=400, accuracy=15)
    assert (await post("boundary", **fields)).json()["sites"][0]["radius"] == 400
    assert (
        await post("defaults", version=3, enabled=False, radius=50, accuracy=5)
    ).json()["sites"][0]["accuracy"] == 15
    assert (await post("remove", version=4, site="A", site_version=1)).json()[
        "sites"
    ] == []
    fields.update(version=5)
    assert (await post("boundary", **fields)).status_code == 200
    assert (
        await locations("edit", **site("A", name="Changed"), version=1)
    ).status_code == 200
    assert (await post()).json()["sites"] == []
    fields.update(version=6)
    assert (await post("boundary", **fields)).status_code == 403
