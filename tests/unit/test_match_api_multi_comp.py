"""Tests unitaires multi-compétitions pour `ldc.match_api` (UEFA.com, football-data.org, cache)."""

from __future__ import annotations

import urllib.error
from dataclasses import replace
from http.client import HTTPMessage
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest

from ldc import competitions, match_api


def _build_fd_payload(
    competition: str,
    *,
    finished_extra: dict[tuple[str, str], tuple[int, int]] | None = None,
    live_match: tuple[str, str, int, int, str] | None = None,
) -> dict[str, Any]:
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


def _build_uefa_payload(
    competition: str,
    *,
    finished_extra: dict[tuple[str, str], tuple[int, int]] | None = None,
    live_match: tuple[str, str, int, int, str] | None = None,
) -> list[dict[str, Any]]:
    comp = competitions.get_competition(competition)
    reverse_uefa = {canonical: uefa for uefa, canonical in comp.uefa_team_names.items()}
    played_scores = {(h, a): (hg, ag) for h, a, hg, ag in comp.played}
    if finished_extra:
        played_scores.update(finished_extra)

    matches: list[dict[str, Any]] = []
    for idx, (home, away) in enumerate(comp.canonical_fixtures):
        item: dict[str, Any] = {
            "id": str(2060000 + idx),
            "kickOffTime": {"dateTime": "2026-12-10T20:00:00Z"},
            "homeTeam": {"internationalName": reverse_uefa.get(home, home)},
            "awayTeam": {"internationalName": reverse_uefa.get(away, away)},
        }
        if (home, away) in played_scores:
            hg, ag = played_scores[(home, away)]
            item["status"] = "FINISHED"
            item["score"] = {"regular": {"home": hg, "away": ag}, "total": {"home": hg, "away": ag}}
        elif live_match and (home, away) == (live_match[0], live_match[1]):
            item["status"] = live_match[4]
            item["score"] = {"total": {"home": live_match[2], "away": live_match[3]}}
        else:
            item["status"] = "UPCOMING"
            item["score"] = None
        matches.append(item)
    return matches


@pytest.mark.unit
def test_build_uefa_and_football_data_states_both_competitions() -> None:
    """Validation du parsing UEFA.com et football-data.org sur LDC et Europa League."""
    for comp_id in ("champions_league", "europa_league"):
        comp = competitions.get_competition(comp_id)
        h_next, a_next = comp.remaining[0]
        h_live, a_live = comp.remaining[1]

        uefa_payload = _build_uefa_payload(
            comp_id,
            finished_extra={(h_next, a_next): (2, 1)},
            live_match=(h_live, a_live, 1, 1, "HALF_TIME"),
        )
        state = match_api.build_uefa_match_state(uefa_payload, competition=comp_id)
        assert state["competition"] == comp_id
        assert len(state["played"]) == len(comp.played) + 1
        assert len(state["remaining"]) == len(comp.remaining) - 1
        assert len(state["live"]) == 1
        assert state["live"][0]["status"] == "PAUSED"
        assert state["live"][0]["score_home"] == 1

        fd_payload = _build_fd_payload(
            comp_id,
            finished_extra={(h_next, a_next): (3, 0)},
            live_match=(h_live, a_live, 2, 0, "IN_PLAY"),
        )
        fd_state = match_api.build_match_state(fd_payload, competition=comp_id)
        assert len(fd_state["played"]) == len(comp.played) + 1
        assert fd_state["live"][0]["status"] == "IN_PLAY"

        with pytest.raises(ValueError, match="Couverture API incomplète"):
            match_api.build_uefa_match_state(uefa_payload[:5], competition=comp_id)


@pytest.mark.unit
def test_get_match_state_ttl_cache_and_provider_fallbacks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolated_runtime_caches: None,
) -> None:
    """TTL cache, fallback football-data -> UEFA.com, puis cache disque et statique."""
    del isolated_runtime_caches
    uel = competitions.get_competition("europa_league")
    isolated_uel = replace(uel, live_matches_file=tmp_path / "uel_live.json")
    monkeypatch.setitem(competitions.COMPETITIONS, "europa_league", isolated_uel)

    # 1. Token présent mais football-data renvoie HTTP 403 -> bascule automatique vers UEFA.com
    monkeypatch.setenv("FOOTBALL_DATA_API_TOKEN", "bad_token")
    calls = {"fd": 0, "uefa": 0}

    def fake_fd(_comp: competitions.CompetitionSpec, token: str = "") -> dict[str, Any]:
        assert token == "bad_token"
        calls["fd"] += 1
        raise urllib.error.HTTPError(
            "https://api.football-data.org",
            403,
            "Forbidden",
            HTTPMessage(),
            BytesIO(b""),
        )

    def fake_uefa(_comp: competitions.CompetitionSpec) -> list[dict[str, Any]]:
        calls["uefa"] += 1
        return _build_uefa_payload("europa_league")

    monkeypatch.setattr(match_api, "_fetch_football_data_payload", fake_fd)
    monkeypatch.setattr(match_api, "_fetch_uefa_payload", fake_uefa)

    state1 = match_api.get_match_state(competition="uel")
    assert state1["connected"] is True
    assert state1["provider"] == "UEFA.com"
    assert state1["has_external_data"] is True
    assert isolated_uel.live_matches_file.is_file()
    assert calls == {"fd": 1, "uefa": 1}

    # 2. Deuxième appel dans la fenêtre TTL -> pas de requête réseau supplémentaire
    state2 = match_api.get_match_state(competition="uel")
    assert state2["connected"] is True
    assert calls == {"fd": 1, "uefa": 1}

    # 3. Panne réseau totale après vidage du cache mémoire -> repli sur live_matches.json sauvegardé
    match_api.reset_cache_for_tests()
    monkeypatch.setattr(match_api, "_fetch_uefa_payload", lambda _comp: (_ for _ in ()).throw(RuntimeError("offline")))
    state_saved = match_api.get_match_state(force=True, competition="uel")
    assert state_saved["connected"] is False
    assert state_saved["has_external_data"] is True
    assert len(state_saved["played"]) == len(uel.played)

    # 4. Cache disque corrompu -> repli propre sur static_match_state
    match_api.reset_cache_for_tests()
    isolated_uel.live_matches_file.write_text("{corrupt json", encoding="utf-8")
    state_static = match_api.get_match_state(force=True, competition="uel")
    assert state_static["connected"] is False
    assert state_static["has_external_data"] is False
    assert len(state_static["played"]) == len(uel.played)


