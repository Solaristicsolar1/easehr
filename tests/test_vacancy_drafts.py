import json
import secrets

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import text

from easehr.core.integration_config import AISettings
from easehr.integrations.gemini import generate_json
from easehr.modules.organisations import vacancy_drafts as drafts

pytestmark = pytest.mark.anyio
BRIEF = "Hire a remote Python developer to maintain APIs."


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def draft(schedule_api):
    async def send(role="hr", **fields):
        return await schedule_api(
            role,
            "draft",
            "vacancy-draft",
            **({"brief": BRIEF, "fictional": True} | fields),
        )

    return send


async def test_draft_access(
    draft, draft_provider, companies, monkeypatch, account, mfa
):
    for role in ("manager", "security", "self", "weak"):
        assert (await draft(role)).status_code == 403
    assert (await draft(organisation_id=str(companies[1]))).status_code == 403
    assert (await draft(organisation_id=str(companies[2]))).status_code == 403
    for invalid in (
        {"fictional": False},
        {"fictional": 1},
        {"publish": True},
        {"tool": "publish_vacancy", "approved": True},
        {"agent_max_steps": 20},
        {"brief": "short"},
        {"brief": "x" * 1501},
        {"brief": BRIEF + " test@example.com"},
    ):
        assert (await draft(**invalid)).status_code == 400
    assert not draft_provider
    response = await draft()
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["title"] == "Python developer"
    assert draft_provider[0]["contents"] == [
        {"role": "user", "parts": [{"text": BRIEF}]}
    ]
    assert "tools" not in draft_provider[0]
    assert not any(
        token in json.dumps(draft_provider)
        for token in [str(companies[0]), "Green Farm", "Ada"]
    )
    monkeypatch.setenv("EASEHR_AGENT_PAUSED", "true")
    assert (await draft()).status_code == 403
    monkeypatch.delenv("EASEHR_AGENT_PAUSED")
    monkeypatch.delenv("EASEHR_AI_DRAFT_COMPANIES")
    assert (await draft()).status_code == 403
    monkeypatch.delenv("EASEHR_GEMINI_API_KEY")
    assert (await draft()).status_code == 503
    assert len(draft_provider) == 1
    for factory in (*account[2:], mfa[0].sessions):
        async with factory.begin() as db:
            assert not await db.scalar(
                text(
                    "SELECT has_table_privilege(current_user,'vacancy_draft_runs','SELECT,INSERT,UPDATE,DELETE,TRUNCATE')"
                )
            )


async def test_draft_failure_budget(
    draft, draft_provider, monkeypatch, account, companies
):
    async def reject(settings, payload):
        draft_provider.append(payload)
        return {"publish": True, "title": BRIEF}

    monkeypatch.setattr(drafts, "generate_json", reject)
    for status in [502, 502, 502, 429]:
        response = await draft()
        assert response.status_code == status and BRIEF not in response.text
    assert len(draft_provider) == 3
    async with account[1].begin() as db:
        rows = (
            await db.execute(
                text(
                    "SELECT * FROM vacancy_draft_runs WHERE organisation_id=:org ORDER BY started_at"
                ),
                {"org": companies[0]},
            )
        ).all()
        assert [r.outcome for r in rows] == ["failed"] * 3 + ["limited"]
        assert BRIEF not in str(rows)


@pytest.mark.parametrize("stream", [False, True])
async def test_draft_access_revoked_during_request(
    draft, draft_provider, monkeypatch, account, companies, attendance_api, stream
):
    if stream:
        attendance_api.headers["accept"] = "application/x-ndjson"
    fake = drafts.generate_json

    async def suspend(settings, payload):
        async with account[1].begin() as db:
            await db.execute(
                text(
                    "UPDATE memberships SET suspended=true WHERE organisation_id=:org AND role='hr'"
                ),
                {"org": companies[0]},
            )
        return await fake(settings, payload)

    monkeypatch.setattr(drafts, "generate_json", suspend)
    result = await draft()
    if stream:
        last = json.loads(result.text.splitlines()[-1])
        assert last["status"] == 403 and "draft" not in last
    else:
        assert result.status_code == 403
    assert "Python" not in result.text
    async with account[1].begin() as db:
        assert (
            await db.scalar(
                text(
                    "SELECT outcome FROM vacancy_draft_runs WHERE organisation_id=:org"
                ),
                {"org": companies[0]},
            )
            == "withheld"
        )


async def test_invalid_output():
    valid = {
        "title": "Developer",
        "summary": "Maintain APIs",
        "responsibilities": ["Write code"],
        "requirements": [],
        "questions": [],
    }
    for extra in (
        {"title": "x" * 101},
        {"summary": "<script>bad</script>"},
        {"questions": [" "]},
        {"responsibilities": []},
        {"publish": True},
        {"requirements": ["x"] * 6},
    ):
        with pytest.raises(ValidationError):
            drafts.Draft(**(valid | extra))


