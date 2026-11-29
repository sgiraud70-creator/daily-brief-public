"""DEBUG temporaire : cherche un flux RSS exploitable sur tv-sports.fr (le flux
échappe souvent à l'anti-robot Turnstile). À SUPPRIMER ensuite.
"""
from __future__ import annotations

import re

import requests

UA = {"User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                     "(KHTML, like Gecko) Chrome/124 Safari/537.36")}

CANDIDATS = [
    "https://tv-sports.fr/rss",
    "https://tv-sports.fr/rss.xml",
    "https://tv-sports.fr/feed",
    "https://tv-sports.fr/feed.xml",
    "https://tv-sports.fr/flux-rss",
    "https://tv-sports.fr/football-americain/nfl/rss",
    "https://tv-sports.fr/football-americain/nfl.rss",
    "https://tv-sports.fr/football-americain/rss",
    "https://tv-sports.fr/rss/football-americain",
    "https://tv-sports.fr/rss/nfl",
    "https://tv-sports.fr/sitemap.xml",
]

for url in CANDIDATS:
    try:
        r = requests.get(url, headers=UA, timeout=20, allow_redirects=True)
        ct = r.headers.get("content-type", "")
        turn = "turnstile" in r.url
        is_xml = "xml" in ct or r.text.lstrip()[:40].lower().startswith(("<?xml", "<rss", "<feed"))
        print(f"\n[{url}]")
        print(f"   HTTP {r.status_code} | {len(r.content)}o | ct={ct} | finalURL={r.url}"
              + ("  ⚠TURNSTILE" if turn else "") + ("  ✅XML" if is_xml else ""))
        if is_xml and not turn:
            txt = r.text
            print("   items:", txt.count("<item"), " entries:", txt.count("<entry"))
            print("   APERÇU:", re.sub(r"\s+", " ", txt[:900]))
    except Exception as e:  # noqa: BLE001
        print(f"\n[{url}] ERREUR {e!r}")
