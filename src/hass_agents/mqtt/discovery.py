"""Home Assistant MQTT discovery for agent report sensors."""

from __future__ import annotations

import logging
from typing import Any

from hass_agents.agents.spec import AgentSpec
from hass_agents.mqtt import MqttBus

logger = logging.getLogger(__name__)

PERIODS = ("daily", "weekly", "monthly")

_DEVICE: dict[str, Any] = {
    "identifiers": ["hass_agents"],
    "name": "Hass Agents",
    "manufacturer": "hass-agents",
    "model": "reporting-agents",
}


def _object_id(agent_id: str, period: str, kind: str) -> str:
    safe = agent_id.replace("-", "_")
    return f"house_ai_{safe}_{period}_{kind}"


def discovery_configs_for_agent(
    topic_prefix: str,
    spec: AgentSpec,
    discovery_prefix: str = "homeassistant",
) -> list[tuple[str, dict[str, Any]]]:
    """Return (config_topic, payload) pairs for one agent's periods."""
    if not spec.discovery:
        return []
    prefix = topic_prefix.rstrip("/")
    disc = discovery_prefix.rstrip("/")
    out: list[tuple[str, dict[str, Any]]] = []
    periods = spec.periods or list(PERIODS)

    for period in periods:
        summary_topic = spec.summary_topic(prefix, period)
        report_topic = spec.report_topic(prefix, period)

        headline_id = _object_id(spec.id, period, "headline")
        # Keep legacy unique_ids for consumption sensors
        if spec.id == "consumption":
            unique_headline = f"house_ai_consumption_{period}_headline"
            unique_severity = f"house_ai_consumption_{period}_severity"
            name_headline = f"House AI Conso {period.capitalize()} Headline"
            name_severity = f"House AI Conso {period.capitalize()} Severity"
            # Legacy object_id without agent name infix for consumption
            headline_id = f"house_ai_conso_{period}_headline"
            severity_id = f"house_ai_conso_{period}_severity"
        else:
            unique_headline = f"house_ai_{spec.id}_{period}_headline"
            unique_severity = f"house_ai_{spec.id}_{period}_severity"
            name_headline = f"Hass Agents {spec.name or spec.id} {period.capitalize()} Headline"
            name_severity = f"Hass Agents {spec.name or spec.id} {period.capitalize()} Severity"
            severity_id = _object_id(spec.id, period, "severity")

        out.append(
            (
                f"{disc}/sensor/{headline_id}/config",
                {
                    "name": name_headline,
                    "unique_id": unique_headline,
                    "object_id": headline_id,
                    "state_topic": summary_topic,
                    "value_template": "{{ value_json.headline }}",
                    "json_attributes_topic": summary_topic,
                    "device": _DEVICE,
                },
            )
        )
        out.append(
            (
                f"{disc}/sensor/{severity_id}/config",
                {
                    "name": name_severity,
                    "unique_id": unique_severity,
                    "object_id": severity_id,
                    "state_topic": report_topic,
                    "value_template": "{{ value_json.severity }}",
                    "json_attributes_topic": report_topic,
                    "icon": "mdi:alert-circle-outline",
                    "device": _DEVICE,
                },
            )
        )

    return out


def discovery_configs(
    topic_prefix: str,
    discovery_prefix: str = "homeassistant",
    agents: list[AgentSpec] | None = None,
) -> list[tuple[str, dict[str, Any]]]:
    """Return discovery configs for agents (default: builtin consumption periods)."""
    if agents is None:
        from hass_agents.agents.registry import BUILTIN_CONSUMPTION

        agents = [BUILTIN_CONSUMPTION]
    out: list[tuple[str, dict[str, Any]]] = []
    for spec in agents:
        out.extend(discovery_configs_for_agent(topic_prefix, spec, discovery_prefix))
    return out


def publish_discovery(
    bus: MqttBus,
    *,
    discovery_prefix: str = "homeassistant",
    agents: list[AgentSpec] | None = None,
) -> int:
    """Publish retained discovery configs. Returns number of messages published."""
    configs = discovery_configs(bus.topic_prefix, discovery_prefix, agents=agents)
    for topic, payload in configs:
        bus.publish_retained(topic, payload)
        logger.debug("MQTT discovery → %s", topic)

    logger.info(
        "Published %s MQTT discovery configs (prefix=%s)",
        len(configs),
        discovery_prefix,
    )
    return len(configs)
