from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from easehr.modules.users.models import User
from easehr.modules.users.schemas import UserCreate, UserRead


def test_maximum_local_part():
    email = "a" * 64 + "@example.com"

    assert UserCreate(email=email).email == email


def test_email_normalisation():
    data = UserCreate(
        email="  Ada+HR@BÜCHER.de  ",
    )

    assert data.email == "Ada+HR@xn--bcher-kva.de"


@pytest.mark.parametrize(
    "email",
    [
        "",
        "invalid",
        "a b@example.com",
        "a@example.com\n",
        "a\x00@example.com",
        "a" * 65 + "@example.com",
        "à@example.com",
        None,
        42,
    ],
)
def test_invalid_email(email):
    with pytest.raises(ValidationError):
        UserCreate(email=email)


@pytest.mark.parametrize(
    "field",
    [
        "id",
        "tenant_id",
        "organisation_id",
        "role",
        "is_root_owner",
        "email_verified_at",
        "disabled_at",
        "mfa_enabled",
        "password_hash",
    ],
)
def test_user_rejects_extra_fields(field):
    with pytest.raises(ValidationError) as exc:
        UserCreate.model_validate(
            {
                "email": "ada@example.com",
                field: True,
            }
        )

    assert exc.value.errors()[0]["type"] == "extra_forbidden"


def test_user_read():
    now = datetime.now(UTC)

    user = User(
        id=uuid4(),
        email="ada@example.com",
        created_at=now,
        updated_at=now,
    )

    data = UserRead.model_validate(user)

    assert data.model_dump() == {
        "id": user.id,
        "email": user.email,
        "email_verified_at": None,
        "created_at": now,
        "updated_at": now,
    }
