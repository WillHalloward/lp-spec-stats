# Ula'tek — Mythic research notes

Groundwork for a Mythic prog-night page. The heroic builder (`README.md`) still
describes heroic; **do not reuse its constants on Mythic without re-measuring**.
Its "heart window", "waves" and "split phase" ideas carry over, but the Mythic
P1 wall is something heroic doesn't have: Hardened eggs carried around under
Noxious Shell, which hatch Vipers.

First log: `m8CMQpJnrWBZh3xV`, Piian's Mid-Pressure, The Venomous Abyss
(zone 53), 9 Dec 2026. 38 Mythic pulls (fights 1–19, 22–40), no kill. Best:
#40, 275s, boss 70.63% (`bossPercentage`). Called "strictly P1 prog", but six
pulls (25, 26, 28, 31, 34, 40) crossed into Stage Two at ~166s, and #40 spent
~100s there.

**Numbering:** pulls in this file are the log's **fight ids**, as WCL shows
them. The page (`report_builders/ulatek_mythic`) counts pulls on this boss:
fights 20–21 weren't Ula'tek, so fight 22 is pull 20 and fight 40 (the best)
is pull 38. Fights 1–19 are pulls 1–19.

Tags: **[log]** = measured in that log; **[guide]** = from a guide only, not yet
checked; **[tooltip]** = Wowhead's live spell tooltip (9 Dec). Tooltips turn
out to be the **current Mythic values**: every P1 hit in the log is exactly
0.952 × the tooltip (e.g. Caustic Waves 595,051 vs 625,055, Rage of the
Shackled 476,040 vs 500,044). The 4.8% is a raid-wide reduction, not a
difficulty gap.

Guides read, with how current they are against the hotfixes below:

| Guide | Updated | Status |
|---|---|---|
| Method Mythic (Purke) | 16 Oct | Before the **6 Nov** Mythic nerfs. Read through a summarising fetch only, so its P1 order is reconstructed. Its Soul Constrictor "6s" is outdated (5s, 2 Sep ✔) |
| Method Heroic | 30 Aug | Before nearly everything. Use for the basics only |
| Wowhead strategy + journal | 29 Oct | N/H cheat sheet. Journal text has stale numbers (Heart "200%", Rage 41,670/tick) |
| **Icy Veins (Panthea)** | **30 Nov** | Its Mythic-changes section is the only one written after 6 Nov |

Blizzard's name for the tail is Gore Rattle in the journal and "Gore Rattler"
in the hotfix notes. The hotfixes also write "Serpent's Call" where the journal
says Call of the Serpent. Blizzard refers to Ula'tek as "her".

## Shape of the fight [log]

| Stage | Start | How it ends |
|---|---|---|
| S1 Fury of the Serpent Mother | 0:00 | **Timer.** Rage of the Shackled begins at 139.0s in every pull that lived that long, the heart window runs 145.5–~166s, then she leaves |
| S2 Children of the Doomscale | ~166s (Doomscale Eggs `Hatching Doom` begincast at 174.2) | — (Method: second amp ~4:45 [guide]) |
| Intermission: The Shattering, S3 Ula'tek's Ascension | not reached | |

S1 is a fixed script. Every pull runs it to the second, and the 37 pulls that
lasted long enough all match:

```
  1.0 Call of the Serpent (4s) → 8 Hardened eggs drop ~10–12s          3.1 Toxic Womb → Wretch #1
  7.1 Toxic Incubation (8s, lands 15.1)
 22.0 Mother's Wrath (5s, lands 27.0)
 33.0 Spectral Coils (Gore Rattle) → slams land ~40.3–41.0 / ~43.3–43.9 (drifts per pull) → Rawlings
 34.6 Fester Burst #1 (Wretch #1)
 35.4 Caustic Waves (tail, pairs every ~10s: 35, 56, 67 …)
 45.0 Mephitic Thrash (4s, lands 49.0)
 50.0 Caustic Waves big cast (Ula'tek 1319282 + Gore Rattle 1311807, 6s, lands 56.0)
 69.4 Fester Burst #2 (Wretch #1)
 71.0 Call of the Serpent → 8 eggs ~80–82s                            72.1 Toxic Womb → Wretch #2
 76.1 Toxic Incubation (lands 84.2)
 77.0 RELOCATION: Ula'tek moves to one of two spots (see below)
 92.0 Mother's Wrath (lands 97.0)
102.0 Mephitic Thrash (lands 106.0)
103.5 Fester Burst (Wretch #2)
107.0 Caustic Waves big cast (lands 113.0), then tail pairs 113/114, 123/124, 129, 141, 154
127.0 Spectral Coils → slams land ~134.2–134.5 (west) / ~137.3–137.9 (east) → Rawlings
138.0 Fester Burst (Wretch #2)
139.0 Rage of the Shackled (6.5s) → 145.5 Venomous Heart exposed, 20s → ~166 Stage Two
```

