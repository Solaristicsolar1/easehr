"""Local operator utility for abandoned encrypted PDF uploads only."""

import argparse
import asyncio
from typing import Annotated
from uuid import UUID

from pydantic import Field, ValidationError
from pydantic_settings import SettingsError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from easehr.core.config import MfaSettings
from easehr.core.integration_config import ServiceSettings
from easehr.database.session import create_database_engine, create_session_factory
from easehr.integrations.r2 import configured


class Retention(ServiceSettings):
    r2_orphan_days: dict[UUID, Annotated[int, Field(strict=True, ge=7, le=3650)]] = (
        Field(default_factory=dict, max_length=100, repr=False, exclude=True)
    )


async def reconcile(
    sessions, store, policy: Retention, company: UUID, remove: UUID | None = None
):
    days = policy.r2_orphan_days.get(company)
    if store is None or company not in store.companies or days is None:
        return "disabled", []
    scope = {"org": company, "storage": store.storage_id, "days": days}
    async with sessions.begin() as db:
        rows = (
            await db.execute(
                text(
                    "SELECT * FROM public.document_cleanup_candidates(:org,:storage,:days)"
                ),
                scope,
            )
        ).all()
    if remove is None:
        return "preview", [(row.doc, row.started) for row in rows]
    target = next((row for row in rows if row.doc == remove), None)
    if target is None:
        return "held", []

    async def step(state):
        async with sessions.begin() as db:
            return await db.scalar(
                text(
                    "SELECT public.document_cleanup_step(:org,:storage,:days,:doc,:fingerprint,:state)"
                ),
                dict(scope, doc=remove, fingerprint=target.fingerprint, state=state),
            )

    # Commit the fence before network I/O. A late insert can no longer link it.
    if not await step("cleaning"):
        return "held", []
    outcome = await store.remove_orphan(company, remove, target.fingerprint)
    if outcome in ("removed", "missing") and await step(outcome):
        return outcome, []
    return "held", []


async def run(company: UUID, remove: UUID | None):
    db = MfaSettings()
    policy = Retention()
    if db.environment != "development" or policy.environment != "development":
        return "disabled", []
    store = configured(db.environment)
    engine = create_database_engine(db.database_url)
    try:
        return await reconcile(
            create_session_factory(engine), store, policy, company, remove
        )
    finally:
        await engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--company", type=UUID, required=True)
    parser.add_argument(
        "--remove", type=UUID, help="Remove one reviewed orphan by document UUID"
    )
    args = parser.parse_args()
    try:
        outcome, rows = asyncio.run(run(args.company, args.remove))
    except (
        SettingsError,
        ValidationError,
        SQLAlchemyError,
        OSError,
        RuntimeError,
        ValueError,
    ):
        print("Check local settings, database and storage before retrying.")
        return 2
    print(outcome)
    for doc, started in rows:
        print(doc, started.isoformat())
    return 0 if outcome in ("preview", "removed", "missing") else 1


if __name__ == "__main__":
    raise SystemExit(main())
