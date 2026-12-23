from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from easehr.modules.organisations.schedules import Plan


@pytest.fixture
def anyio_backend():
    return "asyncio"


def test_shift_dst():
    from datetime import date

    fields = {
        "organisation_id": uuid4(),
        "action": "plan",
        "member_id": uuid4(),
        "epoch": uuid4(),
        "version": 0,
        "kind": "remote",
        "zone": "America/New_York",
        "start": "22:00",
        "end": "06:00",
    }
    for month, day, hours, bad in [
        (3, 7, 7, "02:30"),
        (10, 31, 9, "01:30"),
        (12, 31, 8, None),
    ]:
        first = date(2026, month, day)
        start, end = Plan(**fields, first=first, day=first).interval()
        assert end - start == timedelta(hours=hours)
        if bad:
            with pytest.raises(ValidationError):
                Plan(**(fields | {"end": bad}), first=first, day=first)


@pytest.mark.anyio
async def test_hybrid_schedule(schedule_api, locations, companies, workforce):
    post = schedule_api
    member = str(companies[-1])

    def date(n):
        return (datetime.now(UTC).date() + timedelta(days=n)).isoformat()

    change_job, manager, job, *_ = workforce

    async def calendar(role="manager", **fields):
        return await post(
            role, "view", "team-calendar", **({"first": date(3)} | fields)
        )

    for role in ("hr", "owner", "weak", "security", "self"):
        assert (await calendar(role)).status_code == 403
    assert (await calendar(organisation_id=str(companies[1]))).status_code == 403
    assert (await calendar(member_id=member)).status_code == 400
    assert (await calendar()).json() == {"people": [], "next": None}
    assert (
        await change_job("hr", "assign", position_id=job, manager_id=manager, version=1)
    ).status_code == 200
    base = {"first": date(2), "member_id": member}
    assert (await post("self", first=date(2))).json() == {"days": []}
    for role in ("owner", "manager", "weak", "security"):
        assert (await post(role, **base)).status_code == 403
    assert (
        await post("self", first=date(2), member_id=workforce[1])
    ).status_code == 403
    assert (
        await post("hr", **base, organisation_id=str(companies[1]))
    ).status_code == 403
    epoch = (await post("hr", **base)).json()["epoch"]
    change = {**base, "day": date(2), "version": 0, "epoch": epoch}
    shift = {
        **change,
        "kind": "remote",
        "start": "22:00",
        "end": "06:00",
        "zone": "UTC",
    }
    assert (await post("self", "plan", **shift)).status_code == 403
    for invalid in (
        {"start": "24:00"},
        {"end": "22:00"},
        {"site": "IKJ"},
        {"zone": "Bad"},
        {"day": date(10)},
        {"kind": "rest"},
    ):
        assert (await post("hr", "plan", **(shift | invalid))).status_code == 400
    result = await post("hr", "plan", **shift)
    assert result.json()["days"][0]["minutes"] == 480
    assert (await post("hr", "plan", **shift)).status_code == 403
    assert (
        await post("hr", "plan", **(shift | {"day": date(3), "start": "05:00"}))
    ).status_code == 403
    assert (
        await post(
            "hr", "plan", **(shift | {"day": date(3), "start": "06:00", "end": "14:00"})
        )
    ).status_code == 200
    rest = {**change, "day": date(4), "kind": "rest", "zone": "UTC"}
    assert (await post("hr", "plan", **rest)).status_code == 200
    assert (
        await post("hr", "clear", **(change | {"day": date(4), "version": 1}))
    ).status_code == 200
    assert (await post("hr", "plan", **rest)).status_code == 403

    assert (
        await locations(
            "create",
            code="IKJ",
            name="Office",
            kind="branch",
            zone="Africa/Lagos",
            address="",
            parent_code=None,
        )
    ).status_code == 200
    office = {
        **shift,
        "kind": "onsite",
        "site": "IKJ",
        "zone": "Africa/Lagos",
        "day": date(5),
    }
    assert (await post("hr", "plan", **office)).status_code == 403

    async def grant(days, role="hr", target=member):
        site = {"member_id": target, "site": "IKJ"}
        check = (await post(role, "check", "site-access", **site)).json()
        assert (
            await post(
                role,
                "grant",
                "site-access",
                **site,
                until=date(days),
                **{k: check[k] for k in ("version", "epoch", "site_version")},
            )
        ).status_code == 200

    await grant(5)
    assert (await post("hr", "plan", **office)).status_code == 403
    await grant(6)
    assert (await post("hr", "plan", **(office | {"zone": "UTC"}))).status_code == 403
    assert (await post("hr", "plan", **office)).json()["days"][-1]["review"] is False
    visible = {
        "people": [
            {
                "name": "Ada",
                "items": [
                    {
                        "kind": "remote",
                        "start": "00:00",
                        "end": "06:00",
                        "day": date(3),
                        "review": False,
                    },
                    {
                        "kind": "remote",
                        "start": "06:00",
                        "end": "14:00",
                        "day": date(3),
                        "review": False,
                    },
                ],
            }
        ],
        "next": None,
    }
    assert (await calendar()).json() == visible
    await grant(6, "owner", manager)
    items = (await calendar()).json()["people"][0]["items"]
    assert items[2:] == [
        {
            "kind": "onsite",
            "start": "21:00",
            "end": "24:00",
            "day": date(5),
            "review": False,
        },
        {
            "kind": "onsite",
            "start": "00:00",
            "end": "05:00",
            "day": date(6),
            "review": False,
        },
    ]
    assert (await locations("close", code="IKJ", version=1)).status_code == 200
    assert (await calendar()).json() == visible
    assert (
        await change_job("hr", "assign", position_id=job, manager_id=None, version=2)
    ).status_code == 200
    assert (await calendar()).json() == {"people": [], "next": None}
    own = (await post("self", first=date(2))).json()
    assert own["days"][-1]["review"] and "epoch" not in own


