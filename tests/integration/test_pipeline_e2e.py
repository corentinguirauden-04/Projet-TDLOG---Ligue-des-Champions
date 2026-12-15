"""Tests d'intégration bout-en-bout pour `ldc.pipeline` (LDC et Europa League)."""

from __future__ import annotations

import csv
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from ldc import competitions, data, pipeline, visualization

# PNG 1x1 valide utilisé uniquement pour accélérer les graphiques secondaires (clubs 2..36).
_TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _turbo_secondary_charts(monkeypatch: pytest.MonkeyPatch, primary_team: str) -> None:
    """Conserve un rendu Matplotlib complet pour le 1er club, la 1re place et les vues globales."""
    real_team_card = visualization.team_card
    real_team_points = visualization.team_points_card
    real_team_thresh = visualization.team_points_thresholds_card
    real_team_imp = visualization.team_important_matches_card
    real_pos_card = visualization.position_points_card

    def _wrap_team(real_fn: Any) -> Any:
        def _inner(team: str, *args: Any, **kwargs: Any) -> None:
            path = Path(args[2])
            if team == primary_team:
                real_fn(team, *args, **kwargs)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(_TINY_PNG)

        return _inner

    def _wrap_pos(position: int, sim: dict[str, Any], path: Path | str, **kwargs: Any) -> None:
        if position == 1:
            real_pos_card(position, sim, path, **kwargs)
        else:
            p = Path(path)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(_TINY_PNG)

    monkeypatch.setattr(visualization, "team_card", _wrap_team(real_team_card))
    monkeypatch.setattr(visualization, "team_points_card", _wrap_team(real_team_points))
    monkeypatch.setattr(visualization, "team_points_thresholds_card", _wrap_team(real_team_thresh))
    monkeypatch.setattr(visualization, "team_important_matches_card", _wrap_team(real_team_imp))
    monkeypatch.setattr(visualization, "position_points_card", _wrap_pos)


def _isolate_competition(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    comp_id: str,
) -> competitions.CompetitionSpec:
    spec = competitions.get_competition(comp_id)
    out_root = tmp_path / "outputs" / comp_id
    elo_file = tmp_path / "data" / comp_id / "elo.json"
    elo_file.parent.mkdir(parents=True, exist_ok=True)
    if spec.elo_file.is_file():
        elo_file.write_text(spec.elo_file.read_text(encoding="utf-8"), encoding="utf-8")

    isolated = replace(
        spec,
        output_root=out_root,
        elo_file=elo_file,
        live_matches_file=tmp_path / "data" / comp_id / "live_matches.json",
        custom_elo_file=out_root / "manual" / "custom_elo.json",
    )
    monkeypatch.setitem(competitions.COMPETITIONS, spec.id, isolated)
    return isolated


@pytest.mark.integration
@pytest.mark.e2e
@pytest.mark.parametrize("comp_id", ["champions_league", "europa_league"])
def test_run_pipeline_generates_complete_tree_for_competition(
    comp_id: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`run_pipeline` génère CSV, JSON, et toute l'arborescence PNG pour LDC et UEL."""
    spec = _isolate_competition(tmp_path, monkeypatch, comp_id)
    _turbo_secondary_charts(monkeypatch, spec.teams[0])

    rc = pipeline.run_pipeline(
        source="manual",
        n_sims=100,
        no_refresh=True,
        languages=("fr",),
        competition=spec.id,
        refresh_matches=False,
    )
    assert rc == 0

    out_dir = spec.output_dir("manual")
    csv_path = out_dir / "probabilites_equipes.csv"
    json_path = out_dir / "matchs_restants.json"
    assert csv_path.is_file()
    assert json_path.is_file()

    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle, delimiter=";"))
    assert len(rows) == 36
    for row in rows:
        total_prob = (
            float(row["probabilite_top8"])
            + float(row["probabilite_barrages_9_24"])
            + float(row["probabilite_elimination_25_36"])
        )
        assert total_prob == pytest.approx(1.0, abs=1e-4)

    remaining_payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert len(remaining_payload) == len(spec.remaining)

    fr_dir = out_dir / "fr"
    assert (fr_dir / "classement_global.png").stat().st_size > 10_000
    assert (fr_dir / "seuils_points_top_8_16_24.png").stat().st_size > 10_000
    assert len(list((fr_dir / "classements").glob("*.png"))) == 36
    assert (fr_dir / "classements" / "1.png").stat().st_size > 5_000

    first_club_dir = fr_dir / "equipes" / pipeline.safe_filename(spec.teams[0])
    for chart_name in (
        "classement.png",
        "points.png",
        "seuils_points.png",
        "matchs_cles.png",
        "matchs_cles_top8.png",
        "matchs_cles_top24.png",
    ):
        assert (first_club_dir / chart_name).stat().st_size > 5_000


