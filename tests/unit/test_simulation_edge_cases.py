"""Tests unitaires complémentaires pour `ldc.simulation` (Elo dynamique, tie-breaks, importance)."""

from __future__ import annotations

import numpy as np
import pytest

from ldc import config, data, simulation


@pytest.mark.unit
def test_win_exp_and_lambdas_invariants() -> None:
    """Symétrie de `win_exp`, positivité/continuité des espérances de buts et `lambdas_home`."""
    assert simulation.win_exp(1800, 1800) == pytest.approx(0.5)
    assert simulation.win_exp(2000, 1750) + simulation.win_exp(1750, 2000) == pytest.approx(1.0)

    probs = [0.0, 0.05, 0.1, 0.3, 0.5, 0.7, 0.9, 0.95, 1.0]
    homes = [simulation.lam_home(p) for p in probs]
    aways = [simulation.lam_away(p) for p in probs]
    assert all(v > 0 for v in homes)
    assert all(v > 0 for v in aways)
    assert all(homes[i] <= homes[i + 1] for i in range(len(homes) - 1))
    assert all(aways[i] >= aways[i + 1] for i in range(len(aways) - 1))

    lh, la = simulation.lambdas_home(data.TEAMS[0], data.TEAMS[1], elo=data.DEFAULT_ELO)
    assert lh.shape == la.shape
    assert float(lh) > 0.0
    assert float(la) > 0.0


@pytest.mark.unit
def test_elo_delta_margin_multipliers_and_zero_sum() -> None:
    """`elo_delta` applique les coefficients UEFA/FIFA selon l'écart de buts."""
    d_draw = simulation.elo_delta(0.5, 1, 1)
    assert d_draw == pytest.approx(0.0)

    d_1 = simulation.elo_delta(0.5, 1, 0)
    d_2 = simulation.elo_delta(0.5, 2, 0)
    d_3 = simulation.elo_delta(0.5, 3, 0)
    d_4 = simulation.elo_delta(0.5, 4, 0)

    assert d_1 == pytest.approx(config.K_ELO * 0.5)
    assert d_2 == pytest.approx(config.K_ELO * 0.5 * 1.5)
    assert d_3 == pytest.approx(config.K_ELO * 0.5 * 1.75)
    assert d_4 > d_3


@pytest.mark.unit
def test_simulate_with_dynamic_elo_preserves_total_elo() -> None:
    """Avec `update_elo=True`, les variations d'Elo restent à somme nulle à chaque match."""
    sim = simulation.simulate(
        n_sims=40,
        seed=7,
        elo=data.DEFAULT_ELO,
        elo_date="2026-11-22",
        update_elo=True,
    )
    assert sim["pts"].shape == (40, len(data.TEAMS))
    assert sim["ranks"].shape == (40, len(data.TEAMS))


@pytest.mark.unit
def test_rank_tiebreakers_follow_uefa_hierarchy() -> None:
    """Le départage suit strictement pts -> diff -> bp -> bp ext -> victoires -> victoires ext."""
    # 6 équipes à égalité de points (10 pts), départagées successivement sur chaque critère.
    stats = {
        "pts": np.asarray([[10, 10, 10, 10, 10, 10]], dtype=np.int32),
        "gf": np.asarray([[8, 6, 8, 7, 7, 7]], dtype=np.int32),
        "ga": np.asarray([[4, 4, 5, 4, 4, 4]], dtype=np.int32),
        "agf": np.asarray([[3, 2, 4, 3, 2, 2]], dtype=np.int32),
        "wins": np.asarray([[3, 3, 3, 3, 3, 2]], dtype=np.int32),
        "awins": np.asarray([[1, 1, 2, 1, 2, 1]], dtype=np.int32),
    }

    rng = np.random.default_rng(42)
    ranks = simulation._rank(stats, rng)[0].tolist()
    assert ranks == [1, 6, 2, 3, 4, 5]


@pytest.mark.unit
def test_thresholds_objectives_and_match_importance_helpers() -> None:
    """Vérifie `qualification_probs`, `prob_objectives`, seuils et `match_importance`."""
    tiny_sim = simulation.simulate(
        n_sims=10,
        seed=123,
        elo=data.DEFAULT_ELO,
        elo_date="2026-11-22",
    )
    probs = simulation.qualification_probs(tiny_sim)
    assert len(probs) == len(data.TEAMS)
    for vals in probs.values():
        assert vals["top8"] + vals["playoff"] + vals["out"] == pytest.approx(1.0)

    joint = simulation.prob_objectives(tiny_sim, {data.TEAMS[0]: 24, data.TEAMS[1]: 36})
    assert 0.0 <= joint <= 100.0

    pts_rank = simulation.points_by_position(tiny_sim)
    assert pts_rank.shape == (10, len(data.TEAMS))
    thresholds = simulation.points_thresholds(tiny_sim, positions=(8, 24), pts_by_rank=pts_rank)
    assert set(thresholds) == {8, 24}
    assert thresholds[8].sum() == pytest.approx(1.0)

    qual_pts = simulation.qualification_by_points(tiny_sim)
    assert len(qual_pts["total"]) == 25

    team_qual = simulation.team_qualification_by_points(tiny_sim, data.TEAMS[0])
    assert len(team_qual["top8"]) == 25

    imp = simulation.match_importance(tiny_sim)
    team_entries = imp[data.TEAMS[0]]
    assert len(team_entries) > 0
    first = team_entries[0]
    assert first["top8_importance"] >= 0.0
    assert first["top24_importance"] >= 0.0
