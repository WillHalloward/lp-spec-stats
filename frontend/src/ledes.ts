// One-line results shown above a chart (the "lede"): what the chart says for
// the current filters, with the headline number in bold. Mirrors the report
// pages' rule (CLAUDE.md, "the text above a chart"); the card's grey subtitle
// stays as the how-to-read line.
import type { Event } from "./types";
import { filteredSignups, eventMatches, type FilterState } from "./state";
import { cleanSpec, isoWeek } from "./normalize";

const esc = (t: string) => t.replace(/[&<>"]/g, c => `&#${c.charCodeAt(0)};`);
const pct = (n: number, d: number) => (d ? Math.round((100 * n) / d) : 0);
const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

function top<K>(m: Map<K, number>): [K, number] | undefined {
  let best: [K, number] | undefined;
  for (const e of m) if (!best || e[1] > best[1]) best = e;
  return best;
}
function bump<K>(m: Map<K, number>, k: K, by = 1) { m.set(k, (m.get(k) ?? 0) + by); }

/** "this week so far" when the latest week is the current one. */
function weekPhrase(wk: string): string {
  return wk === isoWeek(Date.now() / 1000) ? "this week so far" : `in week ${Number(wk.split("W")[1])}`;
}

export function ledeWeeklySignups(events: Event[], state: FilterState): string {
  const byWeek = new Map<string, number>();
  for (const [e] of filteredSignups(events, state)) bump(byWeek, isoWeek(e.unixtime));
  const weeks = [...byWeek.keys()].sort();
  if (!weeks.length) return "";
  const last = weeks[weeks.length - 1];
  const prev = weeks.length > 1 ? byWeek.get(weeks[weeks.length - 2])! : null;
  return `<b>${byWeek.get(last)}</b> attending signups ${weekPhrase(last)}`
    + (prev != null ? `, against ${prev} the week before.` : ".");
}

export function ledeRaidCount(events: Event[], state: FilterState): string {
  const byWeek = new Map<string, number>();
  for (const e of events) if (e.category === "Raid" && eventMatches(e, state)) bump(byWeek, isoWeek(e.unixtime));
  const weeks = [...byWeek.keys()].sort();
  if (!weeks.length) return "";
  const last = weeks[weeks.length - 1];
  const best = top(byWeek)!;
  const n = byWeek.get(last)!;
  return `<b>${n}</b> raid${n === 1 ? "" : "s"} ${weekPhrase(last)}; the busiest week had ${best[1]}.`;
}

export function ledeBusiestDay(events: Event[], state: FilterState): string {
  const byDay = new Map<number, number>();
  let n = 0;
  for (const [e] of filteredSignups(events, state)) { bump(byDay, new Date(e.unixtime * 1000).getUTCDay()); n++; }
  const best = top(byDay);
  if (!best) return "";
  return `<b>${DAYS[best[0]]}</b> is the busiest night: ${pct(best[1], n)}% of attending signups.`;
}

export function ledeTopSeries(events: Event[], state: FilterState): string {
  const by = new Map<string, number>();
  for (const e of events) if (eventMatches(e, state)) bump(by, e.leaderName || e.seriesLabel);
  const best = top(by);
  if (!best) return "";
  return `<b>${esc(best[0])}</b> led the most events: ${best[1]}.`;
}

export function ledeTopCharacter(events: Event[], state: FilterState): string {
  const by = new Map<string, number>();
  for (const [, s] of filteredSignups(events, state)) bump(by, s.name.split("-")[0]);
  const best = top(by);
  if (!best) return "";
  return `<b>${esc(best[0])}</b> signed up most often: ${best[1]} events.`;
}

export function ledeTopPlayer(events: Event[], state: FilterState): string {
  const by = new Map<string, number>();
  const names = new Map<string, Map<string, number>>();
  for (const [, s] of filteredSignups(events, state)) {
    bump(by, s.userid);
    if (!names.has(s.userid)) names.set(s.userid, new Map());
    bump(names.get(s.userid)!, s.name.split("-")[0]);
  }
  const best = top(by);
  if (!best) return "";
  const name = top(names.get(best[0])!)![0];
  return `<b>${esc(name)}</b> (all characters) signed up most often: ${best[1]} events.`;
}

export function ledeTopClass(events: Event[], state: FilterState): string {
  const by = new Map<string, number>();
  let n = 0;
  for (const [, s] of filteredSignups(events, state)) { bump(by, s.class); n++; }
  const best = top(by);
  if (!best) return "";
  return `<b>${esc(best[0])}</b> is the most signed-up class: ${pct(best[1], n)}% of attending signups.`;
}

export function ledeTopSpec(events: Event[], state: FilterState): string {
  const by = new Map<string, number>();
  for (const [, s] of filteredSignups(events, state)) if (s.spec) bump(by, `${cleanSpec(s.spec)} ${s.class}`);
  const best = top(by);
  if (!best) return "";
  return `<b>${esc(best[0])}</b> is the most played spec: ${best[1]} signups.`;
}

export function ledeRoles(events: Event[], state: FilterState): string {
  const by = new Map<string, number>();
  let n = 0;
  for (const [, , role] of filteredSignups(events, state)) if (role) { bump(by, role); n++; }
  if (!n) return "";
  const dps = (by.get("Melee DPS") ?? 0) + (by.get("Ranged DPS") ?? 0);
  return `<b>${pct(dps, n)}%</b> of signups are damage dealers, against 67.5% in the ideal Mythic 20.`
    + ` Healers ${pct(by.get("Healer") ?? 0, n)}% (ideal 22.5%), tanks ${pct(by.get("Tank") ?? 0, n)}% (ideal 10%).`;
}
