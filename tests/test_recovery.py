import asyncio
from uuid import uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import text

from easehr.modules.authentication import recovery as rec
from easehr.modules.authentication.login import start_login
from easehr.modules.authentication.sessions import Login, issue

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def open_case(service, team):
    target, hr, _ = team
    result = await rec.review(service, hr, rec.Request(**target, evidence="in_person"))
    return {**target, "case_id": result["case_id"]}


async def test_review_limits_and_dispute(mfa, recovery_team, account, setup_key):
    service, uid, password, _ = mfa
    target, hr, security = recovery_team
    request = rec.Request(**target, evidence="in_person")
    assert not await rec.review(service, security, request)
    assert not await rec.review(service, "", request)
    args = await open_case(service, recovery_team)
    assert not await rec.review(service, hr, request)
    callback = rec.Review(**args, evidence="verified_callback")
    assert not await rec.review(
        service, security, callback.model_copy(update={"member_id": uuid4()})
    )
    results = await asyncio.gather(
        *(rec.review(service, security, callback) for _ in range(2))
    )
    assert sum(bool(i) for i in results) == 1
    assert not await start_login(
        service,
        Login(email=f"{uid}@example.com", password=password, code=setup_key[0].code),
        "",
        "",
    )
    assert not await rec.claim(
        service, rec.Dispute(case_id=args["case_id"], password=SecretStr("wrong"))
    )
    assert await rec.claim(
        service, rec.Dispute(case_id=args["case_id"], password=password)
    ) == {"state": "disputed"}
    assert not await rec.review(service, hr, request)
    async with account[1].begin() as db:
        actions = list(
            await db.scalars(
                text(
                    "SELECT action FROM recovery_events WHERE case_id=:id ORDER BY occurred_at"
                ),
                {"id": args["case_id"]},
            )
        )
        assert actions == ["in_person", "verified_callback", "claim_denied", "disputed"]
        assert list(
            await db.scalars(
                text(
                    "SELECT kind FROM security_log WHERE reference=:cid AND organisation_id=:org ORDER BY seq"
                ),
                {"cid": args["case_id"], "org": args["organisation_id"]},
            )
        ) == ["recovery_in_person", "recovery_claim_denied", "recovery_disputed"]


@pytest.mark.parametrize(
    "change", ["suspend", "second_company", "stale", "weak", "privileged"]
)
async def test_deny_unsafe_recovery(mfa, recovery_team, account, companies, change):
    service, uid, *_ = mfa
    target, hr, _ = recovery_team
    async with account[1].begin() as db:
        if change == "weak":
            actor = await db.scalar(
                text(
                    "SELECT user_id FROM memberships WHERE role='hr' AND organisation_id=:org"
                ),
                {"org": companies[0]},
            )
            hr = (await issue(db, actor, "passkey", "", "")).secret.get_secret_value()
        else:
            sql = {
                "suspend": "UPDATE memberships SET suspended=true WHERE user_id=:uid",
                "second_company": "INSERT INTO memberships(organisation_id,user_id,role,display_name) VALUES(:blue,:uid,'employee','Ada')",
                "stale": "UPDATE login_sessions SET created_at=now()-interval '6 minutes' WHERE user_id IN (SELECT user_id FROM memberships WHERE role='hr' AND organisation_id=:org)",
                "privileged": "UPDATE memberships SET role='manager' WHERE user_id=:uid",
            }[change]
            await db.execute(
                text(sql), {"uid": uid, "blue": companies[1], "org": companies[0]}
            )
    assert not await rec.review(
        service, hr, rec.Request(**target, evidence="in_person")
    )


