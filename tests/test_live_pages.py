"""Pages sent to the site during a raid: who may send, who may see, and what is kept."""

import contextlib
import gzip
import json
import re
import sys
import threading
import time

import pytest

import live_pages
import reports

KEY = "k" * 40
AUTH = {"Authorization": f"Bearer {KEY}"}
URL = "/api/live/test-night"
INFO = {"title": "Test night", "date": "2027-01-05", "pulls": 3, "kind": "prog night", "boss": "Ula'tek", "difficulty": "Mythic"}


def body(version, text="first", final=False, **info):
    html = f"<!doctype html><html><head><title>t</title></head><body><h2>{text}</h2></body></html>"
    return gzip.compress(json.dumps({"version": version, "final": final, "html": html, "info": {**INFO, **info}}).encode())


@pytest.fixture
def site(client, monkeypatch):
    monkeypatch.setenv("LIVE_KEY", KEY)
    monkeypatch.setattr(live_pages, "FRESH_S", 0)
    client.headers.update(AUTH)
    return client


def link(site):
    return site.post(URL + "/link").json()["path"]


def test_only_the_right_key(client, monkeypatch):
    calls = [("PUT", URL), ("GET", URL), ("DELETE", URL), ("POST", URL + "/link"), ("DELETE", URL + "/link"),
             ("POST", URL + "/public"), ("POST", URL + "/restore")]
    for key in (None, "short"):  # nothing set, or too weak: closed
        monkeypatch.setenv("LIVE_KEY", key) if key else None
        assert {client.request(*c, headers={"Authorization": f"Bearer {key or ''}"}).status_code for c in calls} == {503}
    monkeypatch.setenv("LIVE_KEY", KEY)
    monkeypatch.setenv("ADMIN_TOKEN", "a" * 40)
    assert {client.request(*c, headers={"Authorization": "Bearer " + "a" * 40}).status_code for c in calls} == {401}
    assert client.get("/api/admin/events", headers=AUTH).status_code == 403  # nor is this one the admin's
    # Repeated wrong keys never lock out the real 256-bit LIVE_KEY on raid night.
    for _ in range(15):
        assert client.get(URL, headers={"Authorization": "Bearer \u00e5".encode("latin-1")}).status_code == 401
    assert client.get(URL, headers=AUTH).status_code == 404


def test_private_until_told_otherwise(site):
    assert site.put(URL, content=body(1)).json() == {
        "stored": True, "slug": "test-night", "version": 1, "final": False, "public": False, "has_link": False}
    seen = lambda: (site.get("/reports/test-night").status_code, "/reports/test-night" in site.get("/reports").text,
                    any(r["slug"] == "test-night" for r in site.get("/api/reports").json()["reports"]))
    assert seen() == (404, False, False)
    path = link(site)
    page = site.get(path + "/page")
    assert "first" in page.text and "NOT FINAL" in page.text
    for r in (page, site.get(path), site.get(path + "/status")):
        assert "noindex" in r.headers["x-robots-tag"] and r.headers["cache-control"] == "no-store"
        assert r.headers["referrer-policy"] == "no-referrer"
    assert seen() == (404, False, False)

    site.post(URL + "/public", json={"public": True})
    assert seen() == (200, True, True)
    site.post(URL + "/public", json={"public": False})
    assert seen() == (404, False, False)


def test_a_cancelled_or_replaced_link_is_dead(site):
    site.put(URL, content=body(1))
    first, second = link(site), link(site)
    assert first != second and site.get(first).status_code == 404 and site.get(second).status_code == 200
    site.delete(URL + "/link")
    assert [site.get(second + end).status_code for end in ("", "/page", "/status")] == [404] * 3
    assert site.get("/live/" + "x" * 5000).status_code == 404


def test_a_page_cannot_reach_the_rest_of_the_site(site):
    site.put(URL, content=body(1))
    site.post(URL + "/public", json={"public": True})
    path = link(site)
    for r in (site.get(path + "/page"), site.get("/reports/test-night")):
        policy = r.headers["content-security-policy"]
        assert policy.startswith("sandbox ") and "allow-same-origin" not in policy and "default-src 'none'" in policy
        assert "connect-src" not in policy
    shell = site.get(path)
    assert re.search(r"script-src 'sha256-[^']+'; ", shell.headers["content-security-policy"])


def test_the_newest_wins_and_the_older_ones_stay(site, monkeypatch):
    monkeypatch.setattr(live_pages, "KEPT", 3)
    monkeypatch.setattr(live_pages, "KEPT_FINAL", 2)
    path_of = lambda: site.get(path + "/page").text
    site.put(URL, content=body(10, "ten"))
    path = link(site)
    site.put(URL, content=body(30, "thirty", pulls=5))
    assert site.put(URL, content=body(20, "late")).json()["stored"] is False
    assert site.put(URL, content=body(30, "again")).json()["stored"] is False
    assert "thirty" in path_of() and site.get(path + "/status").json()["pulls"] == 5
    assert site.post(URL + "/restore", json={"version": 10}).status_code == 200
    assert "ten" in path_of() and site.get(path + "/status").json()["pulls"] == 3
    assert site.post(URL + "/restore", json={"version": 11}).status_code == 404
    newest = site.get(URL).json()["version"]
    site.put(URL, content=body(newest + 1, "after", final=True))
    assert "after" in path_of() and "NOT FINAL" not in path_of()
    assert len(site.get(URL).json()["versions"]) == 2  # fewer once it is final
    for n in range(2, 5):
        site.put(URL, content=body(newest + n))
    assert len(site.get(URL).json()["versions"]) == 3


