"""Fill the template: one JSON payload, and a token for every number the prose
says out loud, so the next night regenerates its own sentences."""

from __future__ import annotations

import json
import re
import statistics
from collections import Counter
from pathlib import Path

from ..page import with_shared
from . import spells as S
from .analyze import Analysis

TEMPLATE = Path(__file__).parent / "template.html"

CLASSES = ["DeathKnight", "DemonHunter", "Druid", "Evoker", "Hunter", "Mage", "Monk", "Paladin", "Priest",
           "Rogue", "Shaman", "Warlock", "Warrior"]
DIFF = {3: "Normal", 4: "Heroic", 5: "Mythic"}
PHASE_LONG = {"P1": "stage one", "P2": "stage two", "INT": "the intermission", "P3": "stage three"}


def payload(a: Analysis) -> dict:
    d = a.build()
    roster = a.roster()
    d["players"] = [
        {"name": n, "cls": r.get("class", ""), "role": r.get("role", ""), "spec": r.get("spec", "")}
        for n, r in sorted(roster.items())
    ]
    d["cls_color"] = {c: f"var(--cls-{c})" for c in CLASSES}
    d["ax_min_alive"] = S.AXE_MIN_ALIVE_MIN
    d["few_min"] = 5  # minutes alive below which a per-minute rate is too noisy to compare
    d["few_casts"] = 10  # casts alive for, below which a per-cast rate is too noisy to compare
    d["axe_death_s"] = f"{S.AXE_DEATH_MS / 1000:g}"
    return d


def _big(x: float) -> str:
    """1.2M / 126k, as the page's tables write them."""
    return f"{x / 1e6:.1f}M" if x >= 1e6 else f"{round(x / 1e3)}k" if x >= 1e3 else f"{round(x)}"


def _med(xs):
    """The true median: the middle two averaged on an even count, and written
    whole when it is whole."""
    if not xs:
        return None
    m = statistics.median(xs)
    return int(m) if m == int(m) else round(m, 1)


def _pct(a, b) -> str:
    return f"{round(100 * a / b)}%" if b else "–"


