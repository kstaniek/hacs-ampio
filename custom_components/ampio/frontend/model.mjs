import {
  virtualDevices,
  validateVirtualDevices,
  virtualDeviceChanges,
} from "./virtual-devices.mjs?v=46";
import {
  nativeEvents,
  validateNativeEvents,
  nativeEventChanges,
} from "./native-events.mjs?v=46";
import { gestureValues, validateGestures } from "./button-gestures.mjs?v=46";
import { inputBinding, inputModeAllowed } from "./input-buttons.mjs?v=46";
import { supportsMotionEvent } from "./motion-events.mjs?v=46";
import { environmentRows } from "./environment.mjs?v=46";
import {
  touchFieldCounts,
  touchPanelRows,
  touchKindLabels,
  touchSlotAvailable,
} from "./touch-panel.mjs?v=46";
import { knownSpecialProfile, specializedRows } from "./specialized.mjs?v=46";
/** Browser-only configuration drafts. No Home Assistant or transport writes. */
import { classLabel, validateDeviceClass } from "./sensor-classes.mjs?v=46";
export const clone = (value) => structuredClone(value);
const profiles = {
  4: { pcbs: [5, 7], count: 8, name: "MREL8S" },
  5: { pcbs: [2], count: 8, name: "MDIM" },
  17: { pcbs: [3, 8], count: 16, name: "MLED" },
  26: { pcbs: [2], count: 4, name: "MINOC4P" },
};
const modelNames = {
  8: "M-DOT-4",
  10: "MSERVS",
  11: "M-DOT-9",
  12: "MRGBW",
  27: "M-DOT-15",
  32: "M-DOT-6",
  33: "M-DOT-2",
  34: "M-METEO",
  38: "M-RDN-5",
  3: "MROL",
  4: "MREL8S",
  5: "MDIM",
  17: "MLED",
  22: "MRT",
  26: "MINOC4P",
  25: "MCOM",
  44: "MSENS",
};
const kinds = {
  lights: "Światło",
  switches: "Przełącznik",
  sensors: "Pomiar",
  binary_sensors: "Czujnik",
  climates: "Ogrzewanie",
  covers: "Roleta",
  valves: "Zawór",
  alarm_control_panels: "Alarm",
  texts: "Status",
  touch_buttons: "Przycisk",
  panel_lights: "Podświetlenie",
  panel_buzzers: "Sygnalizator",
};
export const roleNames = {
  sensor: "Pomiar",
  none: "Nie udostępniaj",
  light: "Światło włącz/wyłącz",
  dimmable_light: "Światło ściemnialne",
  switch: "Przełącznik",
  binary_sensor: "Czujnik binarny",
  custom: "Niestandardowe",
  touch_button: "Zdarzenia przycisku",
  panel_light: "Podświetlenie",
  panel_buzzer: "Sygnalizator",
  cover: "Roleta / brama",
  valve: "Zawór",
};
const normalized = (id, address) =>
  String(id)
    .trim()
    .toLowerCase()
    .replaceAll(" ", "_")
    .replace(new RegExp(`^${address.toString(16).padStart(8, "0")}_`), "");
const statesOf = (r) =>
  (Array.isArray(r.states) ? r.states : [r.states])
    .filter(Boolean)
    .map((s) => s.trim().toLowerCase());
