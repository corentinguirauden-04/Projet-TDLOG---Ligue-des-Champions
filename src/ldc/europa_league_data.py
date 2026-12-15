"""Données de la phase de ligue Europa League 2026-27 : Elo, résultats et calendrier officiel.

Source des matchs : UEFA.com (`competitionId=14`, `seasonYear=2027`, mise à jour après J6).
Convention : "Domicile - Extérieur", la première équipe reçoit.
"""

from __future__ import annotations

import json
import urllib.request
from datetime import date
from typing import Any

from ldc.config import UEFA_UEL_MATCHES_URL
from ldc.data import _split_result

# Correspondance entre certains libellés UEFA (`internationalName`) et les noms du projet.
UEFA_TEAM_NAMES: dict[str, str] = {
    "GNK Dinamo": "Dinamo Zagreb",
    "N.E.C.": "NEC Nijmegen",
    "Celta": "Celta Vigo",
}

# Notes Elo manuelles de secours (36 clubs de la phase de ligue Europa League, relevé ClubElo du 11/12/2026).
# Remplacées dynamiquement par `data/europa_league/elo.json` via `load_elo()`.
DEFAULT_ELO: dict[str, int] = {
    "AZ Alkmaar": 1689,
    "Anderlecht": 1675,
    "Ararat-Armenia": 1424,
    "Benfica": 1863,
    "Beşiktaş": 1714,
    "Bournemouth": 1873,
    "Celje": 1536,
    "Celta Vigo": 1733,
    "Celtic": 1666,
    "Crystal Palace": 1786,
    "Dinamo Zagreb": 1670,
    "Ferencváros": 1677,
    "H. Beer-Sheva": 1586,
    "Hoffenheim": 1736,
    "Jagiellonia": 1597,
    "Juventus": 1842,
    "Lech Poznań": 1672,
    "Leverkusen": 1882,
    "Levski Sofia": 1576,
    "Lillestrøm": 1535,
    "Lyon": 1778,
    "Marseille": 1778,
    "Milan": 1844,
    "NEC Nijmegen": 1613,
    "OFI Crete": 1497,
    "Olympiacos": 1740,
    "Omonia": 1621,
    "Real Sociedad": 1762,
    "Rennes": 1738,
    "Salzburg": 1661,
    "Sparta Praha": 1630,
    "Sturm Graz": 1597,
    "Sunderland": 1722,
    "Torreense": 1447,
    "Union SG": 1828,
    "Viktoria Plzeň": 1664,
}

# Noms du projet -> variantes possibles des noms affichés par ClubElo / beyondELO.
# Ordre important pour Olympiacos : 'Olympiacos' doit précéder 'Olympiakos' afin d'éviter
# la collision avec l'homonyme chypriote sur beyondELO.
CLUBELO_NAMES: dict[str, list[str]] = {
    "AZ Alkmaar": ["AZ Alkmaar", "AZ"],
    "Anderlecht": ["Anderlecht"],
    "Ararat-Armenia": ["Ararat-Armenia"],
    "Benfica": ["Benfica"],
    "Beşiktaş": ["Beşiktaş", "Besiktas"],
    "Bournemouth": ["Bournemouth", "AFC Bournemouth"],
    "Celje": ["Celje", "NK Celje"],
    "Celta Vigo": ["Celta Vigo", "Celta"],
    "Celtic": ["Celtic"],
    "Crystal Palace": ["Crystal Palace"],
    "Dinamo Zagreb": ["Dinamo Zagreb", "GNK Dinamo Zagreb", "GNK Dinamo"],
    "Ferencváros": ["Ferencváros", "Ferencvaros"],
    "H. Beer-Sheva": ["H. Beer-Sheva", "Beer-Sheva", "Hapoel Beer-Sheva"],
    "Hoffenheim": ["Hoffenheim", "TSG Hoffenheim"],
    "Jagiellonia": ["Jagiellonia", "Jagiellonia Białystok"],
    "Juventus": ["Juventus"],
    "Lech Poznań": ["Lech Poznań", "Lech Poznan", "Lech"],
    "Leverkusen": ["Leverkusen", "Bayer Leverkusen"],
    "Levski Sofia": ["Levski Sofia", "Levski"],
    "Lillestrøm": ["Lillestrøm", "Lillestrom"],
    "Lyon": ["Lyon", "Olympique Lyonnais"],
    "Marseille": ["Marseille", "Olympique de Marseille"],
    "Milan": ["Milan", "AC Milan"],
    "NEC Nijmegen": ["NEC Nijmegen", "Nijmegen", "N.E.C."],
    "OFI Crete": ["OFI Crete", "OFI"],
    "Olympiacos": ["Olympiacos", "Olympiakos"],
    "Omonia": ["Omonia", "Omonoia"],
    "Real Sociedad": ["Real Sociedad"],
    "Rennes": ["Rennes", "Stade Rennais"],
    "Salzburg": ["RB Salzburg", "Salzburg"],
    "Sparta Praha": ["Sparta Praha", "Sparta Prague"],
    "Sturm Graz": ["Sturm Graz"],
    "Sunderland": ["Sunderland", "Sunderland AFC"],
    "Torreense": ["Torreense", "SC União Torreense"],
    "Union SG": ["Union SG", "St Gillis", "Saint-Gilloise"],
    "Viktoria Plzeň": ["Viktoria Plzeň", "Viktoria Plzen", "Plzen"],
}

