/** A physical field has independent event, symbol, and status entities. */
export const touchFieldCounts = { 8: 4, 11: 9, 27: 15, 32: 6, 33: 2 };
// The source schema has no protocol version. Model 27's field count alone
// cannot establish a supported LED/buzzer command profile for its legacy boards.
export const touchSlotAvailable = (device, slot) =>
  slot === "touch" || device.model !== 27;
export const touchKindLabels = {
  touch: "Przycisk",
  symbol: "Symbol",
  status: "Dioda stanu",
  buzzer: "Sygnalizator",
};
const states = (r) =>
  (Array.isArray(r.states) ? r.states : [r.states])
    .filter(Boolean)
    .map((s) => s.trim().toLowerCase());
export function touchPanelRows(device, generic) {
  const count = touchFieldCounts[device.model];
  if (!count) return null;
  const rows = [];
  const add = (slot, number) => {
    const kind =
      slot === "touch"
        ? "touch_buttons"
        : slot === "buzzer"
          ? "panel_buzzers"
          : "panel_lights";
    const resource = (device[kind] || []).find((r) =>
      slot === "touch"
        ? states(r).length === 1 &&
          Number(states(r)[0].match(/^binout\.(\d+)$/)?.[1]) === number
        : slot === "buzzer"
          ? true
          : r.field === number &&
            r.surface === (slot === "symbol" ? "backlight" : "status"),
    );
    const old = resource
      ? generic.find((r) => r.key === `${kind}/${resource.id}`)
      : null;
    rows.push({
      ...old,
      key: old?.key || `${slot}-${number}`,
      number,
      nativeId: old?.nativeId || null,
      name:
        old?.name || `${touchKindLabels[slot]}${number ? ` ${number}` : ""}`,
      area: old?.area || "",
      enabled: Boolean(old),
      role:
        slot === "touch"
          ? "touch_button"
          : slot === "buzzer"
            ? "panel_buzzer"
            : "panel_light",
      sourceKind: kind,
      entityDomain:
        slot === "touch" ? "event" : slot === "buzzer" ? "siren" : "light",
      touchKind: slot,
      ...(slot === "touch"
        ? {
            longPressMs: old?.longPressMs ?? 800,
            doublePressMs: old?.doublePressMs ?? 400,
          }
        : {}),
      channel: {
        kind: slot === "buzzer" ? "module" : "field",
        label: slot === "buzzer" ? "Cały moduł" : "Pole",
        numbers: number ? [number] : [],
        bindings: old?.channel?.bindings || [],
      },
    });
  };
  for (let n = 1; n <= count; n++)
    for (const slot of ["touch", "symbol", "status"]) add(slot, n);
  add("buzzer", 0);
  const keys = new Set(rows.map((r) => r.key));
  return [
    ...rows,
    ...generic
      .filter((r) => !keys.has(r.key))
      .map((r) => ({ ...r, section: "functions" })),
  ];
}
