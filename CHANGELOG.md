# Changelog

## 0.14.0 — 2026-12-08

- Publish the configuration panel as part of the stable integration, including
  discovery, reviewed saves, configuration backups/history, areas and floors.
  Include the native events and module support introduced during the beta cycle.
- Require Home Assistant 2026.12.0 and aioampio 2.12.0. When upgrading from
  0.13.0, update button automation filters from `press` / `release` to
  `press_start` / `press_end`. Long and double press event names are unchanged.
- Keep virtual-device publishing explicitly experimental and disabled by
  default. Physical LCD acceptance remains pending; Designer registration and
  display configuration are manual.
- Replace virtual-device source datalists with Home Assistant's native entity
  picker, including search, icons and visible entity IDs in the result list.
  Filter temperatures to sensors with the temperature device class and other
  channel types to their exact entity domains. Revalidate source types during
  configuration review and before publishing.
- Remove incoming virtual-device control from the integration. Lights and
  switches publish their actual HA states only; legacy `control` flags cannot
  enable command reception or HA service calls.

## 0.14.0b6 — 2026-12-07

- Add an experimental virtual-device panel mapping existing HA temperatures,
  binary sensors, lights and switches to independent virtual CAN addresses.
- Add explicit per-device publishing and per-output ON/OFF/toggle opt-ins,
  reviewed saves, portable backup/history metadata and current-state feedback.
- Require aioampio 2.12.0 for the virtual-device API.
- Cover wire encoding, bounded incoming command reassembly, unavailable sources,
  source-unit conversion, reconnect and cleanup with isolated automated tests.
  Verify browser saves, native MQTT snapshots, incoming commands and cleanup
  against an isolated HA 2026.12 instance. Physical LCD and incoming-control
  acceptance remain pending; see
  [virtual devices](docs/virtual-devices.md).

## 0.14.0b5 — 2026-12-06

- Require aioampio 2.11.1 for automatic legacy buzzer commands on M-DOT-15
  modules with a known protocol below 22. Keep the existing format for newer
  or unknown protocols and other panel models.
- Preserve protocol metadata from discovery in new and augmented module
  configurations, without adding a user-selectable command format.
- Document the confirmed legacy buzzer playback and the limits of direct
  RGB control on PCB 2 / software 10032 / protocol 11. Exact playback timing
  and early-stop behavior remain pending hardware acceptance.

## 0.14.0b4 — 2026-12-05

- Warn about low-byte aliases in native event definitions, including valued
  event 290 matching a legacy event-34 buzzer condition. Label valued support
  experimental and retain configured numbers without automatic remapping.

- Add installation-wide native Ampio event reception and explicit transmission,
  requiring aioampio 2.11.0. Support classic pulses and Ampio 2.0 U8 values.
- Emit every incoming occurrence as `ampio_native_event`, including unknown
  senders/numbers and repeated identical payloads, without startup replay.
- Add a Zdarzenia Ampio panel section with named event receivers and send buttons,
  independent exposure, areas, reviewed saves, history, and portable YAML.
- Add `ampio.send_event` with an optional value and explicit bridge selection for
  multiple installations. Do not synthesize reception or retry failed commands.
- Record user-confirmed classic event 34 transmission to physical panel buzzers
  after correcting the MQTT hardware topics, plus real Designer-to-HA reception
  of event 34 with value 1 from CAN sender `0x00000002`.
- Keep valued HA-to-module transmission experimental until a compatible module's
  value-dependent response is verified. Classic-only live receive frames remain
  a separate check; see [native event evidence and acceptance status](docs/native-events.md).

## 0.14.0b3 — 2026-12-05

- Expose all seven RDN voltage measurements as primary entities, retaining
  measurement statistics and a default display precision of one decimal place
  (0.1 V). Its nine error/input statuses are also primary entities; only RX/TX
  frame counters and Last frame received remain diagnostic for RDN.