@pytest.mark.unit
def test_match_api_cli_sync_all_and_error_exit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolated_runtime_caches: None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """La CLI `ldc-sync` gère `--competition all`, succès API et code 1 si statique."""
    del isolated_runtime_caches
    monkeypatch.delenv("FOOTBALL_DATA_API_TOKEN", raising=False)

    patched_comps = {
        cid: replace(spec, live_matches_file=tmp_path / f"{cid}_live.json")
        for cid, spec in competitions.COMPETITIONS.items()
    }
    monkeypatch.setattr(competitions, "COMPETITIONS", patched_comps)
    monkeypatch.setattr(
        match_api,
        "_fetch_uefa_payload",
        lambda spec: _build_uefa_payload(spec.id),
    )

    rc_ok = match_api.main(["--competition", "all", "--force"])
    assert rc_ok == 0
    out = capsys.readouterr().out
    assert "Ligue des Champions" in out
    assert "Europa League" in out

    # En mode hors ligne sans cache sauvegardé, retourne 1
    match_api.reset_cache_for_tests()
    for path in (tmp_path / "champions_league_live.json", tmp_path / "europa_league_live.json"):
        path.unlink(missing_ok=True)
    monkeypatch.setattr(match_api, "_fetch_uefa_payload", lambda _spec: (_ for _ in ()).throw(RuntimeError("down")))
    rc_fail = match_api.main(["--competition", "uel", "--force"])
    assert rc_fail == 1


@pytest.mark.unit
def test_fetch_payloads_and_team_resolution_edge_cases(monkeypatch: pytest.MonkeyPatch) -> None:
    """Teste `_fetch_football_data_payload`, `_fetch_uefa_payload` et la résolution d'équipes."""
    import json
    import urllib.request

    class _Resp:
        def __init__(self, body: bytes) -> None:
            self._body = body

        def read(self) -> bytes:
            return self._body

        def __enter__(self) -> _Resp:
            return self

        def __exit__(self, *_a: object) -> None:
            return None

    uel = competitions.get_competition("europa_league")

    monkeypatch.setenv("FOOTBALL_DATA_API_TOKEN", "")
    with pytest.raises(RuntimeError, match="FOOTBALL_DATA_API_TOKEN"):
        match_api._fetch_football_data_payload(uel, token="")

    fd_bytes = json.dumps({"matches": [{"id": 1}]}).encode("utf-8")
    monkeypatch.setattr(urllib.request, "urlopen", lambda _r, timeout=15: _Resp(fd_bytes))
    assert match_api._fetch_football_data_payload(uel, token="ok")["matches"] == [{"id": 1}]

    monkeypatch.setattr(urllib.request, "urlopen", lambda _r, timeout=15: _Resp(b"{}"))
    with pytest.raises(ValueError, match="'matches'"):
        match_api._fetch_football_data_payload(uel, token="ok")

    def raise_http(*_a: object, **_kw: object) -> _Resp:
        raise urllib.error.HTTPError("https://example.com", 429, "Too Many Requests", HTTPMessage(), BytesIO(b"rate"))

    monkeypatch.setattr(urllib.request, "urlopen", raise_http)
    with pytest.raises(RuntimeError, match="HTTP 429"):
        match_api._fetch_football_data_payload(uel, token="ok")
    with pytest.raises(RuntimeError, match="HTTP 429"):
        match_api._fetch_uefa_payload(uel)

    monkeypatch.setattr(urllib.request, "urlopen", lambda _r, timeout=15: _Resp(b'[{"id": 1}]'))
    assert match_api._fetch_uefa_payload(uel) == [{"id": 1}]

    monkeypatch.setattr(urllib.request, "urlopen", lambda _r, timeout=15: _Resp(b"{}"))
    with pytest.raises(ValueError, match="liste de matchs"):
        match_api._fetch_uefa_payload(uel)

    # Résolution via `shortName` / `translations.displayName.EN` et normalisation `IN_PROGRESS`
    alias_map = match_api._COMPETITION_ALIAS_MAPS[uel.id]
    assert match_api._resolve_football_data_team("not-a-dict", alias_map) is None
    assert match_api._resolve_football_data_team({"name": "??", "shortName": "Lyon"}, alias_map) == "Lyon"
    assert match_api._resolve_uefa_team("not-a-dict", uel, alias_map) is None
    assert (
        match_api._resolve_uefa_team(
            {"internationalName": "inconnu", "translations": {"displayName": {"EN": "Lyon"}}},
            uel,
            alias_map,
        )
        == "Lyon"
    )

    h_live, a_live = uel.remaining[0]
    payload = _build_uefa_payload("europa_league", live_match=(h_live, a_live, 0, 1, "IN_PROGRESS"))
    state = match_api.build_uefa_match_state(payload, previous={"played": []}, competition="europa_league")
    assert state["live"][0]["status"] == "LIVE"
