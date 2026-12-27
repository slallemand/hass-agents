"""AgentSpec + registry loading / routing."""

from pathlib import Path

import yaml

from hass_agents.agents.registry import (
    BUILTIN_CONSUMPTION,
    agent_for_request_topic,
    load_agents,
)
from hass_agents.agents.spec import AgentSpec, EngineKind


def test_builtin_consumption_when_dir_missing(tmp_path: Path):
    registry = load_agents(tmp_path / "missing")
    assert "consumption" in registry
    assert registry["consumption"].engine == EngineKind.CONSUMPTION


def test_load_yaml_overrides_builtin(tmp_path: Path):
    agents = tmp_path / "agents"
    agents.mkdir()
    (agents / "consumption.yaml").write_text(
        yaml.dump(
            {
                "id": "consumption",
                "name": "Custom Conso",
                "engine": "consumption",
                "periods": ["daily"],
            }
        ),
        encoding="utf-8",
    )
    (agents / "water.yaml").write_text(
        yaml.dump(
            {
                "id": "water",
                "name": "Eau",
                "engine": "generic",
                "entities": [
                    {
                        "id": "total",
                        "entity_id": "sensor.water",
                        "label": "Eau",
                        "unit": "L",
                        "role": "primary",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    registry = load_agents(agents)
    assert set(registry) == {"consumption", "water"}
    assert registry["consumption"].name == "Custom Conso"
    assert registry["water"].engine == EngineKind.GENERIC
    assert registry["water"].entities[0].entity_id == "sensor.water"


def test_disabled_agent_skipped(tmp_path: Path):
    agents = tmp_path / "agents"
    agents.mkdir()
    (agents / "off.yaml").write_text(
        "id: off\nenabled: false\nengine: generic\n",
        encoding="utf-8",
    )
    registry = load_agents(agents)
    assert "off" not in registry
    assert "consumption" in registry  # builtin


def test_request_topic_routing():
    water = AgentSpec(id="water", engine=EngineKind.GENERIC)
    registry = {"consumption": BUILTIN_CONSUMPTION, "water": water}
    assert (
        agent_for_request_topic(registry, "house/agents/water/request", "house") is water
    )
    assert (
        agent_for_request_topic(registry, "house/agents/consumption/request", "house")
        is BUILTIN_CONSUMPTION
    )
    assert agent_for_request_topic(registry, "house/agents/unknown/request", "house") is None