def tokens(a: Analysis, d: dict, *, date_long: str, night_title: str) -> dict:
    pulls = d["pulls"]
    counted = [p for p in pulls if not p["reset"]]
    STAGES = ["P1", "P2", "INT", "P3"]
    # a stage counts as reached only if it started before the wipe: a called
    # reset can still log the next stage (2 Dec pull 20: called at 307s, a
    # stage three at 333s)
    def got(p):
        lived = p["wipe"] if p["wipe"] is not None else p["dur"]
        return max((k for k, (st, _) in p["phases"].items() if k == "P1" or st < lived), key=STAGES.index, default="P1")
    kill = next((p for p in pulls if p["kill"]), None)
    # on a kill night "best" is the best wipe; the kill gets its own tile
    best = max([p for p in pulls if not p["kill"]] or pulls, key=lambda p: (STAGES.index(got(p)), -p["pct"]))
    mmss = lambda sec: f"{int(sec // 60)}:{int(sec % 60):02d}"
    if kill:
        best_meta = f"killed on pull {kill['pull']} ({mmss(kill['dur'])})"
        best_tile = (f'<span class="lab">Kill</span><span class="n">pull {kill["pull"]}</span>'
                     f'<span class="muted">{mmss(kill["dur"])}; best wipe {best["pct"]:.1f}%, pull {best["pull"]}</span>')
    else:
        best_meta = f"best: pull {best['pull']}, into {PHASE_LONG[got(best)]}, {best['pct']:.1f}%"
        best_tile = (f'<span class="lab">Best pull</span><span class="n">#{best["pull"]}<small> {best["pct"]:.1f}%</small></span>'
                     f'<span class="muted">reached {PHASE_LONG[got(best)]}</span>')
    at_least = lambda k: sum(1 for p in counted if STAGES.index(got(p)) >= STAGES.index(k))
    ex = d["orbs"]["explosions"]
    ex_pre = [e for e in ex if e["before_wipe"]]
    ex_pulls = sorted({e["pull"] for e in ex})
    # stage one's Guillotines and stage three's Grims sit in different tabs
    gw_all = [w for w in d["guillotine"]["windows"] if not w["after_wipe"]]
    gw = [w for w in gw_all if w["kind"] == "Guillotine"]
    gw3 = [w for w in gw_all if w["kind"] != "Guillotine"]
    g_miss = [w for w in gw if w["missed"]]
    g_all_miss = [w for w in d["guillotine"]["windows"] if w["missed"] and w["kind"] == "Guillotine"]
    g_soak_deaths = [x for x in d["guillotine"]["deaths"] if x["soaked"]]
    veil_all = [w for w in d["veil"]["windows"] if not w["after_wipe"] and not w["open"]]
    veil = [w for w in veil_all if w["phase"] == "P2"]
    veil3 = [w for w in veil_all if w["phase"] == "P3"]
    veil_broken = [w for w in veil if w["broken"]]
    veil_res = [w for w in veil if w["resolved"]]
    times = sorted(w["secs"] for w in veil_broken)
    fd = [x for x in d["frontals"]["deaths"] if x["before_wipe"]]
    fd_tank = [x for x in fd if x["tank"]]
    adds_all = [x for x in d["adds"]["adds"] if not x["after_wipe"]]
    adds = [x for x in adds_all if x["phase"] != "P3"]
    adds3 = [x for x in adds_all if x["phase"] == "P3"]
    killed = [x for x in adds if x["killed"]]
    ax1, ax2 = d["axes"]["P1"], d["axes"]["P2"]
    duration = sum(p["dur"] for p in pulls)

    def trend(rows):
        # ticks against the night's own rate for the same seconds, so the halves
        # compare like with like however long their pulls ran
        rows = [r for r in rows if r["expected"] and r["alive_min"] >= S.AXE_MIN_ALIVE_MIN]
        h = len(rows) // 2
        if not h:
            return "–", "–"
        f = lambda L: sum(r["ticks"] for r in L) / sum(r["expected"] for r in L)
        return f"{f(rows[:h]):.2f}", f"{f(rows[h:]):.2f}"

    t1a, t1b = trend(ax1["pulls"])
    t2a, t2b = trend(ax2["pulls"])
    shield = max((w["absorbed"] for w in veil_broken), default=0)

    # the intermission; every token has a value even on a night that never got there
    ir = d["intermission"]["rows"]
    ic = [r for r in ir if not r["after_wipe"]]
    med = _med
    i_missed = sum(r["missed"] for r in ic)
    i_frag = sum(r["missed"] + r["blocked"] for r in ic)
    i_dps = med([r["dps"] for r in ic])
    z_max = med([r["max_hp"] for r in ic])
    m_pct = med([x["malacrass_pct"] for r in ir for x in r["reclaims"] if x["malacrass_pct"]])
    z_ends = sorted(r["z_end"] for r in ic if r["z_end"] is not None)
    i_tok = {
        "int_pulls": len(ir),
        "int_clean": len(ic),
        "int_missed": i_missed,
        "int_fragments": i_frag,
        "int_fragments_each": med([r["missed"] + r["blocked"] for r in ic]) or "–",
        "int_secs": f"{med([r['secs'] for r in ir]):.0f}" if ir else "–",
        "int_regen_pct": f"{med([r['regen_pct'] for r in ic]):.0f}" if ic else "–",
        "int_z_best": f"{z_ends[0]:.0f}" if z_ends else "–",
        "int_z_worst": f"{z_ends[-1]:.0f}" if z_ends else "–",
        "int_dps": f"{i_dps / 1e6:.1f}M" if i_dps else "–",
        "int_missed_secs": f"{0.10 * z_max / i_dps:.0f}" if i_dps and z_max else "–",
        "int_m_pct": f"{m_pct:g}" if m_pct else "–",
    }
    B = d["intermission"].get("best")
    i_tok.update(
        {
            "int_best_dmg": f"{B['damage'] / 1e6:.0f}M" if B else "–",
            "int_best_pct": f"{B['damage_pct']:.1f}" if B else "–",
            "int_best_z": f"{B['z_end']:.1f}" if B else "–",
            "int_real_pct": f"{B['best_real_damage_pct']:.1f}" if B else "–",
            "int_real_pull": B["best_real_pull"] if B else "–",
            "int_real_z": f"{B['best_real_z_end']:.1f}" if B and B["best_real_z_end"] is not None else "–",
        }
    )
    closest = max((w for w in veil_res), key=lambda w: w["absorbed"], default=None)

    # stage three; every token has a value even on a night that never got there
    T3 = d["stage_three"]["pulls"]
    pre3 = d["stage_three"]["before"]
    m3 = Counter(x["mechanic"] for x in pre3).most_common()
    sv3 = [s for r in T3 for s in r["severs"]]
    rup3 = sum(len(s["rupture_deaths"]) for s in sv3)
    b3 = min(T3, key=lambda r: (r["z_end"] if r["z_end"] is not None else 101), default=None)
    p3_tok = {
        "p3_pulls": len(T3),
        "p3_secs": f"{med([r['secs'] for r in T3]):.0f}" if T3 else "–",
        "p3_longest": f"{max(r['secs'] for r in T3):.0f}" if T3 else "–",
        "p3_z_in": (f"{min(r['z_start'] for r in T3 if r['z_start'] is not None):.0f}&ndash;"
                    f"{max(r['z_start'] for r in T3 if r['z_start'] is not None):.0f}") if T3 else "–",
        "p3_m_in": f"{med([r['m_start'] for r in T3 if r['m_start'] is not None]):.0f}" if T3 else "–",
        "p3_best": (
            f"Pull {k3['pull']} killed them." if (k3 := next((r for r in T3 if r["kill"]), None))
            else f"The closest was pull {b3['pull']}: Zul&rsquo;jan on {b3['z_end']:.1f}% and Malacrass on "
                 f"{b3['m_end']:.1f}% when the wipe started." if b3 and b3["z_end"] is not None and b3["m_end"] is not None
            else ""
        ),
        "p3_deaths": len(pre3),
        "p3_top": m3[0][0] if m3 else "–",
        "p3_top_n": m3[0][1] if m3 else 0,
        "p3_orb_deaths": sum(1 for x in pre3 if x["group"] == "Orbs and venom"),
        "p3_severs": len(sv3),
        "p3_sever_med": med([s["stacks"] for s in sv3]) if sv3 else "–",
        "p3_sever_max": max((s["stacks"] for s in sv3), default="–"),
        "p3_rup_deaths": rup3,
        "p3_rup_s": S.P3_RUPTURE_DEATH_MS // 1000,
    }

    # what ended each pull
    W = d["wipes"]["wipes"]
    pre = d["wipes"]["before"]
    wc = Counter(r["cause"] for r in W).most_common()
    pc = Counter(x["group"] for x in pre).most_common()
    # the stage-one tab's explosion prose: stage three's are on its own tab
    touched = [e for e in ex_pre if e["how"] == "touched" and e["phase"] != "P3"]
    c_tok = {
        "touch_yd": f"{S.ORB_TOUCH_YD:g}",
        "fresh_s": f"{S.ORB_FRESH_MS / 1000:g}",
        "contact_of": len(touched),
        "contact_line": (
            f"{sum(1 for e in touched if e['named'])} of {len(touched)} touched explosions before a wipe name "
            "someone; the rest had no fresh contact the log can place."
            if touched else "No touched explosion came before a wipe tonight."
        ),
        "contact_named": sum(1 for e in touched if e["named"]),
        "false_pct": f"{100 * S.CONTACT_FALSE_RATE:.0f}",
        "w_bled": S.BLED_OUT_DEAD,
        "w_bled_nobrez": S.BLED_OUT_DEAD_NO_BREZ,
        "fear_min": S.FEAR_MIN_PLAYERS,
        "pool_tick": _big(d["pool"]["tick"]),
        "pool_pre": f"{S.POOL_PRE_MS / 1000:g}",
        "pool_post": f"{S.POOL_POST_MS / 1000:g}",
        "pool_avoid": d["pool"]["avoid"],
        "pool_run": d["pool"]["run"],
        "pool_avoid_dmg": _big(d["pool"]["avoid_dmg"]),
        "brez_min": f"{90 / max(1, len(a.roster())):g}",
    }
    w_tok = {
        "w_count": len(W),
        "w_top": wc[0][0].lower() if wc else "–",
        "w_top_n": wc[0][1] if wc else 0,
        "w_second": wc[1][0].lower() if len(wc) > 1 else "–",
        "w_second_n": wc[1][1] if len(wc) > 1 else 0,
        "pre_deaths": len(pre),
        "pre_top": pc[0][0] if pc else "–",
        "pre_top_n": pc[0][1] if pc else 0,
        "pre_top_pulls": len({x["pull"] for x in pre if pc and x["group"] == pc[0][0]}),
    }
    # Gloombomb and the souls, before the wipe
    SO = d["souls"]
    gh = [h for h in SO["hits"] if h["before_wipe"]]
    gbombs = [b for b in SO["bombs"] if b["before_wipe"]]
    gsets = [x for x in SO["sets"] if x["before_wipe"] and x["how"] not in ("died to the hit", "died after the wipe")]
    how = Counter(x["how"] for x in gsets)
    gb_by = sum(1 for h in gh if h["src"] == "bystander")
    w_tok.update({
        "gb_bombs": len(gbombs),
        "gb_marks": sum(len(b["marked"]) for b in gbombs),
        "gb_by": gb_by,
        "gb_by_per": f"{gb_by / len(gbombs):.1f}" if gbombs else "–",
        "gb_by_bombs": sum(1 for b in gbombs if b["bystanders"]),
        "gb_double": sum(1 for h in gh if h["src"] == "double bomb"),
        "gb_fr": sum(1 for h in gh if h["src"] in ("Soul Sever", "Blighted Sever") and h["avoidable"]),
        "gb_avoid": sum(1 for h in gh if h["avoidable"]),
        "gb_sets": len(gsets),
        "gb_collected": how["collected"],
        "gb_left": how["souls left"],
        "gb_left_surv": how["souls left, survived"],
        "gb_collecting": how["killed collecting"],
        "gb_holding": how["died holding souls"],
        "gb_secs": f"{S.GRAVE_EXPIRE_S:g}",
    })

    return {
        "report": a.code,
        "boss": a.boss,
        "difficulty": DIFF.get(a.difficulty, str(a.difficulty)),
        "zone": "The Venomous Abyss",
        "night_title": night_title,
        "date_long": date_long,
        "pulls": len(pulls),
        "resets": len(pulls) - len(counted),
        "counted": len(counted),
        "raiders": len({n for fid in a.F for n in a.players[fid]}),
        "boss_minutes": round(duration / 60),
        "best_pull": best["pull"],
        "kill_pull": kill["pull"] if kill else None,
        "best_phase": PHASE_LONG[got(best)],
        "best_pct": f"{best['pct']:.1f}",
        "best_meta": best_meta,
        "best_tile": best_tile,
        "reached_p2": at_least("P2"),
        "reached_p3": at_least("P3"),
        "outcome": "the kill" if kill else f"best {best['pct']:.1f}%",
        "headline": f"the kill on pull {kill['pull']}" if kill else f"best pull into {PHASE_LONG[got(best)]}",
        # axes
        "ax1_ticks": ax1["ticks"],
        "ax1_bouts": ax1["bouts"],
        "ax1_per_min": f"{ax1['per_min']:.1f}",
        "ax1_first": t1a,
        "ax1_second": t1b,
        "ax2_ticks": ax2["ticks"],
        "ax2_bouts": ax2["bouts"],
        "ax2_per_min": f"{ax2['per_min']:.1f}",
        "ax2_first": t2a,
        "ax2_second": t2b,
        "bout_gap": f"{S.AXE_BOUT_GAP_MS / 1000:.2f}",
        "axe_death_s": f"{S.AXE_DEATH_MS / 1000:g}",
        "cascade_n": S.CASCADE_N,
        "w_open": S.WIPE_OPEN_MS // 1000,
        "cascade_s": f"{S.CASCADE_S:g}",
        "reset_s": S.RESET_MAX_SEC,
        "recover_s": f"{S.RECOVER_S:g}",
        "bucket_s": S.AXE_BUCKET_MS // 1000,
        "ax_min_alive": S.AXE_MIN_ALIVE_MIN,
        # orbs
        "explosions": len(ex),
        "explosion_pulls": len(ex_pulls),
        "explosions_pre": len(ex_pre),
        "explosions_touched": sum(1 for e in ex_pre if e["how"] == "touched"),
        "explosions_small": sum(1 for e in ex if e["stacks"] is None and e["phase"] != "P3"),
        "explosions_left": sum(1 for e in ex_pre if e["how"] == "left"),
        "explosion_stacks": S.EXPLOSION_STACKS,
        "hold_s": S.EXPLOSION_HOLD_MS // 1000,
        "deluge_grace": f"{S.DELUGE_GRACE_MS / 1000:.1f}",
        "green": sum(r["green"] for r in d["orbs"]["carriers"]),
        "purple": sum(r["purple"] for r in d["orbs"]["carriers"]),
        # guillotine
        "g_windows": len(gw),
        "g_misses": len(g_miss),
        "g_misses_all": len(g_all_miss),
        "g_soak_deaths": len(g_soak_deaths),
        "g_min_soak": min((len(w["soakers"]) for w in gw if not w["missed"]), default=0),
        "g_median_soak": _med([len(w["soakers"]) for w in gw]) or 0,
        "plan_absent": sum(r["absent"] for r in (d["guillotine"]["plan"] or [])),
        "plan_windows": sum(1 for w in gw if w["absent"] is not None),
        "plan3_absent": sum(r["absent"] for r in (d["guillotine"]["plan_grim"] or [])),
        "plan3_windows": sum(1 for w in gw3 if w["absent"] is not None),
        "g3_windows": len(gw3),
        "g3_misses": sum(1 for w in gw3 if w["missed"]),
        "g3_off_n": sum(1 for w in gw3 if w["misplaced"]),
        "g3_off_list": (": " + "; ".join(
            f"pull {w['pull']}, Grim {w['n']} ({w['off']:.0f} yd, marked {w['target']})"
            for w in gw3 if w["misplaced"] and w["off"] is not None)) if any(w["misplaced"] for w in gw3) else "",
        "plan_grim": "".join(
            (f" From pull {g['from_pull']} the Grim Guillotines went to new groups: {g['about']}, and they are"
             " checked against those." if g["from_pull"] > 1 else
             f" The Grim Guillotines have their own groups all night: {g['about']}, and they are"
             " checked against those.")
            for g in sorted((a.plan or {}).get("grim", []), key=lambda g: g["from_pull"])
        ),
        "g_spot_min": S.G_SPOT_MIN_SOAKERS,
        "g_off_yd": f"{S.G_OFF_SPOT_YD:.0f}",
        "g_off_n": sum(1 for w in gw if w["misplaced"]),
        "g_off_list": (": " + "; ".join(
            f"pull {w['pull']}, {'Guillotine' if w['kind'] == 'Guillotine' else 'Grim'} {w['n']} "
            f"({w['off']:.0f} yd, marked {w['target']})"
            for w in gw if w["misplaced"] and w["off"] is not None)) if any(w["misplaced"] for w in gw) else "",
        # frontals
        "f_deaths": len(fd),
        "f_tank": len(fd_tank),
        "f_other": len(fd) - len(fd_tank),
        "f_vuln": sum(1 for x in fd_tank if x["had_vuln"]),
        # veil
        "veils_all": len(veil_all),
        "veils_broken_all": sum(1 for w in veil_all if w["broken"]),
        "veil_median_all": (lambda T: f"{_med(T):.1f}" if T else "–")([w["secs"] for w in veil_all if w["broken"]]),
        "veils3": len(veil3),
        "veils3_broken": sum(1 for w in veil3 if w["broken"]),
        "veils3_resolved": sum(1 for w in veil3 if w["resolved"]),
        "adds3": len(adds3),
        "adds3_killed": sum(1 for x in adds3 if x["killed"]),
        "veils": len(veil),
        "veils_broken": len(veil_broken),
        "veils_resolved": len(veil_res),
        "veil_shield": f"{shield / 1e6:.1f}M" if shield else "–",
        "veil_median": f"{_med(times):.1f}" if times else "–",
        "veil_fastest": f"{times[0]:.1f}" if times else "–",
        "veil_slowest": f"{times[-1]:.1f}" if times else "–",
        "veil_closest": (f"pull {closest['pull']}: {_pct(closest['absorbed'], shield)} of it" if closest and shield else "–"),
        # adds
        "adds": len(adds),
        "adds_killed": len(killed),
        "add_ttk": f"{_med([x['ttk'] for x in killed]):.0f}" if killed else "–",
        **i_tok,
        **p3_tok,
        **w_tok,
        **c_tok,
    }


def render(d: dict, tok: dict) -> str:
    src = TEMPLATE.read_text(encoding="utf-8")
    src = with_shared(src)

    def sub(m):
        key = m.group(1)
        if key not in tok:
            raise KeyError(f"template token {{{{{key}}}}} has no value")
        return str(tok[key])

    out = re.sub(r"\{\{(\w+)\}\}", sub, src)
    # the page draws the souls from the players, the bombs and the sets that
    # went wrong; every hit and every clean set only feed the prose tokens
    if "souls" in d:
        so = d["souls"]
        keep = lambda x: x["before_wipe"] and x["how"] not in ("collected", "died to the hit", "died after the wipe")
        d = {**d, "souls": {"players": so["players"], "bombs": [b for b in so["bombs"] if b["before_wipe"]],
                            "sets": [x for x in so["sets"] if keep(x)]}}
    return out.replace("__PAYLOAD__", json.dumps(d, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"))
