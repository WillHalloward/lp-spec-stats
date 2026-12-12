"""Build the Ula'tek Mythic page for one Warcraft Logs report.

    python -m report_builders.ulatek_mythic.build --report m8CMQpJnrWBZh3xV \
        --date 2026-12-08 --night "Piian's Mid-Pressure progression night" \
        --plan report_builders/ulatek_mythic/plans/piian-2026-12-08.json --out /tmp/preview.html

--publish writes it into reports/ and adds (or updates) its row in
reports/index.json; without it the HTML goes to --out for a look first.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path

from report_builders.ulatek.build import SITE, standalone

from .analyze import Analysis
from .render import render, tables, tokens
from ..pull_links import with_pull_links

REPO = Path(__file__).resolve().parents[2]
REPORTS = REPO / "reports"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--report", required=True)
    ap.add_argument("--date", help="YYYY-MM-DD (default: the report's start date)")
    ap.add_argument("--night", default="raid night")
    ap.add_argument("--team")
    ap.add_argument("--plan", type=Path, help="groups and flex players (see plans/)")
    ap.add_argument("--slug")
    ap.add_argument("--title")
    ap.add_argument("--summary")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--publish", action="store_true")
    args = ap.parse_args()

    plan = json.loads(args.plan.read_text(encoding="utf-8")) if args.plan else {}
    a = Analysis(args.report, 5, plan)
    d = a.build()
    T = tables(a, d)
    start = dt.datetime.fromtimestamp(a.meta["startTime"] / 1000)
    date = args.date or start.strftime("%Y-%m-%d")
    date_long = dt.datetime.strptime(date, "%Y-%m-%d").strftime("%-d %B")
    tok = tokens(a, d, T, date_long=date_long, night_title=args.night)
    page = render(T, {}, tok)
    page = with_pull_links(page, args.report, {n: f for f, n in a.pull_no.items()})

    team_bit = f" — {args.team}" if args.team else ""
    slug = args.slug or f"ulatek-mythic-prog-{date}"
    row_title = args.title or f"Ula'tek Mythic{team_bit} — stage one under the microscope"
    row_summary = args.summary or (
        (f"{args.team}, " if args.team else "")
        + f"{tok['pulls']} Mythic pulls on Ula'tek: every egg carried and how it ended (soaked, wave, venom pool, "
        "two carriers touching), the Vipers, the shells, waves taken, the Spectral Coils soaks against the plan, "
        "Wretch bubbles missed, the heart burn, and Toxic Incubation, Mother's Wrath and the Rawlings."
    )
    doc = standalone(page, args.report, title=row_title, description=row_summary, url=f"{SITE}/reports/{slug}")
    if args.publish:
        path = REPORTS / f"{slug}.html"
        path.write_text(doc, encoding="utf-8")
        index_path = REPORTS / "index.json"
        rows = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else []
        row = {"slug": slug, "title": row_title, "date": date, "kind": "prog night", "summary": row_summary,
               "source": f"https://www.warcraftlogs.com/reports/{args.report}",
               "boss": "Ula'tek", "difficulty": "Mythic", "pulls": tok["pulls"],
               **({"team": args.team} if args.team else {})}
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
