"""Fail if any table or chart in a report page scrolls sideways on a desktop screen.

Design rule (see CLAUDE.md): nothing on a report or the dashboard may need a
horizontal scroll bar at 1920px. Hidden scroll bars hide data and break
screenshots. Run after building a report:

    uv run --with playwright python scripts/check_overflow.py reports/foo.html [...]
    uv run --with playwright python scripts/check_overflow.py          # every report

Pages are checked as served (reports.report_page: the related-nights strip and
report_ux/ added). Tabs, sub-tabs and <details> are forced open so every table
is measured.
"""
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

WIDTH = 1920
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import reports  # noqa: E402  (to check the page as served, with report_ux added)

MEASURE = """() => {
  document.querySelectorAll('details').forEach(d => d.open = true);
  // Tab panels open the way the page itself opens them (its own .on rule),
  // so they get their real display mode; anything else hidden becomes block.
  document.querySelectorAll('.group,.panel').forEach(el => el.classList.add('on'));
  for (const el of document.querySelectorAll('body *')) {
    if (getComputedStyle(el).display === 'none' && !['SCRIPT','STYLE','TEMPLATE','DIALOG'].includes(el.tagName)
        && !el.classList.contains('maptip') && !el.closest('svg') && !el.closest('[data-ux]'))
      el.style.display = 'block';
  }
  const bad = [];
  for (const el of document.querySelectorAll('body *')) {
    const ox = getComputedStyle(el).overflowX;
    if ((ox === 'auto' || ox === 'scroll') && el.scrollWidth > el.clientWidth + 1) {
      const t = el.querySelector('table');
      const name = t ? (t.dataset.t || t.id || 'table') : (el.id || el.className || el.tagName);
      bad.push(`${name}: ${el.scrollWidth}px content in ${el.clientWidth}px`);
    }
  }
  // Cut off rather than scrolled: text truncated with an ellipsis, or a table
  // wider than a box that hides its overflow.
  for (const el of document.querySelectorAll('body *')) {
    const cs = getComputedStyle(el);
    if (cs.textOverflow === 'ellipsis' && el.scrollWidth > el.clientWidth + 1)
      bad.push(`cut off: "${el.textContent.trim().slice(0, 30)}" (${el.scrollWidth}px in ${el.clientWidth}px)`);
    else if ((cs.overflowX === 'hidden' || cs.overflowX === 'clip') && el.querySelector(':scope > table')
             && el.scrollWidth > el.clientWidth + 1)
      bad.push(`table cut off in ${el.className || el.tagName}: ${el.scrollWidth}px in ${el.clientWidth}px`);
  }
  if (document.documentElement.scrollWidth > innerWidth + 1)
    bad.push(`page: ${document.documentElement.scrollWidth}px wide`);
  return bad;
}"""


def main(paths):
    files = [Path(p).resolve() for p in paths] or sorted((ROOT / "reports").glob("*.html"))
    failed = 0
    with sync_playwright() as pw:
        page = pw.chromium.launch().new_page(viewport={"width": WIDTH, "height": 1000})
        tmp = Path(tempfile.mkdtemp())
        for f in files:
            served = tmp / f.name
            served.write_text(reports.report_page(f.stem, f), encoding="utf-8")
            page.goto(served.as_uri())
            page.wait_for_timeout(300)
            bad = page.evaluate(MEASURE)
            if bad:
                failed += 1
                print(f"FAIL {f.name}")
                for b in bad:
                    print(f"     {b}")
    print(f"{len(files) - failed}/{len(files)} pages fit at {WIDTH}px")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
