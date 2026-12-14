"""Suite de tests unitaires et d'intégration pour l'Europa League 2026-27."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from typing import Any, ClassVar
from unittest.mock import patch

import numpy as np

# Permet d'importer `ldc` depuis `src/` sans installation préalable.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ldc import competitions, config, data, elo, pipeline, simulation, visualization
from ldc import europa_league_data as uel_data


class TestCompetitionRegistry(unittest.TestCase):
    """Vérifie le registre des compétitions et l'isolation des chemins."""

    def test_aliases_and_isolated_paths(self) -> None:
        ldc_spec = competitions.get_competition("ldc")
        uel_spec = competitions.get_competition("uel")

        self.assertEqual(ldc_spec.id, "champions_league")
        self.assertEqual(competitions.get_competition("cl").id, "champions_league")
        self.assertEqual(competitions.get_competition("ucl").id, "champions_league")
        self.assertEqual(uel_spec.id, "europa_league")
        self.assertEqual(competitions.get_competition("el").id, "europa_league")
        self.assertEqual(competitions.get_competition("europa").id, "europa_league")

        self.assertNotEqual(ldc_spec.elo_file, uel_spec.elo_file)
        self.assertNotEqual(ldc_spec.output_root, uel_spec.output_root)
        self.assertEqual(ldc_spec.elo_file, config.CHAMPIONS_LEAGUE_ELO_FILE)
        self.assertEqual(uel_spec.elo_file, config.EUROPA_LEAGUE_ELO_FILE)
        self.assertNotEqual(ldc_spec.output_root, config.OUTPUTS_DIR)
        self.assertEqual(ldc_spec.output_dir("clubelo"), config.CHAMPIONS_LEAGUE_OUTPUTS_DIR / "clubelo")
        self.assertEqual(uel_spec.output_dir("clubelo"), config.EUROPA_LEAGUE_OUTPUTS_DIR / "clubelo")

        with self.assertRaises(ValueError):
            competitions.get_competition("conference_league")


class TestEuropaLeagueData(unittest.TestCase):
    """Vérifie les invariants du calendrier et des données Europa League 2026-27."""

    def test_calendar_invariants_and_matchdays(self) -> None:
        self.assertEqual(len(uel_data.TEAMS), 36)
        self.assertEqual(len(uel_data.PLAYED), 108)
        self.assertEqual(len(uel_data.REMAINING), 36)
        self.assertTrue(
            data.check(
                played=uel_data.PLAYED,
                remaining=uel_data.REMAINING,
                teams=uel_data.TEAMS,
            )
        )
        self.assertEqual(data.current_matchday(uel_data.PLAYED, n_teams=len(uel_data.TEAMS)), 6)
        self.assertEqual(
            data.total_matchdays(uel_data.PLAYED, uel_data.REMAINING, n_teams=len(uel_data.TEAMS)),
            8,
        )

    def test_matchday_progress_dec11_2026(self) -> None:
        progress = data.matchday_progress(
            n_played=len(uel_data.PLAYED),
            n_remaining=len(uel_data.REMAINING),
            today=date(2026, 12, 11),
            matchday_dates=uel_data.MATCHDAY_DATES,
            n_teams=len(uel_data.TEAMS),
        )
        self.assertEqual(progress["completed"], 6)
        self.assertEqual(progress["next_matchday"], 7)
        self.assertEqual(progress["label"], "après la journée 6")

        with patch.object(data, "today_date", return_value=date(2026, 12, 11)):
            sim_stub = {
                "n_played": len(uel_data.PLAYED),
                "remaining": uel_data.REMAINING,
                "teams": uel_data.TEAMS,
                "competition": "europa_league",
                "matchday_dates": uel_data.MATCHDAY_DATES,
                "elo_date": "2026-12-11",
            }
            self.assertEqual(
                visualization._matchday_date_label(sim_stub, lang="en"),
                "After Matchday 6, as of 11 December 2026",
            )
            self.assertEqual(
                visualization._matchday_date_label(sim_stub, lang="fr"),
                "après la journée 6, en date du 11 décembre 2026",
            )

    def test_safe_filename_transliterates_uel_and_preserves_ldc(self) -> None:
        self.assertEqual(pipeline.safe_filename("Bodo/Glimt"), "bodo-glimt")
        self.assertEqual(pipeline.safe_filename("Real Madrid"), "real_madrid")
        self.assertEqual(pipeline.safe_filename("Beşiktaş"), "besiktas")
        self.assertEqual(pipeline.safe_filename("Ferencváros"), "ferencvaros")
        self.assertEqual(pipeline.safe_filename("Lech Poznań"), "lech_poznan")
        self.assertEqual(pipeline.safe_filename("Lillestrøm"), "lillestrom")
        self.assertEqual(pipeline.safe_filename("Viktoria Plzeň"), "viktoria_plzen")
        self.assertEqual(pipeline.safe_filename("H. Beer-Sheva"), "h_beer-sheva")


