"""Owner configuration only. The simulator never submits a device position."""

from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from easehr.modules.organisations.attendance import Revision
from easehr.modules.organisations.locations import Code, Version
from easehr.modules.organisations.workforce import Company

Radius = Annotated[int, Field(ge=10, le=5000)]
Accuracy = Annotated[int, Field(ge=1, le=250)]


class View(Company):
    action: Literal["view"]
    site: Code | None = None


class Defaults(Company):
    action: Literal["defaults"]
    version: Revision
    enabled: bool
    radius: Radius
    accuracy: Accuracy


class Site(Company):
    version: Revision
    site: Code
    site_version: Version


class Boundary(Site):
    action: Literal["boundary"]
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    radius: Radius | None = None
    accuracy: Accuracy | None = None


class Remove(Site):
    action: Literal["remove"]


INPUT = TypeAdapter(
    Annotated[View | Defaults | Boundary | Remove, Field(discriminator="action")]
)
QUERY = "SELECT public.geofence_setup(:sid,:company,:action,CAST(:payload AS jsonb))"


def parameters(data):
    request = INPUT.validate_json(data)
    return request.organisation_id, {
        "action": request.action,
        "payload": request.model_dump_json(exclude={"organisation_id", "action"}),
    }
