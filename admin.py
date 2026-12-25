"""Admin API + page for manually overriding event/WCL categorization.

Auth: a single shared ADMIN_TOKEN env var. Clients send it as a Bearer token in
the Authorization header. The /admin page prompts for it once and stashes it in
localStorage.

Endpoints (all under /api/admin):
  GET    /events                   List events with their current overrides
  POST   /events/{raid_id}         Upsert override for one event
  DELETE /events/{raid_id}         Remove override for one event
  GET    /wcl-reports              List WCL reports with their current overrides
  POST   /wcl-reports/{code}       Upsert override for one report
  DELETE /wcl-reports/{code}       Remove override for one report
  GET    /tabs                     Tabs admin.html shows only after login
  GET    /raiders                  The list of raiders, as HTML
  GET    /raiders/page?name=       One raider's page, as HTML
"""

import hashlib
import hmac
import os
import threading
import time
from collections import OrderedDict
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, field_validator

import db
import raiders
from live_pages import visitor


router = APIRouter()


TRIES, TRIES_S = 10, 5 * 60  # different wrong tokens from one address before it has to wait, at most this long
_wrong: OrderedDict[str, dict[bytes, float]] = OrderedDict()  # address -> hash of a wrong token -> when
_lock = threading.Lock()


def _require_token(request: Request) -> None:
    expected = os.environ.get("ADMIN_TOKEN")
    if not expected:
        raise HTTPException(status_code=503, detail="ADMIN_TOKEN not configured on server")
    authorization = request.headers.get("authorization")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer token")
    given = authorization.removeprefix("Bearer ").strip().encode()
    who, now = visitor(request), time.monotonic()
    with _lock:
        wrong = {token: at for token, at in _wrong.get(who, {}).items() if now - at < TRIES_S}
        if len(wrong) >= TRIES:
            # Tries made while waiting don't count, so the wait never gets longer.
            wait = int(TRIES_S - (now - min(wrong.values()))) + 1
            raise HTTPException(status_code=429, detail=f"Too many wrong tokens. Try again in {wait} seconds",
                                headers={"Retry-After": str(wait)})
        if hmac.compare_digest(given, expected.encode()):
            _wrong.pop(who, None)
            return
        # The same wrong token again is one try: the page sends it with every request.
        _wrong[who] = {hashlib.sha256(given).digest(): now, **wrong}
        _wrong.move_to_end(who)
        while len(_wrong) > 10_000:
            _wrong.popitem(last=False)
    raise HTTPException(status_code=403, detail="Invalid token")


def may_see_raiders(request: Request) -> None:
    """The one place that decides who may see the raider pages: for now, the admin.
    It runs before anything is looked up, so a refusal never tells whether a name exists."""
    _require_token(request)


class _Body(BaseModel):
    @field_validator("*")
    @classmethod
    def no_zero_bytes(cls, value):
        if any("\0" in v for v in (value if isinstance(value, list) else [value]) if isinstance(v, str)):
            raise ValueError("Text can't hold a zero byte")
        return value


class EventOverrideBody(_Body):
    difficulty: str | None = None
    series_suffix: str | None = None
    excluded: bool = False
    wcl_codes: list[str] = []
    notes: str | None = None


class WclOverrideBody(_Body):
    excluded: bool = False
    forced_raid_id: str | None = None
    notes: str | None = None


@router.get("/events")
def list_events(request: Request) -> JSONResponse:
    _require_token(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT e.raid_id, e.unixtime, e.title, e.leader_id,
                       (e.data->>'leadername') AS leader_name,
                       o.difficulty, o.series_suffix, o.excluded, o.wcl_codes, o.notes
                FROM events e
                LEFT JOIN event_overrides o ON o.raid_id = e.raid_id
                ORDER BY e.unixtime DESC
                """
            )
            rows = [dict(r) for r in cur.fetchall()]
    return JSONResponse({"events": rows})


@router.post("/events/{raid_id}")
def upsert_event(
    raid_id: str, body: EventOverrideBody, request: Request
) -> JSONResponse:
    _require_token(request)
    with db.session() as conn:
        db.upsert_event_override(
            conn,
            raid_id,
            difficulty=body.difficulty or None,
            series_suffix=body.series_suffix or None,
            excluded=body.excluded,
            wcl_codes=body.wcl_codes,
            notes=body.notes,
        )
    return JSONResponse({"ok": True})


@router.delete("/events/{raid_id}")
def delete_event(raid_id: str, request: Request) -> JSONResponse:
    _require_token(request)
    with db.session() as conn:
        db.delete_event_override(conn, raid_id)
    return JSONResponse({"ok": True})


@router.get("/wcl-reports")
def list_wcl_reports(request: Request) -> JSONResponse:
    _require_token(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT r.code, r.start_time_ms, r.title, r.zone_name, r.owner_name,
                       r.raid_id AS auto_raid_id, r.difficulty AS auto_difficulty,
                       jsonb_array_length(r.roster) AS roster_size,
                       o.excluded, o.forced_raid_id, o.notes
                FROM wcl_reports r
                LEFT JOIN wcl_report_overrides o ON o.code = r.code
                ORDER BY r.start_time_ms DESC
                LIMIT 500
                """
            )
            rows = [dict(r) for r in cur.fetchall()]
    return JSONResponse({"reports": rows})


@router.post("/wcl-reports/{code}")
def upsert_wcl(code: str, body: WclOverrideBody, request: Request) -> JSONResponse:
    _require_token(request)
    with db.session() as conn:
        db.upsert_wcl_override(
            conn,
            code,
            excluded=body.excluded,
            forced_raid_id=body.forced_raid_id or None,
            notes=body.notes,
        )
    return JSONResponse({"ok": True})


@router.delete("/wcl-reports/{code}")
def delete_wcl(code: str, request: Request) -> JSONResponse:
    _require_token(request)
    with db.session() as conn:
        db.delete_wcl_override(conn, code)
    return JSONResponse({"ok": True})


ADMIN_HTML_PATH = Path(__file__).parent / "admin.html"


# Nothing between here and the browser may keep a copy, and the public API
# description doesn't list the routes.
_PRIVATE = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex"}


@router.get("/tabs", include_in_schema=False, dependencies=[Depends(may_see_raiders)])
def extra_tabs() -> JSONResponse:
    """admin.html is served to anyone, so it doesn't name these tabs itself."""
    return JSONResponse({"tabs": [{"id": "raiders", "label": "Raiders"}]}, headers=_PRIVATE)


@router.get("/raiders", include_in_schema=False, dependencies=[Depends(may_see_raiders)])
def list_raiders() -> HTMLResponse:
    return HTMLResponse(raiders.list_page(), headers=_PRIVATE)


@router.get("/raiders/page", include_in_schema=False, dependencies=[Depends(may_see_raiders)])
def raider(name: str = "") -> HTMLResponse:
    page = raiders.raider_page(name)
    if page is None:
        raise HTTPException(status_code=404, detail="No such raider", headers=_PRIVATE)
    return HTMLResponse(page, headers=_PRIVATE)



def admin_page() -> HTMLResponse:
    if not ADMIN_HTML_PATH.exists():
        return HTMLResponse("<h1>admin.html missing</h1>", status_code=500)
    return HTMLResponse(ADMIN_HTML_PATH.read_text())