- Add support for M-RDN-5 (model 38, PCB 2) and legacy M-METEO
  (model 34, PCB 1), requiring aioampio 2.10.0. Include read-only
  RDN voltage/status profiles, explicit per-sensor scaling, independent exposure,
  retained inactive slots, and separate telemetry tables. Keep custom mappings
  intact and prevent diagnostic signals from becoming button events.
- Add the user-confirmed legacy weather measurements (temperature, illuminance,
  wind) and a rain binary sensor decoded from the vendor U034.dll PCB-1 profile.
  Verify full-frame bit 24, active-high polarity, neighboring bits and the
  separate radio frame layout. Physical wet/dry acceptance remains pending. See
  [module research and acceptance limits](docs/rdn-meteo-support.md).

## 0.14.0b2 — 2026-12-05

- Replace the implementation-heavy README with Marketplace installation, beta
  selection, first setup, backup, and upgrade instructions. Move the advanced
  controls and YAML reference into dedicated documentation.
- Require Home Assistant 2026.12.0 for this beta, with an early
  runtime check for manual installations and matching minimum-version CI.
- Change physical button event types from `press` / `release` to HA standard
  `press_start` / `press_end` for all configured panel and wired buttons. Retain
  entity IDs and local `long_press` / `double_press`; existing automation filters
  must be updated. Native `button.pressed` now works once on release.
- Add opt-in Satel motion event companions in a settings dialog, with independent
  exposure, stable identities, YAML backup/history support, and no startup or
  repeated-snapshot detections. Preserve the existing binary motion sensors.

- Add an optional Ampio configuration panel (beta), with explicit setup and write
  opt-ins. Start from YAML or an empty configuration, discover modules, configure
  entities, review changes, and save with retained backups and startup recovery.
- Include output, flag, heating-zone, motor, RGBW, Satel, and touch-panel editors;
  common exposure and bulk-edit controls; entity ID previews; and CAN/PCB/protocol
  identification. Compare HA and Ampio names without automatically renaming them.
- Add portable YAML import/export and local configuration history. Bind floors
  and areas to HA identities, fill missing floors on initial import, and apply
  explicit per-resource areas without changing entity IDs or device ownership.
- Apply reviewed area changes to existing entities and modules, including return
  to device-area inheritance, with registry conflict checks and journal recovery.
- Keep excluded entities editable with `ha_enabled` metadata in YAML backups;
  disable/re-enable native registry records without changing their identities,
  while preserving manual HA disables.
- Require aioampio 2.9.0 for packaged discovery and wired-input gesture support.
  The beta requires extensive local and hardware acceptance before a stable release.
- Validate the HACS ZIP in CI, include frontend tests, and distribute the same
  runtime-only package used by local release acceptance.

## 0.13.0

- Add Waveshare TCP / Ampio MQTT selection during setup and reconfiguration.
  Configure broker address, credentials, verified TLS and native hardware topics.
- Require aioampio 2.8.0; the library owns the MQTT backend, wire codec and Paho
  dependency. Keep Home Assistant configuration and entity lifecycle here.
- Preserve existing Waveshare entries and entity identities when switching
  transports. Validate connections without commands and retain saved settings
  when a switch fails. Never return saved passwords in configuration forms.
- Cover MQTT broker failures, reconnects and Home Assistant sensor/control paths
  with an isolated MQTT peer. Physical MQTT gateway acceptance remains pending.

## 0.12.0

- Add M-DOT-2 (model 33), M-DOT-6 (model 32) and M-DOT-9 (model 11) through
  aioampio 2.7.0. Cover YAML import, device identity, terminal input/status
  feedback and RGB/siren services for each model with physical I/O mocked.
  Document field limits and examples; physical acceptance remains pending.
- Require aioampio 2.7.0 to import M-DOT-15 / M-DOT-15LCD (model 27).
  Expose up to fifteen touch event entities, symbol/status RGB lights and
  one module-wide buzzer through the existing platforms.
- Test downloaded configuration import, device identity, field-10/15 events,
  high-field light commands and siren services with physical I/O mocked.
  M-DOT-15 hardware acceptance remains pending.
