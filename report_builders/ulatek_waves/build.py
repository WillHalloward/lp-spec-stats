"""Build the Mythic Ula'tek waves page: every stage-one Caustic Waves cast of
one team's Mythic nights, the patterns they follow, and the hits they did.

    python -m report_builders.ulatek_waves.build --out /tmp/preview.html
    python -m report_builders.ulatek_waves.build --publish

The nights are the team's `ulatek_mythic` rows in recipes.json, as on the
progress page. --publish writes reports/<slug>.html and its index row.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from report_builders.page import with_shared
from report_builders.twin_fangs.build import SITE, standalone
from report_builders.ulatek_progress.build import recipes

from .analyze import FIRST_HALF, LANE, SLOTS, WALL, aims, lanes, night, patterns

HERE = Path(__file__).parent
REPO = HERE.parents[1]
REPORTS = REPO / "reports"
TEMPLATE = HERE / "template.html"
TEAM = "Piian's Mid-Pressure"

OPEN_LABEL = {"SW+W": "SW + W", "E+NE": "E + NE"}
SIDE_LABEL = {"L": "West", "R": "East"}
BURN = 139  # Rage of the Shackled: the burn on the Venomous Heart starts, rocks fall
# (set, what picks it, its slots, the patterns() group it reads)
SETS = [("first", "opener", sorted(FIRST_HALF), "first"),
        ("second", "side", [s for s in SLOTS if s not in FIRST_HALF and s < BURN], "second"),
        ("burn", "side", [s for s in SLOTS if s >= BURN], "second")]


def vlabel(key: str, v: str) -> str:
    return OPEN_LABEL.get(v, v.replace("+", " + ")) if key == "opener" else SIDE_LABEL[v]


def _day(date: str) -> str:
    y, m, d = date.split("-")
    return f"{int(d)} {['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][int(m) - 1]}"


def _wave(c) -> str:
    src, sp, to = c
    if src == "Ula’tek":
        return f"<b>Ula&rsquo;tek</b> &rarr; {to}"
    return f"{'<b>big</b> ' if src == 'big tail' else ''}{sp} &rarr; {to}"


def _pct(a, b) -> str:
    return f"{round(100 * a / b)}%" if b else "–"


def _rate(a, b) -> str:
    return f"{a / b:.1f}" if b else "–"


def panels(P: dict, half: str, slots: list[int]) -> list[list[int]]:
    """The slots of a half, with a later slot folded into an earlier one when
    every variant casts the very same waves in both (144s repeats 116s)."""
    out = []
    for sl in slots:
        twin = next((g for g in out if all(v["seq"].get(g[0]) == v["seq"].get(sl) for v in P[half].values())), None)
        (twin.append(sl) if twin else out.append([sl]))
    return out


def build(nights: list[dict]) -> tuple[dict, dict, dict]:
    P, L, AIM = patterns(nights), lanes(nights), aims(nights)
    pulls = [(n, p) for n in nights for p in n["pulls"]]
    hits = [(n, p, h) for n, p in pulls for h in p["hits"]]
    on_lane = sum(1 for *_, h in hits if h["on"])
    AIM_LABEL = {"Ula’tek": "Ula&rsquo;tek", "centre": "the centre"}

    def aim_of(sl):
        a = AIM.get(sl, {})
        return "<br>".join(f"{'big tail' if src == 'big tail' else 'tails'}: {AIM_LABEL[t]}" for src, t in sorted(a.items())) or "–"
    broke = sum(v["broke"] for half in P.values() for v in half.values())
    # variants in a steady order: most pulls first
    order = {half: sorted(P[half], key=lambda v: -P[half][v]["pulls"]) for half in P}

    # ---- the sequence tables: one row per slot, one column per variant ----
    seq_tables, weak = {}, []
    for set_, key, slots, half in SETS:
        vs = order[half]
        head = "<tr><th>Time</th>" + "".join(f"<th>{vlabel(key, v)}</th>" for v in vs) + "<th>Tails aim at</th></tr>"
        rows = []
        for sl in slots:
            cells = ""
            for v in vs:
                hh = [h for _, p in pulls if p[key] == v for h in p["hits"] if h["slot"] == sl]
                on_ = sum(h["on"] for h in hh)
                if hh and on_ < len(hh) / 2:
                    weak.append((sl, vlabel(key, v), on_, len(hh)))
                cells += ("<td>" + "<br>".join(_wave(c) for c in P[half][v]["seq"].get(sl, []))
                          + f"<br><span class=\"sm\" title=\"{on_} of {len(hh)} hits\">{_pct(on_, len(hh))} of hits on a lane</span></td>")
            rows.append(f"<tr><td>{sl}s</td>{cells}<td>{aim_of(sl)}</td></tr>")
        seq_tables[set_] = f"<thead>{head}</thead><tbody>{''.join(rows)}</tbody>"

    # ---- hits and eggs per slot and variant, over the casts the raid was up for ----
    rate_tables, egg_at = {}, {}
    for set_, key, slots, half in SETS:
        vs = order[half]
        head = "<tr><th>Time</th>" + "".join(
            f"<th>{vlabel(key, v)}: pulls</th><th>{vlabel(key, v)}: hits per pull</th><th>{vlabel(key, v)}: eggs hatched</th>"
            for v in vs) + "</tr>"
        rows, tot = [], defaultdict(lambda: [0, 0, 0])
        egg_at[set_] = Counter()
        for sl in slots:
            cells = ""
            for v in vs:
                up = [p for _, p in pulls if p[key] == v and p["cut"] > sl and sl in p["seq"]]
                hh = [h for p in up for h in p["hits"] if h["slot"] == sl]
                eggs = sum(1 for h in hh if h.get("egg"))
                t = tot[v]
                t[0] += len(up); t[1] += len(hh); t[2] += eggs
                egg_at[set_][sl] += eggs
                cells += f"<td>{len(up)}</td><td>{_rate(len(hh), len(up))}</td><td>{eggs or '·'}</td>"
            rows.append(f"<tr><td>{sl}s</td>{cells}</tr>")
        foot = "<tr><td><b>All</b></td>" + "".join(
            f"<td><b>{tot[v][0]}</b></td><td><b>{_rate(tot[v][1], tot[v][0])}</b></td><td><b>{tot[v][2]}</b></td>" for v in vs) + "</tr>"
        rate_tables[set_] = f"<thead>{head}</thead><tbody>{''.join(rows)}</tbody><tfoot>{foot}</tfoot>"

    # ---- do the opening and the side go together? ----
    pair = Counter((p["opener"], p["side"]) for _, p in pulls if p["opener"])
    sides = order["second"]
    head = "<tr><th>Opening</th>" + "".join(f"<th>Ula&rsquo;tek went {SIDE_LABEL[s].lower()}</th>" for s in sides) + "<th>Ended before 80s</th></tr>"
    rows = []
    for o in order["first"]:
        known = sum(pair[(o, s)] for s in sides)
        rows.append(f"<tr><td>{vlabel('opener', o)}</td>" + "".join(
            f"<td>{pair[(o, s)]} <span class=\"sm\">{_pct(pair[(o, s)], known)}</span></td>" for s in sides)
            + f"<td>{pair[(o, None)] or '·'}</td></tr>")
    pair_table = f"<thead>{head}</thead><tbody>{''.join(rows)}</tbody>"

    # ---- night by night ----
    head = ("<tr><th>Night</th><th>Pulls</th>" + "".join(f"<th>Opening {vlabel('opener', o)}</th>" for o in order["first"])
            + "".join(f"<th>Went {SIDE_LABEL[s].lower()}</th>" for s in sides) + "<th>Hits off every wave</th></tr>")
    rows = []
    for n in nights:
        c = Counter(p["opener"] for p in n["pulls"])
        s = Counter(p["side"] for p in n["pulls"])
        off = sum(1 for p in n["pulls"] for h in p["hits"] if h["slot"] is None)
        rows.append(f"<tr><td><a href=\"/reports/{n['slug']}\">{n['label']}</a></td><td>{len(n['pulls'])}</td>"
                    + "".join(f"<td>{c[o] or '·'}</td>" for o in order["first"])
                    + "".join(f"<td>{s[x] or '·'}</td>" for x in sides) + f"<td>{off or '·'}</td></tr>")
    night_table = f"<thead>{head}</thead><tbody>{''.join(rows)}</tbody>"

    # ---- every pull ----
    head = ("<tr><th>Night</th><th>Pull</th><th>Opening</th><th>Ula&rsquo;tek went</th><th>Wipe from</th>"
            "<th>Wave hits</th><th>Eggs hatched</th></tr>")
    rows = []
    for n, p in pulls:
        hh = [h for h in p["hits"] if h["slot"] is not None]
        end = "kill" if p["kill"] else f"{p['cut']:.0f}s"
        rows.append(f"<tr><td>{n['label']}</td><td><a href=\"https://www.warcraftlogs.com/reports/{n['code']}#fight={p['fid']}\">{p['pull']}</a></td>"
                    f"<td>{vlabel('opener', p['opener']) if p['opener'] else '–'}</td>"
                    f"<td>{SIDE_LABEL[p['side']] if p['side'] else '–'}</td><td>{end}</td>"
                    f"<td>{len(hh) or '·'}</td><td>{sum(1 for h in hh if h.get('egg')) or '·'}</td></tr>")
    pull_table = f"<thead>{head}</thead><tbody>{''.join(rows)}</tbody>"

    # ---- the maps: per set, per variant, per panel of slots ----
    maps = []
    for set_, key, slots, half in SETS:
        groups = panels(P, half, slots)
        vrows = []
        for v in order[half]:
            ps = []
            for g in groups:
                hs = [[h["x"], h["y"], n["label"], p["pull"], h["p"], h["t"], h["src"], 1 if h.get("egg") else 0,
                       1 if h["on"] else 0, h.get("from"), h.get("lane")]
                      for n, p, h in hits if p[key] == v and h["slot"] in g]
                ln = []
                for l in L[v].get(str(g[0]), []):
                    l = dict(l)
                    if "fan" in l:  # each of the five possible waves, with the hits it took
                        l["fan"] = [dict(f, hits=sum(1 for h in hs if h[9] == l["spot"] and h[10] == f["to"])) for f in l["fan"]]
                    else:
                        l["hits"] = sum(1 for h in hs if h[6] == l["src"])
                    ln.append(l)
                ps.append({"slots": g, "lanes": ln, "hits": hs})
            vrows.append({"v": v, "label": vlabel(key, v), "pulls": P[half][v]["pulls"], "panels": ps,
                          "boss": nights[-1]["boss"].get(v) if key == "side" else nights[-1]["boss"].get("start")})
        maps.append({"set": set_, "rows": vrows})

    ula = Counter(h["src"] for *_, h in hits if h["slot"] in (56, 113))
    first, second = order["first"], order["second"]
    o1, o2 = first[0], first[1]
    tok = {
        "boss": "Ula&rsquo;tek", "difficulty": "Mythic", "zone": "The Venomous Abyss", "team": TEAM,
        "nights": len(nights), "pulls": len(pulls),
        "first_label": nights[0]["label"], "last_label": nights[-1]["label"],
        "broke": broke or "none",
        "hits": f"{len(hits):,}", "on_lane": f"{on_lane:,}", "on_lane_pct": _pct(on_lane, len(hits)),
        "off_lane": len(hits) - on_lane, "lane": round(LANE),
        "no_cast": sum(1 for *_, h in hits if h["slot"] is None),
        "aim_ula": sum(1 for sl in SLOTS if AIM.get(sl, {}).get("tail") == "Ula’tek"),
        "tail_slots": sum(1 for sl in SLOTS if sl not in (56, 113)),
        "weak_li": ("<li>Under half the hits sit on a lane for: " + "; ".join(f"{sl}s {lab} ({on_} of {n_})" for sl, lab, on_, n_ in weak)
                    + ". The log doesn&rsquo;t show what those waves did.</li>\n") if weak else "",
        "wall": round(WALL),
        "o1": vlabel("opener", o1), "o2": vlabel("opener", o2),
        "o1_n": P["first"][o1]["pulls"], "o2_n": P["first"][o2]["pulls"],
        "s1": SIDE_LABEL[second[0]].lower(), "s2": SIDE_LABEL[second[1]].lower(),
        "s1_n": P["second"][second[0]]["pulls"], "s2_n": P["second"][second[1]]["pulls"],
        "big_ula": ula["Ula’tek"], "big_tail": ula["big tail"],
        "eggs": sum(sum(e.values()) for e in egg_at.values()),
        "eggs_second": sum(egg_at["second"].values()), "eggs_burn": sum(egg_at["burn"].values()),
        "eggs_113": egg_at["second"][113],
        "burn_pulls": sum(1 for _, p in pulls if p["cut"] > BURN), "burn": BURN,
        "eggs_nightpages": sum(n["egg_waves"] for n in nights),
        "eggs_matched": sum(n["egg_matched"] for n in nights),
        "codes": " &middot; ".join(n["code"] for n in nights),
    }
    tables = {**{f"seq_{k}": v for k, v in seq_tables.items()}, **{f"rate_{k}": v for k, v in rate_tables.items()},
              "pair": pair_table, "nights_t": night_table, "pulls_t": pull_table}
    return tok, tables, {"maps": maps}


def render(tok: dict, tables: dict, payload: dict) -> str:
    src = with_shared(TEMPLATE.read_text(encoding="utf-8"))
    vals = {**tok, **tables}

    def sub(m):
        if m.group(1) not in vals:
            raise KeyError(f"template token {{{{{m.group(1)}}}}} has no value")
        return str(vals[m.group(1)])

    out = re.sub(r"\{\{(\w+)\}\}", sub, src)
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return out.replace("__PAYLOAD__", data)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--team", default=TEAM)
    ap.add_argument("--slug", default="ulatek-mythic-waves")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--publish", action="store_true")
    args = ap.parse_args()

    nights = [night(code, date, slug, _day(date)) for slug, code, date, _plan in recipes(args.team)]
    if not nights:
        raise SystemExit(f"no ulatek_mythic recipes for {args.team!r}")
    tok, tables, payload = build(nights)
    tok["team"] = args.team
    page = render(tok, tables, payload)
    last = nights[-1]
    title = f"Ula'tek Mythic — {args.team} — the waves of stage one"
    summary = (f"{args.team}, {tok['nights']} Mythic nights on Ula'tek ({tok['first_label']} to {tok['last_label']}, "
               f"{tok['pulls']} pulls): every Caustic Waves cast in stage one, the four patterns they follow "
               "(the opening pair of tails, then the side Ula'tek moves to), a map of each wave with the hits it did, "
               "and hits and eggs hatched per wave.")
    doc = standalone(page, last["code"], title=f"Ula'tek Mythic: the waves ({args.team})", description=summary,
                     url=f"{SITE}/reports/{args.slug}")
    if args.publish:
        path = REPORTS / f"{args.slug}.html"
        path.write_text(doc, encoding="utf-8")
        index_path = REPORTS / "index.json"
        rows = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else []
        row = {"slug": args.slug, "title": title, "date": last["date"], "kind": "analysis", "summary": summary,
               "source": f"https://www.warcraftlogs.com/reports/{last['code']}",
               "boss": "Ula'tek", "difficulty": "Mythic", "label": "The waves of stage one", "team": args.team}
        old = next((r for r in rows if r.get("slug") == args.slug), {})
        rows = [r for r in rows if r.get("slug") != args.slug] + [{**old, **row}]
        rows.sort(key=lambda r: r.get("date", ""), reverse=True)
        index_path.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"wrote {path} ({len(doc):,} bytes) and updated {index_path.name}")
    else:
        out = args.out or Path(f"{args.slug}.html")
        out.write_text(doc, encoding="utf-8")
        print(f"wrote {out} ({len(doc):,} bytes)")


if __name__ == "__main__":
    main()
