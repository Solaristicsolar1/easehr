import pytest
from sqlalchemy import text


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_attendance_keys(schedule_api, attendance_keys, companies, account, mfa):
    post = schedule_api
    target = {"member_id": str(companies[-1])}

    async def key(role="self", action="view", **fields):
        return await post(
            role,
            action,
            "attendance-keys",
            **(target if role == "hr" else {}),
            **fields,
        )

    for role in ("manager", "security", "owner"):
        assert (await key(role)).status_code == 403
    assert (await key(organisation_id=str(companies[1]))).status_code == 403
    assert (await key("self", "request", version=0)).status_code == 403
    assert (
        await post("owner", "policy", "attendance", version=0, choice="optional")
    ).status_code == 200
    assert (
        await post(
            "hr",
            "assign",
            "attendance",
            version=1,
            revision=0,
            choice="remote",
            **target,
        )
    ).status_code == 200
    assert (await key("synced", "request", version=0)).status_code == 403
    assert (
        await key("self", "request", version=0, key_id=str(attendance_keys[0]))
    ).status_code == 400
    assert (await key()).json()["can_request"]
    pending = await key("self", "request", version=0)
    assert pending.status_code == 200, pending.text
    ref = pending.json()["reference"]
    assert ref and pending.json()["state"] == "pending"
    assert (await key("spare")).json()["reference"] is None
    hr = await key("hr")
    assert (
        hr.json()["reference"] is None
        and "Private key" not in hr.text
        and str(attendance_keys[0]) not in hr.text
    )
    assert (
        await key("self", "approve", version=1, reference=ref, **target)
    ).status_code == 403
    wrong = ("0" if ref[0] != "0" else "1") + ref[1:]
    assert (await key("hr", "approve", version=1, reference=wrong)).status_code == 403
    assert (await key("hr", "approve", version=1, reference=ref)).json()[
        "state"
    ] == "approved"
    assert (await key("hr", "approve", version=1, reference=ref)).status_code == 403
    assert (await key()).json()["current_key"]
    assert not (await key("spare")).json()["current_key"]
    assert (await key("spare", "revoke", version=2)).json()["state"] == "revoked"
    assert (await key("self", "request", version=3)).status_code == 403
    assert (await key("spare", "request", version=3)).json()["state"] == "pending"
    assert (await key("hr", "revoke", version=2)).status_code == 403
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE attendance_key_events SET recorded_at=now()-interval '16 minutes' WHERE organisation_id=:org AND version=4"
            ),
            {"org": companies[0]},
        )
    assert (await key("hr")).json()["state"] == "inactive"
    assert (await key("hr", "revoke", version=4)).json()["state"] == "revoked"
    for factory in (*account[2:], mfa[0].sessions):
        async with factory.begin() as db:
            assert not await db.scalar(
                text(
                    "SELECT has_table_privilege(current_user,'attendance_key_events','SELECT,INSERT,UPDATE,DELETE,TRUNCATE')"
                )
            )


@pytest.mark.anyio
async def test_attendance_key_policy_and_loss(
    schedule_api, attendance_keys, companies, account
):
    post = schedule_api
    target = {"member_id": str(companies[-1])}

    async def view():
        return (await post("hr", "view", "attendance-keys", **target)).json()

    assert (
        await post("owner", "policy", "attendance", version=0, choice="required")
    ).status_code == 200
    for revision, choice in enumerate(["exempt", "remote"]):
        assert (
            await post(
                "hr",
                "assign",
                "attendance",
                version=1,
                revision=revision,
                choice=choice,
                **target,
            )
        ).status_code == 200
        if choice == "exempt":
            assert (
                await post("self", "request", "attendance-keys", version=0)
            ).status_code == 403
    pending = (await post("self", "request", "attendance-keys", version=0)).json()
    assert (
        await post(
            "hr",
            "assign",
            "attendance",
            version=1,
            revision=2,
            choice="field",
            **target,
        )
    ).status_code == 200
    assert (await view())["state"] == "inactive"
    assert (
        await post(
            "hr",
            "approve",
            "attendance-keys",
            version=1,
            reference=pending["reference"],
            **target,
        )
    ).status_code == 403
    again = (await post("self", "request", "attendance-keys", version=1)).json()
    assert (
        await post(
            "hr",
            "approve",
            "attendance-keys",
            version=2,
            reference=again["reference"],
            **target,
        )
    ).status_code == 200
    async with account[1].begin() as db:
        await db.execute(
            text("DELETE FROM passkeys WHERE id=:key"), {"key": attendance_keys[0]}
        )
    assert (await view())["state"] == "inactive"
    assert (
        await post("owner", "policy", "attendance", version=1, choice="off")
    ).status_code == 200
    assert (await post("hr", "revoke", "attendance-keys", version=3, **target)).json()[
        "state"
    ] == "revoked"
