# RDN and legacy METEO support research

This work targets M-RDN-5 **model 38, PCB 2**, CAN **0x00001AE1**, and M-METEO
**model 34, PCB 1**, CAN **0x000022E1**. Support is introduced in
aioampio 2.10.0 and integration 0.14.0b3. Do not infer support for every revision.

## Evidence

The existing enriched discovery capture identifies RDN software 11503 / protocol
23 and METEO software 2 / protocol 10. A new 40-second receive-only MQTT capture
observed 24 RDN and 20 METEO frames. It subscribed only to the existing native
receive topic, without publishing any MQTT message or CAN request. No production
HA configuration was changed.

The vendor Designer snapshot used for RDN mapping is
[App-0_t3yqlJ.js](https://designer.ampio.com/assets/App-0_t3yqlJ.js), SHA-256
`a548d0d3874a21fba8ec1a424ff7eb5cbb9bfcb1cfb408d9cc3136fa3fe956ad`.
Its MRDN_VOLTAGE descriptor divides three little-endian values per broadcast by
10, with seven model-specific channels. Its MRDN_BINARY descriptor names nine
bits in the standard binary-input/output broadcast. This is vendor-code evidence;
not every fault condition was physically induced.

The [RDN product manual](https://help.ampio.com/pl/moduly/m-rdn-5s/)
describes two power supplies, five protected CAN segments, voltage measurements,
and two diagnostic inputs. The diagnostic inputs depend on external wiring and
are not automatically classified as faults.

## RDN profile

| Channel | Meaning | HA representation |
| --- | --- | --- |
| Voltage 1–5 | CAN segments 1–5 | Voltage sensor, V, measurement statistics |
| Voltage 6–7 | Power supplies 1–2 | Voltage sensor, V, measurement statistics |
| Status 1 / 3 | No voltage on power supply 1 / 2 | Problem binary sensor |
| Status 2 / 4 | Diagnostic input of power supply 1 / 2 | Binary sensor; class chosen by user |
| Status 5–9 | No voltage on CAN segment 1–5 | Problem binary sensor |

Voltage bindings are `s16b.1`–`s16b.7`, with explicit `multiplier: 0.1`.
The existing unscaled decoder remains unchanged. The new library multiplier
applies only to its configured sensor and rejects non-finite/non-positive values.
Status bindings are `binout.1`–`binout.9`; high means the named signal is active.
All seven voltage sensors are primary entities with no diagnostic category.
Their default display precision is one decimal place (0.1 V), matching the
decoded measurement resolution. HA retains any explicit user precision override.
The nine error/input status entities are also primary entities. Only RX frames,
TX frames, and Last frame received use the diagnostic category for RDN. Both
measurements and status entities are read-only and cannot become button events.
The OUT_BIN function advertised by discovery does not create an output switch.
Binary flags retain the existing separate editor.

The user independently confirmed all seven readings in Ampio: circuits 1–5
(**11.4, 11.2, 11.4, 11.3, 11.4 V**) and supplies 1–2 (**11.7, 11.7 V**).
They also confirmed five CAN circuit error indicators plus an error and a
diagnostic input for each supply, all currently inactive. Panel defaults use
“Napięcie magistrali 1–5” and “Napięcie zasilania 1–2” for voltage
measurements. Circuit and supply status defaults are “Status magistrali 1–5” and “Status zasilania 1–2”; the separate
diagnostic inputs are labeled “Alarm zasilania 1” and “Alarm zasilania 2”.
These labels refer to the external diagnostic inputs; their classes remain
user-selectable because their meaning depends on the connected supply. Fault
transitions have not been physically induced.

Captured voltage frames:

```text
FE44 7200 7000 7200  -> 11.4, 11.2, 11.4 V
FE45 7100 7200 7500  -> 11.3, 11.4, 11.7 V
FE46 7500 0000 0000  -> 11.7 V on channel 7; unused channels 8–9 omitted
```

## Legacy METEO profile and limits

The target broadcasts `FE21` with three existing Ampio fixed-point channels,
`(u16le - 10000) / 10`. The captured readings were approximately **25.1–25.2,
0, 0**. Its existing native rules reference channel 3 at thresholds 15 and 10.
The user confirmed that Ampio exposes temperature, illuminance, wind, and a
binary rain input. The legacy weather profile exposes temperature, illuminance,
and wind speed on those channels, with editable names, classes, areas, and exposure.
Wind uses km/h. The user reported a temperature reading of 22.6 at a different
time from the passive capture; these are not synchronized samples. Synthetic replay verifies
decoding and HA presentation, while nonzero light and wind readings remain
hardware acceptance checks.

The [archived weather integration guide](https://help.ampio.com/en/archives/configuration-of-the-elsner-p03-3-weather-station/)
shows the legacy temperature/light/wind convention, but uses an M-CON-485
firmware variant, not this exact model/PCB. It corroborates the naming
convention, without establishing this board's wire layout or implying that the boards are interchangeable.

The [current M-METEO manual](https://help.ampio.com/pl/moduly/m-meteo/)
describes a Modbus station and companion M-CON-485. Its pressure, humidity,
additional temperature sensor, and Modbus register addresses must not be copied
onto this older direct-CAN module without evidence. The target's Info3 reports
zero ordinary inputs and temperature channels despite its real FE21 broadcasts.

### Rain decoded from the vendor DLL

The supplied AmpioCAN 5.0.0.7300 installer was extracted offline; no Windows
binary was executed. `U034.dll` SHA-256:
`b8b2c1e4bcd6333c10e120ed2edbb9ed3dad64f531c7412249d7fa335d48f1e2`.
The PCB-1 condition builder at `0x81B224`–`0x81B310` shifts the rain mask and
expected state left by 24 bits and selects broadcast subtype **0x26**. The
condition description at `0x81DF54`–`0x81DFA6` independently names **Deszcz** at
bit **24**. The UI binary-group update at `0x7800E4` tests a set bit as active.
Thus rain is **byte 3, bit 0 of the full FE26 frame** (zero-based), active high.

The observed six-byte `FE26 00000000` means rain inactive. The new explicitly
configured `meteo.1` binding maps it to a moisture binary sensor. Offline tests
check the synthetic active frame `FE26 00010000`, adjacent bits, transitions,
and malformed lengths. The decoder accepts only the observed six-byte legacy
layout; it does not interpret the eight-byte radio RDS layout that reuses 0x26.
This is DLL-based protocol verification; an actual wet/dry transition remains
unverified because the outdoor sensor is currently inaccessible. No pressure or
humidity entity is inferred for this board.

## Panel behavior

New resources start inactive in discovery drafts. Unselected telemetry slots
remain available when an existing module is reopened later. Names, device
classes, areas, independent exposure, bulk selection, and entity ID previews use
the common editor. RDN measurements and statuses have separate tables; METEO has
its own measurement and rain-status tables. Custom imported mappings and scales
remain intact;
a profile cannot silently claim their physical channel or convert a diagnostic
status into an actuator.

The local demo uses HA 2026.12 on port **8130**, a loopback-only synthetic MQTT
peer on **18890**, the candidate library wheel, and an extracted integration ZIP.
It replays the captured records. Its displayed readings are fixture values,
not live telemetry. The previous beta instance on 8128 remains unchanged.

## Installation and configuration

Install beta **0.14.0b3** or newer on Home Assistant **2026.12.0** or newer, then
restart HA fully so it loads aioampio 2.10.0. Open the Ampio configuration panel
and run module discovery again if an older inventory marked these modules as
unsupported. Add the supported module to the draft, select the measurements and
statuses to expose, and choose names and areas. Review and apply the changes.
The profile starts inactive and does not automatically enable every entity.
Existing custom resource names and entity IDs are retained.

## Validation

- 804 library tests passed, including captured voltage replay and synthetic
  rain transitions, neighboring-bit isolation, invalid frame lengths, and the
  separate radio layout.
- 670 integration tests passed on HA 2026.12 with the built candidate wheel;
  another 670 passed on the pinned development Core with that wheel.
- 93 panel model tests and four heating-dialog tests passed.
- Local Chrome/Playwright verified editing, review/apply, desktop/mobile rain
  presentation, and no browser errors or device service calls.
- The isolated MQTT replay produced `binary_sensor.deszcz` off/on/off and all
  seven user-confirmed RDN voltages. These are synthetic acceptance checks,
  separate from physical wet/dry or fault-transition acceptance.

These results distinguish local replay and UI acceptance from the remaining
physical acceptance checks. Release CI separately validates the library and
integration package.
