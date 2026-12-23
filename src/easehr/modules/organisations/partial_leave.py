"""Partial annual leave is measured against one scheduled shift."""

import json
from datetime import datetime, time
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import Field, TypeAdapter, model_validator

from easehr.modules.organisations.leave import Scope
from easehr.modules.organisations.locations import ZONES, Version
from easehr.modules.organisations.schedules import Clock, Day, instant


class Listing(Scope):
    action: Literal["list"]


class Submit(Scope):
    action: Literal["submit"]
    day: Day
    shift_version: Version
    policy_version: Version
    first: Day
    last: Day
    start: Clock
    end: Clock
    zone: str = Field(max_length=64)

    def interval(self):
        if self.zone not in ZONES:
            raise ValueError("Unknown zone")
        zone = ZoneInfo(self.zone)
        return (
            instant(datetime.combine(self.first, time.fromisoformat(self.start)), zone),
            instant(datetime.combine(self.last, time.fromisoformat(self.end)), zone),
        )

    @model_validator(mode="after")
    def bounded(self):
        b, f = self.interval()
        if b >= f or self.day.year != self.year:
            raise ValueError("Check shift year and leave times")
        return self


class Decision(Scope):
    action: Literal["approve", "reject", "withdraw"]
    ticket: UUID


INPUT = TypeAdapter(
    Annotated[Listing | Submit | Decision, Field(discriminator="action")]
)
QUERY = "SELECT public.partial_leave(:sid,:company,:action,CAST(:payload AS jsonb))"


def parameters(data):
    request = INPUT.validate_json(data)
    payload = request.model_dump(mode="json", exclude={"organisation_id", "action"})
    if isinstance(request, Submit):
        b, f = request.interval()
        payload.update(begins=b.isoformat(), finishes=f.isoformat())
    return request.organisation_id, {
        "action": request.action,
        "payload": json.dumps(payload),
    }
