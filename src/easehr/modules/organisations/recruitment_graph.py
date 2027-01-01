"""Private vacancy supervisor. Only fixed status labels travel along edges."""

import asyncio
from collections.abc import Callable
from typing import Literal, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context
from pydantic import BaseModel, ValidationError

from easehr.modules.organisations.agent_tools import RecruitmentRun, ToolDenied

Stage = Literal["draft", "validate", "review", "access"]
Progress = Callable[[Stage], None]


class State(TypedDict):
    status: Literal["start", "received", "valid", "hr_review", "failed"]


class RequestData[T: BaseModel]:
    """Ephemeral, per invocation. Never put this object into graph state."""

    def __init__(
        self,
        run: RecruitmentRun[dict | None],
        company: UUID,
        validate: Callable[[dict], T],
        progress: Progress | None = None,
    ):
        self.progress = progress
        self.run = run
        self.company = company
        self.validate = validate
        self.raw: dict | None = None
        self.preview: T | None = None


async def draft(state: State, runtime: Runtime[RequestData]) -> State:
    data = runtime.context
    if state["status"] != "start":
        return {"status": "failed"}
    if data.progress:
        data.progress("draft")
    try:
        data.raw = await data.run.invoke(data.company, "draft_vacancy")
    except ToolDenied:
        return {"status": "failed"}
    return {"status": "received" if isinstance(data.raw, dict) else "failed"}


async def validate(state: State, runtime: Runtime[RequestData]) -> State:
    data = runtime.context
    raw, data.raw = data.raw, None
    if state["status"] != "received" or raw is None:
        return {"status": "failed"}
    if data.progress:
        data.progress("validate")
    try:
        data.preview = data.validate(raw)
    except ValidationError:
        return {"status": "failed"}
    return {"status": "valid"}


async def review(state: State, runtime: Runtime[RequestData]) -> State:
    if runtime.context.progress:
        runtime.context.progress("review")
    # This is a handoff only. The endpoint must recheck access before display.
    return {"status": "hr_review" if state["status"] == "valid" else "failed"}


def supervise(state: State) -> str:
    return {"received": "validate", "valid": "review"}.get(state["status"], END)


builder = StateGraph(State, context_schema=RequestData)
builder.add_node("draft", draft)
builder.add_node("validate", validate)
builder.add_node("review", review)
builder.add_edge(START, "draft")
builder.add_conditional_edges("draft", supervise, ["validate", END])
builder.add_conditional_edges("validate", supervise, ["review", END])
builder.add_edge("review", END)
supervisor = builder.compile(checkpointer=False)


async def coordinate[T: BaseModel](
    run: RecruitmentRun[dict | None],
    company: UUID,
    validate_reply: Callable[[dict], T],
    *,
    progress: Progress | None = None,
) -> T | None:
    data = RequestData(run, company, validate_reply, progress)
    try:
        async with asyncio.timeout_at(run.deadline):
            with tracing_context(enabled=False):
                result = await supervisor.ainvoke(
                    {"status": "start"}, context=data, config={"recursion_limit": 5}
                )
        if (
            result["status"] == "hr_review"
            and asyncio.get_running_loop().time() < run.deadline
        ):
            return data.preview
        return None
    except TimeoutError:
        return None
    finally:
        data.raw = None
        data.preview = None
