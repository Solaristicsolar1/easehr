"""Local role switching must never become a normal account endpoint."""

import os
import secrets
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from easehr.modules.authentication.sessions import COOKIE


@pytest.fixture(autouse=True)
def practice_imports(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.skipif(
    os.getenv("EASEHR_TEST_WEB") != "1", reason="requires npm run build"
)
def test_practice_guard(clean_env, monkeypatch):
    from scripts.practice import check_settings

    for key in ("MIGRATOR_PASSWORD", "MFA_PASSWORD", "MFA_KEY"):
        monkeypatch.setenv("EASEHR_" + key, secrets.token_hex(32))
    with pytest.raises((RuntimeError, ValidationError)):
        check_settings()
    for key, value in (
        ("ENVIRONMENT", "testing"),
        ("DB_NAME", "easehr_test"),
        ("DB_PORT", "55432"),
        ("SMTP_PORT", "11025"),
    ):
        monkeypatch.setenv("EASEHR_" + key, value)
    check_settings()
    for key, value in (
        ("ENVIRONMENT", "development"),
        ("DB_NAME", "easehr"),
        ("DB_PORT", "5432"),
        ("DB_HOST", "remote.invalid"),
        ("SMTP_PORT", "1025"),
    ):
        with monkeypatch.context() as patch:
            patch.setenv("EASEHR_" + key, value)
            with pytest.raises(RuntimeError):
                check_settings()


@pytest.mark.anyio
@pytest.mark.skipif(
    os.getenv("EASEHR_TEST_WEB") != "1", reason="requires npm run build"
)
async def test_role_boundary(workforce, mfa, account, companies):
    from sqlalchemy import text

    from scripts.practice import DEMO_COOKIE, practice_app
    from scripts.serve_accounts import app as normal

    assert not any(route.path.startswith("/practice") for route in normal.routes)
    app = practice_app()
    app.state.service = mfa[0]
    async with account[1].begin() as db:
        owner = await db.scalar(
            text(
                "SELECT user_id FROM memberships WHERE organisation_id=:org AND role='root_owner'"
            ),
            {"org": companies[0]},
        )
    app.state.people = {"owner": owner, "employee": account[0]}
    origin = "http://localhost:8766"
    form = {"origin": origin, "content-type": "application/x-www-form-urlencoded"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=origin
    ) as api:
        path = "/practice/owner"
        assert (await api.get(path)).status_code == 405
        for headers in (
            {},
            {"origin": "http://localhost:8765"},
            {"host": "bad.invalid"},
            {"sec-fetch-site": "cross-site"},
        ):
            bad = {**form, **headers} if headers else {}
            assert (await api.post(path, headers=bad)).status_code == 403
        assert (await api.post("/practice/custom", headers=form)).status_code == 404
        assert (
            await api.post("/api/v1/auth/login", headers={"origin": origin}, json={})
        ).status_code == 404

        async def sessions(name, token):
            return await api.post(
                "/api/v1/auth/sessions",
                json={},
                headers={"origin": origin, "cookie": f"{name}={token}"},
            )

        assert (await sessions(COOKIE, workforce[-1]["owner"])).status_code == 401
        chosen = await api.post(path, headers=form)
        assert chosen.status_code == 303
        token = chosen.cookies[DEMO_COOKIE]
        assert (await sessions(DEMO_COOKIE, token)).status_code == 200
        changed = await api.post(
            "/practice/employee", headers={**form, "cookie": f"{DEMO_COOKIE}={token}"}
        )
        assert changed.status_code == 303
        assert (await sessions(DEMO_COOKIE, token)).status_code == 401
        assert (await sessions(COOKIE, workforce[-1]["owner"])).status_code == 401
