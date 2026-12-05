import { touchFieldCounts } from "./touch-panel.mjs?v=43";

export const inputModes = {
  binary_sensor: "Czujnik binarny",
  touch_button: "Zdarzenia przycisku",
};

export function inputBinding(model, kind, raw) {
  if ([34, 38].includes(model)) return null;
  if (!["binary_sensors", "touch_buttons"].includes(kind)) return null;
  const states = Array.isArray(raw) ? raw : [raw];
  if (states.length !== 1 || typeof states[0] !== "string") return null;
  const match = states[0]
    .trim()
    .toLowerCase()
    .match(/^(binout|bin)\.(\d+)$/);
  if (!match) return null;
  const number = Number(match[2]);
  const limit = touchFieldCounts[model]
    ? match[1] === "binout"
      ? touchFieldCounts[model]
      : 0
    : match[1] === "binout"
      ? 24
      : 144;
  return number >= 1 && number <= limit ? `${match[1]}.${number}` : null;
}

export function inputModeAllowed(module, row, mode) {
  if (!row.inputBinding || !Object.hasOwn(inputModes, mode)) return false;
  return (
    mode !== "touch_button" ||
    !module.rows.some(
      (other) =>
        other !== row &&
        other.enabled &&
        (other.inputBinding === row.inputBinding ||
          (other.touchKind === "touch" &&
            `binout.${other.number}` === row.inputBinding)) &&
        (other.inputMode === "touch_button" || other.touchKind === "touch"),
    )
  );
}
