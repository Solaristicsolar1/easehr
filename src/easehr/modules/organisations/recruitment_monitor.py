"""Process-local advice for opt-in companies. No candidate data or action tools."""

import asyncio
import json
import logging
from time import monotonic
from uuid import UUID

from langsmith import tracing_context
from pydantic import Field, ValidationError
from pydantic_settings import SettingsError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from easehr.core.config import EnvironmentSettings
from easehr.modules.organisations.supervisor import supervisor

logger = logging.getLogger(__name__)


class MonitorSettings(EnvironmentSettings):
    recruitment_companies: frozenset[UUID] = Field(
        default_factory=frozenset, max_length=100
    )
    agent_paused: bool = False


class RecruitmentMonitor:
    def __init__(self, settings: MonitorSettings):
        self.companies = (
            settings.recruitment_companies
            if not settings.agent_paused
            and settings.environment in {"development", "testing"}
            else frozenset()
        )
        self.snapshot = {}
        self.valid_until = 0.0

    @classmethod
    def configured(cls):
        try:
            settings = MonitorSettings()
        except (ValidationError, SettingsError):
            logger.warning("Invalid recruitment settings. Guidance disabled.")
            return None
        monitor = cls(settings)
        return monitor if monitor.companies else None

    async def scan(self, sessions, key_tag: bytes):
        if not self.companies:
            return
        cursor = None
        fresh = {}
        routes = {}
        while True:
            async with sessions.begin() as db:
                rows = (
                    await db.execute(
                        text(
                            "SELECT * FROM public.recruitment_signals(:tag,:companies,:cursor) ORDER BY token"
                        ),
                        {
                            "tag": key_tag,
                            "companies": list(self.companies),
                            "cursor": cursor,
                        },
                    )
                ).all()
            batch = []
            for company, token, flags in rows:
                if not any(flags.values()):
                    continue
                pattern = tuple(sorted(flags.items()))
                # At most 15 nonempty patterns per scan. Never trace tenant events.
                if pattern not in routes:
                    with tracing_context(enabled=False):
                        result = await supervisor.ainvoke({"hiring": flags})
                    routes[pattern] = result["destination"]
                fresh[company, str(token)] = (flags, routes[pattern])
                batch.append(
                    {
                        "company": str(company),
                        "token": str(token),
                        "step": routes[pattern],
                    }
                )
            if batch:
                async with sessions.begin() as db:
                    await db.execute(
                        text(
                            "SELECT public.observe_recruitment(:tag,CAST(:batch AS jsonb))"
                        ),
                        {"tag": key_tag, "batch": json.dumps(batch)},
                    )
            if len(rows) < 100:
                break
            cursor = rows[-1].token
        self.snapshot = fresh
        self.valid_until = monotonic() + 90

    def advice(self, org, receipt, summary):
        # Caller must first obtain this reviewer's current authorised summary.
        entry = self.snapshot.get((org, receipt))
        if org not in self.companies or not entry or monotonic() >= self.valid_until:
            return None
        flags, destination = entry
        if all((summary[name] > 0) == value for name, value in flags.items()):
            return destination
        return None

    async def run(self, sessions, key_tag):
        while True:
            try:
                async with asyncio.timeout(20):
                    await self.scan(sessions, key_tag)
            except (
                SQLAlchemyError,
                OSError,
                RuntimeError,
                ValueError,
                KeyError,
                TypeError,
            ):
                self.snapshot = {}
                logger.warning(
                    "Recruitment guidance unavailable. Retrying in 30 seconds."
                )
            await asyncio.sleep(30)
