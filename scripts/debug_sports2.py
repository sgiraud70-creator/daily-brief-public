"""DEBUG temporaire : inspecte la NOUVELLE structure de tv-sports.fr/NFL
(la page est passée de 217 Ko à 22 Ko). Cherche données embarquées / API.
À SUPPRIMER ensuite.
"""
from __future__ import annotations

import html
import re

import requests

from src.collecte import sports

UA = sports.UA_BROWSER


def clean(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


r = requests.get(sports.NFL_TV_URL, headers=UA, timeout=25)
body = r.text
print("HTTP", r.status_code, "| octets:", len(body),
      "| content-type:", r.headers.get("content-type"))
print("final URL:", r.url)

# Indices de rendu côté client / données embarquées
for needle in ["__NEXT_DATA__", "application/ld+json", "application/json",
               "window.__", "schedule-item", "datetime=", "beIN", "diffusion",
               "data-schedule", "api.", "/api/", "fetch(", "match", "NFL"]:
    print(f"  '{needle}': {body.count(needle)}")

print("\n--- TEXTE lisible (0..1500) ---")
print(clean(body)[:1500])

print("\n--- balises <script src> (origines) ---")
for s in re.findall(r'<script[^>]+src="([^"]+)"', body)[:20]:
    print("  ", s)

print("\n--- blocs <script type=...json...> (aperçu) ---")
for m in re.findall(r'<script[^>]*type="application/[^"]*json"[^>]*>(.*?)</script>',
                    body, re.S)[:3]:
    print("  >>", m.strip()[:400])

print("\n--- liens internes vers des matchs (href …-tv-x…) ---")
for h in re.findall(r'href="(/[^"]*-tv-x\d+)"', body)[:10]:
    print("  ", h)
