# CLAUDE.md

Working notes for AI assistants editing this repo. Keep this short — the code is
the source of truth; this file just orients you so you don't have to re-read
everything every time.

## What this is

A stats site for the **Low Pressure** WoW Discord. Pulls events from
raid-helper.xyz every 15 min, cross-references them with Warcraft Logs reports
(rosters, fights, playerDetails), and serves a TypeScript dashboard.

Two Railway services share one Postgres: an `archiver` cron and a `web` service.
See `README.md` for the deploy layout.

## Architecture in one paragraph

`archive.py` (cron) → upserts raid-helper events to `events`, then
`enrich_wcl_auto.py` pulls WCL reports into `wcl_reports` and tries to match
each to a raid-helper event by start-time proximity. `serve.py` exposes JSON
APIs that merge `events` with synthesized "gap-fill" events from orphan WCL
reports (`wcl_synthesis.py`) and apply admin overrides (`event_overrides`,
`wcl_report_overrides`). The TS frontend in `frontend/` consumes those APIs and
renders ~20 chart cards across five sections.

## Code map

- `archive.py` — cron entrypoint. Calls raid-helper, then WCL enrichment.
- `enrich_wcl_auto.py` — the WCL enrichment driver used in production.
  Other `enrich_wcl_*.py` files are earlier ad-hoc scripts; prefer editing
  `_auto` unless you specifically need the one-off behaviour.
- `wcl.py` — OAuth + GraphQL client. Canned queries at the bottom.
- `wcl_synthesis.py` — orphan-WCL-report → synthetic-event logic, ilvl map,
  effective report→event link resolution. Also holds the hard-coded
  `EXCLUDED_CODES` set (false-positive WCL reports). Admin DB exclusions are
  unioned with this set in `all_excluded_codes()`.
- `boss_progression.py` — boss kill/wipe aggregation and per-event first kills.
  `MIN_ATTEMPTS = 50` filters out M+ / non-LP encounters that leak into raid logs.
- `character_progression.py` — first kills attributed to a character (or alt list).
- `reports.py` — one-off report pages: reads `reports/index.json`, renders the
  `/reports` index, serves `reports/<slug>.html` verbatim. Adding a report is a
  file plus an index row — no code change, nothing generated at request time.
- `report_ux/` — `ux.js` + `ux.css`, appended to every report when it is served
  (`reports.report_page`): find me, sortable tables, section links, contents,
  copy a section as an image (renderer vendored in `report_ux/vendor/`, served
  at `/reports/_ux/` by `serve.py` and loaded on the first click).
  Changes here reach all published reports without a rebuild. Keep it to things
  that are safe on every builder's markup; layout that needs the data goes in
  the builders.
- `report_builders/<name>/` — regenerates a specific report page from a WCL
  report code: `fetch.py` (cached API pulls), `analyze.py` (the numbers),
  `render.py` (payloads + prose tokens into `template.html`), `build.py` (CLI).
  Run it again for the next prog night on the same boss rather than editing HTML.
  Every `build.py` passes its pull -> fight map to `report_builders/pull_links.py`
  so `report_ux` can link each "Pull" column to the fight on Warcraft Logs; a new
  builder should do the same.
- `report_builders/base.css`, `base.js` + `page.py` — the house look and drawing
  helpers every builder shares (fonts, palette, tiles, tables, section heads;
  `mk`, `txt`, `esc`, `tip`, `hook`). A template opens its `<head>` with
  `__SHARED_CSS__` and its main `<script>` with `__SHARED_JS__`
  (`page.with_shared` fills both) and holds only its own rules and functions.
  Change the look in `base.css`, then rebuild. `nekzali` and `rouse_spawns` are
  deliberate one-offs and keep their own.
- `report_builders/recipes.json` + `scripts/rebuild_reports.py` — every published
  report's build arguments, and a script that rebuilds them all into a scratch dir
  and says which changed only in look and which changed numbers. Use it after a
  template change; `--publish` copies the look-only ones. Add a recipe row when
  you publish a new report.
