"""DEBUG temporaire : une seule requête Gemini pour valider le correctif
(thinking désactivé) et l'état du quota. À SUPPRIMER ensuite."""
from __future__ import annotations

import time

from src.redaction import llm

t = time.time()
try:
    out = llm.chat(
        "Tu réponds uniquement en JSON valide.",
        'Renvoie exactement cet objet JSON : {"ok": true, "ville": "Paris", "n": 3}.',
        max_tokens=300, json_mode=True,
    )
    print(f"OK en {time.time()-t:.1f}s → {out[:300]!r}")
except Exception as e:  # noqa: BLE001
    print(f"ERREUR en {time.time()-t:.1f}s → {e!r}")
