"""Config flow for the Ampio integration."""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import os
import re
from http import HTTPStatus
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

import aioampio
import aiohttp
import homeassistant.helpers.config_validation as cv
import voluptuous as vol
import yaml
from aioampio import AmpioBridge as AmpioCanBridge
from can import CanError
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from yarl import URL

from .const import (
    CONF_CONFIG,
    CONF_CONFIG_SOURCE,
    CONF_CONFIG_URL,
    CONF_GATEWAY_MAC,
    CONF_MODULE_TIMEOUT,
    CONF_MODULE_TIMEOUTS,
    CONF_MQTT_TLS,
    CONF_PANEL_ENABLED,
    CONF_PANEL_SETUP_ID,
    CONF_PANEL_TRANSACTION,
    CONF_PANEL_WRITE,
    CONF_RECEIVE_TOPIC,
    CONF_SEND_TOPIC,
    CONF_TRANSPORT,
    CONFIG_SOURCE_PANEL,
    CONFIG_VERSION,
    DEFAULT_MODULE_TIMEOUT,
    DEFAULT_MQTT_PORT,
    DEFAULT_PORT,
    DEFAULT_RECEIVE_TOPIC,
    DEFAULT_SEND_TOPIC,
    DOMAIN,
    MAX_PORT,
    PANEL_PATH,
    TRANSPORT_MQTT,
    TRANSPORT_WAVESHARE,
)
from .exposure import library_configuration
from .panel_features import supports_panel
from .panel_storage import entry_revision, writes_enabled
from .panel_storage import manager as panel_transactions
from .transport import (
    connection_description,
    connection_kwargs,
    transport,
)
from .utils import describe_can_connection

LOGGER = logging.getLogger(__name__)

if TYPE_CHECKING:
    from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
    from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo


def endpoint_id(host: str, port: int) -> str:
    """Keep endpoint identity consistent across setup, discovery, and migration."""
    return f"{host.strip().lower()}:{port}"


def gateway_id(mac: str, port: int) -> str | None:
    """Identify a CAN endpoint by its gateway MAC when one is available."""
    return f"{mac}_{port}" if mac else None


def normalize_mac(value: str) -> str:
    """Normalize an optional MAC supplied by the user or discovery."""
    compact = value.strip().replace(":", "").replace("-", "")
    if not compact:
        return ""
    if (
        not re.fullmatch(r"[0-9a-fA-F]{12}", compact)
        or int(compact, 16) == 0
        or int(compact[:2], 16) & 1
    ):
        raise ValueError
    return dr.format_mac(compact)


def input_schema(
    defaults: dict[str, Any],
    *,
    include_url: bool = True,
    optional_url: bool = False,
) -> vol.Schema:
    """Validate endpoint and configuration URL input with suggested values."""
    mqtt = transport(defaults) == TRANSPORT_MQTT
    port = DEFAULT_MQTT_PORT if mqtt else DEFAULT_PORT
    fields = {
        vol.Required(CONF_TRANSPORT, default=transport(defaults)): transport_selector(),
    }
    if mqtt:
        fields.update(
            {
                vol.Optional(
                    CONF_USERNAME, default=defaults.get(CONF_USERNAME, "")
                ): cv.string,
                vol.Optional(CONF_PASSWORD): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                ),
                vol.Required(
                    CONF_MQTT_TLS, default=defaults.get(CONF_MQTT_TLS, False)
                ): cv.boolean,
                vol.Required(
                    CONF_RECEIVE_TOPIC,
                    default=defaults.get(CONF_RECEIVE_TOPIC, DEFAULT_RECEIVE_TOPIC),
                ): cv.string,
                vol.Required(
                    CONF_SEND_TOPIC,
                    default=defaults.get(CONF_SEND_TOPIC, DEFAULT_SEND_TOPIC),
                ): cv.string,
            }
        )
    else:
        fields[
            vol.Optional(CONF_GATEWAY_MAC, default=defaults.get(CONF_GATEWAY_MAC, ""))
        ] = cv.string
    fields.update(
        {
            vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, "")): vol.All(
                cv.string, vol.Length(min=1)
            ),
            vol.Required(CONF_PORT, default=defaults.get(CONF_PORT, port)): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=MAX_PORT)
            ),
        }
    )
    if include_url:
        marker = vol.Optional if optional_url else vol.Required
        fields[marker(CONF_CONFIG_URL, default=defaults.get(CONF_CONFIG_URL, ""))] = (
            cv.string
        )
    return vol.Schema(fields)