- `report_builders/night_compare.py` — the verdict line and "since last night" strip
  at the top of a report (Coiled Mythic, Ula'tek HC and Mythic). It finds the
  previous night of the same team in `recipes.json`. Compare rates over the thing
  that causes the event (explosions per Blighted Sever, stage-one waves per wave),
  never per pull: a night that gets further has longer pulls and would look worse.
- `serve.py` — FastAPI routes. The `StaticFiles` mount at `/` is last so
  named routes (`/api/*`, `/admin`, `/legacy`, `/health`) win.
- `admin.py` + `admin.html` — token-gated overrides UI/API.
- `raiders.py` — a page per raider, on the admin page only. It reads the numbers
  out of the published report pages; `admin.may_see_raiders` is the one access
  check. Never import it from, or link to it on, anything public.
- `db.py` — schema + queries. Schema is idempotent (`CREATE TABLE IF NOT EXISTS`
  + `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`). `ensure_schema()` runs on web
  startup and at the top of `archive.py`.
- `analyze.py` — the old Plotly page served at `/legacy`. Don't extend it; new
  charts go in `frontend/src/charts/`.

Frontend (`frontend/src/`):
- `main.ts` — page composition, modal, search.
- `api.ts`, `normalize.ts`, `state.ts`, `types.ts`, `theme.ts`, `icons.ts`, `format.ts`.
- `charts/*.ts` — one file per chart card. Observable Plot + D3.

## Conventions worth knowing

- **Python 3.13.** `psycopg` v3 with `dict_row`. Connections via `db.connect()`,
  always inside `with` blocks.
- **JSONB everywhere.** Raw raid-helper and WCL payloads are stored verbatim in
  JSONB columns. Parsing happens at read time so we can re-derive things
  without re-fetching.
- **Idempotent upserts.** Both archive and enrichment are designed to be safely
  re-run. `ON CONFLICT DO UPDATE` with `COALESCE(EXCLUDED.x, target.x)` so
  partial failures don't wipe out previously-fetched data.
- **Override priority:** `event_overrides.wcl_codes[]` > `wcl_report_overrides.forced_raid_id` >
  `wcl_reports.raid_id` (auto-matched). See `wcl_synthesis.effective_report_links()`.
- **Excluded codes** come from two places: the `EXCLUDED_CODES` set in
  `wcl_synthesis.py` (hard-coded historical false positives) and
  `wcl_report_overrides.excluded = TRUE` (admin-managed). Use
  `all_excluded_codes(conn)` to combine them.
- **Season / patch tables** live on the frontend (`normalize.ts`). The one
  exception is `SEASON_START_TS` in `wcl_synthesis.py`, which gates gap-fill
  and raid-zone detection at the SQL level.
- **Raids are auto-detected.** `wcl_synthesis.lp_zone_names()` treats a WCL
  zone as LP raid content once it has ≥ `MIN_ATTEMPTS` raid-difficulty pulls
  this season (plus the `LP_ZONE_SEED` safety list). `/api/bosses` carries
  each boss's `zone`, and `registerAutoRaids` in `normalize.ts` builds raid
  groups for encounters no manual `RAIDS` entry claims. A new raid therefore
  needs **zero config**; add a `RAIDS` entry only to curate (split a shared
  zone like VS / DR / MQD, control boss order, or rename).
- **Tests.** `uv run --frozen --with 'playwright==1.57.0' python -m pytest -q`; the
  database tests start their own throwaway Postgres. Before a push, follow
  `.claude/skills/verify/SKILL.md`.

## Design rule: no horizontal scroll

No chart or table, on a report page or the dashboard, may scroll sideways on a
desktop screen (1920px wide). The scroll bar is hidden until you hover, so
columns off to the right go unseen, and a chart that scrolls can't be
screenshotted in one image. A `.tblwrap{overflow-x:auto}` is a phone fallback,
not a way to fit a wide table on a desktop.

When a table is too wide, in this order: let headers wrap
(`th{white-space:normal;vertical-align:bottom}`), shorten the labels, tighten
padding on grid/heatmap columns, drop or merge columns, split it in two, or
turn it around (players as columns, or a per-pull table into a `<details>`
list). Never shrink the font below the page's table size to make it fit.

Check every report you build or rebuild before publishing:

```bash
uv run --with 'playwright==1.57.0' python scripts/check_overflow.py reports/<slug>.html
```

It opens the page as served (with `report_ux/`), every tab and `<details>`, at
1920px and fails on anything that scrolls or is cut off. With no arguments it checks all of `reports/`.

## Design rule: the text above a chart

Readers skip a paragraph above a table, so don't write one. Every section head
has three parts, each optional, in this order:

1. **The result** (`<p class="lede">`): one or two short sentences with the
   headline number in bold. What happened, not how it was measured. Don't
   repeat what the table's totals row already shows.
2. **The column key** (`<dl class="defs">`): one line per column or term a
   reader needs to read the table. Each term is spelled exactly as its
   column header.
3. **How it's counted** (`<details class="how">`, collapsed): how things are
   detected in the log, the cut-offs and the caveats, as short bullets. Keep
   it all: it's collapsed, not cut.

`report_builders/ulatek_mythic/template.html` is the reference; copy its markup. The CSS for `p.lede`, `dl.defs` and `details.how` is in `base.css`. A table
that explains itself gets no text at all.

## Rates in per-player tables

Mark the markup and `report_ux` draws the rest: `th data-bar="lower"` (or
`"higher"`: which way is better) puts a bar behind each number in that column;
`th data-med` is a median-only column; `table data-median` adds a pinned median
row (tanks left out; `data-median="dps"` keeps damage dealers only). A rate
over too small a sample gets `td class="few"` with a `title` saying the n: it
is shown muted, with no bar, and stays out of the median. Don't add a second
bar where the builder already draws one (`span.bar`).
A table with a `data-bar="lower"` column ranks failures, so `report_ux` opens
it in role order (tanks, healers, damage), then by name; a header click still
sorts by the rate. Don't pre-sort such a table worst-first expecting it to stick.

## Writing numbers

`report_ux` writes a zero count as a muted `·` and "not applicable" as `–` (en
dash), and pads a column of decimals to one precision (`0%` beside `12.5%`
becomes `0.0%`; it never rounds). Builders may write `0` and `—`; new ones
should write `·` and `–` themselves. A cell with markup in it is left alone.

## Common edits

- **Add a chart:** new file under `frontend/src/charts/`, import + call in
  `main.ts` inside the appropriate `section(...)` block. If it needs new data,
  add a route in `serve.py` and a fetcher in `frontend/src/api.ts`.
- **Adjust filters:** logic lives in `state.ts` (store) and the chart files
  (they each consume `filterStore.state`). The chip UI is in
  `renderGlobalFilters` in `main.ts`.
- **Add a season/patch:** edit `SEASONS` / `PATCHES` in
  `frontend/src/normalize.ts`. The frontend only renders chips for entries that
  have data, so you can add future seasons safely.
- **Add a raid:** usually nothing — new WCL zones are auto-detected (see
  Conventions). Optionally add a `RAIDS` entry in `normalize.ts` to curate
  boss order / naming, and title patterns for pre-raid signup events.
- **Mark a WCL log as not-LP:** prefer the `/admin` UI (`wcl_report_overrides`).
  Only add to the hard-coded `EXCLUDED_CODES` set if it's an early/bootstrap
  case you want to ship in code.
- **Re-link a misattributed WCL log:** admin UI → set `forced_raid_id` on the
  WCL report, OR set `wcl_codes[]` on the target event override.
- **New WCL field:** add the column with `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`
  in the `SCHEMA` block, extend the query in `wcl.py`, persist in
  `enrich_wcl_auto._enrich_one()`. The `ON CONFLICT` `COALESCE` pattern means
  old rows get backfilled lazily on next refresh.

## Gotchas

- The two-stage Dockerfile means **frontend changes require a rebuild** to
  appear in the deployed `web` service. For local dev use `npm run dev` in
  `frontend/`.
- `serve.py`'s static mount at `/` swallows unknown paths — when adding a new
  API route, name it under `/api/...` so it isn't shadowed.
- `_unwrap_player_details` in `enrich_wcl_auto.py` and the inline unwrap in
  `wcl_synthesis._synthesize_signups_from_player_details` exist because WCL inconsistently nests
  `playerDetails` under `{data: {playerDetails: {...}}}`. If you touch
  player-details handling, unwrap defensively.
- Boss attempt counts (`MIN_ATTEMPTS = 50`, now in `wcl_synthesis.py`) and roster size filters
  (`8 ≤ size ≤ 50` for progression, `8 ≤ size ≤ 40` for gap-fill candidates)
  are heuristics tuned to keep M+ and pool-log noise out. Adjust together if
  you adjust at all.
- `wcl_synthesis.SEASON_START_TS` is a Unix timestamp constant; update it when
  the next season starts so gap-fill stops pulling old logs.
