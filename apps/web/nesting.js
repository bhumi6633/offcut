import { makeNestingRequest, readNestingState, saveNestingState, strategyLabel } from "./nesting-state.js";

const svgNamespace = "http://www.w3.org/2000/svg";
const number = new Intl.NumberFormat("en", { maximumSignificantDigits: 9 });
export function createNesting(getParts, renderWorkspace) {
  const byId = (id) => document.getElementById(id);
  const form = byId("nesting-form");
  const generate = byId("nesting-generate");
  const showLayout = byId("nesting-show");
  const status = byId("nesting-status");
  const svg = byId("nesting-outline");
  const instances = byId("nesting-instance");
  let state = readNestingState();
  let pending = null;
  let sourceOnly = false;

  function save() {
    return sourceOnly || saveNestingState(state);
  }

  function announce(message, error = false) {
    status.textContent = message;
    status.classList.toggle("text-error", error);
  }

  function cancel() {
    pending?.abort();
    pending = null;
    generate.removeAttribute("aria-busy");
  }

  function changed() {
    cancel();
    if (state.result) state.stale = true;
    syncHeading();
    const saved = save();
    announce(saved ? "" : "Session storage is unavailable. Changes are temporary.", !saved);
    document.dispatchEvent(new Event("offcut:draft-change"));
  }

  function showPart() {
    cancel();
    if (state.active) {
      state.active = false;
      save();
    }
    announce("");
  }

  function active() {
    return Boolean(state.active && state.result);
  }

  function syncHeading() {
    if (!state.result) return;
    const qualifier = state.stale ? " · Previous result · Inputs changed"
      : state.previous ? " · Previous result" : "";
    const label = state.result.algorithm === "contour_candidate_v1" ? strategyLabel(state.result.algorithm) : "Baseline";
    const heading = label + " · Validated" + (state.savedRun ? " · Saved run" : "") + qualifier;
    byId("nesting-heading").textContent = heading;
    const metrics = state.result.metrics;
    const lead = state.result.status === "empty" ? "No instances placed. "
      : state.result.status === "partial" ? "Partial layout. " : "";
    const summary = lead + number.format(metrics.utilization_percent) + "% utilization · " +
      metrics.placed_count + "/" + metrics.requested_count + " placed · " +
      metrics.unplaced_count + " unplaced";
    byId("nesting-summary").textContent = summary;
    byId("nesting-inspector-summary").textContent = heading + " · " + summary;
  }

  function partName(id) {
    return state.resultPartNames?.[id] ??
      getParts().find((part, index) => (part.part_id ?? "part-" + (index + 1)) === id)?.filename ?? id;
  }

  function syncSelection() {
    const placement = state.result.placements.find((item) => item.instance_id === state.selectedInstance);
    byId("nesting-placement-details").hidden = !placement;
    for (const polygon of svg.querySelectorAll(".nesting-instance")) {
      polygon.setAttribute("aria-pressed", String(polygon.dataset.instance === state.selectedInstance));
    }
    if (!placement) return;
    instances.value = placement.instance_id;
    byId("nesting-part-name").textContent = partName(placement.part_id) + " · " + placement.instance_id;
    byId("nesting-rotation").textContent = placement.rotation_deg + "°";
    byId("nesting-position-x").textContent = number.format(placement.x_mm) + " mm";
    byId("nesting-position-y").textContent = number.format(placement.y_mm) + " mm";
  }

  function selectInstance(id) {
    state.selectedInstance = id;
    syncSelection();
    save();
  }

  function shape(tag, attrs) {
    const element = document.createElementNS(svgNamespace, tag);
    for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, value);
    element.setAttribute("vector-effect", "non-scaling-stroke");
    return element;
  }

  function render() {
    form.hidden = !getParts().length;
    showLayout.hidden = !state.result || active();
    showLayout.textContent = state.result?.algorithm === "contour_candidate_v1"
      ? "Show contour layout" : "Show baseline layout";
    byId("nesting-preview").hidden = byId("nesting-inspector").hidden = !active();
    for (const [key, value] of Object.entries(state.sheet)) form.elements[key].value = value;
    if (!active()) return;

    const { sheet, placements, unplaced } = state.result;
    const padding = Math.max(sheet.width_mm, sheet.height_mm) * 0.05;
    svg.setAttribute("viewBox", [-padding, -padding, sheet.width_mm + 2 * padding,
      sheet.height_mm + 2 * padding].join(" "));
    svg.replaceChildren(shape("rect", { class: "nesting-sheet", x: 0, y: 0,
      width: sheet.width_mm, height: sheet.height_mm }));
    instances.replaceChildren();
    byId("nesting-instance-field").hidden = !placements.length;
    for (const placement of placements) {
      const id = placement.instance_id;
      const description = partName(placement.part_id) + " · " + id;
      const polygon = shape("polygon", {
        class: "nesting-instance", tabindex: 0, role: "button", "aria-label": description,
        points: placement.outline_mm.map(([x, y]) => x + "," + (sheet.height_mm - y)).join(" "),
      });
      polygon.dataset.instance = id;
      polygon.addEventListener("click", () => selectInstance(id));
      polygon.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          selectInstance(id);
        }
      });
      svg.append(polygon);
      instances.add(new Option(description, id));
    }

    const groups = new Map();
    for (const item of unplaced) {
      const key = item.part_id + "/" + item.reason;
      const group = groups.get(key) ?? { ...item, count: 0 };
      group.count++;
      groups.set(key, group);
    }
    const list = byId("nesting-unplaced");
    list.replaceChildren();
    for (const { part_id, count, reason } of groups.values()) {
      const item = document.createElement("li");
      item.textContent = count + " × " + partName(part_id) + " · " +
        (reason === "exceeds_sheet_bounds" ? "Exceeds usable sheet bounds"
          : reason === "not_placed_by_contour" ? "Contour search found no placement" : "Baseline found no placement");
      list.append(item);
    }
    syncHeading();
    syncSelection();
  }

  function partControls(part, index) {
    const settings = (state.partSettings[index] ??= { quantity: "1", rotate: false });
    const container = document.createElement("div");
    container.className = "flex flex-wrap items-center gap-space-xs text-on-surface-variant";

    const quantity = document.createElement("input");
    quantity.type = "number";
    quantity.min = "1";
    quantity.max = "256";
    quantity.step = "1";
    quantity.required = true;
    quantity.setAttribute("form", form.id);
    quantity.setAttribute("aria-label", "Quantity for " + part.filename);
    quantity.className = "w-16 rounded bg-surface-container p-1";
    quantity.value = settings.quantity;
    quantity.addEventListener("input", () => {
      settings.quantity = quantity.value;
      changed();
    });

    const rotate = document.createElement("input");
    rotate.type = "checkbox";
    rotate.setAttribute("aria-label", "Allow 90° for " + part.filename);
    rotate.checked = settings.rotate;
    rotate.addEventListener("change", () => {
      settings.rotate = rotate.checked;
      changed();
    });

    const quantityLabel = document.createElement("label");
    quantityLabel.append("Qty ", quantity);
    const rotationLabel = document.createElement("label");
    rotationLabel.append(rotate, " Allow 90°");
    container.append(quantityLabel, rotationLabel);
    return container;
  }

  function fail(message) {
    if (state.result) {
      state.previous = true;
      state.active = true;
      save();
      renderWorkspace();
    }
    announce(message, true);
  }

  async function solve(event) {
    event.preventDefault();
    cancel();
    const { width, height, margin, spacing } = state.sheet;
    if (+width <= 2 * +margin || +height <= 2 * +margin) {
      fail("Leave a positive sheet interior after subtracting the edge margin.");
      return;
    }
    const request = makeNestingRequest(getParts(), state);

    const controller = new AbortController();
    pending = controller;
    generate.setAttribute("aria-busy", "true");
    announce("Generating and validating baseline layout…");
    try {
      const response = await fetch("/api/nesting/solve", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(request), signal: controller.signal,
      });
      const payload = await response.json();
      if (pending !== controller) return;
      if (!response.ok) {
        fail(payload.issues?.[0]?.message ?? (payload.code === "layout_validation_failed"
          ? "The baseline failed independent validation."
          : "The nesting API is unavailable. Retry when the local API is running."));
        return;
      }
      if (payload.validation_status !== "validated") {
        fail("The API did not return a validated baseline.");
        return;
      }
      state.result = payload;
      state.savedRun = null;
      state.savedRunJob = null;
      state.resultPartNames = null;
      state.active = true;
      state.stale = false;
      state.previous = false;
      state.selectedInstance = payload.placements[0]?.instance_id;
      const saved = save();
      renderWorkspace();
      announce(saved ? "" : "Session storage is unavailable. This layout will be lost on navigation.", !saved);
    } catch {
      if (pending === controller) fail("The nesting API is unavailable. Retry when the local API is running.");
    } finally {
      if (pending === controller) cancel();
    }
  }

  form.addEventListener("input", (event) => {
    if (Object.hasOwn(state.sheet, event.target.name)) {
      state.sheet[event.target.name] = event.target.value;
      changed();
    }
  });
  form.addEventListener("submit", solve);
  byId("nesting-demo-generate").addEventListener("click", () => {
    if (getParts().length) form.requestSubmit();
    else byId("dxf-upload").focus();
  });
  showLayout.addEventListener("click", () => {
    state.active = true;
    save();
    renderWorkspace();
    generate.focus();
  });
  instances.addEventListener("change", () => selectInstance(instances.value));
  window.addEventListener("pagehide", () => {
    cancel();
    announce("");
  });

  function loadDraft(job) {
    cancel();
    state = {
      sheet: { width: String(job.sheet.width_mm), height: String(job.sheet.height_mm),
        margin: String(job.edge_margin_mm), spacing: String(job.part_spacing_mm) },
      partSettings: job.parts.map((part) => ({
        quantity: String(part.quantity), rotate: part.allowed_rotations.includes(90),
      })),
      active: false, stale: false,
    };
    save();
  }

  function applySavedRun(result, run, historical) {
    cancel();
    state.result = result;
    state.active = true;
    state.stale = Boolean(historical);
    state.previous = false;
    state.selectedInstance = result.placements[0]?.instance_id;
    state.savedRun = run.id;
    state.savedRunJob = run.job_id;
    state.resultPartNames = Object.fromEntries(run.snapshot.part_metadata.map((part) => [part.part_id, part.filename]));
    save();
    renderWorkspace();
  }

  return {
    active, changed, partControls, render, showPart, loadDraft, applySavedRun,
    showSourceRun(result, run) {
      sourceOnly = true;
      applySavedRun(result, run, run.stale);
    },
    getState: () => state,
    markHistorical: (id) => {
      if (state.savedRun !== id) return;
      state.stale = true;
      save();
      syncHeading();
    },
    setSheet: (width, height) => {
      state.sheet.width = String(width);
      state.sheet.height = String(height);
      changed();
      renderWorkspace();
    },
    restore: () => { if (!sourceOnly) state = readNestingState(); },
  };
}
