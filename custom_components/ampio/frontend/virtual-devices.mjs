// Virtual devices map existing HA entities; no duplicate HA entities are created.
export const virtualKinds = {
  temperature: "Temperatura",
  binary_sensor: "Czujnik binarny",
  light: "Światło",
  switch: "Przełącznik",
};
const domains = {
  temperature: ["sensor", "input_number"],
  binary_sensor: ["binary_sensor", "input_boolean"],
  light: ["light"],
  switch: ["switch", "input_boolean"],
};
const group = (kind) => (["light", "switch"].includes(kind) ? "outputs" : kind);
export const virtualDevices = (configuration) =>
  structuredClone(configuration.virtual_devices || []).map((device) => ({
    enabled: false,
    refresh_seconds: 60,
    ...device,
    channels: (device.channels || []).map((channel) => ({
      entity_id: "",
      control: false,
      ...channel,
    })),
  }));

export function addVirtualDevice(project) {
  const devices = (project.virtualDevices ??= []);
  if (devices.length >= 64)
    throw new Error("Możesz dodać maksymalnie 64 urządzenia wirtualne.");
  const used = new Set(devices.map((d) => d.can_id));
  let canId = 0x11001000;
  while (used.has(canId)) canId++;
  const device = {
    id: crypto.randomUUID(),
    name: "Nowe urządzenie wirtualne",
    can_id: canId,
    enabled: false,
    refresh_seconds: 60,
    channels: [],
  };
  devices.push(device);
  return device;
}
export function addVirtualChannel(project, deviceId, kind = "temperature") {
  const device = project.virtualDevices.find((d) => d.id === deviceId);
  if (!device || !virtualKinds[kind])
    throw new Error("Nie znaleziono urządzenia lub rodzaju kanału.");
  const number =
    device.channels.filter((c) => group(c.kind) === group(kind)).length + 1;
  if (number > (kind === "temperature" ? 6 : 24))
    throw new Error("Osiągnięto limit kanałów tego typu.");
  device.channels.push({
    id: crypto.randomUUID(),
    name: `${virtualKinds[kind]} ${number}`,
    kind,
    number,
    entity_id: "",
    control: false,
  });
}
export function removeVirtualChannel(project, deviceId, channelId) {
  const device = project.virtualDevices.find((d) => d.id === deviceId);
  device.channels = device.channels.filter((c) => c.id !== channelId);
  const counts = {};
  for (const channel of device.channels)
    channel.number = counts[group(channel.kind)] =
      (counts[group(channel.kind)] || 0) + 1;
}
export function updateVirtual(project, deviceId, channelId, field, value) {
  const device = project.virtualDevices.find((d) => d.id === deviceId);
  const target = channelId
    ? device?.channels.find((c) => c.id === channelId)
    : device;
  const fields = channelId
    ? ["name", "entity_id", "control"]
    : ["name", "can_id", "enabled", "refresh_seconds"];
  if (!target || !fields.includes(field))
    throw new Error("Nie znaleziono pola konfiguracji urządzenia wirtualnego.");
  target[field] = value;
}
export function validateVirtualDevices(devices = [], physical = []) {
  if (!Array.isArray(devices) || devices.length > 64)
    throw new Error("Sprawdź listę urządzeń wirtualnych.");
  const ids = new Set(),
    addresses = new Set(physical.map((d) => parseInt(d.key, 16))),
    controlled = new Set();
  for (const device of devices) {
    if (!/^[a-zA-Z0-9_-]{1,64}$/.test(device.id) || ids.has(device.id))
      throw new Error("Powielony identyfikator urządzenia wirtualnego.");
    ids.add(device.id);
    if (
      !Number.isInteger(device.can_id) ||
      device.can_id < 0x11001000 ||
      device.can_id > 0x11001fff ||
      addresses.has(device.can_id)
    )
      throw new Error(
        `${device.name}: wybierz unikalny CAN ID z zakresu 0x11001000–0x11001FFF.`,
      );
    addresses.add(device.can_id);
    if (
      typeof device.name !== "string" ||
      !device.name.trim() ||
      device.name.length > 256 ||
      typeof device.enabled !== "boolean" ||
      !Number.isInteger(device.refresh_seconds) ||
      device.refresh_seconds < 5 ||
      device.refresh_seconds > 3600
    )
      throw new Error(
        "Sprawdź nazwę, aktywność i okres odświeżania urządzenia.",
      );
    if (
      !Array.isArray(device.channels) ||
      device.channels.length > 54 ||
      (device.enabled && !device.channels.length)
    )
      throw new Error(
        `${device.name}: dodaj kanały przed włączeniem publikacji.`,
      );
    const channelIds = new Set(),
      numbers = {};
    for (const c of device.channels) {
      if (!/^[a-zA-Z0-9_-]{1,64}$/.test(c.id) || channelIds.has(c.id))
        throw new Error("Powielony identyfikator kanału.");
      channelIds.add(c.id);
      if (
        !virtualKinds[c.kind] ||
        typeof c.name !== "string" ||
        !c.name.trim() ||
        c.name.length > 256 ||
        !Number.isInteger(c.number) ||
        c.number < 1 ||
        c.number > (c.kind === "temperature" ? 6 : 24)
      )
        throw new Error("Sprawdź nazwę, rodzaj i numer kanału.");
      (numbers[group(c.kind)] ??= []).push(c.number);
      if (
        typeof c.entity_id !== "string" ||
        c.entity_id.length > 256 ||
        (device.enabled && !c.entity_id) ||
        (c.entity_id &&
          (!domains[c.kind].includes(c.entity_id.split(".")[0]) ||
            !c.entity_id.split(".")[1] ||
            /\s/.test(c.entity_id)))
      )
        throw new Error(`${c.name}: wybierz encję pasującą do rodzaju kanału.`);
      if (
        typeof c.control !== "boolean" ||
        (c.control && !["light", "switch"].includes(c.kind))
      )
        throw new Error(
          "Sterowanie jest dostępne dla świateł i przełączników.",
        );
      if (c.control && device.enabled) {
        if (controlled.has(c.entity_id))
          throw new Error(
            "Encja może mieć tylko jeden kanał przyjmujący polecenia.",
          );
        controlled.add(c.entity_id);
      }
    }
    for (const values of Object.values(numbers))
      if (values.sort((a, b) => a - b).some((n, i) => n !== i + 1))
        throw new Error("Numery kanałów muszą być kolejne od 1.");
  }
}
export function virtualDeviceChanges(before = [], after = []) {
  if (JSON.stringify(before) === JSON.stringify(after)) return [];
  const old = new Map(before.map((d) => [d.id, d])),
    current = new Map(after.map((d) => [d.id, d]));
  return [...new Set([...old.keys(), ...current.keys()])]
    .filter(
      (id) => JSON.stringify(old.get(id)) !== JSON.stringify(current.get(id)),
    )
    .map((id) => ({
      moduleKey: "virtual-devices",
      module: "Urządzenia wirtualne",
      label: (current.get(id) || old.get(id)).name,
      before: old.has(id) ? "W konfiguracji" : "Brak",
      after: current.has(id)
        ? old.has(id)
          ? "Zmieniono konfigurację kanałów"
          : "Dodano do szkicu"
        : "Usunięto ze szkicu",
    }));
}

