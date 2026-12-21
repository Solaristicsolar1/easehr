"""Strict inputs for the local leave calendar."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

Days = Annotated[int, Field(ge=0, le=366)]


class Scope(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    organisation_id: UUID
    year: int = Field(ge=1, le=9999)


class Listing(Scope):
    action: Literal["list"]
    after: UUID | None = None


class Configure(Scope):
    action: Literal["configure"]
    version: int = Field(ge=0, lt=2**31 - 1)
    annual: Days
    sick: Days
    parental: Days
    weekdays: list[Annotated[int, Field(ge=1, le=7)]] = Field(
        min_length=1, max_length=7
    )
    holidays: list[date] = Field(max_length=366)


class Submit(Scope):
    action: Literal["submit"]
    version: int = Field(ge=1, lt=2**31)
    category: Literal["annual", "sick", "parental"]
    starts: date
    ends: date


class Decision(Scope):
    action: Literal["approve", "reject", "withdraw"]
    request_id: UUID


INPUT = TypeAdapter(
    Annotated[Listing | Configure | Submit | Decision, Field(discriminator="action")]
)
QUERY = """SELECT public.manage_leave(:sid,:company,:action,:year,:version,:allowances,:weekdays,:holidays,
    :category,:starts,:ends,:request_id,:after)"""


def parameters(data):
    request = INPUT.validate_json(data)
    params = {
        key: getattr(request, key, None)
        for key in (
            "action",
            "year",
            "version",
            "weekdays",
            "holidays",
            "category",
            "starts",
            "ends",
            "request_id",
            "after",
        )
    }
    params["allowances"] = (
        [request.annual, request.sick, request.parental]
        if isinstance(request, Configure)
        else None
    )
    return request.organisation_id, params


def summary_parameters(data):
    scope = Scope.model_validate_json(data)
    return parameters(Listing(**scope.model_dump(), action="list").model_dump_json())


def summary(result):
    """Only include the fields the dashboard displays."""
    requests = result["requests"]
    policy = result["policy"]
    return {
        "role": result["role"],
        "policy_version": policy["version"] if policy else None,
        "annual_available": (result["balances"] or {})
        .get("annual", {})
        .get("available"),
        "requests": [
            {
                field: request[field]
                for field in ("employee", "starts", "ends", "days", "state")
            }
            for request in requests
        ],
        "limited": len(requests) == 100,
    }
