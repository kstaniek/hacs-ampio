# Ampio for Home Assistant

Connect your Ampio installation to Home Assistant, then use its lights, sensors,
heating, blinds, switches, alarm zones, and panel buttons in dashboards and
automations. Connect directly to **Ampio Server using MQTT**, or through an
optional **Waveshare TCP CAN gateway**.

**Current beta: 0.14.0b4. Requires Home Assistant 2026.12.0 or newer.**
The beta adds a visual configuration panel and changes button event names.
Back up Home Assistant before upgrading. Keep the backup until you have tested
your modules and automations.

## Before you start

You need administrator access to Home Assistant and **one** connection method:

| Connection | What you need | Default settings |
| --- | --- | --- |
| Ampio Server MQTT | Broker address, port, and credentials with access to the native hardware topics | Port `1883`, receive `hw/in`, send `hw/out` |
| Waveshare TCP | Gateway address and TCP port | Port `20001` |

For MQTT, the account must be able to read the receive topic and write to the
send topic. Ampio object/API topics alone are insufficient. Enable TLS and use
the broker's TLS port, commonly `8883`, if required by your server.
A Waveshare gateway and Home Assistant's separate MQTT integration are not
required for the MQTT connection. Home Assistant installs the required
`aioampio` library automatically; no separate discovery application is needed.

## Install with the Home Assistant Marketplace

Home Assistant includes the **Marketplace** under **Settings > Marketplace**.
It replaced the separately installed HACS in HA 2026.11. Existing HACS
installations migrate automatically; do not install HACS for this beta.
See [the HA migration announcement](https://www.home-assistant.io/blog/2026/11/04/release-202611/#thank-you-hacs).

1. Open **Settings > Marketplace** as an administrator and accept its first-use notice.
2. Select **Add from link** and enter `https://github.com/kstaniek/hacs-ampio`.
3. Connect GitHub when prompted, then add and open the repository.
4. Install Ampio. If already installed, follow the beta-update steps below.
5. Continue to Ampio setup when it opens, or use **Settings > Devices & services > Add integration > Ampio**. Restart first if HA requests it.

These steps follow the [official Marketplace installation guide](https://www.home-assistant.io/integrations/marketplace/#custom-repositories).
The repository keeps its historical `hacs-ampio` name; you manage it in Marketplace.

### Select the beta

Stable releases are offered by default. To receive this beta:

1. Open **Settings > Devices & services > Marketplace** and select the Ampio repository device.
2. Enable its disabled **Pre-release** entity, then turn on the switch.
3. On the repository page, use **⋮ > Install another version** and select **0.14.0b4** if it is not already offered.
4. Install it, then **restart Home Assistant** after updating an existing installation.

See [Marketplace version selection](https://www.home-assistant.io/integrations/marketplace/#installing-another-version)
and [pre-release updates](https://contributors.home-assistant.io/marketplace/guides/releases/#pre-releases).

## First setup

1. Add **Ampio** under **Settings > Devices & services** if its setup is not already open.
2. Select **Ampio MQTT** or **Waveshare TCP**.
3. Choose how to configure modules:
   - **Ampio panel (no YAML)**: start empty and configure modules visually.
   - **YAML import**: supply the HTTP(S) URL of an existing Ampio configuration.
4. For the panel workflow, accept the beta panel and reviewed-save options.
5. Enter the connection settings from the table above and complete setup.

The connection check does not switch lights or operate other devices. If it
fails, check the address, port, credentials, TLS setting, and MQTT topic access.

### Configure modules in the panel

1. Open the **Ampio** panel from the setup link or the Home Assistant sidebar.
2. Select **Discover modules**, wait for results, and add the modules you want to the draft.
3. Select a module and choose the functions to expose in Home Assistant. Set names,
   areas, and device classes. Use the HA icon checkbox to enable or exclude each entity.
4. Open the settings icon for button gesture timing, heating temperature limits,
   or an optional Satel motion event.
5. Save the draft, check the configuration, review the changes, and **Apply in HA**.

A browser draft is not applied until you confirm the review. The panel configures
Home Assistant's representation of modules; it does not program Ampio's native
logic. Some module revisions have limited editors, especially older M-DOT-15
lighting and buzzer functions. Keep unsupported imported mappings until their
hardware commands have been verified.

Use Home Assistant's floor and area settings to organize rooms, then select those
areas in the panel. An entity inherits its module's area unless you choose its
own area. The panel shows each module's CAN ID, PCB, and protocol for identification.

### Receive and send native Ampio events

Open **Zdarzenia Ampio** in the panel. Add an event number and name, then enable
reception, a send button, or both. Review and apply the configuration in HA.
The `ampio.send_event` action can also send a number with an optional value.
To monitor incoming events, listen for `ampio_native_event` under
**Developer tools > Events**.

Classic event transmission and Designer-to-HA valued reception were confirmed
with a real Ampio installation. Ampio 2.0 value-dependent module behavior remains
experimental. Older rules may treat event 290 as event 34; the panel warns about
such number aliases. See [native event setup and examples](docs/native-events.md).

### Import and back up configuration

An external YAML file is optional with the panel. Use **Backup and YAML file**
to import a local file or download the active configuration. Review an import
before applying it. **Configuration history** lets you compare, download, or
restore earlier configurations. Keep a downloaded YAML copy as a portable backup;
it does not contain connection credentials.

For existing URL-based configuration, use its raw file URL, not a GitHub file
viewer page. Example configurations are in
[kstaniek/ampio-config](https://github.com/kstaniek/ampio-config).

## Upgrade an existing Ampio installation

1. Back up Home Assistant and upgrade it to **2026.12.0 or newer**.
2. Install **0.14.0b4** through Marketplace and restart Home Assistant.
3. Keep the existing Ampio integration entry. In its options, enable the beta panel
   and reviewed saves if you want to edit configuration there.
4. Check module availability, entity areas, and the functions you use.
5. Update automation event filters: **`press` → `press_start`** and
   **`release` → `press_end`**. Local **`long_press`** and **`double_press`** remain.

The native HA `button.pressed` trigger fires once on release. To react immediately
on depression, use `event.received` with `event_type: press_start`.
Satel motion binary sensors remain; an additional detection event is optional.

To change connection settings, use **Ampio > Reconfigure**. When leaving a
URL-managed configuration in place, use Reconfigure to fetch its updated YAML;
a restart alone uses the cached configuration.

## Manual installation

1. Download **ampio.zip** from the [0.14.0b4 release](https://github.com/kstaniek/hacs-ampio/releases/tag/0.14.0b4).
2. Extract its contents into `<HA configuration>/custom_components/ampio/`.
   The result must contain `custom_components/ampio/manifest.json`, not an extra nested directory.
3. Restart Home Assistant, then add **Ampio** under **Settings > Devices & services**.

If replacing an existing installation manually, replace the integration directory
as a whole so removed files do not remain. Manual installs need manual updates.

## Help and documentation

- [Advanced controls, YAML examples, and diagnostics](docs/advanced-usage.md)
- [RDN and legacy METEO development profiles](docs/rdn-meteo-support.md)
- [Configuration panel details and limitations](docs/panel-prototype.md)
- [Changes in this release](CHANGELOG.md)
- [Development and testing](TESTING.md)
- [Report an issue](https://github.com/kstaniek/hacs-ampio/issues)

When reporting a problem, include your HA/integration versions, connection type,
module model, CAN ID, PCB/protocol, and relevant logs. Remove credentials first.

## License

[Apache-2.0](LICENSE).
