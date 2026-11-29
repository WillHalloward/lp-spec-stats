"""Measure CONTACT_FALSE_RATE: how often the contact rule finds a contact with
no explosion. Stage-one 0.7s windows from 10s to the end of stage one (or the
wipe), with a purple carried, no explosion within 5s; the share of them where
`_contact` names anyone.

    python -m report_builders.coiled_altar_mythic.false_rate 400 2026-11-19,2026-11-22,...

The first argument is ORB_DUP_MS (0 replays the double-logged purples). Uses
the nights in ../coiled_altar_progress/nights.json and their cache.
"""

import json, sys
from report_builders.coiled_altar_mythic.analyze import Analysis
from report_builders.coiled_altar_mythic import spells as S
S.ORB_DUP_MS = int(sys.argv[1])
dates = sys.argv[2].split(",")
hit = tot = 0
for N in json.load(open("report_builders/coiled_altar_progress/nights.json"))["nights"]:
    if N["date"] not in dates: continue
    a = Analysis(N["code"], None, 5)
    green = a.ids_named(S.GREEN); purple = a.ids_named(S.PURPLE)
    ex = a.orbs()["explosions"]
    for fid in a.counted():
        deb = a.stream("debuffs", fid); open_ = {}; spans = []
        for e in deb:
            g = e.get("abilityGameID"); k = "green" if g in green else "purple" if g in purple else None
            if not k or not a.is_player(e.get("targetID")): continue
            key = (e["targetID"], k)
            if e["type"] == "applydebuff": open_[key] = e["timestamp"]
            elif e["type"] == "removedebuff" and key in open_: spans.append((e["targetID"], open_.pop(key), e["timestamp"], k))
        for (t, k), s0 in open_.items(): spans.append((t, s0, s0, k))
        W = a._orb_world(fid, spans)
        st = a.F[fid]["startTime"]
        p1 = a.phase_bounds(fid).get("P1")
        if not p1: continue
        end = min(p1[1], a.cut(fid))
        booms = [st + e["t"] * 1000 for e in ex if e["pull"] == a.num[fid]]
        T = st + 10000
        while T + 700 <= end:
            T += 700
            if any(abs(T - b) <= 5000 for b in booms): continue
            if not any(k == "purple" and s0 <= T <= z for _, s0, z, k in spans): continue
            tot += 1
            cs = a._contact(fid, T, [dict(o) for o in W], spans)
            hit += bool(cs)
print(f"dup_ms={S.ORB_DUP_MS} {dates}: {hit}/{tot} = {100*hit/max(1,tot):.1f}%")
