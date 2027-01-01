import asyncio
import json
import secrets

import httpx
import pytest
from pydantic import ValidationError

from easehr import check_config
from easehr.core.integration_config import AISettings
from easehr.integrations import groq

OUTPUT = {
    "title": "Python developer",
    "summary": "Build tools.",
    "requirements": ["Python"],
    "responsibilities": ["Maintain APIs."],
    "questions": [],
}


@pytest.fixture
def configured(monkeypatch):
    key = secrets.token_urlsafe(32)
    monkeypatch.setenv("EASEHR_ENVIRONMENT", "development")
    monkeypatch.setenv("EASEHR_AI_PROVIDER", "groq")
    monkeypatch.setenv("EASEHR_AI_MODEL", "llama-3.3-70b-versatile")
    monkeypatch.setenv("EASEHR_GROQ_API_KEY", key)
    monkeypatch.delenv("EASEHR_GEMINI_API_KEY", raising=False)
    return key


def reply(content, finish="stop"):
    return httpx.Response(
        200,
        json={
            "choices": [
                {
                    "finish_reason": finish,
                    "message": {"role": "assistant", "content": content},
                }
            ]
        },
    )


def test_settings(configured):
    for kwargs in (
        {"environment": "testing"},
        {"environment": "production"},
        {"ai_model": "other"},
        {"gemini_api_key": configured},
        {"groq_api_key": ""},
        {"ai_policy_companies": ["00000000-0000-0000-0000-000000000001"]},
    ):
        with pytest.raises(ValidationError):
            AISettings(**kwargs)
    assert "groq_api_key" not in AISettings().model_dump()
    assert configured not in repr(AISettings()) + AISettings().model_dump_json()


def test_groq_wire(configured):
    def send(request):
        assert str(request.url) == groq.ENDPOINT
        assert request.headers["authorization"] == "Bearer " + configured
        body = json.loads(request.content)
        assert configured not in request.content.decode()
        assert body["messages"][1] == {"role": "user", "content": "Job {example}"}
        assert "tools" not in body
        return reply(json.dumps(OUTPUT))

    result = asyncio.run(
        groq.draft(
            AISettings(),
            "Draft a job.",
            "Job {example}",
            transport=httpx.MockTransport(send),
        )
    )
    assert result == OUTPUT


def test_reject_bad_response(configured):
    for response in [
        reply('{"x":1,"x":2}'),
        reply("{}", "length"),
        reply(json.dumps({"secret": configured})),
        reply("[]"),
        httpx.Response(429),
        httpx.Response(307, headers={"Location": "https://example.org"}),
        httpx.Response(200, content=b" " * 65537),
    ]:

        async def invoke(response=response):
            return await groq.draft(
                AISettings(),
                "Draft",
                "Job",
                transport=httpx.MockTransport(lambda _: response),
            )

        assert asyncio.run(invoke()) is None


def test_live_probe(configured, monkeypatch, capsys):
    async def fake(*args):
        return reply(json.dumps(OUTPUT)).json()

    monkeypatch.setattr(groq, "post_json", fake)
    monkeypatch.setattr(check_config.getpass, "getpass", lambda _: configured)
    assert check_config.main(["ai", "--live", "--prompt-key"]) == 0
    output = capsys.readouterr().out
    assert (
        "HR review" in output
        and configured not in output
        and OUTPUT["title"] not in output
    )


def test_private_file_probe_and_server(clean_env, tmp_path, monkeypatch, capsys):
    path = tmp_path / ".env.ai"
    secret = secrets.token_urlsafe(32)
    path.write_text(f"EASEHR_GROQ_API_KEY={secret}\n")
    path.chmod(0o600)

    async def probe(config):
        return config.groq_api_key.get_secret_value() == secret

    monkeypatch.setattr(check_config, "check_groq", probe)
    assert check_config.main(["ai", "--groq", "--live"]) == 0
    monkeypatch.setenv("EASEHR_AI_PROVIDER", "groq")
    monkeypatch.setenv("EASEHR_AI_MODEL", "llama-3.3-70b-versatile")
    with pytest.raises(ValidationError):
        AISettings()
    monkeypatch.setenv("EASEHR_GROQ_ENV_FILE", "true")
    assert AISettings().groq_api_key.get_secret_value() == secret
    assert secret not in capsys.readouterr().out


def test_invalid_private_files(clean_env, tmp_path, capsys):
    path = tmp_path / ".env.ai"
    secret = secrets.token_urlsafe(32)
    entry = f"EASEHR_GROQ_API_KEY={secret}"
    for content, mode in [
        (entry, 0o644),
        ("", 0o600),
        (entry + "\n" + entry, 0o600),
        (entry + "\nEASEHR_AGENT_PAUSED=false", 0o600),
        ("EASEHR_GROQ_API_KEY=$(touch bad)", 0o600),
    ]:
        path.write_text(content)
        path.chmod(mode)
        assert check_config.main(["ai", "--groq"]) == 2
    assert not (tmp_path / "bad").exists()
    path.rename(tmp_path / "target")
    path.symlink_to(tmp_path / "target")
    assert check_config.main(["ai", "--groq"]) == 2
    assert secret not in capsys.readouterr().out


