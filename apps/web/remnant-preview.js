const ns = "http://www.w3.org/2000/svg";
export const nominalLabel = "Nominal remainder — requires physical confirmation";
const area = new Intl.NumberFormat("en", { maximumSignificantDigits: 9 });
export const areaLabel = (value) => area.format(value) + " mm²";

export function sourceRunLink(job, run, algorithm) {
  return "part-details.html?" + new URLSearchParams({ job, run, algorithm });
}

function svgElement(tag, attributes) {
  const element = document.createElementNS(ns, tag);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
  element.setAttribute("vector-effect", "non-scaling-stroke");
  return element;
}

export function drawRemainder(svg, nominal, retained = []) {
  const { width_mm: width, height_mm: height } = nominal;
  const padding = Math.max(width, height) * 0.04;
  svg.setAttribute("viewBox", [-padding, -padding, width + 2 * padding, height + 2 * padding].join(" "));
  function path(rings, className) {
    const d = rings.map((ring) => "M " + ring.map(([x, y]) => x + "," + (height - y)).join(" L ") + " Z").join(" ");
    return svgElement("path", { d, class: className, "fill-rule": "evenodd" });
  }
  svg.replaceChildren(nominal.stock_outline_mm
    ? path([nominal.stock_outline_mm], "remnant-stock")
    : svgElement("rect", { width, height, class: "remnant-stock" }));
  for (const region of nominal.components) svg.append(path([region.outer, ...region.holes], "remnant-nominal"));
  for (const outline of nominal.placed_outlines_mm) svg.append(path([outline], "remnant-occupied"));
  for (const outline of retained) svg.append(path([outline], "remnant-retained"));
}
