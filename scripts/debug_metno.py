"""DEBUG temporaire : teste la 2e source météo MET Norway (repli). À SUPPRIMER."""
from __future__ import annotations

from src.collecte import meteo

try:
    d = meteo._met_norway(47.47, 6.13, "Europe/Paris")
    c = d["current"]
    print("SOURCE:", d["source"])
    print(f"ACTUEL: {meteo.label_for(c['code'])}, {c['temp']}° "
          f"(min {c['tmin']}°/max {c['tmax']}°, pluie {c['precip_prob']}%, "
          f"vent {c['wind']} km/h)")
    print("TRANCHES:", ", ".join(f"{s['hh']} {s['temp']}° {meteo.label_for(s['code'])}"
                                 for s in d["steps"]))
    print("JOURS:", ", ".join(f"{j['name']} {j['tmin']}/{j['tmax']}°" for j in d["days"]))
    assert d["steps"] and d["days"], "structure vide !"
    print("OK ✓")
except Exception as e:  # noqa: BLE001
    print("ERREUR:", repr(e))
    raise
