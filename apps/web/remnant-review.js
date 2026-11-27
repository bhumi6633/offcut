import { apiJSON } from "./planning-api.js";
import { areaLabel, drawRemainder, sourceRunLink } from "./remnant-preview.js";

const rejectedCodes = new Set([
  "attestation_required", "duplicate_stock_code", "invalid_request", "invalid_saved_layout",
  "not_found", "overlapping_retained_pieces", "parent_unavailable",
  "retained_outside_remainder", "revision_conflict", "unsupported_retained_geometry", "unsupported_stock",
]);
const query = new URLSearchParams(location.search);
if (query.has("proposal") || query.has("completion")) setUpReview();
if (query.has("lineage")) setUpLineage(query.get("lineage"));

async function setUpLineage(id) {
  document.body.dataset.remnantReview = "";
  document.getElementById("stock-lineage-panel").hidden = false;
  const status = document.getElementById("lineage-status");
  status.textContent = "Loading confirmed stock ancestry…";
  try {
    const lineage = await apiJSON("/api/stock/" + encodeURIComponent(id) + "/lineage");
    const list = document.getElementById("lineage-stocks");
    for (const stock of lineage.stocks) {
      const row = document.createElement("li");
      row.className = "workbench-card flex flex-col gap-space-xs";
      const heading = document.createElement("strong");
      heading.textContent = stock.code + " · " + stock.status;
      row.append(heading);
      if (stock.parent_origin_mm) {
        const position = document.createElement("p");
        position.textContent = "Local origin in parent: (" + stock.parent_origin_mm.x +
          ", " + stock.parent_origin_mm.y + ") mm";
        const source = document.createElement("a");
        source.href = sourceRunLink(stock.originating_job_id, stock.originating_run_id, stock.originating_algorithm);
        source.className = "text-secondary";
        source.textContent = "Open source run for " + stock.code;
        row.append(position, source);
      }
      list.append(row);
    }
    status.textContent = lineage.truncated ? "Showing the most recent 64 generations." : "Oldest stock first";
  } catch (error) {
    status.textContent = error.message;
  }
}

