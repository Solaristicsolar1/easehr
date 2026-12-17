from uuid import UUID

from email_validator import EmailNotValidError, validate_email
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator


class UserCreate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        hide_input_in_errors=True,
    )

    email: str = Field(
        min_length=1,
        max_length=320,
        repr=False,
    )

    @field_validator("email")
    @classmethod
    def normalise_email(cls, value: str) -> str:
        try:
            address = validate_email(
                value.strip(" "),
                check_deliverability=False,
                allow_smtputf8=False,
            ).ascii_email

        except EmailNotValidError:
            raise ValueError("Invalid email address.") from None

        if address is None or len(address) > 254 or len(address.partition("@")[0]) > 64:
            raise ValueError("Invalid email address.")

        return address


class UserRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
    )

    id: UUID

    email: str = Field(repr=False)

    email_verified_at: AwareDatetime | None
    created_at: AwareDatetime
    updated_at: AwareDatetime
