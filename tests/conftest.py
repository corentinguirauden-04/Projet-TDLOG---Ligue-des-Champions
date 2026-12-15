"""Fixtures et fabriques partagées pour la suite de tests pytest."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

# Garantit l'import direct du package `ldc` depuis `src/`.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ldc import competitions, match_api, simulation, web_server


@pytest.fixture(autouse=True)
def hermetic_api_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Isole les tests des clés API locales (.env) pour reproduire l'environnement CI."""
    monkeypatch.delenv("BEYONDELO_API_KEY", raising=False)
    monkeypatch.delenv("FOOTBALL_DATA_API_TOKEN", raising=False)


@pytest.fixture
def isolated_runtime_caches() -> Iterator[None]:
    """Isole les caches mémoire de `match_api` et `web_server` autour d'un test."""
    match_api.reset_cache_for_tests()
    web_server.reset_state_for_tests()
    yield
    match_api.reset_cache_for_tests()
    web_server.reset_state_for_tests()


@pytest.fixture(scope="session")
def ucl_sim_fast() -> dict[str, Any]:
    """Simulation rapide et déterministe (200 tirages) pour la Ligue des Champions."""
    comp = competitions.get_competition("champions_league")
    return simulation.simulate(
        n_sims=200,
        seed=42,
        elo=comp.default_elo,
        elo_date="2026-11-22",
        played=comp.played,
        remaining=comp.remaining,
        teams=comp.teams,
        competition=comp.id,
        matchday_dates=comp.matchday_dates,
    )


@pytest.fixture(scope="session")
def uel_sim_fast() -> dict[str, Any]:
    """Simulation rapide et déterministe (200 tirages) pour l'Europa League."""
    comp = competitions.get_competition("europa_league")
    return simulation.simulate(
        n_sims=200,
        seed=42,
        elo=comp.default_elo,
        elo_date="2026-12-11",
        played=comp.played,
        remaining=comp.remaining,
        teams=comp.teams,
        competition=comp.id,
        matchday_dates=comp.matchday_dates,
    )


def build_football_data_payload(
    competition: str = "champions_league",
    *,
    finished_extra: dict[tuple[str, str], tuple[int, int]] | None = None,
    live_match: tuple[str, str, int, int, str] | None = None,
) -> dict[str, Any]:
    """Construit une réponse synthétique complète (144 matchs) au format football-data.org."""
    comp = competitions.get_competition(competition)
    played_scores = {(h, a): (hg, ag) for h, a, hg, ag in comp.played}
    if finished_extra:
        played_scores.update(finished_extra)

    matches: list[dict[str, Any]] = []
    for home, away in comp.canonical_fixtures:
        if (home, away) in played_scores:
            hg, ag = played_scores[(home, away)]
            matches.append(
                {
                    "homeTeam": {"name": home},
                    "awayTeam": {"name": away},
                    "status": "FINISHED",
                    "score": {"fullTime": {"home": hg, "away": ag}},
                    "utcDate": "2026-12-10T20:00:00Z",
                }
            )
        elif live_match and (home, away) == (live_match[0], live_match[1]):
            matches.append(
                {
                    "homeTeam": {"name": home},
                    "awayTeam": {"name": away},
                    "status": live_match[4],
                    "score": {"fullTime": {"home": live_match[2], "away": live_match[3]}},
                    "utcDate": "2026-12-10T20:00:00Z",
                }
            )
        else:
            matches.append(
                {
                    "homeTeam": {"name": home},
                    "awayTeam": {"name": away},
                    "status": "SCHEDULED",
                    "score": {"fullTime": {"home": None, "away": None}},
                    "utcDate": "2027-01-21T20:00:00Z",
                }
            )
    return {"matches": matches}


def build_uefa_payload(
    competition: str = "europa_league",
    *,
    finished_extra: dict[tuple[str, str], tuple[int, int]] | None = None,
    live_match: tuple[str, str, int, int, str] | None = None,
) -> list[dict[str, Any]]:
    """Construit une réponse synthétique complète (144 matchs) au format match.uefa.com."""
    comp = competitions.get_competition(competition)
    reverse_uefa = {canonical: uefa_name for uefa_name, canonical in comp.uefa_team_names.items()}
    played_scores = {(h, a): (hg, ag) for h, a, hg, ag in comp.played}
    if finished_extra:
        played_scores.update(finished_extra)

    matches: list[dict[str, Any]] = []
    for idx, (home, away) in enumerate(comp.canonical_fixtures):
        md = idx // 18 + 1
        home_intl = reverse_uefa.get(home, home)
        away_intl = reverse_uefa.get(away, away)
        base_item: dict[str, Any] = {
            "id": str(2050000 + idx),
            "matchday": {"sequenceNumber": str(md), "longName": f"Matchday {md}"},
            "kickOffTime": {"dateTime": "2026-12-10T20:00:00Z"},
            "homeTeam": {"internationalName": home_intl},
            "awayTeam": {"internationalName": away_intl},
        }
        if (home, away) in played_scores:
            hg, ag = played_scores[(home, away)]
            base_item["status"] = "FINISHED"
            base_item["score"] = {"regular": {"home": hg, "away": ag}, "total": {"home": hg, "away": ag}}
        elif live_match and (home, away) == (live_match[0], live_match[1]):
            base_item["status"] = live_match[4]
            base_item["score"] = {"total": {"home": live_match[2], "away": live_match[3]}}
        else:
            base_item["status"] = "UPCOMING"
            base_item["score"] = None
        matches.append(base_item)
    return matches
