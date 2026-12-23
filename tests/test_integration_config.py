import asyncio
import json
import secrets
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from easehr import check_config
from easehr.core.config import Settings
from easehr.core.integration_config import (
    AISettings,
    DeliverySettings,
    StorageSettings,
    WorkerSettings,
)
from easehr.integrations.gemini import check_gemini

pytestmark = pytest.mark.usefixtures("clean_env")


@pytest.fixture
def ai(monkeypatch):
    secret = secrets.token_urlsafe(32)
    monkeypatch.setenv("EASEHR_AI_PROVIDER", "gemini")
    monkeypatch.setenv("EASEHR_AI_MODEL", "gemini-test")
    monkeypatch.setenv("EASEHR_GEMINI_API_KEY", secret)
    return secret


def test_example_uses_restricted_role():
    example = Path(__file__).resolve().parents[1] / ".env.example"
    assert Settings(_env_file=example).db_user == "easehr_runtime"


def test_process_only_settings(monkeypatch, tmp_path, ai, capsys):
    monkeypatch.delenv("EASEHR_DB_PASSWORD")
    assert check_config.main(["ai"]) == 0
    assert ai not in capsys.readouterr().out
    monkeypatch.delenv("EASEHR_GEMINI_API_KEY")
    for name in [".env", ".env.runtime", ".env.ai"]:
        (tmp_path / name).write_text(f"EASEHR_GEMINI_API_KEY={ai}")
    assert check_config.main(["ai"]) == 2
    assert "EASEHR_GEMINI_API_KEY" in capsys.readouterr().out


def test_secrets_are_excluded(ai):
    for config in (
        AISettings(),
        StorageSettings(
            r2_account_id=secrets.token_hex(16),
            r2_access_key_id=secrets.token_hex(16),
            r2_secret_access_key=ai,
            r2_bucket_name="private-demo",
        ),
        DeliverySettings(resend_api_key=ai, email_from="jobs@example.com"),
        WorkerSettings(redis_url=f"rediss://default:{ai}@cache.example.com:6379/0"),
        Settings(),
    ):
        assert ai not in repr(config) + config.model_dump_json() + str(
            config.model_dump()
        )


@pytest.mark.parametrize(
    "fields",
    [
        {"agent_max_steps": 0},
        {"agent_max_steps": 21},
        {"agent_timeout_seconds": 61},
        {"ai_max_output_tokens": 4097},
        {"ai_model": "gemini-test/../../other"},
        {"gemini_api_key": ""},
        {"gemini_api_key": "value\r\nheader"},
        {"environment": "production", "debug": True},
        {"environment": "staging", "debug": True},
    ],
)
def test_reject_unsafe_settings(fields, ai):
    with pytest.raises(ValidationError) as exc:
        AISettings(**fields)
    assert ai not in str(exc.value)


@pytest.mark.parametrize(
    "url",
    [
        "redis://cache.example.com",
        "rediss://cache.example.com",
        "redis://localhost",
        "rediss://:secret@cache.example.com?ssl_cert_reqs=none",
    ],
)
def test_remote_redis_protection(url):
    with pytest.raises(ValidationError):
        WorkerSettings(environment="staging", redis_url=url)


def test_local_redis():
    WorkerSettings(redis_url="redis://localhost:6379/0")


def test_partial_settings_fail_safely(ai, monkeypatch, capsys):
    for service in ("r2", "redis", "resend"):
        assert check_config.main([service]) == 2
    monkeypatch.setenv("EASEHR_REDIS_URL", ai)
    assert check_config.main(["redis"]) == 2
    monkeypatch.setenv("EASEHR_GEMINI_API_KEY", ai + " ")
    assert check_config.main(["ai", "--live"]) == 2
    out = capsys.readouterr()
    assert ai not in out.out + out.err


def test_no_accidental_live_call(monkeypatch, ai, capsys):
    calls = []

    async def fake(settings):
        calls.append(settings.gemini_api_key.get_secret_value())
        return True

    monkeypatch.setattr(check_config, "check_gemini", fake)
    assert check_config.main(["ai"]) == 0
    monkeypatch.setenv("EASEHR_ENVIRONMENT", "testing")
    assert check_config.main(["ai", "--live"]) == 2
    assert not calls
    monkeypatch.setenv("EASEHR_ENVIRONMENT", "development")
    other = secrets.token_urlsafe(24)
    monkeypatch.setattr(check_config.getpass, "getpass", lambda _: other)
    assert check_config.main(["ai", "--live", "--prompt-key"]) == 0
    assert calls == [other]
    out = capsys.readouterr()
    assert other not in out.out + out.err


@pytest.mark.parametrize(
    "case",
    [
        "valid",
        "redirect",
        "denied",
        "bad_json",
        "too_large",
        "invalid",
        "timeout",
        "blocked",
    ],
)
def test_fictional_gemini_probe(ai, case, caplog, capsys):
    calls = []

    def handle(request):
        calls.append(request.url.host)
        assert (
            str(request.url)
            == "https://generativelanguage.googleapis.com/v1beta/models/gemini-test:generateContent"
        )
        assert request.headers["x-goog-api-key"] == ai
        assert ai not in request.content.decode()
        assert (
            json.loads(request.content)["generationConfig"]["maxOutputTokens"] == 1024
        )
        if case == "redirect":
            return httpx.Response(307, headers={"location": "https://example.com"})
        if case == "denied":
            return httpx.Response(403, text=ai)
        if case == "timeout":
            raise httpx.ReadTimeout(ai)
        if case == "bad_json":
            return httpx.Response(200, text=ai)
        if case == "too_large":
            return httpx.Response(200, text=" " * 65537)
        if case == "blocked":
            return httpx.Response(
                200, json={"promptFeedback": {"blockReason": "SAFETY"}}
            )
        answer = {
            "title": "python developer",
            "mode": "remote" if case == "valid" else "onsite",
        }
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {"parts": [{"text": json.dumps(answer)}]},
                    }
                ]
            },
        )

    result = asyncio.run(
        check_gemini(AISettings(), transport=httpx.MockTransport(handle))
    )
    assert result is (case == "valid")
    assert calls == ["generativelanguage.googleapis.com"]
    out = capsys.readouterr()
    assert ai not in out.out + out.err + caplog.text
