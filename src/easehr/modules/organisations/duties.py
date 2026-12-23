"""Validate official duty requests without collecting travel or medical details."""

import json
from datetime import datetime, time, timedelta
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import Field, TypeAdapter, model_validator

from easehr.modules.organisations.locations import ZONES
from easehr.modules.organisations.schedules import Clock, Day, instant
from easehr.modules.organisations.workforce import Company


class Subject(Company):
    member_id: UUID | None = None


class Listing(Subject):
    action: Literal["list"]


class Proposal(Subject):
    action: Literal["propose"]
    kind: Literal["training", "errand", "business_trip", "temporary_assignment"]
    arrangement: Literal["offsite", "remote"]
    evidence: Literal["manager", "register", "certificate"]
    first: Day
    last: Day
    start: Clock
    end: Clock
    zone: str = Field(max_length=64)

    def interval(self):
        if self.zone not in ZONES:
            raise ValueError("Unknown time zone")
        zone = ZoneInfo(self.zone)
        begin = instant(
            datetime.combine(self.first, time.fromisoformat(self.start)), zone
        )
        finish = instant(
            datetime.combine(self.last, time.fromisoformat(self.end)), zone
        )
        return begin, finish

    @model_validator(mode="after")
    def bounded(self):
        begin, finish = self.interval()
        if not timedelta(0) < finish - begin <= timedelta(days=31):
            raise ValueError("Choose a positive interval of at most 31 days")
        return self


class Decision(Subject):
    action: Literal["approve", "reject", "withdraw", "cancel"]
    ticket: UUID


INPUT = TypeAdapter(
    Annotated[Listing | Proposal | Decision, Field(discriminator="action")]
)
QUERY = "SELECT public.official_duty(:sid,:company,:action,CAST(:payload AS jsonb))"


def parameters(data):
    request = INPUT.validate_json(data)
    payload = request.model_dump(mode="json", exclude={"action", "organisation_id"})
    if isinstance(request, Proposal):
        begin, finish = request.interval()
        payload.update(begins=begin.isoformat(), finishes=finish.isoformat())
    return request.organisation_id, {
        "action": request.action,
        "payload": json.dumps(payload),
    }
