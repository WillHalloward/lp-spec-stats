import * as Plot from "@observablehq/plot";
import type { Event } from "../types";
import type { FilterState } from "../state";
import { filteredSignups } from "../state";
import { isoWeek, stripRealm } from "../normalize";
import { THEME } from "../theme";
import { plotStyle, CHART_WIDTH } from "./_plotStyle";

/**
 * Three running totals across the season: signups, unique characters, unique players.
 * Plot doesn't have native dual-axis support, so we render three small-multiples
 * stacked in one figure via facetY.
 */
export function renderCumulativeSeason(events: Event[], state: FilterState): SVGElement | HTMLElement {
  type Bucket = { signups: number; chars: Set<string>; players: Set<string> };
  const byWeek = new Map<string, Bucket>();
  for (const [event, signup] of filteredSignups(events, state)) {
    const wk = isoWeek(event.unixtime);
    if (!byWeek.has(wk)) byWeek.set(wk, { signups: 0, chars: new Set(), players: new Set() });
    const b = byWeek.get(wk)!;
    b.signups++;
    b.chars.add(stripRealm(signup.name));
    b.players.add(signup.userid);
  }

  const weeks = Array.from(byWeek.keys()).sort();
  const seenChars = new Set<string>();
  const seenPlayers = new Set<string>();
  let cumSignups = 0;

  type Row = { wk: string; metric: "Signups" | "Characters" | "Players"; value: number };
  const rows: Row[] = [];
  for (const wk of weeks) {
    const b = byWeek.get(wk)!;
    cumSignups += b.signups;
    for (const c of b.chars) seenChars.add(c);
    for (const p of b.players) seenPlayers.add(p);
    rows.push({ wk, metric: "Signups", value: cumSignups });
    rows.push({ wk, metric: "Characters", value: seenChars.size });
    rows.push({ wk, metric: "Players", value: seenPlayers.size });
  }

  // Three separate plots rather than facetY: Plot facets share one y scale,
  // which flattened characters/players against the much larger signup count.
  const METRICS = [
    { key: "Signups" as const, color: THEME.gold },
    { key: "Characters" as const, color: THEME.blue },
    { key: "Players" as const, color: "#a855f7" },
  ];
  const wrap = document.createElement("div");
  wrap.style.display = "flex";
  wrap.style.flexDirection = "column";
  wrap.style.gap = "4px";
  METRICS.forEach(({ key, color }, i) => {
    const data = rows.filter(r => r.metric === key);
    const last = data.length ? data[data.length - 1].value : 0;
    const head = document.createElement("div");
    head.style.cssText = `font-size:13px;color:${THEME.textMuted};margin-left:60px`;
    head.innerHTML = `${key} <b style="color:${color};font-size:15px">${last.toLocaleString("en-US")}</b>`;
    wrap.appendChild(head);
    const isLast = i === METRICS.length - 1;
    wrap.appendChild(Plot.plot({
      width: CHART_WIDTH,
      height: isLast ? 150 : 100,
      marginLeft: 60,
      marginRight: 20,
      marginBottom: isLast ? 56 : 8,
      marginTop: 8,
      style: plotStyle,
      x: { domain: weeks, label: null, tickRotate: -35, tickPadding: 6, axis: isLast ? "bottom" : null },
      y: { grid: true, nice: true, label: null, ticks: 3 },
      marks: [
        Plot.areaY(data, { x: "wk", y: "value", fill: color, fillOpacity: 0.15, curve: "monotone-x" }),
        Plot.lineY(data, {
          x: "wk", y: "value", stroke: color, strokeWidth: 2, curve: "monotone-x",
          tip: true, title: d => `${d.wk}\n${key}: ${d.value.toLocaleString("en-US")}`,
        }),
        Plot.ruleY([0], { stroke: THEME.border }),
      ],
    }));
  });
  return wrap;
}
