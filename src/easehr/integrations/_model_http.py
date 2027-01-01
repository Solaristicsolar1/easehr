"""Bounded HTTP transport shared by fixed model endpoints."""

import asyncio
import json

import httpx


def _unique(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("Duplicate response field")
        result[name] = value
    return result


async def post_json(settings, endpoint, headers, payload, transport):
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
                    **headers,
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
        return json.loads(data, object_pairs_hook=_unique)
    except (httpx.HTTPError, TimeoutError, ValueError, RecursionError):
        return None
