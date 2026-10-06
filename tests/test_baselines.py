"""Unit tests for baseline engine (no HA / LLM required)."""

from datetime import datetime, timedelta, timezone

from hass_agents.analytics.baselines import (
    build_baseline,
    build_heuristic_report,
    classify_anomaly,
    metric_delta,
    period_window,
    previous_period_window,
    weather_from_temp_series,
)
from hass_agents.schemas import (
    AnomalyFinding,
    DeviceTotal,
    HouseConsumptionContext,
    MetricDelta,
    PeriodComparison,
    ReportPeriod,
    ReportTotals,
    SeriesPoint,
    Severity,
    WeatherContext,
    PresenceContext,
)


def _pts(values: list[float], start: datetime) -> list[SeriesPoint]:
    return [
        SeriesPoint(ts=start + timedelta(days=i), value=v) for i, v in enumerate(values)
    ]


def test_period_window_daily():
    now = datetime(2026, 9, 19, 18, 0, tzinfo=timezone.utc)
    start, end = period_window(ReportPeriod.DAILY, now)
    assert (end - start).days == 1


def test_build_baseline_detects_spike():
    start = datetime(2026, 8, 1, tzinfo=timezone.utc)
    # ~10 kWh/day history, then spike day
    hist = [10.0] * 20 + [10.0, 10.0, 25.0]
    points = _pts(hist, start)
    period_end = points[-1].ts + timedelta(days=1)
    period_start = points[-1].ts
    bl = build_baseline(
        entity_id="sensor.energy_daily_2",
        label="Conso maison",
        points=points,
        period_start=period_start,
        period_end=period_end,
    )
    assert bl.observed == 25.0
    assert bl.mean is not None
    assert bl.mean < 12
    assert bl.zscore is not None and bl.zscore > 2

    finding = classify_anomaly(
        bl,
        window="daily",
        z_warn=2.0,
        z_crit=3.0,
        delta_warn=25.0,
        delta_crit=50.0,
    )
    assert finding is not None
    assert finding.severity in (Severity.WARN, Severity.CRITICAL)


def test_weather_degree_days():
    start = datetime(2026, 9, 1, tzinfo=timezone.utc)
    points = _pts([5.0, 6.0, 4.0], start)
    wx = weather_from_temp_series(
        points,
        start,
        start + timedelta(days=3),
        base_temp=18.0,
        weather_state="cloudy",
    )
    assert wx.outdoor_temp_mean is not None
    assert wx.degree_days is not None
    assert wx.degree_days > 0


def test_heuristic_report():
    now = datetime(2026, 9, 19, tzinfo=timezone.utc)
    ctx = HouseConsumptionContext(
        period=ReportPeriod.DAILY,
        period_start=now - timedelta(days=1),
        period_end=now,
        generated_at=now,
        candidate_anomalies=[
            AnomalyFinding(
                severity=Severity.WARN,
                metric="Conso maison",
                window="daily",
                observed=20.0,
                expected=12.0,
                hypothesis="Conso élevée",
            )
        ],
        totals=ReportTotals(energy_kwh=20.0, cost_eur=3.5),
        weather=WeatherContext(outdoor_temp_mean=10.0),
        presence=PresenceContext(empty_house_ratio=0.5, occupants_avg=0.5),
    )
    report = build_heuristic_report(ctx)
    assert report.llm_used is False
    assert report.severity == Severity.WARN
    assert "20" in report.headline or "kWh" in report.headline
    assert report.narrative_md


def test_water_heater_enriched_with_water_volume():
    from hass_agents.analytics.baselines import enrich_anomaly_with_context
    from hass_agents.schemas import WaterContext

    finding = AnomalyFinding(
        severity=Severity.WARN,
        metric="Chauffe Eau",
        entity_id="sensor.chauffeeau_energy",
        window="daily",
        observed=6.0,
        expected=4.0,
        delta_pct=50.0,
        hypothesis="Hausse chauffe-eau",
    )
    enriched = enrich_anomaly_with_context(
        finding,
        WeatherContext(),
        PresenceContext(occupants_avg=3.0),
        WaterContext(volume_l=250.0, delta_pct=40.0),
    )
    assert enriched.evidence.get("water_volume_l") == 250.0
    assert "eau=250" in enriched.evidence.get("context", "")
    assert "eau" in enriched.hypothesis.lower()


def test_previous_period_window_daily_and_weekly():
    now = datetime(2026, 9, 19, 18, 0, tzinfo=timezone.utc)
    start, end = period_window(ReportPeriod.DAILY, now)
    prev = previous_period_window(ReportPeriod.DAILY, start, end)
    assert prev is not None
    assert prev == (start - timedelta(days=1), start)

    start_w, end_w = period_window(ReportPeriod.WEEKLY, now)
    prev_w = previous_period_window(ReportPeriod.WEEKLY, start_w, end_w)
    assert prev_w is not None
    assert prev_w == (start_w - timedelta(days=7), start_w)

    start_m, end_m = period_window(ReportPeriod.MONTHLY, now)
    assert previous_period_window(ReportPeriod.MONTHLY, start_m, end_m) is None


def test_metric_delta_handles_none_and_zero():
    d = metric_delta(12.0, 10.0)
    assert d.delta == 2.0
    assert d.delta_pct == 20.0

    assert metric_delta(None, 5.0).delta is None
    assert metric_delta(5.0, None).delta is None
    # previous=0 → delta_pct undefined (avoid div by zero)
    z = metric_delta(5.0, 0.0)
    assert z.delta == 5.0
    assert z.delta_pct is None


def test_heuristic_report_includes_comparison_section():
    now = datetime(2026, 9, 19, tzinfo=timezone.utc)
    cmp = PeriodComparison(
        label="veille",
        previous_start=now - timedelta(days=2),
        previous_end=now - timedelta(days=1),
        energy_kwh=MetricDelta(current=15.0, previous=12.0, delta=3.0, delta_pct=25.0),
        cost_eur=MetricDelta(current=2.5, previous=2.0, delta=0.5, delta_pct=25.0),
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
    ctx = HouseConsumptionContext(
        period=ReportPeriod.DAILY,
        period_start=now - timedelta(days=1),
        period_end=now,
        generated_at=now,
        totals=ReportTotals(energy_kwh=15.0, cost_eur=2.5),
        comparison=cmp,
    )
    report = build_heuristic_report(ctx)
    assert report.comparison is not None
    assert report.comparison.label == "veille"
    assert "vs veille" in report.narrative_md
    assert "15.0 kWh vs 12.0 kWh" in report.narrative_md
    assert "Informatique Bureau" in report.narrative_md
