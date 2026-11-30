"""Couche d'abstraction LLM (parade R-01 / ENF-07).

Un seul point d'entrée `chat()` ; le fournisseur est choisi par la variable
d'environnement LLM_PROVIDER (défaut : gemini). Pour changer de fournisseur,
il suffit d'ajouter une fonction `_backend()` et une entrée dans BACKENDS —
le reste du code (rédacteur) n'a rien à changer.
"""
from __future__ import annotations

import os
import re
import time

import requests

TIMEOUT = 90
RETRIES = 4                       # réessais sur limite de débit / indisponibilité
BACKOFF = [4, 10, 20, 40]        # secondes (palier gratuit : limites basses)


class LLMError(Exception):
    pass


def _mistral(system: str, user: str, *, temperature: float, max_tokens: int,
             json_mode: bool) -> str:
    key = os.environ.get("MISTRAL_API_KEY")
    if not key:
        raise LLMError("MISTRAL_API_KEY manquant")
    # ministral-8b : seul bon modèle du palier GRATUIT (mistral-large = payant,
    # renvoie 403 tier_not_allowed). 625 000 jetons/min → pas de 429.
    model = os.environ.get("MISTRAL_MODEL", "ministral-8b-2512")
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": user}],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    for attempt in range(RETRIES + 1):
        try:
            r = requests.post("https://api.mistral.ai/v1/chat/completions",
                              headers={"Authorization": f"Bearer {key}"},
                              json=payload, timeout=TIMEOUT)
        except requests.exceptions.RequestException as e:
            # timeout / coupure réseau : aléa transitoire → on réessaie
            if attempt < RETRIES:
                wait = BACKOFF[min(attempt, len(BACKOFF) - 1)]
                print(f"  Mistral réseau ({e.__class__.__name__}) → nouvel essai "
                      f"dans {wait}s ({attempt + 1}/{RETRIES})")
                time.sleep(wait)
                continue
            raise LLMError(f"Mistral réseau: {e!r}") from e
        if r.status_code < 400:
            return r.json()["choices"][0]["message"]["content"]
        # 429 = limite de débit, 5xx = indisponibilité → on réessaie
        if r.status_code in (429, 500, 502, 503) and attempt < RETRIES:
            wait = BACKOFF[min(attempt, len(BACKOFF) - 1)]
            print(f"  Mistral {r.status_code} → nouvel essai dans {wait}s "
                  f"({attempt + 1}/{RETRIES})")
            time.sleep(wait)
            continue
        raise LLMError(f"Mistral {r.status_code}: {r.text[:200]}")


BACKENDS = {"mistral": _mistral}


# Modèles Gemini « flash » gratuits, par ordre de préférence. L'alias
# « -latest » suit automatiquement le modèle flash courant (robuste aux
# renommages) ; les suivants servent de repli si l'alias n'existe pas.
# Surchargeable par la variable d'environnement GEMINI_MODEL.
GEMINI_MODELS = [
    "gemini-flash-latest",
    "gemini-flash-lite-latest",
]


