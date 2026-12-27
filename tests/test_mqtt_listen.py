"""Tests for MQTT request listener lifecycle."""

from unittest.mock import MagicMock, patch

from hass_agents.mqtt import MqttBus


def test_listen_requests_subscribes_on_connect():
    bus = MqttBus(host="broker.example", port=1883, topic_prefix="house")
    handler = MagicMock()
    fake_client = MagicMock()

    with patch.object(MqttBus, "_make_client", return_value=fake_client):
        topics = bus.listen_requests(handler)

    assert topics == ["house/agents/consumption/request"]
    fake_client.connect.assert_called_once_with("broker.example", 1883, keepalive=60)
    fake_client.loop_start.assert_called_once()
    assert callable(fake_client.on_connect)
    assert callable(fake_client.on_message)

    reason_ok = MagicMock()
    reason_ok.is_failure = False
    fake_client.on_connect(fake_client, None, MagicMock(), reason_ok, None)
    fake_client.subscribe.assert_called_once_with(
        "house/agents/consumption/request",
        qos=1,
    )

    fake_client.on_message(
        fake_client,
        None,
        MagicMock(
            topic="house/agents/consumption/request",
            payload=b'{"period":"weekly"}',
        ),
    )
    handler.assert_called_once_with(
        "house/agents/consumption/request",
        {"period": "weekly"},
    )


def test_listen_requests_multi_topics():
    bus = MqttBus(host="broker.example", topic_prefix="house")
    fake_client = MagicMock()
    topics = [
        "house/agents/consumption/request",
        "house/agents/water/request",
    ]

    with patch.object(MqttBus, "_make_client", return_value=fake_client):
        result = bus.listen_requests(MagicMock(), topics=topics)

    assert result == topics
    reason_ok = MagicMock()
    reason_ok.is_failure = False
    fake_client.on_connect(fake_client, None, MagicMock(), reason_ok, None)
    assert fake_client.subscribe.call_count == 2


def test_listen_requests_skips_subscribe_on_connect_failure():
    bus = MqttBus(host="broker.example", topic_prefix="house")
    fake_client = MagicMock()

    with patch.object(MqttBus, "_make_client", return_value=fake_client):
        bus.listen_requests(MagicMock())

    reason_fail = MagicMock()
    reason_fail.is_failure = True
    fake_client.on_connect(fake_client, None, MagicMock(), reason_fail, None)
    fake_client.subscribe.assert_not_called()
