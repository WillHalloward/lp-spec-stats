"""Made-up report pages for the raider tests: invented names, invented numbers."""
import json

NAMES = ["Testadin", "Mocklock", "Fakefrost", "Samplesham", "Dummytank"]


def write(folder, extra=()):
    names = [*NAMES, *extra]

    def ulatek(i, k, n):
        return {"pulls": 30, "deaths": (i + k) % 5, "waves": 3 * i, "s1_min": 60.0 if n != "Samplesham" else 2.0, "bub_hits": i, "bub_casts": 80,
                "bad": i, "ended": 10 if i else 0, "role": "tank" if n == "Dummytank" else "DPS", "cls": "Mage"}

    ul = [{"date": f"2026-01-{d}", "slug": f"ulatek-mythic-made-up-2026-01-{d}", "players": {n: ulatek(i, k, n) for i, n in enumerate(names)}}
          for k, d in enumerate((11, 14, 18))]
    ss = {"players": [{"player": n, "role": "tank" if n == "Dummytank" else "dps", "cls": "Mage", "deaths": i, "alive_min": 80.0, "tornado": 9 + i, "tempests": 90}
                      for i, n in enumerate(names)]}
    pages = {"ulatek-mythic-progress": {"nights": ul}, "sszorak-mythic-made-up-2026-01-04": ss, "sszorak-mythic-broken-2026-01-05": {"players": [{}]}}
    for slug, data in pages.items():
        body = json.dumps(data).replace("</", "<\\/")
        (folder / f"{slug}.html").write_text(f'<body><script type="application/json" id="data">{body}</script></body>', encoding="utf-8")
    (folder / "index.json").write_text(json.dumps([{"slug": s, "title": s, "date": s[-10:], "team": "Made-up Team"} for s in pages]), encoding="utf-8")
