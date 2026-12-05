/** Discovery results prepare local proposals; only reviewed server saves apply them. */
import { buildProject, clone } from "./model.mjs?v=41";

const resourceKinds = [
  "lights",
  "switches",
  "sensors",
  "binary_sensors",
  "climates",
  "covers",
  "valves",
  "alarm_control_panels",
  "texts",
  "touch_buttons",
  "panel_lights",
  "panel_buzzers",
  "light_groups",
];
const states = (r) =>
  (Array.isArray(r.states) ? r.states : [r.states])
    .filter(Boolean)
    .map((s) => s.trim().toLowerCase())
    .sort()
    .join("|");

const identityByte = (value) =>
  Number.isInteger(value) && value >= 0 && value <= 255 ? value : null;

export function discoveryRows(inventory, showConfigured = false) {
  return (inventory?.modules || [])
    .filter((c) => showConfigured || !c.configured || c.differences?.length)
    .sort((a, b) => {
      const rank = (c) => (c.differences?.length ? 0 : c.configured ? 2 : 1);
      return rank(a) - rank(b);
    });
}

export function useDiscoveryName(project, inventory, discoveryId, source) {
  const candidates = (inventory?.modules || []).filter(
    (c) => c.discovery_id === discoveryId,
  );
  const candidate = candidates.length === 1 ? candidates[0] : null;
  const difference = candidate?.differences?.find((d) => d.field === "name");
  const matches = project.modules.filter(
    (m) => m.key === candidate?.configured_key && m.model === candidate.model,
  );
  if (
    !["configured", "discovered"].includes(source) ||
    !candidate?.configured ||
    !candidate.can_use_name ||
    !candidate.name_read ||
    !difference?.[source]?.trim() ||
    matches.length !== 1 ||
    inventory.modules.filter((c) => c.configured_key === candidate.configured_key)
      .length !== 1
  )
    throw new Error("Nie można przypisać wybranej nazwy do tego modułu.");
  matches[0].name = difference[source];
  return matches[0];
}

export function moduleIdentity(module, inventory) {
  const address = parseInt(module.key, 16);
  const matches = (inventory?.modules || []).filter(
    (row) =>
      row.model === module.model &&
      (row.configured_key
        ? row.configured_key === module.key
        : row.can_id === address),
  );
  const found = matches.length === 1 ? matches[0] : null;
  const pcb = identityByte(found?.pcb);
  return {
    pcb: pcb ?? (module.pcb > 0 ? identityByte(module.pcb) : null),
    protocol: identityByte(found?.protocol),
    discoveredPcb: pcb !== null,
    pcbMismatch: pcb !== null && module.pcb > 0 && pcb !== module.pcb,
  };
}

export function discoverySource(configuration, inventory) {
  const result = clone(configuration);
  const proposals = new Set();
  for (const candidate of inventory?.modules || []) {
    const seed = candidate.configuration;
    const device = result.devices.find((d) => d.can_id === candidate.can_id);
    if (
      !device ||
      !seed ||
      seed.model !== device.model ||
      seed.pcb !== (device.pcb || 0)
    )
      continue;
    const bindings = new Set(
      resourceKinds.flatMap((k) => (device[k] || []).map(states)),
    );
    for (const kind of resourceKinds) {
      const ids = new Set((device[kind] || []).map((r) => r.id));
      for (const resource of seed[kind] || []) {
        if (ids.has(resource.id) || bindings.has(states(resource))) continue;
        (device[kind] ||= []).push(clone(resource));
        proposals.add(`${device.can_id}/${kind}/${resource.id}`);
      }
    }
  }
  const project = buildProject(result);
  for (const module of project.modules) {
    const candidate = inventory?.modules?.find(
      (c) => c.can_id === parseInt(module.key, 16),
    );
    if (
      !candidate?.configuration ||
      candidate.model !== module.model ||
      candidate.pcb !== module.pcb
    )
      continue;
    module.discoveryId = candidate.discovery_id;
    module.rows = module.rows.filter(
      (r) =>
        (r.nativeId ||
          !r.key.startsWith("motor-") ||
          r.number <= (candidate.limits?.motors ?? Infinity)) &&
        (r.key !== "rgbw-1" || candidate.limits?.rgbw !== 0),
    );
    const disable = (r) => {
      if (
        proposals.has(
          `${parseInt(module.key, 16)}/${r.sourceKind}/${r.nativeId}`,
        )
      )
        r.enabled = false;
    };
    module.rows.forEach(disable);
    module.flags.forEach(disable);
    if (module.satel) {
      module.satel.zones.forEach(disable);
      disable(module.satel.status);
    }
  }
  return project;
}

export function prepareDiscoveredModule(candidate) {
  if (!candidate.configuration || candidate.configured)
    throw new Error("Nie można dodać tego modułu.");
  const module = buildProject({ devices: [candidate.configuration] })
    .modules[0];
  module.discoveryId = candidate.discovery_id;
  module.discoveryLimits = clone(candidate.limits);
  module.newModule = true;
  module.factoryId = candidate.factory_id;
  module.discoveryNotes = clone(candidate.notes);
  module.rows = module.rows.filter(
    (r) =>
      !r.key.startsWith("output-") ||
      r.number <= (candidate.limits.outputs ?? Infinity),
  );
  module.rows = module.rows.filter(
    (r) =>
      (r.nativeId ||
        !r.key.startsWith("motor-") ||
        r.number <= (candidate.limits.motors ?? Infinity)) &&
      (r.key !== "rgbw-1" || candidate.limits.rgbw !== 0),
  );
  for (const r of module.rows) {
    r.enabled = false;
  }
  for (const r of module.flags) r.enabled = false;
  if (module.satel) {
    module.satel.zones.forEach((z) => {
      z.enabled = false;
    });
    module.satel.status.enabled = false;
  }
  return module;
}

export function addDiscoveredModule(project, candidate) {
  const module = prepareDiscoveredModule(candidate);
  if (project.modules.some((m) => m.key === module.key))
    throw new Error("Ten moduł jest już w konfiguracji lub szkicu.");
  project.modules.push(module);
  return module;
}
