from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from easehr.modules.organisations.file_access import can_retrieve_policy

pytestmark = pytest.mark.anyio
ON = {
    "policies": True,
    "policy_search": True,
    "policy_ai": False,
    "policy_monitor": False,
    "cvs": True,
    "photos": True,
    "directory_photos": True,
}


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def access(schedule_api, companies, account):
    async def call(role, /, action="view", **fields):
        return await schedule_api(role, action, "file-access", **fields)

    try:
        yield call
    finally:
        async with account[1].begin() as db:
            for table in ("file_scopes", "file_rules"):
                await db.execute(
                    text(f"DELETE FROM {table} WHERE organisation_id=ANY(:ids)"),
                    {"ids": list(companies[:3])},
                )


@pytest.fixture
async def assets(access, companies, account):
    org = companies[0]
    ids = {}
    async with account[1].begin() as db:
        for key, kind, audience, role in (
            ("handbook", "policy", "company", None),
            ("pay", "policy", "hr", None),
            ("portrait", "photo", "private", "employee"),
            ("shared", "photo", "directory", "employee"),
            ("resume", "cv", "reviewer", "hr"),
            ("other", "cv", "reviewer", "manager"),
        ):
            args = {"kind": kind, "file_id": str(uuid4())}
            if kind == "cv":
                args["application_id"] = str(uuid4())
            ids[key] = args
            await db.execute(
                text("""
                INSERT INTO file_scopes(organisation_id,file_id,kind,audience,member_id,member_epoch,application_id,approved_at,expires_at)
                SELECT :org,:file,:kind,:audience,m.id,m.site_epoch,:application,now(),now()+interval '1 day'
                FROM (SELECT 1) x LEFT JOIN memberships m ON m.organisation_id=:org AND m.role=:role
            """),
                {
                    "org": org,
                    "file": args["file_id"],
                    "kind": kind,
                    "audience": audience,
                    "application": args.get("application_id"),
                    "role": role,
                },
            )
    return ids


async def test_owner_rules(access, companies, account, mfa):
    default = {"version": 0, **dict.fromkeys(ON, False)}
    assert (await access("owner")).json() == default
    for role in ("self", "security", "hr", "manager", "weak"):
        assert (await access(role, "configure", version=0, **ON)).status_code == 403
    for invalid in (
        {"policies": False},
        {"policies": False, "policy_search": False, "policy_monitor": True},
        {"photos": False},
        {"photos": 1},
        {"role": "root_owner"},
    ):
        assert (
            await access("owner", "configure", version=0, **(ON | invalid))
        ).status_code == 400
    assert (await access("owner", "configure", version=0, **ON)).json() == {
        "version": 1,
        **ON,
    }
    assert (await access("owner", "configure", version=0, **ON)).status_code == 403
    assert (await access("owner", organisation_id=str(companies[1]))).json() == default
    async with account[1].begin() as db:
        assert (
            await db.scalar(
                text("SELECT count(*) FROM file_rules WHERE organisation_id=:org"),
                {"org": companies[0]},
            )
            == 1
        )
    for factory in (*account[2:], mfa[0].sessions):
        async with factory.begin() as db:
            for table in ("file_rules", "file_scopes"):
                assert not await db.scalar(
                    text(
                        "SELECT has_table_privilege(current_user,CAST(:name AS text),'SELECT,UPDATE,INSERT,DELETE,TRUNCATE')"
                    ),
                    {"name": table},
                )


async def test_file_boundaries(access, assets, companies, account):
    async def allowed(role, key, **extra):
        response = await access(role, "read", **(assets[key] | extra))
        if response.status_code == 403:
            return False
        assert response.status_code == 200 and response.json() == {"allowed": True}
        assert response.headers["cache-control"] == "no-store"
        return True

    assert not await allowed("self", "handbook")
    assert (await access("owner", "configure", version=0, **ON)).status_code == 200
    assert await allowed("self", "handbook")
    assert not await allowed("owner", "handbook", organisation_id=str(companies[1]))
    assert not await allowed("weak", "handbook")
    assert not await allowed("self", "pay")
    assert await allowed("hr", "pay")
    assert await allowed("hr", "resume")
    assert not await allowed("owner", "resume")
    assert not await allowed("hr", "other")
    assert not await allowed("manager", "other")
    assert not await allowed("hr", "resume", application_id=str(uuid4()))
    assert not await allowed("hr", "handbook", file_id=assets["resume"]["file_id"])
    assert await allowed("self", "portrait")
    assert not await allowed("hr", "portrait")
    assert await allowed("manager", "shared")
    for extra in (
        {"audience": "company"},
        {"approved": True},
        {"member_id": str(companies[3])},
        {"application_id": str(uuid4())},
    ):
        assert (
            await access("self", "read", **assets["handbook"], **extra)
        ).status_code == 400
    assert (await access("self", "retrieve", **assets["handbook"])).status_code == 400
    assert (
        await access(
            "owner",
            "configure",
            version=1,
            **(ON | {"directory_photos": False, "cvs": False}),
        )
    ).status_code == 200
    assert not await allowed("manager", "shared")
    assert await allowed("self", "shared")
    assert not await allowed("hr", "resume")
    async with account[1].begin() as db:
        await db.execute(
            text("UPDATE memberships SET suspended=true WHERE id=:id"),
            {"id": companies[3]},
        )
    assert not await allowed("self", "handbook")


async def test_policy_retrieval(
    access, assets, companies, account, mfa, client, workforce
):
    from easehr.modules.authentication.sessions import COOKIE

    org = companies[0]
    response = await client.post(
        "/sessions", json={}, headers={"cookie": f"{COOKIE}={workforce[-1]['self']}"}
    )
    sid = UUID(next(row["id"] for row in response.json()["sessions"] if row["current"]))

    async def search(key, company=org):
        async with mfa[0].sessions.begin() as db:
            return await can_retrieve_policy(
                db, sid, company, UUID(assets[key]["file_id"])
            )

    assert (
        await access("owner", "configure", version=0, **(ON | {"policy_search": False}))
    ).status_code == 200
    assert not await search("handbook")
    assert (await access("owner", "configure", version=1, **ON)).status_code == 200
    assert await search("handbook")
    assert not await search("handbook", companies[1])
    for key in ("pay", "resume", "portrait", "shared"):
        assert not await search(key)
    for change in (
        "approved_at=NULL",
        "approved_at=now(),expires_at=now()",
        "expires_at=now()+interval '1 day',revoked_at=now()",
    ):
        async with account[1].begin() as db:
            await db.execute(
                text("UPDATE file_scopes SET " + change + " WHERE file_id=:id"),
                {"id": assets["handbook"]["file_id"]},
            )
        assert not await search("handbook")


async def test_old_assignments_do_not_return_after_suspension(
    access, assets, companies, account
):
    assert (await access("owner", "configure", version=0, **ON)).status_code == 200
    async with account[1].begin() as db:
        for suspended in (True, False):
            await db.execute(
                text(
                    "UPDATE memberships SET suspended=:flag WHERE organisation_id=:org AND role IN ('hr','employee')"
                ),
                {"flag": suspended, "org": companies[0]},
            )
    assert (await access("hr", "read", **assets["resume"])).status_code == 403
    assert (await access("manager", "read", **assets["shared"])).status_code == 403
    assert (await access("self", "read", **assets["handbook"])).status_code == 200
