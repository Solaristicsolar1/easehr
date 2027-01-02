"""Password and authenticator login."""

from secrets import token_hex

from pydantic import SecretStr
from sqlalchemy import text

from easehr.modules.authentication.mfa import MfaService, quarantined
from easehr.modules.authentication.models import MfaFactor
from easehr.modules.authentication.passwords import hash_password, verify_password
from easehr.modules.authentication.sessions import Grant, Login, issue, record

ORIGIN = "http://localhost:8765"


async def start_login(
    service: MfaService, login: Login, agent: str, previous: str
) -> Grant | None:
    """Require a password and a fresh code from an active authenticator."""
    async with service.sessions.begin() as db:
        account = (
            await db.execute(
                text("SELECT * FROM public.login_account(:email)"),
                {"email": login.email},
            )
        ).one_or_none()
        if account is None:
            # Keep an Argon2 work cost for unknown, blocked and ineligible accounts.
            await hash_password(SecretStr(token_hex(32)))
            return None
        uid = account.uid
        if await quarantined(db, uid):
            await hash_password(SecretStr(token_hex(32)))
            return None
        if not await verify_password(login.password, SecretStr(account.credential)):
            await record(db, uid, "login_denied")
            return None
        now = await db.scalar(text("SELECT clock_timestamp()"))
        factor = await db.get(MfaFactor, uid)
        if factor is not None and factor.active_id is not None:
            verified, _ = service._apply(
                factor, "verify", login.code.get_secret_value(), None, now, False
            )
            if verified is True:
                return await issue(db, uid, "totp", agent, previous)
        await record(db, uid, "login_denied")
        return None
