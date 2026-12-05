/** Local gesture thresholds; these do not program the physical module. */
export const gestureDefaults = { longPressMs: 800, doublePressMs: 400 };
export const gestureLimits = { longPressMs: 60000, doublePressMs: 5000 };
export const isButtonEvent = (row) =>
  row.inputMode
    ? row.inputMode === "touch_button"
    : row.touchKind === "touch" || row.sourceKind === "touch_buttons";
export const gestureValues = (row) =>
  Object.fromEntries(
    Object.entries(gestureDefaults).map(([field, value]) => [
      field,
      row[field] ?? value,
    ]),
  );
export function validateGestures(row) {
  if (!isButtonEvent(row)) return;
  for (const [field, value] of Object.entries(gestureValues(row)))
    if (!Number.isInteger(value) || value < 1 || value > gestureLimits[field])
      throw new Error(
        field === "longPressMs"
          ? "Próg długiego naciśnięcia musi wynosić 1–60000 ms (liczba całkowita)."
          : "Odstęp podwójnego naciśnięcia musi wynosić 1–5000 ms (liczba całkowita).",
      );
}
