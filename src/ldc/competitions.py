"""Registre des compétitions supportées par la pipeline de simulation et de graphiques.

Centralise les métadonnées (équipes, calendrier, Elo par défaut, alias ClubElo,
chemins d'entrée/sortie, endpoints de synchronisation et thème visuel) afin de
traiter de façon uniforme la Ligue des Champions et l'Europa League.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from ldc import data as ldc_data
from ldc import elo as ldc_elo
from ldc import europa_league_data as uel_data
from ldc.config import (
    CHAMPIONS_LEAGUE_CUSTOM_ELO_FILE,
    CHAMPIONS_LEAGUE_ELO_FILE,
    CHAMPIONS_LEAGUE_LIVE_MATCHES_FILE,
    CHAMPIONS_LEAGUE_OUTPUTS_DIR,
    EUROPA_LEAGUE_CUSTOM_ELO_FILE,
    EUROPA_LEAGUE_ELO_FILE,
    EUROPA_LEAGUE_LIVE_MATCHES_FILE,
    EUROPA_LEAGUE_OUTPUTS_DIR,
    UEFA_UCL_MATCHES_URL,
    UEFA_UEL_MATCHES_URL,
)
from ldc.config import DEFAULT_COMPETITION as DEFAULT_COMPETITION

UCL_UEFA_TEAM_NAMES: dict[str, str] = {
    "AEK Athens": "AEK",
    "Atleti": "Atletico",
    "B. Dortmund": "Dortmund",
    "Bayern München": "Bayern",
    "Bodø/Glimt": "Bodo/Glimt",
    "Fenerbahçe": "Fenerbahce",
    "Man Utd": "Man United",
    "Paris": "PSG",
    "S. Bratislava": "Slovan Bratislava",
}


@dataclass(frozen=True)
class CompetitionSpec:
    """Descripteur immuable d'une compétition UEFA en phase de ligue."""

    id: str
    short_badge: str
    label_fr: str
    label_en: str
    teams: tuple[str, ...]
    french_clubs: tuple[str, ...]
    default_elo: dict[str, int]
    played: tuple[tuple[str, str, int, int], ...]
    remaining: tuple[tuple[str, str], ...]
    matchday_dates: dict[int, tuple[date, date]]
    clubelo_names: dict[str, list[str]]
    uefa_team_names: dict[str, str]
    elo_file: Path
    live_matches_file: Path
    custom_elo_file: Path
    output_root: Path
    theme_id: str
    uefa_matches_url: str
    football_data_code: str

    @property
    def canonical_fixtures(self) -> list[tuple[str, str]]:
        """Retourne l'ordre canonique des 144 rencontres (jouées puis restantes)."""
        return [(h, a) for h, a, _, _ in self.played] + list(self.remaining)

    def output_dir(self, source: str) -> Path:
        """Retourne le dossier d'outputs d'une source Elo donnée."""
        return self.output_root / source


COMPETITION_ALIASES: dict[str, str] = {
    "champions_league": "champions_league",
    "ldc": "champions_league",
    "cl": "champions_league",
    "ucl": "champions_league",
    "europa_league": "europa_league",
    "uel": "europa_league",
    "el": "europa_league",
    "europa": "europa_league",
}

COMPETITIONS: dict[str, CompetitionSpec] = {
    "champions_league": CompetitionSpec(
        id="champions_league",
        short_badge="LDC",
        label_fr="Ligue des Champions",
        label_en="Champions League",
        teams=tuple(ldc_data.TEAMS),
        french_clubs=("PSG", "Lille", "Lens"),
        default_elo=dict(ldc_data.DEFAULT_ELO),
        played=tuple(ldc_data.PLAYED),
        remaining=tuple(ldc_data.REMAINING),
        matchday_dates=dict(ldc_data.MATCHDAY_DATES),
        clubelo_names=dict(ldc_elo.CLUBELO_NAMES),
        uefa_team_names=dict(UCL_UEFA_TEAM_NAMES),
        elo_file=CHAMPIONS_LEAGUE_ELO_FILE,
        live_matches_file=CHAMPIONS_LEAGUE_LIVE_MATCHES_FILE,
        custom_elo_file=CHAMPIONS_LEAGUE_CUSTOM_ELO_FILE,
        output_root=CHAMPIONS_LEAGUE_OUTPUTS_DIR,
        theme_id="champions_league",
        uefa_matches_url=UEFA_UCL_MATCHES_URL,
        football_data_code="CL",
    ),
    "europa_league": CompetitionSpec(
        id="europa_league",
        short_badge="UEL",
        label_fr="Europa League",
        label_en="Europa League",
        teams=tuple(uel_data.TEAMS),
        french_clubs=("Lyon", "Marseille", "Rennes"),
        default_elo=dict(uel_data.DEFAULT_ELO),
        played=tuple(uel_data.PLAYED),
        remaining=tuple(uel_data.REMAINING),
        matchday_dates=dict(uel_data.MATCHDAY_DATES),
        clubelo_names=dict(uel_data.CLUBELO_NAMES),
        uefa_team_names=dict(uel_data.UEFA_TEAM_NAMES),
        elo_file=EUROPA_LEAGUE_ELO_FILE,
        live_matches_file=EUROPA_LEAGUE_LIVE_MATCHES_FILE,
        custom_elo_file=EUROPA_LEAGUE_CUSTOM_ELO_FILE,
        output_root=EUROPA_LEAGUE_OUTPUTS_DIR,
        theme_id="europa_league",
        uefa_matches_url=UEFA_UEL_MATCHES_URL,
        football_data_code="EL",
    ),
}


def normalize_competition_id(name: str | None) -> str:
    """Normalise un identifiant ou alias de compétition (`ldc`, `uel`, etc.)."""
    raw = str(name or DEFAULT_COMPETITION).strip().lower().replace("-", "_")
    resolved = COMPETITION_ALIASES.get(raw)
    if resolved is None:
        valid = ", ".join(sorted(COMPETITIONS))
        raise ValueError(f"Compétition inconnue : {name!r} (attendu : {valid}).")
    return resolved


def get_competition(name: str | None = DEFAULT_COMPETITION) -> CompetitionSpec:
    """Retourne le descripteur `CompetitionSpec` correspondant au nom ou alias fourni."""
    return COMPETITIONS[normalize_competition_id(name)]
