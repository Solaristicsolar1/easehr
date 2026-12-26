"""Offline policy embeddings. Only the verified public model is cached."""

import hashlib
import json
import math
from functools import lru_cache
from pathlib import Path

import anyio
from sqlalchemy import text

from easehr.modules.organisations.passages import RESULT_LIMIT, passages, terms

MODEL = "minishlab/potion-base-8M"
REVISION = "bf8b056651a2c21b8d2565580b8569da283cab23"
DIRECTORY = Path.cwd() / ".models" / REVISION
VOCABULARY_SHA256 = "e67e803f624fb4d67dea1c730d06e1067e1b14d830e2c2202569e3ef0f70bb50"
DIGESTS = {
    "model.safetensors": "f65d0f325faadc1e121c319e2faa41170d3fa07d8c89abd48ca5358d9a223de2",
    "tokenizer.json": VOCABULARY_SHA256,
    "config.json": "2a6ac0e9aaa356a68a5688070db78fc3a464fefe85d2f06a1905ce3718687553",
}
DIMENSIONS = 256
MIN_SCORE = 0.38


def verify(directory: Path) -> None:
    for name, digest in DIGESTS.items():
        with (directory / name).open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != digest:
                raise OSError("Policy encoder integrity check failed")


@lru_cache(maxsize=1)
def encoder():
    from model2vec import StaticModel

    verify(DIRECTORY)
    return StaticModel.from_pretrained(
        DIRECTORY.resolve(), force_download=False, max_length=None
    )


async def available(db) -> bool:
    return DIRECTORY.is_dir() and bool(
        await db.scalar(
            text(
                "SELECT EXISTS(SELECT FROM pg_catalog.pg_extension WHERE extname='vector' "
                "AND extnamespace='public'::regnamespace)"
            )
        )
    )


def encode(texts: list[str]) -> list[str]:
    try:
        vectors = encoder().encode(texts, normalize=True)
        if vectors.shape != (len(texts), DIMENSIONS):
            raise ValueError
        return [
            json.dumps(v.tolist(), allow_nan=False, separators=(",", ":"))
            for v in vectors
        ]
    except (ValueError, RuntimeError, ImportError, OSError) as exc:
        raise OSError("Local policy encoder unavailable") from exc


async def similarities(db, query: str, passages: list[dict]) -> list[float]:
    """Compare only this request's authorised passages, with no persistent vector table."""
    texts = [query, *(p["title"] + "\n" + p["quote"] for p in passages)]
    vectors = await anyio.to_thread.run_sync(encode, texts)
    scores = await db.scalars(
        text("""
        SELECT 1 - (CAST(v AS public.vector(256)) OPERATOR(public.<=>)
                    CAST(CAST(:query AS text) AS public.vector(256)))
        FROM unnest(CAST(:passages AS text[])) WITH ORDINALITY AS inputs(v,idx)
        ORDER BY idx
    """),
        {"query": vectors[0], "passages": vectors[1:]},
    )
    # pgvector returns NaN for zero-norm inputs such as unknown tokens.
    return [score if math.isfinite(score) else 0.0 for score in scores]


# Supplement the English encoder with unambiguous workplace terminology.
GLOSSARY = {
    "vacation": "annual leave",
    "vacations": "annual leave",
    "paycheck": "salary payroll",
    "telecommuting": "remote work",
}


async def semantic_search(db, query: str, rows: list[dict]) -> dict:
    candidates = list(passages(rows))
    if not candidates:
        return {"matches": []}
    words = terms(query)
    expansions = [phrase for word, phrase in GLOSSARY.items() if word in words]
    expanded = " ".join([query, *expansions])
    scores = await similarities(db, expanded, candidates)
    ranked = []
    for passage, score in zip(candidates, scores, strict=True):
        title = passage["title"].casefold()
        if score >= MIN_SCORE:
            bonus = 0.1 if any(phrase in title for phrase in expansions) else 0
            ranked.append((score + bonus, passage))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return {"matches": [p for _, p in ranked[:RESULT_LIMIT]]}