- Add aioampio 2.6.0 and 2.7.0 to the HA compatibility matrix while retaining
  all older versions.

## 0.11.0

- Add independent M-DOT-4 RGB symbol and status light entities with per-field
  relative brightness. Preserve physical touch events and ordinary lights;
  use real binary status feedback where available and assumed RGB state.
- Add one buzzer `siren` entity per configured panel with tones 1-32, duration,
  and explicit stop. Express duration in real seconds, default to 200 ms, and
  renew finite native tones for longer playback. Cancel old playback on new
  commands or disconnect without replay on reconnect. No runtime volume
  capability is advertised.
- Pin the runtime dependency to aioampio 2.6.0. Preserve legacy-library test
  coverage and validate the new package on minimum supported and development HA.
- Include complete panel configuration and examples for mirroring another
  lamp's state and triggering buzzer notifications. Install the update and
  restart Home Assistant fully before Reconfigure downloads the new YAML.

## 0.10.0

- Add M-DOT-4 physical touch fields as Home Assistant event entities with
  press, release, long-press, and double-press actions from aioampio 2.5.0.
  Preserve owning-device metadata, module availability, stable identity,
  per-action timestamps, and library event sequence numbers. Loading or
  reloading an entity does not replay its last action.
- Pin the runtime dependency to aioampio 2.5.0. Install the update and restart
  Home Assistant before using Reconfigure to fetch touch-panel YAML.

## 0.9.1

- Apply `light_groups.members_visible` to existing members and YAML visibility
  changes. Show integration-hidden members when the setting becomes true or
  their group membership ends, respecting other overlapping groups. Preserve
  manual visibility choices across reloads with unchanged YAML, explicit user
  hiding, entity identities, and enabled states.

## 0.9.0

### Breaking changes

- Prefix configured entity IDs with their YAML area, falling back to the owning
  module's area when absent or blank. Matching normalized area and entity names
  appear only once. Upgrade existing IDs once while preserving unique IDs,
  registry preferences, and the earlier Repairs map. A new Repairs notice lists
  renamed IDs so automations, scripts, and dashboards can be updated.

### Validation

- Pass 325 integration tests, including area precedence, module fallbacks,
  native light groups, MSENS migration, and preservation of registry identities
  and preferences. Keep the runtime dependency at aioampio 2.4.0.

## 0.8.0

### Breaking changes

- Generate configured entity IDs from their YAML names across all platforms,
  including individual lights. Rename existing configured entity IDs once,
  preserving registry identity, device associations, and user preferences.
  A Repairs notice lists the changes so references can be updated. Later
  manual ID changes are preserved; diagnostic sensor IDs are unchanged.

### Features

- Add M-RT temperature control and modes 0-3 for supported model-22 zones.
  Expose Auto/Heat and Schedule/Manual/Temporary/Holiday presets with
  feedback-driven state, validated temperature limits, and tenth-degree targets.
- Add `light_groups.members_enabled` and `light_groups.members_visible`, both
  defaulting to true. Members can start disabled or stay active but hidden.
  Preserve saved registry choices; overlapping groups use the false default
  when any containing group requests it. Area actions skip hidden members.
- Require aioampio 2.4.0 for climate control, group-member options, corrected
  16-bit heating temperatures, and reliable alarm command delivery.

### Fixes

- Restore reliable Satel arming/disarming on the validated Waveshare path using
  paced, serialized alarm transactions. The text-to-sensor status migration
  does not change alarm command encoding.
- Retain the `target_temperature` alias for templates. Older library versions
  and unsupported modules remain read-only; climate off/block stays disabled.

## 0.7.0

- Add native on/off groups for MREL8S relay modules (model 4), using one masked
  frame per action. Require aioampio 2.3.0. Individual relay feedback updates
  group state; existing individual lights and MLED dimming remain available.

## 0.6.1

- Derive native group light names and initial entity IDs from the YAML `name`
  field. Preserve existing registry IDs and user names, and let HA allocate a
  suffix when a helper already owns the suggested ID.

## 0.6.0

