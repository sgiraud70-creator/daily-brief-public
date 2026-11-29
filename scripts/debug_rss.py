"""DEBUG temporaire : valide nfl_tv_today() (nouvelle version RSS). À SUPPRIMER."""
from __future__ import annotations

import datetime as dt

from src.collecte import sports

for day in [dt.date.today(), dt.date(2026, 11, 30), dt.date(2026, 12, 7)]:
    res = sports.nfl_tv_today(day)
    print(f"\n### nfl_tv_today({day}) — {len(res)} diffusion(s) NFL :")
    for m in res:
        print(f"   {m['heure']}  {m['match']:<40} {m['chaine']:<16} "
              + ("direct" if m["direct"] else "rediffusion"))
