import { test } from "node:test";
import assert from "node:assert/strict";
import {
  nativeEventCompatibility,
  addNativeEvent,
  updateNativeEvent,
  removeNativeEvent,
  validateNativeEvents,
} from "../../custom_components/ampio/frontend/native-events.mjs";
import {
  buildProject,
  clone,
  changesBetween,
  saveProject,
  loadSaved,
  validateProject,
} from "../../custom_components/ampio/frontend/model.mjs";

test("native events roundtrip independently of modules, keeping value zero and exposure", () => {
  const source = buildProject({
    devices: [],
    native_events: [
      {
        id: "scene",
        number: 34,
        name: "Scene",
        format: "valued",
        value: 0,
        receive: false,
        send: true,
      },
    ],
  });
  validateProject(source);
  assert.equal(source.nativeEvents[0].value, 0);
  const project = clone(source);
  updateNativeEvent(project, "scene", "name", "Evening");
  updateNativeEvent(project, "scene", "receive", true);
  assert.equal(changesBetween(source, project).length, 2);
  const storage = new Map();
  const browser = {
    getItem: (key) => storage.get(key),
    setItem: (key, value) => storage.set(key, value),
  };
  saveProject(browser, "events", project);
  assert.deepEqual(loadSaved(browser, "events", source), project);
  assert.equal(source.nativeEvents[0].name, "Scene");
});
test("adding and removing event definitions never changes physical modules", () => {
  const project = buildProject({ devices: [] });
  const event = addNativeEvent(project);
  assert.equal(event.send, false);
  assert.equal(event.receive, true);
  validateProject(project);
  const next = addNativeEvent(project);
  assert.notEqual(next.number, event.number);
  assert.notEqual(next.id, event.id);
  removeNativeEvent(project, event.id);
  assert.equal(project.nativeEvents.length, 1);
  assert.deepEqual(project.modules, []);
});
test("older saved drafts hydrate native definitions without losing existing edits", () => {
  const source = buildProject({
    devices: [],
    native_events: [{ id: "scene", number: 34, name: "Scene" }],
  });
  const browser = {
    getItem: () => JSON.stringify({ version: 1, modules: [] }),
  };
  assert.deepEqual(
    loadSaved(browser, "old", source).nativeEvents,
    source.nativeEvents,
  );
});
test("event number, U8 value, booleans and duplicate IDs are validated before saving", () => {
  const valid = {
    id: "scene",
    number: 34,
    name: "Scene",
    format: "valued",
    value: 0,
    receive: true,
    send: false,
    area: "",
  };
  for (const patch of [
    { number: -1 },
    { number: 65536 },
    { number: true },
    { value: 256 },
    { value: NaN },
    { receive: "true" },
    { format: "bad" },
    { name: " " },
  ])
    assert.throws(() => validateNativeEvents([{ ...valid, ...patch }]));
  assert.throws(() => validateNativeEvents([valid, valid]));
  validateNativeEvents([{ ...valid, number: 65535, value: 255 }]);
});

test("290 warns about the captured low-byte event-34 rule without changing definitions", () => {
  const events = [
    { id: "classic", name: "Scena wieczorna", number: 34, format: "classic" },
    {
      id: "valued",
      name: "Poziom sceny",
      number: 290,
      format: "valued",
      value: 128,
    },
  ];
  const before = structuredClone(events);
  assert.deepEqual(nativeEventCompatibility(events), [
    { number: 290, legacyNumber: 34, matches: ["Scena wieczorna"] },
  ]);
  assert.deepEqual(events, before);
});
test("legacy aliases are reported for both frame formats and unconfigured low-byte numbers", () => {
  assert.deepEqual(
    nativeEventCompatibility([
      { number: 546, format: "classic" },
      { number: 65535, format: "valued", value: 0 },
    ]),
    [
      { number: 546, legacyNumber: 34, matches: [] },
      { number: 65535, legacyNumber: 255, matches: [] },
    ],
  );
});
test("compatibility hints deduplicate aliases and tolerate unfinished number edits", () => {
  assert.deepEqual(
    nativeEventCompatibility([
      { number: 290 },
      { number: 290 },
      { number: NaN },
      { number: -1 },
      { number: 65536 },
      { number: 290.5 },
      { number: true },
    ]),
    [{ number: 290, legacyNumber: 34, matches: [] }],
  );
  assert.deepEqual(
    nativeEventCompatibility([{ number: 0 }, { number: 34 }, { number: 255 }]),
    [],
  );
});
