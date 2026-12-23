"""Allow only the fields each attendance setup operation needs."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, TypeAdapter

from easehr.modules.organisations.locations import Code, Version
from easehr.modules.organisations.workforce import Company

Revision = Annotated[int, Field(ge=0, lt=2**31 - 1)]


class View(Company):
    action: Literal["view"]
    member_id: UUID | None = None


class Policy(Company):
    action: Literal["policy"]
    version: Revision
    choice: Literal["off", "optional", "required"]


class Site(Company):
    action: Literal["site"]
    site: Code


class Assign(Company):
    action: Literal["assign"]
    member_id: UUID
    version: Revision
    revision: Revision
    choice: Literal["onsite", "hybrid", "remote", "field", "exempt"]
    site: Code | None = None
    site_version: Version | None = None


INPUT = TypeAdapter(
    Annotated[View | Policy | Site | Assign, Field(discriminator="action")]
)
QUERY = "SELECT public.attendance_setup(:sid,:company,:action,:member_id,:version,:revision,:choice,:site,:site_version)"


def parameters(data):
    request = INPUT.validate_json(data)
    return request.organisation_id, {
        key: getattr(request, key, None)
        for key in (
            "action",
            "member_id",
            "version",
            "revision",
            "choice",
            "site",
            "site_version",
        )
    }
