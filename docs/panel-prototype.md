# Ampio configuration panel

The optional panel is included in beta **0.14.0b2**, requiring Home Assistant
**2026.12.0** and aioampio **2.9.0**. Install it through the built-in Marketplace
as described in the [installation guide](../README.md). All frontend assets and
metadata discovery are bundled; no HA Core edits, environment flags, or separate
discovery CLI are needed.

## Enable the panel

For a new entry, choose MQTT or TCP and **Ampio panel (no YAML)** in native setup,
accept the beta options, and enter the connection settings. Open the panel, run
discovery, choose modules/functions, then review and apply. YAML URL import
remains an alternative setup method. Existing entries enable the panel and
reviewed writes through their integration options. Read-only panel access and
configuration writes have separate persisted switches.

The sections below retain chronological prototype details and local development
examples. Localhost addresses are test instances, not production setup steps.
See [release acceptance](release-acceptance.md) and [testing notes](../TESTING.md)
for the validation performed and its limits.

## Try the panel

Open <http://localhost:8124/ampio-configuration> in the isolated local HA, or choose
**Ampio · prototyp** in its sidebar. Refresh the browser if the new sidebar entry
has not appeared. The ordinary development HA remains on port 8123.

The preview reads the existing configuration (currently 43 modules). An administrator can:

- Search modules by name, model, or area and edit their names/areas in place.
- Edit ordinary MREL8S, MDIM, MLED and MINOC4P output roles, names, and areas in a
  table. Unknown revisions and custom/shared mappings retain their existing roles.
- Select multiple rows to assign an area, change their function, or number names.
- Select MREL8S/MLED lights to create a native group alongside individual lights;
  edit its name/area/exposure and select its members directly from the output table.
- Choose MSENS measurements and edit MRT heating zones and temperature limits.
- Add binary flags to any module, choose read-only binary sensors or switches,
  and set names, areas, and exposure directly in a separate table.
- Keep drafts while switching modules, inspect a change list, undo pending edits,
  save the project locally, reload it, and export a prototype JSON document.
- Validate the current draft, review changes against HA, and download a complete
  aioampio YAML configuration without applying it.

**Save draft** (**Zapisz szkic**) writes only to this browser's local storage.
To change HA, use **Check configuration**, review the changes, acknowledge the
reload, and select **Apply in HA** (**Zastosuj w HA**). The latter action is
available only when the separate write flag is enabled. Project JSON exports use `kind: ampio-panel-prototype` and
are intentionally distinct from an installable configuration backup. Another
browser starts from the current HA configuration. Private browsing may discard
browser drafts; server configuration and backups persist independently.

Browser copies are scoped to the HA entry and a hash of the source metadata, so
an outdated browser copy does not silently replace a changed HA configuration.
If local storage is unavailable or full, save reports an error. Initial scope is
Polish UI with HA theme colors, a desktop module list, and a mobile module picker.
Wide tables scroll within their container on small screens.

The editor starts from configured metadata. Discovery is explicit and never
replaces existing module definitions automatically.
Discovery, adding modules to an existing connection, and starting without an
initial YAML and browsing configuration history are covered below. Advanced
conflict merging and complex module editors remain later stages.

## Floors and areas

Home Assistant's floor and area registries provide the shared location catalogue.
The panel groups area choices by floor, includes areas without a floor, and keeps
the module-area inheritance option for individual resources. A shortcut opens
HA's native location settings; returning to the panel or selecting refresh reads
the catalogue again without discarding the draft.

Portable YAML identifiers are retained, while per-entry `location_bindings` map
those identifiers to local HA registry identities. Each binding includes the
registry creation time because HA may reuse a slug ID after deleting a location.
Bindings are persisted with the integration, survive process restarts, and are
excluded from portable YAML. A new HA installation matches imported names rather
than trusting another installation's registry IDs. References without explicit
YAML area definitions are bound as well.

On first import, a matched HA area without a floor receives its declared YAML
floor. This includes the default Kitchen, Living room, and Bedroom areas created
by HA onboarding. Existing area IDs, creation times, icons, and nonempty floor
assignments are retained. The preview shows the planned assignment without
changing registries. Once an area is bound, later moves or removal of its floor
in HA are preserved across reloads and imports.

An explicit resource `area` also initializes the entity registry's area when that
entity is first created. This applies to every resource platform, including MRT
climates, lights, inputs, switches, covers, and valves. The module remains in its
own area; resources without an explicit area inherit that module's location.
Area-prefixed entity IDs alone do not assign entities to HA rooms. Existing
entity registry choices, including an explicit return to device inheritance,
are retained on reload. Masked light groups use this shared assignment behavior.

A reviewed edit to an existing resource or module's configured area updates its
native registry assignment. Clearing a resource area restores device inheritance.
Unchanged configuration fields preserve later HA overrides. Concurrent area edits
invalidate the review; transaction recovery restores or completes only its own
recorded assignments.

## Entity exposure

Every editor uses the same Home Assistant icon checkbox for exposure. Excluding
an existing resource retains its definition, row, native unique ID, and registry
record. Re-enabling it restores the same entity. Inactive discovery proposals
remain absent until selected. Complete YAML backups encode exclusions with
`ha_enabled: false`; omitted values mean enabled. This integration metadata is
removed before validating/loading the library's wire configuration. Existing
manual HA disables are preserved. Changing a resource's function can still
replace it with an entity in another domain, as shown in the review.

## Location metadata and review

Changing a name, floor assignment, level, or icon in HA does not create duplicates
when Ampio reloads. Area selectors display current HA names without replacing the
browser draft. Reviewed YAML and active exports use current HA metadata and update
area references, retaining the original portable IDs. Only missing definitions
for areas used by the draft are appended; unrelated HA locations stay outside an
empty Ampio configuration.

The review includes a **Floors and areas** section describing metadata differences,
locations to create, and deleted bindings. Existing HA metadata wins, except that
an unbound area can receive its missing floor on first import; preview does not
change registries. A deleted area still referenced by a module or resource
blocks an apply token. Reassign those resources in the editor, or correct their
assignments in an imported file, then review again. Restoring configuration never
deletes shared HA floors/areas. Registry changes during review or before apply
invalidate the preview. Ambiguous duplicate portable IDs or names are rejected.

Validation covers real HA integration reloads after rename/move, persisted binding
rehydration, reused deleted slugs, references without definitions, flat
`floor_name` syntax, outdoor areas, inert conflict previews, stale saves, creating
locations through a reviewed transaction, and undo preserving shared registries.
Physical device control is outside these checks.

## Local startup

```sh
AMPIO_EXPERIMENTAL_PANEL=1 AMPIO_EXPERIMENTAL_PANEL_WRITE=1 scripts/develop \
  --core ../core --aioampio ../aioampio \
  --venv /tmp/ampio-local-config-venv --config .dev-config-localconfig
```

The panel is admin-only and registered only with that environment flag. It serves
local static modules without a frontend dependency installation or build step.
Its read-only WebSocket commands are `ampio/panel/bootstrap` for metadata and
`ampio/panel/entity_ids` for entity ID previews, and `ampio/panel/compile` for
configuration validation/YAML generation. Broker
credentials, module passwords, and alarm PINs are not included in the projection.
Omit `AMPIO_EXPERIMENTAL_PANEL_WRITE=1` to keep validation/export available
without configuration writes. The additional admin-only commands are
`ampio/panel/restore_preview` and `ampio/panel/apply`. There is no
output-control API. Explicit discovery metadata requests are described below.

The preview's ordinary integration remains connected to the user's real MQTT
server. Its standard HA entities still control real hardware. The panel prototype
has no service-call path and does not actuate those entities.

## Retired experiment

Before removal, source copies, Git patches, portable local definitions, active
runtime configuration, HA storage, and a consistent recorder snapshot were saved
under the ignored private directory:

`.dev-config-localconfig/backups/retired-wizard-20261203-204449/`

New wizard files were moved into its `retired-files/` directory. Only reviewed
experiment edits were restored; the released MQTT implementation and its README
requirements remain. `aioampio` has no remaining feature changes. The independent
TESTING.md correction to the released 2.8.0 dependency remains.

The stopped preview was converted back to its cached active configuration. Its
42 module definitions and MQTT credentials were retained. Experimental subentries
were removed and entity/device associations detached without deleting registry
entries or changing entity/device UUIDs. The full former definitions, including
inactive resources, remain in the private archive. The ordinary port-8123 HA data
was not edited or restarted.

## Validation

