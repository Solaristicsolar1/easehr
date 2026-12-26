from uuid import uuid4

import pytest
from sqlalchemy import text

from easehr.modules.organisations.passages import MAX_CHARS, Search, retrieve, spans


@pytest.fixture
def anyio_backend():
    return "asyncio"


def test_policy_passages_exact_offsets():
    body = "École 🏫 " * 61 + "\n\n" + "Keep the garden gate closed. " * 117
    chunks = list(spans(body))
    assert len(chunks) > 5
    assert all(0 < end - start <= MAX_CHARS for start, end in chunks)
    assert "".join(body[a:b] for a, b in chunks) == body
    assert list(spans("x" * 1201)) == [(0, 600), (600, 1200), (1200, 1201)]
    row = {
        "content": {"title": "Garden", "body": body},
        "version": 2,
        "policy_id": str(uuid4()),
        "file_id": str(uuid4()),
    }
    query = Search(organisation_id=uuid4(), action="search", query="GARDEN gate")
    hits = retrieve(query, [row])["matches"]
    assert len(hits) == 5
    assert hits == retrieve(query, [row])["matches"]
    for hit in hits:
        cite = hit["citation"]
        assert hit["quote"] == body[cite["start"] : cite["end"]]
        assert hit["first_line"] == 3
        assert hit["last_line"] == 3


@pytest.mark.anyio
async def test_policy_library_passages(
    policy_library, companies, schedule_api, account
):
    call, enable, _ = policy_library
    await enable()
    await enable(org=companies[1])

    async def search(role="self", query="garden", **fields):
        return await call(role, "search", query=query, **fields)

    async def submit(body, version=1, **fields):
        response = await call(
            "hr",
            "submit",
            content={"title": "Site rules", "body": body},
            version=version,
            **fields,
        )
        return response.json()["items"][0]

    async def approve(row):
        args = {k: row[k] for k in ("file_id", "policy_id", "version")}
        assert (await call("owner", "approve", **args)).status_code == 200
        return args

    for invalid in (" ", "...", "A" * 161, "garden\nsecret"):
        assert (await search(query=invalid)).status_code == 400
    assert (await search("weak")).status_code == 403
    assert (await search(member_id=str(companies[3]))).status_code == 400
    body = "École 🏫 " * 70 + "\n\nUse the garden gate.\nClose it behind you."
    first = await submit(body)
    assert (await search("hr")).json() == {"matches": []}
    await approve(first)
    hit = (await search(query="GARDEN")).json()["matches"][0]
    assert (
        hit["version"] == 1
        and hit["quote"] == "Use the garden gate.\nClose it behind you."
    )
    assert hit["first_line"] == 3 and hit["last_line"] == 4
    cite = hit["citation"]
    response = await call("self", "source", **cite)
    assert response.headers["cache-control"] == "no-store"
    source = response.json()
    assert source["before"] + source["quote"] + source["after"] == body
    assert (await call("self", "source", **(cite | {"start": 0}))).status_code == 403
    blue = {"organisation_id": str(companies[1])}
    assert (await search("owner", **blue)).json() == {"matches": []}
    assert (await call("owner", "source", **blue, **cite)).status_code == 403
    assert (await search("self", **blue)).status_code == 403
    second = await submit("Use the main entrance.", 2, policy_id=first["policy_id"])
    assert (await search("owner")).json()["matches"] == [hit]
    assert (await search("hr", "entrance")).json() == {"matches": []}
    ref = await approve(second)
    assert (await call("self", "source", **cite)).status_code == 403
    assert (await search()).json() == {"matches": []}
    updated = (await search(query="entrance")).json()["matches"][0]
    assert updated["version"] == 2
    assert (await call("owner", "withdraw", **ref)).status_code == 200
    assert (await call("self", "source", **updated["citation"])).status_code == 403
    restricted = await submit("Private garden", audience={"country": "GH"})
    await approve(restricted)
    future = await submit("Future garden", starts_on="2099-01-01")
    await approve(future)
    # A corrupt inaccessible row must never be decrypted while answering a search.
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE policy_versions SET sealed=set_byte(sealed,0,255-get_byte(sealed,0)) WHERE file_id=:id"
            ),
            {"id": restricted["file_id"]},
        )
    for role in ("hr", "owner", "self"):
        assert (await search(role)).json() == {"matches": []}
    response = await schedule_api(
        "owner",
        "configure",
        "file-access",
        version=1,
        policies=True,
        policy_search=False,
        cvs=False,
        photos=False,
        directory_photos=False,
    )
    assert response.status_code == 200
    assert (await call("self")).json()["can_search"] is False
    assert (await search()).status_code == 403
    assert (await call("self", "source", **cite)).status_code == 403
