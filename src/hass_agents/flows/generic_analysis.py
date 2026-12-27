"""Generic reporting engine: entity stats + LLM/heuristic → MQTT/JSON/MD."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from hass_agents.agents.spec import AgentSpec, EntityRole
from hass_agents.analytics.baselines import (
    build_baseline,
    classify_anomaly,
    extract_daily_changes,
    period_window,
    previous_period_window,
    sum_points_in_window,
)
from hass_agents.config import Settings
from hass_agents.ha import HAClient
from hass_agents.llm.report import run_generic_llm_report
from hass_agents.mqtt import MqttBus
from hass_agents.schemas import AnomalyFinding, ReportPeriod, Severity

logger = logging.getLogger(__name__)


def _heuristic_generic(context: dict[str, Any], period: ReportPeriod) -> dict[str, Any]:
    findings_raw = context.get("candidate_anomalies") or []
    findings = []
    max_sev = Severity.INFO
    for f in findings_raw:
        if isinstance(f, AnomalyFinding):
            findings.append(f.model_dump(mode="json"))
            if f.severity == Severity.CRITICAL:
                max_sev = Severity.CRITICAL
            elif f.severity == Severity.WARN and max_sev != Severity.CRITICAL:
                max_sev = Severity.WARN
        elif isinstance(f, dict):
            findings.append(f)
            sev = f.get("severity", "info")
            if sev == "critical":
                max_sev = Severity.CRITICAL
            elif sev == "warn" and max_sev != Severity.CRITICAL:
                max_sev = Severity.WARN

    metrics = context.get("metrics") or {}
    parts = [f"{k}: {v}" for k, v in metrics.items() if v is not None]
    headline = f"Rapport {period.value} — " + (", ".join(parts[:3]) if parts else "OK")
    summary = "; ".join(parts) if parts else "Aucune métrique."
    if findings:
        summary += f" | {len(findings)} écart(s) détecté(s)."

    return {
        "period": period.value,
        "period_start": context["period_start"],
        "period_end": context["period_end"],
        "generated_at": context["generated_at"],
        "headline": headline[:200],
        "summary": summary,
        "severity": max_sev.value,
        "narrative_md": f"## {headline}\n\n{summary}\n",
        "findings": findings,
        "metrics": metrics,
        "suggested_checks": [
            f"Vérifier {f.get('metric') or f.get('entity_id')}" for f in findings[:5]
        ],
        "llm_used": False,
        "agent_id": context.get("agent_id"),
    }


def build_generic_context(
    spec: AgentSpec,
    settings: Settings,
    period: ReportPeriod,
    *,
    client: HAClient | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    period_start, period_end = period_window(period, now)
    ha = client or HAClient(settings.ha_url, settings.ha_token)
    lookback_start = now - HAClient.lookback_for_period(period.value)

    entity_ids = [e.entity_id for e in spec.entities]
    stats: dict[str, list[dict[str, Any]]] = {}
    if entity_ids:
        stats = ha.get_statistics(entity_ids, lookback_start, now, period="day")

    baselines = []
    metrics: dict[str, float | None] = {}
    anomalies: list[AnomalyFinding] = []

    for ent in spec.entities:
        points = extract_daily_changes(stats.get(ent.entity_id) or [])
        bl = build_baseline(
            entity_id=ent.entity_id,
            label=ent.label or ent.id,
            points=points,
            period_start=period_start,
            period_end=period_end,
            unit=ent.unit or None,
        )
        baselines.append(bl.model_dump(mode="json"))
        if ent.role == EntityRole.PRIMARY:
            metrics[ent.id] = bl.observed
            finding = classify_anomaly(
                bl,
                window=period.value,
                z_warn=settings.zscore_warn,
                z_crit=settings.zscore_critical,
                delta_warn=settings.delta_pct_warn,
                delta_crit=settings.delta_pct_critical,
            )
            if finding:
                anomalies.append(finding)

    comparison = None
    prev = previous_period_window(period, period_start, period_end)
    if prev:
        prev_start, prev_end = prev
        prev_metrics: dict[str, Any] = {}
        for ent in spec.entities:
            if ent.role != EntityRole.PRIMARY:
                continue
            points = extract_daily_changes(stats.get(ent.entity_id) or [])
            cur = sum_points_in_window(points, period_start, period_end)
            prv = sum_points_in_window(points, prev_start, prev_end)
            delta = None if cur is None or prv is None else cur - prv
            delta_pct = None
            if cur is not None and prv not in (None, 0):
                delta_pct = ((cur - prv) / abs(prv)) * 100.0
            prev_metrics[ent.id] = {
                "current": cur,
                "previous": prv,
                "delta": delta,
                "delta_pct": delta_pct,
            }
        comparison = {
            "label": "vs_veille" if period == ReportPeriod.DAILY else "vs_semaine_precedente",
            "metrics": prev_metrics,
        }

    ctx: dict[str, Any] = {
        "agent_id": spec.id,
        "agent_name": spec.name,
        "period": period.value,
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "generated_at": now.isoformat(),
        "metrics": metrics,
        "baselines": baselines,
        "candidate_anomalies": [a.model_dump(mode="json") for a in anomalies],
        "comparison": comparison,
    }

    # Optional weather / presence from entities.yaml context keys
    if spec.context.weather or spec.context.presence:
        from hass_agents.analytics.context_builder import load_entities_config

        try:
            entities_cfg = load_entities_config(settings.entities_config)
            if spec.context.weather:
                outdoor = entities_cfg.context.get("outdoor_temp")
                if outdoor:
                    rows = ha.get_statistics([outdoor], lookback_start, now, period="hour")
                    from hass_agents.analytics.baselines import (
                        extract_mean_series,
                        weather_from_temp_series,
                    )

                    series = extract_mean_series(rows.get(outdoor) or [])
                    weather_state = None
                    weather_entity = entities_cfg.context.get("weather")
                    if weather_entity:
                        st = ha.get_state(weather_entity)
                        if st:
                            weather_state = st.get("state")
                    wx = weather_from_temp_series(
                        series,
                        period_start,
                        period_end,
                        base_temp=settings.comfort_base_temp,
                        weather_state=weather_state,
                    )
                    ctx["weather"] = wx.model_dump(mode="json")
            if spec.context.presence:
                household = list(entities_cfg.context.get("household") or [])
                zone = entities_cfg.context.get("zone_home")
                occupants_now = None
                if zone:
                    zs = ha.get_state(zone)
                    if zs:
                        occupants_now = HAClient.parse_float(zs.get("state"))
                person_histories: dict[str, list] = {}
                if household:
                    person_histories = ha.get_history(
                        household,
                        period_start,
                        period_end,
                        minimal=False,
                        significant_changes_only=False,
                    )
                from hass_agents.analytics.baselines import presence_from_history

                pr = presence_from_history(
                    person_histories,
                    period_start=period_start,
                    period_end=period_end,
                    occupants_now=occupants_now,
                )
                ctx["presence"] = pr.model_dump(mode="json")
        except Exception:
            logger.exception("Failed to load optional weather/presence for generic agent")

    return ctx


def run_generic_analysis(
    spec: AgentSpec,
    period: ReportPeriod | str,
    settings: Settings | None = None,
    *,
    publish_mqtt: bool = False,
    write_path: Path | None = None,
    bus: MqttBus | None = None,
) -> dict[str, Any]:
    settings = settings or Settings()
    if isinstance(period, str):
        period = ReportPeriod(period)

    if not settings.ha_token:
        raise RuntimeError("HA_TOKEN is required")

    client = HAClient(settings.ha_url, settings.ha_token)
    ctx = build_generic_context(spec, settings, period, client=client)
    logger.info(
        "Generic context agent=%s baselines=%s anomalies=%s",
        spec.id,
        len(ctx.get("baselines") or []),
        len(ctx.get("candidate_anomalies") or []),
    )

    report: dict[str, Any] | None = None
    if settings.llm_enabled:
        report = run_generic_llm_report(
            ctx,
            settings,
            report_prompt=spec.prompts.report,
            period=period.value,
            period_start=ctx["period_start"],
            period_end=ctx["period_end"],
            generated_at=ctx["generated_at"],
        )
        if report is None:
            logger.warning("Falling back to heuristic generic report")
        else:
            report.setdefault("metrics", ctx.get("metrics"))
            report.setdefault("comparison", ctx.get("comparison"))
            report["agent_id"] = spec.id

    if report is None:
        report = _heuristic_generic(ctx, period)

    if write_path is None:
        write_path = Path("reports") / f"{spec.id}_{period.value}.json"
    write_path.parent.mkdir(parents=True, exist_ok=True)
    import json

    write_path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    logger.info("Wrote %s", write_path)

    if spec.markdown and settings.markdown_dir:
        md_dir = Path(settings.markdown_dir) / (spec.name or spec.id)
        md_dir.mkdir(parents=True, exist_ok=True)
        day = datetime.now(UTC).strftime("%Y-%m-%d")
        md_path = md_dir / f"{day}-{period.value}.md"
        body = (
            f"---\nagent: {spec.id}\nperiod: {period.value}\n"
            f"severity: {report.get('severity')}\n---\n\n"
            f"# {report.get('headline', '')}\n\n"
            f"{report.get('narrative_md') or report.get('summary', '')}\n"
        )
        md_path.write_text(body, encoding="utf-8")
        logger.info("Wrote markdown %s", md_path)

    if publish_mqtt:
        own_bus = bus is None
        if bus is None:
            bus = MqttBus(
                settings.mqtt_host,
                settings.mqtt_port,
                settings.mqtt_username,
                settings.mqtt_password,
                settings.mqtt_topic_prefix,
            )
            bus.connect()
        try:
            bus.publish_report(
                period.value,
                report,
                agent_id=spec.id,
                report_topic=spec.report_topic(settings.mqtt_topic_prefix, period.value),
                summary_topic=spec.summary_topic(settings.mqtt_topic_prefix, period.value),
            )
        finally:
            if own_bus:
                bus.disconnect()

    return report
