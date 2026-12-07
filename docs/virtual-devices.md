# Virtual Ampio devices — experimental

This feature maps existing Home Assistant entities to a separate virtual Ampio
CAN address. Configuration belongs to the integration panel; an external YAML
file is not required. YAML export/import remains an optional backup mechanism.

Available starting with hacs-ampio **0.14.0b6**, requiring Home Assistant
**2026.12.0** and aioampio **2.12.0** (installed automatically). Devices start
disabled. Physical LCD rendering and incoming control remain experimental;
verify each mapping on your installation before relying on it in automations.

## Configure in Home Assistant

1. Open **Ampio → Urządzenia wirtualne → Dodaj urządzenie**.
2. Set its name and an unused address in `0x11001000–0x11001FFF`, the range
   proposed by the inspected Designer's virtual-device wizard.
3. Add channels and choose their existing HA source entities:

   | Channel | HA source | Native representation | Optional incoming control |
   | --- | --- | --- | --- |
   | Temperature | `sensor`, `input_number` with a temperature unit | FE06/FE07, Celsius, 0.1 °C | No |
   | Binary sensor | `binary_sensor`, `input_boolean` | FE0F input bits | No |
   | Light | `light` | FE0F output bits | ON/OFF/toggle |
   | Switch | `switch`, `input_boolean` | FE0F output bits | ON/OFF/toggle |

   For a real temperature measurement, select its existing HA `sensor` with
   `device_class: temperature` and a temperature unit. An `input_number` with
   a temperature unit can serve as an adjustable test source. The channel
   type selects the Ampio representation; it does not create another HA entity
   or change the source entity's domain or device class.

4. Enable **Publikuj w Ampio**. For a controllable light/switch, separately
   select **Sterowanie**. Newly created devices start disabled.
5. Select **Sprawdź konfigurację**, inspect the individual device/channel
   changes, and confirm **Zastosuj w HA**. This reloads the integration and
   starts the explicitly enabled producers.

One address can contain several channel types. Inputs, outputs and temperatures
have separate numbering; lights and switches share output numbers. Limits are
24 inputs, 24 outputs and six temperatures. Removing a channel compacts numbering
within its type; review the resulting channel-number changes and update any
Designer bindings before using the changed mapping.

## Configure the consumer in Ampio

Add the same virtual CAN address and capabilities in Ampio Designer. The
**Konfiguracja w Ampio Designer** section of each card shows the address and
channel counts. Registration of the Designer/server profile is a separate
operation; this version does not write the server's administration topics.
The inspected wizard allows only one temperature in its temperature-count
control; use separate virtual devices for temperatures when configuring through
that wizard. The library's multi-channel encoding is covered offline, but its
registration and use with more than one temperature still need acceptance.

For M-DOT15LCD, choose that address and temperature channel as the display source
in Designer. Publishing a measurement does not automatically configure an LCD.
Virtual devices do not host native module rules. Triggering from virtual states
and controlling a virtual output are separate operations.

References:

- [Ampio virtual-device guide](https://help.ampio.com/en/installer-tutorials/virtual-devices/)
- [Inspected official Designer bundle](https://designer.ampio.com/assets/App-0_t3yqlJ.js)
  (December 6, 2026; SHA256
  `a548d0d3874a21fba8ec1a424ff7eb5cbb9bfcb1cfb408d9cc3136fa3fe956ad`).

## Runtime behavior

- Emit changed values after coalescing rapid source updates, plus a periodic
  current-state refresh (default 60 seconds). Reconnect reads current HA state
  instead of replaying old snapshots or commands.
- Convert supported HA temperature units to Celsius before native encoding.
  Invalid, unknown or unavailable readings are not replaced with zero. Binary
  values share one frame, so an unavailable mapped binary channel pauses that
  frame; independent temperature frames can still be published.
- Incoming ON/OFF/toggle requests call the mapped HA service only for explicitly
  writable outputs. Publish confirmation only when HA reports the actual state.
  Brightness, RGB/CCT, timed actions, flag commands and arbitrary raw commands
  are not exposed as supported controls in this first version.
- Bound command queues and F22 reassembly; reject bad checksums, missing or
  out-of-order fragments, unknown destinations and masks touching read-only
  channels. Clear pending fragments on disconnect and commands on reconnect.
- Reject duplicate addresses, ambiguous writable mappings and sources owned by
  this integration. Unload removes producers, timers and command subscriptions.

## Hardware acceptance

Automated tests use real HA state handling and library controllers with virtual
CAN or captured final sends. They do not prove physical execution by Ampio.

Before relying on the feature, verify one temperature on M-DOT15LCD, binary feedback, incoming
ON/OFF and toggle from the installed Designer/server, actual HA device feedback,
unavailability, reconnect, reload, and removal. Check that the selected CAN ID
does not already belong to another producer. Keep dimming/color and multi-channel
temperature registration outside the supported hardware claims until tested.

## Local test instance from this implementation session

Home Assistant 2026.12.0 runs at <http://localhost:8133/ampio-configuration> with
the local feature library. Its MQTT peer listens only on `127.0.0.1:19533` and
has no connection to physical Ampio equipment. The source-entity dashboard is
at <http://localhost:8133/virtual-lab/virtual>.

Open **Urządzenia wirtualne** to edit the seeded disabled device. Change the
temperature or source light/switch on the test dashboard, enable publishing
through the reviewed save, then use **Odśwież stan** to inspect publication
status. Enable control individually when testing incoming ON/OFF/toggle.

The loopback browser acceptance exercised browser-draft persistence, reviewed
HA saves, FE06/FE0F MQTT records, incoming light and switch requests, toggle,
actual state feedback, source changes, page reload and producer cleanup. It
finished with no browser or websocket errors and left publishing/control
disabled. Desktop and 430-pixel mobile screenshots were inspected; the page
does not overflow horizontally, and the channel table scrolls within its card.

Temporary artifacts are in `/tmp/ampio-virtual-devices-20261206/`: the acceptance
report, captured frames, screenshots, fake peer and isolated HA configuration.
Access details are stored separately in the private `login.json` file there.
