"""Single-shot LLM report generation from analytics context."""

from __future__ import annotations

import json
import logging
from typing import Any

from hass_agents.config import Settings
from hass_agents.llm.openai_client import chat_json
from hass_agents.schemas import ConsumptionReport, HouseConsumptionContext

logger = logging.getLogger(__name__)

_SYSTEM = (
    "Tu es un analyste énergie domestique. Tu produis UNIQUEMENT un objet JSON valide. "
    "Tu ne recalcules jamais les kWh: tu cites uniquement les valeurs du contexte. "
    "Tu ne commandes aucun appareil — suggestions humaines uniquement."
)


def _build_user_prompt(ctx: HouseConsumptionContext, extra_prompt: str | None = None) -> str:
    schema_hint = ConsumptionReport.model_json_schema()
    parts = [
        f"Période={ctx.period.value}. Contexte JSON:\n{ctx.model_dump_json()}",
        "",
        "Produis un JSON conforme à ce schéma:",
        json.dumps(schema_hint),
        "",
        "Contraintes:",
        f"- period doit être '{ctx.period.value}'",
        f"- period_start='{ctx.period_start.isoformat()}'",
        f"- period_end='{ctx.period_end.isoformat()}'",
        f"- generated_at='{ctx.generated_at.isoformat()}'",
        "- llm_used=true",
        "- narrative_md en français markdown court",
        "- suggested_checks = actions humaines (pas de commandes HA)",
        "- Réutilise findings/totals/top_devices/comparison du contexte (chiffres exacts)",
        "- Si comparison est présent: mentionne vs veille/semaine précédente",
        "- Copie comparison tel quel depuis le contexte",
        "- headline + summary en français",
        "- Pour le chauffe-eau: correlèle avec water.volume_l / water.delta_pct",
    ]
    if extra_prompt:
        parts.extend(["", "Instructions agent:", extra_prompt])
    return "\n".join(parts)


def run_llm_report(
    ctx: HouseConsumptionContext,
    settings: Settings,
    *,
    extra_prompt: str | None = None,
) -> ConsumptionReport | None:
    """Ask the LLM for a ConsumptionReport JSON. Returns None on failure."""
    messages = [
        {"role": "system", "content": _SYSTEM},
        {"role": "user", "content": _build_user_prompt(ctx, extra_prompt)},
    ]
    data = chat_json(settings, messages)
    if data is None:
        return None
    try:
        report = ConsumptionReport.model_validate(data)
        report.llm_used = True
        if report.comparison is None and ctx.comparison is not None:
            report.comparison = ctx.comparison
        return report
    except Exception:
        logger.exception("Failed to validate LLM ConsumptionReport")
        return None


def run_generic_llm_report(
    context: dict[str, Any],
    settings: Settings,
    *,
    report_prompt: str,
    period: str,
    period_start: str,
    period_end: str,
    generated_at: str,
) -> dict[str, Any] | None:
    """Ask the LLM for a generic report dict with headline/summary/severity/narrative_md."""
    schema = {
        "type": "object",
        "required": ["headline", "summary", "severity", "narrative_md", "findings"],
        "properties": {
            "headline": {"type": "string"},
            "summary": {"type": "string"},
            "severity": {"type": "string", "enum": ["info", "warn", "critical"]},
            "narrative_md": {"type": "string"},
            "findings": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "entity_id": {"type": "string"},
                        "label": {"type": "string"},
                        "severity": {"type": "string"},
                        "message": {"type": "string"},
                        "zscore": {},
                        "delta_pct": {},
                    },
                },
            },
            "suggested_checks": {"type": "array", "items": {"type": "string"}},
        },
    }
    user = "\n".join(
        [
            f"Période={period}. Contexte JSON:\n{json.dumps(context, default=str)}",
            "",
            "Produis un JSON conforme à:",
            json.dumps(schema),
            "",
            f"- period='{period}' period_start='{period_start}' period_end='{period_end}'",
            f"- generated_at='{generated_at}' llm_used=true",
            "- Français; chiffres uniquement issus du contexte",
            "",
            "Instructions:",
            report_prompt,
        ]
    )
    messages = [
        {
            "role": "system",
            "content": (
                "Tu es un analyste de reporting pour la maison. "
                "Réponds UNIQUEMENT avec un objet JSON valide."
            ),
        },
        {"role": "user", "content": user},
    ]
    data = chat_json(settings, messages)
    if data is None:
        return None
    data["llm_used"] = True
    data.setdefault("period", period)
    data.setdefault("period_start", period_start)
    data.setdefault("period_end", period_end)
    data.setdefault("generated_at", generated_at)
    return data
