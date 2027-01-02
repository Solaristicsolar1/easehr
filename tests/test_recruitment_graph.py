import asyncio
import secrets
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from easehr.core.integration_config import AISettings
from easehr.modules.organisations.agent_tools import RecruitmentRun
from easehr.modules.organisations.recruitment_graph import (
    RequestData,
    coordinate,
    supervisor,
)
from easehr.modules.organisations.vacancy_drafts import Draft

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def companies(clean_env):
    a, b = uuid4(), uuid4()
    settings = AISettings(
        ai_provider="gemini",
        ai_model="gemini-test",
        gemini_api_key=secrets.token_urlsafe(32),
        ai_draft_companies={a, b},
        agent_max_steps=1,
    )
    return settings, a, b


def reply(title="Farm developer"):
    return {
        "title": title,
        "summary": "Private example",
        "responsibilities": ["Write tests"],
        "requirements": [],
        "questions": ["When should work start?"],
    }


@pytest.mark.parametrize(
    ("payload", "events"),
    [
        (None, [{"draft": {"status": "failed"}}]),
        (
            reply() | {"publish": True},
            [{"draft": {"status": "received"}}, {"validate": {"status": "failed"}}],
        ),
        (
            reply(),
            [
                {"draft": {"status": "received"}},
                {"validate": {"status": "valid"}},
                {"review": {"status": "hr_review"}},
            ],
        ),
    ],
)
async def test_only_status_labels_reach_graph_state(companies, payload, events):
    settings, a, _ = companies
    handler = AsyncMock(return_value=payload)
    data = RequestData(RecruitmentRun(settings, a, handler), a, Draft.model_validate)
    updates = [
        event
        async for event in supervisor.astream(
            {"status": "start"}, context=data, stream_mode="updates"
        )
    ]
    assert updates == events
    assert data.raw is None
    assert (data.preview is not None) == ("review" in events[-1])
    handler.assert_awaited_once_with()


async def test_concurrent_companies_and_no_replay(companies):
    settings, a, b = companies
    both = asyncio.Barrier(2)

    async def generate(title):
        await both.wait()
        return reply(title)

    first = RecruitmentRun(settings, a, lambda: generate("Farmer"))
    second = RecruitmentRun(settings, b, lambda: generate("Writer"))
    async with asyncio.timeout(5):
        results = await asyncio.gather(
            coordinate(first, a, Draft.model_validate),
            coordinate(second, b, Draft.model_validate),
        )
    assert [result.title for result in results] == ["Farmer", "Writer"]
    assert await coordinate(first, a, Draft.model_validate) is None


async def test_company_substitution_denied(companies):
    settings, a, b = companies
    handler = AsyncMock(return_value=reply())
    assert (
        await coordinate(RecruitmentRun(settings, a, handler), b, Draft.model_validate)
        is None
    )
    handler.assert_not_called()


async def test_graph_does_not_reset_deadline(companies):
    settings, a, _ = companies
    handler = AsyncMock(return_value=reply())
    run = RecruitmentRun(
        settings.model_copy(update={"agent_timeout_seconds": 1}), a, handler
    )
    await asyncio.sleep(1.05)
    assert await coordinate(run, a, Draft.model_validate) is None
    handler.assert_not_called()


async def test_live_draft_progress_before_model_reply(companies):
    import json

    from easehr.modules.authentication.account_app import draft_events

    settings, company, _ = companies
    release = asyncio.Event()
    stopped = asyncio.Event()

    async def model():
        try:
            await release.wait()
            return reply()
        finally:
            stopped.set()

    async def finish(progress):
        result = await coordinate(
            RecruitmentRun(settings, company, model),
            company,
            Draft.model_validate,
            progress=progress,
        )
        return 200, result

    stream = draft_events(finish)
    async with asyncio.timeout(3):
        first = json.loads(await anext(stream))
        assert first["stage"] == "draft" and set(first) == {"stage", "ms"}
        assert not stopped.is_set()
        await stream.aclose()
        assert stopped.is_set()
