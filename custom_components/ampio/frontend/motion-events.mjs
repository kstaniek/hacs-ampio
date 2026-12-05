/** Optional event companion for a classified Satel input. */
export const supportsMotionEvent = (module, row) =>
  module.model === 25 &&
  row.entityDomain === "binary_sensor" &&
  row.deviceClass === "motion" &&
  /^bin\.([1-9]\d*)$/.test(row.inputBinding || "");

export function motionCompanion(module, row) {
  const prefix = `${module.key}_`;
  const identifier = row.nativeId?.trim().toLowerCase().replaceAll(" ", "_");
  const native = identifier?.startsWith(prefix)
    ? identifier.slice(prefix.length)
    : identifier;
  return {
    key: `${row.key}/motion-event`,
    nativeId: native ? `motion_event_${native}` : null,
    name: `${row.name} · wykrycie ruchu`,
    area: row.area || "",
    entityDomain: "event",
    enabled: Boolean(row.motionEvent),
  };
}
