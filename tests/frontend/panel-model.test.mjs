import {
  selectionEntries,
  selectionKey,
  updateSelection,
  numberSelection,
} from "../../custom_components/ampio/frontend/selection.mjs";
import { gestureValues } from "../../custom_components/ampio/frontend/button-gestures.mjs";
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  supportsMotionEvent,
  motionCompanion,
} from "../../custom_components/ampio/frontend/motion-events.mjs";
import { serverSections } from "../../custom_components/ampio/frontend/server-panel.mjs";
import { previewIconState } from "../../custom_components/ampio/frontend/entity-icons.mjs";
import { selectPanelEntry } from "../../custom_components/ampio/frontend/onboarding.mjs";
import {
  addDiscoveredModule,
  discoverySource,
  discoveryRows,
  moduleIdentity,
  useDiscoveryName,
} from "../../custom_components/ampio/frontend/discovery.mjs";
import {
  entityIdCandidates,
  formatCanId,
} from "../../custom_components/ampio/frontend/entity-identifiers.mjs";
import {
  buildProject,
  formatChannelNumbers,
  clone,
  updateRows,
  setGroupMembers,
  validateProject,
  changesBetween,
  loadSaved,
  saveProject,
} from "../../custom_components/ampio/frontend/model.mjs";
function configuration(model = 4, pcb = 5) {
  return {
    devices: [
      {
        can_id: 6686,
        model,
        pcb,
        name: "Relay",
        area: "Garage",
        lights: Array.from({ length: model === 17 ? 16 : 8 }, (_, i) => ({
          id: `light${i + 1}`,
          name: `Light ${i + 1}`,
          states: [
            `binout.${i + 25}`,
            ...(model === 17 ? [`aout.${i + 1}`] : []),
          ],
        })),
        light_groups: [
          {
            id: "garage",
            name: "Garage",
            members: ["light3", "light5", "00001a1e_light6"],
          },
        ],
      },
    ],
  };
}
const storage = () => {
  const data = new Map();
  return {
    getItem: (k) => data.get(k) || null,
    setItem: (k, v) => data.set(k, v),
  };
};

test("onboarding links select their connection instead of an existing first gateway", () => {
  const entries = [
    { entry_id: "old" },
    { entry_id: "new", setup_id: "created-flow" },
  ];
  assert.equal(
    selectPanelEntry(entries, "?setup=created-flow").entry_id,
    "new",
  );
  assert.equal(selectPanelEntry(entries, "?entry_id=new").entry_id, "new");
  assert.equal(selectPanelEntry(entries, "").entry_id, "old");
});
test("an obsolete onboarding link never silently opens another connection", () => {
  const entries = [{ entry_id: "old", setup_id: "some-flow" }];
  assert.equal(selectPanelEntry(entries, "?setup=deleted-flow"), null);
  assert.equal(
    selectPanelEntry(entries, "?entry_id=missing&setup=some-flow"),
    null,
  );
  assert.equal(selectPanelEntry([], ""), null);
});

const discoveryCandidate = () => ({
  discovery_id: "trusted",
  factory_id: 0x900,
  can_id: 0x456,
  model: 44,
  pcb: 1,
  limits: { flags: 32 },
  configured: false,
  notes: ["Propozycje profilu"],
  configuration: {
    can_id: 0x456,
    model: 44,
    pcb: 1,
    name: "MSENS",
    sensors: [
      {
        id: "temperature1",
        name: "Temperature",
        states: ["temperature.1"],
        device_class: "temperature",
      },
      {
        id: "humidity1",
        name: "Humidity",
        states: ["s16b.1"],
        device_class: "humidity",
      },
    ],
  },
});
test("module identity uses live discovery metadata without changing the editable profile", () => {
  const module = { key: "00000123", model: 27, pcb: 2, protocol: 99 };
  const row = {
    configured_key: module.key,
    can_id: 0x456,
    model: 27,
    pcb: 2,
    protocol: 11,
    configuration: null,
  };
  const inventory = { modules: [row] };
  const before = clone({ module, inventory });
  assert.deepEqual(moduleIdentity(module, inventory), {
    pcb: 2,
    protocol: 11,
    discoveredPcb: true,
    pcbMismatch: false,
  });
  row.pcb = 3;
  row.protocol = 23;
  assert.deepEqual(moduleIdentity(module, inventory), {
    pcb: 3,
    protocol: 23,
    discoveredPcb: true,
    pcbMismatch: true,
  });
  assert.deepEqual(module, before.module);
});

test("missing, ambiguous and mismatched discovery never invent a protocol", () => {
  const module = { key: "00000123", model: 8, pcb: 4, protocol: 99 };
  const row = { can_id: 0x123, model: 8, pcb: 2 };
  for (const inventory of [
    undefined,
    { modules: [] },
    { modules: [{ ...row, model: 27, protocol: 11 }] },
    { modules: [{ ...row, configured_key: "00000999", protocol: 23 }] },
    {
      modules: [
        { ...row, protocol: 11 },
        { ...row, protocol: 23 },
      ],
    },
  ]) {
    assert.deepEqual(moduleIdentity(module, inventory), {
      pcb: 4,
      protocol: null,
      discoveredPcb: false,
      pcbMismatch: false,
    });
  }
  assert.equal(moduleIdentity(module, { modules: [row] }).protocol, null);
  assert.equal(moduleIdentity({ ...module, pcb: 0 }).pcb, null);
});

test("identity values are bounded wire bytes, including zero, and work for new modules", () => {
  const candidate = { ...discoveryCandidate(), protocol: 23 };
  const module = addDiscoveredModule({ version: 1, modules: [] }, candidate);
  assert.equal(moduleIdentity(module, { modules: [candidate] }).protocol, 23);
  for (const value of [-1, 256, 1.5, "23", null, undefined, true])
    assert.equal(
      moduleIdentity(module, { modules: [{ ...candidate, protocol: value }] })
        .protocol,
      null,
    );
  assert.equal(
    moduleIdentity(module, { modules: [{ ...candidate, protocol: 0 }] })
      .protocol,
    0,
  );
});

function nameInventory() {
  return {
    modules: [
      {
        discovery_id: "renamed",
        configured: true,
        configured_key: "00001a1e",
        model: 4,
        name_read: true,
        can_use_name: true,
        differences: [
          { field: "name", configured: "Relay", discovered: "Żaluzje 3" },
        ],
      },
    ],
  };
}
test("discovery shows configured name differences by default and leaves inventory order intact", () => {
  const changed = nameInventory().modules[0];
  const unchanged = { ...changed, discovery_id: "same", differences: [] };
  const fresh = { configured: false, differences: [] };
  const inventory = { modules: [unchanged, fresh, changed] };
  const before = clone(inventory);
  assert.deepEqual(discoveryRows(inventory), [changed, fresh]);
  assert.deepEqual(discoveryRows(inventory, true), [changed, fresh, unchanged]);
  assert.deepEqual(inventory, before);
});
test("copying a discovered name changes only the draft name and remains reviewable", () => {
  const source = buildProject(configuration()),
    project = clone(source);
  const inventory = nameInventory(),
    before = clone(inventory);
  const expected = clone(source);
  expected.modules[0].name = "Żaluzje 3";
  const module = useDiscoveryName(project, inventory, "renamed", "discovered");
  assert.equal(module.name, "Żaluzje 3");
  assert.deepEqual(project, expected);
  assert.equal(source.modules[0].name, "Relay");
  assert.deepEqual(inventory, before);
  assert.equal(changesBetween(source, project).length, 1);
  const store = storage();
  saveProject(store, "draft", project);
  assert.deepEqual(loadSaved(store, "draft", source), project);
});
test("discovery name choices are reversible and independent across multiple modules", () => {
  const configurationCopy = configuration();
  configurationCopy.devices.push({
    ...clone(configurationCopy.devices[0]),
    can_id: 0x1965,
    name: "Żaluzje 1",
  });
  const source = buildProject(configurationCopy),
    project = clone(source);
  const inventory = nameInventory();
  inventory.modules.push({
    ...clone(inventory.modules[0]),
    discovery_id: "second",
    configured_key: "00001965",
    differences: [
      { field: "name", configured: "Żaluzje 1", discovered: "Żaluzje 3" },
    ],
  });
  const before = clone(inventory);
  project.modules[0].name = "My unsaved alias";
  useDiscoveryName(project, inventory, "renamed", "configured");
  assert.deepEqual(project, source);
  useDiscoveryName(project, inventory, "renamed", "discovered");
  useDiscoveryName(project, inventory, "second", "discovered");
  assert.equal(changesBetween(source, project).length, 2);
  useDiscoveryName(project, inventory, "renamed", "configured");
  assert.deepEqual(project.modules[0], source.modules[0]);
  assert.equal(project.modules[1].name, "Żaluzje 3");
  useDiscoveryName(project, inventory, "second", "configured");
  assert.deepEqual(project, source);
  assert.deepEqual(inventory, before);
  for (const invalid of [undefined, null, "name", "__proto__", "toString"])
    assert.throws(() =>
      useDiscoveryName(project, inventory, "renamed", invalid),
    );
  assert.deepEqual(project, source);
});
test("copying a discovered name rejects unread names and ambiguous or mismatched identities atomically", () => {
  const source = buildProject(configuration());
  for (const patch of [
    { name_read: false },
    { can_use_name: false },
    { configured: false },
    { model: 3 },
    { configured_key: "missing" },
    { differences: [] },
    { differences: [{ field: "name", discovered: "  " }] },
  ]) {
    const inventory = nameInventory();
    Object.assign(inventory.modules[0], patch);
    const project = clone(source);
    assert.throws(() =>
      useDiscoveryName(project, inventory, "renamed", "discovered"),
    );
    assert.deepEqual(project, source);
  }
  const inventory = nameInventory();
  inventory.modules.push(clone(inventory.modules[0]));
  assert.throws(() =>
    useDiscoveryName(source, inventory, "renamed", "discovered"),
  );
});

