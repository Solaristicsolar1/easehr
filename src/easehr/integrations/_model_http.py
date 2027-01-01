"""Bounded HTTP transport shared by fixed model endpoints."""

import asyncio
import json
import ssl
from contextvars import ContextVar

import httpx

# Opt in only inside the local probe. Never capture payloads or exception text.
probe_failures: ContextVar[list[str] | None] = ContextVar(
    "probe_failures", default=None
)


def fail(reason: str) -> None:
    failures = probe_failures.get()
    if failures is not None and not failures:
        failures.append(reason)


def _unique(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("Duplicate response field")
        result[name] = value
    return result


async def post_json(settings, endpoint, headers, payload, transport):
    return await request_json(
        settings, endpoint, headers, payload, transport, method="POST"
    )


async def request_json(settings, endpoint, headers, payload, transport, *, method):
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
                method,
                endpoint,
                json=payload,
                headers={
                    **headers,
                    "Accept-Encoding": "identity",
                },
            ) as response,
        ):
            if response.status_code != 200:
                hints = {
                    400: "Request rejected. Check model availability and JSON support.",
                    401: "Authentication failed. Verify the key in Groq Console.",
                    403: "Access denied. Check project and model permissions.",
                    404: "Endpoint or model unavailable. Check model access.",
                    413: "Request too large. Check the model limits.",
                    422: "Provider could not process the request.",
                    429: "Rate or quota limit reached. Check Groq usage before retrying.",
                }
                status = response.status_code
                return fail(
                    f"HTTP {status}. "
                    + hints.get(
                        status,
                        "Provider error. Check service status."
                        if status >= 500
                        else "Unexpected provider status.",
                    )
                )
            if response.headers.get("content-encoding", "identity") != "identity":
                return fail("Unexpected response compression.")
            data = bytearray()
            async for chunk in response.aiter_bytes():
                if len(data) + len(chunk) > 65536:
                    return fail("Response exceeds the 64 KiB limit.")
                data.extend(chunk)
        return json.loads(data, object_pairs_hook=_unique)
    except (httpx.TimeoutException, TimeoutError):
        return fail("Groq request timed out.")
    except httpx.ConnectError as error:
        if isinstance(error.__cause__, ssl.SSLError):
            return fail(
                "TLS connection failed. Check system time and trusted certificates."
            )
        return fail(
            "Connection failed. Check WSL internet, DNS and TLS access to api.groq.com."
        )
    except httpx.HTTPError:
        return fail("Network error while communicating with Groq.")
    except (ValueError, RecursionError):
        return fail("Invalid JSON in the provider response.")
