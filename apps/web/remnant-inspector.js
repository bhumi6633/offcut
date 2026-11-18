import { apiJSON } from "./planning-api.js";
import { areaLabel, drawRemainder, nominalLabel } from "./remnant-preview.js";

export function setUpRemnantInspector(nesting) {
  const section = document.getElementById("remnant-inspector");
  if (!section) return;
  const button = document.getElementById("remnant-preview-button");
  const status = document.getElementById("remnant-preview-status");
  const details = document.getElementById("remnant-preview-details");
  const svg = document.getElementById("remnant-inspector-svg");
  const entry = new URLSearchParams(location.search);
  let active = null;

  function update() {
    const state = nesting.getState();
    const next = state.savedRunJob && state.savedRun ? {
      job: state.savedRunJob, run: state.savedRun, algorithm: state.result.algorithm,
    } : null;
    if (JSON.stringify(next) !== JSON.stringify(active)) {
      active = next;
      details.hidden = true;
      button.disabled = false;
      status.textContent = "";
    }
    section.hidden = !active;
  }

  button.addEventListener("click", async () => {
    const selected = active;
    if (!selected) return;
    button.disabled = true;
    status.textContent = "Revalidating recorded geometry…";
    try {
      const proposal = await apiJSON(
        "/api/jobs/" + selected.job + "/runs/" + selected.run + "/remnant-proposals",
        { method: "POST", data: { algorithm: selected.algorithm } },
      );
      if (selected !== active) return;
      drawRemainder(svg, proposal.nominal);
      document.getElementById("remnant-preview-area").textContent =
        areaLabel(proposal.nominal.remainder_area_mm2) + " · " + proposal.nominal.components.length + " connected regions";
      document.getElementById("remnant-review-link").href = "stock-register.html?proposal=" + proposal.id;
      status.textContent = (proposal.historical_run ? "Historical run · " : "") +
        proposal.parent_code + " · " + selected.run +
        (proposal.parent_is_current ? "" : " · Parent revision unavailable for a new confirmation");
      details.hidden = false;
    } catch (error) {
      if (selected === active) status.textContent = error.message;
    } finally {
      if (selected === active) button.disabled = false;
    }
  });

  document.addEventListener("offcut:nesting-render", update);
  update();

  if (entry.has("job") && entry.has("run")) {
    section.hidden = false;
    button.disabled = true;
    status.textContent = "Loading source saved run…";
    const job = encodeURIComponent(entry.get("job"));
    const run = encodeURIComponent(entry.get("run"));
    apiJSON("/api/jobs/" + job + "/runs/" + run).then((saved) => {
      const selected = entry.get("algorithm") || saved.result.recommended_algorithm;
      const result = saved.mode === "comparison"
        ? saved.result[selected === "contour_candidate_v1" ? "contour" : "shelf"] : saved.result;
      nesting.showSourceRun(result, saved);
      status.textContent = nominalLabel;
    }).catch((error) => { status.textContent = error.message; });
  }
}
