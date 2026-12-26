import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def posting():
    return {
        "vacancy_id": str(uuid4()),
        "version": 1,
        "reviewed": True,
        "closes_on": str(datetime.now(UTC).date() + timedelta(days=20)),
        "content": {
            "title": "Python developer",
            "summary": "Build inventory tools.",
            "responsibilities": ["Maintain APIs."],
            "requirements": ["Python"],
            "arrangement": "hybrid",
            "location": "Lagos",
            "engagement": "contractor",
        },
    }


def reference(row):
    return {k: row[k] for k in ("vacancy_id", "version", "receipt")}


async def test_vacancy_review_cycle(vacancy_review, companies, account):
    call, _ = vacancy_review
    data = posting()
    for actor in ("self", "weak", "manager", "security"):
        assert (await call(actor)).status_code == 403
    assert (await call("owner", "submit", **data)).status_code == 403
    for invalid in (
        {"reviewed": False},
        {"publish": True},
        {"content": data["content"] | {"title": "name@example.com"}},
        {"content": data["content"] | {"questions": ["Salary?"]}},
    ):
        assert (await call("hr", "submit", **(data | invalid))).status_code == 400
    for days in (0, 366):
        assert (
            await call(
                "hr",
                "submit",
                **(
                    data
                    | {
                        "closes_on": str(
                            datetime.now(UTC).date() + timedelta(days=days)
                        )
                    }
                ),
            )
        ).status_code == 403
    result = await call("hr", "submit", **data)
    assert result.status_code == 200
    assert result.headers["cache-control"] == "no-store"
    first = result.json()["items"][0]
    assert first["status"] == "pending" and first["content"] == data["content"]
    assert not {"sealed", "author", "reviewer"} & first.keys()
    assert (await call("hr", "submit", **data)).status_code == 403
    other = {"organisation_id": str(companies[1])}
    assert (await call("owner", **other)).json()["items"] == []
    ref = reference(first)
    assert (await call("owner", "approve", **ref, **other)).status_code == 403
    assert (await call("hr", "approve", **ref)).status_code == 403
    assert (
        await call("owner", "approve", **ref, content=data["content"])
    ).status_code == 400
    assert (await call("owner", "return", **ref, reason="terms")).status_code == 200
    data["version"] = 2
    data["content"]["location"] = "Abuja"
    second = (await call("hr", "submit", **data)).json()["items"][0]
    assert (await call("owner", "approve", **ref)).status_code == 403
    assert (await call("owner", "approve", **(ref | {"version": 2}))).status_code == 403
    ref = reference(second)
    attempts = await asyncio.gather(
        *(call("owner", "approve", **ref) for _ in range(2))
    )
    assert sorted(a.status_code for a in attempts) == [200, 403]
    assert (await call("hr")).json()["items"][0]["status"] == "approved"
    assert (await call("hr", "submit", **(data | {"version": 3}))).status_code == 403
    assert (await call("owner", "withdraw", **ref)).status_code == 200
    history = (await call("hr", "history", vacancy_id=data["vacancy_id"])).json()[
        "items"
    ]
    assert [r["status"] for r in history] == ["withdrawn", "returned"]
    assert history[1]["reason"] == "terms"
    async with account[2].begin() as db:
        assert not await db.scalar(
            text(
                "SELECT has_table_privilege(current_user,'vacancy_versions','SELECT,UPDATE,DELETE,INSERT')"
            )
        )


async def test_vacancy_review_integrity(vacancy_review, account):
    call, _ = vacancy_review
    row = (await call("hr", "submit", **posting())).json()["items"][0]
    async with account[1].begin() as db:
        raw = await db.scalar(
            text(
                "UPDATE vacancy_versions SET closes_on=closes_on+1 WHERE receipt=:id RETURNING sealed"
            ),
            {"id": row["receipt"]},
        )
        assert b"Python developer" not in raw
    assert (await call("owner", "approve", **reference(row))).status_code == 503
    async with account[1].begin() as db:
        assert (
            await db.scalar(
                text("SELECT status FROM vacancy_versions WHERE receipt=:id"),
                {"id": row["receipt"]},
            )
            == "pending"
        )
