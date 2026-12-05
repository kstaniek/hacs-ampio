/** Read-only slots retain unselected channels when a module is edited later. */
const states = (r) =>
  (Array.isArray(r.states) ? r.states : [r.states])
    .filter(Boolean)
    .map((s) => s.trim().toLowerCase());

export function telemetrySlots(device) {
  if (device.model === 38 && device.pcb === 2) {
    const names = [
      "Status zasilania 1",
      "Alarm zasilania 1",
      "Status zasilania 2",
      "Alarm zasilania 2",
      ...Array.from({ length: 5 }, (_, i) => `Status magistrali ${i + 1}`),
    ];
    return [
      ...Array.from({ length: 7 }, (_, i) => ({
        key: `voltage-${i + 1}`,
        kind: "sensors",
        number: i + 1,
        name: i < 5 ? `Napięcie magistrali ${i + 1}` : `Napięcie zasilania ${i - 4}`,
        states: [`s16b.${i + 1}`],
        device_class: "voltage",
        multiplier: 0.1,
      })),
      ...names.map((name, i) => ({
        key: `power-status-${i + 1}`,
        kind: "binary_sensors",
        number: i + 1,
        name,
        states: [`binout.${i + 1}`],
        device_class: [1, 3].includes(i) ? "" : "problem",
      })),
    ];
  }
  if (device.model === 34 && device.pcb === 1)
    return [
      ...[
        ["Temperatura", "temperature"],
        ["Natężenie oświetlenia", "illuminance"],
        ["Prędkość wiatru", "wind_speed"],
      ].map(([name, device_class], i) => ({
        key: `weather-${i + 1}`,
        kind: "sensors",
        number: i + 1,
        name,
        device_class,
        states: [`s16b10000.${i + 1}`],
      })),
      {
        key: "rain-1",
        kind: "binary_sensors",
        number: 1,
        name: "Deszcz",
        device_class: "moisture",
        states: ["meteo.1"],
      },
    ];
  return [];
}

export function environmentRows(device, generic) {
  const slots = telemetrySlots(device);
  if (!slots.length) return null;
  const represented = new Set();
  const rows = [];
  for (const slot of slots) {
    const claims = Object.entries(device)
      .filter(([, resources]) => Array.isArray(resources))
      .flatMap(([kind, resources]) =>
        resources
          .filter(
            (r) =>
              r &&
              typeof r === "object" &&
              states(r).some((s) => slot.states.includes(s)),
          )
          .map((resource) => ({ kind, resource })),
      );
    const match = claims.length === 1 ? claims[0] : null;
    if (
      claims.length &&
      (!match ||
        match.kind !== slot.kind ||
        states(match.resource).length !== 1 ||
        (match.resource.multiplier ?? 1) !== (slot.multiplier ?? 1))
    )
      continue;
    const old = match
      ? generic.find((r) => r.key === `${slot.kind}/${match.resource.id}`)
      : null;
    if (old) represented.add(old.key);
    const sensor = slot.kind === "sensors";
    rows.push({
      ...(old || {}),
      key: `telemetry/${slot.key}`,
      nativeId: old?.nativeId || null,
      sourceKind: slot.kind,
      role: sensor ? "sensor" : "binary_sensor",
      entityDomain: sensor ? "sensor" : "binary_sensor",
      number: slot.number,
      name: old?.name ?? slot.name,
      area: old?.area || "",
      enabled: old?.enabled ?? false,
      deviceClass: old?.deviceClass ?? slot.device_class,
      sourceDeviceClass: old?.sourceDeviceClass ?? slot.device_class,
      channel: {
        kind: sensor ? "measurement" : "status",
        label: sensor ? "Pomiar" : "Status",
        numbers: [slot.number],
        bindings: slot.states,
      },
    });
  }
  return [...rows, ...generic.filter((r) => !represented.has(r.key))];
}
