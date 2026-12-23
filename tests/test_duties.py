import asyncio
from datetime import UTC, datetime, timedelta

import pytest


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_duty_boundaries(schedule_api, companies, workforce):
    member = str(companies[-1])

    async def post(role, action="list", **fields):
        return await schedule_api(role, action, "duties", **fields)

    def day(n):
        return (datetime.now(UTC).date() + timedelta(days=n)).isoformat()

    proposal = {
        "kind": "business_trip",
        "arrangement": "offsite",
        "evidence": "manager",
        "zone": "Africa/Lagos",
        "first": day(2),
        "last": day(3),
        "start": "22:00",
        "end": "04:00",
    }
    for role in ("owner", "weak", "security", "manager"):
        assert (await post(role, member_id=member)).status_code == 403
    assert (await post("self", member_id=workforce[1])).status_code == 403
    assert (
        await post("hr", "propose", member_id=member, **proposal)
    ).status_code == 403
    for bad in (
        {"last": day(1)},
        {"last": day(36)},
        {"zone": "unknown"},
        {"state": "approved"},
        {"kind": "unknown"},
        {"start": "25:00"},
    ):
        assert (await post("self", "propose", **(proposal | bad))).status_code == 400
    assert (
        await post("self", "propose", **(proposal | {"first": day(-9)}))
    ).status_code == 403
    pending = await post("self", "propose", **proposal)
    assert pending.status_code == 200, pending.text
    ticket = pending.json()["items"][0]["ticket"]
    assert (await post("self", "propose", **proposal)).status_code == 403
    assert (await post("self", "approve", ticket=ticket)).status_code == 403
    assert (
        await post(
            "hr",
            "approve",
            ticket=ticket,
            member_id=member,
            organisation_id=str(companies[1]),
        )
    ).status_code == 403
    assert (await post("self", "withdraw", ticket=ticket)).json()["items"][0][
        "state"
    ] == "withdrawn"
    assert (
        await post("hr", "approve", ticket=ticket, member_id=member)
    ).status_code == 403
    ticket = (await post("self", "propose", **proposal)).json()["items"][0]["ticket"]
    results = await asyncio.gather(
        *(post("hr", "approve", ticket=ticket, member_id=member) for _ in range(2))
    )
    assert sorted(x.status_code for x in results) == [200, 403]
    assert (await post("hr", "cancel", ticket=ticket, member_id=member)).json()[
        "items"
    ][0]["state"] == "cancelled"
    past = proposal | {
        "first": day(-2),
        "last": day(-1),
        "kind": "temporary_assignment",
    }
    item = (await post("self", "propose", **past)).json()["items"][0]
    assert item["retrospective"]
    assert (await post("hr", "reject", ticket=item["ticket"], member_id=member)).json()[
        "items"
    ][0]["state"] == "rejected"
    assert (
        await schedule_api("hr", "holiday", day=day(3), closed=True, version=0)
    ).status_code == 200
    assert (await post("self", "propose", **proposal)).status_code == 403


@pytest.mark.anyio
async def test_pending_duties_stay_visible(schedule_api, companies, account):
    from sqlalchemy import text

    async with account[1].begin() as db:
        await db.execute(
            text("""
            INSERT INTO official_duties(organisation_id,member_id,epoch,kind,arrangement,evidence,zone,begins,finishes,requester,state)
            SELECT organisation_id,id,site_epoch,'training','remote','register','UTC',
                   now()+n*interval '1 day',now()+n*interval '1 day'+interval '1 hour',user_id,'pending'
            FROM memberships CROSS JOIN generate_series(10,109) n WHERE id=:member
        """),
            {"member": companies[-1]},
        )
    day = (datetime.now(UTC).date() + timedelta(days=3)).isoformat()
    proposal = {
        "kind": "errand",
        "arrangement": "offsite",
        "evidence": "manager",
        "zone": "UTC",
        "first": day,
        "last": day,
        "start": "10:00",
        "end": "11:00",
    }
    assert (
        await schedule_api("self", "propose", "duties", **proposal)
    ).status_code == 403
    items = (await schedule_api("self", "list", "duties")).json()["items"]
    assert len(items) == 100
    await schedule_api("self", "withdraw", "duties", ticket=items[0]["ticket"])
    result = await schedule_api("self", "propose", "duties", **proposal)
    assert all(item["state"] == "pending" for item in result.json()["items"])
