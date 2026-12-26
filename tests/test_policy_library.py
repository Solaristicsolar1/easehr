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


async def test_policy_library_schedule(policy_library, account, schedule_api):
    from datetime import UTC, datetime, timedelta

    call, enable, _ = policy_library
    await enable()
    start = datetime.now(UTC).date() + timedelta(days=3)
    end = start + timedelta(days=2)
    old_end = end + timedelta(days=8)
    first = (
        await call("hr", "submit", version=1, content=CONTENT, expires_on=str(old_end))
    ).json()["items"][0]
    assert (await call("owner", "approve", **ref(first))).status_code == 200
    series = {"policy_id": first["policy_id"]}
    plan = dict(
        **series,
        version=2,
        content=CONTENT | {"body": "Future rules"},
        starts_on=str(start),
        expires_on=str(end),
    )
    assert (
        await call("hr", "submit", **(plan | {"expires_on": str(start)}))
    ).status_code == 400
    assert (
        await call("hr", "submit", **(plan | {"starts_on": "2000-01-01"}))
    ).status_code == 403
    second = (await call("hr", "submit", **plan)).json()["items"][0]
    assert (
        await call("owner", "approve", **ref(second), starts_on=str(end))
    ).status_code == 400
    approval = await call("owner", "approve", **ref(second))
    assert [v["status"] for v in approval.json()["items"]] == ["scheduled", "approved"]
    assert (await call("self")).json()["items"][0]["file_id"] == first["file_id"]
    assert (
        await schedule_api(
            "self", "read", "file-access", kind="policy", file_id=second["file_id"]
        )
    ).status_code == 403
    assert (
        await call("hr", "submit", version=3, content=CONTENT, **series)
    ).status_code == 403
    assert (await call("owner", "withdraw", **ref(second))).status_code == 403
    assert (await call("hr", "cancel", **ref(second))).status_code == 403
    # Probe exact UTC boundaries without changing the database clock.
    async with account[1].begin() as db:
        for instant, expected in (
            (
                datetime.combine(start, datetime.min.time(), UTC)
                - timedelta(microseconds=1),
                ["approved", "scheduled"],
            ),
            (
                datetime.combine(start, datetime.min.time(), UTC),
                ["superseded", "approved"],
            ),
            (
                datetime.combine(end, datetime.min.time(), UTC),
                ["superseded", "expired"],
            ),
        ):
            rows = (
                await db.execute(
                    text("""
                SELECT public.policy_state(p,:stamp),f.approved_at<=:stamp AND :stamp<f.expires_at AND f.revoked_at IS NULL
                FROM policy_versions p JOIN file_scopes f USING (organisation_id,file_id)
                WHERE policy_id=:policy_id ORDER BY version
            """),
                    dict(series, stamp=instant),
                )
            ).all()
            assert [r[0] for r in rows] == expected
            assert [r[1] for r in rows] == [s == "approved" for s in expected]
    cancelled = await call("owner", "cancel", **ref(second))
    assert [v["status"] for v in cancelled.json()["items"]] == ["cancelled", "approved"]
    assert (await call("owner", "cancel", **ref(second))).status_code == 403
    async with account[1].begin() as db:
        assert await db.scalar(
            text("SELECT expires_at FROM file_scopes WHERE file_id=:id"),
            {"id": first["file_id"]},
        ) == datetime.combine(old_end, datetime.min.time(), UTC)


