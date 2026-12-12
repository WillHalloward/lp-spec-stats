import { THEME } from "../theme";

/** Style applied to every Plot.plot() call so they share the dashboard theme. */
export const plotStyle = {
  background: "transparent",
  color: THEME.text,
  fontFamily: "Inter, sans-serif",
  fontSize: "12px",
} as const;

/** Width charts are drawn at. 1100 on desktop; on narrower screens main.ts sets
 *  it to the card's real width before each draw, so a phone gets 12px text at
 *  its own width instead of a 1100px chart scaled down to ~4px text.
 *  (An exported `let` is a live binding: importers see the current value.) */
export let CHART_WIDTH = 1100;
export const MAX_CHART_WIDTH = 1600;
export function setChartWidth(px: number): void {
  CHART_WIDTH = Math.max(300, Math.min(MAX_CHART_WIDTH, Math.floor(px)));
}


/** Side margins for a chart whose labels sit in the margin (bar charts with
 *  names down the left). On narrow screens they shrink so the bars keep at
 *  least ~half the width; long labels are cut with an ellipsis by `fitLabel`. */
export function sideMargins(left: number, right: number): { marginLeft: number; marginRight: number } {
  if (CHART_WIDTH >= 700) return { marginLeft: left, marginRight: right };
  return { marginLeft: Math.min(left, Math.round(CHART_WIDTH * 0.42)), marginRight: Math.min(right, 34) };
}

/** Cut a label to what fits in `px` at the 12px chart font (~6.6px a char). */
export function fitLabel(label: string, px: number): string {
  const max = Math.max(4, Math.floor(px / 6.6));
  return label.length > max ? label.slice(0, max - 1) + "…" : label;
}


/** A band x-axis over ISO weeks ("2026-W34"): labels read "W34", with the
 *  year on the first tick and wherever it changes; thinned so labels sit
 *  flat without overlapping. Spread into Plot's `x` option. */
export function weekAxis(weeks: string[], extra: Record<string, unknown> = {}, maxTicks = Math.max(4, Math.floor(CHART_WIDTH / 48))) {
  const step = Math.ceil(weeks.length / maxTicks);
  const ticks = step > 1 ? weeks.filter((_, i) => i % step === 0) : weeks;
  return {
    domain: weeks, ticks, label: null, tickPadding: 6,
    tickFormat: (w: string, i: number) => {
      const [y, wk] = String(w).split("-W");
      if (!wk) return String(w);
      const prevYear = i > 0 ? String(ticks[i - 1]).split("-W")[0] : null;
      return prevYear === y ? `W${Number(wk)}` : `W${Number(wk)} ’${y.slice(2)}`;
    },
    ...extra,
  };
}
