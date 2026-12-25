"""Report pages that are sent to the site while the raid goes on, without a deploy.

The raid leader's PC sends the whole finished page after every pull; this
stores it and shows it. A page starts out private: only its secret link shows
it. One call makes it public at /reports/<slug>, another takes it back.

  PUT    /api/live/<slug>            store a new version (the newest wins)
  POST   /api/live/<slug>/link       a new secret link; the one before stops working
  DELETE /api/live/<slug>/link       no link at all
  POST   /api/live/<slug>/public     {"public": true | false}
  GET    /api/live/<slug>            its state and the versions kept
  DELETE /api/live/<slug>            remove the page and all its kept versions
  POST   /api/live/<slug>/restore    {"version": n}: an earlier version, as the newest
  GET    /live/<secret>              the page for who has the link, renewing itself

The calls need `LIVE_KEY` (at least 32 characters; without it they are closed).
The key can do nothing else: it is not the admin token, and a page that is in
reports/ cannot be replaced with it.

A sent page brings its own scripts, so nothing it says is trusted: it is always
shown in a sandbox, as if it came from another site. It cannot read what this
site keeps in the browser (the admin token), call the API or load anything
from elsewhere but the fonts that every report uses.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
import zlib
from collections import OrderedDict
from datetime import date
from pathlib import Path

import psycopg
from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, Response

import db
import reports

MAX_SENT = 1 << 20  # bytes as sent, compressed; a night is about 60 KB
MAX_PAGE = 4 << 20  # bytes unpacked; a night is about 300 KB
KEPT, KEPT_FINAL = 200, 20  # versions of one page, while the raid goes on and once it is final
MAX_PAGES = 500
KEY_LENGTH = 32
FRESH_S = 1.0  # how long the state of a page is served from memory

api = APIRouter(prefix="/api/live")
pages = APIRouter()
SHELL = (Path(__file__).parent / "report_ux" / "live.html").read_text(encoding="utf-8")
BRIDGE = (Path(__file__).parent / "report_ux" / "live-page.js").read_text(encoding="utf-8")


# ---- the key ----


def visitor(request: Request) -> str:
    """The visitor's own address. Railway's proxy writes it in X-Real-IP, over anything the visitor sent there."""
    return request.headers.get("x-real-ip") or (request.client.host if request.client else "?")


def _allow(request: Request) -> None:
    """Raises unless the request has the key. Read nothing of the body before this."""
    key = os.environ.get("LIVE_KEY", "")
    if len(key) < KEY_LENGTH:
        raise HTTPException(503, "LIVE_KEY is not set on the server, or is too short")
    given = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(given.encode(), key.encode()):
        raise HTTPException(401, "Wrong key")


async def _read(request: Request, limit: int) -> bytes:
    out = bytearray()
    async for piece in request.stream():
        out += piece
        if len(out) > limit:
            raise HTTPException(413, f"More than {limit:,} bytes")
    return bytes(out)


async def _json(request: Request) -> dict:
    try:
        sent = json.loads(await _read(request, 10_000))
    except ValueError:
        raise HTTPException(400, "Not JSON") from None
    if not isinstance(sent, dict):
        raise HTTPException(400, "Not a JSON object")
    return sent


# ---- storing ----

def _slug(slug: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,99}", slug):
        raise HTTPException(400, "A page's name has only a-z, 0-9 and -")
    if reports.report_file(slug):
        raise HTTPException(409, "That page is part of the site already and can only be changed there")
    return slug


def _unpack(sent: bytes) -> dict:
    """The JSON in a gzipped body, never unpacking more than MAX_PAGE."""
    z = zlib.decompressobj(31)
    try:
        raw = z.decompress(sent, MAX_PAGE)
        if z.unconsumed_tail:
            raise HTTPException(413, f"More than {MAX_PAGE:,} bytes unpacked")
        if not z.eof:
            raise HTTPException(400, "Not all of it arrived")
        page = json.loads(raw)
    except (zlib.error, ValueError):
        raise HTTPException(400, "Not gzipped JSON") from None
    return page


TEXT = {"title": 200, "summary": 1000, "kind": 40, "boss": 60, "difficulty": 20, "team": 80}


def _checked(page) -> tuple[int, bool, str, dict]:
    """(version, final, html, the page's index row), or a 400 that says what is wrong."""
    try:
        version, html, info = page["version"], page["html"], page["info"]
        if type(version) is not int or not 0 < version < 1 << 53:
            raise ValueError("version")
        if not isinstance(html, str) or not html.lstrip()[:15].lower() == "<!doctype html>" or not (
                "</head>" in html and "</body>" in html):
            raise ValueError("html")
        row = {}
        for k, longest in TEXT.items():
            if k in info:
                if not isinstance(info[k], str) or len(info[k]) > longest:
                    raise ValueError(k)
                row[k] = info[k]
        if not row.get("title"):
            raise ValueError("title")
        row["date"] = date.fromisoformat(info["date"]).isoformat()
        if type(info.get("pulls", 0)) is not int or not 0 <= info.get("pulls", 0) < 1000:
            raise ValueError("pulls")
        row["pulls"] = info.get("pulls", 0)
        if info.get("killed") is True:
            row["killed"] = True
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise HTTPException(400, f"Missing or wrong: {exc}") from None
    return version, page.get("final") is True, html, row


def _store(conn, slug: str, version: int, final: bool, page: bytes, info: dict) -> bool:
    """False if a version as new as this one is there already."""
    cur = conn.execute(
        """INSERT INTO live_pages AS p (slug, version, final, info) VALUES (%s, %s, %s, %s)
           ON CONFLICT (slug) DO UPDATE SET version = EXCLUDED.version, final = EXCLUDED.final, info = EXCLUDED.info,
             updated_at = NOW(),
             corrected_at = CASE WHEN p.public AND p.final THEN NOW() ELSE p.corrected_at END
           WHERE p.version < EXCLUDED.version""",
        (slug, version, final, json.dumps(info)))
    if not cur.rowcount:
        return False
    conn.execute("INSERT INTO live_versions (slug, version, final, page, info) VALUES (%s, %s, %s, %s, %s)",
                 (slug, version, final, page, json.dumps(info)))
    conn.execute(
        """DELETE FROM live_versions WHERE slug = %s AND version NOT IN
             (SELECT version FROM live_versions WHERE slug = %s ORDER BY version DESC LIMIT %s)""",
        (slug, slug, KEPT_FINAL if final else KEPT))
    return True


def _row(conn, slug: str) -> dict:
    row = conn.execute("SELECT * FROM live_pages WHERE slug = %s", (slug,)).fetchone()
    if not row:
        raise HTTPException(404, "No such page")
    return row


def _state(conn, slug: str) -> dict:
    r = _row(conn, slug)
    return {"slug": slug, "version": r["version"], "final": r["final"], "public": r["public"],
            "has_link": r["link"] is not None}


@api.put("/{slug}")
async def put(slug: str, request: Request) -> JSONResponse:
    _allow(request)
    _slug(slug)
    sent = await _read(request, MAX_SENT)

    def store():
        version, final, html, info = _checked(_unpack(sent))
        page = gzip.compress(html.encode(), 6)
        with db.session() as conn:
            known = conn.execute("SELECT 1 FROM live_pages WHERE slug = %s", (slug,)).fetchone()
            if not known and conn.execute("SELECT COUNT(*) AS n FROM live_pages").fetchone()["n"] >= MAX_PAGES:
                raise HTTPException(507, "Too many pages are kept already")
            stored = _store(conn, slug, version, final, page, info)
            conn.commit()
            state = _state(conn, slug)
        _forget()
        return {"stored": stored, **state}
    return JSONResponse(await run_in_threadpool(store))


@api.get("/{slug}")
def get(slug: str, request: Request) -> JSONResponse:
    _allow(request)
    with db.session() as conn:
        state = _state(conn, slug)
        kept = conn.execute("SELECT version, final, sent_at, LENGTH(page) AS bytes FROM live_versions"
                            " WHERE slug = %s ORDER BY version DESC", (slug,)).fetchall()
    return JSONResponse({**state, "versions": [{**v, "sent_at": v["sent_at"].isoformat()} for v in kept]})


@api.delete("/{slug}")
def delete(slug: str, request: Request) -> JSONResponse:
    _allow(request)
    _slug(slug)
    with db.session() as conn:
        _row(conn, slug)
        conn.execute("DELETE FROM live_pages WHERE slug = %s", (slug,))
        conn.commit()
    _forget()
    with _lock:
        for k in [k for k in _drawn if k[0] == slug]:
            _drawn.pop(k, None)
    return JSONResponse({"deleted": slug})


@api.post("/{slug}/link")
def new_link(slug: str, request: Request) -> JSONResponse:
    _allow(request)
    secret = secrets.token_urlsafe(32)
    with db.session() as conn:
        _row(conn, slug)
        conn.execute("UPDATE live_pages SET link = %s WHERE slug = %s", (_digest(secret), slug))
        conn.commit()
    _forget()
    return JSONResponse({"path": f"/live/{secret}"})


@api.delete("/{slug}/link")
def no_link(slug: str, request: Request) -> JSONResponse:
    _allow(request)
    with db.session() as conn:
        _row(conn, slug)
        conn.execute("UPDATE live_pages SET link = NULL WHERE slug = %s", (slug,))
        conn.commit()
        state = _state(conn, slug)
    _forget()
    return JSONResponse(state)


@api.post("/{slug}/public")
async def set_public(slug: str, request: Request) -> JSONResponse:
    _allow(request)
    _slug(slug)
    public = (await _json(request)).get("public")
    if type(public) is not bool:
        raise HTTPException(400, 'Send {"public": true} or {"public": false}')

    def store():
        with db.session() as conn:
            _row(conn, slug)
            conn.execute("UPDATE live_pages SET public = %s WHERE slug = %s", (public, slug))
            conn.commit()
            state = _state(conn, slug)
        _forget()
        return state
    return JSONResponse(await run_in_threadpool(store))


@api.post("/{slug}/restore")
async def restore(slug: str, request: Request) -> JSONResponse:
    _allow(request)
    wanted = (await _json(request)).get("version")

    def store():
        with db.session() as conn:
            row = _row(conn, slug)
            old = conn.execute("SELECT * FROM live_versions WHERE slug = %s AND version = %s",
                               (slug, wanted)).fetchone() if type(wanted) is int else None
            if not old:
                raise HTTPException(404, "That version is not kept")
            info = old["info"] if old.get("info") is not None else row["info"]
            _store(conn, slug, max(row["version"] + 1, int(time.time() * 1000)), old["final"], old["page"], info)
            conn.commit()
            state = _state(conn, slug)
        _forget()
        return state
    return JSONResponse(await run_in_threadpool(store))


# ---- showing ----

_states: OrderedDict[tuple, tuple[float, dict | None]] = OrderedDict()  # what is shown -> (asked at, its row)
_drawn: OrderedDict[tuple, bytes] = OrderedDict()  # (slug, version, ...) -> the page as it goes out, gzipped
_rows: tuple[float, list[dict]] | None = None  # (good until, the public pages)
_changes = 0  # goes up with every change; what was read before one must not be remembered after it
_away_until = 0.0  # don't ask the database for a public page before this
AWAY_S = 10
_lock = threading.Lock()  # around all of the above. Never held while the database is asked
_drawing = threading.Lock()  # many are waiting for a new version: one draws it, the others get the same bytes


def _forget() -> None:
    global _rows, _changes, _away_until
    with _lock:
        _states.clear()
        _rows, _away_until = None, 0.0
        _changes += 1


def _digest(secret: str) -> bytes:
    return hashlib.sha256(secret.encode()).digest()


def _find(by: str, value) -> dict | None:
    """A page's row by its link or by its slug. Asked at most once in FRESH_S, however many are watching."""
    now = time.monotonic()
    with _lock:
        entry, changes = _states.get((by, value)), _changes
    if entry and now - entry[0] < FRESH_S:
        return entry[1]
    where = {"link": "link = %s", "slug": "slug = %s AND public"}[by]
    with db.session() as conn:
        row = conn.execute(f"SELECT * FROM live_pages WHERE {where}", (value,)).fetchone()
    with _lock:
        if changes == _changes:
            _states[by, value] = (now, row)
            _states.move_to_end((by, value))
            while len(_states) > 1000:
                _states.popitem(last=False)
    return row


def _script_hash(html: str) -> str:
    """For the policy of our own page around it: exactly the script in it may run."""
    code = re.search(r"<script>(.*?)</script>", html, re.S)[1]
    return "'sha256-" + base64.b64encode(hashlib.sha256(code.encode()).digest()).decode() + "'"


SECRET = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow, noarchive",
          "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"}
