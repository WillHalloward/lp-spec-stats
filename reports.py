"""One-off stat reports.

A report is a self-contained HTML page in ``reports/``; ``reports/index.json``
lists them, newest first. Nothing is generated at request time — adding a report
is: drop the file in, add a row to the index, commit. That keeps a report frozen
as it was written, which is the point of a one-off.

Index entry shape:
    {"slug": "...", "title": "...", "date": "2026-09-10", "kind": "prog night",
     "summary": "one line", "source": "optional link back to the log",
     "boss": "The Twin Fangs", "difficulty": "Mythic", "team": "Piian's Mid-Pressure",
     "pulls": 20, "killed": true, "label": "short name for a featured page"}

The index page groups rows by boss + difficulty (falling back to the title's
"<Boss> <Difficulty> — ..." prefix when a row has no ``boss``). "prog night"
rows are the group's nights; every other kind (progress, analysis,
infographic) is featured at the top of the group. Served reports get a
related-reports strip (group, prev/next night, featured pages) slotted under
their nav bar at request time; the files on disk stay as built.
"""

from __future__ import annotations

import datetime as dt
import json
import os
from html import escape
from pathlib import Path

REPORTS_DIR = Path(__file__).parent / "reports"
# Served-time enhancements added to every report (find me, sortable tables,
# section links, ...). Read per request so an edit shows without a restart.
UX_DIR = Path(__file__).parent / "report_ux"
INDEX_FILE = REPORTS_DIR / "index.json"


def more_rows() -> list[dict]:
    """Index rows of pages that are not files. live_pages.py puts its own function here."""
    return []


def load_index() -> list[dict]:
    """Reports that have both an index row and a file on disk, and the public live pages."""
    if not INDEX_FILE.exists():
        return []
    try:
        rows = json.loads(INDEX_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"reports/index.json is not valid JSON: {exc}", flush=True)
        return []
    rows = [r for r in rows if report_file(r.get("slug", "")) is not None]
    have = {r["slug"] for r in rows}
    return rows + [r for r in more_rows() if r["slug"] not in have]


def report_file(slug: str) -> Path | None:
    """Path to a report's HTML, or None. Rejects anything that isn't a plain slug
    so a request can never walk out of the reports directory."""
    if not slug or not all(c.isalnum() or c in "-_" for c in slug):
        return None
    path = REPORTS_DIR / f"{slug}.html"
    return path if path.is_file() else None


# --- grouping -------------------------------------------------------------

_DIFFICULTIES = ("Mythic", "Heroic", "Normal")
# Kinds that are one raid night each. Everything else (progress, analysis,
# infographic) is a featured page at the top of its boss's group.
_NIGHT_KINDS = {"prog night"}
_FEATURED_ORDER = {"progress": 0}


def _boss_difficulty(r: dict) -> tuple[str, str]:
    """A row's boss and difficulty: the explicit fields, else read off the title
    ("The Twin Fangs Mythic — ..."), so a row a builder wrote without them still
    lands in the right group."""
    boss, diff = str(r.get("boss") or ""), str(r.get("difficulty") or "")
    if boss:
        return boss, diff
    head = str(r.get("title", "")).split(" — ")[0].strip()
    for d in _DIFFICULTIES:
        if head.endswith(" " + d):
            return head[: -len(d) - 1], d
    return "Other", ""


def _slugify(text: str) -> str:
    return "-".join("".join(c.lower() if c.isalnum() else " " for c in text).split())


def _short_date(iso: str) -> str:
    try:
        d = dt.date.fromisoformat(iso)
    except ValueError:
        return iso
    return f"{d.day} {d:%b}"


def groups(rows: list[dict] | None = None) -> list[dict]:
    """Reports grouped by boss + difficulty, the group with the newest report first.

    Each group: id, boss, difficulty, nights (newest first), featured (progress
    page first, then the rest newest first), teams, first/last date, kill row.
    """
    rows = load_index() if rows is None else rows
    by_key: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        by_key.setdefault(_boss_difficulty(r), []).append(r)
    out = []
    for (boss, diff), members in by_key.items():
        members = sorted(members, key=lambda r: r.get("date", ""), reverse=True)
        nights = [r for r in members if r.get("kind") in _NIGHT_KINDS]
        # members are newest first already; the stable sort keeps that within a kind
        featured = sorted(
            (r for r in members if r.get("kind") not in _NIGHT_KINDS),
            key=lambda r: _FEATURED_ORDER.get(r.get("kind"), 1),
        )
        teams = list(dict.fromkeys(r["team"] for r in reversed(nights or members) if r.get("team")))
        dates = [r.get("date", "") for r in (nights or members)]
        out.append({
            "id": _slugify(f"{boss} {diff}"),
            "boss": boss,
            "difficulty": diff,
            "name": f"{boss} {diff}".strip(),
            "members": members,
            "nights": nights,
            "featured": featured,
            "teams": teams,
            "first": min(dates),
            "last": max(r.get("date", "") for r in members),
            "kill": next((r for r in nights if r.get("killed")), None),
        })
    out.sort(key=lambda g: g["last"], reverse=True)
    out.sort(key=lambda g: g["boss"] == "Other")
    return out


