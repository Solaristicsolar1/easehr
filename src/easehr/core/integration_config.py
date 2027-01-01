"""Separate, process-only service settings. No implicit dotenv or DB dependency."""

import re
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    EmailStr,
    Field,
    RedisDsn,
    SecretStr,
    TypeAdapter,
    field_validator,
    model_validator,
)

from easehr.core.config import EnvironmentSettings

Credential = Annotated[
    SecretStr, Field(repr=False, exclude=True, min_length=1, max_length=4096)
]


class ServiceSettings(EnvironmentSettings):
    @field_validator("*")
    @classmethod
    def check_secret(cls, value):
        if isinstance(value, SecretStr):
            raw = value.get_secret_value()
            if (
                not raw.isascii()
                or not raw.isprintable()
                or any(c.isspace() for c in raw)
            ):
                raise ValueError("Expected a single credential without whitespace")
        return value


class AISettings(ServiceSettings):
    ai_policy_companies: frozenset[UUID] = Field(
        default_factory=frozenset, repr=False, exclude=True, max_length=100
    )
    ai_provider: Literal["gemini", "groq"]
    ai_draft_companies: frozenset[UUID] = Field(
        default_factory=frozenset, repr=False, exclude=True, max_length=100
    )
    ai_model: str = Field(max_length=103, repr=False)
    gemini_api_key: SecretStr | None = Field(
        default=None,
        repr=False,
        exclude=True,
        min_length=1,
        max_length=4096,
        validate_default=True,
    )
    groq_api_key: SecretStr | None = Field(
        default=None,
        repr=False,
        exclude=True,
        min_length=1,
        max_length=4096,
        validate_default=True,
    )

    @field_validator("groq_api_key", "gemini_api_key")
    @classmethod
    def match_provider(cls, value, info):
        selected = info.data.get("ai_provider")
        if (info.field_name == f"{selected}_api_key") != (value is not None):
            raise ValueError("Supply only the selected provider's key")
        return value

    @model_validator(mode="after")
    def provider_credentials(self) -> Self:
        if self.ai_provider == "groq":
            if (
                self.ai_model not in {"llama-3.3-70b-versatile", "llama-3.1-8b-instant"}
                or self.ai_policy_companies
                or self.environment != "development"
            ):
                raise ValueError("Use Groq only for local vacancy drafts")
        elif not re.fullmatch(r"gemini-[a-z0-9][a-z0-9.\-]{0,95}", self.ai_model):
            raise ValueError("Check Gemini model")
        return self

    agent_paused: bool = False
    agent_max_steps: int = Field(default=10, ge=1, le=20)
    agent_timeout_seconds: int = Field(default=30, ge=1, le=60)
    ai_max_output_tokens: int = Field(default=1024, ge=64, le=4096)


class StorageScope(ServiceSettings):
    r2_document_companies: frozenset[UUID] = Field(
        default_factory=frozenset, repr=False, exclude=True, max_length=100
    )


class StorageSettings(StorageScope):
    r2_account_id: str = Field(pattern=r"^[a-f0-9]{32}$", repr=False, exclude=True)
    r2_access_key_id: Credential
    r2_secret_access_key: Credential
    r2_bucket_name: str = Field(
        pattern=r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$", repr=False, exclude=True
    )

    @model_validator(mode="after")
    def distinct_keys(self) -> Self:
        if self.r2_access_key_id == self.r2_secret_access_key:
            raise ValueError("Use separate access and secret keys")
        return self


class WorkerSettings(ServiceSettings):
    redis_url: Credential

    @model_validator(mode="after")
    def validate_redis(self) -> Self:
        raw = self.redis_url.get_secret_value()
        url = TypeAdapter(RedisDsn).validate_python(raw)
        if url.query is not None or url.fragment is not None or "\\" in raw:
            raise ValueError("Redis URL options are unsupported")
        needs_tls = self.environment in {"staging", "production"} or url.host not in {
            "localhost",
            "127.0.0.1",
            "[::1]",
        }
        if needs_tls and (url.scheme != "rediss" or not url.password):
            raise ValueError("Require authenticated Redis over TLS")
        return self


class DeliverySettings(ServiceSettings):
    resend_api_key: Credential
    email_from: EmailStr = Field(repr=False, exclude=True)
