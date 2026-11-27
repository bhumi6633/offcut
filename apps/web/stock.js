import { apiJSON } from "./planning-api.js";
import { areaLabel, drawRemainder, sourceRunLink } from "./remnant-preview.js";

const byId = (id) => document.getElementById(id);
const size = 20;
const filters = byId("stock-filters");

if (filters) {
  const list = byId("stock-list");
  const status = byId("stock-status");
  const previous = byId("stock-previous");
  const next = byId("stock-next");
  let offset = 0;
  let pending;

  function card(stock) {
    const article = document.createElement("article");
    article.className = "workbench-card flex flex-col gap-space-xs";
    const heading = document.createElement("h3");
    heading.className = "font-headline-md text-on-surface";
    heading.textContent = stock.code;
    const dimensions = document.createElement("p");
    dimensions.textContent = (stock.geometry_kind === "polygon" ? "Bounds " : "") + stock.width_mm + " × " + stock.height_mm + " mm · " +
      stock.grade + " · " + stock.thickness_mm + " mm";
    const location = document.createElement("p");
    location.textContent = (stock.location || "No location") + " · " + stock.status;
    const badge = document.createElement("small");
    badge.className = "workbench-badge";
    badge.dataset.state = stock.status;
    badge.textContent = stock.status;
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "workbench-stock-thumbnail");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", stock.geometry_kind === "polygon" ? "Confirmed retained outline" : "Rectangular sheet outline");
    drawRemainder(svg, {
      width_mm: stock.width_mm, height_mm: stock.height_mm, components: [], placed_outlines_mm: [],
      stock_outline_mm: stock.geometry_kind === "polygon" ? stock.geometry?.outer : null,
    });
    article.append(heading, badge, svg, dimensions, location);
    if (stock.geometry_kind === "polygon") {
      const description = document.createElement("p");
      description.textContent = "Confirmed polygon remnant · " + areaLabel(stock.net_area_mm2) +
        " usable outline";
      const supported = Array.isArray(stock.geometry?.outer) && stock.geometry.outer.length >= 3 && stock.parent_origin_mm;
      let load;
      if (supported && stock.status === "available") {
        load = document.createElement("a");
        load.href = "workspace.html?stock=" + encodeURIComponent(stock.id);
      } else {
        load = document.createElement("button");
        load.type = "button";
        load.disabled = true;
        description.textContent += supported ? " · Stock is " + stock.status : " · Unsupported stock geometry";
      }
      load.className = "planning-action self-start";
      load.textContent = "Load to nest bed";
      const source = document.createElement("a");
      source.className = "text-secondary";
      source.href = sourceRunLink(stock.originating_job_id, stock.originating_run_id, stock.originating_algorithm);
      source.textContent = "Open source saved run";
      const genealogy = document.createElement("a");
      genealogy.href = "stock-register.html?lineage=" + encodeURIComponent(stock.id);
      genealogy.className = "text-secondary";
      genealogy.textContent = "View stock generation history";
      article.append(description, load, source, genealogy);
    } else if (stock.status !== "consumed") {
      const edit = document.createElement("a");
      edit.className = "text-secondary";
      edit.href = "stock-register.html?id=" + encodeURIComponent(stock.id);
      edit.textContent = "Edit sheet";
      article.append(edit);
    }
    const completionId = stock.completion_id || stock.consumed_completion_id;
    if (completionId) {
      const lineage = document.createElement("a");
      lineage.className = "text-secondary";
      lineage.href = "stock-register.html?completion=" + completionId;
      lineage.textContent = "View physical confirmation";
      article.append(lineage);
    }
    if (stock.status === "available") {
      const archive = document.createElement("button");
      archive.className = "planning-action self-start";
      archive.type = "button";
      archive.textContent = "Archive sheet";
      archive.addEventListener("click", async () => {
        archive.disabled = true;
        try {
          await apiJSON("/api/stock/" + stock.id + "/archive", { method: "POST", data: { revision: stock.revision } });
          await load();
        } catch (error) {
          status.textContent = error.message;
          archive.disabled = false;
        }
      });
      article.append(archive);
    }
    return article;
  }

  async function load() {
    pending?.abort();
    const controller = new AbortController();
    pending = controller;
    const query = new URLSearchParams({ limit: size + 1, offset });
    for (const [name, value] of new FormData(filters)) {
      if (value.trim()) query.set(name, value.trim());
    }
    status.textContent = "Loading stock…";
    try {
      const rows = await apiJSON("/api/stock?" + query, { signal: controller.signal });
      if (pending !== controller) return;
      if (!rows.length && offset > 0) {
        offset = Math.max(0, offset - size);
        return load();
      }
      const visible = rows.slice(0, size);
      list.replaceChildren(...visible.map(card));
      status.textContent = visible.length
        ? "Showing sheets " + (offset + 1) + "–" + (offset + visible.length) + "."
        : "No saved sheets match these filters.";
      previous.hidden = offset === 0;
      next.hidden = rows.length <= size;
    } catch (error) {
      if (pending === controller) status.textContent = error.message;
    }
  }

  filters.addEventListener("submit", (event) => {
    event.preventDefault();
    offset = 0;
    load();
  });
  previous.addEventListener("click", () => { offset -= size; load(); });
  next.addEventListener("click", () => { offset += size; load(); });
  load();
}

const editor = byId("sheet-form");
if (editor) {
  let id = new URLSearchParams(location.search).get("id");
  let revision;
  let dirty = false;
  const status = byId("sheet-status");
  const reload = byId("sheet-reload");
  const submit = byId("sheet-submit");

  function display(stock) {
    for (const control of editor.elements) {
      if (control.name) control.value = stock[control.name] ?? "";
    }
    id = stock.id;
    revision = stock.revision;
    dirty = false;
    byId("sheet-heading").textContent = "Edit rectangular sheet";
    reload.hidden = false;
  }

  async function load() {
    submit.disabled = true;
    try {
      display(await apiJSON("/api/stock/" + encodeURIComponent(id)));
      status.textContent = "Loaded saved sheet.";
    } catch (error) {
      status.textContent = error.message;
    } finally {
      submit.disabled = !revision;
    }
  }

  editor.addEventListener("input", () => { dirty = true; });
  reload.addEventListener("click", () => {
    if (!dirty || confirm("Replace unsaved fields with the saved sheet?")) load();
  });
  editor.addEventListener("submit", async (event) => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(editor));
    data.width_mm = Number(data.width_mm);
    data.height_mm = Number(data.height_mm);
    if (id) data.revision = revision;
    submit.disabled = true;
    try {
      const stock = await apiJSON(id ? "/api/stock/" + id : "/api/stock", { method: id ? "PUT" : "POST", data });
      display(stock);
      history.replaceState(null, "", "stock-register.html?id=" + encodeURIComponent(id));
      status.textContent = "Saved " + stock.code + ".";
    } catch (error) {
      status.textContent = error.message;
    } finally {
      submit.disabled = false;
    }
  });
  if (id) load();
}
