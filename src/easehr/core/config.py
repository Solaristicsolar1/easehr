from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class EnvironmentSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file_encoding="utf-8",
        env_prefix="EASEHR_",
        case_sensitive=False,
        extra="ignore",
        frozen=True,
        hide_input_in_errors=True,
    )

    environment: Literal[
        "development",
        "testing",
        "staging",
        "production",
    ] = "development"

    debug: bool = False

    @model_validator(mode="after")
    def validate_environment(self) -> Self:
        """Validate environment-specific settings."""

        if self.environment in {"staging", "production"} and self.debug:
            raise ValueError("Debug mode must be disabled in staging and production.")

        return self


class Settings(EnvironmentSettings):
    model_config = SettingsConfigDict(env_file=(".env", ".env.runtime"))

    # Application configuration
    app_name: str = "EaseHR"
    app_version: str = "0.1.0"

    # PostgreSQL runtime configuration
    db_host: str = Field(default="127.0.0.1", min_length=1)
    db_port: int = Field(default=5432, ge=1, le=65535)
    db_name: str = Field(default="easehr", min_length=1)

    db_user: str = Field(
        default="easehr_runtime",
        pattern="^easehr_runtime$",
    )

    db_password: SecretStr = Field(
        validation_alias="EASEHR_DB_PASSWORD",
        min_length=1,
        repr=False,
        exclude=True,
    )

    # Database connection pool
    db_pool_size: int = Field(default=5, gt=0)
    db_max_overflow: int = Field(default=5, ge=0)
    db_pool_timeout: int = Field(default=30, gt=0)

    @property
    def database_url(self) -> URL:
        """Build the asynchronous PostgreSQL connection URL."""

        return URL.create(
            drivername="postgresql+asyncpg",
            username=self.db_user,
            password=self.db_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""

    return Settings()


class MigrationSettings(Settings):
    """Database configuration exclusively for Alembic."""

    model_config = SettingsConfigDict(
        env_file=(".env", ".env.migrator"),
    )

    db_user: str = Field(
        default="easehr_migrator",
        validation_alias="EASEHR_MIGRATOR_USER",
        pattern="^easehr_migrator$",
    )

    db_password: SecretStr = Field(
        validation_alias="EASEHR_MIGRATOR_PASSWORD",
        min_length=1,
        repr=False,
        exclude=True,
    )


class MailerSettings(Settings):
    """Database configuration for the email delivery worker."""

    model_config = SettingsConfigDict(
        env_file=".env.mailer",
    )

    db_user: Literal["easehr_mailer"] = Field(
        default="easehr_mailer",
        validation_alias="EASEHR_MAILER_USER",
    )

    db_password: SecretStr = Field(
        validation_alias="EASEHR_MAILER_PASSWORD",
        min_length=1,
        repr=False,
        exclude=True,
    )


class MfaSettings(Settings):
    """Credentials for the isolated MFA service only."""

    model_config = SettingsConfigDict(env_file=".env.mfa")
    db_user: Literal["easehr_mfa"] = Field(
        default="easehr_mfa", validation_alias="EASEHR_MFA_USER"
    )
    db_password: SecretStr = Field(
        validation_alias="EASEHR_MFA_PASSWORD", min_length=1, repr=False, exclude=True
    )
    mfa_key: SecretStr = Field(min_length=64, max_length=64, repr=False, exclude=True)
    case_key: SecretStr | None = Field(
        default=None, min_length=64, max_length=64, repr=False, exclude=True
    )
    document_key: SecretStr | None = Field(
        default=None, min_length=64, max_length=64, repr=False, exclude=True
    )

    @model_validator(mode="after")
    def separate_document_key(self) -> Self:
        if self.case_key is not None:
            case_key = bytes.fromhex(self.case_key.get_secret_value())
            if len(case_key) != 32 or any(
                case_key == bytes.fromhex(secret.get_secret_value())
                for secret in (self.mfa_key, self.document_key)
                if secret is not None
            ):
                raise ValueError("Use an independent 32-byte case key")
        if self.document_key is not None:
            key = bytes.fromhex(self.document_key.get_secret_value())
            if len(key) != 32 or key == bytes.fromhex(self.mfa_key.get_secret_value()):
                raise ValueError("Use an independent 32-byte document key")
        return self
