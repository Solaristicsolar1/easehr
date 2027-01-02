from uuid import uuid4

import pytest
from sqlalchemy import text

from easehr.modules.authentication.sessions import COOKIE

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def test_onboarding_agent_boundaries(
    schedule_api,
    policy_library,
    policy_provider,
    attendance_api,
    workforce,
    companies,
    account,
    monkeypatch,
):
    org, blue, *_ = companies
    call, enable, _ = policy_library
    await enable()
    row = (
        await call(
            "hr",
            "submit",
            content={"title": "Onboarding", "body": "Close the garden gate."},
            version=1,
        )
    ).json()["items"][0]
    assert (
        await call(
            "owner",
            "approve",
            **{k: row[k] for k in ("file_id", "policy_id", "version")},
        )
    ).status_code == 200
    assert (
        await schedule_api(
            "owner",
            "configure",
            "file-access",
            version=1,
            policies=True,
            policy_search=True,
            policy_ai=True,
            cvs=False,
            photos=False,
            directory_photos=False,
        )
    ).status_code == 200
    sent = []

    async def capture(address, action, secret, details):
        sent.append(address)

    monkeypatch.setattr(
        attendance_api._transport.app.state, "onboard", capture, raising=False
    )

    async def run(action, role="owner", **fields):
        return await schedule_api(role, action, "onboarding-agent", **fields)

    for role in ("hr", "self", "weak"):
        assert (await run("view", role)).status_code == 403
    assert (await run("view")).json() == {
        "mode": "disabled",
        "revision": 1,
        "pending": None,
    }
    cookie = {"cookie": f"{COOKIE}={workforce[-1]['owner']}"}
    sessions = (
        await attendance_api.post("/api/v1/auth/sessions", json={}, headers=cookie)
    ).json()["sessions"]
    cookie["x-easehr-session"] = next(s["id"] for s in sessions if s["current"])
    async with account[1].begin() as db:
        await db.execute(
            text("UPDATE organisations SET domain='green.example' WHERE id=:org"),
            {"org": org},
        )
    address = f"{uuid4()}@example.org"
    response = await attendance_api.post(
        "/api/v1/companies/invite",
        headers=cookie,
        json={
            "organisation_id": str(org),
            "role": "employee",
            "email": address,
            "display_name": "Ben",
            "position_id": workforce[2],
        },
    )
    assert response.status_code == 200, response.text
    item = response.json()["id"]
    try:
        assert (await run("check", id=item)).status_code == 403
        assert (await run("configure", revision=1, mode="observe")).json()[
            "pending"
        ] == 1
        assert (await run("check", id=item)).status_code == 403
        assert (await run("configure", revision=1, mode="approval")).status_code == 403
        assert (await run("configure", revision=2, mode="suggest")).status_code == 200
        assert (
            await run("check", id=item, organisation_id=str(blue))
        ).status_code == 403
        hits = (await run("check", id=item)).json()["matches"]
        assert hits[0]["citation"]["file_id"] == row["file_id"] and not policy_provider
        fields = {
            "id": item,
            "citations": [h["citation"] for h in hits],
            "fictional": True,
        }
        assert (
            await run("answer", **(fields | {"fictional": False}))
        ).status_code == 400
        assert (await run("answer", **fields)).json()[
            "sentence"
        ] == "Close the garden gate."
        assert (
            len(policy_provider) == 1
            and address not in str(policy_provider)
            and item not in str(policy_provider)
        )
        dispatch = {"id": item, "confirmed": True, "revision": 3}
        assert (await run("send", **dispatch)).status_code == 403
        assert (await run("configure", revision=3, mode="approval")).status_code == 200
        assert (await run("send", **dispatch)).status_code == 403
        dispatch["revision"] = 4
        assert (
            await run("send", **dispatch, email="other@example.org")
        ).status_code == 400
        assert (
            await run("send", **(dispatch | {"confirmed": False}))
        ).status_code == 403
        assert not sent
        assert (await run("send", **dispatch)).json() == {"sent": True}
        assert (await run("send", **dispatch)).status_code == 403
        assert sent == [address]
    finally:
        async with account[1].begin() as db:
            await db.execute(
                text("DELETE FROM invitations WHERE organisation_id=:org"), {"org": org}
            )