@pytest.mark.parametrize(
    "case,hint",
    [
        (400, "HTTP 400"),
        (401, "Authentication failed"),
        (403, "Access denied"),
        (404, "model unavailable"),
        (429, "quota"),
        (503, "Provider error"),
        ("timeout", "timed out"),
        ("connect", "Connection failed"),
        ("length", "token limit"),
        ("schema", "summary"),
        ("json", "invalid or duplicate"),
    ],
)
def test_safe_probe_failure(configured, monkeypatch, capsys, case, hint):
    original = groq.post_json
    calls = []

    def handle(request):
        calls.append(1)
        if case == "timeout":
            raise httpx.ReadTimeout(configured)
        if case == "connect":
            raise httpx.ConnectError(configured)
        if case == "schema":
            return reply(
                json.dumps(OUTPUT | {"summary": "x" * 241, "privateField": 123})
            )
        if case == "length":
            return reply("{}", "length")
        if case == "json":
            return reply("privateField")
        return httpx.Response(case, text=configured)

    async def mock(settings, endpoint, headers, body, transport):
        return await original(
            settings, endpoint, headers, body, httpx.MockTransport(handle)
        )

    monkeypatch.setattr(groq, "post_json", mock)
    assert check_config.main(["ai", "--live"]) == 1
    out = capsys.readouterr()
    assert hint in out.out
    assert (
        configured not in out.out + out.err and "privateField" not in out.out + out.err
    )
    assert len(calls) == 1


def test_groq_catalog(clean_env, tmp_path, monkeypatch, capsys):
    secret = secrets.token_urlsafe(32)
    path = tmp_path / ".env.ai"
    path.write_text("EASEHR_GROQ_API_KEY=" + secret)
    path.chmod(0o600)
    model = "llama-3.1-8b-instant"

    def handle(request):
        assert str(request.url) == "https://api.groq.com/openai/v1/models"
        assert request.method == "GET" and not request.content
        assert request.headers["Authorization"] == "Bearer " + secret
        return httpx.Response(
            200,
            json={
                "data": [
                    {"id": model},
                    {"id": secret},
                    {"id": "openai/gpt-oss-20b", "active": False},
                ]
            },
        )

    real = groq.available_models

    async def catalog(settings):
        return await real(settings, transport=httpx.MockTransport(handle))

    monkeypatch.setattr(groq, "available_models", catalog)
    assert check_config.main(["ai", "--groq", "--list-models"]) == 0
    out = capsys.readouterr().out
    assert model in out and secret not in out and "gpt-oss" not in out
    monkeypatch.setenv("EASEHR_AI_MODEL", model)

    async def probe(settings):
        return settings.ai_model == model

    monkeypatch.setattr(check_config, "check_groq", probe)
    assert check_config.main(["ai", "--groq", "--live"]) == 0
    monkeypatch.setenv("EASEHR_AI_MODEL", "untrusted")
    assert check_config.main(["ai", "--groq", "--live"]) == 2


@pytest.mark.parametrize("model", ["openai/gpt-oss-20b", "openai/gpt-oss-120b"])
def test_groq_oss(configured, model):
    def handle(request):
        data = json.loads(request.content)
        assert data["model"] == model
        assert data["include_reasoning"] is False
        return reply(json.dumps(OUTPUT))

    assert (
        asyncio.run(
            groq.draft(
                AISettings(ai_model=model),
                "Draft",
                "Job",
                transport=httpx.MockTransport(handle),
            )
        )
        == OUTPUT
    )


def test_saved_model_for_probe_and_launcher(clean_env, tmp_path, monkeypatch, capsys):
    secret = secrets.token_urlsafe(32)
    path = tmp_path / ".env.ai"
    model = "openai/gpt-oss-20b"
    path.write_text(f"EASEHR_AI_MODEL={model}\nEASEHR_GROQ_API_KEY={secret}\n")
    path.chmod(0o600)
    assert check_config.main(["ai", "--groq"]) == 0
    out = capsys.readouterr().out
    assert model in out and secret not in out
    monkeypatch.setenv("EASEHR_GROQ_ENV_FILE", "true")
    monkeypatch.setenv("EASEHR_AI_PROVIDER", "groq")
    assert AISettings().ai_model == model
    monkeypatch.setenv("EASEHR_AI_MODEL", "openai/gpt-oss-120b")
    assert AISettings().ai_model == "openai/gpt-oss-120b"
    monkeypatch.delenv("EASEHR_AI_MODEL")
    assert AISettings().ai_model == model
    for extra in [
        "EASEHR_AI_MODEL=invalid",
        "EASEHR_AI_MODEL=" + model + "\nEASEHR_AI_MODEL=" + model,
    ]:
        path.write_text(f"EASEHR_GROQ_API_KEY={secret}\n{extra}\n")
        assert check_config.main(["ai", "--groq"]) == 2
        assert secret not in capsys.readouterr().out