async def test_policy_library_restore(policy_library, companies):
    call, enable, _ = policy_library
    await enable()
    await enable(org=companies[1])
    first = (await call("hr", "submit", version=1, content=CONTENT)).json()["items"][0]
    await call("owner", "approve", **ref(first))
    series = {"policy_id": first["policy_id"]}
    replacement = CONTENT | {"body": "Use the other gate."}
    second = (
        await call("hr", "submit", version=2, content=replacement, **series)
    ).json()["items"][0]
    await call("owner", "approve", **ref(second))
    restore = dict(**series, version=3, restored_from=1)
    assert (
        await call("hr", "restore", **restore, content=replacement)
    ).status_code == 400
    assert (await call("owner", "restore", **restore)).status_code == 403
    assert (
        await call("hr", "restore", **restore, organisation_id=str(companies[1]))
    ).status_code == 403
    assert (
        await call("hr", "restore", **(restore | {"restored_from": 2}))
    ).status_code == 403
    restored = (await call("hr", "restore", **restore)).json()["items"][0]
    assert restored["content"] == CONTENT and restored["status"] == "pending"
    assert restored["restored_from"] == 1 and restored["file_id"] != first["file_id"]
    assert (await call("self")).json()["items"][0]["content"] == replacement
    assert (await call("owner", "approve", **ref(restored))).status_code == 200
    rows = (await call("self")).json()["items"]
    assert len(rows) == 1 and rows[0]["version"] == 3 and rows[0]["content"] == CONTENT


async def test_policy_library_dates_authenticated(policy_library, account):
    call, enable, _ = policy_library
    await enable()
    row = (
        await call("hr", "submit", version=1, content=CONTENT, starts_on="2099-01-01")
    ).json()["items"][0]
    async with account[1].begin() as db:
        await db.execute(
            text("UPDATE policy_versions SET starts_on=NULL WHERE file_id=:id"),
            {"id": row["file_id"]},
        )
    assert (await call("owner", "approve", **ref(row))).status_code == 503
    assert (await call("self")).json()["items"] == []


async def test_policy_library_cancel_never_revives_withdrawn(
    policy_library, schedule_api
):
    call, enable, _ = policy_library
    await enable()
    first = (await call("hr", "submit", version=1, content=CONTENT)).json()["items"][0]
    assert (await call("owner", "approve", **ref(first))).status_code == 200
    second = (
        await call(
            "hr",
            "submit",
            policy_id=first["policy_id"],
            version=2,
            content=CONTENT,
            starts_on="2099-01-01",
        )
    ).json()["items"][0]
    assert (await call("owner", "approve", **ref(second))).status_code == 200
    assert (await call("owner", "withdraw", **ref(first))).status_code == 200
    assert (await call("self")).json()["items"] == []
    assert (await call("owner", "cancel", **ref(second))).status_code == 200
    assert (await call("self")).json()["items"] == []
    for row in (first, second):
        assert (
            await schedule_api(
                "self", "read", "file-access", kind="policy", file_id=row["file_id"]
            )
        ).status_code == 403


async def test_policy_eligibility(
    policy_library, companies, schedule_api, account, workforce, mfa, client
):
    from easehr.modules.authentication.sessions import COOKIE

    call, enable, _ = policy_library
    await enable()
    member = str(companies[3])
    facts = {"country": "NG", "jurisdiction": "NG-LA", "arrangement": "remote"}
    epoch = (await call("hr", "profile", member_id=member)).json()["epoch"]
    assignment = {"member_id": member, "facts": facts, "version": 0, "epoch": epoch}
    for role in ("owner", "self", "manager", "security"):
        assert (await call(role, "assign", **assignment)).status_code == 403
    assert (
        await call("hr", "assign", **(assignment | {"facts": {"department": "Sales"}}))
    ).status_code == 400
    assert (
        await call("hr", "assign", **(assignment | {"facts": {"site": "UNKNOWN"}}))
    ).status_code == 403
    row = (
        await call("hr", "submit", version=1, content=CONTENT, audience=facts)
    ).json()["items"][0]
    assert (await call("owner", "approve", **ref(row))).status_code == 200
    response = await client.post(
        "/sessions", json={}, headers={"cookie": f"{COOKIE}={workforce[-1]['self']}"}
    )
    sid = UUID(next(r["id"] for r in response.json()["sessions"] if r["current"]))

    async def check(expected):
        assert bool((await call("self")).json()["items"]) is expected
        access = await schedule_api(
            "self", "read", "file-access", kind="policy", file_id=row["file_id"]
        )
        assert access.status_code == (200 if expected else 403)
        async with mfa[0].sessions.begin() as db:
            assert (
                await can_retrieve_policy(db, sid, companies[0], UUID(row["file_id"]))
                is expected
            )

    await check(False)
    assert (await call("hr", "assign", **assignment)).json() == {
        "version": 1,
        "facts": facts,
        "epoch": epoch,
    }
    assert (await call("hr", "assign", **assignment)).status_code == 403
    await check(True)
    assert (
        await call(
            "hr",
            "assign",
            member_id=member,
            version=1,
            facts=facts | {"arrangement": "hybrid"},
            epoch=epoch,
        )
    ).status_code == 200
    await check(False)
    async with account[1].begin() as db:
        await db.execute(
            text("UPDATE policy_versions SET audience='{}' WHERE file_id=:asset"),
            {"asset": row["file_id"]},
        )
    assert (await call("self")).status_code == 503


