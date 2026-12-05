/** Metadata editors for the existing four-channel RGBW and four-motor paths. */
const states = (r) =>
  (Array.isArray(r.states) ? r.states : [r.states])
    .filter(Boolean)
    .map((s) => s.trim().toLowerCase());
const suffix = (r) => Number(String(r.id).match(/(\d+)$/)?.[1] || 0);
export const knownSpecialProfile = (d) =>
  (d.model === 12 && d.pcb === 6) || (d.model === 3 && [2, 3].includes(d.pcb));
const same = (a, b) => a.length === b.length && b.every((s) => a.includes(s));
export const motorBindings = (n, tilt = false) => [
  `aout.${n}`,
  ...(tilt ? [`aout.${n + 6}`] : []),
  `binout.${23 + 2 * n}`,
  `binout.${24 + 2 * n}`,
];
const controls = (d) =>
  ["lights", "switches", "covers", "valves"]
    .flatMap((kind) => (d[kind] || []).map((resource) => ({ kind, resource })))
    .filter(
      ({ kind, resource: r }) =>
        !(
          kind === "switches" &&
          r.id.toLowerCase().includes("flag") &&
          states(r).length &&
          states(r).every((s) => s.startsWith("flag."))
        ),
    );
export function motorSlot(kind, r) {
  const n = suffix(r);
  if (!["covers", "valves"].includes(kind) || n < 1 || n > 4) return null;
  return same(states(r), motorBindings(n)) ||
    (kind === "covers" && same(states(r), motorBindings(n, true)))
    ? n
    : null;
}
function available(d, n, source = null) {
  const bound = motorBindings(n, true);
  return controls(d)
    .filter(({ kind, resource: r }) => r !== source)
    .every(({ resource: r }) => {
      const s = states(r);
      return (
        s.length &&
        !s.some((s) => s.startsWith("rgb.")) &&
        !s.some((s) => bound.includes(s)) &&
        suffix(r) !== n &&
        s.some((s) => s.startsWith("aout.") || s.startsWith("binout."))
      );
    });
}
export function specializedRows(device, generic) {
  if (!knownSpecialProfile(device)) return null;
  let rows = [];
  if (device.model === 12) {
    const controlled = controls(device);
    const source =
      controlled.length === 1 && controlled[0].kind === "lights"
        ? controlled[0].resource
        : null;
    const bindings = source ? states(source) : [];
    const canonical =
      source &&
      suffix(source) > 0 &&
      (same(bindings, ["rgb.1"]) ||
        same(bindings, [
          "rgb.1",
          "binout.25",
          "binout.26",
          "binout.27",
          "binout.28",
        ]));
    if (!controlled.length || canonical) {
      const old = canonical
        ? generic.find((r) => r.key === `lights/${source.id}`)
        : null;
      rows = [
        {
          ...(old || {}),
          key: old?.key || "rgbw-1",
          number: 1,
          nativeId: old?.nativeId || null,
          name: old?.name || "Światło RGBW",
          area: old?.area || "",
          enabled: Boolean(old),
          role: "rgbw_light",
          sourceKind: "lights",
          entityDomain: "light",
          channel: {
            kind: "rgbw",
            label: "RGBW",
            numbers: [1, 2, 3, 4],
            bindings: old?.channel?.bindings || [],
          },
        },
      ];
    }
  } else {
    for (let n = 1; n <= 4; n++) {
      const sources = controls(device).filter(
        ({ kind, resource: r }) => motorSlot(kind, r) === n,
      );
      const candidate = sources.length === 1 ? sources[0] : null;
      const source = candidate?.resource;
      if (!available(device, n, source)) continue;
      const old = source
        ? generic.find((r) => r.key === `${candidate.kind}/${source.id}`)
        : null;
      rows.push({
        ...(old || {}),
        key: old?.key || `motor-${n}`,
        number: n,
        nativeId: old?.nativeId || null,
        name: old?.name || `Napęd ${n}`,
        area: old?.area || "",
        enabled: Boolean(old),
        role: candidate?.kind === "valves" ? "valve" : "cover",
        sourceKind: candidate?.kind || "covers",
        entityDomain: candidate?.kind === "valves" ? "valve" : "cover",
        tilt: source ? states(source).includes(`aout.${n + 6}`) : false,
        deviceClass: source?.device_class || "",
        sourceDeviceClass: source?.device_class || "",
        channel: {
          kind: "cover",
          label: "Napęd",
          numbers: [n],
          bindings: old?.channel?.bindings || [],
        },
      });
    }
  }
  const represented = new Set(rows.map((r) => r.key));
  return [
    ...rows,
    ...generic
      .filter((r) => !represented.has(r.key))
      .map((r) => ({ ...r, section: "functions" })),
  ];
}