**Relocation at 77s [log].** Ula'tek moves from the centre (x 123, y 159,981)
to either x +4,595 or x −4,554 (y ~155,300). The log only writes a **Submerge**
(1292566) cast when she goes to the +x side: 18 of 18 Submerge pulls went
right, and 19 of 19 pulls without one went left. So "did Submerge happen"
answers "which side", not "did she move". Gore Rattle takes damage 20–81s and
then 91–144s, so the tail reappears after the move.

**Stage Two comes on the timer, not on health [log].** Pull 34 entered Stage
Two with the boss at 80.0%. The 9 Sep hotfix added "health backstops" that
force her out of Rage of the Shackled at certain thresholds. The thresholds
aren't published.

## Units

Ula'tek, Gore Rattle and the Venomous Heart are one health pool (**Ula'tek's
Bond**). Log actor gameIDs (they differ from the guides' NPC ids):

| Name | gameID(s) in log | Role |
|---|---|---|
| Ula'tek | 257758 (actor 27, the one with HP), 268029, 268956 | boss |
| Gore Rattle | 259555, 267418 | tail, shares health |
| Venomous Heart | 267460 | exposed 20s per Rage of the Shackled |
| Blightscale Spawn | 265644, 268121 | the eggs (Hardened shells), 8 per Call of the Serpent ✔ |
| Blightscale Wretch | 263942 | Toxic Womb add, Fester Burst bubbles |
| Blightscale Rawling | 261874 | from carried eggs broken by Spectral Coils |
| Blightscale Viper | 261915 | from eggs that **hatch**, the thing to avoid |
| Spectral Coil | 267679 | the two coil slams |
| Doomscale Egg / Warden / Blightscale Clutch / Ravenous Doomscale | 268164 / 264045 / 263535 / 263900 | Stage Two |

## Stage One mechanics

Damage is the unmitigated hit in pull 40 [log], with the tooltip value next to
it where they differ.

### The eggs (Mythic only, the P1 wall)

- **Call of the Serpent** (1304012, 4s cast at 1s and 71s). 8 eggs drop
  (**was 13 before 15 Sep** ✔), each hitting for 916,747 within 4 yd of where
  it lands [tooltip].
- **Hardened** (1299650): each egg has a 4,618,195 shell absorb [tooltip] and
  can't be picked up until the shell is broken. Method expects the Boomkin and
  Shadow Priest DoTs to break the shells [guide].
- **Noxious Shell** (debuff 1307612, damage 1307617): carrying an egg deals
  **126,944/s** to the carrier [log]. It's carried ~20s, and 8 of 8 eggs got
  picked up in nearly every pull [log].
  - **Noxious Splash** (1307635): two carriers within 3 yd. The egg hatches a
    Viper, and the carrier takes 476,040 plus 79,340/s for 10s [log]. That's
    after the 6 Nov cut (−33% impact, −84% DoT, Mythic).
  - **Rancid Yolk** (1312150, 20s): the debuff after you drop an egg, +200%
    Noxious Shell damage taken. Don't carry two in a row [guide].
- **Caustic Waves touching an egg hatches it.** That applies to an egg on the
  floor or a carried one; for a carried egg, so does swimming in the outer
  venom [guide].
- **Spectral Coils breaking a carried egg** spawns **Rawlings**, not Vipers:
  7–8 Rawlings appear at 40.3s and ~134.3s [log]. Method calls them padding.
  **Boiling Venom** (1313757/1313758) enrages them after 25s (+100% haste and
  damage). Enraged, they cast **Acidic Expulsion** (1313531, raid DoT for 35s).
  Boiling Venom became an Important Aura on 21 Sep.
- **Vipers** (each hatch): **Putrid Membrane** (debuff 1301268, damage
  1308275) puts a raid-wide 31,735/s DoT on everyone for **20s** (1 hour → 30s
  on 15 Sep → 20s on 6 Nov ✔). It stacks, up to 3 seen [log]. The Viper also
  casts **Acidic Burst** (1301800: 357,031 plus 58,338/s, one target) and
  **Petrifying Sting** (1303414/1305163: petrify within 10 yd plus a heal
  absorb) [log/tooltip]. Putrid Membrane is the **2nd-biggest killer of the
  night: 91 deaths**.

**Second egg set = where the pulls break [log].** The ~80s eggs get picked up
in two waves: roughly half at 86–105s, and the rest at **109–115s**, right as
the big Caustic Waves cast lands (113.0). That fits Method's "melee before the
bubble, ranged after" [guide]. Almost every pull then hatches a Viper at
**~110–125s**. **Pull 40 is the only pull with no Viper from the second set,
and it's the best pull by 2.5%.** Vipers from the first set (~29–69s) are rarer
(pulls 1, 2, 3, 12, 13, 14, 15, 16, 18, 30, 35, 36, 40).

What hatched them, from a first pass with Vipers counted by actor instance
(≤170s, all pulls, 184 Viper instances):
- **Noxious Splash** within 4s before the Viper: 66
- **Caustic Waves hit a carrier**, whose Shell came off within 1s and the Viper
  appeared within 4s: 58
- **Unexplained**: 60. These are probably eggs still on the floor hit by a
  wave, which leaves no player event, plus first-damage lag in spotting the
  Viper. **Not proven.**

**Settled 12 Dec [log]:** most of the 60 were eggs dropped by carriers who
died, and Vipers first hit 4–6s after the drop. The builder now matches both
(`ulatek_mythic` `_hatches`). Floor eggs are few. Damage to an egg
(includeResources) logs the egg's x/y: eggs land on **28 fixed spots**, 8 per
set, at least 5.9 yd apart. Comparing eggs landed with Noxious Shell pickups in
each set: 502 of 504 picked up on 10 Dec, so 2 floor eggs; 9 Dec had 7, 4 of them before the wipe.
- **A floor egg hatches on a timer, not from a wave or DoTs.** Its Viper is
  first hit **32–40s after the egg lands** (9 of 9, both nights), whenever
  the shell came off (12–31s before). The Vipers at 43–45s have no wave nearby.
  Players' DoTs (Moonfire, Flame Shock) are only what's still ticking on the egg.
  Allowing for first-hit lag, the hatch is ~32s after landing. Not checked
  against a tooltip.
- Left after all of that: none on 10 Dec, and 6 on 9 Dec (all after the wipe
  call), mostly at the 134–138s slams.
- **The slam's raid-wide hit is not a soak.** Only Soul Constrictor is. A
  carrier killed by that hit outside the circle drops the egg and it hatches.
  10 Dec pull 21: Huibalast died to it at 134.60s in the other soak's circle, and
  his Viper appeared where he fell. On both nights, all 7 carriers whose Shell
  came off on that hit without Soul Constrictor had died.
- **A wave can beat the slam to the egg.** 10 Dec pull 19, slam 4: Mattiseppo's
  and Iylenvur's Shells came off 0.01–0.02s before a Caustic Waves hit, 0.07–0.2s
  before the slam, so 2 Vipers instead of Rawlings (4 soaked, 2 Rawlings).
  The builder now lets a wave, touch or the pool override a slam when it's
  closer in time to the Shell coming off. A soaked egg gives exactly one
  Rawling (91 of 94 slams before the wipe).

Both carrier errors are real and roughly equal.

### The rest of Stage One

- **Necrotic Vapors** (1286834 aura, 1286835 damage): a raid aura, 54,171/s
  per stack, that stacks up over the fight. **The biggest damage source of the
  night** (3.83B) and 74 kills. It's the healing check that sets how long a bad
  pull can survive.
- **Caustic Waves.** Damage and debuff are 1292403. The casts are 1298570
  (tail pairs), plus 1311807 and 1319282 (the big 6s cast at 50s and 107s).
  Impact **595,051** plus **55,537/s** for 10s, stacking to 3 [log]. That's
  after **6 Oct: 3 waves per tail (was 7)** and **6 Nov: impact −32%, DoT
  −89%**, both Mythic. Swimming under the waves no longer dodges them (3 Sep).
  **89 deaths, and 31 of them among the first three deaths of a pull**: the
  most common early death.
  - **The waves follow fixed patterns [log, 19 Dec, 133 pulls].** Each cast
    logs the caster's x/y and facing; direction = −facing/100 rad. Tails rise
    on 8 spots ~55 yd out. The opening pair at 38s (SW+W or E+NE) sets every
    wave to 70s; Ula'tek's relocation side sets every wave from 113s. No pull
    broke its pattern. The tails at 59/69/116/126/144/157s face Ula'tek's
    spot exactly; the big tail faces the centre. **A tail sends 3 waves out
    of 5 possible lanes** [POV + log], towards the tail spots across from it
    (22.5° apart); its facing is the one nearest Ula'tek. Which 3 is not in
    the log (POV-video matching tried, too blind under the raid to tell).
    **Ula'tek's half of the big cast is a wall** ~17 yd either side of her
    facing, swept one way or the other (she leans to show which; not logged).
    Wave hits are logged from Ula'tek, not the tail. Page and details:
    `../ulatek_waves/`.
- **Spectral Coils** (cast 1308927 by Gore Rattle, slams 1299010, damage
  1287265): two slams per cast. Each hits the raid for up to 733,398,
  reduced by how many players are within 10 yd; it needs 40% of the raid
  (8 players at 20) to hit the minimum [hotfix 20 Aug]. Log hits: median
  476,707, max 586,717. Cut 20% on H/M on 6 Oct. Each slam also breaks
  carried eggs into Rawlings.
  - **Soul Constrictor** (1300685, **5s** ✔): soakers can't reduce the next
    slam (3.6s later), so the two slams need different groups.
  - **The hit is a soaker counter [log].** Every slam hits all 20 players for
    the same amount: 733,397 × (1 − 0.05 × soakers), with a floor of
    **440,038 at 8 soakers** (−40%). So 476,708 = 7, 513,377 = 6, 586,717 = 4.
    Soakers are the players who get Soul Constrictor.
  - **Where they land [log]:** the first pair are close together inside the
    raid's stack at ~(−25, 1555). The second pair land **west (x ≈ −8) at
    134.3, then east (x ≈ +8) at 137.9**, ~18 yd north of the tail, which
    stays at (0, 1512.6). They don't depend on the relocation. So whether the
    first or the second slam is the far one from Ula'tek depends on which side
    she moved to. Positions are /100 of the log's x/y.
- **Mother's Wrath** (1298367 cast, 1298369 hit; tank, 5s cast at 22s and
  92s): knocks the tank back. The tank must be back in the red pool when it
  lands, then takes 742,082 per 0.3s tick for 3s [log], plus **Stone Venom**
  (1298417/1298418, a 1.7 min stacking DoT, max 9 seen, −40% all difficulties
  on 21 Sep) and **Hobbled** (1300938, 55% slow, 1 min). **Fail = 1301122,
  raid-wide** [log: pull 12 at 27s (20 hit), pull 30 at 97s].
