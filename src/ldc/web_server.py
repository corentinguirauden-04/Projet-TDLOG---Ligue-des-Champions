"""Serveur HTTP léger (bibliothèque standard Python) — couche Contrôleur web multi-compétitions.

Routes exposées :
  - GET  /                                        : page principale (`web/index.html`).
  - GET  /styles.css, /app.js                     : ressources statiques du frontend (`web/`).
  - GET  /outputs/<chemin>                        : visuels PNG et CSV générés (protégé contre le path traversal).
  - GET  /api/state?competition=&source=          : état des sources, projections, calendrier, journée et Elo manuel.
  - POST /api/simulate                            : relance la pipeline de simulation (verrouillée par mutex).
  - POST /api/reset-manual                        : remet l'Elo personnalisé aux valeurs par défaut.
"""

from __future__ import annotations

import argparse
import csv
import json
import mimetypes
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from ldc import data as ldc_data
from ldc import match_api, pipeline
from ldc import simulation as ldc_sim
from ldc.competitions import COMPETITIONS, CompetitionSpec, get_competition
from ldc.config import CHAMPIONS_LEAGUE_CUSTOM_ELO_FILE as _DEFAULT_CUSTOM_ELO_FILE
from ldc.config import CHAMPIONS_LEAGUE_OUTPUTS_DIR as _DEFAULT_UCL_OUTPUTS_DIR
from ldc.config import (
    CHART_LANG_DIRS,
    DEFAULT_COMPETITION,
    DEFAULT_N_SIMS,
    LIVE_AUTO_N_SIMS,
    MAX_N_SIMS,
    MIN_N_SIMS,
    SOURCE_LABELS,
    SOURCES,
    WEB_DIR,
)
from ldc.config import OUTPUTS_DIR as _DEFAULT_OUTPUTS_DIR

CHAMPIONS_LEAGUE_OUTPUTS_DIR = _DEFAULT_UCL_OUTPUTS_DIR
OUTPUTS_DIR = _DEFAULT_OUTPUTS_DIR
CUSTOM_ELO_FILE = _DEFAULT_CUSTOM_ELO_FILE

# Sérialise les recalculs pour éviter les accès concurrents sur elo.json et outputs/.
_SIM_LOCK = threading.Lock()
_AUTO_SIMULATED_SIGNATURES: dict[tuple[str, str], str] = {}
_AUTO_SIMULATION_ERRORS: dict[tuple[str, str], str] = {}
_STATIC_ASSETS = {"/styles.css": "styles.css", "/app.js": "app.js"}


def _comp_output_root(comp: CompetitionSpec) -> Path:
    if OUTPUTS_DIR != _DEFAULT_OUTPUTS_DIR:
        return OUTPUTS_DIR / comp.id
    if comp.id == DEFAULT_COMPETITION and CHAMPIONS_LEAGUE_OUTPUTS_DIR != _DEFAULT_UCL_OUTPUTS_DIR:
        return CHAMPIONS_LEAGUE_OUTPUTS_DIR
    return comp.output_root


def _comp_custom_elo_file(comp: CompetitionSpec) -> Path:
    if OUTPUTS_DIR != _DEFAULT_OUTPUTS_DIR:
        return OUTPUTS_DIR / comp.id / "manual" / "custom_elo.json"
    if comp.id == DEFAULT_COMPETITION and CUSTOM_ELO_FILE != _DEFAULT_CUSTOM_ELO_FILE:
        return CUSTOM_ELO_FILE
    return comp.custom_elo_file


def reset_state_for_tests() -> None:
    """Réinitialise le suivi mémoire des auto-simulations (utilisé dans les tests)."""
    _AUTO_SIMULATED_SIGNATURES.clear()
    _AUTO_SIMULATION_ERRORS.clear()


def _competitions_metadata() -> list[dict[str, Any]]:
    """Retourne les métadonnées des compétitions supportées pour le sélecteur web."""
    return [
        {
            "id": spec.id,
            "badge": spec.short_badge,
            "label_fr": spec.label_fr,
            "label_en": spec.label_en,
            "theme_id": spec.theme_id,
            "french_clubs": list(spec.french_clubs),
        }
        for spec in COMPETITIONS.values()
    ]


