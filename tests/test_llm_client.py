"""LLM OpenAI-compatible client + report parse / fallback."""

from datetime import UTC
from unittest.mock import MagicMock, patch

from hass_agents.config import Settings
from hass_agents.llm.openai_client import chat_json
from hass_agents.llm.report import run_llm_report
from hass_agents.schemas import (
    HouseConsumptionContext,
    ReportPeriod,
    ReportTotals,
)


def _settings(**kwargs) -> Settings:
    base = {
        "openai_api_key": "test-key",
        "openai_api_base": "https://llm.example/v1",
        "llm_model": "google/gemma-4-31B-it",
    }
    base.update(kwargs)
    return Settings(**base)


def test_chat_json_parses_response():
    settings = _settings()
    fake_resp = MagicMock()
    fake_resp.raise_for_status = MagicMock()
    fake_resp.json.return_value = {
        "choices": [{"message": {"content": '```json\n{"ok": true, "n": 1}\n```'}}]
    }
    fake_client = MagicMock()
    fake_client.__enter__.return_value = fake_client
    fake_client.__exit__.return_value = False
    fake_client.post.return_value = fake_resp

    with patch("hass_agents.llm.openai_client.httpx.Client", return_value=fake_client):
        data = chat_json(settings, [{"role": "user", "content": "hi"}])

    assert data == {"ok": True, "n": 1}
    fake_client.post.assert_called_once()
    call_kwargs = fake_client.post.call_args
    assert call_kwargs[0][0].endswith("/chat/completions")
    assert call_kwargs[1]["json"]["model"] == "google/gemma-4-31B-it"


def test_chat_json_disabled_without_key():
    settings = Settings(openai_api_key="")
    assert chat_json(settings, []) is None


def test_chat_json_failure_returns_none():
    settings = _settings()
    fake_client = MagicMock()
    fake_client.__enter__.return_value = fake_client
    fake_client.__exit__.return_value = False
    fake_client.post.side_effect = RuntimeError("network")

    with patch("hass_agents.llm.openai_client.httpx.Client", return_value=fake_client):
        assert chat_json(settings, [{"role": "user", "content": "x"}]) is None


def test_run_llm_report_validates():
    from datetime import datetime

    now = datetime(2026, 1, 2, tzinfo=UTC)
    ctx = HouseConsumptionContext(
        period=ReportPeriod.DAILY,
        period_start=now,
        period_end=now,
        generated_at=now,
        totals=ReportTotals(energy_kwh=10.0, cost_eur=2.0),
    )
    payload = {
        "period": "daily",
        "period_start": now.isoformat(),
        "period_end": now.isoformat(),
        "generated_at": now.isoformat(),
        "headline": "OK",
        "summary": "Tout va bien",
        "severity": "info",
        "totals": {"energy_kwh": 10.0, "cost_eur": 2.0},
        "narrative_md": "ok",
        "llm_used": True,
    }
    with patch("hass_agents.llm.report.chat_json", return_value=payload):
        report = run_llm_report(ctx, _settings())
    assert report is not None
    assert report.llm_used is True
    assert report.headline == "OK"


def test_run_llm_report_none_on_bad_json():
    from datetime import datetime

    now = datetime(2026, 1, 2, tzinfo=UTC)
    ctx = HouseConsumptionContext(
        period=ReportPeriod.DAILY,
        period_start=now,
        period_end=now,
        generated_at=now,
    )
    with patch("hass_agents.llm.report.chat_json", return_value={"headline": "only"}):
        assert run_llm_report(ctx, _settings()) is None