def test_delete_live_page_and_missing_version_guard(site, conn):
    site.put(URL, content=body(1, "gone-soon"))
    path = link(site)
    site.post(URL + "/public", json={"public": True})
    assert site.get("/reports/test-night").status_code == 200

    # If the version row is pruned out from under live_pages, serving returns 404 instead of 500.
    live_pages._drawn.clear()
    conn.execute("DELETE FROM live_versions WHERE slug = %s", ("test-night",))
    conn.commit()
    assert site.get(path + "/page").status_code == 404
    assert site.get("/reports/test-night").status_code == 404

    # DELETE /api/live/{slug} removes the page cleanly and rejects static slugs or missing pages.
    assert site.delete(URL).json() == {"deleted": "test-night"}
    assert site.get(URL).status_code == 404
    assert site.get(path).status_code == 404
    assert site.get("/reports/test-night").status_code == 404
    assert site.delete(URL).status_code == 404
    assert site.delete(f"/api/live/{reports.load_index()[0]['slug']}").status_code == 409


def test_a_change_to_a_finished_public_page_says_so(site):
    site.put(URL, content=body(1, final=True))
    site.post(URL + "/public", json={"public": True})
    assert "Corrected on" not in site.get("/reports/test-night").text
    site.put(URL, content=body(2, final=True))
    assert "Corrected on" in site.get("/reports/test-night").text


def test_what_is_refused(site, monkeypatch):
    status = lambda content, url=URL: site.put(url, content=content).status_code
    assert status(b"junk") == 400 and status(gzip.compress(b"[]")) == 400 and status(body(1)[:-9]) == 400
    assert status(body(0)) == 400 and status(body(True)) == 400 and status(body(1, title="")) == 400
    assert status(body(1, date="soon")) == 400 and status(body(1, summary="x" * 1001)) == 400
    assert status(b"x" * (live_pages.MAX_SENT + 1)) == 413
    assert status(gzip.compress(b" " * (live_pages.MAX_PAGE + 1))) == 413  # small as sent, large unpacked
    assert status(body(1), "/api/live/No_Such") == 400
    assert status(body(1), f"/api/live/{reports.load_index()[0]['slug']}") == 409
    monkeypatch.setattr(live_pages, "MAX_PAGES", 1)
    assert status(body(1)) == 200 and status(body(1), URL + "-2") == 507 and status(body(2)) == 200


def test_the_reports_still_work_without_a_database(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://127.0.0.1:1/none")
    asked = []

    def away():
        asked.append(1)
        raise OSError("no database")
    monkeypatch.setattr(live_pages.db, "session", away)
    live_pages._forget()
    assert reports.load_index() and reports.load_index()
    assert len(asked) == 1  # only the first visitor waits for it
    live_pages._forget()


def test_an_unknown_report_is_still_just_unknown_without_a_database(client, monkeypatch):
    asked = []

    def away():
        asked.append(1)
        raise live_pages.psycopg.OperationalError("away")
    monkeypatch.setattr(live_pages.db, "session", away)
    live_pages._forget()
    monkeypatch.setattr(live_pages, "_away_until", 0.0)
    assert [client.get("/reports/no-such-page").status_code for _ in range(3)] == [404] * 3
    assert len(asked) == 1  # only the first visitor waits for it


def test_what_was_read_before_a_change_is_not_remembered_after_it(site, monkeypatch):
    monkeypatch.setattr(live_pages, "FRESH_S", 60)
    site.put(URL, content=body(1))
    path = link(site)
    real = live_pages.db.session

    @contextlib.contextmanager
    def slow():
        with real() as conn:
            yield conn
        live_pages._forget()  # somebody cancelled the link while this was reading
    monkeypatch.setattr(live_pages.db, "session", slow)
    assert site.get(path).status_code == 200
    assert not live_pages._states


def test_readers_and_changes_at_the_same_moment(monkeypatch):
    """The caches are emptied while others read them. Made-up database, many threads, switching as often as it can."""
    page = gzip.compress(b"<!doctype html><html><head></head><body>x</body></html>")
    row = {"slug": "n", "version": 1, "final": False, "public": True, "corrected_at": None, "info": INFO}

    class Conn:
        def execute(self, q, args=()):
            self.q = q
            return self

        def fetchone(self):
            return {"page": page} if "live_versions" in self.q else dict(row)

        def fetchall(self):
            return [{"slug": "n", "info": INFO}]

    monkeypatch.setenv("DATABASE_URL", "made up")
    monkeypatch.setattr(live_pages.db, "session", lambda: contextlib.nullcontext(Conn()))
    monkeypatch.setattr(live_pages, "FRESH_S", 0.0005)
    wrong, until, often = [], time.monotonic() + 2, sys.getswitchinterval()

    def read():
        while time.monotonic() < until and not wrong:
            try:
                assert live_pages._find("slug", "n")["slug"] == "n" and live_pages.public_rows()[0]["slug"] == "n"
                assert live_pages._draw(dict(row), True)
            except Exception as exc:
                wrong.append(repr(exc))

    def change():
        while time.monotonic() < until:
            row["version"] += 1
            live_pages._forget()
            time.sleep(0.0002)
    sys.setswitchinterval(1e-6)
    try:
        threads = [threading.Thread(target=f) for f in [read] * 12 + [change]]
        [t.start() for t in threads]
        [t.join() for t in threads]
    finally:
        sys.setswitchinterval(often)
        live_pages._forget()
        live_pages._drawn.clear()
    assert not wrong