def _source_status(competition: str = DEFAULT_COMPETITION) -> list[dict[str, Any]]:
    """Indique pour chaque source si ses projections (FR et ENG) sont déjà générées."""
    comp = get_competition(competition)
    out_root = _comp_output_root(comp)
    return [
        {
            "id": src,
            "label": SOURCE_LABELS[src],
            "available": (out_root / src / "probabilites_equipes.csv").is_file(),
            "fr_available": (out_root / src / CHART_LANG_DIRS["fr"] / "classement_global.png").is_file(),
            "en_available": (out_root / src / CHART_LANG_DIRS["en"] / "classement_global.png").is_file(),
            "folder": f"{comp.id}/{src}",
        }
        for src in SOURCES
    ]


def _get_manual_elo(competition: str = DEFAULT_COMPETITION) -> dict[str, int]:
    """Retourne l'Elo personnalisé courant (ou `default_elo` de la compétition par défaut)."""
    comp = get_competition(competition)
    custom_file = _comp_custom_elo_file(comp)
    if custom_file.is_file():
        try:
            raw = json.loads(custom_file.read_text(encoding="utf-8"))
            cleaned, err = ldc_data.validate_elo_map(raw, expected_teams=comp.default_elo)
            if not err and cleaned is not None:
                return cleaned
        except Exception:
            pass
    return dict(comp.default_elo)


def _schedule_payload(
    source: str,
    played_src: list[tuple[str, str, int, int]] | None = None,
    remaining_src: list[tuple[str, str]] | None = None,
    live_src: list[dict[str, Any]] | None = None,
    competition: str = DEFAULT_COMPETITION,
) -> dict[str, Any]:
    """Construit le calendrier (matchs joués + restants enrichis), y compris en cours de journée."""
    comp = get_competition(competition)
    n_teams = len(comp.teams)
    p = list(comp.played) if played_src is None else played_src
    r = list(comp.remaining) if remaining_src is None else remaining_src
    played = [
        {
            "matchday": ldc_data.matchday_for_played(idx, n_teams=n_teams),
            "home": h,
            "away": a,
            "hg": int(hg),
            "ag": int(ag),
            "winner": "home" if int(hg) > int(ag) else ("away" if int(ag) > int(hg) else "draw"),
        }
        for idx, (h, a, hg, ag) in enumerate(p)
    ]

    matches_json = _comp_output_root(comp) / source / "matchs_restants.json"
    remaining: list[dict[str, Any]] | None = None
    if matches_json.is_file():
        try:
            raw = json.loads(matches_json.read_text(encoding="utf-8"))
            if (
                isinstance(raw, list)
                and len(raw) == len(r)
                and all((item.get("home"), item.get("away")) == pair for item, pair in zip(raw, r, strict=True))
            ):
                remaining = raw
        except Exception:
            remaining = None

    if remaining is None:
        remaining = [
            {
                "matchday": ldc_data.matchday_for_remaining(idx, n_played=len(p), n_teams=n_teams),
                "home": h,
                "away": a,
            }
            for idx, (h, a) in enumerate(r)
        ]

    live_by_pair = {(item.get("home"), item.get("away")): item for item in (live_src or [])}
    for item in remaining:
        live_item = live_by_pair.get((item.get("home"), item.get("away")))
        if live_item:
            item.update(
                {
                    "status": live_item.get("status"),
                    "score_home": live_item.get("score_home"),
                    "score_away": live_item.get("score_away"),
                    "utc_date": live_item.get("utc_date"),
                }
            )

    return {"played": played, "remaining": remaining}


