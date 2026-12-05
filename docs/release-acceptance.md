# Empty-configuration acceptance

The end-to-end gate completed on 2026-12-05 against an isolated Home Assistant
instance on `127.0.0.1:8125` and a synthetic MQTT peer on `127.0.0.1:18885`.
No physical Ampio device-control acceptance is implied by these results.

## Candidate under test

- Home Assistant **2026.11.0**, Python **3.14.10**.
- Integration **0.14.0b1**, installed from the extracted `ampio.zip`, not a source
  symlink. Every installed runtime file was compared with the ZIP after testing.
- `aioampio` **2.9.0**, installed from its candidate wheel. Imports of the separate
  `ampio_discovery` CLI package were explicitly prohibited in the test environment.
- No `AMPIO_EXPERIMENTAL_*` environment flags and no dependency-install bypass.
  The normal config flow persisted the panel opt-in and write settings.
- No initial Ampio entry, YAML configuration, modules, floors, or areas.
  Authentication was prepared independently of the integration test.

Artifact SHA-256 values:

```text
ampio.zip
25ba517b18b5c48be98f82b6703361234b497b209aed3f1866993c0bb576b4f2

aioampio-2.9.0-py3-none-any.whl
8b3fc590b4f7f1bb03bb9d0f00e7f97dd09535d2b6b794c663dc31e5c624c402
```

These are local candidates; this acceptance did not publish either package.

## Executed workflow

1. Open HA's native Add integration dialog. Select MQTT and the beta configuration
   panel explicitly. Enter the loopback broker and `release/in` / `release/out`.
   No YAML URL is requested. Follow the completion link to the empty panel.
2. Confirm zero modules, a connected bridge, and configuration writes enabled by
   entry options. Connection setup alone produces no CAN requests.
3. Create two floors and three areas in native HA: Salon test on Parter test,
   Łazienka test on Piętro test, and Ogród test without a floor.
4. Start discovery explicitly. Verify factory IDs `0x900..0x904` resolve to the
   configured CAN addresses `0x1101..0x1105`, with the expected model/PCB metadata.
   Add every module using **Add to draft**; all proposed resources start inactive.
5. Configure the following resources through actual panel controls, save the
   browser draft, and reload the browser before applying anything:

| Module | Manually enabled configuration |
| --- | --- |
| MSENS, `0x1101`, PCB 1 | Temperature, humidity, moisture-class binary flag; relative pressure remains excluded. |
| MREL, `0x1102`, PCB 5 | Two individual lights, a physical switch, a native group of those lights, and a switch flag. |
| MRT, `0x1103`, PCB 3 | Two climate zones; the second overrides the module area and has limits of 10–28 °C. |
| MROL, `0x1104`, PCB 2 | Blind with tilt, valve, and an input exposed as button events with thresholds of 1250/650 ms. |
| M-DOT-4, `0x1105`, PCB 1 | Button events with thresholds of 1300/550 ms and one backlight entity. |

6. Review the generated YAML: **5 modules / 15 functional resources**. Confirm and
   apply through the panel. Verify the resulting 34 HA registry records: 15
   functional resources and 19 bridge/module diagnostics, associated with six
   devices including the bridge.
7. Check live HA metadata without issuing commands: blind class and tilt support,
   climate temperature limits, both event entities' four event types, connection
   status, and both custom gesture thresholds.
8. Download the active YAML through the panel. Validate it with the installed
   library and compare it with the applied review. It includes both floors and all
   three referenced areas, with no broker credentials or connection settings.
9. Stop the HA process and start a different process against the same storage,
   package, and wheel, again without environment flags. Compare the complete
   projected configuration, entity UUIDs/IDs/preferences, device identities,
   locations, and gesture settings: unchanged.
10. Use **Restore previous configuration** to return to the original empty
    configuration. All five introduced modules and their records are removed;
    four bridge diagnostic entities remain. Shared HA floors and areas remain.
11. Import the downloaded YAML through the file picker, review it, and confirm.
    All five modules and 15 resources return with the same `entity_id` values by
    native unique ID. UUIDs removed by the explicit undo are correctly recreated;
    this does not assert preservation of deleted registry UUIDs.

