---
name: verify
description: Check a change to the site end to end before it is pushed - tests, the running site with made-up data in a real browser, odd input, phone width, a scan for secrets and names - and check the deployment after the push. Use before any push that changes what the site does or shows - Python, frontend, report_ux, admin, live pages, a new or rebuilt report, dependencies, Dockerfile. Not for pushes that only change docs or comments.
---

# Verify a change before it goes live

A push to `master` is a deployment. Do every step in order, from the top folder of
the checkout, in Git Bash. A failure stops the push: fix it, commit, start again
at step 1. Never use production data or the production database for this; the
steps below make their own database and throw it away.

## 1. Commit, then run the tests

```bash
git fetch origin && git status -s && git log --oneline origin/master..HEAD && git diff --stat origin/master...HEAD
uv run --frozen --with 'playwright==1.57.0' python -X utf8 -m pytest -q
```

`git status` must list nothing: step 4 only sees commits. If `origin/master` has
moved on, merge it first. No test may be skipped: those of the admin page need Chrome. `uv run` makes this checkout's own `.venv` the first time.

## 2. Build the frontend

```bash
(cd frontend && npm ci --no-audit --no-fund && npm run build)
```

## 3. Open the site and try to break it

This starts the site on a free local port with a throwaway Postgres and made-up
raids, opens the pages in Chrome, and stops everything at the end. It covers the
home page, a report, a raider page, the live page and the admin page.