SHELL_POLICY = (f"default-src 'none'; script-src {_script_hash(SHELL)}; style-src 'unsafe-inline'; img-src data:; "
                "connect-src 'self'; frame-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
PAGE_POLICY = ("sandbox allow-scripts allow-popups allow-popups-to-escape-sandbox allow-downloads "
               "allow-top-navigation-by-user-activation; default-src 'none'; "
               "script-src 'unsafe-inline' 'self'; style-src 'unsafe-inline' https://fonts.googleapis.com; "
               "font-src data: https://fonts.gstatic.com; img-src 'self' data: blob:; "
               "base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
GONE = '<!doctype html><meta charset="utf-8"><title>Not here</title><p style="font-family:system-ui;padding:40px">{}</p>'

NOTE = ('<div style="background:#e0a526;color:#10131c;font:600 14px/1.4 system-ui,sans-serif;text-align:center;'
        'padding:7px 16px">{}</div>')


def _draw(row: dict, private: bool) -> bytes:
    """The stored page with what the site adds: the note on top, report_ux and, for the link, the bridge."""
    others = () if private else tuple(r["slug"] for r in public_rows())  # its "related reports" strip names them
    key = (row["slug"], row["version"], private, row["corrected_at"], others)
    with _drawing:
        with _lock:
            page = _drawn.get(key)
        if page is None:
            page = _dress(row, private)
            with _lock:
                _drawn[key] = page
                while len(_drawn) > 8:
                    _drawn.popitem(last=False)
    return page


def _dress(row: dict, private: bool) -> bytes:
    with db.session() as conn:
        stored = conn.execute("SELECT page FROM live_versions WHERE slug = %s AND version = %s",
                              (row["slug"], row["version"])).fetchone()
    if stored is None:
        _forget()
        raise HTTPException(404, "That version is no longer kept")
    html = gzip.decompress(stored["page"]).decode()
    note = ""
    if not row["final"]:
        note = NOTE.format("NOT FINAL. The raid is still going on, and the numbers change after every pull.")
    elif row["corrected_at"]:
        note = NOTE.format(f"Corrected on {row['corrected_at']:%d %B %Y}.")
    body = re.search(r"<body[^>]*>", html)
    at = body.end() if body else 0
    html = html[:at] + note + html[at:]
    if private:
        html = html.replace("</head>", '<meta name="robots" content="noindex">\n</head>', 1)
        end = html.rfind("</body>")
        html = reports.with_ux(html[:end] + f"<script>{BRIDGE}</script>\n" + html[end:])
    else:
        html = reports.dressed(row["slug"], html)
    return gzip.compress(html.encode(), 5)


def _send(request: Request, gzipped: bytes, headers: dict) -> Response:
    headers = {**headers, "Content-Security-Policy": PAGE_POLICY, "Vary": "Accept-Encoding"}
    if "gzip" in request.headers.get("accept-encoding", ""):
        return Response(gzipped, media_type="text/html; charset=utf-8", headers={**headers, "Content-Encoding": "gzip"})
    return Response(gzip.decompress(gzipped), media_type="text/html; charset=utf-8", headers=headers)


def _linked(secret: str) -> dict | None:
    return _find("link", _digest(secret)) if len(secret) < 100 else None


@pages.get("/live/{secret}")
def shell(secret: str) -> HTMLResponse:
    if not _linked(secret):
        return HTMLResponse(GONE.format("This link doesn't work, or not any more."), 404, SECRET)
    return HTMLResponse(SHELL, headers={**SECRET, "Content-Security-Policy": SHELL_POLICY})


@pages.get("/live/{secret}/status")
def status(secret: str) -> JSONResponse:
    row = _linked(secret)
    if not row:
        return JSONResponse({"gone": True}, 404, SECRET)
    return JSONResponse({"version": row["version"], "pulls": row["info"]["pulls"], "last": row["info"]["title"],
                         "state": "Final" if row["final"] else "Not final: renews itself after every pull",
                         "updated": row["updated_at"].isoformat()}, headers=SECRET)


@pages.get("/live/{secret}/page")
def linked_page(secret: str, request: Request) -> Response:
    row = _linked(secret)
    if not row:
        return HTMLResponse(GONE.format("This link doesn't work any more."), 404, SECRET)
    return _send(request, _draw(row, private=True), SECRET)


def public_page(slug: str, request: Request) -> Response | None:
    """A sent page that was made public, for /reports/<slug>. None if there is none, or the database is away."""
    global _away_until
    if not os.environ.get("DATABASE_URL") or time.monotonic() < _away_until:
        return None
    try:
        row = _find("slug", slug)
        return row and _send(request, _draw(row, private=False), {"Cache-Control": "no-cache"})
    except (psycopg.Error, OSError) as exc:
        print(f"Public live page could not be read: {type(exc).__name__}", flush=True)
        _away_until = time.monotonic() + AWAY_S  # don't let every visitor wait for it
        return None


def public_rows() -> list[dict]:
    """Index rows of the public pages. The index must still work when the database doesn't."""
    global _rows
    good_for = FRESH_S
    if not os.environ.get("DATABASE_URL"):
        return []
    with _lock:
        known, changes = _rows, _changes
    if known and time.monotonic() < known[0]:
        return known[1]
    try:
        with db.session() as conn:
            found = conn.execute("SELECT slug, info FROM live_pages WHERE public").fetchall()
    except Exception as exc:
        print(f"Public live pages could not be listed: {type(exc).__name__}", flush=True)
        found, good_for = [], 60  # don't let every visitor wait for a database that is away
    rows = [{"slug": r["slug"], **r["info"]} for r in found]
    with _lock:
        if changes == _changes:
            _rows = (time.monotonic() + good_for, rows)
    return rows


reports.more_rows = public_rows