Run Python tests with the existing HA environments and the browser model tests
with Node (no npm dependencies are required):

```sh
.venv-tests/bin/python -m pytest -q
/tmp/ampio-local-config-venv/bin/python -m pytest -q
node tests/frontend/panel-model.test.mjs
```

Python tests cover default opt-out, admin access, credential/PIN exclusion,
read-only bootstrap, and one-time panel registration. Browser model tests cover
source immutability, atomic rejected bulk edits, stable row/group identities,
qualified member references, overlapping groups, legacy MSENS/MRT layouts, custom
bindings, validation, local save/reload, and storage failure.

A real Chrome test uses a disposable browser context and the port-8124 preview.
It checks inline/bulk editing, numbering, group creation, one-click browser save,
reload persistence, legacy MSENS measurements, MRT validation, export, module
navigation, mobile layout, and dark theme colors. It monitors outbound WebSocket
messages and rejects HA write/service commands. Private screenshots and its
receipt are under `.dev-config-localconfig/panel-preview/`.

No commit, push, dependency-pin change, release, or production configuration write
is part of this prototype.

Validation on 2026-12-03 completed with 383 integration tests on HA 2026.11.0,
383 on the local Core checkout, and 12 browser-model tests. The isolated Chrome
workflow passed without page errors or HA write/service commands. Visual checks
covered desktop, mobile, and panel theme colors. A blur/save interaction bug found
by that workflow was fixed and the full browser workflow passed again.

The post-retirement comparison confirmed all 42 active module definitions, 550
entity identities/preferences, 43 device identities/preferences, and 72,918
pre-backup recorder rows were retained. Only the retired subentry associations
were detached. MQTT settings were unchanged and the bridge was connected; the
ordinary port-8123 HA remained reachable. The obsolete loopback MQTT simulator
was stopped. Detailed preservation evidence is `panel-preservation.json` in the
private retirement archive.

## Binary flags

Every module has a **Binary flags** section (Polish: **Flagi binarne**), independent
of its output/measurement/heating profile. **Add flag** creates a browser draft
with a number, name, area, exposure checkbox, and HA type:

- **Binary sensor** reads a boolean flag.
- **Switch** represents a readable/writable flag.

The prototype still does not read live flag values or send flag commands. The
existing published library already supports `flag.N` feedback and a separate
flag-write command path. Configuration persistence is covered below; physical
flag-command acceptance remains separate work. Its current binary flag decoder covers 1..32. That is the editor's range,
not a claim that every module advertises 32 flags or permits all flag writes.
Discovery capabilities should refine availability when hardware discovery is
connected to the panel.

The seeded configuration has 14 existing flags: six binary sensors and eight
switches. These appear in the flag table instead of being duplicated among the
module's ordinary functions. Physical inputs and outputs, mixed-state bindings,
and other resources retain their existing classification. Flag state is not
confused with a physical relay output.

New numbers can be edited. Imported flag numbers and resource identities are
retained; exposure can be disabled/re-enabled. Custom command mappings and
out-of-range imported definitions are protected rather than silently rewritten.
Changing an existing flag's HA type displays a notice that automations may need
updating for the other entity type. A number may explicitly have both a sensor
and switch, while duplicate bindings of the same type are rejected at save.
New draft flags can be removed individually.

Older browser projects are migrated in memory on load. Flag names, areas, and
exposure edited in the previous generic function table move to the new section;
other edits, groups, and identities are retained. The source metadata hash and
browser-storage key are unchanged by this UI update.

The extension passed 23 browser-model tests and six targeted Python panel tests.
A separate isolated Chrome flow checked migration from an actual pre-flag export,
existing flag editing, a relay switch at flag 32, duplicate rejection, both HA
types on one flag, MSENS/MRT flag addition, exposure reversal, range validation,
reload, and mobile layout. It reported no page errors or HA write/service calls.
The saved HA definitions and all 550 entity/43 device identities/preferences were
unchanged. Private receipts are `flags-browser-acceptance.json` and
`flags-preservation.json` under `.dev-config-localconfig/panel-preview/`.

## Satel alarm zones and sensor device classes

The existing Satel MCOM module has three configured alarm zones. Its panel now
shows an **Alarm zones** table (Polish: **Strefy alarmowe**) with the eight slots
supported by the current aioampio receive decoder. Existing zone IDs and their
five feedback bindings are retained. The other slots start unexposed. Names,
areas, and exposure are editable in place. Custom/ambiguous imported alarm
bindings remain in the generic editor and prevent creating an overlapping slot.
The profile is detected from an MCOM module's existing alarm/status definitions;
an otherwise unconfigured MCOM is not automatically assumed to be a Satel bridge.

The Satel sensor table includes a read-only **Input** column (Polish: **Wejście**).
Numbers come from each sensor's single `bin.N` feedback binding, independently of
its resource ID or table position. Missing, mixed, or other bindings show a dash.
Older browser drafts receive this source metadata without losing edited names,
areas, classes, or exposure choices. The update passed 34 browser-model tests and
an isolated Chrome workflow checking all 93 configured input numbers, migration,
save/reload, and mobile layout, with no page errors or HA write/service commands.

This range is based on the implemented feedback decoder, not a claim that every
Satel installation has only eight partitions. Supporting further feedback slots
requires a separately validated library/protocol extension. Alarm control actions
and PIN inputs are not part of this configuration prototype.

The **Last command status** card explicitly targets HA's **sensor** domain as a
read-only text sensor. The library's backing resource stays in `texts`, retaining
`text1` and `response.1`; the integration already exposes those resources through
`AmpioTextSensor`. Moving the resource into the numeric `sensors` list would
bypass that text-response adapter. The live entity remains
`sensor.serwerownia_status_ostatniej_komendy`, unique ID `00001ecc_text1`. If no
status resource exists for a detected Satel module, its proposed card starts
unexposed. It has no numeric device class.

Ordinary sensor rows now retain and edit `device_class`, with separate choices
for numeric sensors and binary sensors. Binary flag sensors have the same class
selector; its saved choice is retained while temporarily choosing the switch
role. Source names, identities and class metadata remain independent. Existing
classes are preselected; **None/default** is also available. Same-domain selected
rows can receive a class in bulk. Text status resources keep their read-only text
classification and do not offer inappropriate numeric classes.

The backend supplies the intersection of installed HA enum values and aioampio's
configuration validators: 46 numeric classes and 28 binary classes in the tested
environment. Labels are in Polish. Older browser drafts are hydrated with source
class metadata and their generic Satel zone/status names, areas, and enabled
choices migrate into the dedicated sections without losing unrelated edits.
The source metadata hash and browser storage key remain unchanged.

This increment passed 385 integration tests on HA 2026.11.0, 385 on local Core,
and 33 browser-model tests. Isolated Chrome acceptance exercised actual zone
selection/name/area edits, status sensor presentation, individual/bulk class
selection across the 93 Satel binary sensors, numeric MSENS classes, flag class
reversal, migration from a pre-Satel project, reload and mobile layout. Re-import
of the panel asset passed without duplicate custom-element errors. All captured
HA write/service command counts were zero.

Post-test comparison retained the same 42 module definitions, 550 entity
identities/preferences, 43 devices and their existing device classes. MQTT stayed
connected. Private evidence is `satel-browser-acceptance.json` and
`satel-preservation.json` under `.dev-config-localconfig/panel-preview/`.
The panel remains a browser-only prototype with no configuration writes to HA.

## Consistent channel numbering

Every resource table now places its channel number first, after any selection
checkbox. Outputs, inputs, measurements, touch buttons, panel fields, flags,
heating zones, alarm zones, and group member references use plain decimal numbers
without leading zeros and the same font, color, alignment, and column width.
Newly numbered names also use this format; existing user-defined names stay intact.
Imported flag numbers remain fixed, while new flag numbers remain editable.

Numbers follow source bindings rather than row positions or resource ID suffixes:

- `bin.N` and `binout.1..24` identify inputs.
- `binout.25..48` identify outputs 1..24; `aout.N` identifies analog outputs.
- Numeric measurements retain their feedback channel numbers, with the original
  topic available on hover to distinguish different measurement families.
- MRT and Satel retain their zone numbers. Custom mappings show the bound channels.
- Panel lighting uses the explicit `field` value, including fields above 9.
- MROL covers/valves show the logical channel shared by their position, optional
  tilt, and relay bindings. Other resources spanning multiple outputs list all
  bound output numbers, such as `1, 2, 3, 4` for the configured RGB lights.

