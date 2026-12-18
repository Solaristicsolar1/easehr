import secrets

import pytest
from pydantic import ValidationError

from easehr.core.config import MailerSettings


def test_mailer_requires_own_password(clean_env, monkeypatch):
    """Reject runtime and migration credentials."""

    monkeypatch.setenv(
        "EASEHR_DB_PASSWORD",
        secrets.token_hex(32),
    )

    monkeypatch.setenv(
        "EASEHR_MIGRATOR_PASSWORD",
        secrets.token_hex(32),
    )

    with pytest.raises(
        ValidationError,
        match="EASEHR_MAILER_PASSWORD",
    ):
        MailerSettings()


def test_mailer_file(clean_env, tmp_path):
    """Load credentials from the dedicated mailer file."""

    secret = secrets.token_hex(32)

    (tmp_path / ".env.mailer").write_text(
        f"EASEHR_MAILER_PASSWORD={secret}\n",
        encoding="utf-8",
    )

    config = MailerSettings()

    assert config.database_url.username == "easehr_mailer"

    assert secrets.compare_digest(
        config.database_url.password,
        secret,
    )

    assert "db_password" not in config.model_dump()

    assert secret not in repr(config)


def test_mailer_rejects_admin(clean_env, monkeypatch):
    """Reject privileged database usernames."""

    monkeypatch.setenv(
        "EASEHR_MAILER_PASSWORD",
        secrets.token_hex(32),
    )

    monkeypatch.setenv(
        "EASEHR_MAILER_USER",
        "easehr_app",
    )

    with pytest.raises(
        ValidationError,
        match="EASEHR_MAILER_USER",
    ):
        MailerSettings()