class TestEuropaLeagueElo(unittest.TestCase):
    """Vérifie la reconnaissance des 36 clubs Europa League dans ClubElo et la prévention d'homonymes."""

    def test_clubelo_html_matches_all_36_uel_teams(self) -> None:
        if not config.CLUBELO_HTML_FILE.is_file():
            self.skipTest("data/clubelo_ranking.html absent")
        html = elo._read_html_file(config.CLUBELO_HTML_FILE)
        records, _ = elo.extract_records_from_html(html)
        ratings, missing, _ = elo.match_project_teams(records, club_names=uel_data.CLUBELO_NAMES)
        self.assertEqual(len(ratings), 36)
        self.assertEqual(missing, [])
        self.assertGreater(ratings["Olympiacos"], 1650)
        self.assertGreater(ratings["Union SG"], 1700)
        self.assertGreater(ratings["Juventus"], 1750)
        self.assertGreater(ratings["Bournemouth"], 1800)

    def test_olympiacos_precedence_avoids_cypriot_homonym(self) -> None:
        synthetic_records = [
            ("Olympiacos", 1744.0),
            ("Olympiakos", 1289.0),
        ]
        ratings, missing, _ = elo.match_project_teams(
            synthetic_records,
            club_names={"Olympiacos": uel_data.CLUBELO_NAMES["Olympiacos"]},
        )
        self.assertEqual(missing, [])
        self.assertEqual(ratings["Olympiacos"], 1744)


class TestEuropaLeagueSimulationAndCharts(unittest.TestCase):
    """Vérifie le moteur Monte Carlo et le rendu graphique Europa League."""

    sim: ClassVar[dict[str, Any]]
    table: ClassVar[list[dict[str, Any]]]

    @classmethod
    def setUpClass(cls) -> None:
        cls.sim = simulation.simulate(
            n_sims=500,
            seed=42,
            elo=uel_data.DEFAULT_ELO,
            elo_date="2026-12-11",
            played=uel_data.PLAYED,
            remaining=uel_data.REMAINING,
            teams=uel_data.TEAMS,
            competition="europa_league",
            matchday_dates=uel_data.MATCHDAY_DATES,
        )
        cls.table = simulation.current_table(played=uel_data.PLAYED, teams=uel_data.TEAMS)

    def test_simulation_properties_and_current_table(self) -> None:
        sim_b = simulation.simulate(
            n_sims=500,
            seed=42,
            elo=uel_data.DEFAULT_ELO,
            elo_date="2026-12-11",
            played=uel_data.PLAYED,
            remaining=uel_data.REMAINING,
            teams=uel_data.TEAMS,
            competition="europa_league",
            matchday_dates=uel_data.MATCHDAY_DATES,
        )
        np.testing.assert_array_equal(self.sim["ranks"], sim_b["ranks"])
        np.testing.assert_array_equal(self.sim["pts"], sim_b["pts"])

        expected_elo = np.array([uel_data.DEFAULT_ELO[t] for t in uel_data.TEAMS], dtype=np.float32)
        np.testing.assert_array_equal(self.sim["elo"], expected_elo)

        dist = simulation.rank_distribution(self.sim)
        self.assertEqual(dist.shape, (36, 36))
        np.testing.assert_allclose(dist.sum(axis=1), 1.0, atol=1e-9)
        np.testing.assert_allclose(dist.sum(axis=0), 1.0, atol=1e-9)

        probs = simulation.qualification_probs(self.sim, rank_dist=dist)
        for team, q in probs.items():
            self.assertAlmostEqual(q["top8"] + q["playoff"] + q["out"], 1.0, places=9, msg=team)

        self.assertEqual(self.table[0]["team"], "Juventus")
        self.assertEqual(self.table[0]["pts"], 16)
        self.assertEqual(self.table[0]["gd"], 14)
        self.assertEqual(self.table[-1]["team"], "Ararat-Armenia")
        self.assertEqual(self.table[-1]["pts"], 0)

        imp = simulation.match_importance(self.sim)
        self.assertEqual(len(imp["Lyon"]), len(uel_data.REMAINING))

    def test_uel_theme_differs_from_ldc_and_renders_all_charts(self) -> None:
        uel_theme = visualization.get_theme("europa_league")
        ldc_theme = visualization.get_theme("champions_league")
        self.assertNotEqual(uel_theme.bg_top, ldc_theme.bg_top)
        self.assertNotEqual(uel_theme.bg_bottom, ldc_theme.bg_bottom)
        self.assertNotEqual(uel_theme.c_play, ldc_theme.c_play)
        self.assertTrue(uel_theme.energy_waves)
        self.assertFalse(ldc_theme.energy_waves)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            for lang in ("fr", "en"):
                lang_dir = tmp_dir / lang
                lang_dir.mkdir()
                paths = [
                    lang_dir / "classement_juv.png",
                    lang_dir / "points_juv.png",
                    lang_dir / "seuils_ararat.png",
                    lang_dir / "matchs_cles_viktoria.png",
                    lang_dir / "matchs_cles_top8_lyon.png",
                    lang_dir / "matchs_cles_top24_lyon.png",
                    lang_dir / "pos_8.png",
                    lang_dir / "overview.png",
                    lang_dir / "thresholds.png",
                    lang_dir / "scenario.png",
                ]
                visualization.team_card("Juventus", self.sim, self.table, paths[0], lang=lang)
                visualization.team_points_card("Juventus", self.sim, self.table, paths[1], lang=lang)
                visualization.team_points_thresholds_card("Ararat-Armenia", self.sim, self.table, paths[2], lang=lang)
                visualization.team_important_matches_card(
                    "Viktoria Plzeň",
                    self.sim,
                    self.table,
                    paths[3],
                    metric="rank",
                    lang=lang,
                )
                visualization.team_important_matches_card(
                    "Lyon",
                    self.sim,
                    self.table,
                    paths[4],
                    metric="top8",
                    lang=lang,
                )
                visualization.team_important_matches_card(
                    "Lyon",
                    self.sim,
                    self.table,
                    paths[5],
                    metric="top24",
                    lang=lang,
                )
                visualization.position_points_card(8, self.sim, paths[6], lang=lang)
                visualization.overview(self.sim, self.table, paths[7], lang=lang)
                visualization.points_thresholds_card(self.sim, paths[8], lang=lang)
                visualization.objectives_card(
                    self.sim,
                    {"Lyon": 8, "Marseille": 24, "Rennes": 24},
                    paths[9],
                    lang=lang,
                )
                for path in paths:
                    self.assertTrue(path.is_file() and path.stat().st_size > 1000, f"Image invalide : {path}")
                    self.assertTrue(path.read_bytes().startswith(b"\x89PNG"))


