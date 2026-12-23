"""Resolve local shift boundaries to unambiguous UTC instants before storage."""

import json
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import Field, TypeAdapter, model_validator

from easehr.modules.organisations.attendance import Revision
from easehr.modules.organisations.locations import ZONES, Code
from easehr.modules.organisations.workforce import Company

Clock = Annotated[str, Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")]
Day = Annotated[date, Field(ge=date(2000, 1, 1), le=date(9998, 12, 31))]


def instant(local: datetime, zone: ZoneInfo) -> datetime:
    early = local.replace(tzinfo=zone, fold=0)
    late = local.replace(tzinfo=zone, fold=1)
    if early.utcoffset() != late.utcoffset():
        raise ValueError("This local time is skipped or occurs twice")
    return early.astimezone(UTC)


class View(Company):
    action: Literal["view"]
    first: Day
    member_id: UUID | None = None


class Change(Company):
    first: Day
    member_id: UUID
    day: Day
    version: Revision
    epoch: UUID

    @model_validator(mode="after")
    def in_week(self):
        if not 0 <= (self.day - self.first).days < 7:
            raise ValueError("Choose a day in this week")
        return self


class Clear(Change):
    action: Literal["clear"]


class Shift(Change):
    kind: Literal["remote", "onsite", "rest"]
    zone: str = Field(max_length=64)
    site: Code | None = None
    start: Clock | None = None
    end: Clock | None = None

    def interval(self):
        if self.zone not in ZONES or (self.kind == "onsite") != (self.site is not None):
            raise ValueError("Check site and time zone")
        zone = ZoneInfo(self.zone)
        if self.kind == "rest":
            if self.start is not None or self.end is not None:
                raise ValueError("Rest occupies the full local day")
            begin = datetime.combine(self.day, time.min)
            finish = begin + timedelta(days=1)
        else:
            if not self.start or not self.end or self.start == self.end:
                raise ValueError("Choose distinct start and end times")
            begin = datetime.combine(self.day, time.fromisoformat(self.start))
            finish = datetime.combine(self.day, time.fromisoformat(self.end))
            if finish < begin:
                finish += timedelta(days=1)
        return instant(begin, zone), instant(finish, zone)

    @model_validator(mode="after")
    def validate_interval(self):
        begin, finish = self.interval()
        if finish <= begin:
            raise ValueError("Invalid elapsed time")
        return self


class Plan(Shift):
    action: Literal["plan"]


class Repeat(Shift):
    weeks: int = Field(ge=2, le=12)

    @model_validator(mode="after")
    def bounded(self):
        if self.day + timedelta(weeks=self.weeks - 1) > date(9998, 12, 31):
            raise ValueError("Choose an earlier date")
        return self


class Preview(Repeat):
    action: Literal["preview"]


class Publish(Repeat):
    action: Literal["publish"]
    snapshot: str = Field(min_length=1, max_length=16000)


class Calendar(Company):
    action: Literal["calendar"]
    day: Day


class Holiday(Company):
    action: Literal["holiday"]
    day: Day
    version: Revision
    closed: bool


INPUT = TypeAdapter(
    Annotated[
        View | Plan | Clear | Preview | Publish | Calendar | Holiday,
        Field(discriminator="action"),
    ]
)
QUERY = "SELECT public.work_schedule(:sid,:company,:action,CAST(:payload AS jsonb))"


def parameters(data):
    request = INPUT.validate_json(data)
    payload = request.model_dump(mode="json", exclude={"organisation_id", "action"})
    if isinstance(request, Repeat):
        rows = []
        for index in range(request.weeks):
            day = request.day + timedelta(weeks=index)
            try:
                begin, finish = request.model_copy(update={"day": day}).interval()
            except ValueError:
                rows.append({"day": day.isoformat(), "invalid": True})
            else:
                rows.append(
                    {
                        "day": day.isoformat(),
                        "begins": begin.isoformat(),
                        "finishes": finish.isoformat(),
                    }
                )
        payload["rows"] = rows
    elif isinstance(request, Plan):
        begin, finish = request.interval()
        payload.update(begins=begin.isoformat(), finishes=finish.isoformat())
    return request.organisation_id, {
        "action": request.action,
        "payload": json.dumps(payload),
    }
