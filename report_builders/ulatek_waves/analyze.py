"""Stage one's Caustic Waves on Mythic Ula'tek: where each wave comes from, in
which order, and the patterns a pull can get.

Every wave cast logs its caster's x/y and facing (enemy casts with
includeResources). The tail waves (1298570) come from Gore Rattle tails that
surface on eight fixed spots round the platform; the two big casts (56s, 113s)
are one tail (1311807) plus Ula'tek herself (1319282). The wave travels in a
straight lane along the caster's facing: direction = -facing/100 radians, east
= 0, counter-clockwise. That is checked, not assumed: every caster then points
into the platform, and the hits sit on those lines (see the README).

A pull's waves are a fixed sequence chosen by two things: the opening pair
(which tails rise at ~38s), which sets everything to 70s, and the side
Ula'tek relocates to at 77s, which sets everything from 113s. `night()`
records each pull's sequence; `patterns()` groups them and counts any pull
that doesn't fit.
"""

from __future__ import annotations

import math
import statistics
from collections import Counter, defaultdict

from report_builders.ulatek_mythic import spells as S
from report_builders.ulatek_mythic.analyze import Analysis

TAIL_WAVE = 1298570  # Gore Rattle tail: the pairs
BIG_TAIL = 1311807  # the big cast's tail
BIG_ULATEK = 1319282  # the big cast's Ula'tek half
WAVE_CASTS = {TAIL_WAVE: "tail", BIG_TAIL: "big tail", BIG_ULATEK: "Ula’tek"}
SUBMERGE_BY = 80.0  # a pull that lasted this long has relocated; before it, the side is unknown

# Each cast is filed under the nearest of these times (the casts drift by about a second).
SLOTS = [38, 56, 59, 69, 113, 116, 126, 132, 144, 157]
SLOT_TOL = 1.6
FIRST_HALF = {38, 56, 59, 69}  # set by the opening pair
HIT_WINDOW = 9.0  # a hit belongs to a wave cast up to this long before it (they land 4-7s after)
# A hit is on a wave's line when it lies within LANE yards of it (the opening
# pair's hits: 90% within 7 yd). Every hit is still filed under the latest
# wave cast before it, so the rates count it either way.
LANE = 6.0
# A tail sends its waves towards the tail spots across the platform: the far one
# and the two either side of it (22.5 degrees apart as seen from the tail). Players
# say three of these five fire each time; the log can't show which.
FAR = (2, 3, 4, 5, 6)
RING = 55.5  # yards from the centre to a tail spot
# Ula'tek's own wave is a wall swept across in front of her, with a gap at each side.
WALL = 17.0  # her early hits (before any tail wave lands): 90% within this of her facing
AIM_TOL = 3.0  # degrees: a tail "faces Ula'tek" when every cast of its slot is this close
NAMES = ["E", "NE", "N", "NW", "W", "SW", "S", "SE"]


def spot(x: float, y: float) -> str:
    return NAMES[round((math.degrees(math.atan2(y, x)) % 360) / 45) % 8]


def compass(rad: float) -> str:
    """The compass direction a lane travels towards."""
    return NAMES[round((math.degrees(rad) % 360) / 45) % 8]


def slot_of(sec: float) -> int | None:
    s = min(SLOTS, key=lambda k: abs(k - sec))
    return s if abs(s - sec) <= SLOT_TOL else None


def _ray(x0: float, y0: float, d: float, x: float, y: float) -> tuple[float, float]:
    """(along, across) yards of the point from a ray at (x0, y0) heading d."""
    dx, dy = x - x0, y - y0
    return dx * math.cos(d) + dy * math.sin(d), -dx * math.sin(d) + dy * math.cos(d)


def spot_xy(name: str) -> tuple[float, float]:
    a = NAMES.index(name) * math.pi / 4
    return RING * math.cos(a), RING * math.sin(a)


def fan(c: dict) -> list[tuple[str, float]]:
    """A tail cast's five possible waves: (target spot, heading)."""
    i = NAMES.index(c["spot"])
    out = []
    for k in FAR:
        tx, ty = spot_xy(NAMES[(i + k) % 8])
        out.append((NAMES[(i + k) % 8], math.atan2(ty - c["y"], tx - c["x"])))
    return out


def _lanes_of(c: dict) -> list[tuple[str | None, float, float]]:
    """(lane name, heading, half-width) of every wave a cast may send."""
    if c["src"] == "tail":
        return [(t, d, LANE) for t, d in fan(c)]
    if c["src"] == "Ula’tek":
        return [(None, c["dir"], WALL)]
    return [(None, c["dir"], LANE)]


