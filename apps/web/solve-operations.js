import { apiJSON } from "./planning-api.js";
import { openPlacementDiagnostics, closePlacementDiagnostics } from "./placement-diagnostics.js";
import { sourceRunLink } from "./remnant-preview.js";

const byId = (id) => document.getElementById(id);
const picker = byId("background-job");
const mode = byId("background-mode");
const submitForm = byId("background-submit");
const submitButton = byId("background-submit-button");
const retryButton = byId("background-retry");
const list = byId("background-list");
const status = byId("background-status");
const refresh = byId("background-refresh");
const pendingKey = "offcut-pending-solve-submission";
const selectedJobKey = "offcut-background-job";
const isActive = (operation) => ["queued", "running"].includes(operation.status);
const query = new URLSearchParams(location.search);
const messages = {
  queued: "Queued", running: "Running", succeeded: "Validated result saved",
  failed: "Failed", cancelled: "Cancelled", timed_out: "Timed out",
};
let jobs = [];
let operations = [];
let pending = loadLocal(pendingKey);
let submitting = false;
let reading;
let timer;
let retryDelay = 1000;
let live = true;

function loadLocal(key) {
  try {
    return JSON.parse(localStorage.getItem(key) || "null");
  } catch {
    return null;
  }
}

function note(text) {
  status.textContent = text;
}

function element(tag, className, text) {
  const item = document.createElement(tag);
  item.className = className;
  if (text !== undefined) item.textContent = text;
  return item;
}

function card(operation) {
  const item = element("article", "workbench-card flex flex-col gap-space-xs");
  item.dataset.operation = operation.id;
  const label = operation.status === "running" && operation.cancel_requested ? "Cancelling" : messages[operation.status];
  const end = operation.finished_at ? Date.parse(operation.finished_at) : Date.now();
  const elapsed = Math.max(0, Math.floor((end - Date.parse(operation.started_at || operation.created_at)) / 1000));
  const badge = element("h3", "workbench-badge font-headline-md", label);
  badge.dataset.state = operation.status;
  item.append(badge, element("p", "text-on-surface-variant", "Draft revision " + operation.job_revision +
    " · Attempt " + operation.attempt_count + "/" + operation.max_attempts + " · " + elapsed + " s elapsed"));
  const details = element("details");
  details.append(element("summary", "", "Operation details"),
    element("p", "break-all font-mono-coordinate", "Operation " + operation.id));
  item.append(details);

  if (isActive(operation)) {
    if (operation.status === "running") {
      const progress = element("progress", "w-full");
      progress.setAttribute("aria-label", "Solve execution in progress");
      item.append(progress);
    }
    const progress = operation.progress;
    if (progress.phase) {
      const fragments = [progress.phase === "checking_output" ? "Checking output" : "Solving"];
      if (progress.candidate_evaluations != null) fragments.push(progress.candidate_evaluations + " candidate evaluations");
      if (progress.completed_strategy_passes != null) fragments.push(progress.completed_strategy_passes + " completed strategy passes");
      item.append(element("p", "text-on-surface-variant", fragments.join(" · ")));
    }
    const cancel = element("button", "planning-action self-start", "Cancel solve");
    cancel.type = "button";
    cancel.disabled = operation.cancel_requested;
    cancel.addEventListener("click", async () => {
      cancel.disabled = true;
      try {
        const updated = await apiJSON(operation.status_url + "/cancel", { method: "POST" });
        updateOperation(updated);
        reloadOperations();
      } catch {
        note("Could not confirm the cancellation request. Checking operation status.");
        schedule(1000);
      }
    });
    item.append(cancel);
  }

  if (operation.failure_message) item.append(element("p", "text-on-surface-variant", operation.failure_message));
  if (operation.has_diagnostics && byId("placement-diagnostics")) {
    const details = element("button", "planning-action self-start", "Inspect placement issues");
    details.type = "button";
    details.addEventListener("click", () => openPlacementDiagnostics(operation));
    item.append(details);
  }
  if (operation.result_run_id) {
    if (operation.result_stale) item.append(element("p", "text-secondary", "Historical result · The job or stock changed."));
    const link = element("a", "text-secondary self-start", "View result");
    link.href = sourceRunLink(operation.job_id, operation.result_run_id, "");
    item.append(link);
  }
  return item;
}

function render() {
  const jobId = picker.value;
  const expanded = new Set([...list.querySelectorAll("article:has(details[open])")].map((row) => row.dataset.operation));
  list.replaceChildren(...operations.filter((item) => item.job_id === jobId).map((operation) => {
    const row = card(operation);
    row.querySelector("details").open = expanded.has(operation.id);
    return row;
  }));
  if (submitButton) {
    submitButton.disabled = !jobId || Boolean(pending) || submitting;
    retryButton.hidden = !pending;
    retryButton.disabled = submitting;
  }
  const diagnostics = byId("background-diagnostics-link");
  if (diagnostics && jobId) diagnostics.href = "solver-diagnostics.html?" + new URLSearchParams({ job: jobId });
}

