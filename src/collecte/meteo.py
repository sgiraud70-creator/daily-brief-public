"""Collecte météo — déterministe, sans LLM.

Prévision horaire + journalière : Open-Meteo (gratuit, sans clé).
Vigilance : Météo-France (obligatoire pour la vigilance, EF-17). Le token
Météo-France étant à durée de vie courte (EF-17a), il est régénéré à chaque
exécution depuis l'Application ID stocké en secret ; en l'absence de secret
(ex. environnement de dev), la vigilance est simplement absente (dégradé propre).

Ce module NE dépend PAS de Météo-France pour la prévision horaire (EF-17b) :
Open-Meteo l'assure, MET Norway sert de repli.
"""
from __future__ import annotations

import datetime as dt
import time
from typing import Optional
from zoneinfo import ZoneInfo

import requests

OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
# MET Norway (Yr) : 2e source gratuite sans clé, en repli d'Open-Meteo.
# Exige un User-Agent identifiant l'application (générique, sans donnée perso).
METNO_URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
METNO_UA = "LeBriefQuotidien/1.0 (brief meteo, GitHub Actions)"
REQUEST_TIMEOUT = 25
METEO_RETRIES = 3            # Open-Meteo a parfois un timeout passager ;
METEO_BACKOFF = [2, 5, 10]   # on réessaie avant tout repli (jamais de fausse météo)

# --- Correspondance des codes météo WMO -> (clé d'icône, libellé français) ---
WMO = {
    0: ("clear", "Ciel dégagé"),
    1: ("mostly_clear", "Plutôt dégagé"),
    2: ("partly", "Partiellement nuageux"),
    3: ("overcast", "Couvert"),
    45: ("fog", "Brouillard"),
    48: ("fog", "Brouillard givrant"),
    51: ("drizzle", "Bruine légère"),
    53: ("drizzle", "Bruine"),
    55: ("drizzle", "Bruine dense"),
    56: ("drizzle", "Bruine verglaçante"),
    57: ("drizzle", "Bruine verglaçante"),
    61: ("rain", "Pluie faible"),
    63: ("rain", "Pluie"),
    65: ("rain", "Pluie forte"),
    66: ("rain", "Pluie verglaçante"),
    67: ("rain", "Pluie verglaçante"),
    71: ("snow", "Neige faible"),
    73: ("snow", "Neige"),
    75: ("snow", "Neige forte"),
    77: ("snow", "Grains de neige"),
    80: ("rain", "Averses"),
    81: ("rain", "Averses"),
    82: ("rain", "Averses fortes"),
    85: ("snow", "Averses de neige"),
    86: ("snow", "Averses de neige"),
    95: ("thunder", "Orages"),
    96: ("thunder", "Orages grêleux"),
    99: ("thunder", "Orages violents"),
}

DAYS_FR = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"]


def label_for(code: int) -> str:
    return WMO.get(int(code), ("overcast", "Variable"))[1]


def icon_for(code: int) -> str:
    return WMO.get(int(code), ("overcast", "Variable"))[0]


def _is_night(hour: int) -> bool:
    return hour < 7 or hour >= 21


def _fetch_retry(label: str, do_request) -> requests.Response:
    """Appelle do_request() (→ Response) en réessayant sur erreur réseau/HTTP."""
    last = None
    for attempt in range(METEO_RETRIES + 1):
        try:
            r = do_request()
            r.raise_for_status()
            return r
        except requests.exceptions.RequestException as e:
            last = e
            if attempt < METEO_RETRIES:
                wait = METEO_BACKOFF[min(attempt, len(METEO_BACKOFF) - 1)]
                print(f"  {label} {e.__class__.__name__} → réessai dans "
                      f"{wait}s ({attempt + 1}/{METEO_RETRIES})")
                time.sleep(wait)
    raise last


def _open_meteo(lat: float, lon: float, tz: str) -> dict:
    params = {
        "latitude": lat,
        "longitude": lon,
        "timezone": tz,
        "forecast_days": 7,
        "hourly": "temperature_2m,precipitation,weather_code,wind_speed_10m",
        "daily": ("weather_code,temperature_2m_max,temperature_2m_min,"
                  "precipitation_sum,precipitation_probability_max,wind_speed_10m_max"),
        "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
    }
    r = _fetch_retry("Open-Meteo", lambda: requests.get(
        OPEN_METEO, params=params, timeout=REQUEST_TIMEOUT))
    return normalize(r.json(), tz)


