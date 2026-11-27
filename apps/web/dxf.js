import { setupLayoutExport } from "./layout-export.js";
import { setUpRemnantInspector } from "./remnant-inspector.js";
import { createJobs } from "./jobs.js";
import { createNesting } from "./nesting.js";

import { importedStorageKey, readImportedState } from "./nesting-state.js";
const byId = (id) => document.getElementById(id);
const uploadButton = byId("dxf-upload");
const fileInput = byId("dxf-file");
const status = byId("dxf-status");
const unitsForm = byId("dxf-units");
const unitChoice = byId("dxf-unit-choice");
const queue = byId("dxf-parts");
const preview = byId("dxf-preview");
const inspector = byId("dxf-inspector");
const demos = document.querySelectorAll("[data-dxf-demo]");
const outline = byId("dxf-outline");
const formatter = new Intl.NumberFormat("en", { maximumSignificantDigits: 9 });

let state = readImportedState();
let pendingFile = null;
let activeRequest = null;
const nesting = createNesting(() => state.parts, render, () => {
  announce("Import a DXF part before generating a baseline layout.");
  uploadButton.focus();
});
setupLayoutExport(nesting.getState);

function saveParts() {
  try {
    sessionStorage.setItem(importedStorageKey, JSON.stringify(state));
    return true;
  } catch {
    return false;
  }
}

function announce(message, isError = false) {
  status.hidden = !message;
  status.classList.toggle("text-error", isError);
  status.classList.toggle("text-on-surface-variant", !isError);
  status.textContent = message;
}

function selectPart(index) {
  activeRequest?.abort();
  activeRequest = null;
  pendingFile = null;
  uploadButton.removeAttribute("aria-busy");
  unitsForm.hidden = true;
  nesting.showPart();
  state.selected = index;
  const saved = saveParts();
  announce(saved ? "" : "Session storage is unavailable. The selection is temporary.", !saved);
  render();
}

function queueButton(label, index, selected) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "bg-surface-container p-space-sm rounded shadow-sm text-left break-all hover:bg-surface-container-high";
  button.classList.toggle("text-secondary-fixed", selected);
  button.setAttribute("aria-pressed", String(selected));
  button.textContent = label;
  button.addEventListener("click", () => {
    selectPart(index);
    // The queue is rebuilt when the selection changes.
    const row = queue.children[index ?? state.parts.length];
    (row?.querySelector("button") ?? row)?.focus();
  });
  return button;
}

function render() {
  const part = state.parts[state.selected];
  queue.hidden = state.parts.length === 0;
  queue.replaceChildren();
  state.parts.forEach((item, index) => {
    const row = document.createElement("div");
    row.className = "flex flex-col gap-space-xs";
    row.append(queueButton(item.filename + " · Imported DXF", index,
      index === state.selected && !nesting.active()), nesting.partControls(item, index));
    queue.append(row);
  });
  if (state.parts.length) {
    queue.append(queueButton("Show demo layout", null, !part && !nesting.active()));
  }
  const showReal = Boolean(part) || nesting.active() || nesting.hasStock();
  inspector.hidden = !part || nesting.active();
  preview.hidden = inspector.hidden || nesting.hasStock();
  demos.forEach((element) => { element.hidden = showReal; });
  byId("dxf-queue-label").textContent = showReal ? "IMPORTED DXF" : "DEMO QUEUE (4 ENTRIES)";
  nesting.render();
  document.dispatchEvent(new Event("offcut:nesting-render"));
  if (!part) return;

  byId("dxf-preview-filename").textContent = part.filename;
  byId("dxf-inspector-filename").textContent = part.filename;
  byId("dxf-area").textContent = formatter.format(part.area_mm2) + " mm²";
  byId("dxf-vertices").textContent = formatter.format(part.vertex_count);
  byId("dxf-width").textContent = formatter.format(part.width_mm) + " mm";
  byId("dxf-height").textContent = formatter.format(part.height_mm) + " mm";

  const padding = Math.max(part.width_mm, part.height_mm) * 0.08;
  outline.setAttribute("viewBox", [
    -padding, -padding, part.width_mm + 2 * padding, part.height_mm + 2 * padding,
  ].join(" "));
  outline.querySelector("polygon").setAttribute("points",
    part.outline_mm.map(([x, y]) => x + "," + (part.height_mm - y)).join(" "));
}