async function setUpReview() {
  const byId = (id) => document.getElementById(id);
  const panel = byId("remnant-review");
  const svg = byId("remnant-sheet");
  const status = byId("remnant-status");
  const inputs = byId("remnant-inputs");
  const retry = byId("retained-confirm-retry");
  const components = byId("remnant-components");
  const pieces = [];
  let proposal;
  let pending;
  let receipt;
  let reviewed;
  let sending = false;
  let importing;
  let unitlessFile;
  panel.hidden = false;
  document.body.dataset.remnantReview = "";

  function message(text) {
    status.textContent = text;
  }

  function preview() {
    const shapes = receipt?.retained ?? reviewed?.pieces;
    const outlines = shapes ? shapes.map((piece) => piece.placed_outline_mm)
      : pieces.map((piece) => piece.kind === "component"
        ? proposal.nominal.components.find((region) => region.component_id === piece.component_id).outer
        : position(piece));
    drawRemainder(svg, proposal.nominal, outlines);
    const retained = receipt
      ? " · Confirmed retained area " + areaLabel(receipt.retained_area_mm2)
      : reviewed ? " · Validated proposed area " + areaLabel(reviewed.retained_area_mm2) : "";
    byId("remnant-area").textContent = "Nominal area " + areaLabel(proposal.nominal.remainder_area_mm2) + retained;
  }

  function position(piece) {
    const rotated = piece.outline_mm.map(([x, y]) => piece.rotation_deg === 90 ? [-y, x] : [x, y]);
    const minX = Math.min(...rotated.map(([x]) => x));
    const minY = Math.min(...rotated.map(([, y]) => y));
    return rotated.map(([x, y]) => [x - minX + Number(piece.x_mm), y - minY + Number(piece.y_mm)]);
  }

  function refreshControls() {
    inputs.hidden = Boolean(receipt);
    inputs.disabled = Boolean(pending || receipt || !proposal.parent_is_current);
    retry.hidden = !pending || Boolean(receipt);
    retry.disabled = sending;
    byId("retained-zero").hidden = pieces.length > 0;
  }

  function changed() {
    reviewed = null;
    preview();
    refreshControls();
  }

  function add(piece) {
    if (pieces.length >= 16) {
      message("Review up to 16 retained pieces.");
      return;
    }
    pieces.push({ ...piece, code: "", location: "" });
    renderPieces();
    changed();
  }

  function field(label, value, onInput, options = {}) {
    const wrapper = document.createElement("label");
    wrapper.className = "block";
    wrapper.textContent = label + " ";
    const input = document.createElement(options.choices ? "select" : "input");
    input.className = "planning-field";
    if (options.choices) {
      for (const choice of options.choices) input.add(new Option(choice + "°", choice));
    } else {
      input.type = options.number ? "number" : "text";
      if (options.number) { input.step = "any"; input.min = "0"; input.max = "1000000"; }
      else input.maxLength = options.maxLength ?? 64;
    }
    input.value = value;
    input.addEventListener("input", () => { onInput(input.value); changed(); });
    wrapper.append(input);
    return wrapper;
  }

  function renderPieces() {
    const rows = pieces.map((piece, index) => {
      const row = document.createElement("div");
      row.className = "rounded bg-surface-container p-space-sm flex flex-wrap gap-space-xs items-end";
      const title = document.createElement("span");
      title.className = "w-full text-secondary";
      title.textContent = piece.kind === "component" ? piece.component_id : piece.filename;
      row.append(title,
        field("Retained stock code", piece.code, (value) => { piece.code = value; }),
        field("Retained location", piece.location, (value) => { piece.location = value; }, { maxLength: 120 }));
      if (piece.kind === "imported") row.append(
        field("X (mm)", piece.x_mm, (value) => { piece.x_mm = value; }, { number: true }),
        field("Y (mm)", piece.y_mm, (value) => { piece.y_mm = value; }, { number: true }),
        field("Rotation", piece.rotation_deg, (value) => { piece.rotation_deg = Number(value); }, { choices: [0, 90] }),
      );
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "planning-action";
      remove.textContent = "Remove retained piece";
      remove.addEventListener("click", () => { pieces.splice(index, 1); renderPieces(); changed(); });
      row.append(remove);
      return row;
    });
    byId("retained-pieces").replaceChildren(...rows);
  }

  function renderRegions() {
    for (const region of proposal.nominal.components) {
      const row = document.createElement("div");
      row.className = "flex flex-wrap items-center gap-space-xs";
      const text = document.createElement("span");
      text.textContent = region.component_id + " · " + areaLabel(region.area_mm2) +
        (region.hole_count ? " · " + region.hole_count + " hole(s). Import a hole-free subset." : "");
      const addRegion = document.createElement("button");
      addRegion.type = "button";
      addRegion.className = "planning-action";
      addRegion.disabled = Boolean(region.hole_count);
      addRegion.textContent = "Retain " + region.component_id;
      addRegion.addEventListener("click", () => add({ kind: "component", component_id: region.component_id }));
      row.append(text, addRegion);
      components.append(row);
    }
  }

  function dataPieces() {
    return pieces.map((piece) => {
      if (!piece.code.trim()) throw new Error("Enter a unique stock code for each retained piece.");
      if (piece.kind === "imported") {
        if (piece.x_mm === "" || piece.y_mm === "") throw new Error("Enter both alignment coordinates.");
        return { ...piece, x_mm: Number(piece.x_mm), y_mm: Number(piece.y_mm) };
      }
      return piece;
    });
  }

  async function importOutline(file, units) {
    importing?.abort();
    const controller = new AbortController();
    importing = controller;
    byId("retained-units").hidden = true;
    const form = new FormData();
    form.append("file", file);
    if (units) form.append("units", units);
    message("Inspecting retained outline…");
    try {
      const response = await fetch("/api/parts/import-dxf", { method: "POST", body: form, signal: controller.signal });
      const result = await response.json();
      if (pending || receipt || importing !== controller) return;
      if (!response.ok) {
        if (result.code === "missing_units") {
          unitlessFile = file;
          byId("retained-units").hidden = false;
        }
        throw new Error(result.message);
      }
      unitlessFile = null;
      add({ kind: "imported", filename: result.filename, outline_mm: result.outline_mm,
        rotation_deg: 0, x_mm: "0", y_mm: "0" });
      message("Outline imported. Set its position on the parent sheet.");
    } catch (error) {
      if (!pending && importing === controller) message(error.message);
    }
  }

  function showReceipt(result) {
    receipt = result;
    const box = byId("remnant-completion");
    box.hidden = false;
    box.replaceChildren();
    const title = document.createElement("p");
    title.textContent = "Parent consumed · " + result.retained.length + " confirmed retained piece(s) · " +
      areaLabel(result.retained_area_mm2);
    const note = document.createElement("p");
    note.textContent = "Confirmation recorded " + new Date(result.confirmed_at).toLocaleString() +
      " by physical user attestation. Other nominal material was not retained.";
    box.append(title, note);
    if (result.notes) {
      const confirmationNotes = document.createElement("p");
      confirmationNotes.textContent = "Confirmation notes · " + result.notes;
      if (/^simulated physical confirmation\b/i.test(result.notes)) {
        const simulation = document.createElement("strong");
        simulation.className = "workbench-badge";
        simulation.textContent = "Simulated physical confirmation";
        box.prepend(simulation);
      }
      box.append(confirmationNotes);
    }
    const list = document.createElement("ul");
    for (const piece of result.retained) {
      const row = document.createElement("li");
      row.textContent = piece.code + " · " + areaLabel(piece.area_mm2) + (piece.location ? " · " + piece.location : "");
      const lineage = document.createElement("a");
      lineage.className = "text-secondary";
      lineage.href = "stock-register.html?lineage=" + encodeURIComponent(piece.stock_id);
      lineage.textContent = "View generation history for " + piece.code;
      row.append(" · ", lineage);
      list.append(row);
    }
    box.append(list);
    refreshControls();
    preview();
  }

  async function sendConfirmation() {
    if (!pending || sending) return;
    sending = true;
    refreshControls();
    message("Confirming physical stock use…");
    try {
      const result = await apiJSON("/api/remnants/proposals/" + proposal.id + "/confirm", {
        method: "POST", data: pending,
      });
      localStorage.removeItem(storageKey());
      pending = null;
      showReceipt(result);
      history.replaceState(null, "", "stock-register.html?completion=" + result.id);
      message("Confirmed. Refresh stock inventory from the stock library.");
    } catch (error) {
      if ([400, 404, 409, 413, 422].includes(error.status) && rejectedCodes.has(error.code)) {
        localStorage.removeItem(storageKey());
        pending = null;
        if (error.code === "parent_unavailable" || error.code === "revision_conflict") proposal.parent_is_current = false;
        message(error.message);
      } else {
        message("Confirmation outcome is unknown. Retry the original confirmation before starting another attempt.");
      }
    } finally {
      sending = false;
      refreshControls();
    }
  }

  const storageKey = () => "offcut-pending-confirmation:" + proposal.id;
  try {
    message("Loading the saved material proposal…");
    if (query.has("completion")) {
      receipt = await apiJSON("/api/remnants/completions/" + encodeURIComponent(query.get("completion")));
    }
    const id = receipt?.proposal_id ?? query.get("proposal");
    proposal = await apiJSON("/api/remnants/proposals/" + encodeURIComponent(id));
    byId("remnant-source").textContent = proposal.parent_code + " · revision " + proposal.parent_revision +
      " · " + (proposal.historical_run ? "Historical run " : "Saved run ") + proposal.run_id;
    byId("remnant-source-run").href = sourceRunLink(proposal.job_id, proposal.run_id, proposal.algorithm);
    if (receipt) {
      showReceipt(receipt);
      message("");
      return;
    }
    pending = JSON.parse(localStorage.getItem(storageKey()) || "null");
    if (pending) {
      pieces.push(...pending.pieces);
      renderPieces();
    }
    renderRegions();
    preview();
    refreshControls();
    message(pending ? "An earlier confirmation is pending. Retry the original attempt."
      : proposal.parent_is_current ? "" : "The parent revision is unavailable for confirmation.");
  } catch (error) {
    inputs.disabled = true;
    message(error.message);
    return;
  }

  byId("retained-file").addEventListener("change", (event) => {
    const file = event.target.files[0];
    event.target.value = "";
    if (file) importOutline(file);
  });
  byId("retained-retry").addEventListener("click", () => {
    if (unitlessFile) importOutline(unitlessFile, byId("retained-unit").value);
  });
  byId("retained-check").addEventListener("click", async () => {
    try {
      const request = { pieces: dataPieces() };
      const signature = JSON.stringify(request);
      message("Checking material containment…");
      const result = await apiJSON("/api/remnants/proposals/" + proposal.id + "/validate", {
        method: "POST", data: request,
      });
      if (pending || receipt || signature !== JSON.stringify({ pieces: dataPieces() })) return;
      reviewed = result;
      preview();
      message("Retained outlines fit the nominal remainder.");
    } catch (error) { message(error.message); }
  });
  byId("retained-confirm").addEventListener("click", () => {
    if (pending || receipt || !proposal.parent_is_current) return;
    try {
      const earlier = JSON.parse(localStorage.getItem(storageKey()) || "null");
      if (earlier) {
        pending = earlier;
        pieces.splice(0, pieces.length, ...pending.pieces);
        renderPieces();
        preview();
        refreshControls();
        message("An earlier confirmation is pending. Retry the original attempt.");
        return;
      }
      const pieceData = dataPieces();
      const attestation = Object.fromEntries([...inputs.querySelectorAll("input[type=checkbox]")]
        .map((item) => [item.name, item.name === "zero_retained" && pieces.length ? false : item.checked]));
      if (Object.entries(attestation).some(([name, value]) => !value && (name !== "zero_retained" || !pieces.length))) {
        message("Check each physical confirmation statement before continuing.");
        return;
      }
      const request = {
        pieces: pieceData, attestation, notes: byId("retained-notes").value.trim(),
        idempotency_key: crypto.randomUUID(),
      };
      localStorage.setItem(storageKey(), JSON.stringify(request));
      pending = request;
      importing?.abort();
      sendConfirmation();
    } catch (error) { message(error.message); }
  });
  retry.addEventListener("click", sendConfirmation);
}
