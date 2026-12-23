"""The 15-minute job: what a refresh may change, and what a failure may not lose."""

import copy

import pytest

import archive
import db
import enrich_wcl_auto
import wcl

START = 1_790_000_000_000  # ms; September 2026


def event(raid_id="1", names=("Ann", "Bob"), **extra):
    signups = [{"userid": n, "name": n, "class": "Mage", "role": "Ranged"} for n in names]
    return {"raidid": raid_id, "unixtime": START // 1000, "leaderid": "9", "title": "Heroic", "signups": signups, **extra}


def signups(conn, raid_id="1"):
    return [s["name"] for e in db.load_all_events(conn) if e["raidid"] == raid_id for s in e["signups"]]


def run_archive(conn, monkeypatch, details):
    """One archiver pass over fake raid-helper answers (raid id -> detail)."""
    now = archive.datetime.now(archive.timezone.utc).timestamp()
    listing = {"events": [{"raidId": r, "unixtime": int(now) - 60} for r in details]}
    monkeypatch.setattr(archive, "fetch_event_list", lambda cfg: listing)
    monkeypatch.setattr(archive, "fetch_event_detail", lambda cfg, rid: details[rid])
    archive._run_raid_helper_archive({"lead_time_sec": 900, "refresh_window_sec": 86400, "request_delay_sec": 0}, conn)


def test_refresh_follows_signup_changes(conn, monkeypatch):
    run_archive(conn, monkeypatch, {"1": event()})
    run_archive(conn, monkeypatch, {"1": event(names=("Ann", "Cid"))})
    assert signups(conn) == ["Ann", "Cid"]


def test_refresh_without_signups_keeps_the_stored_ones(conn, monkeypatch):
    run_archive(conn, monkeypatch, {"1": event()})
    run_archive(conn, monkeypatch, {"1": event(names=())})
    assert signups(conn) == ["Ann", "Bob"]


def test_one_event_postgres_rejects_does_not_stop_the_rest(conn, monkeypatch):
    # Postgres can't store a NUL character in JSONB.
    run_archive(conn, monkeypatch, {"1": event(note="bad \0 text"), "2": event("2")})
    assert signups(conn, "2") == ["Ann", "Bob"]


class Wcl:
    """Fake Warcraft Logs: one guild feed, answers per report code."""

    def __init__(self, monkeypatch, start=START):
        self.reports = {}
        self.start = start
        monkeypatch.setattr(wcl, "WclClient", lambda: None)
        monkeypatch.setattr(enrich_wcl_auto, "REQUEST_DELAY", 0)
        monkeypatch.setattr(enrich_wcl_auto.time, "time", lambda: start / 1000 + self.age)
        self.age = 3600
        monkeypatch.setattr(wcl, "list_guild_reports", lambda c, g: [
            {"code": k, "startTime": start, "endTime": r["end"], "title": r.get("title", "Raid"),
             "zone": {"name": "The Venomous Abyss"}, "owner": {"name": "Ann"}} for k, r in self.reports.items()])
        monkeypatch.setattr(wcl, "fetch_character_reports", lambda *a, **k: [])
        monkeypatch.setattr(wcl, "fetch_report_roster", lambda c, code: {
            "masterData": {"actors": [{"id": i, "name": n} for i, n in enumerate(self.reports[code]["roster"])]}})
        monkeypatch.setattr(wcl, "fetch_report_fights", self._fights)
        monkeypatch.setattr(wcl, "fetch_report_player_details", lambda c, code: None)

    def _fights(self, client, code):
        fights = self.reports[code]["fights"]
        if isinstance(fights, Exception):
            raise fights
        return {"report_start_ms": self.start, "fights": copy.deepcopy(fights)}


KILL = {"id": 1, "encounterID": 3492, "difficulty": 4, "kill": True, "startTime": 0, "endTime": 60_000}


def stored(conn, code="A"):
    r = conn.execute("SELECT * FROM wcl_reports WHERE code = %s", (code,)).fetchone()
    conn.commit()
    return r


def test_a_live_log_picks_up_late_joiners_and_its_real_end(conn, monkeypatch):
    w = Wcl(monkeypatch)
    w.reports["A"] = {"end": START + 60_000, "roster": ["Ann"], "fights": [KILL]}
    enrich_wcl_auto.run(conn)
    before = db.data_version(conn)
    w.reports["A"] = {"end": START + 9_000_000, "roster": ["Ann", "Late"], "fights": [KILL, {**KILL, "id": 2}]}
    enrich_wcl_auto.run(conn)
    row = stored(conn)
    assert [a["name"] for a in row["roster"]] == ["Ann", "Late"]
    assert row["end_time_ms"] == START + 9_000_000
    assert len(row["fights"]["fights"]) == 2
    assert db.data_version(conn) != before  # or the site keeps serving the old numbers


def test_an_empty_answer_never_replaces_stored_data(conn, monkeypatch):
    w = Wcl(monkeypatch)
    w.reports["A"] = {"end": START + 60_000, "roster": ["Ann"], "fights": [KILL]}
    enrich_wcl_auto.run(conn)
    w.reports["A"] = {"end": START + 60_000, "roster": [], "fights": []}
    enrich_wcl_auto.run(conn)
    row = stored(conn)
    assert len(row["roster"]) == 1 and len(row["fights"]["fights"]) == 1


def test_one_bad_report_does_not_block_the_others(conn, monkeypatch):
    w = Wcl(monkeypatch)
    w.reports["BAD"] = {"end": START, "roster": ["x\0y"], "fights": [KILL]}
    w.reports["GOOD"] = {"end": START, "roster": ["Ann"], "fights": [KILL]}
    result = enrich_wcl_auto.run(conn)
    assert stored(conn, "GOOD") and result["failed"] == 1


def test_a_report_whose_fights_failed_is_tried_again_even_when_old(conn, monkeypatch):
    w = Wcl(monkeypatch)
    w.age = 3 * 86400  # uploaded days after the raid, past the refresh window
    w.reports["A"] = {"end": START, "roster": ["Ann"], "fights": RuntimeError("WCL is down")}
    enrich_wcl_auto.run(conn)
    assert stored(conn)["fights"] is None
    w.reports["A"]["fights"] = [KILL]
    enrich_wcl_auto.run(conn)
    assert stored(conn)["fights"]["fights"]


@pytest.mark.parametrize("header", ["2", "1.5", "Wed, 21 Oct 2026 07:28:00 GMT", None])
def test_rate_limit_waits_and_retries_whatever_the_header_says(monkeypatch, header):
    class Resp:
        def __init__(self, code):
            self.status_code, self.headers = code, {"Retry-After": header} if header else {}

        def raise_for_status(self):
            pass

        def json(self):
            return {"data": {"ok": 1}}

    answers, waits = [Resp(429), Resp(200)], []
    monkeypatch.setattr(wcl.requests, "post", lambda *a, **k: answers.pop(0))
    monkeypatch.setattr(wcl.time, "sleep", waits.append)
    c = wcl.WclClient("id", "secret")
    c._token, c._token_expires_at = "t", 1e12
    assert c.query("{x}") == {"ok": 1}
    assert len(waits) == 1 and 0 < waits[0] <= 60
