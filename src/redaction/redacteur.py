"""Rédaction du brief à partir des seuls éléments collectés (EF-15/16/18).

Le LLM SÉLECTIONNE et RÉSUME — il ne cherche rien et n'invente rien. Les URL de
sources proviennent exclusivement des items fournis.
"""
from __future__ import annotations

import json
import re

from src.redaction import llm

MAX_ITEMS_IN = 8        # items fournis au modèle par rubrique (limite les jetons)
MAX_SUJETS = 7          # plafond de sélection (A8)
MAX_BULLETS = 5

SYSTEM = """Tu es le rédacteur d'un brief d'actualité quotidien en français, sérieux et factuel.

RÈGLES ABSOLUES :
- Tu travailles UNIQUEMENT à partir des éléments fournis (titre, source, url, résumé). Tu n'ajoutes JAMAIS d'information issue de tes connaissances. Tu n'inventes JAMAIS de fait ni d'URL.
- Chaque source que tu cites doit être l'une des url réellement fournies, telle quelle.
- Pour chaque rubrique, sélectionne AU PLUS 7 sujets, les plus importants et les plus variés. Écarte les doublons et les sujets déjà traités récemment (liste « deja_traites »).
- CLASSEMENT : place chaque sujet dans la rubrique la PLUS PERTINENTE selon son contenu, même s'il a été collecté sous un autre libellé. En particulier, « France » = actualité INTÉRIEURE française uniquement ; tout sujet de politique étrangère, de géopolitique, de conflit, ou concernant principalement un pays étranger (Russie, États-Unis, Ukraine, Chine, Proche-Orient…) va dans « International », jamais dans « France ».
- Pour chaque sujet : un titre court et informatif, puis 4 à 5 tirets factuels (ce qui s'est passé, qui est concerné, les conséquences). Jamais de paragraphe compact. Reste sobre, pas de sensationnalisme.
- Si tu n'es pas sûr d'un fait, tu l'écartes.
- Si une rubrique ne contient aucun élément exploitable, renvoie-la avec "sujets": [] et "note": "source indisponible ce matin" (une ligne, sans développer).

SORTIE : un objet JSON STRICTEMENT valide, en français, SANS commentaire ni markdown. Échappe les guillemets doubles internes (\\") et n'insère jamais de retour à la ligne à l'intérieur d'une valeur. Respecte exactement ce schéma :
{"rubriques":[{"label": "<identique à l'entrée>", "sujets":[{"title":"...", "bullets":["...","..."], "sources":[{"name":"<source fournie>","url":"<url fournie>"}]}], "note":"<optionnel>"}]}
Conserve l'ordre et les libellés des rubriques fournis."""


def _trim_items(items: list[dict], max_items: int = MAX_ITEMS_IN,
                resume_len: int = 150) -> list[dict]:
    out = []
    for it in items[:max_items]:
        out.append({
            "title": it.get("title", ""),
            "source": it.get("source", ""),
            "url": it.get("url", ""),
            "resume": (it.get("summary") or "")[:resume_len],
        })
    return out


def build_user_payload(collected: dict, deja_traites: list[str], *,
                       max_items: int = MAX_ITEMS_IN, resume_len: int = 150,
                       deja_max: int = 60) -> str:
    rubriques = [{"label": label,
                  "items": _trim_items(items, max_items, resume_len)}
                 for label, items in collected["rubriques"].items()]
    return json.dumps({"rubriques": rubriques, "deja_traites": deja_traites[:deja_max]},
                      ensure_ascii=False)


def _valid_urls(collected: dict) -> set[str]:
    urls = set()
    for items in collected["rubriques"].values():
        for it in items:
            if it.get("url"):
                urls.add(it["url"])
    return urls


def _loads_lenient(raw: str) -> dict:
    """Parse le JSON ; si la sortie est tronquée, tente de rééquilibrer la fin."""
    start = raw.find("{")
    s = raw[start:] if start >= 0 else raw
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        s = s[:s.rfind("}") + 1] if "}" in s else s
        s += "]" * max(0, s.count("[") - s.count("]"))
        s += "}" * max(0, s.count("{") - s.count("}"))
        return json.loads(s)


def _coerce(raw: str, allowed_urls: set[str]) -> list[dict]:
    """Parse la sortie du modèle, applique les plafonds et retire toute url inventée."""
    data = _loads_lenient(raw)
    rubriques = []
    for r in data.get("rubriques", []):
        sujets = []
        for s in (r.get("sujets") or [])[:MAX_SUJETS]:
            if not isinstance(s, dict):
                continue
            # le modèle peut renvoyer un nombre ou autre : on convertit tout en texte,
            # et on retire une éventuelle puce en tête ("- ", "• "…) pour éviter les doublons
            bullets = []
            for b in (s.get("bullets") or []):
                t = str(b).strip()
                while t[:1] in "-•–—*":
                    t = t[1:].strip()
                if t:
                    bullets.append(t)
            bullets = bullets[:MAX_BULLETS]
            sources = [{"name": str(src.get("name", "")).strip(), "url": src.get("url")}
                       for src in (s.get("sources") or [])
                       if isinstance(src, dict) and src.get("url") in allowed_urls]  # anti-URL inventée (EF-18)
            if not bullets:
                continue
            sujets.append({"title": str(s.get("title", "")).strip(),
                           "bullets": bullets, "sources": sources})
        entry = {"label": r.get("label", ""), "sujets": sujets}
        if not sujets:  # EF-06 : mention d'une ligne garantie si rubrique vide
            entry["note"] = str(r.get("note") or "Rien de significatif à signaler ce matin.")[:120]
        rubriques.append(entry)
    return rubriques


def rediger(collected: dict, deja_traites: list[str] | None = None) -> list[dict]:
    deja = deja_traites or []
    urls = _valid_urls(collected)

    # Deux PLANS de rédaction, essayés dans l'ordre :
    #  1) Gemini en pleine taille (palier gratuit 250k jetons/min) — qualité max ;
    #  2) Groq en SECOURS avec une requête RÉDUITE, car son palier gratuit est
    #     plafonné à 8000 jetons/min : moins d'items et sortie plus courte pour
    #     tenir sous la limite. Les rubriques sport/météo (ajoutées hors LLM) ne
    #     sont pas affectées.
    plans = [
        ("Gemini (complet)", ["gemini"],
         build_user_payload(collected, deja), 8000),
        ("Groq (réduit)", ["groq"],
         build_user_payload(collected, deja, max_items=4, resume_len=110,
                            deja_max=20), 3000),
    ]

    last = None
    for nom, providers, user, max_tokens in plans:
        for attempt in range(3):
            try:
                raw = llm.chat(SYSTEM, user, temperature=0.2,
                               max_tokens=max_tokens, json_mode=True,
                               providers=providers)
            except llm.LLMError as e:
                last = e
                print(f"  ⚠ {nom} indisponible ({str(e)[:120]}) → plan suivant")
                break  # ce fournisseur est hors-service → plan suivant
            try:
                return _coerce(raw, urls)
            except (json.JSONDecodeError, ValueError, TypeError) as e:
                last = e
                print(f"  ⚠ {nom} : JSON invalide (essai {attempt + 1}/3), "
                      f"régénération…")
    raise RuntimeError(f"Rédaction impossible après tous les plans ({last!r})")
