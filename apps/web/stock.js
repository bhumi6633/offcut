import { apiJSON } from "./planning-api.js";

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
    article.className = "rounded bg-surface-container p-space-md flex flex-col gap-space-xs";
    const heading = document.createElement("h3");
    heading.className = "font-headline-md text-on-surface";
    heading.textContent = stock.code;
    const dimensions = document.createElement("p");
    dimensions.textContent = stock.width_mm + " × " + stock.height_mm + " mm · " +
      stock.grade + " · " + stock.thickness_mm + " mm";
    const location = document.createElement("p");
    location.textContent = (stock.location || "No location") + " · " + stock.status;
    const edit = document.createElement("a");
    edit.className = "text-secondary";
    edit.href = "stock-register.html?id=" + encodeURIComponent(stock.id);
    edit.textContent = "Edit sheet";
    article.append(heading, dimensions, location, edit);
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
