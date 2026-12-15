# Observatoire & Simulateur Monte Carlo — Ligue des Champions & Europa League (2026–2027)

Outil d'analyse probabiliste et observatoire web interactif pour la phase de ligue (36 clubs, 8 journées, 144 matchs) de l'**UEFA Champions League** et de l'**UEFA Europa League**.

---

## Nouveautés majeures

1. **Support multi-compétitions complet (Ligue des Champions & Europa League)** :
   - Registre unifié dans [`src/ldc/competitions.py`](src/ldc/competitions.py) (`champions_league` / `ldc` / `ucl` et `europa_league` / `uel` / `el`).
   - Switch direct dans l'interface web entre **Ligue des Champions** et **Europa League**, avec charte graphique dédiée pour chaque compétition (`LDC_THEME` bleu/or/cyan et `UEL_THEME` anthracite/ambre/orange/émeraude, tant côté CSS que sur l'ensemble des graphiques Matplotlib).
   - Parité complète de toutes les pages, KPI et visualisations (Vue d'ensemble, Explorateur par Club FR/EN, Classement & Seuils, Comparateur Face-à-Face, Calendrier & Scores, Méthodologie & Éditeur Elo personnalisé).
2. **Synchronisation automatisée des matchs sans clé requise (`UEFA.com`)** :
   - [`src/ldc/match_api.py`](src/ldc/match_api.py) (`ldc-sync`) synchronise automatiquement les 144 rencontres et les matchs en direct pour les deux compétitions via l'API publique `match.uefa.com/v5/matches` (aucune clé API nécessaire), tout en conservant `football-data.org` en source prioritaire optionnelle si `FOOTBALL_DATA_API_TOKEN` est configuré.
   - Repli résilient en cascade : API live $\rightarrow$ cache disque git-ignoré (`live_matches.json`) $\rightarrow$ données statiques embarquées.
   - La pipeline (`run_pipeline`) et le serveur web (`web_server`) détectent automatiquement tout nouveau résultat et déclenchent le recalcul des projections.
3. **Gestion sécurisée des clés API hors Git (`.env` / `.venv/.env`)** :
   - Aucune clé secrète n'est stockée dans le dépôt.
   - [`src/ldc/config.py`](src/ldc/config.py) charge automatiquement `.env` puis `.venv/.env` (et les variables d'environnement système).
   - Le modèle suivi par Git est fourni dans [`.env.example`](.env.example).
4. **Architecture de build & outillage `uv` + `Makefile` + `pyproject.toml`** :
   - Environnement virtuel isolé (`.venv/`) verrouillé avec `uv.lock`.
   - Commandes standardisées via [`Makefile`](Makefile) pour l'installation, les vérifications (`mypy --strict`, `ruff`, `node --check`), la synchronisation, la génération et les tests.
5. **Suite complète de tests & couverture ($\ge 90\%$)** :
   - Tests unitaires (`tests/unit/`), tests d'intégration & E2E (`tests/integration/`), et suites dédiées (`tests/test_ldc.py`, `tests/test_europa_league.py`), exécutés automatiquement en CI ([`.github/workflows/tests.yml`](.github/workflows/tests.yml)).

---

## Prérequis & Installation

- Python $\ge 3.11$ (recommandé : Python 3.12)
- [`uv`](https://docs.astral.sh/uv/) (et `make` + `node` pour la cible `make check-js`)

```bash
# 1. Créer et synchroniser l'environnement virtuel .venv (dépendances + outils dev)
make install

# 2. Configurer vos variables locales (optionnel pour les matchs, requis pour --source beyondelo)
cp .env.example .env
# ou dans .venv/.env
```

Variables reconnues dans `.env` / `.venv/.env` (ignorés par Git) :
- `BEYONDELO_API_KEY` : clé d'API beyondELO (utilisée uniquement avec `--source beyondelo`).
- `FOOTBALL_DATA_API_TOKEN` : jeton optionnel `football-data.org` (sinon `UEFA.com` est utilisé automatiquement).

---

## Utilisation rapide (`Makefile` & CLI)

```bash
# Afficher toutes les cibles disponibles
make help

# Synchroniser les résultats officiels UEFA (LDC & Europa League)
make sync-matches

# Mettre à jour les notes Elo depuis ClubElo (ou BEYONDELO avec SOURCE=beyondelo)
make sync-elo COMPETITION=champions_league SOURCE=clubelo
make sync-elo COMPETITION=europa_league SOURCE=clubelo

# Exécuter la pipeline Monte Carlo complète (500 000 simulations par défaut)
make run-ldc
make run-uel

# Surcharger les paramètres en ligne de commande
make run-uel N_SIMS=100000 LANG=fr

# Démarrer l'observatoire web interactif (Ligue des Champions & Europa League)
make run-web HOST=127.0.0.1 PORT=8000
```

Points d'entrée CLI directs installés dans `.venv` :
- `uv run ldc -c europa_league --source clubelo --n-sims 500000` (ou `python main.py ...`)
- `uv run ldc-web --host 127.0.0.1 --port 8000` (ou `python web_app.py ...`)
- `uv run ldc-sync --competition all --force`
- `uv run ldc-elo --competition uel --source clubelo`

Options principales de `ldc` :
- `-c / --competition` : `champions_league` (alias `ldc`, `ucl`, `cl`) ou `europa_league` (alias `uel`, `el`, `europa`).
- `-s / --source` : `clubelo`, `beyondelo` ou `manual`.
- `--refresh-matches` / `--no-refresh-matches` : force ou désactive la synchronisation réseau UEFA avant simulation.
- `--no-refresh` : réutilise les fichiers locaux sans appel réseau.
- `--lang` : `all` (FR + ENG, défaut), `fr` ou `en`/`eng`.

---

## Qualité du code, Tests & Couverture

```bash
# Pipeline qualité complet : mypy --strict + ruff check + pytest + ruff format --check + node --check
make dev

# Exécuter uniquement les tests unitaires ou d'intégration
make test-unit
make test-integration

# Générer le rapport de couverture (terminal + HTML dans htmlcov/, seuil minimal : 90 %)
make test-cov

# Vérifier également la découverte standard unittest
uv run python -m unittest discover -s tests -v

# Nettoyer les caches locaux
make clean
```

---

## Architecture du dépôt

```text
├── .env.example                 # Modèle des variables d'environnement (sans secret)
├── .github/workflows/tests.yml  # CI GitHub Actions (uv, mypy, ruff, node --check, pytest-cov, unittest)
├── Makefile                     # Automatisation dev, lint, tests, synchro, exécution
├── pyproject.toml               # Métadonnées PEP 621, dépendances uv, config mypy/ruff/pytest/coverage
├── uv.lock                      # Fichier de verrouillage reproductible uv
├── src/ldc/
│   ├── __init__.py
│   ├── competitions.py          # Spécifications LDC & Europa League (équipes, calendrier, thèmes, chemins)
│   ├── config.py                # Chemins, constantes et chargeur .env / .venv/.env sans dépendance
│   ├── data.py                  # Calendrier Ligue des Champions, validation Elo, progressions & invariants
│   ├── europa_league_data.py    # Calendrier Europa League 2026-27 & parseur UEFA dédié
│   ├── elo.py                   # Ingestion ClubElo (API/HTML), beyondELO et appariement des 36 clubs
│   ├── match_api.py             # Synchronisation live multi-compétitions (football-data.org -> UEFA.com -> cache)
│   ├── pipeline.py              # Orchestration CLI, synchro, simulation, export CSV/JSON/PNG
│   ├── simulation.py            # Moteur Monte Carlo vectorisé NumPy (loi de Poisson, départages UEFA, importance)
│   ├── visualization.py         # Cartes et graphiques Matplotlib (LDC_THEME & UEL_THEME, FR & EN)
│   └── web_server.py            # Serveur HTTP API + assets statiques + sécurité anti-traversal
├── web/
│   ├── index.html               # Observatoire web multi-compétitions (sélecteur LDC <-> UEL)
│   ├── styles.css               # Design system & chartes graphiques LDC / Europa League
│   └── app.js                   # Logique SPA (états par compétition, graphiques FR/EN, éditeur Elo)
├── data/                        # Elo initiaux & caches runtime git-ignorés (par compétition)
├── outputs/                     # Sorties précalculées CSV, JSON et graphiques PNG (LDC & Europa League)
└── tests/
    ├── conftest.py              # Fixtures partagées & fabriques de charges UEFA / football-data
    ├── test_ldc.py              # Tests cœur LDC (données, simulation, visualisation, HTTP, live sync)
    ├── test_europa_league.py    # Tests dédiés Europa League (données, UEL_THEME, sorties, E2E)
    ├── unit/                    # Tests unitaires modulaires & sécurité (dotenv, secrets, APIs, edge cases)
    └── integration/             # Tests d'intégration (pipeline E2E, serveur HTTP live, contrat HTML/CSS/JS)
```
