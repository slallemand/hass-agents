"""Load AgentSpec YAML files from AGENTS_DIR (+ builtin consumption)."""

from __future__ import annotations

import logging
from pathlib import Path

import yaml

from hass_agents.agents.spec import AgentSpec, EngineKind

logger = logging.getLogger(__name__)

BUILTIN_CONSUMPTION = AgentSpec(
    id="consumption",
    name="Analyse consommation",
    enabled=True,
    engine=EngineKind.CONSUMPTION,
    periods=["daily", "weekly", "monthly"],
    markdown=True,
    discovery=True,
)


def load_agent_file(path: Path) -> AgentSpec:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise TypeError(f"Invalid agent YAML (expected mapping): {path}")
    return AgentSpec.model_validate(raw)


def load_agents(agents_dir: Path | str | None) -> dict[str, AgentSpec]:
    """Scan agents_dir for *.yaml / *.yml; merge with builtin consumption if absent."""
    registry: dict[str, AgentSpec] = {}
    directory = Path(agents_dir) if agents_dir else None

    if directory and directory.is_dir():
        files = sorted(directory.glob("*.yaml")) + sorted(directory.glob("*.yml"))
        for path in files:
            try:
                spec = load_agent_file(path)
            except Exception:
                logger.exception("Failed to load agent YAML %s", path)
                continue
            if not spec.enabled:
                logger.info("Skipping disabled agent %s (%s)", spec.id, path.name)
                continue
            if spec.id in registry:
                logger.warning("Duplicate agent id %s — overriding with %s", spec.id, path.name)
            registry[spec.id] = spec
            logger.info("Loaded agent %s engine=%s from %s", spec.id, spec.engine.value, path.name)
    else:
        if directory is not None:
            logger.warning("AGENTS_DIR does not exist: %s — using builtin only", directory)

    if "consumption" not in registry:
        registry["consumption"] = BUILTIN_CONSUMPTION
        logger.info("Using builtin consumption agent")

    return registry


def agent_for_request_topic(
    registry: dict[str, AgentSpec],
    topic: str,
    prefix: str,
) -> AgentSpec | None:
    for spec in registry.values():
        if topic == spec.request_topic(prefix):
            return spec
    return None