async def test_policy_eligibility_conflicts(policy_library):
    call, enable, _ = policy_library
    await enable()

    async def submit(**filters):
        response = await call(
            "hr",
            "submit",
            version=1,
            content=CONTENT,
            audience={"topic": "LEAVE", **filters},
        )
        return response.json()["items"][0]

    first = await submit(country="NG")
    overlapping = await submit(arrangement="remote")
    assert not overlapping["conflict"]
    assert (await call("owner", "approve", **ref(first))).status_code == 200
    assert (await call("owner", "approve", **ref(overlapping))).status_code == 403
    assert (await call("hr", "history", policy_id=overlapping["policy_id"])).json()[
        "items"
    ][0]["conflict"]
    separate = await submit(country="GH")
    assert (await call("owner", "approve", **ref(separate))).status_code == 200
    assert (await call("owner", "withdraw", **ref(first))).status_code == 200
    restored = (
        await call(
            "hr", "restore", policy_id=first["policy_id"], version=2, restored_from=1
        )
    ).json()["items"][0]
    assert restored["audience"] == first["audience"]


async def test_policy_eligibility_site_and_contract(
    policy_library, companies, workforce, locations, account
):
    call, enable, _ = policy_library
    await enable()
    org, blue, _, member = companies
    site = {
        "code": "LAG",
        "name": "Test office",
        "kind": "branch",
        "zone": "Africa/Lagos",
        "address": "Demo Street",
        "parent_code": None,
    }
    assert (
        await locations("create", organisation_id=str(blue), **site)
    ).status_code == 200
    user = {"member_id": str(member)}
    async with account[1].begin() as db:
        await db.execute(
            text("UPDATE memberships SET position_id=:pos WHERE id=:member"),
            {"pos": workforce[2], "member": member},
        )
        await db.execute(
            text("""INSERT INTO worker_agreements(organisation_id,member_id,version,actor,relationship,term,starts_on,ends_on)
            VALUES (:org,:member,1,:actor,'contractor','fixed',current_date-2,current_date+4)"""),
            {"org": org, "member": member, "actor": account[0]},
        )
    epoch = (await call("hr", "profile", **user)).json()["epoch"]
    assign = {**user, "epoch": epoch, "facts": {"site": "LAG"}, "version": 0}
    assert (await call("hr", "assign", **assign)).status_code == 403
    assert (await locations("create", **site)).status_code == 200
    assert (await call("hr", "assign", **assign)).status_code == 200
    audience = {
        "site": "LAG",
        "department": "Sales",
        "relationship": "contractor",
        "term": "fixed",
    }
    item = (
        await call("hr", "submit", content=CONTENT, version=1, audience=audience)
    ).json()["items"][0]
    assert (await call("owner", "approve", **ref(item))).status_code == 200
    assert (await call("self")).json()["items"]
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE worker_agreements SET ends_on=current_date-1 WHERE member_id=:member"
            ),
            {"member": member},
        )
    assert not (await call("self")).json()["items"]
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE memberships SET site_epoch=gen_random_uuid() WHERE id=:member"
            ),
            {"member": member},
        )
    assert (await call("hr", "assign", **(assign | {"version": 1}))).status_code == 403
    assert (await call("hr", "profile", **user)).json()["facts"] == {}


