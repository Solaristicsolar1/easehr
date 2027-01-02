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
    assert set(data) == {"people", "positions", "rights"}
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
