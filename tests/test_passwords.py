import secrets

import pytest
from argon2 import PasswordHasher, Type, extract_parameters
from pydantic import SecretStr

from easehr.modules.authentication.passwords import (
    hash_password,
    needs_rehash,
    verify_password,
)

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def test_hash_and_verify():
    password = SecretStr(secrets.token_urlsafe(24))

    first = await hash_password(password)
    second = await hash_password(password)

    assert first != second

    assert extract_parameters(first.get_secret_value()).type == Type.ID

    assert await verify_password(password, first)

    assert not await verify_password(
        SecretStr(secrets.token_urlsafe(24)),
        first,
    )

    assert not needs_rehash(first)

    assert first.get_secret_value() not in repr(first)
    assert password.get_secret_value() not in repr(password)


@pytest.mark.parametrize("size", [15, 128])
async def test_allowed_lengths(size):
    password = SecretStr(secrets.token_hex(64)[:size])

    assert await verify_password(
        password,
        await hash_password(password),
    )


@pytest.mark.parametrize("size", [0, 14, 129, 513])
async def test_invalid_lengths(size):
    with pytest.raises(ValueError):
        await hash_password(SecretStr(secrets.token_hex(260)[:size]))


async def test_blank_and_null():
    for value in (
        " " * 20,
        secrets.token_hex(10) + "\x00",
    ):
        with pytest.raises(ValueError):
            await hash_password(SecretStr(value))


async def test_unicode_and_spaces():
    prefix = secrets.token_hex(10)

    stored = await hash_password(SecretStr(prefix + "é "))

    assert await verify_password(
        SecretStr(prefix + "e\u0301 "),
        stored,
    )

    assert not await verify_password(
        SecretStr(prefix + "é"),
        stored,
    )


async def test_upgrade():
    password = SecretStr(secrets.token_urlsafe(24))

    previous = PasswordHasher(
        time_cost=2,
        memory_cost=19456,
        parallelism=1,
    )

    stored = SecretStr(previous.hash(password.get_secret_value()))

    assert await verify_password(password, stored)

    assert needs_rehash(stored)


async def test_invalid_hashes():
    password = SecretStr(secrets.token_urlsafe(24))

    for invalid in (
        "",
        "malformed",
        "x" * 257,
        "$argon2id$v=19$m=65536,t=3,p=1$x$y",
    ):
        assert not await verify_password(
            password,
            SecretStr(invalid),
        )


async def test_unsupported_profile():
    password = SecretStr(secrets.token_urlsafe(24))

    other = PasswordHasher(
        memory_cost=19456,
        time_cost=2,
        parallelism=2,
    )

    stored = SecretStr(other.hash(password.get_secret_value()))

    assert not await verify_password(password, stored)
