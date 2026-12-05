"""Constants for the Ampio integration."""

DOMAIN = "ampio"
CONF_CONFIG = "ampio_config"
CONF_CONFIG_URL = "config_url"
CONF_CONFIG_SOURCE = "configuration_source"
CONF_PANEL_TRANSACTION = "panel_transaction"
CONF_PANEL_SETUP_ID = "panel_setup_id"
CONF_PANEL_ENABLED = "configuration_panel"
CONF_PANEL_WRITE = "configuration_panel_write"
CONF_LOCATION_BINDINGS = "location_bindings"
CONFIG_SOURCE_PANEL = "panel"
PANEL_PATH = "ampio-configuration"
CONF_GATEWAY_MAC = "gateway_mac"
CONF_ENTITY_NAMES_MIGRATED = "entity_names_migrated"
CONF_ENTITY_NAMES_VERSION = "entity_names_version"
CONF_MEMBER_VISIBILITY_DEFAULTS = "member_visibility_defaults"
ENTITY_NAMES_VERSION = 2
DEFAULT_PORT = 20001
DEFAULT_CAN_INTERFACE = "waveshare"
DEFAULT_CAN_CHANNEL = "can0"
CONF_TRANSPORT = "transport"
TRANSPORT_WAVESHARE = "waveshare"
TRANSPORT_MQTT = "mqtt"
MQTT_INTERFACE = "ampio_mqtt"
CONF_MQTT_TLS = "mqtt_tls"
CONF_RECEIVE_TOPIC = "receive_topic"
CONF_SEND_TOPIC = "send_topic"
DEFAULT_MQTT_PORT = 1883
DEFAULT_RECEIVE_TOPIC = "hw/in"
DEFAULT_SEND_TOPIC = "hw/out"

CONFIG_VERSION = 3
MAX_PORT = 65535

CONF_MODULE_TIMEOUT = "module_timeout"
CONF_MODULE_TIMEOUTS = "module_timeouts"
DEFAULT_MODULE_TIMEOUT = 60
