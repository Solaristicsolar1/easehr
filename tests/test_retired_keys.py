import httpx
import pytest
from sqlalchemy import text

from easehr.modules.authentication.account_app import app
from easehr.modules.authentication.login import ORIGIN

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def test_database_privileges(account):
    for factory in account[2:]:
        async with factory.begin() as db:
            assert not await db.scalar(
                text("""
                SELECT has_table_privilege(current_user,'public.passkeys','SELECT,INSERT,DELETE,UPDATE')
                OR has_table_privilege(current_user,'public.passkey_challenges','SELECT,INSERT,DELETE,UPDATE')
                OR has_function_privilege(current_user,'public.lock_passkey_user(uuid)','EXECUTE')
            """)
            )


async def test_local_origin():
    async with httpx.AsyncClient(
        base_url=ORIGIN, transport=httpx.ASGITransport(app=app)
    ) as client:
        assert (
            await client.post(
                "/start", json={}, headers={"Origin": "http://localhost:8766"}
            )
        ).status_code == 403
        assert (
            await client.get("/", headers={"Host": "example.com"})
        ).status_code == 403
        page = await client.get("/login")
        assert page.headers["cache-control"] == "no-store"
        assert "frame-ancestors 'none'" in page.headers["content-security-policy"]

        for path in ("/start", "/finish", "/login/finish", "/keys/add"):
            response = await client.post(path, json={}, headers={"Origin": ORIGIN})
            assert response.status_code == 404
            assert "set-cookie" not in response.headers