async def test_policy_library_review_chain(policy_library, companies, account):
    call, enable, _ = policy_library
    await enable()
    await enable(org=companies[1])
    settings = {"version": 0, "route": "security"}
    for role in ("security", "hr", "weak", "self"):
        assert (await call(role, "workflow", **settings)).status_code == 403
    assert (await call("owner", "workflow", **settings)).status_code == 200
    assert (await call("owner", "workflow", **settings)).status_code == 403
    blue = await call("owner", organisation_id=str(companies[1]))
    assert blue.json()["workflow"] == {"version": 0, "route": "owner"}

    async def submit():
        return (await call("hr", "submit", version=1, content=CONTENT)).json()["items"][
            0
        ]

    first = await submit()
    assert (
        await call("owner", "workflow", version=1, route="owner")
    ).status_code == 403
    assert (await call("owner", "approve", **ref(first))).status_code == 403
    for role in ("self", "manager", "owner", "hr"):
        assert (await call(role, "queue")).status_code == 403
        assert (await call(role, "endorse", **ref(first))).status_code == 403
    assert (await call("security")).json()["items"] == []
    assert (await call("security", "queue")).json()["items"][0]["file_id"] == first[
        "file_id"
    ]
    assert (await call("security", "decline", **ref(first))).status_code == 200
    assert (await call("owner", "approve", **ref(first))).status_code == 403
    second = await submit()
    assert (await call("security", "endorse", **ref(second))).status_code == 200
    assert (await call("security", "endorse", **ref(second))).status_code == 403
    assert (await call("security", "queue")).json()["items"] == []
    assert (await call("self")).json()["items"] == []
    assert (await call("owner", "approve", **ref(second))).status_code == 200
    assert "endorsed_at" not in (await call("self")).json()["items"][0]
    third = await submit()
    assert (await call("security", "endorse", **ref(third))).status_code == 200
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE memberships SET security_reviewer=false WHERE organisation_id=:org AND role='admin'"
            ),
            {"org": companies[0]},
        )
    assert (await call("owner", "approve", **ref(third))).status_code == 403
    assert (await call("owner", "return", **ref(third))).status_code == 200


async def test_policy_library_emergency(policy_library):
    from datetime import UTC, datetime, timedelta

    call, enable, _ = policy_library
    await enable()
    today = datetime.now(UTC).date()

    async def submit(days, **extra):
        return (
            await call(
                "hr",
                "submit",
                version=1,
                content=CONTENT,
                expires_on=(today + timedelta(days=days)).isoformat() if days else None,
                **extra,
            )
        ).json()["items"][0]

    async def urgent(row, role="owner", incident="INC-42"):
        return await call(
            role, "emergency", reason="safety", incident=incident, **ref(row)
        )

    initial = await submit(3)
    assert (await urgent(initial)).status_code == 403
    assert (await call("owner", "return", **ref(initial))).status_code == 200
    assert (
        await call("owner", "workflow", version=0, route="urgent")
    ).status_code == 200
    for row in (
        await submit(None),
        await submit(8),
        await submit(4, starts_on=(today + timedelta(days=1)).isoformat()),
    ):
        assert not row["emergency_available"]
        assert (await urgent(row)).status_code == 403
    notice = await submit(7)
    assert notice["emergency_available"]
    assert (await urgent(notice, incident="")).status_code == 400
    assert (await urgent(notice, "hr")).status_code == 403
    assert (await call("owner", "approve", **ref(notice))).status_code == 403
    result = (await urgent(notice)).json()["items"][0]
    assert result["incident"] == "INC-42" and result["emergency_reason"] == "safety"
    assert (await urgent(notice)).status_code == 403
    employee = (await call("self")).json()["items"][0]
    assert employee["file_id"] == notice["file_id"]
    assert "incident" not in employee and "emergency_reason" not in employee


