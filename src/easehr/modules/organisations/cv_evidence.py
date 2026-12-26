"""Read-only LangGraph supervisor. Only routing labels enter graph state."""

import asyncio
import re
import unicodedata
from dataclasses import dataclass, field
from typing import TypedDict

import anyio
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from easehr.modules.organisations import embeddings

MAX_TEXT = 65536
LIMIT = asyncio.Semaphore(2)
CONTACT = re.compile(r"@|https?://|www\.|(?:\d[ ().+-]*){8}", re.IGNORECASE)
DIRECTIVE = re.compile(
    r"\b(ignore|disregard|override|instructions?|prompt|system|assistant|shortlist|rank|hire me|reject|execute)\b",
    re.IGNORECASE,
)
STOP = {
    "for",
    "the",
    "with",
    "and",
    "experience",
    "years",
    "year",
    "skills",
    "of",
    "a",
    "in",
    "to",
    "working",
    "knowledge",
    "ability",
    "required",
    "using",
    "or",
    "strong",
}


async def extract(pdf: bytes) -> str:
    """Bound Linux Poppler's CPU, memory, pages, wall time and output. No file paths from users."""
    try:
        process = await asyncio.create_subprocess_exec(
            "/usr/bin/prlimit",
            "--as=268435456",
            "--cpu=3",
            "--core=0",
            "--nofile=32",
            "--",
            "/usr/bin/pdftotext",
            "-enc",
            "UTF-8",
            "-l",
            "13",
            "-",
            "-",
            env={"LANG": "C.UTF-8"},
            cwd="/",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError:
        return ""
    try:
        async with asyncio.timeout(5):
            process.stdin.write(pdf)
            process.stdin.close()
            output = bytearray()
            while chunk := await process.stdout.read(8192):
                output.extend(chunk)
                if len(output) > MAX_TEXT:
                    return ""
            if await process.wait() != 0 or output.count(b"\x0c") > 12:
                return ""
            return output.decode("utf-8")
    except (OSError, UnicodeError, TimeoutError):
        return ""
    finally:
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            while await process.stdout.read(8192):
                pass
            await process.wait()


def passages(text: str):
    lines = []
    for page, body in enumerate(text.split("\f"), 1):
        for raw in body.splitlines():
            line = " ".join(raw.split())
            if (
                not 2 <= len(line) <= 280
                or CONTACT.search(line)
                or DIRECTIVE.search(line)
            ):
                continue
            if any(unicodedata.category(c).startswith("C") for c in line):
                continue
            lines.append((page, line))
            if len(lines) > 300:
                return []
    return lines


def terms(line):
    return set(re.findall(r"[\w]+(?:[.#+]+\w+|[+#]+)*", line.casefold())) - STOP


def similarities(requirements, lines):
    if not embeddings.DIRECTORY.is_dir():
        return None
    try:
        vectors = embeddings.encoder().encode(
            requirements + [line for _, line in lines], normalize=True
        )
        n = len(requirements)
        return vectors[:n] @ vectors[n:].T
    except (OSError, ValueError, RuntimeError, ImportError):
        return None


def compare(requirements, lines):
    scores = similarities(requirements, lines)
    items = []
    for i, requirement in enumerate(requirements):
        wanted = terms(requirement)
        options = []
        for j, (page, line) in enumerate(lines):
            common = wanted & terms(line)
            semantic = float(scores[i, j]) if scores is not None else 0
            if common or (wanted and semantic >= 0.58):
                options.append((len(common), semantic, -j))
        item = {"requirement": requirement, "source": None}
        if options:
            count, _, index = max(options)
            page, quote = lines[-index]
            item["source"] = {
                "page": page,
                "quote": quote,
                "kind": "terms" if count else "related",
            }
        items.append(item)
    return {"mode": "semantic" if scores is not None else "terms", "items": items}


class State(TypedDict):
    status: str


@dataclass(repr=False)
class Review:
    pdf: bytes
    requirements: list[str]
    lines: list[tuple[int, str]] = field(default_factory=list)
    result: dict | None = None


async def read_cv(state: State, runtime: Runtime[Review]):
    data = runtime.context
    if data.requirements:
        data.lines = passages(await extract(data.pdf))
    return {"status": "search" if data.lines else "manual"}


async def search(state: State, runtime: Runtime[Review]):
    data = runtime.context
    data.result = await anyio.to_thread.run_sync(compare, data.requirements, data.lines)
    return {"status": "review"}


def supervise(state: State):
    return "search" if state["status"] == "search" else "handoff"


def handoff(state: State):
    return {"status": "hr_review" if state["status"] == "review" else "manual"}


builder = StateGraph(State, context_schema=Review)
builder.add_node("read_cv", read_cv)
builder.add_node("search", search)
builder.add_node("handoff", handoff)
builder.add_edge(START, "read_cv")
builder.add_conditional_edges("read_cv", supervise, ["search", "handoff"])
builder.add_edge("search", "handoff")
builder.add_edge("handoff", END)
supervisor = builder.compile(checkpointer=False)


async def coordinate(pdf: bytes, requirements: list[str]):
    manual = {"mode": "manual", "items": []}
    data = Review(pdf, requirements)
    try:
        async with asyncio.timeout(12), LIMIT:
            final = await supervisor.ainvoke(
                {"status": "start"}, context=data, config={"recursion_limit": 5}
            )
            if final["status"] == "hr_review" and data.result:
                return data.result
    except TimeoutError:
        pass
    finally:
        data.pdf = b""
        data.lines.clear()
        data.requirements = []
        data.result = None
    return manual
