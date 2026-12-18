import asyncio
import secrets

import httpx
import pytest
from pydantic import ValidationError

from easehr.core.config import Settings

pytestmark = pytest.mark.usefixtures("clean_env")


def test_default_settings():
    config = Settings()

    assert config.app_name == "EaseHR"
    assert config.app_version == "0.1.0"
    assert config.environment == "development"
    assert config.debug is False


def test_invalid_environment_is_rejected():
    with pytest.raises(ValidationError, match="environment"):
        Settings(environment="invalid")


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_deployed_debug_is_rejected(environment):
    with pytest.raises(
        ValidationError,
        match="Debug mode must be disabled",
    ):
        Settings(
            environment=environment,
            debug=True,
        )


def test_settings_are_immutable():
    config = Settings()

    with pytest.raises(ValidationError, match="frozen"):
        config.debug = True


def test_database_settings(monkeypatch, tmp_path):
    monkeypatch.delenv("EASEHR_DB_PASSWORD")

    value = secrets.token_hex(16) + "@:/#%+"

    (tmp_path / ".env").write_text(
        f"EASEHR_DB_PASSWORD={value}\nEASEHR_DB_PORT=55432\n",
        encoding="utf-8",
    )

    config = Settings()
    url = config.database_url

    assert url.drivername == "postgresql+asyncpg"
    assert url.port == 55432
    assert secrets.compare_digest(url.password, value)
    assert "db_password" not in config.model_dump()
    assert "db_password" not in repr(config)


def test_missing_password(monkeypatch):
    monkeypatch.delenv("EASEHR_DB_PASSWORD")

    with pytest.raises(ValidationError, match="EASEHR_DB_PASSWORD"):
        Settings()


def test_application_factory(app_factory):
    app = app_factory(
        Settings(
            app_name="EaseHR Test",
            environment="testing",
        )
    )

    assert app.title == "EaseHR Test"


def test_health_endpoint(app_factory):
    app = app_factory(Settings(environment="testing"))

    async def check():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.get("/health")

        assert response.status_code == 200

        assert response.json() == {
            "status": "healthy",
            "application": "EaseHR",
            "version": "0.1.0",
        }

    asyncio.run(check())
