"""Bounded Gemini JSON requests for the private probe and vacancy drafts."""

import json

import httpx

from easehr.core.integration_config import AISettings
from easehr.integrations._model_http import _unique, post_json


async def check_gemini(settings: AISettings, *, transport=None) -> bool:
    """Send no user content. Never print provider errors, headers or generated text."""
    if settings.environment == "testing" or settings.ai_provider != "gemini":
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


async def generate_json(
    settings: AISettings, payload: dict, *, transport=None
) -> dict | None:
    if settings.environment == "testing" or settings.ai_provider != "gemini":
        return None
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.ai_model}:generateContent"
    try:
        envelope = await post_json(
            settings,
            endpoint,
            {"x-goog-api-key": settings.gemini_api_key.get_secret_value()},
            payload,
            transport,
        )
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
