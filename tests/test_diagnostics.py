"""Diagnostics MQTT discovery + track_run events."""

from unittest.mock import MagicMock, patch

import pytest

from hass_agents.mqtt.diagnostics import (
    diagnostics_discovery_configs,
    events_topic,
    track_run,
)


def test_diagnostics_discovery_per_agent():
    configs = diagnostics_discovery_configs("house", ["consumption", "water"])
    # 2 agents × 4 sensors
    assert len(configs) == 8
    topics = [t for t, _ in configs]
    assert "homeassistant/sensor/hass_agents_consumption_run_status/config" in topics
    assert "homeassistant/sensor/hass_agents_water_last_error/config" in topics
    by = dict(configs)
    st = by["homeassistant/sensor/hass_agents_consumption_run_status/config"]
    assert st["state_topic"] == "house/agents/consumption/diagnostics"
    assert "{{ value_json.run_status }}" in st["value_template"]


def test_events_topic():
    assert events_topic("house") == "house/agents/events"


def test_track_run_finished():
    bus = MagicMock()
    bus.topic_prefix = "house"
    bus._client = MagicMock()

    with (
        patch("hass_agents.mqtt.diagnostics.publish_diag_state") as diag,
        patch("hass_agents.mqtt.diagnostics.publish_event") as evt,
        track_run(bus, "consumption", "daily"),
    ):
        pass
    assert diag.call_count == 2  # running + idle
    event_names = [c.kwargs["event"] for c in evt.call_args_list]
    assert event_names == ["started", "finished"]


def test_track_run_failed():
    bus = MagicMock()
    bus.topic_prefix = "house"
    bus._client = MagicMock()

    with (
        patch("hass_agents.mqtt.diagnostics.publish_diag_state"),
        patch("hass_agents.mqtt.diagnostics.publish_event") as evt,
        pytest.raises(RuntimeError, match="boom"),
        track_run(bus, "water", "weekly"),
    ):
        raise RuntimeError("boom")
    event_names = [c.kwargs["event"] for c in evt.call_args_list]
    assert event_names == ["started", "failed"]
