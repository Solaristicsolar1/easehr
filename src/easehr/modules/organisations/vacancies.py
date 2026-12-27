"""Private vacancy review. No model tools or external publishing permissions."""

import base64
import json
from datetime import date
from secrets import token_bytes
from typing import Annotated, Literal
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator
from sqlalchemy import text

from easehr.modules.authentication.sessions import SessionChanged, authenticate
from easehr.modules.organisations import applications
from easehr.modules.organisations.vacancy_drafts import Line
from easehr.modules.organisations.workforce import Company


class Posting(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)
    title: Line = Field(max_length=100)
    summary: Line
    responsibilities: list[Line] = Field(min_length=1, max_length=5)
    requirements: list[Line] = Field(max_length=5)
    location: Line = Field(max_length=100)
    arrangement: Literal["onsite", "hybrid", "remote", "field"]
    engagement: Literal["permanent", "fixed", "contractor", "internship"]


class Listing(Company):
    action: Literal["list"]
    after: UUID | None = None


class History(Company):
    action: Literal["history"]
    vacancy_id: UUID


class Submit(History):
    action: Literal["submit"]
    version: int = Field(ge=1, le=25)
    closes_on: date
    content: Posting
    reviewed: bool

    @field_validator("reviewed")
    @classmethod
    def confirm(cls, value):
        if not value:
            raise ValueError("Review the fictional vacancy first")
        return value


class Decision(History):
    action: Literal["approve", "withdraw"]
    version: int = Field(ge=1, le=25)
    receipt: UUID


# ISO 3166-1 alpha-2 codes for the public job location or remote eligibility.
COUNTRIES = frozenset(
    """
AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ
BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM
DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS
GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN
KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ
MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM
PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV
SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI
VN VU WF WS YE YT ZA ZM ZW
""".split()  # noqa: SIM905
)


class Publish(Decision):
    action: Literal["publish"]
    country: str = Field(pattern=r"^[A-Z]{2}$")
    confirmed: bool
    cv_mode: Literal["none", "optional", "required"] | None = None
    note_required: bool = False

    @field_validator("country")
    @classmethod
    def country_code(cls, value):
        if value not in COUNTRIES:
            raise ValueError("Use a two-letter ISO country code")
        return value

    @field_validator("confirmed")
    @classmethod
    def consent(cls, value):
        if not value:
            raise ValueError("Confirm the careers listing")
        return value


class Return(Decision):
    action: Literal["return"]
    reason: Literal["duties", "criteria", "terms", "deadline"]


INPUT = TypeAdapter(
    Annotated[
        Listing | History | Submit | Decision | Return | Publish,
        Field(discriminator="action"),
    ]
)
QUERY = text(
    """SELECT public.vacancy_review(:sid,:org,:action,:job,:rev,:token,:payload,:closing,:feedback,:cursor)"""
)


def binding(org, job, version, receipt, closing):
    return (
        org.bytes
        + job.bytes
        + version.to_bytes(4, "big")
        + receipt.bytes
        + str(closing).encode("ascii")
    )


async def operate(service, cookie, body, key, sid, monitor=None):
    request = INPUT.validate_json(body)
    if sid is None or key is None:
        return None
    org = request.organisation_id
    cipher = AESGCM(
        HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=org.bytes,
            info=b"easehr/vacancy/v1",
        ).derive(bytes.fromhex(key.get_secret_value()))
    )
    job = getattr(request, "vacancy_id", None)
    rev = getattr(request, "version", None)
    receipt = getattr(request, "receipt", None)
    closing = getattr(request, "closes_on", None)
    payload = None
    if isinstance(request, Submit):
        receipt = uuid4()
        nonce = token_bytes(12)
        payload = nonce + cipher.encrypt(
            nonce,
            request.content.model_dump_json().encode(),
            binding(org, job, rev, receipt, closing),
        )
    async with service.sessions.begin() as db:
        identity = await authenticate(db, cookie)
        if not identity or identity[0].id != sid:
            raise SessionChanged
        result = await db.scalar(
            QUERY,
            {
                "sid": sid,
                "org": org,
                "action": "history" if isinstance(request, Publish) else request.action,
                "job": job,
                "rev": rev,
                "token": receipt,
                "payload": payload,
                "closing": closing,
                "feedback": getattr(request, "reason", None),
                "cursor": getattr(request, "after", None),
            },
        )
        if result is None:
            return None
        # A damaged or substituted record must also roll back a pending decision.
        for row in result["items"]:
            sealed = base64.b64decode(row.pop("sealed"))
            try:
                raw = cipher.decrypt(
                    sealed[:12],
                    sealed[12:],
                    binding(
                        org,
                        UUID(row["vacancy_id"]),
                        row["version"],
                        UUID(row["receipt"]),
                        row["closes_on"],
                    ),
                )
            except InvalidTag:
                raise OSError("Vacancy integrity check failed") from None
            row["content"] = Posting.model_validate_json(raw).model_dump()
        if isinstance(request, Publish):
            current = result["items"][0]
            if (
                current["receipt"] != str(receipt)
                or current["version"] != rev
                or current["status"] != "approved"
            ):
                return None
            # Never take public copy from the browser. Use the authenticated version.
            secret = applications.key() if request.cv_mode else None
            if request.cv_mode and not secret:
                return None
            published = await db.scalar(
                text(
                    """SELECT public.publish_for_intake(:sid,:org,:job,:rev,:token,:closing,:region,CAST(:content AS jsonb),:mode,:note,:tag)"""
                ),
                {
                    "sid": sid,
                    "org": org,
                    "job": job,
                    "rev": rev,
                    "token": receipt,
                    "closing": date.fromisoformat(current["closes_on"]),
                    "region": request.country,
                    "mode": request.cv_mode,
                    "note": request.note_required,
                    "tag": applications.tag(secret) if secret else None,
                    "content": json.dumps(current["content"]),
                },
            )
            if not published:
                return None
        tokens = [
            UUID(row["receipt"])
            for row in result["items"]
            if row["status"] in {"approved", "withdrawn"}
        ]
        if tokens:
            links = await db.scalar(
                text("SELECT public.application_links(:sid,:org,:tokens)"),
                {"sid": sid, "org": org, "tokens": tokens},
            )
            if links is None:
                raise SessionChanged
            summaries = {}
            if request.action == "list" and any(
                link["assigned"] for link in links.values()
            ):
                summaries = await db.scalar(
                    text("SELECT public.recruitment_summary(:sid,:org,:tokens)"),
                    {"sid": sid, "org": org, "tokens": tokens},
                )
            for row in result["items"]:
                if row["receipt"] in summaries:
                    row["summary"] = summaries[row["receipt"]]
                    if monitor:
                        advice = monitor.advice(org, row["receipt"], row["summary"])
                        if advice:
                            row["guidance"] = advice
                if row["receipt"] in links:
                    row["publication"] = links[row["receipt"]]
        identity[0].last_seen = max(identity[0].last_seen, identity[2])
        return result
