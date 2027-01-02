import asyncio
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text

from easehr.modules.authentication.account_app import app
from easehr.modules.authentication.login import ORIGIN
from easehr.modules.authentication.sessions import COOKIE, issue
from easehr.modules.organisations.ownership import Decision, decide

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def team(account, mfa, recovery_team, companies):
    target, hr, security = recovery_team
    uid, owner, *_ = account
    org = target["organisation_id"]
    async with owner.begin() as db:
        await db.execute(
            text("UPDATE memberships SET role='admin' WHERE id=:m"),
            {"m": target["member_id"]},
        )
        members = (
            await db.execute(
                text(
                    "SELECT role,id,user_id,security_reviewer FROM memberships WHERE organisation_id=:org"
                ),
                {"org": org},
            )
        ).all()
        boss = next(m.user_id for m in members if m.role == "root_owner")
        await db.execute(
            text(
                "INSERT INTO password_credentials(user_id,password_hash) SELECT :boss,password_hash FROM password_credentials WHERE user_id=:uid"
            ),
            {"boss": boss, "uid": uid},
        )
        await db.execute(
            text(
                "DELETE FROM verification_limits WHERE bucket=sha256('local-passkeys'::bytea)"
            )
        )
    async with mfa[0].sessions.begin() as db:
        issued = [
            (
                await issue(db, user, method, "", "", bound_pair=method == "passkey")
            ).secret.get_secret_value()
            for user, method in ((boss, "totp"), (uid, "totp"), (boss, "passkey"))
        ]
    cookies = {
        "owner": issued[0],
        "successor": issued[1],
        "weak": issued[2],
        "hr": hr,
        "security": security,
    }
    ids = {
        "organisation_id": org,
        "nominee": target["member_id"],
        "hr": next(m.id for m in members if m.role == "hr"),
        "security": next(m.id for m in members if m.security_reviewer),
    }
    notices = []

    async def notify(address, company, result):
        assert company == org
        notices.append((address, result["state"]))

    async def step(actor, action, plan=None, send=notify, **changes):
        fields = {"organisation_id": org, "action": action}
        if action != "cancel":
            fields["nominee"] = ids["nominee"]
        if action == "designate":
            fields.update(ids)
        if plan:
            fields["plan_id"] = plan["plan_id"]
        fields.update(changes)
        return await decide(mfa[0], cookies[actor], Decision(**fields), send)

    try:
        yield step, ids, cookies, notices
    finally:
        async with owner.begin() as db:
            await db.execute(
                text("DELETE FROM password_credentials WHERE user_id=:boss"),
                {"boss": boss},
            )


async def ready(account, plan):
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE ownership_plans SET ready_at=now()-interval '1 minute' WHERE id=:id"
            ),
            {"id": plan["plan_id"]},
        )


async def test_emergency(team, account, companies):
    step, ids, _, notices = team
    plan = await step("owner", "designate")
    assert plan["state"] == "standby" and "addresses" not in plan
    assert len(notices) == 4
    assert not await step("hr", "verify_authority", plan)
    await ready(account, plan)
    assert not await step("security", "verify_authority", plan)
    assert not await step("hr", "verify_authority", plan, nominee=uuid4())
    assert not await step("hr", "verify_authority", plan, organisation_id=companies[1])
    assert (await step("hr", "verify_authority", plan))["state"] == "review"
    assert not await step("hr", "confirm_independently", plan)
    assert not await step("successor", "confirm_independently", plan)
    assert (await step("security", "confirm_independently", plan))["state"] == "holding"
    assert not await step("successor", "accept", plan)
    await ready(account, plan)
    assert not await step("security", "accept", plan)
    results = await asyncio.gather(
        *(step("successor", "accept", plan) for _ in range(2))
    )
    assert sum(bool(r) for r in results) == 1
    async with account[1].begin() as db:
        assert (
            await db.scalar(
                text(
                    "SELECT id FROM memberships WHERE organisation_id=:org AND role='root_owner'"
                ),
                {"org": companies[0]},
            )
            == ids["nominee"]
        )
        assert (
            await db.scalar(
                text(
                    "SELECT count(*) FROM memberships WHERE organisation_id=:org AND suspended"
                ),
                {"org": companies[0]},
            )
            == 1
        )
        assert (
            await db.scalar(
                text(
                    "SELECT count(*) FROM memberships WHERE organisation_id=:org AND role='root_owner' AND NOT suspended"
                ),
                {"org": companies[1]},
            )
            == 1
        )
        assert list(
            await db.scalars(
                text(
                    "SELECT action FROM ownership_events WHERE plan_id=:id ORDER BY occurred_at"
                ),
                {"id": plan["plan_id"]},
            )
        ) == ["designate", "verify_authority", "confirm_independently", "accept"]
        assert not await db.scalar(
            text("SELECT count(*) FROM login_sessions WHERE user_id=:uid"),
            {"uid": account[0]},
        )


