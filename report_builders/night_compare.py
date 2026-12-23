"""The verdict line and "since last night" strip at the top of a report.

A builder hands over a few rates for this night and the previous one (same
builder, team and difficulty, earlier date, found in recipes.json) and gets
back HTML for the `{{since}}` slot. Rates only, never totals: nights differ
in length. The first night of a series gets no strip.
"""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from html import escape
from pathlib import Path

RECIPES = Path(__file__).with_name("recipes.json")


@dataclass
class Metric:
    label: str
    prev: float | None
    cur: float | None
    better: str          # "lower" or "higher"
    unit: str = ""       # "%" or "" ; shown after the number
    digits: int = 1
    floor: float = 0.0   # a change smaller than this reads as "no change"
    swing: float = 1.0   # what counts as a big change for this measure; ranks gains across measures

    def fmt(self, x: float | None) -> str:
        return "–" if x is None else f"{x:.{self.digits}f}{self.unit}"

    @property
    def delta(self) -> float | None:
        if self.prev is None or self.cur is None:
            return None
        return self.cur - self.prev

    @property
    def gain(self) -> float:
        """How much better this night is, in units of this measure's `swing`
        (0 = no change). Comparable across measures, unlike a relative change,
        which makes 0% -> 3% look like the biggest move of the night."""
        d = self.delta
        if d is None or abs(d) <= self.floor:
            return 0.0
        g = d / self.swing
        return -g if self.better == "lower" else g


def previous_recipe(builder: str, date: str, team: str | None,
                    difficulty: int | str | None = None) -> tuple[str, str, list[str]] | None:
    """(report code, date, build args) of the night before `date` in the same
    series: same builder and team (and difficulty, where both name one), the
    latest earlier date in recipes.json. Keyed on this night's own arguments,
    so a new night finds its predecessor before its own recipe row exists."""
    recipes = json.loads(RECIPES.read_text(encoding="utf-8"))

    def arg(r, k):
        a = r.get("args") or []
        return a[a.index(k) + 1] if k in a else None

    def same_diff(r):
        d = arg(r, "--difficulty")
        return d is None or difficulty is None or str(d) == str(difficulty)

    earlier = [r for r in recipes.values()
               if r.get("builder") == builder and arg(r, "--team") == team and same_diff(r)
               and arg(r, "--date") and arg(r, "--date") < date]
    if not earlier:
        return None
    r = max(earlier, key=lambda r: arg(r, "--date"))
    return arg(r, "--report"), arg(r, "--date"), list(r.get("args") or [])


def _mid(label: str) -> str:
    """A label inside a sentence: lowercase the first word only (keeps P1, Severs)."""
    return label[:1].lower() + label[1:]


def long_date(d: str) -> str:
    return dt.datetime.strptime(d, "%Y-%m-%d").strftime("%d %B").lstrip("0")


def since_html(metrics: list[Metric], prev_date: str, verdict_head: str = "") -> str:
    """The verdict sentence and the strip of prev -> now chips."""
    shown = [m for m in metrics if m.prev is not None and m.cur is not None]
    if not shown:
        return ""
    ranked = sorted(shown, key=lambda m: m.gain)
    best, worst = ranked[-1], ranked[0]
    parts = [verdict_head] if verdict_head else []
    if best.gain > 0:
        parts.append(f"Biggest gain since {long_date(prev_date)}: {escape(_mid(best.label))}, "
                     f"{best.fmt(best.prev)} &rarr; <b>{best.fmt(best.cur)}</b>.")
    if worst.gain < 0:
        parts.append(f"Biggest slip: {escape(_mid(worst.label))}, {worst.fmt(worst.prev)} &rarr; <b>{worst.fmt(worst.cur)}</b>.")
    if best.gain <= 0 and worst.gain >= 0:
        parts.append(f"Much the same as {long_date(prev_date)} on every measure below.")
    chips = []
    for m in shown:
        g = m.gain
        cls = "up" if g > 0 else "down" if g < 0 else "flat"
        arrow = "&uarr;" if (m.delta or 0) > m.floor else "&darr;" if (m.delta or 0) < -m.floor else "&rarr;"
        chips.append(
            f'<div class="since-chip {cls}"><span class="lab">{escape(m.label)}</span>'
            f'<span class="v">{m.fmt(m.prev)} <i>{arrow}</i> <b>{m.fmt(m.cur)}</b></span></div>')
    return (f'<section class="since" aria-label="Against the previous night">'
            f'<p class="lede verdict">{" ".join(parts)}</p>'
            f'<div class="since-row"><span class="since-lab">Since {long_date(prev_date)}</span>{"".join(chips)}</div>'
            f'<p class="since-note">Rates, not totals, so a longer night doesn&rsquo;t look better or worse. '
            f'Green is better, red is worse.</p></section>')


SINCE_CSS = """
.since{margin:22px 0 8px}
.since .verdict{margin:0 0 10px}
.since-row{display:flex;flex-wrap:wrap;gap:8px;align-items:stretch}
.since-lab{font-family:"IBM Plex Mono",monospace;font-size:11px;text-transform:uppercase;letter-spacing:.08em;
  color:var(--muted);align-self:center;margin-right:4px}
.since-chip{border:1px solid var(--rule);padding:6px 10px;display:flex;flex-direction:column;gap:2px;flex:1 1 130px}
.since-chip .lab{font-size:11px;color:var(--muted)}
.since-chip .v{font-family:"IBM Plex Mono",monospace;font-size:13px;color:var(--ink-2)}
.since-chip .v b{color:var(--ink)}
.since-chip i{font-style:normal}
.since-chip.up i{color:#2f9e6b}.since-chip.down i{color:var(--crit,#d24b4b)}.since-chip.flat i{color:var(--muted)}
.since-chip.up{border-left:3px solid #2f9e6b}.since-chip.down{border-left:3px solid var(--crit,#d24b4b)}
.since-note{font-size:12px;color:var(--muted);margin:8px 0 0}
"""