def _met_norway(lat: float, lon: float, tz: str) -> dict:
    r = _fetch_retry("MET Norway", lambda: requests.get(
        METNO_URL, params={"lat": round(lat, 4), "lon": round(lon, 4)},
        headers={"User-Agent": METNO_UA}, timeout=REQUEST_TIMEOUT))
    return _normalize_metno(r.json(), tz)


def get_weather(lat: float, lon: float, tz: str = "Europe/Paris") -> dict:
    """Météo normalisée : Open-Meteo d'abord, MET Norway en repli.

    Chaque source est réessayée (timeouts passagers). Ne lève que si LES DEUX
    échouent — le script appelant décide alors du dernier repli (données
    d'exemple en dev). Jamais de fausse météo tant qu'une source répond.
    """
    try:
        return _open_meteo(lat, lon, tz)
    except requests.exceptions.RequestException as e:
        print(f"  ⚠ Open-Meteo indisponible ({e.__class__.__name__}) "
              f"→ bascule MET Norway")
    return _met_norway(lat, lon, tz)


def normalize(raw: dict, tz: str) -> dict:
    hourly = raw["hourly"]
    daily = raw["daily"]
    cur = raw.get("current", {})
    times = [dt.datetime.fromisoformat(t) for t in hourly["time"]]
    today = times[0].date()

    # Tranches de 2 h sur la journée en cours : 07,09,...,23 h (EF-17c)
    steps = []
    wanted = [7, 9, 11, 13, 15, 17, 19, 21, 23]
    for i, t in enumerate(times):
        if t.date() != today or t.hour not in wanted:
            continue
        # précipitations cumulées sur la fenêtre de 2 h
        precip = hourly["precipitation"][i]
        if i + 1 < len(times) and times[i + 1].date() == today:
            precip += hourly["precipitation"][i + 1]
        steps.append({
            "hh": f"{t.hour:02d}h",
            "code": int(hourly["weather_code"][i]),
            "is_night": _is_night(t.hour),
            "temp": round(hourly["temperature_2m"][i]),
            "precip": round(precip, 1),
            "wind": round(hourly["wind_speed_10m"][i]),
        })

    # Jours J+1 .. J+6 (EF-17d)
    days = []
    for j in range(1, 7):
        d = dt.date.fromisoformat(daily["time"][j])
        days.append({
            "name": DAYS_FR[d.weekday()],
            "code": int(daily["weather_code"][j]),
            "tmax": round(daily["temperature_2m_max"][j]),
            "tmin": round(daily["temperature_2m_min"][j]),
        })

    # Nuit calculée en heure LOCALE (Paris), pas en heure du serveur (UTC)
    local_hour = dt.datetime.now(ZoneInfo(tz)).hour
    current = {
        "temp": round(cur.get("temperature_2m", daily["temperature_2m_max"][0])),
        "feels": round(cur.get("apparent_temperature", cur.get("temperature_2m", 0))),
        "code": int(cur.get("weather_code", daily["weather_code"][0])),
        "is_night": _is_night(local_hour),
        "tmax": round(daily["temperature_2m_max"][0]),
        "tmin": round(daily["temperature_2m_min"][0]),
        "precip_prob": int(daily.get("precipitation_probability_max", [0])[0] or 0),
        "wind": round(daily["wind_speed_10m_max"][0]),
    }
    return {"current": current, "steps": steps, "days": days, "source": "Open-Meteo"}


def _metno_wmo(symbol: str) -> int:
    """Convertit un symbol_code MET Norway vers un code WMO (icônes/libellés)."""
    if not symbol:
        return 3
    s = symbol.split("_")[0].lower()   # retire _day/_night/_polartwilight
    heavy, light = "heavy" in s, "light" in s
    if "thunder" in s:
        return 95
    if "snow" in s:
        return 75 if heavy else 71 if light else 73
    if "sleet" in s:
        return 67 if heavy else 66
    if "rain" in s:
        shower = "showers" in s
        if heavy:
            return 82 if shower else 65
        if light:
            return 80 if shower else 61
        return 81 if shower else 63
    if "fog" in s:
        return 45
    if s == "partlycloudy":
        return 2
    if "cloudy" in s:
        return 3
    if s == "fair":
        return 1
    if s == "clearsky":
        return 0
    return 3


