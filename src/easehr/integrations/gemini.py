"""Minimal, opt-in connectivity test with one fixed fictional vacancy."""

import asyncio
import json

import httpx

from easehr.core.integration_config import AISettings


async def check_gemini(settings: AISettings, *, transport=None) -> bool:
    """Send no user content. Never print provider errors, headers or generated text."""
    if settings.environment == "testing":
        return False
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.ai_model}:generateContent"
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
                return False
            data = bytearray()
            async for chunk in response.aiter_bytes():
                if len(data) + len(chunk) > 65536:
                    return False
                data.extend(chunk)
        candidate = json.loads(data)["candidates"][0]
        if candidate["finishReason"] != "STOP":
            return False
        output = candidate["content"]["parts"][-1]["text"]
        return json.loads(output) == {"title": "python developer", "mode": "remote"}
    except (
        httpx.HTTPError,
        TimeoutError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        RecursionError,
    ):
        return False
