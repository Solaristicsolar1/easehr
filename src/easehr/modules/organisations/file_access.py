"""File permission checks never issue a transferable grant or storage URL."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, TypeAdapter, model_validator
from sqlalchemy import text

from easehr.modules.organisations.attendance import Revision
from easehr.modules.organisations.workforce import Company


class View(Company):
    action: Literal["view"]


class Configure(Company):
    action: Literal["configure"]
    version: Revision
    policies: bool
    policy_search: bool
    policy_monitor: bool = False
    policy_ai: bool = False
    cvs: bool
    photos: bool
    directory_photos: bool

    @model_validator(mode="after")
    def check_parent(self) -> Self:
        if (
            (self.policy_monitor and not self.policies)
            or (self.policy_ai and not self.policy_search)
            or (self.policy_search and not self.policies)
            or (self.directory_photos and not self.photos)
        ):
            raise ValueError("Enable the file category first")
        return self


class Read(Company):
    action: Literal["read"]
    kind: Literal["policy", "cv", "photo"]
    file_id: UUID
    application_id: UUID | None = None

    @model_validator(mode="after")
    def check_application(self) -> Self:
        if (self.kind == "cv") != (self.application_id is not None):
            raise ValueError("Only CVs require an application")
        return self


INPUT = TypeAdapter(Annotated[View | Configure | Read, Field(discriminator="action")])
QUERY = """SELECT public.monitor_preferences(:sid,:company,:action,:version,:policies,:policy_search,
    :cvs,:photos,:directory_photos,:kind,:file_id,:application_id,:policy_ai,:policy_monitor)"""


def parameters(data):
    request = INPUT.validate_json(data)
    return request.organisation_id, {
        key: getattr(request, key, None)
        for key in (
            "action",
            "version",
            "policies",
            "policy_search",
            "policy_ai",
            "policy_monitor",
            "cvs",
            "photos",
            "directory_photos",
            "kind",
            "file_id",
            "application_id",
        )
    }


async def can_retrieve_policy(
    db, session_id: UUID, company: UUID, file_id: UUID
) -> bool:
    """Internal only. Recheck before releasing any future answer to the viewer."""
    result = await db.scalar(
        text("""SELECT public.file_access(:sid,:org,'retrieve',NULL,
        NULL,NULL,NULL,NULL,NULL,'policy',:asset,NULL)"""),
        {"sid": session_id, "org": company, "asset": file_id},
    )
    return result == {"allowed": True}
