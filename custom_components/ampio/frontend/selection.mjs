/** Shared selection references keep editable collections and native IDs separate. */
import {
  clone,
  formatChannelNumbers,
  updateRows,
  updateFlag,
  updateAlarmZone,
} from "./model.mjs?v=46";

export const selectionKey = (collection, key) =>
  collection === "rows" ? key : `${collection}:${key}`;

export function selectionEntries(module) {
  return [
    ...module.rows.map((resource) => ({
      key: resource.key,
      collection: "rows",
      resource,
      domain: resource.entityDomain,
    })),
    ...(module.flags || []).map((resource) => ({
      key: selectionKey("flags", resource.key),
      collection: "flags",
      resource,
      domain: resource.role,
    })),
    ...(module.satel?.zones || []).map((resource) => ({
      key: selectionKey("alarm-zones", resource.key),
      collection: "alarm-zones",
      resource,
      domain: "alarm_control_panel",
    })),
  ];
}

function apply(module, updates) {
  const entries = new Map(
    selectionEntries(module).map((entry) => [entry.key, entry]),
  );
  for (const [key, patch] of updates) {
    const entry = entries.get(key);
    if (!entry) throw new Error("Nie znaleziono wybranych funkcji.");
    if (Object.hasOwn(patch, "enabled") && typeof patch.enabled !== "boolean")
      throw new Error("Wybierz, czy udostępnić zaznaczone encje w HA.");
    if (entry.collection === "rows")
      updateRows(module, [entry.resource.key], patch);
    else if (entry.collection === "flags") {
      if (
        Object.keys(patch).some(
          (field) =>
            !["name", "area", "enabled", "deviceClass"].includes(field),
        )
      )
        throw new Error("Typ i numer flagi zmień w jej wierszu.");
      updateFlag(module, entry.resource.key, patch);
    } else updateAlarmZone(module, entry.resource.key, patch);
  }
}

function transaction(module, updates) {
  // Validate the entire selection on a copy before touching any live draft row.
  apply(clone(module), updates);
  apply(module, updates);
}

export function updateSelection(module, keys, patch) {
  transaction(
    module,
    [...new Set(keys)].map((key) => [key, patch]),
  );
}

export function numberSelection(module, keys, prefix) {
  if (!prefix.trim()) throw new Error("Wpisz wspólną nazwę, np. Ogród.");
  const wanted = new Set(keys);
  const entries = selectionEntries(module).filter((entry) =>
    wanted.has(entry.key),
  );
  if (entries.length !== wanted.size)
    throw new Error("Nie znaleziono wybranych funkcji.");
  transaction(
    module,
    entries.map((entry, index) => [
      entry.key,
      {
        name: `${prefix.trim()} ${formatChannelNumbers([index + 1])}`,
      },
    ]),
  );
}
