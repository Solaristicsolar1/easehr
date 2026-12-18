import os
import secrets
from importlib import import_module
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from easehr.core.config import MailerSettings, MigrationSettings, Settings, get_settings
from easehr.database.session import create_database_engine, create_session_factory


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    """Isolate tests from development environment settings."""

    monkeypatch.chdir(tmp_path)

    for key in list(os.environ):
        if (
            key.upper().startswith("EASEHR_")
            and not key.startswith("EASEHR_TEST_")
            or key.upper() == "POSTGRES_PASSWORD"
        ):
            monkeypatch.delenv(key)

    monkeypatch.setenv(
        "EASEHR_DB_PASSWORD",
        secrets.token_urlsafe(24),
    )

    get_settings.cache_clear()

    yield

    get_settings.cache_clear()


@pytest.fixture
def app_factory(clean_env):
    """Load the application factory after test isolation."""

    return import_module("easehr.main").create_app


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def migrated_db(clean_env, monkeypatch):
    """Prepare the isolated database with all migrations applied."""

    password = os.getenv("EASEHR_TEST_MIGRATOR_PASSWORD")

    if not password:
        pytest.skip("Requires the isolated Compose test database")

    monkeypatch.setenv("EASEHR_MIGRATOR_PASSWORD", password)
    monkeypatch.setenv("EASEHR_ENVIRONMENT", "testing")
    monkeypatch.setenv("EASEHR_DB_HOST", "127.0.0.1")
    monkeypatch.setenv("EASEHR_DB_PORT", "55432")
    monkeypatch.setenv("EASEHR_DB_NAME", "easehr_test")

    config = Config(str(ROOT / "alembic.ini"))

    command.upgrade(config, "head")

    return config


@pytest.fixture
async def account(migrated_db, monkeypatch):
    for role, field in (("RUNTIME", "DB"), ("MAILER", "MAILER")):
        monkeypatch.setenv(
            f"EASEHR_{field}_PASSWORD", os.environ[f"EASEHR_TEST_{role}_PASSWORD"]
        )
    engines = [
        create_database_engine(s.database_url)
        for s in (MigrationSettings(), Settings(), MailerSettings())
    ]
    owner, app, worker = map(create_session_factory, engines)
    uid = uuid4()
    try:
        async with owner.begin() as db:
            await db.execute(
                text("INSERT INTO public.users(id,email) VALUES (:id,:email)"),
                {"id": uid, "email": f"{uid}@example.com"},
            )
        yield uid, owner, app, worker
    finally:
        async with owner.begin() as db:
            await db.execute(text("DELETE FROM public.users WHERE id=:id"), {"id": uid})
        for engine in engines:
            await engine.dispose()