async def test_policy_library_receipts(policy_library, companies, account, mfa):
    call, enable, _ = policy_library
    await enable()
    await enable(org=companies[1])

    async def submit(**fields):
        return (await call("hr", "submit", content=CONTENT, **fields)).json()["items"][
            0
        ]

    async def pending():
        return (await call("self", "reminders")).json()

    first = await submit(version=1)
    assert await pending() == {"pending": 0}
    assert (await call("self", "acknowledge", **ref(first))).status_code == 403
    assert (await call("owner", "approve", **ref(first))).status_code == 200
    assert await pending() == {"pending": 1}
    for role in ("self", "owner", "manager", "security", "weak"):
        assert (await call(role, "receipts", **ref(first))).status_code == 403
    for role in ("hr", "owner", "manager", "security", "weak"):
        assert (await call(role, "acknowledge", **ref(first))).status_code == 403
    assert (
        await call("self", "acknowledge", member_id=str(companies[3]), **ref(first))
    ).status_code == 400
    assert (
        await call(
            "self", "acknowledge", organisation_id=str(companies[1]), **ref(first)
        )
    ).status_code == 403
    assert (
        await call("self", "acknowledge", **(ref(first) | {"file_id": str(uuid4())}))
    ).status_code == 403
    report = (await call("hr", "receipts", **ref(first))).json()
    assert report["next"] is None and len(report["people"]) == 1
    person = report["people"][0]
    assert person["id"] == str(companies[3]) and not person["acknowledged_at"]
    assert (await call("hr", "receipts", after=person["id"], **ref(first))).json()[
        "people"
    ] == []
    for _ in range(2):
        result = (await call("self", "acknowledge", **ref(first))).json()
        assert result["pending"] == 0 and result["items"][0]["acknowledged_at"]
    report = (await call("hr", "receipts", **ref(first))).json()
    assert (
        report["people"][0]["acknowledged_at"] == result["items"][0]["acknowledged_at"]
    )
    assert await pending() == {"pending": 0}
    second = await submit(version=2, policy_id=first["policy_id"])
    assert (await call("owner", "approve", **ref(second))).status_code == 200
    assert await pending() == {"pending": 1}
    assert (await call("self", "acknowledge", **ref(first))).status_code == 403
    assert (await call("hr", "receipts", **ref(first))).status_code == 403
    scoped = await submit(version=1, audience={"country": "GH"})
    assert (await call("owner", "approve", **ref(scoped))).status_code == 200
    assert (await call("hr", "receipts", **ref(scoped))).json()["people"] == []
    assert (await call("self", "acknowledge", **ref(scoped))).status_code == 403
    assert await pending() == {"pending": 1}
    assert (await call("owner", "withdraw", **ref(second))).status_code == 200
    assert await pending() == {"pending": 0}
    assert (await call("self", "acknowledge", **ref(second))).status_code == 403
    for factory in (*account[2:], mfa[0].sessions):
        async with factory.begin() as db:
            assert not await db.scalar(
                text(
                    "SELECT has_table_privilege(current_user,'policy_receipts','SELECT,INSERT,UPDATE,DELETE,TRUNCATE')"
                )
            )


async def test_policy_library_receipt_integrity(policy_library, account):
    call, enable, _ = policy_library
    await enable()
    row = (await call("hr", "submit", version=1, content=CONTENT)).json()["items"][0]
    assert (await call("owner", "approve", **ref(row))).status_code == 200
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE policy_versions SET sealed=set_byte(sealed,0,255-get_byte(sealed,0)) WHERE file_id=:id"
            ),
            {"id": row["file_id"]},
        )
    assert (await call("self", "acknowledge", **ref(row))).status_code == 503
    async with account[1].begin() as db:
        assert not await db.scalar(
            text("SELECT count(*) FROM policy_receipts WHERE file_id=:id"),
            {"id": row["file_id"]},
        )


