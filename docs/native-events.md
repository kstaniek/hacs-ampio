# Native Ampio events

Available in **hacs-ampio 0.14.0b4** with **aioampio 2.11.0**.
Home Assistant 2026.12 or newer is required. The user confirmed classic event 34 on physical panels on
2026-12-05. On the same date, the user confirmed receipt in HA of an event sent
from Designer through the real Ampio server: number 34, value 1, protocol
`valued`. Valued transmission remains experimental until a compatible module's
value-dependent reaction is confirmed.

Native Ampio events are installation-wide broadcasts identified by a number.
They are separate from physical panel-button gestures and Satel motion events.
Classic events are pulses. Ampio 2.0 events carry an additional value and require
compatible firmware in the modules using them.

## Configure named events

1. Open the Ampio configuration panel and select **Zdarzenia Ampio** above the
   module list.
2. Add a definition, enter its number (0–65535), and give it a recognizable name.
3. Choose **Klasyczne · impuls** or **Ampio 2.0 · eksperymentalne**.
4. For Ampio 2.0, set the value to send (0–255). Zero is valid.
5. Independently enable **Odbiór w HA** and **Wysyłanie w HA**. Optionally select
   an area.
6. Check the configuration, review the changes, and apply them in HA.

Reception creates an `event` entity with event type `received`. It matches the
configured number and format, from any CAN sender. For valued events it reports
**every received value**, not just the value configured for sending. Each real
occurrence updates its timestamp, including repeated identical payloads.

Sending creates a `button` entity. Pressing it sends one event with the configured
number and, for Ampio 2.0, the configured value. Editing or applying configuration
never sends an event. Both entities have stable, independent identities and
exposure settings. Manual HA entity disables are preserved. Definitions and
locations are included in YAML backups and configuration history.

The panel defines HA entities; it does not create rules in Ampio Designer or
program receiving modules. Event numbers and meanings must agree with your Ampio
installation. Multiple names may intentionally refer to the same event number.

## Legacy number matching

Classic and valued events share the same FE2B event-number space. Some stored
conditions compare only the low byte of the number and do not test the value.
For example, classic 34 encodes as `FE 2B 22 00`, while valued 290 with value 128
encodes as `FE 2B 22 01 80`. Both satisfy a condition that compares only byte 2
against `22`. This does not mean that HA transmitted number 34 twice.

The user observed this exact collision when both panel definitions activated the
existing buzzer action. The previously decoded Panel Salon rule 28 also matches
only that low byte; see the discovery research's `event-condition-decoding.md`.
The original demo number 290 was therefore a poor choice alongside event 34.
Its buzzer reaction does not validate Ampio 2.0 value support.

The panel now warns for numbers above 255, showing their possible low-byte alias
and matching configured names. It does not claim that every rule is eight-bit or
that an unlisted alias is unused in the installation. Keep user-owned numbers
unchanged until the actual Ampio rules have been checked. The examples below
illustrate encoding and require an appropriate, unused test number before use.

## Send from an automation or script

Use the action `ampio.send_event`. Omit `value` for a classic event:

```yaml
action: ampio.send_event
data:
  event_number: 34
```

Include `value` to send an Ampio 2.0 event:

```yaml
action: ampio.send_event
data:
  event_number: 290
  value: 128
```

Select **Ampio connection** (`entry_id`) when multiple connections are loaded.
An unloaded or ambiguous connection produces an error. A failed send is reported
as an error and is not queued for replay after reconnecting.

The advanced `source_can_id` field accepts a decimal 29-bit sender ID. The default
is `251658240` (`0x0F000000`), the library's existing controller ID. Changing this
field does not allocate or discover a hardware MAC. Vendor server firmware uses
its local hardware MAC for native events; acceptance must verify that the chosen
controller ID is accepted by the gateway and receiving module. Do not copy the
vendor's internal `0xFFFFFFFF` local-MAC sentinel into a CAN ID field.

## Receive without named entities

Every received native frame produces a HA bus event named `ampio_native_event`,
including event numbers without a configured named receiver. Its data contains:

| Field | Meaning |
| --- | --- |
| `entry_id` | Receiving Ampio connection |
| `event_number` | Unsigned 16-bit event number |
| `value` | `null` for a classic pulse; 0–255 for Ampio 2.0 |
| `protocol` | `classic` or `valued` |
| `source_can_id` | Numeric CAN sender ID |
| `source_can_id_hex` | The same ID as `0x…` |
| `sequence` | Occurrence counter for this library instance |
| `received_at` | UTC receipt time |

For example, match a classic event using an event-bus trigger:

```yaml
triggers:
  - trigger: event
    event_type: ampio_native_event
    event_data:
      event_number: 34
      protocol: classic
actions: []
```

Add `entry_id` to distinguish installations. A sequence counter resets when the
library instance is recreated; it is not an Ampio message identifier. Repeated
frames are deliberately not deduplicated. A last event timestamp may be restored
by HA after a restart, but that restoration never fires a new native bus event.
A successful transmission is not synthesized as reception: reception requires
an incoming frame from the transport.

## Portable configuration

`native_events` is HA metadata at the YAML root, alongside `devices`. It is
validated by the integration and kept out of aioampio's module configuration.
Use a stable `id` containing letters, digits, underscores, or hyphens (up to 64
characters). A configuration supports up to 256 definitions.

