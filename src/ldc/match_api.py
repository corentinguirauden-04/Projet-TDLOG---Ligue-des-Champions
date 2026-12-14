"""Synchronisation automatique des résultats UEFA (Ligue des Champions & Europa League).

Supporte deux fournisseurs :
  1. `UEFA.com` (`match.uefa.com`, flux officiel public sans clé API requise) ;
  2. `football-data.org` (optionnel, si `FOOTBALL_DATA_API_TOKEN` est configuré, avec
     bascule automatique vers `UEFA.com` en cas d'indisponibilité ou de restriction d'accès).

Le navigateur ne contacte jamais directement le fournisseur : le serveur met en cache
les résultats (au plus une requête toutes les 5 minutes par compétition), persiste l'état
localement dans `data/<competition>/live_matches.json` et ne considère un match comme joué
qu'une fois son statut final (`FINISHED` / `AWARDED`) confirmé avec un score entier.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path
from threading import Lock
from typing import Any, TypeGuard

from ldc.competitions import (
    COMPETITION_ALIASES,
    COMPETITIONS,
    CompetitionSpec,
    get_competition,
    normalize_competition_id,
)
from ldc.config import (
    CHAMPIONS_LEAGUE_LIVE_MATCHES_FILE,
    DEFAULT_COMPETITION,
    LIVE_MATCH_POLL_SECONDS,
    get_football_data_api_token,
)
from ldc.config import LIVE_MATCHES_FILE as _DEFAULT_LIVE_MATCHES_ALIAS
from ldc.data import check

API_URL = "https://api.football-data.org/v4/competitions/CL/matches?season=2026"
LIVE_MATCHES_FILE = _DEFAULT_LIVE_MATCHES_ALIAS
FINAL_STATUSES = {"FINISHED", "AWARDED"}
LIVE_STATUSES = {"IN_PLAY", "PAUSED", "LIVE", "SUSPENDED", "IN_PROGRESS", "HALF_TIME", "INTERVAL"}

# Variantes de noms rencontrées dans les flux de résultats (LDC + Europa League).
_TEAM_ALIASES: dict[str, tuple[str, ...]] = {
    # Ligue des Champions
    "AEK": ("AEK", "AEK Athens", "AEK Athens FC"),
    "Arsenal": ("Arsenal", "Arsenal FC"),
    "Aston Villa": ("Aston Villa", "Aston Villa FC"),
    "Atletico": (
        "Atletico",
        "Atleti",
        "Atletico Madrid",
        "Atletico de Madrid",
        "Club Atletico de Madrid",
        "Club Atlético de Madrid",
    ),
    "Dortmund": ("Dortmund", "B. Dortmund", "Borussia Dortmund"),
    "Barcelona": ("Barcelona", "FC Barcelona"),
    "Bayern": ("Bayern", "Bayern Munich", "Bayern München", "FC Bayern München"),
    "Bodo/Glimt": ("Bodo/Glimt", "Bodo Glimt", "Bodø/Glimt", "Bodoe Glimt", "FK Bodø/Glimt"),
    "Club Brugge": ("Club Brugge", "Brugge", "Club Brugge KV"),
    "Como": ("Como", "Como 1907"),
    "Fenerbahce": ("Fenerbahce", "Fenerbahçe", "Fenerbahce SK", "Fenerbahçe SK"),
    "Feyenoord": ("Feyenoord", "Feyenoord Rotterdam"),
    "Galatasaray": ("Galatasaray", "Galatasaray SK"),
    "Inter": ("Inter", "Internazionale", "Inter Milan", "FC Internazionale Milano"),
    "LASK": ("LASK", "LASK Linz"),
    "Leipzig": ("Leipzig", "RB Leipzig"),
    "Lens": ("Lens", "RC Lens", "Racing Club de Lens"),
    "Lille": ("Lille", "Lille OSC", "LOSC Lille"),
    "Liverpool": ("Liverpool", "Liverpool FC"),
    "Man City": ("Man City", "Manchester City", "Manchester City FC"),
    "Man United": ("Man United", "Manchester United", "Man Utd", "Manchester United FC"),
    "Napoli": ("Napoli", "SSC Napoli"),
    "PSG": ("PSG", "Paris", "Paris SG", "Paris Saint-Germain", "Paris Saint-Germain FC"),
    "Porto": ("Porto", "FC Porto"),
    "PSV": ("PSV", "PSV Eindhoven"),
    "Real Betis": ("Real Betis", "Betis", "Real Betis Balompie", "Real Betis Balompié"),
    "Real Madrid": ("Real Madrid", "Real Madrid CF"),
    "Roma": ("Roma", "AS Roma"),
    "Slovan Bratislava": ("Slovan Bratislava", "S. Bratislava", "Slovan", "ŠK Slovan Bratislava"),
    "Sabah": ("Sabah", "Sabah FK", "Sabah Baku"),
    "Shakhtar": ("Shakhtar", "Shakhtar Donetsk", "FC Shakhtar Donetsk", "FK Shakhtar Donetsk"),
    "Slavia Praha": ("Slavia Praha", "Slavia Prague", "SK Slavia Praha"),
    "Sporting CP": ("Sporting CP", "Sporting", "Sporting Lisbon", "Sporting Clube de Portugal"),
    "Stuttgart": ("Stuttgart", "VfB Stuttgart"),
    "Viking": ("Viking", "Viking FK"),
    "Villarreal": ("Villarreal", "Villarreal CF"),
    # Europa League
    "AZ Alkmaar": ("AZ Alkmaar", "AZ"),
    "Anderlecht": ("Anderlecht", "RSC Anderlecht"),
    "Ararat-Armenia": ("Ararat-Armenia", "FC Ararat-Armenia"),
    "Benfica": ("Benfica", "SL Benfica"),
    "Beşiktaş": ("Beşiktaş", "Besiktas", "Beşiktaş JK", "Besiktas JK"),
    "Bournemouth": ("Bournemouth", "AFC Bournemouth"),
    "Celje": ("Celje", "NK Celje"),
    "Celta Vigo": ("Celta Vigo", "Celta", "Celta de Vigo", "RC Celta de Vigo"),
    "Celtic": ("Celtic", "Celtic FC"),
    "Crystal Palace": ("Crystal Palace", "Crystal Palace FC"),
    "Dinamo Zagreb": ("Dinamo Zagreb", "GNK Dinamo", "GNK Dinamo Zagreb"),
    "Ferencváros": ("Ferencváros", "Ferencvaros", "Ferencvárosi TC"),
    "H. Beer-Sheva": ("H. Beer-Sheva", "Beer-Sheva", "Hapoel Beer-Sheva", "Hapoel Be'er Sheva"),
    "Hoffenheim": ("Hoffenheim", "TSG Hoffenheim", "TSG 1899 Hoffenheim"),
    "Jagiellonia": ("Jagiellonia", "Jagiellonia Białystok", "Jagiellonia Bialystok"),
    "Juventus": ("Juventus", "Juventus FC"),
    "Lech Poznań": ("Lech Poznań", "Lech Poznan", "Lech", "KKS Lech Poznań"),
    "Leverkusen": ("Leverkusen", "Bayer Leverkusen", "Bayer 04 Leverkusen"),
    "Levski Sofia": ("Levski Sofia", "Levski", "PFC Levski Sofia"),
    "Lillestrøm": ("Lillestrøm", "Lillestrom", "Lillestrøm SK"),
    "Lyon": ("Lyon", "Olympique Lyonnais"),
    "Marseille": ("Marseille", "Olympique de Marseille"),
    "Milan": ("Milan", "AC Milan"),
    "NEC Nijmegen": ("NEC Nijmegen", "N.E.C.", "Nijmegen", "NEC"),
    "OFI Crete": ("OFI Crete", "OFI", "OFI Crete FC"),
    "Olympiacos": ("Olympiacos", "Olympiakos", "Olympiacos FC", "Olympiakos SFP"),
    "Omonia": ("Omonia", "Omonoia", "AC Omonia", "Omonia Nicosia"),
    "Real Sociedad": ("Real Sociedad", "Real Sociedad de Fútbol"),
    "Rennes": ("Rennes", "Stade Rennais", "Stade Rennais FC", "Stade Rennais FC 1901"),
    "Salzburg": ("Salzburg", "RB Salzburg", "FC Red Bull Salzburg"),
    "Sparta Praha": ("Sparta Praha", "Sparta Prague", "AC Sparta Praha"),
    "Sturm Graz": ("Sturm Graz", "SK Sturm Graz"),
    "Sunderland": ("Sunderland", "Sunderland AFC"),
    "Torreense": ("Torreense", "SC União Torreense"),
    "Union SG": ("Union SG", "St Gillis", "Saint-Gilloise", "Royale Union Saint-Gilloise"),
    "Viktoria Plzeň": ("Viktoria Plzeň", "Viktoria Plzen", "Plzen", "FC Viktoria Plzeň"),
}

_TRANSLITERATION = str.maketrans(
    {"ø": "o", "Ø": "O", "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE", "ł": "l", "Ł": "L", "ß": "ss"}
)


def _norm(value: Any) -> str:
    text = str(value).translate(_TRANSLITERATION)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return "".join(c.lower() for c in text if c.isalnum())


def _build_alias_map(comp: CompetitionSpec) -> dict[str, str]:
    """Construit la table normalisée `alias -> nom_canonique` restreinte aux 36 clubs de `comp`."""
    mapping: dict[str, str] = {}
    for team in comp.teams:
        mapping[_norm(team)] = team
        for alias in _TEAM_ALIASES.get(team, ()):
            mapping.setdefault(_norm(alias), team)
        for alias in comp.clubelo_names.get(team, ()):
            mapping.setdefault(_norm(alias), team)
    for uefa_name, canonical in comp.uefa_team_names.items():
        if canonical in comp.teams:
            mapping[_norm(uefa_name)] = canonical
    return mapping


_COMPETITION_ALIAS_MAPS: dict[str, dict[str, str]] = {
    comp_id: _build_alias_map(spec) for comp_id, spec in COMPETITIONS.items()
}

_CACHE_LOCK = Lock()
_CACHES: dict[str, dict[str, Any]] = {}
_CACHE_MONOTONIC: dict[str, float] = {}


def _live_matches_path(comp: CompetitionSpec) -> Path:
    if comp.id == DEFAULT_COMPETITION and LIVE_MATCHES_FILE != CHAMPIONS_LEAGUE_LIVE_MATCHES_FILE:
        return LIVE_MATCHES_FILE
    return comp.live_matches_file


def _football_data_url(comp: CompetitionSpec) -> str:
    if comp.id == DEFAULT_COMPETITION:
        return API_URL
    return f"https://api.football-data.org/v4/competitions/{comp.football_data_code}/matches?season=2026"


def _signature(played: list[tuple[str, str, int, int]], remaining: list[tuple[str, str]]) -> str:
    payload = {
        "played": played,
        "remaining": remaining,
    }
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def static_match_state(competition: str = DEFAULT_COMPETITION) -> dict[str, Any]:
    """Retourne l'état statique initial embarqué pour une compétition donnée."""
    comp = get_competition(competition)
    played = list(comp.played)
    remaining = list(comp.remaining)
    provider = "football-data.org" if get_football_data_api_token() else "UEFA.com"
    return {
        "competition": comp.id,
        "played": played,
        "remaining": remaining,
        "live": [],
        "signature": _signature(played, remaining),
        "configured": True,
        "connected": False,
        "provider": provider,
        "last_checked_at": None,
        "results_updated_at": None,
        "matched_fixtures": 0,
        "total_fixtures": len(comp.canonical_fixtures),
        "error": None,
        "has_external_data": False,
    }