## Results and limits

The completed Ampio manual-configuration, cold-restart, and restore/import browser
runs had no page errors or device-service calls. The MQTT peer observed exactly
14 permitted identity/name/Info3 requests during explicit discovery, with no
unexpected or control request. No discovery requests appeared after apply, cold
restart, undo, or import. The final configuration exactly matches the exported
YAML, and MQTT remains connected.

The native HA area fixture setup produced one unhandled promise rejection and
left the first room without its selected floor. Test floor/icon assignments were
therefore finalized and verified through HA's local registry WebSocket API.
The Ampio module/entity configuration itself was performed through panel controls,
without seeding YAML or injecting a project. A first read-only export snapshot
also saw an untyped frontend promise rejection; the instrumented repeat and the
subsequent cold-start and restore/import checks completed without that error.
This observation is retained rather than counted as a clean native-HA UI run.

The terminal-managed test processes were interrupted by session expiry during
fixture preparation. The stack was restarted as detached local processes before
discovery and manual configuration; the deliberate cold-restart check then used
persisted storage. This interruption is separate from the verified MQTT and
configuration behavior.

Private scripts, screenshots, receipts, the exported YAML, and combined JSON report
are under `/tmp/ampio-release-e2e/`. The combined receipt is
`acceptance-report.json`; key individual receipts are `setup-acceptance.json`,
`discovery-acceptance.json`, `manual-acceptance.json`,
`after-restart-acceptance.json`, and `restore-import-acceptance.json`.
Authentication tokens and browser profiles must remain private.

The ordinary HA on 8123 and the user's real-MQTT preview on 8124 were not written
by this workflow. The final read-only check retained the preview's source data,
options, all 551 entity identities/preferences, and all 43 device
identities/preferences. An older location baseline includes three default areas
(Bedroom, Living Room, Kitchen) absent from the current preview; that existing
difference was not reverted. The 8124 bridge remains connected.

The isolated 8125 instance is left configured for further testing with synthetic
modules. Publishing, commits, pushes, remote CI, physical control acceptance, and
installation from a published HACS release remain outside this completed gate.

## Compact review follow-up (completed)

The initial acceptance identified redundant records: a newly added module was
followed by separate **Changed** records for its initial metadata. This was fixed
on 2026-12-05. A module now has one review record with its settings; its functional
resources retain their individual records. Adding and removing a module no longer
produces metadata-edit records. Multiple metadata edits to an existing module are
grouped into one record, with each field's before/after values retained.

Added/removed settings show a single value rather than an empty-to-value arrow.
The counter tooltip clarifies that counts describe review-list items, including
modules, entities, locations, and configuration settings.

A follow-up packaged artifact, `ampio-review.zip`, was tested on the same isolated
HA and candidate library. Its SHA-256 is:

```text
aa10ac7be174705542e573d98c7dd3daff46d0f64fbdd299f24ea05af904a3e2
```

The browser test removed the synthetic five-module configuration and reimported
the saved YAML. It confirmed **25 additions / 0 changes** for the initial import
and **25 removals / 0 changes** for removal, with exactly five module records in
each review. The configuration, shared locations, and entity IDs by unique ID
were retained after reimport. A four-field edit to one existing module produced
one changed record and was discarded without application. Desktop/mobile
screenshots were inspected; there were no page errors or device-service calls.
The private receipt is `/tmp/ampio-release-e2e/review-compact-acceptance.json`.

Regression results: **617 passed** on the local Core checkout; **609 passed /
8 skipped** on HA 2026.11.0 with the published library; **84 passed** frontend-model
tests. Ruff, JavaScript syntax, Prettier, and whitespace checks passed.

The real-MQTT preview on 8124 was also checked without applying edits: changing
module name and area produced one review record, and the draft was discarded.
A fresh before/after baseline confirmed unchanged source data, options, 551 entity
records, 43 device records, and HA locations after the controlled preview restart.
No commits, pushes, or publication were performed.