async def test_policy_impact(policy_library, companies, monkeypatch, schedule_api):
    from easehr.modules.organisations import embeddings

    call, enable, _ = policy_library
    await enable()

    async def submit(version, **kwargs):
        return (
            await call("hr", "submit", version=version, content=CONTENT, **kwargs)
        ).json()["items"][0]

    async def available(db):
        return True

    async def scores(db, query, passages):
        assert query == CONTENT["body"]
        return [0, 0, 0, 0.8]

    monkeypatch.setattr(embeddings, "available", available)
    monkeypatch.setattr(embeddings, "similarities", scores)
    first = await submit(1)
    key = ref(first)
    for role in ["self", "weak"]:
        assert (await call(role, "impact", **key)).status_code == 403
    assert (
        await call("hr", "impact", organisation_id=str(companies[1]), **key)
    ).status_code == 403
    assert (
        await call("owner", "impact", **(key | {"file_id": str(uuid4())}))
    ).status_code == 403
    assert (await call("hr", "impact", **key, audience={})).status_code == 400
    response = await call("owner", "impact", **key)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    assert set(data) == {"counts", "baseline", "changes", "suggestion", "checks"}
    assert data["baseline"] is None and "safety" in data["suggestion"]
    total = data["counts"]["joining"]
    assert total > 0
    assert (
        await schedule_api(
            "owner",
            "configure",
            "file-access",
            version=1,
            policies=True,
            policy_search=False,
            cvs=False,
            photos=False,
            directory_photos=False,
        )
    ).status_code == 200
    assert (await call("owner", "impact", **key)).json()["suggestion"] is None
    assert (await call("owner", "approve", **key)).status_code == 200
    assert (await call("hr", "impact", **key)).status_code == 403
    second = await submit(2, policy_id=first["policy_id"])
    assert (await call("owner", "return", **ref(second))).status_code == 200
    third = await submit(3, policy_id=first["policy_id"], audience={"country": "GH"})
    report = (await call("hr", "impact", **ref(third))).json()
    assert report["baseline"] == 1
    assert report["counts"] == {"joining": 0, "staying": 0, "leaving": total}
    assert report["changes"] == [] and report["suggestion"] is None
    assert any("No active" in check for check in report["checks"])
    assert (await call("self")).json()["items"][0]["version"] == 1


async def test_policy_impact_gap_and_offline_fallback(monkeypatch):
    from easehr.modules.organisations import policy_impact

    async def available(db):
        return True

    async def unavailable(db, query, passages):
        raise OSError

    monkeypatch.setattr(policy_impact.embeddings, "available", available)
    monkeypatch.setattr(policy_impact.embeddings, "similarities", unavailable)
    current = {"content": CONTENT, "version": 1, "expires_on": "2030-01-05"}
    draft = {
        "content": {"body": "Use the garden gate.\nLock it behind you."},
        "starts_on": "2030-01-06",
        "conflict": True,
    }
    result = {
        "counts": {"joining": 0, "staying": 1, "leaving": 0},
        "items": [draft, current],
        "local_search": True,
    }
    report = await policy_impact.analyse(None, result)
    assert report["suggestion"] is None
    assert report["changes"] == [
        {
            "old_line": 2,
            "new_line": 2,
            "added": ["Lock it behind you."],
            "removed": ["Close it behind you."],
        }
    ]
    assert any("gap" in check for check in report["checks"])
    assert any("overlapping" in check for check in report["checks"])
    draft["starts_on"] = current["expires_on"]
    adjacent = await policy_impact.analyse(None, result)
    assert not any("gap" in check for check in adjacent["checks"])