def _read_source_results(
    source: str,
    played_src: list[tuple[str, str, int, int]] | None = None,
    competition: str = DEFAULT_COMPETITION,
) -> list[dict[str, Any]]:
    """Lit les probabilités CSV d'une source et les enrichit avec le classement réel."""
    comp = get_competition(competition)
    csv_path = _comp_output_root(comp) / source / "probabilites_equipes.csv"
    if not csv_path.is_file():
        return []

    active_played = list(comp.played) if played_src is None else played_src
    n_teams = len(comp.teams)
    current_by_team = {row["team"]: row for row in ldc_sim.current_table(played=active_played, teams=comp.teams)}
    default_played_count = ldc_data.current_matchday(active_played, n_teams=n_teams)
    rows: list[dict[str, Any]] = []

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        for raw in csv.DictReader(f, delimiter=";"):
            team = raw["equipe"]
            rank_probs = [float(raw[f"probabilite_place_{p}"]) for p in range(1, n_teams + 1)]
            cur = current_by_team.get(team, {"rank": 0, "played": 0, "pts": 0, "gd": 0, "gf": 0, "ga": 0})
            rows.append(
                {
                    "team": team,
                    "slug": pipeline.safe_filename(team),
                    "top1": rank_probs[0],
                    "top8": float(raw["probabilite_top8"]),
                    "top16": float(sum(rank_probs[:16])),
                    "top24": float(raw["probabilite_top24"]),
                    "top32": float(sum(rank_probs[:32])),
                    "playoff": float(raw["probabilite_barrages_9_24"]),
                    "out": float(raw["probabilite_elimination_25_36"]),
                    "exp_pts": float(raw["points_finaux_moyens"]),
                    "most_likely_rank": int(max(range(n_teams), key=lambda i: rank_probs[i]) + 1),
                    "rank_probs": rank_probs,
                    "cur_rank": int(cur["rank"]),
                    "cur_played": int(cur.get("played", default_played_count)),
                    "cur_pts": int(cur["pts"]),
                    "cur_gd": int(cur["gd"]),
                    "cur_gf": int(cur["gf"]),
                    "cur_ga": int(cur["ga"]),
                }
            )

    rows.sort(key=lambda r: (-r["exp_pts"], -r["top8"], -r["top24"]))
    return rows


def resolve_safe_output_path(relative_url_path: str) -> Path | None:
    """Résout un chemin dans `outputs/` tout en bloquant toute tentative de path traversal."""
    root = OUTPUTS_DIR.resolve()
    target = (OUTPUTS_DIR / unquote(relative_url_path)).resolve()
    if root not in target.parents and target != root:
        return None
    return target