## Full-source import, editing, and upgrade gate (2026-12-05)

A separate isolated HA on **8127**, with a synthetic broker on **18887**, exercised
the real URL configuration containing **42 modules / 420 functional resources**.
The source SHA-256 was
`37f9dc1e9d5975ab5043d8d35edce617269ab54f6b973e0084de2b5998f42759`.
HA 2026.11.0 loaded the extracted release ZIP and the installed aioampio 2.9.0
candidate wheel. The working directory was the HA configuration directory;
import resolution and installed-file comparisons verified that the repository
source could not shadow the packaged integration. An initial run with a
repository working directory was discarded and native import repeated.

Executed checks:

- Native URL setup into an empty Ampio installation created **550 registry
  records**. All **420 resource areas** matched their configuration. The three
  matched onboarding areas received their floors automatically, with no repair
  calls. The resulting catalogue contained 17 areas and two floors.
- Actual panel controls moved an existing MRT zone to another area, cleared its
  area to inherit its module, changed the module area, and restored both values.
  Reviewed updates changed native registry assignments without changing IDs.
- An existing MSENS temperature entity was disabled and re-enabled through the
  same editor row. Its definition and registry identity remained present; its
  state disappeared while disabled and returned after re-enabling.
- The panel downloaded YAML with `ha_enabled: false`. A cold process restart
  preserved all 550 entity identities/preferences, device identities/settings,
  areas, floors, and canonical configuration data, including the disabled row.
  The final restart used normal dependency checking with no install bypass or
  experimental environment flags. YAML key ordering changed after HA persisted
  the data; parsed content was identical.
- Uploading that file restored the disabled state. Reviewing **Restore previous
  configuration** re-enabled the same entity. The export/import/undo browser
  runs recorded no page errors, unhandled rejections, or device-service calls.
- A second isolated HA on **8128** imported the same source with integration
  **0.13.0 / aioampio 2.8.0**, then upgraded to the candidate. A custom entity ID,
  name, icon, USER disable, and every one of the 550 registry records retained
  their identity and preferences. Native onboarding emitted one untyped `Object`
  page error after setup; backend setup and upgrade comparisons passed. This
  observation is not counted as a clean native-onboarding browser run.

During test preparation the synthetic broker disconnected on a socket reset;
its test-only broadcast handling was corrected and the affected test repeated.
The peer rejects unexpected outgoing/control frames. No physical actuator or
real MQTT server was used. The user's instances on 8123–8126 were not modified
by this gate.

Private receipts and scripts are under `/tmp/ampio-final-acceptance/`, including
`fresh-import.json`, `editing-acceptance.json`, `before-cold-restart.json`,
`after-cold-restart.json`, `restore-acceptance.json`, `upgrade-before.json`, and
`artifact-receipt.json`. These contain installation-specific configuration;
authentication files and profiles must remain private.

The HACS metadata selects `ampio.zip`, and CI builds the same reproducible,
validated runtime archive used for local installation. Frontend and package
checks run separately from the retained HA/library matrix. The matrix includes
aioampio 2.9.0; its public installation cannot run until that library is
published. Remote CI and installation from a published HACS beta are still
release gates. No commit, push, tag, library publication, or integration
publication has been performed.

Final integration ZIP SHA-256:

```text
e3702294bb874d0bf5220d680f55e4ea6e436babc2ef3522f62d3e59ede90620
```

All 58 installed runtime files were compared with this archive. The upgrade
comparison and reviewed editing checks were repeated after packaging fixes.
Final runtime logs include a missing host `libturbojpeg` camera optimization;
this unrelated environment issue does not prevent integration setup. The new
area recovery code uses the supported device-registry iterator, avoiding the
deprecated mapping API warning observed in an earlier candidate.

The final combined receipt is `/tmp/ampio-final-acceptance/final-report.json`.
It records 652 passing tests in each HA environment, 92 frontend tests, and
successful supported-feature runs for all ten published legacy library versions
on minimum HA. The upgrade-only instance on 8128 was stopped after verification;
8127 remains connected to its synthetic peer. No public release was created.
