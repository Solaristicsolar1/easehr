"""Groq receives only a fictional job brief and fixed drafting instructions."""

import json

from langchain_core.prompts import ChatPromptTemplate

from easehr.core.integration_config import GROQ_MODELS, AISettings
from easehr.integrations._model_http import _unique, fail, post_json, request_json

ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
FORMAT = """
Return only a JSON object with exactly these fields:
title and summary are strings. responsibilities, requirements and questions
are arrays of at most five strings each. Include at least one responsibility.
Use empty arrays for missing requirements or questions."""


async def available_models(settings: AISettings, *, transport=None) -> list[str] | None:
    """Only expose known model identifiers. Catalog visibility does not guarantee inference."""
    if (
        settings.environment != "development"
        or settings.ai_provider != "groq"
        or not settings.groq_api_key
    ):
        return None
    result = await request_json(
        settings,
        "https://api.groq.com/openai/v1/models",
        {"Authorization": f"Bearer {settings.groq_api_key.get_secret_value()}"},
        None,
        transport,
        method="GET",
    )
    if not isinstance(result, dict) or not isinstance(result.get("data"), list):
        return None
    ids = {
        row["id"]
        for row in result["data"]
        if isinstance(row, dict)
        and isinstance(row.get("id"), str)
        and row.get("active", True) is True
    }
    return [name for name in GROQ_MODELS if name in ids]


async def draft(
    settings: AISettings, instructions: str, brief: str, *, transport=None
) -> dict | None:
    if (
        settings.ai_provider != "groq"
        or settings.environment != "development"
        or settings.agent_paused
        or not settings.groq_api_key
    ):
        return None
    key = settings.groq_api_key.get_secret_value()
    prompt = ChatPromptTemplate.from_messages(
        [("system", "{instructions}"), ("human", "{brief}")]
    )
    system, human = prompt.format_messages(
        instructions=instructions + FORMAT, brief=brief
    )
    body = {
        "model": settings.ai_model,
        "messages": [
            {"role": "system", "content": system.content},
            {"role": "user", "content": human.content},
        ],
        "response_format": {"type": "json_object"},
        "max_completion_tokens": settings.ai_max_output_tokens,
        "temperature": 0.2,
    }
    if settings.ai_model.startswith("openai/gpt-oss-"):
        body["reasoning_effort"] = "low"
        body["include_reasoning"] = False
    response = await post_json(
        settings, ENDPOINT, {"Authorization": f"Bearer {key}"}, body, transport
    )
    try:
        choices = response["choices"]
        if not isinstance(choices, list) or len(choices) != 1:
            return fail("Groq did not return one complete assistant message.")
        choice = choices[0]
        if choice["finish_reason"] == "length":
            return fail("Groq stopped at the output token limit.")
        message = choice["message"]
        if (
            choice["finish_reason"] != "stop"
            or message["role"] != "assistant"
            or message.get("tool_calls")
            or message.get("refusal")
            or not isinstance(message["content"], str)
        ):
            return fail("Groq did not return one complete assistant message.")
        result = json.loads(message["content"], object_pairs_hook=_unique)
        if isinstance(result, dict) and key not in json.dumps(
            result, ensure_ascii=False
        ):
            return result
    except (ValueError, RecursionError):
        return fail("Groq returned invalid or duplicate JSON fields in the draft.")
    except (KeyError, TypeError, AttributeError):
        return fail("Unexpected Groq response format.")
    return fail("Groq draft failed the response safety check.")