test("discovered modules start inactive, create a reviewable draft, and survive browser reload", () => {
  const source = buildProject(configuration()),
    project = clone(source),
    candidate = discoveryCandidate();
  const snapshot = clone(candidate);
  const added = addDiscoveredModule(project, candidate);
  assert(added.newModule);
  assert(added.rows.every((r) => !r.enabled));
  assert.equal(added.discoveryId, "trusted");
  assert.equal(changesBetween(source, project).length, 1);
  assert.deepEqual(candidate, snapshot);
  const store = storage();
  saveProject(store, "draft", project);
  assert.deepEqual(loadSaved(store, "draft", source), project);
  assert.throws(() => addDiscoveredModule(project, candidate), /już/);
});
test("new-module removal is dirty even when the module was saved as a browser draft", () => {
  const source = buildProject(configuration());
  addDiscoveredModule(source, discoveryCandidate());
  const project = clone(source);
  project.modules.pop();
  assert.equal(changesBetween(source, project).length, 1);
  validateProject(project);
});
test("discovery profiles offer missing measurements inactive without changing existing routing", () => {
  const candidate = discoveryCandidate();
  const configured = clone(candidate.configuration);
  configured.sensors = [
    {
      id: "custom1",
      name: "Custom temperature",
      states: ["temperature.1"],
      device_class: "temperature",
    },
  ];
  const before = clone(configured);
  const project = discoverySource(
    { devices: [configured] },
    { modules: [candidate] },
  );
  assert.equal(project.modules[0].rows.length, 2);
  assert.equal(project.modules[0].rows[0].nativeId, "custom1");
  assert(project.modules[0].rows[0].enabled);
  assert(!project.modules[0].rows[1].enabled);
  assert.equal(project.modules[0].discoveryId, "trusted");
  assert.deepEqual(configured, before);
});
test("discovered output limits keep absent physical slots out of the editor", () => {
  const candidate = discoveryCandidate();
  candidate.configuration = { can_id: 0x456, model: 4, pcb: 5, name: "Relay" };
  candidate.limits.outputs = 4;
  const project = buildProject({ devices: [] });
  const module = addDiscoveredModule(project, candidate);
  assert.equal(module.rows.length, 4);
  assert(module.rows.every((r) => r.role === "light" && !r.enabled));
});
function heatingOutputs() {
  return {
    devices: [
      {
        can_id: 6684,
        model: 4,
        pcb: 5,
        name: "Ogrzewanie",
        area: "Serwerownia",
        binary_sensors: Array.from({ length: 8 }, (_, i) => ({
          id: `switch${i + 1}`,
          name: `Ogrzewanie ${i + 1}`,
          area: `Pokój ${i + 1}`,
          states: [`binout.${i + 25}`],
          device_class: "heat",
        })),
      },
    ],
  };
}
test("heating feedback sensors populate physical output descriptions and retain their HA domain", () => {
  const raw = heatingOutputs(),
    before = clone(raw),
    p = buildProject(raw),
    m = p.modules[0];
  assert.equal(m.rows.length, 8);
  assert(
    m.rows.every(
      (r) =>
        r.role === "binary_sensor" &&
        r.enabled &&
        r.entityDomain === "binary_sensor",
    ),
  );
  assert.deepEqual(
    m.rows.map((r) => r.name),
    raw.devices[0].binary_sensors.map((r) => r.name),
  );
  assert.deepEqual(
    m.rows.map((r) => r.nativeId),
    raw.devices[0].binary_sensors.map((r) => r.id),
  );
  assert(m.rows.every((r) => r.deviceClass === "heat" && !r.section));
  assert(entityIdCandidates(p).every((c) => c.domain === "binary_sensor"));
  assert.throws(() => setGroupMembers(m, null, [m.rows[0].key]), /światło/);
  updateRows(m, [m.rows[0].key], { role: "switch" });
  assert.equal(m.rows[0].entityDomain, undefined);
  assert.equal(entityIdCandidates(p)[0].domain, "switch");
  updateRows(m, [m.rows[0].key], { role: "binary_sensor" });
  assert.equal(m.rows[0].deviceClass, "heat");
  validateProject(p);
  assert.deepEqual(raw, before);
});
test("output-state sensors use bound channels; inputs and ambiguous bindings stay separate", () => {
  const raw = heatingOutputs();
  raw.devices[0].binary_sensors = [
    {
      id: "unrelated99",
      name: "Output seven",
      states: "binout.31",
      device_class: "heat",
    },
    { id: "input1", name: "Input", states: "binout.1" },
    { id: "mixed2", name: "Mixed", states: ["binout.26", "bin.1"] },
    { id: "flag1", name: "Flag", states: "flag.1" },
  ];
  const m = buildProject(raw).modules[0];
  assert.equal(
    m.rows.find((r) => r.key === "output-7").nativeId,
    "unrelated99",
  );
  assert.equal(m.rows.find((r) => r.key === "output-1").role, "light");
  assert.equal(m.rows.filter((r) => r.section === "functions").length, 2);
  assert.equal(m.flags.length, 1);
});
test("legacy empty output slots absorb sensor descriptions and edits without duplicate rows", () => {
  const source = buildProject(heatingOutputs()),
    legacy = clone(source),
    m = legacy.modules[0];
  const sensors = clone(m.rows).map((r, i) => ({
    ...r,
    key: `binary_sensors/${r.nativeId}`,
    role: "Czujnik",
    section: "functions",
    number: i + 9,
  }));
  m.rows = m.rows.map((r) => ({
    key: r.key,
    number: r.number,
    nativeId: null,
    role: "none",
    name: "",
    area: "",
    enabled: false,
    locked: false,
    channel: r.channel,
  }));
  sensors[0].name = "Moja nazwa";
  sensors[0].area = "Mój obszar";
  sensors[0].deviceClass = "problem";
  sensors[1].enabled = false;
  m.rows[2].name = "Opis wpisany przy wyjściu";
  m.rows.push(...sensors);
  const s = storage();
  s.setItem("old", JSON.stringify(legacy));
  const restored = loadSaved(s, "old", source),
    actual = restored.modules[0];
  assert.equal(actual.rows.length, 8);
  assert.equal(actual.rows[0].name, "Moja nazwa");
  assert.equal(actual.rows[0].area, "Mój obszar");
  assert.equal(actual.rows[0].deviceClass, "problem");
  assert.equal(actual.rows[1].enabled, false);
  assert.equal(actual.rows[1].role, "binary_sensor");
  assert.equal(actual.rows[2].name, "Opis wpisany przy wyjściu");
  assert.deepEqual(
    actual.rows.map((r) => r.nativeId),
    source.modules[0].rows.map((r) => r.nativeId),
  );
  saveProject(s, "new", restored);
  assert.deepEqual(loadSaved(s, "new", source), restored);
  // An intentional role chosen in the former empty slot remains a user edit.
  legacy.modules[0].rows[0].role = "light";
  legacy.modules[0].rows[0].enabled = true;
  legacy.modules[0].rows[0].name = "My draft light";
  s.setItem("custom", JSON.stringify(legacy));
  const customized = loadSaved(s, "custom", source).modules[0];
  assert.equal(customized.rows[0].role, "light");
  assert.equal(customized.rows[0].name, "My draft light");
  assert.equal(customized.rows[0].entityDomain, undefined);
  assert.equal(
    customized.rows.find((r) => r.key === "binary_sensors/switch1").name,
    "Moja nazwa",
  );
});
test("channel numbering is derived consistently across generic module resources", () => {
  const raw = {
    devices: [
      {
        can_id: 1,
        model: 10,
        name: "Mixed",
        switches: [{ id: "switch99", name: "Relay", states: ["binout.32"] }],
        binary_sensors: [
          { id: "input99", name: "Input", states: "binout.6" },
          { id: "satel1", name: "Satel input", states: "bin.128" },
          { id: "mixed3", name: "Mixed", states: ["bin.3", "binout.25"] },
          { id: "missing4", name: "Unbound" },
        ],
        lights: [
          {
            id: "rgb99",
            name: "RGB",
            states: [
              "rgb.1",
              "binout.25",
              "binout.26",
              "binout.27",
              "binout.28",
            ],
          },
        ],
        sensors: [{ id: "sensor99", name: "Pressure", states: "s16b.3" }],
        touch_buttons: [{ id: "button1", name: "Touch", states: "binout.10" }],
        panel_lights: [
          { id: "symbol99", name: "Symbol", field: 10, surface: "backlight" },
        ],
        panel_buzzers: [{ id: "buzzer999", name: "Buzzer" }],
        climates: [
          { id: "climate1", name: "Heat", states: ["heating.7", "zone.7"] },
        ],
      },
    ],
  };
  const before = clone(raw),
    m = buildProject(raw).modules[0];
  const check = (id, kind, expected) => {
    const row = m.rows.find((r) => r.nativeId === id);
    assert.equal(row.channel.kind, kind);
    assert.equal(formatChannelNumbers(row.channel.numbers), expected);
  };
  check("switch99", "output", "8");
  check("input99", "input", "6");
  check("satel1", "input", "128");
  check("rgb99", "output", "1, 2, 3, 4");
  check("sensor99", "measurement", "3");
  check("button1", "input", "10");
  check("symbol99", "field", "10");
  check("climate1", "zone", "7");
  check("buzzer999", "module", "—");
  check("mixed3", "custom", "—");
  check("missing4", "custom", "—");
  assert.equal(formatChannelNumbers([10, 1, 1, 0, NaN, 2]), "1, 2, 10");
  assert.deepEqual(raw, before);
});
test("entity ID candidates preserve resource identity, draft roles, groups, and inherited areas", async () => {
  const { addFlag, updateFlag } = await import(
    "../../custom_components/ampio/frontend/model.mjs"
  );
  const p = buildProject(configuration()),
    m = p.modules[0];
  m.rows[0].role = "switch";
  m.rows[1].role = "none";
  const flag = addFlag(m);
  updateFlag(m, flag.key, { role: "switch", name: "Żółta flaga" });
  const before = clone(p),
    candidates = entityIdCandidates(p);
  assert.equal(formatCanId(m.key), "0x00001A1E");
  const first = candidates.find((r) => r.key.endsWith("/rows/output-1"));
  assert.equal(first.domain, "switch");
  assert.equal(first.native_id, "light1");
  assert.equal(first.device_area, "Garage");
  assert(!candidates.some((r) => r.key.endsWith("/rows/output-2")));
  const group = candidates.find((r) => r.group);
  assert.equal(group.native_id, "garage");
  assert.equal(group.domain, "light");
  assert.equal(
    candidates.find((r) => r.name === "Żółta flaga").domain,
    "switch",
  );
  assert.deepEqual(p, before);
  const satel = entityIdCandidates(buildProject(satelConfiguration()));
  assert.equal(satel.find((r) => r.native_id === "text1").domain, "sensor");
  assert.equal(
    satel.filter((r) => r.domain === "alarm_control_panel").length,
    8,
  );
});
test("MROL logical channels retain position, tilt, and relay bindings", () => {
  const m = buildProject({
    devices: [
      {
        can_id: 3,
        model: 3,
        name: "Blinds",
        covers: [
          {
            id: "cover99",
            name: "Blind",
            states: ["aout.4", "aout.10", "binout.31", "binout.32"],
          },
        ],
        valves: [
          {
            id: "valve99",
            name: "Valve",
            states: ["aout.3", "binout.29", "binout.30"],
          },
        ],
      },
    ],
  }).modules[0];
  assert.deepEqual(
    m.rows.map((r) => r.channel.numbers),
    [[4], [3]],
  );
  assert.equal(m.rows[0].channel.bindings.length, 4);
});

test("MROL input mode changes retain physical binding, name, class and exposure", () => {
  const config = {
    devices: [
      {
        can_id: 0x196a,
        model: 3,
        pcb: 2,
        name: "Blind",
        covers: [
          {
            id: "cover1",
            name: "Cover",
            states: ["aout.1", "aout.7", "binout.25", "binout.26"],
          },
        ],
        binary_sensors: [
          {
            id: "input1",
            name: "Wall key",
            area: "Bath",
            states: ["binout.1"],
            device_class: "motion",
          },
        ],
      },
    ],
  };
  const original = clone(config),
    source = buildProject(config),
    module = source.modules[0];
  const row = module.rows.find((r) => r.nativeId === "input1");
  assert.equal(row.inputBinding, "binout.1");
  assert.equal(row.inputMode, "binary_sensor");
  updateRows(module, [row.key], { enabled: false });
  updateRows(module, [row.key], { inputMode: "touch_button" });
  assert(!row.enabled);
  assert.equal(previewIconState(row).attributes.device_class, "button");
  assert.equal(
    entityIdCandidates(source).find((c) => c.native_id === "input1").domain,
    "event",
  );
  const store = storage();
  saveProject(store, "input-events", source);
  const restored = loadSaved(store, "input-events", buildProject(config));
  const saved = restored.modules[0].rows.find((r) => r.nativeId === "input1");
  assert.equal(saved.inputMode, "touch_button");
  assert.equal(saved.entityDomain, "event");
  updateRows(module, [row.key], { inputMode: "binary_sensor" });
  assert.equal(row.deviceClass, "motion");
  assert.equal(row.area, "Bath");
  assert.equal(row.name, "Wall key");
  assert.equal(row.sourceKind, "binary_sensors");
  assert.equal(row.key, "binary_sensors/input1");
  assert.equal(previewIconState(row).attributes.device_class, "motion");
  assert.deepEqual(config, original);
});

