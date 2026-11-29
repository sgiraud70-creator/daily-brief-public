"""DEBUG temporaire : valide team_news() (actus Steelers + PSG). À SUPPRIMER."""
from __future__ import annotations

from src.collecte import sports

for q in ["Pittsburgh Steelers", "Paris Saint-Germain", "PSG"]:
    print(f"\n### team_news({q!r}) :")
    for a in sports.team_news(q, 3):
        print(f"   • {a['titre']}  [{a['source']}]")
        print(f"     {a['url'][:90]}")
