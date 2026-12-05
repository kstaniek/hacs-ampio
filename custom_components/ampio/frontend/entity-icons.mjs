/** Preview native HA icons without using an entity's live state or overrides. */
const domains = {
  lights: "light",
  switches: "switch",
  sensors: "sensor",
  binary_sensors: "binary_sensor",
  climates: "climate",
  covers: "cover",
  valves: "valve",
  alarm_control_panels: "alarm_control_panel",
  texts: "sensor",
  touch_buttons: "event",
  panel_lights: "light",
  panel_buzzers: "siren",
};
const roles = {
  light: "light",
  dimmable_light: "light",
  switch: "switch",
  binary_sensor: "binary_sensor",
  climate: "climate",
  rgbw_light: "light",
  cover: "cover",
  valve: "valve",
};
export const entityDomain = (resource, fallbackDomain = "sensor") =>
  roles[resource.role] ||
  resource.entityDomain ||
  domains[resource.sourceKind] ||
  fallbackDomain;
export function previewIconState(resource, fallbackDomain = "sensor") {
  const domain = entityDomain(resource, fallbackDomain);
  const attributes = {};
  if (
    resource.inputMode === "touch_button" ||
    (!resource.inputMode && resource.sourceKind === "touch_buttons")
  )
    attributes.device_class = "button";
  else if (
    resource.sourceKind !== "texts" &&
    resource.deviceClass &&
    ["sensor", "binary_sensor", "cover", "valve"].includes(domain)
  )
    attributes.device_class = resource.deviceClass;
  return {
    entity_id: `${domain}.ampio_configuration_icon_preview`,
    state: "unknown",
    attributes,
  };
}
