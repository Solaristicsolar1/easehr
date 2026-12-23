"""The employee's authenticated session selects the key, never the request body."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, TypeAdapter

from easehr.modules.organisations.attendance import Revision, View
from easehr.modules.organisations.workforce import Company


class Register(Company):
    action: Literal["request"]
    version: Revision


class Approve(Company):
    action: Literal["approve"]
    member_id: UUID
    version: Revision
    reference: str = Field(pattern=r"^[0-9a-f]{12}$", repr=False)


class Revoke(Company):
    action: Literal["revoke"]
    member_id: UUID | None = None
    version: Revision


INPUT = TypeAdapter(
    Annotated[View | Register | Approve | Revoke, Field(discriminator="action")]
)
QUERY = (
    "SELECT public.attendance_key(:sid,:company,:action,:member_id,:version,:reference)"
)


def parameters(data):
    request = INPUT.validate_json(data)
    return request.organisation_id, {
        key: getattr(request, key, None)
        for key in ("action", "member_id", "version", "reference")
    }