def transport_selector() -> selector.SelectSelector:
    """Offer the supported transports with translated labels."""
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=[TRANSPORT_WAVESHARE, TRANSPORT_MQTT]
            if hasattr(aioampio, "MqttBus")
            else [TRANSPORT_WAVESHARE],
            translation_key="transport",
            mode=selector.SelectSelectorMode.DROPDOWN,
        )
    )


def mqtt_settings(
    user_input: dict[str, Any], defaults: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, str]]:
    """Normalize MQTT settings and retain an omitted stored password."""
    data = {
        CONF_USERNAME: user_input.get(CONF_USERNAME, ""),
        CONF_PASSWORD: user_input.get(CONF_PASSWORD, defaults.get(CONF_PASSWORD, "")),
        CONF_MQTT_TLS: user_input.get(CONF_MQTT_TLS, False),
    }
    errors = {}
    for key, default in (
        (CONF_RECEIVE_TOPIC, DEFAULT_RECEIVE_TOPIC),
        (CONF_SEND_TOPIC, DEFAULT_SEND_TOPIC),
    ):
        try:
            data[key] = aioampio.validate_mqtt_topic(user_input.get(key, default))
        except ValueError:
            errors[key] = "invalid_topic"
    if not errors and data[CONF_RECEIVE_TOPIC] == data[CONF_SEND_TOPIC]:
        errors[CONF_SEND_TOPIC] = "same_topic"
    if data[CONF_PASSWORD] and not data[CONF_USERNAME]:
        errors[CONF_USERNAME] = "username_required"
    return data, errors


