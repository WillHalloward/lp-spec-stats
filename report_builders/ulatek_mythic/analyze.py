"""The Mythic numbers: eggs, waves, Coils soaks, Wretch bubbles, the heart
burn, the shells, the Wretches and the rest, per pull and per player.

Subclasses the heroic `Analysis` for its fetcher, roster, heart windows and
downs, and shares its cache under `ulatek/cache/`. Everything Mythic is read
off the fixed stage-one clock in `spells.py` (the script runs to the tenth of
a second every pull) and off what lands on a player at a given instant.
"""

from __future__ import annotations

import math
import statistics
from bisect import bisect_right
from collections import Counter, defaultdict
from functools import cached_property

from report_builders.after_death import shows_alive
from report_builders.ulatek.analyze import Analysis as Heroic

from . import spells as S


class Analysis(Heroic):
    def __init__(self, code: str, difficulty: int = 5, plan: dict | None = None) -> None:
        super().__init__(code, None, difficulty)
        self.plan = plan or {}
        self.group = {p: int(g) for g, ps in self.plan.get("groups", {}).items() for p in ps}
        self.flex = set(self.plan.get("flex", []))
        # second Coils: "groups" (1/3 far, 2/4 near, the 9 Dec plan) or "carriers"
        # (like the first Coils: carriers slam 3, everyone else slam 4)
        self.coils2_mode = "carriers" if self.plan.get("coils2") == "carriers" else "groups"
        npc = lambda n: {a["id"] for a in self.actors.values() if a["type"] != "Player" and a["name"] == n}
        self.spawn_ids, self.wretch_ids = npc(S.SPAWN), npc(S.WRETCH)
        self.viper_ids, self.rawling_ids = npc(S.VIPER), npc(S.RAWLING)

    # ---- night-wide fetches, one query across every pull ----

    def all(self, key, data_type, *, hostility="Friendlies", ability=None, target=None, resources=False):
        def build():
            q = """query($c:String!,$f:[Int]!,$st:Float!,$ab:Float,$tid:Int,$h:HostilityType,$res:Boolean!){
              reportData{report(code:$c){events(fightIDs:$f,dataType:%s,startTime:$st,endTime:1e13,limit:10000,
                abilityID:$ab,targetID:$tid,hostilityType:$h,includeResources:$res){data nextPageTimestamp}}}}""" % data_type
            out, st = [], 0.0
            while True:
                r = self.f._q(q, {"c": self.code, "f": self.ids, "st": st, "ab": ability, "tid": target,
                                  "h": hostility, "res": resources})["reportData"]["report"]["events"]
                out += r["data"]
                if not r.get("nextPageTimestamp"):
                    return [e for e in out if e.get("fight") in self.fight]
                st = r["nextPageTimestamp"]

        return self.f.cached(f"my_{key}", build)

    def t(self, e) -> float:
        return self.rel(e["fight"], e["timestamp"])

    # ---- pulls ----

    @cached_property
    def down_at(self) -> dict[tuple[int, str], float]:
        """(fight, player) -> seconds of their first time down."""
        out = {}
        for fid in self.ids:
            for d in self.downs(fid):
                out.setdefault((fid, d["player"]), self.rel(fid, d["t"]))
        return out

    @cached_property
    def dead_spans(self) -> dict[tuple[int, str], list[tuple[float, float]]]:
        """(fight, player) -> [(down, back)]. A battle rez shows up as the player
        casting again; with no cast after going down they stay down. A priest in
        Spirit of Redemption is down but still heals, so for them only a cast
        after the Spirit ran out counts."""
        casts = defaultdict(list)
        for e in self.all("pcasts", "Casts"):
            p = self.player_of(e.get("sourceID"))
            if p and e.get("sourceID") == self.players[p]["id"] and shows_alive(e):
                casts[(e["fight"], p)].append(self.t(e))
        out = defaultdict(list)
        for fid in self.ids:
            for d in self.downs(fid):
                sec = self.rel(fid, d["t"])
                gone = (sec if not d["spirit"] else self.dur(fid) if d["until"] is None else self.rel(fid, d["until"]))
                c = sorted(casts.get((fid, d["player"]), []))
                i = bisect_right(c, gone + 1.0)
                L = out[(fid, d["player"])]
                if L and L[-1][1] > sec:  # rezzed and down again without a cast between
                    L[-1] = (L[-1][0], sec)
                L.append((sec, c[i] if i < len(c) else 1e9))
        return out

    def alive(self, fid, p, sec) -> bool:
        """In the pull (not sat out) and not dead at `sec`."""
        return self.in_pull(fid, p) and not any(a <= sec < b for a, b in self.dead_spans.get((fid, p), []))

    def n_alive(self, fid, sec) -> int:
        return sum(self.alive(fid, p, sec) for p in self.players)

    @cached_property
    def viper_spans(self) -> dict[int, list[tuple[float, float]]]:
        """Fight -> [(up, down)] for every Viper, stage one or two: up when first
        seen (the first hit on it or by it, up to ~6s after it hatched), down
        at its death, else VIPER_GONE after it was last seen. The log has a
        death for only a few Vipers (4 of 123 on 13 Dec), so last-seen is the
        usual end: a Viper still alive keeps hitting and being hit."""
        name = lambda i: self.actors.get(i, {}).get("name")
        seen = {}
        def note(k, t):
            a_, b_ = seen.get(k, (1e9, -1e9))
            seen[k] = (min(a_, t), max(b_, t))
        for tid in self.viper_ids:
            for e in self.all(f"viperres_{tid}", "DamageDone", target=tid, resources=True):
                note((e["fight"], tid, e.get("targetInstance", 0)), self.t(e))
        for e in self.all("melee", "DamageTaken", ability=1):
            if e.get("sourceID") in self.viper_ids:
                note((e["fight"], e["sourceID"], e.get("sourceInstance", 0)), self.t(e))
        dead = {}
        for e in self.all("enemy_deaths", "Deaths", hostility="Enemies"):
            if name(e.get("targetID")) == S.VIPER:
                dead[(e["fight"], e["targetID"], e.get("targetInstance", 0))] = self.t(e)
        out = defaultdict(list)
        for k, (up, last) in seen.items():
            out[k[0]].append((up, dead.get(k, min(last + S.VIPER_GONE, self.dur(k[0])))))
        return {f: sorted(v) for f, v in out.items()}

    @cached_property
    def two_vipers(self) -> dict[int, float | None]:
        """Fight -> the moment a second Viper was up while another was still alive.
        One Viper can be burned down; two are the wipe (the raid's own call)."""
        out = {}
        for fid in self.ids:
            sp = self.viper_spans.get(fid, [])
            out[fid] = next((up for i, (up, _) in enumerate(sp)
                             if any(a < up < b for a, b in sp[:i])), None)
        return out

    @cached_property
    def wipe_kind(self) -> dict[int, str | None]:
        return {fid: None if self.wipe[fid] is None else
                "vipers" if self.two_vipers[fid] is not None and self.wipe[fid] == self.two_vipers[fid] else "deaths"
                for fid in self.ids}

    @cached_property
    def wipe(self) -> dict[int, float | None]:
        """When the pull was lost: the first death of a run of CASCADE_N deaths
        in CASCADE_S that the raid never recovers from, or the moment two Vipers
        are up at once, whichever is earlier."""
        out = {}
        for fid in self.ids:
            ts = [self.rel(fid, d["t"]) for d in self.downs(fid)]
            end = self.dur(fid)

            def never_recovers(i):
                rest = ts[i:] + [end]
                return all(b - a <= S.RECOVER_S for a, b in zip(rest, rest[1:]))

            out[fid] = next((t for i, t in enumerate(ts)
                             if bisect_right(ts, t + S.CASCADE_S) - i >= S.CASCADE_N and never_recovers(i)), None)
            v2 = self.two_vipers[fid]
            if v2 is not None and (out[fid] is None or v2 < out[fid]):
                out[fid] = v2
            if self.fight[fid].get("kill"):
                out[fid] = None
        return out

    def cut(self, fid) -> float:
        w = self.wipe[fid]
        return w if w is not None else self.dur(fid)

    def dur(self, fid) -> float:
        f = self.fight[fid]
        return (f["endTime"] - f["startTime"]) / 1000

    @cached_property
    def side(self) -> dict[int, str]:
        """Where she relocated at 77s: 'R' (+x, Submerge logged) or 'L'."""
        return {fid: "R" if any(e.get("abilityGameID") == S.SUBMERGE for e in self.enemy_casts(fid)) else "L"
                for fid in self.ids}

    def stage_two(self, fid) -> float | None:
        ts = [self.rel(fid, e["timestamp"]) for e in self.enemy_casts(fid) if e.get("abilityGameID") == S.HATCHING_DOOM]
        return min(ts) if ts else None

    def boss_hp(self, fid, a, b) -> float | None:
        """Boss health % (shared pool) at the last hit landed between a and b seconds."""
        if self.dur(fid) < a:
            return None
        f0 = self.fight[fid]["startTime"]
        tid = min(self.boss_ids)
        ev = self.f.events(f"hp_{fid}_{a}_{b}", fid, "DamageDone", start=f0 + a * 1000, end=f0 + b * 1000,
                           hostility="Friendlies", resources=True, target_id=tid)
        v = [e for e in ev if e.get("resourceActor") == 2 and e.get("maxHitPoints")]
        return round(100 * v[-1]["hitPoints"] / v[-1]["maxHitPoints"], 1) if v else None

    @cached_property
    def slam_times(self) -> dict[int, dict[int, float]]:
        """fight -> {slam number: seconds}, from the Spectral Coil casts.
        The clock drifts by up to 0.7s pull to pull (40.3-41.0, 43.3-43.9)."""
        out = {}
        for fid in self.ids:
            ts = sorted(self.rel(fid, e["timestamp"]) for e in self.enemy_casts(fid)
                        if e.get("abilityGameID") == S.COIL_SLAM and e.get("type") == "cast")
            first = [t for t in ts if t < 100][:2]
            second = [t for t in ts if 100 <= t <= S.STAGE_ONE_END][:2]
            out[fid] = {k: t for k, t in zip((1, 2), first)} | {k: t for k, t in zip((3, 4), second)}
        return out

    # ---- carried eggs ----

    @cached_property
    def _shell(self):
        return self.all("shell", "Debuffs", ability=S.NOXIOUS_SHELL)

    def _at(self, evs, fid, p, sec, tol=S.FATE_TOL, kinds=None):
        return any(e["fight"] == fid and self.player_of(e.get("targetID")) == p and abs(self.t(e) - sec) <= tol
                   and (kinds is None or e.get("type") in kinds) for e in evs)

    @cached_property
    def _carries_raw(self) -> list[dict]:
        """Every egg carried, and how it ended, before the Vipers are matched."""
        constr = self.all("constrictor", "Debuffs", ability=S.SOUL_CONSTRICTOR)
        coils = self.all("coils", "DamageTaken", ability=S.COILS_DMG, resources=True)
        splash = self.all("splash", "Debuffs", ability=S.NOXIOUS_SPLASH)
        waves = [e for e in self.all("waves", "DamageTaken", ability=S.CAUSTIC_WAVES) if not e.get("tick")]
        pool = self.all("pool", "Debuffs", ability=S.DEADLY_VENOM) + self.all("pooldmg", "DamageTaken", ability=S.DEADLY_VENOM)
        putrid = self.all("putrid", "Debuffs", ability=S.PUTRID_MEMBRANE)
        idx = defaultdict(list)
        for kind, evs in (("constr", constr), ("coils", coils), ("splash", splash), ("wave", waves),
                          ("pool", pool), ("putrid", putrid)):
            for e in evs:
                # applications only: a death strips every debuff, and that
                # removal would read as the thing that ended the egg
                if e.get("type") not in ("damage", "applydebuff", "applydebuffstack", "refreshdebuff"):
                    continue
                p = self.player_of(e.get("targetID"))
                if p:
                    idx[(kind, e["fight"], p)].append(self.t(e))
        raid_putrid = defaultdict(list)
        for e in putrid:
            if e.get("type") == "applydebuff":
                raid_putrid[e["fight"]].append(self.t(e))
        near = lambda kind, fid, p, sec, tol=S.FATE_TOL: any(abs(x - sec) <= tol for x in idx[(kind, fid, p)])
        gap = lambda kind, fid, p, sec, tol: min((abs(x - sec) for x in idx[(kind, fid, p)] if abs(x - sec) <= tol), default=None)

        out, open_ = [], {}
        for e in sorted(self._shell, key=lambda e: e["timestamp"]):
            p = self.player_of(e.get("targetID"))
            if not p:
                continue
            fid, sec = e["fight"], self.t(e)
            if e["type"] == "applydebuff":
                open_[(fid, p)] = sec
            elif e["type"] == "removedebuff" and (fid, p) in open_:
                on = open_.pop((fid, p))
                down = next((a for a, _ in self.dead_spans.get((fid, p), []) if abs(a - sec) <= 1.5), None)
                # a slam wins unless a wave, a touch or the pool hit the carrier
                # closer to the Shell coming off: a wave 0.02s after it beats a slam
                # 0.2s after (10 Dec pull 19, slam 4). Among those, this order.
                # A soak is Soul Constrictor only: the slam's raid-wide hit lands on
                # everyone, and a carrier it kills outside the circle drops the egg
                # (every such case on 8 and 10 Dec, e.g. Huibalast, 10 Dec pull 21)
                soak = gap("constr", fid, p, sec, S.FATE_TOL)
                bad_hit = next(((g, f_) for kind, f_ in (("splash", "collision"), ("wave", "wave"), ("pool", "pool"))
                                if (g := gap(kind, fid, p, sec, S.FATE_TOL)) is not None), None)
                if bad_hit and (soak is None or bad_hit[0] < soak):
                    fate = bad_hit[1]
                elif soak is not None:
                    fate = "soaked"
                elif down is not None and abs(down - sec) <= 1.5:
                    fate = "died, egg hatched" if any(abs(x - sec) <= 0.4 for x in raid_putrid[fid]) else "died"
                elif near("putrid", fid, p, sec):
                    fate = "hatched, cause not logged"
                elif sec >= self.dur(fid) - 0.5:
                    fate = "pull ended"
                else:
                    fate = "other"
                out.append({"pull": self.pull_no[fid], "fid": fid, "player": p, "on": round(on, 1),
                            "off": round(sec, 1), "set": 2 if on >= S.EGG_SET2 else 1, "fate": fate,
                            "before_wipe": self.wipe[fid] is None or sec < self.wipe[fid]})
        for (fid, p), on in open_.items():
            out.append({"pull": self.pull_no[fid], "fid": fid, "player": p, "on": round(on, 1),
                        "off": round(self.dur(fid), 1), "set": 2 if on >= S.EGG_SET2 else 1,
                        "fate": "pull ended", "before_wipe": False})
        return sorted(out, key=lambda c: (c["pull"], c["on"]))

    @cached_property
    def carries(self) -> list[dict]:
        """Every egg carried, and how it ended. A carrier who died counts as
        "died, egg hatched" when a Viper is matched to the egg (see vipers)."""
        return self._hatches[0]

    @cached_property
    def vipers(self) -> list[dict]:
        """Every Viper in stage one, first seen when it took damage, matched one
        to one to the latest carried egg that came off badly (or whose carrier
        died) in the VIPER_LAG seconds before. The rest hatched with no carrier
        event: an egg on the floor caught by a wave or a slam is the likely
        case, but the log can't show it, so the page doesn't name a cause."""
        return self._hatches[1]

    @cached_property
    def eggs(self) -> dict:
        """Every egg that landed in stage one, from the damage into it: eggs
        never move, and a hit fetched with resources logs the egg's own x/y.
        They land on fixed spots (28 on 10 Dec, 8 per set). "short" is, per
        (fight, set), how many landed and were never picked up."""
        eggs = {}
        for tid in self.spawn_ids:
            for e in self.all(f"spawnres_{tid}", "DamageDone", target=tid, resources=True):
                sec = self.t(e)
                if sec > S.STAGE_ONE_END:
                    continue
                k = (e["fight"], tid, e.get("targetInstance", 0))
                g = eggs.setdefault(k, {"first": sec, "xy": None})
                g["first"] = min(g["first"], sec)
                if e.get("resourceActor") == 2 and e.get("x") is not None:
                    g["xy"] = self._xy(e)
        for g in eggs.values():
            g["set"] = 2 if g["first"] >= S.EGG_SET2 else 1
        landed = Counter((k[0], g["set"]) for k, g in eggs.items())
        picked = Counter((e["fight"], 2 if self.t(e) >= S.EGG_SET2 else 1) for e in self._shell
                         if e["type"] == "applydebuff" and self.player_of(e.get("targetID")) and self.t(e) <= S.STAGE_ONE_END)
        return {"eggs": eggs, "short": {k: n - picked[k] for k, n in landed.items() if n > picked[k]}}

    @cached_property
    def _hatches(self) -> tuple[list[dict], list[dict]]:
        carries = [dict(c) for c in self._carries_raw if c["on"] <= S.STAGE_ONE_END]
        first, where = {}, {}
        for tid in self.viper_ids:
            for e in self.all(f"viperres_{tid}", "DamageDone", target=tid, resources=True):
                k = (e["fight"], e.get("targetID"), e.get("targetInstance", 0))
                sec = self.t(e)
                first[k] = min(first.get(k, 1e9), sec)
                if e.get("resourceActor") == 2 and e.get("x") is not None and sec < where.get(k, (1e9,))[0]:
                    where[k] = (sec, self._xy(e))
        # a dead carrier's egg may or may not hatch: the Viper says which
        bad = [c for c in carries if c["fate"] in S.BAD_FATES or c["fate"] == "died"]
        eggs, short = self.eggs["eggs"], dict(self.eggs["short"])
        floor_used: set = set()
        out = []
        for (fid, tid, inst), sec in sorted(first.items(), key=lambda kv: (kv[0][0], kv[1])):
            if sec > S.STAGE_ONE_END:
                continue
            eset = 2 if sec >= S.EGG_SET2 + 10 else 1
            # an egg nobody picked up hatches where it sits: a Viper on an egg's
            # spot, in a set with fewer pickups than eggs
            xy = where.get((fid, tid, inst), (None, None))[1]
            floor = None
            if xy is not None:
                fl = [(math.dist(xy, g["xy"]), k) for k, g in eggs.items()
                      if k[0] == fid and k not in floor_used and g["xy"] and g["first"] <= sec
                      and short.get((fid, g["set"]), 0) > 0 and math.dist(xy, g["xy"]) <= S.FLOOR_R]
                floor = min(fl)[1] if fl else None
            if floor:
                floor_used.add(floor)
                short[(fid, eggs[floor]["set"])] -= 1
                eset = eggs[floor]["set"]
            out.append({"pull": self.pull_no[fid], "fid": fid, "t": round(sec, 1), "set": eset, "tid": tid, "inst": inst,
                        "cause": "floor" if floor else "no carrier drop logged", "player": None, "xy": xy,
                        # the second Viper up is the wipe itself, so it counts as before it
                        "before_wipe": self.wipe[fid] is None or sec <= self.wipe[fid], "_sec": sec})
        # The rest are matched one Viper per egg to a drop in the VIPER_LAG
        # seconds before it ("off" is rounded to 0.1s, hence the slack). The
        # Vipers move before anyone hits them, so only timing is used. As many
        # Vipers as possible get an egg, the shortest gap first: taking the
        # latest drop for each Viper in turn can leave an earlier drop with
        # nobody (a wave, then two carriers touching, then three Vipers).
        cands = {vi: sorted((i for i, c in enumerate(bad) if c["fid"] == v["fid"]
                             and -S.VIPER_SLACK <= v["_sec"] - c["off"] <= S.VIPER_LAG),
                            key=lambda i: v["_sec"] - bad[i]["off"])
                 for vi, v in enumerate(out) if v["cause"] != "floor"}
        egg_of: dict[int, int] = {}  # drop -> Viper

        def augment(vi, seen):
            for i in cands[vi]:
                if i in seen:
                    continue
                seen.add(i)
                if i not in egg_of or augment(egg_of[i], seen):
                    egg_of[i] = vi
                    return True
            return False

        for vi in cands:
            augment(vi, set())
        for i, vi in egg_of.items():
            if bad[i]["fate"] == "died":
                bad[i]["fate"] = "died, egg hatched"
            out[vi]["cause"], out[vi]["player"] = bad[i]["fate"], bad[i]["player"]
        for v in out:
            del v["_sec"]
        return carries, out

    # ---- egg shells ----

    @cached_property
    def shells(self) -> dict:
        """Damage into the Hardened shells per player, and how long each set took to open."""
        dmg = defaultdict(lambda: {"shell": 0.0, "after": 0.0})
        landed = defaultdict(dict)
        for tid in self.spawn_ids:
            for e in self.all(f"spawnres_{tid}", "DamageDone", target=tid, resources=True):
                if e.get("type") != "damage" or self.t(e) > S.STAGE_ONE_END:
                    continue
                p = self.name(e.get("sourceID"))
                if p not in self.players:
                    continue
                dmg[p]["shell"] += e.get("absorbed", 0)
                dmg[p]["after"] += e.get("amount", 0)
        opened = defaultdict(dict)
        for e in self.all("hardened", "Buffs", hostility="Enemies", ability=S.HARDENED):
            sec = self.t(e)
            if sec > S.STAGE_ONE_END:
                continue
            # each egg carries the buff on two actors; one egg = one instance number
            key = (self.pull_no[e["fight"]], 2 if sec >= S.EGG_SET2 else 1)
            inst = e.get("targetInstance", 0)
            if e["type"] == "applybuff":
                landed[key].setdefault(inst, sec)
            elif e["type"] == "removebuff":
                opened[key].setdefault(inst, sec)
        sets = []
        for key in sorted(set(landed) | set(opened)):
            L, O = sorted(landed.get(key, {}).values()), sorted(opened.get(key, {}).values())
            if not L:
                continue
            sets.append({"pull": key[0], "set": key[1], "eggs": len(L), "opened": len(O),
                         "first": round(O[0] - L[0], 1) if O else None,
                         "last": round(O[-1] - L[0], 1) if len(O) == len(L) else None,
                         "median": round(statistics.median(O) - L[0], 1) if O else None})
        return {"players": {p: {k: round(v) for k, v in d.items()} for p, d in dmg.items()}, "sets": sets}

    # ---- waves ----

    @cached_property
    def wave_hits(self) -> list[dict]:
        out = []
        for e in self.all("waves", "DamageTaken", ability=S.CAUSTIC_WAVES):
            if e.get("type") != "damage" or e.get("tick"):
                continue
            p, fid, sec = self.player_of(e.get("targetID")), e["fight"], self.t(e)
            if p and sec <= S.STAGE_ONE_END and sec < self.cut(fid) and self.alive(fid, p, sec - 0.05):
                out.append({"pull": self.pull_no[fid], "fid": fid, "player": p, "t": round(sec, 1)})
        return out

    def in_pull(self, fid, p) -> bool:
        """The player was in this pull (WCL's friendlyPlayers), not sat out."""
        ids = self.fight[fid].get("friendlyPlayers")
        return ids is None or self.players[p]["id"] in ids

    def pull_minutes_alive(self, fid, p) -> float:
        """Stage-one minutes alive before the wipe in one pull; 0 if sat out."""
        if not self.in_pull(fid, p):
            return 0.0
        end = min(self.cut(fid), S.STAGE_ONE_END)
        dead = sum(max(0.0, min(b, end) - a) for a, b in self.dead_spans.get((fid, p), []) if a < end)
        return max(0.0, end - dead) / 60

    def minutes_alive(self, p) -> float:
        """Stage-one minutes a player was alive before the wipe, over the pulls they were in."""
        return sum(self.pull_minutes_alive(fid, p) for fid in self.ids)

    # ---- Spectral Coils ----

    @cached_property
    def soaks(self) -> dict:
        constr = self.all("constrictor", "Debuffs", ability=S.SOUL_CONSTRICTOR)
        coils = self.all("coils", "DamageTaken", ability=S.COILS_DMG, resources=True)
        slams, verdicts, extra = [], [], []
        floor = round(S.COILS_MAX * (1 - S.COILS_STEP * S.COILS_FLOOR_SOAKERS))  # 440,038
        carrying = lambda fid, p, sec: any(c["fid"] == fid and c["player"] == p and c["on"] <= sec + 0.1 and c["off"] >= sec - 0.3
                                           for c in self.carries)
        for fid in self.ids:
            n = self.pull_no[fid]
            got = {}
            for k, sec in self.slam_times[fid].items():
                if self.n_alive(fid, sec) < S.SLAM_MIN_ALIVE:
                    continue
                hits = [e for e in coils if e["fight"] == fid and e.get("type") == "damage" and abs(self.t(e) - sec) <= S.SLAM_TOL
                        and e.get("unmitigatedAmount")]
                if not hits:
                    continue
                h = Counter(e["unmitigatedAmount"] for e in hits).most_common(1)[0][0]
                eff = round((1 - h / S.COILS_MAX) / S.COILS_STEP)
                # the debuff going on; a removal (a death strips it, or the last slam's
                # wearing off) near the slam is not a soak
                who = {self.player_of(e.get("targetID")) for e in constr
                       if e["fight"] == fid and abs(self.t(e) - sec) <= S.SLAM_TOL
                       and e.get("type") in ("applydebuff", "refreshdebuff", "applydebuffstack")} - {None}
                got[k] = who
                # damage above what eight soakers let through, scaled by what each player
                # actually took (absorbs included), so their own mitigation counts
                if self.wipe[fid] is None or sec < self.wipe[fid]:
                    for e in hits:
                        p, u = self.player_of(e.get("targetID")), e["unmitigatedAmount"]
                        if p and u > floor:
                            taken = e.get("amount", 0) + e.get("absorbed", 0) - e.get("overkill", 0)
                            extra.append({"pull": n, "slam": k, "player": p, "taken": taken,
                                          "extra": taken * (u - floor) / u})
                slams.append({"pull": n, "fight": fid, "slam": k, "t": round(sec, 1), "hit": h, "soakers": eff,
                              "in": sorted(who), "alive": self.n_alive(fid, sec),
                              "before_wipe": self.wipe[fid] is None or sec < self.wipe[fid]})
            # verdicts, one per player per Coils
            for coils_no, (a, b) in ((1, (1, 2)), (2, (3, 4))):
                if a not in got or b not in got:
                    continue
                sec, sec_b = self.slam_times[fid][a], self.slam_times[fid][b]
                after = self.wipe[fid] is not None and self.wipe[fid] <= sec_b
                if coils_no == 2:
                    west, east = got[3], got[4]
                    far, near = (west, east) if self.side[fid] == "R" else (east, west)
                for p in self.players:
                    if p in self.flex or self.role.get(p) == "tank" or not self.alive(fid, p, sec) or not self.alive(fid, p, sec_b):
                        continue
                    car = carrying(fid, p, sec)
                    if coils_no == 1:
                        want, other = (got[1], got[2]) if car else (got[2], got[1])
                        rule = "carrier: first slam" if car else "first slam is the carriers'"
                    elif self.coils2_mode == "carriers":
                        want, other = (got[3], got[4]) if car else (got[4], got[3])
                        rule = "carrier: first slam" if car else "first slam is the carriers'"
                    elif p in self.group:
                        g = self.group[p]
                        want, other = (far, near) if g in (1, 3) else (near, far)
                        rule = f"{'carrier, ' if car else ''}group {g}: {'far' if g in (1, 3) else 'near'}"
                    else:
                        continue
                    v = "right" if p in want else "wrong" if p in other else "missed"
                    verdicts.append({"pull": n, "coils": coils_no, "player": p, "carrier": car, "verdict": v,
                                     "rule": rule, "side": self.side[fid] if coils_no == 2 else None,
                                     "before_wipe": not after})
        return {"slams": slams, "verdicts": verdicts, "extra": extra}

    # ---- the Wretch ----

    @cached_property
    def bubbles(self) -> dict:
        """Fester Burst: every cast, and every player hit by it (outside the bubble)."""
        casts = []
        for fid in self.ids:
            for e in self.enemy_casts(fid):
                if e.get("abilityGameID") == S.FESTER_CAST and e.get("type") == "cast":
                    casts.append((fid, self.rel(fid, e["timestamp"])))
        hits = []
        for e in self.all("fester", "DamageTaken", ability=S.FESTER_BURST):
            if e.get("type") != "damage" or e.get("tick"):
                continue
            p, fid, sec = self.player_of(e.get("targetID")), e["fight"], self.t(e)
            if p and p not in self.flex and sec <= S.STAGE_ONE_END and sec < self.cut(fid) and self.alive(fid, p, sec - 0.05):
                hits.append({"pull": self.pull_no[fid], "player": p, "t": round(sec, 1),
                             "unmit": e.get("unmitigatedAmount", 0), "died": any(0 <= a - sec < 3 for a, _ in self.dead_spans.get((fid, p), []))})
        rows = [{"pull": self.pull_no[fid], "sec": sec, "missed": []} for fid, sec in casts
                if sec <= S.STAGE_ONE_END and sec < self.cut(fid)]
        # each hit goes to the one burst it landed with. A hit's time is rounded
        # to 0.1s, so it can read as just before its own cast.
        for h in hits:
            near = [r for r in rows if r["pull"] == h["pull"] and -0.1 <= h["t"] - r["sec"] <= 1.0]
            if near:
                min(near, key=lambda r: abs(h["t"] - r["sec"]))["missed"].append(h["player"])
        rows = [{"pull": r["pull"], "t": round(r["sec"], 1), "missed": sorted(r["missed"])} for r in rows]
        return {"casts": rows, "hits": hits}

    @cached_property
    def wretches(self) -> dict:
        per_player = defaultdict(float)
        life = {}
        for tid in self.wretch_ids:
            for e in self.all(f"wretch_{tid}", "DamageDone", target=tid):
                if e.get("type") != "damage":
                    continue
                k = (e["fight"], tid, e.get("targetInstance", 0))
                sec = self.t(e)
                a, b, killed = life.get(k, (1e9, 0, False))
                life[k] = (min(a, sec), max(b, sec), killed or bool(e.get("overkill")))
                p = self.name(e.get("sourceID"))
                if p in self.players and sec <= S.STAGE_ONE_END:
                    per_player[p] += e.get("amount", 0) + e.get("absorbed", 0)
        enr = defaultdict(list)
        for e in self.all("wretch_enrage", "Buffs", hostility="Enemies", ability=S.WRETCH_ENRAGE):
            if e.get("type") == "applybuff" and e.get("targetID") in self.wretch_ids:
                enr[(e["fight"], e.get("targetID"), e.get("targetInstance", 0))].append(self.t(e))
        casts = defaultdict(list)
        for fid in self.ids:
            for e in self.enemy_casts(fid):
                if e.get("abilityGameID") == S.FESTER_CAST and e.get("type") == "cast" and e.get("sourceID") in self.wretch_ids:
                    casts[(fid, e.get("sourceID"), e.get("sourceInstance", 0))].append(self.rel(fid, e["timestamp"]))
        rows = []
        for (fid, tid, inst), (a, b, killed) in sorted(life.items(), key=lambda kv: (kv[0][0], kv[1][0])):
            if a > S.STAGE_ONE_END:
                continue
            rows.append({"pull": self.pull_no[fid], "first": round(a, 1), "last": round(b, 1),
                         "killed": killed, "bursts": len(casts.get((fid, tid, inst), [])),
                         "enraged": round(min(enr[(fid, tid, inst)]), 1) if enr.get((fid, tid, inst)) else None})
        return {"players": {p: round(v) for p, v in per_player.items()}, "rows": rows}

    # ---- the heart window ----

    @cached_property
    def heart(self) -> dict:
        b = self.burn()
        pulls = []
        for fid in self.ids:
            n = self.pull_no[fid]
            fo = next(x for x in b["fights"] if x["pull"] == n)
            if not fo["n_windows"] or (self.wipe[fid] is not None and self.wipe[fid] <= 145.5):
                continue  # no window, or the pull was already lost when the heart opened
            pulls.append({"pull": n, "dmg": fo["window_dmg"][0], "heart": fo["window_heart"][0],
                          "boss": fo["window_boss"][0], "dur": fo["window_dur"][0],
                          "pre": self.boss_hp(fid, 136, 139), "post": self.boss_hp(fid, 160, 167),
                          "alive": self.n_alive(fid, 145.5),
                          "before_wipe": self.wipe[fid] is None or self.wipe[fid] > 145.5})
        per_pull = {}
        kept = {p["pull"] for p in pulls}
        for n, wins in b["bins"].items():
            if wins and int(n) in kept:
                per_pull[n] = {p: [round(sum(v["h"])), round(sum(v["b"]))] for p, v in wins[0].items() if p in self.players}
        return {"pulls": pulls, "per_pull": per_pull}

    # ---- the rest ----

    @cached_property
    def extras(self) -> dict:
        burn = Counter()
        for e in self.all("toxicburn", "Debuffs", ability=S.TOXIC_BURN):
            p = self.player_of(e.get("targetID"))
            if (p and e["type"] in ("applydebuff", "applydebuffstack") and self.t(e) <= S.STAGE_ONE_END
                    and self.t(e) < self.cut(e["fight"])):
                burn[p] += 1
        # one miss is every hit within 5s of its first (grouping by the rounded
        # second would split a volley that straddles a half second)
        wrath = []
        for n, sec, who in sorted((self.pull_no[e["fight"]], self.t(e), e.get("targetID"))
                                  for e in self.all("wrathfail", "DamageTaken", ability=S.MOTHERS_WRATH_FAIL)):
            if not wrath or wrath[-1]["pull"] != n or sec - wrath[-1]["t"] > 5:
                wrath.append({"pull": n, "t": sec, "who": set()})
            wrath[-1]["who"].add(who)
        wrath_rows = [{"pull": w["pull"], "t": round(w["t"]), "hit": len(w["who"])} for w in wrath]
        deaths = self.death_causes
        # Rawlings left alive long enough to enrage, per pull (stage one)
        raw = defaultdict(set)
        for e in self.all("rawling_enrage", "Buffs", hostility="Enemies", ability=S.RAWLING_ENRAGE):
            if e.get("type") == "applybuff" and self.t(e) <= S.STAGE_ONE_END and self.t(e) < self.cut(e["fight"]):
                raw[self.pull_no[e["fight"]]].add((e.get("targetID"), e.get("targetInstance", 0)))
        expel = Counter()
        for fid in self.ids:
            for e in self.enemy_casts(fid):
                sec = self.rel(fid, e["timestamp"])
                if e.get("abilityGameID") == S.ACIDIC_EXPULSION and e.get("type") == "begincast" and sec <= S.STAGE_ONE_END and sec < self.cut(fid):
                    expel[self.pull_no[fid]] += 1
        return {"toxic_burn": dict(burn), "wrath_fails": wrath_rows, "deaths": deaths,
                "rawlings_enraged": {n: len(v) for n, v in raw.items()}, "expulsions": dict(expel)}

    @cached_property
    def death_causes(self) -> list[dict]:
        """Every death before the wipe (the deaths table and the map), and the
        first deaths of every pull: when a pull's first death comes with or after
        the wipe (two Vipers up can be the wipe long before anyone dies), it and
        any in the same moment (FIRST_TIE) count too, so no pull that lost
        someone is missing from the table."""
        out = [x for x in self._classified_deaths if x["phase"] == "before"]
        had = {x["pull"] for x in out}
        first = {}
        for x in self._classified_deaths:
            if x["pull"] not in had:
                first[x["pull"]] = min(first.get(x["pull"], x["t"]), x["t"])
        out += [dict(x, first=True) for x in self._classified_deaths
                if x["pull"] in first and x["t"] <= first[x["pull"]] + S.FIRST_TIE]
        return sorted(out, key=lambda x: (x["pull"], x["t"]))

    @cached_property
    def wipe_causes(self) -> dict[int, list[dict]]:
        """Pull -> the deaths that started the wipe: its first CASCADE_N, the
        run that defined it. The clean-up after it (Vipers mopping up whoever
        is left) is not in it."""
        out = defaultdict(list)
        for x in sorted(self._classified_deaths, key=lambda x: x["t"]):
            if x["phase"] == "wipe" and len(out[x["pull"]]) < S.CASCADE_N:
                out[x["pull"]].append(x)
        return dict(out)

    @cached_property
    def _classified_deaths(self) -> list[dict]:
        """Every death: before the wipe, in the wipe's opening run, or after it,
        with who killed them and, for melee, what went wrong: an add that hatched
        from a bad egg, a Wretch no tank had picked up, a tail swing on someone
        who wasn't the tank."""
        name = lambda i: self.actors.get(i, {}).get("name", "")
        vip = {(v["fid"], v["tid"], v["inst"]): v for v in self.vipers}
        melee = defaultdict(list)  # (fid, source id, instance) -> [(sec, player)]
        for e in self.all("melee", "DamageTaken", ability=1):
            if e.get("type") == "damage":
                melee[(e["fight"], e.get("sourceID"), e.get("sourceInstance", 0))].append((self.t(e), self.player_of(e.get("targetID"))))
        tank = lambda p: self.role.get(p) == "tank"
        out = []
        for fid in self.ids:
            for d in self.deaths(fid):
                p = self.player_of(d.get("targetID"))
                sec = self.rel(fid, d["timestamp"])
                w = self.wipe[fid]
                if not p:
                    continue
                if w is None or sec < w - 0.1:
                    phase = "before"
                elif sec <= w + S.CASCADE_S:
                    phase = "wipe"
                else:
                    phase = "after"
                ab = d.get("killingAbilityGameID")
                by = self.ability.get(ab, "no killing blow" if not ab else str(ab))
                k, ki = d.get("killerID"), d.get("killerInstance", 0)
                src = S.DEATH_SOURCE.get(name(k), name(k) or "unknown")
                if src == "Ula'tek" and by in S.EGG_DEATHS:
                    src = "Carrying eggs"
                note, egg_of, v = "", None, None
                if by == "Melee":
                    hist = sorted(melee.get((fid, k, ki), []))
                    if src == "Vipers":
                        v = vip.get((fid, k, ki))
                        note = "from an egg " + S.VIPER_FROM.get(v["cause"], v["cause"]) if v else "Viper not matched to an egg"
                        egg_of = v and v["player"]
                    elif tank(p):
                        note = "on the tank"
                    else:
                        tanked = [t for t, q in hist if tank(q) and t < sec]
                        if not tanked:
                            note = "no tank had picked it up"
                        elif sec - tanked[-1] <= 10:
                            note = "turned on a non-tank when the tank left it"
                        else:
                            note = "reached a non-tank before the tank"
                out.append({"pull": self.pull_no[fid], "player": p, "t": round(sec, 1), "by": by,
                            "src": src, "note": note, "egg_of": egg_of, "phase": phase,
                            "egg_cause": v and v["cause"]})
        return out

    # ---- the arena map ----

    def _xy(self, e):
        return (round((e["x"] - S.ARENA_CX) / 100, 1), round((e["y"] - S.ARENA_CY) / 100, 1))

    @cached_property
    def tracks(self) -> dict:
        """(fight, player) -> sorted [(sec, x, y)] from every event that carries
        the player's own position: their casts, and damage they took from
        waves, the egg shell, a splash, the venom pool and the Coils."""
        tr = defaultdict(list)
        srcs = [(self.all("casts_pos", "Casts", resources=True), "sourceID")]
        for key, ab in (("waves_pos", S.CAUSTIC_WAVES), ("shelldmg_pos", S.NOXIOUS_SHELL_DMG),
                        ("splash_pos", S.NOXIOUS_SPLASH), ("pool_pos", S.DEADLY_VENOM), ("coils", S.COILS_DMG)):
            srcs.append((self.all(key, "DamageTaken", ability=ab, resources=True), "targetID"))
        for evs, who in srcs:
            for e in evs:
                if e.get("x") is None or e.get("resourceActor", 1 if who == "sourceID" else 2) != (1 if who == "sourceID" else 2):
                    continue
                p = self.player_of(e.get(who))
                if p:
                    tr[(e["fight"], p)].append((self.t(e), *self._xy(e)))
        for v in tr.values():
            v.sort()
        return tr

    def pos_at(self, fid, p, sec, before_only=False):
        """Position at sec: interpolated between the samples either side, or
        the nearest one; None when nothing is within POS_GAP."""
        v = self.tracks.get((fid, p), [])
        i = bisect_right(v, (sec, 1e9, 1e9))
        a_ = v[i - 1] if i else None
        b_ = v[i] if i < len(v) and not before_only else None
        if a_ and b_ and b_[0] - a_[0] <= 2 * S.POS_GAP:
            f = (sec - a_[0]) / ((b_[0] - a_[0]) or 1)
            return round(a_[1] + f * (b_[1] - a_[1]), 1), round(a_[2] + f * (b_[2] - a_[2]), 1)
        best = min((s_ for s_ in (a_, b_) if s_ and abs(s_[0] - sec) <= S.POS_GAP), key=lambda s_: abs(s_[0] - sec), default=None)
        return (best[1], best[2]) if best else None

    @cached_property
    def egg_map(self) -> dict:
        """Where every carried egg ended, and where every player died, in yards
        from the platform centre. Wave, splash, pool and Coils breaks use the
        position on the hit itself; a carrier who died uses their last sample."""
        exact = defaultdict(list)  # (kind, fid, player) -> [(sec, x, y)]
        for kind, key, ab in (("wave", "waves_pos", S.CAUSTIC_WAVES), ("collision", "splash_pos", S.NOXIOUS_SPLASH),
                              ("pool", "pool_pos", S.DEADLY_VENOM), ("soaked", "coils", S.COILS_DMG)):
            for e in self.all(key, "DamageTaken", ability=ab, resources=True):
                if e.get("type") == "damage" and e.get("x") is not None and e.get("resourceActor") == 2:
                    p = self.player_of(e.get("targetID"))
                    if p:
                        exact[(kind, e["fight"], p)].append((self.t(e), bool(e.get("tick")), *self._xy(e)))
        fate_kind = {"soaked": "soaked", "wave": "wave", "collision": "collision", "pool": "pool",
                     "died, egg hatched": "died", "died": "died"}
        pts, lost = [], Counter()
        for c in self.carries:
            kind = fate_kind.get(c["fate"])
            if not kind:
                continue
            fid, p, sec = c["fid"], c["player"], c["off"]
            xy = None
            if kind != "died":
                hits = [h for h in exact[(kind, fid, p)] if abs(h[0] - sec) <= S.FATE_TOL + 0.2]
                hits.sort(key=lambda h: (h[1], abs(h[0] - sec)))  # a direct hit before a tick
                if hits:
                    xy = hits[0][2:]
            xy = xy or self.pos_at(fid, p, sec, before_only=kind == "died")
            if xy is None:
                lost[kind] += 1
                continue
            pts.append({"k": kind, "x": xy[0], "y": xy[1], "pull": c["pull"], "t": c["off"], "p": p,
                        "set": c["set"], "side": self.side[fid], "hatched": c["fate"] != "died",
                        "bw": c["before_wipe"]})
        for d in self.death_causes:
            fid = next(f for f in self.ids if self.pull_no[f] == d["pull"])
            xy = self.pos_at(fid, d["player"], d["t"], before_only=True)
            if xy is None:
                v = [s_ for s_ in self.tracks.get((fid, d["player"]), []) if s_[0] <= d["t"]]
                xy = v[-1][1:] if v and d["t"] - v[-1][0] <= 4 else None
            if xy is None:
                lost["death"] += 1
                continue
            pts.append({"k": "death", "x": xy[0], "y": xy[1], "pull": d["pull"], "t": d["t"], "p": d["player"],
                        "set": 2 if d["t"] >= S.EGG_SET2 + 7 else 1, "side": self.side[fid],
                        "by": d["by"], "src": d["src"], "bw": True})
        eggs = self.eggs["eggs"]
        for v in self.vipers:
            if v["cause"] == "floor" and v["xy"]:
                pts.append({"k": "floor", "x": v["xy"][0], "y": v["xy"][1], "pull": v["pull"], "t": v["t"], "p": "",
                            "set": v["set"], "side": self.side[v["fid"]], "hatched": True, "bw": v["before_wipe"]})
        spots = sorted({g["xy"] for g in eggs.values() if g["xy"]})
        boss = self._boss_spots()
        return {"points": pts, "unplaced": dict(lost), "boss": boss, "apothem": S.ARENA_APOTHEM, "spots": spots}

    def _boss_spots(self) -> dict:
        """Where Ula'tek sits: at the start, and after the 77s move to each side."""
        spots = defaultdict(list)
        for e in self.all("ecasts_pos", "Casts", hostility="Enemies", resources=True):
            if e.get("x") is None or self.actors.get(e.get("sourceID"), {}).get("name") != "Ula'tek":
                continue
            sec = self.t(e)
            if sec < 70:
                spots["start"].append(self._xy(e))
            elif 85 < sec < 140:
                spots[self.side[e["fight"]]].append(self._xy(e))
        med = lambda v: [statistics.median(x for x, _ in v), statistics.median(y for _, y in v)] if v else None
        return {k: med(v) for k, v in spots.items()}

    # ---- Stage Two ----

    @cached_property
    def s2_tracks(self) -> dict:
        """(fight, player) -> sorted [(sec, x, y)] after 165s: Necrotic Vapors, which
        hits everyone about once a second in Stage Two, plus the stage-one tracks."""
        tr = defaultdict(list)
        for e in self.all("vapors_pos", "DamageTaken", ability=S.NECROTIC_VAPORS, resources=True):
            if e.get("x") is None or e.get("resourceActor") != 2:
                continue
            p = self.player_of(e.get("targetID"))
            if p:
                tr[(e["fight"], p)].append((self.t(e), *self._xy(e)))
        for k, v in self.tracks.items():
            tr[k] += [s for s in v if s[0] > 165]
        for v in tr.values():
            v.sort()
        return tr

    @cached_property
    def sides(self) -> dict:
        """Each player's side S2_SIDE_AT seconds into Stage Two, on every pull that got
        that far before the wipe, against the plan's left/right groups. Left is
        west (-x), the same left as the stage-one relocation."""
        plan = self.plan.get("s2_sides") or {}
        want = {g: s for s, gs in (("L", plan.get("left", [])), ("R", plan.get("right", []))) for g in gs}
        rows, scored, short = [], [], []
        for fid in self.ids:
            s2 = self.stage_two(fid)
            if s2 is None or (self.wipe[fid] is not None and self.wipe[fid] < s2):
                continue
            t = s2 + S.S2_SIDE_AT
            n = self.pull_no[fid]
            if t > self.cut(fid):
                short.append(n)
                continue
            scored.append(n)
            for p in self.players:
                if not self.in_pull(fid, p):
                    continue
                planned = want.get(self.group.get(p))
                if not self.alive(fid, p, t):
                    rows.append({"pull": n, "player": p, "side": "dead", "planned": planned})
                    continue
                v = self.s2_tracks.get((fid, p), [])
                i = bisect_right(v, (t, 1e9, 1e9))
                near = min((s for s in v[max(0, i - 1):i + 1] if abs(s[0] - t) <= S.POS_GAP),
                           key=lambda s: abs(s[0] - t), default=None)
                x = near[1] if near else None
                side = None if x is None else "L" if x <= -S.SIDE_X else "R" if x >= S.SIDE_X else "mid"
                rows.append({"pull": n, "player": p, "side": side, "x": x, "planned": planned})
        return {"planned": bool(want), "pulls": scored, "short": short, "cells": rows}

    def tether_plan(self, n) -> list[int] | None:
        """The planned split ([2, 4]) for pull n, from the plan's "tethers" ranges."""
        for r in self.plan.get("tethers", []):
            a_, _, b_ = str(r["pulls"]).partition("-")
            if int(a_) <= n <= int(b_ or a_):
                return r["split"]
        return None

    @cached_property
    def tethers(self) -> dict:
        """The first Grasping Fangs of every Stage Two pull: each tether's snap, the
        Blight Vein debuffs the snaps made and their ticks. A snap starts a new
        debuff once the last one ran out (VEIN_DUR after its latest snap); the
        ticks run every VEIN_TICK from a debuff's first snap until it ends. A
        second Grasping Fangs (a Warden left alive too long) isn't scored, and
        nothing after the wipe is."""
        fangs = defaultdict(list)
        for e in self.all("fangs", "Debuffs", ability=S.GRASPING_FANGS):
            p = self.player_of(e.get("targetID"))
            if p and e["type"] in ("applydebuff", "removedebuff"):
                fangs[e["fight"]].append((self.t(e), e["type"], p))
        vein = defaultdict(list)
        for e in self.all("vein_dmg", "DamageTaken", ability=S.BLIGHT_VEIN_DMG):
            vein[e["fight"]].append((self.t(e), e.get("amount", 0) + e.get("absorbed", 0), e.get("unmitigatedAmount", 0)))
        for v in vein.values():
            v.sort()
        rounds, early = [], []
        for fid in self.ids:
            s2 = self.stage_two(fid)
            if s2 is None or (self.wipe[fid] is not None and self.wipe[fid] < s2):
                continue
            n, cut = self.pull_no[fid], self.cut(fid)
            ev = sorted(fangs.get(fid, []))
            on = [(t, p) for t, k, p in ev if k == "applydebuff"]
            if not on or on[0][0] > cut:
                early.append(n)
                continue
            first = {p: t for t, p in on if t <= on[0][0] + S.FANGS_WINDOW}
            snaps, unsnapped = [], []
            for p, t_on in sorted(first.items(), key=lambda x: x[1]):
                off = next((t for t, k, q in ev if q == p and k == "removedebuff" and t > t_on), None)
                if off is None or off > cut + 0.05:
                    unsnapped.append(p)
                    continue
                died = any(abs(d - off) <= S.TETHER_DEATH for d, _ in self.dead_spans.get((fid, p), []))
                snaps.append({"player": p, "t": round(off, 2), "died": died})
            snaps.sort(key=lambda x: x["t"])
            debuffs = []
            for sn in snaps:
                if debuffs and sn["t"] <= debuffs[-1]["snaps"][-1]["t"] + S.VEIN_DUR:
                    debuffs[-1]["snaps"].append(sn)
                else:
                    debuffs.append({"snaps": [sn]})
            for db in debuffs:
                s0, last = db["snaps"][0]["t"], db["snaps"][-1]["t"]
                end = last + S.VEIN_DUR
                db["start"], db["spread"] = s0, round(last - s0, 2)
                db["ticks"] = sum(1 for k in range(20) if s0 + k * S.VEIN_TICK <= end + 0.05)
                db["late"] = [x["player"] for x in db["snaps"] if x["t"] - s0 >= S.VEIN_TICK - 0.05]
                db["cut_short"] = end > cut
            # Each damage event goes to one debuff: the latest one started by then
            # (a debuff's last tick and the next one's first can land 0.04s apart).
            for i, db in enumerate(debuffs):
                s0 = db["start"]
                nxt = debuffs[i + 1]["start"] if i + 1 < len(debuffs) else 1e9
                hits = [(t, a_, u) for t, a_, u in vein.get(fid, [])
                        if s0 - 0.02 <= t < nxt - 0.02 and t <= min(db["snaps"][-1]["t"] + S.VEIN_DUR, cut) + 0.3]
                db["damage"] = sum(a_ for _, a_, _ in hits)
                ticks = []  # a tick: the hits within half a second of each other
                for t, _, u in hits:
                    if ticks and t - ticks[-1]["t"] <= 0.5:
                        ticks[-1]["u"].append(u)
                    else:
                        ticks.append({"t": t, "u": [u]})
                db["tick_raw"] = [statistics.median(k["u"]) for k in ticks]
                db["tick_hits"] = [len(k["u"]) for k in ticks]
                if ticks:
                    db["ticks"] = len(ticks)
                for x in db["snaps"]:
                    x["delay"] = round(x["t"] - s0, 2)
            rounds.append({"pull": n, "plan": self.tether_plan(n), "debuffs": debuffs, "unsnapped": unsnapped,
                           "tethered": sorted(first), "fangs_at": round(on[0][0] - s2, 1)})
        # one stack's tick, before mitigation: the smallest tick of the night
        # (every debuff's first tick is one snap, so one stack, unless two snap at once)
        raw = [u for r in rounds for db in r["debuffs"] for u in db["tick_raw"] if u]
        one = min(raw) if raw else None
        for r in rounds:
            for db in r["debuffs"]:
                db["stacks"] = [max(1, round(u / one)) for u in db.pop("tick_raw")] if one else []
        return {"rounds": rounds, "early": early, "stack_raw": one}

    @cached_property
    def wardens(self) -> dict:
        """Per Stage Two pull: each Doomscale Warden's side and death, its Writhing
        Gestations and the Clutches each made, whether it got a second Grasping
        Fangs off, and its Malice casts that went through (a completed cast; a
        kicked one only has its begincast). Clutches are counted from the hits
        on them: each instance's side from its own position, its Gestation from
        when it was first hit (only the right side's Clutches cast anything).
        A Clutch first hit after both Gestations is "later"."""
        name = lambda i: self.actors.get(i, {}).get("name")
        ec = self.all("s2_enemy_casts", "Casts", hostility="Enemies")
        deaths = self.all("enemy_deaths", "Deaths", hostility="Enemies")
        hits = self.all("warden_hits", "DamageDone", resources=True)
        out = []
        for fid in self.ids:
            s2 = self.stage_two(fid)
            if s2 is None or (self.wipe[fid] is not None and self.wipe[fid] < s2):
                continue
            cut = self.cut(fid)
            ws = defaultdict(lambda: {"gest": [], "fangs": [], "malice": 0, "malice_through": 0, "xs": []})
            for e in ec:
                if e["fight"] != fid or self.t(e) < s2 - 3:
                    continue
                src, t, ab = name(e.get("sourceID")), self.t(e), e["abilityGameID"]
                if src != S.WARDEN:
                    continue
                w = ws[e.get("sourceInstance", 1)]
                if e["type"] == "cast" and ab in S.WARDEN_GESTATION_IDS:
                    w["gest"].append(t)
                elif e["type"] == "cast" and ab == S.FANGS_CAST:
                    w["fangs"].append(t)
                elif ab == S.MALICE and t <= cut:
                    w["malice"] += e["type"] == "begincast"
                    w["malice_through"] += e["type"] == "cast"
            cl = defaultdict(lambda: {"t": 1e9, "xs": []})
            for e in hits:
                if e["fight"] != fid or self.t(e) < s2:
                    continue
                tn = name(e.get("targetID"))
                if tn == S.WARDEN and e.get("resourceActor") == 2 and e.get("x") is not None:
                    ws[e.get("targetInstance", 1)]["xs"].append(self._xy(e)[0])
                elif tn == S.CLUTCH:
                    c = cl[e.get("targetInstance", 1)]
                    c["t"] = min(c["t"], self.t(e))
                    if e.get("resourceActor") == 2 and e.get("x") is not None:
                        c["xs"].append(self._xy(e)[0])
            clutches = [{"side": "L" if statistics.median(c["xs"]) < 0 else "R",
                         "g": 1 if c["t"] - s2 < S.GESTATION2_FROM else 2 if c["t"] - s2 < S.GESTATION2_TO else 0}
                        for c in cl.values() if c["xs"] and c["t"] <= cut]
            for e in deaths:
                if e["fight"] == fid and name(e.get("targetID")) == S.WARDEN:
                    ws[e.get("targetInstance", 1)]["died"] = self.t(e)
            rows = []
            for inst, w in sorted(ws.items()):
                died = w.get("died")
                dead = died is not None and died <= cut
                x = statistics.median(w["xs"]) if w["xs"] else None
                side = None if x is None else "L" if x < 0 else "R"
                gest = [{"t": round(g - s2, 1),
                         "clutches": sum(1 for c in clutches if c["side"] == side and c["g"] == i + 1)}
                        for i, g in enumerate(w["gest"][:2]) if g <= cut]
                rows.append({"inst": inst, "side": None if x is None else "L" if x < 0 else "R",
                             "died": round(died - s2, 1) if dead else None,
                             "gest": gest, "fangs2": sum(1 for f in w["fangs"][1:] if f <= cut),
                             "malice": w["malice"], "malice_through": w["malice_through"]})
            out.append({"pull": self.pull_no[fid], "cut": round(cut - s2, 1), "wardens": rows,
                        "later": {sd: sum(1 for c in clutches if c["side"] == sd and c["g"] == 0) for sd in "LR"}})
        return {"pulls": out}

    def _s2_pos(self, fid, p, sec, tol=1.0):
        v = self.s2_tracks.get((fid, p), [])
        i = bisect_right(v, (sec, 1e9, 1e9))
        near = min((s for s in v[max(0, i - 1):i + 1] if abs(s[0] - sec) <= tol), key=lambda s: abs(s[0] - sec), default=None)
        return (near[1], near[2]) if near else None

    @cached_property
    def s2_eggs(self) -> dict:
        """Stage Two eggs. Small eggs: every Noxious Shell carried in Stage Two, the
        side it was dropped on and how it ended; a drop by a living carrier
        with nothing hitting them is "at the cauldron" within CAULDRON_R of
        that side's cauldron. Big eggs: every Doomscale Shell carry, in when
        Defect: Weakened follows the drop. Hatched: Hatching Doom casts (264s)."""
        small = []
        for c in self._carries_raw:
            fid = c["fid"]
            s2 = self.stage_two(fid)
            if s2 is None or c["on"] < s2 or (self.wipe[fid] is not None and self.wipe[fid] < s2):
                continue
            pos = self._s2_pos(fid, c["player"], c["off"]) or self._s2_pos(fid, c["player"], c["on"])
            side = None if pos is None else "L" if pos[0] < 0 else "R"
            dist = None if pos is None else math.dist(pos, S.CAULDRON[side])
            f = c["fate"]
            # Putrid Membrane goes on the whole raid when any egg hatches, so a living
            # carrier with only that on them at the drop is judged by where they were
            free = f == "other" or f.startswith("hatched")
            end = ("touched a carrier" if f == "collision" else "carrier died" if f.startswith("died")
                   else "hatched" if f in ("wave", "pool")
                   else "at the cauldron" if free and dist is not None and dist <= S.CAULDRON_R
                   else "dropped away" if free else f)
            small.append({"pull": c["pull"], "player": c["player"], "side": side, "on": round(c["on"] - s2, 1),
                          "off": round(c["off"] - s2, 1), "end": end, "dist": None if dist is None else round(dist, 1),
                          "before_wipe": c["off"] <= self.cut(fid)})
        ec = self.all("s2_enemy_casts", "Casts", hostility="Enemies")
        defect, hatched = defaultdict(list), Counter()
        for e in ec:
            if e["type"] == "cast" and e["abilityGameID"] == S.DEFECT_WEAKENED:
                defect[e["fight"]].append(self.t(e))
            if e["type"] == "cast" and e["abilityGameID"] == S.HATCHING_DOOM and self.t(e) <= self.cut(e["fight"]):
                hatched[e["fight"]] += 1
        big, on_ = [], {}
        for e in sorted(self.all("doomshell", "Debuffs", ability=S.DOOMSCALE_SHELL), key=lambda e: e["timestamp"]):
            p = self.player_of(e.get("targetID"))
            if not p or e["type"] not in ("applydebuff", "removedebuff"):
                continue
            fid, sec = e["fight"], self.t(e)
            if e["type"] == "applydebuff":
                on_[(fid, p)] = sec
                continue
            t0 = on_.pop((fid, p), None)
            s2 = self.stage_two(fid)
            if t0 is None or s2 is None:
                continue
            pos = self._s2_pos(fid, p, sec)
            big.append({"pull": self.pull_no[fid], "player": p, "role": self.role.get(p, ""),
                        "side": None if pos is None else "L" if pos[0] < 0 else "R",
                        "on": round(t0 - s2, 1), "off": round(sec - s2, 1),
                        "in": any(0 <= d - sec <= 1.5 for d in defect[fid]),
                        "died": not self.alive(fid, p, sec + 0.1), "before_wipe": sec <= self.cut(fid)})
        pulls = {}
        for fid in self.ids:
            s2 = self.stage_two(fid)
            if s2 is None or (self.wipe[fid] is not None and self.wipe[fid] < s2):
                continue
            pulls[self.pull_no[fid]] = {"cut": round(self.cut(fid) - s2, 1), "hatched": hatched[fid]}
        return {"small": small, "big": big, "pulls": pulls}

    # ---- everything for the page ----

    def build(self) -> dict:
        pulls = []
        for fid in self.ids:
            s2 = self.stage_two(fid)
            vs = [v for v in self.vipers if v["fid"] == fid]
            if s2 is not None and self.wipe[fid] is not None and self.wipe[fid] < s2:
                s2_clean = False
            else:
                s2_clean = s2 is not None
            pulls.append({"pull": self.pull_no[fid], "fid": fid, "dur": round(self.dur(fid), 1), "s2_clean": s2_clean,
                          "pct": self.fight[fid].get("bossPercentage"), "wipe": self.wipe[fid],
                          "kill": bool(self.fight[fid].get("kill")),
                          "wipe_kind": self.wipe_kind[fid],
                          "stage_two": s2, "side": self.side[fid],
                          "vipers1": sum(v["set"] == 1 for v in vs), "vipers2": sum(v["set"] == 2 for v in vs),
                          "wiped_by": self.wipe_causes.get(self.pull_no[fid], [])})
        roster = {p: {"role": self.role.get(p, ""), "spec": self.spec.get(p, ""),
                      "cls": self.actors[self.players[p]["id"]].get("subType", ""), "group": self.group.get(p)}
                  for p in self.players}
        return {
            "pulls": pulls, "roster": roster, "carries": [{k: v for k, v in c.items() if k != "fid"} for c in self.carries],
            "vipers": [{k: v for k, v in x.items() if k != "fid"} for x in self.vipers],
            "shells": self.shells, "waves": [{k: v for k, v in w.items() if k != "fid"} for w in self.wave_hits],
            "minutes": {p: round(self.minutes_alive(p), 2) for p in self.players},
            "soaks": self.soaks, "bubbles": self.bubbles, "wretches": self.wretches, "heart": self.heart,
            "extras": self.extras, "map": self.egg_map, "sides": self.sides, "tethers": self.tethers, "wardens": self.wardens, "s2_eggs": self.s2_eggs,
        }
