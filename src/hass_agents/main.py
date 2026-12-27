"""CLI entrypoint: analyze-once | serve."""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

from hass_agents.agents.registry import agent_for_request_topic, load_agents
from hass_agents.agents.runner import run_agent
from hass_agents.config import Settings
from hass_agents.mqtt import MqttBus
from hass_agents.schemas import ReportPeriod

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("hass_agents")


def cmd_analyze_once(args: argparse.Namespace) -> int:
    settings = Settings()
    registry = load_agents(settings.agents_dir)
    agent_id = args.agent
    spec = registry.get(agent_id)
    if spec is None:
        logger.error("Unknown agent %s (loaded: %s)", agent_id, ", ".join(sorted(registry)))
        return 1

    report = run_agent(
        spec,
        args.period,
        settings,
        publish_mqtt=args.mqtt,
        write_path=None if not args.output else Path(args.output),
    )
    if hasattr(report, "model_dump_json"):
        print(report.model_dump_json(indent=2))
    else:
        print(json.dumps(report, indent=2, default=str))
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    settings = Settings()
    registry = load_agents(settings.agents_dir)
    if not registry:
        logger.error("No agents loaded")
        return 1

    bus = MqttBus(
        settings.mqtt_host,
        settings.mqtt_port,
        settings.mqtt_username,
        settings.mqtt_password,
        settings.mqtt_topic_prefix,
    )

    request_topics = [spec.request_topic(settings.mqtt_topic_prefix) for spec in registry.values()]

    def on_request(topic: str, payload: dict) -> None:
        period = payload.get("period", "daily")
        spec = agent_for_request_topic(registry, topic, settings.mqtt_topic_prefix)
        if spec is None:
            logger.warning("No agent for topic %s", topic)
            return
        logger.info("Received analysis request agent=%s period=%s", spec.id, period)
        try:
            run_agent(spec, period, settings, publish_mqtt=True, bus=bus)
        except Exception:
            logger.exception("Analysis failed agent=%s", spec.id)

    bus.listen_requests(on_request, topics=request_topics)

    if settings.mqtt_discovery:
        from hass_agents.mqtt.diagnostics import publish_diagnostics_discovery
        from hass_agents.mqtt.discovery import publish_discovery

        publish_discovery(
            bus,
            discovery_prefix=settings.mqtt_discovery_prefix,
            agents=list(registry.values()),
        )
        publish_diagnostics_discovery(
            bus,
            list(registry.keys()),
            discovery_prefix=settings.mqtt_discovery_prefix,
        )

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("Shutting down")
    finally:
        bus.disconnect()
    return 0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="hass-agents")
    sub = parser.add_subparsers(dest="command", required=True)

    p_once = sub.add_parser("analyze-once", help="Run one agent analysis")
    p_once.add_argument(
        "--agent",
        default="consumption",
        help="Agent id from AGENTS_DIR (default: consumption)",
    )
    p_once.add_argument(
        "--period",
        choices=[p.value for p in ReportPeriod],
        default="daily",
    )
    p_once.add_argument("--mqtt", action="store_true", help="Publish report to MQTT")
    p_once.add_argument("--output", help="Write JSON report to this path")
    p_once.set_defaults(func=cmd_analyze_once)

    p_serve = sub.add_parser("serve", help="Listen MQTT for analysis requests")
    p_serve.set_defaults(func=cmd_serve)

    args = parser.parse_args(argv)
    try:
        raise SystemExit(args.func(args))
    except Exception as exc:
        logger.error("%s", exc)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main(sys.argv[1:])
