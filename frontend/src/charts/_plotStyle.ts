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