- **Mephitic Thrash** (1296301, tail, 4s cast at 45s and 102s): 625,054 to
  everyone plus a knockback, then a 200,017-per-2s DoT for 10s [log]. Tooltip
  says the DoT is for players beyond 35 yd, but **~19 players got the debuff
  per cast**, so either nearly everyone was out of range or the DoT hits
  everyone. Not settled.
- **Toxic Womb** (1303620 in log; guides 1310738): drops a **Blightscale
  Wretch** at 3s and 72s.
  - **Fester Burst** (1310763, 4s cast, ~every 33s per Wretch): a bubble.
    Anyone more than 10 yd away takes the hit plus a 12s DoT. Seen at
    **1,031,967 / 190,400 per tick** [log], twice the tooltip, so those hits
    came from an enraged Wretch.
  - Wretches enrage (Boiling Venom) after 30s. Icy Veins says kill it before
    its 3rd Fester Burst [guide]. Method says the Boomkin and Priest DoTs kill
    it passively [guide]. In pull 40 Wretch #1 lived 3–76s (2 bursts) and #2
    lived 73–152s [log].
- **Toxic Incubation** (1299759 in log; guides 1299757; tank, begins 7s and
  76s, lands 15s and 84s): a spectral Ula'tek streams venom at the Wretch,
  giving it **Mother's Boon** (stacking damage). A player can stand in it to
  block, taking 625,000 per hit and stacking **Toxic Burn** (1302842/1312262:
  204,185 × stacks every 2s for 12s; −30% Mythic on 6 Oct). Seen at 5 stacks,
  971,915 per tick [log]. Each hit also spawns Caustic Waves at the blocker's
  feet [guide]. The guides don't say who blocks.
