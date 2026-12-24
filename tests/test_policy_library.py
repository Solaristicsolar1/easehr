from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from easehr.modules.organisations.file_access import can_retrieve_policy

pytestmark = pytest.mark.anyio
CONTENT = {
    "title": "Fictional farm rules",
    "body": "Use the garden gate.\nClose it behind you.",
}


@pytest.fixture
def anyio_backend():
    return "asyncio"


def ref(row):
    return {k: row[k] for k in ("policy_id", "version", "file_id")}


async def test_policy_library_cycle(
    policy_library, account, companies, mfa, workforce, client
):
    from easehr.modules.authentication.sessions import COOKIE

    call, enable, _ = policy_library
    assert (await call("hr")).status_code == 403
    await enable()
    response = await client.post(
        "/sessions", json={}, headers={"cookie": f"{COOKIE}={workforce[-1]['self']}"}
    )
    sid = UUID(next(row["id"] for row in response.json()["sessions"] if row["current"]))

    async def searchable(row):
        async with mfa[0].sessions.begin() as db:
            return await can_retrieve_policy(
                db, sid, companies[0], UUID(row["file_id"])
            )

    async def visible():
        response = await call("self")
        assert response.headers["cache-control"] == "no-store"
        return response.json()["items"]

    async def submit(version, **extra):
        response = await call(
            "hr",
            "submit",
            version=version,
            content=CONTENT | {"body": CONTENT["body"] + str(version)},
            **extra,
        )
        assert response.status_code == 200
        return response.json()["items"][0]

    first = await submit(1)
    series = {"policy_id": first["policy_id"]}
    assert not await visible() and not await searchable(first)
    assert (await call("self", "history", **series)).status_code == 403
    assert (await call("hr", "approve", **ref(first))).status_code == 403
    assert (
        await call("owner", "approve", **(ref(first) | {"file_id": str(uuid4())}))
    ).status_code == 403
    assert (await call("owner", "approve", **ref(first))).status_code == 200
    assert (await call("owner", "return", **ref(first))).status_code == 403
    assert await searchable(first)
    second = await submit(2, **series)
    assert (await visible())[0]["version"] == 1
    assert (
        await call("hr", "submit", version=3, content=CONTENT, **series)
    ).status_code == 403
    assert (await call("owner", "return", **ref(second))).status_code == 200
    assert (await visible())[0]["version"] == 1
    assert not await searchable(second)
    third = await submit(3, **series)
    assert (await call("owner", "approve", **ref(third))).status_code == 200
    rows = await visible()
    assert len(rows) == 1 and rows[0]["version"] == 3
    assert await searchable(third) and not await searchable(first)
    history = (await call("hr", "history", **series)).json()["items"]
    assert [r["status"] for r in history] == ["approved", "returned", "superseded"]
    assert history[-1]["content"] == first["content"]
    assert (await call("owner", "withdraw", **ref(first))).status_code == 403
    assert (await call("owner", "withdraw", **ref(third))).status_code == 200
    assert not await visible() and not await searchable(third)
    async with account[1].begin() as db:
        sealed = await db.scalar(
            text("SELECT sealed FROM policy_versions WHERE file_id=:id"),
            {"id": first["file_id"]},
        )
        assert b"Fictional" not in sealed and b"garden" not in sealed
    for factory in (*account[2:], mfa[0].sessions):
        async with factory.begin() as db:
            assert not await db.scalar(
                text(
                    "SELECT has_table_privilege(current_user,'policy_versions','SELECT,INSERT,UPDATE,DELETE,TRUNCATE')"
                )
            )


async def test_policy_library_boundaries(policy_library, companies, account):
    call, enable, _ = policy_library
    await enable()
    await enable(org=companies[1])
    for role in ("owner", "manager", "self", "weak", "security"):
        assert (
            await call(role, "submit", version=1, content=CONTENT)
        ).status_code == 403
    for extra in (
        {"content": CONTENT | {"title": " "}},
        {"version": 2},
        {"audience": "company"},
        {"reviewer": str(uuid4())},
    ):
        assert (
            await call("hr", "submit", **({"version": 1, "content": CONTENT} | extra))
        ).status_code == 400
    row = (await call("hr", "submit", version=1, content=CONTENT)).json()["items"][0]
    blue = {"organisation_id": str(companies[1])}
    assert (await call("owner", "history", policy_id=row["policy_id"], **blue)).json()[
        "items"
    ] == []
    assert (await call("owner", "approve", **ref(row), **blue)).status_code == 403
    await enable(False, 1)
    assert (await call("owner", "approve", **ref(row))).status_code == 403
    await enable(True, 2)
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE policy_versions SET sealed=set_byte(sealed,0,255-get_byte(sealed,0)) WHERE file_id=:id"
            ),
            {"id": row["file_id"]},
        )
    assert (await call("owner", "approve", **ref(row))).status_code == 503
    async with account[1].begin() as db:
        assert (
            await db.scalar(
                text("SELECT status FROM policy_versions WHERE file_id=:id"),
                {"id": row["file_id"]},
            )
            == "pending"
        )
        assert not await db.scalar(
            text("SELECT count(*) FROM file_scopes WHERE file_id=:id"),
            {"id": row["file_id"]},
        )


async def test_policy_library_concurrent_decisions(policy_library, account):
    import asyncio

    call, enable, _ = policy_library
    await enable()
    row = (await call("hr", "submit", version=1, content=CONTENT)).json()["items"][0]
    decisions = await asyncio.gather(
        *(call("owner", step, **ref(row)) for step in ("approve", "return"))
    )
    assert sorted(reply.status_code for reply in decisions) == [200, 403]
    expected = "approved" if decisions[0].status_code == 200 else "returned"
    async with account[1].begin() as db:
        assert (
            await db.scalar(
                text("SELECT status FROM policy_versions WHERE file_id=:id"),
                {"id": row["file_id"]},
            )
            == expected
        )
    assert len((await call("self")).json()["items"]) == int(expected == "approved")
