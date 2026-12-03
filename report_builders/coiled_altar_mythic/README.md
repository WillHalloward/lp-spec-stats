# Mythic Coiled Altar prog-night report builder

```bash
export WCL_CLIENT_ID=... WCL_CLIENT_SECRET=...
python -m report_builders.coiled_altar_mythic.build --report 3aw7TmPX2t6Zfr4g \
    --date 2026-11-19 --night "Piian's Mid-Pressure progression night" --out /tmp/preview.html
python -m report_builders.coiled_altar_mythic.build --report <code> ... --publish
```

Subclasses the heroic builder's `Analysis` (paging, cache, roster, phases) and
shares its cache under `coiled_altar/cache/`. Styling is lifted from the Twin
Fangs template at render time. Research and the nerf timeline are in
`../coiled_altar/MYTHIC.md`.

Sections, one tab each (the hash names the tab, `#stage-three`, so a link
opens it; a stage no pull reached has no tab): **the night** (the pulls, what
ended them, every death before the wipe by mechanic); **stage one** (axes, the
pool, orb runners and explosions, orbs per Sever, Guillotine soaks, Sever
deaths); **stage two** (axes, the Veil burn, the Soulcoiler, Soul Sever deaths,
and `souls()`: Gloombomb and frontal hits that could have been dodged and how
each set of Gravebound souls ended, stage two to three);
**the intermission** (Zul'jan's health through it, fragments blocked and missed,
damage into Zul'jan per player); **stage three** (`stage_three()`: both bosses'
health through it per pull with its Severs, Grims, shields, Soulcoilers and
deaths on one clock; deaths by mechanic with the orbs split by ability; orbs
per Blighted Sever and the Venom Rupture deaths inside 10s of one
(`P3_RUPTURE_DEATH_MS`); the Grim Guillotines with their own map and soak-group
table; the stage's shields, Soulcoilers and Blighted Sever deaths). A pull
counts for stage three only if it started before the wipe. Per-player damage
into shields and Soulcoilers stays on stage two, for both stages.

The page script draws every tab inside one function, so an exception in one
block blanks everything after it: after a template change, open the rebuilt
pages and click through the tabs with the console open.

Pass `--soak-plan plans/<file>.json` to check each stage-one Guillotine against
the night's soak teams (team "1" takes the 48s axe, team "2" the 133s one; the stage-three Grim Guillotines alternate 1, 2, 1;
`flex` players, the tanks, are never counted missing). See
`plans/piian-2026-11-19.json`. A night that switches its stage-three groups
partway gives `grim`: `[{"from_pull": 8, "about": "...", "1": [...], "2": [...]}]`,
where "1" takes the first and third Grim and "2" the second from that pull on;
`about` goes into the page's sentence (see `plans/piian-2026-12-02.json`:
ranged, then melee plus two healers). An axe that landed out of position hit whoever
it hit, so it is shown but not checked against the teams, on this page or the
progress page. The builder finds those itself from where the axe landed (see
**Guillotine spots** below); `out_of_position` in the plan
(`[{"pull": 15, "guillotine": "Grim 1"}]`, or `"1"`/`"2"` for stage one) forces
one the positions can't place.
`called_resets` (`{"3": "why"}`, or `{"21": {"for": "Wail of Terror not kicked", "note": "..."}}`
to also say what it was called for) marks a pull the raid says it called when
the log can't show it (someone killed the raid on purpose, say, by setting off
a purple): its cause is a called reset, with the reason from whoever was
already dead plus the note, on this page and the progress page.

## Rules worth knowing

- **Souls**: every Gravebound application or stack-add is one hit, matched to
  its bomb (the mark's removal one fuse after it went on) or frontal (its
  debuff going on) within 150ms. Read from debuffs, not damage: an immuned
  hit logs 0 and still binds souls. Not avoidable: the marked player's own
  bomb, the frontal on its tank (or its first victim when it hit no tank).
  Avoidable: any other bomb or frontal hit. A second bomb on a marked player
  (six souls) is shown apart, since stacking on the Soulcoiler strips its
  shield. A pickup is `GRAVE_PICKUP`; souls still out 13.0s after the hit are
  `GRAVE_EXPIRE`, which kills bar Restitution (all nine survivals 19 Nov-3 Dec). Deaths to
  Gravebound before the wipe match the overview's "Souls (Gravebound)" row on
  all seven nights 19 Nov-3 Dec, and non-tank frontal hits match `t-caught`.

