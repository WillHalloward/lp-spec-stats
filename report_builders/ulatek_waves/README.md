# Mythic Ula'tek waves page

```bash
python -m report_builders.ulatek_waves.build --out /tmp/preview.html
python -m report_builders.ulatek_waves.build --publish
```

Every stage-one Caustic Waves cast over one team's Mythic Ula'tek nights (the
team's `ulatek_mythic` rows in `../recipes.json`, as on the progress page), the
patterns they follow, a map of each wave with the hits it did, and hits and
wave-hatched eggs per wave. One slug, `ulatek-mythic-waves`; rebuild after a
new prog night is published.

## What the log shows

- Each wave cast (enemy `Casts` with `includeResources`, the night page's
  `my_ecasts_pos` cache) logs its caster's x/y and `facing`. Tail waves
  (1298570) come from Gore Rattle tails on 8 fixed spots ~55 yd out; the big
  casts at 56s and 113s are a tail (1311807) plus Ula'tek (1319282).
- **Direction = −facing/100 radians** (east 0, counter-clockwise). With that,
  every caster points into the platform and hits sit on the lines; +facing and
  ±90° offsets don't fit.
- **Two things fix every wave:** the opening pair at 38s (SW+W or E+NE) sets
  38–69s; Ula'tek's relocation side (Submerge = east) sets 113–157s. Within a
  variant each slot's spots and directions never change (`patterns()` counts
  pulls that break it; a pull that ended mid-cast logging one tail of a pair
  still fits). The page shows three sets: up to 70s, 113–132s, and the burn
  (144s and 157s, after Rage of the Shackled at 139s, with Falling Debris). The
  burn waves repeat the 116s and 126s facings of that side but get their own maps.
- **Aim:** the tails at 59, 69, 116, 126, 144 and 157s face exactly where
  Ula'tek stands (start spot before 77s, her new side after); the big tail
  faces the centre; 38s and 132s face neither (`aims()`).
- **Shape (19 Dec, from a player's POV and the log):** a tail sends 3 waves at
  once out of 5 possible lanes, towards the tail spots across from it (`FAR`:
  the opposite spot and the two either side, 22.5° apart from the tail). It
  faces the one nearest Ula'tek. Lines to those spots fit the hits better than
  the same lines turned 8–11°, and no tail's hits ever land on more than 3 of
  its 5 lanes, but which 3 fire is not in the log. Ula'tek's half of the big
  cast is a wall (`WALL` yd either side of her facing, read from her hits that
  land before any tail wave can) swept one way or the other with a gap at each
  end; the direction isn't logged. Every wave hit is logged with Ula'tek as its
  source, so the tail can't be read off the hit.
- **Recordings tried, 19 Dec:** the raid's POV videos were matched to the log
  (camera fitted from on-screen nameplates against logged positions, green
  wave fronts tracked along each lane, with turned lanes as a control). It
  found real waves above the control rate but saw only ~13% of lanes the log
  proves carried a wave (they cross the raid's spell effects), so it could not
  say which 3 fired. Not part of the builder.

## Rules

- A hit (alive, before the wipe, stage one) is "on a lane" within `LANE` yd
  of a lane of a wave cast in the 9s before it (inside the wall for
  Ula'tek's); a hit that fits a tail lane and the wall is the tail's.
  Otherwise it is filed under
  the latest cast before it. 27 hits have no cast before them (10–20s).
- A wave-hatched egg is the night page's `fate == "wave"` carry matched to the
  carrier's attributed hit within `FATE_TOL`.
- Hits per pull are over pulls whose wipe hadn't started at that slot.