def _gemini(system: str, user: str, *, temperature: float, max_tokens: int,
            json_mode: bool) -> str:
    """Google Gemini (API Generative Language, palier GRATUIT sans carte).

    Essaie plusieurs identifiants de modèle (les noms Gemini changent souvent) :
    un « modèle introuvable » (404) passe au suivant ; une limite de débit (429)
    ou une indisponibilité (5xx) déclenche un réessai avec backoff.
    """
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise LLMError("GEMINI_API_KEY manquant")
    override = os.environ.get("GEMINI_MODEL", "").strip()
    models = [override] if override else GEMINI_MODELS

    # thinkingBudget=0 : désactive le « raisonnement » interne des modèles
    # récents, qui sinon consomme maxOutputTokens et renvoie un JSON vide/tronqué
    # (→ relances → quota 429). Ignoré sans effet par les modèles sans thinking.
    gen: dict = {"temperature": temperature, "maxOutputTokens": max_tokens,
                 "thinkingConfig": {"thinkingBudget": 0}}
    if json_mode:
        gen["responseMimeType"] = "application/json"
    payload = {
        "system_instruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": gen,
    }

    last_err = "aucun modèle Gemini disponible"
    for model in models:
        url = ("https://generativelanguage.googleapis.com/v1beta/models/"
               f"{model}:generateContent")
        for attempt in range(RETRIES + 1):
            try:
                r = requests.post(url, headers={"x-goog-api-key": key},
                                  json=payload, timeout=TIMEOUT)
            except requests.exceptions.RequestException as e:
                if attempt < RETRIES:
                    wait = BACKOFF[min(attempt, len(BACKOFF) - 1)]
                    print(f"  Gemini réseau ({e.__class__.__name__}) → nouvel "
                          f"essai dans {wait}s ({attempt + 1}/{RETRIES})")
                    time.sleep(wait)
                    continue
                last_err = f"Gemini réseau: {e!r}"
                break
            if r.status_code < 400:
                try:
                    cand = r.json()["candidates"][0]
                    return "".join(p.get("text", "")
                                   for p in cand["content"]["parts"])
                except (KeyError, IndexError, ValueError) as e:
                    raise LLMError(f"Gemini réponse inattendue: "
                                   f"{r.text[:200]}") from e
            # Modèle inconnu/indisponible → on tente le modèle suivant
            if r.status_code in (403, 404) or (
                    r.status_code == 400 and "model" in r.text.lower()):
                print(f"  Gemini modèle {model} indisponible ({r.status_code}) "
                      f"→ modèle suivant")
                last_err = f"Gemini {r.status_code}: {r.text[:150]}"
                break
            # Débit/indisponibilité → réessai sur le même modèle
            if r.status_code in (429, 500, 502, 503) and attempt < RETRIES:
                wait = BACKOFF[min(attempt, len(BACKOFF) - 1)]
                print(f"  Gemini {r.status_code} → nouvel essai dans {wait}s "
                      f"({attempt + 1}/{RETRIES})")
                time.sleep(wait)
                continue
            raise LLMError(f"Gemini {r.status_code}: {r.text[:200]}")
    raise LLMError(last_err)


BACKENDS["gemini"] = _gemini


# Modèles Groq (palier GRATUIT, sans carte) — fournisseur de SECOURS si Gemini
# est indisponible (429 quota). Les anciens Llama ont été retirés (août 2026) ;
# on cible les modèles gpt-oss/qwen actuels. L'ordre = préférence ; un modèle
# retiré (404/400) passe au suivant. Surchargeable par GROQ_MODEL.
GROQ_MODELS = [
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "qwen/qwen3.6-27b",
]