Mixed or unrecognized mappings show a dash with their feedback topics on hover.
Module-wide resources such as buzzers show a dash and a module-wide description.
The panel does not invent a channel from the row index or resource name.

Specialized output/heating profiles also show their other configured resources
under **Additional module functions**. This restores 22 previously omitted sensor
rows across five configured output modules, including their input/output numbers.
They support names, areas, exposure, and sensor classes while retaining their
source type. They cannot be converted into relay outputs or light group members.
Older browser projects gain these rows and source channel metadata on load while
preserving their edits. Read-only panel field/surface metadata is refreshed from
HA without changing the existing browser storage key.

Validation covers 38 browser-model tests and nine panel backend tests on each of
stable HA and local Core. An isolated Chrome workflow visited all 42 modules,
checked that every configured resource was represented, compared displayed channel
numbers and computed number styles, and exercised extra-input bulk editing,
browser save/reload, legacy-project migration, and mobile layout. It reported no
page errors or HA write/service commands. Configuration metadata, registry
identities/preferences, and the draft key were retained; MQTT remained connected.
Private evidence is `channels-browser-acceptance.json` and
`channels-preservation.json` under `.dev-config-localconfig/panel-preview/`.

## Entity icon previews

Every entity name now has a native HA icon beside it, including sensor rows,
additional module functions, flags, output roles, heating/alarm zones, groups,
panel resources, and command status. Sensor icons follow the selected device
class. Clearing the class uses HA's default icon for that entity domain. Individual
and bulk class changes update the preview immediately; changing a flag to a switch
uses the switch icon while retaining its sensor class for a later role reversal.

The panel delegates icon selection to HA's `ha-state-icon` component instead of
maintaining a separate class-to-icon table. Each preview supplies a synthetic
entity description with an unknown state and the draft class. It does not use a
physical entity's live value or custom icon override. Icons use a neutral theme
color, are decorative to screen readers, and have no entity-control action.
No icon data is added to saved projects or HA configuration.

The isolated Chrome workflow rendered 455 icons across all 42 modules and checked
numeric/binary class changes, default icons, bulk edits, browser save/reload,
flag role reversal, output role changes, cover classes, event/siren domains,
mobile layout, and dark theme colors. It reported no page errors or HA
write/service commands. The existing 38 browser-model tests also passed.
Private evidence is `icons-browser-acceptance.json` and `icons-*.png` under
`.dev-config-localconfig/panel-preview/`.

## Entity IDs and module CAN IDs

Each entity name has a small monospace `entity_id` underneath, including flags,
groups, zones, and command status. It adds no table column. Long IDs wrap within
the name cell; the full ID and its meaning are also available on hover, and the
text can be selected. Every module also displays its CAN ID as eight uppercase
hexadecimal digits in the navigation list and module heading. Module search
accepts a full/short hexadecimal ID, with or without `0x`, and decimal IDs.

For existing resources the panel reads the actual HA entity registry ID, retaining
user-renamed IDs. Changing a draft name or area does not imply renaming that ID.
New resources display `≈` before the proposed ID, including inactive fields. A
short legend below each entity table explains that HA confirms the final ID when
creating the entity. The symbol is not part of the entity ID. The backend uses the integration's
`entity_area`/`entity_object_id` naming helpers, aioampio's resource ID normalization,
and HA's available-ID resolver. This preserves Polish transliteration, area
inheritance, special text/event/siren domains, native group identities, and numeric
suffixes for occupied names. Proposals are checked against registered/live HA
entities and exposed draft entities. Inactive draft proposals do not reserve names.
HA will confirm the final ID when an entity is actually created.

Every editor uses the same **Udostępnij w HA** exposure checkbox, independently of
the entity's function. This includes output modules, generic/additional functions,
MSENS, MRT, M-DOT, RGBW, motors, Satel zones and command status, flags, and groups.
Output function selectors no longer contain an exclusion option. Changing a
function does not implicitly expose a disabled entity; unchecking retains its
function, name, class, and area in the browser draft. Older output drafts migrate
the former `none` role into a retained function with exposure off.

Exposure columns stay visible on the right while a wide table scrolls horizontally.
They use the Home Assistant icon as a compact heading, with an explanatory tooltip,
an accessible full label, and a target width of 56 px. Table rows show only the
native checkbox, with a 44 px click target; repeated Yes/No labels are omitted.
The table legend explains the Home Assistant icon and `≈`.
Standalone controls outside tables retain the full exposure label. Touch-table
headers retain their select-all checkbox beneath the compact heading.
Leftmost selection checkboxes remain separate and only select rows for bulk edits.
Shared imported entities represented by several protected physical rows toggle
together. Existing groups on generic revisions retain exposure/metadata editing
while unsupported membership changes stay locked. Protocol restrictions still
prevent proposing unavailable M-DOT-15 outputs.

Selected-area fields display the area's icon from HA's area registry before its
name. The module list shows name, model, a compact **PCB / protocol** line, and
CAN ID; area names/icons are omitted there, while search still accepts an area
name. Inherited selections show the module area's icon and
update when the module area changes. Areas without an icon, and retained legacy
names absent from the registry, use a neutral floor-plan icon. Native selects keep
their existing values, keyboard behavior, and text options; icons decorate the
selected value. Reading icon metadata does not modify the area registry.
Exposure tooltips use the concise label **Udostępnij encję w Home Assistant.**

MSERV model 10 retains its imported resources and uses separate collapsible
sections for **Outputs**, **Inputs**, **Measurements**, and **Other functions**.
Only nonempty sections appear. Sections with enabled entities start expanded;
inactive discovery proposals start collapsed. Binary flags remain in their own
editor. The grouping and ordering use decoded physical bindings, not IDs, array
positions, or HA domain. Mixed/unrecognized bindings remain in Other functions,
and additional imported functions are not duplicated.

Each section retains the shared metadata, device-class, area, exposure, and entity
ID controls. Its bulk-selection checkbox affects only that section and preserves
selections elsewhere; selecting rows never exposes inactive inputs. Section state
survives edits. Output feedback sensors remain binary sensors, while existing
output switches retain their control domain. This is a display grouping, not a
new MSERV command profile: no output slots, mappings, or entity types are invented,
and existing browser drafts retain their keys and pending edits.

The module list uses three lines: name, model code with PCB/protocol, and CAN ID.
PCB and protocol metadata come from the connection-scoped discovery inventory.
Configured-address aliases use the server's `configured_key`; new modules use
their effective CAN address. Model mismatches and ambiguous addresses do not
borrow another module's protocol. Missing protocol data displays `—`, with a
tooltip suggesting an explicit discovery refresh. PCB can fall back to the
configured revision; its tooltip identifies the source and highlights differences
from discovery. These values are derived at display time, outside editable drafts,
so stale browser drafts cannot override new scan results. They do not change output
profiles, physical bindings, or YAML. Discovery now retains the scanner's protocol
field in its catalogue; older catalogues require a metadata refresh to populate it.

The panel header uses the existing color PNG assets from the integration's
`brand` directory, beside **Ampio** and **Prototyp konfiguratora**. On narrow
screens the logo remains visible and the title stays accessible without taking
horizontal space. The sidebar uses the same symbol as a native HA custom icon,
following HA's icon/theme color. Its vector contains the original two symbol paths;
the existing PNGs are unchanged. A small opt-in frontend module registers only the
`ampio-panel` icon namespace, so the sidebar logo loads even before opening the
panel. Static assets are served locally; no HA core or sidebar DOM changes are used.

An unchecked entity is omitted from the compiled configuration after the user
reviews and applies the save; checking or unchecking a browser draft does not change
HA or operate a device. Previously created registry entries may remain unavailable
when their definitions are omitted. This is configuration inclusion, not a change
to HA's registry-level `disabled_by` setting.

The admin-only preview command accepts bounded metadata requests. It does not
create entities, reserve IDs, write a registry/configuration entry, or send device
commands. Requests are debounced and stale replies are ignored while typing or
switching connections. IDs are display metadata and are not saved into the project;
existing browser storage keys remain unchanged. Output rows with no selected HA
function prompt the user to select one before showing an ID.

Validation passed 39 browser-model tests and 13 panel backend tests on each of
stable HA and local Core. The isolated Chrome workflow checked all 42 CAN IDs,
420 existing resource IDs against the live registry, and 455 entity hints. It
exercised CAN-ID search, existing-ID preservation after draft name/area edits,
new flag proposals, Polish transliteration, duplicate-name suffixes, rapid edits,
save/reload, panel reconnection, groups, mobile layout, and dark theme colors.
There were no page errors or HA write/service commands. Source configuration,
557 entity and 44 device identities/preferences, and the draft key were retained;
MQTT remained connected. Private evidence is `entity-ids-browser-acceptance.json`,
`entity-ids-preservation.json`, and `entity-ids-*.png` in the preview directory.

