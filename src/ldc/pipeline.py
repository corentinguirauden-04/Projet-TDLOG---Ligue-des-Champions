"""Orchestration de la pipeline complète (Elo -> validation -> simulation -> visuels & CSV).

Remplace les anciens scripts dupliqués `main.py` / `generate_outputs.py` en une
couche applicative unique, sans aucun recours à `importlib.reload`, et supporte
désormais plusieurs compétitions (`champions_league`, `europa_league`).
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from ldc import data as ldc_data
from ldc import elo as ldc_elo
from ldc import match_api
from ldc import simulation as sim_engine
from ldc import visualization as viz
from ldc.competitions import COMPETITION_ALIASES, DEFAULT_COMPETITION, get_competition
from ldc.config import CHART_LANG_DIRS, DEFAULT_N_SIMS, DEFAULT_SEED, SOURCES

_FILENAME_TRANSLITERATION = str.maketrans(
    {
        "ø": "o",
        "Ø": "O",
        "æ": "ae",
        "Æ": "AE",
        "œ": "oe",
        "Œ": "OE",
        "ł": "l",
        "Ł": "L",
        "ß": "ss",
    }
)


def safe_filename(team: str) -> str:
    """Transforme un nom d'équipe en slug ASCII portable Windows/Linux."""
    name = team.translate(_FILENAME_TRANSLITERATION)
    name = unicodedata.normalize("NFKD", name)
    name = "".join(ch for ch in name if not unicodedata.combining(ch))
    name = name.lower().replace("/", "-")
    name = re.sub(r"[^a-z0-9_-]+", "_", name)
    return name.strip("_") or "equipe"


def write_probabilities_csv(
    sim: dict[str, Any],
    rank_dist: npt.NDArray[np.float64],
    qualifications: dict[str, dict[str, float]],
    path: Path,
) -> None:
    """Écrit le CSV des indicateurs de qualification et de probabilité de chacune des 36 places."""
    n_teams = len(sim["teams"])
    fieldnames = [
        "equipe",
        "probabilite_top8",
        "probabilite_top24",
        "probabilite_barrages_9_24",
        "probabilite_elimination_25_36",
        "points_finaux_moyens",
    ] + [f"probabilite_place_{place}" for place in range(1, n_teams + 1)]

    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=";")
        writer.writeheader()
        for team_index, team in enumerate(sim["teams"]):
            q = qualifications[team]
            row: dict[str, Any] = {
                "equipe": team,
                "probabilite_top8": q["top8"],
                "probabilite_top24": q["top24"],
                "probabilite_barrages_9_24": q["playoff"],
                "probabilite_elimination_25_36": q["out"],
                "points_finaux_moyens": q["exp_pts"],
            }
            for place, probability in enumerate(rank_dist[team_index], start=1):
                row[f"probabilite_place_{place}"] = probability
            writer.writerow(row)


def write_remaining_matches_json(
    sim: dict[str, Any],
    importance: dict[str, list[dict[str, Any]]],
    path: Path,
) -> None:
    """Exporte pour chaque match restant ses probabilités (1 / N / 2) et son importance pour les 2 clubs."""
    n_teams = len(sim["teams"])
    n_played = int(sim.get("n_played", len(ldc_data.PLAYED)))
    outcomes = sim["match_outcomes"]

    # Indexe rapidement l'importance de chaque match par (équipe, home, away).
    imp_lookup: dict[tuple[str, str, str], dict[str, Any]] = {
        (team, entry["home"], entry["away"]): entry for team, entries in importance.items() for entry in entries
    }

    rows: list[dict[str, Any]] = []
    for m_idx, (home, away) in enumerate(sim["remaining"]):
        col = outcomes[:, m_idx]
        p_home = float((col == 2).mean())
        p_draw = float((col == 1).mean())
        p_away = float((col == 0).mean())

        h_imp = imp_lookup.get((home, home, away), {})
        a_imp = imp_lookup.get((away, home, away), {})
        rows.append(
            {
                "matchday": ldc_data.matchday_for_remaining(m_idx, n_played=n_played, n_teams=n_teams),
                "home": home,
                "away": away,
                "p_home": round(p_home, 4),
                "p_draw": round(p_draw, 4),
                "p_away": round(p_away, 4),
                "home_imp": round(float(h_imp.get("importance", 0.0)), 2),
                "home_best_rank": round(float(h_imp.get("best_rank", 0.0)), 1),
                "home_worst_rank": round(float(h_imp.get("worst_rank", 0.0)), 1),
                "away_imp": round(float(a_imp.get("importance", 0.0)), 2),
                "away_best_rank": round(float(a_imp.get("best_rank", 0.0)), 1),
                "away_worst_rank": round(float(a_imp.get("worst_rank", 0.0)), 1),
            }
        )

    temp_path = path.with_suffix(".json.tmp")
    temp_path.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    temp_path.replace(path)