def _read_saved_state(competition: str = DEFAULT_COMPETITION) -> dict[str, Any] | None:
    comp = get_competition(competition)
    path = _live_matches_path(comp)
    if not path.is_file():
        return None
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        played = [(str(x["home"]), str(x["away"]), int(x["hg"]), int(x["ag"])) for x in saved["played"]]
        remaining = [(str(x[0]), str(x[1])) for x in saved["remaining"]]
        live = saved.get("live", [])
        check(
            played=played,
            remaining=remaining,
            teams=comp.teams,
            canonical_fixtures=comp.canonical_fixtures,
        )
        return {
            "competition": comp.id,
            "played": played,
            "remaining": remaining,
            "live": live if isinstance(live, list) else [],
            "signature": _signature(played, remaining),
            "configured": True,
            "connected": False,
            "provider": str(saved.get("provider") or "UEFA.com"),
            "last_checked_at": saved.get("last_checked_at"),
            "results_updated_at": saved.get("results_updated_at"),
            "matched_fixtures": int(saved.get("matched_fixtures", 0)),
            "total_fixtures": len(comp.canonical_fixtures),
            "error": None,
            "has_external_data": True,
        }
    except (OSError, ValueError, KeyError, TypeError, AssertionError, json.JSONDecodeError):
        return None