## Output-state sensor descriptions

The configured MREL8S at CAN ID `0x00001A1C` (6684) exposes its eight heating
outputs as `binary_sensors` on `binout.25..32`, with descriptions, areas, and the
`heat` class. These now populate outputs 1..8 in the main table as **Binary sensor**
instead of leaving blank output slots and placing the descriptions in an
additional table. Resource IDs such as `switch1` retain the binary sensor domain;
their spelling does not imply a writable switch. The three similar feedback
resources on module 6880 receive the same treatment alongside its five lights.

Pure output-state bindings determine the physical output number. Physical inputs,
flags, mixed bindings, and additional resources sharing an already represented
output keep their separate mappings. The output role selector supports a binary
sensor draft, and retains its class while temporarily switching roles. No source
YAML, library command, or HA entity is changed by this correction.

Older browser drafts migrate empty output slots using the source sensor metadata
and any edits from the former additional table. Names, areas, classes, and exposure
are retained without duplicate rows. User-selected roles in formerly empty slots
are preserved together with their separate source feedback resource.

Validation on 2026-12-04 passed 42 browser-model tests and an isolated Chrome
workflow checking all eight descriptions, existing IDs, heat icons/classes, older
draft migration, browser save/reload, mixed relay roles, physical inputs, and mobile
layout. A separate 42-module workflow verified all 420 existing IDs after the fix.
It now renders 444 hints because 11 duplicate empty output placeholders have been
removed. Both workflows reported zero page errors and HA write/service commands.
Private evidence is `heating-output-browser-acceptance.json` and
`heating-output-*.png` under `.dev-config-localconfig/panel-preview/`.

## Validated configuration export

After refreshing the local panel, select **Check configuration** (Polish:
**Sprawdź konfigurację**) in the header. The panel validates the current draft,
then opens a review showing the module/resource counts and added, removed, and
changed definitions compared with the active HA configuration. Expand **YAML
preview** for the generated text or select **Download YAML** (**Pobierz YAML**) to
download `ampio-konfiguracja.yaml`. On mobile the header actions use icons with
accessible labels. **Export project** still downloads the browser draft as JSON.

The YAML represents the active resource definitions selected in the draft; the
JSON project also retains inactive proposals and editor metadata. Downloading YAML
does not save, reload, or update HA, the entity registry, or physical modules. The
configuration export contains library configuration, not the MQTT connection
settings stored alongside it in the HA entry. Applying a reviewed configuration
to test HA is described below.

The server merges editable values into a deep copy of the complete cached source,
rather than reconstructing it from the limited bootstrap projection. Floors,
areas, firmware metadata, custom feedback mappings, cover/tilt bindings, gesture
timings, panel fields/surfaces, group options, and unrepresented resources survive
unchanged. Explicitly disabled resources are omitted from this active YAML.
Existing resource IDs are retained when changing type. New IDs avoid collisions
while keeping the trailing physical channel index required by library commands.
Existing flag aliases and protected custom mappings retain their source identity.
Unsupported role conversions and invalid group members are rejected.

Known output profiles, source-backed generic resources, binary flags, native light
groups, MRT zones, Satel zones, and the text-backed status sensor are supported.
New resources use server-generated feedback mappings; client-supplied states,
model revisions, and other read-only metadata cannot replace source definitions.
The server validates before and after generation with `Config.model_validate`,
serializes safe YAML, reads it back, checks equality, and validates again. It never
constructs a bridge or connects to a transport for compilation.

The compile endpoint is admin-only and bounds request size and draft collections.
An independent full-source revision rejects a changed configuration before/after
worker execution, including changes to metadata hidden from the panel. This does
not alter existing browser draft storage keys. Client-side checks reject incomplete
drafts, and an edited/switched project cannot display a stale conversion result.
Compilation and YAML work run outside the HA event loop; optional panel imports
also use HA's import executor.

Validation on 2026-12-04 passed 412 integration tests on HA 2026.11.0, 412 on local
Core, and 42 browser-model tests. The isolated Chrome workflow downloaded a YAML
equal to the entire unchanged 42-module/420-resource source, then exercised a
12-change project producing 423 definitions. That covered role conversion, flag
32, a native group, an MSENS exclusion, MRT limits/new zone, a Satel zone and text
status, heating descriptions, cover and touch metadata, review/download, invalid
draft rejection, source revision conflicts, save/reload, and mobile/dark layouts.
Both downloaded files passed library validation, and hidden fields and command
bindings were checked separately. Browser page errors and HA write/service
commands were zero. A cold start confirmed the blocking-import warning was fixed.
Source configuration and registry identities/preferences remained unchanged;
MQTT remained connected. Private evidence is `compile-browser-acceptance.json`,
`compile-yaml-validation.json`, `compile-preservation.json`, and `compile-*.png`
under `.dev-config-localconfig/panel-preview/`.

## Reviewed configuration persistence

On the isolated port-8124 instance, **Check configuration** opens the same change
review used for YAML export. When the draft differs from HA and writes are enabled,
acknowledge the proposed changes, then select **Apply in HA**. A no-op review has
no apply button. **Save draft** remains a browser-only operation.

The integration saves a private backup before unloading the bridge, updates only
its cached aioampio configuration and panel-origin markers, then starts the bridge
again. Transport settings, MQTT credentials, source URL, options, entry identity,
and naming-migration flags remain intact. A successful save refreshes the editor
from accepted HA metadata. Inactive proposals are not active YAML definitions; the
complete pre-save draft is retained in browser storage and downloadable through
**Previous draft** (**Poprzedni szkic**).

**Restore previous** (**Przywróć poprzednią**) prepares a fresh review of the most
recent compatible backup. Nothing changes until the separate **Restore in HA**
confirmation. Restoration is itself a backed-up save, so the latest change can be
reversed again. The server retains up to five recent transaction records.
The separate history picker is described below; the quick action keeps its
existing cleanup of records introduced by the reverted transaction.

Reviews use opaque server-side tokens, expire after ten minutes, are single-use,
and are bound to the administrator, entry, and complete configuration/options
revision. Changes to broker settings also invalidate a review. A per-entry lock
and HA's setup lock prevent overlapping saves/reloads. Reconfiguration and options
flows reject submissions while a panel save is in progress. A browser disconnect
does not cancel a server save: reconnect/refresh and inspect the active source
before retrying an unconfirmed request.

The awaited journal lives in HA storage as
`ampio_panel.transactions.<entry_id>` with private file permissions and atomic
writes. It stores before/after library configurations and registry IDs, never
broker credentials. Full YAML and private backups can retain sensitive fields
already present in source configuration; the browser metadata projection still
excludes module passwords and alarm PINs. Startup reconciliation handles a crash
between journal and HA's delayed config-entry persistence, including when the
experimental panel is subsequently disabled. An incomplete save restores the
previous source; a committed save whose config-entry write was delayed is replayed.
A conflicting external configuration is not overwritten.

If backup storage fails, HA remains unchanged. If starting the replacement fails,
the integration restores the previous configuration and restarts it. Errors report
whether recovery succeeded; the backup is retained if connection/setup recovery
also fails. Existing registry records are retained, including entity IDs, device
links, custom names/icons/areas, labels, and options. Restoring an added resource
cleans up only registry records introduced by that transaction. Changing an entity
domain creates a different HA identity and may require automation updates.

After a panel save, reconfiguring the MQTT/TCP endpoint with the same source URL
uses the locally managed configuration instead of downloading stale YAML. Changing
the URL explicitly imports the replacement document and clears the panel-origin
markers. Initial integration setup still requires YAML; configuring an installation
from scratch remains outside this stage. Existing connections can discover and
add modules as described below.

Validation on 2026-12-04 passed 445 Python tests on HA 2026.11.0 and local Core,
and 42 browser-model tests. Disposable Chrome acceptance saved a single MSENS
measurement-name change in the test HA, verified a fresh no-op review, restarted
HA, reviewed/restored the previous source, and checked mobile layout and draft
download. All 42 modules/420 resource definitions were restored; all 557 entity
registry records and 44 device records retained their identities/preferences.
No device service commands were sent. Physical role changes and failure cases
are covered with mocked CAN I/O, not live actuator acceptance. Private evidence
uses `persistence-*` names under `.dev-config-localconfig/panel-preview/`.

