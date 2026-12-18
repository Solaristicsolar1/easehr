from unicodedata import normalize

from anyio import CapacityLimiter, to_thread
from argon2 import PasswordHasher, Type, extract_parameters
from argon2.exceptions import InvalidHashError, VerificationError
from pydantic import SecretStr

_HASHER = PasswordHasher(
    type=Type.ID,
    memory_cost=65536,
    time_cost=3,
    parallelism=1,
    salt_len=16,
    hash_len=32,
)

_LIMIT = CapacityLimiter(2)


def _normalise(password: SecretStr) -> str:
    """Normalise password input without removing spaces."""

    value = password.get_secret_value()

    if len(value) > 512:
        raise ValueError("Password is too long.")

    value = normalize("NFC", value)

    if not 1 <= len(value) <= 128 or "\x00" in value:
        raise ValueError("Invalid password.")

    return value


async def hash_password(password: SecretStr) -> SecretStr:
    """Validate and securely hash a new password."""

    value = _normalise(password)

    if len(value) < 15 or value.isspace():
        raise ValueError("Use at least 15 characters including a non-space character.")

    encoded = await to_thread.run_sync(
        _HASHER.hash,
        value,
        limiter=_LIMIT,
    )

    return SecretStr(encoded)


async def verify_password(
    password: SecretStr,
    stored: SecretStr,
) -> bool:
    """Verify a password against an existing Argon2id hash."""

    encoded = stored.get_secret_value()

    if len(encoded) > 256 or not encoded.isascii() or "\x00" in encoded:
        return False

    try:
        value = _normalise(password)
        params = extract_parameters(encoded)

    except ValueError:
        return False

    if (
        params.type != Type.ID
        or params.version != 19
        or not 19456 <= params.memory_cost <= _HASHER.memory_cost
        or not 2 <= params.time_cost <= _HASHER.time_cost
        or params.parallelism != 1
        or params.salt_len != 16
        or params.hash_len != 32
    ):
        return False

    try:
        return await to_thread.run_sync(
            _HASHER.verify,
            encoded,
            value,
            limiter=_LIMIT,
        )

    except (InvalidHashError, VerificationError, UnicodeError):
        return False


def needs_rehash(stored: SecretStr) -> bool:
    """Call only after successful verification."""

    return _HASHER.check_needs_rehash(stored.get_secret_value())