def _group_of(slug: str, gs: list[dict]) -> dict | None:
    return next((g for g in gs if any(r.get("slug") == slug for r in g["members"])), None)


# --- index page -------------------------------------------------------------

def _e(v) -> str:
    return escape(str(v if v is not None else ""))


def _feature_card(r: dict) -> str:
    label = r.get("label") or str(r.get("title", "")).split(" — ")[-1]
    return f"""
      <a class="feature{' feature-main' if r.get('kind') == 'progress' else ''}" href="/reports/{_e(r.get('slug'))}">
        <div class="meta"><span class="kind">{_e(r.get('kind'))}</span><span>{_e(_short_date(r.get('date', '')))}</span></div>
        <h3>{_e(label)}</h3>
        <p>{_e(r.get('summary'))}</p>
      </a>"""


def _night_card(r: dict) -> str:
    """A lone night in its group: there is nothing to repeat, so show it whole."""
    pulls = f"{r['pulls']} pulls" if r.get("pulls") else ""
    bits = " &middot; ".join(x for x in (_e(r.get("team")), pulls, _e(_short_date(r.get("date", "")))) if x)
    kill = '<span class="badge kill">Kill</span>' if r.get("killed") else ""
    return f"""
      <a class="night-card" href="/reports/{_e(r.get('slug'))}">
        <div class="meta"><span class="kind">prog night</span><span>{bits}</span>{kill}</div>
        <h3>{_e(str(r.get('title', '')).split(' — ')[-1])}</h3>
        <p>{_e(r.get('summary'))}</p>
      </a>"""


def _night_table(g: dict) -> str:
    show_team = len(g["teams"]) > 1
    rows = []
    for r in g["nights"]:
        team = f'<td class="team">{_e(r.get("team"))}</td>' if show_team else ""
        pulls = f'{r["pulls"]}' if r.get("pulls") else "&ndash;"
        kill = '<span class="badge kill">Kill</span>' if r.get("killed") else ""
        href = f"/reports/{_e(r.get('slug'))}"
        rows.append(
            f'<tr><td class="date"><a href="{href}">{_e(_short_date(r.get("date", "")))}</a></td>{team}'
            f'<td class="pulls">{pulls} <span>pulls</span></td><td class="note">{kill}</td>'
            f'<td class="go"><a href="{href}" aria-label="Open the {_e(_short_date(r.get("date", "")))} report">Open &rarr;</a></td></tr>'
        )
    return f'<table class="nights"><tbody>{"".join(rows)}</tbody></table>'


def _group_section(g: dict, open_: bool) -> str:
    n = len(g["nights"])
    facts = []
    if g["teams"]:
        facts.append(" / ".join(_e(t) for t in g["teams"]))
    if n:
        facts.append(f"{n} night{'s' if n != 1 else ''}")
    span = _short_date(g["first"]) if g["first"] == g["last"] else f"{_short_date(g['first'])} &ndash; {_short_date(g['last'])}"
    facts.append(span)
    if g["kill"]:
        status = f'<span class="badge kill">Killed {_e(_short_date(g["kill"].get("date", "")))}</span>'
    elif open_:
        status = '<span class="badge latest">Latest</span>'
    else:
        status = ""
    diff = f'<span class="diff">{_e(g["difficulty"])}</span>' if g["difficulty"] else ""

    body = []
    if g["featured"]:
        body.append(f'<div class="features">{"".join(_feature_card(r) for r in g["featured"])}</div>')
    if n == 1:
        body.append(_night_card(g["nights"][0]))
    elif n > 1:
        body.append(f'<div class="label">Night by night</div>{_night_table(g)}')
    return f"""
  <details class="group" id="{_e(g['id'])}"{' open' if open_ else ''}>
    <summary>
      <div class="title"><h2>{_e(g['boss'])}</h2>{diff}{status}</div>
      <div class="facts">{' &middot; '.join(facts)}</div>
    </summary>
    <div class="group-body">{''.join(body)}</div>
  </details>"""