test("input modes exclude output feedback, flags and compound mappings", () => {
  const module = buildProject({
    devices: [
      {
        can_id: 1,
        model: 3,
        pcb: 2,
        name: "MROL",
        binary_sensors: [
          { id: "output1", name: "Output", states: ["binout.25"] },
          { id: "multi", name: "Mixed", states: ["binout.1", "binout.2"] },
          { id: "flag1", name: "Flag", states: ["flag.1"] },
        ],
      },
    ],
  }).modules[0];
  for (const row of module.rows) {
    assert(!row.inputBinding);
    assert.throws(
      () => updateRows(module, [row.key], { inputMode: "touch_button" }),
      /wejście/,
    );
  }
  assert(!module.flags[0].inputBinding);
});

test("imported wired event can become a binary sensor and duplicate event owners are blocked", () => {
  const module = buildProject({
    devices: [
      {
        can_id: 1,
        model: 3,
        pcb: 2,
        name: "MROL",
        touch_buttons: [{ id: "key", name: "Key", states: ["binout.1"] }],
        binary_sensors: [
          { id: "sensor", name: "Sensor", states: ["binout.1"] },
        ],
      },
    ],
  }).modules[0];
  const event = module.rows.find((r) => r.nativeId === "key"),
    sensor = module.rows.find((r) => r.nativeId === "sensor");
  assert.throws(
    () => updateRows(module, [sensor.key], { inputMode: "touch_button" }),
    /encję zdarzeń/,
  );
  updateRows(module, [event.key], { inputMode: "binary_sensor" });
  assert.equal(event.entityDomain, "binary_sensor");
  assert(!previewIconState(event).attributes.device_class);
});
test("specialized profiles retain extra inputs and migrate old drafts without role changes", () => {
  const raw = configuration();
  raw.devices[0].binary_sensors = [
    { id: "input99", name: "Door", states: "binout.6", device_class: "door" },
  ];
  const source = buildProject(raw),
    m = source.modules[0];
  assert.equal(m.rows.length, 9);
  const input = m.rows.find((r) => r.nativeId === "input99");
  assert.equal(input.section, "functions");
  assert.equal(formatChannelNumbers(input.channel.numbers), "6");
  assert.throws(
    () => updateRows(m, [input.key], { role: "switch" }),
    /niestandardowe/,
  );
  assert.throws(() => setGroupMembers(m, null, [input.key]), /światło/);
  const old = clone(source);
  old.modules[0].rows = old.modules[0].rows.filter((r) => r.key !== input.key);
  old.modules[0].rows.forEach((r) => delete r.channel);
  old.modules[0].rows[0].name = "My light";
  const s = storage();
  s.setItem("old", JSON.stringify(old));
  const restored = loadSaved(s, "old", source);
  assert.equal(restored.modules[0].rows[0].name, "My light");
  assert.deepEqual(restored.modules[0].rows.at(-1), input);
  assert.equal(changesBetween(source, restored).length, 1);
  updateRows(restored.modules[0], [input.key], { name: "My door" });
  saveProject(s, "new", restored);
  assert.equal(
    loadSaved(s, "new", source).modules[0].rows.at(-1).name,
    "My door",
  );
  const heating = buildProject({
    devices: [
      {
        can_id: 22,
        model: 22,
        name: "MRT",
        climates: [],
        binary_sensors: raw.devices[0].binary_sensors,
      },
    ],
  });
  assert.equal(heating.modules[0].rows.length, 17);
  validateProject(heating);
});
test("relay rows and qualified native group members preserve the source", () => {
  const source = configuration(),
    before = clone(source);
  const project = buildProject(source),
    module = project.modules[0];
  assert.equal(module.rows.length, 8);
  assert.deepEqual(module.groups[0].members, [
    "output-3",
    "output-5",
    "output-6",
  ]);
  assert.deepEqual(source, before);
});
test("MLED has sixteen dimmable rows with the last output selectable", () => {
  const module = buildProject(configuration(17, 8)).modules[0];
  assert.equal(module.rows.length, 16);
  assert.equal(module.rows[15].role, "dimmable_light");
  setGroupMembers(module, null, ["output-11", "output-16"]);
  assert.equal(module.groups.length, 2);
});
test("unsupported revisions stay in the generic editor without guessed output slots", () => {
  const module = buildProject(configuration(4, 99)).modules[0];
  assert.equal(module.kind, "generic");
  assert.equal(module.rows[0].nativeId, "light1");
  assert.throws(() => setGroupMembers(module, null, [module.rows[0].key]));
});
test("a rejected batch changes no rows, including its otherwise valid first row", () => {
  const module = buildProject(configuration()).modules[0],
    before = clone(module);
  assert.throws(() =>
    updateRows(module, ["output-1", "output-3"], { role: "switch" }),
  );
  assert.deepEqual(module, before);
});
test("batch area changes and numbering retain individual and group identity", () => {
  const module = buildProject(configuration()).modules[0],
    ids = module.rows.map((r) => r.nativeId);
  updateRows(module, ["output-1", "output-2"], { area: "Garden" });
  assert.equal(module.rows[1].area, "Garden");
  assert.deepEqual(
    module.rows.map((r) => r.nativeId),
    ids,
  );
  assert.equal(module.groups[0].id, "garage");
});
test("new native groups add alongside all ordinary rows and allow overlap", () => {
  const module = buildProject(configuration()).modules[0],
    before = clone(module.rows);
  const g = setGroupMembers(module, null, ["output-1", "output-3"]);
  assert.equal(g.id, "panel_group1");
  setGroupMembers(module, g.key, ["output-3", "output-8"]);
  assert.equal(module.groups[1].id, "panel_group1");
  assert.deepEqual(module.rows, before);
});
test("switch and duplicate membership are rejected without changing groups", () => {
  const module = buildProject(configuration()).modules[0];
  updateRows(module, ["output-1"], { role: "switch" });
  const before = clone(module.groups);
  assert.throws(() => setGroupMembers(module, null, ["output-1"]));
  assert.throws(() => setGroupMembers(module, null, ["output-2", "output-2"]));
  assert.deepEqual(module.groups, before);
});
test("legacy MSENS retains just three measurements", () => {
  const p = buildProject({
    devices: [
      {
        can_id: 1,
        model: 44,
        pcb: 1,
        name: "Server",
        sensors: ["temperature", "humidity", "pressure"].map((name, i) => ({
          id: `sensor${i}`,
          name,
          states: ["temperature.1"],
        })),
      },
    ],
  });
  assert.equal(p.modules[0].rows.length, 3);
  updateRows(p.modules[0], [p.modules[0].rows[1].key], { enabled: false });
  assert.equal(p.modules[0].rows[1].enabled, false);
});

test("output exposure is independent of function across all output profiles", () => {
  for (const [model, pcb] of [
    [4, 5],
    [5, 2],
    [17, 3],
    [26, 2],
  ]) {
    const source = buildProject({
        devices: [{ can_id: 1, model, pcb, name: "Outputs" }],
      }),
      module = source.modules[0],
      row = module.rows[0];
    assert(!row.enabled);
    updateRows(module, [row.key], { role: "binary_sensor" });
    assert(!row.enabled, "selecting a function must not expose an entity");
    updateRows(module, [row.key], { enabled: true, deviceClass: "heat" });
    const identity = {
      role: row.role,
      name: row.name,
      deviceClass: row.deviceClass,
    };
    updateRows(module, [row.key], { enabled: false });
    assert.deepEqual(
      { role: row.role, name: row.name, deviceClass: row.deviceClass },
      identity,
    );
    const store = storage();
    saveProject(store, "exposure", source);
    const loaded = loadSaved(
      store,
      "exposure",
      buildProject({ devices: [{ can_id: 1, model, pcb, name: "Outputs" }] }),
    );
    assert(!loaded.modules[0].rows[0].enabled);
    assert.equal(loaded.modules[0].rows[0].role, "binary_sensor");
    updateRows(module, [row.key], { enabled: true });
    assert(row.enabled);
    assert.equal(row.role, "binary_sensor");
    updateRows(module, [row.key], { name: "" });
    assert.equal(row.name, "");
    assert.throws(() => validateProject(source), /wpisz nazwę funkcji/);
  }
});

test("shared imported entity exposure follows every physical reference", () => {
  const project = buildProject({
      devices: [
        {
          can_id: 1,
          model: 4,
          pcb: 5,
          name: "Relay",
          lights: [
            {
              id: "shared99",
              name: "Custom light",
              states: ["binout.25", "binout.26"],
            },
          ],
        },
      ],
    }),
    module = project.modules[0],
    rows = module.rows.filter((r) => r.nativeId === "shared99");
  assert.equal(rows.length, 2);
  assert(rows.every((r) => r.locked));
  updateRows(module, [rows[0].key], { enabled: false });
  assert(rows.every((r) => !r.enabled));
  updateRows(module, [rows[1].key], { enabled: true });
  assert(
    rows.every(
      (r) => r.enabled && r.role === "custom" && r.name === "Custom light",
    ),
  );
});

test("imported groups on a generic module retain exposure and metadata editing", () => {
  const config = configuration();
  config.devices[0].pcb = 99;
  const project = buildProject(config),
    group = project.modules[0].groups[0];
  assert(group.locked);
  // Older drafts had no group editor on this generic revision.
  group.locked = false;
  group.enabled = false;
  const store = storage();
  store.setItem("generic-group", JSON.stringify(project));
  assert(
    !loadSaved(store, "generic-group", buildProject(config)).modules[0]
      .groups[0].enabled,
  );
});
test("MRT starts with configured zones enabled and keeps sixteen editable zones", () => {
  const p = buildProject({
    devices: [
      {
        can_id: 2,
        model: 22,
        name: "Heating",
        climates: [{ id: "zone3", name: "Room", states: "heating.3" }],
      },
    ],
  });
  assert.equal(p.modules[0].rows.length, 16);
  assert.deepEqual(
    p.modules[0].rows.filter((r) => r.enabled).map((r) => r.number),
    [3],
  );
  p.modules[0].rows[2].min = 40;
  assert.throws(() => validateProject(p), /temperatury/);
});
test("custom MRT mappings show their bound zone numbers without a guessed ordinal", () => {
  const m = buildProject({
    devices: [
      {
        can_id: 22,
        model: 22,
        name: "Custom MRT",
        climates: [
          { id: "zone99", name: "Custom", states: ["heating.7", "zone.8"] },
        ],
      },
    ],
  }).modules[0];
  assert.equal(m.rows.length, 1);
  assert.equal(m.rows[0].number, 1);
  assert.equal(formatChannelNumbers(m.rows[0].channel.numbers), "7, 8");
});
test("custom feedback is shown without inventing a physical role", () => {
  const c = configuration();
  c.devices[0].lights[0].states = ["binout.26"];
  const m = buildProject(c).modules[0];
  assert.equal(m.rows[0].locked, true);
  assert.throws(() => updateRows(m, ["output-1"], { role: "switch" }));
});
test("save and reload affect only browser storage, not source metadata", () => {
  const original = configuration(),
    snapshot = clone(original),
    source = buildProject(original),
    draft = clone(source),
    s = storage();
  updateRows(draft.modules[0], ["output-1"], { name: "Garden" });
  assert.equal(changesBetween(source, draft).length, 1);
  const saved = saveProject(s, "preview", draft);
  assert.deepEqual(loadSaved(s, "preview", source), saved);
  assert.deepEqual(original, snapshot);
});
test("invalid drafts and unavailable browser storage never report a successful save", () => {
  const p = buildProject(configuration());
  p.modules[0].name = " ";
  assert.throws(() => saveProject(storage(), "preview", p));
  const valid = buildProject(configuration());
  assert.throws(
    () =>
      saveProject(
        {
          setItem() {
            throw Error("Quota exceeded");
          },
        },
        "preview",
        valid,
      ),
    /Quota/,
  );
  assert.deepEqual(
    loadSaved(
      {
        getItem() {
          throw Error("Blocked");
        },
      },
      "preview",
      valid,
    ),
    valid,
  );
});