const inputNumberOf = (resource) => {
  const states = statesOf(resource);
  const number = Number(
    states.length === 1 ? states[0].match(/^bin\.(\d+)$/)?.[1] : NaN,
  );
  return Number.isSafeInteger(number) && number > 0 ? number : null;
};
export const formatChannelNumbers = (numbers) => {
  const valid = [...new Set(numbers || [])].filter(
    (n) => Number.isSafeInteger(n) && n > 0,
  );
  return valid.length ? valid.sort((a, b) => a - b).join(", ") : "—";
};
const channel = (kind, label, numbers, bindings = []) => ({
  kind,
  label,
  numbers,
  bindings,
});
function resourceChannel(device, field, resource) {
  const states = statesOf(resource);
  if (field === "panel_lights")
    return channel(
      "field",
      "Pole",
      [resource.field],
      [`field.${resource.field ?? "?"}`, resource.surface || ""].filter(
        Boolean,
      ),
    );
  if (field === "panel_buzzers") return channel("module", "Cały moduł", [], []);
  const parsed = states.map((s) => {
    const match = s.match(/^([a-z0-9_]+)\.(\d+)$/);
    return match ? { prefix: match[1], number: Number(match[2]) } : null;
  });
  const mapping = {
    bin: ["input", "Wejście"],
    binout: ["input", "Wejście"],
    aout: ["output", "Wyjście"],
    rgb: ["output", "Wyjście"],
    flag: ["flag", "Flaga"],
    heating: ["zone", "Strefa"],
    zone: ["zone", "Strefa"],
    ...Object.fromEntries(alarmStates.map((s) => [s, ["zone", "Strefa"]])),
    response: ["status", "Status"],
  };
  const resolved = parsed.map((p) => {
    if (!p || !Number.isSafeInteger(p.number) || p.number < 1) return null;
    if (p.prefix === "binout" && p.number > 48) return null;
    const [kind, label] =
      field === "sensors"
        ? ["measurement", "Pomiar"]
        : p.prefix === "binout" && p.number >= 25 && p.number <= 48
          ? ["output", "Wyjście"]
          : mapping[p.prefix] || [];
    return kind
      ? {
          kind,
          label,
          number:
            p.prefix === "binout" && kind === "output"
              ? p.number - 24
              : p.number,
        }
      : null;
  });
  if (
    !resolved.length ||
    resolved.some((p) => !p || p.kind !== resolved[0]?.kind)
  )
    return channel("custom", "Mapowanie", [], states);
  // MROL uses one position channel, an optional tilt channel, and two relays
  // for each logical cover/valve. Other custom layouts keep all bound outputs.
  if (device.model === 3 && ["covers", "valves"].includes(field)) {
    const position = parsed.filter(
      (p) => p?.prefix === "aout" && p.number <= 6,
    );
    if (position.length === 1) {
      const n = position[0].number;
      const allowed = [
        `aout.${n}`,
        `aout.${n + 6}`,
        `binout.${23 + 2 * n}`,
        `binout.${24 + 2 * n}`,
      ];
      if (states.every((s) => allowed.includes(s)))
        return channel(
          "cover",
          field === "covers" ? "Roleta" : "Zawór",
          [n],
          states,
        );
    }
  }
  return channel(
    resolved[0].kind,
    resolved[0].label,
    [...new Set(resolved.map((p) => p.number))].sort((a, b) => a - b),
    states,
  );
}
function genericRows(device, start = 0) {
  const rows = [];
  for (const [field, label] of Object.entries(kinds))
    for (const r of device[field] || []) {
      const row = {
        key: `${field}/${r.id}`,
        nativeId: r.id,
        number: start + rows.length + 1,
        name: r.name,
        area: r.area || "",
        enabled: r.ha_enabled !== false,
        role: label,
        sourceKind: field,
        inputNumber: inputNumberOf(r),
        channel: resourceChannel(device, field, r),
        entityDomain: ["texts", "sensors"].includes(field)
          ? "sensor"
          : field === "binary_sensors"
            ? "binary_sensor"
            : field === "covers"
              ? "cover"
              : field === "valves"
                ? "valve"
                : null,
        deviceClass: r.device_class || "",
        sourceDeviceClass: r.device_class || "",
        motionEvent: r.ha_motion_event === true,
      };
      const binding = inputBinding(device.model, field, r.states);
      if (binding) {
        const mode =
          field === "touch_buttons" ? "touch_button" : "binary_sensor";
        Object.assign(row, {
          inputBinding: binding,
          inputMode: mode,
          sourceInputMode: mode,
          entityDomain: mode === "touch_button" ? "event" : "binary_sensor",
        });
      }
      if (field === "touch_buttons" || binding)
        Object.assign(row, {
          longPressMs: r.long_press_ms ?? 800,
          doublePressMs: r.double_press_ms ?? 400,
        });
      rows.push(row);
    }
  return rows;
}
const indexOf = (id) => Number(String(id).match(/(\d+)$/)?.[1] || 0);
const sameStates = (actual, expected) =>
  actual.length === expected.length &&
  expected.every((x) => actual.includes(x));

export const MAX_BINARY_FLAGS = 32;
export const MAX_ALARM_ZONES = 8;
const alarmStates = ["armed", "arming", "arming_10s", "breached", "alarm"];

function alarmNumber(resource) {
  const states = statesOf(resource);
  const n = Number(states.find((s) => s.startsWith("armed."))?.split(".")[1]);
  if (
    !Number.isInteger(n) ||
    n < 1 ||
    n > MAX_ALARM_ZONES ||
    indexOf(resource.id) !== n ||
    !sameStates(
      states,
      alarmStates.map((prefix) => `${prefix}.${n}`),
    )
  )
    return null;
  return n;
}
function satelProfile(device) {
  const alarms = device.alarm_control_panels || [];
  const status = (device.texts || []).find((r) =>
    sameStates(statesOf(r), ["response.1"]),
  );
  if (device.model !== 25 || (!alarms.length && !status)) return null;
  const canonical = alarms.filter((r) => alarmNumber(r) !== null);
  const zones = Array.from({ length: MAX_ALARM_ZONES }, (_, index) => {
    const number = index + 1,
      matches = canonical.filter((r) => alarmNumber(r) === number);
    const source = matches.length === 1 ? matches[0] : null;
    const claimed = alarms.some((r) =>
      statesOf(r).some((s) => s === `armed.${number}`),
    );
    return {
      key: source
        ? `alarm_control_panels/${source.id}`
        : `new-alarm-zone/${number}`,
      nativeId: source?.id || null,
      number,
      name: source?.name || `Strefa ${number}`,
      area: source?.area || "",
      enabled: Boolean(source) && source.ha_enabled !== false,
      locked: !source && claimed,
      entityDomain: "alarm_control_panel",
      sourceKind: "alarm_control_panels",
      sourceStates: source
        ? clone(source.states)
        : alarmStates.map((prefix) => `${prefix}.${number}`),
    };
  });
  return {
    zones,
    status: {
      key: status ? `texts/${status.id}` : "new-command-status",
      nativeId: status?.id || null,
      name: status?.name || "Status ostatniej komendy",
      area: status?.area || "",
      enabled: Boolean(status) && status.ha_enabled !== false,
      entityDomain: "sensor",
      sourceKind: "texts",
      sourceStates: status ? clone(status.states) : ["response.1"],
    },
  };
}
export function updateAlarmZone(module, key, patch) {
  const zone = module.satel?.zones.find((z) => z.key === key);
  if (
    !zone ||
    Object.keys(patch).some((k) => !["name", "area", "enabled"].includes(k))
  )
    throw new Error(
      "Zachowaj numer, identyfikator i powiązania strefy alarmowej.",
    );
  if (zone.locked && patch.enabled)
    throw new Error("Ta strefa ma istniejące niestandardowe powiązanie.");
  Object.assign(zone, patch);
}
export function updateCommandStatus(module, patch) {
  if (
    !module.satel ||
    Object.keys(patch).some((k) => !["name", "area", "enabled"].includes(k))
  )
    throw new Error("Status komendy jest sensorem tekstowym tylko do odczytu.");
  Object.assign(module.satel.status, patch);
}
const flagRoles = { binary_sensors: "binary_sensor", switches: "switch" };
function flagNumber(resource) {
  const states = statesOf(resource);
  if (states.length !== 1) return null;
  const match = states[0].match(/^flag\.(\d+)$/);
  return match ? Number(match[1]) : null;
}
function binaryFlags(device) {
  const flags = [];
  for (const [kind, role] of Object.entries(flagRoles)) {
    for (const resource of device[kind] || []) {
      const number = flagNumber(resource);
      if (number === null) continue;
      flags.push({
        key: `${kind}/${resource.id}`,
        nativeId: resource.id,
        sourceRole: role,
        number,
        role,
        name: resource.name,
        area: resource.area || "",
        enabled: resource.ha_enabled !== false,
        deviceClass:
          role === "binary_sensor" ? resource.device_class || "" : "",
        sourceDeviceClass:
          role === "binary_sensor" ? resource.device_class || "" : "",
        locked:
          number < 1 ||
          number > MAX_BINARY_FLAGS ||
          (role === "switch" &&
            (!normalized(resource.id, device.can_id).includes("flag") ||
              indexOf(resource.id) !== number)),
      });
    }
  }
  // Retain ambiguous imported bindings, but do not turn them into new mappings.
  for (const flag of flags)
    if (
      flags.some(
        (other) =>
          other !== flag &&
          other.number === flag.number &&
          other.role === flag.role,
      )
    )
      flag.locked = true;
  return flags.sort(
    (a, b) => a.number - b.number || a.role.localeCompare(b.role),
  );
}

