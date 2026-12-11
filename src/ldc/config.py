"""Configuration centrale, chemins et constantes partagées du projet.

Regroupe en un seul point de vérité les répertoires (`DATA_DIR`, `OUTPUTS_DIR`,
`WEB_DIR`) et les paramètres par défaut utilisés par l'ensemble des couches
(ingestion, simulation, visualisation, pipeline et serveur web).
"""
from __future__ import annotations

import os
from pathlib import Path

# Chemins racine du dépôt (indépendants du répertoire courant d'exécution).
ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT_DIR / "data"
OUTPUTS_DIR = ROOT_DIR / "outputs"
WEB_DIR = ROOT_DIR / "web"

# Compétitions supportées et chemins dédiés par compétition.
DEFAULT_COMPETITION = "champions_league"
CLUBELO_HTML_FILE = DATA_DIR / "clubelo_ranking.html"

CHAMPIONS_LEAGUE_DATA_DIR = DATA_DIR / "champions_league"
CHAMPIONS_LEAGUE_ELO_FILE = CHAMPIONS_LEAGUE_DATA_DIR / "elo.json"
CHAMPIONS_LEAGUE_OUTPUTS_DIR = OUTPUTS_DIR / "champions_league"

EUROPA_LEAGUE_DATA_DIR = DATA_DIR / "europa_league"
EUROPA_LEAGUE_ELO_FILE = EUROPA_LEAGUE_DATA_DIR / "elo.json"
EUROPA_LEAGUE_OUTPUTS_DIR = OUTPUTS_DIR / "europa_league"

# Alias par défaut (Ligue des Champions) pour le serveur web et les modules historiques.
ELO_FILE = CHAMPIONS_LEAGUE_ELO_FILE
LIVE_MATCHES_FILE = CHAMPIONS_LEAGUE_DATA_DIR / "live_matches.json"
CUSTOM_ELO_FILE = CHAMPIONS_LEAGUE_OUTPUTS_DIR / "manual" / "custom_elo.json"
UEFA_UEL_MATCHES_URL = (
    "https://match.uefa.com/v5/matches?competitionId=14&seasonYear=2027"
    "&phase=TOURNAMENT&limit=200&offset=0"
)

# Sources Elo exposées par la pipeline et l'interface web.
SOURCES = ("clubelo", "beyondelo", "manual")
SOURCE_LABELS = {
    "clubelo": "ClubElo",
    "beyondelo": "beyondELO",
    "manual": "Personnalisé",
}

# Sous-dossiers d'export des graphiques PNG par langue dans `outputs/<source>/`.
CHART_LANG_DIRS = {
    "fr": "fr",
    "en": "eng",
}

# Paramètres du modèle et des simulations Monte Carlo.
DEFAULT_N_SIMS = 500_000
MIN_N_SIMS = 100
MAX_N_SIMS = 1_000_000
DEFAULT_SEED = 42
HOME_BONUS = 100
K_ELO = 20

# Bornes de validation des notes Elo.
MIN_ELO = 500
MAX_ELO = 3000

# Endpoints et clé API (surchargeable via variable d'environnement).
CLUBELO_RANKING_URL = "https://clubelo.com/Ranking"
# Clé beyondELO avec valeur par défaut dans le dépôt (comme auparavant).
BEYONDELO_API_KEY = os.environ.get(
    "BEYONDELO_API_KEY",
    "be_53JJFu4692fXmqaSUFz7ykzKlEOHrRlcDpUP3eZrj-s",
).strip()
FOOTBALL_DATA_API_TOKEN = os.environ.get("FOOTBALL_DATA_API_TOKEN", "").strip()
LIVE_MATCH_POLL_SECONDS = 300  # 5 minutes
LIVE_AUTO_N_SIMS = DEFAULT_N_SIMS
