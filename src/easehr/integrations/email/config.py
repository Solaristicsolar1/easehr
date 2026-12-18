from typing import Literal

from pydantic import (
    AnyHttpUrl,
    EmailStr,
    Field,
    field_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict


class LocalEmailSettings(BaseSettings):
    """Configure email delivery exclusively for local development and tests."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="EASEHR_",
        case_sensitive=False,
        extra="ignore",
        frozen=True,
        hide_input_in_errors=True,
    )

    environment: Literal["development", "testing"] = "development"

    smtp_host: Literal["127.0.0.1"] = "127.0.0.1"
    smtp_port: int = Field(default=1025, ge=1, le=65535)
    smtp_timeout: float = Field(default=5, gt=0, le=30)

    mail_from: EmailStr = "no-reply@example.com"

    verification_url: AnyHttpUrl = (
        "http://127.0.0.1:8000/api/v1/auth/email-verification/confirm"
    )

    @field_validator("verification_url")
    @classmethod
    def validate_verification_url(cls, value: AnyHttpUrl) -> AnyHttpUrl:
        """Keep local verification links on the development machine."""

        if value.host not in {"127.0.0.1", "[::1]", "localhost"}:
            raise ValueError("Verification URL must use a local host.")

        if any(
            (
                value.username,
                value.password,
                value.query,
                value.fragment,
            )
        ):
            raise ValueError("Verification URL must not contain extra components.")

        return value