def _normalize_metno(raw: dict, tz: str) -> dict:
    """Normalise la réponse MET Norway (compact) au format d'Open-Meteo."""
    local = ZoneInfo(tz)
    pts = []
    for ts in raw["properties"]["timeseries"]:
        t = dt.datetime.fromisoformat(
            ts["time"].replace("Z", "+00:00")).astimezone(local)
        pts.append((t, ts.get("data", {})))

    def _sym(d):
        return (d.get("next_1_hours") or {}).get("summary", {}).get("symbol_code", "")

    def _precip(d):
        return float((d.get("next_1_hours") or {}).get("details", {})
                     .get("precipitation_amount", 0.0) or 0.0)

    now_loc = dt.datetime.now(local)
    today = now_loc.date()

    # Tranches de 2 h (07..23 h) pour aujourd'hui
    by_hour = {t.hour: (t, d) for t, d in pts if t.date() == today}
    steps = []
    for h in [7, 9, 11, 13, 15, 17, 19, 21, 23]:
        if h not in by_hour:
            continue
        _, d = by_hour[h]
        inst = d.get("instant", {}).get("details", {})
        precip = _precip(d) + (_precip(by_hour[h + 1][1]) if h + 1 in by_hour else 0.0)
        steps.append({
            "hh": f"{h:02d}h",
            "code": _metno_wmo(_sym(d)),
            "is_night": _is_night(h),
            "temp": round(inst.get("air_temperature", 0)),
            "precip": round(precip, 1),
            "wind": round(inst.get("wind_speed", 0) * 3.6),
        })

    # Agrégats par jour (min/max/vent + symbole de mi-journée)
    daily: dict = {}
    for t, d in pts:
        inst = d.get("instant", {}).get("details", {})
        if "air_temperature" not in inst:
            continue
        temp = inst["air_temperature"]
        a = daily.setdefault(t.date(), {"min": temp, "max": temp, "wind": 0.0,
                                        "h": 0, "rain": 0, "noon": None})
        a["min"], a["max"] = min(a["min"], temp), max(a["max"], temp)
        a["wind"] = max(a["wind"], inst.get("wind_speed", 0) * 3.6)
        if _sym(d):
            a["h"] += 1
            if _precip(d) > 0:
                a["rain"] += 1
        if a["noon"] is None or abs(t.hour - 13) < abs(a["noon"][0] - 13):
            a["noon"] = (t.hour, _sym(d) or (d.get("next_6_hours") or {})
                         .get("summary", {}).get("symbol_code", ""))

    days = []
    for j in range(1, 7):
        day = today + dt.timedelta(days=j)
        a = daily.get(day)
        if not a:
            continue
        days.append({
            "name": DAYS_FR[day.weekday()],
            "code": _metno_wmo(a["noon"][1] if a["noon"] else ""),
            "tmax": round(a["max"]),
            "tmin": round(a["min"]),
        })

    # Conditions courantes : échéance la plus proche de maintenant
    t0, d0 = min(pts, key=lambda p: abs((p[0] - now_loc).total_seconds()))
    inst0 = d0.get("instant", {}).get("details", {})
    at = daily.get(today, {"min": inst0.get("air_temperature", 0),
                           "max": inst0.get("air_temperature", 0),
                           "wind": inst0.get("wind_speed", 0) * 3.6, "h": 0, "rain": 0})
    temp0 = round(inst0.get("air_temperature", at["max"]))
    current = {
        "temp": temp0,
        "feels": temp0,  # MET compact ne fournit pas le ressenti
        "code": _metno_wmo(_sym(d0)),
        "is_night": _is_night(now_loc.hour),
        "tmax": round(at["max"]),
        "tmin": round(at["min"]),
        "precip_prob": int(round(100 * at["rain"] / at["h"])) if at["h"] else 0,
        "wind": round(at["wind"]),
    }
    return {"current": current, "steps": steps, "days": days, "source": "MET Norway"}


_VIG_COULEURS = {1: "vert", 2: "jaune", 3: "orange", 4: "rouge"}
_VIG_PHENO = {
    "1": "vent violent", "2": "pluie-inondation", "3": "orages", "4": "crues",
    "5": "neige-verglas", "6": "canicule", "7": "grand froid",
    "8": "avalanches", "9": "vagues-submersion",
}