The four live acceptance transactions were archived as
`persistence-journal-tested.json` after exact source restoration. Their panel-origin
markers were removed while test HA was stopped. User testing starts with the
original configuration and no synthetic restore target.

## Physical module discovery and adding modules

Select **Find modules** (**Wyszukaj moduły**, radar icon), then **Start discovery**.
No scan starts automatically on opening the panel. The scanner uses the saved
connection settings and an independent receive connection through the same
aioampio MQTT backend or python-can Waveshare backend. The existing MQTT bridge
stays connected. A gateway must allow the additional TCP client for Waveshare;
connection failure leaves the ordinary integration untouched.

Results persist independently of browser drafts and survive HA restart. The
initial list shows new modules and configured modules whose discovered name
differs from their current HA configuration. **HA** and **Ampio**, with their respective icons, show both
values; intentional aliases may be kept. Each name has its own **Use in draft**
action, while **In draft** marks the currently selected value. Either the active
HA name or the discovered name can be copied, and the choice can be reversed.
Choosing a name keeps the discovery dialog and its scroll position, allowing
several differences to be handled in one visit. A custom draft name is shown
separately until either source is chosen. Only the selected module name changes
in the browser draft, followed by the normal review and confirmed save.
Discovery never overwrites it automatically. Missing name replies
and generated placeholders are not proposed as renames. Duplicate identities or
a different reported model disable copying. Differences are recalculated against
the active configuration, including after applying a draft, without another scan.
Select **Show all** to inspect unchanged configured modules as well.
Each result includes its active CAN address, factory identity when different,
model/PCB, reported channel counts, and metadata-read warnings. Factory and active
addresses are matched independently; a Satel factory identity is not mistaken for
an unconfigured device when its active CAN address is already present in HA.
Unknown models remain visible with the installed library's support limitation.
An unresolved active CAN address or colliding addresses prevent adding a proposal.
An empty scan never deletes configured modules.

**Add to draft** prepares a module with all proposed functions inactive. Set its
name/area and explicitly choose the functions to expose. The existing **Save
draft**, JSON export, YAML review, **Apply in HA**, and backup/restore flow then
apply. New-module additions are included in both browser and server change lists;
a browser save/reload retains the pending module. **Remove module from draft**
removes only a pending new module, not an already configured HA device.

Templates cover known output revisions, MSENS measurements, MRT zones, Satel when
its function list confirms support, physical input counts, and supported touch
panel fields. MSENS's measurement list is an explicit profile proposal: discovery
channel counts do not prove that humidity or pressure hardware is installed.
Select only measurements supported by that particular unit. Output limits and
flag limits for new modules use discovered data where available. Unknown output
revisions retain a basic inputs/flags editor rather than guessing output bindings.
RGBW and motor editors for known revisions are described below. Further
revisions and specialized editors remain separate stages.

Compatible cached discovery templates also make missing profile measurements
available, initially inactive, when reopening a previously configured module.
Existing mappings, identifiers, metadata, and preferences are never replaced by
an inventory refresh. Compilation augments only explicitly referenced trusted
server templates and compares the resulting configuration with the actual HA
source, not with the discovery proposals. An unchanged draft still exports the
exact original source. Profiles do not become active just because a scan finished.

The `ampio/panel/discovery` admin command has `start`, `status`, and `cancel`
actions. Only the server's catalogue can authorize new module identities; browser
model numbers, arbitrary feedback mappings, and fake discovery references cannot
create modules. Catalogues are bound to a hash of the connection settings, without
storing credentials. Changing transport, broker/topic, or credentials requires a
fresh discovery. Metadata warnings are visible and do not imply absent hardware.

The external scanner runs in a worker. Progress is polled in the panel, and Stop
interrupts receive polling cooperatively. Discovery is serialized across panel
entries, shares the configuration transaction exclusion lock, and is bounded by
180 seconds. Cancellation/errors retain the previous accepted catalogue. A
separate outgoing-command boundary allows only EF/FF discovery, legacy name/Info3,
and the three F22 identity/name/function selectors. Native condition/flash reads,
configuration writes, firmware updates, and actuator commands are excluded.

Applying a new module creates its HA device/entities through normal integration
setup. Restoring the previous configuration also removes newly introduced module
diagnostics and the new device, while retaining every pre-existing registry entry
and device association. Discovery itself creates none of those HA records.

### Historical local dependency and validation

The following describes the earlier discovery prototype. The current candidate
uses the aioampio 2.9.0 API and does not require the separate CLI installation.

That experimental feature used the existing sibling Python `ampio-discovery`
package; its protocol implementation is not copied into the integration or
reimplemented in JavaScript. Install a local build in the chosen preview venv:

```sh
uv pip install --python /tmp/ampio-local-config-venv/bin/python --no-deps ../ampio-discovery
```

The current preview and both test environments use a built snapshot copied to
`/tmp/ampio-panel-discovery-source`, preserving the sibling source. The optional discovery test module is skipped when this local package is absent.
With it installed, tests exercise the actual Scanner with independently encoded raw replies. The manifest
retains `aioampio==2.8.0`: adding an unpublished discovery requirement there would
break ordinary HACS installs. Without the optional package, the panel still loads
and provides configuration review/export; discovery explains the missing local
dependency. A published dependency/version pin is a release prerequisite, not
part of this unreleased local stage.

Validation on 2026-12-04 found 61 physical modules through the configured real
MQTT server, including 19 outside the 42-module HA configuration. Three new model
types were unsupported by the installed library and remained visible without an
add action. Chrome acceptance prepared a new touch-panel draft with one enabled
event, saved/reloaded the browser draft, reviewed/downloaded YAML, and removed the
trial draft without applying it to HA. Mobile results and dialog layout were
checked. New-module apply/restore and transport/error cases use captured/emulated
I/O rather than live actuator tests. Evidence uses `discovery-*` files under the
private `.dev-config-localconfig/panel-preview/` directory.

Final discovery-stage verification passed 470 Python tests on HA 2026.11.0 and
local Core, plus 46 browser-model tests. The live-stage baseline included the
user's intervening saved change: all 558 entity IDs/preferences and 44 device
identities/preferences were retained, and the complete 42-module source remained
unchanged. One device's routine `modified_at` changed on integration reload;
identity and every other device field remained intact. The catalogue survived a
cold HA restart without starting another scan. New modules cannot claim a CAN
address assigned to another Ampio entry, including at the final apply boundary.
Ordinary HA on port 8123 remained available. No commits, pushes, or releases were
created.

## Setup without YAML

With the candidate's aioampio 2.9.0 dependency installed,
**Settings > Devices & services > Add integration > Ampio** starts
with a choice of transport and configuration method:

1. Select **Ampio panel (no YAML)** and MQTT or Waveshare TCP. Enable the
   explicit beta panel and reviewed-write options in the setup form.
2. Enter the connection settings. No configuration URL is requested. Setup checks
   the connection using aioampio and saves an empty configuration. It does not
   scan the bus or send device commands.
3. Follow the completion dialog's **Open the Ampio configuration panel** link.
   The link identifies this specific setup, even when several Ampio entries exist.
4. Select **Find first modules**, then explicitly start discovery. Add selected
   modules to the draft and enable the required functions; proposals start inactive.
5. Review and apply the configuration. The normal transaction creates a backup;
   restoring that backup returns to the empty configuration and removes only the
   newly introduced module devices/entities and their diagnostics.

The empty panel explains these steps and shows connection readiness. A bounded
status refresh waits for the integration to connect; a manual refresh is also
available. It never starts discovery automatically. An unknown setup reference
shows an error instead of opening a different gateway. Entry selection is retained
in the page URL.

**YAML import** remains available in the method selector. Existing YAML entries
can opt into the panel and reviewed writes using integration options. Panel
access and writes have separate persisted settings. No host environment changes
or additional discovery package are required. The unreleased manifest pins
aioampio 2.9.0; publish that library before the integration beta.

For a panel-managed entry, **Reconfigure** can retain an empty configuration URL.
Leaving or clearing that field preserves the current local definitions while
updating the connection. Entering a different, nonempty URL explicitly imports
replacement YAML. Existing endpoint duplicate checks apply to both setup methods.
Do not remove the existing preview integration just to try the new wizard.