def _off(c: dict, x: float, y: float) -> tuple[float, str | None]:
    """How far outside the nearest of the cast's waves the point lies (0 inside),
    and that wave's lane name."""
    best = (1e9, None)
    for name, d, w in _lanes_of(c):
        along, across = _ray(c["x"], c["y"], d, x, y)
        o = max(0.0, abs(across) - w) if along > 0 else 1e9
        best = min(best, (o, name), key=lambda b: b[0])
    return best


def night(code: str, date: str, slug: str, label: str) -> dict:
    a = Analysis(code, 5, {})
    casts = defaultdict(list)
    for e in a.all("ecasts_pos", "Casts", hostility="Enemies", resources=True):
        ab = e.get("abilityGameID")
        if e.get("type") != "cast" or ab not in WAVE_CASTS or e.get("x") is None or e["fight"] not in a.pull_no:
            continue
        sec = a.t(e)
        sl = slot_of(sec)
        if sl is None or sec > S.STAGE_ONE_END:
            continue
        x, y = a._xy(e)
        d = -e["facing"] / 100
        casts[e["fight"]].append({"slot": sl, "t": round(sec, 1), "src": WAVE_CASTS[ab], "x": x, "y": y,
                                  "dir": round(math.atan2(math.sin(d), math.cos(d)), 3),
                                  "spot": spot(x, y) if ab != BIG_ULATEK else "Ula’tek"})

    hits_of = defaultdict(list)
    lanes_off = 0
    for e in a.all("waves_pos", "DamageTaken", ability=S.CAUSTIC_WAVES, resources=True):
        if e.get("type") != "damage" or e.get("tick") or e.get("resourceActor") != 2 or e.get("x") is None:
            continue
        fid, sec, p = e["fight"], a.t(e), a.player_of(e.get("targetID"))
        if fid not in a.pull_no or not p or sec > S.STAGE_ONE_END or sec >= a.cut(fid) or not a.alive(fid, p, sec - 0.05):
            continue
        x, y = a._xy(e)
        cand = [c for c in casts[fid] if 0 <= sec - c["t"] < HIT_WINDOW]
        if not cand:
            lanes_off += 1
            hits_of[fid].append({"t": round(sec, 1), "p": p, "x": x, "y": y, "slot": None, "src": None, "on": False})
            continue
        rank = {"tail": 0, "big tail": 1, "Ula’tek": 2}  # a hit that fits a tail lane and the wall is the tail's
        best = min(cand, key=lambda c: (_off(c, x, y)[0], rank[c["src"]]))
        o, lane = _off(best, x, y)
        on = o == 0
        if not on:  # off every wave: filed under the latest cast before it
            lanes_off += 1
            best, lane = max(cand, key=lambda c: c["t"]), None
        hits_of[fid].append({"t": round(sec, 1), "p": p, "x": x, "y": y, "slot": best["slot"],
                             "src": best["src"] if on else None, "from": best["spot"] if on else None,
                             "lane": lane, "on": on})

    # eggs a wave broke: the carrier's wave hit at the moment the Shell came off
    egg_hit = set()
    for c in a.carries:
        if c["fate"] != "wave" or not c.get("before_wipe", True):
            continue
        h = min((h for h in hits_of[c["fid"]] if h["p"] == c["player"]), key=lambda h: abs(h["t"] - c["off"]), default=None)
        if h and abs(h["t"] - c["off"]) <= S.FATE_TOL + 0.1:
            h["egg"] = True
            egg_hit.add((c["fid"], c["player"], c["off"]))
    egg_waves = sum(1 for c in a.carries if c["fate"] == "wave" and c.get("before_wipe", True))

    pulls = []
    for fid in a.ids:
        cs = sorted(casts[fid], key=lambda c: (c["t"], c["src"]))
        opener = "+".join(sorted(c["spot"] for c in cs if c["slot"] == 38 and c["src"] == "tail")) or None
        side = a.side[fid] if a.dur(fid) >= SUBMERGE_BY else None
        seq = {}
        for c in cs:
            seq.setdefault(c["slot"], []).append(c)
        pulls.append({
            "pull": a.pull_no[fid], "fid": fid, "cut": round(a.cut(fid), 1), "dur": round(a.dur(fid), 1),
            "kill": bool(a.fight[fid].get("kill")), "pct": a.fight[fid].get("bossPercentage"),
            "opener": opener, "side": side,
            # slot -> sorted (src, spot, compass of travel) of every wave cast in it
            "seq": {sl: sorted((c["src"], c["spot"], compass(c["dir"])) for c in v) for sl, v in seq.items()},
            "casts": cs, "hits": hits_of[fid],
        })
    return {"code": code, "date": date, "slug": slug, "label": label, "pulls": pulls,
            "boss": a._boss_spots(), "lanes_off": lanes_off, "egg_waves": egg_waves, "egg_matched": len(egg_hit)}


