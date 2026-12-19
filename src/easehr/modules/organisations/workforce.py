"""Validate each workforce operation before calling the scoped database function."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class Company(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    organisation_id: UUID


class Listing(Company):
    action: Literal["list"]
    after: UUID | None = None


class Profile(Company):
    action: Literal["profile"]
    member_id: UUID


class Decision(Company):
    action: Literal["suspend", "restore", "terminate"]
    member_id: UUID
    version: int = Field(ge=1, lt=2**31 - 1)


class Assignment(Company):
    action: Literal["assign"]
    member_id: UUID
    version: int = Field(ge=1, lt=2**31 - 1)
    position_id: UUID
    manager_id: UUID | None


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    operation: Listing | Profile | Assignment | Decision = Field(discriminator="action")
