import os
import secrets
from importlib import import_module
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

from easehr.core.config import get_settings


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
