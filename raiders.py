"""One page per raider: deaths, avoidable damage and progress over all bosses.

Shown on the admin page only. `admin.py` serves these pages behind the admin
token; nothing public may import this module or link to it. Who may see a page is
decided in one place, `admin.may_see_raiders`.

The numbers are not counted here. They are read from the data inside the published
report pages, so a raider's page and the report can't disagree, and a rebuilt
report changes both. Only measures checked against the raw logs are listed in
SOURCES; leave a new one out until it has been.

The pages come as finished HTML, so there is nothing about a raider for a browser
to hold on to or for a script to fetch without the token.
"""
from __future__ import annotations

import json
import re
import statistics
import threading
from collections import defaultdict
from dataclasses import dataclass
from html import escape
from typing import Callable

import reports


@dataclass(frozen=True)
class Measure:
    label: str            # the column header, with its unit
    how: str              # how it is counted, in one sentence
    per: float            # value = per * n / of
    least: float = 0      # under this much `of`, the rate says little: shown muted, no colour, not in the median
    digits: int = 1
    tanks: bool = True    # False: the mechanic is the tanks' job, so theirs isn't shown


@dataclass(frozen=True)
class Source:
    """One boss: where its reports keep the per-player numbers."""
    boss: str
    difficulty: str
    slugs: str                                     # pattern of the report names
    read: Callable[[dict, dict], list[dict]]       # (page data, index row) -> nights
    measures: dict[str, Measure]


DEATHS = Measure("Deaths before the wipe, per 10 pulls",
                 "Deaths before the run of deaths that ended the pull, per ten pulls the raider was in. Deaths in the wipe itself are not counted.",
                 10, least=5)
BEFORE_WIPE = "Only hits before the wipe count. "


def _night(row: dict, players: dict[str, dict], date: str | None = None, slug: str | None = None) -> dict:
    return {"date": date or row["date"], "slug": slug or row["slug"], "team": row.get("team") or "", "players": players}


def _progress(measures: dict[str, tuple[str, str]]):
    """A progress page: every night of the boss, with rows per player. measure -> (count, out of)."""
    def read(data: dict, row: dict) -> list[dict]:
        return [_night(row, {name: {"role": p.get("role"), "cls": p.get("cls"), **{k: (p[a], p[b]) for k, (a, b) in measures.items()}}
                             for name, p in n["players"].items()}, n["date"], n["slug"])
                for n in data["data"]["nights"]]
    return read


def _sszorak(data: dict, row: dict) -> list[dict]:
    return [_night(row, {p["player"]: {"role": p["role"], "cls": p["cls"], "deaths": (p["deaths"], p["alive_min"]),
                                       "tornado": (p["tornado"], p["tempests"])} for p in data["data"]["players"]})]


def _twin_fangs(data: dict, row: dict) -> list[dict]:
    who = {p["name"]: p for p in data["data"]["players"]}
    return [_night(row, {d["name"]: {"role": who[d["name"]]["role"], "cls": who[d["name"]]["cls"], "deaths": (d["n"], d["pulls"])}
                         for d in data["data"]["deaths"] if d["name"] in who})]


def _sentinels(data: dict, row: dict) -> list[dict]:
    solo = {p["player"]: p["early_deaths"] for p in data["mit"]["players"]}
    return [_night(row, {p["player"]: {"role": p["role"], "cls": p["class"], "solo": (solo.get(p["player"], 0), p["alive"] / 60),
                                       "venom": (p["hits"], p["alive"] / 60)} for p in data["lv"]["players"]})]


