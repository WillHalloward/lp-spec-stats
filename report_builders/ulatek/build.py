"""Build the report page for one Warcraft Logs report.

    python -m report_builders.ulatek.build --report 8Tt6dBX3GkZwNC4Y \
        --date 2026-09-10 --night "Ragz Raiders progression night" --publish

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
from .render import render, tokens
from ..pull_links import with_pull_links
from ..night_compare import Metric, previous_recipe, since_html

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


def _boss_min(a: Analysis) -> float:
    return sum(f["endTime"] - f["startTime"] for f in a.fights) / 60000


def _rates(tok: dict, boss_min: float) -> dict:
    f = lambda k: float(str(tok[k]).replace(",", ""))
    return {
        "best": None if tok.get("kill_pull") else f("best_pct"),
        # stage-one waves per wave cast: longer pulls see more waves, and stage two's
        # land far more often, so a night that gets further would look worse
        "wave": 100 * tok["wave_nontank_p1"] / tok["wave_casts_p1"] if tok["wave_casts_p1"] else None,
        "wave_deaths": 100 * tok["wave_deaths_p1"] / tok["wave_casts_p1"] if tok["wave_casts_p1"] else None,
        # solo deaths pile up with time on the boss; raid damage with raid size
        "early": 10 * tok["early_deaths"] / boss_min if boss_min else None,
        "burn": f("w1_avg") / tok["raiders"] if tok["raiders"] else None,
        "heavy": f("heavy_time_pct"),
    }


def since(tok: dict, a: Analysis, args, date: str) -> str:
    """Verdict and the strip against the previous night of this team (recipes.json)."""
    prev = previous_recipe("ulatek", date, args.team, args.difficulty)
    if not prev:
        return ""
    code, date, pargs = prev
    g = lambda k: pargs[pargs.index(k) + 1] if k in pargs else None
    pa = Analysis(code, int(g("--encounter")) if g("--encounter") else None,
                  int(g("--difficulty")) if g("--difficulty") else None)
    pt = tokens(pa, pa.build(), date_long="", night_title="")
    c, p = _rates(tok, _boss_min(a)), _rates(pt, _boss_min(pa))
    head = (f"The kill, on pull {tok['kill_pull']}." if tok.get("kill_pull")
            else f"Best pull <b>{float(tok['best_pct']):.1f}%</b>, pull {tok['deep_pull']}.")
    return since_html([
        # label, previous, this night, better, unit, digits, no-change floor, a big swing
        Metric("Best pull", p["best"], c["best"], "lower", "%", 1, 0.5, 10),
        Metric("Stage-one non-tank hits per 100 waves", p["wave"], c["wave"], "lower", "", 0, 5, 30),
        Metric("Stage-one wave deaths per 100 waves", p["wave_deaths"], c["wave_deaths"], "lower", "", 1, 1, 5),
        Metric("Solo deaths per 10 min on the boss", p["early"], c["early"], "lower", "", 1, 0.3, 2),
        Metric("First heart window, damage a raider (M)", p["burn"], c["burn"], "higher", "", 1, 0.3, 2),
        Metric("Time in heavy spans", p["heavy"], c["heavy"], "lower", "%", 0, 1, 5),
    ], date, head)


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
    ap.add_argument("--out", type=Path, help="write the HTML here instead of publishing")
    ap.add_argument(
        "--publish", action="store_true", help="write into reports/ and update reports/index.json"
    )
    args = ap.parse_args()

    a = Analysis(args.report, args.encounter, args.difficulty)
    built = a.build()
    start = dt.datetime.fromtimestamp(a.meta["startTime"] / 1000)
    date = args.date or start.strftime("%Y-%m-%d")
    date_long = dt.datetime.strptime(date, "%Y-%m-%d").strftime("%d %B").lstrip("0")
    tok = tokens(a, built, date_long=date_long, night_title=args.night)
    tok["since"] = since(tok, a, args, date)
    page_html = render(built["payloads"], tok)
    page_html = with_pull_links(page_html, args.report, {n: f for f, n in a.pull_no.items()})

    boss_slug = "".join(c.lower() if c.isalnum() else "-" for c in tok["boss"]).strip("-")
    slug = args.slug or f"{boss_slug}-{tok['difficulty'].lower()}-prog-{date}"
    # the page and the index row say the same thing, so a link preview and the
    # reports list cannot drift apart
    team_bit = f" — {args.team}" if args.team else ""
    row_title = args.title or f"{tok['boss']} {tok['difficulty']}{team_bit} — the prog night in numbers"
    row_summary = args.summary or (
        (f"{args.team}, " if args.team else "")
        + f"{tok['pulls']} pulls at {tok['difficulty'].lower()} {tok['boss']}: "
        "burn-window damage on the Venomous Heart and the boss beside it, the two "
        "split-phase teams side by side, who ate waves, defensive cooldowns through "
        "the heavy damage, and where the healthstones went."
    )
    doc = standalone(
        page_html,
        args.report,
        title=row_title,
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