```yaml
devices: []
native_events:
  - id: evening_scene
    name: Evening scene
    number: 34
    format: classic
    receive: true
    send: true
  - id: scene_level
    name: Scene level
    number: 290
    format: valued
    value: 0
    area: Living room
    receive: true
    send: false
```

The defaults are `classic`, value `1`, reception enabled, and sending disabled.
The configured value is ignored for classic transmission. Removing a definition
excludes its entities through HA's registry; existing registry records may remain.
Re-adding the same ID retains its identity. IDs are scoped to the HA connection.

## Protocol evidence and acceptance limits

- Classic transmit encoding was confirmed in the vendor's `ampio_mqtt`
  `CAN_SendEvent(int)` and independently in `ampio_serwer`
  `sendEventNumber(unsigned short)`. Offline execution of the original sender
  produced `FE 2B <number low> <number high>` for boundary values through 65535.
- The current official [Ampio Designer](https://designer.ampio.com/) event
  condition compiler matches `2B <number low> <number high>` after the FE marker,
  reads a U8 at full-frame byte 4, and exposes values from 0 to 255. Its parser
  accepts both `2B` and legacy `8B`; a migration replaces `8B` with `2B`.
- The integration emits four-byte classic frames and five-byte valued `FE2B`
  frames. It accepts valued `FE2B` and `FE8B` frames of five through eight bytes;
  bytes after the U8 value are not interpreted. Valued outgoing DLC and controller
  source-ID behavior for valued events are protocol-derived and still require
  physical acceptance.
- The official [Node-RED integration guide](https://help.ampio.com/pl/poradniki-instalatora/integracja-systemu-ampio-z-node-red/)
  corroborates bidirectional classic events. Those MQTT object topics are not
  used as a second transport: this feature uses the existing native CAN bridge.
- [Ampio Designer 2.0 changes](https://help.ampio.com/pl/poradniki-instalatora/ampio-designer-2.0-g%C5%82%C3%B3wne-zmiany/)
  describe events in virtual CAN-net and value support depending on module
  firmware. A current Designer installation alone does not upgrade every module.

Local validation covers encoding, malformed frames, repeated occurrences,
unknown senders, subscriber cleanup, disconnected-send failures, virtual CAN
roundtrips, HA bus/entities/actions, panel persistence, exposure, and areas.
The isolated MQTT simulator confirms software roundtrips only.

### Hardware acceptance status — 2026-12-05

| Path | Evidence | Status |
| --- | --- | --- |
| Classic HA-to-Ampio transmission | The user confirmed that event 34 activates the configured panel buzzers through the real MQTT server. | Confirmed for this installation |
| Classic four-byte Ampio-to-HA reception | Automated CAN/MQTT and HA occurrence tests pass. The user-provided Designer receipt has an additional value and therefore confirms the valued decoder instead. | Classic-only live frame test pending |
| Valued Designer-to-HA reception | User-provided HA bus event: number 34, value 1, protocol `valued`, source `0x00000002`, sequence 2, received at `2026-12-05T22:15:10.909038+00:00`. | Confirmed through the real Ampio server |
| Ampio 2.0 valued HA-to-module transmission | Encoding, U8 boundaries, virtual CAN and local MQTT tests pass. The legacy buzzer reaction to number 290 aliases event 34 and does not demonstrate value-dependent behavior. | Experimental; compatible-module test deferred |

The first physical send attempt retained the simulator's `native-events/in` and
`native-events/out` topics after switching to the real broker. Reconfiguring the
HA test entry to `hw/in` and `hw/out` restored the intended path; incoming frame
counters then advanced and the user confirmed the buzzer reaction. Broker
connectivity alone does not establish that the hardware topics are correct.

The Designer result confirms event number and value reaching HA from the actual
installation. The `valued` label describes the decoded frame, not the firmware
version of sender `0x00000002` or a physical panel. It does not establish that a
module distinguishes values sent by HA. Keep valued transmission explicitly
experimental until that behavior is confirmed with a compatible receiver.
No module firmware upgrade was performed for these acceptance tests.

Research snapshots used on 2026-12-05:

| Artifact | Evidence identity |
| --- | --- |
| Vendor `ampio_mqtt` ARM executable | SHA256 `15bc12b894231ded0ae452b582be0daa579fb36ee883606260027a0e0b84e875`; `CAN_SendEvent` at `0x1332c` |
| Vendor `ampio_serwer` | Independent `sendEventNumber(unsigned short)` at `0xACA60` |
| [Official Designer bundle](https://designer.ampio.com/assets/App-0_t3yqlJ.js) | SHA256 `a548d0d3874a21fba8ec1a424ff7eb5cbb9bfcb1cfb408d9cc3136fa3fe956ad`; modern `EVENTS=143`, condition compiler `JV`, parser `c1e` |
| Official `node-red-contrib-ampio` | Version 0.6.8, `events.js` and `events.html` |

Some legacy condition profiles can match only the low byte of an event number.
For example, 34 and 290 can match the same such condition. The full 16-bit wire
range does not imply full 16-bit matching in every module's existing rules.
Choose hardware acceptance numbers against the actual installed conditions.
