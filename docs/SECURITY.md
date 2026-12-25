# Security

What this site protects, from whom, and what needs no extra care. Written for people
and AI assistants who change the code. Describes the code as it is; when a change makes
a line here wrong, change the line in the same commit.

## What we protect

- **The numbers.** They are about real people. A wrong or tampered number does more
  harm here than an hour of downtime.
- **People who didn't ask to be on the site.** A raw combat log names everyone who was
  near the player, not only the raid.
- **User ids** from raid-helper. They stay in the database; public replies number the
  people instead (`_number_people` in `serve.py`).
- **The raider pages** (`raiders.py`), which gather one person's mistakes over time.
- **Pages from a raid that isn't over**, until the raid leader makes them public.
- **The keys:** `DATABASE_URL`, `ADMIN_TOKEN`, `LIVE_KEY`, and the raid-helper, Warcraft
  Logs and image service keys.

## Who can reach what

| Who | Can reach |
|---|---|
| Anyone | The dashboard, `/reports`, `/legacy`, `/health`, the read-only `/api/*` routes, and this repo with its whole history. `/admin` itself is only an empty login page. |
| Someone with a private live link | That one page and its newer versions, read only. |
| The raid leader's PC, with `LIVE_KEY` | `/api/live/*`: store, show, hide and restore live pages. Not the admin routes, and not a report that is a file in `reports/`. |
| An admin, with `ADMIN_TOKEN` | `/api/admin/*`: the overrides and the raider pages. Every one of these routes checks the token before it looks anything up, and an address with too many wrong ones has to wait a few minutes. |
| Someone who can push to `master` | Everything: the code runs with all the keys. |

Without `ADMIN_TOKEN` or `LIVE_KEY` on the server, the routes that need it are closed.

**Private live links** hold a long random secret, and the database keeps only its hash.
A link works until it is cancelled (`DELETE /api/live/<slug>/link`) or replaced by a
new one, so cancel it when the raid is over. Making a page public doesn't cancel it.

## What is trusted, and what isn't

- **Trusted:** code in this repo, including the scripts inside the pages in `reports/`.
  Those run on the same site as the admin page, so only put pages there that were built
  or read through here.
- **Not trusted:** event titles, names and notes from Discord, everything from Warcraft
  Logs, and everything in a request. Escape it in HTML (`html.escape`, `esc()`) and pass
  it to SQL as a parameter, never as part of the query text.
- **Not trusted, even with the right key:** the HTML of a live page. It is always shown
  in a sandbox, where it can't read the admin token or call the API. Keep
  `PAGE_POLICY` in `live_pages.py` at least that strict.

## Rules

1. **A push to `master` goes live by itself**, usually within a minute or two, for the
   website and the archiver. Follow `.claude/skills/verify/SKILL.md` first. The way back
   is `git revert` and a new push, never a force-push.
2. **The repo is public, and so is its history.** Deleting something in a later commit
   doesn't take it back. A key that was pushed must be replaced.
3. **Raw logs never go into the repo**, and neither do pieces of them in tests, examples
   or commit messages. Tests use made-up names and numbers.
4. **Keys are never printed, logged or committed.** They live in `.env` (ignored by git)
   and in Railway's variables. `.env.example` holds placeholders only.
5. **No AI session connects to the production database**, not even to read. Tests and
   local checks start their own throwaway Postgres on 127.0.0.1.
6. **Raider pages stay behind the login.** Nothing public imports `raiders.py` or links
   to it; `admin.may_see_raiders` is the one place that decides who gets in.
7. **A new route that changes something, or shows something not already public, needs a
   key check** and a test that it says no without one.

## Not a concern

No need to hide these, ask about them or add protection for them:

- Raiders' character names, classes and numbers on published reports. The reports are
  meant to be read, and the logs behind them are on Warcraft Logs.
- Warcraft Logs report codes, boss and spell ids, the guild id, the Discord server id and
  the site's address.
- The list of routes, the table layout and the way things are counted. Safety never
  depends on the code being secret.
- Names, tokens and keys in `tests/`. They are made up.
- Reading public pages on the live site to check a deployment.
