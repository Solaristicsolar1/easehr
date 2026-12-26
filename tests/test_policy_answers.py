import json
from uuid import uuid4

import pytest

from easehr.modules.organisations import policy_answers

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def questions(policy_library, schedule_api):
    call, enable, _ = policy_library
    await enable()

    async def publish(body, **extra):
        row = (
            await call(
                "hr",
                "submit",
                content={"title": "Garden gate", "body": body},
                version=1,
                **extra,
            )
        ).json()["items"][0]
        ref = {k: row[k] for k in ("file_id", "policy_id", "version")}
        assert (await call("owner", "approve", **ref)).status_code == 200
        return ref

    ref = await publish("Close the garden gate. Use the side door.")
    await publish("Private garden rule.", audience={"country": "GH"})

    async def consent(version=1, enabled=True):
        result = await schedule_api(
            "owner",
            "configure",
            "file-access",
            version=version,
            policies=True,
            policy_search=True,
            policy_ai=enabled,
            cvs=False,
            photos=False,
            directory_photos=False,
        )
        assert result.status_code == 200

    hits = (await call("self", "search", query="garden")).json()["matches"]

    async def ask(role="self", **extra):
        fields = {
            "query": "garden",
            "fictional": True,
            "citations": [h["citation"] for h in hits],
        }
        return await call(role, "answer", **(fields | extra))

    return call, consent, ask, ref


async def test_policy_answers_permission(
    questions, policy_provider, companies, monkeypatch
):
    call, consent, ask, ref = questions
    assert (await ask()).status_code == 403
    assert not (await call("self")).json()["can_answer"]
    await consent()
    assert (await call("self")).json()["can_answer"]
    for fields in (
        {"fictional": False},
        {"query": "test@example.com"},
        {"query": "my password"},
        {"tool": "send"},
    ):
        assert (await ask(**fields)).status_code == 400
    assert (await ask("weak")).status_code == 403
    assert (await ask(organisation_id=str(companies[1]))).status_code == 403
    assert (
        await ask(citations=[{"file_id": str(uuid4()), "start": 0, "end": 1}])
    ).status_code == 403
    assert (await ask(query="snowstorm", citations=[])).json()["status"] == "refer"
    assert not policy_provider
    result = await ask()
    assert result.status_code == 200
    assert result.headers["cache-control"] == "no-store"
    data = result.json()
    assert data["sentence"] == "Close the garden gate."
    assert data["matches"][0]["citation"]["file_id"] == ref["file_id"]
    assert len(policy_provider) == 1
    body = json.loads(policy_provider[0]["contents"][0]["parts"][0]["text"])
    assert body == {
        "question": "garden",
        "passages": [
            {
                "source": 1,
                "title": "Garden gate",
                "text": "Close the garden gate. Use the side door.",
            }
        ],
    }
    assert "tools" not in policy_provider[0]
    monkeypatch.setenv("EASEHR_AGENT_PAUSED", "true")
    assert (await ask()).status_code == 403
    monkeypatch.delenv("EASEHR_AGENT_PAUSED")
    monkeypatch.delenv("EASEHR_AI_POLICY_COMPANIES")
    assert (await ask()).status_code == 403
    assert len(policy_provider) == 1


async def test_policy_answers_grounding_and_quota(
    questions, policy_provider, monkeypatch
):
    _, consent, ask, _ = questions
    await consent()
    responses = iter(
        [
            {"source": 1, "sentence": "The gate is open."},
            {"source": 4, "sentence": "Close the garden gate."},
            None,
        ]
    )

    async def fake(settings, payload):
        return next(responses)

    monkeypatch.setattr(policy_answers, "generate_json", fake)
    for expected in ("refer", "refer", "unavailable"):
        assert (await ask()).json() == {"status": expected, "matches": []}
    assert (await ask()).status_code == 429


@pytest.mark.parametrize("withdraw", [True, False])
async def test_policy_answers_recheck(
    questions, policy_provider, monkeypatch, withdraw
):
    call, consent, ask, ref = questions
    await consent()

    async def change(settings, payload):
        if withdraw:
            assert (await call("owner", "withdraw", **ref)).status_code == 200
        else:
            await consent(2, False)
            await consent(3, True)
        return {"source": 1, "sentence": "Close the garden gate."}

    monkeypatch.setattr(policy_answers, "generate_json", change)
    response = await ask()
    assert response.status_code == 403
    assert "garden" not in response.text
