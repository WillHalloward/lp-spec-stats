"""One summary row per Mythic Coiled Altar night, from the Mythic page's own
analysis, so the progress page and the night pages can never disagree.

Everything that grows with the size of a night (deaths, explosions, axes) is
a rate: per pull, per minute alive or per window. The nights run 18 to 35
pulls, and raw totals would mostly measure that.
"""

from __future__ import annotations

import datetime as dt
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from report_builders.coiled_altar_mythic import spells as S
from report_builders.coiled_altar_mythic.analyze import Analysis

PLANS = Path(__file__).resolve().parents[1] / "coiled_altar_mythic" / "plans"
STAGES = ["P1", "P2", "INT", "P3"]
# The checkpoints a pull has to get past, in fight order: (label, test). A
# pull is past a time checkpoint if it was still alive (before its wipe)
# a couple of seconds after it; the Guillotines land at 48s and 133s.
CHECKPOINTS = [
    ("Past the opening orbs (25s)", 25),
    ("Past the first Guillotine (48s)", 50),
    ("Past the second Guillotine (133s)", 135),
    ("Stage two", "P2"),
    # only the first: Malacrass often dies before casting a second, so a
    # second-shield checkpoint would sit below the intermission
    ("First shield broken", ("veil", 1)),
    ("Intermission", "INT"),
    ("Stage three", "P3"),
]
# An explosion this early is the opening set of orbs colliding, a different
# problem from carrying one into another mid-stage.
OPENING_EXPLOSION_S = 25


def _med(L):
    return round(statistics.median(L), 1) if L else None


