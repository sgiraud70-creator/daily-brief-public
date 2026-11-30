# CLAUDE.md — règles de développement du projet « Le Brief »

## Règle n°1 — Évaluer AVANT d'intégrer un service (capacité vs besoin)

Avant d'utiliser un service externe (API, modèle, quota gratuit…), **comparer
explicitement ce qu'il fournit avec ce dont on a besoin**, chiffres en main :

1. **Notre besoin** : taille de requête, fréquence, volume, latence acceptable.
2. **Sa capacité** : limites du palier visé (TPM/RPM/RPD, taille de contexte,
   modèles réellement disponibles, contraintes du mode JSON, etc.).
3. **Comparer.** Si ça ne correspond pas : soit **adapter notre besoin**
   (réduire la requête), soit **choisir une autre solution**. Ne jamais intégrer
   « à l'aveugle » puis se faire refouler — c'est une perte de temps énorme.

> Exemple vécu (nov. 2026) : Groq a été ajouté en secours sans vérifier d'abord
> son plafond gratuit de **8000 jetons/min**, alors que la rédaction fait
> ~14000 jetons. Résultat : rejets 413 en série. Le calcul préalable l'aurait
> montré immédiatement.

## Contraintes à connaître (vérifiées, à re-vérifier si ça casse)

- **Objectif** : brief quotidien (e-mail + MP3), 100 % GitHub Actions, **0 €,
  jamais débité** (pas de carte bancaire sur les services payants).
- **Architecture** : collecte déterministe (API/RSS) → le LLM **résume
  seulement**, il n'invente ni fait ni source.
- **Fournisseurs LLM** (chaîne de secours dans `src/redaction/llm.py`) :
  - **Gemini** (`gemini-flash-latest`) — palier gratuit ~250 000 jetons/min,
    ~250 req/jour. Traite le brief complet. **Réinitialisation du quota à
    minuit Pacifique ≈ 09h00 Paris** (après l'heure du brief). Peut renvoyer
    503 « overloaded » (transitoire).
  - **Groq** (`openai/gpt-oss-120b`) — palier gratuit **8000 jetons/min** (tous
    modèles). Modèle **à raisonnement** → utiliser `reasoning_effort="low"` et
    une **requête réduite** (voir le plan « Groq (réduit) » dans
    `redacteur.rediger`). Garde-fou 413 adaptatif dans `_groq`.
  - Mistral : API gratuite fermée (402) — abandonnée.
- **Déclenchement** : `brief.yml` est `workflow_dispatch` uniquement, lancé par
  un cron externe (cron-job.org) à 06h45 Paris via l'API GitHub.
- **Secrets** : jamais dans le code ni le chat — uniquement dans les secrets
  GitHub / Cloudflare. `public/email.html` est gitignoré (contient REGEN_URL).

## Divers

- Le planificateur interne de GitHub (`schedule:`) est trop en retard → on
  passe par un cron externe.
- `public/` et `data/*.json` sont publiés par les workflows, pas édités à la main.
