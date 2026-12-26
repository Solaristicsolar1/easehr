"""Local, read-only review. Keep policy text out of graph state."""

from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from sqlalchemy.ext.asyncio import AsyncSession

from easehr.modules.organisations import embeddings

TOPICS = {
    "salary wages overtime bonus payments deductions payroll": "Ask payroll to check pay calculations.",
    "vacation holiday sick leave time off allowance": "Check leave balances and booking rules with HR.",
    "attendance clock in out working hours shifts schedule": "Check shift schedules and attendance settings.",
    "safety hazard accident protective equipment evacuation": "Ask the safety lead to check training and emergency instructions.",
}


@dataclass(repr=False)
class Review:
    db: AsyncSession
    draft: dict
    current: dict | None
    counts: dict
    local_search: bool
    changes: list = field(default_factory=list)
    checks: list = field(default_factory=list)
    suggestion: str | None = None


class State(TypedDict):
    changed: bool


async def compare(state: State, runtime: Runtime[Review]):
    r = runtime.context
    before = r.current["content"]["body"].split("\n") if r.current else []
    after = r.draft["content"]["body"].split("\n")
    for kind, a, b, c, d in SequenceMatcher(None, before, after).get_opcodes():
        if kind != "equal":
            r.changes.append(
                {
                    "removed": before[a:b],
                    "added": after[c:d],
                    "old_line": a + 1,
                    "new_line": c + 1,
                }
            )
    return {"changed": bool(r.changes)}


async def suggest(state: State, runtime: Runtime[Review]):
    r = runtime.context
    if r.local_search and await embeddings.available(r.db):
        # Both sides matter when a benefit or obligation disappears.
        text = "\n".join(
            line
            for change in r.changes
            for key in ("removed", "added")
            for line in change[key]
        )
        try:
            scores = await embeddings.similarities(
                r.db, text, [{"title": "", "quote": topic} for topic in TOPICS]
            )
        except OSError:
            return {}
        score, suggestion = max(zip(scores, TOPICS.values(), strict=True))
        if score >= embeddings.MIN_SCORE:
            r.suggestion = suggestion
    return {}


async def advise(state: State, runtime: Runtime[Review]):
    r = runtime.context
    if r.draft["conflict"]:
        r.checks.append("Resolve the overlapping policy before approval.")
    if not r.counts["joining"] + r.counts["staying"]:
        r.checks.append(
            "No active employee matches. Check the audience and missing profile details."
        )
    else:
        r.checks.append(
            "Plan fresh acknowledgements from everyone covered by this version."
        )
    if r.counts["leaving"]:
        r.checks.append("Confirm which rules will apply to people losing coverage.")
    if (
        r.current
        and r.current["expires_on"]
        and r.draft["starts_on"]
        and r.current["expires_on"] < r.draft["starts_on"]
    ):
        r.checks.append("Check the gap between expiry and the proposed start date.")
    return {}


builder = StateGraph(State, context_schema=Review)
builder.add_node("compare", compare)
builder.add_node("suggest", suggest)
builder.add_node("advise", advise)
builder.add_edge(START, "compare")
builder.add_conditional_edges(
    "compare", lambda state: "suggest" if state["changed"] else "advise"
)
builder.add_edge("suggest", "advise")
builder.add_edge("advise", END)
graph = builder.compile(checkpointer=False)


async def analyse(db, result):
    draft, *rest = result["items"]
    review = Review(
        db, draft, rest[0] if rest else None, result["counts"], result["local_search"]
    )
    await graph.ainvoke({"changed": False}, context=review)
    return {
        "counts": review.counts,
        "baseline": review.current["version"] if review.current else None,
        "changes": review.changes,
        "checks": review.checks,
        "suggestion": review.suggestion,
    }
