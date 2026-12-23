"""One outstanding WebAuthn clock operation per authenticated session."""

import json
from datetime import datetime, timedelta
from secrets import token_bytes
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from sqlalchemy import text
from webauthn import generate_authentication_options, options_to_json
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import PublicKeyCredentialDescriptor

from easehr.modules.authentication.models import Passkey, PasskeyChallenge
from easehr.modules.authentication.passkeys import RP, UV, _verify
from easehr.modules.organisations.workforce import Company


class View(Company):
    action: Literal["view", "history"]


class Start(Company):
    action: Literal["start"]
    direction: Literal["in", "out"]


class FictionalPoint(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    error: float = Field(gt=0, le=250, allow_inf_nan=False)


class Finish(Company):
    action: Literal["finish"]
    direction: Literal["in", "out"]
    credential: dict
    simulation: FictionalPoint | None = None


INPUT = TypeAdapter(Annotated[View | Start | Finish, Field(discriminator="action")])
CLOCK = text(
    "SELECT public.work_clock(:sid,:org,CAST(:plan AS jsonb),CAST(:point AS jsonb),:deadline)"
)


async def operate(db, session, now, request):
    # authenticate() holds the user lock through consumption and the final write.
    org = request.organisation_id
    if request.action == "history":
        return await db.scalar(
            text("SELECT public.clock_history(:sid,:org)"),
            {"sid": session.id, "org": org},
        )
    params = {
        "sid": session.id,
        "org": org,
        "plan": None,
        "point": None,
        "deadline": None,
    }
    if not session.signer_id or not session.bound_pair:
        return None
    key = await db.get(Passkey, session.signer_id)
    if key is None or key.user_id != session.user_id or key.backup_eligible:
        return None
    if isinstance(request, Finish):
        pending = session.clock_proof
        session.clock_proof = None
        if (
            not pending
            or pending["org"] != str(org)
            or pending["plan"]["direction"] != request.direction
        ):
            return None
        deadline = datetime.fromisoformat(pending["expires"])
        if deadline <= now:
            return None
        flow = PasskeyChallenge(
            user_id=session.user_id,
            challenge=bytes.fromhex(pending["challenge"]),
            action="clock",
            stage="authorize",
        )
        try:
            _verify(flow, [key], request.credential)
        except (
            WebAuthnException,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            OverflowError,
        ):
            return None
        params.update(
            plan=json.dumps(pending["plan"]),
            deadline=deadline,
            point=request.simulation.model_dump_json() if request.simulation else None,
        )
        row = await db.scalar(CLOCK, params)
        return {"recorded": row["recorded"], "last": row["last"]} if row else None

    row = await db.scalar(CLOCK, params)
    if not row:
        return None
    plan = row["plan"]
    if isinstance(request, View):
        return {
            **{k: plan[k] for k in ("direction", "kind", "fence")},
            "last": row["last"],
        }
    if request.direction != plan["direction"]:
        return None
    challenge = token_bytes(32)
    session.clock_proof = {
        "challenge": challenge.hex(),
        "org": str(org),
        "plan": plan,
        "expires": (now + timedelta(seconds=60)).isoformat(),
    }
    options = generate_authentication_options(
        rp_id=RP,
        challenge=challenge,
        timeout=60000,
        allow_credentials=[PublicKeyCredentialDescriptor(id=key.credential_id)],
        user_verification=UV,
    )
    return {
        "options": json.loads(options_to_json(options)),
        "fence": plan["fence"],
        "kind": plan["kind"],
    }
