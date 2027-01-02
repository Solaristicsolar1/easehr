"""Server-owned tools for a single, already authorised recruitment request."""

import asyncio
from collections.abc import Awaitable, Callable
from enum import Enum, auto
from types import MappingProxyType
from uuid import UUID

from easehr.core.integration_config import AISettings


class Authority(Enum):
    PREVIEW = auto()
    APPROVAL_REQUIRED = auto()
    HUMAN_ONLY = auto()
    DENIED = auto()


POLICY = MappingProxyType(
    {
        "draft_vacancy": Authority.PREVIEW,
        "publish_vacancy": Authority.APPROVAL_REQUIRED,
        "send_invitation": Authority.APPROVAL_REQUIRED,
        "hire_candidate": Authority.HUMAN_ONLY,
        "reject_candidate": Authority.HUMAN_ONLY,
    }
)


class ToolDenied(Exception):
    """Never include a caller's arguments or provider response in an error."""


def enabled(settings: AISettings, company: UUID) -> bool:
    return (
        settings.environment == "development"
        and not settings.agent_paused
        and company in settings.ai_draft_companies
    )


class RecruitmentRun[T]:
    """Construct only after vacancy_draft_gate reserves one approved preview attempt.

    Bind the validated input in the server's callback. A dispatch cannot
    supply a new brief, company, handler, credentials or approval flag.
    Keep the instance local to one asyncio event loop and one request.
    """

    def __init__(
        self, settings: AISettings, company: UUID, draft: Callable[[], Awaitable[T]]
    ):
        if not enabled(settings, company):
            raise ToolDenied
        self._company = company
        self._handlers = MappingProxyType({"draft_vacancy": draft})
        self._deadline = (
            asyncio.get_running_loop().time() + settings.agent_timeout_seconds
        )
        # One database reservation buys at most one provider request.
        self._steps = min(settings.agent_max_steps, 1)

    @property
    def deadline(self) -> float:
        """Share the original cutoff across every node of this run."""
        return self._deadline

    async def invoke(self, company: UUID, name: str) -> T:
        clock = asyncio.get_running_loop().time
        if self._steps <= 0 or clock() >= self._deadline:
            raise ToolDenied
        # Consume before the first await, including denied and failed calls.
        self._steps -= 1
        if (
            company != self._company
            or type(name) is not str
            or POLICY.get(name, Authority.DENIED) is not Authority.PREVIEW
            or name not in self._handlers
        ):
            raise ToolDenied
        try:
            async with asyncio.timeout_at(self._deadline):
                result = await self._handlers[name]()
        except TimeoutError:
            raise ToolDenied from None
        # A callback might have caught cancellation or blocked the loop.
        if clock() >= self._deadline:
            raise ToolDenied
        return result
