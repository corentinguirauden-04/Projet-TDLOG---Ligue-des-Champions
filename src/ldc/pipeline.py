"""Orchestration de la pipeline complète (Elo -> validation -> simulation -> visuels & CSV).

Remplace les anciens scripts dupliqués `main.py` / `generate_outputs.py` en une
couche applicative unique, sans aucun recours à `importlib.reload`.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import sys
from pathlib import Path

from ldc import data as ldc_data
from ldc import elo as ldc_elo
from ldc import simulation as sim_engine
from ldc import visualization as viz
from ldc.config import DEFAULT_N_SIMS, DEFAULT_SEED, ELO_FILE, OUTPUTS_DIR, SOURCES


def safe_filename(team: str) -> str:
    """Transforme un nom d'équipe en slug portable Windows/Linux."""
    name = team.lower().replace("/", "-")
    name = re.sub(r"[^a-z0-9_-]+", "_", name)
    return name.strip("_") or "equipe"


def write_probabilities_csv(
    sim: dict,
    rank_dist,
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
            row = {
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
    sim: dict,
    importance: dict[str, list[dict]],
    path: Path,
) -> None:
    """Exporte pour chaque match restant ses probabilités (1 / N / 2) et son importance pour les 2 clubs."""
    n_played = int(sim.get("n_played", len(ldc_data.PLAYED)))
    outcomes = sim["match_outcomes"]

    # Indexe rapidement l'importance de chaque match par (équipe, home, away).
    imp_lookup: dict[tuple[str, str, str], dict] = {
        (team, entry["home"], entry["away"]): entry
        for team, entries in importance.items()
        for entry in entries
    }

    rows: list[dict] = []
    for m_idx, (home, away) in enumerate(sim["remaining"]):
        col = outcomes[:, m_idx]
        p_home = float((col == 2).mean())
        p_draw = float((col == 1).mean())
        p_away = float((col == 0).mean())

        h_imp = imp_lookup.get((home, home, away), {})
        a_imp = imp_lookup.get((away, home, away), {})
        rows.append(
            {
                "matchday": ldc_data.matchday_for_remaining(m_idx, n_played=n_played),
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
) -> int:
    """Prépare `data/elo.json` selon la source choisie (`clubelo`, `beyondelo` ou `manual`)."""
    if source == "manual":
        if elo_file is not None:
            raw = json.loads(elo_file.read_text(encoding="utf-8"))
            raw_map = raw["elo"] if isinstance(raw, dict) and "elo" in raw else raw
            manual_elo, err = ldc_data.validate_elo_map(raw_map)
            if err or manual_elo is None:
                print(f"Erreur : {err}", file=sys.stderr)
                return 1
        else:
            manual_elo = dict(ldc_data.DEFAULT_ELO)

        ldc_data.write_elo_json(
            manual_elo,
            date=date or dt.date.today().isoformat(),
            source="manual",
            path=ELO_FILE,
        )
        return 0

    if no_refresh and ELO_FILE.is_file():
        try:
            current = json.loads(ELO_FILE.read_text(encoding="utf-8"))
            if current.get("source") == source:
                return 0
        except Exception:
            pass

    return ldc_elo.fetch_and_save_elo(
        source=source,
        date=date,
        no_download=(no_refresh and source == "clubelo"),
    )


def _render_charts_for_language(
    lang: str,
    target_dir: Path,
    sim: dict,
    current_table: list[dict],
    rank_dist,
    qualifications: dict[str, dict[str, float]],
    importance: dict[str, list[dict]],
    pts_by_rank,
    n_sims: int,
) -> tuple[Path, Path, Path, Path]:
    """Génère l'ensemble des graphiques PNG pour une langue donnée (`fr` ou `en`)."""
    team_output_dir = target_dir / "equipes"
    ranking_output_dir = target_dir / "classements"
    team_output_dir.mkdir(parents=True, exist_ok=True)
    ranking_output_dir.mkdir(parents=True, exist_ok=True)

    for index, team in enumerate(ldc_data.TEAMS, start=1):
        team_dir_name = safe_filename(team)
        per_team_dir = team_output_dir / team_dir_name
        per_team_dir.mkdir(parents=True, exist_ok=True)
        viz.team_card(
            team, sim, current_table, per_team_dir / "classement.png",
            n_sims=n_sims, rank_dist=rank_dist, qualifications=qualifications, lang=lang,
        )
        viz.team_points_card(
            team, sim, current_table, per_team_dir / "points.png",
            n_sims=n_sims, qualifications=qualifications, lang=lang,
        )
        viz.team_points_thresholds_card(
            team, sim, current_table, per_team_dir / "seuils_points.png",
            n_sims=n_sims, qualifications=qualifications, lang=lang,
        )
        viz.team_important_matches_card(
            team, sim, current_table, per_team_dir / "matchs_cles.png",
            n_sims=n_sims, importance=importance, metric="rank", lang=lang,
        )
        viz.team_important_matches_card(
            team, sim, current_table, per_team_dir / "matchs_cles_top8.png",
            n_sims=n_sims, importance=importance, metric="top8", lang=lang,
        )
        viz.team_important_matches_card(
            team, sim, current_table, per_team_dir / "matchs_cles_top24.png",
            n_sims=n_sims, importance=importance, metric="top24", lang=lang,
        )
        print(f"[{lang.upper()} {index:02d}/{len(ldc_data.TEAMS)}] Graphiques créés : {team_dir_name}/")

    for position in range(1, sim_engine.N_TEAMS + 1):
        viz.position_points_card(
            position, sim, ranking_output_dir / f"{position}.png",
            n_sims=n_sims, pts_by_rank=pts_by_rank, lang=lang,
        )
    print(f"[{lang.upper()}] Graphiques par position créés : {ranking_output_dir} (1.png à {sim_engine.N_TEAMS}.png)")

    overview_path = target_dir / "classement_global.png"
    viz.overview(sim, current_table, overview_path, qualifications=qualifications, lang=lang)

    thresholds_path = target_dir / "seuils_points_top_8_16_24.png"
    viz.points_thresholds_card(sim, thresholds_path, n_sims=n_sims, pts_by_rank=pts_by_rank, lang=lang)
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
) -> int:
    """Exécute toute la chaîne : Elo -> vérification -> simulation -> graphiques & CSV."""
    active_played = list(ldc_data.PLAYED if played is None else played)
    active_remaining = list(ldc_data.REMAINING if remaining is None else remaining)
    if n_sims <= 0:
        print("Erreur : le nombre de simulations doit être strictement positif.", file=sys.stderr)
        return 2

    resolved_languages = tuple(dict.fromkeys(viz._normalize_lang(lang) for lang in languages))
    if not resolved_languages:
        print("Erreur : au moins une langue de graphique doit être spécifiée.", file=sys.stderr)
        return 2

    status = _prepare_elo_source(source, date=date, no_refresh=no_refresh, elo_file=elo_file)
    if status != 0:
        return status

    ldc_data.check(played=active_played, remaining=active_remaining)
    elo_map, elo_date = ldc_data.load_elo()

    output_dir = OUTPUTS_DIR / source
    output_dir.mkdir(parents=True, exist_ok=True)

    print(
        f"Lancement de {n_sims:,} simulations ({source}) "
        f"pour {len(ldc_data.TEAMS)} équipes...".replace(",", " ")
    )
    sim = sim_engine.simulate(
        n_sims=n_sims,
        seed=seed,
        elo=elo_map,
        elo_date=elo_date,
        played=active_played,
        remaining=active_remaining,
    )

    # Pré-calculs effectués une seule fois puis injectés dans toutes les fonctions de tracé.
    rank_dist = sim_engine.rank_distribution(sim)
    qualifications = sim_engine.qualification_probs(sim, rank_dist=rank_dist)
    importance = sim_engine.match_importance(sim)
    pts_by_rank = sim_engine.points_by_position(sim)
    current_table = sim_engine.current_table(played=active_played)

    rendered_dirs: dict[str, tuple[Path, Path, Path, Path]] = {}
    for lang in resolved_languages:
        # Le français reste à la racine de outputs/<source>/ pour la rétrocompatibilité ;
        # l'anglais est généré dans outputs/<source>/en/.
        target_dir = output_dir if lang == "fr" else (output_dir / lang)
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
        )

    csv_path = output_dir / "probabilites_equipes.csv"
    write_probabilities_csv(sim, rank_dist, qualifications, csv_path)

    matches_json_path = output_dir / "matchs_restants.json"
    write_remaining_matches_json(sim, importance, matches_json_path)

    print("\nTerminé !")
    print(f"Source : {source}")
    print(f"Langues des graphiques : {', '.join(resolved_languages)}")
    print(f"Équipes traitées : {len(ldc_data.TEAMS)}")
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
        "-s", "--source",
        choices=SOURCES,
        default=None,
        help="Source des notes Elo : clubelo (défaut), beyondelo ou manual.",
    )
    parser.add_argument(
        "-n", "--n-sims",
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
        help="Réutilise data/clubelo_ranking.html ou data/elo.json sans téléchargement réseau.",
    )
    parser.add_argument(
        "--lang",
        choices=("all", "fr", "en"),
        default="all",
        help="Langue des graphiques à générer : all (FR + EN, défaut), fr ou en.",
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

    languages = viz.SUPPORTED_LANGUAGES if args.lang == "all" else (args.lang,)
    return run_pipeline(
        source=source,
        n_sims=args.n_sims,
        date=args.date,
        no_refresh=args.no_refresh,
        elo_file=args.elo_file,
        languages=languages,
    )
