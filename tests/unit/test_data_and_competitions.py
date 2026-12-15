"""Tests unitaires pour `ldc.competitions` et `ldc.data`."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from ldc import competitions, config, data, europa_league_data


class _UefaMockResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _UefaMockResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        return None


@pytest.mark.unit
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, "champions_league"),
        ("", "champions_league"),
        ("champions_league", "champions_league"),
        ("LDC", "champions_league"),
        ("ucl", "champions_league"),
        ("cl", "champions_league"),
        ("europa_league", "europa_league"),
        ("UEL", "europa_league"),
        ("el", "europa_league"),
        ("europa", "europa_league"),
    ],
)
def test_normalize_competition_aliases(raw: str | None, expected: str) -> None:
    """Tous les alias documentés sont normalisés vers l'identifiant canonique."""
    assert competitions.normalize_competition_id(raw) == expected
    assert competitions.get_competition(raw).id == expected


@pytest.mark.unit
def test_normalize_competition_unknown_raises() -> None:
    """Un identifiant de compétition inconnu lève ValueError."""
    with pytest.raises(ValueError, match="Compétition inconnue"):
        competitions.normalize_competition_id("conference_league")


@pytest.mark.unit
def test_competition_specs_invariants() -> None:
    """Chaque compétition expose 36 équipes, 144 affiches uniques et des sorties dédiées."""
    for comp_id in ("champions_league", "europa_league"):
        spec = competitions.get_competition(comp_id)
        assert len(spec.teams) == 36
        assert len(spec.default_elo) == 36
        assert len(spec.french_clubs) == 3
        assert len(spec.canonical_fixtures) == 144
        assert len(set(spec.canonical_fixtures)) == 144
        assert spec.output_dir("clubelo") == spec.output_root / "clubelo"


@pytest.mark.unit
def test_validate_elo_map_rounds_floats_and_rejects_invalid() -> None:
    """Validation Elo : arrondi des flottants valides et rejet des cas limites/erronés."""
    teams = ["ClubA", "ClubB"]
    validated, err = data.validate_elo_map({"ClubA": 1824.6, "ClubB": 500}, expected_teams=teams)
    assert err is None
    assert validated == {"ClubA": 1825, "ClubB": 500}

    for bad_map in (
        {"ClubA": 1800},
        {"ClubA": 1800, "ClubB": 1800, "ClubC": 1800},
        {"ClubA": True, "ClubB": 1800},
        {"ClubA": config.MIN_ELO - 1, "ClubB": 1800},
        {"ClubA": config.MAX_ELO + 1, "ClubB": 1800},
    ):
        bad_val, bad_err = data.validate_elo_map(bad_map, expected_teams=teams)
        assert bad_val is None
        assert bad_err is not None


@pytest.mark.unit
def test_write_and_load_elo_roundtrip_and_errors(tmp_path: Path) -> None:
    """Écriture atomique puis relecture JSON, et gestion des fichiers corrompus."""
    target = tmp_path / "elo.json"
    expected_elo = dict(data.DEFAULT_ELO)
    data.write_elo_json(expected_elo, "2026-12-14", "unit_test", path=target)

    loaded_elo, loaded_date = data.load_elo(path=target)
    assert loaded_elo == expected_elo
    assert loaded_date == "2026-12-14"

    target.write_text('{"date": "2026-12-14"}', encoding="utf-8")
    with pytest.raises(ValueError, match="invalide"):
        data.load_elo(path=target)

    assert data.load_elo(path=tmp_path / "missing.json", default_elo={"X": 1500}) == ({"X": 1500}, None)


@pytest.mark.unit
def test_matchday_dates_and_progress_calculations() -> None:
    """Vérifie le calcul de journée courante selon la date et l'avancement des matchs."""
    md_dates = data.MATCHDAY_DATES
    assert data.matches_per_matchday() == 18
    assert data.total_matchdays() == 8
    assert data.current_matchday() == 4
    assert data.matchday_for_date(date(2026, 9, 1), matchday_dates=md_dates) == 0
    assert data.matchday_for_date(date(2026, 9, 9), matchday_dates=md_dates) == 1
    assert data.matchday_for_date(date(2026, 11, 5), matchday_dates=md_dates) == 4
    assert data.matchday_for_date(date(2027, 2, 1), matchday_dates=md_dates) == 8

    assert data.matchday_for_played(0) == 1
    assert data.matchday_for_played(18) == 2
    assert data.matchday_for_remaining(0, n_played=72) == 5

    prog = data.matchday_progress(n_played=108, n_remaining=36, today=date(2026, 12, 14), matchday_dates=md_dates)
    assert prog["completed"] == 6
    assert prog["total"] == 8
    assert prog["matches_per_day"] == 18
    assert prog["calendar_matchday"] == 6
    assert json.loads(json.dumps(prog))["total"] == 8


@pytest.mark.unit
def test_data_check_rejects_inconsistencies() -> None:
    """`data.check()` rejette un mauvais nombre de matchs ou une équipe inconnue."""
    assert data.check() is True

    bad_remaining = [*data.REMAINING[:-1], (data.REMAINING[-1][0], "Équipe Inconnue")]
    with pytest.raises(AssertionError):
        data.check(played=data.PLAYED, remaining=bad_remaining, teams=data.TEAMS)

    with pytest.raises(AssertionError):
        data.check(played=data.PLAYED[:-1], remaining=data.REMAINING, teams=data.TEAMS)


@pytest.mark.unit
def test_europa_league_fetch_uefa_matches_parses_results(monkeypatch: pytest.MonkeyPatch) -> None:
    """`europa_league_data.fetch_uefa_matches` valide le total de 144 matchs puis les trie."""
    import urllib.request

    short_raw = json.dumps([{"status": "UPCOMING"}]).encode("utf-8")
    monkeypatch.setattr(urllib.request, "urlopen", lambda _req, timeout=15: _UefaMockResponse(short_raw))
    with pytest.raises(ValueError, match="144 attendus"):
        europa_league_data.fetch_uefa_matches()

    uel = competitions.get_competition("europa_league")
    reverse_uefa = {canonical: uefa for uefa, canonical in uel.uefa_team_names.items()}
    played_scores = {(h, a): (hg, ag) for h, a, hg, ag in uel.played}
    full_payload: list[dict[str, object]] = []
    for idx, (home, away) in enumerate(uel.canonical_fixtures):
        md = idx // 18 + 1
        item: dict[str, object] = {
            "matchday": {"sequenceNumber": str(md)},
            "kickOffTime": {"dateTime": f"2026-12-{(idx % 9) + 1:02d}T20:00:00Z"},
            "homeTeam": {"internationalName": reverse_uefa.get(home, home)},
            "awayTeam": {"internationalName": reverse_uefa.get(away, away)},
        }
        if (home, away) in played_scores:
            hg, ag = played_scores[(home, away)]
            item["status"] = "FINISHED"
            item["score"] = {"total": {"home": hg, "away": ag}}
        else:
            item["status"] = "UPCOMING"
            item["score"] = None
        full_payload.append(item)

    full_raw = json.dumps(full_payload).encode("utf-8")
    monkeypatch.setattr(urllib.request, "urlopen", lambda _req, timeout=15: _UefaMockResponse(full_raw))

    played, remaining = europa_league_data.fetch_uefa_matches()
    assert len(played) == 108
    assert len(remaining) == 36
    assert set(played) == set(uel.played)
    assert set(remaining) == set(uel.remaining)
