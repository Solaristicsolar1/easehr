import asyncio
import secrets
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from easehr.core.integration_config import AISettings
from easehr.modules.organisations.agent_tools import (
    POLICY,
    Authority,
    RecruitmentRun,
    ToolDenied,
)

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def scope(clean_env):
    company, other = uuid4(), uuid4()
    settings = AISettings(
        ai_provider="gemini",
        ai_model="gemini-test",
        gemini_api_key=secrets.token_urlsafe(32),
        ai_draft_companies={company, other},
        agent_max_steps=20,
    )
    return settings, company, other


@pytest.mark.parametrize(
    "change",
    [
        {"environment": "testing"},
        {"environment": "staging"},
        {"environment": "production"},
        {"agent_paused": True},
        {"ai_draft_companies": frozenset()},
    ],
)
async def test_disabled_run(scope, change):
    settings, company, _ = scope
    with pytest.raises(ToolDenied):
        RecruitmentRun(settings.model_copy(update=change), company, AsyncMock())


@pytest.mark.parametrize(
    "name",
    [
        "publish_vacancy",
        "send_invitation",
        "hire_candidate",
        "reject_candidate",
        "unknown",
        "draft_vacancy ",
        "DRAFT_VACANCY",
    ],
)
async def test_denial_closes_run(scope, name):
    settings, company, _ = scope
    handler = AsyncMock()
    run = RecruitmentRun(settings, company, handler)
    for attempt in (name, "draft_vacancy"):
        with pytest.raises(ToolDenied):
            await run.invoke(company, attempt)
    handler.assert_not_called()


async def test_no_switch_even_between_enabled_companies(scope):
    settings, company, other = scope
    handler = AsyncMock()
    run = RecruitmentRun(settings, company, handler)
    with pytest.raises(ToolDenied):
        await run.invoke(other, "draft_vacancy")
    handler.assert_not_called()


async def test_one_call_even_when_racing(scope):
    settings, company, _ = scope
    started = asyncio.Event()
    finish = asyncio.Event()

    async def draft():
        started.set()
        await finish.wait()
        return "preview"

    run = RecruitmentRun(settings, company, draft)
    async with asyncio.timeout(2):
        first = asyncio.create_task(run.invoke(company, "draft_vacancy"))
        await started.wait()
        with pytest.raises(ToolDenied):
            await run.invoke(company, "draft_vacancy")
        finish.set()
        assert await first == "preview"


async def test_failure_consumes_attempt(scope):
    settings, company, _ = scope
    handler = AsyncMock(side_effect=TimeoutError)
    run = RecruitmentRun(settings, company, handler)
    for _ in range(2):
        with pytest.raises(ToolDenied):
            await run.invoke(company, "draft_vacancy")
    handler.assert_awaited_once_with()


async def test_late_reply_is_discarded_even_if_handler_ignores_cancellation(scope):
    settings, company, _ = scope

    async def stubborn():
        try:
            await asyncio.sleep(5)
        except asyncio.CancelledError:
            return "too late"

    run = RecruitmentRun(
        settings.model_copy(update={"agent_timeout_seconds": 1}), company, stubborn
    )
    with pytest.raises(ToolDenied):
        await run.invoke(company, "draft_vacancy")


async def test_policy_cannot_be_extended_at_runtime():
    assert POLICY["publish_vacancy"] is Authority.APPROVAL_REQUIRED
    assert POLICY["hire_candidate"] is Authority.HUMAN_ONLY
    with pytest.raises(TypeError):
        POLICY["publish_vacancy"] = Authority.PREVIEW