test("flags are separate from physical outputs and ordinary binary inputs", async () => {
  const { addFlag } = await import(
    "../../custom_components/ampio/frontend/model.mjs"
  );
  const c = configuration();
  c.devices[0].switches = [
    { id: "flag1", name: "Night mode", states: ["flag.1"] },
  ];
  c.devices[0].binary_sensors = [
    { id: "status2", name: "Status", states: " FLAG.2 " },
    { id: "input1", name: "Contact", states: ["bin.1"] },
  ];
  const before = clone(c),
    m = buildProject(c).modules[0];
  assert.equal(m.flags.length, 2);
  assert.equal(m.flags[0].role, "switch");
  assert.equal(m.flags[1].role, "binary_sensor");
  assert.equal(m.rows[0].role, "light");
  assert.equal(m.rows[0].locked, false);
  assert.deepEqual(c, before);
  const added = addFlag(m);
  assert.equal(added.number, 3);
  assert.equal(added.role, "binary_sensor");
});
test("generic server keeps flags out of its ordinary functions table", () => {
  const c = {
    devices: [
      {
        can_id: 1,
        model: 10,
        name: "Server",
        switches: [
          { id: "flag1", name: "Mode", states: "flag.1" },
          { id: "switch1", name: "Pump", states: "binout.25" },
        ],
        binary_sensors: [{ id: "flag2", name: "Running", states: "flag.2" }],
      },
    ],
  };
  const m = buildProject(c).modules[0];
  assert.equal(m.flags.length, 2);
  assert.deepEqual(
    m.rows.map((r) => r.nativeId),
    ["switch1"],
  );
});

test("MSERV groups physical inputs and outputs by bound channel without changing domains", () => {
  const project = buildProject({
    devices: [
      {
        can_id: 1,
        model: 10,
        name: "Server",
        pcb: 6,
        switches: [
          { id: "switch8", name: "Relay 8", states: ["binout.32"] },
          { id: "switch7", name: "Relay 7", states: ["binout.31"] },
          { id: "flag1", name: "Mode", states: ["flag.1"] },
        ],
        binary_sensors: [
          { id: "feedback99", name: "State 6", states: ["binout.30"] },
          { id: "feedback2", name: "State 1", states: ["binout.25"] },
          { id: "input10", name: "Input 2", states: ["binout.2"] },
          { id: "input20", name: "Input 1", states: ["binout.1"] },
          { id: "flag2", name: "Running", states: ["flag.2"] },
        ],
      },
    ],
  });
  const before = clone(project),
    module = project.modules[0];
  const [outputs, inputs] = serverSections(module);
  assert.deepEqual(
    outputs.rows.map((r) => r.channel.numbers[0]),
    [1, 6, 7, 8],
  );
  assert.deepEqual(
    outputs.rows.map((r) => r.sourceKind),
    ["binary_sensors", "binary_sensors", "switches", "switches"],
  );
  assert.deepEqual(
    inputs.rows.map((r) => r.channel.numbers[0]),
    [1, 2],
  );
  assert.equal(module.flags.length, 2);
  assert.equal(
    new Set([...outputs.rows, ...inputs.rows].map((r) => r.key)).size,
    module.rows.length,
  );
  assert.deepEqual(project, before);
});

test("MSERV discovery inputs remain inactive and grouping retains older draft edits", () => {
  const configuration = {
    devices: [
      {
        can_id: 1,
        model: 10,
        pcb: 6,
        name: "Server",
        switches: [{ id: "switch1", name: "Relay", states: ["binout.25"] }],
      },
    ],
  };
  const source = discoverySource(configuration, {
    modules: [
      {
        can_id: 1,
        model: 10,
        pcb: 6,
        discovery_id: "server",
        configuration: {
          can_id: 1,
          model: 10,
          pcb: 6,
          name: "Discovered",
          binary_sensors: [
            { id: "input1", name: "Input", states: ["binout.1"] },
          ],
        },
      },
    ],
  });
  const project = clone(source),
    module = project.modules[0];
  assert.equal(
    serverSections(module).find((s) => s.key === "inputs").rows[0].enabled,
    false,
  );
  module.rows.find((r) => r.nativeId === "switch1").name = "Draft relay";
  module.rows.find((r) => r.nativeId === "switch1").enabled = false;
  const store = storage();
  saveProject(store, "server", project);
  const restored = loadSaved(store, "server", source);
  const row = serverSections(restored.modules[0]).find(
    (s) => s.key === "outputs",
  ).rows[0];
  assert.equal(row.name, "Draft relay");
  assert.equal(row.enabled, false);
  assert.equal(row.sourceKind, "switches");
});

test("MSERV measurements and mixed bindings stay distinct and additional rows are not duplicated", () => {
  const module = buildProject({
    devices: [
      {
        can_id: 1,
        model: 10,
        name: "Server",
        sensors: [
          { id: "temp1", name: "Temperature", states: ["temperature.1"] },
        ],
        binary_sensors: [
          { id: "mixed", name: "Custom", states: ["binout.1", "flag.1"] },
        ],
        texts: [{ id: "text1", name: "Status", states: ["response.1"] }],
      },
    ],
  }).modules[0];
  module.rows.find((r) => r.nativeId === "text1").section = "functions";
  const sections = serverSections(module);
  assert.deepEqual(
    sections.map((s) => s.key),
    ["measurements", "other"],
  );
  assert.equal(sections[0].rows[0].nativeId, "temp1");
  assert.equal(sections[1].rows[0].nativeId, "mixed");
  assert.deepEqual(serverSections({ ...module, model: 4 }), []);
});
test("flags can be added to sensor, heating, panel, and unknown module families", async () => {
  const { addFlag } = await import(
    "../../custom_components/ampio/frontend/model.mjs"
  );
  for (const model of [44, 22, 27, 3, 10, 99]) {
    const project = buildProject({
      devices: [{ can_id: model, model, name: "Module" }],
    });
    addFlag(project.modules[0]);
    validateProject(project);
    assert.equal(project.modules[0].flags[0].number, 1);
  }
});
test("flag type edits preserve imported identity and unrelated configuration", async () => {
  const { updateFlag } = await import(
    "../../custom_components/ampio/frontend/model.mjs"
  );
  const c = configuration();
  c.devices[0].binary_sensors = [
    { id: "flag2", name: "State", states: ["flag.2"] },
  ];
  const project = buildProject(c),
    m = project.modules[0],
    before = clone(project),
    identity = m.flags[0].key;
  updateFlag(m, identity, {
    role: "switch",
    area: "Kitchen",
    name: "Override",
  });
  assert.equal(m.flags[0].key, identity);
  assert.equal(m.flags[0].nativeId, "flag2");
  assert.equal(m.flags[0].sourceRole, "binary_sensor");
  assert.deepEqual(m.rows, before.modules[0].rows);
  assert.deepEqual(m.groups, before.modules[0].groups);
  assert.equal(changesBetween(before, project).length, 1);
  assert.match(changesBetween(before, project)[0].after, /Przełącznik/);
  assert.throws(
    () => updateFlag(m, identity, { number: 3 }),
    /Numer istniejącej/,
  );
  assert.throws(
    () => updateFlag(m, identity, { nativeId: "flag3" }),
    /Identyfikator/,
  );
});
test("a flag may explicitly have a read-only sensor and a writable switch", async () => {
  const { addFlag, updateFlag } = await import(
    "../../custom_components/ampio/frontend/model.mjs"
  );
  const p = buildProject(configuration()),
    m = p.modules[0];
  const a = addFlag(m),
    b = addFlag(m);
  updateFlag(m, b.key, { number: a.number, role: "switch" });
  validateProject(p);
  updateFlag(m, b.key, { role: "binary_sensor" });
  assert.throws(() => validateProject(p), /ma już typ/);
});
test("flag number bounds and blank names are validated before any browser save", async () => {
  const { addFlag, updateFlag } = await import(
    "../../custom_components/ampio/frontend/model.mjs"
  );
  for (const number of [0, 33, 1.5, NaN]) {
    const p = buildProject(configuration()),
      f = addFlag(p.modules[0]);
    updateFlag(p.modules[0], f.key, { number });
    const s = {
      setItem() {
        assert.fail("invalid flag was saved");
      },
    };
    assert.throws(() => saveProject(s, "preview", p), /1 do 32/);
  }
  const p = buildProject(configuration()),
    f = addFlag(p.modules[0]);
  updateFlag(p.modules[0], f.key, { number: 32 });
  validateProject(p);
  updateFlag(p.modules[0], f.key, { name: " " });
  assert.throws(() => validateProject(p), /nazwę flagi/);
});
test("existing custom or out-of-range flag mappings remain protected", async () => {
  const { updateFlag } = await import(
    "../../custom_components/ampio/frontend/model.mjs"
  );
  const c = configuration();
  c.devices[0].switches = [
    { id: "relay1", name: "Legacy", states: "flag.1" },
    { id: "flag33", name: "High flag", states: "flag.33" },
  ];
  const p = buildProject(c),
    m = p.modules[0];
  assert.ok(m.flags.every((f) => f.locked));
  validateProject(p);
  assert.throws(
    () => updateFlag(m, m.flags[0].key, { role: "binary_sensor" }),
    /niestandardowe/,
  );
  updateFlag(m, m.flags[0].key, { name: "Renamed", enabled: false });
  validateProject(p);
});
test("new flags can be removed while imported flags retain exposure reversal", async () => {
  const { addFlag, removeFlag, updateFlag } = await import(
    "../../custom_components/ampio/frontend/model.mjs"
  );
  const c = configuration();
  c.devices[0].binary_sensors = [
    { id: "flag1", name: "Existing", states: "flag.1" },
  ];
  const m = buildProject(c).modules[0],
    f = addFlag(m);
  removeFlag(m, f.key);
  assert.equal(m.flags.length, 1);
  assert.throws(() => removeFlag(m, m.flags[0].key), /Odznacz/);
  updateFlag(m, m.flags[0].key, { enabled: false });
  assert.equal(m.flags[0].nativeId, "flag1");
  updateFlag(m, m.flags[0].key, { enabled: true });
  assert.equal(m.flags[0].nativeId, "flag1");
});
test("old browser projects migrate flag row edits without losing other drafts", () => {
  const c = {
    devices: [
      {
        can_id: 1,
        model: 10,
        name: "Server",
        switches: [
          { id: "flag1", name: "Mode", states: "flag.1" },
          { id: "switch1", name: "Pump", states: "binout.25" },
        ],
      },
    ],
  };
  const source = buildProject(c),
    old = clone(source);
  delete old.modules[0].flags;
  old.modules[0].rows.push({
    key: "switches/flag1",
    nativeId: "flag1",
    number: 2,
    role: "Przełącznik",
    name: "My mode",
    area: "Garden",
    enabled: false,
  });
  old.modules[0].rows[0].name = "My pump";
  const s = storage();
  s.setItem("v1", JSON.stringify(old));
  const loaded = loadSaved(s, "v1", source);
  assert.equal(loaded.modules[0].flags[0].name, "My mode");
  assert.equal(loaded.modules[0].flags[0].area, "Garden");
  assert.equal(loaded.modules[0].flags[0].enabled, false);
  assert.equal(loaded.modules[0].rows.length, 1);
  assert.equal(loaded.modules[0].rows[0].name, "My pump");
});
test("flag changes persist through browser save/reload and include no hardware state", async () => {
  const { addFlag, updateFlag } = await import(
    "../../custom_components/ampio/frontend/model.mjs"
  );
  const source = buildProject(configuration()),
    draft = clone(source),
    f = addFlag(draft.modules[0]);
  updateFlag(draft.modules[0], f.key, {
    number: 32,
    role: "switch",
    name: "Mode",
  });
  const s = storage();
  saveProject(s, "prototype", draft);
  const restored = loadSaved(s, "prototype", source);
  assert.equal(restored.modules[0].flags[0].number, 32);
  assert.equal(restored.modules[0].flags[0].role, "switch");
  assert.equal(Object.hasOwn(restored.modules[0].flags[0], "state"), false);
});

