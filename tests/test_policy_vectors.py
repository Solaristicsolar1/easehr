import json

import pytest

from easehr.modules.organisations import embeddings


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def publish(call, title, body, **extra):
    row = (
        await call(
            "hr", "submit", version=1, content={"title": title, "body": body}, **extra
        )
    ).json()["items"][0]
    ref = {k: row[k] for k in ("policy_id", "version", "file_id")}
    assert (await call("owner", "approve", **ref)).status_code == 200
    return ref


@pytest.mark.anyio
async def test_policy_vectors_boundaries(
    policy_library, companies, monkeypatch, tmp_path
):
    call, enable, _ = policy_library
    await enable()
    await enable(org=companies[1])
    public = await publish(call, "Annual leave", "Employees get twenty days.")
    await publish(call, "Not eligible", "Restricted text", audience={"country": "GH"})
    await publish(call, "Future", "Unreleased text", starts_on="2099-01-01")

    async def search(role="self", **extra):
        return await call(role, "search", query="vacation", semantic=True, **extra)

    monkeypatch.setattr(embeddings, "DIRECTORY", tmp_path / "missing")
    assert not (await call("self")).json()["can_search_semantically"]
    assert (await search()).status_code == 403
    assert (await call("self", "search", query="annual")).status_code == 200
    monkeypatch.setattr(embeddings, "DIRECTORY", tmp_path)
    seen = []

    def encode(texts):
        seen.extend(texts)
        return [json.dumps([1] + [0] * 255)] * len(texts)

    monkeypatch.setattr(embeddings, "encode", encode)
    assert (await search("weak")).status_code == 403
    assert (await search("owner", organisation_id=str(companies[1]))).json() == {
        "matches": []
    }
    assert not seen
    for role in ("self", "owner", "hr"):
        seen.clear()
        result = await search(role)
        assert result.status_code == 200
        assert seen == [
            "vacation annual leave",
            "Annual leave\nEmployees get twenty days.",
        ]
        hit = result.json()["matches"][0]
        assert hit["citation"]["file_id"] == public["file_id"]
        assert "vector" not in hit
    assert (await call("owner", "withdraw", **public)).status_code == 200
    seen.clear()
    assert (await search()).json() == {"matches": []}
    assert not seen


def test_policy_vectors_corrupt_model(tmp_path):
    (tmp_path / "model.safetensors").write_bytes(b"wrong model")
    with pytest.raises(OSError, match="integrity"):
        embeddings.verify(tmp_path)


@pytest.mark.anyio
@pytest.mark.skipif(
    not embeddings.DIRECTORY.is_dir(), reason="Install the optional local policy model"
)
async def test_policy_vectors_real_encoder(policy_library):
    call, enable, _ = policy_library
    await enable()
    await publish(call, "Parental leave", "Parents can take 90 days after childbirth.")
    await publish(call, "Gate access", "Keep the garden gate closed.")
    annual = await publish(
        call, "Annual leave", "Employees receive twenty paid working days each year."
    )
    await publish(call, "Remote work", "Staff can perform duties outside the office.")
    assert (await call("self", "search", query="vacation")).json() == {"matches": []}
    for query in ("vacation days", "How many vacation days can I take?"):
        hits = (await call("self", "search", query=query, semantic=True)).json()[
            "matches"
        ]
        assert hits[0]["citation"]["file_id"] == annual["file_id"]
        assert all(h["title"] != "Gate access" for h in hits)
        source = await call("self", "source", **hits[0]["citation"])
        assert source.json()["quote"] == hits[0]["quote"]
    # No glossary expansion for this paraphrase.
    hits = (
        await call("self", "search", query="working from home", semantic=True)
    ).json()["matches"]
    assert hits[0]["title"] == "Remote work"
