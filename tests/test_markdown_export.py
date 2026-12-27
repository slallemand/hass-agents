"""Tests for optional Obsidian Markdown export."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from hass_agents.config import Settings
from hass_agents.export.markdown import (
    markdown_filename,
    render_report_markdown,
    write_markdown_report,
)
from hass_agents.schemas import (
    ConsumptionReport,
    DeviceTotal,
    MetricDelta,
    PeriodComparison,
    ReportPeriod,
    ReportTotals,
    Severity,
)


def _sample_report(**kwargs) -> ConsumptionReport:
    now = datetime(2026, 12, 27, 19, 0, tzinfo=timezone.utc)
    base = dict(
        period=ReportPeriod.DAILY,
        period_start=now - timedelta(days=1),
        period_end=now,
        generated_at=now,
        headline="Rapport daily — 12.0 kWh",
        summary="Conso stable.",
        totals=ReportTotals(energy_kwh=12.0, cost_eur=2.5, solar_kwh=1.2),
        top_devices=[
            DeviceTotal(id="chauffe_eau", name="Chauffe Eau", kwh=5.0, delta_pct=10.0)
        ],
        narrative_md="### Analyse\nRAS.",
        severity=Severity.INFO,
        llm_used=False,
    )
    base.update(kwargs)
    return ConsumptionReport(**base)


def test_markdown_filename_deterministic():
    report = _sample_report()
    assert markdown_filename(report) == "2026-12-27-daily.md"


def test_render_includes_frontmatter_and_sections():
    report = _sample_report(
        comparison=PeriodComparison(
            label="veille",
            previous_start=datetime(2026, 12, 25, tzinfo=timezone.utc),
            previous_end=datetime(2026, 12, 26, tzinfo=timezone.utc),
            energy_kwh=MetricDelta(
                current=12.0, previous=10.0, delta=2.0, delta_pct=20.0
            ),
            devices=[
                DeviceTotal(
                    id="info_bureau",
                    name="Informatique Bureau",
                    kwh=2.0,
                    previous_kwh=1.5,
                    vs_previous_delta_pct=33.3,
                )
            ],
        )
    )
    md = render_report_markdown(report)
    assert md.startswith("---\n")
    assert "period: daily" in md
    assert "tags:" in md
    assert "## Totaux" in md
    assert "## vs veille" in md
    assert "12.0 kWh vs 10.0 kWh" in md
    assert "Informatique Bureau" in md
    assert "## Narrative" in md
    assert "### Analyse" in md


def test_write_markdown_report_path(tmp_path: Path):
    report = _sample_report()
    path = write_markdown_report(report, tmp_path, "Consommation")
    assert path == tmp_path / "Consommation" / "2026-12-27-daily.md"
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    assert "Rapport daily" in text


def test_markdown_dir_empty_disables_setting(monkeypatch):
    monkeypatch.setenv("MARKDOWN_DIR", "")
    settings = Settings(_env_file=None)
    assert settings.markdown_dir is None
