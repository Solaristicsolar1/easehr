"""Local, explicit company succession. Never changes anyone's sign-in factors."""

import logging
from collections.abc import Awaitable, Callable
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy import text

from easehr.modules.authentication.mfa import MfaService
from easehr.modules.authentication.sessions import authenticate, record

logger = logging.getLogger(__name__)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    organisation_id: UUID
    action: Literal[
        "plan",
        "designate",
        "verify_authority",
        "confirm_independently",
        "accept",
        "cancel",
        "suspend_admin",
    ]
    plan_id: UUID | None = None
    nominee: UUID | None = None
    hr: UUID | None = None
    security: UUID | None = None

    @model_validator(mode="after")
    def exact_fields(self) -> Self:
        expected = {"plan_id"} if self.action == "cancel" else {"plan_id", "nominee"}
        if self.action in {"plan", "suspend_admin"}:
            expected = {"nominee"}
        if self.action == "designate":
            expected = {"nominee", "hr", "security"}
        if self.model_fields_set != {"organisation_id", "action"} | expected or any(
            getattr(self, k) is None for k in expected
        ):
            raise ValueError("Wrong approval fields")
        return self


async def decide(
    service: MfaService,
    cookie: str,
    decision: Decision,
    notify: Callable[[str, UUID, dict], Awaitable[None]],
) -> dict | None:
    async with service.sessions.begin() as db:
        # Serialize before locking the actor. Otherwise two different participants
        # could each hold a user lock while waiting for the other's decision.
        await db.execute(
            text(
                "SELECT pg_advisory_xact_lock(hashtextextended(CAST(:org AS text), 14))"
            ),
            {"org": str(decision.organisation_id)},
        )
        identity = await authenticate(db, cookie)
        if identity is None:
            return None
        current, _, _ = identity
        result = await db.scalar(
            text("""
            SELECT public.ownership_step(:sid,:organisation_id,:action,:plan_id,:nominee,:hr,:security)
        """),
            {"sid": current.id, **decision.model_dump()},
        )
        if not result:
            await record(db, current.user_id, "ownership_denied")
            return None
        addresses = result.pop("addresses")
        for address in addresses:
            try:
                await notify(address, decision.organisation_id, result)
            except (OSError, ValueError):
                # An unavailable mailbox cannot veto a protective stop.
                if decision.action not in {"cancel", "suspend_admin"}:
                    raise
                logger.warning("ownership.notification_failed")
        return result
