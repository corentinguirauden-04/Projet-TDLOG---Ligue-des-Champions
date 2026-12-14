"""Tests unitaires pour `ldc.visualization` (thèmes LDC/UEL, formats dates, cartes PNG)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from ldc import competitions, simulation, visualization


@pytest.mark.unit
def test_themes_for_champions_league_and_europa_league() -> None:
    """Vérifie la résolution des thèmes et la séparation chromatique LDC vs Europa League."""
    assert visualization.get_theme("champions_league") == visualization.LDC_THEME
    assert visualization.get_theme("ldc") == visualization.LDC_THEME
    assert visualization.get_theme("europa_league") == visualization.UEL_THEME
    assert visualization.get_theme("uel") == visualization.UEL_THEME
    assert visualization.get_theme("el") == visualization.UEL_THEME
    assert visualization.get_theme("inconnu") == visualization.LDC_THEME

    assert visualization.LDC_THEME.accent != visualization.UEL_THEME.accent
    assert visualization.LDC_THEME.brand_tag is None
    assert visualization.UEL_THEME.brand_tag == "UEFA EUROPA LEAGUE · 2026–27"


@pytest.mark.unit
def test_date_formatting_and_pct_helpers() -> None:
    """Formatage des dates FR/EN (ordinaux inclus) et pourcentages lisibles."""
    import datetime as dt

    assert visualization._format_fr_date("2026-12-01") == "1er décembre 2026"
    assert str(dt.date.today().year) in visualization._format_fr_date("pas-une-date")
    assert visualization._format_en_date("2026-12-01") == "1 December 2026"
    assert visualization._format_en_date("2026-12-11") == "11 December 2026"
    assert str(dt.date.today().year) in visualization._format_en_date("invalid")

    assert visualization.pct(0.0) == "0.0 %"
    assert visualization.pct(0.0004) == "<0.1 %"
    assert visualization.pct(0.5) == "50.0 %"
    assert visualization.pct(0.9997) == ">99.9 %"
    assert visualization.pct(1.0, lang="eng") == "100.0%"


@pytest.mark.unit
def test_europa_league_visualizations_and_threshold_branches(
    tmp_path: Path,
    uel_sim_fast: dict[str, Any],
) -> None:
    """Génère les visuels Europa League (FR/EN) et valide les branches KPI/erreurs."""
    uel = competitions.get_competition("europa_league")
    table = simulation.current_table(played=uel.played, teams=uel.teams)
    leader = str(table[0]["team"])
    tail = str(table[-1]["team"])
    objectives = {leader: 8, str(table[10]["team"]): 24}

    for lang in ("fr", "eng"):
        out_leader = tmp_path / f"thresh_leader_{lang}.png"
        out_tail = tmp_path / f"thresh_tail_{lang}.png"
        out_obj = tmp_path / f"objectives_{lang}.png"
        visualization.team_points_thresholds_card(leader, uel_sim_fast, table, out_leader, lang=lang)
        visualization.team_points_thresholds_card(tail, uel_sim_fast, table, out_tail, lang=lang)
        visualization.objectives_card(uel_sim_fast, objectives, out_obj, lang=lang)

        assert out_leader.stat().st_size > 5_000
        assert out_tail.stat().st_size > 5_000
        assert out_obj.stat().st_size > 5_000

    with pytest.raises(ValueError, match="Métrique"):
        visualization.team_important_matches_card(
            leader,
            uel_sim_fast,
            table,
            tmp_path / "bad.png",
            metric="invalid_metric",
        )
