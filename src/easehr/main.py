import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from asyncpg import PostgresError
from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from easehr.core.config import Settings, get_settings
from easehr.database.session import (
    create_database_engine,
    create_session_factory,
    get_db_session,
)
from easehr.modules.authentication.verification_api import router as verification_router


def create_app(settings: Settings | None = None) -> FastAPI:
    if settings is None:
        settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_database_engine(
            database_url=settings.database_url,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=settings.db_pool_timeout,
        )

        try:
            app.state.engine = engine
            app.state.session_factory = create_session_factory(engine)
            yield
        finally:
            await engine.dispose()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Agentic AI Workforce Operations Platform",
        debug=settings.debug,
        lifespan=lifespan,
    )

    app.include_router(verification_router)

    @app.get("/health", tags=["Health"])
    async def health_check() -> dict[str, str]:
        return {
            "status": "healthy",
            "application": settings.app_name,
            "version": settings.app_version,
        }

    @app.get("/health/ready", tags=["Health"])
    async def database_health_check(
        session: Annotated[AsyncSession, Depends(get_db_session)],
    ) -> dict[str, str]:
        try:
            async with asyncio.timeout(5):
                result = await session.scalar(text("SELECT 1"))
        except (SQLAlchemyError, PostgresError, OSError):
            raise HTTPException(503, "Database unavailable") from None

        if result != 1:
            raise HTTPException(503, "Database unavailable")

        return {"status": "ready", "database": "connected"}

    return app


app = create_app()
