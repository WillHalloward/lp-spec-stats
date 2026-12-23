"""Build the Twin Fangs report page for one Warcraft Logs report.

    python -m report_builders.twin_fangs.build --report gfvXpCWVRj43anTH \
        --date 2026-11-05 --night "Piian's Mid-Pressure progression night" --publish

--publish writes it into reports/ and adds (or updates) its row in
reports/index.json; without it the HTML goes to --out for a look first.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
from pathlib import Path

from .analyze import Analysis
from .render import night_summary, payloads, render, tokens
from ..pull_links import with_pull_links

REPO = Path(__file__).resolve().parents[2]
REPORTS = REPO / "reports"

# Where the pages are served from, for the absolute URLs link previews need.
SITE = os.environ.get("REPORT_SITE_URL", "https://low-pressure-stats.halloward.com").rstrip("/")

NAV = """<nav class="report-nav">
  <a href="/reports">&larr; Reports</a>
  <span>Low Pressure</span>
  <a href="https://www.warcraftlogs.com/reports/{code}">Warcraft Logs</a>
</nav>
"""
NAV_CSS = """<style>
/* Strip tying the report back to the site it is served from. */
.report-nav{display:flex;gap:18px;align-items:center;justify-content:center;
  background:#070912;color:#8b95ad;font-family:"IBM Plex Mono",ui-monospace,monospace;font-size:12px;
  padding:10px 16px;border-bottom:1px solid #1c2438}
.report-nav a{color:#8b95ad;text-decoration:none}
.report-nav a:hover{color:#e0a526}
.report-nav span{color:#e0a526;letter-spacing:.12em;text-transform:uppercase}
</style>
"""


def social(title: str, description: str, url: str) -> str:
    """OpenGraph tags, so a pasted link unfurls into something readable.

    Discord, Slack and the rest read these out of the served markup and run no
    JavaScript, so everything they show has to be here. `theme-color` is what
    Discord draws the coloured stripe from.
    """

    def esc(v: str) -> str:
        return html.escape(v, quote=True)

    tags = [
        ("og:type", "article"),
        ("og:site_name", "Low Pressure"),
        ("og:title", title),
        ("og:description", description),
        ("og:url", url),
        ("twitter:card", "summary"),
        ("twitter:title", title),
        ("twitter:description", description),
    ]
    out = f"<title>{esc(title)}</title>\n"
    out += f'<meta name="description" content="{esc(description)}">\n'
    out += '<meta name="theme-color" content="#e0a526">\n'
    for key, value in tags:
        attr = "property" if key.startswith("og:") else "name"
        out += f'<meta {attr}="{key}" content="{esc(value)}">\n'
    return out + f'<link rel="canonical" href="{esc(url)}">\n'


def standalone(inner: str, code: str, *, title: str, description: str, url: str) -> str:
    """Wrap the page body in a document the site can serve directly."""
    cut = inner.index('<div class="wrap">')
    head, body = inner[:cut], inner[cut:]
    # the template carries a fixed <title>; this report's own name replaces it
    head = re.sub(r"<title>.*?</title>\n?", "", head, count=1, flags=re.S)
    return (
        '<!doctype html>\n<html lang="en" data-theme="dark">\n<head>\n'
        '<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '<link rel="icon" type="image/svg+xml" href="/favicon.svg">\n'
        + social(title, description, url)
        + head
        + "<style>img{max-width:100%}[hidden]{display:none!important}</style>\n"
        + NAV_CSS
        + "</head>\n<body>\n"
        + NAV.format(code=code)
        + body
        + "\n</body>\n</html>\n"
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--report", required=True, help="Warcraft Logs report code")
    ap.add_argument("--date", help="night's date, YYYY-MM-DD (default: the report's own start date)")
    ap.add_argument(
        "--night", default="raid night", help='phrase for the intro, e.g. "Ragz Raiders progression night"'
    )
    ap.add_argument("--slug", help="file name under reports/ (default: <boss>-<difficulty>-prog-<date>)")
    ap.add_argument(
        "--title",
        help="title for the reports index (default: <boss> <difficulty> \u2014 the prog night in numbers)",
    )
    ap.add_argument(
        "--team", help="team name, added to the index title and summary when two teams raid the same night"
    )
    ap.add_argument("--summary", help="summary line for the reports index (default: the standard one)")
    ap.add_argument("--encounter", type=int, help="encounter id, if the report holds more than one boss")
    ap.add_argument("--difficulty", type=int, help="3 normal, 4 heroic, 5 mythic")
    ap.add_argument("--kick-plan", type=Path, help="JSON kick assignments for the night (see plans/)")
    ap.add_argument("--previous", help="report code of the last night on this boss, for the comparison at the top")
    ap.add_argument("--previous-date", help='how to name that night, e.g. "5 November"')
    ap.add_argument("--out", type=Path, help="write the HTML here instead of publishing")
    ap.add_argument(
        "--publish", action="store_true", help="write into reports/ and update reports/index.json"
    )
    args = ap.parse_args()

    a = Analysis(args.report, args.encounter, args.difficulty)
    plan = json.loads(args.kick_plan.read_text()) if args.kick_plan else None
    payload, raw = payloads(a, plan)
    start = dt.datetime.fromtimestamp(a.meta["startTime"] / 1000)
    date = args.date or start.strftime("%Y-%m-%d")
    date_long = dt.datetime.strptime(date, "%Y-%m-%d").strftime("%d %B").lstrip("0")
    prev = night_summary(Analysis(args.previous, args.encounter, args.difficulty)) if args.previous else None
    tok = tokens(
        a, payload, raw, date_long=date_long, night_title=args.night,
        prev=prev, prev_date=args.previous_date or args.previous,
    )
    page_html = render(payload, tok)
    page_html = with_pull_links(page_html, args.report, {n: f for f, n in a.pull_no.items()})

    boss_slug = "".join(c.lower() if c.isalnum() else "-" for c in tok["boss"]).strip("-")
    slug = args.slug or f"{boss_slug}-{tok['difficulty'].lower()}-prog-{date}"
    # the page and the index row say the same thing, so a link preview and the
    # reports list cannot drift apart
    team_bit = f" — {args.team}" if args.team else ""
    angle = "the night it died" if tok["killed"] else "where the pulls broke"
    row_title = args.title or f"{tok['boss']} {tok['difficulty']}{team_bit} — {angle}"
    row_summary = args.summary or (
        (f"{args.team}, " if args.team else "")
        + f"{tok['pulls']} {tok['difficulty']} pulls on {tok['boss']}: "
        "every pull on one clock, who kicked which Broodling and who had a kick ready when one "
        "went off, globule soaks and where the Eternal Venom stacks came from, the Feast founts, "
        "the snakes, and the deaths before each wipe."
    )
    doc = standalone(
        page_html,
        args.report,
        # both nights on a boss share the index title, so the page's own title
        # carries the date to tell browser tabs and link previews apart
        title=f"{tok['boss']} {tok['difficulty']}: {angle} ({args.team + ', ' if args.team else ''}{date_long})",
        description=row_summary,
        url=f"{SITE}/reports/{slug}",
    )

    if args.publish:
        path = REPORTS / f"{slug}.html"
        path.write_text(doc, encoding="utf-8")
        index_path = REPORTS / "index.json"
        rows = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else []
        row = {
            "slug": slug,
            "title": row_title,
            "date": date,
            "kind": "prog night",
            "summary": row_summary,
            "source": f"https://www.warcraftlogs.com/reports/{args.report}",
        }
        old = next((r for r in rows if r.get("slug") == slug), {})
        rows = [r for r in rows if r.get("slug") != slug]
        rows.append({**old, **row})
        rows.sort(key=lambda r: r.get("date", ""), reverse=True)
        index_path.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"wrote {path} ({len(doc):,} bytes) and updated {index_path.name}")
    else:
        out = args.out or Path(f"{slug}.html")
        out.write_text(doc, encoding="utf-8")
        print(f"wrote {out} ({len(doc):,} bytes)")


if __name__ == "__main__":
    main()
