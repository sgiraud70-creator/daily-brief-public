"""DEBUG temporaire : teste la nouvelle clé TheSportsDB "123" et inspecte la
structure de la page NFL-TV (tv-sports.fr). À SUPPRIMER ensuite.
"""
from __future__ import annotations

import datetime as dt
import re

import requests

from src.collecte import sports

today = dt.date.today()
print("### today:", today)

# --- TheSportsDB : ancienne clé "3" vs nouvelle clé de test "123" ------------
for key in ["3", "123"]:
    base = f"https://www.thesportsdb.com/api/v1/json/{key}"
    for ep in ["searchteams.php?t=Pittsburgh%20Steelers", "eventsnext.php?id=134925"]:
        try:
            r = requests.get(f"{base}/{ep}", headers=sports.UA, timeout=20)
            snippet = r.text[:200].replace("\n", " ")
            print(f"[key {key}] {ep} → HTTP {r.status_code} ({len(r.content)}o) : {snippet!r}")
        except Exception as e:  # noqa: BLE001
            print(f"[key {key}] {ep} ERR {e!r}")

# --- tv-sports.fr : structure encore valide ? -------------------------------
print("\n### tv-sports.fr NFL :")
try:
    r = requests.get(sports.NFL_TV_URL, headers=sports.UA_BROWSER, timeout=25)
    body = r.text
    print("  HTTP", r.status_code, len(body), "octets")
    print("  <li class=\"schedule-item\" :", len(re.findall(r'<li class="schedule-item', body)))
    dts = re.findall(r'<time[^>]*datetime="([^"]+)"', body)
    print("  datetimes trouvés :", len(dts))
    for d in dts[:14]:
        print("     ", d)
    print("  matchs aujourd'hui :", [d for d in dts if d[:10] == str(today)])
    h3 = re.search(r"<h3>\s*<a[^>]*>(.*?)</a>", body, re.S)
    print("  1er <h3> équipes :", (re.sub(r"\s+", " ", h3.group(1)).strip() if h3 else "AUCUN"))
    chan = re.search(r'(?:logoChaine|channel-logo)[^>]*alt="([^"]+)"', body)
    print("  1re chaîne (alt) :", chan.group(1) if chan else "AUCUNE")
except Exception as e:  # noqa: BLE001
    print("  ERREUR", repr(e))
