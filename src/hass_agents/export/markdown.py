"""Optional Markdown export for Obsidian vaults."""

from __future__ import annotations

from pathlib import Path

import yaml

from hass_agents.schemas import ConsumptionReport, MetricDelta


def markdown_filename(report: ConsumptionReport) -> str:
    """Deterministic note name: YYYY-MM-DD-{period}.md."""
    day = report.period_end.date().isoformat()
    return f"{day}-{report.period.value}.md"


def _fmt_num(value: float | None, digits: int = 1) -> str:
    if value is None:
        return "?"
    return f"{value:.{digits}f}"


def _fmt_delta(md: MetricDelta, unit: str, digits: int = 1) -> str | None:
    if md.current is None or md.previous is None:
        return None
    pct = f" ({md.delta_pct:+.0f}%)" if md.delta_pct is not None else ""
    delta = _fmt_num(md.delta, digits)
    return (
        f"{_fmt_num(md.current, digits)} {unit} vs {_fmt_num(md.previous, digits)} {unit}"
        f" ({delta} {unit}{pct})"
    )


def render_report_markdown(report: ConsumptionReport) -> str:
    """Render an Obsidian-friendly Markdown note with YAML frontmatter."""
    frontmatter = {
        "date": report.period_end.date().isoformat(),
        "period": report.period.value,
        "severity": report.severity.value,
        "tags": ["consommation", "hass-agents", report.period.value],
        "headline": report.headline,
        "llm_used": report.llm_used,
        "generated_at": report.generated_at.isoformat(),
    }
    fm = yaml.safe_dump(frontmatter, allow_unicode=True, sort_keys=False).strip()

    lines: list[str] = [
        "---",
        fm,
        "---",
        "",
        f"# {report.headline}",
        "",
        report.summary,
        "",
        f"**Période:** {report.period_start.date()} → {report.period_end.date()}",
        "",
        "## Totaux",
        f"- Énergie: {_fmt_num(report.totals.energy_kwh)} kWh",
        f"- HC: {_fmt_num(report.totals.energy_hc_kwh)} kWh / "
        f"HP: {_fmt_num(report.totals.energy_hp_kwh)} kWh",
        f"- Coût: {_fmt_num(report.totals.cost_eur, 2)} €",
        f"- Solaire: {_fmt_num(report.totals.solar_kwh)} kWh",
        "",
    ]

    cmp = report.comparison
    if cmp is not None:
        label_fr = "veille" if cmp.label == "veille" else "semaine précédente"
        lines.append(f"## vs {label_fr}")
        for label, md, unit, digits in (
            ("Énergie", cmp.energy_kwh, "kWh", 1),
            ("Coût", cmp.cost_eur, "€", 2),
            ("Solaire", cmp.solar_kwh, "kWh", 1),
            ("Eau", cmp.water_l, "L", 0),
        ):
            rendered = _fmt_delta(md, unit, digits)
            if rendered:
                lines.append(f"- {label}: {rendered}")
        movers = [
            d
            for d in cmp.devices
            if d.kwh is not None and d.previous_kwh is not None
        ][:5]
        if movers:
            lines.append("- Devices (plus gros écarts):")
            for d in movers:
                pct = (
                    f", {d.vs_previous_delta_pct:+.0f}%"
                    if d.vs_previous_delta_pct is not None
                    else ""
                )
                lines.append(
                    f"  - {d.name}: {_fmt_num(d.kwh, 2)} kWh vs "
                    f"{_fmt_num(d.previous_kwh, 2)} kWh{pct}"
                )
        lines.append("")

    if report.top_devices:
        lines.append("## Top devices")
        for d in report.top_devices:
            extra = ""
            if d.vs_previous_delta_pct is not None:
                extra = f" ({d.vs_previous_delta_pct:+.0f}% vs période préc.)"
            elif d.delta_pct is not None:
                extra = f" ({d.delta_pct:+.0f}% vs baseline)"
            lines.append(f"- {d.name}: {_fmt_num(d.kwh, 2)} kWh{extra}")
        lines.append("")

    if report.findings:
        lines.append("## Findings")
        for f in report.findings:
            lines.append(f"- **{f.severity.value}** — {f.hypothesis or f.metric}")
        lines.append("")

    if report.suggested_checks:
        lines.append("## Checks suggérés")
        for c in report.suggested_checks:
            lines.append(f"- {c}")
        lines.append("")

    if report.narrative_md.strip():
        lines.append("## Narrative")
        lines.append("")
        lines.append(report.narrative_md.strip())
        lines.append("")

    return "\n".join(lines)


def write_markdown_report(
    report: ConsumptionReport,
    root: Path,
    subdir: str = "Consommation",
) -> Path:
    """Write Markdown note under root/subdir. Returns the written path."""
    target_dir = root / subdir if subdir else root
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / markdown_filename(report)
    path.write_text(render_report_markdown(report), encoding="utf-8")
    return path