test("all thirty-two sensor slots still allow explicit switch counterparts", async () => {
  const { addFlag } = await import(
    "../../custom_components/ampio/frontend/model.mjs"
  );
  const p = buildProject(configuration()),
    m = p.modules[0];
  for (let n = 0; n < 32; n++) assert.equal(addFlag(m).role, "binary_sensor");
  for (let n = 0; n < 32; n++) assert.equal(addFlag(m).role, "switch");
  validateProject(p);
  const before = clone(m.flags);
  assert.throws(() => addFlag(m), /czujniki i przełączniki/);
  assert.deepEqual(m.flags, before);
});

function satelConfiguration() {
  return {
    devices: [
      {
        can_id: 7884,
        model: 25,
        pcb: 6,
        name: "Satel",
        area: "Server",
        alarm_control_panels: [1, 2, 3].map((n) => ({
          id: `zone${n}`,
          name: ["Ground", "Upper", "Outside"][n - 1],
          states: ["armed", "arming", "arming_10s", "breached", "alarm"].map(
            (prefix) => `${prefix}.${n}`,
          ),
        })),
        binary_sensors: [
          {
            id: "motion1",
            name: "Hall",
            states: "bin.1",
            device_class: "motion",
          },
          {
            id: "contact2",
            name: "Door",
            states: "bin.2",
            device_class: "door",
          },
        ],
        texts: [{ id: "text1", name: "Last command", states: ["response.1"] }],
      },
    ],
  };
}
test("Satel exposes eight alarm slots, imported identities and a text-backed sensor", () => {
  const raw = satelConfiguration(),
    before = clone(raw),
    p = buildProject(raw),
    m = p.modules[0];
  assert.equal(m.satel.zones.length, 8);
  assert.deepEqual(
    m.satel.zones.filter((z) => z.enabled).map((z) => z.number),
    [1, 2, 3],
  );
  assert.equal(m.satel.zones[2].nativeId, "zone3");
  assert.deepEqual(
    m.satel.zones[2].sourceStates,
    raw.devices[0].alarm_control_panels[2].states,
  );
  assert.equal(m.rows.length, 2);
  assert.equal(m.rows[0].deviceClass, "motion");
  assert.equal(m.satel.status.entityDomain, "sensor");
  assert.equal(m.satel.status.sourceKind, "texts");
  assert.equal(m.satel.status.nativeId, "text1");
  assert.deepEqual(m.satel.status.sourceStates, ["response.1"]);
  assert.deepEqual(raw, before);
  validateProject(p);
});
test("Satel metadata edits preserve zone routing and command-status identity", async () => {
  const { updateAlarmZone, updateCommandStatus } = await import(
    "../../custom_components/ampio/frontend/model.mjs"
  );
  const p = buildProject(satelConfiguration()),
    before = clone(p),
    m = p.modules[0],
    z = m.satel.zones[2];
  updateAlarmZone(m, z.key, {
    name: "Garden",
    area: "Outside",
    enabled: false,
  });
  assert.equal(z.nativeId, "zone3");
  assert.deepEqual(
    z.sourceStates,
    before.modules[0].satel.zones[2].sourceStates,
  );
  assert.throws(() => updateAlarmZone(m, z.key, { number: 4 }), /Zachowaj/);
  updateAlarmZone(m, m.satel.zones[3].key, { name: "Office", enabled: true });
  assert.equal(m.satel.zones[3].number, 4);
  updateCommandStatus(m, {
    name: "Command result",
    enabled: false,
    area: "Office",
  });
  assert.equal(m.satel.status.nativeId, "text1");
  assert.equal(m.satel.status.entityDomain, "sensor");
  assert.throws(
    () => updateCommandStatus(m, { entityDomain: "text" }),
    /sensorem/,
  );
  assert.equal(changesBetween(before, p).length, 3);
  validateProject(p);
});
test("Satel input numbers follow bin bindings rather than IDs or row order", () => {
  const raw = satelConfiguration();
  raw.devices[0].binary_sensors = [
    { id: "motion99", name: "Input twelve", states: [" BIN.12 "] },
    { id: "contact2", name: "Input 128", states: "bin.128" },
    { id: "mixed3", name: "Mixed", states: ["bin.3", "bin.4"] },
    { id: "output4", name: "Output", states: "binout.4" },
    { id: "missing5", name: "Missing" },
    { id: "invalid6", name: "Zero", states: "bin.0" },
  ];
  const before = clone(raw),
    source = buildProject(raw),
    rows = source.modules[0].rows;
  assert.deepEqual(
    rows.map((r) => r.inputNumber),
    [12, 128, null, null, null, null],
  );
  assert.equal(rows[0].number, 1);
  assert.equal(rows[0].nativeId, "motion99");
  assert.deepEqual(raw, before);

  const old = clone(source),
    s = storage();
  old.modules[0].rows.forEach((r) => delete r.inputNumber);
  old.modules[0].rows[0].name = "My name";
  old.modules[0].rows[0].enabled = false;
  old.modules[0].rows[1].inputNumber = 999;
  s.setItem("old-inputs", JSON.stringify(old));
  const restored = loadSaved(s, "old-inputs", source);
  assert.deepEqual(
    restored.modules[0].rows.map((r) => r.inputNumber),
    [12, 128, null, null, null, null],
  );
  assert.equal(restored.modules[0].rows[0].name, "My name");
  assert.equal(restored.modules[0].rows[0].enabled, false);
  assert.equal(changesBetween(source, restored).length, 2);
});
test("Satel validates zone limits and enabled zone names before storage writes", () => {
  const p = buildProject(satelConfiguration());
  p.modules[0].satel.zones[0].name = " ";
  assert.throws(() => validateProject(p), /strefy 1/);
  p.modules[0].satel.zones[0].name = "Ground";
  p.modules[0].satel.zones[7].number = 9;
  assert.throws(() => validateProject(p), /1–8/);
});
test("custom alarm bindings remain visible without silently creating another route", async () => {
  const { updateAlarmZone } = await import(
    "../../custom_components/ampio/frontend/model.mjs"
  );
  const raw = satelConfiguration();
  raw.devices[0].alarm_control_panels[2].id = "zone4";
  const p = buildProject(raw),
    m = p.modules[0];
  assert.ok(m.rows.some((r) => r.nativeId === "zone4"));
  assert.equal(m.satel.zones[2].enabled, false);
  assert.equal(m.satel.zones[2].locked, true);
  assert.throws(
    () => updateAlarmZone(m, m.satel.zones[2].key, { enabled: true }),
    /niestandardowe/,
  );
});
test("sensor and binary-sensor classes have separate valid choices", () => {
  const p = buildProject({
    devices: [
      {
        can_id: 1,
        model: 44,
        pcb: 1,
        name: "MSENS",
        sensors: [
          {
            id: "temperature1",
            name: "Temperature",
            states: "temperature.1",
            device_class: "temperature",
          },
        ],
        binary_sensors: [
          {
            id: "motion1",
            name: "Motion",
            states: "bin.1",
            device_class: "motion",
          },
        ],
      },
    ],
  });
  const m = p.modules[0],
    numeric = m.rows.find((r) => r.entityDomain === "sensor"),
    binary = m.rows.find((r) => r.entityDomain === "binary_sensor");
  assert.equal(numeric.deviceClass, "temperature");
  assert.equal(binary.deviceClass, "motion");
  updateRows(m, [binary.key], { deviceClass: "window" });
  assert.equal(binary.nativeId, "motion1");
  assert.equal(binary.deviceClass, "window");
  const before = clone(m.rows);
  assert.throws(
    () => updateRows(m, [numeric.key], { deviceClass: "motion" }),
    /klasę/,
  );
  assert.deepEqual(m.rows, before);
  updateRows(m, [binary.key], { deviceClass: "" });
  validateProject(p);
});
test("binary flag classes survive a switch-role round trip", async () => {
  const { addFlag, updateFlag } = await import(
    "../../custom_components/ampio/frontend/model.mjs"
  );
  const p = buildProject(configuration()),
    m = p.modules[0],
    f = addFlag(m);
  updateFlag(m, f.key, { deviceClass: "motion" });
  updateFlag(m, f.key, { role: "switch" });
  validateProject(p);
  assert.throws(
    () => updateFlag(m, f.key, { deviceClass: "door" }),
    /Czujnik binarny/,
  );
  updateFlag(m, f.key, { role: "binary_sensor" });
  assert.equal(f.deviceClass, "motion");
  validateProject(p);
  assert.throws(
    () => updateFlag(m, f.key, { deviceClass: "temperature" }),
    /klasę/,
  );
});
test("legacy drafts migrate Satel zone/status edits and hydrate existing sensor classes", () => {
  const source = buildProject(satelConfiguration()),
    legacy = clone(source),
    m = legacy.modules[0];
  delete m.satel;
  m.rows.push({
    key: "alarm_control_panels/zone1",
    nativeId: "zone1",
    name: "My ground zone",
    area: "Office",
    enabled: false,
    role: "Alarm",
    number: 3,
  });
  m.rows.push({
    key: "texts/text1",
    nativeId: "text1",
    name: "My command result",
    area: "Office",
    enabled: false,
    role: "Status",
    number: 4,
  });
  for (const row of m.rows)
    for (const key of [
      "deviceClass",
      "sourceDeviceClass",
      "sourceKind",
      "entityDomain",
    ])
      delete row[key];
  const s = storage();
  s.setItem("v2", JSON.stringify(legacy));
  const restored = loadSaved(s, "v2", source),
    actual = restored.modules[0];
  assert.equal(actual.satel.zones[0].name, "My ground zone");
  assert.equal(actual.satel.zones[0].enabled, false);
  assert.equal(actual.satel.status.name, "My command result");
  assert.equal(actual.satel.status.enabled, false);
  assert.equal(actual.satel.status.entityDomain, "sensor");
  assert.equal(actual.rows.length, 2);
  assert.equal(actual.rows[0].deviceClass, "motion");
});
test("text status resources stay in the sensor domain with no numeric class", () => {
  const p = buildProject({
      devices: [
        {
          can_id: 1,
          model: 10,
          name: "Server",
          texts: [{ id: "text1", name: "Message", states: "response.1" }],
        },
      ],
    }),
    row = p.modules[0].rows[0];
  assert.equal(row.entityDomain, "sensor");
  assert.equal(row.sourceKind, "texts");
  assert.throws(
    () => updateRows(p.modules[0], [row.key], { deviceClass: "temperature" }),
    /klasę/,
  );
});
test("an absent Satel command-status sensor is proposed inactive with its text source", () => {
  const raw = satelConfiguration();
  raw.devices[0].texts = [];
  const m = buildProject(raw).modules[0];
  assert.equal(m.satel.status.enabled, false);
  assert.equal(m.satel.status.nativeId, null);
  assert.equal(m.satel.status.entityDomain, "sensor");
  assert.deepEqual(m.satel.status.sourceStates, ["response.1"]);
  assert.equal(
    buildProject({
      devices: [{ can_id: 1, model: 25, name: "Unconfigured MCOM" }],
    }).modules[0].satel,
    null,
  );
});
test("installed class metadata restricts new selections without dropping unchanged source classes", () => {
  const p = buildProject(satelConfiguration()),
    m = p.modules[0];
  updateRows(m, [m.rows[0].key], { deviceClass: "window" });
  assert.throws(
    () => validateProject(p, { binary_sensor: ["motion", "door"], sensor: [] }),
    /klasę/,
  );
  updateRows(m, [m.rows[0].key], { deviceClass: "motion" });
  validateProject(p, { binary_sensor: ["door"], sensor: [] });
});

