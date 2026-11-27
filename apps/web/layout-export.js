import { readNestingState, strategyLabel } from "./nesting-state.js";

export function setupLayoutExport(getState = readNestingState) {
  const runLabel = document.getElementById("layout-export-run");
  if (!runLabel) return;
  const format = document.getElementById("layout-export-format");
  const download = document.getElementById("layout-export-download");
  const status = document.getElementById("layout-export-status");
  const details = document.createElement("details");
  details.className = "workbench-run-details";
  const summary = document.createElement("summary");
  summary.textContent = "Saved run details";
  const runId = document.createElement("code");
  details.append(summary, runId);
  runLabel.after(details);
  let activeRun = null;
  let pending = false;

  function render() {
    const state = getState();
    const algorithm = state.result?.algorithm;
    const ready = state.savedRun && state.savedRunJob && algorithm
      && state.result.validation_status === "validated";
    const selection = ready ? [state.savedRunJob, state.savedRun, algorithm].join("/") : null;
    if (selection !== activeRun) status.textContent = "";
    activeRun = selection;
    runLabel.textContent = ready
      ? `${state.savedRunName ? state.savedRunName + " · " : ""}${strategyLabel(algorithm)} · ${state.stale ? "Historical · differs from draft inputs" : "Saved validated layout"}`
      : "Save or open a validated run to download its layout.";
    details.hidden = !ready;
    runId.textContent = ready ? state.savedRun : "";
    download.disabled = !ready || pending;
    format.disabled = download.disabled;
  }

  download.addEventListener("click", async () => {
    if (!activeRun || pending) return;
    const selection = activeRun;
    const [job, run, algorithm] = selection.split("/").map(encodeURIComponent);
    pending = true;
    render();
    status.textContent = "Validating the saved layout and preparing the download…";
    try {
      const response = await fetch(`/api/jobs/${job}/runs/${run}/export/${format.value}?algorithm=${algorithm}`);
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(body?.message || body?.error?.message || `Export failed (HTTP ${response.status}).`);
      }
      const filename = /^attachment; filename="(offcut-[a-z0-9_-]+\.(?:dxf|svg|json|csv))"$/
        .exec(response.headers.get("Content-Disposition"))?.[1];
      if (!filename) throw new Error("The server did not return a layout artifact.");
      const blob = await response.blob();
      if (activeRun !== selection) return;
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      const historical = response.headers.get("X-Offcut-Historical") === "true";
      const stock = response.headers.get("X-Offcut-Current-Stock");
      status.textContent = `${historical ? "Historical layout" : "Layout"} downloaded.`
        + (stock && stock !== "not_recorded" ? ` Current stock status is ${stock}.` : "");
    } catch (error) {
      if (activeRun === selection) status.textContent = error.message;
    } finally {
      pending = false;
      render();
    }
  });

  document.addEventListener("offcut:nesting-render", render);
  window.addEventListener("pageshow", render);
  render();
}

if (["solver.html", "gcode.html"].includes(location.pathname.split("/").at(-1))) setupLayoutExport();
