"""The raider pages: who gets in, and that they show what the reports say."""

import re
from pathlib import Path

import pytest

import raiders
import reports
from tests import raider_pages

RIGHT, WRONG = {"Authorization": "Bearer made-up-token"}, {"Authorization": "Bearer nope"}
ROUTES = ["/api/admin/tabs", "/api/admin/raiders", "/api/admin/raiders/page?name=Testadin", "/api/admin/raiders/page?name=Nobody", "/api/admin/raiders/page"]


@pytest.fixture
def pages(tmp_path, monkeypatch):
    raider_pages.write(tmp_path, ["<img src=x onerror=alert(1)>"])
    monkeypatch.setattr(reports, "REPORTS_DIR", tmp_path)
    monkeypatch.setattr(reports, "INDEX_FILE", tmp_path / "index.json")
    monkeypatch.setattr(raiders, "_kept", None)
    monkeypatch.setenv("ADMIN_TOKEN", "made-up-token")


@pytest.mark.parametrize("url", ROUTES)
def test_no_login_and_wrong_login_learn_nothing(pages, client, url, monkeypatch):
    none, wrong = client.get(url), client.get(url, headers=WRONG)
    assert (none.status_code, wrong.status_code) == (401, 403)
    # Word for word the same answer whether the raider exists or not.
    assert none.json() == {"detail": "Missing Bearer token"} and wrong.json() == {"detail": "Invalid token"}
    assert client.get(url + ("&" if "?" in url else "?") + "token=made-up-token").status_code == 401  # never from the address
    monkeypatch.delenv("ADMIN_TOKEN")
    assert client.get(url, headers=RIGHT).status_code == 503


def test_right_login(pages, client):
    for url, code in zip(ROUTES, (200, 200, 200, 404, 404)):
        r = client.get(url, headers=RIGHT)
        assert r.status_code == code and r.headers["cache-control"] == "no-store"
    assert "Testadin" in client.get(ROUTES[1], headers=RIGHT).text


def test_the_refusal_comes_before_any_lookup(pages, client, monkeypatch):
    monkeypatch.setattr(raiders, "nights", lambda: pytest.fail("looked something up"))
    for url in ROUTES:
        client.get(url)
        client.get(url, headers=WRONG)


def test_nothing_public_mentions_the_pages(pages, client):
    assert "raiders" not in client.get("/openapi.json").text
    for url in ("/reports", "/api/raiders", "/raiders", "/raiders.py", "/sitemap.xml"):
        r = client.get(url)
        assert "/raiders" not in r.text and "Testadin" not in r.text, url
    assert "raider" not in client.get("/admin").text.lower()  # the tab's name comes after login
    public = [Path("serve.py"), Path("analyze.py"), Path("reports.py"), *Path("frontend/src").rglob("*.ts"), *Path("report_ux").glob("*.js")]
    assert not [p for p in public if re.search(r"admin/raiders|import raiders", p.read_text(encoding="utf-8"))]


def test_numbers_are_the_reports_numbers(pages):
    row = re.search(r"2026-01-14</a>.*?</tr>", raiders.raider_page("Fakefrost"))[0]
    cells = re.findall(r'<td class="(\w*)" title="([^"]*)">([^<]*)<span class="mid">([^<]*)', row)
    # deaths 3 in 30 pulls; median of the non-tanks with enough pulls: 1, 2, 3, 4, 1 -> 2
    assert cells[0] == ("bad", "3 over 30", "1.0", "0.7")
    assert cells[1][1:3] == ("6 over 60", "1.0")


def test_small_samples_and_tank_jobs_are_not_judged(pages):
    few = re.search(r'<td class="few" title="9 over 2[^"]*">', raiders.raider_page("Samplesham"))
    assert few
    tank = raiders.raider_page("Dummytank")
    assert 'class="good"' not in tank and 'class="bad"' not in tank
    assert re.search(r"2026-01-04</a>.*?<td>–</td></tr>", tank)  # tornadoes


def test_names_are_never_markup(pages):
    name = "<img src=x onerror=alert(1)>"
    assert "<img" not in raiders.list_page() and "<img" not in raiders.raider_page(name)


def test_the_published_pages_can_be_read():
    raiders._kept = None
    assert {s.boss for s, _ in raiders.nights()} == {s.boss for s in raiders.SOURCES}
    assert all(set(s.measures) <= set(p) for s, n in raiders.nights() for p in n["players"].values())


def test_public_live_rows_without_disk_file_do_not_crash_raiders(pages, client, monkeypatch):
    """A public live page in Postgres matches a Source slug pattern but has no file in reports/."""
    monkeypatch.setattr(
        reports,
        "more_rows",
        lambda: [{"slug": "sszorak-mythic-live-2026-12-20", "title": "Live Sszorak", "date": "2026-12-20"}],
    )
    raiders._kept = None
    r = client.get("/api/admin/raiders", headers=RIGHT)
    assert r.status_code == 200 and "Testadin" in r.text
