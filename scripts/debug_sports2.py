"""DEBUG temporaire : exécute les fonctions sport réelles et affiche leurs
résultats (+ les éventuels avertissements internes) pour diagnostiquer la
disparition des rubriques Steelers et NFL-TV. À SUPPRIMER ensuite.
"""
from __future__ import annotations

import datetime as dt
import json

import requests

from src.collecte import sports

today = dt.date.today()
print("### today:", today)

# --- Accès brut TheSportsDB (clé de test gratuite) : endpoints clés ----------
BASE = sports.BASE
for label, url in [
    ("searchteams Pittsburgh Steelers", f"{BASE}/searchteams.php?t=Pittsburgh%20Steelers"),
    ("eventsnext id=134925", f"{BASE}/eventsnext.php?id=134925"),
]:
    try:
        r = requests.get(url, headers=sports.UA, timeout=20)
        body = r.text[:280]
        print(f"\n[{label}] HTTP {r.status_code}  {len(r.content)}o  →  {body!r}")
    except Exception as e:  # noqa: BLE001
        print(f"\n[{label}] ERREUR {e!r}")

print("\n### steelers_next():")
sn = sports.steelers_next()
print(" ", repr(sn))

print("\n### steelers_context(sn):")
print(" ", repr(sports.steelers_context(sn, today)))

print("\n### nfl_tv_today():")
tv = sports.nfl_tv_today(today)
print(f"  {len(tv)} diffusion(s)")
for m in tv:
    print("   ", m)

print("\n### psg_next():")
print(" ", repr(sports.psg_next()))
print("### l1_standings length:", len(sports.l1_standings(today)))
