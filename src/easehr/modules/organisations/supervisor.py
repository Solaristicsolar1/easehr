"""Local LangGraph supervisor. Only routing flags enter graph state."""

from typing import Literal, NotRequired, TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy import text


class Routing(TypedDict):
    urgent: NotRequired[bool]
    eligible: NotRequired[bool]
    days_left: NotRequired[int]


class Result(TypedDict):
    destination: str


class State(Routing, Result):
    pass


def supervise(state: Routing) -> Literal["hold", "escalate", "routine", "contract"]:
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


builder = StateGraph(State, input_schema=Routing, output_schema=Result)
builder.add_node("contract", contract_review)
builder.add_node("hold", lambda _: {"destination": "held"})
builder.add_node("escalate", lambda _: {"destination": "priority"})
builder.add_node("routine", lambda _: {"destination": "review"})
builder.add_conditional_edges(START, supervise)
for route in ("hold", "escalate", "routine", "contract"):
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