_PLAYED = """
Omonia 1-0 Celta Vigo
Ararat-Armenia 1-4 Sparta Praha
Leverkusen 2-0 Celje
Milan 0-2 Benfica
Olympiacos 2-1 Jagiellonia
Anderlecht 1-2 Lyon
Sturm Graz 0-0 Rennes
Sunderland 1-0 AZ Alkmaar
H. Beer-Sheva 0-0 Dinamo Zagreb
OFI Crete 2-0 Hoffenheim
Levski Sofia 0-1 Salzburg
Juventus 5-0 NEC Nijmegen
Real Sociedad 1-2 Bournemouth
Viktoria Plzeň 0-3 Union SG
Celtic 1-3 Ferencváros
Crystal Palace 4-0 Lech Poznań
Beşiktaş 4-1 Marseille
Lillestrøm 1-2 Torreense
Lyon 3-2 Crystal Palace
AZ Alkmaar 2-1 H. Beer-Sheva
Union SG 1-1 Real Sociedad
Salzburg 0-4 Milan
Sparta Praha 1-1 Lillestrøm
Lech Poznań 0-4 Leverkusen
Celje 0-3 Omonia
Torreense 1-2 Sunderland
Benfica 4-1 Celtic
Marseille 0-1 Olympiacos
Ferencváros 2-1 Viktoria Plzeň
Dinamo Zagreb 1-0 Anderlecht
Rennes 2-1 OFI Crete
Bournemouth 3-0 Sturm Graz
Jagiellonia 3-1 Ararat-Armenia
Celta Vigo 1-2 Juventus
Hoffenheim 2-3 Beşiktaş
NEC Nijmegen 1-1 Levski Sofia
Juventus 2-2 Rennes
Ferencváros 4-1 Torreense
Union SG 4-0 H. Beer-Sheva
Dinamo Zagreb 2-4 NEC Nijmegen
Sturm Graz 1-0 Marseille
Lech Poznań 1-1 Sunderland
OFI Crete 0-2 Leverkusen
Ararat-Armenia 0-4 AZ Alkmaar
Olympiacos 1-0 Sparta Praha
Viktoria Plzeň 1-2 Levski Sofia
Celtic 1-2 Celta Vigo
Bournemouth 3-0 Milan
Celje 2-2 Salzburg
Jagiellonia 0-3 Anderlecht
Omonia 1-4 Benfica
Hoffenheim 3-0 Lyon
Beşiktaş 2-2 Crystal Palace
Lillestrøm 0-6 Real Sociedad
Rennes 0-0 Olympiacos
Milan 0-2 Ferencváros
Real Sociedad 1-1 Lyon
Sparta Praha 1-3 Bournemouth
Anderlecht 2-0 Salzburg
Crystal Palace 1-1 Hoffenheim
NEC Nijmegen 3-1 Omonia
Lillestrøm 0-1 Viktoria Plzeň
Levski Sofia 1-0 Jagiellonia
Leverkusen 0-1 Marseille
Benfica 3-1 Lech Poznań
AZ Alkmaar 1-2 Juventus
Celtic 3-2 Beşiktaş
Sturm Graz 2-3 Celje
Sunderland 0-2 Dinamo Zagreb
Celta Vigo 1-2 Union SG
Torreense 3-2 Ararat-Armenia
H. Beer-Sheva 0-2 OFI Crete
Olympiacos 2-4 Milan
Marseille 1-0 Levski Sofia
Viktoria Plzeň 4-0 Benfica
Union SG 2-2 Lech Poznań
Dinamo Zagreb 0-2 Leverkusen
Salzburg 2-0 Ararat-Armenia
Celta Vigo 1-2 Bournemouth
Beşiktaş 2-1 H. Beer-Sheva
Juventus 4-1 Omonia
Lyon 0-0 Lillestrøm
Ferencváros 0-0 Celje
Sparta Praha 2-4 AZ Alkmaar
Crystal Palace 2-1 Real Sociedad
Sunderland 1-1 Jagiellonia
Hoffenheim 3-1 Sturm Graz
Torreense 1-2 Celtic
NEC Nijmegen 3-1 Rennes
OFI Crete 1-3 Anderlecht
AZ Alkmaar 1-0 Sturm Graz
Marseille 1-1 Celta Vigo
Rennes 2-1 Dinamo Zagreb
Anderlecht 1-4 Hoffenheim
Celje 1-1 Olympiacos
Jagiellonia 2-2 Crystal Palace
Omonia 2-3 Celtic
H. Beer-Sheva 1-5 Juventus
Ararat-Armenia 2-3 NEC Nijmegen
Leverkusen 4-0 Beşiktaş
Benfica 6-1 OFI Crete
Milan 3-0 Sunderland
Lyon 2-2 Union SG
Real Sociedad 3-2 Torreense
Salzburg 1-0 Sparta Praha
Lech Poznań 2-1 Ferencváros
Bournemouth 2-3 Viktoria Plzeň
Levski Sofia 3-3 Lillestrøm
"""

