"""MQTT publish helpers (reports only — no device commands)."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

import paho.mqtt.client as mqtt

logger = logging.getLogger(__name__)

MessageHandler = Callable[[str, dict[str, Any]], None]


class MqttBus:
    def __init__(
        self,
        host: str,
        port: int = 1883,
        username: str = "",
        password: str = "",
        topic_prefix: str = "house",
    ) -> None:
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.topic_prefix = topic_prefix.rstrip("/")
        self._client: mqtt.Client | None = None
        self._on_request: MessageHandler | None = None

    def _make_client(self) -> mqtt.Client:
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        if self.username:
            client.username_pw_set(self.username, self.password or None)
        return client

    def connect(self) -> None:
        if self._client is not None:
            return
        client = self._make_client()
        client.connect(self.host, self.port, keepalive=60)
        client.loop_start()
        self._client = client

    def listen_requests(self, handler: MessageHandler) -> str:
        """Connect and subscribe to the request topic (re-subscribe on reconnect).

        Callbacks are registered *before* connect/loop_start so messages are not lost.
        """
        if self._client is not None:
            raise RuntimeError("MqttBus already connected; call disconnect() first")

        self._on_request = handler
        topic = self.request_topic()
        client = self._make_client()

        def on_connect(
            client: mqtt.Client,
            _userdata: object,
            _connect_flags: mqtt.ConnectFlags,
            reason_code: mqtt.ReasonCode,
            _properties: mqtt.Properties | None,
        ) -> None:
            if reason_code.is_failure:
                logger.error(
                    "MQTT connect failed host=%s:%s reason=%s",
                    self.host,
                    self.port,
                    reason_code,
                )
                return
            client.subscribe(topic, qos=1)
            logger.info(
                "MQTT connected to %s:%s — subscribed to %s",
                self.host,
                self.port,
                topic,
            )

        def on_subscribe(
            _client: mqtt.Client,
            _userdata: object,
            mid: int,
            reason_codes: list[mqtt.ReasonCode],
            _properties: mqtt.Properties | None,
        ) -> None:
            logger.info("MQTT subscribe ack mid=%s reason_codes=%s", mid, reason_codes)

        def on_disconnect(
            _client: mqtt.Client,
            _userdata: object,
            _disconnect_flags: mqtt.DisconnectFlags,
            reason_code: mqtt.ReasonCode,
            _properties: mqtt.Properties | None,
        ) -> None:
            logger.warning("MQTT disconnected reason=%s", reason_code)

        def on_message(
            _client: mqtt.Client,
            _userdata: object,
            msg: mqtt.MQTTMessage,
        ) -> None:
            try:
                raw = msg.payload.decode("utf-8") or "{}"
                payload = json.loads(raw)
            except (UnicodeDecodeError, json.JSONDecodeError):
                payload = {}
            if not isinstance(payload, dict):
                payload = {}
            if self._on_request is not None:
                self._on_request(msg.topic, payload)

        client.on_connect = on_connect
        client.on_subscribe = on_subscribe
        client.on_disconnect = on_disconnect
        client.on_message = on_message

        client.connect(self.host, self.port, keepalive=60)
        client.loop_start()
        self._client = client
        logger.info("Listening for requests on %s", topic)
        return topic

    def disconnect(self) -> None:
        if self._client:
            self._client.loop_stop()
            self._client.disconnect()
            self._client = None
            self._on_request = None

    def publish_retained(self, topic: str, payload: str | dict[str, Any], *, qos: int = 1) -> None:
        """Publish a retained message (MQTT discovery configs, reports, etc.)."""
        body = payload if isinstance(payload, str) else json.dumps(payload, default=str)
        if self._client is None:
            self.connect()
        assert self._client is not None
        self._client.publish(topic, body, qos=qos, retain=True)

    def publish_report(self, period: str, payload: dict[str, Any]) -> str:
        topic = f"{self.topic_prefix}/agents/consumption/report/{period}"
        self.publish_retained(topic, payload)
        summary_topic = f"{self.topic_prefix}/agents/consumption/summary/{period}"
        summary = {
            "headline": payload.get("headline"),
            "severity": payload.get("severity"),
            "period": period,
            "generated_at": payload.get("generated_at"),
            "energy_kwh": (payload.get("totals") or {}).get("energy_kwh"),
            "cost_eur": (payload.get("totals") or {}).get("cost_eur"),
        }
        self.publish_retained(summary_topic, summary)
        logger.info("Published report to %s", topic)
        return topic

    def request_topic(self) -> str:
        return f"{self.topic_prefix}/agents/consumption/request"
