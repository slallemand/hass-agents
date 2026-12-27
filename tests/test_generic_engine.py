"""Generic engine heuristic (no HA / LLM)."""

from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

from hass_agents.agents.spec import AgentEntitySpec, AgentSpec, EngineKind, EntityRole
from hass_agents.flows.generic_analysis import _heuristic_generic, build_generic_context
from hass_agents.schemas import ReportPeriod


def test_heuristic_generic_headline():
    ctx = {
        "agent_id": "water",
        "period_start": "2026-01-01T00:00:00+00:00",
        "period_end": "2026-01-02T00:00:00+00:00",
        "generated_at": "2026-01-02T00:00:00+00:00",
        "metrics": {"total": 120.5},
        "candidate_anomalies": [],
    }
    report = _heuristic_generic(ctx, ReportPeriod.DAILY)
    assert report["llm_used"] is False
    assert report["severity"] == "info"
    assert "120.5" in report["headline"]
    assert report["agent_id"] == "water"


def test_build_generic_context_uses_stats():
    spec = AgentSpec(
        id="water",
        engine=EngineKind.GENERIC,
        entities=[
            AgentEntitySpec(
                id="total",
                entity_id="sensor.water",
                label="Eau",
                unit="L",
                role=EntityRole.PRIMARY,
            )
        ],
    )
    settings = MagicMock()
    settings.zscore_warn = 2.0
    settings.zscore_critical = 3.0
    settings.delta_pct_warn = 25.0
    settings.delta_pct_critical = 50.0
    settings.entities_config = MagicMock()
    settings.comfort_base_temp = 18.0

    now = datetime(2026, 1, 10, 12, 0, tzinfo=UTC)
    client = MagicMock()
    # One day change point inside the last 24h window and history before
    client.get_statistics.return_value = {
        "sensor.water": [
            {"start": "2026-01-01T00:00:00+00:00", "change": 100.0},
            {"start": "2026-01-09T00:00:00+00:00", "change": 110.0},
            {"start": "2026-01-10T00:00:00+00:00", "change": 130.0},
        ]
    }

    with patch("hass_agents.flows.generic_analysis.HAClient.lookback_for_period") as lb:
        from datetime import timedelta

        lb.return_value = timedelta(days=35)
        ctx = build_generic_context(spec, settings, ReportPeriod.DAILY, client=client, now=now)

    assert ctx["agent_id"] == "water"
    assert "total" in ctx["metrics"]
    assert len(ctx["baselines"]) == 1
    client.get_statistics.assert_called_once()
