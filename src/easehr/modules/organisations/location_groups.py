"""Bounded group requests and read-only CSV checks for proposed sites."""

import csv
import json
from collections import Counter
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter, ValidationError, field_validator

from easehr.modules.organisations.locations import Code, Create, Scope, Version

HEADER = ["code", "name", "kind", "zone", "parent_code"]
MAX_ROWS = 500


class Open(Scope):
    action: Literal["open"]
    group: Code


class Preview(Scope):
    action: Literal["preview"]
    group: Code
    version: int = Field(ge=0, lt=2**31 - 1)
    codes: list[Code] = Field(min_length=1, max_length=MAX_ROWS)


class Save(Preview):
    action: Literal["save"]
    versions: list[Version] = Field(min_length=1, max_length=MAX_ROWS)


class ImportPreview(Scope):
    action: Literal["import"]
    csv_text: str = Field(max_length=50000)

    @field_validator("csv_text")
    @classmethod
    def check_header(cls, value):
        lines = value.removeprefix("\ufeff").splitlines()
        if not 2 <= len(lines) <= MAX_ROWS + 1 or lines[0] != ",".join(HEADER):
            raise ValueError("Check the header and row count")
        return value

    def rows(self):
        rows = []
        for line in self.csv_text.splitlines()[1:]:
            try:
                cells = next(csv.reader([line], strict=True))
                fields = dict(zip(HEADER, cells, strict=True))
                fields["parent_code"] = fields["parent_code"].strip() or None
                site = Create(
                    organisation_id=self.organisation_id,
                    action="create",
                    address="",
                    **fields,
                )
                if site.name.startswith(("=", "+", "-", "@")):
                    raise ValueError("Unsafe spreadsheet name")
                rows.append(site.model_dump(include=set(HEADER)))
            except (csv.Error, ValidationError, ValueError):
                rows.append({"issue": "Check columns, code, name, type and time zone"})
        counts = Counter(row.get("code") for row in rows)
        for row in rows:
            if "code" in row and counts[row["code"]] > 1:
                row["issue"] = "Duplicate code"
        return rows


INPUT = TypeAdapter(
    Annotated[Open | Preview | Save | ImportPreview, Field(discriminator="action")]
)
QUERY = "SELECT public.location_groups(:sid,:company,:action,CAST(:payload AS jsonb))"


def parameters(data):
    request = INPUT.validate_json(data)
    payload = (
        {"rows": request.rows()}
        if isinstance(request, ImportPreview)
        else request.model_dump(exclude={"organisation_id", "action"})
    )
    return request.organisation_id, {
        "action": request.action,
        "payload": json.dumps(payload),
    }
