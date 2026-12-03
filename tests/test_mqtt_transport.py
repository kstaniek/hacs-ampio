"""Exercise the real Paho client and CAN backend against a loopback MQTT peer."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from typing import TYPE_CHECKING

import pytest
from pytest_homeassistant.common import MockConfigEntry

from .conftest import CONFIG
from .test_integration import entity_id

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from homeassistant.core import HomeAssistant

pytest.importorskip("aioampio.mqtt", reason="Requires aioampio 2.8.0 MQTT transport")

pytestmark = pytest.mark.usefixtures("socket_enabled")


async def read_packet(reader: asyncio.StreamReader) -> tuple[int, bytes]:
    """Read MQTT's variable-length framing independently from the client."""
    kind = (await reader.readexactly(1))[0]
    length, multiplier = 0, 1
    while True:
        byte = (await reader.readexactly(1))[0]
        length += (byte & 127) * multiplier
        if not byte & 128:
            break
        multiplier *= 128
        assert multiplier <= 128**3
    assert length < 65536
    return kind, await reader.readexactly(length)


def packet(kind: int, payload: bytes) -> bytes:
    """Encode a small independent MQTT server packet."""
    header = bytearray((kind,))
    length = len(payload)
    while True:
        byte = length % 128
        length //= 128
        header.append(byte | 128 if length else byte)
        if not length:
            break
    return bytes(header) + payload


class Broker:
    """Minimal MQTT 3.1.1 peer with explicit ACL and disconnect behavior."""

    def __init__(self) -> None:
        """Record all wire traffic without real credentials or hardware."""
        self.port = 0
        self.auth_code = 0
        self.sub_code = 0
        self.ack_publish = True
        self.close_on_connect = False
        self.connections: list[bytes] = []
        self.subscriptions: list[str] = []
        self.publishes: asyncio.Queue[tuple[str, bytes, int]] = asyncio.Queue()
        self.writers: list[asyncio.StreamWriter] = []
        self.tasks: set[asyncio.Task] = set()

    async def accept(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        """Reply to real CONNECT, SUBSCRIBE, PUBLISH and keepalive packets."""
        self.writers.append(writer)
        task = asyncio.current_task()
        self.tasks.add(task)
        try:
            if self.close_on_connect:
                return
            kind, body = await read_packet(reader)
            assert kind == 0x10
            self.connections.append(body)
            writer.write(packet(0x20, bytes((0, self.auth_code))))
            if self.auth_code:
                return
            while True:
                kind, body = await read_packet(reader)
                if kind >> 4 == 8:
                    length = int.from_bytes(body[2:4], "big")
                    self.subscriptions.append(body[4 : 4 + length].decode())
                    writer.write(packet(0x90, body[:2] + bytes((self.sub_code,))))
                elif kind >> 4 == 3:
                    length = int.from_bytes(body[:2], "big")
                    topic = body[2 : 2 + length].decode()
                    mid = body[2 + length : 4 + length]
                    await self.publishes.put((topic, body[4 + length :], kind))
                    if self.ack_publish:
                        writer.write(packet(0x40, mid))
                elif kind == 0xC0:
                    writer.write(packet(0xD0, b""))
                elif kind == 0xE0:
                    return
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()
            with suppress(ConnectionError):
                await writer.wait_closed()
            self.tasks.discard(task)

    async def incoming(self, payload: bytes, *, retained: bool = False) -> None:
        """Publish an explicit test record to the subscribed receive stream."""
        topic = self.subscriptions[-1].encode()
        self.writers[-1].write(
            packet(
                0x31 if retained else 0x30,
                len(topic).to_bytes(2, "big") + topic + payload,
            )
        )
        await self.writers[-1].drain()


@pytest.fixture
async def broker() -> AsyncIterator[Broker]:
    """Bind only loopback and clean up every session and handler."""
    peer = Broker()
    server = await asyncio.start_server(peer.accept, "127.0.0.1", 0)
    peer.port = server.sockets[0].getsockname()[1]
    try:
        yield peer
    finally:
        server.close()
        await server.wait_closed()
        for writer in peer.writers:
            writer.close()
        if peer.tasks:
            await asyncio.wait_for(asyncio.gather(*peer.tasks), timeout=3)


async def test_homeassistant_mqtt_feedback_and_control(
    hass: HomeAssistant, broker: Broker
) -> None:
    """Use a real HA entity, library decoder and service over the MQTT wire."""
    entry = MockConfigEntry(
        domain="ampio",
        version=3,
        title="MQTT test",
        data={
            "transport": "mqtt",
            "host": "127.0.0.1",
            "port": broker.port,
            "config_url": "https://example.invalid/config.yaml",
            "ampio_config": CONFIG,
        },
        options={"module_timeout": 0},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    try:
        assert broker.publishes.empty()
        await broker.incoming(b"0C00000123FE06D904B5040000")
        sensor = entity_id(hass, "sensor", "sensor1")
        async with asyncio.timeout(2):
            while hass.states.get(sensor).state != "24.1":  # noqa: ASYNC110
                await asyncio.sleep(0.01)
        await hass.services.async_call(
            "switch",
            "turn_on",
            {"entity_id": entity_id(hass, "switch", "switch2")},
            blocking=True,
        )
        topic, payload, kind = await asyncio.wait_for(broker.publishes.get(), 2)
        assert topic == "hw/out"
        assert payload == b"02870F0000000000012315FF01"
        assert kind == 0x32
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)