- **Rattler Slam** (1299206): no one in melee of the tail → 917k to everyone.
  7 casts all night [log].
- **Unchecked Rage** (1301007 in log): Ula'tek has no melee target → raid
  damage. 43 casts and 539 hits all night, small since 6 Nov (−61%) [log].
- **Rage of the Shackled** (1286860, 6.5s cast at 139.0): 476,040 to the raid
  every 4s for 20s (1307367 [log]), plus **Falling Debris** (1286885, 7 yd,
  −77% Mythic on 6 Nov). It exposes the **Venomous Heart** (1299526) for 20s,
  which takes **+100% damage** (Icy Veins, Method Heroic, tooltip; the Wowhead
  journal's "200%" is old text). Not yet measured on Mythic.

### Our Spectral Coils plan, against the log [log]

The plan (Piian's Mid-Pressure, as of 8 Dec, from the user):
- **First Coils (slams 40.3 / 43.9):** the egg carriers take the first slam
  (their eggs break into Rawlings, which is the point), and everyone else takes
  the second.
- **Second Coils (134.3 / 137.9):** **groups 1 and 3 take the soak further
  from Ula'tek, groups 2 and 4 the one closer to her.**

What the log shows (soakers worked out from the hit size, on pulls where the
raid was still mostly alive):

| Slam | Pulls | Soakers, mean | At the 8-soaker floor |
|---|---|---|---|
| 1 (40.3) | 35 | 8+ (11–19 in it) | **35 / 35** |
| 2 (43.9) | 35 | **4.1** (range 0–7) | **0 / 35** |
| 3 (134.3, west) | 24 | 7.3 | 17 / 24 |
| 4 (137.9, east) | 17 | 6.1 (left pulls 5.2, right 6.9) | 3 / 17, all on right-side pulls |

- **Carrier roster by night stage** (first egg set, Noxious Shell [log]; the
  swaps match what the raid called):
  - **Pulls 1–17:** Aeonara, Alfi, Huibalast, Iylenvur, Mattiseppo, Niydra,
    Piiaan, Шамшыммыч. Pulls 2–3 mixed; Indris stood in for Niydra on 12.
  - **Pulls 18–33:** Niydra swapped off. Aelyssar took her place on 18–19,
    then Morphinetime (Evoker) from 22.
  - **Pulls 34–40:** Aeonara and Morphinetime swapped off, Angryde and
    Taranus on.
  - Second-set pickups are mostly the same eight, plus a stray non-carrier
    (Laradendusk 4, Indris, Backtospawn, Wuschle).
- **Slam 1 takes people meant for slam 2, in every stage.** Using each pull's
  own carriers:

  | Pulls | Carriers in slam 1 | Non-carriers in slam 1 |
  |---|---|---|
  | 1–17 | 5.8 of 8 | 7.5 |
  | 18–33 | 6.9 of 8 | 6.9 |
  | 34–40 | 6.6 of 8 | 6.6 |

  Those extras then have Soul Constrictor and can't count for slam 2, which
  **never reached 8 soakers all night**. The raid took ~587k instead of 440k
  on a typical pull.
  - Non-carriers caught in slam 1 most often (of 38 pulls): Wuschle 36,
    Vesemirr 36, Valanarr 34, Aelyssar 29, Angryde 26 (while not carrying),
    Morphinetime 23, Taranus 17, Angiê 17, Indris 16, Monkeydgarp 14.
  - A likely reason: the Fester Burst bubble (cast 34.6, lands 38.7) has
    everyone stacked 1.6s before slam 1 lands, and the two first slams land
    close together. **Not proven**: the slam's own impact point isn't in the
    log.
- **Second Coils, scored against the groups** (`plans/piian-2026-12-09.json`,
  18 pulls where the raid was still standing at 137.9s). Slam 3 is always
  west and slam 4 always east. After a Submerge pull (she sits east) west is
  the far soak; otherwise west is the near one.
  - **Egg carriers don't follow their group.** The regular carriers are
    Mattiseppo, Huibalast, Alfi and Iylenvur, each carrying in 12–14 of 18
    pulls. Carriers who were in a soak went west 46 times and east 27, with no
    single rule. Mattiseppo (G3, far) took the **near** soak in 13 of 14 and
    Huibalast (G2, near) took the **far** one in 13 of 13. Both are
    consistent, but the plan (confirmed 10 Dec) is that carriers take their
    own group's soak on the second Coils, so both count as wrong. Tanks
    aren't scored on either Coils.
  - **Non-carriers: 104 right, 58 wrong, 43 in neither soak** (Laradendusk on
    the tail accounts for 16 of the 43).
    - On plan: Indris 12/0, Piiaan 6/0, Morphinetime 5/0 (4 in neither),
      Aeonara 5/1.
    - **Same compass side every pull**, so right on one side and wrong on the
      other:
      - Monkeydgarp (G2) always west: left pulls 8/8, right pulls 1/9.
      - Angiê (G3) always east: left 6/6, right 1/9.
      - Backtospawn (G4) always east: right 10/10, left 1/8.
      - Wuschle (G1) always west: right 7/8, left 0/5.
      - Vesemirr (G1, tank) west: right 7/7, left 2/6.
      - Valanarr (G2) mostly west: left 6/6, right 3/7.
    - **Reversed:** Niydra (G1, far) took the near soak in 9 of 14.
  - Slam 4 was short more often on left pulls (5.2 soakers vs 6.9), which
    fits the side-followers. Fewer people were alive by then on left pulls,
    though (14 vs 17).
- Nobody got Soul Constrictor re-applied (0 refreshes all night), so the log
  can't show whether someone who already had it stood in the next slam anyway.

### Amp 1 against Method's target [log]

Method's target is the boss at **≤66% after amp 1** [guide]. Boss HP going into
the amp (136–139s) is 82–83% on the good pulls. After the heart window
(~166s):

| Pull | Pre-amp | After amp | Amp did |
|---|---|---|---|
| 40 | 82.6 | **70.6** | 12.0 |
| 25 / 26 / 28 / 31 | 82.3 / 83.3 / 82.1 / 81.8 | 74.4 / 74.6 / 74.5 / 73.1 | 7.6–8.7 |
| others reaching ~166 | 82–85 | 79–83 | 0.5–2.8 (the raid was already dead) |

So even the best pull was ~4.5% short of Method's target, and P1 itself (0–139s)
did 17–18%.

## Stage Two (seen only on pulls 25, 26, 28, 31, 34, 40)

[guide] unless marked. The raid splits to the two side platforms, with eggs
carried on both sides and the same collision rule. **Doomscale Warden**: kill
it before **Writhing Gestation** (1302950 → 1290990) turns nearby eggs into a
**Blightscale Clutch**. Interrupt **Malice** (1290779). **Grasping Fangs**
(1301117) tethers lead to **Blight Vein** (1311609, raid-wide and stacking on
Mythic; −25% on 2 Sep, 4s duration on 6 Oct). Doomscale Eggs go into the
cauldron. **Hatching Doom** (1306862) → **Ravenous Doomscale** (Dread Roar
1305775). Mythic adds Mass Gestation and Revenge (when one Weakened Doomscale
dies, the other gains haste and damage). Spawns per side: 12 (was 14). [log
for pull 40: 2 Wardens, 12 Clutches, eggs hatched at 264s into Ravenous
Doomscales, then a wipe at 275s.] **Dec 7 fix:** Stage Two Blightscale Spawn
couldn't be picked up after Hardened was removed on Mythic. That was a real bug
until 7 Dec, so it was fixed before this log.

### Tethers (Grasping Fangs), from the 13 Dec log

- Each Warden casts Grasping Fangs ~23s into Stage Two and tethers 3 players
  (debuff 1311611), the second Warden ~1.2s after the first: 6 tethers.
- A snap (the tether debuff coming off) puts **Blight Vein** (1311609, damage
  1317955) on the whole raid. It ticks on the snap and every 2s after; the
  debuff lasts 4s after the latest snap. Each snap inside that window adds a
  stack and resets the 4s, but the tick schedule stays on the first snap.
- So a group snapped together takes 3 ticks. If the last snap is ≥ 2s after
  the group's first, the 6s tick lands too, at full stacks (~700k). A snap
  more than 4s after the group's last starts a new debuff (3 more ticks).
- Team plan (Piian's Mid-Pressure): snap in two groups as tightly as possible,
  1/5 at first, then 2/4 (from pull 14 on 13 Dec; 3 and 9 were 1/5).
- A **second** Grasping Fangs (e.g. 247s on 13 Dec pull 3) only comes when a
  Warden lives too long: a damage / people-alive failure, not a tether one.
  Don't score its snaps.
- Who snaps in which group is a raid-leader call, so the log can't say who
  snapped in the wrong group. Score how tightly each group snapped, nothing more.
- Sides: groups 1 and 3 go left (west), 2 and 4 right (east); anyone else is
  a mistake. Malice: 2 casters per side, 8 kickers per side, no rotation, so
  report missed casts, not names. Small eggs: everyone carries (healers may
  skip to heal).

### Wardens, from the 13 Dec log

- Each Warden cycles about every 45s: Shadow Molt (~2s in), Writhing Gestation
  (Warden cast 1302950 ~8.5s in, again ~53s), Malice (1290779) right after it,
  Grasping Fangs (1301117) ~23s in and again ~73s if alive.
- Clutches spawn on **both** sides: each Warden's first Gestation makes ~2
  (right) / ~3 (left), and its second makes 2–6 more if it outlives it. Only
  the right side's Clutches cast Writhing Gestation, so count them from the
  hits on them (instance, own x, first hit), not from casts. (A first pass
  counted casts and wrongly said "all from the right"; fixed 14 Dec.) 13 Dec:
  79 Clutches, 42 left, 33 right, 4 first hit after both Gestations.
- Malice: a begincast with no cast = kicked. 1 of 19 went through.

### Necrotic Vapors (1286835), from the 13 Dec log

- A pull-long raid aura, not a Stage Two mechanic: every player, once a second
  from the pull, ~52k a tick; it doubles to ~108k as Stage Two starts (~170s)
  and stays flat. Nothing a player does changes it, so the page has no
  section for it; its Stage Two hits are only used as everyone's position.

### Stage Two eggs, from the 13 Dec log

- Plan: small eggs (stage-one rules: break the shell, pick up, no carrier
  within 3 yd of another) go to the cauldron at the centre of each side
  platform, dropped as a group; then the other corridor's eggs. The big egg
  (Doomscale Egg) is for the healers, once the small eggs are cleared.
- **Rancid Yolk (1312150) is not a cauldron marker.** The tooltip puts it on
  every Noxious Shell removal; the log agrees (every drop by a living carrier
  has it: 423 in stage one, 26 in stage two). A cauldron drop has to be
  told by where the carrier stood. No enemy-side buff/debuff was found that
  marks an egg going in.
- Four Doomscale Eggs begin **Hatching Doom** (1306862) the moment Stage Two
  starts (~174s): a 90s cast, so at ~264s each one still there hatches into a
  Ravenous Doomscale (Dread Roar). `stage_two()` keys off that begincast.
- Carrying a big egg is the **Doomscale Shell** debuff (1300312; 1300314 is
  its damage). **Defect: Weakened** (1303410, cast by the new Weakened
  Doomscale) means a big egg went into the cauldron: it comes 1.0s after the
  Doomscale Shell drop (13 Dec: pulls 9, 21, 24, 30). A drop with no Defect
  after it missed the cauldron (pull 24 Valanarr 259.1; pull 17 Morphinetime,
  after the wipe). The carrier's spot at a Defect drop fixes that side's
  cauldron. Planned for a healer after the small eggs are cleared; on 13 Dec
  it was grabbed early (Aelyssar, a DPS, on pull 24).
- Small-egg carries start ~225–245s, after both Wardens die (222–230s).
- Cauldrons (yd from arena centre, from the big eggs that went in): left
  (-114, 5), right (111, 10). Nothing marks a small egg going in; the page
  counts a living carrier's drop within 13 yd as at the cauldron.
- Stage-one tables used to count Stage Two carries too (fixed 14 Dec: carries
  stop at STAGE_ONE_END). 13 Dec soak rate 73% -> 81%.

## Nerf / hotfix timeline (Mythic-relevant)

From Blizzard's own hotfix posts (news/24296142, 24307310, 24315749). ✔ = the
9 Dec log agrees. Ula'tek's **Mythic health was never changed** (Heroic −15% on
6 Nov; LFR/N/H scaling).

| Date | Change | Diff. |
|---|---|---|
| 20 Aug | Spectral Coils needs 40% of the raid for minimum damage; damage-scaling fix | unstated / non-M |
| 20 Aug | Blight Vein damage scales with stacks (fix) | H/M |
| 25 Aug | Venomous Heart target location fixed for AoE; resets when nobody is alive in the room | all |
| 25 Aug | Calcified Corpse (S3) radiates massive raid damage (**buff**) | H/M |
| 26 Aug, 29 Sep | Mother's Wrath targeting fixes (raid-wide hit despite the tank being in the bubble) | all |
| 1 Sep | Killing a Wretch outside its Toxic Womb no longer submerges the Spectral Head | all |
| **2 Sep** | **Soul Constrictor 5s** ✔ ; Blight Vein −25% | M |
| 3 Sep | Caustic Waves can't be dodged by swimming under them | all |
| 9 Sep | Health backstops force the transition out of Rage of the Shackled | unstated |
| **15 Sep** | **S1 Blightscale Spawn 8 per wave (was 13)** ✔ ; S2 12 per side (was 14); intermission eggs 8 (was 14); Putrid Membrane 30s (was 1h); Stone Venom down | M (Stone Venom: all) |
| 21 Sep | Stone Venom −40%; Boiling Venom is now an Important Aura | all / M |
| **6 Oct** | **Caustic Waves: 3 waves per tail (was 7)**; Toxic Burn −30%; Spectral Coils −20% (H/M); S2: Warden's Protection −80%, Grasping Fangs −30%, Blight Vein 4s; S3 add health −20% | M unless noted |
| **6 Nov** | **Caustic Waves impact −32%, DoT −89%** ✔ (tooltip = log) ; Unchecked Rage −61%; Malice −45%; Virulent Spit −36%; **Falling Debris −77%**; **Noxious Splash −33% / DoT −84%**; **Putrid Membrane 20s** ✔ | M (Unchecked Rage: all) |
| 7 Dec | S2 Mythic: Blightscale Spawn can be picked up after Hardened (fix) | M |

Dates disagree slightly between sites: Wowhead has 5 Oct and mein-mmo 7 Oct
for the 6 Oct nerfs, and AccountShark labels the 7→3 waves change "H/M" where
Blizzard says Mythic only. Blizzard's text wins.

What this does to the guides:
- **Method Mythic (16 Oct)**: it predates 6 Nov. Its egg plan (8 carriers,
  mostly ranged with mobility, at most 2–3 melee, carriers never within 3 yd)
  still applies. Its damage numbers for waves, Splash, Debris and Malice read
  high. Its Soul Constrictor "6s" is wrong (5s).
- **Wowhead**: written for N/H, and the journal text is stale (Heart 200%, Rage
  41,670/tick). Use the log or the tooltip.
- **Icy Veins (30 Nov)**: current. "Spectral Coils now create more waves to
  dodge" on Mythic: check it against the tail pairs after each Coils cast.
- Unchanged by any nerf: 8 eggs per set, collision = Viper, wave on egg = Viper,
  boss health, and the P1 timer.

## Where the night died — first pass [log]

| Killing blow | Deaths | Among the first 3 deaths of a pull |
|---|---|---|
| Melee | 198 | 26 (mostly the end-of-pull collapse) |
| Putrid Membrane | 91 | 6 |
| Caustic Waves | 89 | **31** |
| Necrotic Vapors | 74 | 9 |
| Fester Burst | 56 | 10 (players outside the bubble) |
| Spectral Coils | 48 | 10 |
| Rage of the Shackled | 26 | 1 |
| Mephitic Thrash | 19 | 8 |
| Noxious Shell | 17 | 3 |

So: the waves kill people early, the Viper's Putrid Membrane plus Vapors
grind the raid down after the second egg set, and the amp starts short-handed.

## Stats that matter

✅ = measurable now and verified above. ⚠️ = should work, not built yet.
❓ = needs a new fetch or more research.

### The eggs (main wall)
1. ✅ **Vipers per pull and per egg set**, from Blightscale Viper actor
   instances (first damage taken). Set 2 at 110–125s is the headline.
2. ⚠️ **Cause of each Viper**: Splash (who collided with whom), wave on a
   carrier (who), or egg still on the floor. The floor case needs egg
   positions or Blightscale Spawn deaths/despawns.
3. ✅ **Pickup timing per set** (Noxious Shell applydebuff): who was still
   picking up at 109–115s, against the 113.0 wave.
4. ⚠️ **Carrier roster per set**: carried by whom, back-to-back carries (Rancid
   Yolk), and Noxious Shell damage taken.
5. ⚠️ **Shell break time** (Hardened gone) per egg, against Method's DoT plan.
6. ⚠️ **Putrid Membrane damage and stacks** after each hatch.

### The rest of P1
7. ✅ **Caustic Waves hits per player** (impact 1292403, avoidable), split by
   cast (tail pairs vs the big 50s and 107s casts).
8. ✅ **Spectral Coils soakers per slam** from the hit size (formula above),
   who soaked which (Soul Constrictor), and who followed side vs near/far on
   the second Coils. The target is ≥8 on every slam.
9. ⚠️ **Fester Burst: who was outside the bubble**, and the Wretch's enraged
   state and lifetime (kill before the 3rd burst).
10. ✅ **Mother's Wrath fails** (1301122) and Stone Venom stacks / tank swaps.
11. ⚠️ **Toxic Incubation blockers** and Toxic Burn stacks.
12. ⚠️ **Mephitic Thrash DoT recipients**, once the 35 yd question is settled.
13. ✅ **Amp 1**: boss HP before and after, damage into the Heart vs the body,
    per player (reuse the heroic `boss_damage()` and heart window code).
14. ⚠️ **Necrotic Vapors stacks over time** and raid HP, to show when a pull
    became unhealable.
15. ⚠️ **Rawlings and Wretches**: time alive, and Acidic Expulsion casts (an
    add that lived until it enraged).

### Every phase
16. ⚠️ **What ended each pull**: one cause per pull from the first deaths,
    reusing the heroic `downs()` / `solo_downs()`.
17. ⚠️ **Defensives, healthstones and potions** (heroic `mitigation()`), with
    pressure windows moved to the Coils slams, the amp and post-hatch Putrid
    Membrane.

## Open questions before building

- **Floor-egg hatches**: can we see an egg on the ground being hit (a
  Blightscale Spawn death, or a Viper spawning at a Spawn's last position)?
  That would close the 60 unexplained Vipers.
- **Mephitic Thrash DoT**: the whole raid or only players beyond 35 yd? Check
  the positions of the debuffed players against Gore Rattle.
- **Heart multiplier on Mythic**: measure same-player damage to the Heart vs
  the body during the window.
- **Who blocks Toxic Incubation** in our plan, and does a block spawn waves on
  Mythic? Ask the raid or check the POV video (Aeonara).
- **Does the relocation side matter** (left vs right) for wave direction or the
  Viper count?
- The ids differ from the guides for Toxic Womb (1303620 vs 1310738), Toxic
  Incubation (1299759 vs 1299757) and every NPC. Key `spells.py` off names, as
  the heroic builder does.

## Two Vipers is the wipe (team rule, 14 Dec)

One Viper can be burned down (Bloodlust, focus); two up at once is death. The
Mythic builder ends a pull the moment a second Viper is up while another is
still alive, if that is earlier than the death run. A Viper is up from its
first hit (on it or by it) until it dies; the log has a death for only ~4 of
123 Vipers, so most end 1s after they were last seen (`VIPER_GONE`). On 13 Dec
this ended 24 of 31 pulls, most around 2:00 when the second egg set breaks.