async def test_planned_transfer_rolls_back_on_failed_notice(team, account):
    step, ids, *_ = team
    assert not await step("weak", "plan")
    assert not await step("security", "plan")
    assert not await step("owner", "plan", nominee=ids["security"])
    plan = await step("owner", "plan")
    assert not await step("owner", "designate")
    assert not await step("successor", "accept", plan)
    await ready(account, plan)

    async def offline(*args):
        raise TimeoutError

    with pytest.raises(TimeoutError):
        await step("successor", "accept", plan, send=offline)
    async with account[1].begin() as db:
        assert (
            await db.scalar(
                text("SELECT role FROM memberships WHERE id=:m"), {"m": ids["nominee"]}
            )
            == "admin"
        )
    assert (await step("successor", "accept", plan))["state"] == "complete"


@pytest.mark.parametrize(
    "change", ["suspended", "restored", "expired", "stale", "veto"]
)
async def test_stop_unsafe_transfer(team, account, change):
    step, ids, *_ = team
    plan = await step("owner", "designate")
    await ready(account, plan)
    if change == "suspended":
        assert (await step("owner", "suspend_admin"))["state"] == "suspended"
    elif change == "veto":
        assert (await step("security", "cancel", plan))["state"] == "cancelled"
    else:
        async with account[1].begin() as db:
            if change == "restored":
                for value in (False, True):
                    await db.execute(
                        text(
                            "UPDATE memberships SET security_reviewer=:value WHERE id=:id"
                        ),
                        {"id": ids["security"], "value": value},
                    )
            elif change == "expired":
                await db.execute(
                    text("UPDATE ownership_plans SET expires_at=now() WHERE id=:id"),
                    {"id": plan["plan_id"]},
                )
            else:
                await db.execute(
                    text(
                        "UPDATE login_sessions SET created_at=now()-interval '6 minutes' WHERE user_id IN (SELECT user_id FROM memberships WHERE id=:id)"
                    ),
                    {"id": ids["hr"]},
                )
    assert not await step("hr", "verify_authority", plan)
    assert not await step("successor", "accept", plan)


async def test_ownership_route(team, account, mfa, monkeypatch):
    _, ids, cookies, notices = team

    async def notify(address, company, result):
        notices.append(address)

    monkeypatch.setattr(app.state, "service", mfa[0], raising=False)
    monkeypatch.setattr(app.state, "ownership_notice", notify, raising=False)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url=ORIGIN,
        headers={"origin": ORIGIN},
    ) as client:
        payload = {"action": "designate", **{k: str(v) for k, v in ids.items()}}
        assert (await client.post("/ownership", json=payload)).status_code == 403
        client.cookies.set(COOKIE, cookies["owner"])
        assert (
            await client.post("/ownership", json={**payload, "actor": str(uuid4())})
        ).status_code == 400
        assert (
            await client.post(
                "/ownership", json=payload, headers={"origin": "https://example.com"}
            )
        ).status_code == 403
        result = await client.post("/ownership", json=payload)
        assert result.json()["state"] == "standby"
        assert len(notices) == 4 and "@example.com" not in result.text
        assert result.headers["cache-control"] == "no-store"
    for factory in (*account[2:], mfa[0].sessions):
        async with factory.begin() as db:
            for name in ("ownership_plans", "ownership_events"):
                assert not await db.scalar(
                    text(
                        "SELECT has_table_privilege(current_user,CAST(:name AS text),'SELECT,UPDATE,DELETE,INSERT,TRUNCATE')"
                    ),
                    {"name": name},
                )
            assert await db.scalar(
                text(
                    "SELECT has_function_privilege(current_user,'public.ownership_step(uuid,uuid,text,uuid,uuid,uuid,uuid)','EXECUTE')"
                )
            ) is (factory is mfa[0].sessions)


