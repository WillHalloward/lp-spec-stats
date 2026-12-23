"""The numbers behind the Mythic Coiled Altar page.

Sections, in page order:

  pulls       how far each pull got and where its wipe started
  axes        spinning axes eaten, per pull and per player, P1 and P2 apart
  orbs        who carried the green and the purple orbs, and the explosions
  guillotine  soakers per Guillotine, the misses and the deaths
  frontals    deaths to Sever / Soul Sever / Blighted Sever
  veil        the P2/P3 shield burn, per window and per player
  adds        damage into the Soulcoiler, before and after its shield

The paging, caching, roster and phase helpers come from the heroic builder.
"""

from __future__ import annotations

import math
import statistics
from bisect import bisect_right
from collections import Counter, defaultdict
from functools import cached_property

from report_builders.after_death import shows_alive
from report_builders.coiled_altar.analyze import Analysis as _Base

from . import spells as S


def _amount(e: dict) -> float:
    return (e.get("amount") or 0) + (e.get("absorbed") or 0)


class Analysis(_Base):
    # ---- the pulls -------------------------------------------------------

    @cached_property
    def num(self) -> dict[int, int]:
        """Fight id -> pull number within the boss (1..n)."""
        return {x["id"]: i + 1 for i, x in enumerate(self.fights)}

    @cached_property
    def F(self) -> dict[int, dict]:
        return {x["id"]: x for x in self.fights}

    def ids_of(self, *names: str) -> set[int]:
        out: set[int] = set()
        for n in names:
            out |= self.ids_named(n)
        return out

    @cached_property
    def deaths(self) -> dict[int, list[dict]]:
        """Player deaths per pull: {ts, player, ability}."""
        out = {}
        for fid in self.F:
            L = []
            for e in self.stream("deaths", fid):
                if e.get("type") != "death" or not self.is_player(e.get("targetID")):
                    continue
                L.append(
                    {
                        "ts": e["timestamp"],
                        "player": self.name(e["targetID"]),
                        "ability": self.abilities.get(e.get("killingAbilityGameID"), ""),
                    }
                )
            out[fid] = sorted(L, key=lambda d: d["ts"])
        return out

    @cached_property
    def reset(self) -> set[int]:
        """Pulls being reset: short, with Malacrass's Unworthy on them."""
        ids = self.ids_named(S.RESET)
        out = set()
        for fid, x in self.F.items():
            short = (x["endTime"] - x["startTime"]) / 1000 <= S.RESET_MAX_SEC
            hit = any(e.get("abilityGameID") in ids for e in self.stream("taken", fid))
            if short and hit:
                out.add(fid)
        return out

    @cached_property
    def wipe(self) -> dict[int, float | None]:
        out = {}
        for fid in self.F:
            ts = [d["ts"] for d in self.deaths[fid]]
            end = self.F[fid]["endTime"]
            start = None
            for i, t in enumerate(ts):
                if bisect_right(ts, t + S.CASCADE_S * 1000) - i < S.CASCADE_N:
                    continue
                # A cluster the raid plays on through is not the wipe: on this
                # boss four can die to one frontal or one soak and the pull
                # carries on for minutes. It is the wipe only if the deaths keep
                # coming, no quiet stretch of RECOVER_S, until the pull ends.
                rest = ts[i:] + [end]
                if all(b - a < S.RECOVER_S * 1000 for a, b in zip(rest, rest[1:])):
                    start = t
                    break
            out[fid] = None if self.F[fid].get("kill") else start
        return out

    def cut(self, fid) -> float:
        return self.wipe[fid] or self.F[fid]["endTime"]

    @cached_property
    def _cast_times(self) -> dict[tuple[int, str], list[float]]:
        out = defaultdict(list)
        for fid in self.F:
            for e in self.stream("player_casts", fid):
                if self.is_player(e.get("sourceID")) and shows_alive(e):
                    out[(fid, self.name(e["sourceID"]))].append(e["timestamp"])
        for v in out.values():
            v.sort()
        return out

    @cached_property
    def dead_spans(self) -> dict[tuple[int, str], list[tuple[float, float]]]:
        """A battle rez shows up as the player casting again."""
        out = defaultdict(list)
        for fid in self.F:
            for d in self.deaths[fid]:
                casts = self._cast_times.get((fid, d["player"]), [])
                i = bisect_right(casts, d["ts"] + 500)
                L = out[(fid, d["player"])]
                if L and L[-1][1] > d["ts"]:  # rezzed and dead again without a cast between
                    L[-1] = (L[-1][0], d["ts"])
                L.append((d["ts"], casts[i] if i < len(casts) else float("inf")))
        return out

    def alive(self, fid, name, ts) -> bool:
        return not any(a <= ts < b for a, b in self.dead_spans.get((fid, name), []))

    def alive_ms(self, fid, name, lo, hi) -> float:
        """Milliseconds of [lo, hi) the player spent alive."""
        if hi <= lo:
            return 0.0
        dead = sum(max(0.0, min(b, hi) - max(a, lo)) for a, b in self.dead_spans.get((fid, name), []))
        return (hi - lo) - dead

    @cached_property
    def players(self) -> dict[int, list[str]]:
        out = {}
        for fid, x in self.F.items():
            out[fid] = [self.name(i) for i in x.get("friendlyPlayers") or [] if self.is_player(i)]
        return out

    @cached_property
    def pull_roles(self) -> dict[int, dict[str, tuple[str, str]]]:
        """Fight id -> name -> (role, spec) for that pull alone.

        A player can swap spec mid-night (a balance druid going resto), so the
        night's single roster role is wrong for some of their pulls. Warcraft
        Logs' playerDetails per fight carries the spec each pull was played in.
        """
        q = """query($c:String!,$f:[Int]!){reportData{report(code:$c){playerDetails(fightIDs:$f)}}}"""
        out = {}
        for fid in self.F:
            pd = self.f.cached(
                f"player_details-{fid}",
                lambda fid=fid: self.f._q(q, {"c": self.code, "f": [fid]})["reportData"]["report"]["playerDetails"],
            )
            while isinstance(pd, dict) and not any(k in pd for k in ("tanks", "healers", "dps")) and len(pd) == 1:
                pd = next(iter(pd.values()))
            m = {}
            for group, role in (("tanks", "Tank"), ("healers", "Healer"), ("dps", "DPS")):
                for p in (pd or {}).get(group) or []:
                    specs = p.get("specs") or []
                    spec = specs[0].get("spec", "") if specs and isinstance(specs[0], dict) else (specs[0] if specs else "")
                    m[p.get("name", "")] = (role, spec)
            out[fid] = m
        return out

    def role_in(self, fid, name) -> str:
        return (self.pull_roles.get(fid, {}).get(name) or (self.role(name), ""))[0]

    def swaps(self) -> dict[str, list[list]]:
        """name -> [[first pull, role, spec], ...] for anyone whose spec changed."""
        seq: dict[str, list] = defaultdict(list)
        for fid in sorted(self.F, key=lambda k: self.num[k]):
            for n, (role, spec) in self.pull_roles[fid].items():
                if not seq[n] or seq[n][-1][2] != spec:
                    seq[n].append([self.num[fid], role, spec])
        return {n: v for n, v in seq.items() if len(v) > 1}

    def role(self, name) -> str:
        return (self.roster().get(name) or {}).get("role", "")

    def pulls(self) -> list[dict]:
        rows = []
        for fid, x in self.F.items():
            bounds = self.phase_bounds(fid)
            reached = max(bounds, key=lambda k: bounds[k][0]) if bounds else "P1"
            w = self.wipe[fid]
            first = next((d for d in self.deaths[fid] if d["ts"] == w), None) if w else None
            rows.append(
                {
                    "pull": self.num[fid],
                    "dur": round((x["endTime"] - x["startTime"]) / 1000, 1),
                    "pct": round(x["fightPercentage"], 1),
                    "reached": reached,
                    "phases": {k: [round(self.rel(fid, s), 1), round(self.rel(fid, e), 1)] for k, (s, e) in bounds.items()},
                    "wipe": round(self.rel(fid, w), 1) if w else None,
                    "wipe_by": first["ability"] if first else None,
                    "reset": fid in self.reset,
                    "kill": bool(x["kill"]),
                }
            )
        return rows

    def counted(self) -> list[int]:
        """Pulls that count toward rates: everything but the resets."""
        return [fid for fid in self.F if fid not in self.reset]

    # ---- spinning axes ----------------------------------------------------

    def _march_spans(self, fid) -> dict[str, list[tuple[float, float]]]:
        ids = self.ids_named(S.DREADMARCH)
        out = defaultdict(list)
        open_: dict[str, float] = {}
        for e in self.stream("debuffs", fid):
            if e.get("abilityGameID") not in ids:
                continue
            n = self.name(e["targetID"])
            if e["type"] == "applydebuff":
                open_[n] = e["timestamp"]
            elif e["type"] == "removedebuff" and n in open_:
                out[n].append((open_.pop(n), e["timestamp"]))
        for n, t in open_.items():
            out[n].append((t, float("inf")))
        return out

    def axes(self) -> dict:
        """Ticks and axes eaten, normalised by time alive, P1 and P2 apart.

        Only ticks on a living player, before the wipe, count. In P2 a player
        walked by Dreadmarch is not in control, so their ticks are dropped.
        `index` is ticks against what the night's average would give for the
        same seconds of the phase (1.0 = night average), which keeps a long
        pull from looking worse just for reaching the dense part of P1.
        """
        ids = self.ids_named(S.AXE)
        B = S.AXE_BUCKET_MS
        out = {}
        for ph in ("P1", "P2"):
            # (fid, name) -> list of tick ts ; (fid, name) -> {bucket: alive ms}
            ticks: dict[tuple[int, str], list[float]] = defaultdict(list)
            dmg: Counter = Counter()
            expo: dict[tuple[int, str], Counter] = defaultdict(Counter)
            for fid in self.counted():
                bounds = self.phase_bounds(fid)
                if ph not in bounds:
                    continue
                lo, hi = bounds[ph]
                hi = min(hi, self.cut(fid))
                if hi <= lo:
                    continue
                march = self._march_spans(fid) if ph == "P2" else {}
                for n in self.players[fid]:
                    b = 0
                    while lo + b * B < hi:
                        a = lo + b * B
                        expo[(fid, n)][b] += self.alive_ms(fid, n, a, min(a + B, hi))
                        b += 1
                for e in self.stream("taken", fid):
                    if e.get("type") != "damage" or e.get("abilityGameID") not in ids:
                        continue
                    t = e["timestamp"]
                    if not (lo <= t < hi) or not self.is_player(e.get("targetID")):
                        continue
                    n = self.name(e["targetID"])
                    if not self.alive(fid, n, t):
                        continue
                    if any(a <= t <= z for a, z in march.get(n, [])):
                        continue
                    ticks[(fid, n)].append(t)
                    dmg[(fid, n)] += _amount(e)

            # the night's curve: ticks per alive-second in each bucket
            bt: Counter = Counter()
            bs: Counter = Counter()
            for (fid, n), ts in ticks.items():
                lo = self.phase_bounds(fid)[ph][0]
                for t in ts:
                    bt[int((t - lo) // B)] += 1
            for k, c in expo.items():
                for b, ms in c.items():
                    bs[b] += ms
            rate = {b: (bt[b] / (bs[b] / 1000)) if bs[b] else 0 for b in bs}

            def bouts(ts):
                ts = sorted(ts)
                return sum(1 for i, t in enumerate(ts) if i == 0 or t - ts[i - 1] > S.AXE_BOUT_GAP_MS)

            per_pull = []
            per_player: dict[str, dict] = defaultdict(lambda: defaultdict(float))
            by_pull_player: dict[str, dict] = defaultdict(dict)
            for fid in self.counted():
                if ph not in self.phase_bounds(fid):
                    continue
                pt = pb = pa = pe = pd = 0.0
                for n in self.players[fid]:
                    ts = ticks.get((fid, n), [])
                    alive_s = sum(expo[(fid, n)].values()) / 1000
                    exp = sum(ms / 1000 * rate.get(b, 0) for b, ms in expo[(fid, n)].items())
                    bo = bouts(ts)
                    pt += len(ts)
                    pb += bo
                    pa += alive_s
                    pe += exp
                    pd += dmg[(fid, n)]
                    if alive_s <= 0:
                        continue
                    P = per_player[n]
                    P["ticks"] += len(ts)
                    P["bouts"] += bo
                    P["alive"] += alive_s
                    P["exp"] += exp
                    P["dmg"] += dmg[(fid, n)]
                    P["pulls"] += 1
                    by_pull_player[n][self.num[fid]] = [len(ts), bo, round(alive_s), round(exp, 1)]
                if pa <= 0:
                    continue
                per_pull.append(
                    {
                        "pull": self.num[fid],
                        "ticks": int(pt),
                        "bouts": int(pb),
                        "alive_min": round(pa / 60, 1),
                        "per_min": round(pt / (pa / 60), 2),
                        "bouts_per_min": round(pb / (pa / 60), 2),
                        "index": round(pt / pe, 2) if pe else None,
                        "expected": round(pe, 1),
                        "dmg": round(pd),
                    }
                )
            rows = []
            for n, P in per_player.items():
                if P["alive"] < 30:
                    continue
                pulls = sorted(by_pull_player[n])
                half = len(pulls) // 2

                def idx(sel):
                    t = sum(by_pull_player[n][p][0] for p in sel)
                    e = sum(by_pull_player[n][p][3] for p in sel)
                    return round(t / e, 2) if e else None

                rows.append(
                    {
                        "name": n,
                        "role": self.role(n),
                        "cls": (self.roster().get(n) or {}).get("class", ""),
                        "ticks": int(P["ticks"]),
                        "bouts": int(P["bouts"]),
                        "alive_min": round(P["alive"] / 60, 1),
                        "per_min": round(P["ticks"] / (P["alive"] / 60), 2),
                        "bouts_per_min": round(P["bouts"] / (P["alive"] / 60), 2),
                        "index": round(P["ticks"] / P["exp"], 2) if P["exp"] else None,
                        "first_half": idx(pulls[:half]) if half else None,
                        "second_half": idx(pulls[half:]) if half else None,
                        "dmg": round(P["dmg"]),
                        "by_pull": by_pull_player[n],
                    }
                )
            rows.sort(key=lambda r: (-(r["index"] or 0), r.get("name", "")))
            tot_t = sum(r["ticks"] for r in per_pull)
            tot_a = sum(r["alive_min"] for r in per_pull)
            out[ph] = {
                "pulls": per_pull,
                "players": rows,
                "curve": [
                    {"t": b * B / 1000, "per_min": round(rate[b] * 60, 2), "alive_min": round(bs[b] / 60000, 1)}
                    for b in sorted(rate)
                    if bs[b] >= 60_000
                ],
                "ticks": tot_t,
                "bouts": sum(r["bouts"] for r in per_pull),
                "per_min": round(tot_t / tot_a, 2) if tot_a else 0,
                "dmg": sum(r["dmg"] for r in per_pull),
            }
        return out

    def axe_deaths(self) -> dict:
        """Deaths before the wipe with the axes in them, per stage: killed by
        an axe outright, or by something else with an axe hit in the
        AXE_DEATH_MS before (a poison tick on top of the axes, say). Over
        19-29 Nov: 37 killed outright, 43 more with an axe in the last 3s
        (3s and 5s give 80 and 83, so the window barely matters)."""
        axe = self.ids_named(S.AXE)
        pid = {x["name"]: x["id"] for x in self.meta["masterData"]["actors"] if x.get("type") == "Player"}
        out = {ph: {"killed": 0, "with": 0, "deaths": 0, "players": defaultdict(lambda: [0, 0]), "rows": []}
               for ph in ("P1", "P2")}
        for fid in self.counted():
            w = self.wipe[fid]
            hits = defaultdict(list)
            for e in self.stream("taken", fid):
                if e.get("type") == "damage" and e.get("abilityGameID") in axe:
                    hits[e.get("targetID")].append(e["timestamp"])
            for d in self._death_causes(fid):
                if w is not None and d["ts"] >= w:
                    continue
                ph = self.phase_at(fid, d["ts"])
                if ph not in out:
                    continue
                O = out[ph]
                O["deaths"] += 1
                killed = d["group"] == S.DEATH_GROUPS.get(S.AXE)
                near = any(0 <= d["ts"] - t <= S.AXE_DEATH_MS for t in hits.get(pid.get(d["player"]), []))
                if killed or near:
                    O["killed" if killed else "with"] += 1
                    O["players"][d["player"]][0 if killed else 1] += 1
                    O["rows"].append({"pull": self.num[fid], "t": round(self.rel(fid, d["ts"]), 1),
                                      "player": d["player"], "by": d["cause"], "killed": killed})
        for O in out.values():
            O["players"] = {n: {"killed": v[0], "with": v[1]} for n, v in O["players"].items()}
        return out

    def _carry_spans(self, fid: int) -> dict[int, list[tuple[float, float]]]:
        """Player id -> [(picked up, put down)] for every orb carried, either colour."""
        ids = self.ids_named(S.GREEN) | self.ids_named(S.PURPLE)
        spans, open_ = defaultdict(list), {}
        for e in self.stream("debuffs", fid):
            g = e.get("abilityGameID")
            if g not in ids or not self.is_player(e.get("targetID")):
                continue
            k = (e["targetID"], g)
            if e["type"] == "applydebuff":
                open_[k] = e["timestamp"]
            elif e["type"] == "removedebuff" and k in open_:
                spans[e["targetID"]].append((open_.pop(k), e["timestamp"]))
        for (tid, _), a in open_.items():
            spans[tid].append((a, float("inf")))
        return spans

    def pool(self) -> dict:
        """The stage-one poison pool (Noxious Ground after the 87s Deluge, ticking
        88-116s): every tick on a living player before the wipe, split into
        ticks on an orb run (carrying, POOL_PRE_MS before a pickup, since orbs
        spawn in the pool, or POOL_POST_MS after putting one down) and the rest,
        which standing elsewhere would have avoided. 3s each way (the raid's
        call, for slower classes and dodging axes or placed orbs)."""
        nox = self.ids_named(S.POOL)
        lo, hi = S.POOL_WINDOW
        players: dict[str, dict] = defaultdict(lambda: {"avoid": 0, "avoid_dmg": 0.0, "run": 0, "run_dmg": 0.0,
                                                         "pulls": 0, "by_pull": {}})
        pulls, amounts = [], []
        for fid in self.counted():
            st = self.F[fid]["startTime"]
            p1 = self.phase_bounds(fid).get("P1")
            w = self.wipe[fid]
            end = min(p1[1] if p1 else st, w if w is not None else float("inf"))
            # only pulls that reached the pool with the raid still standing
            if end < st + (lo + 5) * 1000:
                continue
            spans = self._carry_spans(fid)
            for n in self.players[fid]:
                if self.alive(fid, n, st + lo * 1000):
                    players[n]["pulls"] += 1
            pa = 0
            for e in self.stream("taken", fid):
                if e.get("abilityGameID") not in nox or e.get("type") != "damage" or not self.is_player(e.get("targetID")):
                    continue
                t = e["timestamp"]
                if not (st + lo * 1000 <= t <= min(end, st + hi * 1000)):
                    continue
                L = spans.get(e["targetID"], [])
                run = any(a - S.POOL_PRE_MS <= t <= z + S.POOL_POST_MS for a, z in L)
                n = self.name(e["targetID"])
                P = players[n]
                amt = _amount(e)
                amounts.append(amt)
                if run:
                    P["run"] += 1
                    P["run_dmg"] += amt
                else:
                    P["avoid"] += 1
                    P["avoid_dmg"] += amt
                    P["by_pull"][str(self.num[fid])] = P["by_pull"].get(str(self.num[fid]), 0) + 1
                    pa += 1
            pulls.append({"pull": self.num[fid], "avoid": pa})
        rows = [
            {"name": n, "role": self.role(n), "avoid": P["avoid"], "avoid_dmg": round(P["avoid_dmg"]),
             "run": P["run"], "run_dmg": round(P["run_dmg"]), "pulls": P["pulls"],
             "per_pull": round(P["avoid"] / P["pulls"], 1) if P["pulls"] else None, "by_pull": P["by_pull"]}
            for n, P in players.items() if n in self.roster() and (P["avoid"] or P["run"])
        ]
        # by avoidable damage per pull: tick sizes differ with absorbs and stacks
        rows.sort(key=lambda r: (-(r["avoid_dmg"] / r["pulls"] if r["pulls"] else 0), r.get("name", "")))
        return {"players": rows, "pulls": pulls,
                "avoid": sum(r["avoid"] for r in rows), "run": sum(r["run"] for r in rows),
                "avoid_dmg": sum(r["avoid_dmg"] for r in rows),
                "tick": round(statistics.median(amounts)) if amounts else 0}

    # ---- orbs -----------------------------------------------------------

    # ---- where the orbs are ---------------------------------------------

    def _positions(self, fid: int) -> dict[int, list[tuple[float, float, float]]]:
        """Player id -> [(ts, x, y)] in yards, from the positions on hits taken."""
        key = ("pos", fid)
        if key not in self._memo:
            out: dict[int, list] = defaultdict(list)
            for e in self.stream("taken", fid):
                if e.get("x") is not None and self.is_player(e.get("targetID")):
                    out[e["targetID"]].append((e["timestamp"], e["x"] / 100, e["y"] / 100))
            for L in out.values():
                L.sort()
            self._memo[key] = out
        return self._memo[key]

    def _where(self, fid: int, tid: int, ts: float):
        """Position at ts: between the samples either side when both are close
        enough (people run ~5 yd/s and hits can be 0.3s apart), else the
        nearest sample."""
        L = self._positions(fid).get(tid) or []
        i = bisect_right(L, (ts, float("inf"), 0))
        lo = L[i - 1] if i else None
        hi = L[i] if i < len(L) else None
        if lo and hi and ts - lo[0] <= S.POS_MAX_AGE_MS and hi[0] - ts <= S.POS_MAX_AGE_MS and hi[0] > lo[0]:
            f = (ts - lo[0]) / (hi[0] - lo[0])
            return (ts, lo[1] + f * (hi[1] - lo[1]), lo[2] + f * (hi[2] - lo[2]))
        best = min((p for p in (lo, hi) if p), key=lambda p: abs(p[0] - ts), default=None)
        return best if best and abs(best[0] - ts) <= S.POS_MAX_AGE_MS else None

    @staticmethod
    def _jump(p, q) -> bool:
        """Two position samples further apart than running could cover: a
        gateway, blink or Alter Time between them."""
        dt = max(1.0, q[0] - p[0]) / 1000
        d = ((q[1] - p[1]) ** 2 + (q[2] - p[2]) ** 2) ** 0.5
        return d / dt > S.JUMP_YD_PER_S

    def _boss_at(self, fid: int, ts: float):
        """Zul'jan's position, from the raid's hits on him."""
        key = ("boss", fid)
        if key not in self._memo:
            ids = {x["id"] for x in self.meta["masterData"]["actors"] if x["name"] == S.SERPENT}
            self._memo[key] = sorted((e["timestamp"], e["x"] / 100, e["y"] / 100) for e in self.stream("done", fid)
                                     if e.get("targetID") in ids and e.get("resourceActor") == 2 and e.get("x") is not None)
        L = self._memo[key]
        i = bisect_right(L, (ts, float("inf"), 0))
        best = min(L[max(0, i - 1): i + 1], key=lambda p: abs(p[0] - ts), default=None)
        return best if best and abs(best[0] - ts) <= 2000 else None

    def _orb_world(self, fid: int, spans_by_id: list[tuple[int, float, float, str]]) -> list[dict]:
        """Every orb that lay on the ground in a pull: where, from when, until
        when, and whose carry dropped it (None for a Deluge spawn)."""
        actors = {x["id"]: S.ORB_ACTORS[x["name"]] for x in self.meta["masterData"]["actors"]
                  if x["name"] in S.ORB_ACTORS}
        seen, orbs = set(), []
        for aid, kind in actors.items():
            for e in self.f.source_events(fid, aid):
                if e.get("type") != "cast" or e.get("x") is None:
                    continue
                k = (e["timestamp"], e["x"], e["y"])
                if k in seen:
                    continue
                seen.add(k)
                orbs.append({"t": e["timestamp"], "x": e["x"] / 100, "y": e["y"] / 100, "kind": kind,
                             "gone": None, "by": None, "why": None})
        orbs.sort(key=lambda o: o["t"])
        # A purple is sometimes logged twice, a few hundred ms apart on the
        # same spot: of 163 such pairs over 19-29 Nov only one was picked up
        # twice. The copy would lie there all pull, so keep the first.
        kept: list[dict] = []
        for o in orbs:
            if not any(q["kind"] == o["kind"] and o["t"] - q["t"] <= S.ORB_DUP_MS
                       and abs(q["x"] - o["x"]) < S.ORB_DUP_YD and abs(q["y"] - o["y"]) < S.ORB_DUP_YD
                       for q in kept[-12:]):
                kept.append(o)
        orbs = kept
        # a carry that ends puts its orb down where the carrier stands
        for tid, a, z, kind in spans_by_id:
            if z == a:
                continue
            near = [o for o in orbs if o["kind"] == kind and o["by"] is None and abs(o["t"] - z) <= 60]
            if near:
                min(near, key=lambda o: abs(o["t"] - z))["by"] = tid
        # Replay the pull in order. A pickup takes the nearest live orb of
        # its colour. A frontal detonates the orbs in its cone; the log does
        # not say which, but its Rupture jump says how many, so the ones
        # nearest the tank go (233 orbs over four nights lay through a frontal
        # and were picked up later, so it is never all of them). The push into
        # stage two detonates everything.
        steps = [(a, 0, ("pick", tid, kind)) for tid, a, z, kind in spans_by_id]
        steps += [(ts, 1, ("frontal", tank, n)) for ts, tank, n in self._frontal_hits(fid)]
        p2 = self.phase_bounds(fid).get("P2", (None,))[0]
        if p2 is not None:
            steps.append((p2, 2, ("push",)))
        dist = lambda o, w: ((o["x"] - w[1]) ** 2 + (o["y"] - w[2]) ** 2) ** 0.5
        for ts, _, step in sorted(steps, key=lambda s: (s[0], s[1])):
            if step[0] == "push":
                for o in orbs:
                    if o["t"] <= ts and o["gone"] is None:
                        o["gone"], o["why"] = ts, "push"
                continue
            # a pickup can land a hair before its orb's cast is logged; a
            # frontal only takes what was already on the ground (an orb its
            # victim drops on dying lands after it: 19 Nov pull 3, Huibalast)
            slack = 50 if step[0] == "pick" else 0
            live = lambda kinds: [o for o in orbs if o["kind"] in kinds and o["t"] <= ts + slack and o["gone"] is None]
            if step[0] == "pick":
                w = self._where(fid, step[1], ts)
                L = live((step[2],))
                if w and L:
                    o = min(L, key=lambda o: dist(o, w))
                    if dist(o, w) <= S.ORB_PICKUP_YD:
                        o["gone"], o["why"] = ts, ("pick", step[1])
                continue
            _, tank, n = step
            w = self._where(fid, tank, ts) if tank is not None else None
            if not w or n <= 0:
                continue
            boss = self._boss_at(fid, ts)
            if boss and S.FRONTAL_HALF_ANGLE:
                # a cone from the boss through the tank: the n orbs inside it
                # nearest its centre line go
                ax, ay = w[1] - boss[1], w[2] - boss[2]
                norm = (ax * ax + ay * ay) ** 0.5 or 1.0

                def angle(o):
                    ox, oy = o["x"] - boss[1], o["y"] - boss[2]
                    r = (ox * ox + oy * oy) ** 0.5 or 1.0
                    c = max(-1.0, min(1.0, (ox * ax + oy * ay) / (r * norm)))
                    return math.degrees(math.acos(c)), r

                inside = [(angle(o), o) for o in live(("green", "purple"))]
                inside = [(g, o) for (g, r), o in inside if g <= S.FRONTAL_HALF_ANGLE and r <= S.FRONTAL_REACH_YD]
                pick = [o for _, o in sorted(inside, key=lambda p: p[0])][:n]
            else:
                pick = sorted((o for o in live(("green", "purple")) if dist(o, w) <= S.FRONTAL_REACH_YD),
                              key=lambda o: dist(o, w))[:n]
            for o in pick:
                o["gone"], o["why"] = ts, "frontal"
        return orbs

    def _frontal_hits(self, fid: int) -> list[tuple[float, int | None, int]]:
        """(cast time, tank id, orbs detonated) for each frontal: the tank is
        whoever took its debuff, the count the median Rupture jump on it."""
        frontal = self.ids_of(*S.FRONTALS)
        rupture = self.ids_named(S.RUPTURE)
        casts = [e["timestamp"] for e in self.stream("enemy_casts", fid)
                 if e["type"] == "cast" and e.get("abilityGameID") in frontal]
        deb = sorted(self.stream("debuffs", fid), key=lambda e: e["timestamp"])
        out = []
        for c in casts:
            tank = next((e["targetID"] for e in deb if e.get("abilityGameID") in frontal
                         and e["type"] == "applydebuff" and 0 <= e["timestamp"] - c <= 500
                         and self.is_player(e.get("targetID"))), None)
            stack: dict[int, int] = {}
            gains = Counter()
            for e in deb:
                if e.get("abilityGameID") not in rupture or e["timestamp"] > c + S.FRONTAL_GRACE_MS:
                    continue
                tid = e["targetID"]
                if e["type"] == "removedebuff":
                    stack[tid] = 0
                elif e["type"] == "removedebuffstack":
                    stack[tid] = e.get("stack") or 0
                elif e["type"] in ("applydebuff", "applydebuffstack"):
                    new = e.get("stack") or 1
                    if e["timestamp"] >= c:
                        gains[tid] += new - stack.get(tid, 0) if e["type"] == "applydebuffstack" else new
                    stack[tid] = new
            n = int(statistics.median(gains.values())) if gains else 0
            out.append((c, tank, n))
        return out

    def _left(self, fid: int, T: float, orbs: list[dict], since: float) -> list[dict]:
        """For a Mutation left on the ground until the Deluge: every purple
        still lying there that a carry put down, and whose it was. One dropped
        by its carrier dying is flagged (19 Nov, first log, pull 3 on POV:
        Atheniás kept a purple into the frontal, died, and it went off 27s
        later on the Deluge).

        Only purples put down since the previous Deluge (`since`) count: any
        purple on the ground at a Deluge goes off, so one older than that
        would have exploded then. Older ones are the replay's stale frontal
        guesses (ages of 74-375s showed up before this)."""
        died = {}
        for d in self.deaths[fid]:
            died.setdefault(d["player"], []).append(d["ts"])
        out = []
        for i, o in enumerate(orbs):
            if (o["kind"] != "purple" or o["by"] is None or o["t"] > T or o["t"] <= since
                    or (o["gone"] is not None and o["gone"] < T - 5)):
                continue
            who = self.name(o["by"])
            death = next((x for x in died.get(who, []) if abs(o["t"] - x) <= 100), None)
            out.append({"yd": None, "who": who, "carried": "purple", "into": None, "left": True,
                        "age": round((T - o["t"]) / 1000, 1),
                        "died_to": next((d["ability"] for d in self.deaths[fid] if d["player"] == who and d["ts"] == death), None) if death else None,
                        "_ground": [i]})
        # A purple a Deluge put down that nobody ever picked up lay there until
        # this one, whatever the frontal guess says (29 Nov pull 22: the 45s
        # Deluge's purple at (5, 1185), missed, went off on the 87s Deluge;
        # the replay had a frontal take it at 60s). Nobody's name is on it.
        for i, o in enumerate(orbs):
            if (o["kind"] == "purple" and o["by"] is None and since < o["t"] < T - S.ORB_UNPICKED_MIN_MS
                    and not isinstance(o["why"], tuple) and o["why"] != "push"
                    and (o["gone"] is None or o["why"] == "frontal" or o["gone"] >= T - 5)):
                out.append({"yd": None, "who": None, "carried": "purple", "into": None, "left": True,
                            "unpicked": True, "age": round((T - o["t"]) / 1000, 1),
                            "x": round(o["x"]), "y": round(o["y"]), "_ground": [i]})
        return sorted(out, key=lambda c: -c["age"])

    def _contact(self, fid: int, T: float, orbs: list[dict], spans_by_id) -> list[dict]:
        """Contacts just before an explosion at T: a carried purple reaching
        any orb on the ground, or a carried green reaching a purple on the
        ground, within ORB_TOUCH_YD, having been further than that (or not
        carrying yet) ORB_FRESH_MS before; or an orb put down (a carry ending,
        its carrier alive) inside another player's carried purple in the
        ORB_PLACED_MS before, which names both.

        Orbs on the ground do not set each other off (two lie within 6 yd of
        each other in half of all stage-one seconds), and two carried orbs
        never meet at an explosion, so those pairs are not looked at.
        """
        dist = lambda u, v: ((u[0] - v[0]) ** 2 + (u[1] - v[1]) ** 2) ** 0.5

        def seg(p, q, o):
            """Distance from orb o to the straight line from sample p to q."""
            vx, vy = q[1] - p[1], q[2] - p[2]
            L2 = vx * vx + vy * vy
            f = 0.0 if not L2 else max(0.0, min(1.0, ((o["x"] - p[1]) * vx + (o["y"] - p[2]) * vy) / L2))
            return dist((p[1] + f * vx, p[2] + f * vy), (o["x"], o["y"]))

        at, then = T - 40, T - S.ORB_FRESH_MS
        ground = lambda ts: [(i, o) for i, o in enumerate(orbs)
                             if o["t"] <= ts and (o["gone"] is None or o["gone"] > ts)]
        g_now = ground(at)
        g_then = {i for i, _ in ground(then)}
        out = []
        for tid, a, z, kind in spans_by_id:
            # the contact itself can end a carry, and a gateway can start one
            # on the explosion's own millisecond
            if not (a <= T + S.CARRY_EDGE_MS and z >= T - S.CARRY_EDGE_MS):
                continue
            # where the carrier was at the contact; a gateway is a jump that
            # interpolation trails, so the next 0.1s counts too
            ws = [p for p in (self._where(fid, tid, min(max(ts, a), z)) for ts in (at, T + S.POS_LEAD_MS)) if p]
            if not ws:
                continue
            w = ws[0]
            # the path since the carry started (or since the fresh window
            # opened): a gateway, a blink or Alter Time crosses ground orbs
            # between two position samples and still sets them off
            p0 = max(a, then)
            path = [(p0, *self._where(fid, tid, p0)[1:])] if self._where(fid, tid, p0) else []
            path += [p for p in self._positions(fid).get(tid, []) if p0 < p[0] <= T + S.POS_LEAD_MS]
            path += ws
            w0 = self._where(fid, tid, then) if a <= then else None
            for i, o in g_now:
                if kind == "green" and o["kind"] != "purple":
                    continue
                if o["by"] == tid and o["t"] >= a:
                    continue  # the orb this very carry put down
                d = min([dist((p[1], p[2]), (o["x"], o["y"])) for p in ws]
                        + [seg(path[k], path[k + 1], o) for k in range(len(path) - 1)
                           if self._jump(path[k], path[k + 1])])
                if d > S.ORB_TOUCH_YD:
                    continue
                if w0 and i in g_then and dist((w0[1], w0[2]), (o["x"], o["y"])) <= S.ORB_FRESH_YD:
                    continue  # already that close: not this moment's contact
                out.append({"yd": round(d, 1), "who": self.name(tid), "carried": kind,
                            "into": o["kind"], "_ground": [i]})
        # an orb put down inside another player's carried purple
        died = {}
        for d in self.deaths[fid]:
            died.setdefault(d["player"], []).append(d["ts"])
        for i, o in enumerate(orbs):
            if o["by"] is None or not (T - S.ORB_PLACED_MS <= o["t"] <= T):
                continue
            dropper = self.name(o["by"])
            if any(abs(o["t"] - x) <= 100 for x in died.get(dropper, [])):
                continue  # the carrier died there: the death put it down
            for tid, a, z, kind in spans_by_id:
                if tid == o["by"] or kind != "purple" or not (a <= o["t"] <= z):
                    continue
                w = self._where(fid, tid, o["t"])
                if not w:
                    continue
                d = dist((w[1], w[2]), (o["x"], o["y"]))
                if d <= S.ORB_TOUCH_YD:
                    out.append({"yd": round(d, 1), "who": dropper, "carried": o["kind"],
                                "into": "purple", "circle": self.name(tid), "_ground": [i]})
        out.sort(key=lambda c: c["yd"])
        return out

    def orbs(self) -> dict:
        green = self.ids_named(S.GREEN)
        purple = self.ids_named(S.PURPLE)
        rupture = self.ids_named(S.RUPTURE)
        carry: dict[str, dict] = defaultdict(lambda: defaultdict(list))
        by_pull: dict[str, dict] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
        explosions = []
        severs = []
        for fid in self.counted():
            cut = self.cut(fid)
            deb = self.stream("debuffs", fid)
            # carries: apply -> remove per player and colour
            open_: dict[tuple[str, str], float] = {}
            spans: dict[str, list[tuple[float, float, str]]] = defaultdict(list)
            for e in deb:
                gid = e.get("abilityGameID")
                kind = "green" if gid in green else "purple" if gid in purple else None
                if not kind or not self.is_player(e.get("targetID")):
                    continue
                n = self.name(e["targetID"])
                if e["type"] == "applydebuff":
                    open_[(n, kind)] = e["timestamp"]
                elif e["type"] == "removedebuff" and (n, kind) in open_:
                    a = open_.pop((n, kind))
                    spans[n].append((a, e["timestamp"], kind))
            for (n, kind), a in open_.items():
                spans[n].append((a, a, kind))
            ids = {self.name(e["targetID"]): e["targetID"] for e in deb if self.is_player(e.get("targetID"))}
            spans_by_id = [(ids[n], a, z, kind) for n, L in spans.items() for a, z, kind in L]
            world = None
            for n, L in spans.items():
                for a, z, kind in L:
                    if a >= cut:
                        continue
                    carry[n][kind].append(round((z - a) / 1000, 1))
                    by_pull[n][self.num[fid]][0 if kind == "green" else 1] += 1

            # Rupture bursts: group stack gains within 0.7s and read each
            # player's jump from their running stack count. Removals reset the
            # count, so a frontal starting from zero reads as its own orbs.
            evs = sorted(
                (e for e in deb if e.get("abilityGameID") in rupture
                 and e["type"] in ("applydebuff", "applydebuffstack", "removedebuff", "removedebuffstack")),
                key=lambda e: e["timestamp"],
            )
            stack: dict[int, int] = defaultdict(int)
            gains = []  # (ts, target, gained)
            for e in evs:
                tid = e["targetID"]
                if e["type"] == "removedebuff":
                    stack[tid] = 0
                    continue
                new = e.get("stack") or 1
                if e["type"] == "removedebuffstack":
                    stack[tid] = new
                    continue
                if e["type"] == "applydebuff":
                    gained = new
                else:
                    gained = max(1, new - stack[tid])
                stack[tid] = new
                gains.append((e["timestamp"], tid, gained))
            groups, cur = [], []
            for x in gains:
                if cur and x[0] - cur[0][0] > 700:
                    groups.append(cur)
                    cur = []
                cur.append(x)
            if cur:
                groups.append(cur)
            deluge_ids = self.ids_named(S.DELUGE)
            deluges = [
                e["timestamp"]
                for e in self.stream("enemy_casts", fid)
                if e["type"] == "cast" and e.get("abilityGameID") in deluge_ids
            ]
            frontal_ids = self.ids_of(*S.FRONTALS)
            frontal_ts = [
                e["timestamp"]
                for e in self.stream("enemy_casts", fid)
                if e["type"] == "cast" and e.get("abilityGameID") in frontal_ids
            ]
            p2 = self.phase_bounds(fid).get("P2", (None,))[0]
            rup_deaths = [d["ts"] for d in self.deaths[fid] if d["ability"] == S.RUPTURE]
            for g in groups:
                t = g[0][0]
                per: Counter = Counter()
                for _, tid, gained in g:
                    per[tid] += gained
                jumps = list(per.values())
                if not jumps:
                    continue
                jump = int(statistics.median(jumps))
                ph = self.phase_at(fid, t)
                # A frontal's stacks land on its cast; the push lands as stage
                # two starts. A gain anywhere else is an explosion even when it
                # reads small: on a raid with no stacks it logs as a plain
                # applydebuff, which carries no stack count.
                on_frontal = any(0 <= t - c <= S.FRONTAL_GRACE_MS for c in frontal_ts)
                on_push = p2 is not None and -2000 <= t - p2 <= 3000
                if max(jumps) >= S.EXPLOSION_STACKS or not (on_frontal or on_push):
                    holders = sorted(
                        {
                            n
                            for n, L in spans.items()
                            for a, z, kind in L
                            if kind == "purple" and a <= t + 300 and z >= t - S.EXPLOSION_HOLD_MS
                        }
                    )
                    # A Mutation still on the ground when the next Deluge is
                    # cast blows up on the cast, with nobody carrying it.
                    left = any(abs(t - d) <= S.DELUGE_GRACE_MS for d in deluges)
                    if world is None:
                        world = self._orb_world(fid, spans_by_id)
                    # a Mutation left for the Deluge names nobody: a carry
                    # ending on the Deluge's millisecond may be the Deluge's doing
                    since = max((d for d in deluges if d < t - S.DELUGE_GRACE_MS), default=self.F[fid]["startTime"])
                    contacts = (self._left(fid, t, world, since) if left
                                else self._contact(fid, t, world, spans_by_id))
                    # the ground orbs in that explosion are spent, so they
                    # cannot match the next one
                    for c in contacts:
                        for i in c.pop("_ground"):
                            if world[i]["gone"] is None:
                                world[i]["gone"], world[i]["why"] = t, "explosion"
                    explosions.append(
                        {
                            "how": "left" if left else "touched",
                            "pull": self.num[fid],
                            "t": round(self.rel(fid, t), 1),
                            "phase": ph,
                            "stacks": max(jumps) if max(jumps) >= S.EXPLOSION_STACKS else None,
                            "with_frontal": on_frontal,
                            "killed": sum(1 for d in rup_deaths if 0 <= d - t <= 2500),
                            "holders": holders,
                            "contacts": contacts,
                            # who made contact: whoever carried or had just
                            # dropped one of the two orbs
                            # a Deluge explosion only names someone when one
                            # purple was left: leftover frontal guesses can
                            # leave stale ones in the replay
                            "named": [] if left and len(contacts) != 1 else
                            sorted({n for c in contacts for n in (c["who"], c.get("circle")) if n}),
                            # the explosion that kills the wipe's first player
                            # lands a hair after that death is logged
                            "before_wipe": t <= cut + 1500,
                        }
                    )
                elif t <= cut:
                    severs.append({"pull": self.num[fid], "t": round(self.rel(fid, t)), "phase": ph, "stacks": jump})

        rows = []
        for n, k in carry.items():
            g, p = k.get("green", []), k.get("purple", [])
            rows.append(
                {
                    "name": n,
                    "role": self.role(n),
                    "cls": (self.roster().get(n) or {}).get("class", ""),
                    "green": len(g),
                    "purple": len(p),
                    "green_hold": round(statistics.median(g), 1) if g else None,
                    "purple_hold": round(statistics.median(p), 1) if p else None,
                    "by_pull": {str(k2): v for k2, v in sorted(by_pull[n].items())},
                }
            )
        rows.sort(key=lambda r: (-(r["green"] + r["purple"]), r.get("name", "")))
        return {"carriers": rows, "explosions": explosions, "severs": severs}

    # ---- Guillotine -----------------------------------------------------

    plan: dict | None = None

    def _guillotine_debuffed(self, fid: int, ts: int) -> set[str]:
        """Players carrying a Guillotine debuff (100s, from soaking an earlier
        axe) at ts. They cannot soak again, so the 133s axe can't ask it of
        whoever was under the 48s one: the marked player or a team-2 extra."""
        ids = self.ids_named("Guillotine") | self.ids_named("Grim Guillotine")
        on: dict[int, bool] = {}
        for e in sorted(self.stream("debuffs", fid), key=lambda e: e["timestamp"]):
            if e["timestamp"] >= ts - 200:
                break
            if e.get("abilityGameID") not in ids:
                continue
            if e["type"] in ("applydebuff", "refreshdebuff"):
                on[e.get("targetID")] = True
            elif e["type"] == "removedebuff":
                on[e.get("targetID")] = False
        return {self.name(k) for k, v in on.items() if v}

    @cached_property
    def _g_landings(self) -> list[dict]:
        """Every Guillotine that landed: pull, kind, index, the marking cast,
        the landing time and the hits within 0.6s of it."""
        out = []
        for fid in self.counted():
            casts = self.stream("enemy_casts", fid)
            taken = self.stream("taken", fid)
            for kind in S.GUILLOTINES:
                ids = self.ids_named(kind)
                ex_ids = self.ids_named(S.EXECUTIONS[kind])
                # the targeted cast (onto the marked player) is the one with a player target
                marks = [
                    e
                    for e in casts
                    if e["type"] == "cast" and e.get("abilityGameID") in ids and self.is_player(e.get("targetID"))
                ]
                for i, m in enumerate(marks):
                    t = m["timestamp"]
                    land = [
                        e
                        for e in taken
                        if e.get("type") == "damage"
                        and e.get("abilityGameID") in (ids | ex_ids)
                        and t <= e["timestamp"] <= t + 6000
                        and self.is_player(e.get("targetID"))
                    ]
                    if not land:
                        continue
                    t0 = min(e["timestamp"] for e in land)
                    hits = [e for e in land if e["timestamp"] - t0 <= 600]
                    out.append({"fid": fid, "kind": kind, "i": i, "m": m, "t0": t0, "hits": hits,
                                "ids": ids, "ex_ids": ex_ids})
        return out

    def _g_spot(self, L: dict) -> tuple[float, float, int] | None:
        """Where an axe landed: the mean position of its soakers (they stack
        within ~4 yd), or of the marked player when nobody soaked it. The hits
        carry no position, so each is placed from their other hits around it."""
        who = {e["targetID"] for e in L["hits"] if e["abilityGameID"] in L["ids"]} or {L["m"]["targetID"]}
        pts = [p for p in (self._where(L["fid"], i, L["t0"]) for i in who) if p]
        if not pts:
            return None
        return (sum(p[1] for p in pts) / len(pts), sum(p[2] for p in pts) / len(pts), len(pts))

    @cached_property
    def g_usual(self) -> dict[str, tuple[float, float]]:
        """The night's usual spot per axe ("1", "2", "Grim 1", ...): the median
        of the landings with at least G_SPOT_MIN_SOAKERS placed soakers before
        a wipe. Per night, because a team can move an axe between nights
        (Grim 2 went from the middle of the far edge to its left end)."""
        by: dict[str, list] = defaultdict(list)
        for L in self._g_landings:
            sp = self._g_spot(L)
            after = self.wipe[L["fid"]] is not None and L["t0"] > self.wipe[L["fid"]]
            if sp and sp[2] >= S.G_SPOT_FALLBACK_SOAKERS and not after:
                by[self._g_label(L)].append(sp)
        # the well-soaked landings, unless there are too few of them and
        # the landings with a couple of soakers placed make enough. Two
        # points are not enough: their median is their midpoint, so a
        # badly placed axe would pull the spot halfway to itself (26 Nov
        # pull 34, 18 yd off, would read 9)
        for k, v in by.items():
            good = [p for p in v if p[2] >= S.G_SPOT_MIN_SOAKERS]
            if len(good) >= S.G_SPOT_MIN_LANDINGS or len(v) < S.G_SPOT_MIN_LANDINGS:
                by[k] = good
        return {k: (statistics.median(p[0] for p in v), statistics.median(p[1] for p in v)) for k, v in by.items() if v}

    @staticmethod
    def _g_label(L: dict) -> str:
        return f"{'' if L['kind'] == 'Guillotine' else 'Grim '}{L['i'] + 1}"

    def guillotine(self) -> dict:
        # one soak-team table per stage: a player's stage-three group need
        # not be their stage-one team (2 Dec: ranged and melee from pull 8)
        new_row = lambda: {"soaked": 0, "absent": 0, "dead": 0, "locked": 0, "extra": 0, "absent_at": [],
                           "teams": []}
        plan_rows: dict[str, dict[str, dict]] = {"one": defaultdict(new_row), "three": defaultdict(new_row)}
        windows = []
        per_player: dict[str, Counter] = defaultdict(Counter)
        deaths = []
        for L in self._g_landings:
            fid, kind, i, m, t0, hits = L["fid"], L["kind"], L["i"], L["m"], L["t0"], L["hits"]
            ids, ex_ids = L["ids"], L["ex_ids"]
            soak = sorted({self.name(e["targetID"]) for e in hits if e["abilityGameID"] in ids})
            exe = {self.name(e["targetID"]) for e in hits if e["abilityGameID"] in ex_ids}
            alive = [n for n in self.players[fid] if self.alive(fid, n, t0 - 1)]
            died = [
                d
                for d in self.deaths[fid]
                if t0 - 100 <= d["ts"] <= t0 + 3000 and d["ability"] in (kind, S.EXECUTIONS[kind])
            ]
            after_wipe = self.wipe[fid] is not None and t0 > self.wipe[fid]
            # against the soak teams, when the night had them: the
            # marked player soaks whoever they are, tanks are extras
            # Grim Guillotines use the same two teams, alternating:
            # 1, 2, then 1 again (its debuff is gone by the third)
            key = str(i + 1) if kind == "Guillotine" else ("1" if i % 2 == 0 else "2")
            team = (self.plan or {}).get("guillotine", {}).get(key)
            team_label = f"team {key}"
            # a night can switch its Grim groups partway: the plan's
            # `grim` entries ({"from_pull": 8, "1": [...], "2": [...],
            # "names": {"1": "ranged", ...}}) replace the stage-one teams
            # for stage three from that pull
            if kind != "Guillotine":
                for g in sorted((self.plan or {}).get("grim", []), key=lambda g: g["from_pull"]):
                    if g["from_pull"] <= self.num[fid]:
                        team = g.get(key)
                        team_label = (g.get("names") or {}).get(key, f"group {key}")
            stage_rows = plan_rows["one" if kind == "Guillotine" else "three"]
            flex = set((self.plan or {}).get("flex", []))
            # an axe that landed away from the night's usual spot for
            # it (or one the plan says was out of position) hit
            # whoever it hit: no team to check it against
            label = self._g_label(L)
            spot = self._g_spot(L)
            usual = self.g_usual.get(label)
            off = math.dist(spot[:2], usual) if spot and usual else None
            misplaced = (off is not None and off > S.G_OFF_SPOT_YD) or any(
                o.get("pull") == self.num[fid] and o.get("guillotine") == label
                for o in (self.plan or {}).get("out_of_position", [])
            )
            if misplaced:
                team = None
            target = self.name(m["targetID"])
            absent = dead_before = extra = locked = None
            if team is not None:
                debuffed = self._guillotine_debuffed(fid, t0)
                locked = [n for n in team if n in alive and n not in soak and n in debuffed]
                absent = [n for n in team if n in alive and n not in soak and n not in debuffed]
                dead_before = [n for n in team if n in self.players[fid] and n not in alive]
                extra = [n for n in soak if n not in team and n not in flex and n != target]
                if not after_wipe:
                    for n in team:
                        if n not in self.players[fid]:
                            continue
                        P = stage_rows[n]
                        if team_label not in P["teams"]:
                            P["teams"].append(team_label)
                        if n not in alive:
                            P["dead"] += 1
                        elif n in soak:
                            P["soaked"] += 1
                        elif n in locked:
                            P["locked"] += 1
                        else:
                            P["absent"] += 1
                            P["absent_at"].append(
                                f"{self.num[fid]}" + (f" (Grim {i + 1})" if kind != "Guillotine" else "")
                            )
                    for n in extra:
                        stage_rows[n]["extra"] += 1
            windows.append(
                {
                    "pull": self.num[fid],
                    "kind": kind,
                    "n": i + 1,
                    "t": round(self.rel(fid, t0), 1),
                    "target": self.name(m["targetID"]),
                    "soakers": soak,
                    "alive": len(alive),
                    "missed": bool(exe),
                    "exec_hits": len(exe),
                    "deaths": [d["player"] for d in died],
                    "after_wipe": after_wipe,
                    "absent": absent,
                    "dead_before": dead_before,
                    "locked": locked,
                    "extra": extra,
                    "misplaced": misplaced,
                    "x": round(spot[0], 1) if spot else None,
                    "y": round(spot[1], 1) if spot else None,
                    "off": round(off, 1) if off is not None else None,
                }
            )
            if not after_wipe:
                for n in soak:
                    per_player[n][f"{kind} {i + 1}"] += 1
                    per_player[n]["total"] += 1
                for d in died:
                    deaths.append(
                        {"pull": self.num[fid], "t": round(self.rel(fid, d["ts"]), 1), "player": d["player"],
                         "by": d["ability"], "soaked": d["player"] in soak}
                    )
        rows = [
            {"name": n, "role": self.role(n), "cls": (self.roster().get(n) or {}).get("class", ""), **dict(c)}
            for n, c in per_player.items()
        ]
        rows.sort(key=lambda r: (-r["total"], r.get("name", "")))
        team_of = {n: k for k, L in ((self.plan or {}).get("guillotine") or {}).items() for n in L}

        def table(rows_by_name: dict[str, dict], stage: str) -> list[dict] | None:
            if not self.plan:
                return None
            out = []
            for n, v in rows_by_name.items():
                # stage one: the plan's team; stage three: every group the
                # player was in, in order ("team 1, then ranged")
                team = team_of.get(n) if stage == "one" else (", then ".join(v["teams"]) or None)
                out.append({"name": n, "team": team, "role": self.role(n), **{k: x for k, x in v.items() if k != "teams"}})
            out.sort(key=lambda r: (r["team"] or "~", -r["absent"], -r["extra"], r["name"]))
            return out

        return {"windows": windows, "players": rows, "deaths": deaths,
                "plan": table(plan_rows["one"], "one"), "plan_grim": table(plan_rows["three"], "three"),
                "map": self._g_map()}

    def _g_map(self) -> dict:
        """What the landing map needs: the platform (S.PLATFORM), Zul'jan's
        median spot at the stage-one and stage-three axes, and the usual spots."""
        boss: dict[str, list] = defaultdict(list)
        for L in self._g_landings:
            b = self._boss_at(L["fid"], L["t0"])
            if b:
                boss["P1" if L["kind"] == "Guillotine" else "P3"].append(b)
        return {
            "x": [S.PLATFORM[0], S.PLATFORM[2]],
            "y": [S.PLATFORM[1], S.PLATFORM[3]],
            "boss": {k: [round(statistics.median(p[1] for p in v), 1), round(statistics.median(p[2] for p in v), 1)]
                     for k, v in boss.items()},
            "usual": {k: [round(v[0], 1), round(v[1], 1)] for k, v in self.g_usual.items()},
            "off_yd": S.G_OFF_SPOT_YD,
        }

    # ---- frontals --------------------------------------------------------

    def frontals(self) -> dict:
        rows = []
        caught: dict[str, Counter] = defaultdict(Counter)
        for fid in self.counted():
            cut = self.cut(fid)
            for kind in S.FRONTALS:
                ids = self.ids_named(kind)
                for e in self.stream("taken", fid):
                    if e.get("type") != "damage" or e.get("abilityGameID") not in ids or e.get("tick"):
                        continue
                    if e.get("abilityGameID") in S.FRONTAL_DOTS:
                        continue
                    if not self.is_player(e.get("targetID")) or e["timestamp"] > cut:
                        continue
                    n = self.name(e["targetID"])
                    if self.role(n) != "Tank":
                        caught[n][kind] += 1
                deb = [e for e in self.stream("debuffs", fid) if e.get("abilityGameID") in ids]
                for d in self.deaths[fid]:
                    if d["ability"] != kind:
                        continue
                    # still carrying the previous frontal's vulnerability when
                    # this one landed (a missed swap, or a second frontal)
                    had = False
                    for e in deb:
                        if self.name(e.get("targetID")) != d["player"] or e["timestamp"] >= d["ts"] - 300:
                            continue
                        had = e["type"] in ("applydebuff", "applydebuffstack", "refreshdebuff")
                    rows.append(
                        {
                            "pull": self.num[fid],
                            "t": round(self.rel(fid, d["ts"]), 1),
                            "phase": self.phase_at(fid, d["ts"]),
                            "player": d["player"],
                            "tank": self.role(d["player"]) == "Tank",
                            "kind": kind,
                            "had_vuln": had,
                            "before_wipe": d["ts"] <= cut,
                            "wipe_start": self.wipe[fid] == d["ts"],
                        }
                    )
        hit_rows = [
            {"name": n, "role": self.role(n), "cls": (self.roster().get(n) or {}).get("class", ""), **dict(c),
             "total": sum(c.values())}
            for n, c in caught.items()
        ]
        hit_rows.sort(key=lambda r: (-r["total"], r.get("name", "")))
        return {"deaths": rows, "caught": hit_rows}

    # ---- Gloombomb and the souls ---------------------------------------

    def souls(self) -> dict:
        """Every Gravebound hit with its source, and how each set of souls ended.

        A hit is one Gravebound application or stack-add, matched to the bomb
        or frontal that gave it. The marked player's own bomb and the frontal
        on its tank can't be dodged; a bomb on anyone else and a frontal on
        anyone but the tank could have been (if the frontal hit no tank, its
        first victim was the target). A second bomb on a marked player (six
        souls) is kept apart from the avoidable count. Counted only from
        debuff events: an immune or absorbed hit logs 0 damage and still
        binds souls.

        A set ends one of these ways: collected; killed on a pickup (each soul
        costs health); souls left (the expiry hit kills, bar a cheat death);
        dead to something else with souls still out; dead to the hit that
        gave them (a frontal on a tank still carrying the last one); or dead
        after the wipe started. Only hits, sets and deaths before the wipe
        count; reset pulls are left out.
        """
        hits, sets_out, bombs, frontal_casts, bomb_times = [], [], [], [], []
        grave = self.ids_named(S.GRAVE)
        W = S.GRAVE_MATCH_MS
        for fid in self.counted():
            w = self.wipe[fid]
            pre = lambda ts: w is None or ts < w
            deb = sorted(self.stream("debuffs", fid), key=lambda e: e["timestamp"])
            taken = self.stream("taken", fid)
            causes = self._death_causes(fid)
            # the bombs: a mark removed one fuse after it went on
            marked_at, booms = {}, []
            for e in deb:
                if e.get("abilityGameID") != S.GLOOM_MARK:
                    continue
                n = self.name(e.get("targetID"))
                if e["type"] == "applydebuff":
                    marked_at[n] = e["timestamp"]
                elif e["type"] == "removedebuff" and n in marked_at:
                    lo, hi = S.GLOOM_FUSE_MS
                    if lo <= e["timestamp"] - marked_at.pop(n) <= hi:
                        booms.append((e["timestamp"], n))
            fr = [(e["timestamp"], self.name(e.get("targetID")), S.FRONTAL_MARK[e["abilityGameID"]])
                  for e in deb if e.get("abilityGameID") in S.FRONTAL_MARK
                  and e["type"] in ("applydebuff", "applydebuffstack")]
            fr_ids = self.ids_named("Soul Sever") | self.ids_named("Blighted Sever")
            fcasts = sorted({e["timestamp"] for e in self.stream("enemy_casts", fid)
                             if e.get("abilityGameID") in fr_ids and e["type"] == "cast" and pre(e["timestamp"])})
            frontal_casts.extend((fid, t) for t in fcasts)
            open_set: dict[str, dict] = {}
            fsets = []
            for e in deb:
                if e.get("abilityGameID") not in grave:
                    continue
                n, ts, typ = self.name(e.get("targetID")), e["timestamp"], e["type"]
                if typ in ("applydebuff", "applydebuffstack"):
                    if typ == "applydebuffstack" and (e.get("stack") or 0) < S.GRAVE_SOULS:
                        continue
                    b = [m for t, m in booms if abs(t - ts) <= W]
                    f = [k for t, who, k in fr if who == n and abs(t - ts) <= W]
                    cur = open_set.get(n)
                    if b and n in b:
                        # the first bomb on a marked player is their own
                        own = cur is None or cur["t"] < ts - W or not any(h["src"] == "marked" for h in cur["hits"])
                        # a second bomb on a marked player is apart: stacking
                        # bombs on the Soulcoiler strips its shield, so it may
                        # be the plan rather than a mistake
                        src, avoid = ("marked", False) if own else ("double bomb", False)
                    elif b:
                        src, avoid = "bystander", True
                    elif f:
                        tanks = {who for t, who, k in fr if abs(t - ts) <= W and self.role(who) == "Tank"}
                        first = min((who for t, who, k in fr if abs(t - ts) <= W), default=n)
                        target = n in tanks or (not tanks and n == first)
                        src, avoid = f[0], not target
                    else:
                        # neither a bomb nor a frontal (19 Nov pull 28: +3 just
                        # after Dreadmarch took the player); shown, not judged
                        src, avoid = "other", False
                    h = {"pull": self.num[fid], "t": round(self.rel(fid, ts), 1), "phase": self.phase_at(fid, ts),
                         "player": n, "src": src, "avoidable": avoid, "before_wipe": pre(ts)}
                    hits.append(h)
                    if typ == "applydebuff" or cur is None:
                        cur = open_set[n] = {"fid": fid, "t": ts, "player": n, "hits": [], "picks": 0, "end": None}
                        fsets.append(cur)
                    cur["hits"].append(h)
                elif n in open_set:
                    cur = open_set[n]
                    if typ == "removedebuffstack":
                        cur["picks"] += 1
                    elif typ == "removedebuff":
                        cur["end"] = ts
                        open_set.pop(n)
            # the casts: a cast's four explosions land a few ms apart, so
            # group them, then who each cast hit besides its own targets
            casts = []
            for t, m in sorted(booms):
                if casts and t - casts[-1]["end"] <= 1000:
                    casts[-1]["end"] = t
                    casts[-1]["marked"].add(m)
                else:
                    casts.append({"start": t, "end": t, "marked": {m}})
            for c in casts:
                lo, hi = self.rel(fid, c["start"]) - 0.2, self.rel(fid, c["end"]) + 0.2
                hs = [h for h in hits if h["pull"] == self.num[fid] and h["src"] in ("marked", "bystander", "double bomb")
                      and lo <= h["t"] <= hi]
                if pre(c["start"]):
                    bomb_times.append((fid, c["start"]))
                bombs.append({"pull": self.num[fid], "t": round(self.rel(fid, c["start"]), 1),
                              "phase": self.phase_at(fid, c["start"]), "marked": sorted(c["marked"]),
                              "bystanders": sorted(h["player"] for h in hs if h["src"] == "bystander"),
                              "double": sorted(h["player"] for h in hs if h["src"] == "double bomb"),
                              "before_wipe": pre(c["start"])})
            for st in fsets:
                n, t0, end = st["player"], st["t"], st["end"]
                last = (end or self.F[fid]["endTime"]) + 300
                d = next((c for c in causes if c["player"] == n and t0 - 50 <= c["ts"] <= last), None)
                at = lambda ts, ids: [e for e in taken if self.name(e.get("targetID")) == n
                                      and e.get("abilityGameID") in ids and abs(e["timestamp"] - ts) <= 300]
                expired = end is not None and bool(at(end, {S.GRAVE_EXPIRE}))
                owed = S.GRAVE_SOULS * len(st["hits"])
                got = st["picks"] + (1 if end is not None and not expired and (d is None or d["ts"] > end + 300) else 0)
                hp = None
                if d is not None and not pre(d["ts"]):
                    how = "died after the wipe"
                elif d is not None and d["ts"] - t0 <= W:
                    how = "died to the hit"
                elif d is not None and d["ability"] == S.GRAVE and at(d["ts"], {S.GRAVE_EXPIRE}):
                    how = "souls left"
                elif d is not None and d["ability"] == S.GRAVE:
                    how = "killed collecting"
                    k = at(d["ts"], {S.GRAVE_PICKUP})
                    if k and k[-1].get("maxHitPoints"):
                        x = k[-1]
                        # the amount stops at the health they had; overkill is on top
                        hp = round(100 * (x.get("amount") or 0) / x["maxHitPoints"])
                elif expired:
                    how = "souls left, survived"
                elif d is not None:
                    how = "died holding souls"
                elif end is None:
                    how = "pull ended"
                else:
                    how = "collected"
                if how == "souls left":
                    got = st["picks"]
                sets_out.append({
                    "pull": self.num[fid], "t": round(self.rel(fid, t0), 1), "phase": self.phase_at(fid, t0),
                    "player": n, "src": st["hits"][0]["src"], "srcs": [h["src"] for h in st["hits"]],
                    "owed": owed, "got": min(got, owed), "how": how,
                    "secs": round((end - t0) / 1000, 1) if end else None,
                    "death_t": round(self.rel(fid, d["ts"]), 1) if d else None,
                    "death_cause": d["cause"] if d else None,
                    "death_before_wipe": bool(d) and pre(d["ts"]),
                    "hp_before": hp,
                    "before_wipe": pre(t0),
                    "_death": d["ts"] if d else None,
                })
            # an expiry kill whose Gravebound the log never shows going on
            # (29 Nov pull 7): still a death to souls left
            seen = {(x["player"], x.pop("_death")) for x in sets_out if "_death" in x}
            for c in causes:
                if c["ability"] != S.GRAVE or (c["player"], c["ts"]) in seen or not pre(c["ts"]):
                    continue
                n = c["player"]
                if any(e.get("abilityGameID") == S.GRAVE_EXPIRE and self.name(e.get("targetID")) == n
                       and abs(e["timestamp"] - c["ts"]) <= 300 for e in taken):
                    sets_out.append({
                        "pull": self.num[fid], "t": round(self.rel(fid, c["ts"]), 1), "phase": self.phase_at(fid, c["ts"]),
                        "player": n, "src": "not in the log", "srcs": [], "owed": S.GRAVE_SOULS, "got": None,
                        "how": "souls left", "secs": None, "death_t": round(self.rel(fid, c["ts"]), 1),
                        "death_cause": c["cause"], "death_before_wipe": True, "hp_before": None, "before_wipe": True,
                    })
        # per player, before the wipe
        roster = self.roster()
        P = defaultdict(lambda: Counter())
        for fid in self.counted():
            for n in self.players[fid]:
                P[n]["pulls"] += 1
        # what each player was there for: the Gloombombs and frontals cast
        # while they were alive, the base for a rate that isn't just how far
        # the pulls got
        for fid, t in bomb_times:
            for n in self.players[fid]:
                if self.alive(fid, n, t):
                    P[n]["bombs_alive"] += 1
        for fid, t in frontal_casts:
            for n in self.players[fid]:
                if self.alive(fid, n, t):
                    P[n]["frontals_alive"] += 1
        for h in hits:
            if h["before_wipe"]:
                k = h["src"]
                if k in ("Soul Sever", "Blighted Sever"):
                    k += " caught" if h["avoidable"] else " tank"
                P[h["player"]][k] += 1
                P[h["player"]]["avoidable"] += h["avoidable"]
        for s_ in sets_out:
            if s_["before_wipe"] and s_["how"] not in ("died to the hit", "died after the wipe"):
                c = P[s_["player"]]
                c["sets"] += 1
                c["owed"] += s_["owed"]
                c["got"] += s_["got"] or 0
                c[s_["how"]] += 1
        players = [
            {"name": n, "role": self.role(n), "cls": (roster.get(n) or {}).get("class", ""), **dict(c)}
            for n, c in P.items() if c["sets"] or c["avoidable"]
        ]
        players.sort(key=lambda r: (-r.get("avoidable", 0), r["name"]))
        return {"hits": hits, "sets": sets_out, "bombs": bombs, "players": players,
                "frontal_casts": len(frontal_casts)}

    # ---- the shield burn -------------------------------------------------

    def veil(self) -> dict:
        windows = []
        per_player: Counter = Counter()
        appear: Counter = Counter()
        by_pull: dict[str, dict] = defaultdict(dict)
        veil_ids = self.ids_named(S.VEIL)
        nf_ids = self.ids_named(S.NIGHTFALL)
        for fid in self.counted():
            buffs = self.stream("enemy_buffs", fid)
            casts = self.stream("enemy_casts", fid)
            done = self.stream("done", fid)
            starts = sorted({e["timestamp"] for e in buffs if e.get("abilityGameID") in veil_ids and e["type"] == "applybuff"})
            ends = sorted({e["timestamp"] for e in buffs if e.get("abilityGameID") in veil_ids and e["type"] == "removebuff"})
            resolved_at = [e["timestamp"] for e in casts if e.get("abilityGameID") in nf_ids and e["type"] == "cast"]
            for k, s in enumerate(starts):
                end = min((t for t in ends if t >= s), default=None)
                if end is None:
                    end = min(self.F[fid]["endTime"], s + 17_500)
                    finished = False
                else:
                    finished = True
                resolved = any(s <= t <= end + 1500 for t in resolved_at)
                cut = self.wipe[fid]
                cutoff = cut is not None and cut < end and not resolved
                into: Counter = Counter()
                absorbed = 0.0
                for e in done:
                    if not (s <= e["timestamp"] <= end) or e.get("type") != "damage":
                        continue
                    if self.name(e.get("targetID")) != S.USURPER:
                        continue
                    absorbed += e.get("absorbed") or 0
                    who = self.name(self.owner_of(e.get("sourceID")))
                    if who in self.roster():
                        into[who] += _amount(e)
                after_wipe = cut is not None and s > cut
                nf_deaths = sum(1 for d in self.deaths[fid] if d["ability"] == S.NIGHTFALL and s <= d["ts"] <= end + 3000)
                windows.append(
                    {
                        "pull": self.num[fid],
                        "n": k + 1,
                        "phase": self.phase_at(fid, s),
                        "t": round(self.rel(fid, s), 1),
                        "secs": round((end - s) / 1000, 1),
                        "broken": finished and not resolved,
                        "resolved": resolved,
                        "open": not finished,
                        "after_wipe": after_wipe,
                        "absorbed": round(absorbed),
                        "deaths": nf_deaths,
                        "alive": sum(1 for n in self.players[fid] if self.alive(fid, n, s)),
                        "top": [[n, round(v)] for n, v in into.most_common(3)],
                    }
                )
                if after_wipe:
                    continue
                for n, v in into.items():
                    # a healer's stray damage is not a share of the burn
                    if self.role_in(fid, n) == "Healer":
                        continue
                    per_player[n] += v
                    appear[n] += 1
                    by_pull[n][f"{self.num[fid]}.{k + 1}"] = round(v)
        rows = self._rank(per_player, lambda n, a: {"windows": appear[n], "per_window": round(a / appear[n]),
                                                    "by_window": by_pull[n]})
        return {"windows": windows, "players": rows}

    # ---- the Soulcoiler --------------------------------------------------

    def adds(self) -> dict:
        sc_ids = {i for i, a in self.actors.items() if a.get("name") == S.SOULCOILER}
        call_ids = self.ids_named(S.SPIRITCACKLE)
        shield_ids = self.ids_named(S.SPIRIT_SHIELD)
        adds = []
        pre: Counter = Counter()
        post: Counter = Counter()
        appear: Counter = Counter()
        for fid in self.counted():
            casts = self.stream("enemy_casts", fid)
            calls = sorted({e["timestamp"] for e in casts if e["type"] == "cast" and e.get("abilityGameID") in call_ids})
            buffs = [e for e in self.stream("enemy_buffs", fid) if e.get("abilityGameID") in shield_ids]
            done = [
                e
                for e in self.stream("done", fid)
                if e.get("type") == "damage" and e.get("targetID") in sc_ids
            ]
            end_fight = self.F[fid]["endTime"]
            prev_keys: set = set()
            for i, c in enumerate(calls):
                nxt = calls[i + 1] if i + 1 < len(calls) else end_fight
                up = next((e["timestamp"] for e in buffs if c <= e["timestamp"] < nxt and e["type"] == "applybuff"), None)
                down = next((e["timestamp"] for e in buffs if c <= e["timestamp"] < nxt and e["type"] == "removebuff"), None)
                hits = [e for e in done if c <= e["timestamp"] < nxt]
                if not hits:
                    continue
                # an earlier add can still be alive in this window; follow the
                # one this call made, which is the first one hit after it
                key = min(hits, key=lambda e: e["timestamp"])
                key = next(
                    (
                        (e["targetID"], e.get("targetInstance"))
                        for e in sorted(hits, key=lambda e: e["timestamp"])
                        if (e["targetID"], e.get("targetInstance")) not in prev_keys
                    ),
                    (key["targetID"], key.get("targetInstance")),
                )
                prev_keys.add(key)
                hits = [e for e in hits if (e["targetID"], e.get("targetInstance")) == key]
                # the add dies on its last hit; a still-healthy one at the end of
                # the window was not killed
                # resourceActor 2 means the hit points on the event are the add's
                dead = [e for e in hits if e.get("resourceActor") == 2 and e.get("hitPoints") == 0]
                lastb = min(dead, key=lambda e: e["timestamp"]) if dead else None
                killed = lastb is not None
                dmg_pre: Counter = Counter()
                dmg_post: Counter = Counter()
                for e in hits:
                    who = self.name(self.owner_of(e.get("sourceID")))
                    if who not in self.roster() or self.role_in(fid, who) == "Healer":
                        continue
                    (dmg_pre if down is None or e["timestamp"] < down else dmg_post)[who] += _amount(e)
                cut = self.wipe[fid]
                if not (cut is not None and c > cut):
                    for n in set(dmg_pre) | set(dmg_post):
                        appear[n] += 1
                    pre.update(dmg_pre)
                    post.update(dmg_post)
                adds.append(
                    {
                        "pull": self.num[fid],
                        "n": i + 1,
                        "phase": self.phase_at(fid, c),
                        "t": round(self.rel(fid, c), 1),
                        "shield_secs": round((down - up) / 1000, 1) if up and down else None,
                        "ttk": round((lastb["timestamp"] - c) / 1000, 1) if killed else None,
                        "after_strip": round((lastb["timestamp"] - down) / 1000, 1) if killed and down else None,
                        "killed": killed,
                        "after_wipe": cut is not None and c > cut,
                        "top": [[n, round(v)] for n, v in (dmg_pre + dmg_post).most_common(3)],
                    }
                )
        tot = pre + post
        rows = self._rank(tot, lambda n, a: {"pre": round(pre[n]), "post": round(post[n]), "adds": appear[n]})
        return {"adds": adds, "players": rows}

    # ---- the intermission ------------------------------------------------

    def intermission(self) -> dict:
        """Stage two into stage three: Zul'jan rises and the fragments walk.

        Zul'jan comes back on 1 HP and Ghastly Regeneration heals him 2% a
        second; the raid's damage is what holds him down. Every Fragment of
        Malacrass is either body-blocked (a Spirit Erasure hit on each living
        player) or reaches him (Reclaim Essence: 10% on Zul'jan and a smaller
        heal on Malacrass, logged as one heal on each). Whatever he has when
        the intermission ends is what stage three starts with.
        """
        reclaim_ids = self.ids_named(S.RECLAIM)
        regen_ids = self.ids_named(S.REGEN)
        erasure_ids = self.ids_named(S.INT_AURA)
        lust_ids = self.ids_of(*S.LUST)
        rows = []
        dmg: Counter = Counter()
        secs: Counter = Counter()
        appear: Counter = Counter()
        stacks_max: dict[str, int] = defaultdict(int)
        erasure_dmg: Counter = Counter()
        int_deaths: Counter = Counter()
        # name -> pull -> {damage, dps, stacks, erasure, died}, for the per-pull view
        per_pull: dict[str, dict] = defaultdict(dict)
        by_pull: dict[str, dict] = defaultdict(dict)
        for fid in self.counted():
            b = self.phase_bounds(fid)
            if "INT" not in b:
                continue
            s, e = b["INT"]
            wipe = self.wipe[fid]
            # a wipe that starts inside the intermission takes it with it: the
            # fragments walk in unopposed and the regen runs unchecked
            after_wipe = wipe is not None and wipe <= e
            done = self.stream("done", fid)

            # Zul'jan's health through the window, from the hit points on
            # damage events (resourceActor 2 = the target's). One point per
            # half-second; the regen tick lands on the handover itself, so the
            # stage-three start is read a second after it.
            trace: dict[int, float] = {}
            max_hp = 0
            for ev in done:
                t = ev["timestamp"]
                if not (s <= t <= e + 1500) or self.name(ev.get("targetID")) != S.SERPENT:
                    continue
                if ev.get("resourceActor") != 2 or not ev.get("maxHitPoints"):
                    continue
                max_hp = ev["maxHitPoints"]
                trace[int((t - s) // 500)] = round(100 * ev["hitPoints"] / ev["maxHitPoints"], 1)
            m_max = next((ev["maxHitPoints"] for ev in done if self.name(ev.get("targetID")) == S.USURPER
                          and ev.get("resourceActor") == 2 and ev.get("maxHitPoints") and ev["timestamp"] >= s), 0)
            z_end = self.boss_health_at(fid, S.SERPENT, e + 1500)
            m_end = self.boss_health_at(fid, S.USURPER, e + 1500)

            heals = self.stream("enemy_heals", fid)
            regen = sum(
                ev.get("amount") or 0
                for ev in heals
                if ev.get("abilityGameID") in regen_ids and self.name(ev.get("targetID")) == S.SERPENT
                and s <= ev["timestamp"] <= e + 500
            )
            # Reclaims keep landing after the handover if fragments are still
            # walking, so the window runs to the end of the pull.
            reclaims = []
            for ev in heals:
                if ev.get("abilityGameID") not in reclaim_ids or ev.get("type") != "heal":
                    continue
                if self.name(ev.get("targetID")) != S.SERPENT or ev["timestamp"] < s:
                    continue
                t = ev["timestamp"]
                malac = next(
                    (x.get("amount") or 0 for x in heals if x.get("abilityGameID") in reclaim_ids
                     and x["timestamp"] == t and self.name(x.get("targetID")) == S.USURPER),
                    0,
                )
                reclaims.append(
                    {
                        "t": round((t - s) / 1000, 1),
                        "healed": ev.get("amount") or 0,
                        "pct": round(100 * (ev.get("amount") or 0) / max_hp, 1) if max_hp else None,
                        "malacrass": malac,
                        "malacrass_pct": round(100 * malac / m_max, 1) if m_max else None,
                        "in_int": t <= e,
                        "after_wipe": wipe is not None and t > wipe,
                    }
                )

            # Body-blocked fragments: a Spirit Erasure hit on everyone alive.
            # Two can land in the same instant (forty hits on twenty players),
            # so count hits against the living rather than volleys.
            hits = [ev for ev in self.stream("taken", fid)
                    if ev.get("abilityGameID") in erasure_ids and ev.get("type") == "damage"
                    and s - 1000 <= ev["timestamp"] <= e + 1000 and self.is_player(ev.get("targetID"))]
            vol: dict[int, Counter] = defaultdict(Counter)
            for ev in hits:
                vol[int(ev["timestamp"] // 100)][ev["targetID"]] += 1
            blocks = []
            for k in sorted(vol):
                c = vol[k]
                if len(c) < S.GHOST_BLAST_MIN_TARGETS:
                    continue
                n = round(sum(c.values()) / len(c))
                t = k * 100
                blocks.extend([round((t - s) / 1000, 1)] * n)

            deb = [ev for ev in self.stream("debuffs", fid) if ev.get("abilityGameID") in erasure_ids
                   and s - 1000 <= ev["timestamp"] <= e + 1000]
            pull_max = 0
            p_stacks: Counter = Counter()
            for ev in deb:
                st = ev.get("stack") or 1
                pull_max = max(pull_max, st)
                if not after_wipe and (wipe is None or ev["timestamp"] <= wipe):
                    n = self.name(ev.get("targetID"))
                    stacks_max[n] = max(stacks_max[n], st)
                    p_stacks[n] = max(p_stacks[n], st)

            into: Counter = Counter()
            for ev in done:
                if ev.get("type") != "damage" or not (s <= ev["timestamp"] <= e):
                    continue
                if self.name(ev.get("targetID")) != S.SERPENT:
                    continue
                into[self.name(self.owner_of(ev.get("sourceID")))] += _amount(ev)
            raid_dmg = sum(v for n, v in into.items() if n in self.roster())

            lust = None
            for ev in self.stream("player_casts", fid):
                if ev.get("type") == "cast" and ev.get("abilityGameID") in lust_ids:
                    off = round((ev["timestamp"] - s) / 1000, 1)
                    if lust is None or abs(off) < abs(lust):
                        lust = off

            died = [d for d in self.deaths[fid] if s <= d["ts"] <= e]
            int_secs = (e - s) / 1000
            if not after_wipe:
                p_erasure: Counter = Counter()
                p_died: Counter = Counter()
                for ev in hits:
                    if wipe is None or ev["timestamp"] <= wipe:
                        p_erasure[self.name(ev["targetID"])] += _amount(ev)
                for d in died:
                    if wipe is None or d["ts"] <= wipe:
                        p_died[d["player"]] += 1
                erasure_dmg.update(p_erasure)
                int_deaths.update(p_died)
                for n in self.players[fid]:
                    dealer = self.role_in(fid, n) != "Healer"
                    v = into.get(n, 0) if dealer else 0
                    alive_s = self.alive_ms(fid, n, s, e) / 1000
                    if dealer and v:
                        dmg[n] += v
                        secs[n] += alive_s
                        appear[n] += 1
                        by_pull[n][str(self.num[fid])] = round(v)
                    per_pull[n][str(self.num[fid])] = {
                        "damage": round(v) if dealer else None,
                        "dps": round(v / alive_s) if dealer and alive_s else None,
                        "alive": round(alive_s, 1),
                        "stacks": p_stacks.get(n, 0),
                        "erasure": round(p_erasure.get(n, 0)),
                        "died": p_died.get(n, 0),
                    }

            missed = [r for r in reclaims if not r["after_wipe"]]
            rows.append(
                {
                    "pull": self.num[fid],
                    "start": round(self.rel(fid, s), 1),
                    "secs": round(int_secs, 1),
                    "alive": sum(1 for n in self.players[fid] if self.alive(fid, n, s)),
                    "after_wipe": after_wipe,
                    "wipe": round((wipe - s) / 1000, 1) if wipe is not None else None,
                    "z_end": round(z_end, 1) if z_end is not None else None,
                    "m_end": round(m_end, 1) if m_end is not None else None,
                    "max_hp": max_hp,
                    "trace": [[k / 2, v] for k, v in sorted(trace.items())],
                    "regen": round(regen),
                    "regen_pct": round(100 * regen / max_hp, 1) if max_hp else None,
                    "damage": round(raid_dmg),
                    "damage_pct": round(100 * raid_dmg / max_hp, 1) if max_hp else None,
                    "dps": round(raid_dmg / int_secs) if int_secs else 0,
                    "blocked": len(blocks),
                    "blocks": blocks,
                    "reclaims": reclaims,
                    "missed": len(missed),
                    "missed_pct": round(sum(r["pct"] or 0 for r in missed), 1),
                    "erasure_max": pull_max,
                    "lust": lust,
                    "deaths": [[round((d["ts"] - s) / 1000, 1), d["player"], d["ability"]] for d in died],
                    "top": [[n, round(v)] for n, v in into.most_common(3) if n in self.roster()],
                }
            )
        names = set(dmg) | set(stacks_max) | set(int_deaths) | set(per_pull)
        players = []
        grand = sum(dmg.values()) or 1
        for n in names:
            if n not in self.roster():
                continue
            players.append(
                {
                    "name": n,
                    "damage": round(dmg[n]),
                    "share": round(100 * dmg[n] / grand, 1),
                    "dps": round(dmg[n] / secs[n]) if secs[n] else None,
                    "ints": appear[n],
                    # per intermission they were alive and dealing damage in
                    # (a healer's intermissions, or a swap's healing ones, don't count)
                    "avg": round(dmg[n] / appear[n]) if appear[n] else None,
                    "stacks": stacks_max.get(n, 0),
                    "erasure": round(erasure_dmg[n]),
                    "deaths": int_deaths[n],
                    "by_pull": by_pull[n],
                    "pulls": per_pull[n],
                }
            )
        players.sort(key=lambda r: (-r["damage"], r["name"]))

        # Best theoretical: every damage dealer's best intermission stacked into
        # one, with no fragment getting through. Regen is a fixed 2% a second,
        # so Zul'jan would go into stage three on regen minus that damage.
        clean = [r for r in rows if not r["after_wipe"]]
        best = None
        if clean:
            picks = []
            for p in players:
                c = [(v["damage"], k, v["dps"]) for k, v in p["pulls"].items() if v.get("damage")]
                if c:
                    dmg_, pull, dps = max(c)
                    picks.append({"name": p["name"], "pull": int(pull), "damage": dmg_, "dps": dps})
            picks.sort(key=lambda x: -x["damage"])
            total = sum(x["damage"] for x in picks)
            hp = statistics.median(r["max_hp"] for r in clean)
            regen = statistics.median(r["regen_pct"] for r in clean)
            for x in picks:
                x["share"] = round(100 * x["damage"] / total, 1) if total else 0
            top = max(clean, key=lambda r: r["damage"])
            best = {
                "players": picks,
                "damage": total,
                "damage_pct": round(100 * total / hp, 1),
                "regen_pct": regen,
                "z_end": round(max(0.0, regen - 100 * total / hp), 1),
                "best_real_pull": top["pull"],
                "best_real_damage_pct": top["damage_pct"],
                "best_real_z_end": top["z_end"],
            }
        return {"rows": rows, "players": players, "best": best}

    # ---- what ended each pull -------------------------------------------

    def _death_causes(self, fid: int) -> list[dict]:
        """The pull's deaths with a mechanic each, log echoes dropped.

        A death with no killing ability is somebody off the platform; what put
        them there is read the heroic `edge()` way: the handover knockback band,
        then Dreadmarch by cast or by ghost catch, else a plain fall.
        """
        deb = sorted(self.stream("debuffs", fid), key=lambda e: e["timestamp"])
        sources = self.march_sources(fid)
        bounds = self.phase_bounds(fid)
        int_start = bounds["INT"][0] if "INT" in bounds else None
        lo, hi = self.KNOCKBACK_BAND
        ids = {self.name(e.get("targetID")): e["targetID"] for e in self.stream("deaths", fid) if e.get("targetID")}
        out = []
        for d in self.deaths[fid]:
            # the same death logged twice: they never came back in between
            if out and not self.alive(fid, d["player"], d["ts"] - 200) and any(
                o["player"] == d["player"] for o in out
            ):
                continue
            ab = d["ability"]
            if ab:
                cause, group = ab, S.DEATH_GROUPS.get(ab, ab)
            else:
                ctl = self._control_at(deb, ids.get(d["player"]), d["ts"], sources)
                off = (d["ts"] - int_start) / 1000 if int_start else None
                if off is not None and lo <= off <= hi:
                    cause = S.FALL_KNOCKBACK
                elif f"{S.DREADMARCH}:touch" in ctl:
                    cause = S.FALL_CAUGHT
                elif f"{S.DREADMARCH}:cast" in ctl or f"{S.DREADMARCH}:unknown" in ctl:
                    cause = S.FALL_MARCH
                else:
                    cause = S.FALL_OTHER
                group = cause
            out.append({**d, "cause": cause, "group": group})
        return out

    def _raid_down(self, fid: int, ts: float, pre: list[dict]) -> tuple[int, int]:
        """(dead, battle-res charges ready) at ts. Dead is the deaths before ts
        less the players brought back (a battle res or Reincarnation), so a
        rezzed player who dies again is one dead, not two. Charges: one at the
        pull and one more every 90/N minutes (4.5 for twenty), less each res
        cast; Reincarnation is the shaman's own and costs none."""
        st = self.F[fid]["startTime"]
        every = 90 * 60_000 / max(1, len(self.players[fid]))
        used = back = 0
        for e in self.stream("player_casts", fid):
            if e["type"] != "cast" or e["timestamp"] >= ts:
                continue
            if e.get("abilityGameID") in S.BREZ:
                used += 1
                back += 1
            elif e.get("abilityGameID") in S.SELF_RES:
                back += 1
        return max(0, len(pre) - back), max(0, 1 + int((ts - st) / every) - used)

    def _fears(self, fid: int) -> list[tuple[float, int]]:
        """Raid-wide Wail of Terror fears: (time, players feared) for each burst
        of the debuff on FEAR_MIN_PLAYERS or more within a second. The cast
        finishing is not the fear (it finishes on most casts); the debuff
        landing on the raid is."""
        ids = self.ids_named(S.WAIL)
        apps = sorted(e["timestamp"] for e in self.stream("debuffs", fid)
                      if e.get("abilityGameID") in ids and e["type"] == "applydebuff")
        bursts: list[list] = []
        for t in apps:
            if bursts and t - bursts[-1][0] <= 1000:
                bursts[-1][1] += 1
            else:
                bursts.append([t, 1])
        return [(t, n) for t, n in bursts if n >= S.FEAR_MIN_PLAYERS]

    def _bled(self, fid: int, ts: float, deaths: list[dict]) -> bool:
        """The raid had bled out by ts: BLED_OUT_DEAD dead, or
        BLED_OUT_DEAD_NO_BREZ with no battle res ready."""
        down, ready = self._raid_down(fid, ts, [d for d in deaths if d["ts"] < ts])
        return down >= S.BLED_OUT_DEAD or (down >= S.BLED_OUT_DEAD_NO_BREZ and ready == 0)

    def _dead_at(self, fid: int, name: str, ts: float, deaths: list[dict]) -> bool:
        """Dead at ts: died before it, and no res landed on them since."""
        died = [d["ts"] for d in deaths if d["player"] == name and d["ts"] < ts]
        if not died:
            return False
        for e in self.stream("player_casts", fid):
            if e["type"] != "cast" or not (died[-1] < e["timestamp"] < ts):
                continue
            gid = e.get("abilityGameID")
            if (gid in S.BREZ and self.name(e.get("targetID")) == name) or (
                gid in S.SELF_RES and self.name(e["sourceID"]) == name
            ):
                return False
        return True

    def _called_for(self, fid: int, call: float, deaths: list[dict], ex: list[dict], gw: list[dict]) -> str | None:
        """Why a reset was called: the last thing that killed people before the
        call. That is the last run of deaths (each within SAME_EVENT_MS of the
        last one before the call): a purple explosion or a missed Guillotine in
        it names it, a Guillotine that only killed its soakers is "Guillotine
        soakers died" (29 Nov pull 3: the raid called it after two soakers died
        at 133s), else its commonest mechanic; a plain fall loses ties."""
        before = [d for d in deaths if d["ts"] < call]
        if not before:
            return None
        # with every tank dead the boss turns on the raid; that is the call
        # whatever died last (29 Nov pull 19: both tanks, no battle res, then
        # a DPS to melee)
        # a Wail of Terror that got through in the half-minute before is the
        # call, however many were dead: it is what the raid reacted to (29 Nov
        # pull 21: four dead with no battle res, then the fear, then the call)
        for t, _ in self._fears(fid):
            if call - S.FEAR_WINDOW_MS <= t <= call:
                return "Wail of Terror got through"
        tanks = [n for n in self.players[fid] if self.role_in(fid, n) == "Tank"]
        if tanks and all(self._dead_at(fid, n, call, before) for n in tanks):
            return "Both tanks dead"
        last = before[-1]["ts"]
        run = [d for d in before if last - d["ts"] <= S.SAME_EVENT_MS]
        lo, hi = self.rel(fid, run[0]["ts"]), self.rel(fid, last)
        num = self.num[fid]
        if any(e["pull"] == num and lo - 1.5 <= e["t"] <= hi + 0.5 for e in ex):
            return "Purple orb explosion"
        for g in gw:
            if g["pull"] == num and lo - 1.0 <= g["t"] <= hi + 0.5:
                if g["missed"]:
                    return "Guillotine missed"
                if g["deaths"] or any(d["player"] in g["soakers"] for d in run):
                    return "Guillotine soakers died"
        groups = Counter(d["group"] for d in run)
        return max(groups, key=lambda g: (groups[g], g != S.FALL_OTHER))

    def wipes(self) -> dict:
        """One cause per wipe, and every death before it by mechanic.

        The cause is what kills the opening of the wipe (its first
        `WIPE_OPEN_MS`). A purple explosion or a missed Guillotine from just
        before the wipe's start to the end of that opening names it outright
        when it does the killing; a shield not
        broken shows as Eternal Nightfall deaths. A wipe that opens with
        unexplained falls is the raid jumping to reset, and what had already
        gone wrong is listed beside it.
        """
        ex = self.orbs()["explosions"]
        gw = self.guillotine()["windows"]
        rows, before = [], []
        for fid in self.counted():
            w = self.wipe[fid]
            deaths = self._death_causes(fid)
            pre = [d for d in deaths if w is None or d["ts"] < w]
            for d in pre:
                before.append(
                    {
                        "pull": self.num[fid],
                        "t": round(self.rel(fid, d["ts"]), 1),
                        "phase": self.phase_at(fid, d["ts"]),
                        "player": d["player"],
                        "cause": d["cause"],
                        "group": d["group"],
                    }
                )
            if w is None:
                continue
            wt = self.rel(fid, w)
            opening = [d for d in deaths if w <= d["ts"] <= w + S.WIPE_OPEN_MS]
            groups = Counter(d["group"] for d in opening)
            near = lambda t: -S.WIPE_LEAD_MS / 1000 <= t - wt <= S.WIPE_OPEN_MS / 1000
            boom = [e for e in ex if e["pull"] == self.num[fid] and near(e["t"])]
            # an axe out of position is a miss too: its zone (Death's Embrace)
            # lands where the raid can't run from it (29 Nov pull 15: a Grim
            # in the middle, the zone hit 14 and killed 3)
            miss = [g for g in gw if g["pull"] == self.num[fid] and (g["missed"] or g["misplaced"]) and near(g["t"])]
            cands = []
            if boom:
                b0 = boom[0]
                if b0["how"] == "left":
                    # say which purple when the replay has just one
                    one = b0["contacts"][0] if len(b0["contacts"]) == 1 else None
                    detail = "left at a Deluge" + (
                        "" if one is None else
                        f": a purple from the Deluge {one['age']:.0f}s before that nobody picked up" if one.get("unpicked")
                        else f": {one['who']}'s purple, put down {one['age']:.0f}s before")
                else:
                    detail = "touched another orb"
                cands.append(("Purple orb explosion", "Orbs and venom", detail))
            if miss:
                m0 = miss[0]
                cands.append(("Guillotine missed", "Guillotine",
                              f"{'Grim ' if m0['kind'] != 'Guillotine' else ''}Guillotine {m0['n']}, "
                              f"{len(m0['soakers'])} under it"
                              + (f", out of position ({m0['off']:.0f} yd off its spot)"
                                 if m0["misplaced"] and m0.get("off") is not None else "")))
            if groups.get("Shield not broken", 0) >= 3:
                cands.append(("Shield not broken", "Shield not broken", "Eternal Nightfall finished"))
            # it has to be what did most of the killing, not one more death
            # in a raid that had already jumped
            most = max(groups.values(), default=0)
            cands = [c for c in cands if groups.get(c[1], 0) and groups[c[1]] >= most]
            # the raid says it called a reset the log can't see (the raid
            # killed by something set off on purpose): the call is the wipe
            called_for = None
            told = ((self.plan or {}).get("called_resets") or {}).get(str(self.num[fid]))
            # a plan entry is a note, or {"for": what it was called for, "note": ...}
            told_for = told.get("for") if isinstance(told, dict) else None
            if isinstance(told, dict):
                told = told.get("note") or told_for or True
            jumped = opening and groups.get(S.FALL_OTHER, 0) >= S.RESET_FALL_SHARE * len(opening)
            if cands and not told:
                cause, _, detail = max(cands, key=lambda c: groups[c[1]])
            elif told or jumped:
                cause = "Called reset"
                # the call is the first jump; whatever died before it is why
                call = w if told else next(d["ts"] for d in opening if d["group"] == S.FALL_OTHER)
                called = [d for d in deaths if d["ts"] < call]
                called_for = told_for or self._called_for(fid, call, deaths, ex, gw)
                gone = Counter(d["group"] for d in called)
                down_c, ready = self._raid_down(fid, call, called)
                detail = f"{down_c} dead at the call" + (", no battle res" if ready == 0 else "") + (
                    "; deaths before it: " + ", ".join(f"{n} to {g}" for g, n in gone.most_common(3))
                    if gone else ""
                ) + (f" ({told})" if isinstance(told, str) else "")
            else:
                # a plain fall loses a tie to anything that explains a death
                top = max(groups, key=lambda g: (groups[g], g != S.FALL_OTHER)) if groups else "unknown"
                cause, detail = top, ", ".join(f"{n}× {g}" for g, n in groups.most_common(3))
                if top == "Guillotine":
                    cause = "Guillotine soakers died"
            # a Wail of Terror that got through (a fear on the raid) is a wipe:
            # over 19-29 Nov no pull lived 21s past one. Unless the raid had
            # already bled out before it landed, or the plan says otherwise.
            fear = next(((t, n) for t, n in self._fears(fid)
                         if w - S.FEAR_WINDOW_MS <= t <= w + S.WIPE_LEAD_MS), None)
            # (a called reset gets it as what it was called for, in _called_for)
            if fear and cause != "Called reset" and not self._bled(fid, fear[0], deaths):
                when = (f"{(w - fear[0]) / 1000:.0f}s before the wipe" if fear[0] < w
                        else f"{(fear[0] - w) / 1000:.0f}s into it")
                detail = f"{fear[1]} feared at {self.rel(fid, fear[0]):.0f}s, {when}; then {cause}"
                cause = "Wail of Terror got through"
            # with this many already dead the pull was lost whatever finished
            # it (29 Nov pull 7: nine dead when a purple went off seconds
            # before the shield would have), and so with fewer when no battle
            # res was ready to bring one back; a reset the raid called stays one
            down, charges = self._raid_down(fid, w, pre)
            if cause not in ("Called reset", "Wail of Terror got through") and (
                down >= S.BLED_OUT_DEAD or (down >= S.BLED_OUT_DEAD_NO_BREZ and charges == 0)
            ):
                gone = Counter(d["group"] for d in pre)
                detail = (f"{down} dead at the wipe"
                          + (", no battle res" if charges == 0 else f", {charges} battle res ready")
                          + "; deaths before it: " + ", ".join(f"{n} to {g}" for g, n in gone.most_common(3))
                          + f"; then {cause}")
                cause = "Bled out"
            rows.append(
                {
                    "pull": self.num[fid],
                    "phase": self.phase_at(fid, w),
                    "t": round(wt, 1),
                    "cause": cause,
                    "detail": detail,
                    "dead_before": len(pre),
                    "down": down,
                    "called_for": called_for,
                    "brez": charges,
                    "opening": dict(groups),
                    "first": next((d["player"] for d in deaths if d["ts"] == w), None),
                }
            )
        return {"wipes": rows, "before": before}

    # ---- stage three -------------------------------------------------------

    def stage_three(self, w: dict, orbs: dict, guillotine: dict, veil: dict, adds: dict) -> dict:
        """Stage three, pull by pull: both bosses' health through it (Soulbound:
        they die together or the other enrages), what happened on the way, and
        the deaths in it before the wipe. A pull counts only if stage three
        started before its wipe (2 Dec pull 20 was called at 307s and logged
        a stage three at 333s)."""
        cause = {r["pull"]: r for r in w["wipes"]}
        rows = []
        for fid in self.counted():
            b = self.phase_bounds(fid)
            if "P3" not in b:
                continue
            s, e = b["P3"]
            wipe = self.wipe[fid]
            if wipe is not None and wipe <= s:
                continue
            n = self.num[fid]
            x = self.F[fid]
            end = wipe if wipe is not None else x["endTime"]
            t0 = self.rel(fid, s)
            # both bosses' health, one point a second, from the hit points on
            # the raid's hits on them (carried forward between hits); the
            # handover's last regen tick lands on the start, so read 1.5s in
            z = m = None
            pts: dict[int, list] = {}
            for ev in self.stream("done", fid):
                ts = ev["timestamp"]
                if ts < s or ts > x["endTime"]:
                    continue
                if ev.get("resourceActor") != 2 or not ev.get("maxHitPoints"):
                    continue
                who = self.name(ev.get("targetID"))
                if who not in (S.SERPENT, S.USURPER):
                    continue
                v = round(100 * ev["hitPoints"] / ev["maxHitPoints"], 1)
                if who == S.SERPENT:
                    z = v
                else:
                    m = v
                pts[int((ts - s) // 1000)] = [z, m]
            trace = [[k, *v] for k, v in sorted(pts.items())]
            at = lambda ts: (self.boss_health_at(fid, S.SERPENT, ts), self.boss_health_at(fid, S.USURPER, ts))
            z0, m0 = at(s + 1500)
            z1, m1 = at(end)
            rel3 = lambda t: round(t - t0, 1)
            deaths = [
                {"t": rel3(self.rel(fid, d["ts"])), "player": d["player"], "ability": d["ability"] or "no killing blow",
                 "wipe_start": d["ts"] == wipe}
                for d in self.deaths[fid]
                if s <= d["ts"] <= end
            ]
            severs = []
            for sv in orbs["severs"]:
                if sv["pull"] != n or sv["phase"] != "P3":
                    continue
                ts = s + (sv["t"] - t0) * 1000
                rup = [d["player"] for d in self.deaths[fid]
                       if d["ability"] == S.RUPTURE and ts <= d["ts"] <= ts + S.P3_RUPTURE_DEATH_MS and d["ts"] < end]
                severs.append({"t": rel3(sv["t"]), "stacks": sv["stacks"], "rupture_deaths": rup})
            ex = [{"t": rel3(e["t"]), "how": e["how"], "named": e["named"]}
                  for e in orbs["explosions"] if e["pull"] == n and e["phase"] == "P3" and e["before_wipe"]]
            grims = [{"t": rel3(g["t"]), "n": g["n"], "missed": g["missed"], "soakers": len(g["soakers"]),
                      "misplaced": g["misplaced"]}
                     for g in guillotine["windows"] if g["pull"] == n and g["kind"] != "Guillotine" and not g["after_wipe"]]
            shields = [{"t": rel3(v["t"]), "n": v["n"], "broken": v["broken"], "resolved": v["resolved"], "secs": v["secs"]}
                       for v in veil["windows"] if v["pull"] == n and v["phase"] == "P3" and not v["after_wipe"]]
            coilers = [{"t": rel3(a["t"]), "killed": a["killed"], "ttk": a.get("ttk")}
                       for a in adds["adds"] if a["pull"] == n and a["phase"] == "P3" and not a["after_wipe"]]
            c = cause.get(n) or {}
            rows.append(
                {
                    "pull": n,
                    "start": round(t0, 1),
                    "secs": round((end - s) / 1000, 1),
                    "kill": bool(x["kill"]),
                    "z_start": round(z0, 1) if z0 is not None else None,
                    "m_start": round(m0, 1) if m0 is not None else None,
                    "z_end": round(z1, 1) if z1 is not None else None,
                    "m_end": round(m1, 1) if m1 is not None else None,
                    "cause": (f"{c['called_for']} → called reset" if c.get("called_for") else c.get("cause")),
                    "detail": c.get("detail"),
                    "trace": trace,
                    "deaths": deaths,
                    "severs": severs,
                    "explosions": ex,
                    "grims": grims,
                    "shields": shields,
                    "coilers": coilers,
                }
            )
        # deaths in stage three before the wipe, by mechanic, with the orbs
        # split by ability: that is most of them
        before = [
            dict(x, mechanic=(f"{x['group']}: {x['cause']}" if x["group"] == "Orbs and venom" and x["cause"] else x["group"]))
            for x in w["before"] if x["phase"] == "P3"
        ]
        return {"pulls": rows, "before": before}

    def build(self) -> dict:
        w = self.wipes()
        pulls = self.pulls()
        by = {r["pull"]: (f"{r['called_for']} → called reset" if r.get("called_for") else r["cause"])
              for r in w["wipes"]}
        for p in pulls:
            if p["pull"] in by:
                p["wipe_by"] = by[p["pull"]]
        d = {
            "wipes": w,
            "swaps": self.swaps(),
            "pulls": pulls,
            "axes": self.axes(),
            "orbs": self.orbs(),
            "guillotine": self.guillotine(),
            "axe_deaths": self.axe_deaths(),
            "pool": self.pool(),
            "frontals": self.frontals(),
            "veil": self.veil(),
            "adds": self.adds(),
            "intermission": self.intermission(),
            "souls": self.souls(),
        }
        d["stage_three"] = self.stage_three(w, d["orbs"], d["guillotine"], d["veil"], d["adds"])
        return d
