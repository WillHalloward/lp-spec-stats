"""Turn the analysis into the page: every table is built here as rows, and
the page's script only draws them. Every number the prose says is a token."""

from __future__ import annotations

import html
import json
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from ..page import with_shared
from . import spells as S
from .analyze import Analysis

TEMPLATE = Path(__file__).parent / "template.html"

FATE_LABEL = {
    "soaked": "Broken in a Coils soak",
    "wave": "Hatched: wave",
    "pool": "Hatched: venom pool",
    "collision": "Hatched: touched a carrier",
    "died, egg hatched": "Carrier died, egg hatched",
    "died": "Carrier died, no hatch",
    "floor": "Left on the floor",
    "hatched, cause not logged": "Hatched, cause not logged",
    "pull ended": "Still carried at the end",
    "other": "Came off, no cause logged",
}


def _big(x: float) -> str:
    return f"{x / 1e6:.1f}M" if x >= 1e6 else f"{round(x / 1e3)}k" if x >= 1e3 else f"{round(x)}"


def _pct(a, b) -> str:
    return f"{round(100 * a / b)}%" if b else "–"


def _med(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return None
    m = round(statistics.median(xs), 1)
    return int(m) if m == int(m) and all(isinstance(x, int) for x in xs) else m


def _over(slam: dict) -> int:
    """Soakers past eight. The hit stops falling at eight, so they're counted from Soul Constrictor."""
    return max(0, len(slam["in"]) - 8) if slam["soakers"] >= 8 else 0


def _soakers(slam: dict) -> str:
    """Soakers in a slam: the count under eight, '8' when full, '8 +2' with two more than needed."""
    if slam["soakers"] < 8:
        return str(slam["soakers"])
    return f"8 +{_over(slam)}" if _over(slam) else "8"


def _who(a: Analysis, p: str) -> dict:
    """A player cell: name, class colour, role."""
    a_ = a.actors[a.players[p]["id"]]
    return {"p": p, "cls": a_.get("subType", ""), "role": a.role.get(p, "")}


FEW_MIN = 3  # minutes alive below which a per-minute rate is too noisy to compare


def _rate(n, mins: float) -> object:
    """n per minute alive; a small sample is marked so the page mutes it."""
    v = f"{n / max(mins, 0.1):.2f}"
    return {"v": v, "few": f"only {mins:.1f} minutes alive: too few to compare"} if mins < FEW_MIN else v


def _heat(v, hi, kind="bad"):
    """A grid cell: the value and how strongly to shade it (0..1)."""
    if v in (None, 0):
        return {"v": "" if v is None else "·", "h": 0, "k": kind}
    return {"v": v, "h": round(min(1.0, v / hi), 2) if hi else 0, "k": kind}


# An egg that broke this long before the wipe still counts against it: its
# Viper's Putrid Membrane lasts 20s, and a Viper is first seen (first damage)
# after it hatches, never before.
WIPE_EGG_S = 20.0
EGG_SHORT = {"wave": "wave", "collision": "carriers touching", "pool": "venom pool", "died, egg hatched": "carrier died",
             "floor": "left on the floor", "no carrier drop logged": "not traced"}


def egg_tools(d: dict):
    """(carrier_end, egg_reason) for one night: why each egg broke, in the
    words the night page uses. The progress page names wipes with these too."""
    # An egg whose carrier died: what killed the carrier says why it broke.
    # Noxious Shell is the egg's own damage, so that carrier bled out.
    deaths_of = defaultdict(list)
    for x in d["extras"]["deaths"] + [x for p in d["pulls"] for x in p["wiped_by"]]:
        if x not in deaths_of[(x["pull"], x["player"])]:
            deaths_of[(x["pull"], x["player"])].append(x)

    def carrier_end(pull, carrier, by_t, lag=S.VIPER_LAG + 2):
        """'carrier bled out' / 'carrier died to Caustic Waves', or None."""
        ds = [x for x in deaths_of.get((pull, carrier), []) if by_t - lag <= x["t"] <= by_t + 0.5]
        if not ds:
            return None
        x = max(ds, key=lambda x: x["t"])
        if x["by"] == "Noxious Shell":
            return "carrier bled out"
        adds = {"Tail (Gore Rattle)": "the tail", "Vipers": "a Viper", "Wretch": "the Wretch", "Rawlings": "a Rawling"}
        return "carrier died to " + (adds.get(x["src"], x["src"]) if x["by"] == "Melee" else x["by"])

    def egg_reason(v):
        if v["cause"] == "died, egg hatched" and v.get("player"):
            r = carrier_end(v["pull"], v["player"], v["t"])
            if r:
                return r
        return EGG_SHORT.get(v["cause"], v["cause"])

    return carrier_end, egg_reason


def tables(a: Analysis, d: dict) -> dict:
    T: dict = {}
    pulls = d["pulls"]
    fight_of = {p["pull"]: p["fid"] for p in pulls}
    plist = [p["pull"] for p in pulls]
    order = sorted(a.players, key=lambda p: ({"tank": 0, "healer": 1}.get(a.role.get(p), 2), p))
    heart = {h["pull"]: h for h in d["heart"]["pulls"]}

    # ---------- the night ----------
    carrier_end, egg_reason = egg_tools(d)
    vipers_of = defaultdict(list)
    for v in d["vipers"]:
        vipers_of[v["pull"]].append(v)

    def wiped_by(p):
        """What lost the pull. Eggs that broke in the WIPE_EGG_S before the wipe
        come first, since any Viper is a wipe reason; then the run of deaths that
        made the wipe, by what killed them: '3 eggs broke (wave) → Spectral
        Coils ×2, Putrid Membrane'. Hover for who and when."""
        ws = p["wiped_by"]
        if p["wipe"] is None or (not ws and p.get("wipe_kind") != "vipers"):
            return "–"
        w = p["wipe"]
        broke = sorted((v for v in vipers_of[p["pull"]] if w - WIPE_EGG_S <= v["t"] <= w), key=lambda v: v["t"])
        if p.get("wipe_kind") == "vipers":
            mmss = lambda t: f"{int(t // 60)}:{int(t % 60):02d}"
            why = Counter(egg_reason(v) for v in broke)
            txt = "2 Vipers up" + (" in stage two" if p["s2_clean"] else "") + (" (" + ", ".join(k if n == 1 else f"{k} {n}" for k, n in why.most_common()) + ")" if why else "")
            tip = ("Vipers seen: " + "; ".join(f"{mmss(v['t'])} " + (f"{v['player']}'s egg, " if v.get("player") else "")
                                               + egg_reason(v) for v in broke)) if broke else "two Vipers up at once"
            return f'<span title="{html.escape(tip, quote=True)}">{html.escape(txt)}</span>'
        groups = defaultdict(list)
        for x in ws:
            groups[x["src"] if x["by"] == "Melee" else x["by"]].append(x)
        parts = []
        for lab, v in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[1][0]["t"])):
            txt = lab + (f" ×{len(v)}" if len(v) > 1 else "")
            eggs = Counter((x.get("egg_of") and x["egg_cause"] == "died, egg hatched"
                            and carrier_end(x["pull"], x["egg_of"], x["t"], lag=60))
                           or S.VIPER_FROM_SHORT.get(x["egg_cause"], x["egg_cause"]) for x in v if x.get("egg_cause"))
            if eggs:
                txt += " (" + ", ".join(k if n == len(v) or len(eggs) == 1 else f"{k} {n}" for k, n in eggs.most_common()) + ")"
            parts.append(txt)
        mmss = lambda t: f"{int(t // 60)}:{int(t % 60):02d}"
        tip = "; ".join(f"{mmss(x['t'])} {x['player']}: "
                        + (x["src"] if x["by"] == "Melee" else x["by"])
                        + (f" ({x['note']})" if x["note"] else "") for x in sorted(ws, key=lambda x: x["t"]))
        txt = ", ".join(parts)
        if broke:
            why = Counter(egg_reason(v) for v in broke)
            txt = (f"{len(broke)} egg{'s' if len(broke) > 1 else ''} broke ("
                   + ", ".join(k if len(why) == 1 else f"{k} {n}" if n > 1 else k for k, n in why.most_common())
                   + ") → " + txt)
            tip = ("Vipers seen: " + "; ".join(f"{mmss(v['t'])} " + (f"{v['player']}'s egg, " if v.get("player") else "")
                                               + egg_reason(v) for v in broke)
                   + ". Deaths: " + tip)
        return f'<span title="{html.escape(tip, quote=True)}">{html.escape(txt)}</span>'

    rows = []
    for p in pulls:
        h = heart.get(p["pull"])
        reach = "stage two" if p["s2_clean"] else ("amp" if h else "stage one")
        rows.append([p["pull"], p["fid"], f"{p['dur']:.0f}s", f"{p['pct']:.1f}%", reach,
                     f"{p['wipe']:.0f}s" if p["wipe"] is not None else "–", wiped_by(p), "right" if p["side"] == "R" else "left",
                     p["vipers1"], p["vipers2"],
                     f"{h['pre']}% → {h['post']}%" if h and h["pre"] and h["post"] else "–"])
    T["pulls"] = {"cols": ["Pull", "Fight", "Length", "Boss", "Reached", "Wipe from", "Wiped by", "Relocated", "Vipers, eggs 1",
                           "Vipers, eggs 2", "Amp: boss before → after"], "rows": rows,
                  "wrapcols": [6], "leftcols": [6]}

    deaths = []
    for x in d["extras"]["deaths"]:
        if x.get("egg_cause") == "died, egg hatched" and x.get("egg_of"):
            r = carrier_end(x["pull"], x["egg_of"], x["t"], lag=60)
            if r:
                x = dict(x, note="from an egg whose " + r)
        deaths.append(x)
    def who(v):
        # each player once, with the pulls they died in; a Viper death also says whose egg it was
        by_p = defaultdict(list)
        for x in sorted(v, key=lambda x: (x["pull"], x["t"])):
            egg = x.get("egg_of")
            tag = "" if x.get("egg_cause") is None else (" own egg" if egg == x["player"] else f" {egg}'s egg" if egg else " egg not traced")
            by_p[x["player"]].append(f"{x['pull']}{tag}")
        return ", ".join(f"{p} ({', '.join(by_p[p])})" for p in sorted(by_p))
    n_pulls = len(pulls)
    in_pulls = lambda v: f"in {len({x['pull'] for x in v})} of {n_pulls} pulls"
    bysrc = defaultdict(list)
    for x in deaths:
        bysrc[x["src"]].append(x)
    src_order = sorted(bysrc, key=lambda k: -len(bysrc[k]))
    ded = defaultdict(list)
    for x in deaths:
        ded[(x["src"], x["by"], x["note"])].append(x)
    rows = []
    for src in src_order:
        v = bysrc[src]
        rows.append({"section": [src, len(v), f"{len(v) / len(deaths):.0%}", in_pulls(v), ""]})
        for (s_, by, note), w in sorted(ded.items(), key=lambda kv: -len(kv[1])):
            if s_ == src:
                cause = by if not note else f"{by} <span class='muted'>· {note}</span>"
                rows.append([cause, len(w), "", ", ".join(str(n) for n in sorted({x["pull"] for x in w})), who(w)])
    rows.append(["All", len(deaths), "100%", in_pulls(deaths), ""])
    T["map"] = d["map"]
    T["deaths"] = {"cols": ["Killed by", "Deaths", "Share", "Pulls", "Who (pulls)"], "rows": rows,
                   "total": True, "wrapcols": [3, 4], "leftcols": [3, 4], "indent": True,
                   "colclass": {3: "pulls", 4: "who"}}

    # ---------- eggs ----------
    car = [c for c in d["carries"] if c["before_wipe"]]
    fates = [f for f in S.FATES if any(c["fate"] == f for c in car)]
    per = defaultdict(Counter)
    for c in car:
        per[c["player"]][c["fate"]] += 1
    rows = []
    for p in sorted(per, key=lambda p: -sum(per[p].values())):
        n = sum(per[p].values())
        bad = sum(per[p][f] for f in S.BAD_FATES)
        rows.append([_who(a, p), n, *[per[p][f] or "·" for f in fates], _pct(per[p]["soaked"], n - per[p]["pull ended"]), bad])
    tot = Counter(c["fate"] for c in car)
    rows.append([{"p": "All", "cls": "", "role": ""}, len(car), *[tot[f] for f in fates],
                 _pct(tot["soaked"], len(car) - tot["pull ended"]), sum(tot[f] for f in S.BAD_FATES)])
    T["eggs_players"] = {"cols": ["Player", "Eggs carried", *[FATE_LABEL[f] for f in fates], "Broken in a soak", "Hatched by the carrier"],
                         "rows": rows, "total": True}

    rows = []
    for n in plist:
        cs = [c for c in car if c["pull"] == n]
        if not cs:
            continue
        row = [n]
        for st in (1, 2):
            x = [c for c in cs if c["set"] == st]
            cnt = Counter(c["fate"] for c in x)
            row += [len(x) or "·", cnt["soaked"] or "·", sum(cnt[f] for f in S.BAD_FATES) or "·",
                    ", ".join(f"{c['player']} ({c['fate'].replace('died, egg hatched', 'died')})" for c in x if c["fate"] in S.BAD_FATES) or ""]
        rows.append(row)
    T["eggs_pulls"] = {"cols": ["Pull", "Eggs 1: carried", "soaked", "hatched", "who", "Eggs 2: carried", "soaked", "hatched", "who"],
                       "rows": rows, "wrapcols": [4, 8]}

    # second egg set: when they were picked up against the 113s wave
    rows = []
    pick2 = defaultdict(list)
    lost_at = {p["pull"]: p["wipe"] for p in pulls}
    picked = [c for c in d["carries"] if c["set"] == 2 and (lost_at[c["pull"]] is None or c["on"] < lost_at[c["pull"]])]
    for n in plist:
        x = sorted(c["on"] for c in picked if c["pull"] == n)
        if not x:
            continue
        p = next(q for q in pulls if q["pull"] == n)
        rows.append([n, len(x), sum(t < 105 for t in x), sum(105 <= t < 116 for t in x), sum(t >= 116 for t in x),
                     f"{x[-1]:.1f}s", p["vipers2"]])
        for c in picked:
            if c["pull"] == n:
                pick2[c["player"]].append(c["on"])
    T["pick2"] = {"cols": ["Pull", "Eggs picked up", "before 105s", "105–116s (the wave lands 113s)", "after 116s",
                           "Last pickup", "Vipers from eggs 2"], "rows": rows}
    # raw numbers for the timeline above the table: every second-set pickup, and
    # whether that egg went on to hatch off its carrier
    T["pick2_times"] = [{"pull": n, "vipers": next(q for q in pulls if q["pull"] == n)["vipers2"],
                         "eggs": [[round(c["on"], 1), int(c["fate"] in S.BAD_FATES and c["before_wipe"])]
                                  for c in sorted((c for c in picked if c["pull"] == n), key=lambda c: c["on"])]}
                        for n in plist if any(c["pull"] == n for c in picked)]
    T["pick2_players"] = {"cols": ["Player", "Second-set eggs", "Median pickup", "Picked up 105–116s"],
                          "rows": [[_who(a, p), len(v), f"{_med(v):.1f}s", sum(105 <= t < 116 for t in v)]
                                   for p, v in sorted(pick2.items(), key=lambda kv: _med(kv[1]))]}

    vc = Counter(v["cause"] for v in d["vipers"])
    T["vipers"] = {"cols": ["What hatched it", "Vipers", "In eggs 1", "In eggs 2", "After the wipe call"],
                   "rows": [[k if k == "no carrier drop logged" else FATE_LABEL.get(k, k), n,
                             sum(1 for v in d["vipers"] if v["cause"] == k and v["set"] == 1),
                             sum(1 for v in d["vipers"] if v["cause"] == k and v["set"] == 2),
                             sum(1 for v in d["vipers"] if v["cause"] == k and not v["before_wipe"]) or "·"]
                            for k, n in vc.most_common()]}

    sh = d["shells"]
    rows = []
    for st in (1, 2):
        xs = [x for x in sh["sets"] if x["set"] == st and x["opened"]]
        if xs:
            rows.append([f"Eggs {st}", len(xs), f"{_med([x['first'] for x in xs])}s", f"{_med([x['median'] for x in xs])}s",
                         f"{_med([x['last'] for x in xs])}s" if any(x["last"] for x in xs) else "–",
                         f"{min(x['last'] for x in xs if x['last'])}s" if any(x["last"] for x in xs) else "–"])
    T["shell_sets"] = {"cols": ["Set", "Pulls", "First shell open (median)", "Half open (median)", "All 8 open (median)", "All 8 open, fastest"],
                       "rows": rows}
    sp = sh["players"]
    tot_shell = sum(v["shell"] for v in sp.values()) or 1
    T["shell_players"] = {"cols": ["Player", "Into the shells", "Share", "Into eggs after the shell broke"],
                          "rows": [[_who(a, p), _big(v["shell"]), _pct(v["shell"], tot_shell), _big(v["after"])]
                                   for p, v in sorted(sp.items(), key=lambda kv: -kv[1]["shell"])]}

    # ---------- waves ----------
    wv = d["waves"]
    wc = Counter(w["player"] for w in wv)
    wp = defaultdict(Counter)
    for w in wv:
        wp[w["player"]][w["pull"]] += 1
    mins = d["minutes"]
    rows = []
    for p in sorted(a.players, key=lambda p: -wc[p] / max(mins.get(p, 0), 0.1)):
        rows.append([_who(a, p), wc[p], f"{mins.get(p, 0):.0f}", _rate(wc[p], mins.get(p, 0)), len(wp[p])])
    T["waves_players"] = {"cols": ["Player", "Waves hit by", "Minutes alive (stage one)", "Per minute alive", "Pulls hit"], "rows": rows,
                          "bars": {3: "lower"}, "median": True}
    # shaded by waves per stage-one minute alive in that pull, so a pull cut short by
    # an early death doesn't look clean; a pull the player sat out reads "out"
    fid_of = {n: f for f, n in a.pull_no.items()}
    pm = {(p, n): a.pull_minutes_alive(fid_of[n], p) for p in order for n in plist}
    rate = {k: wp[k[0]][k[1]] / v for k, v in pm.items() if v >= 0.25 and wp[k[0]][k[1]]}
    hi_r = max(rate.values(), default=1)

    def wave_cell(p, n):
        if not a.in_pull(fid_of[n], p):
            return {"v": "out", "out": 1}
        c = _heat(wp[p][n], 1)
        c["h"] = round(min(1.0, rate.get((p, n), hi_r if wp[p][n] else 0) / hi_r), 2) if wp[p][n] else 0
        c["t"] = f"{wp[p][n]} waves in {pm[(p, n)]:.1f} stage-one minutes alive"
        return c
    T["waves_grid"] = {"cols": ["Player", *plist], "grid": True,
                       "rows": [[_who(a, p), *[wave_cell(p, n) for n in plist]] for p in order]}
    bins = Counter(int(w["t"] // 10) * 10 for w in wv)
    T["waves_time"] = {"cols": ["Fight time", "Wave hits", "What's going on"],
                       "rows": [[f"{b}–{b + 10}s", bins[b], WAVE_CONTEXT.get(b, "")] for b in sorted(bins)]}

    # ---------- Coils soaks ----------
    sl = d["soaks"]["slams"]
    rows = []
    for n in plist:
        x = {s["slam"]: s for s in sl if s["pull"] == n}
        if not x:
            continue
        cell = lambda k: (f"{_soakers(x[k])} · {_big(x[k]['hit'])}"
                          + ("" if x[k]["before_wipe"] else " ✝")) if k in x else "–"
        xtra = sum(e["extra"] for e in d["soaks"]["extra"] if e["pull"] == n)
        rows.append([n, *[cell(k) for k in (1, 2, 3, 4)], _big(xtra) if xtra >= 500 else "·",
                     "right" if next(q for q in pulls if q["pull"] == n)["side"] == "R" else "left"])
    # raw numbers for the dot grid: soakers (8 = eight or more), hit, before the wipe
    T["slams_dots"] = [{"pull": n, "side": "right" if next(q for q in pulls if q["pull"] == n)["side"] == "R" else "left",
                        "s": [[min(s["soakers"], 8), s["hit"], int(bool(s["before_wipe"])), _over(s)] if s else None
                              for s in ({x["slam"]: x for x in sl if x["pull"] == n}.get(k) for k in (1, 2, 3, 4))]}
                       for n in plist if any(x["pull"] == n for x in sl)]
    T["slams"] = {"cols": ["Pull", "Slam 1 (~40s)", "Slam 2 (~44s)", "Slam 3 (~134s, west)", "Slam 4 (~138s, east)", "Extra damage", "Relocated"],
                  "rows": rows}
    ver = [v for v in d["soaks"]["verdicts"] if v["before_wipe"]]
    rows = []
    for p in order:
        if p in a.flex:
            continue
        by_groups = a.coils2_mode == "groups"
        r = [_who(a, p)] + ([a.group.get(p) or "–"] if by_groups else [])
        for k in (1, 2):
            c = Counter(v["verdict"] for v in ver if v["player"] == p and v["coils"] == k)
            r += [c["right"] or "·", c["wrong"] or "·", c["missed"] or "·"]
        if by_groups:
            c2 = [v for v in ver if v["player"] == p and v["coils"] == 2 and not v["carrier"]]
            by_side = {sd: Counter(v["verdict"] for v in c2 if v["side"] == sd) for sd in ("L", "R")}
            r.append(" · ".join(f"{'left' if sd == 'L' else 'right'} {by_side[sd]['right']}/{sum(by_side[sd].values())}"
                                for sd in ("L", "R") if by_side[sd]))
        rows.append(r)
    if a.coils2_mode == "groups":
        cols = ["Player", "Group", "Coils 1: right", "wrong", "missed", "Coils 2: right", "wrong", "missed",
                "Coils 2 non-carrier, by relocation side"]
    else:
        cols = ["Player", "Coils 1: right", "wrong", "missed", "Coils 2: right", "wrong", "missed"]
    T["soak_players"] = {"cols": cols, "rows": rows}
    # what the short soaks cost: damage above the eight-soaker floor, per player and slam
    ex = d["soaks"]["extra"]
    xp = defaultdict(Counter)
    for x in ex:
        xp[x["player"]][x["slam"]] += x["extra"]
    cost = lambda v: _big(v) if v >= 500 else "·"
    xs = Counter()
    for x in ex:
        xs[x["slam"]] += x["extra"]
    # a slam the night always filled (the carriers' slams, usually) gets no column
    ks = [k for k in (1, 2, 3, 4) if xs[k] >= 500]
    rows = [[_who(a, p), *[cost(xp[p][k]) for k in ks], cost(sum(xp[p].values()))] for p in order if p in xp]
    rows.append([{"p": "All", "cls": "", "role": ""}, *[cost(xs[k]) for k in ks], cost(sum(xs.values()))])
    slam_lab = {1: "Slam 1 (~40s)", 2: "Slam 2 (~44s)", 3: "Slam 3 (~134s)", 4: "Slam 4 (~138s)"}
    T["soak_cost"] = {"cols": ["Player", *[slam_lab[k] for k in ks], "Extra damage taken"],
                      "rows": rows, "total": True}
    # first Coils: non-carriers caught in slam 1
    c1 = Counter(v["player"] for v in ver if v["coils"] == 1 and not v["carrier"] and v["verdict"] == "wrong")
    c1n = Counter(v["player"] for v in ver if v["coils"] == 1 and not v["carrier"])
    # everyone scored as a non-carrier on the first Coils, a clean record included
    T["soak1_wrong"] = {"cols": ["Player", "In slam 1 (the carriers')", "Of pulls", "Share of pulls"],
                        "rows": [[_who(a, p), c1[p] or "·", c1n[p],
                                  _pct(c1[p], c1n[p]) if c1n[p] >= 5
                                  else {"v": _pct(c1[p], c1n[p]), "few": f"only {c1n[p]} pull{'s' if c1n[p] != 1 else ''}"}]
                                 for p in order if c1n[p]],
                        "bars": {3: "lower"}, "median": True}

    # ---------- the Wretch ----------
    bh = d["bubbles"]["hits"]
    bc = Counter(h["player"] for h in bh)
    bd = Counter(h["player"] for h in bh if h["died"])
    T["bubble_players"] = {"cols": ["Player", "Outside the bubble", "Died within 3s", "Per minute alive"],
                           "rows": [[_who(a, p), bc[p] or "·", bd[p] or "·", _rate(bc[p], mins.get(p, 0))]
                                    for p in order if p not in a.flex],
                           "bars": {3: "lower"}, "median": True}
    T["bubble_casts"] = {"cols": ["Pull", "Fester Burst at", "Outside", "Who"],
                         "rows": [[c["pull"], f"{c['t']:.0f}s", len(c["missed"]) or "·", ", ".join(c["missed"])]
                                  for c in d["bubbles"]["casts"] if c["missed"]], "wrapcols": [3]}
    wr = d["wretches"]["rows"]
    rows = []
    for k, (lo, hi_) in ((1, (0, 40)), (2, (60, 100))):
        x = [w for w in wr if lo <= w["first"] < hi_]
        if not x:
            continue
        killed = [w for w in x if w["killed"]]
        rows.append([f"Wretch {k} (lands {'3s' if k == 1 else '72s'})", len(x), len(killed),
                     f"{_med([w['last'] - w['first'] for w in killed]):.0f}s" if killed else "–",
                     sum(1 for w in x if w["enraged"] is not None and (not w["killed"] or w["last"] > w["enraged"])),
                     f"{_med([w['bursts'] for w in x])}"])
    T["wretch_rows"] = {"cols": ["Add", "Pulls", "Killed", "Median life when killed", "Lived to enrage", "Median bursts cast"], "rows": rows}
    wd = d["wretches"]["players"]
    dd = {p: v for p, v in wd.items() if v > 0 and a.role.get(p) == "dps"}
    totw = sum(dd.values()) or 1
    rest = sorted((p for p, v in wd.items() if v > 0 and p not in dd), key=lambda p: (a.role.get(p) != "tank", p))
    T["wretch_players"] = {"cols": ["Player", "Damage to Wretches", "Share of damage dealers&rsquo;"],
                           "rows": [[_who(a, p), _big(v), _pct(v, totw)] for p, v in sorted(dd.items(), key=lambda kv: -kv[1])]
                           + [[_who(a, p), _big(wd[p]), "–"] for p in rest]}

    # ---------- the heart ----------
    hp = d["heart"]["pulls"]
    T["heart_pulls"] = {"cols": ["Pull", "Up at 145s", "Window", "Damage", "On the heart", "On the body", "Boss before", "Boss after", "Amp did"],
                        "rows": [[h["pull"], h["alive"], f"{h['dur']:.0f}s", _big(h["dmg"]), _big(h["heart"]), _big(h["boss"]),
                                  f"{h['pre']}%" if h["pre"] else "–", f"{h['post']}%" if h["post"] else "–",
                                  f"{h['pre'] - h['post']:.1f}%" if h["pre"] and h["post"] else "–"]
                                 for h in sorted(hp, key=lambda h: h["pull"])]}
    # raw numbers for the scatter: raiders up against what the window did
    T["heart_points"] = [{"pull": h["pull"], "up": h["alive"], "dur": round(h["dur"], 1), "dmg": h["dmg"],
                          "amp": round(h["pre"] - h["post"], 1) if h["pre"] and h["post"] else None}
                         for h in sorted(hp, key=lambda h: h["pull"])]
    pp = d["heart"]["per_pull"]
    full = [h["pull"] for h in hp if h["alive"] >= 16]
    stats = {}
    for p in a.players:
        vals = [(sum(pp[str(n)][p]) if str(n) in pp else sum(pp[n][p])) for n in full
                if (pp.get(str(n)) or pp.get(n) or {}).get(p)]
        if vals:
            stats[p] = vals
    T["heart_players"] = {"cols": ["Player", "Windows (16+ up)", "Median", "Best", "On the heart, share of own"],
                          "rows": []}
    for p, v in sorted(stats.items(), key=lambda kv: -_med(kv[1])):
        hh = sum((pp.get(str(n)) or pp.get(n))[p][0] for n in full if (pp.get(str(n)) or pp.get(n) or {}).get(p))
        T["heart_players"]["rows"].append([_who(a, p), len(v), _big(_med(v)), _big(max(v)), _pct(hh, sum(v))])
    hi = max((sum(x) for n in full for x in (pp.get(str(n)) or pp.get(n)).values()), default=1)
    T["heart_grid"] = {"cols": ["Player", *full], "grid": True,
                       "rows": [[_who(a, p), *[{"v": _big(sum((pp.get(str(n)) or pp.get(n))[p])), "h": round(sum((pp.get(str(n)) or pp.get(n))[p]) / hi, 2), "k": "good"}
                                               if (pp.get(str(n)) or pp.get(n) or {}).get(p) else {"v": "", "h": 0, "k": "good"} for n in full]]
                                for p in order if p in stats]}

    # ---------- the rest ----------
    tb = d["extras"]["toxic_burn"]
    # the tanks, who block the stream (their stacks are the job: no rate), and anyone else who took a stack
    T["toxic_burn"] = {"cols": ["Player", "Toxic Burn stacks", "Per minute alive"],
                       "rows": [[_who(a, p), tb.get(p) or "·",
                                 "–" if a.role.get(p) == "tank" else _rate(tb.get(p, 0), mins.get(p, 0))]
                                for p in order if a.role.get(p) == "tank" or tb.get(p)],
                       "bars": {2: "lower"}}
    T["wrath"] = {"cols": ["Pull", "At", "Players hit"], "rows": [[w["pull"], f"{w['t']}s", w["hit"]] for w in d["extras"]["wrath_fails"]]}
    re_ = d["extras"]["rawlings_enraged"]
    T["rawlings"] = {"cols": ["Pull", "Rawlings that enraged", "Acidic Expulsions cast"],
                     "rows": [[n, re_.get(n) or re_.get(str(n)) or "·", d["extras"]["expulsions"].get(n) or d["extras"]["expulsions"].get(str(n)) or "·"]
                              for n in plist if (re_.get(n) or re_.get(str(n)))]}
    # ---------- Stage Two: sides ----------
    sd = d["sides"]
    if sd["planned"]:
        SIDE = {"L": "left", "R": "right"}
        cell_of = {(c["player"], c["pull"]): c for c in sd["cells"]}
        plan_of = {c["player"]: c["planned"] for c in sd["cells"]}

        def side_cell(p, n):
            c = cell_of.get((p, n))
            if not c:
                return {"v": "out", "out": 1}
            if c["side"] == "dead":
                return "–"
            if c["side"] is None:
                return {"v": "?", "h": 0, "k": "bad", "t": "no position logged"}
            where = f"{abs(c['x']):.0f} yd {'west' if c['x'] < 0 else 'east'}"
            if c["side"] == "mid":
                return {"v": "mid", "h": 0.4, "k": "bad", "t": f"not on a side yet: {where}"}
            if c["planned"] and c["side"] != c["planned"]:
                return {"v": SIDE[c["side"]][0].upper(), "h": 0.8, "k": "bad",
                        "t": f"planned {SIDE[c['planned']]}, stood {SIDE[c['side']]} ({where})"}
            return {"v": SIDE[c["side"]][0].upper(), "h": 0, "k": "bad", "t": where}

        def wrong(p):
            return sum(1 for n in sd["pulls"] if (c := cell_of.get((p, n))) and c["planned"]
                       and c["side"] in ("L", "R", "mid") and c["side"] != c["planned"])

        groups_of = lambda side: sorted({a.group[p] for p in a.group if plan_of.get(p) == side})
        rows = []
        for side, label in (("L", "Left (west)"), ("R", "Right (east)"), (None, "No side in the plan")):
            ps = [p for p in order if plan_of.get(p, None) == side and any((p, n) in cell_of for n in sd["pulls"])]
            if not ps:
                continue
            gs = groups_of(side) if side else []
            rows.append({"section": [label + (f": groups {' and '.join(map(str, gs))}" if gs else ""),
                                     "", *[""] * len(sd["pulls"]), ""]})
            rows += [[_who(a, p), a.group.get(p, "–"), *[side_cell(p, n) for n in sd["pulls"]], wrong(p) or "·"]
                     for p in ps]
        T["s2_sides"] = {"cols": ["Player", "Group", *[f"Pull {n}" for n in sd["pulls"]], "Wrong side"],
                         "grid": True, "rows": rows}
    else:
        T["s2_sides"] = None

    # ---------- Stage Two: tethers ----------
    tr = d["tethers"]
    if tr["rounds"] and any(r["plan"] for r in tr["rounds"]):
        def tv(r):
            plan = r["plan"]
            sizes = [len(db["snaps"]) for db in r["debuffs"]]
            done = not r["unsnapped"]
            xt = sum(db["ticks"] - 3 for db in r["debuffs"])
            xd = max(0, len(sizes) - len(plan)) if plan and done else 0
            return sizes, done, xt, xd

        def snap_txt(db):
            out = []
            for x in db["snaps"]:
                nm = html.escape(x["player"])
                if x["died"]:
                    out.append(f"{nm} ✝" + (f" {x['delay']:.1f}" if x["delay"] else ""))
                elif x["player"] in db["late"]:
                    out.append(f"<b style=\"color:var(--crit)\">{nm} {x['delay']:.1f}</b>")
                else:
                    out.append(nm + (f" {x['delay']:.1f}" if x["delay"] else ""))
            return ", ".join(out)

        def strip(db):
            """0-4s after the debuff's first snap: a dot per snap, the 2s+ zone shaded (a snap there adds a tick)."""
            W, H, pad = 150, 16, 5
            x = lambda t: pad + min(t, S.VEIN_DUR) / S.VEIN_DUR * (W - 2 * pad)
            o = [f'<svg class="tstrip" width="{W}" height="{H}" viewBox="0 0 {W} {H}" aria-hidden="true">',
                 f'<rect x="{x(S.VEIN_TICK):.1f}" y="1" width="{x(S.VEIN_DUR) - x(S.VEIN_TICK):.1f}" height="{H - 2}" '
                 f'style="fill:color-mix(in srgb,var(--crit) 18%,transparent)"/>',
                 f'<line x1="{pad}" x2="{W - pad}" y1="{H / 2}" y2="{H / 2}" style="stroke:var(--rule)"/>']
            for sn in db["snaps"]:
                late = sn["player"] in db["late"]
                o.append(f'<circle cx="{x(sn["delay"]):.1f}" cy="{H / 2}" r="3.5" '
                         f'style="fill:{"var(--crit)" if late else "var(--ink)"};fill-opacity:.85"/>')
            return "".join(o) + "</svg>"

        def who(db):
            out = []
            for k, x in enumerate(db["snaps"]):
                nm = html.escape(x["player"]) + (" ✝" if x["died"] else "")
                t = "first" if k == 0 else f"+{x['delay']:.1f}s"
                txt = f"{nm} <span class=\"muted\">{t}</span>"
                out.append(f"<b style=\"color:var(--crit)\">{nm} {t}</b>" if x["player"] in db["late"] else txt)
            return ", ".join(out)

        rows = []
        for r in tr["rounds"]:
            sizes, done, xt, xd = tv(r)
            plan = "/".join(map(str, r["plan"])) if r["plan"] else "none"
            played = "/".join(map(str, sizes)) or "nobody"
            bits = [f"<b>Pull {r['pull']}</b>", f"plan {plan}", f"played {played}"]
            if not done:
                bits.append(f"wiped with {len(r['unsnapped'])} still tethered")
            if xd:
                bits.append(f"<b style=\"color:var(--crit)\">{xd} extra debuff{'s' if xd > 1 else ''}</b>")
            if xt:
                bits.append(f"<b style=\"color:var(--crit)\">{xt} extra tick{'s' if xt > 1 else ''}</b>")
            if r["debuffs"]:
                bits.append(f"{_big(sum(db['damage'] for db in r['debuffs']))} Blight Vein taken")
            rows.append({"section": [" · ".join(bits)]})
            n = len(r["debuffs"])
            for k, db in enumerate(r["debuffs"]):
                extra = r["plan"] and done and k >= len(r["plan"])
                rows.append([f"{k + 1} of {n}", len(db["snaps"]),
                             f"{db['spread']:.1f}" if len(db["snaps"]) > 1 else "–", strip(db),
                             {**_heat(db["ticks"] - 3, 1), "v": db["ticks"]} if db["ticks"] > 3 else db["ticks"],
                             " → ".join(map(str, db["stacks"])) or "–",
                             _big(db["damage"]), who(db)])
        T["tethers"] = {"cols": ["Debuff", "Snaps", "Spread (s)", "When they snapped (0–4s)", "Ticks",
                                 "Stacks per tick", "Blight Vein", "Who, after the first snap"],
                        "rows": rows, "wrapcols": [7], "leftcols": [7], "indent": True}
        per = defaultdict(lambda: {"n": 0, "delays": [], "late": 0, "died": 0})
        for r in tr["rounds"]:
            for p in r["tethered"]:
                per[p]["n"] += 1
            for i, db in enumerate(r["debuffs"]):
                for x in db["snaps"]:
                    q = per[x["player"]]
                    if x["died"]:
                        q["died"] += 1
                        continue
                    q["delays"].append(x["delay"])
                    q["late"] += x["player"] in db["late"]
        def delay_cell(q):
            if not q["delays"]:
                return "–"
            v = f"{statistics.median(q['delays']):.1f}"
            return {"v": v, "few": f"only {len(q['delays'])} snap"} if len(q["delays"]) < 2 else v
        T["tether_players"] = {"cols": ["Player", "Tethers", "Snapped", "Median delay (s)", "Added a tick",
                                        "Died tethered"],
                               "bars": {3: "lower"},
                               "rows": [[_who(a, p), per[p]["n"], len(per[p]["delays"]), delay_cell(per[p]),
                                         per[p]["late"] or "·", per[p]["died"] or "·"]
                                        for p in order if p in per]}
    else:
        T["tethers"] = T["tether_players"] = None

    # ---------- Stage Two: Wardens ----------
    wd = [p for p in d["wardens"]["pulls"] if any(w["gest"] for w in p["wardens"])]
    if d["sides"]["planned"] and wd:
        def side_w(p, sd):
            return next((w for w in p["wardens"] if w["side"] == sd), None)

        def died_cell(p, w):
            if not w:
                return "–"
            late = [g for g in w["gest"][1:] if w["died"] is None or g["t"] <= w["died"]]
            bad = any(g["clutches"] for g in late)
            if w["died"] is None:
                return {"v": "alive", "h": 0.7 if bad else 0, "k": "bad",
                        "t": f"still alive at the wipe, {p['cut']:.0f}s into stage two"}
            if late:
                g = late[0]
                return {"v": f"{w['died']:.1f}", "h": 0.7 if bad else 0, "k": "bad",
                        "t": f"died {w['died'] - g['t']:.1f}s after its second Writhing Gestation ({g['t']:.1f}s), "
                             f"which made {g['clutches']} Clutch{'es' if g['clutches'] != 1 else ''}"}
            return f"{w['died']:.1f}"

        def clutch_cell(w):
            if not w or not w["gest"]:
                return "–"
            v = " + ".join(str(g["clutches"]) for g in w["gest"])
            tot = sum(g["clutches"] for g in w["gest"])
            return {"v": v, "h": round(min(1.0, tot / 8), 2) if tot else 0, "k": "bad",
                    "t": "; ".join(f"Gestation at {g['t']:.1f}s: {g['clutches']}" for g in w["gest"])} if tot else v

        rows = []
        for p in wd:
            L, R = side_w(p, "L"), side_w(p, "R")
            mal = sum(w["malice"] for w in p["wardens"])
            thr = sum(w["malice_through"] for w in p["wardens"])
            rows.append([p["pull"], died_cell(p, L), clutch_cell(L), died_cell(p, R), clutch_cell(R),
                         _heat(sum(p["later"].values()), 4),
                         _heat(sum(w["fangs2"] for w in p["wardens"]), 1),
                         f"{mal}" if mal else "·", _heat(thr, 2)])
        T["wardens"] = {"cols": ["Pull", "Left: died (s)", "Left: Clutches", "Right: died (s)", "Right: Clutches",
                                 "Later Clutches", "Second Fangs", "Malice cast", "Malice went through"], "rows": rows}
    else:
        T["wardens"] = None

    # ---------- Stage Two: eggs ----------
    eg = d["s2_eggs"]
    sm = [x for x in eg["small"] if x["before_wipe"]]
    bg = eg["big"]
    if d["sides"]["planned"] and (sm or bg):
        pls = sorted({x["pull"] for x in sm} | {b["pull"] for b in bg} | {n for n, v in eg["pulls"].items() if v["hatched"]})

        def spread(n, sd):
            ts = sorted(x["off"] for x in sm if x["pull"] == n and x["side"] == sd and x["end"] == "at the cauldron")
            return f"{ts[-1] - ts[0]:.1f}" if len(ts) > 1 else "–"

        rows = []
        for n in pls:
            xs = [x for x in sm if x["pull"] == n]
            c = lambda sd, end=None: sum(1 for x in xs if x["side"] == sd and (end is None or x["end"] == end))
            bi = sum(1 for b in bg if b["pull"] == n and b["in"] and b["before_wipe"])
            rows.append([n, c("L") or "·", c("L", "at the cauldron") or "·", spread(n, "L"),
                         c("R") or "·", c("R", "at the cauldron") or "·", spread(n, "R"),
                         _heat(sum(1 for x in xs if x["end"] == "carrier died"), 4),
                         _heat(sum(1 for x in xs if x["end"] == "touched a carrier"), 2),
                         _heat(sum(1 for x in xs if x["end"] in ("dropped away", "hatched")), 2),
                         bi or "·", _heat(eg["pulls"].get(n, {}).get("hatched", 0), 4)])
        T["s2_eggs_pulls"] = {"cols": ["Pull", "Left: carried", "at the cauldron", "drop spread (s)",
                                       "Right: carried", "at the cauldron", "drop spread (s)",
                                       "Carrier died", "Touched a carrier", "Dropped away", "Big eggs in",
                                       "Big eggs hatched"], "rows": rows}
        per = defaultdict(Counter)
        for x in sm:
            per[x["player"]][x["end"]] += 1
        T["s2_eggs_players"] = {"cols": ["Player", "Carried", "At the cauldron", "Dropped away", "Carrier died",
                                         "Touched a carrier"],
                                "rows": [[_who(a, p), sum(per[p].values()), per[p]["at the cauldron"] or "·",
                                          (per[p]["dropped away"] + per[p]["hatched"]) or "·",
                                          per[p]["carrier died"] or "·", per[p]["touched a carrier"] or "·"]
                                         for p in order if p in per]}
        SD = {"L": "left", "R": "right", None: "–"}
        T["s2_big"] = {"cols": ["Pull", "Carrier", "Side", "Picked up (s)", "Dropped (s)", "Into the cauldron", "Note"],
                       "rows": [[b["pull"], _who(a, b["player"]), SD[b["side"]], f"{b['on']:.1f}", f"{b['off']:.1f}",
                                 "yes" if b["in"] else "no",
                                 "; ".join(x for x in ("after the wipe" if not b["before_wipe"] else "",
                                                       "carrier died" if b["died"] else "",
                                                       "not a healer" if b["role"] != "healer" else "") if x) or ""]
                                for b in bg], "leftcols": [1, 6]}
    else:
        T["s2_eggs_pulls"] = T["s2_eggs_players"] = T["s2_big"] = None

    return T


WAVE_CONTEXT = {
    30: "tail waves 35s",
    50: "big wave cast lands 56s",
    60: "tail waves",
    110: "big wave lands 113s, tail waves 113–116s",
    120: "tail waves 123s, Coils 127s",
    130: "tail waves 129s, slams 134/138s",
    140: "tail waves 141s, amp",
    150: "tail waves 154s",
}


def _tether_tokens(d: dict) -> dict:
    tr = d["tethers"]
    rs = [r for r in tr["rounds"] if not r["unsnapped"] and r["plan"]]
    xt = sum(db["ticks"] - 3 for r in rs for db in r["debuffs"])
    xd = sum(max(0, len(r["debuffs"]) - len(r["plan"])) for r in rs if r["plan"])
    clean = sum(1 for r in rs if r["plan"] and len(r["debuffs"]) <= len(r["plan"]) and all(db["ticks"] == 3 for db in r["debuffs"]))
    cut = [r["pull"] for r in tr["rounds"] if r["unsnapped"]]
    ls = lambda v: ", ".join(map(str, v[:-1])) + " and " + str(v[-1]) if len(v) > 1 else str(v[0])
    return {
        "teth_lede": (f"<b>{clean} of {len(rs)}</b> tether rounds were clean: no more Blight Vein debuffs than "
                      f"planned, three ticks each. The rest cost <b>{xt} extra tick{'s' if xt != 1 else ''}</b> and "
                      f"<b>{xd} extra debuff{'s' if xd != 1 else ''}</b>, three ticks each." if rs else
                      "No tether round finished before a wipe."),
        "teth_cut": (f" Pull{'s' if len(cut) > 1 else ''} {ls(cut)} wiped mid-round: "
                     "only the snaps before the wipe are counted, and the round isn&rsquo;t in the lede." if cut else ""),
        "teth_early": (f" Pull{'s' if len(tr['early']) > 1 else ''} {ls(tr['early'])} wiped before the tethers." if tr["early"] else ""),
    }


def _warden_tokens(d: dict) -> dict:
    wd = [p for p in d["wardens"]["pulls"] if any(w["gest"] for w in p["wardens"])]
    ls = lambda v: ", ".join(map(str, v[:-1])) + " and " + str(v[-1]) if len(v) > 1 else str(v[0])
    cl = {sd: sum(g["clutches"] for p in wd for w in p["wardens"] if w["side"] == sd for g in w["gest"]) for sd in "LR"}
    first = sum(g["clutches"] for p in wd for w in p["wardens"] for g in w["gest"][:1])
    second = [(p["pull"], {"L": "left", "R": "right"}.get(w["side"], "?"), g["clutches"],
               None if w["died"] is None else w["died"] - g["t"])
              for p in wd for w in p["wardens"] for g in w["gest"][1:2] if g["clutches"]]
    med = {sd: _med([w["died"] for p in wd for w in p["wardens"] if w["side"] == sd and w["died"] is not None]) for sd in "LR"}
    mal = sum(w["malice"] for p in wd for w in p["wardens"])
    thr = sum(w["malice_through"] for p in wd for w in p["wardens"])
    later = sum(sum(p["later"].values()) for p in wd)
    tot = cl["L"] + cl["R"]
    lede = (f"<b>{tot + later} Clutch{'es' if tot + later != 1 else ''}</b> in {len(wd)} pull{'s' if len(wd) != 1 else ''} ({cl['L']} left, {cl['R']} right"
            + (f", {later} later" if later else "") + f"): {first} from the first Writhing Gestations, {tot - first} from second ones"
            if wd else "No Warden got a Writhing Gestation off before a wipe")
    ok = [(p["pull"], {"L": "left", "R": "right"}.get(w["side"], "?")) for p in wd for w in p["wardens"]
          if w["died"] is not None and len(w["gest"]) < 2]
    close = [(n, sd, x) for n, sd, c, x in second if x is not None and x < 1.0]
    if second or ok:
        lede += (f". A Warden outlived its second Gestation <b>{len(second)} time{'s' if len(second) != 1 else ''}</b>"
                 + (f" and died before it {len(ok)} time{'s' if len(ok) != 1 else ''} ("
                    + ls([f"pull {n} {sd}" for n, sd in ok]) + ")" if ok else "")
                 + ("; " + ls([f"pull {n} {sd} by {x:.1f}s" for n, sd, x in close]) + " missed by under a second" if close else ""))
    lede += "."
    early = [p["pull"] for p in d["wardens"]["pulls"] if not any(w["gest"] for w in p["wardens"])]
    return {
        "ward_lede": lede,
        "ward_med": (f"Median kill: left {med['L']:.1f}s, right {med['R']:.1f}s into stage two. "
                     if med["L"] is not None and med["R"] is not None else ""),
        "ward_malice": f"Malice went through {thr} time{'s' if thr != 1 else ''} out of {mal}." if mal else "",
        "ward_early": (f" Pull{'s' if len(early) > 1 else ''} {ls(early)} wiped before the first Gestation and "
                       f"{'aren&rsquo;t' if len(early) > 1 else 'isn&rsquo;t'} here." if early else ""),
    }


def _egg2_tokens(d: dict) -> dict:
    eg = d["s2_eggs"]
    sm = [x for x in eg["small"] if x["before_wipe"]]
    ls = lambda v: ", ".join(map(str, v[:-1])) + " and " + str(v[-1]) if len(v) > 1 else str(v[0])
    k = Counter(x["end"] for x in sm)
    bin_ = [b["pull"] for b in eg["big"] if b["in"] and b["before_wipe"]]
    hat = {n: v["hatched"] for n, v in eg["pulls"].items() if v["hatched"]}
    lede = (f"<b>{k['at the cauldron']} of {len(sm)}</b> small eggs reached the cauldron before the wipe; "
            f"{k['carrier died']} were lost with a carrier who died, {k['touched a carrier']} to carriers touching"
            + (f", {k['dropped away'] + k['hatched']} were dropped away from it" if k["dropped away"] + k["hatched"] else "")
            + ". ") if sm else ""
    lede += (f"<b>{len(bin_)}</b> big egg{'s' if len(bin_) != 1 else ''} went in (pull{'s' if len(bin_) > 1 else ''} {ls(bin_)})"
             if bin_ else "No big egg went in before a wipe")
    lede += ("; " + ls([f"{v} hatched on pull {n}" for n, v in sorted(hat.items())]) + " at 264s." if hat else ".")
    return {"egg2_lede": lede, "egg2_r": S.CAULDRON_R}


def _side_tokens(d: dict) -> dict:
    sd = d["sides"]
    bad = defaultdict(list)
    for c in sd["cells"]:
        if c["planned"] and c["side"] in ("L", "R", "mid") and c["side"] != c["planned"]:
            bad[c["player"]].append(c["pull"])
    n = sum(len(v) for v in bad.values())
    and_ = lambda v: ", ".join(map(str, v[:-1])) + " and " + str(v[-1]) if len(v) > 1 else str(v[0])
    who = "; ".join(f"{p}, pull{'s' if len(v) > 1 else ''} {and_(v)}" for p, v in sorted(bad.items()))
    lede = (f"<b>{n} time{'s' if n != 1 else ''}</b> someone was on the wrong side ({who})." if n
            else "<b>Everyone</b> was on their side on every pull.")
    short = sd["short"]
    return {
        "s2_side_lede": lede, "s2_side_pulls": len(sd["pulls"]),
        "s2_side_short": (f" Pull{'s' if len(short) > 1 else ''} {and_(short)} "
                          f"wiped before that and {'aren&rsquo;t' if len(short) > 1 else 'isn&rsquo;t'} here." if short else ""),
    }


def tokens(a: Analysis, d: dict, T: dict, *, date_long: str, night_title: str) -> dict:
    pulls = d["pulls"]
    car = [c for c in d["carries"] if c["before_wipe"]]
    fate = Counter(c["fate"] for c in car)
    ended = len(car) - fate["pull ended"]
    best = min(pulls, key=lambda p: p["pct"])
    heart = d["heart"]["pulls"]
    sl = [s for s in d["soaks"]["slams"]]
    s2 = [s for s in sl if s["slam"] == 2]
    ver = [v for v in d["soaks"]["verdicts"] if v["before_wipe"]]
    v2 = [v for v in ver if v["coils"] == 2 and not v["carrier"]]
    v1 = [v for v in ver if v["coils"] == 1 and not v["carrier"]]
    hp = [h for h in heart if h["pre"] and h["post"]]
    bestamp = max(hp, key=lambda h: h["pre"] - h["post"]) if hp else None
    p2 = [p for p in pulls if p["vipers2"] == 0 and any(c["pull"] == p["pull"] and c["set"] == 2 for c in d["carries"])]
    return {
        "report": a.code, "night_title": night_title, "date_long": date_long, "pulls": len(pulls),
        "zone": a.meta["zone"]["name"], "raiders": len(a.players),
        "best_pull": best["pull"], "best_fight": best["fid"], "best_pct": f"{best['pct']:.1f}",
        "s2_pulls": sum(p["s2_clean"] for p in pulls),
        "minutes": round(sum(p["dur"] for p in pulls) / 60),
        "eggs": len(car), "eggs_soaked": fate["soaked"], "eggs_soaked_pct": _pct(fate["soaked"], ended),
        "eggs_bad": sum(fate[f] for f in S.BAD_FATES), "eggs_wave": fate["wave"], "eggs_pool": fate["pool"],
        "eggs_coll": fate["collision"], "eggs_died": fate["died"] + fate["died, egg hatched"],
        "eggs_died_hatch": fate["died, egg hatched"],
        "vipers": len(d["vipers"]), "vipers_nolog": sum(v["cause"] == "no carrier drop logged" for v in d["vipers"]),
        "vipers2_zero": ", ".join(str(p["pull"]) for p in p2) or "none",
        "waves": len(d["waves"]),
        "slam2_floor": sum(s["soakers"] >= 8 for s in s2), "slam2_n": len(s2),
        "slam2_would": (lambda w: sum(sl["soakers"] + w.get(sl["pull"], 0) >= 8 for sl in s2))(
            Counter(v["pull"] for v in v1 if v["verdict"] == "wrong")),
        "slam1_extra_med": _med(list(Counter(v["pull"] for v in v1 if v["verdict"] == "wrong").values())
                                     + [0] * len({v["pull"] for v in v1} - {v["pull"] for v in v1 if v["verdict"] == "wrong"})),
        "slam2_med": _med([s["soakers"] for s in s2]),
        **(lambda ex, sl: {
            "soak_extra": _big(sum(x["extra"] for x in ex)),
            "soak_extra_pull": _big(sum(x["extra"] for x in ex) / max(len({s["pull"] for s in sl if s["before_wipe"]}), 1)),
            "soak_extra_share": _pct(sum(x["extra"] for x in ex), sum(x["taken"] for x in ex)),
            "soak_extra_slam2": _pct(sum(x["extra"] for x in ex if x["slam"] == 2), sum(x["extra"] for x in ex)),
        })(d["soaks"]["extra"], d["soaks"]["slams"]),
        "soak_plan": (
            "The plan: on the first Coils the egg carriers take the first slam and everyone else the second; "
            + ("on the second Coils groups 1 and 3 take the soak further from Ula&rsquo;tek, groups 2 and 4 the closer one, "
               "carriers included. The second Coils lands west then east every pull; which one is far depends on where "
               "she relocated at 77s."
               if a.coils2_mode == "groups" else
               "the second Coils is the same, carriers in the first slam (west) and everyone else the second (east).")),
        "c1_wrong": sum(v["verdict"] == "wrong" for v in v1), "c1_n": len(v1),
        "c2_right": sum(v["verdict"] == "right" for v in v2), "c2_wrong": sum(v["verdict"] == "wrong" for v in v2),
        "c2_missed": sum(v["verdict"] == "missed" for v in v2), "c2_pulls": len({v["pull"] for v in v2}),
        "bubbles": len(d["bubbles"]["hits"]), "bubble_casts": len(d["bubbles"]["casts"]),
        "flex": ", ".join(sorted(a.flex)) or "nobody",
        "amp_best": f"{bestamp['pre'] - bestamp['post']:.1f}" if bestamp else "–",
        "amp_best_pull": bestamp["pull"] if bestamp else "–",
        "amp_best_post": bestamp["post"] if bestamp else "–",
        "heart_pulls": len(heart), "heart_full": sum(h["alive"] >= 16 for h in heart),
        "heart_short": sum(h["dur"] < 19 for h in heart),
        "wrath_fails": len(d["extras"]["wrath_fails"]),
        "rawlings_enraged": sum(d["extras"]["rawlings_enraged"].values()),
        "s2_side_at": f"{S.S2_SIDE_AT:.0f}",
        **_side_tokens(d),
        **_tether_tokens(d),
        **_warden_tokens(d),
        **_egg2_tokens(d),
        "map_unplaced": (f"{sum(d['map']['unplaced'].values())} events had no position in the log and aren&rsquo;t drawn."
                         if d["map"]["unplaced"] else ""),
    }


def render(T: dict, roster_cls: dict, tok: dict) -> str:
    src = TEMPLATE.read_text(encoding="utf-8")
    src = with_shared(src)

    def sub(m):
        key = m.group(1)
        if key not in tok:
            raise KeyError(f"template token {{{{{key}}}}} has no value")
        return str(tok[key])

    out = re.sub(r"\{\{(\w+)\}\}", sub, src)
    blob = json.dumps({"T": T}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return out.replace("__PAYLOAD__", blob)
