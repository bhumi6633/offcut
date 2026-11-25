import { apiJSON } from "./planning-api.js";
import { drawRemainder } from "./remnant-preview.js";
import { strategyLabel } from "./nesting-state.js";

const panel = document.getElementById("placement-diagnostics");
const field = document.getElementById("placement-issue-field");
const picker = document.getElementById("placement-issue");
const detail = document.getElementById("placement-issue-detail");
const canvas = document.getElementById("placement-diagnostics-canvas");
const status = document.getElementById("placement-diagnostics-status");
const mm = new Intl.NumberFormat("en", { maximumSignificantDigits: 8 });
let pending;

const messages = {
  out_of_bounds: "A part extends outside the stock bounds. Check the stock dimensions and placement transform.",
  outside_stock_region: "A part crosses the actual stock outline. Check the remnant boundary and placement.",
  edge_margin_violation: "A part is too close to the stock edge. Check the edge margin and placement.",
  overlap: "The listed parts overlap. Check their positions or rotations before solving again.",
  part_spacing_violation: "The listed parts are too close. Check the requested spacing and their positions.",
  forbidden_rotation: "The placement uses a disallowed rotation. Check the part’s Allow 90° setting.",
  duplicate_instance_id: "An instance appears more than once. Check the saved part quantities and solve again.",
  unknown_part_id: "A placement or unplaced record refers to an unknown part. Reload the saved draft and solve again.",
  invalid_instance_id: "An instance does not match the saved part and quantity. Reload the saved draft and solve again.",
  count_mismatch: "Placed and unplaced records do not match the saved quantities. Any listed IDs are missing instances.",
  excess_quantity: "The result places more instances than the saved quantity.",
  outline_mismatch: "The reported outline disagreed with the saved part and transform. The preview uses the reconstructed outline.",
  nonfinite_transform: "A transform or reported outline contained a non-finite coordinate.",
  invalid_unplaced_reason: "An unplaced record used an unsupported reason.",
};

function draw(group, ids) {
  const { width_mm: width, height_mm: height } = group.sheet;
  const outlines = group.placements.map((placement) => placement.outline_mm);
  drawRemainder(canvas, {
    width_mm: width, height_mm: height,
    stock_outline_mm: group.stock_outline_mm.length ? group.stock_outline_mm : null,
    components: [], placed_outlines_mm: outlines,
  });

  let left = 0, top = 0, right = width, bottom = height;
  for (const outline of outlines) {
    for (const [x, y] of outline) {
      left = Math.min(left, x);
      right = Math.max(right, x);
      top = Math.min(top, height - y);
      bottom = Math.max(bottom, height - y);
    }
  }
  const padding = Math.max(right - left, bottom - top) * 0.04;
  canvas.setAttribute("viewBox", [left - padding, top - padding, right - left + 2 * padding,
    bottom - top + 2 * padding].join(" "));
  group.placements.forEach(({ instance_id }, index) => {
    const shape = canvas.children[index + 1];
    shape.dataset.instanceId = instance_id;
    shape.classList.toggle("placement-issue-highlight", ids.includes(instance_id));
  });
  canvas.toggleAttribute("hidden", !outlines.length);
}

export function closePlacementDiagnostics() {
  pending?.abort();
  pending = null;
  if (panel) panel.hidden = true;
}

export async function openPlacementDiagnostics(operation) {
  closePlacementDiagnostics();
  const controller = new AbortController();
  pending = controller;
  panel.hidden = false;
  status.textContent = "Loading placement issues…";
  field.hidden = true;
  detail.textContent = "";
  canvas.setAttribute("hidden", "");
  try {
    const failure = await apiJSON(operation.status_url + "/diagnostics", { signal: controller.signal });
    if (pending !== controller) return;
    const choices = failure.diagnostics.flatMap((group) => group.violations.map((issue) => ({ group, issue })));
    status.textContent = "Rejected result. No validated layout was saved."
      + (failure.diagnostics.some((group) => group.violations_truncated) ? " Additional issues were omitted." : "");
    if (!choices.length) return;
    picker.replaceChildren(...choices.map(({ group, issue }, index) =>
      new Option(`${index + 1}. ${strategyLabel(group.algorithm)} · ${issue.code.replaceAll("_", " ")}`, index)));
    picker.onchange = () => {
      const { group, issue } = choices[Number(picker.value)];
      const ids = issue.instance_ids;
      const dimensions = [
        issue.required_mm == null ? "" : `Required ${mm.format(issue.required_mm)} mm.`,
        issue.measured_mm == null ? "" : `Measured ${mm.format(issue.measured_mm)} mm.`,
      ];
      detail.textContent = [
        messages[issue.code] ?? "The placement failed validation.",
        ids.length ? "Affected instances " + ids.join(", ") + "." : "",
        ...dimensions,
        group.preview_truncated ? "Some outlines were omitted from the preview." : "",
        ids.length && !group.placements.some((placement) => ids.includes(placement.instance_id))
          ? "No outline is available for the selected instances." : "",
      ].filter(Boolean).join(" ");
      draw(group, ids);
    };
    field.hidden = false;
    picker.onchange();
    picker.focus();
  } catch (error) {
    if (pending === controller) status.textContent = error.message;
  }
}
