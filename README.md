# Ampio for Home Assistant

Connect your Ampio installation to Home Assistant, then use its lights, sensors,
heating, blinds, switches, alarm zones, and panel buttons in dashboards and
automations. Connect directly to **Ampio Server using MQTT**, or through an
optional **Waveshare TCP CAN gateway**.

**Current beta: 0.14.0b6. Requires Home Assistant 2026.12.0 or newer.**
The beta adds a visual configuration panel, experimental virtual devices, and
changes button event names.
Back up Home Assistant before upgrading. Keep the backup until you have tested
your modules and automations.

## Supported Ampio modules

The integration currently supports the following module models. Available
functions depend on the module's PCB, firmware and configured CAN broadcasts.
The profile column describes the visual panel's dedicated editors; existing
YAML mappings may expose additional supported functions on other revisions.

| Module | Functions available in Home Assistant | Visual panel profile / limits |
| --- | --- | --- |
| **M-REL-8s** (`MREL8S`) | Relay outputs as lights or switches, feedback and native light groups | Output editor for PCB **5 and 7** |
| **M-DIM** (`MDIM`) | Dimmable lights and output feedback | Output editor for PCB **2** |
| **M-LED** (`MLED`) | Dimmable lights, feedback and native light groups | Output editor for PCB **3 and 8** |
| **M-INOC-4p** (`MINOC4P`) | Outputs as lights or switches, dimming where supported, and binary inputs | Output editor for PCB **2** |
| **M-RGBW** (`MRGBW`) | RGBW lighting with separate red, green, blue and white channels | RGBW editor for PCB **6** |
| **M-ROL-4s** (`MROL4S`) | Shutters/blinds, position and supported tilt feedback, valve mappings and wired inputs | Motor editor for PCB **2 and 3**; wired inputs can be binary sensors or button events |
| **M-RT** (`MRT16S`) | Heating zones, current/target temperatures and heating status | Zone editor; control availability depends on the supported revision |
| **M-SENS** (`MSENS`) | Environmental measurements supported by the installed version | Includes older modules with only temperature, humidity and relative pressure |
| **M-DOT-2, M-DOT-4, M-DOT-6, M-DOT-9 and M-DOT-15** | Physical button events and configurable gestures; lighting, status LEDs and buzzers where supported | Older **M-DOT-15** revisions support inputs, while new lighting/status/buzzer configuration remains limited |
| **M-SERV-s** (`MSERVS`) | Inputs, configured outputs, measurements and flags | Functions are grouped by type; new proposals depend on the available profile and discovery data |
| **M-COM** (`MCOM`, Satel integration) | Binary inputs, alarm zones, last-command status and optional motion events | Separate input/zone configuration and selectable binary-sensor device classes |
| **M-RDN-5** (`MRDN5`) | Five CAN-bus voltages, two supply voltages, bus/supply statuses and supply alarms | Read-only telemetry profile for PCB **2**, with **0.1 V** display precision |
| **M-METEO** (`MMETEO`, legacy station) | Temperature, illuminance, wind speed and rain indication | Read-only weather profile for PCB **1**; see the [METEO acceptance notes](docs/rdn-meteo-support.md) |

Binary flags can be exposed as sensors or switches on modules that provide them.
Native Ampio events are installation-wide and are configured separately from
individual modules. A model appearing in discovery does not by itself mean that
all of its functions or hardware revisions are supported.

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
3. On the repository page, use **⋮ > Install another version** and select **0.14.0b6** if it is not already offered.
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

### Share HA entities with Ampio — experimental

Open **Urządzenia wirtualne** in the Ampio panel. Add a device with an unused
virtual CAN ID, then select existing HA temperature sensors, binary sensors,
lights or switches as its channels. Enable **Publikuj w Ampio**, review the
changes and apply them. Enable **Sterowanie** separately for any light/switch
that Ampio should be allowed to turn on, turn off or toggle.

Register the same address and channel counts in Ampio Designer. To display a
temperature on M-DOT15LCD, choose that address and channel in its LCD settings.
Physical LCD and incoming-control acceptance are still pending; see
[virtual-device setup, supported controls and testing limits](docs/virtual-devices.md).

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
2. Install **0.14.0b6** through Marketplace and restart Home Assistant.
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

1. Download **ampio.zip** from the [0.14.0b6 release](https://github.com/kstaniek/hacs-ampio/releases/tag/0.14.0b6).
2. Extract its contents into `<HA configuration>/custom_components/ampio/`.
   The result must contain `custom_components/ampio/manifest.json`, not an extra nested directory.
3. Restart Home Assistant, then add **Ampio** under **Settings > Devices & services**.

If replacing an existing installation manually, replace the integration directory
as a whole so removed files do not remain. Manual installs need manual updates.

## Help and documentation

- [Advanced controls, YAML examples, and diagnostics](docs/advanced-usage.md)
- [RDN and legacy METEO development profiles](docs/rdn-meteo-support.md)
- [Configuration panel details and limitations](docs/panel-prototype.md)
- [Virtual devices: share HA state with Ampio](docs/virtual-devices.md)
- [Changes in this release](CHANGELOG.md)
- [Development and testing](TESTING.md)
- [Report an issue](https://github.com/kstaniek/hacs-ampio/issues)

When reporting a problem, include your HA/integration versions, connection type,
module model, CAN ID, PCB/protocol, and relevant logs. Remove credentials first.

## License

[Apache-2.0](LICENSE).
