import pytest
from sqlalchemy import text

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def test_permissions(schedule_api, companies, account, draft_provider):
    org, blue, _, member = companies

    async def call(role, action="view", **fields):
        return await schedule_api(role, action, "permissions", **fields)

    async def preview():
        return await schedule_api(
            "self",
            "draft",
            "vacancy-draft",
            brief="Hire a remote Python developer to maintain APIs.",
            fictional=True,
        )

    fields = {
        "name": "Hiring coordinator",
        "rights": [
            "vacancy.draft",
            "positions.read",
            "positions.create",
            "people.count",
        ],
    }
    assert (await call("self", "create", **fields)).status_code == 403
    assert (
        await call("owner", "create", name="Unsafe", rights=["medical.read"])
    ).status_code == 400
    assert (await call("self")).json() == {"rights": []}
    assert (
        await call("owner", "create", name="   ", rights=["people.count"])
    ).status_code == 400
    assert (await call("weak")).status_code == 403
    reply = await call("owner", "create", **fields)
    assert reply.status_code == 200, reply.text
    policy = reply.json()["policies"][0]["id"]
    grant = {"member": str(member), "policy": policy}
    assert (await call("self", "delete", policy=policy)).status_code == 403
    assert (
        await call("owner", "assign", organisation_id=str(blue), **grant)
    ).status_code == 403
    assert (await call("owner", "assign", **grant)).status_code == 200
    assert (
        await call("self", "position", department="Operations", title="Associate")
    ).status_code == 200
    data = (await call("self")).json()
    assert set(data) == {"people", "positions", "rights", "grants", "ai_enabled"}
    assert {"department": "Operations", "title": "Associate"} in data["positions"]
    assert (await preview()).status_code == 200
    assert (await call("owner", "revoke", **grant)).status_code == 200
    assert (await preview()).status_code == 403
    assert (
        await call("self", "position", department="Marketing", title="Associate")
    ).status_code == 403
    assert (await call("owner", "assign", **grant)).status_code == 200
    async with account[1].begin() as db:
        await db.execute(
            text("UPDATE memberships SET suspended=true WHERE id=:id"), {"id": member}
        )
        await db.execute(
            text("UPDATE memberships SET suspended=false WHERE id=:id"), {"id": member}
        )
    assert (await call("self")).json() == {"rights": []}
    assert (await call("owner", "delete", policy=policy)).status_code == 200
    async with account[1].begin() as db:
        assert (
            await db.scalar(
                text("SELECT count(*) FROM permission_log WHERE organisation_id=:org"),
                {"org": org},
            )
            == 6
        )


async def test_scoped_tasks(
    schedule_api, companies, account, locations, draft_provider
):
    org, _, _, member = companies

    async def call(action="view", role="owner", **fields):
        return await schedule_api(role, action, "permissions", **fields)

    async def create(name, rights, **scope):
        r = await call("create", name=name, rights=rights, **scope)
        assert r.status_code == 200, r.text
        grant = {
            "policy": next(p["id"] for p in r.json()["policies"] if p["name"] == name),
            "member": str(member),
        }
        assert (await call("assign", **grant)).status_code == 200
        return grant

    async def view():
        return (await call(role="self")).json()

    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE memberships SET position_id=(SELECT id FROM positions WHERE organisation_id=:org AND department='Sales') WHERE id=:member"
            ),
            {"org": org, "member": member},
        )
        await db.execute(
            text(
                "INSERT INTO positions(organisation_id,department,title) VALUES(:org,'Legal','Counsel')"
            ),
            {"org": org},
        )
    for scope in ({"department": "Finance"}, {"site": "UNKNOWN"}):
        assert (
            await call("create", name="Unknown", rights=["people.count"], **scope)
        ).status_code == 403
    assert (
        await call("create", name="AI", rights=["vacancy.draft"], department="Sales")
    ).status_code == 403
    grant = await create(
        "Sales team",
        ["people.count", "positions.read", "positions.create"],
        department="Sales",
        review=True,
    )
    assert (await view())["people"] == 1
    assert (await view())["positions"] == [
        {"department": "Sales", "title": "Assistant"}
    ]
    assert (
        await call("position", "self", department="Legal", title="Advisor")
    ).status_code == 403
    for decision in ("reject", "approve", "revoke"):
        r = await call("position", "self", department="Sales", title=decision)
        assert r.json()["queued"]
        assert len((await view())["positions"]) == (2 if decision == "revoke" else 1)
        ticket = (await call()).json()["requests"][0]["id"]
        assert (await call("approve", "self", ticket=ticket)).status_code == 403
        if decision == "revoke":
            assert (await call("revoke", **grant)).status_code == 200
        else:
            assert (await call(decision, ticket=ticket)).status_code == 200
        assert (await call("approve", ticket=ticket)).status_code == 403
    assert (await view()) == {"rights": []}
    assert (
        await locations(
            "create",
            code="LAG",
            name="Ikeja",
            kind="branch",
            zone="Africa/Lagos",
            address="Demo Street",
            parent_code=None,
        )
    ).status_code == 200
    assert (
        await call("create", name="Bad site", rights=["positions.read"], site="LAG")
    ).status_code == 403
    await create("Lagos", ["people.count"], site="LAG")
    assert (await view())["people"] == 0
    assert (
        await schedule_api(
            "owner", "policy", "attendance", version=0, choice="optional"
        )
    ).status_code == 200
    assert (
        await schedule_api(
            "hr",
            "assign",
            "attendance",
            member_id=str(member),
            version=1,
            revision=0,
            choice="hybrid",
            site="LAG",
            site_version=1,
        )
    ).status_code == 200
    assert (await view())["people"] == 1
    assert (await locations("close", code="LAG", version=1)).status_code == 200
    assert (await view())["people"] == 0
    assert (await call("pause", "hr")).status_code == 403
    assert (await call("pause")).json()["ai_enabled"] is False

    async def draft():
        return await schedule_api(
            "hr",
            "draft",
            "vacancy-draft",
            brief="Hire a remote Python developer to maintain APIs.",
            fictional=True,
        )

    assert (await draft()).status_code == 403
    assert (await call("resume")).json()["ai_enabled"]
    assert (await draft()).status_code == 200
