"""A fixed seven-day view. The database derives the team from the session."""

from typing import Literal
from uuid import UUID

from easehr.modules.organisations.schedules import Day
from easehr.modules.organisations.workforce import Company


class Calendar(Company):
    action: Literal["view"]
    first: Day
    after: UUID | None = None


QUERY = "SELECT public.team_calendar(:sid,:company,:first,:after)"


def parameters(data):
    request = Calendar.model_validate_json(data)
    return request.organisation_id, {"first": request.first, "after": request.after}
