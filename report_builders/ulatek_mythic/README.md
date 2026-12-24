# Ula'tek Mythic prog-night report builder

```bash
export WCL_CLIENT_ID=... WCL_CLIENT_SECRET=...
python -m report_builders.ulatek_mythic.build --report m8CMQpJnrWBZh3xV --date 2026-12-09 \
    --night "Piian's Mid-Pressure progression night" --team "Piian's Mid-Pressure" \
    --plan report_builders/ulatek_mythic/plans/piian-2026-12-09.json --out /tmp/preview.html
python -m report_builders.ulatek_mythic.build ... --publish
```

Subclasses the heroic `ulatek` Analysis (fetcher, roster, heart windows via
`burn()`, `downs()`), sharing its cache under `ulatek/cache/` (Mythic keys are
prefixed `my_`). Research, ids and the hotfix history: `../ulatek/MYTHIC.md`.
Stage two so far: which side each player stood on (Stage two → Sides), shown
only when the plan has `"s2_sides": {"left": [1, 3], "right": [2, 4]}`; and
the tether snaps (Stage two → Tethers), shown only when the plan has
`"tethers": [{"pulls": "1-13", "split": [1, 5]}, ...]`.
Positions there come from Necrotic Vapors (`s2_tracks`). Research for the
next sections (tethers, eggs, big eggs): `../ulatek/MYTHIC.md`, Stage Two.

Tabs: the night (pulls, deaths before the wipe), eggs (every carry and how it
ended, the second set against the 113s wave, Vipers, the shells), waves, Coils
soaks, the Wretch (bubbles, lifetimes, damage), heart burn, more (Toxic
Incubation, Mother's Wrath misses, Rawlings that enraged).

`render.tables()` builds every table as rows; the template's script only draws
them. Prose numbers are `{{tokens}}` from `render.tokens()`, which fails loudly
on a missing one.

## Rules worth knowing

- **Wipe**: first death of the first run of 4 deaths in 8s that the raid never
  recovers from (no 20s without a death afterwards). A battle rez counts the
  player alive again from their next cast.
- **Egg fate**: what hit the carrier within 0.35s of Noxious Shell coming off:
  Soul Constrictor / Coils hit = soaked; Noxious Splash = collision; Caustic
  Waves hit = wave; Deadly Venom = venom pool (inferred: hits sit ~50 yd out);
  a carrier going down within 1.5s = died, and "egg hatched" if Putrid Membrane
  went on the raid within 0.4s. Debuff removals are ignored (a death strips
  them all).
- **Vipers**: first damage taken, matched one to one to the latest bad drop
  in the 4s before. The rest are "no carrier drop logged"; no floor-egg cause
  is claimed.
- **Soakers per slam**: from the hit, 733,397 × (1 − 0.05 × soakers), floor
  440,038 at 8. Slam times come from each pull's Spectral Coil casts (they
  drift by up to 0.7s). Verdicts use Soul Constrictor; the plan's groups say who
  is far/near on the second Coils (carriers included), flipped by the relocation
  side. Tanks aren't scored on either Coils. From 10 Dec the second Coils is
  carriers/non-carriers like the first (carriers slam 3, west; the rest slam 4):
  set `"coils2": "carriers"` in the plan, and groups are then only a record.
- **Bubbles**: a Fester Burst hit (not a tick) = outside the bubble. `flex`
  players (the tail tank) aren't counted.
- **Egg map** (Phase 1 → Egg map): positions in yards from the platform
  centre (`ARENA_CX/CY` in `spells.py`; +x east, +y north, checked against a
  pull-1 start screenshot). Wave, splash, venom and Coils breaks use the x/y on
  the hit itself (`resourceActor` 2 = the player hit); a carrier who died uses
  their last sample from a track built from casts and every positioned hit,
  including the Noxious Shell ticks (about once a second while carrying).
  Samples more than `POS_GAP` from the moment aren't used. The second egg set
  is split by where Ula'tek moved, never mirrored. Zones: middle under 12 yd,
  then the eight sides; "off the platform" past the 36 yd apothem.