def _groq(system: str, user: str, *, temperature: float, max_tokens: int,
          json_mode: bool) -> str:
    """Groq (API compatible OpenAI, palier GRATUIT sans carte).

    Sert de secours quand Gemini renvoie 429 (quota épuisé). Essaie plusieurs
    identifiants de modèle (les noms Groq changent souvent) : un « modèle
    introuvable » (404/400) passe au suivant ; 429/5xx déclenche un réessai.
    """
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise LLMError("GROQ_API_KEY manquant")
    override = os.environ.get("GROQ_MODEL", "").strip()
    models = [override] if override else GROQ_MODELS

    base: dict = {
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": user}],
        "temperature": temperature,
        "max_tokens": max_tokens,
        # Les modèles gpt-oss « raisonnent » par défaut (effort moyen), ce qui
        # consomme tout le budget de sortie et renvoie une génération vide
        # (json_validate_failed). On force un raisonnement minimal pour laisser
        # la place au JSON. Ignoré par les modèles sans raisonnement.
        "reasoning_effort": "low",
    }
    if json_mode:
        base["response_format"] = {"type": "json_object"}

    last_err = "aucun modèle Groq disponible"
    for model in models:
        payload = dict(base, model=model)
        for attempt in range(RETRIES + 1):
            try:
                r = requests.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {key}"},
                    json=payload, timeout=TIMEOUT)
            except requests.exceptions.RequestException as e:
                if attempt < RETRIES:
                    wait = BACKOFF[min(attempt, len(BACKOFF) - 1)]
                    print(f"  Groq réseau ({e.__class__.__name__}) → nouvel "
                          f"essai dans {wait}s ({attempt + 1}/{RETRIES})")
                    time.sleep(wait)
                    continue
                last_err = f"Groq réseau: {e!r}"
                break
            if r.status_code < 400:
                return r.json()["choices"][0]["message"]["content"]
            # Modèle inconnu/retiré → on tente le modèle suivant
            if r.status_code in (403, 404) or (
                    r.status_code == 400 and "model" in r.text.lower()):
                print(f"  Groq modèle {model} indisponible ({r.status_code}) "
                      f"→ modèle suivant")
                last_err = f"Groq {r.status_code}: {r.text[:150]}"
                break
            # 413 « requête trop grosse » : le palier gratuit plafonne les
            # jetons/minute (ex. 8000). On recalcule max_tokens pour que
            # (entrée + sortie) tienne sous la limite, puis on réessaie.
            if r.status_code == 413 and attempt < RETRIES:
                m_lim = re.search(r"Limit (\d+)", r.text)
                m_req = re.search(r"Requested (\d+)", r.text)
                if m_lim and m_req:
                    limit, requested = int(m_lim.group(1)), int(m_req.group(1))
                    entree = requested - payload["max_tokens"]   # jetons d'entrée
                    nouveau = limit - entree - 300               # marge
                    if nouveau >= 400:
                        print(f"  Groq 413 (demandé {requested} > {limit}) → "
                              f"max_tokens {payload['max_tokens']}→{nouveau}, "
                              f"réessai")
                        payload = dict(payload, max_tokens=nouveau)
                        continue
                last_err = f"Groq 413: {r.text[:150]}"
                break
            # Débit/indisponibilité → réessai sur le même modèle
            if r.status_code in (429, 500, 502, 503) and attempt < RETRIES:
                wait = BACKOFF[min(attempt, len(BACKOFF) - 1)]
                print(f"  Groq {r.status_code} → nouvel essai dans {wait}s "
                      f"({attempt + 1}/{RETRIES})")
                time.sleep(wait)
                continue
            raise LLMError(f"Groq {r.status_code}: {r.text[:200]}")
    raise LLMError(last_err)


BACKENDS["groq"] = _groq


def chat(system: str, user: str, *, temperature: float = 0.2,
         max_tokens: int = 4000, json_mode: bool = True,
         providers: list[str] | None = None) -> str:
    """Rédige via une CHAÎNE de fournisseurs avec bascule automatique.

    On tente le premier fournisseur ; s'il est indisponible (429 quota, panne,
    clé absente → LLMError), on passe au suivant. L'argument `providers` force
    la liste (ex. ["groq"]) ; sinon LLM_PROVIDER (singulier) force UN seul
    fournisseur, LLM_PROVIDERS (pluriel, virgules) règle l'ordre, et le défaut
    est Gemini puis Groq (secours).
    """
    forced = os.environ.get("LLM_PROVIDER", "").strip()
    if providers is not None:
        chain = list(providers)
    elif forced:
        chain = [forced]
    else:
        chain = [p.strip() for p in
                 os.environ.get("LLM_PROVIDERS", "gemini,groq").split(",")
                 if p.strip()]

    errors = []
    for name in chain:
        backend = BACKENDS.get(name)
        if backend is None:
            errors.append(f"{name} : fournisseur inconnu")
            continue
        try:
            return backend(system, user, temperature=temperature,
                           max_tokens=max_tokens, json_mode=json_mode)
        except LLMError as e:
            print(f"  ⚠ Fournisseur « {name} » indisponible → bascule. ({e})")
            errors.append(f"{name} : {e}")
    raise LLMError("Tous les fournisseurs LLM ont échoué — "
                   + " | ".join(errors))