def _prepare_elo_source(
    source: str,
    date: str | None = None,
    no_refresh: bool = False,
    elo_file: Path | None = None,
    competition: str = DEFAULT_COMPETITION,
) -> int:
    """Prépare le fichier `elo.json` de la compétition selon la source (`clubelo`, `beyondelo` ou `manual`)."""
    comp = get_competition(competition)
    target_elo_file = comp.elo_file

    if source == "manual":
        if elo_file is not None:
            raw = json.loads(elo_file.read_text(encoding="utf-8"))
            raw_map = raw["elo"] if isinstance(raw, dict) and "elo" in raw else raw
            manual_elo, err = ldc_data.validate_elo_map(raw_map, expected_teams=comp.default_elo)
            if err or manual_elo is None:
                print(f"Erreur : {err}", file=sys.stderr)
                return 1
        else:
            manual_elo = dict(comp.default_elo)

        ldc_data.write_elo_json(
            manual_elo,
            date=date or dt.date.today().isoformat(),
            source="manual",
            path=target_elo_file,
        )
        return 0

    if no_refresh and target_elo_file.is_file():
        try:
            current = json.loads(target_elo_file.read_text(encoding="utf-8"))
            cleaned, err = ldc_data.validate_elo_map(current.get("elo"), expected_teams=comp.default_elo)
            if current.get("source") == source and not err and cleaned is not None:
                return 0
        except Exception:
            pass

    return ldc_elo.fetch_and_save_elo(
        source=source,
        date=date,
        no_download=(no_refresh and source == "clubelo"),
        club_names=comp.clubelo_names,
        default_elo=comp.default_elo,
        elo_file=target_elo_file,
    )


def _render_charts_for_language(
    lang: str,
    target_dir: Path,
    sim: dict[str, Any],
    current_table: list[dict[str, Any]],
    rank_dist: npt.NDArray[np.float64],
    qualifications: dict[str, dict[str, float]],
    importance: dict[str, list[dict[str, Any]]],
    pts_by_rank: npt.NDArray[np.int32],
    n_sims: int,
    theme: viz.ChartTheme | str | None = None,
) -> tuple[Path, Path, Path, Path]:
    """Génère l'ensemble des graphiques PNG pour une langue donnée (`fr` ou `en`)."""
    team_output_dir = target_dir / "equipes"
    ranking_output_dir = target_dir / "classements"
    team_output_dir.mkdir(parents=True, exist_ok=True)
    ranking_output_dir.mkdir(parents=True, exist_ok=True)

    teams = sim["teams"]
    n_teams = len(teams)
    for index, team in enumerate(teams, start=1):
        team_dir_name = safe_filename(team)
        per_team_dir = team_output_dir / team_dir_name
        per_team_dir.mkdir(parents=True, exist_ok=True)
        viz.team_card(
            team,
            sim,
            current_table,
            per_team_dir / "classement.png",
            n_sims=n_sims,
            rank_dist=rank_dist,
            qualifications=qualifications,
            lang=lang,
            theme=theme,
        )
        viz.team_points_card(
            team,
            sim,
            current_table,
            per_team_dir / "points.png",
            n_sims=n_sims,
            qualifications=qualifications,
            lang=lang,
            theme=theme,
        )
        viz.team_points_thresholds_card(
            team,
            sim,
            current_table,
            per_team_dir / "seuils_points.png",
            n_sims=n_sims,
            qualifications=qualifications,
            lang=lang,
            theme=theme,
        )
        viz.team_important_matches_card(
            team,
            sim,
            current_table,
            per_team_dir / "matchs_cles.png",
            n_sims=n_sims,
            importance=importance,
            metric="rank",
            lang=lang,
            theme=theme,
        )
        viz.team_important_matches_card(
            team,
            sim,
            current_table,
            per_team_dir / "matchs_cles_top8.png",
            n_sims=n_sims,
            importance=importance,
            metric="top8",
            lang=lang,
            theme=theme,
        )
        viz.team_important_matches_card(
            team,
            sim,
            current_table,
            per_team_dir / "matchs_cles_top24.png",
            n_sims=n_sims,
            importance=importance,
            metric="top24",
            lang=lang,
            theme=theme,
        )
        print(f"[{lang.upper()} {index:02d}/{n_teams}] Graphiques créés : {team_dir_name}/")

    for position in range(1, n_teams + 1):
        viz.position_points_card(
            position,
            sim,
            ranking_output_dir / f"{position}.png",
            n_sims=n_sims,
            pts_by_rank=pts_by_rank,
            lang=lang,
            theme=theme,
        )
    print(f"[{lang.upper()}] Graphiques par position créés : {ranking_output_dir} (1.png à {n_teams}.png)")

    overview_path = target_dir / "classement_global.png"
    viz.overview(sim, current_table, overview_path, qualifications=qualifications, lang=lang, theme=theme)

    thresholds_path = target_dir / "seuils_points_top_8_16_24.png"
    viz.points_thresholds_card(sim, thresholds_path, n_sims=n_sims, pts_by_rank=pts_by_rank, lang=lang, theme=theme)
    return team_output_dir, ranking_output_dir, overview_path, thresholds_path


