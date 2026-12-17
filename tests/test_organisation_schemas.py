from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from easehr.modules.organisations.models import Organisation
from easehr.modules.organisations.schemas import OrganisationCreate, OrganisationRead


def test_name_is_trimmed():
    """Verify whitespace trimming and Unicode preservation."""

    data = OrganisationCreate(
        name="  Àjọ  Community Bank  ",
    )

    assert data.model_dump() == {
        "name": "Àjọ  Community Bank",
    }


def test_maximum_name_length():
    """Verify the maximum permitted name length."""

    assert OrganisationCreate(name="A" * 255).name == "A" * 255


@pytest.mark.parametrize(
    "name",
    [
        "",
        " \t\n",
        "A" * 256,
        None,
        42,
        "A\x00B",
    ],
)
def test_invalid_name(name):
    """Verify that invalid organisation names are rejected."""

    with pytest.raises(ValidationError) as exc:
        OrganisationCreate.model_validate({"name": name})

    assert exc.value.errors()[0]["loc"] == ("name",)


@pytest.mark.parametrize(
    "key",
    [
        "id",
        "tenant_id",
        "owner_id",
        "created_at",
        "updated_at",
    ],
)
def test_extra_fields_are_rejected(key):
    """Prevent clients from supplying server-managed fields."""

    with pytest.raises(ValidationError) as exc:
        OrganisationCreate.model_validate(
            {
                "name": "Sample",
                key: "unexpected",
            }
        )

    error = exc.value.errors()[0]

    assert error["loc"] == (key,)
    assert error["type"] == "extra_forbidden"


def test_read_from_orm():
    """Verify response serialization from a SQLAlchemy object."""

    now = datetime.now(UTC)

    row = Organisation(
        id=uuid4(),
        name="Sample",
        created_at=now,
        updated_at=now,
    )

    result = OrganisationRead.model_validate(row)

    assert result.id == row.id
    assert result.created_at == result.updated_at == now

    assert set(result.model_dump()) == {
        "id",
        "name",
        "created_at",
        "updated_at",
    }

    assert result.model_dump(mode="json")["id"] == str(row.id)


def test_read_rejects_naive_timestamp():
    """Reject timestamps without timezone information."""

    with pytest.raises(ValidationError) as exc:
        OrganisationRead(
            id=uuid4(),
            name="Sample",
            created_at="2026-01-01T12:00:00",
            updated_at=datetime.now(UTC),
        )

    assert exc.value.errors()[0]["type"] == "timezone_aware"
