"""Tenant access policies. The database is authoritative for every operation."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, TypeAdapter, field_validator

from easehr.modules.organisations.workforce import Company

Right = Literal["people.count", "positions.read", "positions.create", "vacancy.draft"]
Name = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=100,
        pattern=r"^[\p{L}\p{M}\p{N} .,'&()/_-]+$",
    ),
]


class View(Company):
    action: Literal["view"]


class Create(Company):
    department: Name | None = Field(default=None, max_length=80)
    site: str | None = Field(default=None, min_length=1, max_length=32)
    review: bool = False
    action: Literal["create"]
    name: Name = Field(max_length=60)
    rights: list[Right] = Field(min_length=1, max_length=4)

    @field_validator("rights")
    @classmethod
    def distinct(cls, rights):
        if len(set(rights)) != len(rights):
            raise ValueError("Repeated permission")
        return rights


class Grant(Company):
    action: Literal["assign", "revoke"]
    policy: UUID
    member: UUID


class Remove(Company):
    action: Literal["delete"]
    policy: UUID


class Position(Company):
    action: Literal["position"]
    department: Name = Field(max_length=80)
    title: Name


class Decision(Company):
    action: Literal["approve", "reject"]
    ticket: UUID


class Switch(Company):
    action: Literal["pause", "resume"]


INPUT = TypeAdapter(
    Annotated[
        View | Create | Grant | Remove | Position | Decision | Switch,
        Field(discriminator="action"),
    ]
)
QUERY = "SELECT public.job_access(:sid,:company,:action,:policy,:member,:name,CAST(:rights AS text[]),:department,:title,:site,:review,:ticket)"


def parameters(data):
    request = INPUT.validate_json(data)
    return request.organisation_id, {
        key: getattr(request, key, None)
        for key in (
            "action",
            "policy",
            "member",
            "name",
            "rights",
            "department",
            "title",
            "site",
            "review",
            "ticket",
        )
    }