def run_pipeline(
    source: str = "clubelo",
    n_sims: int = DEFAULT_N_SIMS,
    date: str | None = None,
    no_refresh: bool = False,
    elo_file: Path | None = None,
    seed: int = DEFAULT_SEED,
    played: list[tuple[str, str, int, int]] | None = None,
    remaining: list[tuple[str, str]] | None = None,
    languages: tuple[str, ...] = viz.SUPPORTED_LANGUAGES,
    competition: str = DEFAULT_COMPETITION,
    refresh_matches: bool | None = None,
) -> int:
    """Exécute toute la chaîne : Elo -> vérification -> simulation -> graphiques & CSV."""
    comp = get_competition(competition)
    theme = viz.get_theme(comp.theme_id)

    should_sync_matches = refresh_matches if refresh_matches is not None else (not no_refresh)
    if played is None and remaining is None and should_sync_matches:
        match_state = match_api.get_match_state(
            force=bool(refresh_matches),
            competition=comp.id,
        )
        if match_state.get("has_external_data"):
            active_played = list(match_state["played"])
            active_remaining = list(match_state["remaining"])
            print(
                f"Calendrier {comp.label_fr} synchronisé ({match_state.get('provider')}) : "
                f"{len(active_played)} joués, {len(active_remaining)} restants."
            )
        else:
            if match_state.get("error"):
                print(
                    f"Avertissement : synchronisation {comp.label_fr} impossible ({match_state['error']}). "
                    "Utilisation des résultats locaux.",
                    file=sys.stderr,
                )
            active_played = list(comp.played)
            active_remaining = list(comp.remaining)
    else:
        active_played = list(comp.played if played is None else played)
        active_remaining = list(comp.remaining if remaining is None else remaining)

    if n_sims <= 0:
        print("Erreur : le nombre de simulations doit être strictement positif.", file=sys.stderr)
        return 2

    resolved_languages = tuple(dict.fromkeys(viz._normalize_lang(lang) for lang in languages))
    if not resolved_languages:
        print("Erreur : au moins une langue de graphique doit être spécifiée.", file=sys.stderr)
        return 2

    status = _prepare_elo_source(
        source,
        date=date,
        no_refresh=no_refresh,
        elo_file=elo_file,
        competition=comp.id,
    )
    if status != 0:
        return status

    ldc_data.check(
        played=active_played,
        remaining=active_remaining,
        teams=comp.teams,
        canonical_fixtures=comp.canonical_fixtures,
    )
    elo_map, elo_date = ldc_data.load_elo(path=comp.elo_file, default_elo=comp.default_elo)

    output_dir = comp.output_dir(source)
    output_dir.mkdir(parents=True, exist_ok=True)

    print(
        f"Lancement de {n_sims:,} simulations ({comp.label_fr} · {source}) pour {len(comp.teams)} équipes...".replace(
            ",", " "
        )
    )
    sim = sim_engine.simulate(
        n_sims=n_sims,
        seed=seed,
        elo=elo_map,
        elo_date=elo_date,
        played=active_played,
        remaining=active_remaining,
        teams=comp.teams,
        competition=comp.id,
        matchday_dates=comp.matchday_dates,
    )

    # Pré-calculs effectués une seule fois puis injectés dans toutes les fonctions de tracé.
    rank_dist = sim_engine.rank_distribution(sim)
    qualifications = sim_engine.qualification_probs(sim, rank_dist=rank_dist)
    importance = sim_engine.match_importance(sim)
    pts_by_rank = sim_engine.points_by_position(sim)
    current_table = sim_engine.current_table(played=active_played, teams=comp.teams)

    rendered_dirs: dict[str, tuple[Path, Path, Path, Path]] = {}
    for lang in resolved_languages:
        # Chaque langue exporte ses graphiques PNG dans son propre sous-dossier (`fr/` ou `eng/`).
        target_dir = output_dir / CHART_LANG_DIRS[lang]
        rendered_dirs[lang] = _render_charts_for_language(
            lang=lang,
            target_dir=target_dir,
            sim=sim,
            current_table=current_table,
            rank_dist=rank_dist,
            qualifications=qualifications,
            importance=importance,
            pts_by_rank=pts_by_rank,
            n_sims=n_sims,
            theme=theme,
        )

    csv_path = output_dir / "probabilites_equipes.csv"
    write_probabilities_csv(sim, rank_dist, qualifications, csv_path)

    matches_json_path = output_dir / "matchs_restants.json"
    write_remaining_matches_json(sim, importance, matches_json_path)

    print("\nTerminé !")
    print(f"Compétition : {comp.label_fr}")
    print(f"Source : {source}")
    print(f"Langues des graphiques : {', '.join(resolved_languages)}")
    print(f"Équipes traitées : {len(comp.teams)}")
    for lang, (team_dir, rank_dir, ov_path, th_path) in rendered_dirs.items():
        print(f"[{lang.upper()}] Dossiers par équipe : {team_dir}")
        print(f"[{lang.upper()}] Points par position : {rank_dir}")
        print(f"[{lang.upper()}] Vue d'ensemble : {ov_path}")
        print(f"[{lang.upper()}] Seuils de points Top 8/16/24 : {th_path}")
    print(f"Probabilités détaillées (CSV) : {csv_path}")
    return 0


