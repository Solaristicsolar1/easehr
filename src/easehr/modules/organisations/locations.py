"""Business sites are independent of employee attendance and device tracking."""

from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import available_timezones

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    TypeAdapter,
    field_validator,
)

ZONES = frozenset(
    z
    for z in available_timezones()
    if z == "UTC" or "/" in z and not z.startswith(("posix/", "right/"))
)
Code = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Z0-9][A-Z0-9_-]{0,31}$")
]
Version = Annotated[int, Field(ge=1, lt=2**31 - 1)]
Label = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[^\p{C}\p{Zl}\p{Zp}]*$")
]


class Scope(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    organisation_id: UUID


class Listing(Scope):
    action: Literal["list"]
    search: Label = Field(default="", max_length=120)
    after: Code | None = None
    children_only: bool = False
    parent_code: Code | None = None


class History(Scope):
    action: Literal["history"]
    code: Code
    before: Version | None = None


class Details(Scope):
    code: Code
    parent_code: Code | None
    name: Label = Field(min_length=1, max_length=120)
    address: Label = Field(max_length=240)
    kind: Literal[
        "country",
        "region",
        "headquarters",
        "branch",
        "warehouse",
        "customer",
        "project",
        "other",
    ]
    zone: str = Field(max_length=64)

    @field_validator("zone")
    @classmethod
    def check_zone(cls, value: str) -> str:
        if value not in ZONES:
            raise ValueError("Choose an IANA time zone or UTC")
        return value


class Create(Details):
    action: Literal["create"]


class Edit(Details):
    action: Literal["edit"]
    version: Version


class Status(Scope):
    action: Literal["close", "reopen"]
    code: Code
    version: Version


INPUT = TypeAdapter(
    Annotated[Listing | History | Create | Edit | Status, Field(discriminator="action")]
)
QUERY = "SELECT public.manage_locations(:sid,:company,:action,CAST(:payload AS jsonb))"


def parameters(data):
    request = INPUT.validate_json(data)
    return request.organisation_id, {
        "action": request.action,
        "payload": request.model_dump_json(exclude={"action", "organisation_id"}),
    }
