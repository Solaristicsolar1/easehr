"""Validate each workforce operation before calling the scoped database function."""

from datetime import date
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


class AgreementHistory(Company):
    action: Literal["history"]
    member_id: UUID
    before_version: int | None = Field(default=None, ge=1, lt=2**31)


class AgreementRecord(Company):
    action: Literal["record"]
    member_id: UUID
    version: int = Field(ge=0, lt=2**31 - 1)
    relationship: Literal["employee", "contractor", "agency"]
    term: Literal["open", "fixed", "project"]
    starts_on: date
    ends_on: date | None


class AgreementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    operation: AgreementHistory | AgreementRecord = Field(discriminator="action")


class Briefing(Company):
    action: Literal["briefing"]


class ContractQueue(Company):
    after_date: date | None = None
    after_member: UUID | None = None