test("RGBW and motor editors retain canonical identities and migrate browser drafts", () => {
  const source = {
    devices: [
      {
        can_id: 1,
        model: 12,
        pcb: 6,
        name: "RGBW",
        lights: [
          {
            id: "light1",
            name: "Strip",
            states: [
              "rgb.1",
              "binout.25",
              "binout.26",
              "binout.27",
              "binout.28",
            ],
          },
        ],
      },
      {
        can_id: 2,
        model: 3,
        pcb: 3,
        name: "MROL",
        covers: [
          {
            id: "cover1",
            name: "Blind",
            states: ["aout.1", "aout.7", "binout.25", "binout.26"],
          },
          {
            id: "cover4",
            name: "Garage",
            device_class: "garage",
            states: ["aout.4", "binout.31", "binout.32"],
          },
        ],
        valves: [
          {
            id: "valve3",
            name: "Water",
            states: ["aout.3", "binout.29", "binout.30"],
          },
        ],
      },
    ],
  };
  const built = buildProject(source);
  assert.equal(built.modules[0].kind, "rgbw");
  assert.equal(built.modules[0].rows[0].key, "lights/light1");
  assert.equal(built.modules[1].kind, "motors");
  assert.equal(
    built.modules[1].rows.find((r) => r.nativeId === "cover4").tilt,
    false,
  );
  const old = clone(built);
  old.modules.forEach((m) => {
    m.kind = "generic";
    m.rows = m.rows.filter((r) => r.nativeId);
    m.rows.forEach((r) => {
      delete r.tilt;
      r.role = "Roleta";
    });
  });
  old.modules[1].rows[0].name = "Unsaved old name";
  const store = storage();
  store.setItem("legacy", JSON.stringify(old));
  const migrated = loadSaved(store, "legacy", built);
  assert.equal(migrated.modules[1].kind, "motors");
  assert.equal(
    migrated.modules[1].rows.find((r) => r.nativeId === "cover1").name,
    "Unsaved old name",
  );
  assert.equal(
    migrated.modules[1].rows.find((r) => r.nativeId === "cover1").tilt,
    true,
  );
  assert.equal(
    migrated.modules[1].rows.find((r) => r.key === "motor-2").enabled,
    false,
  );
  updateRows(migrated.modules[1], ["covers/cover1"], { role: "valve" });
  assert.equal(migrated.modules[1].rows[0].tilt, false);
  assert.equal(migrated.modules[1].rows[0].entityDomain, "valve");
  assert.throws(() =>
    updateRows(migrated.modules[1], ["covers/cover1"], { tilt: true }),
  );
  updateRows(migrated.modules[1], ["covers/cover4"], {
    deviceClass: "shutter",
  });
  validateProject(migrated);
  assert.equal(
    entityIdCandidates(migrated).find((c) => c.native_id === "cover1").domain,
    "valve",
  );
});

test("unknown revisions and overlapping motor/command bindings stay protected", () => {
  const custom = {
    devices: [
      {
        can_id: 3,
        model: 3,
        pcb: 2,
        name: "Custom",
        covers: [{ id: "cover1", name: "Odd", states: ["aout.2"] }],
      },
    ],
  };
  const module = buildProject(custom).modules[0];
  assert(
    module.rows.some(
      (r) => r.key === "covers/cover1" && r.section === "functions",
    ),
  );
  assert(!module.rows.some((r) => r.key === "motor-1" || r.key === "motor-2"));
  const unknown = clone(custom);
  unknown.devices[0].pcb = 99;
  assert.equal(buildProject(unknown).modules[0].kind, "generic");
  const rgb = {
    devices: [
      {
        can_id: 4,
        model: 12,
        pcb: 6,
        name: "RGBW",
        lights: [{ id: "light2", name: "Shared", states: ["flag.1"] }],
      },
    ],
  };
  assert(!buildProject(rgb).modules[0].rows.some((r) => r.key === "rgbw-1"));
});

test("discovered motor/RGBW proposals start inactive within reported limits", () => {
  const candidate = {
    can_id: 5,
    model: 3,
    pcb: 2,
    factory_id: 5,
    discovery_id: "motor",
    notes: [],
    limits: { motors: 2 },
    configuration: { can_id: 5, model: 3, pcb: 2, name: "Motor" },
  };
  const draft = { version: 1, modules: [] };
  addDiscoveredModule(draft, candidate);
  assert.equal(draft.modules[0].rows.length, 2);
  assert(draft.modules[0].rows.every((r) => !r.enabled));
  const row = draft.modules[0].rows[0];
  updateRows(draft.modules[0], [row.key], { role: "valve" });
  assert.equal(row.enabled, false);
  updateRows(draft.modules[0], [row.key], { enabled: true, name: "Water" });
  validateProject(draft);
  const rgb = {
    ...candidate,
    can_id: 6,
    model: 12,
    pcb: 6,
    limits: { rgbw: 0 },
    configuration: { can_id: 6, model: 12, pcb: 6, name: "Short" },
  };
  addDiscoveredModule(draft, rgb);
  assert.equal(draft.modules[1].rows.length, 0);
});

test("M-DOT field limits do not imply legacy M-DOT-15 output commands", () => {
  for (const [model, count] of [
    [33, 2],
    [8, 4],
    [32, 6],
    [11, 9],
    [27, 15],
  ]) {
    const source = { devices: [{ can_id: 1, model, name: "Panel" }] };
    const module = buildProject(source).modules[0];
    assert.equal(module.kind, "touch");
    assert.equal(module.rows.length, count * 3 + 1);
    assert(module.rows.every((r) => !r.enabled));
    const last = module.rows.filter((r) => r.number === count);
    assert.deepEqual(
      last.map((r) => r.touchKind),
      ["touch", "symbol", "status"],
    );
    assert(module.rows.some((r) => r.key === "buzzer-0"));
    updateRows(
      module,
      last
        .filter((r) => model !== 27 || r.touchKind === "touch")
        .map((r) => r.key),
      { enabled: true },
    );
    validateProject({ version: 1, modules: [module] });
    assert.deepEqual(
      entityIdCandidates({ modules: [module] })
        .filter((c) => c.enabled)
        .map((c) => c.domain),
      model === 27 ? ["event"] : ["event", "light", "light"],
    );
    if (model === 27)
      for (const key of ["symbol-15", "status-15", "buzzer-0"])
        assert.throws(
          () => updateRows(module, [key], { enabled: true }),
          /Brak znanych komend/,
        );
  }
});

test("legacy M-DOT-15 imported outputs and pending edits are retained", () => {
  const source = buildProject({
    devices: [
      {
        can_id: 1,
        model: 27,
        pcb: 2,
        name: "Panel",
        panel_lights: [
          { id: "marker", name: "Old marker", field: 10, surface: "backlight" },
        ],
      },
    ],
  });
  const saved = clone(source);
  const module = saved.modules[0];
  updateRows(module, ["panel_lights/marker"], {
    name: "Imported marker",
    enabled: false,
  });
  updateRows(module, ["panel_lights/marker"], { enabled: true });
  // An older browser draft may contain an unverified proposal. Preserve it so
  // the user can disable it; the server rejects adding this output to HA.
  module.rows.find((r) => r.key === "status-15").enabled = true;
  const store = storage();
  store.setItem("legacy-touch", JSON.stringify(saved));
  const restored = loadSaved(store, "legacy-touch", source);
  assert.equal(
    restored.modules[0].rows.find((r) => r.nativeId === "marker").name,
    "Imported marker",
  );
  assert(restored.modules[0].rows.find((r) => r.key === "status-15").enabled);
  updateRows(restored.modules[0], ["status-15"], { enabled: false });
  assert.throws(
    () => updateRows(restored.modules[0], ["status-15"], { enabled: true }),
    /Brak znanych komend/,
  );
});

test("M-DOT generic drafts migrate by native resource key without losing edits or flags", () => {
  const source = {
    devices: [
      {
        can_id: 1,
        model: 27,
        name: "Panel",
        touch_buttons: [{ id: "door", name: "Door", states: ["binout.10"] }],
        panel_lights: [
          { id: "marker", name: "Symbol", field: 10, surface: "backlight" },
          { id: "indicator", name: "Status", field: 10, surface: "status" },
        ],
        panel_buzzers: [{ id: "buzzer", name: "Buzzer" }],
        switches: [{ id: "flag1", name: "Flag", states: ["flag.1"] }],
        binary_sensors: [
          { id: "input1", name: "Legacy input", states: ["binout.1"] },
        ],
      },
    ],
  };
  const built = buildProject(source);
  const old = clone(built);
  old.modules[0].kind = "generic";
  old.modules[0].rows = old.modules[0].rows.filter((r) => r.nativeId);
  old.modules[0].rows.forEach((r) => {
    delete r.touchKind;
    r.role = "Legacy";
    delete r.section;
  });
  old.modules[0].rows.find((r) => r.nativeId === "door").name =
    "Unsaved gesture name";
  old.modules[0].rows.find((r) => r.nativeId === "indicator").enabled = false;
  old.modules[0].flags[0].name = "Unsaved flag";
  const store = storage();
  store.setItem("old-touch", JSON.stringify(old));
  const migrated = loadSaved(store, "old-touch", built);
  assert.equal(migrated.modules[0].kind, "touch");
  assert.equal(migrated.modules[0].rows.length, 47);
  assert.equal(
    migrated.modules[0].rows.find((r) => r.nativeId === "door").name,
    "Unsaved gesture name",
  );
  assert.equal(
    migrated.modules[0].rows.find((r) => r.nativeId === "indicator").enabled,
    false,
  );
  assert.equal(
    migrated.modules[0].rows.find((r) => r.nativeId === "marker").number,
    10,
  );
  assert.equal(
    migrated.modules[0].rows.find((r) => r.nativeId === "input1").section,
    "functions",
  );
  assert.equal(migrated.modules[0].flags[0].name, "Unsaved flag");
  assert(
    migrated.modules[0].rows
      .filter((r) => !r.nativeId)
      .every((r) => !r.enabled),
  );
  assert.equal(
    entityIdCandidates(migrated).find((c) => c.native_id === "buzzer").domain,
    "siren",
  );
});