- **Wipe**: first death of the first run of 4 deaths in 8s (Twin Fangs rule) that
  the raid never recovers from: no 20s gap without a death until the pull ends.
  Nothing after it counts unless a table marks the row "after the wipe started".
- **Reset pulls** carry Malacrass's `Unworthy` and end inside 35s. Unworthy is not
  the Guillotine fail; it lands at ~10s, before any Guillotine.
- **Axes**: a tick is one Axegrinder hit (every 0.25s while standing in it); an
  axe eaten is a run of ticks with no gap over 0.75s. Only living players, before
  the wipe, and in P2 not while under Dreadmarch. Axes pile up through P1, so
  `index` compares ticks to the night's own per-10s-of-phase rate for the same
  seconds the player was alive; 1.0 = night average.
- **Axe deaths**: a death before the wipe is "killed" by the axes when the
  killing blow is Axegrinder, and "with" them when something else killed but
  an axe hit landed in the 3s before (`AXE_DEATH_MS`; 3s and 5s count 80 and
  83 of 400 deaths over 19-29 Nov, so the window barely matters).
- **The pool**: Noxious Ground after the 87s Deluge ticks 88-116s in stage
  one (`POOL_WINDOW` 85-125s), ~126k a tick. A tick is on an orb run while
  carrying, in the 3s before a pickup (orbs spawn in it) or the 3s after a
  drop (`POOL_PRE_MS`, `POOL_POST_MS`: the raid's call, for slower classes
  and stepping in to dodge an axe or a placed orb; the log alone suggested
  2s and 1s); the rest is avoidable.
  Per pull is over the pulls a player was alive for it in. The smaller round
  after the first Deluge (5-25s) is not counted.
- **Orbs per Sever** read each player's Venom Rupture jump from a running stack
  count (removals reset it). A jump of 15+ is a purple explosion; one within 1.5s
  of a Toxic Deluge cast is a Mutation left on the ground, otherwise "touched".
  The holders list is proximity in time, not proof of contact.
