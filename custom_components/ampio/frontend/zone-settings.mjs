/** Apply one zone's HA temperature limits atomically, retaining its native routing. */
export function updateZoneLimits(module, key, { min, max }) {
  const row = module.rows.find((row) => row.key === key);
  if (module.kind !== "zones" || !row || row.section === "functions")
    throw new Error("Nie znaleziono strefy ogrzewania.");
  if (!Number.isFinite(min) || !Number.isFinite(max))
    throw new Error("Wpisz obie temperatury.");
  if (min < 0 || min > 100 || max < 0 || max > 100)
    throw new Error("Temperatury muszą mieścić się w zakresie 0–100 °C.");
  if (min >= max)
    throw new Error("Temperatura minimalna musi być niższa od maksymalnej.");
  Object.assign(row, { min, max });
}