def patterns(nights: list[dict]) -> dict:
    """Group the pulls' sequences: the first half by opening pair, the second by
    Ula'tek's side. For each, the full sequence (from pulls that saw every slot
    of that half) and how many pulls fit it, or broke it."""
    out = {}
    for half, slots, key in (("first", sorted(FIRST_HALF), "opener"),
                             ("second", [s for s in SLOTS if s not in FIRST_HALF], "side")):
        seen = defaultdict(lambda: defaultdict(Counter))  # variant -> slot -> sequence -> pulls
        for n in nights:
            for p in n["pulls"]:
                v = p[key]
                if v is None:
                    continue
                for sl in slots:
                    if sl in p["seq"]:
                        seen[v][sl][tuple(map(tuple, p["seq"][sl]))] += 1
        variants = {}
        for v, by in seen.items():
            seq, broke = {}, 0
            for sl in slots:
                if by[sl]:
                    top = by[sl].most_common(1)[0][0]
                    seq[sl] = [list(c) for c in top]
                    # a pull that ended mid-cast logs only part of a slot: that still fits
                    broke += sum(k for s_, k in by[sl].items() if not set(s_) <= set(top))
            n_pulls = sum(1 for n in nights for p in n["pulls"] if p[key] == v)
            variants[v] = {"seq": seq, "pulls": n_pulls, "broke": broke,
                           "slot_pulls": {sl: sum(by[sl].values()) for sl in slots}}
        out[half] = variants
    return out


def lanes(nights: list[dict]) -> dict:
    """variant -> slot -> every lane cast in it: median start and direction over
    all the pulls (they barely move)."""
    acc = defaultdict(list)
    for n in nights:
        for p in n["pulls"]:
            for c in p["casts"]:
                v = p["opener"] if c["slot"] in FIRST_HALF else p["side"]
                if v is not None:
                    acc[(v, c["slot"], c["src"], c["spot"])].append(c)
    out = defaultdict(dict)
    for (v, sl, src, sp), cs in acc.items():
        dx = statistics.median(math.cos(c["dir"]) for c in cs)
        dy = statistics.median(math.sin(c["dir"]) for c in cs)
        mid = {"src": src, "spot": sp, "x": round(statistics.median(c["x"] for c in cs), 1),
               "y": round(statistics.median(c["y"] for c in cs), 1), "dir": round(math.atan2(dy, dx), 3),
               "to": compass(math.atan2(dy, dx)), "n": len(cs)}
        if src == "tail":
            mid["fan"] = [{"to": t, "dir": round(d, 3)} for t, d in fan(mid)]
        mid["w"] = WALL if src == "Ula’tek" else LANE
        out[v].setdefault(str(sl), []).append(mid)
    return out


def on_line(nights: list[dict]) -> dict:
    """slot -> (hits filed under it, of them on a wave's line)."""
    out = defaultdict(lambda: [0, 0])
    for n in nights:
        for p in n["pulls"]:
            for h in p["hits"]:
                if h["slot"] is not None:
                    out[h["slot"]][0] += 1
                    out[h["slot"]][1] += h["on"]
    return dict(out)


def aims(nights: list[dict]) -> dict:
    """slot -> what that slot's tails face: 'Ula’tek' when every tail cast of it
    points within AIM_TOL degrees of where she stands, 'centre' for the platform
    centre, else None."""
    res = defaultdict(lambda: Counter())
    for n in nights:
        B = n["boss"]
        for p in n["pulls"]:
            for c in p["casts"]:
                if c["src"] == "Ula’tek":
                    continue
                u = B.get("start") if c["t"] < 77 else B.get(p["side"]) if p["side"] else None
                for name, (tx, ty) in [("centre", (0, 0))] + ([("Ula’tek", u)] if u else []):
                    b = math.atan2(ty - c["y"], tx - c["x"])
                    ok = abs(math.degrees((c["dir"] - b + math.pi) % (2 * math.pi) - math.pi)) <= AIM_TOL
                    res[(c["slot"], c["src"])][(name, ok)] += 1
    out = {}
    for (sl, src), cnt in res.items():
        for name in ("Ula’tek", "centre"):
            if cnt[(name, True)] and not cnt[(name, False)]:
                out.setdefault(sl, {})[src] = name
                break
    return out
