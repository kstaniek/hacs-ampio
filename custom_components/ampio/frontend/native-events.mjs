// Installation-wide native CAN event definitions, independent of physical modules.
export function nativeEvents(configuration) {
  return (configuration.native_events || []).map((event) => ({
    id: event.id,
    name: event.name,
    number: event.number,
    format: event.format || "classic",
    value: event.value ?? 1,
    area: event.area || "",
    receive: event.receive !== false,
    send: event.send === true,
  }));
}
export function addNativeEvent(project) {
  const events = (project.nativeEvents ??= []);
  if (events.length >= 256)
    throw new Error("Możesz zdefiniować maksymalnie 256 zdarzeń.");
  const used = new Set(events.map((event) => event.number));
  let number = 1;
  while (used.has(number)) number++;
  const event = {
    id: crypto.randomUUID(),
    name: `Zdarzenie ${number}`,
    number,
    format: "classic",
    value: 1,
    area: "",
    receive: true,
    send: false,
  };
  events.push(event);
  return event;
}
export function updateNativeEvent(project, id, field, value) {
  const event = project.nativeEvents?.find((event) => event.id === id);
  if (
    !event ||
    !["name", "number", "format", "value", "area", "receive", "send"].includes(
      field,
    )
  )
    throw new Error("Nie znaleziono zdarzenia Ampio.");
  event[field] = value;
}
export function removeNativeEvent(project, id) {
  project.nativeEvents = (project.nativeEvents || []).filter(
    (event) => event.id !== id,
  );
}
export function validateNativeEvents(events = []) {
  if (!Array.isArray(events) || events.length > 256)
    throw new Error("Sprawdź listę zdarzeń Ampio (maksymalnie 256).");
  const ids = new Set();
  for (const event of events) {
    if (!/^[a-zA-Z0-9_-]{1,64}$/.test(event.id) || ids.has(event.id))
      throw new Error(
        "Powielony lub niepoprawny identyfikator zdarzenia Ampio.",
      );
    ids.add(event.id);
    if (
      typeof event.name !== "string" ||
      !event.name.trim() ||
      event.name.length > 256
    )
      throw new Error("Wpisz nazwę zdarzenia Ampio (do 256 znaków).");
    if (
      !Number.isInteger(event.number) ||
      event.number < 0 ||
      event.number > 65535
    )
      throw new Error(
        `${event.name}: numer zdarzenia musi być liczbą całkowitą od 0 do 65535.`,
      );
    if (
      !["classic", "valued"].includes(event.format) ||
      !Number.isInteger(event.value) ||
      event.value < 0 ||
      event.value > 255
    )
      throw new Error(
        `${event.name}: sprawdź format i wartość zdarzenia (0–255).`,
      );
    if (
      typeof event.receive !== "boolean" ||
      typeof event.send !== "boolean" ||
      typeof event.area !== "string" ||
      event.area.length > 256
    )
      throw new Error(`${event.name}: sprawdź obszar i udostępnianie encji.`);
  }
}
export function nativeEventChanges(before = [], after = []) {
  const changes = [];
  const old = new Map(before.map((event) => [event.id, event]));
  const current = new Map(after.map((event) => [event.id, event]));
  const labels = {
    name: "Nazwa",
    number: "Numer",
    format: "Format",
    value: "Wartość wysyłana",
    area: "Obszar",
    receive: "Odbiór w HA",
    send: "Przycisk wysyłania w HA",
  };
  for (const id of new Set([...old.keys(), ...current.keys()])) {
    const previous = old.get(id),
      event = current.get(id);
    const base = { moduleKey: "native-events", module: "Zdarzenia Ampio" };
    if (!previous || !event) {
      changes.push({
        ...base,
        label: (event || previous).name,
        before: previous ? "W konfiguracji" : "Brak",
        after: event ? "Dodano do szkicu" : "Usunięto ze szkicu",
      });
      continue;
    }
    for (const [field, label] of Object.entries(labels)) {
      if (previous[field] !== event[field])
        changes.push({
          ...base,
          label: `${event.name} · ${label}`,
          before: previous[field],
          after: event[field],
        });
    }
  }
  return changes;
}

export function nativeEventCompatibility(events = []) {
  // Some stored rules compare only the low byte, even for a valued frame.
  const warnings = new Map();
  for (const event of events) {
    if (
      !Number.isInteger(event.number) ||
      event.number < 256 ||
      event.number > 65535
    )
      continue;
    const legacyNumber = event.number & 255;
    warnings.set(event.number, {
      number: event.number,
      legacyNumber,
      matches: events
        .filter((other) => other.number === legacyNumber)
        .map((other) => other.name),
    });
  }
  return [...warnings.values()];
}
