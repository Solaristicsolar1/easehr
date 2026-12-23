"""Only explicit grants can add sites to a person's branch permissions."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, TypeAdapter

from easehr.modules.organisations.attendance import Revision
from easehr.modules.organisations.locations import Code, Version
from easehr.modules.organisations.workforce import Company


class Listing(Company):
    action: Literal["list"]
    member_id: UUID | None = None


class Site(Company):
    member_id: UUID
    site: Code


class Check(Site):
    action: Literal["check"]


class Change(Site):
    site_version: Version
    epoch: UUID
    version: Revision


class Grant(Change):
    action: Literal["grant"]
    until: date


class Revoke(Change):
    action: Literal["revoke"]


INPUT = TypeAdapter(
    Annotated[Listing | Check | Grant | Revoke, Field(discriminator="action")]
)
QUERY = "SELECT public.site_access(:sid,:company,:action,CAST(:payload AS jsonb))"


def parameters(data):
    request = INPUT.validate_json(data)
    return request.organisation_id, {
        "action": request.action,
        "payload": request.model_dump_json(exclude={"organisation_id", "action"}),
    }