async def test_duplicate_json_and_tool_responses(clean_env):
    settings = AISettings(
        ai_provider="gemini",
        ai_model="gemini-test",
        gemini_api_key=secrets.token_urlsafe(32),
    )
    for parts in [
        [{"text": '{"title":"a","title":"b"}'}],
        [{"text": "{}", "functionCall": {"name": "publish"}}],
        [{"functionCall": {"name": "publish"}}, {"text": "{}"}],
    ]:

        def handle(request, parts=parts):
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {"finishReason": "STOP", "content": {"parts": parts}}
                    ]
                },
            )

        assert (
            await generate_json(settings, {}, transport=httpx.MockTransport(handle))
            is None
        )


async def test_tool_timeout_is_a_failed_attempt(
    draft, draft_provider, monkeypatch, account, companies
):
    import asyncio

    async def slow(settings, payload):
        draft_provider.append(payload)
        await asyncio.sleep(10)

    monkeypatch.setenv("EASEHR_AGENT_TIMEOUT_SECONDS", "1")
    monkeypatch.setattr(drafts, "generate_json", slow)
    async with asyncio.timeout(5):
        response = await draft()
    assert response.status_code == 502 and BRIEF not in response.text
    assert len(draft_provider) == 1
    async with account[1].begin() as db:
        assert (
            await db.scalar(
                text(
                    "SELECT outcome FROM vacancy_draft_runs WHERE organisation_id=:org"
                ),
                {"org": companies[0]},
            )
            == "failed"
        )


async def test_groq_hr_draft(draft, draft_provider, monkeypatch, companies):
    from easehr.integrations import groq

    monkeypatch.delenv("EASEHR_GEMINI_API_KEY")
    monkeypatch.setenv("EASEHR_AI_PROVIDER", "groq")
    monkeypatch.setenv("EASEHR_GROQ_API_KEY", secrets.token_urlsafe(32))
    monkeypatch.setenv("EASEHR_AI_MODEL", "llama-3.3-70b-versatile")
    calls = []

    async def fake(settings, endpoint, headers, body, transport):
        calls.append(body)
        content = json.dumps(
            {
                "title": "Developer",
                "summary": "Build tools.",
                "requirements": [],
                "questions": [],
                "responsibilities": ["Write code."],
            }
        )
        return {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": content},
                }
            ]
        }

    monkeypatch.setattr(groq, "post_json", fake)
    assert (await draft()).status_code == 403
    assert (await draft("manager", provider="groq")).status_code == 403
    assert (
        await draft(provider="groq", organisation_id=str(companies[2]))
    ).status_code == 403
    assert not calls
    response = await draft(provider="groq")
    assert response.status_code == 200
    assert response.json()["title"] == "Developer"
    assert len(calls) == 1 and not draft_provider
    assert str(companies[0]) not in json.dumps(calls)
    assert (await draft("owner", provider="groq")).status_code == 200
    assert (
        await draft("owner", provider="groq", organisation_id=str(companies[2]))
    ).status_code == 403
    assert len(calls) == 2


async def test_vacancy_stream(draft, draft_provider, attendance_api, monkeypatch):
    attendance_api.headers["accept"] = "application/x-ndjson"
    assert (await draft("security")).status_code == 403
    assert not draft_provider
    response = await draft()
    assert response.headers["cache-control"] == "no-store"
    events = [json.loads(line) for line in response.text.splitlines()]
    assert [e["stage"] for e in events[:-1]] == [
        "draft",
        "validate",
        "review",
        "access",
    ]
    assert all(set(e) == {"stage", "ms"} for e in events[:-1])
    assert [e["ms"] for e in events] == sorted(e["ms"] for e in events)
    assert events[-1]["draft"]["title"] == "Python developer"
    assert events[-1]["status"] == 200 and len(draft_provider) == 1

    async def bad(*args):
        return {"unexpected": BRIEF}

    monkeypatch.setattr(drafts, "generate_json", bad)
    result = await draft()
    assert BRIEF not in result.text
    rows = [json.loads(line) for line in result.text.splitlines()]
    assert [e.get("stage") for e in rows] == ["draft", "validate", None]
    assert rows[-1]["status"] == 502 and "draft" not in rows[-1]


async def test_draft_access_paused_before_delivery(
    draft, draft_provider, monkeypatch, schedule_api
):
    fake = drafts.generate_json

    async def pause(settings, payload):
        result = await schedule_api("owner", "pause", "permissions")
        assert result.json()["ai_enabled"] is False
        return await fake(settings, payload)

    monkeypatch.setattr(drafts, "generate_json", pause)
    result = await draft()
    assert result.status_code == 403
    assert "Python" not in result.text