async def test_veto_during_hold_and_no_mail(team, account):
    step, _, _, _ = team
    plan = await step("owner", "designate")
    await ready(account, plan)
    assert await step("hr", "verify_authority", plan)
    assert await step("security", "confirm_independently", plan)

    async def offline(*args):
        raise TimeoutError

    assert (await step("owner", "cancel", plan, send=offline))["state"] == "cancelled"
    await ready(account, plan)
    assert not await step("successor", "accept", plan)
    assert not await step("security", "suspend_admin")


async def test_ownership_notice(team, monkeypatch):
    from easehr.integrations.email.config import LocalEmailSettings
    from easehr.integrations.email.smtp import LocalSmtpTransport

    step, ids, _, _ = team
    mailer = LocalSmtpTransport(LocalEmailSettings())
    messages = []
    monkeypatch.setattr(mailer, "_send", messages.append)
    plan = await step("owner", "designate", send=mailer.notify_ownership)
    assert len(messages) == 4
    for message in messages:
        body = message.get_body(preferencelist=("plain",)).get_content()
        assert plan["plan_id"] in body and str(ids["nominee"]) in body
        assert "@example.com" not in body


async def test_security_review(team, account, mfa, companies, monkeypatch):

    step, ids, cookies, _ = team
    plan = await step("owner", "designate")
    org = {"organisation_id": str(ids["organisation_id"])}
    monkeypatch.setattr(app.state, "service", mfa[0], raising=False)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url=ORIGIN,
        headers={"origin": ORIGIN},
    ) as client:

        async def post(actor, payload, action="activity"):
            return await client.post(
                "/security/" + action,
                json=payload,
                headers={"cookie": f"{COOKIE}={cookies[actor]}"},
            )

        for blocked in ("hr", "weak", "successor"):
            assert (await post(blocked, org)).status_code == 403
        assert (
            await post("security", {"organisation_id": str(companies[1])})
        ).status_code == 403
        assert (await post("security", {})).json() == {"incidents": []}
        result = await post("security", org)
        assert result.status_code == 200 and "@example.com" not in result.text
        (incident,) = result.json()["incidents"]
        assert (
            incident["kind"] == "ownership_designate"
            and incident["reference"] == plan["plan_id"]
        )
        assert (await post("security", {**org, "before": incident["seq"]})).json() == {
            "incidents": []
        }
        change = {
            **org,
            "incident_id": incident["incident_id"],
            "action": "acknowledged",
        }
        assert (
            await post(
                "owner", {**change, "organisation_id": str(companies[1])}, "triage"
            )
        ).status_code == 403
        assert (
            await post("security", {**change, "action": "resolved"}, "triage")
        ).status_code == 403
        results = await asyncio.gather(
            *(post("security", change, "triage") for _ in range(2))
        )
        assert sorted(r.status_code for r in results) == [200, 403]
        assert (
            await post("security", {**change, "action": "escalated"}, "triage")
        ).status_code == 200
        close = {**change, "action": "resolved"}
        assert (await post("owner", close, "triage")).status_code == 403
        assert (await post("security", close, "triage")).status_code == 200
        assert (await post("security", close, "triage")).status_code == 403
        (latest,) = (await post("owner", org)).json()["incidents"]
        assert [h["phase"] for h in latest["history"]] == [
            "open",
            "acknowledged",
            "escalated",
            "resolved",
        ]
        async with account[1].begin() as db:
            await db.execute(
                text("UPDATE memberships SET security_reviewer=false WHERE id=:id"),
                {"id": ids["security"]},
            )
        assert (await post("security", org)).status_code == 403


async def test_security_stale_session(team, account, mfa):
    step, ids, cookies, _ = team
    assert await step("owner", "plan")
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE login_sessions SET created_at=now()-interval '6 minutes' WHERE user_id=(SELECT user_id FROM memberships WHERE id=:m)"
            ),
            {"m": ids["security"]},
        )
    from easehr.modules.authentication.sessions import authenticate

    async with mfa[0].sessions.begin() as db:
        current, _, _ = await authenticate(db, cookies["security"])
        params = {"sid": current.id, "org": ids["organisation_id"]}
        listing = await db.scalar(
            text("SELECT public.security_review(:sid,:org,NULL,'list',NULL)"), params
        )
        assert not await db.scalar(
            text(
                "SELECT public.security_review(:sid,:org,:ticket,'acknowledged',NULL)"
            ),
            {**params, "ticket": listing["incidents"][0]["incident_id"]},
        )
