"""Suite de tests unitaires et d'intégration (bibliothèque standard unittest).

Exécution :
    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from datetime import date
from email.message import Message
from pathlib import Path
from typing import Any, ClassVar
from unittest.mock import patch

import numpy as np

# Permet d'importer `ldc` depuis `src/` sans installation préalable.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ldc import config, data, elo, match_api, pipeline, simulation, visualization, web_server


class TestDataLayer(unittest.TestCase):
    """Vérifie les invariants du calendrier et la validation des notes Elo."""

    def test_default_simulation_and_live_poll_settings(self) -> None:
        self.assertEqual(config.DEFAULT_N_SIMS, 500_000)
        self.assertEqual(config.LIVE_AUTO_N_SIMS, 500_000)
        self.assertEqual(config.LIVE_MATCH_POLL_SECONDS, 300)

    def test_calendar_invariants(self) -> None:
        self.assertTrue(data.check())
        self.assertEqual(len(data.TEAMS), 36)
        self.assertEqual(data.current_matchday(), 4)
        self.assertEqual(data.total_matchdays(), 8)

    def test_matchday_calendar_dates(self) -> None:
        self.assertEqual(data.matchday_for_date(date(2026, 9, 7)), 0)
        self.assertEqual(data.matchday_for_date(date(2026, 9, 8)), 1)
        self.assertEqual(data.matchday_for_date(date(2026, 9, 11)), 1)
        self.assertEqual(data.matchday_for_date(date(2026, 10, 13)), 2)
        self.assertEqual(data.matchday_for_date(date(2026, 10, 20)), 3)
        self.assertEqual(data.matchday_for_date(date(2026, 11, 3)), 4)
        self.assertEqual(data.matchday_for_date(date(2026, 11, 24)), 5)
        self.assertEqual(data.matchday_for_date(date(2026, 11, 26)), 5)
        self.assertEqual(data.matchday_for_date(date(2026, 12, 8)), 6)
        self.assertEqual(data.matchday_for_date(date(2027, 1, 19)), 7)
        self.assertEqual(data.matchday_for_date(date(2027, 1, 27)), 8)
        self.assertEqual(data.matchday_for_date(date(2027, 1, 28)), 8)

    def test_matchday_progress_uses_dates_not_result_count(self) -> None:
        during_j5 = data.matchday_progress(n_played=81, n_remaining=63, today=date(2026, 11, 24))
        self.assertEqual(during_j5["completed"], 4)
        self.assertEqual(during_j5["in_progress"], 5)
        self.assertEqual(during_j5["played_in_current"], 9)

        after_j5 = data.matchday_progress(n_played=81, n_remaining=63, today=date(2026, 11, 26))
        self.assertEqual(after_j5["completed"], 5)
        self.assertIsNone(after_j5["in_progress"])
        self.assertEqual(after_j5["calendar_matchday"], 5)
        self.assertEqual(after_j5["next_matchday"], 6)
        self.assertEqual(
            after_j5["label"],
            "journée 5 passée au calendrier (9/18 résultats confirmés)",
        )
        fully_synced = data.matchday_progress(n_played=90, n_remaining=54, today=date(2026, 11, 26))
        self.assertEqual(fully_synced["label"], "après la journée 5")

    def test_validate_elo_map_accepts_default(self) -> None:
        cleaned, err = data.validate_elo_map(data.DEFAULT_ELO)
        self.assertIsNone(err)
        self.assertIsNotNone(cleaned)
        assert cleaned is not None
        self.assertEqual(len(cleaned), 36)

    def test_validate_elo_map_rejects_invalid_cases(self) -> None:
        _, err_type = data.validate_elo_map([])
        self.assertIsNotNone(err_type)

        incomplete = dict(data.DEFAULT_ELO)
        incomplete.pop("PSG")
        _, err_missing = data.validate_elo_map(incomplete)
        self.assertIsNotNone(err_missing)

        out_of_range = dict(data.DEFAULT_ELO)
        out_of_range["PSG"] = 9999
        _, err_range = data.validate_elo_map(out_of_range)
        self.assertIsNotNone(err_range)

        bool_val: dict[str, Any] = dict(data.DEFAULT_ELO)
        bool_val["PSG"] = True
        _, err_bool = data.validate_elo_map(bool_val)
        self.assertIsNotNone(err_bool)

    def test_load_elo_reads_data_file(self) -> None:
        ratings, elo_date = data.load_elo()
        self.assertEqual(set(ratings), set(data.TEAMS))
        self.assertTrue(elo_date is None or len(elo_date) == 10)


class TestEloIngestion(unittest.TestCase):
    """Vérifie la normalisation et le parsing complet de data/clubelo_ranking.html."""

    def test_norm_handles_accents_and_nordic_letters(self) -> None:
        self.assertEqual(elo._norm("Bodø/Glimt"), "bodoglimt")
        self.assertEqual(elo._norm("Bayern München"), "bayernmunchen")
        self.assertEqual(elo._norm("Fenerbahçe"), "fenerbahce")

    def test_clubelo_html_matches_all_36_teams(self) -> None:
        if not config.CLUBELO_HTML_FILE.is_file():
            self.skipTest("data/clubelo_ranking.html absent")
        html = elo._read_html_file(config.CLUBELO_HTML_FILE)
        records, _ = elo.extract_records_from_html(html)
        ratings, missing, _ = elo.match_project_teams(records)
        self.assertEqual(len(ratings), 36)
        self.assertEqual(missing, [])
        # Vérifie l'absence de collision d'homonymes (Barcelona Espagne vs Équateur, Liverpool ENG vs URY).
        self.assertGreater(ratings["Barcelona"], 1900)
        self.assertGreater(ratings["Liverpool"], 1850)

    def test_cloudflare_page_rejected(self) -> None:
        with self.assertRaises(ValueError):
            elo.extract_records_from_html(
                "<html><title>Just a moment...</title><body>Checking your browser</body></html>"
            )


class TestSimulationEngine(unittest.TestCase):
    """Vérifie les propriétés mathématiques et la reproductibilité du moteur Monte Carlo."""

    sim: ClassVar[dict[str, Any]]

    @classmethod
    def setUpClass(cls) -> None:
        cls.sim = simulation.simulate(n_sims=600, seed=42, elo=data.DEFAULT_ELO, elo_date="2026-11-22")

    def test_win_exp_symmetry(self) -> None:
        self.assertAlmostEqual(simulation.win_exp(1800, 1800), 0.5)
        self.assertAlmostEqual(simulation.win_exp(2000, 1800) + simulation.win_exp(1800, 2000), 1.0)

    def test_reproducibility_with_fixed_seed(self) -> None:
        sim_b = simulation.simulate(n_sims=600, seed=42, elo=data.DEFAULT_ELO, elo_date="2026-11-22")
        np.testing.assert_array_equal(self.sim["ranks"], sim_b["ranks"])
        np.testing.assert_array_equal(self.sim["pts"], sim_b["pts"])

    def test_elo_remains_fixed_by_default(self) -> None:
        expected = np.array([data.DEFAULT_ELO[t] for t in data.TEAMS], dtype=np.float32)
        np.testing.assert_array_equal(self.sim["elo"], expected)

    def test_rank_distribution_is_doubly_stochastic(self) -> None:
        dist = simulation.rank_distribution(self.sim)
        self.assertEqual(dist.shape, (36, 36))
        np.testing.assert_allclose(dist.sum(axis=1), 1.0, atol=1e-9)
        np.testing.assert_allclose(dist.sum(axis=0), 1.0, atol=1e-9)

    def test_qualification_probs_sum_to_one(self) -> None:
        probs = simulation.qualification_probs(self.sim)
        for team, q in probs.items():
            self.assertAlmostEqual(q["top8"] + q["playoff"] + q["out"], 1.0, places=9, msg=team)
            self.assertAlmostEqual(q["top8"] + q["playoff"], q["top24"], places=9, msg=team)

    def test_points_by_position_is_monotonically_decreasing(self) -> None:
        pts_pos = simulation.points_by_position(self.sim)
        self.assertEqual(pts_pos.shape, (600, 36))
        self.assertTrue(np.all(pts_pos[:, :-1] >= pts_pos[:, 1:]))

    def test_qualification_by_points_sums_to_one(self) -> None:
        by_pts = simulation.qualification_by_points(self.sim)
        valid = by_pts["total"] > 0
        sums = by_pts["top8"][valid] + by_pts["playoff"][valid] + by_pts["out"][valid]
        np.testing.assert_allclose(sums, 1.0, atol=1e-9)

        psg_pts = simulation.team_qualification_by_points(self.sim, "PSG")
        psg_valid = psg_pts["total"] > 0
        psg_sums = psg_pts["top8"][psg_valid] + psg_pts["playoff"][psg_valid] + psg_pts["out"][psg_valid]
        np.testing.assert_allclose(psg_sums, 1.0, atol=1e-9)

    def test_match_importance_structure_and_bounds(self) -> None:
        imp = simulation.match_importance(self.sim)
        self.assertEqual(len(imp["PSG"]), len(data.REMAINING))
        scores = [m["importance"] for m in imp["PSG"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        for entry in imp["PSG"]:
            self.assertGreaterEqual(entry["importance"], 0.0)
            self.assertGreaterEqual(entry["worst_rank"], entry["best_rank"])
            self.assertTrue(0.0 <= entry["top8_importance"] <= 1.0)
            self.assertTrue(0.0 <= entry["top24_importance"] <= 1.0)
            self.assertGreaterEqual(entry["top8_max"], entry["top8_min"])
            self.assertGreaterEqual(entry["top24_max"], entry["top24_min"])


class TestLiveMatchSync(unittest.TestCase):
    """Teste la conversion hors-ligne des réponses fournisseur en résultats et matchs restants."""

    @staticmethod
    def _api_match(home: str, away: str, status: str, hg: int | None = None, ag: int | None = None) -> dict[str, Any]:
        return {
            "homeTeam": {"name": home},
            "awayTeam": {"name": away},
            "status": status,
            "score": {"fullTime": {"home": hg, "away": ag}},
            "utcDate": "2026-11-24T20:00:00Z",
        }

    def test_arbitrary_nine_finished_matches_in_partial_matchday(self) -> None:
        fixtures = [(h, a) for h, a, _, _ in data.PLAYED] + list(data.REMAINING)
        old_scores = {(h, a): (hg, ag) for h, a, hg, ag in data.PLAYED}
        # Neuf affiches terminées de façon non contiguë : elles ne forment pas un préfixe
        # du calendrier J5. C'est le cas réel à gérer pendant deux soirées européennes.
        completed_indexes = set(range(0, 18, 2))
        api_matches = []
        for idx, (home, away) in enumerate(fixtures):
            if idx < len(data.PLAYED):
                hg, ag = old_scores[(home, away)]
                api_matches.append(self._api_match(home, away, "FINISHED", hg, ag))
            elif idx - len(data.PLAYED) in completed_indexes:
                api_matches.append(self._api_match(home, away, "FINISHED", 2, 1))
            else:
                api_matches.append(self._api_match(home, away, "SCHEDULED"))

        state = match_api.build_match_state({"matches": api_matches})
        self.assertEqual(len(state["played"]), 81)
        self.assertEqual(len(state["remaining"]), 63)
        self.assertTrue(data.check(played=state["played"], remaining=state["remaining"]))

        progress = data.matchday_progress(
            n_played=len(state["played"]),
            n_remaining=len(state["remaining"]),
            today=date(2026, 11, 24),
        )
        self.assertEqual(progress["in_progress"], 5)
        self.assertEqual(progress["played_in_current"], 9)

        table = simulation.current_table(played=state["played"])
        self.assertEqual(sum(row["played"] == 5 for row in table), 18)
        self.assertEqual(sum(row["played"] == 4 for row in table), 18)

        sim = simulation.simulate(
            n_sims=200,
            seed=7,
            elo=data.DEFAULT_ELO,
            played=state["played"],
            remaining=state["remaining"],
        )
        self.assertEqual(sim["n_played"], 81)
        self.assertEqual(len(sim["remaining"]), 63)

    def test_live_match_is_displayed_but_not_counted_as_finished(self) -> None:
        fixtures = [(h, a) for h, a, _, _ in data.PLAYED] + list(data.REMAINING)
        old_scores = {(h, a): (hg, ag) for h, a, hg, ag in data.PLAYED}
        api_matches = []
        live_pair = data.REMAINING[0]
        for idx, (home, away) in enumerate(fixtures):
            if idx < len(data.PLAYED):
                hg, ag = old_scores[(home, away)]
                api_matches.append(self._api_match(home, away, "FINISHED", hg, ag))
            elif (home, away) == live_pair:
                api_matches.append(self._api_match(home, away, "IN_PLAY", 1, 0))
            else:
                api_matches.append(self._api_match(home, away, "SCHEDULED"))

        state = match_api.build_match_state({"matches": api_matches})
        self.assertEqual(len(state["played"]), 72)
        self.assertEqual(len(state["remaining"]), 72)
        self.assertEqual(len(state["live"]), 1)
        self.assertEqual(state["live"][0]["score_home"], 1)
        self.assertEqual(state["live"][0]["score_away"], 0)


class TestVisualization(unittest.TestCase):
    """Vérifie le formatage des pourcentages et la génération sans erreur de tous les graphiques."""

    def test_pct_formatting(self) -> None:
        self.assertEqual(visualization.pct(0.0), "0.0 %")
        self.assertEqual(visualization.pct(0.0001), "<0.1 %")
        self.assertEqual(visualization.pct(0.5), "50.0 %")
        self.assertEqual(visualization.pct(0.9999), ">99.9 %")
        self.assertEqual(visualization.pct(1.0), "100.0 %")
        self.assertEqual(visualization.pct(0.0, lang="en"), "0.0%")
        self.assertEqual(visualization.pct(0.0001, lang="en"), "<0.1%")
        self.assertEqual(visualization.pct(0.5, lang="en"), "50.0%")
        self.assertEqual(visualization.pct(0.9999, lang="en"), ">99.9%")
        self.assertEqual(visualization.pct(1.0, lang="en"), "100.0%")

    def test_english_ordinals_and_labels(self) -> None:
        self.assertEqual(visualization._ordinal_en(1), "1st")
        self.assertEqual(visualization._ordinal_en(2), "2nd")
        self.assertEqual(visualization._ordinal_en(3), "3rd")
        self.assertEqual(visualization._ordinal_en(4), "4th")
        self.assertEqual(visualization._ordinal_en(11), "11th")
        self.assertEqual(visualization._ordinal_en(12), "12th")
        self.assertEqual(visualization._ordinal_en(13), "13th")
        self.assertEqual(visualization._ordinal_en(21), "21st")
        self.assertEqual(visualization._ordinal_en(22), "22nd")
        self.assertEqual(visualization._ordinal_en(23), "23rd")
        self.assertEqual(visualization._ordinal_en(36), "36th")

        with patch.object(data, "today_date", return_value=date(2026, 11, 26)):
            label_en = visualization._matchday_date_label(
                {"n_played": 90, "remaining": data.REMAINING[:54], "elo_date": "2026-11-26"},
                lang="en",
            )
            self.assertEqual(label_en, "After Matchday 5, as of 26 November 2026")
        self.assertEqual(visualization._normalize_lang("eng"), "en")
        self.assertEqual(config.CHART_LANG_DIRS, {"fr": "fr", "en": "eng"})
        with self.assertRaises(ValueError):
            visualization.pct(0.5, lang="de")

    def test_overview_orders_teams_by_current_rank(self) -> None:
        sim = simulation.simulate(n_sims=200, seed=42, elo=data.DEFAULT_ELO, elo_date="2026-11-22")
        table = simulation.current_table()
        qualifications = simulation.qualification_probs(sim)
        order = visualization._overview_team_order(table, qualifications)
        expected = [row["team"] for row in sorted(table, key=lambda r: r["rank"])]
        self.assertEqual(order, expected)

    def test_projected_ranks_is_bijection_1_to_36(self) -> None:
        sim = simulation.simulate(n_sims=200, seed=42, elo=data.DEFAULT_ELO, elo_date="2026-11-22")
        qualifications = simulation.qualification_probs(sim)
        proj = visualization._projected_ranks(sim, qualifications)
        self.assertEqual(set(proj.keys()), set(data.TEAMS))
        self.assertEqual(sorted(proj.values()), list(range(1, len(data.TEAMS) + 1)))
        by_rank = [team for team, _rank in sorted(proj.items(), key=lambda kv: kv[1])]
        exp_pts_by_rank = [qualifications[t]["exp_pts"] for t in by_rank]
        self.assertEqual(exp_pts_by_rank, sorted(exp_pts_by_rank, reverse=True))
        rounded_pts_by_rank = [round(p, 1) for p in exp_pts_by_rank]
        self.assertEqual(rounded_pts_by_rank, sorted(rounded_pts_by_rank, reverse=True))

    def test_render_all_chart_types_smoke(self) -> None:
        sim = simulation.simulate(n_sims=200, seed=42, elo=data.DEFAULT_ELO, elo_date="2026-11-22")
        table = simulation.current_table()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            for lang in ("fr", "en"):
                lang_dir = tmp_dir / lang
                lang_dir.mkdir()
                paths = [
                    lang_dir / "classement.png",
                    lang_dir / "points.png",
                    lang_dir / "seuils_points.png",
                    lang_dir / "matchs_cles.png",
                    lang_dir / "matchs_cles_top8.png",
                    lang_dir / "matchs_cles_top24.png",
                    lang_dir / "pos_8.png",
                    lang_dir / "overview.png",
                    lang_dir / "thresholds.png",
                    lang_dir / "scenario.png",
                ]
                visualization.team_card("PSG", sim, table, paths[0], lang=lang)
                visualization.team_points_card("PSG", sim, table, paths[1], lang=lang)
                visualization.team_points_thresholds_card("PSG", sim, table, paths[2], lang=lang)
                visualization.team_important_matches_card("PSG", sim, table, paths[3], metric="rank", lang=lang)
                visualization.team_important_matches_card("PSG", sim, table, paths[4], metric="top8", lang=lang)
                visualization.team_important_matches_card("PSG", sim, table, paths[5], metric="top24", lang=lang)
                visualization.position_points_card(8, sim, paths[6], lang=lang)
                visualization.overview(sim, table, paths[7], lang=lang)
                visualization.points_thresholds_card(sim, paths[8], lang=lang)
                visualization.objectives_card(sim, {"PSG": 8, "Lens": 24}, paths[9], lang=lang)
                for path in paths:
                    self.assertTrue(path.is_file() and path.stat().st_size > 1000, f"Image invalide ({lang}) : {path}")


class TestWebController(unittest.TestCase):
    """Vérifie la sécurité et les routes HTTP du serveur web."""

    def test_path_traversal_blocked(self) -> None:
        self.assertIsNone(web_server.resolve_safe_output_path("../data/champions_league/elo.json"))
        self.assertIsNone(web_server.resolve_safe_output_path("../../README.md"))
        self.assertIsNotNone(web_server.resolve_safe_output_path("champions_league/clubelo/fr/classement_global.png"))
        self.assertIsNotNone(web_server.resolve_safe_output_path("champions_league/clubelo/eng/classement_global.png"))

    def test_source_status_detects_fr_and_eng_outputs(self) -> None:
        statuses = {item["id"]: item for item in web_server._source_status()}
        for src in config.SOURCES:
            self.assertTrue(statuses[src]["available"], f"CSV manquant pour {src}")
            self.assertTrue(statuses[src]["fr_available"], f"Graphes fr/ manquants pour {src}")
            self.assertTrue(statuses[src]["en_available"], f"Graphes eng/ manquants pour {src}")

    def test_safe_filename(self) -> None:
        self.assertEqual(pipeline.safe_filename("Bodo/Glimt"), "bodo-glimt")
        self.assertEqual(pipeline.safe_filename("Real Madrid"), "real_madrid")

    def _dispatch_request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> tuple[int, bytes]:
        """Invoque LdcRequestHandler en mémoire (sans socket réseau : test unitaire hermétique)."""
        body = json.dumps(payload).encode("utf-8") if payload is not None else b""
        handler = web_server.LdcRequestHandler.__new__(web_server.LdcRequestHandler)
        handler.path = path
        handler.command = method
        handler.request_version = "HTTP/1.1"
        handler.client_address = ("127.0.0.1", 0)
        headers = Message()
        headers["Content-Length"] = str(len(body))
        handler.headers = headers
        handler.rfile = io.BytesIO(body)
        handler.wfile = io.BytesIO()
        status_holder: list[int] = []

        def _capture_response(code: int, message: str | None = None) -> None:
            status_holder.append(int(code))

        def _send_header(keyword: str, value: str) -> None:
            return None

        def _end_headers() -> None:
            return None

        def _send_error(code: int, message: str | None = None, explain: str | None = None) -> None:
            status_holder.append(int(code))

        handler.send_response = _capture_response  # type: ignore[method-assign]
        handler.send_header = _send_header  # type: ignore[method-assign]
        handler.end_headers = _end_headers  # type: ignore[method-assign]
        handler.send_error = _send_error  # type: ignore[method-assign]

        if method == "GET":
            handler.do_GET()
        else:
            handler.do_POST()
        return status_holder[0], handler.wfile.getvalue()

    def test_http_routes_hermetic(self) -> None:
        for route, expected_fragment in (
            ("/", "OBSERVATOIRE LIGUE DES CHAMPIONS"),
            ("/", "chart-lang-buttons"),
            ("/styles.css", "--top8"),
            ("/app.js", "renderRankPointsChart"),
            ("/app.js", "setChartLang"),
        ):
            status, raw = self._dispatch_request("GET", route)
            self.assertEqual(status, 200)
            self.assertIn(expected_fragment, raw.decode("utf-8"))

        # Ce test vérifie la route HTTP, pas la synchronisation réelle ni la pipeline
        # de 500 000 simulations : toutes les dépendances variables sont isolées.
        fake_schedule = {
            "played": [{"winner": "home"}],
            "remaining": [
                {
                    "p_home": 0.45,
                    "p_draw": 0.25,
                    "p_away": 0.30,
                    "home_imp": 0.12,
                    "away_imp": 0.08,
                }
            ],
        }
        with (
            patch.object(data, "today_date", return_value=date(2026, 11, 26)),
            patch.object(match_api, "get_match_state", return_value=match_api.static_match_state()),
            patch.object(
                web_server,
                "_source_status",
                return_value=[
                    {
                        "id": "clubelo",
                        "label": "ClubElo",
                        "available": True,
                        "folder": "champions_league/clubelo",
                    }
                ],
            ),
            patch.object(
                web_server,
                "_read_source_results",
                return_value=[{"team": team} for team in data.TEAMS],
            ),
            patch.object(web_server, "_schedule_payload", return_value=fake_schedule),
        ):
            status, raw = self._dispatch_request("GET", "/api/state?source=clubelo")

        self.assertEqual(status, 200)
        state = json.loads(raw.decode("utf-8"))
        self.assertEqual(state["active_source"], "clubelo")
        self.assertEqual(state["output_folder"], "champions_league/clubelo")
        self.assertEqual(state["matchday"], 5)
        self.assertEqual(state["calendar_matchday"], 5)
        self.assertEqual(state["next_matchday"], 6)
        self.assertEqual(state["calendar_date"], "2026-11-26")
        self.assertIsNone(state["matchday_in_progress"])
        self.assertEqual(len(state["teams"]), 36)
        self.assertEqual(len(state["played"]), 1)
        self.assertEqual(len(state["remaining"]), 1)
        self.assertIn(state["played"][0]["winner"], ("home", "draw", "away"))
        first_rem = state["remaining"][0]
        for key in ("p_home", "p_draw", "p_away", "home_imp", "away_imp"):
            self.assertIn(key, first_rem)
        self.assertAlmostEqual(first_rem["p_home"] + first_rem["p_draw"] + first_rem["p_away"], 1.0, places=2)

        bad_status, _ = self._dispatch_request("POST", "/api/simulate", {"source": "clubelo", "n_sims": 5})
        self.assertEqual(bad_status, 400)

        traversal_status, _ = self._dispatch_request("GET", "/outputs/../data/champions_league/elo.json")
        self.assertEqual(traversal_status, 403)

        for chart_route in (
            "/outputs/champions_league/clubelo/fr/classement_global.png",
            "/outputs/champions_league/clubelo/eng/classement_global.png",
            "/outputs/europa_league/clubelo/fr/classement_global.png",
        ):
            chart_status, chart_body = self._dispatch_request("GET", chart_route)
            self.assertEqual(chart_status, 200)
            self.assertTrue(chart_body.startswith(b"\x89PNG"))

    def test_write_remaining_matches_json(self) -> None:
        sim = simulation.simulate(n_sims=300, seed=42, elo=data.DEFAULT_ELO, elo_date="2026-11-22")
        imp = simulation.match_importance(sim)
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "matchs_restants.json"
            pipeline.write_remaining_matches_json(sim, imp, out_path)
            rows = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(len(rows), len(data.REMAINING))
            for row in rows:
                self.assertAlmostEqual(row["p_home"] + row["p_draw"] + row["p_away"], 1.0, places=3)
                self.assertGreaterEqual(row["home_imp"], 0.0)
                self.assertGreaterEqual(row["away_imp"], 0.0)
                self.assertGreaterEqual(row["home_worst_rank"], row["home_best_rank"])
                self.assertGreaterEqual(row["away_worst_rank"], row["away_best_rank"])

    def test_partial_matchday_nov24_played_nov25_remaining(self) -> None:
        """Simule les 9 matchs du 24 novembre (J5) joués et laisse les 9 du 25 novembre à venir."""
        rng = np.random.default_rng(20261124)
        nov24_fixtures = data.REMAINING[:9]
        nov25_and_rest = data.REMAINING[9:]

        simulated_nov24: list[tuple[str, str, int, int]] = []
        for home, away in nov24_fixtures:
            lh, la = simulation.lambdas_home(home, away, elo=data.DEFAULT_ELO)
            simulated_nov24.append((home, away, int(rng.poisson(float(lh))), int(rng.poisson(float(la)))))

        played_81 = list(data.PLAYED) + simulated_nov24
        self.assertEqual(len(played_81), 81)
        self.assertEqual(len(nov25_and_rest), 63)

        # 1. Invariants calendrier et statut d'avancement.
        self.assertTrue(data.check(played=played_81, remaining=nov25_and_rest))
        progress = data.matchday_progress(
            n_played=len(played_81),
            n_remaining=len(nov25_and_rest),
            today=date(2026, 11, 24),
        )
        self.assertEqual(progress["completed"], 4)
        self.assertEqual(progress["in_progress"], 5)
        self.assertEqual(progress["played_in_current"], 9)
        self.assertEqual(progress["total"], 8)
        self.assertEqual(progress["label"], "journée 5 en cours (9/18)")

        # 2. Classement intermédiaire : 18 équipes à 5 matchs joués, 18 à 4 matchs joués.
        table = simulation.current_table(played=played_81)
        self.assertEqual(sum(r["played"] == 5 for r in table), 18)
        self.assertEqual(sum(r["played"] == 4 for r in table), 18)

        # 3. Simulation Monte Carlo + indicateurs + export matchs restants.
        sim = simulation.simulate(
            n_sims=400,
            seed=42,
            elo=data.DEFAULT_ELO,
            elo_date="2026-11-24",
            played=played_81,
            remaining=nov25_and_rest,
        )
        self.assertEqual(sim["n_played"], 81)
        dist = simulation.rank_distribution(sim)
        np.testing.assert_allclose(dist.sum(axis=1), 1.0, atol=1e-9)
        imp = simulation.match_importance(sim)
        self.assertEqual(len(imp["PSG"]), 63)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            matches_json = tmp_dir / "matchs_restants.json"
            pipeline.write_remaining_matches_json(sim, imp, matches_json)
            rows = json.loads(matches_json.read_text(encoding="utf-8"))
            self.assertEqual(len(rows), 63)

            # Répartition exacte des journées : 9 restants en J5 (25 nov), puis 18 en J6, J7, J8.
            md_counts: dict[int, int] = {}
            for row in rows:
                md_counts[row["matchday"]] = md_counts.get(row["matchday"], 0) + 1
            self.assertEqual(md_counts, {5: 9, 6: 18, 7: 18, 8: 18})

            # 4. Payload calendrier web : J5 fusionne bien 9 joués + 9 à venir.
            schedule = web_server._schedule_payload("clubelo", played_src=played_81, remaining_src=nov25_and_rest)
            self.assertEqual(sum(m["matchday"] == 5 for m in schedule["played"]), 9)
            self.assertEqual(sum(m["matchday"] == 5 for m in schedule["remaining"]), 9)
            self.assertEqual(sum(m["matchday"] == 6 for m in schedule["remaining"]), 18)

            # 5. Libellé dynamique et rendu des visuels sans erreur.
            with patch.object(data, "today_date", return_value=date(2026, 11, 24)):
                self.assertIn("journée 5 en cours (9/18)", visualization._matchday_date_label(sim))
            visualization.team_card("Arsenal", sim, table, tmp_dir / "arsenal.png")
            visualization.team_points_card("PSG", sim, table, tmp_dir / "psg_pts.png")
            visualization.overview(sim, table, tmp_dir / "overview.png")
            for fname in ("arsenal.png", "psg_pts.png", "overview.png"):
                self.assertGreater((tmp_dir / fname).stat().st_size, 1000)


if __name__ == "__main__":
    unittest.main()
