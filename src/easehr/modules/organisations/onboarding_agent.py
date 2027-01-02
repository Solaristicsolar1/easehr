"""Only mode and confirmation flags enter the graph. Tool inputs stay local."""

from typing import Annotated, Literal

from pydantic import Field, TypeAdapter
from sqlalchemy import text

from easehr.modules.authentication.sessions import SessionChanged, authenticate
from easehr.modules.organisations import onboarding, policies, policy_answers
from easehr.modules.organisations.passages import Search
from easehr.modules.organisations.supervisor import supervisor

QUERY = "onboarding invitation induction orientation"
CONTROL = text("SELECT public.onboarding_control(:sid,:org,:mode,:item,:revision)")


class View(onboarding.Scoped):
    action: Literal["view"]


class Change(onboarding.Scoped):
    action: Literal["configure"]
    mode: Literal["disabled", "observe", "suggest", "approval", "autonomous"]
    revision: int = Field(ge=1, lt=2147483647)


class Check(onboarding.Item):
    action: Literal["check"]
    semantic: bool = False


class Answer(onboarding.Item):
    action: Literal["answer"]
    semantic: bool = False
    citations: list[policy_answers.Citation] = Field(min_length=1, max_length=5)
    fictional: bool


class Confirm(onboarding.Item):
    action: Literal["send"]
    revision: int = Field(ge=1, lt=2147483647)
    confirmed: bool


INPUT = TypeAdapter(
    Annotated[View | Change | Check | Answer | Confirm, Field(discriminator="action")]
)


async def operate(service, cookie, sid, data, send, key):
    request = INPUT.validate_json(data)
    if sid is None:
        return None
    org = request.organisation_id
    item = getattr(request, "id", None)

    async def control(db, revision=None, mode=None):
        return await db.scalar(
            CONTROL,
            {"sid": sid, "org": org, "item": item, "mode": mode, "revision": revision},
        )

    async def inspect(revision=None, mode=None):
        async with service.sessions.begin() as db:
            identity = await authenticate(db, cookie)
            if not identity or identity[0].id != sid:
                raise SessionChanged
            return await control(db, revision, mode)

    if isinstance(request, Change):
        return await inspect(request.revision, request.mode)
    info = await inspect(getattr(request, "revision", None))
    if not info or isinstance(request, View):
        return info

    sending = isinstance(request, Confirm)
    if sending and (not request.confirmed or send is None):
        return None
    route = await supervisor.ainvoke(
        {"onboarding": {"mode": info["mode"], "confirmed": sending}}
    )
    if sending:
        if route["destination"] != "send_invitation":
            return None

        async def guard(db, current, proposal):
            # Lock the same mode revision through approval and SMTP handoff.
            if current != sid or proposal.organisation_id != org or proposal.id != item:
                return False
            latest = await control(db, request.revision)
            return latest and latest["mode"] in ("approval", "autonomous")

        proposal = onboarding.Item(organisation_id=org, id=item)
        return await onboarding.operate(
            service,
            cookie,
            "approve",
            proposal.model_dump_json(),
            send,
            expected_session=sid,
            before_approve=guard,
        )

    if route["destination"] != "policy_search":
        return None
    if isinstance(request, Answer):
        query = policy_answers.Ask(
            action="answer",
            organisation_id=org,
            query=QUERY,
            semantic=request.semantic,
            citations=request.citations,
            fictional=request.fictional,
        )
    else:
        query = Search(
            action="search", organisation_id=org, query=QUERY, semantic=request.semantic
        )
    result = await policies.operate(service, cookie, query.model_dump_json(), key, sid)
    if not await inspect(info["revision"]):
        return None
    if result is None:
        return {**info, "status": "unavailable", "matches": []}
    return {**info, "status": "sources" if result["matches"] else "refer", **result}
