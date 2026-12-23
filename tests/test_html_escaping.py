"""Names and titles come from Discord, so anyone can put markup in them.

Needs nothing beyond the site's own packages: python -m unittest tests.test_html_escaping
"""

import unittest
from pathlib import Path
from unittest import mock

import analyze

ROOT = Path(__file__).parent.parent
HOSTILE = "</script><img src=x onerror=alert(1)>"
FRIENDLY = "Åsa & O'Brien <3"


def legacy_page(text: str) -> str:
    signup = {"userid": "1", "name": text, "class": text, "spec": text, "role": "Ranged", "status": "primary"}
    raw = [{"raidid": str(i), "unixtime": 1_790_000_000 + i * 86_400, "leaderid": "9", "leadername": text,
            "title": text, "displayTitle": text, "signups": [signup]} for i in range(3)]
    with mock.patch.object(analyze, "_load_raw_events", return_value=raw):
        return analyze.render_html_string(analyze.load_events())


class LegacyPage(unittest.TestCase):
    def test_markup_in_names_is_never_live(self):
        self.assertFalse("<img src=x" in legacy_page(HOSTILE))

    def test_ordinary_names_are_escaped_once(self):
        html = legacy_page(FRIENDLY)
        self.assertTrue('<span class="leader-name">Åsa &amp; O&#x27;Brien &lt;3</span>' in html)
        self.assertFalse("&amp;amp;" in html)


class AdminPage(unittest.TestCase):
    def test_text_fields_are_escaped(self):
        html = (ROOT / "admin.html").read_text(encoding="utf-8")
        for field in ("title", "leader_name", "owner_name", "notes", "series_suffix"):
            self.assertFalse("${r." + field in html, f"{field} is written unescaped")
            self.assertTrue("${esc(r." + field in html, field)


if __name__ == "__main__":
    unittest.main()
