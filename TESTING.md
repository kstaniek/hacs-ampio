# Testing the Home Assistant adapter

The protocol library remains independent of Home Assistant. CAN transport,
codecs, models, state notifications, watchdogs, and command encoders are tested
in `aioampio`. Home Assistant entities, registries, services, and config-entry
lifecycle are tested here using the official
[pytest-homeassistant package](https://github.com/home-assistant/core/tree/dev/packages/pytest-homeassistant).

## Minimum supported Home Assistant

Install `uv`, then prepare an isolated environment with the minimum supported HA
version read from `hacs.json`:

```sh
scripts/setup --stable --venv .venv-tests --config .dev-config-tests
.venv-tests/bin/python -m pytest -q
```

Repeat with `aioampio==2.0.2` for fallback notification coverage and
`aioampio==1.0.2` for legacy compatibility. This does not change the
integration manifest, which is pinned to `aioampio==2.8.0`.
For example, install a test version with
`uv pip install --python .venv-tests/bin/python aioampio==2.0.2`, then run pytest
directly. Starting through `scripts/develop` restores the manifest pin.

## Local development Core

With `../core` present, setup installs that checkout and its official test fixtures
in editable mode into this repo's `.venv`. Core's own `.venv` is left untouched:

```sh
scripts/setup
.venv/bin/python -m pytest -q
scripts/develop
```

Without a sibling Core checkout, setup uses the minimum HA version instead.
Use `--core /path/to/core` to select another checkout. Python comes from Core's
`.python-version`, or this repository's pin in stable mode. Existing environments
with another Python version are rejected; choose a fresh path with `--venv`.

The default library is the published version pinned in the integration manifest.
Use an explicit option for uncommitted library changes:

```sh
scripts/setup --aioampio ../aioampio
.venv/bin/python -m pytest -q
scripts/develop --aioampio ../aioampio
```

Pass the same source options to setup and develop. Running without `--aioampio`
selects the published library again, even if the local checkout has the same
version. Local-library mode skips HA's automatic installation for aioampio only,
so HA cannot silently replace an editable install. Other integration dependencies
are still installed normally.

`scripts/develop --setup` refreshes dependencies and starts HA;
`scripts/develop --setup-only` prepares the environment without starting it.
Normal startup detects changed manifest pins, source choices, and broken imports,
and runs setup when needed. It prints the actual Python, HA, and library paths.
Ambient `PYTHONPATH`, `PYTHONHOME`, and active venv settings do not select imports.

The default configuration is `.dev-config`. Existing YAML, storage, and integration
entries are preserved. The scripts link this checkout into `custom_components` and
refuse to replace a different installed copy or link. Use `--config /path/to/config`
for another development configuration. An occupied HTTP port is rejected before
launch; stop the existing dev instance, or set another `http.server_port` in the
chosen YAML. `--debug` explicitly enables HA/asyncio debug mode.

If `uv` cannot download the pinned Python, check `command -v uv` and `uv --version`.
Update it using the manager that installed it, for example `mise upgrade uv` for a
mise-managed installation. `uv self update` applies only to standalone installs.

### Devcontainer

Rebuild the container after changing `.devcontainer.json` or `Dockerfile.dev`.
The container uses Python 3.14 and pinned uv, with FFmpeg, TurboJPEG, and libpcap
system dependencies. The parent workspace folder is mounted so sibling Core and
aioampio checkouts remain available. If Core is absent, stable setup still works.
A dedicated Docker volume holds `.venv`, separate from the host environment.
VS Code selects that interpreter. Run `scripts/develop` in the container terminal.
The container does not start HA automatically.
For an existing configuration with an absolute integration symlink, run
`scripts/setup` on the host once before opening the container. It converts a link
to this checkout into a relative link without replacing other installations.

The setup is for this adapter and its tests. Work on Core itself should follow
Core's own development instructions and bootstrap requirements.

CI tests all four library versions with HA 2026.11.0 and development Core pinned to
`dc542e15890f1454c1fad76a1df3f4b8afa686dc`. Update the pinned revision deliberately
when advancing the development compatibility target.

## Test boundaries

The fixture uses the real library initialization, resources, controllers,
notifications, and command encoders. Only connection startup/shutdown and CAN
writes are mocked. No test contacts the gateway or actuates a physical device.
Config entries use a cached synthetic configuration, and HA dependency installation
is patched so each matrix job retains its explicitly selected library version.

Coverage includes all eight platforms' setup and state reporting, device/area
registration, light service commands and brightness restoration, reload without
listener leaks or registry identity changes, device removal, initialization
timeouts, and failed platform unloading. These automated checks do not establish
physical device behavior or replace an observed development-gateway test.

## Discovery and migration

Manual setup and discovery both require an HTTP(S) URL containing a YAML mapping.
Discovery offers a confirmation form with the advertised address and port filled
in; it never creates an entry automatically. Reconfiguration updates endpoint
settings while preserving the config-entry ID and bridge device registry ID.
Version 3 entries use an optional normalized MAC plus port as their unique ID.
Without a hardware MAC, no network address is used as a persistent unique ID.
Gateway device identifiers use the stable config-entry ID. Version 2 gateway
identifiers are migrated in place, preserving existing devices and diagnostics.
Tests cover manual MAC input, duplicate endpoints, clearing/changing MAC
connections, and DHCP/mDNS address updates without changing registry identities.

Version 1 entries cache the bundled `custom_components/ampio/config.yaml` during
migration, retaining existing cached configuration when present. Migrated bundled
configurations have an empty configuration URL; provide a URL when reconfiguring
them. Missing or invalid bundled configuration produces a recoverable setup error
and a Repairs issue. Reconfiguration with a valid URL recovers the same entry;
tests verify that its functional entity registry identities survive.

Configured resource names and resolved YAML areas generate initial entity IDs
across all platforms. Naming tests cover Polish slugs, equal normalized name/area
values without duplication, empty names, duplicate names, and existing helper
collisions. An explicit resource area takes priority; otherwise, the owning
module's area supplies the prefix. Blank areas fall back as well. User-selected
HA areas do not affect the prefix. Tests cover all configured platforms, native
groups, legacy text-to-sensor migration, and two MSENS modules with repeated
sensor names. MSENS migration preserves registry UUIDs, unique IDs, device
associations, user areas, names, and disabled/hidden preferences across reloads.
Existing configured IDs are renamed once per naming version, with a persisted
migration marker and a Repairs notice listing the old and new IDs. Upgrading
from the 0.8.0 naming migration preserves its earlier Repairs map and migrates
only resources with an explicit or module area. Tests preserve registry
UUIDs, unique IDs, device associations, user names, disabled/hidden settings and
later manual ID choices across reloads. Diagnostic IDs and other entries are
excluded. Reconfiguration retains the migration marker.

Development acceptance on 2026-11-27 renamed 396 existing IDs, including
`light.oswietlenie_1` to `light.komoda`. Persisted registries retained all 521
Ampio registry UUIDs, unique IDs, device associations and user preferences;
124 diagnostic IDs were unchanged. The recorder contained fresh post-restart
states for all 480 enabled entities, with none unavailable. Registry backups,
the old/new ID CSV and verification receipts are kept under the ignored
`.dev-config/backups/entity-names-20261127-073040/` directory.

Read-only `text` resources now use the sensor platform. Migration copies registry
preferences and creates a Repairs issue naming the old and new entity IDs. An
existing target sensor is retained. This domain change requires users to update
entity references; sensor registry UUIDs cannot equal the old text registry UUIDs.

Flow tests cover discovery confirmation and duplicates, input/download failures,
reconfiguration without extra reloads, and recovery from missing legacy data.
English and Polish strings are checked for matching keys and placeholders.

Automated tests replace all physical I/O. The stable version 2 dependency and
RGBW command behavior were accepted separately on the explicitly authorized
module `00001879`, with its original output levels restored. This acceptance does
not establish physical behavior for other entity platforms. The 0.3.0 fixes were
checked in development HA without issuing device commands.

## RGBW brightness

HA color and brightness are combined into Ampio's four raw output channel levels
in the HA adapter. Brightness-only commands preserve the observed channel ratios;
off/on restores the last observed nonzero color and brightness. Feedback reports
integer brightness as the highest channel level and normalizes color independently.

RGBW tests exercise real HA light services and capture exact CAN frames with both
current and legacy libraries. Physical testing requires an explicitly designated
device; save its channel levels before sending commands and restore them afterward.

## Native masked light groups

Group tests require the aioampio 2.2.0 feature API and skip on older compatibility
libraries. They create ordinary lights and native group lights through real HA
setup, then exercise HA services against the library's real command encoder.
Only CAN I/O is replaced. Coverage includes exact one-frame on/off/brightness
payloads, independent indexed member commands, individual feedback propagation,
overlapping membership, unknown/mixed states, shared brightness memory, transport
failure, command ordering, module availability, and registry/area preservation.

Member-default tests require the `members_enabled` and `members_visible` fields
in an updated aioampio build. They cover independent omitted/true/false values on
MLED and relay groups, disabled members remaining registered, hidden members
continuing to report state and accept direct controls, continued group feedback,
single-frame group commands, overlap precedence independent of group order, and
manual enable/disable/show/hide choices surviving reloads. An area command with
hidden members sends only the native group mask. Changing `members_enabled`
does not override an existing enabled state. Visibility tests additionally cover
previously registered visible members, YAML visibility edits in both directions,
group/member removal, and overlap precedence after edits. The integration stores
the last applied visibility settings so unchanged YAML preserves later manual
show/hide choices. Explicit user hiding always survives. Tests retain registry
UUIDs, unique IDs, names, icons, and enabled states. Published libraries without
the new fields skip these cases.

The development preview on 2026-11-27 loaded all nine local YAML groups with
`members_enabled: true` and `members_visible: false`. It restored the 59 members
disabled by the earlier preview and hid them instead. Registry snapshots retained
all 527 Ampio identities and existing preferences outside those preview flags.
The recorder contained fresh states for all 486 enabled entities, including the
59 hidden members, with none unavailable. Backups and the verified local wheel
are under `.dev-config/backups/member-visibility-dev-20261127-091429/`.

The standalone library additionally validates masks and membership, catches
duplicate physical outputs and resource IDs, and tests dependency cleanup.
Run both repositories' suites with the matching local library before its release.
The integration dependency pin and CI matrix require aioampio 2.4.0 to be
published before integration 0.8.0 is released.

Relay group tests require aioampio 2.3.0 and skip on older compatibility libraries.
They cover binary-only HA controls, a sparse mask selecting outputs 3, 5, and 6,
individual indexed commands and feedback, and error propagation without fan-out.
The library also rejects unsupported relay brightness and output 9, while
accepting output 8. Both HA 2026.11.0 and development Core run the full suite.

Physical relay testing on module 6686 (MREL8S model 4, PCB 5, firmware 10400)
passed on 2026-11-26: one masked ON and one OFF frame changed exactly the three
Garage lights. RX and user observation confirmed both transitions. Other outputs
were unchanged and the original all-off state was restored.

Relay extension validation: 342 library tests passed; 203 integration tests
passed on each of HA 2026.11.0 and development Core. Ruff checks/formatting,
Pylint, and mypy passed for the changed code. The configuration passed yamllint
and library validation, with an additive comparison confirming only the Garage
group was added.

The existing dev HA was restarted with local aioampio 2.3.0 and the cached
Garage definition. Its authenticated API confirmed `light.garaz`, on/off-only
capability, Garage area, correct state from all three members, and a zero
module TX counter. All 102 previous light identities and areas were preserved.
The three members were on at verification; no command was sent by this
deployment. Live HA service transmission remains covered by synthetic tests
and the separately accepted physical wire-format tests above.

Physical command encoding was accepted separately on module 7775 (MLED model 17,
PCB 8, firmware 11701) on 2026-11-26. Kitchen mask 0x03FF and Sofa mask 0xFC00
each passed on, off, and brightness-128 commands, with one frame per action and
per-output RX verification. The user confirmed visible on/off and dimming
behavior; a Kitchen change during Sofa off was identified as an automation.
Kitchen was restored to 26/255 and Sofa to off. This acceptance tested the wire
commands, not the subsequently implemented HA group entity lifecycle.

A subsequent receive-only check initialized both native groups with the new
library against the actual module. Eight received frames populated all 16
member levels and both group states, with zero transmitted frames. This
verifies live library feedback aggregation; HA service/lifecycle coverage
remains synthetic.

The existing development HA instance was subsequently restarted with the local
2.2.0 library and the two groups added only to its cached configuration. The
authenticated HA API confirmed both native group entities were available, off
from member feedback, and assigned to Kitchen and Salon. The module TX counter
remained zero. This additionally verifies live HA group setup and state reporting;
implemented HA group command services remain covered by synthetic tests and the
separate physical command-format acceptance above.

Development startup tests reject an active HTTP listener with address reuse
enabled and permit immediate restart after a server-side connection close
leaves TIME_WAIT sockets on that port.

## Configuration UI serialization

Regression tests also validate YAML using the actual library before committing
configuration changes, mock only gateway connection I/O, and confirm failures
leave a running entry unchanged. Platform contract tests cover unknown feedback,
partial alarm flags, cover/valve position and motion, toggle decisions, and
rejection of unsupported climate controls.

Climate-capable library development adds `tests/test_climate_control.py` in both
repositories. The library tests compare setpoints and modes against captured CAN
vectors, validate limits and addressing, and exercise serialization and transport
failures. Adapter tests pass real raw frames through the decoder and controller,
exercise HA services and Fahrenheit conversion, reject OFF/block, and verify
that commands do not fabricate feedback. These tests require the local library;
they are skipped for older published wheels, whose read-only compatibility
remains covered by the existing entity-contract tests.

HTTP tests use HA's authenticated configuration endpoints to serialize manual,
reconfiguration, discovery, and error forms. They also submit reconfiguration to
refresh cached YAML. These tests catch validators that work in Python but cannot
be serialized into browser form fields.

## Transmission errors

`aioampio` 2.0.2 adds standalone `AmpioTransmissionError`, a
`ConnectionError` subclass. The real public send path and multi-frame command
failure behavior are tested with only the transport boundary mocked. Adapter
service tests verify translated `HomeAssistantError` for lights, switches,
covers, valves, and alarms. These five tests run against the pinned published
`aioampio==2.1.0` dependency and skip in the legacy 1.0.2 compatibility job.
CI verifies that the current dependency exports the exception before testing.

Lifecycle tests cover transient connection retries, invalid configuration,
post-start registration failures, and shutdown followed by unload without double
stopping. Registry tests preserve user area choices and floor metadata on reload.
All new checks are synthetic and issue no physical device commands.

## Reconnect diagnostic

The gateway reconnect sensor has a separate change subscription, so traffic
refreshes do not write its state. With the `subscribe_reconnects` API introduced
in aioampio 2.1.0, tests assert that a retry notification immediately updates the
HA state without calling the monitor or advancing time. The aioampio 2.0.2
compatibility job instead detects changed counts in the existing one-second
availability check. Tests cover both paths, unchanged-value suppression,
offline readability, subscription cleanup, and identity preservation on reload.

## Alarm command delivery

`tests/test_alarm_control.py` exercises zone-3 arm/disarm actions through HA
with the migrated read-only command-status sensor present. It checks all nine
fragments, their order and checksum, the zone-only mask `0x04`, independent
response feedback, and the absence of optimistic state changes. Library tests
check 10 ms gaps, serialized concurrent alarm transactions, and stopping after a
failed frame while releasing the transaction lock. Full validation passed with
502 library tests and 292 integration tests on both stable and development HA.

Live acceptance on 2026-11-27 used only zone 3 on module `00001ecc`. An unpaced
nine-frame burst with approximately 0.3 ms gaps produced no response and no
arming feedback. The identical payload and PIN with 10 ms gaps returned `OK`,
updated the status sensor, and entered `arming`. A paced disarm returned the
zone to disarmed. Zones 1 and 2 remained disarmed. The PIN and its encoded bytes
are omitted from evidence logs. This demonstrates a timing dependency; it does
not identify which historical commit first exposed it. The alarm encoder is
unchanged between aioampio 1.0.2 and 2.3.0.

When the user subsequently reported arming and failed disarming through the old
running dev build, testing stopped and a paced disarm confirmed `armed=false`,
`arming=false` and `arming_10s=false`. The tested fix was then installed as a
local wheel and dev HA restarted. Further arming tests were cancelled; a fully
armed-state acceptance test was not performed. Evidence is under
`.dev-config/backups/alarm-zone3-20261127-093131/`; the source snapshot, wheel,
package/registry backups and installation receipt are under
`.dev-config/backups/alarm-pacing-implementation-20261127-093717/`.

## Experimental panel prototype

The retired local module wizard is replaced by an opt-in panel prototype. See
[the panel guide](docs/panel-prototype.md). `tests/test_panel.py` covers admin-only
metadata reads, credential/PIN exclusion, unchanged entries, one-time registration,
and the default disabled state. Configuration writes require a separate
`AMPIO_EXPERIMENTAL_PANEL_WRITE=1` opt-in on the isolated test instance.

Run `node tests/frontend/panel-model.test.mjs` for browser-independent draft tests.
These verify atomic bulk edits, group/member identity, existing-data preservation,
legacy measurement/zone layouts, local save/reload, and storage/validation errors.
Browser acceptance uses an isolated Chrome context and rejects device service
commands. Read-only/export scenarios reject all writes. The persistence scenario
explicitly saves one sensor-name change to test HA, restarts HA, and restores the
original configuration. It does not establish physical hardware acceptance.

The binary-flag extension adds prototype flag tables for every module family.
Browser-model tests cover 1..32 bounds, duplicate roles, sensor/switch selection,
retained imported identities, disabled exposure, protected custom mappings, and
migration of older browser drafts. Chrome acceptance covers the actual 14
imported flags, new relay/MSENS/MRT flags, save/reload, type-change messaging,
mobile layout and unchanged HA metadata/registries during draft editing.

Satel/class coverage adds alarm-zone identity and binding preservation, read-only
command-status sensor mapping, separate numeric/binary class choices, bulk class
edits, and migration of older generic Satel rows into dedicated sections. The
bootstrap class list is restricted to values accepted by both installed HA and
aioampio. The existing mocked zone-3 command/status tests remain unchanged; browser
tests issue no arm/disarm commands. Asset re-import is also checked to avoid
duplicate custom-element registration during a preview update.

Configuration export is covered by `tests/test_panel_project.py` and the panel
WebSocket tests. They check exact source/YAML round trips, hidden metadata,
resource identities, safe command-index suffixes, role changes, flags, groups,
MRT/Satel zones, invalid drafts, source revision conflicts, admin access, and no
bridge/registry/configuration writes. The compiler validates through aioampio's
models without constructing or starting a transport. Chrome acceptance downloads
both an unchanged 42-module YAML and an edited YAML, then checks the downloaded
files against source metadata and the library schemas. Browser JSON drafts remain
separate from active-configuration YAML exports. Panel and compiler imports run in
HA's import executor when the experimental feature is enabled.

`tests/test_panel_storage.py` exercises actual HA unload/setup cycles with physical
I/O captured: backups, apply/restore, one-use reviews, expiry, user binding, stale
connection/options/configuration rejection, concurrent confirmations, no-op saves,
registry identity/preferences, and cleanup restricted to newly introduced entities.
Storage, unload, setup, and commit failures cover unchanged state or rollback.
Recovery tests recreate the manager from durable storage with the UI/write flag
off and simulate interrupted saves and delayed config-entry persistence. Flow tests
verify broker changes retain panel-managed metadata, while changing the source URL
explicitly imports replacement YAML.

The 2026-12-04 persistence acceptance used 42 modules/420 configured resources.
All 557 registry entities and 44 devices retained their IDs and user preferences
after a metadata save, HA restart, and restore. Private browser receipts, snapshots,
and screenshots use the `persistence-*` prefix under
`.dev-config-localconfig/panel-preview/`. The ordinary HA on port 8123 was untouched.

Module discovery coverage is in `tests/test_panel_discovery.py`. It runs the actual
optional `ampio-discovery` Scanner against independently encoded CAN replies,
checks both existing transport factories, rejects control/flash commands at the
bus boundary, and covers cancellation, duplicate/unresolved addresses, unsupported
models, connection-bound persisted catalogues, credential-safe failures, missing
dependencies, and empty scans. A real HA test compiles a discovered module, applies
it through the existing transaction path, then restores and verifies that only
its new device, resource entities, and diagnostics are removed. Browser model tests
cover inactive proposals, retained pending modules, duplicate rejection, reported
output limits, and adding missing measurements without replacing existing routing.

Live Chrome discovery acceptance reads identification metadata through the real
MQTT server but performs no HA configuration save or device service call. It
prepares one new touch-panel event in browser storage, exports its reviewed YAML,
then discards the trial draft. The current user's configuration and registry
preferences are compared before and after; use the current baseline rather than
a previous stage's snapshot. Test HA stays on port 8124 and ordinary HA on 8123.

Discovery's final checks passed 470 Python tests in each HA environment and 46
browser-model tests. Live preservation compares entities by registry UUID, not
only by unique ID (which can repeat across domains). Device comparison excludes
only the routine `modified_at` timestamp. The 42-module/558-entity/44-device
baseline was preserved, including the user's change since the preceding stage.
The ordinary HA remained available and discovery remained an explicit operation
after restarting the preview.

`tests/test_panel_onboarding.py` covers setup without an external YAML file:
MQTT/TCP connection validation with no bus commands, empty configuration loading,
reload identities, failure without creating an entry, both feature gates,
missing discovery dependency, the YAML alternative, zeroconf defaults,
panel-managed reconfiguration with an empty URL, and HTTP form serialization.
The real HA finish response includes an entry-specific panel link. Browser-model
tests reject unknown setup/entry references rather than selecting another gateway.

On 2026-12-04, 480 Python tests passed on HA 2026.11.0 and another 480 on local
Core 2026.12.0.dev0, plus 48 browser-model tests. A disposable loopback HA/MQTT
stack exercised the actual native wizard without YAML, the finish link, empty
panel on desktop/mobile, delayed readiness, explicit discovery, first module and
sensor creation, browser reload, and backup restoration to empty. It used one
emulated MSENS and no real device controls. Browser errors and device-service
calls were absent; discovery requests started only after the explicit scan.
The temporary HA on 8125 and its MQTT peer were then stopped.

The final 8124 restart retained the current 43-module source revision, all 563
entity records, and all 45 device records (including the separate HA Backup
device). Identities/preferences were compared by registry UUID; only routine
device `modified_at` timestamps were excluded. MQTT was connected and ordinary
HA 8123 remained reachable. Evidence uses `onboarding-*` files in the private
preview directory. The prototype remains unreleased, with no commits or pushes.

Portable file coverage is in `tests/test_panel_files.py`. It checks full-source
YAML round trips, duplicate keys/IDs, recursive and expanded aliases, UTF-8 byte
limits, unsupported/unsafe input, complete metadata/routing change reports,
secret-safe errors, active-source export, no transport calls during review,
write opt-out, stale source/connection rejection, identity-preserving apply, and
undo. Both new WebSocket commands share the admin-only registration tests.

Validation on 2026-12-04 passed 506 Python tests in each HA environment and 48
browser-model tests. A disposable Chrome context against loopback HA 8125 and a
synthetic MQTT peer exercised actual file upload/download, invalid/oversized file
feedback, escaped filenames, cancellation, confirmation, first module creation,
replacement, reload, preservation of a custom entity ID/name, pre-import browser
draft retention, empty replacement, restore, and mobile layout. There were no
browser errors or device-service calls. This does not establish hardware acceptance.
Private evidence uses the `files-*` prefix under the preview directory.

The preview was restarted on port 8124 after the portable-file stage. Its full
entry data (including connection settings) and 43-module source were unchanged;
all 563 entity records and 45 device records retained their identities/preferences.
Device comparison excludes only routine `modified_at`. A read-only Chrome check
exported the real active configuration and uploaded that same file for review:
the result had 43 modules and zero changes. It issued no apply or device-service
commands. Ordinary HA 8123 remained reachable; the temporary HA 8125 and MQTT peer
were stopped. No commits, pushes, or releases were created.

Configuration history coverage is in `tests/test_panel_history.py`: empty history
without writes, snapshot deduplication/counts, legacy records without operation
labels, durable reload, copies isolated from mutable consumers, failed targets
excluded, foreign/unknown/pruned version rejection, five-record retention,
read-only mode, safe errors for incompatible backups, stale-source/options checks,
and selected-version apply/undo with registry identities/preferences and connection
settings retained. The new list command shares admin-only registration tests.

On 2026-12-04, 520 Python tests passed on HA 2026.11.0 and another 520 on local
Core 2026.12.0.dev0, plus 48 browser-model tests. Isolated Chrome/HA 8125 acceptance
with synthetic MQTT exercised desktop/mobile history, legacy versions, current
markers, selected differences/YAML download, cancellation, acknowledgement,
older-version restoration, custom registry preferences, retained browser draft,
reload, and quick undo. A cold HA restart preserved the complete version list and
selected-version review. Browser errors and device-service calls were absent;
physical hardware acceptance remains separate. Evidence uses `history-*` files in
the private preview directory.

Final preview verification kept the complete current entry data, the 43-module
source, and the private transaction journal unchanged (compared by SHA-256).
All 563 entity records and 45 device records retained their identities/preferences;
only routine device `modified_at` was excluded. HA 8124 remained connected and
exposed three retained versions. A read-only Chrome check opened history,
compared an older version, and cancelled without apply/service commands.
Ordinary HA 8123 remained reachable. Temporary HA 8125 and its MQTT peer were
stopped. No commits, pushes, dependency changes, or releases were created.

Specialized profile tests are in `tests/test_panel_specialized.py` and the browser
model suite. They cover exact RGBW/MROL source preservation, cover/valve and tilt
bindings, native cover classes, ID suffix safety/collisions, inactive slots,
unsupported revisions, ambiguous command/feedback ownership, trusted discovery
limits for new slots in both new and existing modules, old inventory projection,
and draft migration. Real HA reload tests preserve registry identities while
changing/restoring tilt metadata and verify the experimental flag boundary.
All physical CAN writes remain captured by the test fixture.

Disposable browser acceptance on HA 8125 with synthetic MQTT creates RGBW, blind,
garage, and valve entities using the panel's compiler and reviewed transaction.
It checks saved browser drafts, source binding review, actual HA RGBW/tilt features,
cover classes, stable custom entity IDs/preferences, rollback, and conversion of an
existing cover to a valve followed by undo. Desktop/mobile layouts and readable
name fields are checked. No HA device-service calls or browser errors occur;
this is not physical hardware acceptance. Private evidence uses `specialized-*`.

Final regression verification on 2026-12-04 passed 541 Python tests on HA
2026.11.0 and another 541 on local Core 2026.12.0.dev0, plus 51 browser-model
tests. Ruff, formatting, and whitespace checks passed. No commits, pushes,
library changes, dependency-pin changes, or releases were created.

The final HA 8124 check loaded three RGBW and four MROL specialized editors.
The complete 43-module configuration compiled unchanged before any browser edits.
A separate read-only Chrome scenario renamed one RGBW light and changed one motor's
class/tilt in its disposable browser draft, reviewed exactly two resource changes,
and discarded them without an apply/service command. The source and full entry
data, including connection settings, remained unchanged. All 563 entity records and
45 device records retained IDs/preferences (only routine device `modified_at` was
excluded). The transaction journal and stored discovery inventory retained their
SHA-256 hashes. MQTT was connected; ordinary HA 8123 remained reachable. Temporary
HA 8125 and its synthetic MQTT peer were stopped. Private receipts/screenshots use
the `specialized-*` prefix under `.dev-config-localconfig/panel-preview/`.

`tests/test_panel_touch.py` covers all five supported M-DOT models, agreement with
the published library's field limits, exact source/YAML round trips, preservation
of custom resource IDs and gesture timing, new field/surface/buzzer creation,
ID collisions with legacy state resources, duplicate/occupied slot rejection,
unsupported models and malformed references, and actual HA apply/reload/undo
with unchanged registry preferences and captured physical I/O. Frontend tests
cover per-field/domain layout, inactive proposals, old generic-draft migration,
flags/additional functions, and explicit table-selection edits. The follow-up
legacy M-DOT-15 restriction rejects new symbol/status/buzzer proposals on the server
while preserving imported entries, inactive proposals, and new touch events.
Frontend checks retain old pending proposals so the user can disable them and
prevent re-enabling unavailable outputs.

Before the table split and legacy-output restriction, on 2026-12-04, 560 Python
tests passed in each HA environment and 54 browser-model
tests passed. Disposable Chrome acceptance with synthetic MQTT on HA 8125 created
field-15 event/symbol/status entities and a module siren, exercised mixed and full
column selection, saved/reloaded the browser draft, reviewed bindings, applied
and restored, then renamed an existing custom-ID touch resource without changing
its nondefault gesture thresholds or user registry preferences. Desktop/mobile
layouts passed without page errors or device-service calls. Evidence uses `touch-*`
in the private preview directory; physical hardware acceptance remains separate.

That earlier preview verification loaded field tables for the configured M-DOT-4, M-DOT-15,
and M-DOT-2. The complete 43-module source compiled unchanged. A read-only Chrome
scenario reviewed one new field-15 symbol proposal and discarded it without any
apply/service command. Full entry data, including connection settings, stayed
unchanged. All 563 entity records and 45 device records retained IDs/preferences;
only routine device `modified_at` was excluded. Transaction journal and discovery
inventory SHA-256 hashes were unchanged. MQTT was connected and ordinary HA 8123
remained reachable. Temporary HA 8125 and its synthetic MQTT peer were stopped.
No commits, pushes, library/dependency changes, or releases were created.

The M-DOT table-split follow-up passed 60 targeted Python tests on local Core
2026.12.0.dev0 and 55 frontend-model tests. A read-only Chrome scenario on HA 8124
verified the separate tables, bulk/mixed selection, section state after edits,
legacy-output restrictions, desktop/mobile layout, and a full-source no-op review
after reload. No browser errors, HA apply requests, or device-service calls were
recorded. Entry data, all 556 Ampio entity records, 44 associated device records
(excluding device `modified_at`), transaction history, and discovery inventory
were preserved. Evidence uses `mdot-tables-*` in the private preview directory.

The uniform-exposure follow-up passed 72 targeted Python tests on local Core
2026.12.0.dev0 and 58 frontend-model tests. Coverage includes exclusion and draft
re-enabling across resource kinds, independent function/exposure selection on all
four output profiles, old `none`-role migration, shared imported resource exposure,
and protected generic groups. Read-only Chrome acceptance checked exposure controls
for all 462 rendered existing-resource rows across 43 modules, toggled available
controls off and on, and reviewed the unchanged complete source. It also checked
the `≈` legend, output function changes while exposure remains off, and a visible
sticky exposure column during mobile horizontal scrolling. No browser errors,
HA apply requests, or device-service calls occurred. Entry data, all 556 Ampio
entity records, 44 associated device records (excluding routine `modified_at`),
transaction history, and discovery inventory were preserved. Private evidence
uses `entity-exposure-*`; HA 8124 remains running for user acceptance.

The compact exposure-column follow-up was verified in read-only Chrome across
all 43 modules and 467 rendered existing-resource rows. Actual column widths
were 64–68 px; table controls retained native checkbox accessibility without
repeated Yes/No text. Desktop and mobile screenshots, horizontal-scroll visibility,
draft exposure reversal, and a complete-source no-op review passed. There were no
page errors, HA apply requests, or device-service calls. The current entry data,
561 Ampio entity records, 44 associated device records, transaction history, and
discovery inventory were preserved (excluding routine device `modified_at`).
Private evidence uses `exposure-compact-*`. This was a frontend presentation change;
no new hardware acceptance or backend regression run is claimed.

The subsequent Home Assistant icon heading passed the same read-only Chrome
checks across 43 modules and 467 rendered existing-resource rows. Actual column
widths were 56–60 px. The native icon resolved to a rendered SVG, with an accessible
label and tooltip; desktop/mobile screenshots and exposure toggling passed without
page errors, HA apply requests, or device-service calls. Entry data, all 561 Ampio
entity records, 44 associated device records, transaction history, and discovery
inventory were preserved, excluding routine device `modified_at`. Private evidence
uses `exposure-logo-*`; this remains an unreleased frontend presentation change.

The area-icon follow-up passed 32 panel-backend tests and 58 frontend-model tests
on the local stack. The bootstrap test verifies area names/icons, a missing icon,
and read-only registry behavior. Read-only Chrome acceptance checked 547 area
selectors across 43 modules, actual registry icons in fields and navigation,
selection changes, module-area inheritance, unknown-name/missing-icon fallback,
the shortened exposure tooltip, and desktop/mobile layout. Complete-source review
was unchanged, with no page errors, HA apply requests, or device-service calls.
Entry data, all 561 Ampio entity records, 44 associated device records, transaction
history, discovery inventory, and the area registry were preserved, excluding
routine device `modified_at`. HA 8124 was restarted and remains available for user
acceptance; evidence uses `area-icons-*` in the private preview directory.

The branding follow-up passed 32 panel-backend tests, including one-time static
route/extra-module registration and the admin-only sidebar's custom icon. Read-only
Chrome acceptance started on the ordinary dashboard in a fresh browser context:
the Ampio sidebar icon rendered before opening the panel. It verified the original
PNG header image, retina/vector asset availability, the simplified list for all 43
modules, retained area selectors, and desktop/mobile/dark panel layouts. No page
errors, HA apply requests, or device-service calls occurred. Entry data, all 561
Ampio entity records, 44 associated device records, transaction history, discovery
inventory, and the area registry were preserved, excluding routine device
`modified_at`. Existing brand PNGs were unchanged. Private evidence uses
`panel-branding-*`; the restarted HA 8124 remains running for user acceptance.

The module-identity follow-up passed 23 discovery-backend tests and 61 frontend-model
tests. Coverage includes protocol persistence/reload, effective-address aliases,
model mismatches, ambiguous addresses, missing/invalid wire values, zero, new-module
proposals, and metadata updates without changing editable profiles. One live scan
through the existing metadata-command allowlist refreshed only the discovery
catalogue: all 61 discovered modules reported a protocol. Read-only Chrome checked
PCB/protocol rows for all 43 configured modules, including M-DOT-15 Salon at PCB 2 /
protocol 11, desktop/mobile layout, fresh status replacing deliberately stale
client metadata without losing a pending draft, and an unchanged full-source
review. There were no page errors, HA apply requests, or device-service calls.
Entry data, all 561 Ampio entity records, 44 associated device records, transaction
history, and the area registry were preserved, excluding routine device
`modified_at`; the discovery cache changed as intended. HA 8124 remains running.
Private evidence uses `module-identity-*`. Identity reads do not constitute LED,
buzzer, or other actuator-command acceptance.

The MSERV grouping follow-up passed 64 frontend-model tests. New coverage checks
grouping and ordering by physical bindings, separate flags, unchanged HA domains,
inactive discovery inputs, retention of old draft edits, measurements, mixed
bindings, and additional-function de-duplication. Read-only Chrome acceptance
checked both configured MSERVs: the first has eight outputs (six feedback sensors
and two switches), eight inactive input proposals, and thirteen flags; the second
has two output switches, eight inactive input proposals, and one flag. It verified
section-scoped bulk selection, persistent disclosure state, metadata/exposure edits
and reversal, desktop/mobile layout, and other module editors. A test draft review
added one input, excluded one output, and renamed one feedback sensor without an HA
save. The final complete-source review was unchanged, with no page errors, HA apply
requests, or device-service calls. Entry data, all 561 Ampio entity records, 44
associated device records, transaction history, discovery inventory, and the area
registry were preserved, excluding routine device `modified_at`. Evidence uses
`mserv-layout-*`; HA 8124 remains running. No backend, library, or physical-command
change is part of this frontend grouping.


### Wired-input event mode (local, unreleased)

The local library extension passed 136 targeted tests across input-button,
touch-button, touch-panel model, and M-DOT-15 suites. New cases cover bounded
`binout`/`bin` inputs on ordinary module models, duplicate ownership, resource
identity, invalid output/flag/compound bindings, strict M-DOT limits, and MROL
raw `FE 0F` / `FE 1B` frame replays with press/release/long/double gestures. The
synthetic transport rejects actuator commands. These tests are library-only and
do not establish physical acceptance of an actual wired button.

The integration passed 59 compiler/input/touch tests, then 72 input-event,
specialized-profile, event-platform, touch-model, and panel tests. The new HA
transaction test converts a binary input into a real event entity, delivers
binary-state transitions without physical I/O, verifies event types and release,
and restores the original custom entity ID/name/device identity through undo.
All mocked transport sends remain unused. Frontend model tests passed 67 cases,
including mode changes, unchanged names/areas/exposure/bindings, save/reload,
reverse conversion, icon/domain selection, duplicate events, and invalid banks.
Ruff and Prettier checks passed for the affected files.

After restarting only HA 8124 with the editable local aioampio, read-only Chrome
acceptance checked MROL `0x0000196A`: four input selectors, binary-to-event mode,
updated entity-ID preview, unchanged motor mappings, browser save/reload,
reverse conversion, capability gating, and desktop/mobile layout. Complete-source
review contained 43 modules and 428 entities. Converting input 1 added one event
and removed one binary sensor; parsing the generated YAML confirmed that this
was the only source change. Reverting the draft compiled the source unchanged.
There were no browser page errors, HA apply requests, or device-service calls.

Entry data, all 561 Ampio entity records, 44 associated device records, transaction
history, discovery inventory, and the area registry were preserved, excluding
routine device `modified_at`. HA 8124 remains loaded and connected to MQTT; HA
8123 was untouched and remained reachable. Private screenshots/receipts use
`input-buttons-*` in `.dev-config-localconfig/panel-preview/`. No release,
version bump, commit, or push was performed. Physical wired-button acceptance
remains a manual user test after reviewing and applying the desired conversion.


### Per-input gesture settings (local, unreleased)

The gesture-editor follow-up passed 70 targeted Python tests across compilation,
input conversion, M-DOT slots, and HA transaction undo, plus 70 frontend-model
tests. Eleven new compiler cases cover explicit/default/omitted thresholds,
metadata-only review, trusted new M-DOT slots, integer types, and both timing
bounds. The HA conversion test now verifies that custom thresholds reach the
actual button resource and that undo restores the previous registry identities.
Frontend cases cover imported timing, legacy draft hydration, specialized-row
save/reload, invalid-value rejection without partial edits/storage writes, and
retention across input-mode changes without enabling an excluded entity.
Ruff, Python formatting, and Prettier checks passed for the affected files.

Read-only Chrome acceptance on HA 8124 verified M-DOT and MROL controls, cancel
without a draft edit, focus restoration, invalid values retaining the dialog,
custom thresholds, restoring defaults and cancelling, browser save/reload,
keyboard Enter/Escape, and desktop/mobile layout. Complete-source review of 43
modules and 428 entities reported exactly one changed entity for a timing edit.
A separate draft converted MROL input 1 and set its timing. Parsing both YAML
reviews and comparing the entire source confirmed no unrelated changes. Resetting
the disposable browser draft compiled the source unchanged. No page errors, HA
apply commands, or device-service calls were recorded.

Entry data, all 561 Ampio entity records, 44 associated device records, transaction
history, discovery inventory, and the area registry were preserved, excluding
routine device `modified_at`. HA 8124 was restarted and remains connected to MQTT;
ordinary HA 8123 remained reachable and was not restarted. Private screenshots
and receipts use `gesture-settings-*` under the ignored preview directory. This
stage needs no further aioampio change and creates no commit, push, or release.
Physical gesture timing acceptance remains a manual user test.


### Consistent motor and M-DOT bulk selection

The selection follow-up passed all 70 existing frontend-model tests, JavaScript
syntax validation, and Prettier checks. Selection header/cell rendering now shares
one implementation across ordinary, motor/RGBW, and M-DOT tables. Select-all reads
only selectable rows in its own table, retaining selections elsewhere; header
checkboxes reflect partial selection. Specialized column widths use cell classes
rather than positions so the added selection column retains existing layout.

Read-only Chrome acceptance on HA 8124 checked MROL row selection, partial/all
headers, shared-area assignment, numbered names, and independence from the extra
input table. On M-DOT-4 it checked independent button/symbol/status scopes, bulk
area/name edits, and unchanged exposure. It also checked the legacy M-DOT-15
restriction, MSERV section selection regression, desktop/mobile layout, and a
complete-source review after undo. Each draft bulk edit changed exactly two
entities without additions/removals. The final review of 43 modules and 428
entities was unchanged, with no page errors, HA apply commands, or device-service
calls. Private evidence uses `bulk-selection-*` in the ignored preview directory.

Entry data, all 561 Ampio entity records, 44 associated device records, transaction
history, discovery inventory, and the area registry were preserved, excluding
routine device `modified_at`. HA 8124 remains running and connected to MQTT;
ordinary HA 8123 remained reachable and was not restarted. No commit, push,
library change, or release was made in this follow-up.


### Bulk HA exposure

The bulk-exposure follow-up passed 72 frontend-model tests, JavaScript syntax
validation, and Prettier checks. New regressions reject nonboolean form patches
before any row mutation, round-trip selected output exposure without changing
other metadata, reject a mixed available/unverified M-DOT-15 enable operation
atomically, and retain exclusion for old unverified proposals. The toolbar
explicitly converts its string values to booleans; selecting its empty choice
performs no action. The existing model handles synchronized physical views of
one entity and the server retains full configuration validation.

Read-only Chrome acceptance checked strict false/true conversion, exclusion and
restoration of two MROL motors, mixed current exposure, unchanged unselected
rows, browser draft save/reload, independent M-DOT button exposure, an MSENS
regression, and an older unverified M-DOT-15 browser proposal. Bulk enabling was
disabled for the mixed unavailable selection while exclusion remained available.
The toolbar fit the mobile viewport. Review on the current 42-module/420-entity
source removed exactly two selected resources; parsing the full YAML confirmed
that no unrelated definitions changed. Restoring exposure compiled the source
unchanged. No page errors, HA apply requests, or device-service calls occurred.

During acceptance, a separate committed YAML import at 2026-12-04T18:19:24Z changed
the HA source from 43 to 42 modules. The initial baseline comparison detected the
concurrent change and was not reported unchanged. Reconstructing the transaction's
previous data matched the original entry-data digest; current entry data exactly
matched the committed import. The imported configuration was retained. A fresh
baseline after that import and a final browser smoke test matched entry data, all
551 entity records, 43 associated device records, transaction history, discovery
inventory, and the area registry, excluding routine device `modified_at`.

HA 8124 remains loaded and connected to MQTT; ordinary HA 8123 remained reachable
and was not restarted. Evidence uses `bulk-exposure-*` in the ignored preview
directory. This follow-up made no further library changes, commits, pushes, or
releases, and did not apply any browser draft to HA.


### Bulk editing flags and Satel alarm zones

This follow-up passed 80 frontend-model tests, JavaScript syntax validation, and
Prettier checks. Eight new regressions cover selection references across resource
collections, mixed area/exposure edits, whole-operation rejection for invalid
classes or missing references, locked-zone guards, stable flag numbers/alarm
bindings, browser save/reload, numbered names, ordinary output/group guards, and
motor-role identity preservation. A copy is validated before mutating live draft
resources; flags/zones continue to use their existing editor validation.

Read-only Chrome acceptance on HA 8124 checked flag selection and partial headers,
bulk names/areas/classes/exposure, mixed ordinary-row/flag area edits, independent
select-all scopes, and exactly one toolbar beside the current collection. It
verified Satel zone names/areas/exposure, saved flag/zone drafts after reload,
removing a selected new flag, mobile layout, and restoring an unchanged complete
source. Separate checks verified the Flaga/Strefa default naming prefixes and
rejection of an empty prefix without draft changes. No page errors, HA apply
commands, or device-service calls occurred.

The 42-module/420-entity source review changed two flag metadata records, or four
records for the combined saved flag and zone draft, without additions/removals.
Parsing and comparing the entire generated YAML confirmed only the intended
metadata edits; physical bindings and native IDs were preserved. The final source
compiled unchanged. Entry data, all 551 Ampio entity records, 43 associated device
records, transaction history, discovery inventory, and the area registry matched
the baseline, excluding routine device `modified_at`. HA 8124 remains loaded and
connected to MQTT; ordinary HA 8123 remained reachable and was not restarted.
Private evidence uses `collections-*` in the ignored preview directory. No library
changes, commits, pushes, releases, or HA configuration writes were made.


### Bulk motor function, cover class, and tilt

The motor bulk-editor follow-up passed 84 frontend-model tests and 21 existing
specialized compiler/HA tests. New frontend regressions cover cover classes and
tilt, excluded-row exposure remaining independent of function, stable native IDs,
untouched inputs/flags/other motors, saved motor-role drafts, nonboolean tilt
rejection, mixed cover/valve class/tilt rejection, combined role/class validation,
and whole-operation rejection when a selection includes extra inputs or flags.
JavaScript syntax and Prettier checks passed.

Read-only Chrome acceptance on HA 8124 checked MROL `0x0000196A`: setting/clearing
cover classes, bulk tilt exclusion, unselected motors, independent exposure,
cover-to-valve review, saved browser draft reload, mixed cover/valve controls,
returning to covers and explicitly enabling tilt, extra-input control guards,
and desktop/mobile layout. Separate binary-sensor checks verified that bulk
class clearing remains available. The no-action class placeholder is distinct
from removing the explicit class. No page errors, HA apply commands, or
device-service calls occurred.

Review on the 42-module/420-entity source changed exactly two existing covers
for the class/tilt edit. Converting those two to valves added two and removed two
resources with their native IDs preserved. Parsing and comparing the entire YAML
confirmed only the intended class/tilt and domain changes, with unchanged names,
areas, position/relay mappings, other motors, inputs, and flags. Resetting the
browser draft compiled the source unchanged.

Entry data, all 551 Ampio entity records, 43 associated device records, transaction
history, discovery inventory, and the area registry matched the baseline,
excluding routine device `modified_at`. HA 8124 remains loaded and connected to
MQTT; ordinary HA 8123 remained reachable and was not restarted. Private evidence
uses `motor-bulk-*` in the ignored preview directory. No further library changes,
commits, pushes, releases, or HA configuration writes were made. Physical motor
control acceptance remains separate from these configuration-only checks.

### Durable floors and areas

Location bindings retain each legacy YAML ID together with the local HA registry
ID and creation time. Regression coverage includes rename/move and integration
reload, rehydration from persisted entry data, deletion and slug reuse, references
without area definitions, flat `floor_name`, outdoor rooms, normalized name
matching, ambiguous IDs/names, inert import conflict review, missing-area apply
guards, stale location previews, and adding locations through configuration
transactions. Undo leaves shared HA registry locations in place. Change reports
compare individual location fields and ignore list ordering instead of embedding
entire floor/area JSON documents.

Read-only Chrome acceptance on HA 8124 verified floor-grouped area selectors,
the native HA settings shortcut, explicit refresh retaining a dirty browser
draft, and an actual backend import preview with conflicting floor/icon metadata.
The resulting YAML retains HA metadata and the preview shows the resolved values.
Desktop and mobile screenshots were visually inspected. No page errors, HA apply
commands, registry mutation commands, or device-service calls occurred.

Controlled preview process restarts retained the source configuration, all
551 entity records and their IDs/preferences, 43 device records/preferences,
and the complete HA area/floor registry. The new bindings persisted for 17 areas
and two floors. The bridge remained loaded and connected to the existing MQTT
server; ordinary HA on 8123 was not restarted. Private preservation and browser
evidence uses `location-preservation-*` and `locations-*` in the ignored preview
directory. Metadata backups are under the ignored
`backups/location-bindings-20261204-221855/` directory.

The empty-configuration/discovery/manual-configuration end-to-end acceptance
was subsequently completed; see [the acceptance report](docs/release-acceptance.md).
The location checks alone do not constitute physical device-control acceptance. No commits, pushes, or releases
were made.

Final regression results for this stage: **614 passed** on the local Core checkout
with the candidate aioampio library, **606 passed / 8 skipped** on HA 2026.11.0
with published aioampio 2.8.0, and **84 passed** frontend-model tests. The eight
minimum-environment skips concern unavailable local library extensions. Ruff,
JavaScript syntax, Prettier, and Git whitespace checks passed.


### Empty configuration, discovery, manual setup, and cold restart

The packaged-candidate acceptance completed on 2026-12-05: native MQTT setup
without YAML or experimental environment flags, explicit discovery of five
synthetic modules, manual configuration of 15 resources in the panel, browser
draft reload, reviewed apply, actual HA process restart, active YAML export, undo
to an empty configuration, and reimport through the file picker. IDs/preferences
survived the cold restart; explicit cleanup on undo removed introduced records
while retaining shared HA locations. Reimport restored the same entity IDs by
native unique ID. The peer observed only 14 permitted discovery metadata queries
and no control requests. Detailed artifacts, fixture caveats, versions, and scope
are recorded in [the acceptance report](docs/release-acceptance.md). No source
changes were needed for this gate, and no commits, pushes, or releases were made.


### Compact change reviews

The review now groups all module metadata in one record. Added/removed modules
retain their settings without being counted again as changed; functional-resource
records remain individually reviewable. Existing module edits retain every changed
field in a single record. Added/removed values use a single-value presentation,
while actual edits retain before/after comparisons.

Three new regression cases cover whole-module addition/removal, accurate counters,
source/YAML preservation, grouped existing-module fields, and independent added,
removed, and changed resources. The complete suites passed with 617 tests on local
Core and 609 passed / 8 skipped on minimum HA; 84 frontend-model tests passed.
Chrome acceptance on the packaged synthetic stack verified 25 additions or removals
with zero phantom edits, five unique module records, four existing-module edits
grouped into one record, desktop/mobile layout, and reviewed apply/reimport. The
real-MQTT preview was exercised without HA writes or device calls; its source data,
options, entity/device identities/preferences, and HA locations matched a fresh
baseline after restart. See [the acceptance report](docs/release-acceptance.md) for
artifact hashes and private receipt paths.

### Device-class width and MRT zone settings dialog

Device-class columns in the sensor, binary-flag, and motor tables now reserve
18 rem so labels such as **Ciśnienie atmosferyczne** fit in the selected control.
The MRT table replaces inline minimum/maximum columns with a settings icon beside
each zone name. The dialog edits both limits together, validates finite values in
0–100 °C and minimum below maximum, and updates only the selected browser row on
**Save in draft**. Cancel/Escape discard temporary values; Enter saves valid
values and focus returns to the zone's settings button. Inactive zones can be
configured without being enabled.

Four new frontend regressions verify atomic invalid-edit rejection, routing and
identity preservation, inactive-zone editing, bounds, and browser draft reload.
The existing 84 model tests and the four new cases passed; 73 targeted Python
panel/compiler/gesture tests also passed. JavaScript syntax, Ruff, and Prettier
checks passed. The candidate ZIP was validated with the new relative JS dependency.

Read-only Chrome acceptance on HA 8124 measured the selected pressure-class label
at 153 px with 186 px available. It verified that MRT has no inline limit columns,
invalid and blank input handling, cancel/Escape, Enter, focus restoration, private
browser save/reload, desktop/mobile layout, unchanged M-DOT gesture controls, and
that compilation changes only the selected climate's two limits. Screenshots were
visually checked. No HA apply command, registry write, device-service call, or page
error occurred. Private receipts/screenshots use `zone-ui-*` in the ignored preview
directory. Server configuration and registry preservation are checked separately
from browser-only drafts. No library changes, commits, pushes, or publication are
part of this UI adjustment.

### Discovery name differences for configured modules

Discovery compares reported names with the active HA configuration on each status
request. Configured modules with different names remain visible in the default
results, with both values and a **Use in draft** action beside each name.
**In draft** marks the selected value; either source can be selected again.
The dialog stays open and preserves its scroll position and keyboard focus.
Missing name replies and legacy generated placeholders do not propose replacements.
Duplicate identities and mismatched models disable the copy action. Intentional
aliases remain valid; there is no automatic rename or apply.

Validation passed 67 targeted Python discovery/panel/review tests, 87 frontend
model tests, and four MRT dialog tests. Ruff and JavaScript syntax checks passed.
The validated candidate ZIP contains 56 runtime files and the new discovery
module import version.

Read-only Chrome acceptance on HA 8124 verified that CAN `0x00001965` appears
without changing the filter, comparing **Żaluzje 1** in HA with **Żaluzje 3** from
discovery. Copying changes only that module's browser draft name; compilation
reports exactly one module-name edit. Both result filters, duplicate-copy
prevention, and desktop/mobile layout were checked. No HA write command,
device-service call, or browser error occurred. A separate before/after comparison
confirmed preservation of source configuration, options, 551 entity records,
43 associated devices, and HA areas/floors, with MQTT still connected. Private
receipts/screenshots use `discovery-name-*` in the ignored preview directory.
No additional hardware scan, commit, push, or publication was performed.

The name-choice follow-up passed 88 frontend-model tests and four MRT dialog
tests. A new regression covers independent choices for two modules, returning
to the configured name, retaining custom unsaved names until a choice, and atomic
rejection of invalid sources. Chrome acceptance on HA 8124 selected and reversed
names for CAN `0x00001965` and server `0x00000002` without reopening discovery.
It verified the selected-value marker, scroll/focus preservation, unchanged
background module selection, retained choices after reopening, two name-only
review records, and desktop/mobile layout. Source configuration and HA registry
projections matched a fresh baseline; no HA writes, device-service calls, or
browser errors occurred. Private receipts/screenshots use `discovery-choice-*`.

### Compact module-list metadata

The module list combines the model code, PCB revision, and reported protocol in
one metadata line between the module name and CAN ID. Existing hardware-source
tooltips and discovery matching remain unchanged. Read-only Chrome acceptance on
HA 8124 verified three child lines and a single, fully fitting hardware line for
all 42 configured modules at desktop and mobile widths. The browser draft stayed
unchanged, with no HA write commands or browser errors. JavaScript syntax and
diff whitespace checks passed. Private receipts/screenshots use
`module-list-compact-*`.

### Clear discovery sources and output guidance

Name comparisons now label the two sources **HA** and **Ampio**, using the Home
Assistant icon and the existing Ampio brand image. Tooltips identify the active
HA configuration and the name read from the Ampio module. The output limitation
message explains that adding new outputs is unavailable for that module, inputs
and flags can be added, and previously configured outputs remain unchanged.
Legacy cached notes are projected into the new wording without rewriting the
inventory or requiring another hardware scan.

Validation passed 65 targeted discovery/panel Python tests, including a cached-note
regression, Ruff, JavaScript syntax, whitespace, and release ZIP validation.
Read-only Chrome acceptance checked both labels/icons, the loaded brand image,
source tooltips, updated cached guidance, and desktop/mobile layout. No browser
errors or HA write commands occurred. Source configuration, options, 551 entity
records, 43 devices, and HA locations matched a fresh baseline after restarting
only preview HA 8124; MQTT remained connected. Private receipts/screenshots use
`discovery-labels-*`. No hardware scan, commit, push, or publication was performed.

### First-import floor and per-resource area assignments

An initial URL import into the fresh HA 8126 reproduced two location bugs: the
three default onboarding areas matched by name but kept an empty floor, and
explicit resource areas affected entity IDs without setting their HA registry
areas. The latter made resources inherit the physical module's location.

First binding now fills an area's missing floor while retaining IDs, creation
identity, icons, and existing nonempty assignments. The reviewed file-import path
retains the declared parent and shows the planned assignment without registry
writes. Bound areas still preserve later moves and explicit floor removal.
Shared entity setup assigns a resource's explicit area on first creation across
platforms; absent resource areas continue to inherit from the device. Existing
registry overrides, including `None`, survive reloads. The former masked-group
special case now uses the shared behavior.

Five new regression cases cover nested/flat imports of onboarding rooms, the
native URL path, areas across nine entity types, inherited resources, stable
identities, HA area renames, and manual overrides. The complete local Core suite
passed **631 tests**. A separate run with the packaged aioampio 2.9.0 used by
HA 8126 passed **49 targeted tests**. Ruff, formatting, JavaScript syntax,
whitespace, and candidate ZIP checks passed.

Only HA 8126 received the updated candidate. Its existing test data was repaired
through native registry APIs: Kitchen/Living room to Ground, Bedroom to Upper,
and 287 empty explicit entity-area assignments. Of those, 268 had an incorrect
effective area; the others coincidentally inherited the configured room. Native
registry IDs, entity IDs, device links, configuration, options, visibility,
disabled preferences, and unrelated locations were preserved. Expected area
`modified_at` changes were limited to the three corrected floor assignments.
The final live audit checked all **420 configured resources**, with **zero area
mismatches**, all **11 MRT climates** assigned to their configured rooms, and
MQTT connected. The **59 hidden light members** exactly match the YAML's nine
`members_visible: false` groups; their visibility was not changed. No physical
commands, commits, pushes, or publication were performed. Private backups and
receipts are in `.dev-config-import-test`, including `floor-import-*`,
`resource-area-*`, and `entity-visibility-audit.json`.

Native frontend acceptance also confirmed **Ogrzewanie korytarz** has **Korytarz**
in the entity list's Area column while retaining its **Zegar Ogrzewanie** device.
The automatic Overview dashboard was visually checked: Salon/Kuchnia are under
Parter, Sypialnia is under Piętro, and Ogród remains outside a floor. The native
entity-list check completed without browser errors or device-service calls.

### Final beta import, editing, persistence, and upgrade gate

See [the full acceptance record](docs/release-acceptance.md#full-source-import-editing-and-upgrade-gate-2026-12-05)
for the isolated HA 8127/8128 scenarios and candidate artifact digest. Native URL
import checked 42 modules, 420 resource areas, 550 registry records, 17 areas, and
two floors. No first-import location repairs were needed. Reviewed browser edits
covered existing MRT resource/module areas, return to inheritance, and reversible
MSENS exposure. Disabled definitions remain editable and export as
`ha_enabled: false`; inactive discovery proposals remain absent.

Cold restart compared parsed configuration plus complete projections of native
entity preferences/identities, devices, areas, and floors. Raw YAML key order may
change when HA serializes config entries and is not used as a content comparison.
File upload and reviewed undo preserved existing entity IDs. Upgrade from 0.13.0
with aioampio 2.8.0 retained all 550 registry records, including a custom entity
ID, name, icon, and USER disable. This is synthetic transport acceptance;
physical device control and public HACS installation remain separate gates.

New regression tests exercise explicit existing-area edits, concurrent native
area changes, failed-commit rollback, journal replay, later manual choices, nine
platforms' exposure round trips, USER disables, strict exposure flags, missing
resource-list preservation, and legacy qualified-ID compatibility. Normal reloads
preserve unchanged registry overrides. The final complete suites pass 652 tests
on both HA 2026.11.0 with the packaged library and local development Core, plus
88 frontend-model tests and four MRT dialog tests. Ruff and whitespace checks
pass.

The retained minimum-HA matrix was also exercised with verified public library
wheels: 1.0.2 (344 passed), 2.0.2/2.1.0 (362 each), 2.2.0 (385), 2.3.0 (387),
2.4.0 (446), 2.5.0 (451), 2.6.0 (542), 2.7.0 (586), and 2.8.0 (612).
Unsupported feature tests are skipped by library capabilities. Full-source
fixtures that include panel lights require those library models; MQTT onboarding
requires the MQTT transport. The optional discovery CLI is unavailable in this
matrix, so discovery tests require the packaged 2.9.0 API. The manifest still
pins 2.9.0; older cases protect existing compatibility behavior. Public library
publication, remote CI across both HA matrix variants, and HACS beta installation
remain release gates. Private matrix logs are under `/tmp/ampio-final-matrix/`.

### Released Home Assistant 2026.12 button compatibility

On 2026-12-05, the latest published December Core and matching official fixtures
were both **2026.12.0**. A new isolated virtual environment installed those exact
packages and the aioampio 2.9.0 candidate wheel, without editable Core/library
imports. The complete integration suite passed **652 tests**. Four additional
diagnostic cases exercised the released trigger engine and real event entities
with captured physical I/O. M-DOT-4 and both MROL input banks produced working
`event.received` automations for `press`, `release`, `long_press`, and
`double_press`. No physical control commands were sent.

Compatibility with existing behavior does not imply support for the new native
button automations. Released HA rejects the current declared Ampio event types
for `button.pressed` (single and double), `button.held`, and `button.hold_ended`;
its held condition also excludes these entities. Independent positive controls
using standard event types passed, confirming this is an event-contract gap.

The [revised event contract](https://contributors.home-assistant.io/blog/2026/11/09/button-event-types-revised/)
separates physical transitions from resolved gestures. The
[standard event documentation](https://contributors.home-assistant.io/core/entities/event/#standard-event-types)
allows custom event types, requires resolved `SINGLE_PRESS` support before
declaring `MULTI_PRESS`, and forbids synthesizing standard gestures with timers
in the mapping adapter. Current aioampio recognizes long/double gestures locally
and emits no resolved single-press event. Renaming its current types would not
establish conformance. Standard button adoption needs a separate design that
retains existing automation behavior and reports only supported semantics.

A temporary clone of the synthetic 42-module configuration also ran the exact
58-file beta ZIP under released Core on port 8128. MQTT connected, YAML export
worked, and all 550 registry identities and user preferences were preserved.
The user's HA instances were not upgraded. The original beta archive and event
implementation were unchanged. Private evidence is under
`/tmp/ampio-ha-202612-check/`, including `full-tests.log`, `button-tests.log`,
`buttons-model-*.json`, and `runtime-audit.json`.

Read-only Chrome checks loaded all 42 modules and the M-DOT editor at desktop
and mobile widths. The completed run had no page errors, unhandled rejections,
device-service calls, configuration saves, or discovery requests. An initial
native frontend error was traced to `recorder/info`: the minimal clone lacked
`recorder`. Enabling that HA component in the clone resolved the error without
changing Ampio. Its copied native HTTP port also had to be changed independently
of YAML before startup. Missing host camera acceleration and an unrelated copied
Google Translate entry remained test-environment observations, outside Ampio.
The combined private receipt is `report.json`; the temporary 8128 clone was
stopped after verification. No runtime source, public release, or user's HA
installation was changed by this compatibility audit.

### HA 2026.12 event implementation: 0.14.0b2

The next local beta implements standard `press_start` / `press_end` events for
all panel and wired-button entities, preserving their IDs. The user explicitly
waived legacy automation compatibility; existing `press` and `release` filters
must be updated. Local `long_press` / `double_press` remain custom gestures.
An actual HA `button.pressed` automation test proves one action per release;
native hold/multiple-press capabilities are not advertised for these sources.

Satel motion settings now offer an opt-in event companion while retaining the
binary sensor. Regression coverage verifies a first active baseline, repeated
active snapshots, clearing, independently disabled primary sensors, reviewed
addition/undo, re-enabling with the same registry identity, metadata/identity
validation, and module recovery. A newly identified recovery case ensures that
a fresh clear report equal to the pre-gap value is delivered as a baseline;
only the relevant decoded cache entry is invalidated, with no synthetic packets.
Both initially active and initially clear recovery paths are covered.

Full suites pass **665 tests** on released HA 2026.12.0 and **665** on the pinned
development Core. Frontend suites pass **90 model tests and four MRT dialog
tests**. Previous-library compatibility on minimum HA passed 624 tests with
aioampio 2.8.0 and 352 with 1.0.2 before the last targeted recovery fix; a final
2.8.0 event/lifecycle run passed 17 tests. Unsupported feature cases are skipped.
Ruff, formatting, JavaScript syntax, workflow parsing, and ZIP validation pass.

The isolated runtime on HA **8128** uses its own synthetic broker on **18888**.
Browser controls tested cancelling/enabling motion events, reviewed apply,
retained settings, downloaded YAML, native ID preview, and desktop/mobile layout,
without page errors or device-service calls. Actual incoming MQTT/CAN records
produced one detection from an active/clear/active/repeated/clear sequence and
standard press/release events; the primary sensor retained clearance. Cold
restart preserved all 551 registry identities/preferences and the full YAML.
The initial configuration has 550 records; exactly one motion companion was added.

Private evidence is under `/tmp/ampio-events-acceptance/`, including
`browser-report.json`, `runtime-report.json`, `cold-restart-report.json`, and
the exported `motion-export.yaml`. The exact final archive is `ampio.zip` in
that directory, version 0.14.0b2, with 60 runtime files. It requires HA 2026.12.0
and the aioampio 2.9.0 candidate wheel. The user's instances on 8123–8127 were
not upgraded or reconfigured by this stage. Physical acceptance, library
publication, remote CI and HACS beta installation remain separate release gates.

Final MQTT recovery acceptance explicitly stopped the dedicated broker, verified
the disconnected HA state, restarted the broker, and observed automatic recovery.
A fresh clear/active/repeated/clear input sequence then produced exactly one
motion event and retained binary clearance. The final package preserved all 551
registry identities/preferences and exported YAML; importing that same YAML
produced zero additions, removals, or changes. Receipts are `recovery-report.json`
and `artifact-report.json`. All 60 installed files match the final ZIP, SHA-256
`f65329178d1c263a510433791c08fcbed9b20df6d6b794d422c50c90c31d73ac`.
Only the dedicated 18888 broker was interrupted. The isolated 8128 beta and its
synthetic broker remain running for further user testing.

## Published 0.14.0b2 verification (2026-12-05)

The release PR passed all 26 GitHub checks before merging. aioampio 2.9.0 was
published first, after 788 local tests, pre-commit, and Python 3.12/3.13/3.14 CI.
Its public PyPI wheel was downloaded using pip and compared with the released
source. A full integration run with that wheel passed 665 tests on HA 2026.12.0.

The published prerelease is pinned to commit
`97b7e0ccf1dfe78be896bf11dc52f09814abd004`. Stable 0.13.0 remains the default.
The public tag's README, Marketplace metadata, and manifest match the checked
source. The automated release workflow completed successfully.

The final downloaded `ampio.zip` contains **59 runtime files**. Its code matches
the tested candidate. The workflow reserialized `manifest.json` without changing
its values. The clean CI checkout also omitted the ignored local `config.yaml`
that had been included by the local builder; it is not part of the final release.
A follow-up packaging fix excludes that filename explicitly and tests identical
archives with and without local YAML. This packaging change does not alter the
published beta's runtime code or its immutable tag.

Published SHA-256 values:

```text
aioampio-2.9.0-py3-none-any.whl
6be88d4159b5bd500489cc31dd49a24073d99ffe6ccc4da92aba19e81735972c

ampio.zip
b576c3cd24bd4ac6ed48d41a9229891feedeea867a6f8ef46d221b97fd848181
```

The isolated 8128 instance was stopped and its component directory moved aside.
Only the downloaded public ZIP was extracted into a new directory, without the
legacy YAML or source shadowing. Cold startup with the public wheel retained
all 551 registry identities/preferences and the full active configuration.
Incoming synthetic MQTT records again produced one Satel motion event and
`press_start`/`press_end` button events, preserving binary clearance and emitting
no device-control frames. This is packaged synthetic acceptance, not physical
hardware or a completed Marketplace GUI installation. Production HA was not
changed. Private verification receipts are under `/tmp/ampio-publish-20261205/`.