export function addFlag(module) {
  module.flags ||= [];
  const numbers = Array.from({ length: MAX_BINARY_FLAGS }, (_, i) => i + 1);
  let number =
    numbers.find((n) => !module.flags.some((f) => f.number === n)) ??
    numbers.find(
      (n) =>
        !module.flags.some((f) => f.number === n && f.role === "binary_sensor"),
    );
  let role = "binary_sensor";
  if (!number) {
    number = numbers.find(
      (n) => !module.flags.some((f) => f.number === n && f.role === "switch"),
    );
    role = "switch";
  }
  if (!number)
    throw new Error(
      "Wszystkie numery flag mają już czujniki i przełączniki. Edytuj istniejącą flagę.",
    );
  let serial = 1;
  while (module.flags.some((f) => f.key === `new-flag/${serial}`)) serial++;
  const flag = {
    key: `new-flag/${serial}`,
    nativeId: null,
    sourceRole: null,
    number,
    role,
    name: `Flaga ${number}`,
    area: module.area,
    enabled: true,
    locked: false,
    deviceClass: "",
    sourceDeviceClass: "",
  };
  module.flags.push(flag);
  return flag;
}

export function updateFlag(module, key, patch) {
  const flag = module.flags?.find((f) => f.key === key);
  if (!flag) throw new Error("Nie znaleziono flagi.");
  if (
    Object.keys(patch).some(
      (k) =>
        !["number", "role", "name", "area", "enabled", "deviceClass"].includes(
          k,
        ),
    )
  )
    throw new Error("Identyfikator istniejącej flagi musi zostać zachowany.");
  if (
    Object.hasOwn(patch, "number") &&
    flag.nativeId &&
    patch.number !== flag.number
  )
    throw new Error(
      "Numer istniejącej flagi jest stały. Dodaj osobną flagę o innym numerze.",
    );
  if (
    Object.hasOwn(patch, "role") &&
    (!["binary_sensor", "switch"].includes(patch.role) ||
      (flag.locked && patch.role !== flag.role))
  )
    throw new Error("Zachowaj istniejące niestandardowe mapowanie tej flagi.");
  if (Object.hasOwn(patch, "deviceClass")) {
    if ((patch.role || flag.role) !== "binary_sensor")
      throw new Error("Klasa czujnika dotyczy flagi typu Czujnik binarny.");
    validateDeviceClass({ ...flag, ...patch }, "binary_sensor");
  }
  // Numeric fields may be temporarily empty while typing. Save validates the
  // complete draft, without replacing the clicked Save button during blur.
  Object.assign(flag, patch);
}

export function removeFlag(module, key) {
  const flag = module.flags?.find((f) => f.key === key);
  if (!flag) throw new Error("Nie znaleziono flagi.");
  if (flag.nativeId)
    throw new Error(
      "Odznacz Udostępnij, aby zachować istniejącą flagę do ponownego użycia.",
    );
  module.flags = module.flags.filter((f) => f.key !== key);
}