test("discovered touch proposals remain inactive and column selection is an explicit draft edit", () => {
  const project = { version: 1, modules: [] };
  const candidate = {
    can_id: 2,
    model: 8,
    pcb: 1,
    factory_id: 2,
    discovery_id: "touch",
    notes: [],
    limits: { flags: 32 },
    configuration: {
      can_id: 2,
      model: 8,
      pcb: 1,
      name: "New panel",
      touch_buttons: [{ id: "button1", name: "One", states: ["binout.1"] }],
    },
  };
  const module = addDiscoveredModule(project, candidate);
  assert(module.rows.every((r) => !r.enabled));
  updateRows(
    module,
    module.rows.filter((r) => r.touchKind === "symbol").map((r) => r.key),
    { enabled: true },
  );
  assert.equal(module.rows.filter((r) => r.enabled).length, 4);
  assert(
    module.rows
      .filter(
        (r) =>
          r.touchKind === "touch" ||
          r.touchKind === "status" ||
          r.touchKind === "buzzer",
      )
      .every((r) => !r.enabled),
  );
  const source = buildProject({ devices: [] });
  assert.equal(changesBetween(source, project)[0].label, "Nowy moduł");
  const before = clone(project);
  module.rows.find((r) => r.touchKind === "status").enabled = true;
  assert(
    changesBetween(before, project).some((c) =>
      c.label.includes("Dioda stanu"),
    ),
  );
});

test("gesture thresholds retain imported values and survive specialized draft reload", () => {
  const config = {
    devices: [
      {
        can_id: 0x123,
        model: 8,
        name: "Panel",
        touch_buttons: [
          {
            id: "custom",
            name: "Key",
            states: ["binout.1"],
            long_press_ms: 1200,
            double_press_ms: 650,
          },
        ],
      },
    ],
  };
  const source = buildProject(config),
    edited = clone(source),
    module = edited.modules[0];
  const row = module.rows.find((r) => r.nativeId === "custom");
  assert.deepEqual(gestureValues(row), {
    longPressMs: 1200,
    doublePressMs: 650,
  });
  updateRows(module, [row.key], { longPressMs: 1500, doublePressMs: 700 });
  assert.equal(changesBetween(source, edited).length, 2);
  const store = storage();
  saveProject(store, "gestures", edited);
  const restored = loadSaved(store, "gestures", source).modules[0].rows.find(
    (r) => r.key === row.key,
  );
  assert.deepEqual(gestureValues(restored), {
    longPressMs: 1500,
    doublePressMs: 700,
  });
  assert.equal(restored.nativeId, "custom");
  const legacy = clone(edited);
  legacy.modules[0].rows.forEach((r) => {
    delete r.longPressMs;
    delete r.doublePressMs;
  });
  store.setItem("gestures", JSON.stringify(legacy));
  const migrated = loadSaved(store, "gestures", source);
  assert.deepEqual(
    gestureValues(migrated.modules[0].rows.find((r) => r.key === row.key)),
    { longPressMs: 1200, doublePressMs: 650 },
  );
  assert.equal(changesBetween(source, migrated).length, 0);
});
test("invalid gesture values are rejected atomically and do not reach browser storage", () => {
  const source = buildProject({
      devices: [{ can_id: 1, model: 8, name: "Panel" }],
    }),
    module = source.modules[0];
  const keys = ["touch-1", "touch-2"],
    before = clone(module);
  for (const patch of [
    { longPressMs: 0 },
    { longPressMs: 60001 },
    { longPressMs: 1.2 },
    { longPressMs: "800" },
    { doublePressMs: 5001 },
    { doublePressMs: NaN },
  ]) {
    assert.throws(() => updateRows(module, keys, patch), /ms/);
    assert.deepEqual(module, before);
  }
  module.rows[0].longPressMs = -1;
  const store = storage();
  assert.throws(() => saveProject(store, "bad", source), /ms/);
  assert.equal(store.getItem("bad"), null);
});
test("wired input retains timing across draft type changes without enabling it", () => {
  const source = buildProject({
      devices: [
        {
          can_id: 1,
          model: 3,
          pcb: 2,
          name: "MROL",
          binary_sensors: [{ id: "input1", name: "Key", states: ["binout.1"] }],
        },
      ],
    }),
    module = source.modules[0];
  const row = module.rows.find((r) => r.nativeId === "input1");
  updateRows(module, [row.key], {
    inputMode: "touch_button",
    enabled: false,
    longPressMs: 1300,
    doublePressMs: 600,
  });
  updateRows(module, [row.key], { inputMode: "binary_sensor" });
  updateRows(module, [row.key], { inputMode: "touch_button" });
  const store = storage();
  saveProject(store, "wired", source);
  const restored = loadSaved(store, "wired", source).modules[0].rows.find(
    (r) => r.key === row.key,
  );
  assert.deepEqual(gestureValues(restored), {
    longPressMs: 1300,
    doublePressMs: 600,
  });
  assert.equal(restored.enabled, false);
});

test("bulk exposure rejects nonboolean form values without changing rows", () => {
  const module = buildProject(configuration()).modules[0],
    before = clone(module);
  for (const enabled of ["false", "true", "", 0, 1, null, undefined]) {
    assert.throws(
      () => updateRows(module, ["output-1", "output-2"], { enabled }),
      /udostępnić/,
    );
    assert.deepEqual(module, before);
  }
  updateRows(module, ["output-1", "output-2"], { enabled: false });
  assert(
    module.rows
      .filter((r) => ["output-1", "output-2"].includes(r.key))
      .every((r) => r.enabled === false),
  );
  assert(
    module.rows
      .filter((r) => !["output-1", "output-2"].includes(r.key))
      .every(
        (r, i) =>
          r.enabled ===
          before.rows.filter((r) => !["output-1", "output-2"].includes(r.key))[
            i
          ].enabled,
      ),
  );
  updateRows(module, ["output-1", "output-2"], { enabled: true });
  assert.deepEqual(module, before);
});
test("mixed legacy M-DOT bulk enabling is atomic while bulk exclusion remains available", () => {
  const module = buildProject({
    devices: [{ can_id: 1, model: 27, name: "Legacy" }],
  }).modules[0];
  const before = clone(module);
  assert.throws(
    () => updateRows(module, ["touch-1", "symbol-1"], { enabled: true }),
    /Brak znanych komend/,
  );
  assert.deepEqual(module, before);
  module.rows.find((r) => r.key === "status-15").enabled = true;
  updateRows(module, ["touch-1", "status-15"], { enabled: false });
  assert(
    module.rows
      .filter((r) => ["touch-1", "status-15"].includes(r.key))
      .every((r) => r.enabled === false),
  );
  updateRows(module, ["touch-1"], { enabled: true });
  assert.equal(module.rows.find((r) => r.key === "touch-1").enabled, true);
});

function selectionConfiguration() {
  return {
    devices: [
      {
        can_id: 1,
        model: 25,
        name: "Satel",
        binary_sensors: [
          { id: "input1", name: "Input", states: ["bin.1"] },
          { id: "flag1", name: "Flag sensor", states: ["flag.1"] },
        ],
        switches: [{ id: "flag2", name: "Flag switch", states: ["flag.2"] }],
        alarm_control_panels: [
          {
            id: "zone1",
            name: "Alarm",
            states: [
              "armed.1",
              "arming.1",
              "arming_10s.1",
              "breached.1",
              "alarm.1",
            ],
          },
        ],
        texts: [{ id: "response", name: "Status", states: ["response.1"] }],
      },
    ],
  };
}
test("shared selection references separate flags and zones from ordinary rows", () => {
  const module = buildProject(selectionConfiguration()).modules[0];
  const entries = selectionEntries(module);
  assert.equal(new Set(entries.map((e) => e.key)).size, entries.length);
  assert(entries.some((e) => e.collection === "rows"));
  assert.equal(entries.filter((e) => e.collection === "flags").length, 2);
  assert.equal(entries.filter((e) => e.collection === "alarm-zones").length, 8);
  assert.equal(
    entries.find((e) => e.resource.nativeId === "flag1").domain,
    "binary_sensor",
  );
  assert.equal(
    entries.find((e) => e.resource.nativeId === "flag2").domain,
    "switch",
  );
  assert(!entries.some((e) => e.resource === module.satel.status));
});
test("mixed selection edits only selected exposure and area while preserving routing", () => {
  const module = buildProject(selectionConfiguration()).modules[0],
    before = clone(module);
  const keys = [
    module.rows[0].key,
    selectionKey("flags", module.flags[0].key),
    selectionKey("alarm-zones", module.satel.zones[0].key),
  ];
  updateSelection(module, keys, { enabled: false, area: "Shared" });
  for (const entry of selectionEntries(module)) {
    const old = selectionEntries(before).find(
      (e) => e.key === entry.key,
    ).resource;
    assert.deepEqual(
      entry.resource,
      keys.includes(entry.key)
        ? { ...old, enabled: false, area: "Shared" }
        : old,
    );
  }
  assert.deepEqual(module.satel.status, before.satel.status);
  updateSelection(module, keys, { enabled: true, area: "" });
  assert.deepEqual(module, before);
});
test("mixed invalid class or missing reference rejects the entire selection", () => {
  const module = buildProject(selectionConfiguration()).modules[0],
    before = clone(module);
  const flags = selectionEntries(module)
    .filter((e) => e.collection === "flags")
    .map((e) => e.key);
  assert.throws(
    () => updateSelection(module, flags, { deviceClass: "motion" }),
    /Klasa czujnika/,
  );
  assert.deepEqual(module, before);
  assert.throws(
    () =>
      updateSelection(module, [module.rows[0].key, "flags:missing"], {
        area: "Changed",
      }),
    /Nie znaleziono/,
  );
  assert.deepEqual(module, before);
  assert.throws(
    () => updateSelection(module, flags, { enabled: "false" }),
    /udostępnić/,
  );
  assert.deepEqual(module, before);
  assert.throws(
    () => updateSelection(module, flags, { role: "switch" }),
    /Typ i numer/,
  );
  assert.deepEqual(module, before);
});
test("a locked alarm zone blocks mixed enabling before any ordinary row changes", () => {
  const source = selectionConfiguration();
  source.devices[0].alarm_control_panels.push({
    id: "custom",
    name: "Custom",
    states: ["armed.2", "alarm.3"],
  });
  const module = buildProject(source).modules[0];
  const zone = module.satel.zones.find((z) => z.number === 2);
  assert(zone.locked);
  module.rows[0].enabled = false;
  const before = clone(module);
  assert.throws(
    () =>
      updateSelection(
        module,
        [module.rows[0].key, selectionKey("alarm-zones", zone.key)],
        { enabled: true },
      ),
    /niestandardowe/,
  );
  assert.deepEqual(module, before);
});
test("mixed numbering and browser reload preserve flag numbers and alarm bindings", () => {
  const source = buildProject(selectionConfiguration()),
    project = clone(source),
    module = project.modules[0];
  const keys = [
    module.rows[0].key,
    selectionKey("flags", module.flags[0].key),
    selectionKey("alarm-zones", module.satel.zones[0].key),
  ];
  const before = clone(module);
  numberSelection(module, keys, "Shared");
  updateSelection(module, keys, { area: "Room", enabled: false });
  assert.equal(module.rows[0].name, "Shared 1");
  assert.equal(module.flags[0].name, "Shared 2");
  assert.equal(module.satel.zones[0].name, "Shared 3");
  assert.equal(module.flags[0].number, before.flags[0].number);
  assert.deepEqual(
    module.satel.zones[0].sourceStates,
    before.satel.zones[0].sourceStates,
  );
  const store = storage();
  saveProject(store, "mixed-selection", project);
  assert.deepEqual(loadSaved(store, "mixed-selection", source), project);
  assert.deepEqual(source, buildProject(selectionConfiguration()));
});
test("numbering stale selections is rejected before changing any name", () => {
  const module = buildProject(selectionConfiguration()).modules[0],
    before = clone(module);
  assert.throws(
    () =>
      numberSelection(module, [module.rows[0].key, "flags:missing"], "Name"),
    /Nie znaleziono/,
  );
  assert.deepEqual(module, before);
});

