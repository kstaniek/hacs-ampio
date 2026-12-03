"""Translate saved transport settings into python-can connection arguments."""

from __future__ import annotations

from typing import Any

from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME

from .const import (
    CONF_MQTT_TLS,
    CONF_RECEIVE_TOPIC,
    CONF_SEND_TOPIC,
    CONF_TRANSPORT,
    DEFAULT_CAN_CHANNEL,
    DEFAULT_CAN_INTERFACE,
    DEFAULT_RECEIVE_TOPIC,
    DEFAULT_SEND_TOPIC,
    MQTT_INTERFACE,
    TRANSPORT_MQTT,
    TRANSPORT_WAVESHARE,
)
from .utils import describe_can_connection


def transport(data: dict[str, Any]) -> str:
    """Treat existing entries without a transport setting as Waveshare."""
    return data.get(CONF_TRANSPORT, TRANSPORT_WAVESHARE)


def connection_kwargs(data: dict[str, Any]) -> dict[str, Any]:
    """Use the same backend and options for validation and runtime setup."""
    kwargs = {
        "interface": DEFAULT_CAN_INTERFACE,
        "channel": DEFAULT_CAN_CHANNEL,
        CONF_HOST: data[CONF_HOST],
        CONF_PORT: data[CONF_PORT],
    }
    if transport(data) == TRANSPORT_MQTT:
        kwargs.update(
            interface=MQTT_INTERFACE,
            channel=data.get(CONF_RECEIVE_TOPIC, DEFAULT_RECEIVE_TOPIC),
            send_topic=data.get(CONF_SEND_TOPIC, DEFAULT_SEND_TOPIC),
            username=data.get(CONF_USERNAME, ""),
            password=data.get(CONF_PASSWORD, ""),
            tls=data.get(CONF_MQTT_TLS, False),
            ignore_config=True,
        )
    return kwargs


def connection_description(data: dict[str, Any]) -> str:
    """Describe the selected transport without including credentials."""
    if transport(data) == TRANSPORT_MQTT:
        return describe_can_connection(
            data[CONF_HOST],
            data[CONF_PORT],
            interface="mqtts" if data.get(CONF_MQTT_TLS) else "mqtt",
            channel=data.get(CONF_RECEIVE_TOPIC, DEFAULT_RECEIVE_TOPIC),
        )
    return describe_can_connection(data[CONF_HOST], data[CONF_PORT])