# Absolute URL the pages are served from, for link previews.
SITE = os.environ.get("REPORT_SITE_URL", "https://low-pressure-stats.halloward.com").rstrip("/")
_INDEX_BLURB = "Prog-night reports for the Low Pressure raid teams: what the numbers say about each night."


def index_page() -> str:
    gs = groups()
    cards = "".join(_group_section(g, i == 0) for i, g in enumerate(gs)) or (
        '<p class="empty">No reports yet. Drop an HTML file in <code>reports/</code> '
        "and add a row to <code>reports/index.json</code>.</p>"
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Reports &mdash; Low Pressure</title>
<meta name="description" content="{_INDEX_BLURB}">
<meta name="theme-color" content="#e0a526">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Low Pressure">
<meta property="og:title" content="Reports &mdash; Low Pressure">
<meta property="og:description" content="{_INDEX_BLURB}">
<meta property="og:url" content="{SITE}/reports">
<meta name="twitter:card" content="summary">
<link rel="icon" type="image/svg+xml" href="/favicon.svg">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Cinzel:wght@500;600&family=Inter:wght@400;500;600&display=swap">
<style>
:root{{--bg:#070912;--surface:#0f1424;--surface-2:#181f33;--border:#262e44;--border-soft:#1c2438;
  --text:#e6ebf5;--text-muted:#8b95ad;--gold:#e0a526;color-scheme:dark}}
*{{box-sizing:border-box}}
body{{margin:0;background:radial-gradient(ellipse 90% 50% at 50% -10%,rgba(224,165,38,.06),transparent 60%),var(--bg);
  background-attachment:fixed;color:var(--text);font-family:"Inter",system-ui,sans-serif;min-height:100vh}}
.wrap{{max-width:920px;margin:0 auto;padding:56px 24px 80px}}
header{{text-align:center;margin-bottom:40px}}
header h1{{font-family:"Cinzel","Inter",serif;font-weight:600;font-size:38px;letter-spacing:.04em;margin:0 0 16px}}
header .underline{{display:block;width:80px;height:2px;margin:0 auto 20px;
  background:linear-gradient(90deg,transparent,var(--gold),transparent)}}
header .sub{{color:var(--text-muted);font-size:14px;letter-spacing:.04em}}
.topnav{{display:flex;gap:4px;justify-content:center;padding:14px 24px 0;font-size:13px}}
.topnav a{{color:var(--text-muted);text-decoration:none;padding:6px 14px;border-radius:999px;
  letter-spacing:.04em;transition:color .15s ease,background .15s ease}}
.topnav a:hover{{color:var(--text);background:var(--surface-2)}}
.topnav a.active{{color:var(--gold)}}
.topnav a:focus-visible{{outline:2px solid var(--gold);outline-offset:2px}}
.list{{display:flex;flex-direction:column;gap:14px}}
.badge{{font-size:11px;letter-spacing:.08em;text-transform:uppercase;padding:3px 9px;border-radius:999px;
  border:1px solid var(--border);color:var(--text-muted);white-space:nowrap}}
.badge.kill{{color:#7fd18b;border-color:rgba(127,209,139,.35);background:rgba(127,209,139,.07)}}
.badge.latest{{color:var(--gold);border-color:rgba(224,165,38,.4);background:rgba(224,165,38,.07)}}
details.group{{background:var(--surface);border:1px solid var(--border-soft);border-radius:14px;transition:border-color .2s}}
details.group[open]{{border-color:var(--border)}}
details.group>summary{{list-style:none;cursor:pointer;padding:20px 24px;display:flex;flex-wrap:wrap;
  align-items:center;justify-content:space-between;gap:6px 18px;border-radius:14px}}
details.group>summary::-webkit-details-marker{{display:none}}
details.group>summary:hover h2{{color:var(--gold)}}
details.group>summary:focus-visible{{outline:2px solid var(--gold);outline-offset:2px}}
summary .title{{display:flex;align-items:center;gap:12px;flex-wrap:wrap}}
summary .title::before{{content:"";width:7px;height:7px;border-right:2px solid var(--text-muted);
  border-bottom:2px solid var(--text-muted);transform:rotate(-45deg);transition:transform .2s;margin-right:4px}}
details[open]>summary .title::before{{transform:rotate(45deg)}}
summary h2{{font-size:20px;margin:0;font-weight:600;transition:color .15s}}
summary .diff{{color:var(--gold);font-size:12px;letter-spacing:.1em;text-transform:uppercase}}
summary .facts{{color:var(--text-muted);font-size:13px}}
.group-body{{padding:0 24px 22px;display:flex;flex-direction:column;gap:16px}}
.features{{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px}}
a.feature,a.night-card{{display:block;text-decoration:none;color:inherit;background:var(--surface-2);
  border:1px solid var(--border-soft);border-radius:12px;padding:16px 18px;transition:border-color .2s,transform .2s}}
a.feature:hover,a.night-card:hover{{border-color:var(--gold);transform:translateY(-2px)}}
a.feature-main{{border-color:rgba(224,165,38,.35)}}
.meta{{display:flex;gap:12px;align-items:center;color:var(--text-muted);font-size:11px;
  letter-spacing:.08em;text-transform:uppercase;flex-wrap:wrap}}
.meta .kind{{color:var(--gold)}}
a.feature h3,a.night-card h3{{font-size:16px;margin:8px 0 6px;font-weight:600}}
a.feature p,a.night-card p{{margin:0;color:var(--text-muted);font-size:13px;line-height:1.5;
  display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}}
.label{{color:var(--text-muted);font-size:11px;letter-spacing:.1em;text-transform:uppercase;margin-bottom:-8px}}
table.nights{{width:100%;border-collapse:collapse;font-size:14px}}
table.nights td{{padding:9px 6px;border-top:1px solid var(--border-soft)}}
table.nights tr:first-child td{{border-top:none}}
table.nights tr:hover td{{background:rgba(255,255,255,.02)}}
table.nights a{{color:var(--text);text-decoration:none}}
table.nights td.date{{width:80px;font-weight:600}}
table.nights td.date a:hover,table.nights td.go a:hover{{color:var(--gold)}}
table.nights td.team{{color:var(--text-muted);width:220px}}
table.nights td.pulls{{font-variant-numeric:tabular-nums;width:90px}}
table.nights td.pulls span{{color:var(--text-muted);font-size:12px}}
table.nights td.go{{text-align:right;width:80px}}
table.nights td.go a{{color:var(--text-muted);font-size:13px}}
@media (max-width:560px){{
  .wrap{{padding:40px 14px 60px}}
  details.group>summary{{padding:16px}}
  .group-body{{padding:0 16px 18px}}
  table.nights td.go{{display:none}}
  table.nights td.team{{width:auto;font-size:13px}}
}}
.empty{{color:var(--text-muted);text-align:center}}
footer{{margin-top:48px;text-align:center;color:var(--text-muted);font-size:12px}}
</style>
</head>
<body>
<nav class="topnav">
  <a href="/">Dashboard</a>
  <a class="active" href="/reports" aria-current="page">Reports</a>
</nav>
<div class="wrap">
  <header>
    <h1>Reports</h1>
    <span class="underline"></span>
    <div class="sub">One-off digs through the logs &mdash; prog nights, mechanics, whatever was worth counting</div>
  </header>
  <div class="list">{cards}</div>
  <footer>Low Pressure</footer>
</div>
<script>
// /reports#the-twin-fangs-mythic opens that group (the in-report nav links here)
function openHash(){{const g=location.hash&&document.getElementById(location.hash.slice(1));
  if(g&&g.tagName==="DETAILS"){{g.open=true;g.scrollIntoView({{block:"start"}})}}}}
openHash();addEventListener("hashchange",openHash);
</script>
</body>
</html>"""


# --- related-reports strip inside a report ------------------------------------

_RELATED_CSS = """<style>
.report-related{display:flex;flex-wrap:wrap;gap:6px 16px;align-items:center;justify-content:center;
  background:#0b0f1c;color:#8b95ad;font-family:"IBM Plex Mono",ui-monospace,monospace;font-size:12px;
  padding:8px 16px;border-bottom:1px solid #1c2438}
.report-related a{color:#8b95ad;text-decoration:none}
.report-related a:hover{color:#e0a526}
.report-related .grp{color:#e6ebf5}
.report-related .sep{color:#262e44}
.report-related .off{color:#3a4360}
.report-related .pn{display:inline-flex;gap:12px;white-space:nowrap}
</style>
"""


def related_nav(slug: str) -> str:
    """The strip under a report's own nav bar: its group, the previous and next
    night, and the group's featured pages. Empty when the report stands alone."""
    gs = groups()
    g = _group_of(slug, gs)
    if g is None or len(g["members"]) < 2:
        return ""
    link = lambda r, text: f'<a href="/reports/{_e(r.get("slug"))}">{text}</a>'
    parts = [f'<a class="grp" href="/reports#{_e(g["id"])}">{_e(g["name"])}</a>']

    # prev/next walks one team's nights, oldest first, when two teams share a boss
    me = next((r for r in g["nights"] if r.get("slug") == slug), None)
    nights = [r for r in reversed(g["nights"]) if len(g["teams"]) < 2 or me is None or r.get("team") == me.get("team")]
    idx = nights.index(me) if me is not None else None
    if idx is not None and len(nights) > 1:
        prev_ = nights[idx - 1] if idx > 0 else None
        next_ = nights[idx + 1] if idx + 1 < len(nights) else None
        parts.append('<span class="sep">|</span>')
        team = f" &middot; {_e(me.get('team'))}" if len(g["teams"]) > 1 and me.get("team") else ""
        parts.append(
            '<span class="pn">'
            + (link(prev_, f"&larr; {_e(_short_date(prev_.get('date', '')))}") if prev_ else '<span class="off">&larr;</span>')
            + f"<span>night {idx + 1} of {len(nights)}{team}</span>"
            + (link(next_, f"{_e(_short_date(next_.get('date', '')))} &rarr;") if next_ else '<span class="off">&rarr;</span>')
            + "</span>"
        )
    elif idx is None and g["nights"]:
        latest = g["nights"][0]
        parts.append('<span class="sep">|</span>')
        parts.append(link(latest, f"Latest night: {_e(_short_date(latest.get('date', '')))}"))

    others = [r for r in g["featured"] if r.get("slug") != slug]
    if others:
        parts.append('<span class="sep">|</span>')
        parts.extend(link(r, _e(r.get("label") or str(r.get("title", "")).split(" — ")[-1])) for r in others)
    return _RELATED_CSS + '<nav class="report-related" aria-label="Related reports">' + "".join(parts) + "</nav>\n"


def with_ux(html: str) -> str:
    """Append report_ux/ux.css and ux.js just before </body> (or at the end)."""
    try:
        css = (UX_DIR / "ux.css").read_text(encoding="utf-8")
        js = (UX_DIR / "ux.js").read_text(encoding="utf-8")
    except OSError:
        return html
    block = f"<style>\n{css}</style>\n<script>\n{js}</script>\n"
    at = html.rfind("</body>")
    return html[:at] + block + html[at:] if at != -1 else html + block


def _with_meta(slug: str, html: str) -> str:
    """Fill in link-preview tags (Discord, Slack) a page was built without,
    from its index row. Tags the page has are left alone."""
    row = next((r for r in load_index() if r.get("slug") == slug), None)
    if not row or "</head>" not in html:
        return html
    title = escape(row.get("title") or slug)
    desc = escape(row.get("summary") or "")
    want = [
        ("og:title", f'<meta property="og:title" content="{title}">'),
        ("og:description", f'<meta property="og:description" content="{desc}">' if desc else ""),
        ("og:url", f'<meta property="og:url" content="{SITE}/reports/{escape(slug)}">'),
        ("og:type", '<meta property="og:type" content="article">'),
        ("og:site_name", '<meta property="og:site_name" content="Low Pressure">'),
        ("theme-color", '<meta name="theme-color" content="#e0a526">'),
        ('name="description"', f'<meta name="description" content="{desc}">' if desc else ""),
    ]
    add = "".join(tag + "\n" for key, tag in want if tag and key not in html)
    if not add:
        return html
    at = html.index("</head>")
    return html[:at] + add + html[at:]


def report_page(slug: str, path: Path) -> str:
    """What a visitor gets for a report file. The file itself is untouched."""
    return dressed(slug, path.read_text(encoding="utf-8"))


def dressed(slug: str, html: str) -> str:
    """A report's HTML with the related-reports strip slotted in under its nav
    bar (or at the top of the body if it has none)."""
    html = with_ux(_with_meta(slug, html))
    strip = related_nav(slug)
    if not strip:
        return html
    nav = html.find('<nav class="report-nav">')
    at = html.find("</nav>", nav) + len("</nav>") if nav != -1 else -1
    if at < len("</nav>"):
        body = html.find("<body")
        at = html.find(">", body) + 1 if body != -1 else 0
    return html[:at] + "\n" + strip + html[at:]