SOURCES = [
    Source("Ula'tek", "Mythic", r"ulatek-mythic-progress",
           _progress({"deaths": ("deaths", "pulls"), "waves": ("waves", "s1_min"), "bubbles": ("bub_hits", "bub_casts"), "eggs": ("bad", "ended")}),
           {"deaths": DEATHS,
            "waves": Measure("Wave hits per 10 min", "Caustic Waves hits in stage one, per ten minutes alive in it. " + BEFORE_WIPE, 10, least=5),
            "bubbles": Measure("Bubbles missed per 10", "Fester Burst hits taken outside the bubble, per ten casts the raider was alive for, in stage one. "
                               + BEFORE_WIPE + "The tail tank is left out.", 10, least=10),
            "eggs": Measure("Carried eggs that hatched, %", "Eggs the raider carried that hatched, out of all that ended before the wipe.", 100, least=5, digits=0)}),
    Source("The Coiled Altar", "Mythic", r"the-coiled-altar-mythic-progress",
           _progress({"deaths": ("deaths", "pulls"), "pool": ("pool_dmg", "pool_pulls")}),
           {"deaths": DEATHS,
            "pool": Measure("Avoidable pool damage per pull, millions", "Damage from the stage-one pool (Noxious Ground) before the wipe, without what was taken on an orb run, "
                            "per pull that got that far with the raider alive.", 1e-6, least=5, digits=2)}),
    Source("The Twin Fangs", "Mythic", r"twin-fangs-mythic-.*\d{4}-\d\d-\d\d", _twin_fangs, {"deaths": DEATHS}),
    Source("Sszorak", "Mythic", r"sszorak-mythic-.*\d{4}-\d\d-\d\d", _sszorak,
           {"deaths": Measure("Deaths per 10 min alive", "Deaths before the pull was lost: before the raid was under ten alive with no battle rez, "
                              "a called reset or the enrage.", 10, least=10),
            "tornado": Measure("Tornado hits per 10 Tempests", "Tornado hits, per ten Tempests the raider was alive for. Two tags within a second are one hit.",
                               10, least=10, tanks=False)}),
    Source("Entombed Sentinels", "Mythic", r"entombed-sentinels-mythic-.*\d{4}-\d\d-\d\d", _sentinels,
           {"solo": Measure("Solo deaths per 10 min alive", "Deaths with at least 70% of the raid alive and fewer than three down within three seconds.", 10, least=10),
            "venom": Measure("Living Venom hits per 5 min", "Living Venom hits, per five minutes alive outside the intermissions. Ticks within a second are one hit.",
                             5, least=10, digits=2)}),
]

PAYLOAD = re.compile(r"<script([^>]*application/json[^>]*)>(.*?)</script>", re.S)


def page_data(html: str) -> dict:
    out = {}
    for attrs, body in PAYLOAD.findall(html):
        if m := re.search(r'id="([^"]+)"', attrs):
            out[m[1]] = json.loads(body)
    return out


_lock = threading.Lock()
_kept: tuple[object, list] | None = None


def nights() -> list[tuple[Source, dict]]:
    """Every (boss, night), oldest first. Read once, and again when a page changes."""
    global _kept
    found = [
        (s, r, p)
        for s in SOURCES
        for r in reports.load_index()
        if re.fullmatch(s.slugs, r["slug"]) and (p := reports.report_file(r["slug"])) is not None
    ]
    key = tuple((r["slug"], p.stat().st_mtime_ns) for _, r, p in found)
    with _lock:
        if _kept and _kept[0] == key:
            return _kept[1]
        out = []
        for s, r, p in found:
            try:
                out += [(s, n) for n in s.read(page_data(p.read_text(encoding="utf-8")), r)]
            except (KeyError, TypeError, ValueError) as exc:
                # An older or newer layout: leave the page out, not the whole feature.
                print(f"raiders: can't read {r['slug']}: {type(exc).__name__}", flush=True)
        out.sort(key=lambda x: x[1]["date"])
        _kept = (key, out)
        return out


# ---- HTML ---------------------------------------------------------------------

def _value(m: Measure, pair: tuple[float, float]) -> float | None:
    return m.per * pair[0] / pair[1] if pair[1] else None


def _tank(p: dict) -> bool:
    return str(p.get("role")).lower() == "tank"


def _median(m: Measure, key: str, players: dict) -> float | None:
    v = [_value(m, p[key]) for p in players.values() if not _tank(p) and p[key][1] >= max(m.least, 1e-9)]
    return statistics.median(v) if v else None


