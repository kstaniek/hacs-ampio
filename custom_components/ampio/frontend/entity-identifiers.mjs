/** Read-only naming requests. IDs are resolved by HA, never guessed in JS. */
import { entityDomain } from "./entity-icons.mjs?v=43";
import { supportsMotionEvent, motionCompanion } from "./motion-events.mjs?v=43";

export const formatCanId = (key) => `0x${key.toUpperCase().padStart(8, "0")}`;
export const entityPreviewKey = (module, section, resource) =>
  `${module.key}/${section}/${resource.key}`;

export function entityIdCandidates(project) {
  const candidates = [];
  for (const module of project.modules) {
    const add = (section, resource, fallbackDomain) => {
      if (section === "rows" && resource.role === "none") return;
      candidates.push({
        key: entityPreviewKey(module, section, resource),
        can_id: parseInt(module.key, 16),
        domain: entityDomain(resource, fallbackDomain),
        native_id:
          section === "groups" ? resource.id : resource.nativeId || null,
        name: resource.name,
        area: resource.area || "",
        device_area: module.area || "",
        enabled: resource.enabled,
        group: section === "groups",
      });
    };
    for (const row of module.rows)
      add(
        "rows",
        row,
        module.kind === "outputs" && row.section !== "functions"
          ? "light"
          : undefined,
      );
    for (const row of module.rows)
      if (supportsMotionEvent(module, row))
        add("rows", motionCompanion(module, row), "event");
    for (const flag of module.flags) add("flags", flag);
    for (const group of module.groups) add("groups", group, "light");
    if (module.satel) {
      for (const zone of module.satel.zones) add("alarm-zones", zone);
      add("status", module.satel.status);
    }
  }
  return candidates;
}
