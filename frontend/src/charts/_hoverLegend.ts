/**
 * Wrap a Plot.plot() SVG with a custom chip-style legend that highlights
 * the corresponding series on hover by dimming non-matching SVG elements.
 *
 * Works for any Plot mark where the SVG element's stroke or fill color
 * matches one of the colors in `colorMap`.
 *
 * Usage:
 *   const fig = Plot.plot({ ..., color: { domain, range } });
 *   return withHoverLegend(fig, new Map(domain.map((c, i) => [c, range[i]])));
 */
export function withHoverLegend(
  fig: SVGElement | HTMLElement,
  colorMap: Map<string, string>,
): HTMLElement {
  // Build a reverse lookup: lowercased color → category name.
  const byColor = new Map<string, string>();
  for (const [cls, color] of colorMap) byColor.set(color.toLowerCase(), cls);

  // Tag every SVG element whose fill/stroke matches a known color.
  for (const el of fig.querySelectorAll("path, circle, rect, line")) {
    const stroke = (el.getAttribute("stroke") || "").toLowerCase();
    const fill = (el.getAttribute("fill") || "").toLowerCase();
    const cls = byColor.get(stroke) ?? byColor.get(fill);
    if (cls) (el as SVGElement).dataset.cls = cls;
  }

  const legend = document.createElement("div");
  legend.className = "ilvl-legend";
  // Hover a chip or a line to light that series; click a chip to pin it
  // (works on touch too), click it again to let go.
  let pinned: string | null = null;
  function setHighlight(active: string | null): void {
    active = active ?? pinned;
    for (const el of fig.querySelectorAll<SVGElement>("[data-cls]")) {
      const isActive = !active || el.dataset.cls === active;
      el.style.opacity = isActive ? "1" : "0.12";
    }
    for (const b of legend.querySelectorAll<HTMLElement>(".ilvl-legend-item")) {
      b.classList.toggle("dim", !!active && b.dataset.cls !== active);
      b.setAttribute("aria-pressed", String(b.dataset.cls === pinned));
    }
  }
  fig.addEventListener("pointerover", e => {
    const cls = (e.target as SVGElement).dataset?.cls;
    if (cls) setHighlight(cls);
  });
  fig.addEventListener("pointerleave", () => setHighlight(null));


  for (const [cls, color] of colorMap) {
    const item = document.createElement("button");
    item.type = "button";
    item.className = "ilvl-legend-item";
    item.innerHTML = `<span class="swatch" style="background:${color}"></span>${cls}`;
    item.dataset.cls = cls;
    item.setAttribute("aria-pressed", "false");
    item.addEventListener("mouseenter", () => setHighlight(cls));
    item.addEventListener("mouseleave", () => setHighlight(null));
    item.addEventListener("click", () => { pinned = pinned === cls ? null : cls; setHighlight(null); });
    legend.appendChild(item);
  }

  const wrap = document.createElement("div");
  wrap.className = "ilvl-byclass-wrap";
  wrap.appendChild(legend);
  wrap.appendChild(fig);
  return wrap;
}