First add what your change needs: a line in `ANSWERS` for each new or changed
address (the normal case, missing or odd input, something that doesn't exist), and
a `look(...)` for each page it can affect. Give the slugs of changed reports as
arguments; without any it opens the newest one.

```bash
T=$(cygpath -m "$(mktemp -d)") && cat > "$T/check.py" <<'EOF'
import os, socket, sys, tempfile, threading, time
from pathlib import Path

sys.path.insert(0, os.getcwd())
import tests.conftest  # noqa: F401  (drops any real DATABASE_URL and keys from the environment)
import pixeltable_pgserver, requests, uvicorn
from playwright.sync_api import sync_playwright

out = Path(sys.argv[1])
pg = pixeltable_pgserver.get_server(tempfile.mkdtemp(), cleanup_mode="stop")
ADMIN, LIVE = "made-up-admin-token", "made-up-live-key-" + "0" * 32
os.environ.update(DATABASE_URL=pg.get_uri(), ADMIN_TOKEN=ADMIN, LIVE_KEY=LIVE)

import db, reports, serve
from scripts.check_overflow import MEASURE
from tests.test_api import START, add_event, add_report, pulls
from tests.test_live_pages import body

sock = socket.create_server(("127.0.0.1", 0))
SITE = f"http://127.0.0.1:{sock.getsockname()[1]}"
server = uvicorn.Server(uvicorn.Config(serve.app, log_level="warning"))
thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]})
thread.start()
bad = []


def say(ok, what):
    print("ok  " if ok else "FAIL", what, flush=True)
    if not ok:
        bad.append(what)


def ask(path, status, text="", method="GET", key=None, **more):
    r = requests.request(method, SITE + path, headers={"Authorization": f"Bearer {key}"} if key else {}, timeout=60, **more)
    say(r.status_code == status and text in r.text, f"{method} {path[:70]} -> {r.status_code}, wanted {status} {text!r}")
    return r


def look(browser, name, path, text, width=1920, do=None):
    """Open a page, wait for the text, and fail on console errors, failed requests or sideways scroll."""
    page, errors = browser.new_page(viewport={"width": width, "height": 900}), []
    page.on("console", lambda m: errors.append(f"{m.text} {m.location['url']}")
            if m.type == "error" and not m.location["url"].endswith("/favicon.ico") else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("response", lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 400 else None)
    try:
        page.goto(SITE + path)
        if do:
            do(page)
        page.get_by_text(text).first.wait_for(timeout=15000)
        page.wait_for_timeout(1000)
        wide = page.evaluate("document.documentElement.scrollWidth - innerWidth")
        if wide > 1:
            errors.append(f"{wide}px wider than the window")
    except Exception as exc:
        errors.append(str(exc).splitlines()[0])
    page.screenshot(path=out / f"{name}-{width}.png")
    if path.startswith("/reports/") and width == 1920:
        errors += page.evaluate(MEASURE)  # opens every tab and <details>: nothing may scroll sideways or be cut off
    page.close()
    say(not errors, f"{name} at {width}px {errors or ''}")


ANSWERS = [  # path, status, text that must be in the answer
    ("/health", 200, "events: 1"),
    ("/api/events", 200, "Ann"),
    ("/api/bosses", 200, "Ula'tek"),
    ("/api/reports", 200, "slug"),
    ("/reports", 200, "/reports/"),
    ("/legacy", 200, "<html"),
    ("/admin", 200, "Enter the admin token"),
    ("/reports/no-such-report", 404, "No such report"),
    ("/reports/..%2F..%2Fserve", 404, ""),
    ("/live/not-a-link", 404, "doesn't work"),
    ("/api/character-progression", 200, '{"kills":[]}'),
    ("/api/character-progression?names=%3Cscript%3E,,%27%22", 200, '"kills": []'),
    ("/api/character-progression?names=%00", 400, ""),
    ("/reports/%00", 400, ""),
    ("/api/boss-attempts", 422, ""),
    ("/api/boss-attempts?encounterID=x&difficulty=Mythic", 422, ""),
    ("/api/boss-attempts?encounterID=1&difficulty=nonsense", 200, '"attempts": []'),
]


def log_in(page):
    page.fill("#token-input", ADMIN)
    page.click("#auth-btn")


def open_raider(page):
    log_in(page)
    page.get_by_role("button", name="Raiders").click()
    page.locator("a[data-open]").first.click()


try:
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.2)
    slugs = sys.argv[2:] or [reports.load_index()[0]["slug"]]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        ask("/api/events", 200, '"count": 0')
        look(browser, "home-empty", "/", "Low Pressure")

        with db.connect() as conn:
            add_event(conn)
            add_report(conn, "madeup", START * 1000, pulls(60), raid_id="1")
        for path, status, text in ANSWERS:
            ask(path, status, text)

        for path in ("/api/admin/events", "/api/admin/wcl-reports", "/api/admin/raiders", "/api/admin/raiders/page?name=x"):
            ask(path, 401)
            ask(path, 403, key="wrong")
        ask("/api/admin/raiders/page?name=Nobody-at-all", 404, key=ADMIN)
        ask("/api/admin/raiders/page", 404, key=ADMIN)

        night = "/api/live/made-up-night"
        ask(night, 401, method="PUT", data=body(1))
        ask(night, 401, method="PUT", key=ADMIN, data=body(1))
        ask(night, 400, method="PUT", key=LIVE, data=b"not gzip")
        ask(night, 200, method="PUT", key=LIVE, data=body(1, "A made-up night"))
        ask("/reports/made-up-night", 404)
        link = requests.post(SITE + night + "/link", headers={"Authorization": f"Bearer {LIVE}"}, timeout=60).json()["path"]

        in_frame = lambda page: page.frame_locator("iframe").get_by_text("A made-up night").first.wait_for(timeout=15000)
        for width in (1920, 390):
            look(browser, "home", "/", "Low Pressure", width)
            look(browser, "reports", "/reports", "reports", width)
            for slug in slugs:
                look(browser, slug, f"/reports/{slug}", "Low Pressure", width)
            look(browser, "live", link, "Not final", width, in_frame)
            look(browser, "admin-no-login", "/admin", "Enter the admin token", width)
            look(browser, "admin", "/admin", "Heroic run", width, log_in)
            look(browser, "raider", "/admin", "all raiders", width, open_raider)
        browser.close()

        ask(night + "/link", 200, method="DELETE", key=LIVE)
        r = requests.get(SITE + link, timeout=60)
        say(r.status_code == 404, "a cancelled live link is dead")
finally:
    server.should_exit = True
    thread.join(20)
    db.close_pool()
    pg.cleanup()
print(f"{len(bad)} failed. Screenshots: {out}")
sys.exit(bool(bad))
EOF
uv run --frozen --with 'playwright==1.57.0' python -X utf8 "$T/check.py" "$T" 2>&1 | tee "$T/check.txt"
```

Then open the screenshots with Read, at least of the pages you changed, both
widths: a page can pass and still look wrong.

## 4. Scan what will become public

Every commit counts, not only the last state. This names the file and the kind of
match, never the text itself:

```bash
git log -p --format='commit %h%n+%B' origin/master..HEAD | uv run --frozen python -X utf8 -c '
import re, sys
KINDS = {
    "key or token": r"(?i)(secret|token|passw(or)?d|api_?key|live_key|bearer)[\"\x27]?\s*[:=]\s*[\"\x27]?[\w+/-]{20,}|gh[pousr]_\w{20}|github_pat_|AIza[\w-]{30}|BEGIN [A-Z ]*PRIVATE KEY",
    "database address with a password": r"postgres(ql)?://[^\s:/]+:(?!pass@)[^\s@]+@",
    "private live link": r"/live/[\w-]{40,}",
    "raw combat log line": r"Player-\d+-[0-9A-F]{6,}|COMBAT_LOG_VERSION|SPELL_\w+,",
    "home folder": r"(?i)[a-z]:[\\/]+users[\\/]+\w|/home/\w",
    "email address": r"[\w.+-]+@(?!anthropic\.com|users\.noreply)[\w-]+\.(com|se|net|org|io)\b",
}
where, found = "", 0
for line in sys.stdin.buffer.read().decode("utf-8", "replace").splitlines():
    if line.startswith(("commit ", "+++ ")):
        where = line
    elif line.startswith("+"):
        for kind, pattern in KINDS.items():
            if re.search(pattern, line):
                found += 1
                print(f"{kind}: {where}")
print(found, "to look at")'
```

Look at each match yourself. If it is a real secret, don't push: take it out of the
commits, not only the file, and tell the owner so it can be replaced.

No pattern finds names, so read `git diff origin/master...HEAD` for them. Raiders on a
published report are fine there; names of anyone else, and any real name in tests,
examples or commit messages, are not.

## 5. Say what was run

Before the push, write down: what the change does, each step with its result (numbers,
not "all good"), every failure and what was done about it, and what was skipped or
can't be tested here (real data volume, Railway, other browsers).

## 6. Push, then check the live site

```bash
git push origin HEAD:master
SHA=$(git rev-parse HEAD); REPO=repos/WillHalloward/lp-spec-stats
for i in $(seq 40); do
  S=$(gh api $REPO/commits/$SHA/status --jq '[.statuses[]|.context+": "+.state]|join(", ")'); echo "$S"
  case "$S" in *failure*|*error*) break;; *web:\ success*) break;; esac; sleep 15
done
U=https://low-pressure-stats.halloward.com
while read -r want path; do
  got=$(curl -s -o /dev/null -w '%{http_code}' "$U$path"); [ "$got" = "$want" ] && echo "ok   $got $path" || echo "FAIL $got (wanted $want) $path"
done <<'EOF'
200 /
200 /health
200 /api/events
200 /api/bosses
200 /reports
200 /admin
401 /api/admin/events
401 /api/admin/raiders
404 /live/not-a-link
404 /reports/no-such-report
EOF
```

Both `web` and `archiver` must say `success`; the archiver then runs the new code every
15 minutes. Open the changed page on the live site too. Only read there: never try
keys or log in, and never call `/api/live/`.

**Roll back** if the live site is wrong: `git revert --no-edit <commit>` (for a merge
`git revert -m 1 --no-edit <merge>`), then `git push origin HEAD:master` and this step
again. Never force-push. A revert doesn't undo changes to the database, so say so if the
change touched `SCHEMA` in `db.py`. If the site is down and a revert doesn't deploy, the
owner can put back an earlier deployment in Railway.