@pytest.mark.anyio
async def test_recurring_calendar(schedule_api, locations, companies):
    post = schedule_api

    def day(offset):
        return (datetime.now(UTC).date() + timedelta(days=offset)).isoformat()

    base = {"first": day(2), "member_id": str(companies[-1])}
    epoch = (await post("hr", **base)).json()["epoch"]
    pattern = {
        **base,
        "day": day(2),
        "start": "22:00",
        "end": "06:00",
        "zone": "UTC",
        "kind": "remote",
        "epoch": epoch,
        "version": 0,
        "weeks": 3,
    }
    for role in ("manager", "self", "weak", "owner"):
        assert (await post(role, "preview", **pattern)).status_code == 403
        assert (
            await post(role, "holiday", day=day(10), version=0, closed=True)
        ).status_code == 403
    assert (await post("hr", "preview", **(pattern | {"weeks": 13}))).status_code == 400
    assert (
        await post(
            "hr", "preview", **(pattern | {"organisation_id": str(companies[1])})
        )
    ).status_code == 403
    preview = (await post("hr", "preview", **pattern)).json()
    assert [r["status"] for r in preview["rows"]] == ["Ready"] * 3
    assert (await post("self", first=day(2))).json()["days"] == []
    assert (await post("hr", "calendar", day=day(10))).json()["version"] == 0
    assert (await post("hr", "holiday", day=day(10), version=0, closed=True)).json()[
        "closed"
    ]
    assert (
        await post("hr", "holiday", day=day(10), version=0, closed=False)
    ).status_code == 403
    assert (
        await post("hr", "publish", **pattern, snapshot=preview["snapshot"])
    ).status_code == 403
    assert (await post("self", first=day(2))).json()["days"] == []
    preview = (await post("hr", "preview", **pattern)).json()
    assert [r["status"] for r in preview["rows"]] == ["Ready", "Skip holiday", "Ready"]
    assert (
        await post(
            "hr",
            "publish",
            **(pattern | {"start": "23:00"}),
            snapshot=preview["snapshot"],
        )
    ).status_code == 403
    published = await post("hr", "publish", **pattern, snapshot=preview["snapshot"])
    assert published.json()["published"] == 2
    assert (await post("self", first=day(9))).json() == {
        "days": [],
        "holidays": [day(10)],
    }
    assert (await post("self", first=day(16))).json()["days"][0]["minutes"] == 480
    assert (
        await post("hr", "publish", **pattern, snapshot=preview["snapshot"])
    ).status_code == 403
    conflict = (await post("hr", "preview", **pattern)).json()
    assert (
        conflict["snapshot"] is None
        and conflict["rows"][0]["status"] == "Existing plan"
    )
    one = {k: v for k, v in pattern.items() if k != "weeks"}
    one.update(day=day(9), first=day(9))
    assert (await post("hr", "plan", **one)).status_code == 403
    assert (
        await post("hr", "holiday", day=day(10), version=1, closed=False)
    ).status_code == 200
    assert (await post("hr", "plan", **one)).status_code == 200
    assert (
        await post("hr", "holiday", day=day(10), version=2, closed=True)
    ).status_code == 200
    assert (await post("self", first=day(9))).json()["days"][0]["review"]


@pytest.mark.anyio
async def test_team_calendar_pages(account, companies, workforce, schedule_api):
    from sqlalchemy import text

    org = companies[0]
    manager = workforce[1]
    ids = [uuid4() for _ in range(21)]
    try:
        async with account[1].begin() as db:
            await db.execute(
                text(
                    "INSERT INTO users(id,email,email_verified_at) VALUES(:id,:email,now())"
                ),
                [{"id": uid, "email": f"{uid}@example.com"} for uid in ids],
            )
            await db.execute(
                text("""INSERT INTO memberships(organisation_id,user_id,role,display_name,manager_id)
                VALUES(:org,:uid,'employee',:name,:manager)"""),
                [
                    {"uid": uid, "org": org, "name": f"Report {i}", "manager": manager}
                    for i, uid in enumerate(ids)
                ],
            )

        async def page(after=None):
            return (
                await schedule_api(
                    "manager", "view", "team-calendar", first="2030-01-01", after=after
                )
            ).json()

        first = await page()
        assert len(first["people"]) == 20 and first["next"]
        last = await page(first["next"])
        assert len(last["people"]) == 1 and last["next"] is None
        assert {p["name"] for p in first["people"] + last["people"]} == {
            f"Report {i}" for i in range(21)
        }
    finally:
        async with account[1].begin() as db:
            await db.execute(
                text("DELETE FROM memberships WHERE user_id=ANY(:ids)"), {"ids": ids}
            )
            await db.execute(text("DELETE FROM users WHERE id=ANY(:ids)"), {"ids": ids})
