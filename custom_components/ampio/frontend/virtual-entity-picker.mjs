// Reuse Home Assistant's picker, including its search, icons and keyboard handling.
export const sourceFilters = {
  temperature: { domain: "sensor", deviceClass: "temperature" },
  binary_sensor: { domain: "binary_sensor" },
  light: { domain: "light" },
  switch: { domain: "switch" },
};

export function sourceMatches(kind, state) {
  const filter = sourceFilters[kind];
  return Boolean(
    filter &&
      state?.entity_id?.split(".")[0] === filter.domain &&
      (!filter.deviceClass ||
        state.attributes?.device_class === filter.deviceClass),
  );
}

async function ensurePicker(root, hass) {
  if (customElements.get("ha-entity-picker")) return;
  // ha-form loads selector components lazily. Do not hard-code HA bundle URLs.
  const form = document.createElement("ha-form");
  form.hidden = true;
  form.hass = hass;
  form.data = {};
  form.schema = [{ name: "source", selector: { entity: {} } }];
  form.computeLabel = () => "";
  root.append(form);
  let timer;
  try {
    await Promise.race([
      customElements.whenDefined("ha-entity-picker"),
      new Promise((_, reject) => {
        timer = setTimeout(
          () =>
            reject(
              new Error("Nie udało się wczytać wyboru encji. Odśwież panel."),
            ),
          15000,
        );
      }),
    ]);
  } finally {
    clearTimeout(timer);
    form.remove();
  }
}

export async function bindVirtualEntityPickers(
  root,
  project,
  hass,
  sources,
  onChange,
) {
  const pickers = [
    ...root.querySelectorAll("ha-entity-picker[data-virtual-channel]"),
  ];
  if (!pickers.length) return;
  await ensurePicker(root, hass);
  const allowed = new Set(sources.map((source) => source.entity_id));
  for (const picker of pickers) {
    if (!picker.isConnected) continue;
    const device = project.virtualDevices.find(
      (d) => d.id === picker.dataset.virtualDevice,
    );
    const channel = device?.channels.find(
      (c) => c.id === picker.dataset.virtualChannel,
    );
    if (!channel) continue;
    const filter = sourceFilters[channel.kind];
    picker.includeDomains = [filter.domain];
    picker.includeDeviceClasses = filter.deviceClass
      ? [filter.deviceClass]
      : undefined;
    picker.includeEntities = [...allowed];
    picker.showEntityId = true;
    picker.allowCustomEntity = false;
    picker.required = false;
    picker.label = undefined;
    picker.placeholder =
      channel.kind === "temperature"
        ? "Wybierz sensor temperatury"
        : "Wybierz encję";
    const valid =
      !channel.entity_id ||
      (allowed.has(channel.entity_id) &&
        sourceMatches(channel.kind, hass.states[channel.entity_id]));
    picker.value = valid ? channel.entity_id : "";
    const sourceId = picker.parentElement.querySelector(".virtual-source-id");
    sourceId.textContent = valid ? channel.entity_id : "";
    picker.helper = valid
      ? undefined
      : `Zapisane źródło ${channel.entity_id} jest niedostępne lub nie pasuje do rodzaju kanału. Wybierz inne.`;
    picker.disabled = false;
    picker.removeAttribute("disabled");
    if (!picker._ampioBound) {
      picker._ampioBound = true;
      picker.addEventListener("value-changed", (event) => {
        if (event.target !== picker) return;
        event.stopPropagation();
        const value = event.detail.value || "";
        if (
          value &&
          (!allowed.has(value) ||
            !sourceMatches(channel.kind, hass.states[value]))
        )
          return;
        if (channel.entity_id === value) return;
        channel.entity_id = value;
        picker.helper = undefined;
        sourceId.textContent = value;
        onChange();
      });
    }
  }
}