class AmpioFlowHandler(ConfigFlow, domain=DOMAIN):
    """Handle manual setup, discovery, and reconfiguration."""

    VERSION = CONFIG_VERSION

    @staticmethod
    @callback
    def async_get_options_flow(_config_entry: ConfigEntry) -> AmpioOptionsFlow:
        """Configure module silence handling separately from the CAN configuration."""
        return AmpioOptionsFlow()

    def __init__(self) -> None:
        """Initialize discovery form defaults."""
        self._discovered: dict[str, Any] = {}
        self._discovery_name = ""
        self._selected_transport = TRANSPORT_WAVESHARE
        self._mqtt_password: str | None = None
        self._configuration_method = "yaml"

    def _panel_setup_enabled(self) -> bool:
        """Keep connection-only onboarding inside the explicit local experiment."""
        return supports_panel() or (
            os.environ.get("AMPIO_EXPERIMENTAL_PANEL") == "1" and writes_enabled()
        )

    async def async_step_setup(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose connection and configuration method before requesting credentials."""
        if not self._panel_setup_enabled():
            return self.async_abort(reason="panel_setup_disabled")
        errors = {}
        if user_input is not None:
            self._configuration_method = user_input["configuration_method"]
            self._selected_transport = user_input[CONF_TRANSPORT]
            available = (
                self._configuration_method != CONFIG_SOURCE_PANEL
                or await self.hass.async_add_executor_job(
                    lambda: (
                        supports_panel()
                        or importlib.util.find_spec("ampio_discovery") is not None
                    )
                )
            )
            if available:
                defaults = dict(self._discovered)
                if self._selected_transport == TRANSPORT_MQTT:
                    defaults[CONF_PORT] = DEFAULT_MQTT_PORT
                return self._show_form("connection", defaults)
            errors["base"] = "panel_unavailable"
        return self.async_show_form(
            step_id="setup",
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_TRANSPORT, default=self._selected_transport
                    ): transport_selector(),
                    vol.Required(
                        "configuration_method", default=CONFIG_SOURCE_PANEL
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[CONFIG_SOURCE_PANEL, "yaml"],
                            translation_key="configuration_method",
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    ),
                }
            ),
        )

    async def async_step_connection(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Validate a fresh connection, optionally starting with zero modules."""
        if not self._panel_setup_enabled():
            return self.async_abort(reason="panel_setup_disabled")
        if user_input is not None:
            return await self._async_submit(user_input, step_id="connection")
        return self._show_form("connection", self._discovered)

    async def download_and_update_config(  # noqa: PLR0911 - Distinct download and parse errors.
        self, url_str: str
    ) -> tuple[dict[str, Any], dict[str, str]]:
        """Download a YAML mapping without blocking the event loop during parsing."""
        try:
            url = URL(url_str)
            if url.scheme not in ("http", "https") or not url.host:
                return {}, {CONF_CONFIG_URL: "invalid_url"}
        except ValueError:
            return {}, {CONF_CONFIG_URL: "invalid_url"}

        try:
            async with async_get_clientsession(self.hass).get(
                url, timeout=10
            ) as response:
                if response.status != HTTPStatus.OK:
                    return {}, {CONF_CONFIG_URL: "cannot_connect"}
                text = await response.text()
        except TimeoutError:
            return {}, {CONF_CONFIG_URL: "timeout"}
        except (aiohttp.ClientError, UnicodeError):
            return {}, {CONF_CONFIG_URL: "cannot_connect"}

        try:
            data = await self.hass.async_add_executor_job(yaml.safe_load, text)
        except yaml.YAMLError:
            return {}, {CONF_CONFIG_URL: "invalid_yaml"}
        if not isinstance(data, dict):
            return {}, {CONF_CONFIG_URL: "invalid_yaml"}
        return data, {}

    async def _async_validate_config(
        self, config: dict[str, Any], data: dict[str, Any]
    ) -> dict[str, str]:
        """Validate through the library and connect without transmitting commands."""
        try:
            runtime_config = library_configuration(config)
        except ValueError:
            return {CONF_CONFIG_URL: "invalid_config"}
        api = AmpioCanBridge(runtime_config, **connection_kwargs(data))
        try:
            try:
                await api.initialize()
            except (ValueError, TypeError, KeyError):
                return {CONF_CONFIG_URL: "invalid_config"}
            async with asyncio.timeout(10):
                await api.start()
                if not await api.wait_connected():
                    return {"base": "cannot_connect"}
        except (TimeoutError, OSError, CanError):
            return {"base": "cannot_connect"}
        except Exception:
            LOGGER.exception("Unexpected error validating the Ampio configuration")
            return {"base": "unknown"}
        finally:
            await api.stop()
        return {}

    async def _async_submit(  # noqa: PLR0911, PLR0912, PLR0915 - Distinct validation and flow outcomes.
        self, user_input: dict[str, Any], *, step_id: str
    ) -> ConfigFlowResult:
        """Validate input and create or update an endpoint without duplicates."""
        selected = transport(user_input)
        if selected != self._selected_transport:
            self._selected_transport = selected
            self._mqtt_password = None
            defaults = {
                CONF_TRANSPORT: selected,
                CONF_HOST: user_input[CONF_HOST],
                CONF_CONFIG_URL: user_input.get(CONF_CONFIG_URL, ""),
            }
            return self._show_form(step_id, defaults)
        host = user_input[CONF_HOST].strip()
        if not host:
            return self._show_form(step_id, user_input, {CONF_HOST: "invalid_host"})
        port = int(user_input[CONF_PORT])
        entry = self._get_reconfigure_entry() if step_id == "reconfigure" else None
        before_revision = entry_revision(entry) if entry is not None else None
        if entry is not None and panel_transactions(self.hass).busy(entry.entry_id):
            return self._show_form(
                step_id, user_input, {"base": "configuration_changed"}
            )
        defaults = entry.data if entry is not None else self._discovered
        try:
            mac = (
                ""
                if selected == TRANSPORT_MQTT
                else normalize_mac(
                    user_input.get(CONF_GATEWAY_MAC, defaults.get(CONF_GATEWAY_MAC, ""))
                )
            )
        except ValueError:
            return self._show_form(
                step_id, user_input, {CONF_GATEWAY_MAC: "invalid_mac"}
            )
        panel_setup = (
            step_id == "connection"
            and self._configuration_method == CONFIG_SOURCE_PANEL
        )
        url_str = "" if panel_setup else user_input.get(CONF_CONFIG_URL, "").strip()
        data = {
            CONF_TRANSPORT: selected,
            CONF_HOST: host,
            CONF_PORT: port,
            CONF_CONFIG_URL: url_str,
            CONF_GATEWAY_MAC: mac,
        }
        if selected == TRANSPORT_MQTT:
            mqtt_defaults = dict(defaults)
            if self._mqtt_password is not None:
                mqtt_defaults[CONF_PASSWORD] = self._mqtt_password
            mqtt_data, errors = mqtt_settings(user_input, mqtt_defaults)
            self._mqtt_password = mqtt_data[CONF_PASSWORD]
            if errors:
                return self._show_form(step_id, user_input, errors)
            data.update(mqtt_data)
        unique_id = endpoint_id(host, port)
        entry_id = entry.entry_id if entry is not None else None
        if self._endpoint_configured(unique_id, entry_id, mac, data):
            return self.async_abort(reason="already_configured")

        keep_local = bool(
            entry is not None
            and entry.data.get(CONF_CONFIG_SOURCE) == CONFIG_SOURCE_PANEL
            and (not url_str or entry.data.get(CONF_CONFIG_URL) == url_str)
        )
        if panel_setup:
            config, errors = {"devices": []}, {}
            data[CONF_CONFIG_SOURCE] = CONFIG_SOURCE_PANEL
            data[CONF_PANEL_SETUP_ID] = self.flow_id
        elif keep_local:
            config, errors = entry.data[CONF_CONFIG], {}
        else:
            config, errors = await self.download_and_update_config(url_str)
        if not errors:
            errors = await self._async_validate_config(config, data)
        if entry is not None and (
            panel_transactions(self.hass).busy(entry.entry_id)
            or entry_revision(entry) != before_revision
        ):
            return self._show_form(
                step_id, user_input, {"base": "configuration_changed"}
            )
        if not errors:
            if self._endpoint_configured(unique_id, entry_id, mac, data):
                return self.async_abort(reason="already_configured")
            data[CONF_CONFIG] = config
            if entry is not None:
                old_host = entry.data[CONF_HOST]
                old_port = int(entry.data[CONF_PORT])
                automatic_titles = {
                    entry.unique_id,
                    f"{old_host}:{old_port}",
                    describe_can_connection(old_host, old_port),
                    connection_description(dict(entry.data)),
                }
                title = (
                    connection_description(data)
                    if entry.title in automatic_titles
                    else entry.title
                )
                update = (
                    self.async_update_and_abort
                    if entry.update_listeners
                    else self.async_update_reload_and_abort
                )
                retained = {
                    key: value
                    for key, value in entry.data.items()
                    if key
                    not in (
                        CONF_USERNAME,
                        CONF_PASSWORD,
                        CONF_MQTT_TLS,
                        CONF_RECEIVE_TOPIC,
                        CONF_SEND_TOPIC,
                    )
                }
                if not keep_local:
                    retained.pop(CONF_CONFIG_SOURCE, None)
                    retained.pop(CONF_PANEL_TRANSACTION, None)
                return update(
                    entry,
                    unique_id=gateway_id(mac, port),
                    title=title,
                    data={**retained, **data},
                    reason="reconfigure_successful",
                )
            await self.async_set_unique_id(gateway_id(mac, port))
            if self._endpoint_configured(unique_id, mac=mac, data=data):
                return self.async_abort(reason="already_configured")
            return self.async_create_entry(
                title=connection_description(data),
                data=data,
                options={CONF_PANEL_ENABLED: True, CONF_PANEL_WRITE: True}
                if panel_setup
                else {},
                description="panel_setup" if panel_setup else None,
                description_placeholders={
                    "panel_url": f"/{PANEL_PATH}?{urlencode({'setup': self.flow_id})}"
                }
                if panel_setup
                else None,
            )
        return self._show_form(step_id, user_input, errors)

    def _endpoint_configured(
        self,
        unique_id: str,
        entry_id: str | None = None,
        mac: str = "",
        data: dict[str, Any] | None = None,
    ) -> bool:
        """Match both current and legacy endpoint identities."""
        return any(
            existing.entry_id != entry_id
            and transport(dict(existing.data)) == transport(data or {})
            and (
                transport(data or {}) != TRANSPORT_MQTT
                or existing.data.get(CONF_RECEIVE_TOPIC, DEFAULT_RECEIVE_TOPIC)
                == (data or {}).get(CONF_RECEIVE_TOPIC, DEFAULT_RECEIVE_TOPIC)
            )
            and (
                (
                    existing.data.get(CONF_HOST) is not None
                    and endpoint_id(
                        existing.data[CONF_HOST], int(existing.data[CONF_PORT])
                    )
                    == unique_id
                )
                or (
                    mac
                    and existing.unique_id
                    == gateway_id(mac, int(unique_id.rsplit(":", 1)[1]))
                )
            )
            for existing in self._async_current_entries()
        )

    def _show_form(
        self,
        step_id: str,
        defaults: dict[str, Any],
        errors: dict[str, str] | None = None,
    ) -> ConfigFlowResult:
        """Show input while retaining values after a download error."""
        panel_managed = defaults.get(CONF_CONFIG_SOURCE) == CONFIG_SOURCE_PANEL or (
            step_id == "reconfigure"
            and self._get_reconfigure_entry().data.get(CONF_CONFIG_SOURCE)
            == CONFIG_SOURCE_PANEL
        )
        return self.async_show_form(
            step_id=step_id,
            data_schema=input_schema(
                {**defaults, CONF_TRANSPORT: self._selected_transport},
                include_url=not (
                    step_id == "connection"
                    and self._configuration_method == CONFIG_SOURCE_PANEL
                ),
                optional_url=panel_managed,
            ),
            errors=errors or {},
            description_placeholders={"name": self._discovery_name},
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle manual setup."""
        if (
            user_input is None
            and os.environ.get("AMPIO_EXPERIMENTAL_PANEL") == "1"
            and writes_enabled()
        ):
            self._selected_transport = (
                TRANSPORT_MQTT if hasattr(aioampio, "MqttBus") else TRANSPORT_WAVESHARE
            )
            return await self.async_step_setup()
        if user_input is not None:
            if CONF_HOST not in user_input:
                self._selected_transport = user_input[CONF_TRANSPORT]
                if user_input.get("configuration_method") == CONFIG_SOURCE_PANEL:
                    return await self.async_step_setup(user_input)
                return self._show_form("user", {})
            return await self._async_submit(user_input, step_id="user")
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_TRANSPORT, default=TRANSPORT_WAVESHARE
                    ): transport_selector(),
                    **(
                        {
                            vol.Optional(
                                "configuration_method", default="yaml"
                            ): selector.SelectSelector(
                                selector.SelectSelectorConfig(
                                    options=["yaml", CONFIG_SOURCE_PANEL],
                                    translation_key="configuration_method",
                                    mode=selector.SelectSelectorMode.DROPDOWN,
                                )
                            )
                        }
                        if supports_panel()
                        else {}
                    ),
                }
            ),
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Reconfigure an existing entry without changing its registry identity."""
        entry_id = self.context.get("entry_id")
        entry = self.hass.config_entries.async_get_entry(entry_id) if entry_id else None
        if entry is None:
            return self.async_abort(reason="missing_entry")
        if user_input is not None:
            return await self._async_submit(user_input, step_id="reconfigure")
        self._selected_transport = transport(dict(entry.data))
        return self._show_form("reconfigure", dict(entry.data))

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        """Offer a discovered CAN bridge and require a configuration URL."""
        if (
            discovery_info.type != "_can-server._tcp.local."
            or not discovery_info.name.casefold().startswith("can")
        ):
            return self.async_abort(reason="not_can_bridge")
        host = discovery_info.host
        port = discovery_info.port
        if not host or port is None or not 1 <= port <= MAX_PORT:
            return self.async_abort(reason="invalid_discovery")
        unique_id = endpoint_id(host, port)
        # Deduplicate pending discovery; never persist an address as hardware ID.
        await self.async_set_unique_id(unique_id)
        if self._endpoint_configured(unique_id):
            return self.async_abort(reason="already_configured")
        self._discovered = {CONF_HOST: host, CONF_PORT: port}
        try:
            mac = normalize_mac(discovery_info.properties.get("mac", ""))
        except (ValueError, AttributeError):
            mac = ""
        if mac:
            self._discovered[CONF_GATEWAY_MAC] = mac
            await self.async_set_unique_id(gateway_id(mac, port))
            if entry := next(
                (
                    entry
                    for entry in self._async_current_entries()
                    if transport(dict(entry.data)) == TRANSPORT_WAVESHARE
                    and entry.unique_id == gateway_id(mac, port)
                ),
                None,
            ):
                self._update_gateway_address(entry, host)
                return self.async_abort(reason="already_configured")
        self._discovery_name = discovery_info.name.removesuffix(
            "._can-server._tcp.local."
        )
        self.context["title_placeholders"] = {"name": self._discovery_name}
        if os.environ.get("AMPIO_EXPERIMENTAL_PANEL") == "1" and writes_enabled():
            return await self.async_step_setup()
        return await self.async_step_discovery_confirm()

    async def async_step_dhcp(
        self, discovery_info: DhcpServiceInfo
    ) -> ConfigFlowResult:
        """Update registered gateways from a MAC supplied by HA's discovery layer."""
        try:
            mac = normalize_mac(discovery_info.macaddress)
        except ValueError:
            return self.async_abort(reason="invalid_discovery")
        for entry in self._async_current_entries():
            if (
                transport(dict(entry.data)) != TRANSPORT_WAVESHARE
                or not mac
                or entry.data.get(CONF_GATEWAY_MAC) != mac
            ):
                continue
            self._update_gateway_address(entry, discovery_info.ip)
        return self.async_abort(reason="already_configured")

    @callback
    def _update_gateway_address(self, entry: ConfigEntry, host: str) -> None:
        """Retain identity and custom titles when discovery reports a new address."""
        old_host = entry.data[CONF_HOST]
        port = entry.data[CONF_PORT]
        title = (
            describe_can_connection(host, port)
            if entry.title
            in {f"{old_host}:{port}", describe_can_connection(old_host, port)}
            else entry.title
        )
        self.hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_HOST: host}, title=title
        )

    async def async_step_discovery_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm discovery and collect the configuration URL."""
        if user_input is not None:
            return await self._async_submit(user_input, step_id="discovery_confirm")
        return self._show_form("discovery_confirm", self._discovered)


def _monitoring_options(
    entry: ConfigEntry, user_input: dict[str, Any]
) -> dict[str, Any]:
    """Validate integer timeout values and normalize configured CAN identifiers."""

    def timeout(value: Any) -> int:
        result = vol.All(vol.Coerce(float), vol.Range(min=0, max=86400))(value)
        if not result.is_integer():
            raise ValueError
        return int(result)

    known_ids = {
        device["can_id"]
        for device in entry.data.get(CONF_CONFIG, {}).get("devices", [])
    }
    overrides = {}
    for key, value in user_input.get(CONF_MODULE_TIMEOUTS, {}).items():
        can_id = int(key, 16)
        normalized = f"{can_id:08x}"
        if can_id not in known_ids or normalized in overrides:
            raise ValueError
        overrides[normalized] = timeout(value)
    return {
        **entry.options,
        CONF_MODULE_TIMEOUT: timeout(user_input[CONF_MODULE_TIMEOUT]),
        CONF_MODULE_TIMEOUTS: overrides,
    }


class AmpioOptionsFlow(OptionsFlow):
    """Configure passive module monitoring without changing library configuration."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Set the global silence timeout and optional per-module overrides."""
        runtime = getattr(self.config_entry, "runtime_data", None)
        if runtime is not None and runtime.traffic is None:
            return self.async_abort(reason="traffic_not_supported")
        errors = {}
        if user_input is not None and panel_transactions(self.hass).busy(
            self.config_entry.entry_id
        ):
            return self.async_abort(reason="configuration_busy")
        if user_input is not None:
            try:
                options = _monitoring_options(self.config_entry, user_input)
            except (ValueError, TypeError, AttributeError, vol.Invalid):
                errors["base"] = "invalid_module_timeout"
            else:
                if supports_panel():
                    enabled = user_input.get(
                        CONF_PANEL_ENABLED,
                        self.config_entry.options.get(CONF_PANEL_ENABLED, False),
                    )
                    writable = user_input.get(
                        CONF_PANEL_WRITE,
                        self.config_entry.options.get(CONF_PANEL_WRITE, False),
                    )
                    if writable and not enabled:
                        errors["base"] = "panel_required"
                    else:
                        options.update(
                            {
                                key: value
                                for key, value in (
                                    (CONF_PANEL_ENABLED, enabled),
                                    (CONF_PANEL_WRITE, writable),
                                )
                                if key in user_input or key in self.config_entry.options
                            }
                        )
                if not errors:
                    return self.async_create_entry(title="", data=options)
        defaults = user_input if user_input is not None else self.config_entry.options
        return self.async_show_form(
            step_id="init",
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_MODULE_TIMEOUT,
                        default=defaults.get(
                            CONF_MODULE_TIMEOUT, DEFAULT_MODULE_TIMEOUT
                        ),
                    ): selector.NumberSelector(
                        selector.NumberSelectorConfig(
                            min=0,
                            max=86400,
                            step=1,
                            mode=selector.NumberSelectorMode.BOX,
                            unit_of_measurement="s",
                        )
                    ),
                    vol.Optional(
                        CONF_MODULE_TIMEOUTS,
                        default=defaults.get(CONF_MODULE_TIMEOUTS, {}),
                    ): selector.ObjectSelector(),
                    **(
                        {
                            vol.Optional(
                                CONF_PANEL_ENABLED,
                                default=defaults.get(CONF_PANEL_ENABLED, False),
                            ): cv.boolean,
                            vol.Optional(
                                CONF_PANEL_WRITE,
                                default=defaults.get(CONF_PANEL_WRITE, False),
                            ): cv.boolean,
                        }
                        if supports_panel()
                        else {}
                    ),
                }
            ),
        )