def _num(v: float, digits: int) -> str:
    return "·" if v == 0 else f"{v:.{digits}f}"


def _cell(m: Measure, key: str, players: dict, name: str) -> str:
    p = players[name]
    v = _value(m, p[key])
    if v is None or (_tank(p) and not m.tanks):
        return "<td>–</td>"
    mid = _median(m, key, players)
    few = p[key][1] < m.least
    cls = "few" if few else "" if mid is None or _tank(p) or _num(v, m.digits) == _num(mid, m.digits) else "good" if v < mid else "bad"
    n, of = p[key]
    tip = f"{n:,.0f} over {of:,.0f}" + (": too little to say much" if few else "")
    return (f'<td class="{cls}" title="{tip}">{_num(v, m.digits)}'
            f'<span class="mid">{"" if mid is None else _num(mid, m.digits)}</span></td>')


def names() -> list[str]:
    return sorted({n for _, night in nights() for n in night["players"]}, key=str.casefold)


def list_page() -> str:
    seen: dict[str, dict] = defaultdict(lambda: {"nights": set(), "bosses": set(), "cls": "", "last": ""})
    for s, n in nights():
        for name, p in n["players"].items():
            x = seen[name]
            x["nights"].add(n["slug"])
            x["bosses"].add(s.boss)
            x["cls"], x["last"] = p.get("cls") or "", n["date"]
    rows = "".join(
        f'<tr data-name="{escape(n.casefold())}"><td class="l"><a href="#" data-open="{escape(n)}">{escape(n)}</a></td><td class="l">{escape(x["cls"])}</td>'
        f'<td>{len(x["nights"])}</td><td>{len(x["bosses"])}</td><td>{x["last"]}</td></tr>'
        for n, x in sorted(seen.items(), key=lambda kv: kv[0].casefold()))
    return ('<table class="extra"><thead><tr><th class="l">Raider</th><th class="l">Class</th><th>Nights in reports</th><th>Bosses</th><th>Last night</th>'
            f"</tr></thead><tbody>{rows}</tbody></table>")


def raider_page(name: str) -> str | None:
    mine: dict[int, list[dict]] = defaultdict(list)
    for s, n in nights():
        if name in n["players"]:
            mine[id(s)].append(n)
    if not mine:
        return None
    parts = [f'<p><a href="#" data-open="">← all raiders</a></p><h2>{escape(name)}</h2>'
             '<p class="sub">Each number is the raider\'s; the small one beside it is the raid\'s median that night, tanks left out. '
             "Lower is better everywhere: green is under the median, red over it. Muted: too little time or too few pulls to say much.</p>"]
    for s in SOURCES:
        ns = mine.get(id(s))
        if not ns:
            continue
        head = "".join(f"<th>{escape(m.label)}</th>" for m in s.measures.values())
        rows = "".join(f'<tr><td class="l"><a href="/reports/{escape(n["slug"])}" target="_blank" rel="noopener">{n["date"]}</a></td><td class="l">{escape(n["team"])}</td>'
                       + "".join(_cell(m, k, n["players"], name) for k, m in s.measures.items()) + "</tr>" for n in ns)
        how = "".join(f"<li><b>{escape(m.label)}:</b> {escape(m.how)}</li>" for m in s.measures.values())
        parts.append(f'<h3>{escape(s.boss)} {s.difficulty}</h3><table class="extra"><thead><tr><th class="l">Night</th><th class="l">Team</th>{head}</tr></thead>'
                     f"<tbody>{rows}</tbody></table><details><summary>How it's counted</summary><ul>{how}</ul></details>")
    parts.append('<details><summary>What is missing</summary><ul><li>Only nights with a report page on this site.</li>'
                 "<li>Heroic reports and Nek'zali: they don't hold these numbers per raider in a form that compares.</li>"
                 "<li>A character is one raider: alts and renamed characters are separate, and two characters with the same name on different realms are one.</li></ul></details>")
    return "".join(parts)