async def test_policy_supervisor(policy_library, account, companies, schedule_api):
    import asyncio

    from easehr.modules.organisations.supervisor import route_policy

    call, enable, _ = policy_library
    await enable()
    await enable(org=companies[1])
    runtime = account[2]

    async def monitor(version, enabled):
        result = await schedule_api(
            "owner",
            "configure",
            "file-access",
            version=version,
            policies=True,
            policy_search=False,
            policy_monitor=enabled,
            cvs=False,
            photos=False,
            directory_photos=False,
        )
        assert result.json()["policy_monitor"] is enabled

    async def advice():
        row = (await call("hr")).json()["items"][0]
        assert row["status"] == "pending"
        return row["supervisor"]

    assert (
        await call("owner", "workflow", version=0, route="security")
    ).status_code == 200
    draft = (await call("hr", "submit", version=1, content=CONTENT)).json()["items"][0]
    assert "supervisor" not in draft
    assert not await route_policy(runtime)

    async def briefing():
        result = await schedule_api("hr", "briefing", "agent-activity")
        assert result.status_code == 200
        return result.json().get("policies")

    assert await briefing() is None
    await monitor(1, True)
    assert (await briefing()) == {"waiting": 1, "owner": 0, "security": 0, "blocked": 0}
    assert await advice() is None
    async with runtime.begin() as db:
        job = (await db.execute(text("SELECT * FROM public.next_policy_event()"))).one()
        assert set(job.flags) == {"security", "invalid", "late", "overlap"}
        assert all(isinstance(value, bool) for value in job.flags.values())
        assert not await db.scalar(
            text("SELECT public.guide_policy(:ticket,:rev,'owner')"),
            {"ticket": job.ticket, "rev": job.rev},
        )
    assert sum(await asyncio.gather(route_policy(runtime), route_policy(runtime))) == 1
    first = await advice()
    assert first["next"] == "security"
    assert (await briefing())["security"] == 1
    assert not await route_policy(runtime)
    assert await advice() == first
    assert (await call("owner", organisation_id=str(companies[1]))).json()[
        "items"
    ] == []
    assert "supervisor" not in (await call("security", "queue")).json()["items"][0]
    assert (await call("owner", "approve", **ref(draft))).status_code == 403
    assert (await call("security", "endorse", **ref(draft))).status_code == 200
    assert await advice() is None
    assert await route_policy(runtime)
    assert (await advice())["next"] == "owner"
    assert (await briefing())["owner"] == 1
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE memberships SET security_reviewer=false WHERE organisation_id=:org AND role='admin'"
            ),
            {"org": companies[0]},
        )
    assert await advice() is None
    assert await route_policy(runtime)
    assert (await advice())["next"] == "signer"
    assert (await briefing())["blocked"] == 1
    assert (await call("owner", "approve", **ref(draft))).status_code == 403
    await monitor(2, False)
    assert await briefing() is None
    assert "supervisor" not in (await call("hr")).json()["items"][0]
    assert not await route_policy(runtime)
    await monitor(3, True)
    assert await advice() is None
    assert (await call("owner", "return", **ref(draft))).status_code == 200
    assert not await route_policy(runtime)


async def test_policy_supervisor_retry_budget(monkeypatch, caplog):
    from easehr.modules.organisations import deadlines

    delays = []

    async def unavailable(sessions):
        raise OSError("private event")

    async def sleep(seconds):
        delays.append(seconds)

    monkeypatch.setattr(deadlines, "route_policy", unavailable)
    monkeypatch.setattr(deadlines.asyncio, "sleep", sleep)
    await deadlines.monitor_policies(None)
    assert delays == [2, 4, 8, 16]
    assert "Policy monitoring paused" in caplog.text
    assert "private event" not in caplog.text


async def test_policy_supervisor_conflict(policy_library, account, schedule_api):
    from easehr.modules.organisations.supervisor import route_policy, supervisor

    call, _, _ = policy_library
    assert (
        await schedule_api(
            "owner",
            "configure",
            "file-access",
            version=0,
            policies=True,
            policy_search=False,
            policy_monitor=True,
            cvs=False,
            photos=False,
            directory_photos=False,
        )
    ).status_code == 200

    async def submit():
        return (
            await call(
                "hr", "submit", version=1, content=CONTENT, audience={"topic": "GATE"}
            )
        ).json()["items"][0]

    first = await submit()
    second = await submit()
    assert (await call("owner", "approve", **ref(first))).status_code == 200
    assert await route_policy(account[2])

    async def next_step():
        history = (await call("hr", "history", policy_id=second["policy_id"])).json()
        return history["items"][0]["supervisor"]

    assert (await next_step())["next"] == "overlap"
    assert (await call("owner", "withdraw", **ref(first))).status_code == 200
    assert await next_step() is None
    assert await route_policy(account[2])
    assert (await next_step())["next"] == "owner"
    flags = {"late": True, "overlap": True, "invalid": False, "security": False}
    assert await supervisor.ainvoke({"policy": flags}) == {"destination": "dates"}