def _fetch_football_data_payload(comp: CompetitionSpec, token: str | None = None) -> dict[str, Any]:
    api_token = get_football_data_api_token() if token is None else token.strip()
    if not api_token:
        raise RuntimeError("Clé absente : définis la variable d'environnement FOOTBALL_DATA_API_TOKEN.")
    request = urllib.request.Request(
        _football_data_url(comp),
        headers={
            "X-Auth-Token": api_token,
            "Accept": "application/json",
            "User-Agent": "LDC-Monte-Carlo-TDLOG/2.0",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"football-data.org HTTP {exc.code}: {body}") from exc
    except Exception as exc:
        raise RuntimeError(f"football-data.org inaccessible : {exc}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("matches"), list):
        raise ValueError("Réponse football-data.org invalide : liste 'matches' absente.")
    return payload


def _fetch_uefa_payload(comp: CompetitionSpec, timeout: int = 15) -> list[dict[str, Any]]:
    request = urllib.request.Request(
        comp.uefa_matches_url,
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"UEFA.com HTTP {exc.code}: {body}") from exc
    except Exception as exc:
        raise RuntimeError(f"UEFA.com inaccessible : {exc}") from exc
    if not isinstance(payload, list):
        raise ValueError("Réponse UEFA.com invalide : liste de matchs attendue.")
    return payload


def _finalize_match_state(
    comp: CompetitionSpec,
    results: dict[tuple[str, str], tuple[int, int]],
    api_by_pair: dict[tuple[str, str], dict[str, Any]],
    provider: str,
) -> dict[str, Any]:
    canonical_fixtures = comp.canonical_fixtures
    if len(api_by_pair) != len(canonical_fixtures):
        raise ValueError(
            f"Couverture API incomplète ({comp.label_fr}) : {len(api_by_pair)} matchs reconnus "
            f"sur {len(canonical_fixtures)}. Aucune mise à jour appliquée."
        )

    played: list[tuple[str, str, int, int]] = []
    remaining: list[tuple[str, str]] = []
    live: list[dict[str, Any]] = []
    for home, away in canonical_fixtures:
        pair = (home, away)
        if pair in results:
            hg, ag = results[pair]
            played.append((home, away, hg, ag))
        else:
            remaining.append(pair)
            info = api_by_pair.get(pair, {})
            if info.get("status") in LIVE_STATUSES:
                live.append({"home": home, "away": away, **info})

    check(
        played=played,
        remaining=remaining,
        teams=comp.teams,
        canonical_fixtures=canonical_fixtures,
    )
    return {
        "competition": comp.id,
        "played": played,
        "remaining": remaining,
        "live": live,
        "signature": _signature(played, remaining),
        "configured": True,
        "connected": True,
        "provider": provider,
        "last_checked_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "results_updated_at": None,
        "matched_fixtures": len(api_by_pair),
        "total_fixtures": len(canonical_fixtures),
        "error": None,
        "has_external_data": True,
    }


def _resolve_football_data_team(team_info: Any, alias_map: dict[str, str]) -> str | None:
    if not isinstance(team_info, dict):
        return None
    for field in ("name", "shortName", "tla"):
        raw_name = team_info.get(field)
        if raw_name:
            found = alias_map.get(_norm(raw_name))
            if found:
                return found
    return None


def _resolve_uefa_team(team_info: Any, comp: CompetitionSpec, alias_map: dict[str, str]) -> str | None:
    if not isinstance(team_info, dict):
        return None
    intl_name = str(team_info.get("internationalName") or "").strip()
    if intl_name in comp.uefa_team_names:
        return comp.uefa_team_names[intl_name]
    if intl_name in comp.teams:
        return intl_name

    candidates: list[Any] = [intl_name]
    translations = team_info.get("translations")
    if isinstance(translations, dict):
        for key in ("displayName", "displayOfficialName", "shortName"):
            block = translations.get(key)
            if isinstance(block, dict):
                candidates.append(block.get("EN"))

    for candidate in candidates:
        if candidate:
            found = alias_map.get(_norm(candidate))
            if found:
                return found
    return None


def _is_int_score(value: Any) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def build_uefa_match_state(
    raw_matches: list[dict[str, Any]],
    previous: dict[str, Any] | None = None,
    competition: str = DEFAULT_COMPETITION,
) -> dict[str, Any]:
    """Convertit une liste de matchs `match.uefa.com` en état `(played, remaining, live)`."""
    if not isinstance(raw_matches, list):
        raise ValueError("Réponse UEFA.com sans liste de matchs.")

    comp = get_competition(competition)
    alias_map = _COMPETITION_ALIAS_MAPS[comp.id]
    fixture_set = set(comp.canonical_fixtures)
    team_set = set(comp.teams)

    results: dict[tuple[str, str], tuple[int, int]] = {(h, a): (int(hg), int(ag)) for h, a, hg, ag in comp.played}
    if previous:
        for h, a, hg, ag in previous.get("played", []):
            results[(h, a)] = (int(hg), int(ag))

    api_by_pair: dict[tuple[str, str], dict[str, Any]] = {}
    for item in raw_matches:
        if not isinstance(item, dict):
            continue
        home = _resolve_uefa_team(item.get("homeTeam"), comp, alias_map)
        away = _resolve_uefa_team(item.get("awayTeam"), comp, alias_map)
        if home not in team_set or away not in team_set:
            continue
        pair = (home, away)
        if pair not in fixture_set:
            continue

        raw_status = str(item.get("status") or "UPCOMING").upper()
        if raw_status == "IN_PROGRESS":
            status_norm = "LIVE"
        elif raw_status in {"HALF_TIME", "INTERVAL"}:
            status_norm = "PAUSED"
        else:
            status_norm = raw_status

        raw_score = item.get("score")
        score: dict[str, Any] = raw_score if isinstance(raw_score, dict) else {}
        raw_total = score.get("total") if score.get("total") is not None else score.get("regular")
        total_or_reg: dict[str, Any] = raw_total if isinstance(raw_total, dict) else {}
        hg, ag = total_or_reg.get("home"), total_or_reg.get("away")

        if raw_status in FINAL_STATUSES and _is_int_score(hg) and _is_int_score(ag):
            results[pair] = (int(hg), int(ag))

        kickoff = item.get("kickOffTime")
        utc_date = kickoff.get("dateTime") if isinstance(kickoff, dict) else None
        if status_norm in LIVE_STATUSES:
            raw_live = score.get("live")
            live_score: dict[str, Any] = raw_live if isinstance(raw_live, dict) else total_or_reg
            api_by_pair[pair] = {
                "status": status_norm,
                "score_home": live_score.get("home"),
                "score_away": live_score.get("away"),
                "utc_date": utc_date,
            }
        else:
            api_by_pair[pair] = {"status": status_norm, "utc_date": utc_date}

    return _finalize_match_state(comp, results, api_by_pair, provider="UEFA.com")


def build_match_state(
    payload: dict[str, Any] | list[dict[str, Any]],
    previous: dict[str, Any] | None = None,
    competition: str = DEFAULT_COMPETITION,
) -> dict[str, Any]:
    """Convertit une réponse API (`football-data.org` ou `UEFA.com`) en état `PLAYED`/`REMAINING`."""
    if isinstance(payload, list):
        return build_uefa_match_state(payload, previous=previous, competition=competition)

    raw_matches = payload.get("matches")
    if not isinstance(raw_matches, list):
        raise ValueError("Réponse API sans liste de matchs.")

    comp = get_competition(competition)
    alias_map = _COMPETITION_ALIAS_MAPS[comp.id]
    fixture_set = set(comp.canonical_fixtures)
    team_set = set(comp.teams)

    results: dict[tuple[str, str], tuple[int, int]] = {(h, a): (int(hg), int(ag)) for h, a, hg, ag in comp.played}
    if previous:
        for h, a, hg, ag in previous.get("played", []):
            results[(h, a)] = (int(hg), int(ag))

    api_by_pair: dict[tuple[str, str], dict[str, Any]] = {}
    for item in raw_matches:
        if not isinstance(item, dict):
            continue
        home = _resolve_football_data_team(item.get("homeTeam"), alias_map)
        away = _resolve_football_data_team(item.get("awayTeam"), alias_map)
        if home not in team_set or away not in team_set:
            continue
        pair = (home, away)
        if pair not in fixture_set:
            continue

        status = str(item.get("status") or "SCHEDULED").upper()
        score = item.get("score") or {}
        full_time = score.get("fullTime") or {}
        hg, ag = full_time.get("home"), full_time.get("away")
        if status in FINAL_STATUSES and _is_int_score(hg) and _is_int_score(ag):
            results[pair] = (int(hg), int(ag))

        if status in LIVE_STATUSES:
            current = score.get("fullTime") or score.get("halfTime") or {}
            api_by_pair[pair] = {
                "status": status,
                "score_home": current.get("home"),
                "score_away": current.get("away"),
                "utc_date": item.get("utcDate"),
            }
        else:
            api_by_pair[pair] = {"status": status, "utc_date": item.get("utcDate")}

    return _finalize_match_state(comp, results, api_by_pair, provider="football-data.org")


def _save_state(state: dict[str, Any], competition: str = DEFAULT_COMPETITION) -> None:
    comp = get_competition(competition)
    path = _live_matches_path(comp)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "competition": comp.id,
        "provider": state.get("provider"),
        "played": [{"home": h, "away": a, "hg": hg, "ag": ag} for h, a, hg, ag in state["played"]],
        "remaining": state["remaining"],
        "live": state["live"],
        "last_checked_at": state["last_checked_at"],
        "results_updated_at": state["results_updated_at"],
        "matched_fixtures": state["matched_fixtures"],
    }
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def get_match_state(
    force: bool = False,
    competition: str = DEFAULT_COMPETITION,
) -> dict[str, Any]:
    """Retourne l'état courant d'une compétition (cache mémoire 5 min + repli disque)."""
    comp = get_competition(competition)
    comp_id = comp.id
    now = time.monotonic()
    cached = _CACHES.get(comp_id)
    cached_at = _CACHE_MONOTONIC.get(comp_id, 0.0)
    if not force and cached is not None and now - cached_at < LIVE_MATCH_POLL_SECONDS:
        return dict(cached)

    with _CACHE_LOCK:
        now = time.monotonic()
        cached = _CACHES.get(comp_id)
        cached_at = _CACHE_MONOTONIC.get(comp_id, 0.0)
        if not force and cached is not None and now - cached_at < LIVE_MATCH_POLL_SECONDS:
            return dict(cached)

        previous = cached or _read_saved_state(comp_id)
        token = get_football_data_api_token()
        errors: list[str] = []
        state: dict[str, Any] | None = None

        if token:
            try:
                fd_payload = _fetch_football_data_payload(comp, token=token)
                state = build_match_state(fd_payload, previous=previous, competition=comp_id)
            except Exception as exc:
                errors.append(f"football-data.org : {exc}")

        if state is None:
            try:
                uefa_payload = _fetch_uefa_payload(comp)
                state = build_uefa_match_state(uefa_payload, previous=previous, competition=comp_id)
            except Exception as exc:
                errors.append(f"UEFA.com : {exc}")

        if state is not None:
            old_signature = previous.get("signature") if previous else static_match_state(comp_id)["signature"]
            if state["signature"] == old_signature and previous:
                state["results_updated_at"] = previous.get("results_updated_at")
            else:
                state["results_updated_at"] = state["last_checked_at"]
            _save_state(state, competition=comp_id)
        else:
            state = dict(previous or static_match_state(comp_id))
            state.update(
                configured=True,
                connected=False,
                provider="UEFA.com" if not token else "football-data.org / UEFA.com",
                error=" ; ".join(errors) if errors else "Synchronisation impossible.",
            )

        _CACHES[comp_id] = state
        _CACHE_MONOTONIC[comp_id] = time.monotonic()
        return dict(state)


def reset_cache_for_tests() -> None:
    """Réinitialise le cache mémoire de toutes les compétitions (utilisé dans les tests)."""
    with _CACHE_LOCK:
        _CACHES.clear()
        _CACHE_MONOTONIC.clear()


def main(argv: list[str] | None = None) -> int:
    """CLI de synchronisation des matchs (`python -m ldc.match_api`)."""
    parser = argparse.ArgumentParser(
        description="Synchronise les résultats UEFA (Ligue des Champions & Europa League)."
    )
    parser.add_argument(
        "-c",
        "--competition",
        choices=(*COMPETITION_ALIASES.keys(), "all"),
        default="all",
        help="Compétition à synchroniser (`all`, `champions_league`, `europa_league`, alias).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force un appel réseau même si le cache de 5 minutes est encore valide.",
    )
    args = parser.parse_args(argv)

    targets = list(COMPETITIONS.keys()) if args.competition == "all" else [normalize_competition_id(args.competition)]
    exit_code = 0
    for comp_id in targets:
        comp = get_competition(comp_id)
        state = get_match_state(force=args.force, competition=comp_id)
        if state.get("connected"):
            print(
                f"[OK] {comp.label_fr} ({state['provider']}) : "
                f"{len(state['played'])} joués, {len(state['remaining'])} restants, "
                f"{len(state['live'])} en direct."
            )
        else:
            print(
                f"[ERREUR] {comp.label_fr} : {state.get('error')}",
                file=sys.stderr,
            )
            exit_code = 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
