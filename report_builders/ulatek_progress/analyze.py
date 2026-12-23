"""One summary row per Mythic Ula'tek night, from the night page's own
analysis (Analysis, render.tables/tokens, and the rates of its "since last
night" strip), so this page and the night pages can never disagree.

Everything that grows with the size of a night is a rate: per pull, per egg,
per minute alive, per cast or per round. The nights run 31 to 38 pulls, and a
night that gets further has longer pulls.
"""

from __future__ import annotations

import datetime as dt
import statistics
from collections import Counter, defaultdict

from report_builders.ulatek_mythic import spells as S
from report_builders.ulatek_mythic.analyze import Analysis
from report_builders.ulatek_mythic.build import _rates
from report_builders.ulatek_mythic.render import WIPE_EGG_S, egg_tools, tables, tokens

STAGES = ["S1", "AMP", "S2"]  # stage one, the heart window (amp) reached, stage two
HEART_AT = 145.5  # the heart opens; the night page's "Reached amp" uses the same
# Checkpoints a pull has to get past, in fight order: (label, test). A number
# is seconds into the pull, alive before its wipe; ("s2", x) is x seconds into
# stage two, on a pull that got there before its wipe.
CHECKPOINTS = [
    ("Past the first Coils (44s)", 46),
    ("Past the relocation (77s)", 80),
    ("Past the second set’s wave (113s)", 116),
    ("Past the second Coils (138s)", 140),
    ("Heart window (145s)", HEART_AT),
    ("Stage two (174s)", ("s2", 0)),
    ("Past the tethers (+30s)", ("s2", 30)),
    ("Past the second Gestation (+60s)", ("s2", 60)),
    ("Past the big eggs’ hatch (264s)", 266),
]
# A stage-two rate over fewer rounds or pulls than this is shown muted.
FEW_S2 = 4


def _med(L):
    return round(statistics.median(L), 1) if L else None


def _label(x) -> str:
    return x["src"] if x["by"] == "Melee" else x["by"]


