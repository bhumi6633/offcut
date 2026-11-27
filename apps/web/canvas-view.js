export function installCanvasView(svg, clear) {
  const tools = document.createElement("div");
  tools.className = "workbench-tools";
  tools.setAttribute("role", "group");
  tools.setAttribute("aria-label", "Canvas view");
  const stage = document.createElement("div");
  stage.className = "workbench-stage";
  svg.before(tools, stage);
  stage.append(svg);

  let bounds;
  let zoom = 1;
  let mode = "flat";
  const scale = document.createElement("output");
  scale.className = "workbench-scale";
  scale.setAttribute("aria-label", "Canvas zoom");
  const button = (label, action) => {
    const control = document.createElement("button");
    control.type = "button";
    control.className = "planning-action";
    control.textContent = label;
    control.addEventListener("click", action);
    tools.append(control);
    return control;
  };
  const flat = button("2D Flat Layout", () => { mode = "flat"; draw(); });
  const iso = button("3D Isometric", () => { mode = "iso"; draw(); });
  iso.title = "Angled preview of the 2D geometry";
  button("Zoom Out", () => { zoom = Math.max(0.75, zoom / 1.25); draw(); });
  tools.append(scale);
  button("Zoom In", () => { zoom = Math.min(4, zoom * 1.25); draw(); });
  button("Fit Bed", () => { zoom = 1; mode = "flat"; draw(); });
  if (clear) button("Clear Bed", clear);
  const note = document.createElement("span");
  note.className = "workbench-view-note";
  note.textContent = "Kerf overlay unavailable for planning geometry";
  tools.append(note);

  function draw() {
    flat.setAttribute("aria-pressed", String(mode === "flat"));
    iso.setAttribute("aria-pressed", String(mode === "iso"));
    stage.dataset.view = mode;
    scale.value = Math.round(zoom * 100) + "%";
    if (!bounds) return;
    const [x, y, width, height] = bounds;
    const w = width / zoom;
    const h = height / zoom;
    svg.setAttribute("viewBox", [x + (width - w) / 2, y + (height - h) / 2, w, h].join(" "));
  }

  draw();
  return (viewBox) => {
    const next = viewBox.split(" ").map(Number);
    if (next.length !== 4 || next.some((value) => !Number.isFinite(value))) return;
    if (!bounds || next.some((value, i) => value !== bounds[i])) {
      bounds = next;
      zoom = 1;
    }
    draw();
  };
}