Validation on 2026-12-04 passed 480 Python tests in each HA environment and 48
browser-model tests. A disposable HA on loopback port 8125 and a synthetic MQTT
peer exercised the native setup wizard, completion link, desktop/mobile empty
panel, delayed connection readiness, discovery of one emulated MSENS, first sensor
save/reload, and restoration to empty. The resulting entity was
`sensor.onboarding_temperature`. There were no browser errors or device service
calls; no scan requests were sent before the explicit discovery action.
This verifies local onboarding behavior, not physical hardware acceptance.

The temporary HA and MQTT peer were stopped after testing. Test HA 8124 remains
running with the user's 43-module configuration and real MQTT connection.
All 563 entity records and 45 device records (44 Ampio devices plus HA Backup)
retained identities/preferences after its restart; device comparison excludes only
routine `modified_at` timestamps. The source revision was unchanged. Ordinary HA
8123 was untouched and remained reachable. Private receipts and screenshots use
the `onboarding-*` prefix under `.dev-config-localconfig/panel-preview/`.

## Portable YAML backup and restore

Open **Backup and YAML file** (**Kopia i plik YAML**, folder icon) in the panel
header. **Download HA configuration** downloads the active, complete configuration YAML.
It does not include pending browser edits, connection settings, or broker
credentials. **Check configuration > Download YAML** still exports the current
browser draft instead. Project JSON remains a separate browser draft format.

Select a local `.yaml` or `.yml` file to review a replacement configuration.
No external HTTP server is needed. The server validates through the installed
aioampio schema after removing HA-specific `ha_enabled` metadata, without
constructing a bridge, then compares the file with the
current HA definitions. Review includes added/removed modules and functions,
changed feedback/command bindings, model/PCB metadata, and general configuration
such as floors, areas, and codecs. Loading or cancelling a review changes nothing
in HA. Confirmation is disabled until the acknowledgement is checked, and writes
still require the separate reviewed-write option.

**Restore in HA** applies the server-owned, user-bound review through the existing
backup/reload/recovery transaction. It retains connection settings. The review
expires or fails after a concurrent source/connection/options change. A successful
import keeps the pre-import browser draft available for download and creates a
server backup for **Restore previous**. Existing registry identities and user
preferences follow the integration's normal rules for unchanged CAN/resource IDs.
Removed definitions stop supplying functional entities; old registry records can
remain unavailable rather than being deleted by a portable-file import.

The file contains module/function definitions, not a complete HA backup or registry
export. Importing into a different HA installation can generate different entity
IDs or collision suffixes. A file replaces the entry's whole configuration rather
than merging modules. Explicit `devices: []` is valid for clearing definitions;
an empty file, project JSON, or unrelated HA YAML is rejected. File size is limited
to 2 MB in UTF-8, with bounded expanded metadata. Duplicate mapping keys, unsafe
YAML tags, recursive/excessive structures, unsupported models, and invalid schema
values fail before a review token is issued. Error text does not echo file input.

The admin-only commands are `ampio/panel/export` and `ampio/panel/import_preview`.
Import uses the same final apply boundary, including cross-entry CAN conflict
checks. No release dependency or integration version was changed.

Validation on 2026-12-04 passed 506 Python tests on HA 2026.11.0 and another 506 on
local Core 2026.12.0.dev0, plus 48 browser-model tests. Disposable Chrome acceptance
on HA 8125 with a synthetic MQTT peer checked active-source downloads despite
unsaved browser edits, wrong/oversized files, escaped filenames, cancellation,
explicit confirmation, first module import, metadata replacement, reload, custom
entity ID/name retention, retained pre-import draft, restore, empty replacement,
and mobile layout. It reported no page errors or device-service calls.
Physical hardware behavior is outside this file-workflow acceptance.

The preview was restarted on port 8124 after the portable-file stage. Its full
entry data (including connection settings) and 43-module source were unchanged;
all 563 entity records and 45 device records retained their identities/preferences.
Device comparison excludes only routine `modified_at`. A read-only Chrome check
exported the real active configuration and uploaded that same file for review:
the result had 43 modules and zero changes. It issued no apply or device-service
commands. Ordinary HA 8123 remained reachable; the temporary HA 8125 and MQTT peer
were stopped. No commits, pushes, or releases were created.

## Configuration history

Open **Configuration history** (**Historia konfiguracji**, clock-arrow icon) in the
header. The list shows retained versions with their saved/backup time, module and
entity counts, operation label, and an **Active HA configuration** marker when the
snapshot matches the current source. Identical configurations appear once, using
the latest retained occurrence. Backup times describe when the before-snapshot
was captured, not its original creation date. Existing journals from earlier
prototype stages work without a storage migration; missing operation labels fall
back to a generic panel-save label.

Select **Compare with HA** to review additions, removals, metadata, and routing
changes against the current configuration. The review identifies the selected
version's time and offers **Download YAML**. The active configuration produces a
no-change review without a restore button. Opening history, downloading, comparing,
and cancelling do not write configuration or replace a browser draft. An empty
history explains that the first successful panel save creates retained versions.

**Restore in HA** requires the normal acknowledgement and separate write opt-in.
The server resolves only versions retained for the chosen Ampio entry. Restoration
preserves current connection settings and existing registry IDs/preferences;
removed definitions can leave unavailable registry records, as with portable YAML
import. It creates a new backup, retains the pre-restore browser draft, and can be
reversed with **Restore previous**. The latter quick action retains its established
cleanup behavior for newly introduced registry entries. Arbitrary history restores
do not attempt to delete records based on old registry snapshots.

The journal retains up to five transaction records, protecting the active undo
backup even when later attempts fail. Their before/committed
after snapshots can represent more than five distinct configurations; unsuccessful
after-targets are excluded. Pruned or foreign version IDs fail with an instruction
to refresh history. Retention does not affect an already applied configuration.
Use YAML downloads for longer-lived portable copies.

The admin-only `ampio/panel/history` command exposes summaries, never configuration
bodies or connection credentials. `ampio/panel/restore_preview` optionally accepts a
server version ID and source revision. Fingerprinting/report work runs in workers.
Review tokens retain the existing user/revision/expiry checks, concurrency locks,
final cross-entry CAN checks, durable backup, reload, and recovery path. Old versions
incompatible with the installed library return a safe error without a write token.

Validation on 2026-12-04 passed 520 Python tests on HA 2026.11.0, another 520 on
local Core 2026.12.0.dev0, and 48 browser-model tests. Disposable Chrome acceptance
on HA 8125 with synthetic MQTT covered old snapshots, desktop/mobile lists,
deduplication, the active marker, no-change review, cancellation, selected YAML
download, acknowledged older-version restoration, registry preference retention,
pre-restore browser draft retention, reload, and quick undo. A complete HA restart
retained exactly the same history and allowed another selected-version review.
No device-service calls or browser errors occurred. This validates configuration
workflows, not physical hardware behavior. Private evidence uses `history-*` files.

Final preview verification kept the complete current entry data, the 43-module
source, and the private transaction journal unchanged (compared by SHA-256).
All 563 entity records and 45 device records retained their identities/preferences;
only routine device `modified_at` was excluded. HA 8124 remained connected and
exposed three retained versions. A read-only Chrome check opened history,
compared an older version, and cancelled without apply/service commands.
Ordinary HA 8123 remained reachable. Temporary HA 8125 and its MQTT peer were
stopped. No commits, pushes, dependency changes, or releases were created.

## RGBW and motor editors

The panel now provides explicit editors for the layouts represented in the current
installation: MRGBW model 12 / PCB 6, and MROL model 3 / PCB 2 or 3. Other revisions
retain the generic metadata editor. This is a conservative configuration profile,
not an assertion that discovery identifies wiring or all hardware capabilities.
No aioampio code or published dependency version was changed.

### MRGBW

The editor shows one light with fixed channels **1 R, 2 G, 3 B, 4 W**. Edit its
name, area, and exposure. The existing library's MRGBW controller writes all four
channels as a unit; the panel does not offer four independently controlled white
lights or guess alternate wiring modes. Existing canonical IDs and feedback are
preserved. A new light uses `rgb.1` and `binout.25` through `binout.28`.
Imported overlapping/custom controls remain under additional module functions
and prevent a second guessed control over the same physical outputs.

### MROL

The four logical motor slots use position channels `aout.1` through `aout.4`,
optional tilt channels `aout.7` through `aout.10`, and relay pairs 1/2, 3/4, 5/6,
7/8 (`binout.25` through `binout.32`). Those are the four position/tilt slots
implemented by the installed library; this stage does not extend its decoder.
Each slot offers:

