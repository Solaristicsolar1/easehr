import pytest


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
@pytest.mark.parametrize("role", ["owner", "hr", "self"])
async def test_device_registration_retired(schedule_api, role):
    for action in ("view", "request", "approve", "revoke"):
        assert (await schedule_api(role, action, "attendance-keys")).status_code == 403
