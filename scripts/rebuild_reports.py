"""Rebuild published report pages from report_builders/recipes.json.

Every page is built into a scratch folder first and compared with the
published file, so a template change can be rolled out to all reports at once
without silently changing anyone's numbers:

    python scripts/rebuild_reports.py                      # build all, report
    python scripts/rebuild_reports.py ulatek-mythic-prog-2026-12-10 ...
    python scripts/rebuild_reports.py --builder twin_fangs
    python scripts/rebuild_reports.py --publish            # copy the safe ones over
    python scripts/rebuild_reports.py --publish --force    # also data changes

Each page is classed as:
  same        byte-identical to the published page
  look        only markup/CSS/prose changed; every number in the page's data
              payloads is the same (published if --publish)
  added       the payloads only gained fields: every value the published page
              had is still there, unchanged (list order aside). Published.
  DATA        numbers in the payloads changed: the analysis moved on since the
              page was published. Not published without --force; look first.
  FAILED      the builder errored (missing cache, bad recipe, ...)
  skipped     the recipe has no builder (hand-made page) or says why not

Builds read the WCL cache; credentials are only needed when something isn't
cached (dummy ones are filled in so cached builds never ask for a token).
The reports index (reports/index.json) is never touched: --out builds skip it.

New pages record their own recipe: add a row here when you publish a new
night (the builder's command line, minus --out/--publish).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECIPES = ROOT / "report_builders" / "recipes.json"
REPORTS = ROOT / "reports"
PY = sys.executable


def numbers(html: str) -> Counter:
    """Every number in the page's data payloads, as a multiset: the
    <script type="application/json"> blocks, plus the one-line payloads some
    builders inline into their JS (any script line over 400 characters; code
    lines are short). Template code, reordered columns and reworded prose
    leave it unchanged; a changed analysis result doesn't."""
    out: Counter = Counter()
    for attrs, block in re.findall(r"<script([^>]*)>(.*?)</script>", html, flags=re.S):
        if 'id="wcl-pulls"' in attrs:
            continue  # pull -> fight link map (report_builders/pull_links.py), not analysis output
        if "application/json" in attrs:
            out.update(re.findall(r"-?\d+(?:\.\d+)?", block))
        else:
            for line in block.splitlines():
                if len(line) > 400:
                    out.update(re.findall(r"-?\d+(?:\.\d+)?", line))
    return out


def text_lines(html: str) -> list[str]:
    """The page's visible text and head metadata, script/style removed, one
    line per tag, for spotting changed wording (titles, night names)."""
    html = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", html, flags=re.S)
    return [ln.strip() for ln in re.sub(r">\s*<", ">\n<", html).splitlines() if ln.strip()]


def payloads(html: str) -> list | None:
    """The page's JSON payload blocks (not the pull -> fight map), or None if
    it has none or one doesn't parse."""
    out = []
    for attrs, block in re.findall(r"<script([^>]*)>(.*?)</script>", html, flags=re.S):
        if 'id="wcl-pulls"' in attrs or "application/json" not in attrs:
            continue
        try:
            out.append(json.loads(block))
        except ValueError:
            return None
    return out or None


def inline_numbers(html: str) -> Counter:
    """Numbers on long lines of plain <script>s: data some builders inline into JS."""
    out: Counter = Counter()
    for attrs, block in re.findall(r"<script([^>]*)>(.*?)</script>", html, flags=re.S):
        if "application/json" in attrs:
            continue
        for line in block.splitlines():
            if len(line) > 400:
                out.update(re.findall(r"-?\d+(?:\.\d+)?", line))
    return out


def _canon(o):
    if isinstance(o, dict):
        return {k: _canon(v) for k, v in o.items()}
    if isinstance(o, list):
        return sorted((_canon(x) for x in o), key=lambda x: json.dumps(x, sort_keys=True))
    return o


def _kept(old, new) -> bool:
    """Every key and value of `old` is in `new` unchanged (lists compared
    order-free and must match whole; dicts may gain keys)."""
    if isinstance(old, dict):
        return isinstance(new, dict) and all(k in new and _kept(v, new[k]) for k, v in old.items())
    if isinstance(old, list):
        if not isinstance(new, list) or len(old) != len(new):
            return False
        rest = list(new)  # pair items order-free; a dict item may have gained keys
        for x in old:
            hit = next((i for i, y in enumerate(rest) if _kept(x, y)), None)
            if hit is None:
                return False
            rest.pop(hit)
        return True
    return old == new


def classify(old: str, new: str) -> tuple[str, str]:
    if old == new:
        return "same", ""
    a, b = numbers(old), numbers(new)
    if a == b:
        ta, tb = text_lines(old), text_lines(new)
        changed = len(set(ta) ^ set(tb))
        return "look", (f"{changed} text/markup lines differ" if changed else "scripts/styles only")
    gone, added = a - b, b - a
    pa, pb = payloads(old), payloads(new)
    if (pa is not None and pb is not None and len(pa) <= len(pb)
            and inline_numbers(old) == inline_numbers(new)
            and all(_kept(_canon(x), _canon(y)) for x, y in zip(pa, pb))):
        return "added", f"every published value kept; {sum(added.values())} numbers added"
    return "DATA", f"{sum(gone.values())} numbers gone, {sum(added.values())} new"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("slugs", nargs="*")
    ap.add_argument("--builder")
    ap.add_argument("--publish", action="store_true")
    ap.add_argument("--force", action="store_true", help="publish DATA changes too")
    ap.add_argument("--out", type=Path, help="scratch folder (default: a temp dir)")
    args = ap.parse_args()

    recipes = json.loads(RECIPES.read_text(encoding="utf-8"))
    todo = [s for s in recipes if (not args.slugs or s in args.slugs)
            and (not args.builder or recipes[s].get("builder") == args.builder)]
    unknown = [s for s in args.slugs if s not in recipes]
    if unknown:
        print("no recipe for:", ", ".join(unknown))
    out_dir = args.out or Path(tempfile.mkdtemp(prefix="reports-"))
    out_dir.mkdir(parents=True, exist_ok=True)
    env = {**os.environ}
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("WCL_CLIENT_ID", "cached-only")
    env.setdefault("WCL_CLIENT_SECRET", "cached-only")

    tally: Counter = Counter()
    for slug in todo:
        r = recipes[slug]
        if not r.get("builder"):
            print(f"skipped  {slug}: {r.get('note', 'no builder')}")
            tally["skipped"] += 1
            continue
        target = out_dir / f"{slug}.html"
        cmd = [PY, "-m", f"report_builders.{r['builder']}.build", *r.get("args", []), "--out", str(target)]
        p = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8")
        if p.returncode != 0 or not target.exists():
            last = (p.stderr or p.stdout).strip().splitlines()[-1:] or ["no output"]
            print(f"FAILED   {slug}: {last[0][:160]}" + (f"  ({r['note']})" if r.get("note") else ""))
            tally["FAILED"] += 1
            continue
        old = (REPORTS / f"{slug}.html").read_text(encoding="utf-8")
        new = target.read_text(encoding="utf-8")
        kind, detail = classify(old, new)
        tally[kind] += 1
        published = ""
        if args.publish and (kind in ("look", "added") or (kind == "DATA" and args.force)):
            shutil.copyfile(target, REPORTS / f"{slug}.html")
            published = "  -> published"
        print(f"{kind:<8} {slug}" + (f": {detail}" if detail else "") + published)
    print(f"\n{dict(tally)}  (built into {out_dir})")
    return 1 if tally["FAILED"] else 0


if __name__ == "__main__":
    sys.exit(main())
