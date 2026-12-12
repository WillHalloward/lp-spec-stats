"""The shared look of the report pages: fonts and report_builders/base.css.

A template starts its <head> with __SHARED_CSS__ and follows it with its own
rules and a closing </style>; with_shared_css() fills it in. Its own rules come
after the shared ones, so they win."""
from pathlib import Path

BASE = Path(__file__).parent / "base.css"
FONTS = ('<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@500;600;700'
         '&family=IBM+Plex+Mono:wght@400;500;600&family=Newsreader:opsz,wght@6..72,400;6..72,500&display=swap">')


def shared_head() -> str:
    """The fonts link and an open <style> holding base.css."""
    return FONTS + "\n<style>\n" + BASE.read_text(encoding="utf-8")


def with_shared_css(src: str) -> str:
    return src.replace("__SHARED_CSS__", shared_head(), 1)
