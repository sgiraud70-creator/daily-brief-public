"""DEBUG temporaire : confirme Steelers (clé 123) et regarde ce que TheSportsDB
fournit pour les matchs NFL (planning + chaîne TV éventuelle). À SUPPRIMER.
"""
from __future__ import annotations

import datetime as dt
import json

import requests

from src.collecte import sports

today = dt.date.today()
print("### today:", today, "| BASE:", sports.BASE)

print("\n### steelers_next():")
sn = sports.steelers_next()
print(" ", repr(sn))
print("### steelers_context():")
print(" ", repr(sports.steelers_context(sn, today)))
print("### team_info('Pittsburgh Steelers'):")
print(" ", repr(sports.team_info("Pittsburgh Steelers")))

# Quels champs TV TheSportsDB donne-t-il ? (eventsnext Steelers, brut)
print("\n### eventsnext brut (champs TV) :")
r = requests.get(f"{sports.BASE}/eventsnext.php", params={"id": "134925"},
                 headers=sports.UA, timeout=20)
ev = (r.json().get("events") or [])
for e in ev[:3]:
    print("  -", e.get("strEvent"), "|", e.get("strTimestamp"),
          "| strTVStation =", repr(e.get("strTVStation")),
          "| strChannel =", repr(e.get("strChannel")))

# Planning NFL complet (prochains matchs de la ligue) : id ligue NFL = 4391
print("\n### eventsnextleague NFL (id 4391), 8 premiers :")
try:
    r = requests.get(f"{sports.BASE}/eventsnextleague.php", params={"id": "4391"},
                     headers=sports.UA, timeout=20)
    evs = (r.json().get("events") or [])
    print("  total:", len(evs))
    for e in evs[:8]:
        print("   ", e.get("strTimestamp"), e.get("strEvent"),
              "| TV:", repr(e.get("strTVStation")))
except Exception as ex:  # noqa: BLE001
    print("  ERREUR", repr(ex))
