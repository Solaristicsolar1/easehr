"""Email ownership only. These routes never create a login session."""

import base64
import logging
import re
from hashlib import sha256
from ipaddress import IPv6Address, ip_address
from typing import Annotated

from asyncpg import PostgresError
from fastapi import APIRouter, Depends, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, SecretStr, field_validator
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from easehr.database.session import get_db_session
from easehr.modules.authentication.email_verification import consume_verification
from easehr.modules.users.schemas import UserCreate

logger = logging.getLogger(__name__)
Session = Annotated[AsyncSession, Depends(get_db_session)]
HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


class VerificationMessage(BaseModel):
    message: str


class VerificationError(BaseModel):
    detail: str


POST_ERRORS = {
    status: {"model": VerificationError} for status in (400, 413, 415, 422, 429, 503)
}
POST_ERRORS[429]["headers"] = {
    "Retry-After": {
        "description": "Seconds before retrying",
        "schema": {"type": "integer"},
    }
}


class VerificationRequest(UserCreate):
    """Reuse the same ASCII email rules as user creation."""


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    token: SecretStr

    @field_validator("token")
    @classmethod
    def validate_token(cls, value: SecretStr) -> SecretStr:
        if not re.fullmatch(r"[0-9a-f]{64}", value.get_secret_value()):
            raise ValueError("Invalid verification token")
        return value


def source_key(request: Request) -> bytes:
    # Use the ASGI peer. Only a trusted server may rewrite this behind a proxy.
    try:
        peer = ip_address(request.client.host) if request.client else None
    except ValueError:
        peer = None
    if isinstance(peer, IPv6Address):
        if peer.ipv4_mapped is None:
            return peer.packed[:8]
        peer = peer.ipv4_mapped
    return peer.packed if peer else b"unknown"


def reject(code: int, detail: str) -> JSONResponse:
    return JSONResponse({"detail": detail}, status_code=code, headers=HEADERS)


class VerificationRoute(APIRoute):
    """Count attempts before parsing JSON and never echo validation input."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def guarded(request: Request) -> Response:
            try:
                if request.method == "POST":
                    async with request.app.state.session_factory.begin() as db:
                        allowed = await db.scalar(
                            text(
                                "SELECT public.allow_verification_source(:peer,:confirm)"
                            ),
                            {
                                "peer": source_key(request),
                                "confirm": self.path.endswith("/confirm"),
                            },
                        )
                    if not allowed:
                        logger.info("verification.rate_limited")
                        response = reject(429, "Try again later.")
                        response.headers["Retry-After"] = "60"
                        return response
                    if (
                        request.headers.get("content-type", "")
                        .split(";")[0]
                        .strip()
                        .lower()
                        != "application/json"
                    ):
                        return reject(415, "Send JSON.")
                    size = request.headers.get("content-length", "")
                    if not re.fullmatch(r"[0-9]{1,8}", size) or int(size) > 2048:
                        return reject(413, "Send a JSON body of at most 2048 bytes.")
                    if request.url.query:
                        return reject(400, "Send fields in the JSON body.")
                response = await handler(request)
            except RequestValidationError:
                return reject(422, "Invalid verification input.")
            except (SQLAlchemyError, PostgresError, OSError):
                logger.error("verification.unavailable")
                return reject(503, "Verification unavailable.")
            response.headers.update(HEADERS)
            return response

        return guarded


router = APIRouter(
    prefix="/api/v1/auth/email-verification",
    tags=["Email verification"],
    route_class=VerificationRoute,
)


@router.post("/request", status_code=202, responses=POST_ERRORS)
@router.post("/resend", status_code=202, responses=POST_ERRORS)
async def request_verification(
    payload: VerificationRequest, session: Session
) -> VerificationMessage:
    async with session.begin():
        await session.execute(
            text("SELECT public.request_email_verification(:email)"),
            {"email": payload.email},
        )
    logger.info("verification.request_received")
    return VerificationMessage(
        message="If the address is eligible, a verification email will be sent."
    )


@router.post("/confirm", response_model=VerificationMessage, responses=POST_ERRORS)
async def confirm(
    payload: Confirmation, session: Session
) -> VerificationMessage | JSONResponse:
    async with session.begin():
        verified = await consume_verification(session, payload.token)
    if not verified:
        logger.info("verification.rejected")
        return reject(400, "Invalid or expired verification link.")
    logger.info("verification.confirmed")
    return VerificationMessage(message="Email verified.")


_SCRIPT = """
const token = new URLSearchParams(location.hash.slice(1)).get('token');
history.replaceState(null, '', location.pathname);
const button = document.querySelector('button');
const note = document.querySelector('#note');
if (/^[a-f0-9]{64}$/.test(token)) {
  button.disabled = false;
  note.textContent = 'Only confirm if you requested this email.';
} else {
  note.textContent = 'Open the latest link in your email.';
}
button.onclick = async () => {
  button.disabled = true;
  note.textContent = 'Checking your link…';
  try {
    const response = await fetch(location.pathname, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({token}), credentials: 'omit', redirect: 'error'
    });
    if (response.status === 200) {
      note.textContent = 'Email verified. You can close this page.';
    } else if (response.status === 400 || response.status === 422) {
      note.textContent = 'This link is invalid or expired. Request a new one.';
    } else {
      throw new Error();
    }
  } catch {
    note.textContent = 'Please wait a minute and try again.';
    button.disabled = false;
  }
};
"""
_STYLE = """
body { margin:0; display:grid; place-items:center; min-height:100svh;
       font:1rem/1.55 system-ui,sans-serif; color:#19354a; background:#edf5f5 }
main { max-width:26rem; margin:1rem; padding:clamp(1.5rem,6vw,3rem);
       background:white; border-radius:1rem; box-shadow:0 8px 40px #18364612 }
strong { color:#00675b; font-size:1.25rem }
h1 { font-size:1.65rem; line-height:1.2; margin:1.5rem 0 .5rem }
p { margin:.5rem 0 1.5rem }
button { background:#00675b; color:white; border:0; border-radius:.5rem;
         padding:.85rem 1.25rem; font:inherit; font-weight:600; cursor:pointer }
button:disabled { background:#526675; cursor:default }
"""


def _csp_hash(content: str) -> str:
    return base64.b64encode(sha256(content.encode()).digest()).decode()


@router.get("/confirm", response_class=HTMLResponse, include_in_schema=False)
async def confirmation_page() -> HTMLResponse:
    return HTMLResponse(
        f"""<!doctype html><html lang="en"><meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Verify your email | EaseHive HR</title>
        <style>{_STYLE}</style>
        <main><strong>EaseHive HR</strong><h1>Verify your email address</h1>
        <p role="status" id="note">Enable JavaScript to verify your email.</p>
        <button disabled>Confirm my email</button></main>
        <script>{_SCRIPT}</script></html>""",
        headers={
            "Content-Security-Policy": f"default-src 'none'; script-src 'sha256-{_csp_hash(_SCRIPT)}'; "
            f"style-src 'sha256-{_csp_hash(_STYLE)}'; "
            "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
        },
    )
