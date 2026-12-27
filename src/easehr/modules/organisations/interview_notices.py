"""Local interview queue. Never store a plaintext recipient, reply code or CV."""

import asyncio
import base64
import json
import logging
from datetime import UTC, datetime
from hashlib import sha256
from secrets import token_bytes, token_urlsafe
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cryptography.exceptions import InvalidTag
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)


def binding(application, generation):
    return application.bytes + b"interview-notice/v1/" + generation.to_bytes(4, "big")


async def coordinate(db, sid, request, box):
    from easehr.modules.organisations.applications import Candidate, InvalidRecipient

    params = {
        "sid": sid,
        "org": request.organisation_id,
        "listing": request.listing_id,
        "app": request.application_id,
    }
    sealed = await db.scalar(
        text("SELECT public.interview_contact(:sid,:org,:listing,:app)"), params
    )
    if not sealed:
        return None
    raw = box.decrypt(
        sealed[:12], sealed[12:], request.application_id.bytes + b"details"
    )
    email = Candidate.model_validate_json(raw).email
    if email.rsplit("@", 1)[-1] not in {"example.com", "example.net", "example.org"}:
        raise InvalidRecipient
    code = token_urlsafe(18) if request.action == "alternatives" else None
    nonce = token_bytes(12)
    envelope = nonce + box.encrypt(
        nonce,
        json.dumps([email, code]).encode(),
        binding(request.application_id, request.generation + 1),
    )
    return await db.scalar(
        text("""SELECT public.coordinate_interview(:sid,:org,:listing,:app,:rev,
        :expected,:operation,:chosen,:digest,:contact)"""),
        params
        | {
            "rev": request.version,
            "expected": request.generation,
            "operation": request.action,
            "chosen": getattr(request, "chosen", None),
            "digest": sha256(code.encode()).digest() if code else None,
            "contact": envelope,
        },
    )


def message(job, code):
    if job["kind"] == "alternatives":
        return (
            "The previous times no longer apply. Please suggest two new times within seven days. "
            "Use this replacement code at http://127.0.0.1:8001/interviews\n\n" + code
        )
    if job["kind"] == "cancellation":
        return "The hiring team cancelled this interview invitation. You do not need to attend."
    start = datetime.fromisoformat(job["starts"])
    when = start.astimezone(ZoneInfo(job["zone"])).strftime("%d %b %Y at %H:%M %Z")
    utc = start.astimezone(UTC).strftime("%d %b %Y at %H:%M UTC")
    label = (
        "Interview confirmed" if job["kind"] == "confirmation" else "Interview reminder"
    )
    return f"{label}\n\n{when} ({job['zone']})\n{utc}\nDuration: 30 minutes.\nCheck your current status with your interview code at http://127.0.0.1:8001/interviews"


async def process_one(sessions, secret, sender):
    from easehr.modules.organisations.applications import cipher, tag

    async with sessions.begin() as db:
        job = await db.scalar(
            text("SELECT public.next_interview_notice(:tag)"), {"tag": tag(secret)}
        )
    if not job:
        return job is not None
    # Commit the exclusive claim before SMTP. An interrupted claim stays unknown.
    try:
        box = cipher(secret, UUID(job["org"]), UUID(job["listing"]))
        sealed = base64.b64decode(job["contact"])
        email, code = json.loads(
            box.decrypt(
                sealed[:12], sealed[12:], binding(UUID(job["app"]), job["generation"])
            )
        )
        outcome = await sender(email, message(job, code), notice=job["kind"])
    except (InvalidTag, ValueError, ZoneInfoNotFoundError, OSError):
        outcome = "unknown"
    async with sessions.begin() as db:
        await db.execute(
            text("SELECT public.finish_interview_notice(:claim,:result)"),
            {"claim": UUID(job["claim"]), "result": outcome},
        )
    return True


async def monitor(sessions, secret, sender):
    while True:
        try:
            if await process_one(sessions, secret, sender):
                continue
        except (SQLAlchemyError, OSError, RuntimeError):
            logger.warning("Interview notifications paused. Retrying in 30 seconds.")
        await asyncio.sleep(30)
