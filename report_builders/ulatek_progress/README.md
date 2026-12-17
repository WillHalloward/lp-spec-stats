# Mythic Ula'tek progress page

```bash
python -m report_builders.ulatek_progress.build --out /tmp/preview.html
python -m report_builders.ulatek_progress.build --publish
```

Compares every Mythic Ula'tek night of one team (`--team`, default Piian's
Mid-Pressure) side by side. The nights are that team's `ulatek_mythic` rows in
`../recipes.json` (code, date, plan, slug), so there is no second list to keep:
after a new prog night, publish its night page and recipe row, then rebuild
this one. It keeps one slug, `ulatek-mythic-progress`, dated by the latest night.

Each night runs through the night page's own `Analysis`, `render.tables` /
`tokens` and the `_rates` of its "since last night" strip, so the two pages
agree. Wipe causes use the night page's `egg_tools` (why each egg broke).

Everything that grows with the size of a night is a rate (per pull, egg,
minute alive, cast or round); only what happened before each wipe counts.

Sections: every pull (how long it lived, coloured stage one / heart window /
stage two), the checkpoint funnel (`CHECKPOINTS` in `analyze.py`: the Coils,
the relocation, the second set's wave, the heart, stage two, the tethers, the
second Gestation, the big eggs' hatch), the night-by-night table, what ended
the pulls (where, then what: two Vipers up by how the eggs broke, an egg then
deaths, or the top killer of the wipe's first four deaths), deaths before the
wipe, and a player table with a picker.

Not comparable across nights, and shown as such: tethers and sides are scored
only on nights whose plan has them (from 13 Dec); the second-Coils rule changed
on 10 Dec, so only the first Coils is compared; stage-two rates over fewer than
`FEW_S2` pulls or rounds are greyed with no arrow.
