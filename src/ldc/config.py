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


def _load_dotenv(path: Path | None = None, *, override: bool = False) -> dict[str, str]:
    """Charge un fichier `.env` dans `os.environ` sans dépendance externe.

    Les variables déjà présentes dans l'environnement système ne sont pas écrasées
    sauf si `override=True`.
    """
    target = (ROOT_DIR / ".env") if path is None else path
    if not target.is_file():
        return {}

    loaded: dict[str, str] = {}
    for raw_line in target.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not key:
            continue
        val = value.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            val = val[1:-1]
        elif " #" in val:
            val = val.split(" #", 1)[0].strip()
        loaded[key] = val
        if override or key not in os.environ or not os.environ[key].strip():
            os.environ[key] = val
    return loaded


# Chargement automatique depuis `.env` à la racine puis `.venv/.env` (tous deux ignorés par Git).
_load_dotenv(ROOT_DIR / ".env")
_load_dotenv(ROOT_DIR / ".venv" / ".env")

# Compétitions supportées et chemins dédiés par compétition.
DEFAULT_COMPETITION = "champions_league"
CLUBELO_HTML_FILE = DATA_DIR / "clubelo_ranking.html"

CHAMPIONS_LEAGUE_DATA_DIR = DATA_DIR / "champions_league"
CHAMPIONS_LEAGUE_ELO_FILE = CHAMPIONS_LEAGUE_DATA_DIR / "elo.json"
CHAMPIONS_LEAGUE_LIVE_MATCHES_FILE = CHAMPIONS_LEAGUE_DATA_DIR / "live_matches.json"
CHAMPIONS_LEAGUE_OUTPUTS_DIR = OUTPUTS_DIR / "champions_league"
CHAMPIONS_LEAGUE_CUSTOM_ELO_FILE = CHAMPIONS_LEAGUE_OUTPUTS_DIR / "manual" / "custom_elo.json"

EUROPA_LEAGUE_DATA_DIR = DATA_DIR / "europa_league"
EUROPA_LEAGUE_ELO_FILE = EUROPA_LEAGUE_DATA_DIR / "elo.json"
EUROPA_LEAGUE_LIVE_MATCHES_FILE = EUROPA_LEAGUE_DATA_DIR / "live_matches.json"
EUROPA_LEAGUE_OUTPUTS_DIR = OUTPUTS_DIR / "europa_league"
EUROPA_LEAGUE_CUSTOM_ELO_FILE = EUROPA_LEAGUE_OUTPUTS_DIR / "manual" / "custom_elo.json"

# Alias par défaut (Ligue des Champions) pour le serveur web et les modules historiques.
ELO_FILE = CHAMPIONS_LEAGUE_ELO_FILE
LIVE_MATCHES_FILE = CHAMPIONS_LEAGUE_LIVE_MATCHES_FILE
CUSTOM_ELO_FILE = CHAMPIONS_LEAGUE_CUSTOM_ELO_FILE

# Flux officiels publics UEFA (utilisés pour la synchronisation sans clé requise).
UEFA_UCL_MATCHES_URL = (
    "https://match.uefa.com/v5/matches?competitionId=1&seasonYear=2027&phase=TOURNAMENT&limit=200&offset=0"
)
UEFA_UEL_MATCHES_URL = (
    "https://match.uefa.com/v5/matches?competitionId=14&seasonYear=2027&phase=TOURNAMENT&limit=200&offset=0"
)

# Sources Elo exposées par la pipeline et l'interface web.
SOURCES = ("clubelo", "beyondelo", "manual")
SOURCE_LABELS = {
    "clubelo": "ClubElo",
    "beyondelo": "beyondELO",
    "manual": "Personnalisé",
}

# Sous-dossiers d'export des graphiques PNG par langue dans `outputs/<competition>/<source>/`.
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

# Endpoints et clés API (chargées exclusivement via `.env` / `.venv/.env` ou variables d'environnement).
CLUBELO_RANKING_URL = "https://clubelo.com/Ranking"
BEYONDELO_API_KEY = os.environ.get("BEYONDELO_API_KEY", "").strip()
FOOTBALL_DATA_API_TOKEN = os.environ.get("FOOTBALL_DATA_API_TOKEN", "").strip()
_INITIAL_BEYONDELO_API_KEY = BEYONDELO_API_KEY
_INITIAL_FOOTBALL_DATA_API_TOKEN = FOOTBALL_DATA_API_TOKEN

LIVE_MATCH_POLL_SECONDS = 300  # 5 minutes
LIVE_AUTO_N_SIMS = DEFAULT_N_SIMS


def get_beyondelo_api_key() -> str:
    """Retourne la clé API beyondELO depuis l'environnement (ou `.env` / `.venv/.env`)."""
    if BEYONDELO_API_KEY != _INITIAL_BEYONDELO_API_KEY:
        return BEYONDELO_API_KEY.strip()
    return os.environ.get("BEYONDELO_API_KEY", "").strip()


def get_football_data_api_token() -> str:
    """Retourne le jeton API football-data.org depuis l'environnement (ou `.env` / `.venv/.env`)."""
    if FOOTBALL_DATA_API_TOKEN != _INITIAL_FOOTBALL_DATA_API_TOKEN:
        return FOOTBALL_DATA_API_TOKEN.strip()
    return os.environ.get("FOOTBALL_DATA_API_TOKEN", "").strip()
