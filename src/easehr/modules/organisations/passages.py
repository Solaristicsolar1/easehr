"""Extract verbatim sources from already authorised, authenticated policy versions."""

import re
import unicodedata
from collections.abc import Iterator
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator

from easehr.modules.organisations.workforce import Company

MAX_CHARS = 600
RESULT_LIMIT = 5


def terms(value: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold()))


class Search(Company):
    action: Literal["search"]
    semantic: bool = False
    query: str = Field(min_length=1, max_length=160, repr=False)

    @field_validator("query")
    @classmethod
    def keywords(cls, value: str) -> str:
        if not value.isprintable() or not terms(value):
            raise ValueError("Use words or numbers")
        return value.strip()


class Source(Company):
    action: Literal["source"]
    file_id: UUID
    start: int = Field(ge=0, lt=4000)
    end: int = Field(gt=0, le=4000)


def spans(body: str) -> Iterator[tuple[int, int]]:
    """Half-open Unicode offsets. Prefer paragraph, line, sentence, then word breaks."""
    start = 0
    while start < len(body):
        end = min(start + MAX_CHARS, len(body))
        if end < len(body):
            floor = start + MAX_CHARS // 2
            for boundary in ("\n\n", "\n", ". ", "? ", "! ", " "):
                cut = body.rfind(boundary, floor, end)
                if cut >= floor:
                    end = cut + len(boundary)
                    break
        if body[start:end].strip():
            yield start, end
        start = end


def passages(rows: list[dict]) -> Iterator[dict]:
    """Both search methods cite the same slices of the original authenticated text."""
    for row in rows:
        title, body = row["content"]["title"], row["content"]["body"]
        for start, end in spans(body):
            citation = {"file_id": row["file_id"], "start": start, "end": end}
            yield {
                "policy_id": row["policy_id"],
                "title": title,
                "version": row["version"],
                "citation": citation,
                "quote": body[start:end],
                "first_line": body.count("\n", 0, start) + 1,
                "last_line": body.count("\n", 0, end - 1) + 1,
            }


def retrieve(request: Search | Source, rows: list[dict]) -> dict | None:
    """Use only server-derived references. A source must match a complete passage."""
    wanted = terms(request.query) if isinstance(request, Search) else set()
    matches = []
    for row in rows:
        title, body = row["content"]["title"], row["content"]["body"]
        title_hits = wanted & terms(title)
        for passage in passages([row]):
            start = passage["citation"]["start"]
            end = passage["citation"]["end"]
            if isinstance(request, Source):
                if (str(request.file_id), request.start, request.end) == (
                    row["file_id"],
                    start,
                    end,
                ):
                    return {**passage, "before": body[:start], "after": body[end:]}
                continue
            body_hits = wanted & terms(passage["quote"])
            if body_hits or (title_hits and start == 0):
                score = (len(body_hits | title_hits), len(body_hits))
                matches.append((score, passage))
    if isinstance(request, Source):
        return None
    matches.sort(key=lambda pair: pair[0], reverse=True)
    return {"matches": [passage for _, passage in matches[:RESULT_LIMIT]]}
