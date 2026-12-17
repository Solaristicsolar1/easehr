from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator


class OrganisationCreate(BaseModel):
    """Validate data required to create an organisation."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        str_strip_whitespace=True,
    )

    name: str = Field(
        min_length=1,
        max_length=255,
    )

    @field_validator("name")
    @classmethod
    def reject_null_character(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("Organisation name cannot contain a null character.")

        return value


class OrganisationRead(BaseModel):
    """Represent organisation data returned by the application."""

    model_config = ConfigDict(
        from_attributes=True,
    )

    id: UUID
    name: str
    created_at: AwareDatetime
    updated_at: AwareDatetime