- Cover/gate or valve as its HA entity type.
- Name, area, and exposure, with CAN/channel numbers and entity ID previews.
- A native HA cover class, such as blind, shutter, gate, or garage.
- Optional tilt feedback for covers; valve mode disables tilt.

Existing canonical rows retain IDs and exact feedback shape/order when unchanged.
Changing type preserves the command-channel suffix but changes the HA domain;
automation references may need updating. Imported unknown, mismatched-command,
shared, or partial bindings remain in the additional-functions editor. They
reserve affected slots, preventing duplicate physical controls. Binary flags remain
separate from motor outputs. New IDs retain the correct numeric command suffix,
even when another resource already occupies the preferred local ID.

With `AMPIO_EXPERIMENTAL_PANEL=1`, canonical known-MROL cover entities expose tilt
features only when the corresponding tilt feedback binding exists. This makes the
checkbox affect the HA controls after a reviewed save/reload. With the panel flag
off, the released cover capability behavior remains unchanged. This adapter logic
does not send a command, calibrate motors, reverse direction, change travel times,
or program device firmware.

### Discovery, drafts, and validation

Discovered proposals start inactive. Positive reported output counts limit new
motor pairs or the complete four-channel RGBW proposal. Missing counts use the
explicit known profile. Existing configured bindings remain editable even when
an old reported count is lower. The same creation limits are enforced on the
server, including new slots in already configured modules. Older stored inventories
receive current profile limits in their read projection without scanning, changing
the stored catalogue, or invalidating trusted discovery IDs.

Browser drafts for configured modules migrate from generic rows by stable source
keys, retaining names, areas, exposure, flags, and pending edits. New slots remain
inactive. A pending, not-yet-configured module saved by an older panel can retain
its old generic layout; remove/re-add that pending proposal from discovery to use
the new profile. This does not remove any configured HA module.

Validation includes unchanged source/YAML round trips, motor role/tilt/class edits,
protected overlaps, invalid PCB/channel/type combinations, command-safe IDs,
reported limits and old inventory projection, draft migration, and actual HA
apply/reload/undo with captured CAN I/O. Disposable Chrome acceptance uses synthetic
MQTT on HA 8125 to create a color light, blind, garage cover, and valve; save/reload
a draft; review mappings; apply; check HA RGBW/tilt features and native classes;
retain a custom entity ID/name across reload; and undo a tilt edit. It also converts
an existing cover to a valve and reverses the conversion, retaining the original
cover registry record and removing only the newly introduced valve. Desktop and
mobile tables are checked, including readable name/role controls and contained
horizontal scrolling. There are no device-service calls or browser errors.
Physical movement, strip wiring/color order, and hardware acceptance remain
separate user tests.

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

## Binary inputs as button events (local, unreleased)

Existing single physical inputs offer an inline **Input type** selector (Polish:
**Czujnik binarny / Zdarzenia przycisku**). For example, MROL `0x0000196A`
shows its four inputs under **Wejścia**, separately from the four motor rows.
The choice retains the input number, state binding, native resource ID, name,
area, and independent HA exposure checkbox. Other inputs, motor feedback,
output bindings, and flags remain unchanged.

Button mode uses the existing `touch_buttons` library API and HA `event` platform.
It reports `press`, `release`, `long_press`, and `double_press`, with the same
800 ms long-press and 400 ms double-press thresholds as M-DOT. Recognition follows
received binary-state transitions; the device must broadcast both input states.
This mode does not turn an input into an HA `button` command entity.

A type change creates an entity in another HA domain. The panel updates the
entity-ID preview and warns about automation references. Review shows the old
entity removed and its replacement added. Changing the mode back in the same
draft restores the original mapping; after applying, use reviewed undo/history
to restore the previous complete configuration and its registry preferences.
Binary-sensor device classes do not become event metadata. Existing event timing
is preserved when the mode is unchanged. Browser save/reload retains mode edits.

Eligibility is derived from one existing `binout.1..24` or `bin.1..144` binding.
These are decoded bank limits, not claims about a module's physical input count.
M-DOT retains its model-specific field limits and dedicated field editor.
Output feedback (`binout.25+`), flags, analog values, and compound state mappings
cannot be converted. The compiler rechecks trusted source bindings and rejects
multiple event owners for one input. It never trusts a client-supplied channel.

This extension requires the locally modified sibling `aioampio`; it is not part
of the published dependency yet. Bootstrap advertises its capability, so ordinary
published-library installs hide the new selector and retain their current source
configuration. No dependency version has been bumped or released. Raw synthetic
MROL frame tests and HA apply/undo tests do not establish physical acceptance;
check actual wired-button transitions manually before using them in automations.

## Consistent bulk selection

Motor and RGBW tables and all three M-DOT field tables use the same independent
selection column as ordinary module editors. Each row has a selection checkbox
beside its channel number, with a matching select-all checkbox in that table's
header and highlighting for selected rows. Partial selection is reflected in the
header. This is separate from the HA exposure checkbox at the right.

Selecting rows opens the existing bulk editor for shared area assignment and
numbered names. Selecting rows alone changes neither configuration nor exposure.
Select-all affects only that table and retains selections in other tables;
clearing it also leaves those other selections intact. On M-DOT, buttons, symbol
backlights, and status LEDs therefore have independent selection scopes. MROL
motor selection does not include its extra inputs. The same table-local behavior
also applies to ordinary and MSERV section tables.

This addition does not create physical motor groups or send commands. Unsupported
legacy M-DOT-15 output proposals remain unavailable; selecting existing imported
entries only edits their configuration metadata through the normal review flow.

## Bulk motor function, cover class, and tilt

A selection containing only canonical MROL motor rows offers a shared **Function**
choice: **Cover / gate** or **Valve**. Selecting extra inputs, flags, or custom
mappings hides the motor-specific controls. Existing metadata controls and HA
exposure remain available for compatible selections; role edits never expose an
excluded motor automatically. The default motor naming prefix is **Napęd**.

When every selected motor is a cover, the toolbar additionally offers the native
HA cover device class and a shared tilt choice (**Support tilt** / **No tilt**).
A cover class can also be edited in bulk for other existing cover rows. Mixed
cover/valve selections offer the common role choice and omit class/tilt controls.
After choosing covers, those controls become available. An empty action choice
makes no edit. Bulk device-class selection separates **Choose** from the explicit
**None / default** action, so an assigned class can be cleared directly. This
also applies to sensor and binary-sensor bulk editors. Tilt form values are
converted to real booleans and nonboolean patches are rejected before draft
changes.

Converting to valves clears tilt and omits cover-only device-class metadata from
compiled valve definitions. A pending cover class stays in the browser draft for
a return to cover mode. Returning to covers leaves tilt disabled until explicitly
selected; use ordinary draft undo or reviewed history restoration to recover the
previous full configuration. Native resource IDs, names, areas, motor position and
relay channels, other motors, inputs, and flags remain preserved. Tilt changes
only add/remove the selected motor's known tilt feedback channel.

Review shows a class/tilt edit in the existing cover domain as metadata/routing
changes. Cover-to-valve conversion removes the old cover and adds a valve with
the same native resource ID, so automation references may need updating. The
ordinary domain-change notice, complete configuration review, and explicit HA
save confirmation remain in effect. These operations configure HA entities and
send no motor-control commands.

## Bulk editing binary flags and Satel alarm zones

Binary-flag and Satel alarm-zone tables now share ordinary row selection: a
left-hand checkbox, a table-local select-all header with partial state, and
highlighting. Selection remains independent of the HA exposure checkbox.
The toolbar appears beside the most recently used table; only one toolbar is
shown even when the selection spans ordinary rows, flags, and alarm zones.
Clearing one table leaves selections in other tables intact.

Shared actions include area assignment, numbered names, and HA exposure. The
initial naming prefix is **Flaga** for flags and **Strefa** for alarm zones; an
explicitly entered value, including an empty field, is retained while editing. A
selection of binary-sensor flags additionally offers a binary-sensor device
class. Mixed sensor/switch selections do not offer an incompatible class editor;
alarm zones keep their alarm domain. Flag types and physical numbers remain
individual row settings. Existing IDs, flag numbers, alarm-state bindings, PIN
settings, and the command-status sensor are preserved.

Bulk changes are checked against a complete copy before modifying any live draft
resource. An invalid flag class, stale selection reference, locked zone, or
unavailable panel field rejects the entire operation without partial edits.
Each collection uses its existing editor's validation. Selection references are
separate from native resource IDs and are never exported to aioampio YAML.
Removing a selected new flag also removes its selection reference. Saved browser
drafts retain edits, while transient row selection stays in the current panel.