export function renderVirtualDevices(
  project,
  sources,
  supported,
  statuses,
  esc,
  icon,
) {
  const devices = project.virtualDevices || [];
  return `<section class="virtual-devices"><div class="section-heading"><div><h2>Urządzenia wirtualne</h2><p>Udostępniaj encje Home Assistant w instalacji Ampio.</p></div><button class="text" data-action="virtual-status">Odśwież stan</button><button class="secondary" data-action="virtual-add">${icon("plus")}Dodaj urządzenie</button></div><p class="conversion-notice">Funkcja eksperymentalna. Nowe urządzenie jest wyłączone. Włączenie i zapis uruchamia publikowanie stanów na CAN; sterowanie z Ampio wymaga osobnego zaznaczenia przy kanale.</p>${!supported ? '<p role="alert">Do uruchomienia potrzebna jest biblioteka aioampio 2.12.0 lub nowsza. Możesz przygotować szkic.</p>' : ""}${devices
    .map((d) => {
      const attr = `data-virtual-device="${esc(d.id)}"`;
      const status = statuses?.[d.id];
      return `<article class="virtual-device-card"><div class="virtual-device-settings"><label>Nazwa<input ${attr} data-field="name" value="${esc(d.name)}"></label><label>CAN ID<input ${attr} data-field="can_id" value="0x${Number(d.can_id).toString(16).padStart(8, "0").toUpperCase()}" spellcheck="false"></label><label>Odświeżanie (s)<input type="number" min="5" max="3600" ${attr} data-field="refresh_seconds" value="${d.refresh_seconds}"></label><label><input type="checkbox" ${attr} data-field="enabled" ${d.enabled ? "checked" : ""}>Publikuj w Ampio</label><button class="icon-button" data-action="virtual-remove" data-key="${esc(d.id)}" aria-label="Usuń urządzenie ${esc(d.name)}">${icon("delete-outline")}</button></div>${status?.error ? `<p role="status">${esc(status.error)}</p>` : status?.last_published ? `<p class="virtual-status">Ostatnia publikacja: ${esc(new Date(status.last_published).toLocaleString("pl"))}</p>` : ""}<div class="table-scroll"><table class="virtual-channels-table"><thead><tr><th>Nr</th><th>Rodzaj</th><th>Nazwa</th><th>Encja HA</th><th><span title="Zezwalaj Ampio na sterowanie encją HA">Sterowanie</span></th><th></th></tr></thead><tbody>${d.channels
        .map((c) => {
          const ca = `${attr} data-virtual-channel="${esc(c.id)}"`;
          const available = sources.filter((s) =>
            domains[c.kind].includes(s.entity_id.split(".")[0]),
          );
          const list = `virtual-source-${d.id}-${c.id}`;
          return `<tr><td class="channel">${c.number}</td><td>${virtualKinds[c.kind]}</td><td><input ${ca} data-field="name" value="${esc(c.name)}" aria-label="Nazwa kanału ${c.number}"></td><td><input ${ca} data-field="entity_id" list="${esc(list)}" value="${esc(c.entity_id)}" placeholder="Wybierz encję" aria-label="Encja HA kanału ${c.number}"><datalist id="${esc(list)}">${available.map((s) => `<option value="${esc(s.entity_id)}">${esc(s.name)}${s.unit ? ` · ${esc(s.unit)}` : ""}</option>`).join("")}</datalist></td><td>${["light", "switch"].includes(c.kind) ? `<input type="checkbox" ${ca} data-field="control" ${c.control ? "checked" : ""} aria-label="Zezwalaj Ampio na sterowanie ${esc(c.name)}">` : "—"}</td><td><button class="icon-button" data-action="virtual-channel-remove" data-key="${esc(d.id)}" data-channel="${esc(c.id)}" aria-label="Usuń kanał ${esc(c.name)}">${icon("delete-outline")}</button></td></tr>`;
        })
        .join(
          "",
        )}</tbody></table></div><div class="virtual-channel-actions">${Object.entries(
        virtualKinds,
      )
        .map(
          ([kind, label]) =>
            `<button class="text" data-action="virtual-channel-add" data-key="${esc(d.id)}" data-kind="${kind}">${icon("plus")}${label}</button>`,
        )
        .join(
          "",
        )}</div><details><summary>Konfiguracja w Ampio Designer</summary><p>Dodaj urządzenie wirtualne o adresie <strong>0x${Number(d.can_id).toString(16).toUpperCase()}</strong> i nazwie ${esc(d.name)}. Ustaw: temperatury ${d.channels.filter((c) => c.kind === "temperature").length}, wejścia ${d.channels.filter((c) => c.kind === "binary_sensor").length}, wyjścia ${d.channels.filter((c) => ["light", "switch"].includes(c.kind)).length}. W konfiguracji LCD wybierz to CAN ID i numer kanału temperatury. Rejestrację profilu i konfigurację LCD wykonujesz w Designerze; zapis tutaj zachowuje mapowania HA.</p></details></article>`;
    })
    .join(
      "",
    )}${!devices.length ? "<p>Dodaj urządzenie, np. „Rekuperator”, i przypisz jego kanały do istniejących encji HA.</p>" : ""}</section>`;
}
