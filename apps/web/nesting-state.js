export const importedStorageKey = "offcut-imported-parts";
const nestingStorageKey = "offcut-baseline-layout";

function read(key) {
  try {
    return JSON.parse(sessionStorage.getItem(key) || "null");
  } catch {
    return null;
  }
}

export function readImportedState() {
  const saved = read(importedStorageKey);
  return Array.isArray(saved?.parts) ? saved : { parts: [], selected: null };
}

export function readNestingState() {
  const saved = read(nestingStorageKey);
  if (saved?.sheet && Array.isArray(saved.partSettings)) return saved;
  return {
    sheet: { width: "200", height: "120", margin: "0", spacing: "0" },
    partSettings: [], active: false, stale: false,
  };
}

export function saveNestingState(state) {
  try {
    sessionStorage.setItem(nestingStorageKey, JSON.stringify(state));
    return true;
  } catch {
    return false;
  }
}

export function makeNestingRequest(parts, state) {
  const { width, height, margin, spacing } = state.sheet;
  return {
    sheet: { width_mm: +width, height_mm: +height },
    edge_margin_mm: +margin,
    part_spacing_mm: +spacing,
    parts: parts.map((part, index) => {
      const settings = state.partSettings[index];
      return {
        part_id: part.part_id ?? "part-" + (index + 1),
        outline_mm: part.outline_mm,
        quantity: +(settings?.quantity ?? 1),
        allowed_rotations: settings?.rotate ? [0, 90] : [0],
      };
    }),
  };
}

export function strategyLabel(id) {
  if (id === "contour_stock_v2") return "Contour on remnant";
  return id === "contour_candidate_v1" ? "Contour candidate" : "Shelf baseline";
}
