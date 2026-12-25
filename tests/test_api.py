"""The public API and the admin token."""

import json

import db
import reports

START = 1_790_000_000


def add_event(conn, raid_id="1", title="Heroic run", channel="signups", **extra):
    db.upsert_event(conn, {
        "raidid": raid_id, "unixtime": START, "leaderid": "9", "leadername": "Lead", "title": title,
        "channelName": channel, "signups": [{"userid": "5", "name": "Ann", "class": "Mage", "role": "Ranged",
                                             "note": "private note"}], **extra})


def add_report(conn, code, start_ms, fights, roster=None, raid_id=None, title="Raid", end_ms=None):
    roster = roster or [{"id": i, "name": f"P{i}", "subType": "Mage"} for i in range(10)]
    conn.execute(
        "INSERT INTO wcl_reports (code, start_time_ms, end_time_ms, title, zone_name, owner_name, raid_id, roster,"
        " difficulty, fights) VALUES (%s,%s,%s,%s,'The Venomous Abyss','Ann',%s,%s,'Heroic',%s)",
        (code, start_ms, end_ms or start_ms + 10_000_000, title, raid_id, json.dumps(roster),
         json.dumps({"report_start_ms": start_ms, "fights": fights})))
    conn.commit()


def pulls(n, kill_last=True, offset=0):
    return [{"id": i + 1, "encounterID": 3492, "name": "Ula'tek", "difficulty": 4, "kill": kill_last and i == n - 1,
             "startTime": offset + i * 600_000, "endTime": offset + i * 600_000 + 120_000 + i * 3_000,
             "fightPercentage": 50 - i / 10} for i in range(n)]


def test_public_events_carry_only_the_listed_fields(conn, client):
    add_event(conn, secret="x", announcement="y")
    ev = client.get("/api/events").json()["events"][0]
    assert "secret" not in ev and "announcement" not in ev
    assert ev["signups"][0]["name"] == "Ann" and "note" not in ev["signups"][0]


def test_archive_channel_repost_is_not_a_second_raid(conn, client):
    add_event(conn, "100")
    add_event(conn, "200", channel="raid-archive")
    assert [e["raidid"] for e in client.get("/api/events").json()["events"]] == ["100"]


def test_admin_change_shows_at_once_despite_the_cache(conn, client, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "right")
    add_event(conn)
    first = client.get("/api/events")
    assert client.get("/api/events", headers={"If-None-Match": first.headers["etag"]}).status_code == 304
    auth = {"Authorization": "Bearer right"}
    assert client.post("/api/admin/events/1", json={"excluded": True}, headers=auth).status_code == 200
    assert client.get("/api/events").json()["count"] == 0


def test_admin_needs_the_right_token(client, monkeypatch):
    url = "/api/admin/events"
    assert client.get(url, headers={"Authorization": "Bearer "}).status_code == 503  # none configured: closed
    monkeypatch.setenv("ADMIN_TOKEN", "right")
    assert client.get(url).status_code == 401
    assert client.get(url, headers={"Authorization": "Bearer wrong"}).status_code == 403
    assert client.get(url, headers={"Authorization": "Bearer wröng".encode()}).status_code == 403
    assert client.get(url, headers={"Authorization": "Bearer right"}).status_code == 200


def test_every_admin_route_checks_the_token(client, monkeypatch):
    import admin

    monkeypatch.setenv("ADMIN_TOKEN", "right")
    for route in admin.router.routes:
        for method in route.methods:
            path = "/api/admin" + route.path.format(raid_id="1", code="1")
            assert client.request(method, path, json={}).status_code == 401, (method, path)


def test_report_slug_cannot_leave_the_folder():
    assert reports.report_file("../serve") is None
    assert reports.report_file("..\\serve") is None
    assert reports.report_file(reports.load_index()[0]["slug"]) is not None


def test_same_raid_from_two_uploaders_counts_once(conn, client):
    """Second uploader: clock 110s off, joined for the last 30 pulls."""
    night = pulls(60)
    add_report(conn, "A", START * 1000, night)
    late = [{**f, "id": i} for i, f in enumerate(night[30:], 1)]
    add_report(conn, "B", START * 1000 + 110_000, late)
    boss = client.get("/api/bosses").json()["bosses"][0]
    assert (boss["kills"], boss["wipes"]) == (1, 59)


def test_two_raids_on_one_evening_stay_two(conn, client):
    add_report(conn, "A", START * 1000, pulls(30))
    other = [{**f, "endTime": f["endTime"] + 40_000 + 7_000 * i} for i, f in enumerate(pulls(30, offset=300_000))]
    add_report(conn, "B", START * 1000, other)
    boss = client.get("/api/bosses").json()["bosses"][0]
    assert (boss["kills"], boss["wipes"]) == (2, 58)


def test_resets_and_lfr_are_not_pulls_but_a_short_kill_is(conn, client):
    fights = pulls(55)
    fights.append({**fights[0], "id": 90, "startTime": 0, "endTime": 19_999})
    fights.append({**fights[0], "id": 91, "difficulty": 1})
    fights.append({**fights[0], "id": 92, "kill": True, "startTime": 50_000_000, "endTime": 50_015_000})
    add_report(conn, "A", START * 1000, fights)
    bosses = client.get("/api/bosses").json()["bosses"]
    assert [(b["difficulty"], b["kills"], b["wipes"]) for b in bosses] == [("Heroic", 2, 54)]


def test_second_upload_of_a_linked_raid_is_not_a_gap_fill(conn, client):
    add_event(conn)
    add_report(conn, "A", START * 1000, pulls(3), raid_id="1")
    add_report(conn, "B", START * 1000 + 600_000, pulls(3), title="Piian heroic")
    assert client.get("/api/events").json()["wcl_gap_fill_count"] == 0


def test_a_zero_byte_is_a_bad_request_everywhere(conn, client, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "right")
    add_event(conn)
    add_report(conn, "madeup", START * 1000, pulls(60), raid_id="1")
    for url in ("/api/character-progression?names=Ann%00", "/api/character-progression?names=Ann,%00",
                "/api/boss-attempts?encounterID=3492&difficulty=%00", "/api/events?%00=1", "/reports/%00", "/reports/a%00b",
                "/live/%00", "/live/%00/status", "/live/%00/page", "/api/live/%00", "/reports/_ux/%00", "/%00", "/assets/%00.js"):
        r = client.get(url)
        assert (r.status_code, r.text) == (400, "Bad request"), url
    auth = {"Authorization": "Bearer right"}
    for url in ("/api/admin/events/%00", "/api/admin/wcl-reports/%00"):
        assert client.post(url, json={}, headers=auth).status_code == client.delete(url, headers=auth).status_code == 400
    for url, body in (("events/1", {"notes": "\0"}), ("events/1", {"wcl_codes": ["a", "\0"]}), ("wcl-reports/a", {"forced_raid_id": "\0"})):
        assert client.post(f"/api/admin/{url}", json=body, headers=auth).status_code == 422
    assert client.get("/api/character-progression?names=%2500,Åsa").json() == {"kills": []}  # an odd name is still a name
