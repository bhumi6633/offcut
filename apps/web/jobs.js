import { createStockComparison } from "./stock-comparison.js";
import { apiJSON } from "./planning-api.js";
import { makeNestingRequest } from "./nesting-state.js";

const key = "offcut-job-draft";
const metadataKeys = [
  "source_units", "resolved_units", "mm_per_source_unit", "source_origin_mm", "translation_mm", "warnings",
];

function restore() {
  try {
    return JSON.parse(sessionStorage.getItem(key) || "null") ?? {};
  } catch {
    return {};
  }
}

async function hydrate(parts) {
  return Promise.all(parts.map(async (part) => {
    const geometry = await apiJSON("/api/geometry/inspect", { method: "POST", data: { vertices_mm: part.outline_mm } });
    return {
      ...part.import_metadata, ...geometry, part_id: part.part_id, filename: part.filename,
      outline_mm: part.outline_mm,
      width_mm: geometry.bounds_mm.max.x - geometry.bounds_mm.min.x,
      height_mm: geometry.bounds_mm.max.y - geometry.bounds_mm.min.y,
    };
  }));
}

export function createJobs({ getParts, nesting, replaceDraft }) {
  const byId = (id) => document.getElementById(id);
  const form = byId("job-draft");
  const jobs = byId("job-choice");
  const runs = byId("job-run-list");
  const stock = form.elements.stock_id;
  const status = byId("job-status");
  const solve = byId("job-solve");
  const save = byId("job-save");
  const strategy = byId("job-run-strategy");
  let info = restore();
  let shownRun = null;
  let busy = false;
  let stockRows = [];
  let stockRequest = null;
  let stockLink = new URLSearchParams(location.search).get("stock");

  const comparison = byId("stock-comparison-panel") ? createStockComparison(
    () => ({ id: info.id, revision: info.revision, clean: !busy && !dirty() && getParts().length > 0 }),
    (item, operation) => {
      if (busy || dirty()) return false;
      stockRequest?.abort();
      stockRequest = null;
      stockRows = [item, ...stockRows.filter((row) => row.id !== item.id)];
      info.comparisonStock = { id: item.id, operation };
      displayStock(item.id);
      nesting.setStock(item, { draftChange: true });
      return true;
    },
  ) : null;

  function fields() {
    return {
      name: form.elements.name.value, grade: form.elements.grade.value,
      thickness_mm: form.elements.thickness_mm.value, stock_id: stock.value || null,
    };
  }

  function payload() {
    const parts = getParts();
    const request = makeNestingRequest(parts, nesting.getState());
    return {
      ...fields(), ...request,
      parts: request.parts.map((part, index) => ({
        ...part, filename: parts[index].filename,
        import_metadata: Object.fromEntries(metadataKeys.map((name) => [name, parts[index][name]])),
      })),
    };
  }

  const signature = () => JSON.stringify(payload());

  function dirty() {
    if (info.id) return info.clean !== signature();
    const data = fields();
    return Boolean(getParts().length || data.name || data.grade || data.thickness_mm || data.stock_id ||
      JSON.stringify(nesting.getState().sheet) !== JSON.stringify({ width: "200", height: "120", margin: "0", spacing: "0" }));
  }

  function remember() {
    info.fields = fields();
    try {
      sessionStorage.setItem(key, JSON.stringify(info));
    } catch {
      // The saved database job can still be reopened from the list.
    }
  }

  function update() {
    const unsaved = dirty();
    byId("job-draft-status").textContent = info.id
      ? (unsaved ? "Unsaved changes · Save before solving." : "Saved draft · revision " + info.revision)
      : (unsaved ? "Unsaved draft" : "No job open");
    byId("job-runs").hidden = !info.id;
    byId("job-reload").hidden = byId("job-copy").hidden = !info.id;
    solve.disabled = busy || !info.id || unsaved || !getParts().length;
    save.disabled = busy;
    byId("job-open").disabled = busy;
    byId("job-reload").disabled = busy;
    byId("job-copy").disabled = busy;
    byId("job-run-open").disabled = busy;
    const irregular = nesting.hasStock();
    const mode = byId("job-mode");
    mode.options[0].textContent = irregular ? "Contour on remnant" : "Compare shelf and contour";
    mode.options[1].disabled = irregular;
    if (irregular) mode.value = "comparison";
    byId("nesting-form").elements.width.readOnly = Boolean(stock.value);
    byId("nesting-form").elements.height.readOnly = Boolean(stock.value);
    comparison?.update();
  }

  function displayStock(selected) {
    stock.replaceChildren(new Option("Manual sheet dimensions", ""));
    for (const item of stockRows) {
      const label = item.geometry_kind === "polygon"
        ? item.code + " · polygon remnant · " + item.net_area_mm2 + " mm²"
        : item.code + " · " + item.width_mm + " × " + item.height_mm + " mm";
      stock.add(new Option(label, item.id));
    }
    if (selected && !stockRows.some((item) => item.id === selected)) {
      stock.add(new Option("Saved sheet · verify availability", selected));
    }
    stock.value = selected ?? "";
  }

  function useFields(data) {
    for (const name of ["name", "grade", "thickness_mm"]) form.elements[name].value = data[name] ?? "";
    displayStock(data.stock_id);
  }

  async function loadJobs() {
    const rows = await apiJSON("/api/jobs?limit=100");
    const selected = info.id || jobs.value;
    jobs.replaceChildren(new Option("Choose job", ""));
    for (const item of rows) jobs.add(new Option(item.name, item.id));
    jobs.value = selected ?? "";
  }

  async function loadRuns(runId) {
    runs.replaceChildren(new Option("Choose run", ""));
    if (!info.id) return;
    const rows = await apiJSON("/api/jobs/" + info.id + "/runs?limit=100");
    for (const row of rows) {
      const label = new Date(row.created_at).toLocaleString() + " · " + row.mode + (row.stale ? " · Historical" : "");
      runs.add(new Option(label, row.id));
    }
    if (runId) runs.value = runId;
  }

  async function loadStock(showMessage = true) {
    stockRequest?.abort();
    const material = fields();
    if (!material.grade.trim() || !material.thickness_mm) {
      if (showMessage) status.textContent = "Enter a material grade and thickness first.";
      return;
    }
    const controller = new AbortController();
    stockRequest = controller;
    const filters = new URLSearchParams({
      grade: material.grade, thickness_mm: material.thickness_mm, status: "available", limit: 100,
    });
    try {
      const rows = await apiJSON("/api/stock?" + filters, { signal: controller.signal });
      if (stockRequest !== controller) return;
      stockRows = rows;
      displayStock(stock.value);
      const current = stockRows.find((item) => item.id === stock.value);
      if (current) nesting.setStock(current);
      const state = nesting.getState();
      if (state.savedRun && stock.value && (!current ||
          (state.recordedStock?.id === current.id && state.recordedStock.revision !== current.revision))) {
        nesting.markHistorical(state.savedRun);
      }
      update();
      if (stock.value && !current) {
        status.textContent = "The selected stock is no longer available or compatible.";
      } else if (showMessage) {
        status.textContent = rows.length ? rows.length + " compatible sheets shown." : "No compatible available sheets.";
      }
    } catch (error) {
      if (stockRequest === controller && showMessage) status.textContent = error.message;
    }
  }

  function adopt(job, parts) {
    stockRows = [];
    useFields(job);
    replaceDraft(job, parts);
    info = { id: job.id, revision: job.revision };
    info.clean = signature();
    shownRun = null;
    byId("job-run-strategy-field").hidden = true;
    remember();
    update();
    loadStock(false);
  }

  async function perform(action) {
    if (busy) return;
    busy = true;
    update();
    try {
      await action();
    } catch (error) {
      status.textContent = error.code === "revision_conflict"
        ? "A newer revision exists. Your draft is intact. Reload saved job or save as a new job."
        : error.message;
    } finally {
      busy = false;
      update();
    }
  }

  async function openJob(id) {
    if (!id || (dirty() && !confirm("Replace the unsaved draft with the saved job?"))) return;
    const before = signature();
    await perform(async () => {
      const job = await apiJSON("/api/jobs/" + id);
      const parts = await hydrate(job.parts);
      if (before !== signature()) {
        status.textContent = "Draft changed while loading. Your edits were kept.";
        return;
      }
      adopt(job, parts);
      await loadRuns(job.current_run_id);
      status.textContent = "Opened " + job.name + ".";
    });
  }

  async function saveJob(copy = false) {
    if (!form.reportValidity()) return;
    const draft = payload();
    const before = JSON.stringify(draft);
    const id = copy ? null : info.id;
    await perform(async () => {
      const selection = info.comparisonStock;
      const update = { ...draft, revision: info.revision };
      if (selection?.id === draft.stock_id) update.stock_comparison_operation_id = selection.operation;
      const job = await apiJSON(id ? "/api/jobs/" + id : "/api/jobs", {
        method: id ? "PUT" : "POST", data: id ? update : draft,
      });
      // Geometry metrics are unchanged by canonical ordering and normalization.
      const currentParts = new Map(getParts().map((part, index) => [part.part_id ?? "part-" + (index + 1), part]));
      if (before === signature()) {
        const parts = job.parts.map((part) => ({
          ...currentParts.get(part.part_id), ...part.import_metadata,
          outline_mm: part.outline_mm, part_id: part.part_id, filename: part.filename,
        }));
        adopt(job, parts);
      } else {
        info = { id: job.id, revision: job.revision, clean: before };
        remember();
      }
      await loadJobs();
      await loadRuns();
      status.textContent = "Saved " + job.name + (dirty() ? ". Newer local edits remain unsaved." : ".");
    });
  }

  function showRun(run) {
    shownRun = run;
    const comparison = Boolean(run.result.shelf);
    byId("job-run-strategy-field").hidden = !comparison;
    const selected = strategy.value === "recommended"
      ? (run.result.recommended_algorithm === "contour_candidate_v1" ? "contour" : "shelf") : strategy.value;
    const result = comparison ? run.result[selected] : run.result;
    const historical = run.stale || dirty();
    nesting.applySavedRun(result, run, historical);
    status.textContent = historical ? "Opened historical run. Its inputs differ from the current draft." : "Opened validated saved run.";
  }

  form.addEventListener("submit", (event) => { event.preventDefault(); saveJob(); });
  form.addEventListener("input", (event) => {
    if (event.target.name === "grade" || event.target.name === "thickness_mm") {
      delete info.comparisonStock;
      stockRequest?.abort();
      stockRequest = null;
      stockRows = [];
      displayStock(null);
      nesting.setStock(null, { draftChange: true });
      return;
    }
    nesting.changed();
  });
  stock.addEventListener("change", () => {
    if (info.comparisonStock?.id !== stock.value) delete info.comparisonStock;
    const selected = stockRows.find((item) => item.id === stock.value);
    nesting.setStock(selected ?? null, { draftChange: true });
  });
  document.addEventListener("offcut:draft-change", () => { remember(); update(); });
  byId("job-stock").addEventListener("click", () => loadStock());
  byId("job-open").addEventListener("click", () => openJob(jobs.value));
  byId("job-reload").addEventListener("click", () => openJob(info.id));
  byId("job-copy").addEventListener("click", () => saveJob(true));
  solve.addEventListener("click", () => perform(async () => {
    if (dirty()) return;
    const started = signature();
    const run = await apiJSON("/api/jobs/" + info.id + "/runs", {
      method: "POST", data: { revision: info.revision, mode: byId("job-mode").value },
    });
    await loadRuns(run.id);
    if (started !== signature()) {
      status.textContent = "The run was saved. Your newer draft selection was kept.";
      return;
    }
    strategy.value = "recommended";
    showRun(run);
  }));
  byId("job-run-open").addEventListener("click", () => perform(async () => {
    if (!runs.value) return;
    const run = await apiJSON("/api/jobs/" + info.id + "/runs/" + runs.value);
    strategy.value = "recommended";
    showRun(run);
  }));
  strategy.addEventListener("change", () => { if (shownRun) showRun(shownRun); });

  async function selectLinkedStock(id) {
    const before = signature();
    try {
      const item = await apiJSON("/api/stock/" + encodeURIComponent(id));
      if (before !== signature()) {
        status.textContent = "Draft changed while loading stock. Select stock again to keep working.";
        return;
      }
      if (item.status !== "available") throw new Error("This stock is " + item.status + ".");
      if (item.geometry_kind !== "polygon" || !item.geometry?.outer?.length || !item.parent_origin_mm) {
        throw new Error("This remnant has unsupported outline or alignment data.");
      }
      const current = fields();
      if ((current.grade.trim() && current.grade.trim().toUpperCase() !== item.grade) ||
          (current.thickness_mm && Number(current.thickness_mm) !== Number(item.thickness_mm))) {
        throw new Error("This remnant is incompatible with the draft material or thickness.");
      }
      form.elements.grade.value = item.grade;
      form.elements.thickness_mm.value = item.thickness_mm;
      stockRows = [item];
      displayStock(item.id);
      nesting.setStock(item, { draftChange: true });
      status.textContent = "Loaded " + item.code + " for planning.";
      history.replaceState(null, "", "workspace.html");
      loadStock(false);
    } catch (error) {
      status.textContent = error.message;
    }
  }

  function initialize() {
    useFields(info.fields ?? {});
    update();
    const savedRun = nesting.getState().savedRun;
    loadJobs().then(() => loadRuns(savedRun)).catch((error) => { status.textContent = error.message; });
    if (info.id && savedRun) {
      apiJSON("/api/jobs/" + info.id + "/runs/" + savedRun).then((run) => {
        if (run.stale) nesting.markHistorical(run.id);
      }).catch(() => {
        nesting.markHistorical(savedRun);
        status.textContent = "Could not confirm the current status of the saved run.";
      });
    }
    if (stockLink) {
      const id = stockLink;
      stockLink = null;
      selectLinkedStock(id);
    } else {
      loadStock(false);
    }
  }
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) {
      info = restore();
      initialize();
    }
  });
  initialize();
}
