"""Mirror actual HA state to virtual CAN channels and handle optional requests."""

from __future__ import annotations

import asyncio
import math
from contextlib import suppress
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING

import aioampio
from can import CanError
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, UnitOfTemperature
from homeassistant.core import Event, callback
from homeassistant.exceptions import ConfigEntryError, HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import DOMAIN
from .virtual_device_config import VirtualChannelConfig, virtual_device_definitions

MIN_TEMPERATURE = -99.9
MAX_TEMPERATURE = 6453.5

if TYPE_CHECKING:
    from aioampio.virtual_devices import VirtualCommand
    from homeassistant.core import HomeAssistant

    from .bridge import AmpioBridge


def validate_virtual_sources(hass: HomeAssistant, configuration: dict) -> None:
    """Reject feedback loops through this integration, including other bridges."""
    registry = er.async_get(hass)
    for device in virtual_device_definitions(configuration):
        for channel in device.channels:
            entry = registry.async_get(channel.entity_id)
            if entry is not None and entry.platform == DOMAIN:
                msg = "Wybierz encję spoza integracji Ampio, aby uniknąć pętli."
                raise ValueError(msg)

    if any(
        d.enabled for d in virtual_device_definitions(configuration)
    ) and not hasattr(aioampio.AmpioBridge, "virtual_devices"):
        message = "Urządzenia wirtualne wymagają aioampio 2.12.0 lub nowszej."
        raise ValueError(message)


