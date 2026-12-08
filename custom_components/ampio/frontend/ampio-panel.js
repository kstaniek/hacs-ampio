import { bindVirtualEntityPickers } from "./virtual-entity-picker.mjs?v=46";
import {
  addVirtualDevice,
  addVirtualChannel,
  removeVirtualChannel,
  updateVirtual,
  renderVirtualDevices,
} from "./virtual-devices.mjs?v=46";
import {
  nativeEventCompatibility,
  addNativeEvent,
  updateNativeEvent,
  removeNativeEvent,
} from "./native-events.mjs?v=46";
import { supportsMotionEvent, motionCompanion } from "./motion-events.mjs?v=46";
import { updateZoneLimits } from "./zone-settings.mjs?v=46";
import {
  selectionEntries,
  selectionKey,
  updateSelection,
  numberSelection,
} from "./selection.mjs?v=46";
import {
  gestureDefaults,
  gestureValues,
  isButtonEvent,
  validateGestures,
} from "./button-gestures.mjs?v=46";
import "./branding.mjs?v=46";
import { inputModes, inputModeAllowed } from "./input-buttons.mjs?v=46";
import { serverSections } from "./server-panel.mjs?v=46";
import { touchFieldCounts, touchSlotAvailable } from "./touch-panel.mjs?v=46";
import { selectPanelEntry } from "./onboarding.mjs?v=46";
import {
  addDiscoveredModule,
  discoverySource,
  discoveryRows,
  moduleIdentity,
  useDiscoveryName,
} from "./discovery.mjs?v=46";
import {
  formatChannelNumbers,
  clone,
  roleNames,
  canGroup,
  eligibleMember,
  updateRows,
  setGroupMembers,
  changesBetween,
  loadSaved,
  saveProject,
  validateProject,
  addFlag,
  updateFlag,
  removeFlag,
  MAX_BINARY_FLAGS,
  updateAlarmZone,
  updateCommandStatus,
} from "./model.mjs?v=46";
import { classLabel, deviceClassOptions } from "./sensor-classes.mjs?v=46";
import { previewIconState } from "./entity-icons.mjs?v=46";
import {
  formatCanId,
  entityPreviewKey,
  entityIdCandidates,
} from "./entity-identifiers.mjs?v=46";
const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const icon = (name) =>
  `<ha-icon icon="mdi:${name}" aria-hidden="true"></ha-icon>`;
const display = (value) =>
  value === true
    ? "Tak"
    : value === false
      ? "Nie"
      : roleNames[value] || String(value ?? "") || "—";
class AmpioConfigurationPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._selected = new Set();
    this._search = "";
    this._prefix = null;
    this._error = "";
    this._notice = "";
    this._navOpen = false;
    this._entityIds = new Map();
    this._entityIdsGeneration = 0;
    this.shadowRoot.addEventListener("click", (e) => this._click(e));
    this.shadowRoot.addEventListener("input", (e) => this._input(e));
    this.shadowRoot.addEventListener("change", (e) => this._change(e));
    this._locationFocus = () => this._refreshLocations();
    this._beforeUnload = (e) => {
      if (this._changes?.length) {
        e.preventDefault();
        e.returnValue = "";
      }
    };
  }
  set hass(value) {
    this._hass = value;
    if (!this._loading && !this._payload) this._load();
  }
  get hass() {
    return this._hass;
  }
  connectedCallback() {
    window.addEventListener("beforeunload", this._beforeUnload);
    window.addEventListener("focus", this._locationFocus);
    if (this._hass && !this._payload) this._load();
    else if (this._project) {
      this._queueEntityIds();
      this._scheduleDiscovery();
    }
  }
  disconnectedCallback() {
    clearTimeout(this._discoveryTimer);
    clearTimeout(this._connectionTimer);
    clearTimeout(this._entityIdsTimer);
    this._entityIdsGeneration++;
    this._entityIdSignature = null;
    window.removeEventListener("beforeunload", this._beforeUnload);
    window.removeEventListener("focus", this._locationFocus);
  }
  async _load() {
    this._loading = true;
    this.shadowRoot.innerHTML =
      '<p style="padding:24px">Wczytywanie konfiguracji Ampio…</p>';
    try {
      this._payload = await this._hass.callWS({
        type: "ampio/panel/bootstrap",
      });
      this._entryId = selectPanelEntry(
        this._payload.entries,
        window.location.search,
      )?.entry_id;
      this._openEntry();
    } catch (error) {
      this._loading = false;
      this.shadowRoot.innerHTML = `<p role="alert" style="padding:24px">Nie udało się wczytać panelu: ${esc(error.message || error)}. Odśwież stronę, aby spróbować ponownie.</p>`;
    }
  }
  _openEntry(preferredKey = null) {
    this._entityIds = new Map();
    this._entityIdSignature = null;
    const entry = this._payload.entries.find(
      (e) => e.entry_id === this._entryId,
    );
    this._loading = false;
    if (!entry) {
      this.shadowRoot.innerHTML = this._payload.entries.length
        ? '<p role="alert" style="padding:24px">Nie znaleziono wybranego połączenia Ampio. <a href="/ampio-configuration">Pokaż dostępne połączenia</a>.</p>'
        : '<p style="padding:24px">Dodaj połączenie Ampio w <a href="/config/integrations">Ustawienia → Urządzenia i usługi</a>.</p>';
      return;
    }
    this._motionEdit = null;
    this._gestureEdit = null;
    this._zoneEdit = null;
    this._filesOpen = false;
    this._historyOpen = false;
    this._history = null;
    this._conversionOpen = false;
    this._fileError = "";
    this._discovery = entry.discovery;
    this._source = discoverySource(entry.configuration, entry.discovery);
    this._storageKey = `ampio-panel:v1:${entry.entry_id}:${entry.configuration_hash}`;
    this._saved = loadSaved(
      localStorage,
      this._storageKey,
      this._source,
      this._payload.device_classes,
    );
    this._project = clone(this._saved);
    this._moduleKey = (
      this._project.modules.find((m) => m.key === preferredKey) ||
      this._project.modules.find(
        (m) => m.kind === "outputs" && m.groups.length,
      ) ||
      this._project.modules.find((m) => m.kind === "outputs") ||
      this._project.modules[0]
    )?.key;
    if (["native-events", "virtual-devices"].includes(preferredKey))
      this._moduleKey = preferredKey;
    this._selected.clear();
    this._groupEdit = null;
    this._render();
    this._scheduleDiscovery();
    this._scheduleConnection();
    this.shadowRoot
      .querySelector(".module.active")
      ?.scrollIntoView({ block: "nearest" });
  }
  get _module() {
    return this._project?.modules.find((m) => m.key === this._moduleKey);
  }
  _areaName(name) {
    const aliases =
      this._payload?.entries?.find((e) => e.entry_id === this._entryId)
        ?.area_aliases || {};
    return Object.hasOwn(aliases, name) ? aliases[name] : name;
  }
  _areaIcon(name) {
    name = this._areaName(name);
    const area = this._payload?.areas?.find((a) => a.name === name);
    return `<ha-icon class="area-icon" icon="${esc(area?.icon || "mdi:floor-plan")}" aria-hidden="true"></ha-icon>`;
  }
  _areaSelect(value, attributes, label = "Obszar") {
    const names = [
      ...new Set(
        [...(this._payload?.areas || []).map((a) => a.name), value].filter(
          Boolean,
        ),
      ),
    ]
      .filter((name) => name === value || name !== this._areaName(value))
      .sort((a, b) =>
        (this._areaName(a) || a).localeCompare(this._areaName(b) || b, "pl"),
      );
    const option = (name) =>
      `<option value="${esc(name)}" ${value === name ? "selected" : ""}>${esc(this._areaName(name) || `${name} (usunięty w HA)`)}</option>`;
    const groups = new Map();
    for (const name of names) {
      const area = this._payload.locations?.find(
        (area) => area.name === this._areaName(name),
      );
      const floor = area
        ? area.floor?.name || "Bez piętra"
        : "Pozostałe obszary";
      if (!groups.has(floor)) groups.set(floor, []);
      groups.get(floor).push(name);
    }
    const choices = this._payload.locations
      ? [...groups]
          .map(
            ([floor, areas]) =>
              `<optgroup label="${esc(floor)}">${areas.map(option).join("")}</optgroup>`,
          )
          .join("")
      : names.map(option).join("");
    return `<span class="area-select">${this._areaIcon(value || this._module?.area)}<select aria-label="${esc(label)}" data-area-select ${attributes}><option value="" ${!value ? "selected" : ""}>Dziedzicz obszar</option>${choices}</select></span>`;
  }
  async _refreshLocations() {
    if (!this._payload?.locations || this._locationsLoading) return;
    this._locationsLoading = true;
    try {
      const entryId = this._entryId;
      const refreshed = await this._hass.callWS({
        type: "ampio/panel/locations",
        entry_id: entryId,
      });
      if (entryId !== this._entryId) return;
      const { locations, area_aliases: aliases } = refreshed;
      const entry = this._payload.entries.find((e) => e.entry_id === entryId);
      const aliasesChanged =
        JSON.stringify(entry.area_aliases) !== JSON.stringify(aliases);
      entry.area_aliases = aliases;
      if (
        aliasesChanged ||
        JSON.stringify(locations) !== JSON.stringify(this._payload.locations)
      ) {
        this._payload.locations = locations;
        this._payload.areas = locations.map(({ id, name, icon }) => ({
          id,
          name,
          icon,
        }));
        this._render();
      }
    } catch (error) {
      this._notice = "Nie odświeżono obszarów. Spróbuj ponownie.";
    } finally {
      this._locationsLoading = false;
    }
  }
  _locationTools() {
    return `<div class="location-tools"><a href="/config/areas" target="_blank" rel="noopener">Piętra i obszary w HA ${icon("open-in-new")}</a><button type="button" class="text" data-action="refresh-locations" title="Odśwież obszary" aria-label="Odśwież obszary">${icon("refresh")}</button></div>`;
  }
  _moduleHardware(module) {
    const identity = moduleIdentity(module, this._discovery);
    const pcbTitle = identity.pcbMismatch
      ? `PCB odczytane przez discovery; w konfiguracji: ${module.pcb}.`
      : identity.discoveredPcb
        ? "PCB odczytane przez discovery."
        : "PCB z konfiguracji. Brak jednoznacznego odczytu discovery.";
    return `<small class="module-hardware"><span>${esc(module.modelName)}</span><span aria-hidden="true"> · </span><span title="${esc(pcbTitle)}">PCB ${identity.pcb ?? "—"}</span><span aria-hidden="true"> · </span><span title="${identity.protocol === null ? "Brak jednoznacznego odczytu wersji protokołu. Odśwież discovery przez Wyszukaj moduły." : "Wersja protokołu modułu odczytana przez discovery."}">Protokół ${identity.protocol ?? "—"}</span></small>`;
  }
  _nav() {
    const q = this._search.toLocaleLowerCase("pl");
    const dirty = new Set((this._changes || []).map((c) => c.moduleKey));
    const modules = this._project.modules.filter((m) =>
      `${m.name} ${m.modelName} ${m.area} ${m.key} ${formatCanId(m.key)} 0x${parseInt(m.key, 16).toString(16)} ${parseInt(m.key, 16)}`
        .toLocaleLowerCase("pl")
        .includes(q),
    );
    const list = modules.length
      ? modules
          .map(
            (m) =>
              `<button class="module ${m.key === this._moduleKey ? "active" : ""}" data-action="module" data-key="${esc(m.key)}" aria-current="${m.key === this._moduleKey ? "true" : "false"}"><span class="module-icon">${icon(m.satel ? "shield-home-outline" : m.kind === "measurements" ? "thermometer" : m.kind === "zones" ? "radiator" : m.kind === "outputs" || m.kind === "rgbw" ? "lightbulb-outline" : m.kind === "motors" ? "window-shutter" : m.kind === "touch" ? "gesture-tap-button" : "chip")}</span><span class="module-copy"><strong>${esc(m.name)}</strong>${this._moduleHardware(m)}<small class="module-can-id">CAN ${formatCanId(m.key)}</small></span>${dirty.has(m.key) ? '<span class="dirty-dot" aria-label="Niezapisane zmiany"></span>' : ""}</button>`,
          )
          .join("")
      : '<p class="empty">Brak pasujących modułów.</p>';
    return `<button class="module ${this._moduleKey === "virtual-devices" ? "active" : ""}" data-action="virtual-devices" aria-current="${this._moduleKey === "virtual-devices"}"><span class="module-icon">${icon("chip")}</span><span class="module-copy"><strong>Urządzenia wirtualne</strong><small>${(this._project.virtualDevices || []).length} urządzeń · eksperymentalne</small></span>${dirty.has("virtual-devices") ? '<span class="dirty-dot" aria-label="Niezapisane zmiany"></span>' : ""}</button><button class="module ${this._moduleKey === "native-events" ? "active" : ""}" data-action="native-events" aria-current="${this._moduleKey === "native-events"}"><span class="module-icon">${icon("transit-connection-variant")}</span><span class="module-copy"><strong>Zdarzenia Ampio</strong><small>Cała instalacja · ${(this._project.nativeEvents || []).length} definicji</small></span>${dirty.has("native-events") ? '<span class="dirty-dot" aria-label="Niezapisane zmiany"></span>' : ""}</button>${list}`;
  }
  _nativeEventWarnings() {
    const warnings = nativeEventCompatibility(this._project.nativeEvents);
    if (!warnings.length) return "";
    return `<div class="native-event-warnings" role="note"><strong>Zgodność ze starszymi warunkami Ampio</strong><ul>${warnings.map((w) => `<li>Zdarzenie <strong>${w.number}</strong> może spełnić starszy warunek dla zdarzenia <strong>${w.legacyNumber}</strong>${w.matches.length ? ` (${w.matches.map(esc).join(", ")})` : ""}. Taki warunek porównuje tylko dolny bajt numeru i może pominąć wartość Ampio 2.0.</li>`).join("")}</ul></div>`;
  }
  _nativeEvents() {
    const events = this._project.nativeEvents || [];
    return `<section class="native-events"><div class="section-heading"><div><h2>Zdarzenia Ampio</h2><p>Odbieraj zdarzenia z instalacji i udostępniaj przyciski wysyłania w HA.</p></div><button class="secondary" data-action="native-event-add" ${events.length >= 256 ? "disabled" : ""}>${icon("plus")}Dodaj zdarzenie</button></div><p>Klasyczne zdarzenie jest impulsem. Ampio 2.0 przenosi dodatkową wartość 0–255; jego obsługa jest eksperymentalna i wymaga zgodnego modułu oraz reguły rozróżniającej wartości.</p><div class="native-event-compatibility">${this._nativeEventWarnings()}</div>${
      events.length
        ? `<div class="table-scroll"><table class="native-events-table" aria-label="Zdarzenia Ampio"><thead><tr><th>Numer</th><th>Nazwa</th><th>Format</th><th>Wartość wysyłana</th><th>Obszar</th><th>Odbiór w HA</th><th>Wysyłanie w HA</th><th><span class="visually-hidden">Usuń</span></th></tr></thead><tbody>${events
            .map((event) => {
              const attr = (field) =>
                `id="native-${esc(event.id)}-${field}" data-native-event="${esc(event.id)}" data-field="${field}"`;
              return `<tr><td class="number"><input type="number" min="0" max="65535" step="1" aria-label="Numer zdarzenia ${esc(event.name)}" ${attr("number")} value="${event.number}"></td><td class="name-cell"><input aria-label="Nazwa zdarzenia ${esc(event.number)}" maxlength="256" ${attr("name")} value="${esc(event.name)}"></td><td><select aria-label="Format zdarzenia ${esc(event.number)}" ${attr("format")}><option value="classic" ${event.format === "classic" ? "selected" : ""}>Klasyczne · impuls</option><option value="valued" ${event.format === "valued" ? "selected" : ""}>Ampio 2.0 · eksperymentalne</option></select></td><td>${event.format === "valued" ? `<input type="number" min="0" max="255" step="1" aria-label="Wartość wysyłana zdarzenia ${esc(event.number)}" ${attr("value")} value="${event.value}">` : "—"}</td><td class="area-cell">${this._areaSelect(event.area, attr("area"), `Obszar zdarzenia ${event.number}`)}</td><td><label class="toggle"><input type="checkbox" aria-label="Odbiór zdarzenia ${esc(event.number)} w HA" ${attr("receive")} ${event.receive ? "checked" : ""}><span>Encja event</span></label></td><td><label class="toggle"><input type="checkbox" aria-label="Przycisk wysyłania zdarzenia ${esc(event.number)} w HA" ${attr("send")} ${event.send ? "checked" : ""}><span>Przycisk</span></label></td><td><button class="icon-button" data-action="native-event-remove" data-key="${esc(event.id)}" aria-label="Usuń zdarzenie ${esc(event.number)}">${icon("trash-can-outline")}</button></td></tr>`;
            })
            .join("")}</tbody></table></div>`
        : `<div class="group-empty">Dodaj numer i nazwę zdarzenia używanego w Twojej instalacji Ampio.</div>`
    }<p class="entity-legend">Odbiór tworzy encję event reagującą na każde zdarzenie o wybranym numerze i formacie, niezależnie od wartości. Wysyłanie tworzy przycisk HA z ustawioną tutaj wartością. Zmiany zaczną działać po zastosowaniu konfiguracji w HA.</p><p class="entity-legend">Dowolny numer i wartość możesz też wysłać akcją <code>ampio.send_event</code>. Wszystkie odebrane zdarzenia są dostępne jako <code>ampio_native_event</code> w automatyzacjach.</p></section>`;
  }
  _entityIdHint(resource, section) {
    return `<small class="entity-id" data-entity-preview="${esc(entityPreviewKey(this._module, section, resource))}">Sprawdzanie entity_id…</small>`;
  }
  _entityLegend() {
    return `<p class="entity-legend"><span class="exposure-legend">${icon("home-assistant")}Udostępnianie encji.</span><span>≈ — proponowane entity_id, potwierdzane przy tworzeniu encji.</span></p>`;
  }
  _exposureHeading() {
    return `<span class="exposure-heading" role="img" title="Udostępnij encję w Home Assistant" aria-label="Udostępnij encję w Home Assistant">${icon("home-assistant")}</span>`;
  }
  _exposure(
    resource,
    attributes,
    label,
    standalone = false,
    disabledReason = "",
  ) {
    return `<label class="toggle exposure-toggle ${standalone ? "" : "exposure-compact"}"><input type="checkbox" data-exposure aria-label="${esc(label)}" ${attributes} ${resource.enabled ? "checked" : ""} title="${esc(disabledReason || "Udostępnij encję w Home Assistant.")}" ${disabledReason ? "disabled" : ""}>${standalone ? "<span>Udostępnij w HA</span>" : ""}</label>`;
  }
  _updateEntityIdHints() {
    for (const element of this.shadowRoot.querySelectorAll(
      "[data-entity-preview]",
    )) {
      const result = this._entityIds.get(element.dataset.entityPreview);
      if (this._entityIdsPending) {
        element.textContent = "Sprawdzanie entity_id…";
        element.title = "";
      } else if (this._entityIdError) {
        element.textContent = "Podgląd entity_id niedostępny";
        element.title = this._entityIdError;
      } else if (!result) {
        element.textContent = "Wybierz funkcję, aby zobaczyć entity_id";
        element.title = "";
      } else {
        element.textContent = result.entity_id
          ? `${result.status === "proposed" ? "≈ " : result.status === "conflict" ? "Konflikt · " : ""}${result.entity_id}`
          : "Uzupełnij nazwę, aby zobaczyć entity_id";
        element.title = `${result.entity_id || ""}${result.status === "registered" ? " · Identyfikator w HA. Zmiana nazwy lub obszaru zachowa entity_id." : result.status === "conflict" ? " · Zasób jest zarejestrowany w innym połączeniu Ampio." : " · Proponowany identyfikator. HA potwierdzi go przy tworzeniu encji."}`;
      }
    }
  }
  _queueEntityIds() {
    const candidates = entityIdCandidates(this._project);
    const signature = JSON.stringify([this._entryId, candidates]);
    if (signature === this._entityIdSignature) {
      this._updateEntityIdHints();
      return;
    }
    this._entityIdSignature = signature;
    this._entityIdsPending = true;
    this._entityIdError = null;
    const generation = ++this._entityIdsGeneration;
    clearTimeout(this._entityIdsTimer);
    this._updateEntityIdHints();
    this._entityIdsTimer = setTimeout(async () => {
      try {
        const result = await this._hass.callWS({
          type: "ampio/panel/entity_ids",
          entry_id: this._entryId,
          candidates,
        });
        if (generation !== this._entityIdsGeneration) return;
        this._entityIds = new Map(Object.entries(result.entities));
      } catch (error) {
        if (generation !== this._entityIdsGeneration) return;
        this._entityIdError =
          error.message || "Nie udało się odczytać identyfikatorów HA.";
      }
      this._entityIdsPending = false;
      this._updateEntityIdHints();
    }, 180);
  }
  _entityIcon(resource, fallbackDomain) {
    const state = previewIconState(resource, fallbackDomain);
    const key = String(this._iconPreviews.size);
    this._iconPreviews.set(key, state);
    const title = state.attributes.device_class
      ? classLabel(state.attributes.device_class)
      : "Ikona typu encji";
    return `<ha-state-icon class="entity-icon" data-icon-preview="${key}" title="${esc(title)}" aria-hidden="true"></ha-state-icon>`;
  }
  _bindEntityIcons() {
    for (const element of this.shadowRoot.querySelectorAll(
      "ha-state-icon.entity-icon",
    )) {
      element.hass = this._hass;
      element.stateObj = this._iconPreviews.get(element.dataset.iconPreview);
    }
  }
  _classSelect(value, domain, attributes, label, action = false) {
    const options = deviceClassOptions(domain, this._payload.device_classes);
    const values = [...new Set([...options, value].filter(Boolean))].sort(
      (a, b) => classLabel(a).localeCompare(classLabel(b), "pl"),
    );
    return `<select aria-label="${esc(label)}" ${attributes}>${action ? '<option value="__keep__" selected disabled>Wybierz…</option>' : ""}<option value="" ${!value && !action ? "selected" : ""}>Brak / domyślna</option>${values.map((v) => `<option value="${esc(v)}" ${v === value ? "selected" : ""}>${esc(classLabel(v))}</option>`).join("")}</select>`;
  }
  _classCell(row, attributes, label) {
    if (row.sourceKind === "texts")
      return '<span class="not-applicable">Status tekstowy</span>';
    if (!["sensor", "binary_sensor", "cover"].includes(row.entityDomain))
      return '<span class="not-applicable">—</span>';
    return this._classSelect(
      row.deviceClass || "",
      row.entityDomain,
      attributes,
      label,
    );
  }
  _satel() {
    const satel = this._module.satel;
    if (!satel) return "";
    const status = satel.status;
    return `<section class="alarm-zones" aria-label="Strefy alarmowe"><div class="section-heading"><div><h2>Strefy alarmowe</h2><p>Wybierz strefy Satela dostępne w Home Assistant i nadaj im nazwy.</p></div></div>${this._batch("alarm-zones")}<div class="table-scroll"><table data-selection-location="alarm-zones"><thead><tr>${this._selectionHeading(
      selectionEntries(this._module).filter(
        (e) => e.collection === "alarm-zones",
      ),
      "Zaznacz wszystkie strefy alarmowe",
      "alarm-zones",
    )}<th>Strefa</th><th>Nazwa</th><th>Obszar</th><th class="exposure-cell" scope="col">${this._exposureHeading()}</th></tr></thead><tbody>${satel.zones.map((zone) => `<tr data-alarm-zone-key="${esc(zone.key)}" class="${this._selected.has(selectionKey("alarm-zones", zone.key)) ? "selected" : ""}">${this._selectionCell(zone, `strefę alarmową ${zone.number}`, selectionKey("alarm-zones", zone.key))}${this._numberCell([zone.number], `Strefa ${zone.number}`)}<td class="name-cell"><div class="entity-name">${this._entityIcon(zone)}<div class="entity-name-copy"><input id="alarm-name-${esc(zone.key)}" aria-label="Nazwa strefy alarmowej ${zone.number}" data-alarm-zone="${esc(zone.key)}" data-field="name" value="${esc(zone.name)}">${this._entityIdHint(zone, "alarm-zones")}</div></div></td><td class="area-cell">${this._areaSelect(zone.area, `id="alarm-area-${esc(zone.key)}" data-alarm-zone="${esc(zone.key)}" data-field="area"`, `Obszar strefy alarmowej ${zone.number}`)}</td><td class="exposure-cell">${this._exposure(zone, `id="alarm-enabled-${esc(zone.key)}" data-alarm-zone="${esc(zone.key)}" data-field="enabled"`, `Udostępnij strefę alarmową ${zone.number}`, false, zone.locked ? "Istniejąca strefa ma niestandardowe powiązanie" : "")}</td></tr>`).join("")}</tbody></table></div>${this._entityLegend()}<p class="flag-help">Edytor obejmuje strefy 1–8 obsługiwane przez bieżącą bibliotekę.</p></section><section class="command-status" aria-label="Status ostatniej komendy"><div class="section-heading"><div><h2>Status ostatniej komendy</h2><p>Wynik ostatniego polecenia alarmowego. W HA jako sensor tekstowy tylko do odczytu.</p></div></div><div class="status-fields"><label>Nazwa sensora<div class="entity-name">${this._entityIcon(status)}<div class="entity-name-copy"><input id="command-status-name" aria-label="Nazwa sensora statusu" data-command-status data-field="name" value="${esc(status.name)}">${this._entityIdHint(status, "status")}</div></div></label><label>Obszar${this._areaSelect(status.area, 'id="command-status-area" data-command-status data-field="area"', "Obszar sensora statusu")}</label>${this._exposure(status, 'id="command-status-enabled" data-command-status data-field="enabled"', "Udostępnij sensor statusu", true)}</div>${this._entityLegend()}<p class="flag-help">Typ encji: sensor. Klasa urządzenia: brak (status tekstowy).</p></section>`;
  }
  _batch(location = "rows") {
    const m = this._module;
    const entries = selectionEntries(m).filter((entry) =>
      this._selected.has(entry.key),
    );
    if (!entries.length) return "";
    let anchor = this._selectionLocation || "rows";
    if (!entries.some((entry) => entry.collection === anchor))
      anchor = entries[0].collection;
    if (location !== anchor) return "";
    const ordinary = entries.every((entry) => entry.collection === "rows");
    const selected = entries.map((entry) => ({
      ...entry.resource,
      entityDomain: entry.domain,
    }));
    const motors =
      ordinary &&
      m.kind === "motors" &&
      selected.every((row) => row.section !== "functions");
    const roleOptions = motors
      ? ["cover", "valve"]
      : ordinary &&
          m.kind === "outputs" &&
          selected.every((row) => row.section !== "functions")
        ? m.model === 4
          ? ["light", "switch", "binary_sensor"]
          : ["dimmable_light", "light", "binary_sensor"]
        : [];
    const roles = roleOptions.length
      ? `<label>Funkcja<select id="batch-role" aria-label="Funkcja zaznaczonych ${motors ? "napędów" : "wyjść"}" data-batch="role"><option value="">Wybierz funkcję</option>${roleOptions.map((role) => `<option value="${role}">${roleNames[role]}</option>`).join("")}</select></label>`
      : "";
    const tilt =
      motors && selected.every((row) => row.role === "cover")
        ? '<label>Lamele<select id="batch-tilt" aria-label="Obsługa lameli zaznaczonych napędów" data-batch="tilt"><option value="">Wybierz…</option><option value="true">Obsługuj</option><option value="false">Bez obsługi</option></select></label>'
        : "";
    const canEnable = entries.every(({ collection, resource: row }) =>
      collection === "alarm-zones"
        ? !row.locked
        : !row.touchKind ||
          row.nativeId ||
          touchSlotAvailable(m, row.touchKind),
    );
    const exposure = `<label>Udostępnianie w HA<select id="batch-exposure" aria-label="Udostępnianie zaznaczonych encji w HA" data-batch="enabled" ${canEnable ? "" : 'title="Zaznaczenie zawiera funkcje niedostępne do udostępnienia."'}><option value="">Wybierz…</option><option value="true" ${canEnable ? "" : "disabled"}>Udostępnij</option><option value="false">Nie udostępniaj</option></select></label>`;
    const group =
      ordinary && canGroup(m) && selected.every((r) => eligibleMember(m, r))
        ? `<button class="secondary" data-action="group">${icon("lightbulb-group-outline")}${this._groupEdit ? "Zastosuj skład grupy" : "Utwórz grupę"}</button>`
        : "";
    const classDomain =
      selected.every(
        (r) =>
          r.entityDomain === selected[0].entityDomain &&
          r.sourceKind !== "texts",
      ) &&
      ["sensor", "binary_sensor", "cover"].includes(selected[0].entityDomain)
        ? selected[0].entityDomain
        : null;
    const classes = classDomain
      ? `<label>Klasa urządzenia${this._classSelect("", classDomain, 'id="batch-device-class" data-batch="deviceClass"', classDomain === "cover" ? "Klasa zaznaczonych rolet" : "Klasa zaznaczonych czujników", true)}</label>`
      : "";
    return `<section class="batch" aria-label="Edycja zaznaczonych funkcji"><div class="batch-heading"><strong>Zaznaczono: ${selected.length}</strong><button class="text" data-action="clear-selection">${this._groupEdit ? "Anuluj wybór" : "Odznacz"}</button></div><div class="batch-controls"><label>Obszar${this._areaSelect("", 'id="batch-area" data-batch="area"', "Obszar zaznaczonych")}</label>${roles}${classes}${tilt}${exposure}<div class="naming"><label>Wspólna nazwa<input id="batch-prefix" data-prefix value="${esc(this._prefix ?? (location === "flags" ? "Flaga" : location === "alarm-zones" ? "Strefa" : motors ? "Napęd" : "Światło"))}" placeholder="np. Ogród"></label><button class="secondary" data-action="number-names">Numeruj</button></div>${group}</div></section>`;
  }
  _selectionHeading(rows, label, scope) {
    return `<th class="check" scope="col"><input type="checkbox" aria-label="${esc(label)}" title="Zaznacz do edycji zbiorczej" data-select-all="${esc(scope)}" ${rows.every((row) => this._selected.has(row.key)) ? "checked" : ""}></th>`;
  }
  _selectionCell(row, label, key = row.key) {
    return `<td class="check"><input type="checkbox" id="selection-${esc(key)}" aria-label="Zaznacz ${esc(label)}" title="Zaznacz do edycji zbiorczej" data-select="${esc(key)}" ${this._selected.has(key) ? "checked" : ""}></td>`;
  }
  _numberCell(numbers, title = "", extraClass = "") {
    return `<td class="number channel-number ${extraClass}" title="${esc(title)}"><span class="channel-value">${formatChannelNumbers(numbers)}</span></td>`;
  }
  _zoneButton(row) {
    if (this._module.kind !== "zones" || row.section === "functions") return "";
    return `<button type="button" class="icon-button zone-settings" data-action="zone-open" data-key="${esc(row.key)}" aria-label="Ustawienia strefy: ${esc(row.name)}" title="Ustawienia strefy">${icon("tune-variant")}</button>`;
  }
  _zoneDialog() {
    if (!this._zoneEdit) return "";
    const edit = this._zoneEdit;
    return `<dialog class="config-dialog zone-dialog" aria-labelledby="zone-title"><div class="dialog-heading"><h2 id="zone-title">Ustawienia strefy</h2><button class="icon-button" data-action="zone-close" aria-label="Zamknij ustawienia strefy">${icon("close")}</button></div><p>${esc(edit.name)}</p><div class="zone-fields"><label>Minimum (°C)<input id="zone-min" type="number" min="0" max="100" step="0.5" data-zone-field="min" value="${esc(edit.values.min)}" aria-describedby="zone-limits-help" autofocus></label><label>Maksimum (°C)<input id="zone-max" type="number" min="0" max="100" step="0.5" data-zone-field="max" value="${esc(edit.values.max)}" aria-describedby="zone-limits-help"></label><p id="zone-limits-help">Zakres temperatury zadanej w Home Assistant. Minimum musi być niższe od maksimum; dostępny zakres to 0–100 °C.</p></div>${this._zoneError ? `<p role="alert">${esc(this._zoneError)}</p>` : ""}<div class="dialog-actions"><button class="text" data-action="zone-close">Anuluj</button><button class="primary" data-action="zone-save">Zapisz w szkicu</button></div></dialog>`;
  }
  _closeZoneSettings() {
    this._zoneReturnFocus = this._zoneEdit?.key;
    this._zoneEdit = null;
    this._zoneError = "";
  }
  _gestureButton(row) {
    if (!isButtonEvent(row)) return "";
    return `<button type="button" class="icon-button gesture-settings" data-action="gesture-open" data-key="${esc(row.key)}" aria-label="Ustawienia gestów: ${esc(row.name)}" title="Ustawienia gestów">${icon("tune-variant")}</button>`;
  }
  _motionButton(row) {
    if (!supportsMotionEvent(this._module, row)) return "";
    return `<button type="button" class="icon-button" data-action="motion-open" data-key="${esc(row.key)}" aria-label="Ustawienia czujki ruchu: ${esc(row.name)}" title="${row.motionEvent ? "Czujka i zdarzenie ruchu" : "Zdarzenie ruchu"}">${icon("tune-variant")}</button>`;
  }
  _motionDialog() {
    if (!this._motionEdit) return "";
    const row = this._module.rows.find((r) => r.key === this._motionEdit.key);
    if (!row) return "";
    return `<dialog class="config-dialog motion-dialog" aria-labelledby="motion-title"><div class="dialog-heading"><h2 id="motion-title">Zdarzenie ruchu</h2><button class="icon-button" data-action="motion-close" aria-label="Zamknij ustawienia czujki">${icon("close")}</button></div><p>${esc(row.name)}</p><label class="motion-toggle"><input type="checkbox" data-motion-event ${this._motionEdit.enabled ? "checked" : ""}> Udostępnij dodatkowe zdarzenie ruchu w HA</label>${this._entityIdHint(motionCompanion(this._module, row), "rows")}<p>Sensor binarny pozostaje dostępny. Dodatkowa encja zgłasza początek naruszenia czujki, raz na przejście ze stanu nieaktywnego w aktywny.</p><div class="dialog-actions"><button class="text" data-action="motion-close">Anuluj</button><button class="primary" data-action="motion-save">Zapisz w szkicu</button></div></dialog>`;
  }
  _closeMotion() {
    this._motionReturnFocus = this._motionEdit?.key;
    this._motionEdit = null;
  }
  _gestureDialog() {
    if (!this._gestureEdit) return "";
    const edit = this._gestureEdit;
    return `<dialog class="config-dialog gesture-dialog" aria-labelledby="gesture-title"><div class="dialog-heading"><h2 id="gesture-title">Ustawienia gestów</h2><button class="icon-button" data-action="gesture-close" aria-label="Zamknij ustawienia gestów">${icon("close")}</button></div><p>${esc(edit.name)}</p><div class="gesture-fields"><label>Długie naciśnięcie (ms)<input id="gesture-longPressMs" type="number" min="1" max="60000" step="1" data-gesture-field="longPressMs" value="${esc(edit.values.longPressMs)}" aria-describedby="long-press-help"></label><p id="long-press-help">Po jakim czasie przytrzymanie przycisku jest rozpoznawane jako długie naciśnięcie. Domyślnie 800 ms.</p><label>Podwójne naciśnięcie (ms)<input id="gesture-doublePressMs" type="number" min="1" max="5000" step="1" data-gesture-field="doublePressMs" value="${esc(edit.values.doublePressMs)}" aria-describedby="double-press-help"></label><p id="double-press-help">Maksymalny odstęp od zwolnienia pierwszego naciśnięcia do kolejnego naciśnięcia. Domyślnie 400 ms.</p></div><p>Naciśnięcie i zwolnienie są zdarzeniami standardu HA 2026.12. Długie i podwójne naciśnięcie są gestami rozpoznawanymi lokalnie w aioampio; te progi nie zmieniają działania modułu.</p>${this._gestureError ? `<p role="alert">${esc(this._gestureError)}</p>` : ""}<div class="dialog-actions"><button class="text" data-action="gesture-defaults">Przywróć domyślne</button><button class="text" data-action="gesture-close">Anuluj</button><button class="primary" data-action="gesture-save">Zapisz w szkicu</button></div></dialog>`;
  }
  _closeGestures() {
    this._gestureReturnFocus = this._gestureEdit?.key;
    this._gestureEdit = null;
    this._gestureError = "";
  }
  _touchCell(row, label) {
    return `<div class="touch-resource ${row.enabled ? "exposed" : ""}">${this._exposure(row, `data-row="${esc(row.key)}" data-field="enabled"`, `Udostępnij: ${label}`, true)}<input aria-label="Nazwa: ${esc(label)}" data-row="${esc(row.key)}" data-field="name" value="${esc(row.name)}">${this._entityIdHint(row, "rows")}${this._areaSelect(row.area, `data-row="${esc(row.key)}" data-field="area"`, `Obszar: ${label}`)}</div>`;
  }
  _touchTable(slot, title, bulkLabel, resourceLabel) {
    const available = touchSlotAvailable(this._module, slot);
    const rows = this._module.rows.filter(
      (r) => r.touchKind === slot && (available || r.nativeId || r.enabled),
    );
    const count = rows.filter((r) => r.enabled).length;
    const notice = available
      ? ""
      : '<p class="conversion-notice">Brak znanych komend sterowania dla tej wersji M-DOT-15. Dodawanie nowych encji jest niedostępne. Poniżej pozostają istniejące wpisy konfiguracji.</p>';
    const bulk = available
      ? `<label class="toggle touch-bulk"><input type="checkbox" aria-label="Udostępnij wszystkie: ${bulkLabel}" data-touch-all="${slot}" ${rows.every((r) => r.enabled) ? "checked" : ""}>${this._exposureHeading()}</label>`
      : this._exposureHeading();
    const table = rows.length
      ? `<div class="table-scroll"><table class="touch-panel-table" aria-label="${title}"><thead><tr>${this._selectionHeading(rows, `Zaznacz wszystkie: ${title}`, `touch-${slot}`)}<th>Pole</th><th>Nazwa</th><th>Obszar</th><th class="exposure-cell">${bulk}</th></tr></thead><tbody>${rows
          .map((r) => {
            const label = `${resourceLabel} pola ${r.number}`;
            return `<tr data-resource-key="${esc(r.key)}" class="${this._selected.has(r.key) ? "selected" : ""}">${this._selectionCell(r, label)}${this._numberCell([r.number], `Pole dotykowe ${r.number}`)}<td class="name-cell"><div class="entity-name">${this._entityIcon(r)}<div class="entity-name-copy"><input aria-label="Nazwa: ${esc(label)}" data-row="${esc(r.key)}" data-field="name" value="${esc(r.name)}">${this._entityIdHint(r, "rows")}</div>${this._gestureButton(r)}</div></td><td class="area-cell">${this._areaSelect(r.area, `data-row="${esc(r.key)}" data-field="area"`, `Obszar: ${label}`)}</td><td class="exposure-cell">${this._exposure(r, `data-row="${esc(r.key)}" data-field="enabled"`, `Udostępnij: ${label}`, false, !available && !r.nativeId && !r.enabled ? "Brak znanych komend sterowania" : "")}</td></tr>`;
          })
          .join("")}</tbody></table></div>`
      : "";
    return `<details class="touch-section" data-touch-section="${slot}" data-touch-module="${this._module.key}" ${slot === "touch" ? "open" : ""}><summary>${title}<span>${count}${available ? ` / ${rows.length}` : " · brak obsługi sterowania"}</span></summary>${notice}${table}${table ? this._entityLegend() : ""}${slot === "touch" ? '<p class="conversion-notice">Zdarzenia HA: press_start i press_end. Gesty lokalne: long_press i double_press. Czas rozpoznawania zmienisz ikoną ustawień przy nazwie.</p>' : ""}</details>`;
  }
  _touchRows() {
    const m = this._module;
    const buzzer = m.rows.find((r) => r.touchKind === "buzzer");
    const buzzerAvailable = touchSlotAvailable(m, "buzzer");
    return `<section class="touch-editor">${this._touchTable("touch", "Przyciski", "Zdarzenia przycisku", "przycisk")}${this._touchTable("symbol", "Podświetlenie symboli", "Podświetlenie symbolu", "symbol")}${this._touchTable("status", "Diody statusu", "Dioda stanu", "dioda stanu")}<details class="touch-section touch-buzzer" data-touch-section="buzzer" data-touch-module="${m.key}"><summary>Sygnalizator całego panelu</summary>${buzzerAvailable ? "" : '<p class="conversion-notice">Brak znanej komendy buzzera dla tej wersji M-DOT-15. Zachowano istniejący wpis, jeśli był skonfigurowany.</p>'}${buzzerAvailable || buzzer.nativeId || buzzer.enabled ? this._touchCell(buzzer, "sygnalizator całego panelu") + this._entityLegend() : ""}</details></section>`;
  }
  _specialRows() {
    const m = this._module;
    const rows = m.rows.filter((r) => r.section !== "functions");
    const rgbw = m.kind === "rgbw";
    const intro = rgbw
      ? `<p>Jedno światło RGBW w HA. Kanały mają stałe przypisanie:</p><div class="rgbw-channels">${["R · czerwony", "G · zielony", "B · niebieski", "W · biały"].map((name, i) => `<span class="rgbw-channel rgbw-${i}"><b>${i + 1}</b> ${name}</span>`).join("")}</div>`
      : "<p>Wybierz funkcję napędu i udostępnij potrzebne kanały. Lamele włącz tylko dla żaluzji. Te ustawienia dotyczą encji HA; nie programują modułu.</p>";
    if (!rows.length)
      return (
        intro +
        '<p class="conversion-notice">Wyjścia mają niestandardowe lub współdzielone mapowanie. Ich opisy możesz zmieniać w dodatkowych funkcjach poniżej.</p>'
      );
    return `<section class="specialized-editor">${intro}<div class="table-scroll"><table class="specialized-table ${rgbw ? "rgbw-table" : "motor-table"}"><thead><tr>${this._selectionHeading(rows, rgbw ? "Zaznacz światło RGBW" : "Zaznacz wszystkie napędy", "primary")}<th>${rgbw ? "Kanały" : "Napęd"}</th>${rgbw ? "" : "<th>Funkcja w HA</th>"}<th>Nazwa</th>${rgbw ? "" : "<th>Klasa urządzenia</th><th>Lamele</th>"}<th>Obszar</th><th class="exposure-cell" scope="col">${this._exposureHeading()}</th></tr></thead><tbody>${rows.map((r) => `<tr data-resource-key="${esc(r.key)}" class="${this._selected.has(r.key) ? "selected" : ""}">${this._selectionCell(r, rgbw ? "światło RGBW" : `napęd ${r.number}`)}${this._numberCell(rgbw ? [1, 2, 3, 4] : [r.number], rgbw ? "R / G / B / W" : `Para wyjść ${2 * r.number - 1} / ${2 * r.number}`)}${rgbw ? "" : `<td class="role-cell"><select aria-label="Funkcja napędu ${r.number}" data-row="${esc(r.key)}" data-field="role"><option value="cover" ${r.role === "cover" ? "selected" : ""}>Roleta / brama</option><option value="valve" ${r.role === "valve" ? "selected" : ""}>Zawór</option></select></td>`}<td class="name-cell"><div class="entity-name">${this._entityIcon(r)}<div class="entity-name-copy"><input aria-label="Nazwa ${rgbw ? "światła RGBW" : `napędu ${r.number}`}" data-row="${esc(r.key)}" data-field="name" value="${esc(r.name)}">${this._entityIdHint(r, "rows")}</div>${this._gestureButton(r)}</div></td>${rgbw ? "" : `<td class="class-cell">${r.role === "cover" ? this._classSelect(r.deviceClass || "", "cover", `data-row="${esc(r.key)}" data-field="deviceClass"`, `Klasa napędu ${r.number}`) : "—"}</td><td class="tilt-cell">${r.role === "cover" ? `<label class="toggle"><input type="checkbox" aria-label="Lamele napędu ${r.number}" data-row="${esc(r.key)}" data-field="tilt" ${r.tilt ? "checked" : ""}><span>${r.tilt ? "Tak" : "Nie"}</span></label>` : "Nie dotyczy"}</td>`}<td class="area-cell">${this._areaSelect(r.area, `data-row="${esc(r.key)}" data-field="area"`, `Obszar ${rgbw ? "światła RGBW" : `napędu ${r.number}`}`)}</td><td class="exposure-cell">${this._exposure(r, `data-row="${esc(r.key)}" data-field="enabled"`, `Udostępnij ${rgbw ? "światło RGBW" : `napęd ${r.number}`}`)}</td></tr>`).join("")}</tbody></table></div>${this._entityLegend()}${m.kind === "motors" ? '<p class="conversion-notice">Zmiana roleta ↔ zawór oznacza inną domenę encji. Automatyzacje mogą wymagać aktualizacji.</p>' : ""}</section>`;
  }
  _serverRows() {
    const m = this._module;
    return serverSections(m)
      .map(
        (section) =>
          `<details class="server-section" data-server-section="${section.key}" data-server-module="${m.key}" ${section.rows.some((r) => r.enabled) ? "open" : ""}><summary>${section.title}<span>${section.rows.filter((r) => r.enabled).length} / ${section.rows.length}</span></summary>${section.description ? `<p>${section.description}</p>` : ""}${this._rows(false, section)}</details>`,
      )
      .join("");
  }
  _inputModeSelect(row) {
    if (
      !this._payload.input_events_supported ||
      !row.inputBinding ||
      row.touchKind
    )
      return null;
    return `<select aria-label="Typ wejścia ${formatChannelNumbers(row.channel?.numbers)}" data-row="${esc(row.key)}" data-field="inputMode">${Object.entries(
      inputModes,
    )
      .map(
        ([mode, label]) =>
          `<option value="${mode}" ${row.inputMode === mode ? "selected" : ""} ${inputModeAllowed(this._module, row, mode) ? "" : "disabled"}>${label}</option>`,
      )
      .join("")}</select>`;
  }
  _rows(extra = false, group = null) {
    const m = this._module;
    if (
      !extra &&
      !group &&
      [10, 34, 38].includes(m.model) &&
      m.kind === "generic"
    )
      return this._serverRows();
    if (!extra && m.kind === "touch") return this._touchRows();
    if (!extra && ["rgbw", "motors"].includes(m.kind))
      return this._specialRows();
    const rows =
      group?.rows ||
      m.rows.filter((r) => (r.section === "functions") === extra);
    if (!rows.length) return "";
    const outputs = !extra && m.kind === "outputs",
      zones = !extra && m.kind === "zones",
      generic = !outputs && !zones,
      telemetry = Boolean(
        group && group.key !== "other" && [34, 38].includes(m.model),
      ),
      showKind = generic && !telemetry;
    const classes = rows.some((r) =>
      ["sensor", "binary_sensor", "cover"].includes(r.entityDomain),
    );
    const heading =
      group?.heading ||
      (rows.every((r) => r.channel?.kind === "input") ? "Wejście" : null) ||
      (zones ? "Strefa" : outputs ? "Wyjście" : m.satel ? "Wejście" : "Numer");
    const number = (r) =>
      group && r.channel?.numbers?.length
        ? formatChannelNumbers(r.channel.numbers)
        : r.number;
    const actionLabel = (r) =>
      `${group?.actionLabel || (zones ? "strefę" : outputs ? "wyjście" : "funkcję")} ${number(r)}`;
    const nameLabel = (r) =>
      `${group?.nameLabel || (zones ? "strefy" : outputs ? "wyjścia" : "funkcji")} ${number(r)}`;
    const selectionScope = group
      ? `server-${group.key}`
      : extra
        ? "functions"
        : "primary";
    return `<div class="table-scroll"><table ${group ? `aria-label="${esc(group.title)}"` : ""} class="resource-table ${telemetry ? "telemetry-table" : ""} ${outputs ? "output-table" : ""} ${classes ? "sensor-table" : ""} ${m.satel ? "satel-inputs" : ""}"><thead><tr>${this._selectionHeading(rows, group ? `Zaznacz wszystkie: ${group.title}` : extra ? "Zaznacz wszystkie dodatkowe funkcje" : "Zaznacz wszystkie funkcje", selectionScope)}<th class="channel-number" scope="col">${heading}</th>${showKind ? `<th>${group ? "Typ w HA" : "Funkcja"}</th>` : ""}${outputs ? "<th>Funkcja w HA</th>" : ""}<th>Nazwa</th>${classes ? "<th>Klasa urządzenia</th>" : ""}<th>Obszar</th><th class="exposure-cell" scope="col">${this._exposureHeading()}</th></tr></thead><tbody>${rows.map((r) => `<tr data-resource-key="${esc(r.key)}" class="${this._selected.has(r.key) ? "selected" : ""}">${this._selectionCell(r, actionLabel(r))}${this._numberCell(r.channel?.numbers, r.channel?.bindings.join(", ") || r.channel?.label, "input-number")}${showKind ? `<td class="kind-cell">${this._inputModeSelect(r) || esc(r.sourceKind === "texts" ? "Sensor tekstowy" : group ? (r.entityDomain === "binary_sensor" ? "Czujnik binarny" : roleNames[r.role] || r.role) : `${r.channel?.label || "Funkcja"} · ${r.role}`)}</td>` : ""}${outputs ? `<td class="role-cell"><select id="role-${esc(r.key)}" aria-label="Funkcja wyjścia ${r.number}" data-row="${esc(r.key)}" data-field="role" ${r.locked ? 'disabled title="Niestandardowe mapowanie pozostaje zachowane"' : ""}>${(r.role === "custom" ? ["custom"] : m.model === 4 ? ["light", "switch", "binary_sensor"] : ["dimmable_light", "light", "binary_sensor"]).map((role) => `<option value="${role}" ${role === r.role ? "selected" : ""}>${roleNames[role]}</option>`).join("")}</select></td>` : ""}<td class="name-cell"><div class="entity-name">${this._entityIcon(r, outputs ? "light" : undefined)}<div class="entity-name-copy"><input id="name-${esc(r.key)}" aria-label="Nazwa ${nameLabel(r)}" data-row="${esc(r.key)}" data-field="name" value="${esc(r.name)}" placeholder="np. Lampa nad stołem">${this._entityIdHint(r, "rows")}</div>${this._motionButton(r)}${this._gestureButton(r)}${this._zoneButton(r)}</div></td>${classes ? `<td class="class-cell">${this._classCell(r, `id="class-${esc(r.key)}" data-row="${esc(r.key)}" data-field="deviceClass"`, `Klasa urządzenia ${group ? nameLabel(r) : `funkcji ${r.number}`}`)}</td>` : ""}<td class="area-cell">${this._areaSelect(r.area, `id="area-${esc(r.key)}" data-row="${esc(r.key)}" data-field="area"`, `Obszar ${group ? nameLabel(r) : `funkcji ${r.number}`}`)}</td><td class="exposure-cell">${this._exposure(r, `id="enabled-${esc(r.key)}" data-row="${esc(r.key)}" data-field="enabled"`, `Udostępnij ${actionLabel(r)}`)}</td></tr>`).join("")}</tbody></table></div>${this._entityLegend()}${rows.some((r) => r.inputMode && r.inputMode !== r.sourceInputMode) ? '<p class="conversion-notice">Zmiana czujnik ↔ zdarzenia tworzy encję w innej domenie HA. Sprawdź odwołania w automatyzacjach.</p>' : ""}`;
  }
  _additionalFunctions() {
    if (!this._module.rows.some((r) => r.section === "functions")) return "";
    const inputsOnly = this._module.rows
      .filter((r) => r.section === "functions")
      .every((r) => r.channel?.kind === "input");
    return `<section class="additional-functions"><div class="section-heading"><h2>${inputsOnly ? "Wejścia" : "Dodatkowe funkcje modułu"}</h2></div>${this._rows(true)}</section>`;
  }
  _groups() {
    const m = this._module;
    if (!canGroup(m) && !m.groups.length) return "";
    return `<section class="groups"><div class="section-heading"><div><h2>Grupy świateł</h2><p>Osobne światła pozostają dostępne.</p></div>${canGroup(m) ? `<button class="text" data-action="group-hint">${icon("plus")}Dodaj grupę</button>` : ""}</div>${
      m.groups.length
        ? m.groups
            .map(
              (g) =>
                `<article class="group-row"><div class="group-name">${this._entityIcon(g, "light")}<div class="entity-name-copy"><input id="group-name-${esc(g.key)}" aria-label="Nazwa grupy ${esc(g.name)}" data-group="${esc(g.key)}" data-field="name" value="${esc(g.name)}">${this._entityIdHint(g, "groups")}</div></div><div class="group-members">${g.members
                  .map((k) => m.rows.find((r) => r.key === k))
                  .filter(Boolean)
                  .map(
                    (r) =>
                      `<span><span class="channel-value">${formatChannelNumbers(r.channel?.numbers)}</span> · ${esc(r.name || "Światło")}</span>`,
                  )
                  .join(
                    "",
                  )}${g.locked ? "<span>Mapowanie niestandardowe</span>" : ""}<button class="text" data-action="group-members" data-key="${esc(g.key)}" ${g.locked ? "disabled" : ""}>Zmień światła</button></div><div class="group-settings">${this._areaSelect(g.area, `data-group="${esc(g.key)}" data-field="area"`, `Obszar grupy ${g.name}`)}${this._exposure(g, `data-group="${esc(g.key)}" data-field="enabled"`, `Udostępnij grupę ${g.name}`, true)}</div></article>`,
            )
            .join("")
        : '<div class="group-empty">Zaznacz światła w tabeli i wybierz <strong>Utwórz grupę</strong>.</div>'
    }${m.groups.length ? this._entityLegend() : ""}</section>`;
  }
  _flags() {
    const flags = this._module.flags || [];
    const classes = flags.some((f) => f.role === "binary_sensor");
    return `<section class="flags" aria-label="Flagi binarne"><div class="section-heading"><div><h2>Flagi binarne${flags.length ? ` · ${flags.length}` : ""}</h2><p>Czujnik odczytuje stan. Przełącznik pozwala również zmieniać flagę.</p></div><button class="text" data-action="flag-add">${icon("plus")}Dodaj flagę</button></div>${this._batch("flags")}${
      flags.length
        ? `<div class="table-scroll"><table data-selection-location="flags"><thead><tr>${this._selectionHeading(
            selectionEntries(this._module).filter(
              (e) => e.collection === "flags",
            ),
            "Zaznacz wszystkie flagi",
            "flags",
          )}<th>Flaga</th><th>Typ w HA</th><th>Nazwa</th>${classes ? "<th>Klasa urządzenia</th>" : ""}<th>Obszar</th><th class="exposure-cell" scope="col">${this._exposureHeading()}</th><th><span class="visually-hidden">Usuń nową flagę</span></th></tr></thead><tbody>${flags.map((flag) => `<tr data-flag-key="${esc(flag.key)}" class="${this._selected.has(selectionKey("flags", flag.key)) ? "selected" : ""}">${this._selectionCell(flag, `flagę ${flag.number} (${flag.role === "switch" ? "przełącznik" : "czujnik"})`, selectionKey("flags", flag.key))}<td class="number channel-number flag-number">${flag.nativeId ? `<span class="channel-value">${Number.isFinite(flag.number) ? flag.number : "—"}</span>` : `<input class="channel-value" id="flag-number-${esc(flag.key)}" type="number" min="1" max="${MAX_BINARY_FLAGS}" step="1" aria-label="Numer flagi ${esc(flag.number)}" data-flag="${esc(flag.key)}" data-field="number" value="${Number.isFinite(flag.number) ? flag.number : ""}">`}</td><td class="role-cell"><select id="flag-role-${esc(flag.key)}" aria-label="Typ flagi ${esc(flag.number)}" data-flag="${esc(flag.key)}" data-field="role" ${flag.locked ? 'disabled title="Zachowano niestandardowe mapowanie"' : ""}>${["binary_sensor", "switch"].map((role) => `<option value="${role}" ${role === flag.role ? "selected" : ""}>${roleNames[role]}</option>`).join("")}</select></td><td class="name-cell"><div class="entity-name">${this._entityIcon(flag)}<div class="entity-name-copy"><input id="flag-name-${esc(flag.key)}" aria-label="Nazwa flagi ${esc(flag.number)}" data-flag="${esc(flag.key)}" data-field="name" value="${esc(flag.name)}" placeholder="np. Tryb nocny">${this._entityIdHint(flag, "flags")}</div></div></td>${classes ? `<td class="class-cell">${flag.role === "binary_sensor" ? this._classSelect(flag.deviceClass || "", "binary_sensor", `id="flag-class-${esc(flag.key)}" data-flag="${esc(flag.key)}" data-field="deviceClass"`, `Klasa urządzenia flagi ${flag.number}`) : "—"}</td>` : ""}<td class="area-cell">${this._areaSelect(flag.area, `id="flag-area-${esc(flag.key)}" data-flag="${esc(flag.key)}" data-field="area"`, `Obszar flagi ${flag.number}`)}</td><td class="exposure-cell">${this._exposure(flag, `id="flag-enabled-${esc(flag.key)}" data-flag="${esc(flag.key)}" data-field="enabled"`, `Udostępnij flagę ${flag.number}`)}</td><td>${!flag.nativeId ? `<button class="icon-button" data-action="flag-remove" data-key="${esc(flag.key)}" aria-label="Usuń nową flagę ${esc(flag.number)}">${icon("trash-can-outline")}</button>` : ""}</td></tr>`).join("")}</tbody></table></div>${this._entityLegend()}`
        : '<div class="group-empty">Dodaj tylko te flagi, których potrzebujesz w Home Assistant.</div>'
    }<p class="flag-help">Zakres edytora: 1–${MAX_BINARY_FLAGS}. Dostępność flag zależy od modułu i jego konfiguracji.</p>${flags.some((f) => f.nativeId && f.role !== f.sourceRole) ? '<p class="flag-domain-change">Zmiana typu istniejącej flagi oznacza inną encję w HA. Automatyzacje mogą wymagać aktualizacji.</p>' : ""}</section>`;
  }
  async _previewConfiguration() {
    validateProject(this._project, this._payload.device_classes);
    const signature = JSON.stringify(this._project);
    const entry = this._payload.entries.find(
      (e) => e.entry_id === this._entryId,
    );
    this._validating = true;
    this._error = "";
    this._render();
    try {
      const report = await this._hass.callWS({
        type: "ampio/panel/compile",
        entry_id: this._entryId,
        base_revision: entry.source_revision,
        project: JSON.parse(signature),
      });
      if (
        this._entryId !== entry.entry_id ||
        JSON.stringify(this._project) !== signature
      )
        throw new Error(
          "Projekt zmienił się podczas sprawdzania. Sprawdź konfigurację ponownie.",
        );
      this._conversion = report;
      this._conversionSignature = signature;
      this._conversionOpen = true;
    } finally {
      this._validating = false;
    }
  }
  async _downloadConfiguration() {
    const entryId = this._entryId;
    this._validating = true;
    this._fileError = "";
    this._render();
    try {
      const report = await this._hass.callWS({
        type: "ampio/panel/export",
        entry_id: entryId,
      });
      if (entryId !== this._entryId) return;
      this._downloadFile(
        report.yaml,
        "application/yaml",
        `ampio-kopia-${new Date().toISOString().slice(0, 10)}.yaml`,
      );
    } catch (error) {
      this._fileError = error.message || "Nie udało się pobrać konfiguracji.";
    } finally {
      this._validating = false;
      this._render();
    }
  }
  async _importFile(file) {
    const entry = this._payload.entries.find(
      (e) => e.entry_id === this._entryId,
    );
    const signature = JSON.stringify(this._project);
    this._validating = true;
    this._fileError = "";
    this._render();
    try {
      if (file.size > 2_000_000) throw new Error("Plik przekracza limit 2 MB.");
      const report = await this._hass.callWS({
        type: "ampio/panel/import_preview",
        entry_id: entry.entry_id,
        base_revision: entry.source_revision,
        yaml: await file.text(),
      });
      if (
        this._entryId !== entry.entry_id ||
        JSON.stringify(this._project) !== signature
      )
        throw new Error("Projekt zmienił się. Wczytaj plik ponownie.");
      this._conversion = report;
      this._conversionSignature = signature;
      this._importFilename = file.name;
      this._filesOpen = false;
      this._conversionOpen = true;
    } catch (error) {
      this._fileError = error.message || "Nie udało się wczytać pliku.";
    } finally {
      this._validating = false;
      this._render();
    }
  }
  _filesDialog() {
    if (!this._filesOpen) return "";
    return `<dialog class="config-dialog files-dialog" aria-labelledby="files-title"><div class="dialog-heading"><h2 id="files-title">Kopia i przywracanie z pliku</h2><button class="icon-button" data-action="files-close" aria-label="Zamknij pliki konfiguracji" ${this._validating ? "disabled" : ""}>${icon("close")}</button></div><section class="file-section"><h3>Pobierz kopię konfiguracji HA</h3><p>Pełny plik YAML aktualnie zapisany w HA. Nie zawiera zmian ze szkicu przeglądarki ani ustawień połączenia MQTT/TCP.</p><button class="text" data-action="download-current" ${this._validating ? "disabled" : ""}>${icon("download")}Pobierz konfigurację HA</button></section><section class="file-section"><h3>Przywróć lub przenieś konfigurację</h3><p>Wybierz pełną konfigurację aioampio YAML (do 2 MB). Najpierw zobaczysz zmiany. Plik zastąpi konfigurację modułów dopiero po osobnym potwierdzeniu; ustawienia połączenia pozostaną zachowane.</p><label class="file-picker">Plik konfiguracji YAML<input type="file" accept=".yaml,.yml,application/yaml,text/yaml" data-import-file ${this._validating ? "disabled" : ""}></label><p class="conversion-notice">Projekt JSON jest kopią szkicu przeglądarki — wybierz plik YAML.</p></section><p class="conversion-notice">Kopia obejmuje definicje modułów i funkcji. Nie jest to pełna kopia HA ani rejestru encji. W nowej instalacji entity_id mogą otrzymać inne nazwy lub sufiksy.</p>${this._fileError ? `<p role="alert">${esc(this._fileError)}</p>` : ""}<p role="status">${this._validating ? "Sprawdzanie pliku lub pobieranie kopii…" : "Wczytanie i pobranie pliku nie zmienia HA."}</p><div class="dialog-actions"><button class="text" data-action="files-close" ${this._validating ? "disabled" : ""}>Zamknij</button></div></dialog>`;
  }
  async _openHistory() {
    const entryId = this._entryId;
    this._historyOpen = true;
    this._filesOpen = false;
    this._discoveryOpen = false;
    this._conversionOpen = false;
    this._historyError = "";
    this._historyLoading = true;
    this._render();
    try {
      const history = await this._hass.callWS({
        type: "ampio/panel/history",
        entry_id: entryId,
      });
      if (entryId !== this._entryId) return;
      this._history = history;
    } catch (error) {
      if (entryId === this._entryId)
        this._historyError =
          error.message || "Nie udało się odczytać historii.";
    } finally {
      this._historyLoading = false;
      this._render();
    }
  }
  _historyDialog() {
    if (!this._historyOpen) return "";
    const labels = {
      apply: "Zapis panelu",
      import: "Import YAML",
      restore: "Przywrócenie poprzedniej",
      restore_history: "Przywrócenie z historii",
    };
    return `<dialog class="config-dialog history-dialog" aria-labelledby="history-title"><div class="dialog-heading"><h2 id="history-title">Historia konfiguracji</h2><button class="icon-button" data-action="history-close" aria-label="Zamknij historię">${icon("close")}</button></div><p>Wybierz wersję, aby porównać ją z aktualną konfiguracją HA. Sam podgląd niczego nie zmienia.</p><p class="conversion-notice">Wersje pochodzą z maksymalnie pięciu zachowanych operacji zapisu. Identyczne konfiguracje są pokazane raz. Starsze kopie możesz zachować w pliku YAML.</p>${this._historyLoading ? '<p role="status">Wczytywanie historii…</p>' : ""}${this._historyError ? `<p role="alert">${esc(this._historyError)}</p>` : ""}${this._history?.busy ? '<p role="status">Trwa zapis konfiguracji. Odśwież historię po jego zakończeniu.</p>' : ""}${!this._historyLoading && !this._historyError && !this._history?.versions.length ? '<p class="history-empty">Nie ma jeszcze zapisanych wersji. Pierwszy zapis z panelu utworzy kopię bieżącej konfiguracji.</p>' : ""}<ol class="history-versions">${(this._history?.versions || []).map((v) => `<li><div><strong>${esc(new Date(v.time).toLocaleString("pl"))}</strong><small>${v.kind === "backup" ? "Kopia przed zapisem" : labels[v.operation] || "Zapis konfiguracji"} · ${v.modules} modułów · ${v.entities} encji</small>${v.current ? '<span class="discovery-badge">Aktualna konfiguracja HA</span>' : ""}</div><button class="text" data-action="history-preview" data-version="${esc(v.version_id)}" aria-label="Porównaj wersję ${esc(v.version_id.slice(0, 8))}" ${this._historyLoading || this._validating || this._history?.busy ? "disabled" : ""}>Porównaj z HA</button></li>`).join("")}</ol><div class="dialog-actions"><button class="text" data-action="history-refresh" ${this._historyLoading ? "disabled" : ""}>Odśwież historię</button><button class="text" data-action="history-close">Zamknij</button></div></dialog>`;
  }
  async _restorePreview(versionId = null) {
    const entry = this._payload.entries.find(
      (e) => e.entry_id === this._entryId,
    );
    const signature = JSON.stringify(this._project);
    this._validating = true;
    this._historyError = "";
    this._error = "";
    this._render();
    try {
      const report = await this._hass.callWS({
        type: "ampio/panel/restore_preview",
        entry_id: entry.entry_id,
        base_revision: entry.source_revision,
        ...(versionId ? { version_id: versionId } : {}),
      });
      if (
        this._entryId !== entry.entry_id ||
        JSON.stringify(this._project) !== signature
      )
        throw new Error("Projekt zmienił się. Sprawdź konfigurację ponownie.");
      this._conversion = report;
      this._conversionSignature = signature;
      this._historyOpen = false;
      this._conversionOpen = true;
    } catch (error) {
      if (!versionId) throw error;
      this._historyError =
        error.message || "Ta wersja nie jest już dostępna. Odśwież historię.";
    } finally {
      this._validating = false;
    }
  }
  async _applyConfiguration() {
    if (JSON.stringify(this._project) !== this._conversionSignature)
      throw new Error("Projekt zmienił się. Sprawdź konfigurację ponownie.");
    if (!this.shadowRoot.querySelector("[data-confirm-apply]")?.checked) return;
    const entryId = this._entryId;
    const moduleKey = this._moduleKey;
    const draft = clone(this._project);
    // Store the recovery draft before changing HA; storage failure aborts the save.
    localStorage.setItem(
      `ampio-panel:before-apply:${entryId}`,
      JSON.stringify(draft),
    );
    this._applying = true;
    this._error = "";
    this._render();
    try {
      const result = await this._hass.callWS({
        type: "ampio/panel/apply",
        entry_id: entryId,
        review_token: this._conversion.review_token,
      });
      this._conversionOpen = false;
      this._payload = await this._hass.callWS({
        type: "ampio/panel/bootstrap",
      });
      this._entryId = entryId;
      const entry = this._payload.entries.find((e) => e.entry_id === entryId);
      const key = `ampio-panel:v1:${entryId}:${entry.configuration_hash}`;
      saveProject(
        localStorage,
        key,
        discoverySource(entry.configuration, entry.discovery),
        this._payload.device_classes,
      );
      this._openEntry(moduleKey);
      this._notice =
        result.status === "unchanged"
          ? "Konfiguracja HA jest już aktualna."
          : "Konfiguracja zapisana w HA. Zachowano kopię poprzedniej wersji. Integracja została przeładowana.";
    } catch (error) {
      this._conversionOpen = false;
      this._error =
        error.message ||
        "Nie udało się potwierdzić zapisu. Odśwież panel i sprawdź stan konfiguracji przed ponowieniem.";
    } finally {
      this._applying = false;
    }
  }
  _applyControls(changes) {
    if (!this._conversion.review_token || !changes.length) return "";
    return `<div class="apply-confirmation"><p>Zapis przeładuje integrację Ampio i utworzy kopię poprzedniej konfiguracji. Zmiana typu encji może wymagać poprawienia automatyzacji. Szkic sprzed zapisu pozostanie dostępny do pobrania. Włączenie urządzenia wirtualnego uruchomi publikowanie na CAN oraz zaznaczone kanały sterowania.</p><label><input type="checkbox" data-confirm-apply ${this._applying ? "checked disabled" : ""}> Potwierdzam zastosowanie tych zmian w HA</label></div>`;
  }
  _scheduleDiscovery() {
    clearTimeout(this._discoveryTimer);
    if (this._discovery?.state !== "running" || !this.isConnected) return;
    this._discoveryTimer = setTimeout(
      () =>
        this._discoveryAction("status").catch((error) => {
          this._error =
            error.message ||
            "Nie udało się odczytać postępu. Otwórz wyszukiwanie ponownie.";
          this._render();
        }),
      1000,
    );
  }
  async _discoveryAction(action) {
    const entryId = this._entryId;
    const result = await this._hass.callWS({
      type: "ampio/panel/discovery",
      entry_id: entryId,
      action,
    });
    if (entryId !== this._entryId) return;
    const wasRunning = this._discovery?.state === "running";
    this._discovery = result;
    const entry = this._payload.entries.find((e) => e.entry_id === entryId);
    entry.discovery = result;
    if (wasRunning && result.state === "complete") {
      // Keep user edits. New proposals can be used after reopening their module.
      this._notice =
        "Wyszukiwanie zakończone. Sprawdź nowe moduły i różnice względem konfiguracji HA.";
    }
    if (this._discoveryOpen || result.state !== "running") this._render();
    this._scheduleDiscovery();
  }
  _discoveryDialog() {
    if (!this._discoveryOpen) return "";
    const d = this._discovery || { modules: [], state: "idle" };
    const running = d.state === "running";
    const rows = discoveryRows(d, this._showConfiguredDiscovery);
    return `<dialog class="config-dialog discovery-dialog" aria-labelledby="discovery-title"><div class="dialog-heading"><h2 id="discovery-title">Wyszukaj moduły Ampio</h2><button class="icon-button" data-action="discovery-close" aria-label="Zamknij wyszukiwanie">${icon("close")}</button></div><p>Odczyt identyfikacji i kanałów. Wyszukiwanie nie zmienia konfiguracji HA ani ustawień modułów.</p>${!d.available ? '<p role="alert">W tym środowisku brakuje pakietu ampio-discovery. Funkcja wymaga lokalnej zależności eksperymentalnej.</p>' : ""}<div class="discovery-toolbar"><button class="primary" data-action="discovery-start" ${running || !d.available ? "disabled" : ""}>${icon("radar")}${d.scanned_at ? "Wyszukaj ponownie" : "Rozpocznij wyszukiwanie"}</button>${running ? '<button class="text" data-action="discovery-cancel">Zatrzymaj wyszukiwanie</button>' : ""}<button class="text" data-action="discovery-filter">${this._showConfiguredDiscovery ? "Pokaż nowe i różnice" : "Pokaż wszystkie"}</button></div><p role="status">${esc(d.progress || (d.scanned_at ? "Wyniki ostatniego odczytu" : "Wyszukiwanie uruchamiasz ręcznie."))}</p>${d.error ? `<p role="alert">${esc(d.error)}</p>` : ""}${d.scanned_at ? `<p class="conversion-notice">Ostatni odczyt: ${esc(new Date(d.scanned_at).toLocaleString("pl"))} · Znaleziono: ${d.modules.length} · Poza konfiguracją: ${d.new_count} · Z różnicami: ${d.changed_count ?? 0}</p>` : ""}${d.state === "complete" && !rows.length ? `<p>${d.modules.length ? "Brak nowych modułów i różnic nazw względem konfiguracji HA." : "Brak odpowiedzi na zapytania discovery. Nie usunięto żadnego skonfigurowanego modułu."}</p>` : ""}<div class="discovered-modules">${rows
      .map((c) => {
        const staged = this._project.modules.some(
          (m) => m.key === (c.can_id ?? -1).toString(16).padStart(8, "0"),
        );
        return `<article class="discovered-module"><div><strong>${esc(c.name)}</strong><small>${esc(c.model_name || `Model ${c.model}`)} · PCB ${c.pcb} · ${c.can_id === null ? "Nieodczytany adres CAN" : `CAN ${formatCanId(c.can_id.toString(16))}`}</small>${c.counts ? `<small>Odczyt kanałów: wejścia ${c.counts.binary_inputs ?? "—"} · wyjścia binarne ${c.counts.binary_outputs ?? "—"} · analogowe ${c.counts.analog_outputs ?? "—"} · flagi ${c.counts.flags ?? "—"}</small>` : ""}${c.factory_id !== c.can_id ? `<small>ID fabryczne: ${formatCanId(c.factory_id.toString(16))}</small>` : ""}${this._discoveryDifferences(c, running)}${c.notes?.length ? `<p>${c.notes.map(esc).join(" · ")}</p>` : ""}</div><div><span class="discovery-badge">${c.differences?.length ? "Różnica nazwy" : c.configured ? "Już w HA" : staged ? "W szkicu" : "Nowy moduł"}</span>${c.configured ? `<button class="text" data-action="discovery-select" data-key="${esc(c.configured_key)}">Przejdź do modułu</button>` : `<button class="text" data-action="discovery-add" data-key="${esc(c.discovery_id)}" ${staged || !c.configuration || running ? "disabled" : ""}>Dodaj do szkicu</button>`}</div></article>`;
      })
      .join(
        "",
      )}</div>${(d.warnings || []).map((w) => `<p class="conversion-notice">${esc(w)}</p>`).join("")}<div class="dialog-actions"><button class="text" data-action="discovery-close">Zamknij</button></div></dialog>`;
  }
  _discoveryDifferences(candidate, running) {
    const difference = candidate.differences?.find((d) => d.field === "name");
    if (!difference) return "";
    const name = this._project.modules.find(
      (m) => m.key === candidate.configured_key,
    )?.name;
    const choice = (source, label, sourceIcon, description) => {
      const selected = name === difference[source];
      return `<dt title="${description}">${sourceIcon}<span>${label}</span></dt><dd><span>${esc(difference[source])}</span>${candidate.can_use_name ? `<button class="text" data-action="discovery-use-name" data-key="${esc(candidate.discovery_id)}" data-source="${source}" aria-label="${selected ? "W szkicu" : "Użyj w szkicu"}: ${label} — ${esc(difference[source])}" aria-pressed="${selected}" ${running || selected ? "disabled" : ""}>${selected ? `${icon("check")}W szkicu` : "Użyj w szkicu"}</button>` : ""}</dd>`;
    };
    return `<div class="discovery-difference" tabindex="-1" role="group" aria-label="Wybór nazwy modułu ${esc(candidate.name)}"><dl>${choice("configured", "HA", icon("home-assistant"), "Nazwa w aktualnej konfiguracji Home Assistant")}${choice("discovered", "Ampio", '<img src="/ampio-panel-brand/icon.png" srcset="/ampio-panel-brand/icon@2x.png 2x" alt="" aria-hidden="true" width="18" height="18">', "Nazwa odczytana z modułu Ampio")}</dl>${name !== difference.configured && name !== difference.discovered ? `<p>W szkicu: ${esc(name)}</p>` : ""}</div>`;
  }
  _scheduleConnection(attempt = 0) {
    clearTimeout(this._connectionTimer);
    const entry = this._payload?.entries.find(
      (e) => e.entry_id === this._entryId,
    );
    if (
      !this.isConnected ||
      !entry ||
      entry.connected ||
      this._project.modules.length ||
      attempt >= 20
    )
      return;
    this._connectionTimer = setTimeout(async () => {
      try {
        await this._refreshConnection();
      } catch {
        /* Retry a transient websocket disconnect. */
      }
      this._scheduleConnection(attempt + 1);
    }, 1500);
  }
  async _refreshConnection() {
    const id = this._entryId;
    const result = await this._hass.callWS({ type: "ampio/panel/bootstrap" });
    if (!this.isConnected || id !== this._entryId) return;
    const current = this._payload.entries.find((e) => e.entry_id === id);
    const updated = result.entries.find((e) => e.entry_id === id);
    if (!updated) return;
    const changed =
      current.connected !== updated.connected ||
      current.state !== updated.state;
    const sourcesChanged =
      JSON.stringify(this._payload.virtual_sources) !==
      JSON.stringify(result.virtual_sources);
    const virtualChanged =
      JSON.stringify(current.virtual_status) !==
      JSON.stringify(updated.virtual_status);
    current.connected = updated.connected;
    current.state = updated.state;
    current.virtual_status = updated.virtual_status;
    this._payload.virtual_sources = result.virtual_sources;
    this._payload.virtual_devices_supported = result.virtual_devices_supported;
    if (
      changed ||
      (this._moduleKey === "virtual-devices" &&
        (virtualChanged || sourcesChanged))
    )
      this._render();
  }
  _emptyState() {
    const entry = this._payload.entries.find(
      (e) => e.entry_id === this._entryId,
    );
    const ready = entry.connected && this._discovery?.available;
    return `<section class="setup-welcome" aria-labelledby="setup-title">${icon("chip")}<h2 id="setup-title">Dodaj pierwsze moduły Ampio</h2><p>Nie potrzebujesz pliku YAML. Wyszukaj moduły i wybierz, które funkcje mają pojawić się w Home Assistant.</p><ol><li><strong>Wyszukaj moduły</strong><span>Odczytaj nazwy i możliwości urządzeń z instalacji.</span></li><li><strong>Przygotuj konfigurację</strong><span>Dodaj wybrane moduły do szkicu, nadaj nazwy i włącz potrzebne funkcje.</span></li><li><strong>Sprawdź i zastosuj</strong><span>Przejrzyj zmiany i zapisz konfigurację w HA. Powstanie kopia do przywrócenia.</span></li></ol><p class="setup-connection" role="status">${entry.connected ? "Połączenie z Ampio jest gotowe." : "Połączenie z Ampio nie jest jeszcze gotowe. Poczekaj na uruchomienie integracji lub sprawdź jej ustawienia."}</p>${!this._discovery?.available ? '<p role="alert">Wyszukiwanie wymaga pakietu ampio-discovery w testowym HA.</p>' : ""}<div class="discovery-toolbar"><button class="primary" data-action="discovery-open" ${ready ? "" : "disabled"}>${icon("radar")}Wyszukaj pierwsze moduły</button>${!entry.connected ? '<button class="text" data-action="refresh-connection">Sprawdź połączenie</button>' : ""}</div></section>`;
  }
  _locationReview() {
    const notes = this._conversion?.locations || [];
    if (!notes.length) return "";
    const labels = {
      name: "Nazwa",
      floor: "Piętro",
      level: "Poziom",
      icon: "Ikona",
    };
    const value = (field, text) =>
      field === "icon" && text
        ? `<ha-icon icon="${esc(text)}" aria-hidden="true"></ha-icon><span class="visually-hidden">${esc(text)}</span>`
        : esc(text ?? "Brak");
    return `<section class="location-review" aria-label="Piętra i obszary"><h3>Piętra i obszary</h3><p>Przy pierwszym imporcie uzupełnimy brakujące przypisania pięter. Późniejsze zmiany w HA zostaną zachowane. Usunięte lokalizacje nie będą odtwarzane automatycznie.</p><ul>${notes.map((note) => `<li class="${note.blocking ? "location-missing" : ""}"><strong>${note.kind === "floor" ? "Piętro" : "Obszar"}: ${esc(note.name)}</strong>${note.fields.includes("create") ? "<span>Brak w HA — zostanie utworzone po zastosowaniu konfiguracji.</span>" : note.fields.includes("deleted") ? `<span>${note.blocking ? "Usunięto w HA. Przypisz moduł i jego funkcje do istniejącego obszaru, a następnie sprawdź konfigurację ponownie. Przy imporcie popraw przypisania w pliku." : "Usunięto w HA — nie zostanie odtworzone."}</span>` : `<span>${note.fields.map((field) => `${labels[field] || esc(field)}: ${value(field, note.before?.[field])} → ${value(field, note.after?.[field])}`).join(" · ")}</span>`}</li>`).join("")}</ul>${this._conversion.locations_blocked ? '<p role="alert">Zapis jest zablokowany do czasu poprawienia brakujących przypisań obszarów.</p>' : ""}<a href="/config/areas" target="_blank" rel="noopener">Otwórz piętra i obszary w HA</a></section>`;
  }
  _changeFields(change, labels) {
    if (!change.fields?.length) return "";
    const value = (item) =>
      esc(
        typeof item === "object" && item !== null
          ? JSON.stringify(item)
          : (item ?? "Dziedzicz / domyślne"),
      );
    return `<ul>${change.fields.map((field) => `<li>${labels[field.field] || esc(field.field)}: ${change.action === "added" ? value(field.after) : change.action === "removed" ? value(field.before) : `${value(field.before)} → ${value(field.after)}`}</li>`).join("")}</ul>`;
  }
  _conversionDialog() {
    if (!this._conversionOpen || !this._conversion) return "";
    const { summary, changes, yaml } = this._conversion;
    const actions = {
      added: "Dodano",
      removed: "Usunięto",
      changed: "Zmieniono",
    };
    const fields = {
      model: "Model",
      pcb: "PCB",
      sw_version: "Wersja oprogramowania",
      states: "Mapowanie stanu",
      pin: "PIN (ukryty)",
      floors: "Piętra",
      areas: "Obszary",
      floor: "Piętro",
      level: "Poziom",
      icon: "Ikona",
      codecs: "Kodeki",
      outputs: "Wyjścia konfiguracji",
      name: "Nazwa",
      area: "Obszar",
      number: "Numer",
      can_id: "CAN ID",
      enabled: "Publikacja na CAN",
      refresh_seconds: "Odświeżanie (s)",
      entity_id: "Encja źródłowa HA",
      control: "Sterowanie z Ampio",
      kind: "Rodzaj kanału",
      format: "Format",
      value: "Wartość wysyłana",
      receive: "Odbiór w HA",
      send: "Przycisk wysyłania w HA",
      ha_enabled: "Udostępnianie w HA",
      ha_motion_event: "Dodatkowe zdarzenie ruchu",
      device_class: "Klasa urządzenia",
      min_temperature: "Minimum °C",
      max_temperature: "Maksimum °C",
      members: "Skład grupy",
    };
    const kinds = {
      native_events: "Zdarzenie Ampio",
      virtual_devices: "Urządzenie wirtualne",
      virtual_channels: "Kanał wirtualny",
      configuration: "Konfiguracja",
      module: "Moduł",
      lights: "Światło",
      switches: "Przełącznik",
      sensors: "Sensor",
      binary_sensors: "Czujnik binarny",
      climates: "Ogrzewanie",
      covers: "Roleta",
      valves: "Zawór",
      alarm_control_panels: "Strefa alarmowa",
      texts: "Sensor tekstowy",
      touch_buttons: "Przycisk",
      panel_lights: "Podświetlenie",
      panel_buzzers: "Sygnalizator",
      light_groups: "Grupa świateł",
      floor: "Piętro",
      area: "Obszar",
      ha_enabled: "Udostępnianie w HA",
      ha_motion_event: "Dodatkowe zdarzenie ruchu",
    };
    return `<dialog class="config-dialog" aria-labelledby="conversion-title"><div class="dialog-heading"><h2 id="conversion-title">${this._conversion.operation === "restore_history" ? "Przywróć wersję z historii" : this._conversion.operation === "restore" ? "Przywróć poprzednią konfigurację" : this._conversion.operation === "import" ? "Przywróć konfigurację z pliku" : "Podgląd konfiguracji"}</h2><button class="icon-button" data-action="conversion-close" aria-label="Zamknij podgląd konfiguracji">${icon("close")}</button></div>${this._conversion.operation === "import" ? `<p>Plik: <strong>${esc(this._importFilename)}</strong></p><p class="conversion-notice">Plik zastąpi całą konfigurację modułów. Usunięte funkcje przestaną działać w HA; zachowane wpisy rejestru mogą pozostać niedostępne. Ustawienia połączenia zostaną zachowane. Po zapisie możesz wrócić do poprzedniej wersji.</p>` : ""}${this._conversion.operation === "restore_history" ? `<p>${this._conversion.backup_kind === "backup" ? "Kopia przed zapisem" : "Zapisana wersja"}: <strong>${esc(new Date(this._conversion.backup_time).toLocaleString("pl"))}</strong></p><p class="conversion-notice">Przywrócenie zmienia definicje modułów i funkcji. Zachowuje ustawienia połączenia oraz istniejące wpisy rejestru encji. Usunięte funkcje mogą pozostać niedostępne w HA. Przed zapisem powstanie kolejna kopia.</p>` : ""}${this._conversion.locations_blocked ? `<p role="alert">${icon("alert-circle-outline")}Popraw przypisania brakujących obszarów.</p>` : `<p class="conversion-valid">${icon("check-circle-outline")}Konfiguracja jest poprawna.</p>`}<p>${summary.modules} modułów · ${summary.entities} encji w konfiguracji</p><div class="conversion-counts" aria-label="Liczba pozycji na liście zmian" title="Liczba pozycji na liście zmian: moduły, encje, lokalizacje i ustawienia."><span>Dodano: <strong>${summary.added}</strong></span><span>Usunięto: <strong>${summary.removed}</strong></span><span>Zmieniono: <strong>${summary.changed}</strong></span></div>${this._locationReview()}${changes.length ? `<h3>Zmiany względem konfiguracji HA</h3><ol class="conversion-changes">${changes.map((c) => `<li><strong>${actions[c.action]}: ${esc(c.name)}</strong><small>${esc(c.module)}${c.can_id === null ? "" : ` · CAN ${formatCanId(c.can_id.toString(16))}`} · ${kinds[c.kind] || esc(c.kind)}</small>${this._changeFields(c, fields)}</li>`).join("")}</ol>` : '<p class="conversion-no-changes">Brak zmian względem konfiguracji HA.</p>'}<details class="yaml-preview"><summary>Podgląd YAML</summary><textarea readonly spellcheck="false" aria-label="Wygenerowana konfiguracja YAML">${esc(yaml)}</textarea></details><p class="conversion-notice">Pobranie pliku nie zmieni konfiguracji Home Assistant ani urządzeń.</p>${this._applyControls(changes)}<p role="status">${this._applying ? "Zapisywanie i przeładowywanie integracji…" : ""}</p><div class="dialog-actions"><button class="text" data-action="conversion-close" ${this._applying ? "disabled" : ""}>Zamknij</button><button class="text" data-action="download-yaml" ${this._applying ? "disabled" : ""}>${icon("download")}Pobierz YAML</button>${this._conversion.review_token && changes.length ? `<button class="primary" data-action="apply-config" disabled>${this._applying ? "Zapisywanie…" : ["restore", "restore_history", "import"].includes(this._conversion.operation) ? "Przywróć w HA" : "Zastosuj w HA"}</button>` : ""}</div></dialog>`;
  }
  _downloadFile(content, type, filename) {
    const url = URL.createObjectURL(new Blob([content], { type }));
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  _footer() {
    this._changes = changesBetween(this._saved, this._project);
    const dirty = this._changes.length;
    return `<div class="feedback" role="${this._error ? "alert" : "status"}">${esc(this._error || this._notice)}</div><div class="savebar"><div><strong>${dirty ? `${dirty} niezapisanych zmian` : "Brak niezapisanych zmian"}</strong><span>Szkic jest zapisywany w przeglądarce. Aby zmienić HA, wybierz „Sprawdź konfigurację”.</span></div><div class="save-actions"><button class="text" data-action="undo" ${!dirty ? "disabled" : ""}>Cofnij zmiany</button><button class="primary" data-action="save" ${!dirty ? "disabled" : ""}>Zapisz szkic</button></div></div>${
      dirty
        ? `<details class="review"><summary>Pokaż zmiany przed zapisem</summary><ul>${this._changes
            .slice(0, 20)
            .map(
              (c) =>
                `<li><strong>${esc(c.module)} · ${esc(c.label)}</strong>: ${esc(display(c.before))} → ${esc(display(c.after))}</li>`,
            )
            .join(
              "",
            )}</ul>${dirty > 20 ? `<p>Oraz ${dirty - 20} pozostałych zmian.</p>` : ""}</details>`
        : ""
    }`;
  }
  _render() {
    const touchSections = new Map(
      [
        ...this.shadowRoot.querySelectorAll(
          "[data-touch-section], [data-server-section]",
        ),
      ].map((e) => [
        `${e.dataset.touchModule || e.dataset.serverModule}/${e.dataset.touchSection || e.dataset.serverSection}`,
        e.open,
      ]),
    );
    this._iconPreviews = new Map();
    const active = this.shadowRoot.activeElement;
    const focus = active?.id;
    const scroll = this.shadowRoot.querySelector("main")?.scrollTop || 0;
    const navScroll = this.shadowRoot.querySelector(".modules")?.scrollTop || 0;
    const discoveryScroll =
      this.shadowRoot.querySelector(".discovery-dialog")?.scrollTop;
    const discoveryFocus =
      active?.dataset.action === "discovery-use-name"
        ? active.dataset.key
        : null;
    const m = this._module;
    this._changes = changesBetween(this._saved, this._project);
    this.shadowRoot.innerHTML = `<link rel="stylesheet" href="/ampio-panel-preview/ampio-panel.css?v=46"><header><button class="icon-button" data-action="ha-menu" aria-label="Menu Home Assistant">${icon("menu")}</button><div class="panel-brand"><img class="brand-logo" src="/ampio-panel-brand/icon.png" srcset="/ampio-panel-brand/icon@2x.png 2x" alt="" width="32" height="32"><div class="brand-copy"><h1>Ampio</h1><span class="prototype">Konfiguracja</span></div></div><div class="header-actions">${this._payload.entries.length > 1 ? `<select aria-label="Połączenie Ampio" data-entry>${this._payload.entries.map((e) => `<option value="${e.entry_id}" ${e.entry_id === this._entryId ? "selected" : ""}>${esc(e.name)}</option>`).join("")}</select>` : ""}${this._payload.entries.find((e) => e.entry_id === this._entryId)?.persistence?.can_restore ? `<button class="text" data-action="restore-preview" aria-label="Przywróć poprzednią konfigurację" title="Przywróć poprzednią konfigurację" ${this._validating ? "disabled" : ""}>${icon("backup-restore")}<span class="action-label">Przywróć poprzednią</span></button>` : ""}${localStorage.getItem(`ampio-panel:before-apply:${this._entryId}`) ? `<button class="text" data-action="previous-draft" aria-label="Pobierz szkic sprzed zapisu" title="Pobierz szkic sprzed zapisu">${icon("file-download-outline")}<span class="action-label">Poprzedni szkic</span></button>` : ""}<button class="text" data-action="discovery-open" aria-label="Wyszukaj moduły" title="Wyszukaj moduły">${icon("radar")}<span class="action-label">Wyszukaj moduły</span></button><button class="text preview-config" data-action="preview-config" aria-label="Sprawdź konfigurację" title="Sprawdź konfigurację" ${this._validating ? "disabled" : ""}>${icon("file-check-outline")}<span class="action-label">${this._validating ? "Sprawdzanie…" : "Sprawdź konfigurację"}</span></button><button class="text" data-action="history-open" aria-label="Historia konfiguracji" title="Historia konfiguracji">${icon("history")}<span class="action-label">Historia</span></button><button class="text" data-action="files-open" aria-label="Kopia i plik YAML" title="Kopia i plik YAML">${icon("folder-open-outline")}<span class="action-label">Kopia i plik YAML</span></button><button class="text" data-action="export" aria-label="Eksportuj projekt" title="Eksportuj projekt">${icon("download")}<span class="action-label">Eksportuj projekt</span></button></div></header><div class="preview-notice">${icon("information-outline")}${this._payload.entries.find((e) => e.entry_id === this._entryId)?.persistence?.enabled ? "Edytujesz szkic. Zmiany trafią do HA dopiero po sprawdzeniu i potwierdzeniu zapisu. Wyszukiwanie odczytuje identyfikację modułów. Samo edytowanie szkicu nie wysyła poleceń." : "Edytujesz kopię swojej konfiguracji. Zapis do HA jest wyłączony na tej instancji."}</div><div class="workbench ${this._navOpen ? "nav-open" : ""}"><aside><div class="nav-heading"><h2>Moduły <span>${this._project.modules.length}</span></h2></div><label class="search">${icon("magnify")}<input id="module-search" aria-label="Szukaj modułu" placeholder="Moduł, pomieszczenie lub CAN ID" value="${esc(this._search)}" data-search></label><nav class="modules" aria-label="Moduły Ampio">${this._nav()}</nav></aside><main><button class="text mobile-modules" data-action="toggle-modules">${icon("format-list-bulleted")}Wybierz moduł</button>${this._moduleKey === "virtual-devices" ? renderVirtualDevices(this._project, this._payload.virtual_devices_supported, this._payload.entries.find((e) => e.entry_id === this._entryId)?.virtual_status, esc, icon) : this._moduleKey === "native-events" ? this._nativeEvents() : m ? `<section class="module-heading"><div class="eyebrow">${esc(m.modelName)} · <span class="module-can-id" title="CAN ID dziesiętnie: ${parseInt(m.key, 16)}">CAN ID: ${formatCanId(m.key)}</span> · ${m.kind === "touch" ? touchFieldCounts[m.model] : m.rows.filter((r) => r.section !== "functions").length} ${m.kind === "touch" ? "pól" : m.kind === "outputs" ? "wyjść" : m.kind === "zones" ? "stref" : "funkcji"}</div><div class="module-settings"><label>Nazwa modułu<input id="module-name" aria-label="Nazwa modułu" data-module-field="name" value="${esc(m.name)}"></label><label>Obszar modułu${this._areaSelect(m.area, 'id="module-area" data-module-field="area"', "Obszar modułu")}</label></div>${this._locationTools()}</section>${this._satel()}<div class="section-heading"><div><h2>${m.kind === "touch" ? "Pola dotykowe" : m.kind === "rgbw" ? "Światło RGBW" : m.kind === "motors" ? "Napędy" : m.kind === "outputs" ? "Wyjścia" : m.kind === "zones" ? "Strefy ogrzewania" : m.kind === "measurements" ? "Pomiary" : "Funkcje modułu"}</h2><p>${m.kind === "outputs" ? "Zmień funkcję, nazwę i obszar bez otwierania kolejnych okien." : m.kind === "zones" ? "Włącz używane strefy i przypisz im pomieszczenia." : "Wybierz funkcje dostępne w Home Assistant."}</p></div></div>${m.newModule ? `<div class="new-module-notice"><strong>Nowy moduł w szkicu</strong><p>Wybierz udostępniane funkcje. Do HA trafi dopiero po sprawdzeniu i potwierdzeniu zapisu.</p>${(m.discoveryNotes || []).map((n) => `<p>${esc(n)}</p>`).join("")}<button class="text" data-action="remove-discovered-module">Usuń moduł ze szkicu</button></div>` : ""}${this._batch()}${this._rows()}${this._groups()}${this._additionalFunctions()}${this._flags()}` : this._emptyState()}</main></div><footer>${this._footer()}</footer>${this._conversionDialog()}${this._discoveryDialog()}${this._filesDialog()}${this._historyDialog()}${this._motionDialog()}${this._gestureDialog()}${this._zoneDialog()}`;
    for (const section of this.shadowRoot.querySelectorAll(
      "[data-touch-section], [data-server-section]",
    )) {
      const key = `${section.dataset.touchModule || section.dataset.serverModule}/${section.dataset.touchSection || section.dataset.serverSection}`;
      if (touchSections.has(key)) section.open = touchSections.get(key);
    }
    const zoneDialog = this.shadowRoot.querySelector(".zone-dialog");
    if (zoneDialog) {
      zoneDialog.addEventListener("cancel", (event) => {
        event.preventDefault();
        this._closeZoneSettings();
        this._render();
      });
      zoneDialog.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && event.target.tagName === "INPUT") {
          event.preventDefault();
          zoneDialog.querySelector('[data-action="zone-save"]').click();
        }
      });
      zoneDialog.showModal();
    }
    if (this._zoneReturnFocus) {
      const key = this._zoneReturnFocus;
      this._zoneReturnFocus = null;
      [...this.shadowRoot.querySelectorAll('[data-action="zone-open"]')]
        .find((button) => button.dataset.key === key)
        ?.focus();
    }
    const motionDialog = this.shadowRoot.querySelector(".motion-dialog");
    if (motionDialog) {
      motionDialog.addEventListener("cancel", (event) => {
        event.preventDefault();
        this._closeMotion();
        this._render();
      });
      motionDialog.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && event.target.tagName === "INPUT") {
          event.preventDefault();
          motionDialog.querySelector('[data-action="motion-save"]').click();
        }
      });
      motionDialog.showModal();
    }
    if (this._motionReturnFocus) {
      const key = this._motionReturnFocus;
      this._motionReturnFocus = null;
      [...this.shadowRoot.querySelectorAll('[data-action="motion-open"]')]
        .find((button) => button.dataset.key === key)
        ?.focus();
    }
    const gestureDialog = this.shadowRoot.querySelector(".gesture-dialog");
    if (gestureDialog) {
      gestureDialog.addEventListener("cancel", (event) => {
        event.preventDefault();
        this._closeGestures();
        this._render();
      });
      gestureDialog.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && event.target.tagName === "INPUT") {
          event.preventDefault();
          gestureDialog.querySelector('[data-action="gesture-save"]').click();
        }
      });
      gestureDialog.showModal();
    }
    if (this._gestureReturnFocus) {
      const key = this._gestureReturnFocus;
      this._gestureReturnFocus = null;
      [...this.shadowRoot.querySelectorAll('[data-action="gesture-open"]')]
        .find((button) => button.dataset.key === key)
        ?.focus();
    }
    const discoveryDialog = this.shadowRoot.querySelector(".discovery-dialog");
    if (discoveryDialog) {
      discoveryDialog.addEventListener("close", () => {
        this._discoveryOpen = false;
      });
      discoveryDialog.showModal();
      if (discoveryFocus) {
        [
          ...discoveryDialog.querySelectorAll(
            '[data-action="discovery-use-name"]',
          ),
        ]
          .find((button) => button.dataset.key === discoveryFocus)
          ?.closest(".discovery-difference")
          ?.focus({ preventScroll: true });
      }
      if (discoveryScroll !== undefined)
        discoveryDialog.scrollTop = discoveryScroll;
    }
    const historyDialog = this.shadowRoot.querySelector(".history-dialog");
    if (historyDialog) {
      historyDialog.addEventListener("close", () => {
        this._historyOpen = false;
      });
      historyDialog.showModal();
    }
    const filesDialog = this.shadowRoot.querySelector(".files-dialog");
    if (filesDialog) {
      filesDialog.addEventListener("close", () => {
        this._filesOpen = false;
      });
      filesDialog.addEventListener("cancel", (event) => {
        if (this._validating) event.preventDefault();
      });
      filesDialog.showModal();
    }
    const dialog = this.shadowRoot.querySelector(
      ".config-dialog:not(.motion-dialog):not(.discovery-dialog):not(.files-dialog):not(.history-dialog):not(.gesture-dialog):not(.zone-dialog)",
    );
    if (dialog) {
      dialog.addEventListener("close", () => {
        this._conversionOpen = false;
      });
      dialog.addEventListener("cancel", (event) => {
        if (this._applying) event.preventDefault();
      });
      dialog.showModal();
    }
    for (const checkbox of this.shadowRoot.querySelectorAll(
      "[data-touch-all]",
    )) {
      const rows = this._module.rows.filter(
        (r) => r.touchKind === checkbox.dataset.touchAll,
      );
      checkbox.indeterminate =
        rows.some((r) => r.enabled) && !rows.every((r) => r.enabled);
    }
    for (const checkbox of this.shadowRoot.querySelectorAll(
      "[data-select-all]",
    )) {
      const rows = [
        ...checkbox.closest("table").querySelectorAll("[data-select]"),
      ];
      checkbox.checked = rows.length > 0 && rows.every((row) => row.checked);
      checkbox.indeterminate =
        rows.some((row) => row.checked) && !checkbox.checked;
    }
    this._bindEntityIcons();
    this._bindVirtualSources();
    this._queueEntityIds();
    const main = this.shadowRoot.querySelector("main");
    if (main) main.scrollTop = this._resetScroll ? 0 : scroll;
    this._resetScroll = false;
    const nav = this.shadowRoot.querySelector(".modules");
    if (nav) nav.scrollTop = navScroll;
    if (focus) this.shadowRoot.getElementById(focus)?.focus();
  }
  _bindVirtualSources() {
    bindVirtualEntityPickers(
      this.shadowRoot,
      this._project,
      this._hass,
      this._payload.virtual_sources || [],
      () => this._updated(),
    ).catch((error) => {
      if (!this.isConnected || this._moduleKey !== "virtual-devices") return;
      this._error = error.message;
      this.shadowRoot.querySelector("footer").innerHTML = this._footer();
    });
  }
  _updated() {
    this._error = "";
    this._notice = "";
    this._changes = changesBetween(this._saved, this._project);
    const compatibility = this.shadowRoot.querySelector(
      ".native-event-compatibility",
    );
    if (compatibility) compatibility.innerHTML = this._nativeEventWarnings();
    this.shadowRoot.querySelector("footer").innerHTML = this._footer();
    this.shadowRoot.querySelector(".modules").innerHTML = this._nav();
    this._queueEntityIds();
  }
  _input(event) {
    const el = event.target;
    if (el.dataset.zoneField && this._zoneEdit) {
      this._zoneEdit.values[el.dataset.zoneField] = el.value;
      return;
    }
    if (el.dataset.gestureField && this._gestureEdit) {
      this._gestureEdit.values[el.dataset.gestureField] = el.value;
      return;
    }
    if (el.dataset.search !== undefined) {
      this._search = el.value;
      this.shadowRoot.querySelector(".modules").innerHTML = this._nav();
      return;
    }
    if (el.dataset.prefix !== undefined) {
      this._prefix = el.value;
      return;
    }
    if (el.tagName !== "INPUT" || el.type === "checkbox") return;
    this._edit(el, false);
  }
  _edit(el, render = true) {
    const field = el.dataset.field;
    if (el.dataset.virtualDevice) {
      updateVirtual(
        this._project,
        el.dataset.virtualDevice,
        el.dataset.virtualChannel,
        field,
        el.type === "checkbox"
          ? el.checked
          : field === "can_id"
            ? Number(el.value)
            : field === "refresh_seconds"
              ? el.valueAsNumber
              : el.value,
      );
      this._updated();
      if (render) this._render();
      return;
    }
    if (el.dataset.nativeEvent) {
      updateNativeEvent(
        this._project,
        el.dataset.nativeEvent,
        field,
        el.type === "checkbox"
          ? el.checked
          : ["number", "value"].includes(field)
            ? el.valueAsNumber
            : el.value,
      );
      this._updated();
      if (render) this._render();
      return;
    }
    const value =
      el.type === "checkbox"
        ? el.checked
        : ["min", "max", "number"].includes(field)
          ? el.valueAsNumber
          : el.value;
    try {
      if (el.dataset.moduleField)
        this._module[el.dataset.moduleField] = el.value;
      else if (el.dataset.alarmZone)
        updateAlarmZone(this._module, el.dataset.alarmZone, { [field]: value });
      else if (el.dataset.commandStatus !== undefined)
        updateCommandStatus(this._module, { [field]: value });
      else if (el.dataset.row)
        updateRows(this._module, [el.dataset.row], { [field]: value });
      else if (el.dataset.flag)
        updateFlag(this._module, el.dataset.flag, { [field]: value });
      else if (el.dataset.group) {
        const g = this._module.groups.find((g) => g.key === el.dataset.group);
        g[field] = value;
      } else return;
      this._updated();
      if (render) this._render();
    } catch (error) {
      this._error = error.message;
      this._render();
    }
  }
  _change(event) {
    const el = event.target;
    if (el.tagName === "HA-ENTITY-PICKER") return;
    if (el.dataset.motionEvent !== undefined && this._motionEdit) {
      this._motionEdit.enabled = el.checked;
      return;
    }
    if (el.dataset.importFile !== undefined) {
      const file = el.files?.[0];
      if (file) this._importFile(file);
      return;
    }
    // Text edits are already applied on input. Replacing the save bar on blur
    // would remove a button between pointerdown and click.
    if (el.tagName === "INPUT" && el.type !== "checkbox") return;
    try {
      if (el.dataset.touchAll !== undefined) {
        updateRows(
          this._module,
          this._module.rows
            .filter((r) => r.touchKind === el.dataset.touchAll)
            .map((r) => r.key),
          { enabled: el.checked },
        );
        this._updated();
        this._render();
        return;
      }
      if (el.dataset.confirmApply !== undefined) {
        this.shadowRoot.querySelector('[data-action="apply-config"]').disabled =
          !el.checked || this._applying;
        return;
      }
      if (el.dataset.entry) {
        this._entryId = el.value;
        const url = new URL(window.location.href);
        url.searchParams.delete("setup");
        url.searchParams.set("entry_id", this._entryId);
        window.history.replaceState(null, "", url);
        this._openEntry();
        return;
      }
      if (el.dataset.select !== undefined) {
        this._selectionLocation =
          el.closest("table").dataset.selectionLocation || "rows";
        el.checked
          ? this._selected.add(el.dataset.select)
          : this._selected.delete(el.dataset.select);
        this._render();
        return;
      }
      if (el.dataset.selectAll !== undefined) {
        this._selectionLocation =
          el.closest("table").dataset.selectionLocation || "rows";
        for (const checkbox of el
          .closest("table")
          .querySelectorAll("[data-select]"))
          el.checked
            ? this._selected.add(checkbox.dataset.select)
            : this._selected.delete(checkbox.dataset.select);
        this._render();
        return;
      }
      if (el.dataset.batch) {
        const field = el.dataset.batch;
        if (["role", "enabled", "tilt"].includes(field) && !el.value) return;
        if (field === "deviceClass" && el.value === "__keep__") return;
        const value = ["enabled", "tilt"].includes(field)
          ? el.value === "true"
            ? true
            : el.value === "false"
              ? false
              : undefined
          : el.value;
        updateSelection(this._module, [...this._selected], { [field]: value });
        this._updated();
        this._render();
        return;
      }
      this._edit(el, el.tagName === "SELECT" || el.type === "checkbox");
    } catch (error) {
      this._error = error.message;
      this._render();
    }
  }
  async _click(event) {
    const button = event.target.closest("button[data-action]");
    if (!button || button.disabled || this._applying) return;
    const action = button.dataset.action;
    try {
      if (action === "ha-menu") {
        this.dispatchEvent(
          new CustomEvent("hass-toggle-menu", {
            bubbles: true,
            composed: true,
          }),
        );
        return;
      }
      if (action === "virtual-devices") {
        this._moduleKey = "virtual-devices";
        this._selected.clear();
        this._navOpen = false;
      } else if (action === "virtual-status") {
        await this._refreshConnection();
      } else if (action === "virtual-add") {
        addVirtualDevice(this._project);
        this._updated();
      } else if (action === "virtual-remove") {
        this._project.virtualDevices = this._project.virtualDevices.filter(
          (d) => d.id !== button.dataset.key,
        );
        this._updated();
      } else if (action === "virtual-channel-add") {
        addVirtualChannel(
          this._project,
          button.dataset.key,
          button.dataset.kind,
        );
        this._updated();
      } else if (action === "virtual-channel-remove") {
        removeVirtualChannel(
          this._project,
          button.dataset.key,
          button.dataset.channel,
        );
        this._updated();
      } else if (action === "native-events") {
        this._moduleKey = "native-events";
        this._selected.clear();
        this._navOpen = false;
        this._resetScroll = true;
      } else if (action === "native-event-add") {
        addNativeEvent(this._project);
        this._updated();
      } else if (action === "native-event-remove") {
        removeNativeEvent(this._project, button.dataset.key);
        this._updated();
      } else if (action === "refresh-locations") {
        await this._refreshLocations();
      } else if (action === "zone-open") {
        const row = this._module.rows.find(
          (row) => row.key === button.dataset.key,
        );
        if (
          this._module.kind !== "zones" ||
          !row ||
          row.section === "functions"
        )
          return;
        this._zoneEdit = {
          key: row.key,
          module: this._module.key,
          name: row.name,
          values: { min: row.min, max: row.max },
        };
        this._zoneError = "";
      } else if (action === "zone-close") {
        this._closeZoneSettings();
      } else if (action === "zone-save") {
        const edit = this._zoneEdit;
        const module = this._project.modules.find(
          (module) => module.key === edit.module,
        );
        try {
          if (!module) throw new Error("Nie znaleziono strefy ogrzewania.");
          const values = Object.fromEntries(
            Object.entries(edit.values).map(([field, value]) => [
              field,
              value === "" ? NaN : Number(value),
            ]),
          );
          updateZoneLimits(module, edit.key, values);
          this._updated();
          this._closeZoneSettings();
        } catch (error) {
          this._zoneError = error.message;
        }
      } else if (action === "motion-open") {
        const row = this._module.rows.find(
          (row) => row.key === button.dataset.key,
        );
        if (!row || !supportsMotionEvent(this._module, row)) return;
        this._motionEdit = {
          key: row.key,
          module: this._module.key,
          enabled: Boolean(row.motionEvent),
        };
      } else if (action === "motion-close") {
        this._closeMotion();
      } else if (action === "motion-save") {
        const edit = this._motionEdit;
        const module = this._project.modules.find(
          (module) => module.key === edit.module,
        );
        updateRows(module, [edit.key], { motionEvent: edit.enabled });
        this._updated();
        this._closeMotion();
      } else if (action === "gesture-open") {
        const row = this._module.rows.find(
          (row) => row.key === button.dataset.key,
        );
        if (!row || !isButtonEvent(row)) return;
        this._gestureEdit = {
          key: row.key,
          module: this._module.key,
          name: row.name,
          values: gestureValues(row),
        };
        this._gestureError = "";
      } else if (action === "gesture-close") {
        this._closeGestures();
      } else if (action === "gesture-defaults") {
        this._gestureEdit.values = { ...gestureDefaults };
        this._gestureError = "";
      } else if (action === "gesture-save") {
        const edit = this._gestureEdit;
        const module = this._project.modules.find(
          (module) => module.key === edit.module,
        );
        const row = module?.rows.find((row) => row.key === edit.key);
        if (!row || !isButtonEvent(row))
          throw new Error("Nie znaleziono wejścia przycisku.");
        try {
          const values = Object.fromEntries(
            Object.entries(edit.values).map(([field, value]) => [
              field,
              Number(value),
            ]),
          );
          validateGestures({ ...row, ...values });
          updateRows(module, [row.key], values);
          this._updated();
          this._closeGestures();
        } catch (error) {
          this._gestureError = error.message;
        }
      } else if (action === "history-open" || action === "history-refresh") {
        await this._openHistory();
      } else if (action === "history-close") {
        this._historyOpen = false;
      } else if (action === "history-preview") {
        await this._restorePreview(button.dataset.version);
      } else if (action === "files-open") {
        this._filesOpen = true;
        this._discoveryOpen = false;
        this._conversionOpen = false;
        this._fileError = "";
      } else if (action === "files-close") {
        this._filesOpen = false;
      } else if (action === "download-current") {
        await this._downloadConfiguration();
      } else if (action === "refresh-connection") {
        await this._refreshConnection();
        this._scheduleConnection();
      } else if (action === "discovery-open") {
        this._conversionOpen = false;
        this._discoveryOpen = true;
        await this._discoveryAction("status");
      } else if (action === "discovery-filter") {
        this._showConfiguredDiscovery = !this._showConfiguredDiscovery;
      } else if (action === "discovery-close") {
        this._discoveryOpen = false;
      } else if (
        action === "discovery-start" ||
        action === "discovery-cancel"
      ) {
        await this._discoveryAction(
          action === "discovery-start" ? "start" : "cancel",
        );
      } else if (action === "discovery-add") {
        const candidate = this._discovery.modules.find(
          (c) => c.discovery_id === button.dataset.key,
        );
        const module = addDiscoveredModule(this._project, candidate);
        this._moduleKey = module.key;
        this._search = "";
        this._selected.clear();
        this._discoveryOpen = false;
        this._navOpen = false;
        this._notice =
          "Moduł dodany do szkicu. Wybierz funkcje do udostępnienia w HA.";
      } else if (action === "discovery-use-name") {
        useDiscoveryName(
          this._project,
          this._discovery,
          button.dataset.key,
          button.dataset.source,
        );
        this._notice =
          "Wybrana nazwa jest w szkicu. Sprawdź konfigurację, aby przejrzeć i zapisać zmianę w HA.";
      } else if (action === "discovery-select") {
        this._moduleKey = button.dataset.key;
        this._search = "";
        this._discoveryOpen = false;
        this._navOpen = false;
      } else if (action === "remove-discovered-module") {
        if (!this._module.newModule) return;
        this._project.modules = this._project.modules.filter(
          (m) => m.key !== this._moduleKey,
        );
        this._moduleKey = this._project.modules[0]?.key;
        this._selected.clear();
      } else if (action === "apply-config") {
        await this._applyConfiguration();
      } else if (action === "restore-preview") {
        await this._restorePreview();
      } else if (action === "previous-draft") {
        const draft = JSON.parse(
          localStorage.getItem(`ampio-panel:before-apply:${this._entryId}`),
        );
        this._downloadFile(
          JSON.stringify(
            { kind: "ampio-panel-prototype", version: 1, project: draft },
            null,
            2,
          ),
          "application/json",
          "ampio-szkic-sprzed-zapisu.json",
        );
        return;
      } else if (action === "preview-config") {
        await this._previewConfiguration();
      } else if (action === "conversion-close") {
        this._conversionOpen = false;
      } else if (action === "download-yaml") {
        if (JSON.stringify(this._project) !== this._conversionSignature) {
          this._conversionOpen = false;
          throw new Error(
            "Projekt zmienił się. Sprawdź konfigurację ponownie.",
          );
        }
        this._downloadFile(
          this._conversion.yaml,
          "application/yaml",
          "ampio-konfiguracja.yaml",
        );
        return;
      } else if (action === "module") {
        this._moduleKey = button.dataset.key;
        this._selected.clear();
        this._groupEdit = null;
        this._navOpen = false;
        this._resetScroll = true;
        this._error = "";
        this._notice = "";
      } else if (action === "toggle-modules") this._navOpen = !this._navOpen;
      else if (action === "clear-selection") {
        this._selected.clear();
        this._groupEdit = null;
      } else if (action === "number-names") {
        numberSelection(
          this._module,
          [...this._selected],
          this.shadowRoot.getElementById("batch-prefix").value,
        );
        this._updated();
      } else if (action === "group") {
        const group = setGroupMembers(this._module, this._groupEdit, [
          ...this._selected,
        ]);
        this._groupEdit = null;
        this._selected.clear();
        this._notice = "Grupa jest w szkicu. Nadaj jej nazwę i zapisz zmiany.";
        this._error = "";
        this._render();
        this.shadowRoot.getElementById(`group-name-${group.key}`)?.focus();
        return;
      } else if (action === "group-members") {
        const group = this._module.groups.find(
          (g) => g.key === button.dataset.key,
        );
        this._groupEdit = group.key;
        this._selected = new Set(group.members);
        this._notice = `Wybierz światła dla grupy „${group.name}”, potem zastosuj skład grupy.`;
        this._error = "";
      } else if (action === "group-hint") {
        this._notice =
          "Zaznacz światła w tabeli. Nad tabelą pojawi się przycisk „Utwórz grupę”.";
        this._error = "";
      } else if (action === "flag-add") {
        if (
          this._module.newModule &&
          this._module.flags.length >=
            (this._module.discoveryLimits?.flags ?? 32)
        )
          throw new Error(
            "Moduł nie zgłosił kolejnych dostępnych flag binarnych.",
          );
        const flag = addFlag(this._module);
        this._error = "";
        this._notice =
          "Flaga jest w szkicu. Wybierz jej numer i typ, a następnie zapisz projekt.";
        this._render();
        this.shadowRoot.getElementById(`flag-name-${flag.key}`)?.focus();
        return;
      } else if (action === "flag-remove") {
        removeFlag(this._module, button.dataset.key);
        this._selected.delete(selectionKey("flags", button.dataset.key));
        this._error = "";
        this._notice = "Usunięto nową flagę ze szkicu.";
      } else if (action === "undo") {
        this._project = clone(this._saved);
        if (!this._project.modules.some((m) => m.key === this._moduleKey))
          this._moduleKey = this._project.modules[0]?.key;
        this._selected.clear();
        this._groupEdit = null;
        this._error = "";
        this._notice = "Cofnięto niezapisane zmiany.";
      } else if (action === "save") {
        this._saved = saveProject(
          localStorage,
          this._storageKey,
          this._project,
          this._payload.device_classes,
        );
        this._error = "";
        this._notice =
          "Projekt zapisany w tej przeglądarce. Konfiguracja HA nie została zmieniona.";
      } else if (action === "export") {
        const blob = new Blob(
          [
            JSON.stringify(
              {
                kind: "ampio-panel-prototype",
                version: 1,
                project: this._project,
              },
              null,
              2,
            ),
          ],
          { type: "application/json" },
        );
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = "ampio-projekt.json";
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        return;
      }
      this._render();
    } catch (error) {
      this._error = error.message;
      this._render();
    }
  }
}
if (!customElements.get("ampio-configuration-panel")) {
  customElements.define("ampio-configuration-panel", AmpioConfigurationPanel);
}