_REMAINING = """
Olympiacos - Hoffenheim
Real Sociedad - Viktoria Plzeň
Ferencváros - Juventus
Sturm Graz - OFI Crete
Jagiellonia - Lyon
Beşiktaş - Union SG
NEC Nijmegen - Benfica
Lillestrøm - Bournemouth
Ararat-Armenia - Celje
Leverkusen - Salzburg
AZ Alkmaar - Dinamo Zagreb
Celtic - Marseille
Rennes - Omonia
Anderlecht - Sunderland
Lech Poznań - Torreense
Crystal Palace - Sparta Praha
H. Beer-Sheva - Celta Vigo
Levski Sofia - Milan
Benfica - AZ Alkmaar
Juventus - Real Sociedad
Milan - Ararat-Armenia
Lyon - Leverkusen
Marseille - Anderlecht
Viktoria Plzeň - Jagiellonia
Union SG - Celtic
Dinamo Zagreb - Sturm Graz
Salzburg - Crystal Palace
Sparta Praha - Rennes
Bournemouth - H. Beer-Sheva
Sunderland - Levski Sofia
Celje - NEC Nijmegen
Omonia - Beşiktaş
Celta Vigo - Lillestrøm
Hoffenheim - Ferencváros
Torreense - Olympiacos
OFI Crete - Lech Poznań
"""

PLAYED: list[tuple[str, str, int, int]] = [_split_result(line) for line in _PLAYED.strip().splitlines()]
REMAINING: list[tuple[str, str]] = [
    tuple(part.strip() for part in line.split(" - "))  # type: ignore[misc]
    for line in _REMAINING.strip().splitlines()
]
TEAMS: list[str] = sorted(DEFAULT_ELO)

# Dates officielles des huit journées de la phase de ligue Europa League 2026-27.
MATCHDAY_DATES: dict[int, tuple[date, date]] = {
    1: (date(2026, 9, 16), date(2026, 9, 17)),
    2: (date(2026, 10, 15), date(2026, 10, 15)),
    3: (date(2026, 10, 22), date(2026, 10, 22)),
    4: (date(2026, 11, 4), date(2026, 11, 5)),
    5: (date(2026, 11, 26), date(2026, 11, 26)),
    6: (date(2026, 12, 10), date(2026, 12, 10)),
    7: (date(2027, 1, 21), date(2027, 1, 21)),
    8: (date(2027, 1, 28), date(2027, 1, 28)),
}


def fetch_uefa_matches(
    timeout: int = 15,
) -> tuple[list[tuple[str, str, int, int]], list[tuple[str, str]]]:
    """Récupère les 144 matchs officiels d'Europa League via l'API publique UEFA.

    Trie les rencontres par journée puis horaire de coup d'envoi afin de conserver
    les blocs de 18 matchs alignés sur les journées 1 à 8.
    """
    request = urllib.request.Request(
        UEFA_UEL_MATCHES_URL,
        headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw_matches = json.loads(response.read().decode("utf-8"))

    if not isinstance(raw_matches, list) or len(raw_matches) != 144:
        count = len(raw_matches) if isinstance(raw_matches, list) else type(raw_matches).__name__
        raise ValueError(f"Réponse UEFA UEL inattendue : {count} matchs reçus (144 attendus).")

    def _matchday_order(match: dict[str, Any]) -> int:
        md = match.get("matchday") or {}
        if md.get("orderInRound") is not None:
            return int(md["orderInRound"])
        long_name = str(md.get("longName") or "0").split()
        return int(long_name[-1]) if long_name and long_name[-1].isdigit() else 0

    raw_matches.sort(
        key=lambda m: (
            _matchday_order(m),
            str((m.get("kickOffTime") or {}).get("dateTime") or ""),
            int(m.get("id") or 0),
        )
    )

    played: list[tuple[str, str, int, int]] = []
    remaining: list[tuple[str, str]] = []
    for match in raw_matches:
        raw_home = str((match.get("homeTeam") or {}).get("internationalName") or "").strip()
        raw_away = str((match.get("awayTeam") or {}).get("internationalName") or "").strip()
        home = UEFA_TEAM_NAMES.get(raw_home, raw_home)
        away = UEFA_TEAM_NAMES.get(raw_away, raw_away)
        status = str(match.get("status") or "").upper()
        total_score = (match.get("score") or {}).get("total")
        if (
            status == "FINISHED"
            and isinstance(total_score, dict)
            and total_score.get("home") is not None
            and total_score.get("away") is not None
        ):
            played.append((home, away, int(total_score["home"]), int(total_score["away"])))
        else:
            remaining.append((home, away))

    return played, remaining