function validateFlags(module, deviceClasses) {
  const keys = new Set();
  const slots = new Map();
  for (const flag of module.flags || []) {
    if (!flag.key || keys.has(flag.key))
      throw new Error(`${module.name}: powielony identyfikator flagi.`);
    keys.add(flag.key);
    if (!flag.name.trim())
      throw new Error(`${module.name}: wpisz nazwę flagi.`);
    if (!["binary_sensor", "switch"].includes(flag.role))
      throw new Error(`${module.name}: wybierz typ flagi.`);
    if (flag.role === "binary_sensor")
      validateDeviceClass(flag, "binary_sensor", deviceClasses);
    if (
      (!Number.isInteger(flag.number) ||
        flag.number < 1 ||
        flag.number > MAX_BINARY_FLAGS) &&
      !(flag.nativeId && flag.locked)
    )
      throw new Error(
        `${module.name}: numer flagi musi być liczbą całkowitą od 1 do ${MAX_BINARY_FLAGS}.`,
      );
    const slot = `${flag.number}/${flag.role}`;
    const previous = slots.get(slot);
    if (
      previous &&
      !(previous.nativeId && previous.locked && flag.nativeId && flag.locked)
    )
      throw new Error(
        `${module.name}: flaga ${flag.number} ma już typ „${roleNames[flag.role]}”.`,
      );
    slots.set(slot, flag);
  }
}
function outputRows(device, profile) {
  const rows = Array.from({ length: profile.count }, (_, i) => ({
    key: `output-${i + 1}`,
    number: i + 1,
    nativeId: null,
    name: "",
    area: "",
    role: device.model === 4 ? "light" : "dimmable_light",
    enabled: false,
    locked: false,
    channel: channel("output", "Wyjście", [i + 1]),
  }));
  for (const kind of [
    "lights",
    "switches",
    "binary_sensors",
    "covers",
    "valves",
    "climates",
    "alarm_control_panels",
  ]) {
    for (const resource of device[kind] || []) {
      const states = statesOf(resource);
      if (
        kind === "switches" &&
        states.length &&
        states.every((s) => s.startsWith("flag."))
      )
        continue;
      const feedbackOutput =
        kind === "binary_sensors"
          ? Number(
              states.length === 1
                ? states[0].match(/^binout\.(\d+)$/)?.[1]
                : NaN,
            ) - 24
          : null;
      // Input and mixed-state sensors keep their generic mappings. A pure
      // output-state sensor belongs to the physical output, regardless of ID.
      if (
        kind === "binary_sensors" &&
        (!Number.isInteger(feedbackOutput) ||
          feedbackOutput < 1 ||
          feedbackOutput > profile.count)
      )
        continue;
      const n = feedbackOutput ?? indexOf(resource.id),
        row = rows[n - 1];
      const claimed = new Set(
        states.flatMap((s) => {
          const [key, index] = s.split(".");
          let v = Number(index);
          if (key === "binout" && v > 24) v -= 24;
          return ["binout", "aout"].includes(key) &&
            v >= 1 &&
            v <= profile.count
            ? [v]
            : [];
        }),
      );
      if (row) claimed.add(n);
      let role = "custom";
      if (row && !resource.color) {
        if (kind === "binary_sensors") role = "binary_sensor";
        if (
          kind === "lights" &&
          sameStates(states, [`binout.${24 + n}`]) &&
          !resource.dimming
        )
          role = "light";
        if (
          kind === "lights" &&
          device.model !== 4 &&
          (sameStates(states, [`aout.${n}`]) ||
            sameStates(states, [`aout.${n}`, `binout.${24 + n}`]))
        )
          role = "dimmable_light";
        if (
          kind === "switches" &&
          device.model === 4 &&
          !resource.id.toLowerCase().includes("flag") &&
          sameStates(states, [`binout.${24 + n}`])
        )
          role = "switch";
      }
      if (role === "custom") {
        for (const number of claimed.size
          ? claimed
          : rows.map((r) => r.number)) {
          const target = rows[number - 1];
          target.locked = true;
          if (!target.nativeId)
            Object.assign(target, {
              nativeId: resource.id,
              name: resource.name,
              area: resource.area || "",
              role: "custom",
              sourceKind: kind,
              enabled: resource.ha_enabled !== false,
            });
        }
      } else if (row.nativeId) row.locked = true;
      else
        Object.assign(row, {
          nativeId: resource.id,
          name: resource.name,
          area: resource.area || "",
          role,
          sourceKind: kind,
          ...(kind === "binary_sensors"
            ? {
                entityDomain: "binary_sensor",
                deviceClass: resource.device_class || "",
                sourceDeviceClass: resource.device_class || "",
              }
            : {}),
          enabled: resource.ha_enabled !== false,
        });
    }
  }
  return rows;
}
export function buildProject(configuration) {
  return {
    version: 1,
    nativeEvents: nativeEvents(configuration),
    virtualDevices: virtualDevices(configuration),
    modules: (configuration.devices || []).map((device) => {
      const profile = profiles[device.model];
      const known = profile?.pcbs.includes(device.pcb);
      const kind = touchFieldCounts[device.model]
        ? "touch"
        : knownSpecialProfile(device)
          ? device.model === 12
            ? "rgbw"
            : "motors"
          : device.model === 44
            ? "measurements"
            : device.model === 22
              ? "zones"
              : known
                ? "outputs"
                : "generic";
      let rows = [];
      if (kind === "outputs") rows = outputRows(device, profile);
      else if (kind === "zones") {
        const climates = device.climates || [];
        const byZone = new Map(
          climates.map((c) => [
            Number(
              statesOf(c)
                .find((s) => s.startsWith("heating."))
                ?.split(".")[1],
            ),
            c,
          ]),
        );
        const canonical =
          byZone.size === climates.length &&
          [...byZone.keys()].every((z) => z >= 1 && z <= 16) &&
          [...byZone.entries()].every(
            ([n, c]) =>
              sameStates(statesOf(c), [`heating.${n}`]) ||
              sameStates(statesOf(c), [`heating.${n}`, `zone.${n}`]),
          );
        rows = (
          canonical
            ? Array.from({ length: 16 }, (_, i) => ({
                zone: i + 1,
                source: byZone.get(i + 1),
              }))
            : climates.map((source, i) => ({ zone: i + 1, source }))
        ).map(({ zone, source }) => ({
          key: `zone-${zone}`,
          number: zone,
          nativeId: source?.id || null,
          name: source?.name || `Strefa ${zone}`,
          area: source?.area || "",
          enabled: Boolean(source) && source.ha_enabled !== false,
          role: "climate",
          channel: canonical
            ? channel("zone", "Strefa", [zone], source ? statesOf(source) : [])
            : resourceChannel(device, "climates", source),
          min: source?.min_temperature ?? 7,
          max: source?.max_temperature ?? 35,
        }));
      } else
        rows =
          touchPanelRows(device, genericRows(device)) ||
          specializedRows(device, genericRows(device)) ||
          environmentRows(device, genericRows(device)) ||
          genericRows(device);
      if (["outputs", "zones"].includes(kind)) {
        const represented = new Set(
          rows.filter((r) => r.nativeId).map((r) => r.nativeId),
        );
        const extra = genericRows(device, rows.length).filter(
          (r) =>
            !(kind === "zones" && r.sourceKind === "climates") &&
            !(
              kind === "outputs" &&
              [
                "lights",
                "switches",
                "binary_sensors",
                "covers",
                "valves",
                "climates",
                "alarm_control_panels",
              ].includes(r.sourceKind) &&
              represented.has(r.nativeId)
            ),
        );
        rows.push(...extra.map((r) => ({ ...r, section: "functions" })));
      }
      const module = {
        key: device.can_id.toString(16).padStart(8, "0"),
        name: device.name,
        area: device.area || "",
        model: device.model,
        modelName: modelNames[device.model] || `Model ${device.model}`,
        pcb: device.pcb || 0,
        kind,
        rows,
        groups: [],
        flags: binaryFlags(device),
        satel: satelProfile(device),
      };
      const flagKeys = new Set(module.flags.map((f) => f.key));
      module.rows = module.rows.filter((r) => !flagKeys.has(r.key));
      if (module.satel) {
        module.modelName = "Satel · MCOM";
        const dedicated = new Set([
          module.satel.status.key,
          ...module.satel.zones.map((z) => z.key),
        ]);
        module.rows = module.rows.filter((r) => !dedicated.has(r.key));
      }
      module.groups = (device.light_groups || []).map((g) => {
        const members = g.members.map(
          (id) =>
            rows.find(
              (r) =>
                r.nativeId &&
                normalized(r.nativeId, device.can_id) ===
                  normalized(id, device.can_id),
            )?.key,
        );
        return {
          id: g.id,
          key: `group/${g.id}`,
          name: g.name,
          area: g.area || "",
          enabled: g.ha_enabled !== false,
          members: members.filter(Boolean),
          locked: !canGroup(module) || members.some((m) => !m),
        };
      });
      const disabledIds = new Set(
        Object.values(device)
          .filter(Array.isArray)
          .flat()
          .filter((r) => r.ha_enabled === false)
          .map((r) => r.id),
      );
      for (const row of [
        ...module.rows,
        ...module.flags,
        ...module.groups,
        ...(module.satel ? [...module.satel.zones, module.satel.status] : []),
      ])
        if (disabledIds.has(row.nativeId || row.id)) row.enabled = false;
      return module;
    }),
  };
}
export const canGroup = (module) =>
  module.kind === "outputs" && [4, 17].includes(module.model);