def night(code: str, date: str, plan: str | None) -> dict:
    a = Analysis(code, None, 5)
    if plan:
        a.plan = json.loads((PLANS / plan).read_text(encoding="utf-8"))
    d = a.build()
    pulls = [p for p in d["pulls"] if not p["reset"]]
    n = len(pulls)
    # the furthest stage that started before the wipe, as the night page
    # reads it: a called reset can still log the next stage (2 Dec pull 20)
    for p in pulls:
        cut = p["wipe"] if p["wipe"] is not None else p["dur"]
        p["reached"] = max((k for k, (st, _) in p["phases"].items() if k == "P1" or st < cut),
                           key=STAGES.index, default="P1")
    rank = lambda p: (STAGES.index(p["reached"]), -p["pct"])
    best = max(pulls, key=rank)
    reached = Counter(p["reached"] for p in pulls)
    # how long each pull lived before its wipe started: the plainest progress line
    lived = [p["wipe"] if p["wipe"] is not None else p["dur"] for p in pulls]
    # a stage counts as reached only if it started before the wipe, the same
    # test as the funnel; a pull whose raid was already dying can still log one
    at_least = lambda k: sum(1 for p, l in zip(pulls, lived) if k in p["phases"] and p["phases"][k][0] < l) if k != "P1" else len(pulls)

    W = d["wipes"]["wipes"]
    pre = d["wipes"]["before"]
    ex = [e for e in d["orbs"]["explosions"] if e["before_wipe"]]
    ex_p1 = [e for e in ex if e["phase"] == "P1"]
    gw = [w for w in d["guillotine"]["windows"] if not w["after_wipe"]]
    g_plan = [w for w in gw if w["absent"] is not None]
    veil = [w for w in d["veil"]["windows"] if not w["after_wipe"] and not w["open"]]
    broken = [w for w in veil if w["broken"]]
    adds = [x for x in d["adds"]["adds"] if not x["after_wipe"]]
    killed = [x for x in adds if x["killed"]]
    fd = [x for x in d["frontals"]["deaths"] if x["before_wipe"]]
    ints = [r for r in d["intermission"]["rows"] if not r["after_wipe"]]
    z = [r["z_end"] for r in ints if r["z_end"] is not None]

    # minutes of each stage played before the wipe, the base for stage rates
    def stage_min(k):
        s = 0.0
        for p in pulls:
            if k in p["phases"]:
                a0, b0 = p["phases"][k]
                end = min(b0, p["wipe"]) if p["wipe"] is not None else b0
                s += max(0.0, end - a0)
        return s / 60

    # the funnel: how many pulls got past each checkpoint
    broke = {(w["pull"], w["n"]) for w in d["veil"]["windows"] if w["phase"] == "P2" and w["broken"] and not w["after_wipe"]}
    funnel = []
    for label, test in CHECKPOINTS:
        def past(p, l):
            if isinstance(test, (int, float)):
                return l > test
            if isinstance(test, str):
                return test in p["phases"] and p["phases"][test][0] < l
            return (p["pull"], test[1]) in broke
        funnel.append({"label": label, "n": sum(1 for p, l in zip(pulls, lived) if past(p, l))})

    players = defaultdict(lambda: {"pulls": 0, "deaths": 0, "groups": Counter(), "ax1": None, "ax2": None,
                                   "g_absent": 0, "g_expected": 0, "veil_per": None, "add_per": None,
                                   "int_dps": None, "int_avg": None, "named_clear": 0, "named_shared": 0, "purples": 0, "greens": 0,
                                   "axe_killed": 0, "axe_with": 0, "pool_dmg": 0, "pool_all": 0, "pool_pulls": 0,
                                   "gb_avoid": 0, "gb_by": 0, "gb_fr": 0, "gb_sets": 0, "gb_left": 0, "gb_collecting": 0,
                                   "gb_exposed": 0})
    for p in pulls:
        for name in a.players.get(next(f for f, k in a.num.items() if k == p["pull"]), []):
            players[name]["pulls"] += 1
    for x in pre:
        players[x["player"]]["deaths"] += 1
        players[x["player"]]["groups"][x["group"]] += 1
    for k, key in (("P1", "ax1"), ("P2", "ax2")):
        for r in d["axes"][k]["players"]:
            players[r["name"]][key] = r["index"]
    # absences against the Guillotines a team member was there for: soaked on
    # their own team or absent. Tanks (flex) are never absent, and a member
    # still carrying the last Guillotine's debuff was not expected.
    flex = set((a.plan or {}).get("flex", []))
    for w in gw:
        if w["absent"] is None:
            continue
        on_team = set(w["soakers"]) - set(w["extra"] or []) - flex
        for n_ in set(w["absent"]) | on_team:
            players[n_]["g_expected"] += 1
        for n_ in w["absent"]:
            players[n_]["g_absent"] += 1
    for r in d["veil"]["players"]:
        players[r["name"]]["veil_per"] = r["per_window"]
    for r in d["adds"]["players"]:
        players[r["name"]]["add_per"] = round(r["damage"] / r["adds"]) if r["adds"] else None
    for r in d["intermission"]["players"]:
        players[r["name"]]["int_dps"] = r["dps"]
        players[r["name"]]["int_avg"] = r.get("avg")
    # deaths with the axes in them, both stages: killed by one, or with a hit before
    AX = d["axe_deaths"]
    for ph in ("P1", "P2"):
        for n_, v in AX[ph]["players"].items():
            players[n_]["axe_killed"] += v["killed"]
            players[n_]["axe_with"] += v["with"]
    # the stage-one pool: damage taken not orb running, and in all, per pull reached
    PO = d["pool"]
    for r in PO["players"]:
        players[r["name"]]["pool_dmg"] = r["avoid_dmg"]
        players[r["name"]]["pool_all"] = r["avoid_dmg"] + r["run_dmg"]
        players[r["name"]]["pool_pulls"] = r["pulls"]
    # unkicked Wails: pulls with a raid-wide fear before the wipe (or just into it)
    fear_pulls = 0
    for fid in a.counted():
        w = a.wipe[fid]
        if any(w is None or t <= w + S.WIPE_LEAD_MS for t, _ in a._fears(fid)):
            fear_pulls += 1
    touched = [e for e in ex if e["how"] == "touched"]
    for e in ex:  # Deluge explosions name someone only when one purple was left
        for n_ in e["named"]:
            players[n_]["named_clear" if len(e["named"]) == 1 else "named_shared"] += 1
    for r in d["orbs"]["carriers"]:
        players[r["name"]]["purples"] = r["purple"]
        players[r["name"]]["greens"] = r["green"]
    # Gloombomb and the souls, before the wipe (the night page's own counts)
    SO = d["souls"]
    gh = [h for h in SO["hits"] if h["before_wipe"]]
    gbombs = [b for b in SO["bombs"] if b["before_wipe"]]
    gsets = [x for x in SO["sets"] if x["before_wipe"] and x["how"] not in ("died to the hit", "died after the wipe")]
    for r in SO["players"]:
        v = players[r["name"]]
        v["gb_avoid"] = r.get("avoidable", 0)
        v["gb_by"] = r.get("bystander", 0)
        v["gb_fr"] = r.get("Soul Sever caught", 0) + r.get("Blighted Sever caught", 0)
        v["gb_sets"] = r.get("sets", 0)
        v["gb_left"] = r.get("souls left", 0)
        v["gb_collecting"] = r.get("killed collecting", 0)
        v["gb_exposed"] = r.get("bombs_alive", 0) + r.get("frontals_alive", 0)
    roster = a.roster()

    return {
        "code": code,
        "date": date,
        "label": dt.datetime.strptime(date, "%Y-%m-%d").strftime("%d %b").lstrip("0"),
        "pulls": n,
        "resets": len(d["pulls"]) - n,
        "minutes": round(sum(p["dur"] for p in d["pulls"]) / 60),
        "best": {"pull": best["pull"], "reached": best["reached"], "pct": best["pct"]},
        "kill": next((p["pull"] for p in pulls if p["kill"]), None),
        "reached": {k: reached.get(k, 0) for k in STAGES},
        "at_least": {k: at_least(k) for k in STAGES},
        "lived_med": _med(lived),
        "lived_top5": _med(sorted(lived)[-5:]),
        "pull_rows": [
            {"pull": p["pull"], "reached": p["reached"], "pct": p["pct"],
             "lived": l, "cause": next((w["cause"] for w in W if w["pull"] == p["pull"]), None), "kill": p["kill"]}
            for p, l in zip(pulls, lived)
        ],
        "wipe_causes": dict(Counter(w["cause"] for w in W)),
        # what each called reset was called for (the night page's "X → called reset")
        "reset_for": dict(Counter(w.get("called_for") or "nothing dead yet" for w in W if w["cause"] == "Called reset")),
        "wipes": len(W),
        "pre_deaths": len(pre),
        "pre_groups": dict(Counter(x["group"] for x in pre)),
        "explosions": len(ex),
        "explosions_p1": len(ex_p1),
        "explosions_opening": sum(1 for e in ex_p1 if e["t"] <= OPENING_EXPLOSION_S),
        "explosions_left": sum(1 for e in ex if e["how"] == "left"),
        "p1_min": round(stage_min("P1"), 1),
        "p2_min": round(stage_min("P2"), 1),
        "ax1": d["axes"]["P1"]["per_min"],
        "ax2": d["axes"]["P2"]["per_min"],
        "g_windows": len(gw),
        # missed = nobody soaked it or it landed out of position, as the wipe causes read it
        "g_missed": sum(1 for w in gw if w["missed"] or w["misplaced"]),
        "g_misplaced": sum(1 for w in gw if w["misplaced"] and not w["missed"]),
        "g_soak_med": _med([len(w["soakers"]) for w in gw]),
        "g_absent": sum(len(w["absent"] or []) for w in g_plan),
        "g_plan_windows": len(g_plan),
        "frontal_deaths": len(fd),
        "axe_deaths": {ph: {"killed": AX[ph]["killed"], "with": AX[ph]["with"], "deaths": AX[ph]["deaths"]}
                       for ph in ("P1", "P2")},
        "pool_pulls": len(PO["pulls"]),
        "pool_avoid_dmg": PO["avoid_dmg"],
        "pool_all_dmg": PO["avoid_dmg"] + sum(r["run_dmg"] for r in PO["players"]),
        "fear_pulls": fear_pulls,
        "wail_wipes": sum(1 for w in W if w["cause"] == "Wail of Terror got through"
                          or w.get("called_for") == "Wail of Terror got through"),
        "veils": len(veil),
        "veils_broken": len(broken),
        "veil_secs": _med([w["secs"] for w in broken]),
        "adds": len(adds),
        "adds_killed": len(killed),
        "add_ttk": _med([x["ttk"] for x in killed]),
        "ints": len(ints),
        "int_missed": sum(r["missed"] for r in ints),
        "int_fragments": sum(r["missed"] + r["blocked"] for r in ints),
        "int_z_best": min(z) if z else None,
        "int_z_med": _med(z),
        "funnel": funnel,
        "contact_of": len(touched),
        "contact_named": sum(1 for e in touched if e["named"]),
        "gb_bombs": len(gbombs),
        "gb_by": sum(1 for h in gh if h["src"] == "bystander"),
        "gb_fr": sum(1 for h in gh if h["src"] in ("Soul Sever", "Blighted Sever") and h["avoidable"]),
        "gb_fr_casts": SO["frontal_casts"],
        "gb_sets": len(gsets),
        "gb_left": sum(1 for x in gsets if x["how"] == "souls left"),
        "gb_collecting": sum(1 for x in gsets if x["how"] == "killed collecting"),
        "players": {
            k: {"pulls": v["pulls"], "deaths": v["deaths"], "groups": dict(v["groups"]),
                "ax1": v["ax1"], "ax2": v["ax2"],
                "g_absent": v["g_absent"], "g_expected": v["g_expected"],
                "veil_per": v["veil_per"], "add_per": v["add_per"], "int_dps": v["int_dps"], "int_avg": v["int_avg"],
                "axe_killed": v["axe_killed"], "axe_with": v["axe_with"],
                "pool_dmg": v["pool_dmg"], "pool_all": v["pool_all"], "pool_pulls": v["pool_pulls"],
                "gb_avoid": v["gb_avoid"], "gb_by": v["gb_by"], "gb_fr": v["gb_fr"], "gb_sets": v["gb_sets"],
                "gb_left": v["gb_left"], "gb_collecting": v["gb_collecting"], "gb_exposed": v["gb_exposed"],
                "named_clear": v["named_clear"], "named_shared": v["named_shared"], "purples": v["purples"], "greens": v["greens"],
                "cls": (roster.get(k) or {}).get("class", ""), "role": (roster.get(k) or {}).get("role", "")}
            for k, v in players.items() if v["pulls"]
        },
    }
