"""Pull number -> Warcraft Logs fight, written into a built page.

Every builder numbers its pulls 1..n over the boss fights of one WCL report.
`with_pull_links` adds that mapping as a small JSON block; report_ux/ux.js
reads it and turns the numbers in every "Pull" column into links to the fight
on warcraftlogs.com. Nothing else on the page depends on it.
"""
from __future__ import annotations

import json


def with_pull_links(page: str, report: str, pull_to_fight: dict[int, int]) -> str:
    if not report or not pull_to_fight:
        return page
    block = json.dumps({"report": report, "fights": {str(n): int(f) for n, f in sorted(pull_to_fight.items())}},
                       separators=(",", ":"))
    tag = f'<script type="application/json" id="wcl-pulls">{block}</script>\n'
    at = page.rfind("</body>")
    return page[:at] + tag + page[at:] if at != -1 else page + tag