def get_vigilance(departement: str = "70", app_id: Optional[str] = None) -> Optional[dict]:
    """Vigilance Météo-France (dép. 70). Régénère un token OAuth depuis
    l'Application ID (EF-17a). Sans secret, renvoie None (dégradé propre)."""
    if not app_id:
        return None
    url = ("https://public-api.meteofrance.fr/public/DPVigilance/v1/"
           "cartevigilance/encours")

    def _payload(label: str, **kwargs) -> Optional[dict]:
        """Renvoie le JSON de vigilance si 200 + corps JSON, sinon None (échec
        d'auth). Distinct du résultat « vert » pour ne pas rejouer les méthodes."""
        try:
            r = requests.get(url, timeout=REQUEST_TIMEOUT, **kwargs)
        except Exception as e:  # noqa: BLE001
            print(f"  vigilance [{label}] : {e!r}")
            return None
        print(f"  vigilance [{label}] → HTTP {r.status_code} ({len(r.content)} o)")
        if r.status_code != 200 or not r.content:
            return None
        try:
            return r.json()
        except ValueError:
            print(f"    (réponse non-JSON : {r.text[:120]!r})")
            return None

    # Essaie apikey, puis Bearer, puis l'échange OAuth (Application ID).
    payload = (_payload("apikey", headers={"apikey": app_id})
               or _payload("Bearer", headers={"Authorization": f"Bearer {app_id}"}))
    if payload is None:
        try:
            tok = requests.post(
                "https://portail-api.meteofrance.fr/token",
                headers={"Authorization": f"Basic {app_id}"},
                data={"grant_type": "client_credentials"},
                timeout=REQUEST_TIMEOUT,
            )
            print(f"  vigilance [OAuth token] → HTTP {tok.status_code}")
            if tok.status_code == 200:
                access = tok.json().get("access_token", "")
                payload = _payload("OAuth+Bearer",
                                   headers={"Authorization": f"Bearer {access}"})
        except Exception as e:  # noqa: BLE001
            print(f"  vigilance [OAuth] : {e!r}")
    if payload is None:
        return None
    return _parse_vigilance(payload, departement)


def _parse_vigilance(payload: dict, departement: str) -> Optional[dict]:
    """Extrait la vigilance du jour (échéance J) pour le département.
    Renvoie {level, phenomenes} si jaune ou plus, sinon None (vert = pas d'alerte).
    """
    try:
        periods = payload["product"]["periods"]
    except (KeyError, TypeError):
        return None
    per = next((p for p in periods
                if str(p.get("echeance", "")).upper() in ("J", "0")), None)
    per = per or (periods[0] if periods else None)
    if not per:
        return None
    domains = (per.get("timelaps") or {}).get("domain_ids") or []
    dom = next((d for d in domains
                if str(d.get("domain_id")) == str(departement)), None)
    if not dom:
        return None
    try:
        color = int(dom.get("max_color_id") or 1)
    except (TypeError, ValueError):
        color = 1
    if color < 2:
        return None  # vert : pas d'alerte
    phenos = []
    for it in dom.get("phenomenon_items") or []:
        try:
            c = int(it.get("phenomenon_max_color_id") or 1)
        except (TypeError, ValueError):
            c = 1
        if c >= 2:
            phenos.append(_VIG_PHENO.get(str(it.get("phenomenon_id")), "phénomène"))
    niveau = _VIG_COULEURS.get(color, "?")
    print(f"  → vigilance dép.{departement} : {niveau} {phenos}")
    return {"level": niveau, "phenomenes": phenos}


# --- Données d'exemple (pour le rendu hors-ligne / dev, réseau externe bloqué) ---
def sample_data() -> dict:
    steps = [
        {"hh": "07h", "code": 45, "is_night": False, "temp": 13, "precip": 0.0, "wind": 6},
        {"hh": "09h", "code": 2, "is_night": False, "temp": 16, "precip": 0.0, "wind": 9},
        {"hh": "11h", "code": 1, "is_night": False, "temp": 20, "precip": 0.0, "wind": 11},
        {"hh": "13h", "code": 0, "is_night": False, "temp": 23, "precip": 0.0, "wind": 12},
        {"hh": "15h", "code": 2, "is_night": False, "temp": 24, "precip": 0.0, "wind": 14},
        {"hh": "17h", "code": 61, "is_night": False, "temp": 22, "precip": 1.2, "wind": 15},
        {"hh": "19h", "code": 80, "is_night": False, "temp": 19, "precip": 2.4, "wind": 13},
        {"hh": "21h", "code": 3, "is_night": True, "temp": 17, "precip": 0.2, "wind": 9},
        {"hh": "23h", "code": 0, "is_night": True, "temp": 15, "precip": 0.0, "wind": 7},
    ]
    days = [
        {"name": "Mar", "code": 2, "tmax": 24, "tmin": 13},
        {"name": "Mer", "code": 61, "tmax": 21, "tmin": 14},
        {"name": "Jeu", "code": 80, "tmax": 19, "tmin": 12},
        {"name": "Ven", "code": 3, "tmax": 20, "tmin": 11},
        {"name": "Sam", "code": 0, "tmax": 23, "tmin": 10},
        {"name": "Dim", "code": 1, "tmax": 25, "tmin": 12},
    ]
    current = {"temp": 21, "feels": 20, "code": 2, "is_night": False,
               "tmax": 24, "tmin": 13, "precip_prob": 40, "wind": 12}
    return {"current": current, "steps": steps, "days": days, "source": "Exemple"}