@pytest.mark.integration
def test_pipeline_cli_validation_and_europa_league_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Validation des arguments CLI (`pipeline.main`) et exécution sur Europa League."""
    spec_uel = _isolate_competition(tmp_path, monkeypatch, "europa_league")
    _turbo_secondary_charts(monkeypatch, spec_uel.teams[0])

    assert pipeline.main(["--n-sims", "0", "--no-refresh"]) == 2
    assert pipeline.main(["--source", "clubelo", "--elo-file", str(tmp_path / "x.json"), "--no-refresh"]) == 2
    assert pipeline.main(["--refresh-matches", "--no-refresh-matches"]) == 2

    custom_elo = tmp_path / "uel_custom.json"
    custom_elo.write_text(json.dumps(spec_uel.default_elo), encoding="utf-8")

    rc = pipeline.main(
        [
            "--competition",
            "uel",
            "--source",
            "manual",
            "--n-sims",
            "100",
            "--lang",
            "fr",
            "--no-refresh",
            "--no-refresh-matches",
            "--elo-file",
            str(custom_elo),
        ]
    )
    assert rc == 0
    assert (spec_uel.output_dir("manual") / "probabilites_equipes.csv").is_file()


@pytest.mark.integration
def test_pipeline_prompt_source_and_live_refresh_branches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Couvre `_prompt_source`, la synchro `match_api` dans `run_pipeline` et le repli offline."""
    from ldc import match_api

    monkeypatch.setattr("builtins.input", lambda _prompt="": "3")
    assert pipeline._prompt_source() == "manual"

    monkeypatch.setattr("builtins.input", lambda _prompt="": "invalide")
    with pytest.raises(ValueError, match="Source invalide"):
        pipeline._prompt_source()

    spec_uel = _isolate_competition(tmp_path, monkeypatch, "europa_league")
    _turbo_secondary_charts(monkeypatch, spec_uel.teams[0])
    data.write_elo_json(
        dict(spec_uel.default_elo),
        date="2026-12-14",
        source="beyondelo",
        path=spec_uel.elo_file,
    )

    # 1. Synchro live active (`has_external_data=True`) + source beyondelo locale réutilisée
    fake_state = match_api.static_match_state("europa_league")
    fake_state["has_external_data"] = True
    fake_state["provider"] = "UEFA.com"
    monkeypatch.setattr(match_api, "get_match_state", lambda force=False, competition="europa_league": dict(fake_state))

    rc_live = pipeline.run_pipeline(
        source="beyondelo",
        n_sims=100,
        no_refresh=True,
        languages=("fr",),
        competition="europa_league",
        refresh_matches=True,
    )
    assert rc_live == 0

    # 2. Échec de synchro (`has_external_data=False`, error set) -> repli local avec avertissement
    offline_state = match_api.static_match_state("europa_league")
    offline_state["error"] = "offline"
    monkeypatch.setattr(
        match_api,
        "get_match_state",
        lambda force=False, competition="europa_league": dict(offline_state),
    )
    rc_offline = pipeline.run_pipeline(
        source="beyondelo",
        n_sims=100,
        no_refresh=True,
        languages=("fr",),
        competition="europa_league",
        refresh_matches=True,
    )
    assert rc_offline == 0

    # 3. Liste de langues vide -> code retour 2
    assert pipeline.run_pipeline(source="manual", n_sims=100, languages=(), no_refresh=True) == 2