class LdcRequestHandler(BaseHTTPRequestHandler):
    """Gestionnaire HTTP : fichiers statiques + routes API JSON multi-compétitions."""

    def log_message(self, format: str, *args: object) -> None:
        print(f"[HTTP] {self.address_string()} - {format % args}")

    def _send_json(self, payload: dict[str, Any], status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path) -> None:
        if not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Fichier introuvable")
            return
        content_type, _ = mimetypes.guess_type(str(path))
        data = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/":
            self._send_file(WEB_DIR / "index.html")
            return

        if path in _STATIC_ASSETS:
            self._send_file(WEB_DIR / _STATIC_ASSETS[path])
            return

        if path.startswith("/outputs/"):
            target = resolve_safe_output_path(path[len("/outputs/") :])
            if target is None:
                self.send_error(HTTPStatus.FORBIDDEN, "Accès refusé")
                return
            self._send_file(target)
            return

        if path == "/api/state":
            params = parse_qs(parsed.query)
            raw_comp = params.get("competition", [DEFAULT_COMPETITION])[0]
            try:
                comp = get_competition(raw_comp)
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            match_state = match_api.get_match_state(competition=comp.id)
            played_src = match_state["played"]
            remaining_src = match_state["remaining"]
            live_src = match_state.get("live", [])

            sources = _source_status(competition=comp.id)
            available_ids = [s["id"] for s in sources if s["available"]]
            requested = params.get("source", [None])[0]
            active = requested if requested in SOURCES else (available_ids[0] if available_ids else "clubelo")

            sim_key = (comp.id, active)
            signature = match_state["signature"]
            static_signature = match_api.static_match_state(comp.id)["signature"]
            auto_updated = False
            if signature == static_signature:
                _AUTO_SIMULATED_SIGNATURES.setdefault(sim_key, signature)
            elif match_state.get("has_external_data") and sim_key not in _AUTO_SIMULATED_SIGNATURES:
                # Si les projections sur disque correspondent déjà exactement aux matchs restants
                # synchronisés (démarrage à froid avec outputs à jour), évite un recalcul bloquant.
                existing_matches = _comp_output_root(comp) / active / "matchs_restants.json"
                if existing_matches.is_file():
                    try:
                        raw_existing = json.loads(existing_matches.read_text(encoding="utf-8"))
                        if (
                            isinstance(raw_existing, list)
                            and len(raw_existing) == len(remaining_src)
                            and all(
                                (item.get("home"), item.get("away")) == tuple(pair)
                                for item, pair in zip(raw_existing, remaining_src, strict=True)
                            )
                        ):
                            _AUTO_SIMULATED_SIGNATURES[sim_key] = signature
                    except Exception:
                        pass

            if (
                match_state.get("has_external_data")
                and _AUTO_SIMULATED_SIGNATURES.get(sim_key) != signature
                and _SIM_LOCK.acquire(blocking=False)
            ):
                try:
                    auto_n_sims = LIVE_AUTO_N_SIMS
                    custom_file = _comp_custom_elo_file(comp)
                    manual_file = custom_file if active == "manual" and custom_file.is_file() else None
                    code = pipeline.run_pipeline(
                        source=active,
                        n_sims=auto_n_sims,
                        no_refresh=True,
                        elo_file=manual_file,
                        played=played_src,
                        remaining=remaining_src,
                        competition=comp.id,
                        refresh_matches=False,
                    )
                    _AUTO_SIMULATED_SIGNATURES[sim_key] = signature
                    if code == 0:
                        auto_updated = True
                        _AUTO_SIMULATION_ERRORS.pop(sim_key, None)
                    else:
                        _AUTO_SIMULATION_ERRORS[sim_key] = (
                            f"Les résultats sont à jour, mais le recalcul de la source "
                            f"{SOURCE_LABELS[active]} a échoué. Vérifie sa clé API Elo."
                        )
                    sources = _source_status(competition=comp.id)
                    available_ids = [item["id"] for item in sources if item["available"]]
                finally:
                    _SIM_LOCK.release()

            projection_error = _AUTO_SIMULATION_ERRORS.get(sim_key)
            teams = (
                _read_source_results(active, played_src=played_src, competition=comp.id)
                if active in available_ids
                else []
            )
            schedule = _schedule_payload(
                active,
                played_src=played_src,
                remaining_src=remaining_src,
                live_src=live_src,
                competition=comp.id,
            )
            progress = ldc_data.matchday_progress(
                n_played=len(played_src),
                n_remaining=len(remaining_src),
                matchday_dates=comp.matchday_dates,
                n_teams=len(comp.teams),
            )
            csv_path = _comp_output_root(comp) / active / "probabilites_equipes.csv"
            projection_version = csv_path.stat().st_mtime_ns if csv_path.is_file() else 0

            self._send_json(
                {
                    "competitions": _competitions_metadata(),
                    "active_competition": comp.id,
                    "competition_label": comp.label_fr,
                    "competition_badge": comp.short_badge,
                    "french_clubs": list(comp.french_clubs),
                    "sources": sources,
                    "active_source": active,
                    "output_folder": f"{comp.id}/{active}",
                    "available": active in available_ids,
                    # La journée affichée est déterminée par les dates UEFA,
                    # indépendamment du nombre de résultats déjà synchronisés.
                    "matchday": progress["completed"],
                    "matchday_in_progress": progress["in_progress"],
                    "calendar_matchday": progress["calendar_matchday"],
                    "next_matchday": progress["next_matchday"],
                    "calendar_date": progress["date"],
                    "played_in_current_md": progress["played_in_current"],
                    "matches_per_day": progress["matches_per_day"],
                    "matchday_label": progress["label"],
                    "total_matchdays": progress["total"],
                    "teams": teams,
                    "played": schedule["played"],
                    "remaining": schedule["remaining"],
                    "default_elo": dict(comp.default_elo),
                    "manual_elo": _get_manual_elo(competition=comp.id),
                    "projection_version": projection_version,
                    "live_sync": {
                        "configured": match_state.get("configured", False),
                        "connected": match_state.get("connected", False),
                        "provider": match_state.get("provider"),
                        "last_checked_at": match_state.get("last_checked_at"),
                        "results_updated_at": match_state.get("results_updated_at"),
                        "matched_fixtures": match_state.get("matched_fixtures", 0),
                        "total_fixtures": match_state.get("total_fixtures", 0),
                        "live_matches": len(match_state.get("live", [])),
                        "error": match_state.get("error"),
                        "poll_seconds": (
                            match_api.LIVE_MATCH_POLL_SECONDS if hasattr(match_api, "LIVE_MATCH_POLL_SECONDS") else 300
                        ),
                        "auto_updated": auto_updated,
                        "auto_n_sims": LIVE_AUTO_N_SIMS,
                        "projection_error": projection_error,
                    },
                }
            )
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Route inconnue")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path not in ("/api/simulate", "/api/reset-manual"):
            self.send_error(HTTPStatus.NOT_FOUND, "Route inconnue")
            return

        length = int(self.headers.get("Content-Length", "0"))
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8")) if length > 0 else {}
        except Exception:
            self._send_json({"ok": False, "error": "Requête invalide."}, status=HTTPStatus.BAD_REQUEST)
            return

        if not isinstance(payload, dict):
            self._send_json({"ok": False, "error": "Requête invalide."}, status=HTTPStatus.BAD_REQUEST)
            return

        try:
            comp = get_competition(payload.get("competition", DEFAULT_COMPETITION))
        except ValueError as exc:
            self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return

        custom_file = _comp_custom_elo_file(comp)
        if parsed.path == "/api/reset-manual":
            if custom_file.is_file():
                custom_file.unlink()
            default_map = dict(comp.default_elo)
            self._send_json(
                {
                    "ok": True,
                    "competition": comp.id,
                    "manual_elo": default_map,
                    "default_elo": default_map,
                }
            )
            return

        source = payload.get("source", "clubelo")
        try:
            n_sims = int(payload.get("n_sims", DEFAULT_N_SIMS))
        except (TypeError, ValueError):
            self._send_json({"ok": False, "error": "Nombre de simulations invalide."}, status=HTTPStatus.BAD_REQUEST)
            return

        if source not in SOURCES:
            self._send_json({"ok": False, "error": f"Modèle inconnu : {source}"}, status=HTTPStatus.BAD_REQUEST)
            return
        if not MIN_N_SIMS <= n_sims <= MAX_N_SIMS:
            self._send_json(
                {"ok": False, "error": f"Choisis entre {MIN_N_SIMS} et {MAX_N_SIMS:,} simulations.".replace(",", " ")},
                status=HTTPStatus.BAD_REQUEST,
            )
            return

        elo_file: Path | None = None
        if source == "manual":
            custom_elo = payload.get("custom_elo")
            if custom_elo is not None:
                cleaned, err = ldc_data.validate_elo_map(custom_elo, expected_teams=comp.default_elo)
                if err or cleaned is None:
                    self._send_json({"ok": False, "error": err}, status=HTTPStatus.BAD_REQUEST)
                    return
                custom_file.parent.mkdir(parents=True, exist_ok=True)
                custom_file.write_text(json.dumps(cleaned, indent=2, ensure_ascii=False), encoding="utf-8")
            if custom_file.is_file():
                elo_file = custom_file

        match_state = match_api.get_match_state(competition=comp.id)
        played_src = match_state["played"]
        remaining_src = match_state["remaining"]

        with _SIM_LOCK:
            code = pipeline.run_pipeline(
                source=source,
                n_sims=n_sims,
                elo_file=elo_file,
                played=played_src,
                remaining=remaining_src,
                competition=comp.id,
                refresh_matches=False,
            )
            sim_key = (comp.id, source)
            if code == 0:
                _AUTO_SIMULATED_SIGNATURES[sim_key] = match_state["signature"]
                _AUTO_SIMULATION_ERRORS.pop(sim_key, None)

        if code != 0:
            self._send_json(
                {"ok": False, "error": "Impossible d'actualiser ce modèle pour le moment."},
                status=HTTPStatus.BAD_GATEWAY,
            )
            return

        self._send_json(
            {
                "ok": True,
                "competition": comp.id,
                "source": source,
                "output_folder": f"{comp.id}/{source}",
                "n_sims": n_sims,
                "sources": _source_status(competition=comp.id),
                "teams": _read_source_results(source, played_src=played_src, competition=comp.id),
                "remaining": _schedule_payload(
                    source,
                    played_src=played_src,
                    remaining_src=remaining_src,
                    live_src=match_state.get("live", []),
                    competition=comp.id,
                )["remaining"],
                "manual_elo": _get_manual_elo(competition=comp.id),
            }
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lance l'interface web LDC & Europa League.")
    parser.add_argument("--host", default="127.0.0.1", help="Adresse d'écoute (défaut : 127.0.0.1).")
    parser.add_argument("--port", type=int, default=8000, help="Port HTTP (défaut : 8000).")
    args = parser.parse_args(argv)

    server = ThreadingHTTPServer((args.host, args.port), LdcRequestHandler)
    url = f"http://{args.host}:{args.port}"
    print(f"Interface Observatoire UEFA disponible sur {url}")
    print("Appuie sur Ctrl+C pour arrêter.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt du serveur.")
    finally:
        server.server_close()
    return 0
