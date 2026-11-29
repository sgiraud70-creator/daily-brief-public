"""DEBUG temporaire : teste le flux RSS NFL de tv-sports.fr fourni par
l'utilisateur. À SUPPRIMER ensuite.
"""
from __future__ import annotations

import re

import requests

UA = {"User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                     "(KHTML, like Gecko) Chrome/124 Safari/537.36")}

URLS = [
    "https://tv-sports.fr/rss/sport/138/football-americain?direct=1",
    "https://tv-sports.fr/rss/sport/138/football-americain",
]

for url in URLS:
    print(f"\n========== {url} ==========")
    try:
        r = requests.get(url, headers=UA, timeout=20)
        ct = r.headers.get("content-type", "")
        print(f"HTTP {r.status_code} | {len(r.content)}o | ct={ct} | finalURL={r.url}")
        if "turnstile" in r.url:
            print("  ⚠ redirigé vers Turnstile (bloqué)")
            continue
        txt = r.text
        print(f"  <item>: {txt.count('<item')}   <entry>: {txt.count('<entry')}")
        # Premiers items en entier (titre, date, description, lien)
        items = re.findall(r"<item>(.*?)</item>", txt, re.S)[:5]
        for i, it in enumerate(items):
            def g(tag):
                m = re.search(rf"<{tag}[^>]*>(.*?)</{tag}>", it, re.S)
                return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(1))).strip() if m else ""
            print(f"  --- item {i} ---")
            print(f"    title: {g('title')[:160]}")
            print(f"    pubDate: {g('pubDate')[:60]}")
            print(f"    description: {g('description')[:220]}")
            print(f"    link: {g('link')[:120]}")
        if not items:
            print("  (aucun <item>) APERÇU:", re.sub(r"\s+", " ", txt[:900]))
    except Exception as e:  # noqa: BLE001
        print("  ERREUR", repr(e))
