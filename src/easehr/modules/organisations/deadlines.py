"""Process scheduled leave deadlines using the local runtime role."""

import asyncio
import logging

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from easehr.core.config import Settings
from easehr.database.session import create_database_engine, create_session_factory
from easehr.modules.organisations.supervisor import route_contract, route_one

logger = logging.getLogger(__name__)


async def process_one(sessions: async_sessionmaker[AsyncSession]) -> bool:
    async with sessions.begin() as db:
        return await db.scalar(text("SELECT public.process_leave_deadline()"))


async def main() -> None:
    settings = Settings()
    if settings.environment not in {"development", "testing"}:
        raise RuntimeError("This worker is for local development and tests.")
    engine = create_database_engine(settings.database_url)
    sessions = create_session_factory(engine)
    try:
        failures = 0
        while True:
            try:
                routed = await route_one(sessions)
                contract = await route_contract(sessions)
                processed = await process_one(sessions)
            except (SQLAlchemyError, OSError):
                failures += 1
                if failures >= 5:
                    logger.error(
                        "Deadline processing stopped. Check the database and restart the worker."
                    )
                    raise SystemExit(1) from None
                logger.warning("Deadline processing interrupted. Retrying.")
                await asyncio.sleep(2**failures)
                continue
            failures = 0
            if not processed and not routed and not contract:
                await asyncio.sleep(30)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
