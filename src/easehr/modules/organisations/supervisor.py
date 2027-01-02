"""Local LangGraph supervisor. Only routing flags enter graph state."""

from typing import Literal, NotRequired, TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy import text


class PolicySignals(TypedDict):
    late: bool
    overlap: bool
    invalid: bool
    security: bool


class RecruitmentSignals(TypedDict):
    overdue: bool
    proposals: bool
    drafts: bool
    unreviewed: bool


class OnboardingSignals(TypedDict):
    mode: Literal["disabled", "observe", "suggest", "approval", "autonomous"]
    confirmed: bool


class Routing(TypedDict):
    onboarding: NotRequired[OnboardingSignals]
    hiring: NotRequired[RecruitmentSignals]
    policy: NotRequired[PolicySignals]
    urgent: NotRequired[bool]
    eligible: NotRequired[bool]
    days_left: NotRequired[int]


class Result(TypedDict):
    destination: str


class State(Routing, Result):
    pass


def supervise(
    state: Routing,
) -> Literal[
    "onboarding",
    "hold",
    "escalate",
    "routine",
    "contract",
    "policy_checks",
    "recruitment",
]:
    if "onboarding" in state:
        return "onboarding"
    if "hiring" in state:
        return "recruitment"
    if "policy" in state:
        return "policy_checks"
    if "days_left" in state:
        return "contract"
    if not state["eligible"]:
        return "hold"
    return "escalate" if state["urgent"] else "routine"


def contract_review(state: Routing) -> Result:
    days = state["days_left"]
    if days > 30:
        return {"destination": "waiting"}
    return {"destination": "overdue" if days < 0 else "upcoming"}


def policy_checks(state: Routing) -> Result:
    flags = state["policy"]
    if flags["late"]:
        return {"destination": "dates"}
    if flags["overlap"]:
        return {"destination": "overlap"}
    if flags["invalid"]:
        return {"destination": "signer"}
    return {"destination": "security" if flags["security"] else "owner"}


def recruitment_review(state: Routing) -> Result:
    """Prioritise work, never people. Every destination hands control to HR."""
    signals = state["hiring"]
    for flag, destination in (
        ("overdue", "check_reply"),
        ("proposals", "choose_time"),
        ("drafts", "review_invitation"),
        ("unreviewed", "read_application"),
    ):
        if signals[flag]:
            return {"destination": destination}
    return {"destination": "clear"}


def onboarding_review(state: Routing) -> Result:
    signals = state["onboarding"]
    if signals["confirmed"]:
        return {
            "destination": "send_invitation"
            if signals["mode"] in ("approval", "autonomous")
            else "held"
        }
    return {
        "destination": "policy_search"
        if signals["mode"] in ("suggest", "approval", "autonomous")
        else "held"
    }


builder = StateGraph(State, input_schema=Routing, output_schema=Result)
builder.add_node("onboarding", onboarding_review)
builder.add_node("recruitment", recruitment_review)
builder.add_node("policy_checks", policy_checks)
builder.add_node("contract", contract_review)
builder.add_node("hold", lambda _: {"destination": "held"})
builder.add_node("escalate", lambda _: {"destination": "priority"})
builder.add_node("routine", lambda _: {"destination": "review"})
builder.add_conditional_edges(START, supervise)
for route in (
    "onboarding",
    "hold",
    "escalate",
    "routine",
    "contract",
    "policy_checks",
    "recruitment",
):
    builder.add_edge(route, END)
supervisor = builder.compile()


async def route_one(sessions) -> bool:
    async with sessions.begin() as db:
        job = (await db.execute(text("SELECT * FROM public.next_case()"))).one_or_none()
        if job is None:
            return False
        result = await supervisor.ainvoke(
            {"urgent": job.urgent, "eligible": job.eligible}
        )
        return await db.scalar(
            text("SELECT public.route_case(:ticket,:destination)"),
            {"ticket": job.ticket, "destination": result["destination"]},
        )


async def route_contract(sessions) -> bool:
    async with sessions.begin() as db:
        job = (
            await db.execute(text("SELECT * FROM public.next_contract()"))
        ).one_or_none()
        if job is None:
            return False
        result = await supervisor.ainvoke({"days_left": job.days_left})
        return await db.scalar(
            text("SELECT public.route_contract(:ticket,:destination)"),
            {"ticket": job.ticket, "destination": result["destination"]},
        )


async def route_policy(sessions) -> bool:
    """Claim one changed draft. Send only four flags to the local specialist."""
    async with sessions.begin() as db:
        job = (
            await db.execute(text("SELECT * FROM public.next_policy_event()"))
        ).one_or_none()
        if job is None:
            return False
        result = await supervisor.ainvoke({"policy": job.flags})
        return await db.scalar(
            text("SELECT public.guide_policy(:ticket,:rev,:destination)"),
            {
                "ticket": job.ticket,
                "rev": job.rev,
                "destination": result["destination"],
            },
        )