test("shared selection retains ordinary output role and group guards", () => {
  const module = buildProject(configuration()).modules[0];
  updateSelection(module, ["output-1", "output-2"], { role: "switch" });
  assert(
    module.rows
      .filter((r) => ["output-1", "output-2"].includes(r.key))
      .every((r) => r.role === "switch"),
  );
  const before = clone(module);
  assert.throws(
    () =>
      updateSelection(module, ["output-1", "output-3"], {
        role: "binary_sensor",
      }),
    /grupy/,
  );
  assert.deepEqual(module, before);
});
test("shared selection retains motor role conversion and native identities", () => {
  const module = buildProject({
    devices: [
      {
        can_id: 1,
        model: 3,
        pcb: 2,
        name: "Motors",
        covers: [
          {
            id: "cover1",
            name: "Blind 1",
            states: ["aout.1", "aout.7", "binout.25", "binout.26"],
          },
          {
            id: "cover2",
            name: "Blind 2",
            states: ["aout.2", "aout.8", "binout.27", "binout.28"],
          },
        ],
      },
    ],
  }).modules[0];
  const keys = module.rows
    .filter((r) => ["cover1", "cover2"].includes(r.nativeId))
    .map((r) => r.key);
  assert.equal(keys.length, 2);
  updateSelection(module, keys, { role: "valve" });
  for (const row of module.rows.filter((r) => keys.includes(r.key))) {
    assert.equal(row.role, "valve");
    assert.equal(row.entityDomain, "valve");
    assert.equal(row.tilt, false);
    assert(["cover1", "cover2"].includes(row.nativeId));
  }
});

function motorBulkConfiguration() {
  return {
    devices: [
      {
        can_id: 1,
        model: 3,
        pcb: 2,
        name: "Motors",
        covers: [
          {
            id: "cover1",
            name: "Blind 1",
            device_class: "shutter",
            states: ["aout.1", "aout.7", "binout.25", "binout.26"],
          },
          {
            id: "cover2",
            name: "Blind 2",
            states: ["aout.2", "binout.27", "binout.28"],
          },
        ],
        valves: [
          {
            id: "valve3",
            name: "Valve 3",
            states: ["aout.3", "binout.29", "binout.30"],
          },
        ],
        binary_sensors: [
          { id: "input1", name: "Input", states: ["binout.1"] },
          { id: "flag1", name: "Flag", states: ["flag.1"] },
        ],
      },
    ],
  };
}
test("motor bulk class and tilt changes retain identities and independent exposure", () => {
  const source = buildProject(motorBulkConfiguration()),
    draft = clone(source),
    module = draft.modules[0];
  const motors = module.rows.filter((r) =>
      ["cover1", "cover2"].includes(r.nativeId),
    ),
    keys = motors.map((r) => r.key);
  motors[1].enabled = false;
  const untouched = clone(module.rows.filter((r) => !keys.includes(r.key))),
    flags = clone(module.flags);
  updateSelection(module, keys, { deviceClass: "blind" });
  updateSelection(module, keys, { tilt: false });
  assert(motors.every((r) => r.tilt === false));
  updateSelection(module, keys, { tilt: true });
  assert(motors.every((r) => r.tilt === true && r.deviceClass === "blind"));
  updateSelection(module, keys, { role: "valve" });
  assert(
    motors.every(
      (r) =>
        r.tilt === false &&
        r.entityDomain === "valve" &&
        r.deviceClass === "blind",
    ),
  );
  assert.equal(motors[0].enabled, true);
  assert.equal(motors[1].enabled, false);
  assert.deepEqual(
    motors.map((r) => r.nativeId),
    ["cover1", "cover2"],
  );
  assert.deepEqual(
    module.rows.filter((r) => !keys.includes(r.key)),
    untouched,
  );
  assert.deepEqual(module.flags, flags);
  const store = storage();
  saveProject(store, "motor-bulk", draft);
  assert.deepEqual(loadSaved(store, "motor-bulk", source), draft);
});
test("motor bulk tilt rejects nonboolean form values without partial changes", () => {
  const module = buildProject(motorBulkConfiguration()).modules[0],
    before = clone(module);
  const keys = module.rows
    .filter((r) => ["cover1", "cover2"].includes(r.nativeId))
    .map((r) => r.key);
  for (const tilt of ["true", "false", 0, 1, null, undefined]) {
    assert.throws(() => updateSelection(module, keys, { tilt }), /lamele/);
    assert.deepEqual(module, before);
  }
});
test("mixed motor and valve selections reject tilt and incompatible classes atomically", () => {
  const module = buildProject(motorBulkConfiguration()).modules[0],
    before = clone(module);
  const keys = module.rows
    .filter((r) => ["cover1", "valve3"].includes(r.nativeId))
    .map((r) => r.key);
  assert.throws(
    () => updateSelection(module, keys, { tilt: true }),
    /tylko dla rolety/,
  );
  assert.deepEqual(module, before);
  assert.throws(
    () => updateSelection(module, keys, { deviceClass: "blind" }),
    /Wybierz klasę/,
  );
  assert.deepEqual(module, before);
  assert.throws(
    () =>
      updateSelection(module, keys, {
        role: "cover",
        deviceClass: "temperature",
      }),
    /Wybierz klasę/,
  );
  assert.deepEqual(module, before);
  updateSelection(module, keys, { role: "cover", deviceClass: "blind" });
  assert(
    module.rows
      .filter((r) => keys.includes(r.key))
      .every((r) => r.role === "cover" && r.deviceClass === "blind"),
  );
});
test("motor bulk controls never repurpose extra inputs or binary flags", () => {
  const module = buildProject(motorBulkConfiguration()).modules[0],
    before = clone(module);
  const motor = module.rows.find((r) => r.nativeId === "cover1"),
    input = module.rows.find((r) => r.nativeId === "input1");
  for (const patch of [{ role: "valve" }, { tilt: true }]) {
    assert.throws(
      () => updateSelection(module, [motor.key, input.key], patch),
      /niestandardowe/,
    );
    assert.deepEqual(module, before);
    assert.throws(
      () =>
        updateSelection(
          module,
          [motor.key, selectionKey("flags", module.flags[0].key)],
          patch,
        ),
      /Typ i numer/,
    );
    assert.deepEqual(module, before);
  }
});

const motionConfiguration = () => ({
  devices: [
    {
      can_id: 0x1ecc,
      model: 25,
      name: "Satel",
      binary_sensors: [
        {
          id: "motion1",
          name: "Hall",
          states: ["bin.1"],
          device_class: "motion",
        },
      ],
    },
  ],
});
test("Satel motion companion is optional, independently exposed, and survives drafts", () => {
  const source = buildProject(motionConfiguration());
  const module = source.modules[0];
  const row = module.rows[0];
  assert.ok(supportsMotionEvent(module, row));
  assert.equal(row.motionEvent, false);
  updateRows(module, [row.key], { motionEvent: true });
  assert.equal(row.enabled, true);
  assert.equal(row.entityDomain, "binary_sensor");
  assert.equal(motionCompanion(module, row).nativeId, "motion_event_motion1");
  const ids = entityIdCandidates(source);
  assert.equal(ids.filter((r) => r.domain === "event" && r.enabled).length, 1);
  const config = motionConfiguration();
  config.devices[0].binary_sensors[0].ha_motion_event = true;
  assert.equal(buildProject(config).modules[0].rows[0].motionEvent, true);
  updateRows(module, [row.key], { deviceClass: "door" });
  assert.equal(row.motionEvent, false);
});
test("invalid motion companion edits are atomic and qualified IDs are normalized", () => {
  const module = buildProject(motionConfiguration()).modules[0];
  const row = module.rows[0];
  const before = clone(module);
  assert.throws(() => updateRows(module, [row.key], { motionEvent: "true" }));
  assert.deepEqual(module, before);
  assert.throws(() =>
    updateRows(module, [row.key], { deviceClass: "door", motionEvent: true }),
  );
  assert.deepEqual(module, before);
  row.nativeId = "00001ECC_MOTION1";
  assert.equal(motionCompanion(module, row).nativeId, "motion_event_motion1");
});

test("RDN telemetry has seven voltages and nine status slots without button gestures", () => {
  const project = buildProject({
    devices: [{ can_id: 6881, model: 38, pcb: 2, name: "RDN" }],
  });
  const module = project.modules[0];
  assert.equal(module.modelName, "M-RDN-5");
  assert.equal(module.rows.length, 16);
  assert.ok(module.rows.every((r) => !r.enabled && !r.inputMode));
  assert.deepEqual(
    serverSections(module).map((s) => [s.title, s.rows.length]),
    [
      ["Napięcia", 7],
      ["Diagnostyka zasilania", 9],
    ],
  );
  updateRows(module, [module.rows[0].key, module.rows[7].key], {
    enabled: true,
    area: "Garage",
  });
  assert.equal(module.rows.filter((r) => r.enabled).length, 2);
  assert.equal(entityIdCandidates(project).filter((r) => r.enabled).length, 2);
});
test("telemetry keeps custom scales intact and preserves disabled native rows", () => {
  const configuration = {
    devices: [
      {
        can_id: 6881,
        model: 38,
        pcb: 2,
        name: "RDN",
        sensors: [
          { id: "raw1", name: "Raw", states: ["s16b.1"] },
          {
            id: "psu2",
            name: "PSU",
            states: ["s16b.7"],
            multiplier: 0.1,
            device_class: "voltage",
            ha_enabled: false,
          },
        ],
      },
    ],
  };
  const module = buildProject(configuration).modules[0];
  assert.ok(!module.rows.some((r) => r.key === "telemetry/voltage-1"));
  assert.equal(module.rows.find((r) => r.nativeId === "raw1").name, "Raw");
  const psu = module.rows.find((r) => r.key === "telemetry/voltage-7");
  assert.equal(psu.nativeId, "psu2");
  assert.equal(psu.enabled, false);
  assert.equal(
    buildProject({
      devices: [{ can_id: 6881, model: 38, pcb: 99, name: "Unknown" }],
    }).modules[0].rows.length,
    0,
  );
});
test("legacy METEO shows three measurements and DLL-mapped rain with class editing", () => {
  const module = buildProject({
    devices: [{ can_id: 8929, model: 34, pcb: 1, name: "Weather" }],
  }).modules[0];
  assert.equal(module.modelName, "M-METEO");
  assert.deepEqual(
    module.rows.map((r) => r.deviceClass),
    ["temperature", "illuminance", "wind_speed", "moisture"],
  );
  assert.equal(serverSections(module)[0].title, "Pomiary pogodowe");
  assert.equal(serverSections(module)[1].rows[0].name, "Deszcz");
  assert.equal(module.rows[3].role, "binary_sensor");
  assert.equal(module.rows[3].enabled, false);
  updateRows(module, [module.rows[2].key], { enabled: true, name: "Wind" });
  assert.equal(module.rows[2].name, "Wind");
  assert.equal(module.rows[2].enabled, true);
});
