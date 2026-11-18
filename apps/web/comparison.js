import { makeNestingRequest, readImportedState, readNestingState, saveNestingState, strategyLabel } from "./nesting-state.js";

const key = "offcut-layout-comparison";
const byId = (id) => document.getElementById(id);
const run = byId("compare-run");
const apply = byId("compare-apply");
const status = byId("compare-status");
const cards = byId("compare-cards");
const svgNamespace = "http://www.w3.org/2000/svg";
const number = new Intl.NumberFormat("en", { maximumSignificantDigits: 6 });
const signed = new Intl.NumberFormat("en", { maximumSignificantDigits: 6, signDisplay: "exceptZero" });
const limitLabels = {
  geometry_limit: "Geometry limit · contour search skipped",
  construction_budget: "Candidate construction limit reached",
  evaluation_budget: "Candidate evaluation limit reached",
  deadline: "Time limit reached",
};
let pending = null;
let saved = restore();

function restore() {
  try {
    return JSON.parse(sessionStorage.getItem(key) || "null");
  } catch {
    return null;
  }
}

function request() {
  return makeNestingRequest(readImportedState().parts, readNestingState());
}

function persist() {
  try {
    sessionStorage.setItem(key, JSON.stringify(saved));
  } catch {
    // The comparison can still be used on this page.
  }
}

function message(text, error = false) {
  status.textContent = text;
  status.classList.toggle("text-error", error);
}

function element(tag, className, text) {
  const item = document.createElement(tag);
  item.className = className;
  if (text !== undefined) item.textContent = text;
  return item;
}

function shape(tag, attrs) {
  const item = document.createElementNS(svgNamespace, tag);
  for (const [name, value] of Object.entries(attrs)) item.setAttribute(name, value);
  item.setAttribute("vector-effect", "non-scaling-stroke");
  return item;
}

function draw(svg, strategy) {
  const { width_mm: width, height_mm: height } = strategy.sheet;
  const padding = Math.max(width, height) * 0.05;
  svg.setAttribute("viewBox", [-padding, -padding, width + 2 * padding, height + 2 * padding].join(" "));
  svg.setAttribute("aria-label", strategyLabel(strategy.algorithm) + " layout, CAD Y up");
  const stock = strategy.stock_region?.outline_mm;
  svg.replaceChildren(stock
    ? shape("polygon", { class: "compare-sheet nesting-stock-polygon",
        points: stock.map(([x, y]) => x + "," + (height - y)).join(" ") })
    : shape("rect", { class: "compare-sheet", width, height }));
  for (const placement of strategy.placements) {
    svg.append(shape("polygon", {
      class: "compare-part",
      points: placement.outline_mm.map(([x, y]) => x + "," + (height - y)).join(" "),
    }));
  }
}

function card(name, strategy, stale) {
  const article = element("article", "rounded bg-surface-container p-space-lg shadow-sm flex flex-col gap-space-sm");
  const header = element("div", "flex flex-wrap items-center justify-between gap-space-xs");
  header.append(element("h3", "font-headline-md text-headline-md text-on-surface", strategyLabel(strategy.algorithm)));
  if (strategy.algorithm === saved.result.recommended_algorithm) {
    header.append(element("span", "rounded bg-secondary-container text-on-secondary px-2 py-0.5", "Recommended"));
  }
  const svg = shape("svg", { class: "w-full h-36 bg-surface-container-lowest rounded", role: "img" });
  draw(svg, strategy);

  const metrics = strategy.metrics;
  const values = [
    ["Placed / requested", metrics.placed_count + " / " + metrics.requested_count],
    ["Utilization", number.format(metrics.utilization_percent) + "%"],
    ["Occupied height", number.format(metrics.occupied_height_mm) + " mm"],
    ["Solve", number.format(strategy.solve_duration_ms) + " ms"],
    ["Validation", number.format(strategy.validation_duration_ms) + " ms"],
    ["Candidates evaluated", strategy.candidate_evaluations],
  ];
  const details = element("dl", "grid grid-cols-2 gap-space-xs font-mono-coordinate text-mono-coordinate");
  for (const [label, value] of values) {
    const metric = element("div", "p-space-xs bg-surface-container-low rounded");
    metric.append(element("dt", "text-outline", label), element("dd", "text-on-surface", value));
    details.append(metric);
  }
  const button = element("button", "w-full py-2 rounded bg-surface-container-high text-secondary",
    "Select " + strategyLabel(strategy.algorithm));
  button.type = "button";
  button.dataset.strategy = name;
  button.setAttribute("aria-pressed", String(saved.selected === name));
  button.addEventListener("click", () => {
    saved.selected = name;
    persist();
    render();
    cards.querySelector('[data-strategy="' + name + '"]').focus();
  });
  const search = strategy.search_complete ? "Search complete" : limitLabels[strategy.stop_reason];
  article.append(header, svg, details, element("p", "text-on-surface-variant",
    "Validated · " + search + (stale ? " · Previous inputs" : "")), button);
  return article;
}

