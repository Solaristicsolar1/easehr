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
