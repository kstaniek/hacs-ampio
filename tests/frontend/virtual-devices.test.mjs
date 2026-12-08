import test from "node:test";
import assert from "node:assert/strict";
import {
  addVirtualDevice,
  addVirtualChannel,
  removeVirtualChannel,
  updateVirtual,
  validateVirtualDevices,
  renderVirtualDevices,
} from "../../custom_components/ampio/frontend/virtual-devices.mjs";
import {
  buildProject,
  clone,
  changesBetween,
  validateProject,
} from "../../custom_components/ampio/frontend/model.mjs";

test("new virtual modules remain disabled and keep existing HA sources", () => {
  const project = buildProject({ devices: [] });
  const device = addVirtualDevice(project);
  addVirtualChannel(project, device.id, "temperature");
  addVirtualChannel(project, device.id, "light");
  addVirtualChannel(project, device.id, "switch");
  assert.equal(device.enabled, false);
  assert.equal(device.can_id, 0x11001000);
  assert.deepEqual(
    device.channels.map((c) => c.number),
    [1, 1, 2],
  );
  validateProject(project);
  updateVirtual(
    project,
    device.id,
    device.channels[0].id,
    "entity_id",
    "sensor.supply",
  );
  updateVirtual(
    project,
    device.id,
    device.channels[1].id,
    "entity_id",
    "light.shelly",
  );
  updateVirtual(
    project,
    device.id,
    device.channels[2].id,
    "entity_id",
    "switch.fan",
  );
  updateVirtual(project, device.id, null, "enabled", true);
  validateProject(project);
  const restored = buildProject({
    devices: [],
    virtual_devices: project.virtualDevices,
  });
  assert.deepEqual(restored.virtualDevices, project.virtualDevices);
});
test("sources, shared output numbering and read-only channels are validated", () => {
  const project = buildProject({ devices: [] }),
    d = addVirtualDevice(project);
  addVirtualChannel(project, d.id, "light");
  addVirtualChannel(project, d.id, "switch");
  d.enabled = true;
  assert.throws(() => validateVirtualDevices(project.virtualDevices));
  d.channels[0].entity_id = "light.one";
  d.channels[1].entity_id = "switch.two";
  validateVirtualDevices(project.virtualDevices);
  d.channels[1].number = 1;
  assert.throws(() => validateVirtualDevices(project.virtualDevices));
  removeVirtualChannel(project, d.id, d.channels[0].id);
  assert.equal(d.channels[0].number, 1);
  validateVirtualDevices(project.virtualDevices);
});
test("virtual edits and deletions survive drafts and appear in the change summary", () => {
  const project = buildProject({ devices: [] }),
    d = addVirtualDevice(project);
  const before = clone(project);
  updateVirtual(project, d.id, null, "name", "Rekuperator");
  assert.equal(changesBetween(before, project)[0].moduleKey, "virtual-devices");
  assert.equal(addVirtualDevice(project).can_id, 0x11001001);
  project.virtualDevices = [];
  assert.equal(changesBetween(before, project).length, 1);
});
test("virtual channel UI uses native source pickers without incoming control", () => {
  const project = buildProject({ devices: [] }),
    d = addVirtualDevice(project);
  addVirtualChannel(project, d.id, "light");
  const html = renderVirtualDevices(project, true, {}, String, () => "");
  assert.match(html, /<ha-entity-picker/);
  assert.doesNotMatch(html, /<datalist|data-field="control"|Sterowanie/);
  assert.match(html, /Konfiguracja w Ampio Designer/);
  assert.match(html, /0x11001000/);
});

test("native picker filters require the exact domain and temperature device class", async () => {
  const { sourceMatches } = await import(
    "../../custom_components/ampio/frontend/virtual-entity-picker.mjs"
  );
  const temperature = {
    entity_id: "sensor.supply",
    attributes: { device_class: "temperature" },
  };
  assert.equal(sourceMatches("temperature", temperature), true);
  assert.equal(
    sourceMatches("temperature", { ...temperature, attributes: {} }),
    false,
  );
  assert.equal(
    sourceMatches("temperature", {
      ...temperature,
      attributes: { device_class: "humidity" },
    }),
    false,
  );
  assert.equal(
    sourceMatches("temperature", {
      ...temperature,
      entity_id: "input_number.supply",
    }),
    false,
  );
  for (const kind of ["binary_sensor", "light", "switch"]) {
    assert.equal(sourceMatches(kind, { entity_id: `${kind}.external` }), true);
    assert.equal(sourceMatches(kind, temperature), false);
    assert.equal(
      sourceMatches(kind, { entity_id: "input_boolean.external" }),
      false,
    );
  }
});
test("legacy incoming-control options are cleared from drafts", () => {
  const project = buildProject({
    devices: [],
    virtual_devices: [
      {
        id: "legacy",
        name: "Legacy",
        can_id: 0x11001000,
        channels: [
          {
            id: "lamp",
            name: "Lampa",
            kind: "light",
            number: 1,
            entity_id: "light.external",
            control: true,
          },
        ],
      },
    ],
  });
  assert.equal(project.virtualDevices[0].channels[0].control, false);
  assert.throws(() =>
    updateVirtual(project, "legacy", "lamp", "control", true),
  );
});
