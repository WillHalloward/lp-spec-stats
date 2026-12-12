"""The shared look and drawing helpers of the report pages.

A template starts its <head> with __SHARED_CSS__ and follows it with its own
rules and a closing </style>; its main <script> may start with __SHARED_JS__.
with_shared() fills both in: report_builders/base.css (after the fonts link)
and report_builders/base.js (NS, mk, txt, esc, tip, hook). The template's own
rules and functions come after, so they win."""
from pathlib import Path

HERE = Path(__file__).parent
BASE_CSS = HERE / "base.css"
BASE_JS = HERE / "base.js"
FONTS = ('<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@500;600;700'
         '&family=IBM+Plex+Mono:wght@400;500;600&family=Newsreader:opsz,wght@6..72,400;6..72,500&display=swap">')


def shared_head() -> str:
    """The fonts link and an open <style> holding base.css."""
    return FONTS + "\n<style>\n" + BASE_CSS.read_text(encoding="utf-8")


def with_shared(src: str) -> str:
    src = src.replace("__SHARED_CSS__", shared_head(), 1)
    return src.replace("__SHARED_JS__", BASE_JS.read_text(encoding="utf-8").rstrip("\n"), 1)
