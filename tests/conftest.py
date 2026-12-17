import os
import secrets
from importlib import import_module

import pytest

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