async def test_approver_removed_and_mail_failure(mfa, recovery_team, account):
    service, uid, *_ = mfa
    _, hr, security = recovery_team
    args = await open_case(service, recovery_team)
    callback = rec.Review(**args, evidence="verified_callback")
    original = service.notify

    async def offline(*args):
        raise TimeoutError

    service.notify = offline
    with pytest.raises(TimeoutError):
        await rec.review(service, security, callback)
    service.notify = original
    assert await rec.review(service, security, callback)
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE memberships SET security_reviewer=false WHERE organisation_id=:org AND security_reviewer"
            ),
            {"org": args["organisation_id"]},
        )
        assert (
            await db.scalar(
                text("SELECT state FROM recovery_cases WHERE user_id=:uid"),
                {"uid": uid},
            )
            == "disputed"
        )
    assert not await rec.review(
        service, hr, rec.Review(**args, evidence="supervised_handoff")
    )


async def test_cancel_before_hold(mfa, recovery_team, account):
    service, _, *_ = mfa
    _, hr, security = recovery_team
    args = await open_case(service, recovery_team)
    assert await rec.review(service, hr, rec.Review(**args, evidence="cancel")) == {
        "state": "cancelled"
    }
    assert not await rec.review(
        service, security, rec.Review(**args, evidence="verified_callback")
    )
    for factory in (*account[2:], service.sessions):
        async with factory.begin() as db:
            assert not await db.scalar(
                text(
                    "SELECT has_table_privilege(current_user,'public.recovery_events','INSERT,UPDATE,DELETE,SELECT,TRUNCATE')"
                )
            )
            if factory is not service.sessions:
                assert not await db.scalar(
                    text(
                        "SELECT has_function_privilege(current_user,'public.recovery_scope(uuid,uuid,uuid,uuid)','EXECUTE') OR has_table_privilege(current_user,'public.recovery_cases','SELECT,UPDATE,INSERT,DELETE')"
                    )
                )


async def test_expired_handoff_needs_new_review(mfa, recovery_team, account, setup_key):
    service, uid, password, _ = mfa
    target, hr, security = recovery_team
    args = await open_case(service, recovery_team)
    callback = rec.Review(**args, evidence="verified_callback")
    assert await rec.review(service, security, callback)
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE recovery_cases SET ready_at=now()-interval '1 minute' WHERE user_id=:uid"
            ),
            {"uid": uid},
        )
    release = rec.Review(**args, evidence="supervised_handoff")
    handoff = await rec.review(service, hr, release)
    async with account[1].begin() as db:
        await db.execute(
            text("UPDATE recovery_cases SET deadline=now() WHERE user_id=:uid"),
            {"uid": uid},
        )
    assert not await rec.claim(
        service,
        rec.Redeem(case_id=args["case_id"], password=password, code=handoff["code"]),
    )
    new = await rec.review(service, hr, rec.Request(**target, evidence="in_person"))
    assert new["state"] == "rechecking"
    assert not await rec.review(service, security, callback)
    assert not await service.verify(uid, password, setup_key[0].code)
    assert await rec.review(
        service,
        security,
        rec.Review(**target, case_id=new["case_id"], evidence="verified_callback"),
    )


async def test_supervised_authenticator_replacement(
    mfa, recovery_team, account, setup_key
):
    import pyotp

    service, uid, password, _ = mfa
    _, hr, security = recovery_team
    args = await open_case(service, recovery_team)
    assert await rec.review(
        service, security, rec.Review(**args, evidence="verified_callback")
    )
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE recovery_cases SET ready_at=now()-interval '1 minute' WHERE user_id=:uid"
            ),
            {"uid": uid},
        )
    handoff = await rec.review(
        service, hr, rec.Review(**args, evidence="supervised_handoff")
    )
    request = rec.Redeem(
        case_id=args["case_id"], password=password, code=handoff["code"]
    )
    setup = await rec.claim(service, request)
    assert not await rec.claim(service, request)
    confirm = rec.Confirm(
        case_id=args["case_id"],
        ticket=setup["ticket"],
        code=pyotp.parse_uri(setup["uri"]).now(),
    )
    result = await rec.finish_recovery(service, confirm)
    assert result["state"] == "complete" and len(result["backups"]) == 10
    assert not await rec.finish_recovery(service, confirm)
    async with account[1].begin() as db:
        assert not await db.scalar(
            text("SELECT count(*) FROM login_sessions WHERE user_id=:uid"), {"uid": uid}
        )