function updateOperation(operation) {
  operations = [operation, ...operations.filter((item) => item.id !== operation.id)];
  render();
}

function schedule(delay) {
  clearTimeout(timer);
  if (live) timer = setTimeout(reloadOperations, delay);
}

async function reloadOperations() {
  if (!live) return;
  if (!picker.value && !jobs.length) {
    initialize();
    return;
  }
  reading?.abort();
  const controller = new AbortController();
  reading = controller;
  const jobId = picker.value;
  if (!jobId) return;
  try {
    const rows = await apiJSON("/api/jobs/" + jobId + "/solve-operations?limit=25", { signal: controller.signal });
    if (reading !== controller || !live || picker.value !== jobId) return;
    operations = rows;
    render();
    retryDelay = 1000;
    if (pending) note("A submission is pending. Retry the original submission in solver settings.");
    else if (!rows.length) note("No background solves for this job.");
    else note("");
    clearTimeout(timer);
    if (rows.some(isActive)) schedule(1000);
  } catch {
    if (reading === controller && live) {
      note("Connection interrupted. Displayed states may be out of date.");
      schedule(retryDelay);
      retryDelay = Math.min(8000, retryDelay * 2);
    }
  }
}

async function submit(data) {
  if (submitting) return;
  submitting = true;
  render();
  try {
    const operation = await apiJSON("/api/jobs/" + data.job_id + "/solve-operations", { method: "POST", data: data.request });
    localStorage.removeItem(pendingKey);
    pending = null;
    if (jobs.some((job) => job.id === operation.job_id)) picker.value = operation.job_id;
    updateOperation(operation);
    note("Submitted operation " + operation.id + ".");
    schedule(500);
  } catch (error) {
    const rejected = ["baseline_not_applicable", "incompatible_stock", "invalid_request",
      "not_found", "revision_conflict", "snapshot_too_large", "stock_archived",
      "stock_consumed", "unsupported_stock"];
    if (rejected.includes(error.code)) {
      localStorage.removeItem(pendingKey);
      pending = null;
      note(error.message);
    } else {
      note("Submission outcome is unknown. Retry the original submission to avoid creating another operation.");
    }
  } finally {
    submitting = false;
    render();
  }
}

submitForm?.addEventListener("submit", (event) => {
  event.preventDefault();
  const job = jobs.find((item) => item.id === picker.value);
  if (!job || pending) return;
  try {
    const data = { job_id: job.id, request: { revision: job.revision, mode: mode.value, idempotency_key: crypto.randomUUID() } };
    localStorage.setItem(pendingKey, JSON.stringify(data));
    pending = data;
    submit(data);
  } catch {
    note("The original submission key could not be saved in this browser.");
  }
});

retryButton?.addEventListener("click", () => { if (pending) submit(pending); });
picker.addEventListener("change", () => {
  closePlacementDiagnostics();
  try { sessionStorage.setItem(selectedJobKey, picker.value); } catch {}
  operations = [];
  render();
  reloadOperations();
});
refresh.addEventListener("click", () => initialize(picker.value));

async function initialize(selection) {
  if (!live) return;
  reading?.abort();
  const controller = new AbortController();
  reading = controller;
  try {
    const rows = await apiJSON("/api/jobs?limit=100", { signal: controller.signal });
    if (reading !== controller || !live) return;
    jobs = rows;
    let remembered;
    try { remembered = sessionStorage.getItem(selectedJobKey); } catch {}
    const hint = selection || query.get("job") || pending?.job_id || remembered || loadSessionJob();
    picker.replaceChildren(...jobs.map((job) => new Option(job.name + " · rev " + job.revision, job.id)));
    if (jobs.some((job) => job.id === hint)) picker.value = hint;
    if (!jobs.length) note("Save a job in the nesting workspace first.");
    render();
    if (jobs.length) reloadOperations();
  } catch {
    if (reading === controller && live) {
      note("Saved jobs are unavailable. Reconnecting…");
      clearTimeout(timer);
      timer = setTimeout(() => initialize(selection), retryDelay);
      retryDelay = Math.min(8000, retryDelay * 2);
    }
  }
}

function loadSessionJob() {
  try { return JSON.parse(sessionStorage.getItem("offcut-job-draft") || "null")?.id; }
  catch { return null; }
}

window.addEventListener("pagehide", () => {
  live = false;
  reading?.abort();
  clearTimeout(timer);
});
window.addEventListener("pageshow", (event) => {
  if (event.persisted) {
    live = true;
    pending = loadLocal(pendingKey);
    initialize(picker.value);
  }
});
initialize();
