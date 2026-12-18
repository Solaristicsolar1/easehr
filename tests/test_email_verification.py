import asyncio
from hashlib import sha256
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pydantic import SecretStr

from easehr.modules.authentication.email_verification import (
    consume_verification,
    issue_verification,
)


def test_issue_digest():
    """Verify secure token generation and hashed storage."""

    session = AsyncMock()

    session.scalar.return_value = "test@example.com"

    mail = asyncio.run(issue_verification(session, uuid4()))

    raw = mail.token.get_secret_value()

    assert len(raw) == 64

    assert raw not in repr(mail)

    assert mail.recipient not in repr(mail)

    assert session.scalar.await_args.args[1]["digest"] == sha256(raw.encode()).digest()


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "a" * 63,
        "a" * 65,
        "Z" * 64,
        "a" * 64 + "\n",
    ],
)
def test_invalid_token(raw):
    """Reject malformed tokens before database access."""

    session = AsyncMock()

    assert not asyncio.run(
        consume_verification(
            session,
            SecretStr(raw),
        )
    )

    session.scalar.assert_not_awaited()
