import { installCanvasView } from "./canvas-view.js";
import { makeNestingRequest, readNestingState, saveNestingState, strategyLabel } from "./nesting-state.js";

const svgNamespace = "http://www.w3.org/2000/svg";
const number = new Intl.NumberFormat("en", { maximumSignificantDigits: 9 });
export function createNesting(getParts, renderWorkspace, promptImport) {
  const byId = (id) => document.getElementById(id);
  const form = byId("nesting-form");
  const generate = byId("nesting-generate");
  const showLayout = byId("nesting-show");
  const status = byId("nesting-status");
  const svg = byId("nesting-outline");
  const instances = byId("nesting-instance");
  const setViewBounds = installCanvasView(svg, byId("workbench-empty") ? () => {
    clearBed();
    byId("workbench-empty-heading").focus();
  } : null);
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

  function clearBed() {
    cancel();
    state.active = false;
    state.cleared = true;
    save();
    renderWorkspace();
  }

  function revealBed() {
    if (!state.cleared) return;
    state.cleared = false;
    save();
  }

  function hasStock() {
    return state.selectedStock?.geometry_kind === "polygon";
  }

  function syncHeading() {
    if (!state.result) return;
    const qualifier = state.stale ? " · Previous result · Inputs changed"
      : state.previous ? " · Previous result" : "";
    const label = state.result.algorithm === "shelf_baseline_v1" ? "Baseline" : strategyLabel(state.result.algorithm);
    const heading = label + " · Validated" + (state.savedRun ? " · Saved run" : "") + qualifier;
    byId("nesting-heading").textContent = heading;
    const metrics = state.result.metrics;
    const lead = state.result.status === "empty" ? "No instances placed. "
      : state.result.status === "partial" ? "Partial layout. " : "";
    const summary = lead + number.format(metrics.utilization_percent) + "% utilization · " +
      metrics.placed_count + "/" + metrics.requested_count + " placed · " +
      metrics.unplaced_count + " unplaced" +
      (state.result.stock_region ? " · " + number.format(metrics.sheet_area_mm2) + " mm² actual stock area" : "") +
      (state.result.search_complete === false ? " · Search stopped: " + state.result.stop_reason.replaceAll("_", " ") : "");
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
    showLayout.textContent = state.result?.algorithm === "shelf_baseline_v1"
      ? "Show baseline layout" : "Show contour layout";
    generate.hidden = hasStock();
    byId("nesting-preview").hidden = state.cleared || (!active() && !hasStock());
    byId("nesting-inspector").hidden = !active();
    byId("nesting-inspect-link").hidden = !active();
    for (const [key, value] of Object.entries(state.sheet)) form.elements[key].value = value;
    if (state.cleared || (!active() && !hasStock())) return;

    const selected = state.selectedStock;
    const recorded = active() ? state.recordedStock : null;
    const identity = (recorded ? "Recorded stock " + recorded.code + " · revision " + recorded.revision : "") +
      (selected ? (recorded ? " · " : "") + "Selected " + selected.code + " · " + selected.grade +
        " · " + selected.thickness_mm + " mm" : "");
    const lineage = byId("nesting-stock-lineage");
    const source = recorded?.id ?? selected?.id;
    lineage.hidden = !source;
    if (source) lineage.href = "stock-register.html?lineage=" + encodeURIComponent(source);

    const result = active() ? state.result : null;
    const sheet = result?.sheet ?? { width_mm: selected.width_mm, height_mm: selected.height_mm };
    const dimensions = number.format(sheet.width_mm) + " × " + number.format(sheet.height_mm) + " mm stock";
    const stockDescription = identity ? dimensions + " · " + identity : dimensions;
    byId("nesting-stock-details").textContent = stockDescription;
    byId("nesting-inspector-stock").textContent = stockDescription;
    const stockOutline = result ? result.stock_region?.outline_mm : selected.geometry.outer;
    const { placements = [], unplaced = [] } = result ?? {};
    const padding = Math.max(sheet.width_mm, sheet.height_mm) * 0.05;
    setViewBounds([-padding, -padding, sheet.width_mm + 2 * padding,
      sheet.height_mm + 2 * padding].join(" "));
    const screenPoints = (points) => points.map(([x, y]) => x + "," + (sheet.height_mm - y)).join(" ");
    svg.replaceChildren(stockOutline
      ? shape("polygon", { class: "nesting-sheet nesting-stock-polygon", points: screenPoints(stockOutline) })
      : shape("rect", { class: "nesting-sheet", x: 0, y: 0, width: sheet.width_mm, height: sheet.height_mm }));
    if (!result) {
      byId("nesting-heading").textContent = "Selected remnant outline";
      byId("nesting-summary").textContent = number.format(selected.net_area_mm2) +
        " mm² actual stock area · Save and solve the job on this remnant.";
      byId("nesting-unplaced").replaceChildren();
      return;
    }
    instances.replaceChildren();
    byId("nesting-instance-field").hidden = !placements.length;
    for (const placement of placements) {
      const id = placement.instance_id;
      const description = partName(placement.part_id) + " · " + id;
      const polygon = shape("polygon", {
        class: "nesting-instance", tabindex: 0, role: "button", "aria-label": description,
        points: screenPoints(placement.outline_mm),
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
          : reason !== "not_placed_by_baseline" ? "Contour search found no placement" : "Baseline found no placement");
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
    if (state.result && !state.cleared) {
      state.previous = true;
      state.active = true;
      save();
      renderWorkspace();
    }
    announce(message, true);
  }

  async function solve(event) {
    event.preventDefault();
    if (hasStock()) {
      announce("Save the job and use Solve saved job for remnant stock.", true);
      return;
    }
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
      state.recordedStock = null;
      state.resultPartNames = null;
      state.active = true;
      state.cleared = false;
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
    else promptImport();
  });
  showLayout.addEventListener("click", () => {
    state.active = true;
    state.cleared = false;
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
    state.cleared = false;
    state.stale = Boolean(historical);
    state.previous = false;
    state.selectedInstance = result.placements[0]?.instance_id;
    state.savedRun = run.id;
    state.savedRunJob = run.job_id;
    state.savedRunName = run.snapshot.job?.name;
    state.recordedStock = run.snapshot.stock;
    state.resultPartNames = Object.fromEntries(run.snapshot.part_metadata.map((part) => [part.part_id, part.filename]));
    save();
    renderWorkspace();
  }

  return {
    active, changed, clearBed, revealBed, hasStock, partControls, render, showPart, loadDraft, applySavedRun,
    showSourceRun(result, run) {
      sourceOnly = true;
      state.selectedStock = null;
      applySavedRun(result, run, run.stale);
    },
    getState: () => state,
    markHistorical: (id) => {
      if (state.savedRun !== id) return;
      state.stale = true;
      save();
      syncHeading();
    },
    setStock(stock, { draftChange = false } = {}) {
      state.selectedStock = stock;
      if (stock && draftChange) {
        state.cleared = false;
        state.sheet.width = String(stock.width_mm);
        state.sheet.height = String(stock.height_mm);
      }
      if (draftChange) changed();
      else save();
      renderWorkspace();
    },
    restore: () => { if (!sourceOnly) state = readNestingState(); },
  };
}
