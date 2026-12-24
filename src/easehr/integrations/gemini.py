"""Bounded Gemini JSON requests for the private probe and vacancy drafts."""

import asyncio
import json

import httpx

from easehr.core.integration_config import AISettings


async def check_gemini(settings: AISettings, *, transport=None) -> bool:
    """Send no user content. Never print provider errors, headers or generated text."""
    if settings.environment == "testing":
        return False
    payload = {
        "contents": [
            {
                "parts": [
                    {
                        "text": (
                            "Extract the job title and work mode from this fictional vacancy. "
                            "Return only a JSON object with keys title and mode, both lower case. "
                            "Green Farm needs a remote Python developer."
                        )
                    }
                ]
            }
        ],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0,
            "maxOutputTokens": settings.ai_max_output_tokens,
        },
    }
    result = await generate_json(settings, payload, transport=transport)
    return result == {"title": "python developer", "mode": "remote"}


def _unique(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("Duplicate response field")
        result[name] = value
    return result


async def generate_json(
    settings: AISettings, payload: dict, *, transport=None
) -> dict | None:
    if settings.environment == "testing":
        return None
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.ai_model}:generateContent"
    try:
        async with (
            asyncio.timeout(settings.agent_timeout_seconds),
            httpx.AsyncClient(
                trust_env=False,
                follow_redirects=False,
                transport=transport,
                timeout=settings.agent_timeout_seconds,
            ) as client,
            client.stream(
                "POST",
                endpoint,
                json=payload,
                headers={
                    "x-goog-api-key": settings.gemini_api_key.get_secret_value(),
                    "Accept-Encoding": "identity",
                },
            ) as response,
        ):
            if (
                response.status_code != 200
                or response.headers.get("content-encoding", "identity") != "identity"
            ):
                return None
            data = bytearray()
            async for chunk in response.aiter_bytes():
                if len(data) + len(chunk) > 65536:
                    return None
                data.extend(chunk)
        envelope = json.loads(data, object_pairs_hook=_unique)
        if not isinstance(envelope, dict) or envelope.get("promptFeedback", {}).get(
            "blockReason"
        ):
            return None
        candidates = envelope["candidates"]
        if not isinstance(candidates, list) or len(candidates) != 1:
            return None
        candidate = candidates[0]
        if candidate["finishReason"] != "STOP":
            return None
        parts = candidate["content"]["parts"]
        if (
            not isinstance(parts, list)
            or len(parts) != 1
            or not isinstance(parts[0], dict)
            or parts[0].keys() - {"text", "thoughtSignature"}
        ):
            return None
        output = parts[0]["text"]
        if (
            not isinstance(output, str)
            or settings.gemini_api_key.get_secret_value() in output
        ):
            return None
        result = json.loads(output, object_pairs_hook=_unique)
        return result if isinstance(result, dict) else None
    except (
        httpx.HTTPError,
        TimeoutError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
        RecursionError,
    ):
        return None