class VirtualDeviceRuntime:
    """One bounded command worker and coalesced state publishing per bridge."""

    def __init__(self, bridge: AmpioBridge) -> None:
        """Keep the virtual producers scoped to one bridge lifecycle."""
        self.bridge = bridge
        self.hass = bridge.hass
        self.devices = [
            d for d in virtual_device_definitions(bridge.ampio_config) if d.enabled
        ]
        self.status: dict[str, dict] = {}
        self._unsubscribers = []
        self._pending: asyncio.Task | None = None
        self._worker: asyncio.Task | None = None
        self._queue: asyncio.Queue = asyncio.Queue(maxsize=64)
        self._last_values: dict[tuple[int, str], tuple] = {}
        self._last_refresh: dict[tuple[int, str], float] = {}
        self._closed = False
        self._force = False
        self._dirty = False
        self._send_lock = asyncio.Lock()

    async def start(self) -> None:
        """Start only explicit enabled mappings, using the existing CAN transport."""
        if not self.devices:
            return
        api = getattr(self.bridge.api, "virtual_devices", None)
        if api is None:
            msg = "Urządzenia wirtualne wymagają nowej biblioteki aioampio."
            raise ConfigEntryError(msg)
        from aioampio.virtual_devices import VirtualDevice  # noqa: PLC0415

        validate_virtual_sources(self.hass, self.bridge.ampio_config)
        api.configure(
            [
                VirtualDevice(
                    can_id=d.can_id,
                    inputs=sum(c.group == "binary_sensor" for c in d.channels),
                    outputs=sum(c.group == "outputs" for c in d.channels),
                    temperatures=sum(c.group == "temperature" for c in d.channels),
                    writable_outputs=tuple(c.number for c in d.channels if c.control),
                )
                for d in self.devices
            ]
        )
        self._unsubscribers.append(api.subscribe(self._received))
        sources = list({c.entity_id for d in self.devices for c in d.channels})
        self._unsubscribers.append(
            async_track_state_change_event(self.hass, sources, self._changed)
        )
        self._unsubscribers.append(
            async_track_time_interval(self.hass, self._tick, timedelta(seconds=5))
        )
        self._unsubscribers.append(
            self.bridge.api.subscribe_reconnects(self._reconnected)
        )
        self._worker = self.hass.async_create_background_task(
            self._commands(), "Ampio virtual commands"
        )
        if self.hass.is_running:
            self._schedule(force=True)
        else:
            self._unsubscribers.append(
                self.hass.bus.async_listen_once(
                    EVENT_HOMEASSISTANT_STARTED, self._started
                )
            )

    @callback
    def _started(self, _event: Event) -> None:
        self._schedule(force=True)

    @callback
    def _changed(self, _event: Event) -> None:
        self._schedule()

    @callback
    def _reconnected(self, _generation: int) -> None:
        self._clear_commands()
        self._last_values.clear()
        self._schedule(force=True)

    @callback
    def _tick(self, _now: datetime) -> None:
        self._schedule()

    @callback
    def _schedule(self, *, force: bool = False) -> None:
        if self._closed:
            return
        self._dirty = True
        self._force |= force
        if self._pending is None or self._pending.done():
            self._pending = self.hass.async_create_background_task(
                self._publish_later(), "Ampio virtual snapshots"
            )

    async def _publish_later(self) -> None:
        while self._dirty and not self._closed:
            await asyncio.sleep(0.1)
            self._dirty = False
            force, self._force = self._force, False
            await self.publish(force=force)

    def _value(self, channel: VirtualChannelConfig) -> float | bool:
        state = self.hass.states.get(channel.entity_id)
        if state is None or state.state in {"unknown", "unavailable"}:
            msg = f"{channel.name}: encja jest niedostępna."
            raise ValueError(msg)
        if channel.kind != "temperature":
            if state.state not in {"on", "off"}:
                msg = f"{channel.name}: oczekiwany stan ON/OFF."
                raise ValueError(msg)
            return state.state == "on"
        try:
            value = float(state.state)
            unit = state.attributes.get("unit_of_measurement")
            value = TemperatureConverter.convert(value, unit, UnitOfTemperature.CELSIUS)
        except (ValueError, TypeError, HomeAssistantError) as err:
            msg = f"{channel.name}: brak poprawnej temperatury i jednostki."
            raise ValueError(msg) from err
        if not math.isfinite(value) or not MIN_TEMPERATURE <= value <= MAX_TEMPERATURE:
            msg = f"{channel.name}: temperatura poza zakresem."
            raise ValueError(msg)
        return float(
            Decimal(str(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        )

    async def publish(self, *, force: bool = False) -> None:
        """Publish current HA values without replaying snapshots after reconnect."""
        if self._closed or not self.bridge.api.connected:
            return
        async with self._send_lock:
            for device in self.devices:
                errors = []
                sent = False
                for group in ("binary", "temperature"):
                    channels = [
                        c
                        for c in device.channels
                        if (c.kind == "temperature") == (group == "temperature")
                    ]
                    if not channels:
                        continue
                    try:
                        values = {
                            kind: tuple(
                                self._value(c)
                                for c in sorted(channels, key=lambda c: c.number)
                                if c.group == kind
                            )
                            for kind in ("binary_sensor", "outputs", "temperature")
                        }
                        snapshot = (
                            values["binary_sensor"]
                            + values["outputs"]
                            + values["temperature"]
                        )
                        key = (device.can_id, group)
                        due = (
                            asyncio.get_running_loop().time()
                            - self._last_refresh.get(key, 0)
                            >= device.refresh_seconds
                        )
                        if (
                            not force
                            and not due
                            and self._last_values.get(key) == snapshot
                        ):
                            continue
                        if group == "temperature":
                            await self.bridge.api.virtual_devices.publish_temperatures(
                                device.can_id, values["temperature"]
                            )
                        else:
                            await self.bridge.api.virtual_devices.publish_binary(
                                device.can_id,
                                values["binary_sensor"],
                                values["outputs"],
                            )
                        self._last_values[key] = snapshot
                        self._last_refresh[key] = asyncio.get_running_loop().time()
                        sent = True
                    except (ValueError, OSError, CanError) as err:
                        self._last_values.pop((device.can_id, group), None)
                        errors.append(str(err))
                previous = self.status.get(device.id, {})
                self.status[device.id] = {
                    "last_published": dt_util.utcnow().isoformat()
                    if sent
                    else previous.get("last_published"),
                    "error": " ".join(errors),
                }

    @callback
    def _received(self, command: VirtualCommand) -> None:
        if self._closed or not self.bridge.api.connected:
            return
        try:
            self._queue.put_nowait(command)
        except asyncio.QueueFull:
            self.bridge.logger.warning(
                "Virtual command queue full; dropping request without retry"
            )

    async def _commands(self) -> None:
        while True:
            command = await self._queue.get()
            if not self.bridge.api.connected:
                continue
            device = next((d for d in self.devices if d.can_id == command.can_id), None)
            channel = (
                next(
                    (
                        c
                        for c in device.channels
                        if c.control
                        and c.group == "outputs"
                        and c.number == command.channel
                    ),
                    None,
                )
                if device
                else None
            )
            if channel is None:
                continue
            try:
                current = self._value(channel)
                if command.action in {"on", "off"} and current == (
                    command.action == "on"
                ):
                    continue
                service = {"on": "turn_on", "off": "turn_off", "toggle": "toggle"}[
                    command.action
                ]
                async with asyncio.timeout(10):
                    await self.hass.services.async_call(
                        channel.entity_id.partition(".")[0],
                        service,
                        target={"entity_id": channel.entity_id},
                        blocking=True,
                    )
            except (ValueError, HomeAssistantError, TimeoutError) as err:
                self.status[device.id] = {
                    **self.status.get(device.id, {}),
                    "error": f"{channel.name}: {err}",
                }
                self.bridge.logger.warning(
                    "Virtual command failed for %s: %s", channel.entity_id, err
                )

    def _clear_commands(self) -> None:
        while not self._queue.empty():
            self._queue.get_nowait()

    async def stop(self) -> None:
        """Remove listeners and cancel all owned tasks before releasing the bridge."""
        self._closed = True
        for unsubscribe in self._unsubscribers:
            unsubscribe()
        self._unsubscribers.clear()
        for task in (self._pending, self._worker):
            if task:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
        self._clear_commands()
        if self.devices and (api := getattr(self.bridge.api, "virtual_devices", None)):
            api.configure([])
