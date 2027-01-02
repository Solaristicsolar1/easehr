"""One outstanding single-use clock operation per authenticated session."""

import json
from datetime import datetime, timedelta
from secrets import compare_digest, token_bytes
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from sqlalchemy import text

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
    ticket: str = Field(repr=False, pattern=r"^[a-f0-9]{64}$")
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
    if session.method != "totp":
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
        if not compare_digest(pending["challenge"], request.ticket):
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
    return {"ticket": challenge.hex(), "fence": plan["fence"], "kind": plan["kind"]}