- Add native masked MLED group lights through device-level `light_groups`.
  Preserve individual light controls and use one CAN frame for group on, off,
  or common brightness. Require aioampio 2.2.0.
- Derive group state and representative brightness from individual member
  feedback, including wall controls, automations, and overlapping groups.
  Preserve unknown startup state, module availability, and stable group identity.
- Remember successful group brightness commands independently of partial
  feedback; preserve explicit group area choices across reloads.
- Allow immediate development HA restarts after stopped connections enter
  TIME_WAIT, while retaining the guard against an active HTTP listener.

## 0.5.1

- Rebuild development setup around an isolated `.venv`, editable sibling Core
  when available, and the manifest-pinned aioampio wheel by default. Add explicit
  local-library and minimum-HA modes, dependency checks, and duplicate-port guards.
- Preserve development configuration and make integration links portable between
  the host and container without replacing another installation.
- Update the devcontainer to Python 3.14 with uv, native dependencies, and a
  separate venv volume. Align lint tooling and document the reproducible workflow.

## 0.5.0

- Add an enabled-by-default CAN Bridge **Reconnects** diagnostic counter using
  aioampio's transport retry metric. Publish only changes, immediately with the
  aioampio 2.1.0 notification API. Retain the last count while disconnected
  and reset on integration reload or HA restart.
- Require aioampio 2.1.0. Keep compatibility coverage for 2.0.2 fallback updates
  and the legacy 1.0.2 API.

## 0.4.0

### Breaking changes

- Expose read-only text status as sensors. Preserve registry preferences and
  create Repairs issues listing the old `text.*` and new `sensor.*` IDs. Update
  automations, scripts, and dashboards that reference the old IDs.

### Fixes

- Retry temporary gateway setup failures, wait for connection before loading
  platforms, and stop the transport on setup failures and Home Assistant shutdown.
- Translate transport failures into actionable Home Assistant service errors.
  Require aioampio 2.0.2 so rejected writes propagate instead of appearing successful.
- Suggest areas for new devices without overwriting user assignments or existing
  floor and area metadata during reload.
- Give gateway devices stable identifiers independent of the network endpoint.
  Add an optional gateway MAC and use DHCP/mDNS discovery to update known addresses.
- Recover legacy entries with missing or invalid bundled YAML through Reconfigure,
  with a Repairs issue explaining how to provide a configuration URL.

## 0.3.0

### Breaking changes

- Climate entities are read-only: temperature, HVAC-mode, and on/off controls are
  removed because the library does not implement their commands. Remove actions
  targeting these climate controls from automations and scripts.
- Climate state now represents enabled/disabled feedback and remains unknown when
  that feedback is missing. Use `hvac_action` (`heating` or `idle`) for automations
  based on heating activity. Idle heating is no longer reported as switched off.

### Fixes

- Preserve unknown alarm, light, and switch states until relevant feedback arrives.
  Partial alarm feedback no longer incorrectly reports the system as disarmed.
- Validate downloaded configuration through aioampio and check gateway connectivity
  before saving. Failed reconfiguration preserves the running entry and its data.
- Use standard HA position and motion properties for covers and valves, fixing
  toggle decisions and exposing the implemented cover tilt stop action.
- Keep aioampio pinned to 2.0.1; entity IDs are preserved.

## 0.2.1

- Preserve RGBW colour and brightness during rapid off/on switching and partial
  channel feedback. Require aioampio 2.0.1 for serialized, paced channel writes.

## 0.2.0

- Require aioampio 2.0.0 and add gateway/module traffic diagnostics and passive
  module availability monitoring.
- Improve configuration flows, translations, and CAN Bridge device metadata.

## 0.1.1

- Require aioampio 1.0.2, including the receive-worker fairness fix for queued CAN bursts.
- Support the published aioampio constructor and development interface/channel parameters.
- Create areas and floors before devices and entities, and preserve the bridge device during cleanup.
- Handle unknown alarm state and use Home Assistant's triggered state correctly.
- Update logging metadata and declare config-entry-only setup.
- Correct release packaging to include the Ampio integration.
