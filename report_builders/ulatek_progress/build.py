"""Build the Mythic Ula'tek progress page: every Mythic Ula'tek night of one
team in recipes.json, side by side.

    python -m report_builders.ulatek_progress.build --out /tmp/preview.html
    python -m report_builders.ulatek_progress.build --publish

The nights are the team's `ulatek_mythic` recipes, so after a new prog night
publish its night page (and its recipe row) first, then run this again.
--publish writes reports/<slug>.html and its index row.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from report_builders.page import with_shared
from report_builders.twin_fangs.build import SITE, standalone

from .analyze import FEW_S2, night

HERE = Path(__file__).parent
REPO = HERE.parents[1]
REPORTS = REPO / "reports"
RECIPES = REPO / "report_builders" / "recipes.json"
TEMPLATE = HERE / "template.html"
TEAM = "Piian's Mid-Pressure"


def _pct(a, b) -> str:
    return f"{round(100 * a / b)}%" if b else "–"


def recipes(team: str) -> list[tuple[str, str, str, dict]]:
    """(slug, code, date, plan) of every ulatek_mythic night of the team, oldest first."""
    out = []
    for slug, r in json.loads(RECIPES.read_text(encoding="utf-8")).items():
        a = r.get("args", [])
        if r.get("builder") != "ulatek_mythic" or "--team" not in a or a[a.index("--team") + 1] != team:
            continue
        arg = lambda k: a[a.index(k) + 1] if k in a else None
        plan = json.loads((REPO / arg("--plan")).read_text(encoding="utf-8")) if arg("--plan") else {}
        out.append((slug, arg("--report"), arg("--date"), plan))
    return sorted(out, key=lambda x: x[2])


def tokens(nights: list[dict], team: str) -> dict:
    f, l = nights[0], nights[-1]
    vip = lambda n: _pct(n["vipers_wipes"], n["wipes"])
    return {
        "boss": "Ula&rsquo;tek", "difficulty": "Mythic", "zone": "The Venomous Abyss", "team": team,
        "nights": len(nights),
        "pulls": sum(n["pulls"] for n in nights),
        "hours": f"{sum(n['minutes'] for n in nights) / 60:.1f}",
        "first_label": f["label"], "last_label": l["label"],
        "first_best_pct": f"{f['best']['pct']:.1f}", "last_best_pct": f"{l['best']['pct']:.1f}",
        "last_best_pull": l["best"]["pull"],
        "first_s2_share": _pct(f["at_least"]["S2"], f["pulls"]), "last_s2_share": _pct(l["at_least"]["S2"], l["pulls"]),
        "first_vip_share": vip(f), "last_vip_share": vip(l),
        "first_pre_pp": f"{f['pre_deaths'] / f['pulls']:.1f}", "last_pre_pp": f"{l['pre_deaths'] / l['pulls']:.1f}",
        "few_s2": FEW_S2,
        "codes": " &middot; ".join(n["code"] for n in nights),
    }


def render(nights: list[dict], tok: dict) -> str:
    src = with_shared(TEMPLATE.read_text(encoding="utf-8"))

    def sub(m):
        if m.group(1) not in tok:
            raise KeyError(f"template token {{{{{m.group(1)}}}}} has no value")
        return str(tok[m.group(1)])

    out = re.sub(r"\{\{(\w+)\}\}", sub, src)
    payload = json.dumps({"nights": nights, "few_s2": FEW_S2}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return out.replace("__PAYLOAD__", payload)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--team", default=TEAM)
    ap.add_argument("--slug", default="ulatek-mythic-progress")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--publish", action="store_true")
    args = ap.parse_args()

    nights = [night(code, date, plan, slug) for slug, code, date, plan in recipes(args.team)]
    if not nights:
        raise SystemExit(f"no ulatek_mythic recipes for {args.team!r}")
    tok = tokens(nights, args.team)
    page = render(nights, tok)
    last = nights[-1]
    title = f"Ula'tek Mythic — {args.team} — progress, night by night"
    summary = (
        f"{args.team}, {tok['nights']} Mythic nights on Ula'tek ({tok['first_label']} to {tok['last_label']}, "
        f"{tok['pulls']} pulls) side by side: how far each pull got, what ended them, deaths before the wipe, "
        "the eggs, the Coils soaks, the Wretch, the heart, stage two's tethers, sides and Wardens, and each player."
    )
    doc = standalone(page, last["code"], title=f"Ula'tek Mythic: progress ({args.team}, {tok['first_label']} – {tok['last_label']})",
                     description=summary, url=f"{SITE}/reports/{args.slug}")
    if args.publish:
        path = REPORTS / f"{args.slug}.html"
        path.write_text(doc, encoding="utf-8")
        index_path = REPORTS / "index.json"
        rows = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else []
        row = {"slug": args.slug, "title": title, "date": last["date"], "kind": "progress", "summary": summary,
               "source": f"https://www.warcraftlogs.com/reports/{last['code']}",
               "boss": "Ula'tek", "difficulty": "Mythic", "label": "Progress, night by night", "team": args.team}
        old = next((r for r in rows if r.get("slug") == args.slug), {})
        rows = [r for r in rows if r.get("slug") != args.slug] + [{**old, **row}]
        rows.sort(key=lambda r: r.get("date", ""), reverse=True)
        index_path.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"wrote {path} ({len(doc):,} bytes) and updated {index_path.name}")
    else:
        out = args.out or Path(f"{args.slug}.html")
        out.write_text(doc, encoding="utf-8")
        print(f"wrote {out} ({len(doc):,} bytes)")


if __name__ == "__main__":
    main()