## Bulk HA exposure

The selection toolbar offers **HA exposure** (Polish: **Udostępnianie w HA**) with
**Expose** / **Do not expose** choices. It applies to the selected ordinary rows,
motor/RGBW rows, and M-DOT fields without changing their function, name, area,
physical mapping, or gesture settings. Other rows retain their current exposure;
multiple physical views of one imported entity stay synchronized. Selecting rows
by itself still makes no configuration change.

The control supports mixed current exposure. Its empty initial choice performs
no action. Form strings are explicitly converted to booleans; the model rejects
nonboolean exposure patches before mutating any row. If a selection contains an
unverified legacy M-DOT-15 output proposal from an older browser draft, bulk
exposure is unavailable while bulk exclusion remains available. Model checks
also reject a forged mixed enable operation atomically. Existing imported output
entries retain ordinary metadata/exposure editing.

Changes stay in the browser draft and survive its save/reload. Configuration
review shows excluded resources as removals; restoring exposure in the same draft
restores their source definitions and produces an unchanged review. Existing
validation still checks group dependencies and all other configuration rules.
Nothing is applied to HA until the ordinary reviewed-save confirmation.

## Per-input gesture settings (local, unreleased)

A compact settings icon beside each button-event name opens **Gesture settings**
(Polish: **Ustawienia gestów**). It is available for existing M-DOT fields,
inactive M-DOT proposals, and ordinary wired inputs after choosing event mode.
Binary sensors, lights, flags, and outputs have no gesture-settings control.
The ordinary table gains no timing columns.

The dialog edits two integer millisecond thresholds for that input:

- **Long press**: 1–60000 ms, default 800 ms.
- **Double press**: 1–5000 ms, default 400 ms. This is the gap from the first
  release to the next press, not the combined duration of both clicks.

**Restore defaults** changes the dialog values to 800/400. **Save in draft**
updates the browser project only; **Cancel**, the close icon, and Escape discard
unconfirmed dialog values. Enter confirms valid values. Invalid input stays in
the dialog with an explanation and leaves the project unchanged. Focus returns
to the original settings button. Applying a change to HA still requires the
ordinary configuration review and confirmation.

Edits preserve resource IDs, input bindings, names, areas, and exposure. Timing
changes retain the event entity's identity and appear as metadata changes in
review. Unchanged implicit defaults stay omitted from YAML; explicit imported
thresholds are retained. The server independently checks integer types and bounds.
Older browser drafts inherit their source timing values. Saved edits survive
reloads for both dedicated M-DOT rows and generic/specialized module inputs.
Mode changes in the same draft retain the chosen timing for a return to event
mode; binary-sensor configuration never contains gesture parameters.

Recognition uses received input-state transitions in the library; these settings
do not program physical module firmware. No additional library change or release
is required for timing itself. Physical acceptance of each button and its input
broadcast settings remains a separate user test.

## M-DOT field configuration

M-DOT-2/4/6/9/15 have dedicated field tables, following the published
library's model limits: model 33 has two fields, 8 has four, 32 has six, 11 has
nine, and 27 has fifteen. Three separate collapsible sections configure:

- A touch-button **event** entity: press, release, long press, and double press.
- A symbol-backlight **light** entity.
- A status-indicator **light** entity.

Each table has one row per physical field, with columns for selection, field number, name
(including the native HA icon and a discreet entity ID preview), area, and exposure.
Buttons start expanded; symbol backlights and status indicators start collapsed.
Section state survives edits. The header checkbox explicitly enables/disables that
type across all available fields, with a mixed state for partial selection. Section
headings show enabled/total counts. An independent **Whole-panel buzzer** section
configures one **siren** entity. Binary flags and additional imported functions
remain available below the field tables.
These controls configure HA entities; they do not activate indicators, sound the
buzzer, or simulate a physical touch.

Field counts establish touch-event limits, not output-command compatibility. The
legacy M-DOT-15 investigated in the local knowledge base uses protocol 11, for
which no working direct LED/status/buzzer commands were recovered. aioampio's
configuration schema does not record protocol, and there is no verified revision
profile to distinguish a supported M-DOT-15 output variant. The prototype therefore
conservatively blocks new symbol, status, and buzzer entities for model 27, both in
the editor and in server compilation. These sections show an explanation and only
existing imported entries, or an enabled proposal retained from an older browser
draft so it can be unchecked. Existing entries retain metadata/exposure editing;
this does not establish hardware support. Touch events and flags remain available.
No protocol cutoff is guessed from software/PCB numbers. See the local research in
[`ampio-kb`](https://github.com/kstaniek/ampio-kb/blob/main/docs/touch-panels.md).

Existing resources are matched to their physical field/surface, independently of
ID spelling, and retain their IDs and raw mappings. Generic browser drafts for
configured panels migrate by stable source keys, preserving names, areas, exposure,
flags, and pending edits. New proposals start inactive. Existing native gesture
timing values are preserved unless explicitly edited in **Gesture settings**.
New touch entities start with the library defaults. Complete YAML backups retain
those timing values and all hidden source metadata.

The server accepts only predefined slots on supported model IDs. New event inputs,
LED fields/surfaces, and the module-wide buzzer are generated from the slot key;
browser-supplied physical bindings cannot replace them. Occupied slots, duplicate
physical resources, mismatched numbers/types, unsupported models, and out-of-range
fields are rejected. ID allocation avoids collisions with existing ordinary
resources. Old binary-state entities remain separate rather than being silently
converted to touch events. The discovery template uses the same server field-count
map, and the frontend/server limits are checked against the installed library.

Before the table split and legacy-output restriction, validation on 2026-12-04
passed 560 Python tests on HA 2026.11.0 and another 560
on local Core 2026.12.0.dev0, plus 54 browser-model tests. Disposable Chrome
acceptance on HA 8125 with synthetic MQTT verified inactive proposals, complete and
mixed column selection, field 15 event/symbol/status resources plus one buzzer,
browser-draft save/reload, reviewed YAML bindings, apply/reload/undo, registry
preferences, and preservation of nondefault gesture timing/native IDs on an
existing panel. Desktop/mobile tables and native event types were checked. It
reported no browser errors or HA device-service calls. Physical indicator colors,
buzzer sound, and touch hardware acceptance remain separate tests.

No dependency/library changes, commits, pushes, or releases are part of this stage.
Private evidence uses the `touch-*` prefix in the preview directory.

That earlier preview verification loaded field tables for the configured M-DOT-4, M-DOT-15,
and M-DOT-2. The complete 43-module source compiled unchanged. A read-only Chrome
scenario reviewed one new field-15 symbol proposal and discarded it without any
apply/service command. Full entry data, including connection settings, stayed
unchanged. All 563 entity records and 45 device records retained IDs/preferences;
only routine device `modified_at` was excluded. Transaction journal and discovery
inventory SHA-256 hashes were unchanged. MQTT was connected and ordinary HA 8123
remained reachable. Temporary HA 8125 and its synthetic MQTT peer were stopped.
No commits, pushes, library/dependency changes, or releases were created.

The subsequent table split and M-DOT-15 output restriction passed 60 targeted
Python tests on local Core 2026.12.0.dev0 and 55 frontend-model tests. Read-only
Chrome acceptance on HA 8124 verified three separate four-column tables, partial
and bulk exposure, sections staying open after edits, legacy sections showing
only existing entries, desktop/mobile layout, and an unchanged full-source review
after discarding browser edits. It recorded no page errors, HA apply requests, or
device-service calls. The current 43-module configuration compiled unchanged;
all 556 Ampio entity records and 44 associated device records retained their data
(excluding routine device `modified_at`). Entry data, transaction history, and
discovery inventory hashes were unchanged. Preview 8124 was restarted with the new
backend and left running. No physical control acceptance was performed.

## MRT zone settings

The MRT table keeps zone number, name, area, and exposure together. A settings icon
beside each zone name opens **Zone settings** (**Ustawienia strefy**), using the
same dialog pattern as M-DOT gesture settings. Minimum and maximum setpoint limits
are edited together outside the table. They are Home Assistant climate limits;
valid values satisfy `0 <= minimum < maximum <= 100` °C.

**Save in draft** updates the selected zone's in-memory draft. **Cancel**, the
close icon, and Escape discard temporary dialog edits. Enter saves valid values.
The ordinary browser **Save draft** and reviewed **Apply in HA** workflow still
controls persistence. Existing custom limits, native IDs, routing, exposure,
and per-zone area overrides are retained.