- **Contact (who made it)**: from orb positions. The spawner actors
  (`Coalesced Venom Stalker` green, `Virulent Mutation` purple) log every orb
  that appears as a `cast` with x/y: on a Deluge, and where a carry ends.
  `Fetcher.source_events` pulls them by `sourceID` (the API ignores `targetID`
  there). `_orb_world` replays the pull:
  - a pickup takes the nearest live orb of its colour within 6 yd (92.9% of
    pickups find one; 99.9% of carry ends match a drop);
  - a frontal detonates N orbs, N being its Rupture jump, from a 45-degree cone
    from Zul'jan (position from the raid's hits on him) through its tank,
    nearest the centre line first. Never all of them: 233 orbs lay through a
    frontal and were picked up later. The cone beat "nearest the tank" on
    every measure (pickups 92.9% vs 91.4%, false rate 9% vs 11%), and 30-60
    degrees barely differ;
  - a frontal only takes orbs already down when it is cast: one its victim
    drops on dying lands after it and stays;
  - the push removes everything.
  Carrier positions are interpolated between the hits they take.
  A contact is (1) a carried purple reaching any ground orb, or a carried green
  reaching a ground purple, within 6 yd, having been beyond 6 yd 0.7s before;
  a carry that ends up to 0.15s before the explosion (the contact ended it) or
  starts up to 0.15s after (a Demonic Gateway picks orbs up on the way) still
  counts, as does the carrier's position up to 0.1s after (a gateway is a
  jump that interpolation trails). Between two position samples further apart
  than 14 yd/s allows (a gateway, blink or Alter Time) the whole line counts:
  orbs along it are set off too; or (2) an orb put down by a carry ending
  inside another player's carried purple in the 1.7s before, naming both (a
  green goes off in 19-51ms, a purple after ~1s). The carry's own just-placed
  orb never counts. Ground orbs do not set each other off and two carried
  purples overlap safely (POV), so neither is looked at.
  A purple is sometimes logged twice on the same spot a few hundred ms apart
  (163 pairs over 19-29 Nov, only one picked up twice), so the second copy
  is dropped (`ORB_DUP_MS`); left in, it lay there all pull and drew false
  contacts.
  Over 19-29 Nov it names someone in 37 of 41 touched explosions before a
  wipe; 5.5% of quiet 0.7s windows with a purple out show a contact anyway
  (`CONTACT_FALSE_RATE`, quoted on the page; `false_rate.py` measures it,
  8.9% with the double-logged purples). A Deluge explosion ("left") lists
  every purple put down since the previous Deluge that the replay still has
  down, with its placer, age and whether it was dropped by its carrier dying,
  plus any purple that Deluge dropped and nobody ever picked up (even if the
  frontal guess removed it: 29 Nov pull 22, the raid saw it missed). Nothing
  older: any purple on the ground at a Deluge goes off, so one from before the
  previous Deluge would have gone then. It names someone only when one purple
  is left, and never for an unpicked one.
  **POV-checked (Aeonara), 26 Nov:** pulls 6 and 12 (Aeonara purple into a
  green), 11 (Indris's purple put down in Huibalast's), 20 and 25 (Huibalast
  purple into a green; 25's he had placed himself), 26 (Twilightnil through a
  gateway, green on the way, purple at the end), 28 (Alfi through a gateway,
  purple on the way, Alfi's own old green at the end), 32 (Huibalast into
  Valanarr's just-placed purple). 22 Nov: pull 10 (Iylenvur, Alter Time back
  across a green while carrying a purple). All 9 match; 22 Nov pull 14
  (gateway past a green) names Alfi, carrier not visible on the recording.
  19 Nov "pull 3" on POV is the 20:09 pull, in an earlier log
  (`JB1PNgTMDARcHzZ6`, 20:05-20:56) that `3aw7TmPX2t6Zfr4g` (from 20:13) does
  not include: Atheniás kept a purple into the 60s frontal, died, and it went
  off on the 87s Deluge 27s later. The replay lists Atheniás (27.1s, dropped
  dying to Sever) and Huibalast (28.7s) for it. Each miss before fixing came
  from one model gap: the 0.7s window (11), position lag (20), carries starting
  or ending on the explosion (26, 32), and the frontal guess (28).
- **What does not work** (tested 19-26 Nov, don't rebuild): an orb debuff
  dropping on the explosion's millisecond (31 of the 33 it named died in it;
  debuffs come off 3-50ms before a logged death), a carry cut short with the
  carrier alive (2 of ~2,900 land on an explosion), and pickups or time-outs
  just before (some signal, too many names).
- **Guillotine**: one per window. The marking cast is the one with a player
  target; soakers are everyone hit within 0.6s of the landing. Execution in the
  same instant means a miss. Every soaker gets a 100s `Guillotine` debuff and
  the axes are 85s apart, so a team member still carrying it (marked for, or
  joined, the earlier axe) is "had the debuff", not absent.
- **Guillotine spots**: the hits carry no x/y, so each soaker is placed by
  `_where` from their other hits at the landing (92% of soakers place). An
  axe's spot is its soakers' mean (they stack within ~4 yd, median), or the
  marked player's when nobody soaked. The usual spot per axe is the night's
  median over axes with 4+ placed soakers, per night because a team can move
  one (Grim 2 sat mid far edge on 22-25 Nov, at its left end from 26 Nov).
  Over 19-29 Nov stage one lands at about (-38, 1119), both axes, within ~2 yd;
  Grim 1 the opposite corner (36, 1197). An axe with fewer than 3 such landings in the night