function renderIrregular(state) {
  const result = state.result?.algorithm === "contour_stock_v2" ? state.result : null;
  run.disabled = true;
  apply.disabled = true;
  byId("compare-results").hidden = false;
  byId("compare-actions").hidden = true;
  message("Save and solve the job in the workspace to run the contour strategy against the selected remnant.");
  byId("compare-deltas").textContent = "Shelf baseline · Not applicable to polygon stock.";
  const rows = [];
  const baseline = element("article", "rounded bg-surface-container p-space-lg",
    "Shelf baseline · Not applicable");
  rows.push(baseline);
  if (result) {
    const metrics = result.metrics;
    const qualifier = state.stale || state.recordedStock?.id !== state.selectedStock?.id ? " · Previous result" : "";
    rows.push(element("article", "rounded bg-surface-container p-space-lg",
      "Contour on remnant · Validated" + qualifier + " · " + number.format(metrics.utilization_percent) +
      "% utilization · " + metrics.placed_count + " / " + metrics.requested_count + " placed · " +
      number.format(metrics.sheet_area_mm2) + " mm² stock · " +
      number.format(result.solve_duration_ms) + " ms solve · " +
      number.format(result.validation_duration_ms) + " ms validation · " +
      result.candidate_evaluations + " candidates" +
      (result.search_complete ? "" : " · " + (limitLabels[result.stop_reason] || result.stop_reason))));
    byId("compare-preview-name").textContent = "Contour on remnant preview" + qualifier;
    draw(byId("compare-preview"), result);
  } else {
    byId("compare-preview-name").textContent = "No validated contour result for this stock.";
    byId("compare-preview").replaceChildren();
  }
  cards.replaceChildren(...rows);
}

function render() {
  const state = readNestingState();
  if (state.selectedStock?.geometry_kind === "polygon") {
    renderIrregular(state);
    return;
  }
  const body = request();
  const stale = saved && saved.signature !== JSON.stringify(body);
  run.disabled = !body.parts.length;
  byId("compare-results").hidden = byId("compare-actions").hidden = !saved;
  if (!saved) {
    message(body.parts.length ? "" : "Import DXF parts in the workspace first.");
    return;
  }
  if (stale) message("Previous comparison · Workspace inputs changed. Run a fresh comparison to apply a result.");
  else if (saved.failed) message("Showing the previous comparison for these inputs.", true);
  else message("");
  apply.disabled = stale;
  cards.replaceChildren(card("shelf", saved.result.shelf, stale), card("contour", saved.result.contour, stale));
  const changes = saved.result.contour_minus_shelf;
  byId("compare-deltas").textContent = "Contour minus shelf · " +
    signed.format(changes.utilization_percentage_points) + " percentage points · " +
    signed.format(changes.placed_area_mm2) + " mm² placed · " + signed.format(changes.placed_count) + " instances";
  const selection = saved.result[saved.selected];
  const label = strategyLabel(selection.algorithm);
  byId("compare-preview-name").textContent = label + " preview";
  byId("compare-selection").textContent = label + " selected";
  draw(byId("compare-preview"), selection);
}

run.addEventListener("click", async () => {
  if (readNestingState().selectedStock?.geometry_kind === "polygon") return;
  pending?.abort();
  const controller = new AbortController();
  pending = controller;
  run.setAttribute("aria-busy", "true");
  const signature = JSON.stringify(request());
  message("Comparing and validating both strategies…");
  try {
    const response = await fetch("/api/nesting/compare", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: signature, signal: controller.signal,
    });
    const payload = await response.json();
    if (pending !== controller || signature !== JSON.stringify(request())) return;
    if (!response.ok) {
      throw new Error(payload.issues?.[0]?.message || (payload.code === "layout_validation_failed"
        ? "Independent layout validation failed." : "The comparison API is unavailable."));
    }
    if (payload.shelf?.validation_status !== "validated" || payload.contour?.validation_status !== "validated") {
      throw new Error("The API did not return two validated results.");
    }
    saved = {
      signature, result: payload, selected: payload.recommended_algorithm === payload.contour.algorithm ? "contour" : "shelf",
    };
    persist();
    render();
  } catch (error) {
    if (pending === controller) {
      if (saved) {
        saved.failed = true;
        persist();
      }
      const reason = error instanceof TypeError ? "The comparison API is unavailable." : error.message;
      message(reason + (saved ? " Showing the previous comparison." : ""), true);
    }
  } finally {
    if (pending === controller) {
      pending = null;
      run.removeAttribute("aria-busy");
    }
  }
});

apply.addEventListener("click", () => {
  if (readNestingState().selectedStock?.geometry_kind === "polygon") return;
  if (!saved || saved.signature !== JSON.stringify(request())) {
    render();
    return;
  }
  const result = saved.result[saved.selected];
  const state = readNestingState();
  const applied = saveNestingState({
    ...state, result, active: true, stale: false, previous: false, savedRun: null, savedRunJob: null, resultPartNames: null, recordedStock: null,
    selectedInstance: result.placements[0]?.instance_id,
  });
  if (applied) location.href = "workspace.html";
  else message("Session storage is unavailable. The selected layout could not be applied.", true);
});

window.addEventListener("pagehide", () => {
  pending?.abort();
  pending = null;
  run.removeAttribute("aria-busy");
});
window.addEventListener("pageshow", (event) => {
  if (event.persisted) {
    saved = restore();
    render();
  }
});
render();