function importError(payload) {
  const types = payload.details?.entity_types;
  return payload.message + (types?.length ? " Found " + types.join(", ") + "." : "");
}

async function importFile(file, units) {
  activeRequest?.abort();
  activeRequest = null;
  pendingFile = file;
  unitsForm.hidden = true;
  if (!units) unitChoice.value = "";
  if (file.size > 5 * 1024 * 1024) {
    uploadButton.removeAttribute("aria-busy");
    announce("The DXF file exceeds 5 MiB.", true);
    return;
  }

  const request = new AbortController();
  activeRequest = request;
  uploadButton.setAttribute("aria-busy", "true");
  announce("Uploading and inspecting " + file.name + "…");
  const form = new FormData();
  form.append("file", file);
  if (units) form.append("units", units);

  try {
    const response = await fetch("/api/parts/import-dxf", {
      method: "POST", body: form, signal: request.signal,
    });
    const payload = await response.json();
    if (request !== activeRequest) return;
    if (!response.ok) {
      if (typeof payload.message !== "string") throw new Error("Unexpected API response");
      if (payload.code === "missing_units") unitsForm.hidden = false;
      announce(importError(payload), payload.code !== "missing_units");
      return;
    }

    const ids = new Set(state.parts.map((part, index) => part.part_id ?? "part-" + (index + 1)));
    let next = state.parts.length + 1;
    while (ids.has("part-" + next)) next++;
    state.parts.push({ ...payload, part_id: "part-" + next });
    nesting.changed();
    state.selected = state.parts.length - 1;
    pendingFile = null;
    const saved = saveParts();
    render();
    announce(saved ? "Imported " + payload.filename + "." : "Imported " + payload.filename +
      ". Session storage is unavailable. This part will be lost on navigation.");
  } catch {
    if (request === activeRequest) {
      announce("The import API is unavailable. Start Offcut locally and retry.", true);
    }
  } finally {
    if (request === activeRequest) {
      activeRequest = null;
      uploadButton.removeAttribute("aria-busy");
    }
  }
}

uploadButton.addEventListener("click", () => fileInput.click());
fileInput.addEventListener("change", () => {
  const file = fileInput.files[0];
  fileInput.value = "";
  if (file) importFile(file);
});
unitsForm.addEventListener("submit", (event) => {
  event.preventDefault();
  if (pendingFile && unitChoice.value) importFile(pendingFile, unitChoice.value);
});
uploadButton.addEventListener("dragover", (event) => {
  if (!event.dataTransfer.types.includes("Files")) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = "copy";
  uploadButton.setAttribute("data-drag-over", "");
});
uploadButton.addEventListener("dragleave", (event) => {
  if (!uploadButton.contains(event.relatedTarget)) uploadButton.removeAttribute("data-drag-over");
});
uploadButton.addEventListener("drop", (event) => {
  event.preventDefault();
  uploadButton.removeAttribute("data-drag-over");
  const file = event.dataTransfer.files[0];
  if (file) importFile(file);
});
window.addEventListener("pagehide", clearPendingImport);
window.addEventListener("pageshow", (event) => {
  if (event.persisted) {
    state = readImportedState();
    nesting.restore();
    render();
  }
});

function clearPendingImport() {
  activeRequest?.abort();
  activeRequest = null;
  uploadButton.removeAttribute("aria-busy");
  pendingFile = null;
  unitsForm.hidden = true;
  announce("");
}

render();
setUpRemnantInspector(nesting);
uploadButton.disabled = false;

if (byId("jobs-panel")) {
  createJobs({
    getParts: () => state.parts,
    nesting,
    replaceDraft(job, parts) {
      clearPendingImport();
      state = { parts, selected: parts.length ? 0 : null };
      nesting.loadDraft(job);
      saveParts();
      render();
    },
  });
}