def _prompt_source() -> str:
    """Demande la source Elo de manière interactive si aucun argument n'est fourni."""
    print("Choisis la source Elo :")
    print("  1. clubelo (ClubElo : API avec repli HTML automatique)")
    print("  2. beyondelo (API beyondELO)")
    print("  3. manual (Elo personnalisé)")
    choice = input("Source [clubelo] : ").strip().lower()
    mapping = {"": "clubelo", "1": "clubelo", "2": "beyondelo", "3": "manual"}
    resolved = mapping.get(choice, choice)
    if resolved not in SOURCES:
        raise ValueError(f"Source invalide : {choice!r}. Choix possibles : {', '.join(SOURCES)}.")
    return resolved


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Exécute la pipeline complète (Elo -> vérification -> simulation -> outputs)."
    )
    parser.add_argument(
        "-c",
        "--competition",
        choices=tuple(COMPETITION_ALIASES.keys()),
        default=DEFAULT_COMPETITION,
        help="Compétition cible : champions_league (défaut, alias ldc/cl) ou europa_league (alias uel/el).",
    )
    parser.add_argument(
        "-s",
        "--source",
        choices=SOURCES,
        default=None,
        help="Source des notes Elo : clubelo (défaut), beyondelo ou manual.",
    )
    parser.add_argument(
        "-n",
        "--n-sims",
        type=int,
        default=DEFAULT_N_SIMS,
        help=f"Nombre de simulations Monte Carlo (défaut : {DEFAULT_N_SIMS}).",
    )
    parser.add_argument(
        "--date",
        default=None,
        help="Date historique (AAAA-MM-JJ) pour l'API clubelo ou beyondelo.",
    )
    parser.add_argument(
        "--elo-file",
        type=Path,
        default=None,
        help="Fichier JSON d'Elo personnalisé (utilisé avec --source manual).",
    )
    parser.add_argument(
        "--no-refresh",
        action="store_true",
        help="Réutilise data/clubelo_ranking.html ou le fichier elo.json local sans téléchargement réseau.",
    )
    parser.add_argument(
        "--refresh-matches",
        action="store_true",
        help="Force la synchronisation réseau des 144 matchs (LDC et Europa League) avant simulation.",
    )
    parser.add_argument(
        "--no-refresh-matches",
        action="store_true",
        help="Désactive la synchronisation réseau des matchs et utilise les résultats locaux.",
    )
    parser.add_argument(
        "--lang",
        choices=("all", "fr", "en", "eng"),
        default="all",
        help="Langue des graphiques à générer : all (FR + ENG, défaut), fr ou en/eng.",
    )
    args = parser.parse_args(argv)

    source = args.source
    if source is None:
        if sys.stdin.isatty():
            try:
                source = _prompt_source()
            except ValueError as exc:
                print(exc, file=sys.stderr)
                return 2
        else:
            source = "clubelo"

    if args.elo_file is not None and source != "manual":
        print("L'option --elo-file s'utilise uniquement avec --source manual.", file=sys.stderr)
        return 2

    if args.refresh_matches and args.no_refresh_matches:
        print("Les options --refresh-matches et --no-refresh-matches sont incompatibles.", file=sys.stderr)
        return 2

    refresh_matches: bool | None = None
    if args.refresh_matches:
        refresh_matches = True
    elif args.no_refresh_matches:
        refresh_matches = False

    languages = viz.SUPPORTED_LANGUAGES if args.lang == "all" else (args.lang,)
    return run_pipeline(
        source=source,
        n_sims=args.n_sims,
        date=args.date,
        no_refresh=args.no_refresh,
        elo_file=args.elo_file,
        languages=languages,
        competition=args.competition,
        refresh_matches=refresh_matches,
    )
