import { apiJSON } from "./planning-api.js";
import { areaLabel, drawRemainder, sourceRunLink } from "./remnant-preview.js";

const labels = {
  complete: "All requested instances placed",
  partial: "Partial placement found",
  no_placement: "No placement found within the search budget",
  not_evaluated: "Not evaluated yet",
  failed: "Evaluation failed",
  cancelled: "Evaluation cancelled",
};
const percent = new Intl.NumberFormat("en", { maximumFractionDigits: 2 });

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function thumbnail(stock) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "stock-comparison-thumbnail");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", stock.region.kind === "polygon" ? "Remnant outline" : "Sheet outline");
  drawRemainder(svg, {
    width_mm: stock.width_mm, height_mm: stock.height_mm, stock_outline_mm: stock.region.outline_mm,
    components: [], placed_outlines_mm: [],
  });
  return svg;
}

export function createStockComparison(getJob, choose) {
  const id = (name) => document.getElementById("stock-comparison-" + name);
  const panel = id("panel");
  const open = id("open");
  const choices = id("choices");
  const results = id("results");
  const submit = id("submit");
  const cancel = id("cancel");
  const previous = id("previous");
  const next = id("next");
  const status = id("status");
  let job, group, page, offset, pending;
  let busy = false;
  let timer;
  let generation = 0;
  const selected = new Set();

  function route(suffix = "") {
    return "/api/jobs/" + job.id + "/stock-comparisons" + suffix;
  }

  function render() {
    const current = getJob();
    const canEdit = current?.clean && current.revision === job?.revision;
    submit.disabled = !canEdit || busy || group?.active || (!selected.size && !pending);
    submit.textContent = pending ? "Retry comparison submission" : "Evaluate selected stock";
    cancel.hidden = !group?.active;
    cancel.disabled = busy;
    previous.disabled = busy || !offset;
    next.disabled = busy || page?.next_offset == null;
    id("count").textContent = selected.size + " of 5 selected";
    for (const input of choices.querySelectorAll("input"))
      input.disabled = !canEdit || busy || Boolean(pending) || (!input.checked && selected.size >= 5);

    results.replaceChildren(...(group?.candidates ?? []).map((item) => {
      const card = node("article", "", "stock-comparison-result");
      const kind = item.stock.region.kind === "polygon" ? "Remnant" : "Rectangular sheet";
      card.append(node("h3", item.stock.code, "font-body-bold"), thumbnail(item.stock));
      card.append(node("p", kind + " · " + areaLabel(item.stock.region.area_mm2)));
      const label = item.outcome === "not_evaluated" ? labels[item.outcome] + " · " + item.status : labels[item.outcome];
      card.append(node("p", label + (item.stale || group.job_revision !== current?.revision ? " · Historical" : "")));
      if (item.placed_count != null) card.append(node("p",
        item.placed_count + "/" + item.requested_count + " placed · " +
        percent.format(item.utilization_percent) + "% utilization"));
      if (item.search_stop_reason && item.search_stop_reason !== "completed")
        card.append(node("p", "Search stopped · " + item.search_stop_reason.replaceAll("_", " ")));
      if (item.failure_message) card.append(node("p", item.failure_message));
      if (group.recommended_operation_id === item.operation_id && group.job_revision === current?.revision)
        card.append(node("p", "Recommended among evaluated stock", "text-secondary"));
      if (item.result_run_id) {
        const link = node("a", "Open layout", "text-secondary");
        link.href = sourceRunLink(job.id, item.result_run_id, item.algorithm);
        card.append(link);
      }
      if (item.placed_count > 0 && !item.stale && group.job_revision === current?.revision) {
        const button = node("button", "Use " + item.stock.code + " in draft", "planning-action");
        button.type = "button";
        button.disabled = !canEdit || busy || group.active;
        button.onclick = () => act(async (active) => {
          const stock = await apiJSON(route("/selection/" + item.operation_id), {
            method: "POST", data: { revision: job.revision },
          });
          if (!active()) return;
          if (choose(stock, item.operation_id)) status.textContent = "Stock selected in the draft. Choose Save job to keep the change.";
          else status.textContent = "The draft changed while selecting stock. Your edits were kept.";
        });
        card.append(button);
      }
      return card;
    }));
  }

  function renderChoices() {
    choices.replaceChildren(...page.items.map((item) => {
      const label = node("label", "", "stock-comparison-choice");
      const box = node("input");
      box.type = "checkbox";
      box.checked = selected.has(item.id);
      box.onchange = () => {
        if (box.checked) selected.add(item.id);
        else selected.delete(item.id);
        render();
      };
      label.append(box, node("span", item.code + " · " + (item.region.kind === "polygon" ? "Remnant" : "Sheet") +
        " · " + areaLabel(item.region.area_mm2)));
      return label;
    }));
    if (!page.items.length) choices.textContent = "No compatible available stock on this page.";
  }

  function refresh() {
    clearTimeout(timer);
    if (!group || panel.hidden) return;
    const current = generation;
    const observed = group;
    timer = setTimeout(async () => {
      if (busy) return refresh();
      try {
        const updated = await apiJSON(route("/" + observed.id));
        if (current === generation && group === observed && !busy && JSON.stringify(updated) !== JSON.stringify(observed)) {
          group = updated;
          render();
        }
      } catch {
        if (current === generation && group === observed) {
          status.textContent = "Could not refresh this comparison. Selection checks the current revisions.";
        }
      } finally {
        if (current === generation && !busy) refresh();
      }
    }, group.active ? 1000 : 4000);
  }

  async function act(action) {
    if (busy) return;
    const started = generation;
    const active = () => started === generation;
    busy = true;
    render();
    try {
      await action(active);
    } catch (error) {
      if (active()) status.textContent = error.message;
    } finally {
      if (active()) {
        busy = false;
        render();
        refresh();
      }
    }
  }

  async function loadPage(start, active) {
    const updated = await apiJSON(route("/eligible?offset=" + start));
    if (!active()) return;
    page = updated;
    offset = start;
    renderChoices();
  }

  function update() {
    const current = getJob();
    open.disabled = !current?.id;
    if (panel.hidden) return;
    if (current?.id !== job?.id) {
      panel.hidden = true;
      clearTimeout(timer);
      generation++;
      busy = false;
    } else render();
  }

  const requestKey = () => "offcut-pending-stock-comparison-" + job.id;

  open.onclick = () => {
    const current = getJob();
    clearTimeout(timer);
    generation++;
    busy = false;
    job = current;
    group = page = pending = null;
    offset = 0;
    selected.clear();
    choices.replaceChildren();
    panel.hidden = false;
    panel.querySelector("h2").focus();
    status.textContent = "Loading compatible stock…";
    act(async (active) => {
      const saved = sessionStorage.getItem(requestKey());
      if (saved) {
        pending = JSON.parse(saved);
        for (const item of pending.stock_ids) selected.add(item);
      }
      const latest = await apiJSON(route("/latest"));
      if (!active()) return;
      group = latest;
      await loadPage(0, active);
      if (active()) status.textContent = current.clean ? "" : "Save your draft changes before evaluating or selecting stock.";
    });
  };
  previous.onclick = () => act((active) => loadPage(Math.max(0, offset - 50), active));
  next.onclick = () => act((active) => loadPage(page.next_offset, active));
  submit.onclick = () => act(async (active) => {
    if (!getJob()?.clean) return;
    pending ??= { revision: job.revision, stock_ids: [...selected], idempotency_key: crypto.randomUUID() };
    const key = requestKey();
    sessionStorage.setItem(key, JSON.stringify(pending));
    try {
      const accepted = await apiJSON(route(), { method: "POST", data: pending });
      sessionStorage.removeItem(key);
      if (!active()) return;
      group = accepted;
      pending = null;
      status.textContent = "Comparison submitted.";
    } catch (error) {
      if (active() && error.status >= 400 && error.status < 500) {
        sessionStorage.removeItem(key);
        pending = null;
      }
      throw error;
    }
  });
  cancel.onclick = () => act(async (active) => {
    const updated = await apiJSON(route("/" + group.id + "/cancel"), { method: "POST" });
    if (active()) group = updated;
  });
  window.addEventListener("pagehide", () => {
    clearTimeout(timer);
    if (!busy) generation++;
  });
  window.addEventListener("pageshow", (event) => { if (event.persisted) refresh(); });
  return { update };
}