export const eligibleMember = (module, row) =>
  row.section !== "functions" &&
  !row.locked &&
  (module.model === 4
    ? row.role === "light"
    : module.model === 17 && row.role === "dimmable_light");
export function updateRows(module, keys, patch) {
  if (
    Object.hasOwn(patch, "motionEvent") &&
    typeof patch.motionEvent !== "boolean"
  )
    throw new Error("Wybierz, czy udostępnić zdarzenie ruchu.");
  if (Object.hasOwn(patch, "enabled") && typeof patch.enabled !== "boolean")
    throw new Error("Wybierz, czy udostępnić zaznaczone encje w HA.");
  if (Object.hasOwn(patch, "tilt") && typeof patch.tilt !== "boolean")
    throw new Error("Wybierz, czy napęd obsługuje lamele.");
  let picked = module.rows.filter((r) => keys.includes(r.key));
  if (picked.length !== new Set(keys).size)
    throw new Error("Nie znaleziono wybranych funkcji.");
  if (
    patch.motionEvent &&
    picked.some((row) => !supportsMotionEvent(module, { ...row, ...patch }))
  )
    throw new Error("Zdarzenie ruchu jest dostępne dla czujki ruchu Satel.");
  // Several protected physical rows may describe one imported HA entity.
  // Exposure belongs to that entity, so all of its references must agree.
  if (Object.hasOwn(patch, "enabled"))
    picked = module.rows.filter(
      (r) =>
        picked.includes(r) ||
        (r.nativeId &&
          picked.some(
            (p) => p.nativeId === r.nativeId && p.sourceKind === r.sourceKind,
          )),
    );
  if (
    Object.hasOwn(patch, "inputMode") &&
    picked.some((row) => !inputModeAllowed(module, row, patch.inputMode))
  )
    throw new Error(
      "To wejście nie obsługuje wybranego typu albo ma już encję zdarzeń.",
    );
  for (const row of picked) validateGestures({ ...row, ...patch });
  if (
    patch.enabled &&
    picked.some(
      (r) =>
        r.touchKind && !r.nativeId && !touchSlotAvailable(module, r.touchKind),
    )
  )
    throw new Error("Brak znanych komend sterowania dla tej wersji M-DOT-15.");
  if (
    module.kind === "motors" &&
    (Object.hasOwn(patch, "role") || Object.hasOwn(patch, "tilt"))
  ) {
    if (picked.some((r) => r.section === "functions"))
      throw new Error("Zachowaj niestandardowe mapowanie napędu.");
    const next = picked.map((row) => ({
      ...row,
      ...patch,
      ...(patch.role === "valve" ? { tilt: false } : {}),
    }));
    if (
      next.some(
        (r) =>
          !["cover", "valve"].includes(r.role) ||
          (r.role === "valve" && r.tilt),
      )
    )
      throw new Error("Lamele są dostępne tylko dla rolety.");
    if (Object.hasOwn(patch, "deviceClass"))
      for (const row of next) {
        if (row.role !== "cover" && patch.deviceClass)
          throw new Error("Klasa rolety nie dotyczy zaworu.");
        validateDeviceClass(row, row.role);
      }
    picked.forEach((row, i) =>
      Object.assign(row, next[i], { entityDomain: next[i].role }),
    );
    return;
  }
  const allowed =
    module.model === 4
      ? ["none", "light", "switch", "binary_sensor"]
      : ["none", "light", "dimmable_light", "binary_sensor"];
  if (Object.hasOwn(patch, "deviceClass"))
    for (const row of picked)
      validateDeviceClass({ ...row, ...patch }, row.entityDomain);
  for (const row of picked)
    if (patch.role && patch.role !== row.role) {
      if (
        module.kind !== "outputs" ||
        row.section === "functions" ||
        !allowed.includes(patch.role) ||
        row.locked
      )
        throw new Error(
          "To wyjście ma niestandardowe mapowanie. Możesz edytować jego nazwę i obszar.",
        );
      if (module.groups.some((g) => g.members.includes(row.key)))
        throw new Error("Wyjście należy do grupy. Najpierw zmień skład grupy.");
    }
  for (const row of picked) {
    Object.assign(row, patch);
    if (patch.inputMode)
      row.entityDomain =
        patch.inputMode === "touch_button" ? "event" : "binary_sensor";
    if (row.motionEvent && !supportsMotionEvent(module, row))
      row.motionEvent = false;
    if (patch.role) {
      if (patch.role === "none") row.enabled = false;
      if (module.kind === "outputs" && row.section !== "functions") {
        if (patch.role === "binary_sensor") {
          row.entityDomain = "binary_sensor";
          row.deviceClass ??= "";
          row.sourceDeviceClass ??= "";
        } else delete row.entityDomain;
      }
    }
    if (
      row.enabled &&
      !row.name &&
      (patch.enabled === true || patch.role) &&
      !Object.hasOwn(patch, "name")
    )
      row.name = `${row.role === "switch" ? "Przełącznik" : row.role === "binary_sensor" ? "Stan wyjścia" : "Światło"} ${row.number}`;
  }
}
export function setGroupMembers(module, groupKey, keys) {
  if (
    !canGroup(module) ||
    !keys.length ||
    new Set(keys).size !== keys.length ||
    keys.some(
      (k) =>
        !eligibleMember(module, module.rows.find((r) => r.key === k) || {}),
    )
  )
    throw new Error("Zaznacz co najmniej jedno zwykłe światło tego modułu.");
  if (groupKey) {
    const group = module.groups.find((g) => g.key === groupKey);
    if (!group || group.locked)
      throw new Error("Ta grupa ma niestandardowe mapowanie.");
    group.members = [...keys];
    return group;
  }
  let n = 1;
  while (module.groups.some((g) => g.id === `panel_group${n}`)) n++;
  const group = {
    id: `panel_group${n}`,
    key: `group/panel_group${n}`,
    name: "Nowa grupa",
    area: module.area,
    enabled: true,
    members: [...keys],
    locked: false,
  };
  module.groups.push(group);
  return group;
}
export function validateProject(project, deviceClasses) {
  validateNativeEvents(project.nativeEvents);
  validateVirtualDevices(project.virtualDevices, project.modules);
  for (const module of project.modules) {
    if (!module.name.trim()) throw new Error("Wpisz nazwę modułu.");
    validateFlags(module, deviceClasses);
    if (module.satel) {
      const numbers = new Set();
      for (const zone of module.satel.zones) {
        if (
          !Number.isInteger(zone.number) ||
          zone.number < 1 ||
          zone.number > MAX_ALARM_ZONES ||
          numbers.has(zone.number)
        )
          throw new Error(
            `${module.name}: sprawdź numery stref alarmowych 1–8.`,
          );
        numbers.add(zone.number);
        if (zone.enabled && (!zone.name.trim() || zone.locked))
          throw new Error(
            `${module.name}: sprawdź nazwę i powiązanie strefy ${zone.number}.`,
          );
      }
      if (
        module.satel.status.entityDomain !== "sensor" ||
        module.satel.status.sourceKind !== "texts" ||
        (module.satel.status.enabled && !module.satel.status.name.trim())
      )
        throw new Error(
          "Status ostatniej komendy musi być sensorem tylko do odczytu.",
        );
    }
    for (const row of module.rows) {
      validateGestures(row);
      if (
        module.kind === "motors" &&
        row.section !== "functions" &&
        (!["cover", "valve"].includes(row.role) ||
          (row.role === "valve" && row.tilt))
      )
        throw new Error(
          "Wybierz roletę lub zawór. Zawór nie obsługuje lameli.",
        );
      if (["sensor", "binary_sensor", "cover"].includes(row.entityDomain))
        validateDeviceClass(row, row.entityDomain, deviceClasses);
      if (row.enabled && !row.name.trim())
        throw new Error(`${module.name}: wpisz nazwę funkcji ${row.number}.`);
      if (
        module.kind === "zones" &&
        row.section !== "functions" &&
        row.enabled &&
        (!Number.isFinite(row.min) ||
          !Number.isFinite(row.max) ||
          row.min < 0 ||
          row.max > 100 ||
          row.min >= row.max)
      )
        throw new Error(
          `${module.name}: sprawdź temperatury strefy ${row.number}.`,
        );
    }
    for (const group of module.groups) {
      if (!group.name.trim())
        throw new Error(`${module.name}: wpisz nazwę grupy.`);
      if (
        !group.locked &&
        (!group.members.length ||
          group.members.some(
            (k) =>
              !eligibleMember(
                module,
                module.rows.find((r) => r.key === k) || {},
              ),
          ))
      )
        throw new Error(`${group.name}: sprawdź wybrane światła.`);
    }
  }
}
export function changesBetween(before, after) {
  const changes = [
    ...nativeEventChanges(before.nativeEvents, after.nativeEvents),
    ...virtualDeviceChanges(before.virtualDevices, after.virtualDevices),
  ];
  for (const module of after.modules) {
    const old = before.modules.find((m) => m.key === module.key);
    if (!old) {
      changes.push({
        moduleKey: module.key,
        module: module.name,
        label: "Nowy moduł",
        before: "Brak w HA",
        after: "Dodany do szkicu",
      });
      continue;
    }
    for (const key of ["name", "area"])
      if (old[key] !== module[key])
        changes.push({
          moduleKey: module.key,
          module: module.name,
          label: key === "name" ? "Nazwa modułu" : "Obszar modułu",
          before: old[key],
          after: module[key],
        });
    for (const row of module.rows) {
      const previous = old.rows.find((r) => r.key === row.key);
      for (const [key, label] of Object.entries({
        name: "Nazwa",
        area: "Obszar",
        role: "Funkcja",
        inputMode: "Typ wejścia",
        longPressMs: "Długie naciśnięcie (ms)",
        doublePressMs: "Podwójne naciśnięcie (ms)",
        motionEvent: "Dodatkowe zdarzenie ruchu",
        enabled: "Dostępność",
        min: "Minimum",
        max: "Maksimum",
        deviceClass: "Klasa urządzenia",
        tilt: "Obsługa lameli",
      }))
        if (
          key === "motionEvent"
            ? Boolean(previous?.[key]) !== Boolean(row[key])
            : previous?.[key] !== row[key]
        )
          changes.push({
            moduleKey: module.key,
            module: module.name,
            label: `${row.channel?.label || "Funkcja"} ${formatChannelNumbers(row.channel?.numbers)}${row.touchKind ? ` · ${touchKindLabels[row.touchKind]}` : ""} · ${label}`,
            before: previous?.[key],
            after: row[key],
          });
    }
    for (const group of module.groups) {
      const previous = old.groups.find((g) => g.key === group.key);
      if (JSON.stringify(previous) !== JSON.stringify(group))
        changes.push({
          moduleKey: module.key,
          module: module.name,
          label: `Grupa · ${group.name}`,
          before: previous?.name || "Brak",
          after: group.enabled
            ? group.members
                .map((k) => module.rows.find((r) => r.key === k)?.name || k)
                .join(", ")
            : "Nie udostępniaj",
        });
    }
    const previousFlags = new Map((old.flags || []).map((f) => [f.key, f]));
    const currentFlags = new Map((module.flags || []).map((f) => [f.key, f]));
    for (const key of new Set([
      ...previousFlags.keys(),
      ...currentFlags.keys(),
    ])) {
      const previous = previousFlags.get(key),
        flag = currentFlags.get(key);
      if (JSON.stringify(previous) === JSON.stringify(flag)) continue;
      const describe = (f) =>
        f
          ? `${roleNames[f.role]} · ${f.name} · ${f.area || "Dziedzicz obszar"} · ${f.enabled ? "Udostępniona" : "Nieudostępniona"}${f.role === "binary_sensor" && f.deviceClass ? ` · ${classLabel(f.deviceClass)}` : ""}`
          : "Brak";
      changes.push({
        moduleKey: module.key,
        module: module.name,
        label: `Flaga ${flag?.number ?? previous.number}`,
        before: describe(previous),
        after: describe(flag),
      });
    }
    if (module.satel && old.satel) {
      for (const zone of module.satel.zones) {
        const previous = old.satel.zones.find((z) => z.key === zone.key);
        if (JSON.stringify(previous) !== JSON.stringify(zone))
          changes.push({
            moduleKey: module.key,
            module: module.name,
            label: `Strefa alarmowa ${zone.number}`,
            before: `${previous?.name || "Brak"} · ${previous?.enabled ? "Udostępniona" : "Nieudostępniona"}`,
            after: `${zone.name} · ${zone.area || "Dziedzicz obszar"} · ${zone.enabled ? "Udostępniona" : "Nieudostępniona"}`,
          });
      }
      if (
        JSON.stringify(old.satel.status) !== JSON.stringify(module.satel.status)
      )
        changes.push({
          moduleKey: module.key,
          module: module.name,
          label: "Sensor statusu komendy",
          before: old.satel.status.name,
          after: `${module.satel.status.name} · ${module.satel.status.area || "Dziedzicz obszar"} · ${module.satel.status.enabled ? "Udostępniony" : "Nieudostępniony"}`,
        });
    }
  }
  for (const old of before.modules)
    if (!after.modules.some((m) => m.key === old.key))
      changes.push({
        moduleKey: old.key,
        module: old.name,
        label: "Moduł w szkicu",
        before: "Dodany",
        after: "Usunięty ze szkicu",
      });
  return changes;
}
export function loadSaved(storage, key, source, deviceClasses) {
  try {
    const saved = JSON.parse(storage.getItem(key));
    if (
      saved?.version === 1 &&
      Array.isArray(saved.modules) &&
      new Set(saved.modules.map((m) => m.key)).size === saved.modules.length &&
      source.modules.every((m) => saved.modules.some((s) => s.key === m.key)) &&
      saved.modules.every(
        (m) =>
          source.modules.some((s) => s.key === m.key) ||
          (m.newModule && typeof m.discoveryId === "string"),
      )
    ) {
      const migrated = clone(saved);
      migrated.nativeEvents ??= clone(source.nativeEvents || []);
      migrated.virtualDevices ??= clone(source.virtualDevices || []);
      migrated.virtualDevices = virtualDevices({
        virtual_devices: migrated.virtualDevices,
      });
      for (const module of migrated.modules) {
        const original = source.modules.find((m) => m.key === module.key);
        if (!original) continue;
        if (original.discoveryId) module.discoveryId = original.discoveryId;
        const oldRows = new Map(module.rows.map((r) => [r.key, r]));
        const promotedSensors = new Set();
        if (module.kind === "outputs") {
          for (const target of original.rows.filter(
            (r) => r.role === "binary_sensor" && r.section !== "functions",
          )) {
            const index = module.rows.findIndex((r) => r.key === target.key);
            const old = module.rows[index];
            if (!old || old.nativeId || old.role !== "none") continue;
            const sensorKey = `binary_sensors/${target.nativeId}`;
            const sensor = oldRows.get(sensorKey);
            const restored = clone(target);
            if (sensor) {
              for (const field of [
                "name",
                "area",
                "enabled",
                "deviceClass",
                "inputMode",
                "longPressMs",
                "doublePressMs",
              ])
                if (sensor[field] !== undefined)
                  restored[field] = sensor[field];
              if (!sensor.enabled) restored.role = "none";
            }
            // Preserve names/areas the user entered into an empty output slot.
            for (const field of ["name", "area"])
              if (old[field]) restored[field] = old[field];
            module.rows[index] = restored;
            promotedSensors.add(sensorKey);
          }
        }
        if (!Array.isArray(module.flags)) {
          module.flags = clone(original.flags || []);
          for (const flag of module.flags) {
            const row = oldRows.get(flag.key);
            if (row)
              Object.assign(flag, {
                name: row.name,
                area: row.area,
                enabled: row.enabled,
              });
          }
        }
        for (const flag of module.flags) {
          const previous = original.flags.find((f) => f.key === flag.key);
          flag.deviceClass ??= previous?.deviceClass || "";
          flag.sourceDeviceClass ??= previous?.sourceDeviceClass || "";
        }
        if (
          !Object.hasOwn(module, "satel") ||
          (!module.satel && original.satel)
        ) {
          module.satel = clone(original.satel);
          if (module.satel)
            for (const target of [...module.satel.zones, module.satel.status]) {
              const row = oldRows.get(target.key);
              if (row)
                Object.assign(target, {
                  name: row.name,
                  area: row.area,
                  enabled: row.enabled,
                });
            }
        }
        module.modelName = original.modelName;
        for (const group of module.groups)
          if (original.groups.find((g) => g.key === group.key)?.locked)
            group.locked = true;
        if (["rgbw", "motors", "touch"].includes(original.kind)) {
          module.kind = original.kind;
          module.rows = original.rows.map((target) => {
            const previous = oldRows.get(target.key);
            const row = clone(target);
            if (previous) {
              for (const field of [
                "name",
                "area",
                "enabled",
                "deviceClass",
                "inputMode",
                "longPressMs",
                "doublePressMs",
              ])
                if (previous[field] !== undefined) row[field] = previous[field];
              if (
                module.kind === "motors" &&
                previous.tilt !== undefined &&
                ["cover", "valve"].includes(previous.role)
              ) {
                row.role = previous.role;
                row.tilt = previous.tilt;
                row.entityDomain = previous.role;
              }
            }
            return row;
          });
        }
        const dedicated = new Set(
          module.satel
            ? [module.satel.status.key, ...module.satel.zones.map((z) => z.key)]
            : [],
        );
        for (const row of module.rows) {
          const previous = original.rows.find((r) => r.key === row.key);
          if (!previous) continue;
          // Older output drafts encoded exclusion as a function named "none".
          // Restore the function while keeping its independent exposure off.
          if (module.kind === "outputs" && row.role === "none") {
            row.role = previous.role;
            row.enabled = false;
            if (previous.entityDomain) row.entityDomain = previous.entityDomain;
          }
          if (previous.inputBinding) {
            row.inputBinding = previous.inputBinding;
            row.sourceInputMode = previous.sourceInputMode;
            row.inputMode ??= previous.inputMode;
            row.entityDomain =
              row.inputMode === "touch_button" ? "event" : "binary_sensor";
          }
          if (previous.longPressMs !== undefined)
            Object.assign(row, gestureValues({ ...previous, ...row }));
          // Source routing is read-only, including in older browser drafts.
          if (previous.inputNumber !== undefined)
            row.inputNumber = previous.inputNumber;
          row.channel = clone(previous.channel);
          if (previous.section) row.section = previous.section;
          for (const field of [
            "sourceKind",
            "entityDomain",
            "deviceClass",
            "sourceDeviceClass",
          ])
            if (previous[field] !== undefined) row[field] ??= previous[field];
          if (
            module.kind === "outputs" &&
            row.section !== "functions" &&
            row.role !== "binary_sensor"
          )
            delete row.entityDomain;
        }
        const flagKeys = new Set(module.flags.map((f) => f.key));
        module.rows = module.rows.filter(
          (r) =>
            !flagKeys.has(r.key) &&
            !dedicated.has(r.key) &&
            !promotedSensors.has(r.key),
        );
        for (const row of original.rows)
          if (!module.rows.some((r) => r.key === row.key))
            module.rows.push(clone(row));
      }
      validateProject(migrated, deviceClasses);
      return migrated;
    }
  } catch {
    /* Invalid/obsolete local drafts never replace the HA snapshot. */
  }
  return clone(source);
}
export function saveProject(storage, key, project, deviceClasses) {
  validateProject(project, deviceClasses);
  storage.setItem(key, JSON.stringify(project));
  return clone(project);
}
