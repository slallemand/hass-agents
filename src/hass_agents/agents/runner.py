"""Dispatch AgentSpec → engine (consumption | generic) with diagnostics."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from hass_agents.agents.spec import AgentSpec, EngineKind
from hass_agents.config import Settings
from hass_agents.mqtt import MqttBus
from hass_agents.mqtt.diagnostics import track_run
from hass_agents.schemas import ReportPeriod

logger = logging.getLogger(__name__)


def run_agent(
    spec: AgentSpec,
    period: ReportPeriod | str,
    settings: Settings | None = None,
    *,
    publish_mqtt: bool = False,
    write_path: Path | None = None,
    bus: MqttBus | None = None,
) -> Any:
    """Run one agent analysis; optionally publish MQTT + diagnostics."""
    settings = settings or Settings()
    if isinstance(period, str):
        period = ReportPeriod(period)

    own_bus = False
    active_bus = bus
    if publish_mqtt and active_bus is None:
        active_bus = MqttBus(
            settings.mqtt_host,
            settings.mqtt_port,
            settings.mqtt_username,
            settings.mqtt_password,
            settings.mqtt_topic_prefix,
        )
        active_bus.connect()
        own_bus = True

    try:
        with track_run(active_bus if publish_mqtt else None, spec.id, period.value):
            if spec.engine == EngineKind.CONSUMPTION:
                from hass_agents.flows.consumption_analysis import run_analysis

                return run_analysis(
                    period,
                    settings,
                    publish_mqtt=publish_mqtt,
                    write_path=write_path,
                    agent_id=spec.id,
                    extra_prompt=spec.prompts.report if spec.prompts.report else None,
                    markdown=spec.markdown,
                    markdown_subdir=spec.name or settings.markdown_subdir,
                    bus=active_bus,
                )

            from hass_agents.flows.generic_analysis import run_generic_analysis

            return run_generic_analysis(
                spec,
                period,
                settings,
                publish_mqtt=publish_mqtt,
                write_path=write_path,
                bus=active_bus,
            )
    finally:
        if own_bus and active_bus is not None:
            active_bus.disconnect()