def night(code: str, date: str, plan: dict, slug: str) -> dict:
    a = Analysis(code, 5, plan)
    d = a.build()
    T = tables(a, d)
    tok = tokens(a, d, T, date_long="", night_title="")
    rates = _rates(tok, d)
    _, egg_reason = egg_tools(d)
    pulls = d["pulls"]
    n = len(pulls)
    heart_pulls = {h["pull"] for h in d["heart"]["pulls"]}

    lived = {p["pull"]: p["wipe"] if p["wipe"] is not None else p["dur"] for p in pulls}
    for p in pulls:
        p["reached"] = "S2" if p["s2_clean"] else "AMP" if p["pull"] in heart_pulls else "S1"

    # ---- what ended each pull: where (stage one / two), then what ----
    vipers_of = defaultdict(list)
    for v in d["vipers"]:
        vipers_of[v["pull"]].append(v)

    def cause(p):
        w = p["wipe"]
        if w is None:
            return None
        where = "Stage two: " if p["s2_clean"] else ""
        broke = [v for v in vipers_of[p["pull"]] if w - WIPE_EGG_S <= v["t"] <= w]
        if p["wipe_kind"] == "vipers":
            if p["s2_clean"]:
                return where + "two Vipers up"
            why = Counter(egg_reason(v) for v in broke).most_common(1)
            # "carrier died to X" / "carrier bled out" read as one cause here
            k = why[0][0] if why else "not traced"
            return "Two Vipers up (" + ("carrier died" if k.startswith("carrier") else k) + ")"
        if broke and not p["s2_clean"]:
            return "Egg broke, then deaths"
        top = Counter(_label(x) for x in p["wiped_by"]).most_common(1)
        return where + (top[0][0] if top else "deaths")

    rows = []
    for p in pulls:
        rows.append({"pull": p["pull"], "reached": p["reached"], "pct": p["pct"], "lived": round(lived[p["pull"]], 1),
                     "cause": cause(p), "kill": p["wipe"] is None and p["pct"] == 0})
    causes = Counter(r["cause"] for r in rows if r["cause"])
    best = min(pulls, key=lambda p: p["pct"])

    # ---- the funnel ----
    def past(p, test):
        l = lived[p["pull"]]
        if isinstance(test, tuple):
            s2 = p["stage_two"]
            return p["s2_clean"] and l > s2 + test[1]
        return l > test
    funnel = [{"label": lab, "n": sum(1 for p in pulls if past(p, t))} for lab, t in CHECKPOINTS]

    # ---- deaths before the wipe ----
    pre = [x for x in d["extras"]["deaths"] if x["phase"] == "before"]

    # ---- stage one ----
    car = [c for c in d["carries"] if c["before_wipe"]]  # as on the night page
    fate = Counter(c["fate"] for c in car)
    ended = len(car) - fate["pull ended"]
    ver = [v for v in d["soaks"]["verdicts"] if v["before_wipe"]]
    v1 = [v for v in ver if v["coils"] == 1 and not v["carrier"]]
    s1_min = sum(d["minutes"].values())
    bub = d["bubbles"]
    # Wretches whose story ended before the wipe: enraged, or killed first. One
    # still up and calm when the pull was lost says nothing either way.
    before = lambda w, t: t is not None and t < lived[w["pull"]]
    wr = [w for w in d["wretches"]["rows"] if before(w, w["enraged"]) or (w["killed"] and before(w, w["last"]))]
    hp = [h for h in d["heart"]["pulls"] if h["pre"] and h["post"]]
    amp = [round(h["pre"] - h["post"], 1) for h in hp]
    s1_reach = [p for p in pulls if lived[p["pull"]] > 0]

    # ---- stage two ----
    s2p = [p for p in pulls if p["s2_clean"]]
    tr = d["tethers"]
    has_teth = bool(plan.get("tethers"))
    rounds = [r for r in tr["rounds"] if not r["unsnapped"] and r["plan"]] if has_teth else []
    teth_clean = sum(1 for r in rounds if len(r["debuffs"]) <= len(r["plan"]) and all(db["ticks"] == 3 for db in r["debuffs"]))
    teth_xt = sum(db["ticks"] - 3 for r in rounds for db in r["debuffs"])
    sd = d["sides"]
    side_cells = [c for c in sd["cells"] if c["planned"] and c["side"] in ("L", "R", "mid")]
    side_wrong = sum(c["side"] != c["planned"] for c in side_cells)
    wd = [p for p in d["wardens"]["pulls"] if any(w["gest"] for w in p["wardens"])]
    wardens = [w for p in wd for w in p["wardens"]]
    outlived = sum(1 for w in wardens for g in w["gest"][1:2] if g["clutches"])
    mal = sum(w["malice"] for w in wardens)
    mal_thr = sum(w["malice_through"] for w in wardens)
    sm = [x for x in d["s2_eggs"]["small"] if x["before_wipe"]]
    sm_ok = sum(x["end"] == "at the cauldron" for x in sm)
    big_in = sum(1 for b in d["s2_eggs"]["big"] if b["in"] and b["before_wipe"])

    # ---- players ----
    fid_of = {p["pull"]: p["fid"] for p in pulls}
    players = {}
    for name in a.players:
        inp = [p for p in pulls if a.in_pull(p["fid"], name)]
        if not inp:
            continue
        mine = [c for c in car if c["player"] == name]
        mended = [c for c in mine if c["fate"] != "pull ended"]
        cv = [v for v in v1 if v["player"] == name]
        casts_alive = sum(1 for c in bub["casts"] if a.alive(fid_of[c["pull"]], name, c["t"]))
        hd = [v[name][0] for v in d["heart"]["per_pull"].values() if name in v]
        mycells = [c for c in side_cells if c["player"] == name]
        players[name] = {
            "pulls": len(inp),
            "deaths": sum(1 for x in pre if x["player"] == name),
            "dgroups": dict(Counter(_label(x) for x in pre if x["player"] == name)),
            "carried": len(mine), "ended": len(mended),
            "soaked": sum(c["fate"] == "soaked" for c in mended),
            "bad": sum(c["fate"] in S.BAD_FATES for c in mended),
            "waves": sum(1 for w in d["waves"] if w["player"] == name),
            "s1_min": round(d["minutes"].get(name, 0), 2),
            "c1_n": len(cv), "c1_wrong": sum(v["verdict"] == "wrong" for v in cv),
            "bub_hits": sum(1 for h in bub["hits"] if h["player"] == name), "bub_casts": casts_alive,
            "heart_n": len(hd), "heart_dmg": round(sum(hd)),
            "side_n": len(mycells), "side_wrong": sum(c["side"] != c["planned"] for c in mycells),
            "cls": d["roster"][name]["cls"], "role": d["roster"][name]["role"],
        }

    return {
        "code": code, "date": date, "slug": slug,
        "label": dt.datetime.strptime(date, "%Y-%m-%d").strftime("%-d %b"),
        "pulls": n,
        "minutes": round(sum(p["dur"] for p in pulls) / 60),
        "best": {"pull": best["pull"], "pct": best["pct"], "reached": best["reached"]},
        "kill": next((r["pull"] for r in rows if r["kill"]), None),
        "at_least": {"AMP": sum(p["reached"] in ("AMP", "S2") for p in pulls), "S2": len(s2p)},
        "lived_med": _med(list(lived.values())),
        "lived_top5": _med(sorted(lived.values())[-5:]),
        "pull_rows": rows,
        "wipe_causes": dict(causes), "wipes": sum(causes.values()),
        "vipers_wipes": sum(1 for p in pulls if p["wipe_kind"] == "vipers" and not p["s2_clean"]),
        "pre_deaths": len(pre),
        "pre_groups": dict(Counter(_label(x) for x in pre)),
        "funnel": funnel,
        # stage one: the strip's own rates
        "rates": rates,
        "eggs": len(car), "eggs_ended": ended, "eggs_soaked": fate["soaked"],
        "fates": {k: fate[k] for k in ("wave", "collision", "pool", "died, egg hatched", "died", "hatched, cause not logged")},
        "vipers": sum(v["before_wipe"] for v in d["vipers"]),
        "waves": len(d["waves"]), "s1_min": round(s1_min, 1),
        "slam2_floor": tok["slam2_floor"], "slam2_n": tok["slam2_n"], "slam2_med": tok["slam2_med"],
        "c1_n": len(v1), "c1_wrong": sum(v["verdict"] == "wrong" for v in v1),
        "bub_hits": len(bub["hits"]), "bub_casts": len(bub["casts"]),
        "wretches": len(wr), "wretch_enraged": sum(1 for w in wr if before(w, w["enraged"])),
        "heart_n": len(d["heart"]["pulls"]), "amp_med": _med(amp), "amp_best": max(amp) if amp else None,
        "wrath_fails": len(d["extras"]["wrath_fails"]),
        "rawlings_enraged": sum(d["extras"]["rawlings_enraged"].values()),
        "s1_pulls": len(s1_reach),
        # stage two: None where the night had no plan for it
        "s2_pulls": len(s2p),
        "teth_plan": has_teth, "teth_rounds": len(rounds), "teth_clean": teth_clean, "teth_xt": teth_xt,
        "side_plan": bool(plan.get("s2_sides")), "side_cells": len(side_cells), "side_wrong": side_wrong,
        "wardens": len(wardens), "ward_outlived": outlived, "malice": mal, "malice_through": mal_thr,
        "small_eggs": len(sm), "small_ok": sm_ok, "big_in": big_in,
        "players": players,
    }
