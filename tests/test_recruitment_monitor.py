from itertools import product
from uuid import uuid4

from easehr.modules.organisations.recruitment_monitor import (
    MonitorSettings,
    RecruitmentMonitor,
)
from easehr.modules.organisations.supervisor import supervisor


def test_recruitment_routes_every_combination():
    signals = ("overdue", "proposals", "drafts", "unreviewed")
    steps = ("check_reply", "choose_time", "review_invitation", "read_application")
    for values in product((False, True), repeat=4):
        flags = dict(zip(signals, values, strict=True))
        expected = steps[values.index(True)] if any(values) else "clear"
        assert supervisor.invoke({"hiring": flags}) == {"destination": expected}


def test_recruitment_disabled_or_expired(monkeypatch):
    org = uuid4()
    monkeypatch.delenv("EASEHR_RECRUITMENT_COMPANIES", raising=False)
    assert not RecruitmentMonitor(MonitorSettings()).companies
    settings = MonitorSettings(
        recruitment_companies=frozenset([org]), agent_paused=True
    )
    assert not RecruitmentMonitor(settings).companies
    monitor = RecruitmentMonitor(settings.model_copy(update={"agent_paused": False}))
    monitor.snapshot[org, "receipt"] = ({"drafts": True}, "review_invitation")
    assert monitor.advice(org, "receipt", {"drafts": 1}) is None


def test_recruitment_bad_settings_fail_closed(monkeypatch, caplog):
    for invalid in ("private-setting", '["private-setting"]'):
        monkeypatch.setenv("EASEHR_RECRUITMENT_COMPANIES", invalid)
        assert RecruitmentMonitor.configured() is None
        assert "private-setting" not in caplog.text
    org = uuid4()
    monkeypatch.setenv("EASEHR_RECRUITMENT_COMPANIES", f'["{org}"]')
    monkeypatch.setenv("EASEHR_AGENT_PAUSED", "false")
    assert RecruitmentMonitor.configured().companies == {org}
    monkeypatch.setenv("EASEHR_AGENT_PAUSED", "true")
    assert RecruitmentMonitor.configured() is None