takes its spot from the landings with 2+ placed instead, when that makes 3
or more (2 Dec Grim 2: the one well-soaked landing sat 11 yd from the other
three and put pull 10 out of position). Two points are never enough: their
median is their midpoint, so the axe being judged pulls the spot to itself. Further than 15 yd (`G_OFF_SPOT_YD`)
  is out of position: soaked stage-one axes never drift past 12.5 yd, and the
  out-of-position Grim on 29 Nov pull 15 was 37 yd off. A miss nobody soaked
  is out of position when the marked player stood away from the spot: 29 Nov
  pull 20, Sylphiee 18 yd off with seven of team 2 within 2 yd of the spot.
- **Veil**: broken = removed with no Eternal Nightfall `cast`; resolved = the
  cast fired (about 17s after the Veil). Shields that go up after the wipe are
  shown but not credited to players.
- **Intermission**: missed fragment = a `Reclaim Essence` heal on Zul'jan (10%;
  a twin heal lands on Malacrass, not counted twice). Blocked = Spirit Erasure
  hits ÷ players hit, per 100ms bucket of ≥8 players (two can land at once). An
  intermission with the wipe starting inside it is marked and left out of totals.
  Zul'jan's P3 start is read 1.5s after the handover (the last regen tick lands on it).
- **Called for**: a called reset also carries what it was called for
  (`_called_for`): the last run of deaths before the jump (each within 3s,
  `SAME_EVENT_MS`), read like a cause: a purple explosion or missed Guillotine
  in it, a Guillotine that killed its soakers ("Guillotine soakers died"; 29
  Nov pull 3, which the raid called for exactly that), else its commonest
  mechanic. Every tank dead (no res since) comes first: "Both tanks dead"
  (29 Nov pull 19, the only one over 19-29 Nov), after a fear (below). A
  plan entry's `for` overrides all of it.
- **Wail of Terror got through**: the Soulcoiler's Wail is kicked; when it
  gets through, its fear debuff lands on 15-20 players at once. A burst on
  8+ (`FEAR_MIN_PLAYERS`) is a raid-wide fear (the cast "finishing" is not:
  148 of 197 do on 29 Nov). Over 19-29 Nov no pull lived more than 21s past
  one, so a fear from 30s before the wipe to 2.5s into it is the cause, and a
  called reset's reason (whatever else was dead: it is what the raid reacted
  to). A wipe that is not a called reset stays bled out when the raid had
  already bled out before the fear landed. Shown as "X → called reset"; the progress page splits its called
  resets by it.
- **Bled out**: a wipe that started with 8 or more dead (`BLED_OUT_DEAD`), or
  4 or more with no battle res ready (`BLED_OUT_DEAD_NO_BREZ`), is "bled out"
  (the raid's call: the damage check can't be met), with what finished it in
  the detail, unless it was a called reset. Dead is deaths less res casts
  (battle res and Reincarnation), so a rezzed player who dies again is one.
  Charges: one at the pull, one more every 90/N minutes (4.5 for twenty), less
  each Rebirth, Intercession, Raise Ally or Soulstone cast. Over 19-29 Nov
  that is 17 wipes, 10 of them on 19 Nov.
- **Death's Embrace** is the zone a Grim Guillotine leaves where it lands,
  6.0s after on every one over 19-29 Nov; the axes go in a corner so the raid
  can run from it. Its deaths count as Guillotine, and an axe that lands out
  of position counts as a missed Guillotine when reading a wipe (29 Nov pull
  15: a Grim in the middle, the zone hit 14 and killed 3).
- **What ended the pull**: the cause is what kills the wipe's first 8s. A purple
  explosion (a row in `orbs()`) or a missed Guillotine from 2.5s before the
  wipe's first death to the end of the opening names it when it did most of
  that opening's killing (a Guillotine that only killed soakers is "Guillotine soakers died"); 3+
  Eternal Nightfall deaths is the shield. An opening that is at least half
  unexplained falls is a **called reset**, and its reason is whoever died before
  the first jump. Otherwise the commonest mechanic in the opening; a plain fall
  loses ties. Deaths with no killing blow go through the heroic `edge()` logic
  (handover knockback band, Dreadmarch cast or ghost catch, else a fall), and a
  death logged twice with no return in between counts once.
- **Soulcoiler**: keyed by Spiritcackle cast (instance ids recycle). Killed when
  a hit reads `hitPoints == 0` with `resourceActor == 2`.
