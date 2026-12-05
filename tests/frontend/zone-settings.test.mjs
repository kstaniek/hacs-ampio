import { test } from "node:test";
import assert from "node:assert/strict";
import { updateZoneLimits } from "../../custom_components/ampio/frontend/zone-settings.mjs";
import {
  buildProject,
  clone,
  loadSaved,
  saveProject,
} from "../../custom_components/ampio/frontend/model.mjs";

const source = {
  devices: [
    {
      can_id: 2,
      model: 22,
      name: "Heating",
      climates: [
        {
          id: "custom-zone",
          name: "Room",
          area: "Living room",
          states: ["heating.3", "zone.3"],
          min_temperature: 8.5,
          max_temperature: 29,
        },
      ],
    },
  ],
};

test("zone limit edits retain routing, identity, other zones, and saved draft values", () => {
  const project = buildProject(source),
    module = project.modules[0];
  const before = clone(project),
    row = module.rows[2];
  updateZoneLimits(module, row.key, { min: 10.5, max: 28 });
  assert.deepEqual(row, { ...before.modules[0].rows[2], min: 10.5, max: 28 });
  assert.deepEqual(
    module.rows.filter((r) => r !== row),
    before.modules[0].rows.filter((_, i) => i !== 2),
  );
  const data = new Map(),
    storage = {
      getItem: (key) => data.get(key),
      setItem: (key, value) => data.set(key, value),
    };
  saveProject(storage, "heating", project);
  assert.deepEqual(
    loadSaved(storage, "heating", buildProject(source)),
    project,
  );
  assert.equal(source.devices[0].climates[0].min_temperature, 8.5);
});

test("invalid and empty numeric limits never partially edit a zone", () => {
  const project = buildProject(source),
    module = project.modules[0],
    before = clone(project);
  for (const [min, max] of [
    [30, 20],
    [20, 20],
    [-1, 25],
    [5, 101],
    [NaN, 25],
    [5, NaN],
    [Infinity, 25],
    ["", 25],
    [5, "30"],
  ]) {
    assert.throws(() => updateZoneLimits(module, "zone-3", { min, max }));
    assert.deepEqual(project, before);
  }
});

test("inactive zones can be configured without exposing them, with valid boundary limits", () => {
  const module = buildProject(source).modules[0];
  assert.equal(module.rows[0].enabled, false);
  updateZoneLimits(module, "zone-1", { min: 0, max: 100 });
  assert.equal(module.rows[0].enabled, false);
  assert.equal(module.rows[0].min, 0);
  assert.equal(module.rows[0].max, 100);
});

test("zone settings cannot edit a non-zone row or another module profile", () => {
  const module = buildProject(source).modules[0],
    before = clone(module);
  assert.throws(
    () => updateZoneLimits(module, "missing", { min: 5, max: 30 }),
    /strefy/,
  );
  const additional = { ...module.rows[0], key: "extra", section: "functions" };
  module.rows.push(additional);
  assert.throws(
    () => updateZoneLimits(module, "extra", { min: 5, max: 30 }),
    /strefy/,
  );
  module.rows.pop();
  module.kind = "generic";
  assert.throws(
    () => updateZoneLimits(module, "zone-1", { min: 5, max: 30 }),
    /strefy/,
  );
  module.kind = before.kind;
  assert.deepEqual(module, before);
});
