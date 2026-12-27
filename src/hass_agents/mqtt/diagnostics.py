"""MQTT discovery + event topics for agent run diagnostics."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from hass_agents.mqtt import MqttBus

logger = logging.getLogger(__name__)

_DEVICE: dict[str, Any] = {
    "identifiers": ["hass_agents"],
    "name": "Hass Agents",
    "manufacturer": "hass-agents",
    "model": "reporting-agents",
}


def events_topic(prefix: str) -> str:
    return f"{prefix.rstrip('/')}/agents/events"


def diag_state_topic(prefix: str, agent_id: str) -> str:
    return f"{prefix.rstrip('/')}/agents/{agent_id}/diagnostics"


def diagnostics_discovery_configs(
    topic_prefix: str,
    agent_ids: list[str],
    discovery_prefix: str = "homeassistant",
) -> list[tuple[str, dict[str, Any]]]:
    """Discovery sensors: run_status, last_run, last_duration_s, last_error per agent."""
    prefix = topic_prefix.rstrip("/")
    disc = discovery_prefix.rstrip("/")
    out: list[tuple[str, dict[str, Any]]] = []

    sensors = [
        ("run_status", "Run Status", "mdi:state-machine", "{{ value_json.run_status }}"),
        ("last_run", "Last Run", "mdi:clock-outline", "{{ value_json.last_run }}"),
        (
            "last_duration_s",
            "Last Duration",
            "mdi:timer-outline",
            "{{ value_json.last_duration_s }}",
        ),
        ("last_error", "Last Error", "mdi:alert-circle-outline", "{{ value_json.last_error }}"),
    ]

    for agent_id in agent_ids:
        state_topic = diag_state_topic(prefix, agent_id)
        for key, title, icon, template in sensors:
            oid = f"hass_agents_{agent_id}_{key}"
            payload: dict[str, Any] = {
                "name": f"Hass Agents {agent_id} {title}",
                "unique_id": f"hass_agents_{agent_id}_{key}",
                "object_id": oid,
                "state_topic": state_topic,
                "value_template": template,
                "json_attributes_topic": state_topic,
                "icon": icon,
                "device": _DEVICE,
            }
            if key == "last_duration_s":
                payload["unit_of_measurement"] = "s"
                payload["state_class"] = "measurement"
            out.append((f"{disc}/sensor/{oid}/config", payload))

    return out


def publish_diagnostics_discovery(
    bus: MqttBus,
    agent_ids: list[str],
    *,
    discovery_prefix: str = "homeassistant",
) -> int:
    configs = diagnostics_discovery_configs(
        bus.topic_prefix, agent_ids, discovery_prefix=discovery_prefix
    )
    for topic, payload in configs:
        bus.publish_retained(topic, payload)
    logger.info("Published %s diagnostic discovery configs", len(configs))
    return len(configs)


def publish_diag_state(
    bus: MqttBus,
    agent_id: str,
    *,
    run_status: str,
    last_run: str | None = None,
    last_duration_s: float | None = None,
    last_error: str = "",
    period: str | None = None,
) -> None:
    payload: dict[str, Any] = {
        "run_status": run_status,
        "last_run": last_run or "",
        "last_duration_s": last_duration_s if last_duration_s is not None else "",
        "last_error": last_error or "",
        "agent_id": agent_id,
    }
    if period:
        payload["period"] = period
    bus.publish_retained(diag_state_topic(bus.topic_prefix, agent_id), payload)


def publish_event(
    bus: MqttBus,
    *,
    event: str,
    agent_id: str,
    period: str | None = None,
    error: str | None = None,
    duration_s: float | None = None,
) -> None:
    payload: dict[str, Any] = {
        "event": event,
        "agent_id": agent_id,
        "ts": datetime.now(UTC).isoformat(),
    }
    if period:
        payload["period"] = period
    if error:
        payload["error"] = error
    if duration_s is not None:
        payload["duration_s"] = duration_s
    bus.publish(events_topic(bus.topic_prefix), payload, retain=False)


@contextmanager
def track_run(
    bus: MqttBus | None,
    agent_id: str,
    period: str,
) -> Iterator[None]:
    """Publish started/finished/failed diagnostics around an agent run."""
    if bus is None:
        yield
        return

    started = time.perf_counter()
    started_iso = datetime.now(UTC).isoformat()
    publish_diag_state(
        bus,
        agent_id,
        run_status="running",
        last_run=started_iso,
        period=period,
    )
    publish_event(bus, event="started", agent_id=agent_id, period=period)
    try:
        yield
    except Exception as exc:
        duration = round(time.perf_counter() - started, 3)
        err = str(exc)[:500]
        publish_diag_state(
            bus,
            agent_id,
            run_status="failed",
            last_run=started_iso,
            last_duration_s=duration,
            last_error=err,
            period=period,
        )
        publish_event(
            bus,
            event="failed",
            agent_id=agent_id,
            period=period,
            error=err,
            duration_s=duration,
        )
        raise
    else:
        duration = round(time.perf_counter() - started, 3)
        publish_diag_state(
            bus,
            agent_id,
            run_status="idle",
            last_run=started_iso,
            last_duration_s=duration,
            last_error="",
            period=period,
        )
        publish_event(
            bus,
            event="finished",
            agent_id=agent_id,
            period=period,
            duration_s=duration,
        )