class TestEuropaLeagueGeneratedOutputs(unittest.TestCase):
    """Vérifie la complétude de l'arborescence générée sous outputs/europa_league/."""

    def test_all_sources_have_complete_outputs(self) -> None:
        uel_root = config.EUROPA_LEAGUE_OUTPUTS_DIR
        self.assertTrue(uel_root.is_dir(), f"Dossier manquant : {uel_root}")

        expected_team_files = {
            "classement.png",
            "points.png",
            "seuils_points.png",
            "matchs_cles.png",
            "matchs_cles_top8.png",
            "matchs_cles_top24.png",
        }
        expected_team_slugs = {pipeline.safe_filename(t) for t in uel_data.TEAMS}
        expected_rank_files = {f"{pos}.png" for pos in range(1, 37)}

        for src in config.SOURCES:
            src_dir = uel_root / src
            self.assertTrue((src_dir / "probabilites_equipes.csv").is_file(), f"CSV manquant pour {src}")
            matches_path = src_dir / "matchs_restants.json"
            self.assertTrue(matches_path.is_file(), f"JSON manquant pour {src}")
            matches_rows = json.loads(matches_path.read_text(encoding="utf-8"))
            self.assertEqual(len(matches_rows), len(uel_data.REMAINING))

            for lang_folder in ("fr", "eng"):
                lang_dir = src_dir / lang_folder
                self.assertTrue((lang_dir / "classement_global.png").is_file(), f"{src}/{lang_folder} overview")
                self.assertTrue(
                    (lang_dir / "seuils_points_top_8_16_24.png").is_file(),
                    f"{src}/{lang_folder} thresholds",
                )

                rank_dir = lang_dir / "classements"
                rank_files = {p.name for p in rank_dir.glob("*.png")}
                self.assertEqual(rank_files, expected_rank_files, f"{src}/{lang_folder}/classements")

                teams_dir = lang_dir / "equipes"
                team_dirs = {p.name for p in teams_dir.iterdir() if p.is_dir()}
                self.assertEqual(team_dirs, expected_team_slugs, f"{src}/{lang_folder}/equipes")
                for slug in expected_team_slugs:
                    pngs = {p.name for p in (teams_dir / slug).glob("*.png")}
                    self.assertEqual(pngs, expected_team_files, f"{src}/{lang_folder}/equipes/{slug}")


if __name__ == "__main__":
    unittest.main()
