"""Tests d'intégration HTTP live sur `ThreadingHTTPServer` et `LdcRequestHandler`."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from dataclasses import replace
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from ldc import competitions, match_api, pipeline, visualization, web_server

_TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _http_get(url: str) -> tuple[int, dict[str, str], bytes]:
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            headers = {k.lower(): v for k, v in resp.headers.items()}
            return int(resp.status), headers, resp.read()
    except urllib.error.HTTPError as exc:
        headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        return int(exc.code), headers, exc.read()


def _http_post_raw(url: str, body: bytes) -> tuple[int, dict[str, Any]]:
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return int(resp.status), json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        parsed: dict[str, Any] = {}
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = {"raw": raw}
        return int(exc.code), parsed


@pytest.mark.integration
@pytest.mark.security
def test_live_http_server_routes_multi_competition_and_security(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolated_runtime_caches: None,
) -> None:
    """Teste les routes HTTP GET/POST réelles, le switch LDC/UEL et le blocage path traversal."""
    del isolated_runtime_caches

    out_root = tmp_path / "outputs"
    out_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(web_server, "OUTPUTS_DIR", out_root)
    monkeypatch.setattr(web_server, "LIVE_AUTO_N_SIMS", 100)

    for comp_id in ("champions_league", "europa_league"):
        spec = competitions.get_competition(comp_id)
        comp_out = out_root / comp_id
        isolated_spec = replace(
            spec,
            output_root=comp_out,
            custom_elo_file=comp_out / "manual" / "custom_elo.json",
            live_matches_file=tmp_path / f"{comp_id}_live.json",
        )
        monkeypatch.setitem(competitions.COMPETITIONS, comp_id, isolated_spec)

    # Évite les appels réseau et limite la génération Matplotlib aux vues globales
    monkeypatch.setattr(
        match_api,
        "get_match_state",
        lambda force=False, competition="champions_league": match_api.static_match_state(competition),
    )

    def _stub_team(
        _team: str, _sim: dict[str, Any], _table: list[dict[str, Any]], path: Path | str, **_kw: Any
    ) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(_TINY_PNG)

    def _stub_pos(_pos: int, _sim: dict[str, Any], path: Path | str, **_kw: Any) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(_TINY_PNG)

    monkeypatch.setattr(visualization, "team_card", _stub_team)
    monkeypatch.setattr(visualization, "team_points_card", _stub_team)
    monkeypatch.setattr(visualization, "team_points_thresholds_card", _stub_team)
    monkeypatch.setattr(visualization, "team_important_matches_card", _stub_team)
    monkeypatch.setattr(visualization, "position_points_card", _stub_pos)

    real_run_pipeline = pipeline.run_pipeline

    def fast_fr_pipeline(**kwargs: Any) -> int:
        kwargs["languages"] = ("fr",)
        return real_run_pipeline(**kwargs)

    monkeypatch.setattr(pipeline, "run_pipeline", fast_fr_pipeline)

    server = ThreadingHTTPServer(("127.0.0.1", 0), web_server.LdcRequestHandler)
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"

    try:
        # 1. Assets statiques
        for route, expected_fragment in (
            ("/", b"OBSERVATOIRE LIGUE DES CHAMPIONS"),
            ("/styles.css", b"europa_league"),
            ("/app.js", b"activeCompetition"),
        ):
            status, _headers, payload = _http_get(f"{base}{route}")
            assert status == 200
            assert expected_fragment in payload

        # 2. Sécurité : blocage strict du path traversal et routes inconnues
        for traversal in ("/outputs/../pyproject.toml", "/outputs/%2e%2e/README.md"):
            status, _h, body = _http_get(f"{base}{traversal}")
            assert status in (403, 404)
            assert b"hatchling" not in body

        status_404, _h, _b = _http_get(f"{base}/route-inexistante")
        assert status_404 == 404

        status_post_404, _ = _http_post_raw(f"{base}/api/unknown", b"{}")
        assert status_post_404 == 404

        # 3. API état initial pour Europa League & validation erreur compétition inconnue
        status_bad_comp, _h, bad_comp_body = _http_get(f"{base}/api/state?competition=inconnu")
        assert status_bad_comp == 400
        assert "error" in json.loads(bad_comp_body.decode("utf-8"))

        status_uel, _h, uel_raw = _http_get(f"{base}/api/state?competition=uel")
        assert status_uel == 200
        uel_state = json.loads(uel_raw.decode("utf-8"))
        assert uel_state["active_competition"] == "europa_league"
        assert len(uel_state["manual_elo"]) == 36
        assert uel_state["competitions"][0]["id"] in ("champions_league", "europa_league")

        # 4. POST /api/simulate (erreurs validation puis succès Europa League custom)
        st_bad_json, _ = _http_post_raw(f"{base}/api/simulate", b"{not-json")
        assert st_bad_json == 400

        st_bad_nsims, _ = _http_post_raw(
            f"{base}/api/simulate",
            json.dumps({"competition": "uel", "source": "manual", "n_sims": 5}).encode("utf-8"),
        )
        assert st_bad_nsims == 400

        st_bad_elo, err_elo = _http_post_raw(
            f"{base}/api/simulate",
            json.dumps(
                {
                    "competition": "uel",
                    "source": "manual",
                    "n_sims": 100,
                    "custom_elo": {"Lyon": 9999},
                }
            ).encode("utf-8"),
        )
        assert st_bad_elo == 400
        assert err_elo["ok"] is False

        uel_spec = competitions.get_competition("europa_league")
        custom_map = dict(uel_spec.default_elo)
        custom_map["Lyon"] = 2100

        st_sim, sim_resp = _http_post_raw(
            f"{base}/api/simulate",
            json.dumps(
                {
                    "competition": "europa_league",
                    "source": "manual",
                    "n_sims": 100,
                    "custom_elo": custom_map,
                }
            ).encode("utf-8"),
        )
        assert st_sim == 200
        assert sim_resp["ok"] is True
        assert sim_resp["competition"] == "europa_league"
        assert sim_resp["manual_elo"]["Lyon"] == 2100
        assert len(sim_resp["teams"]) == 36

        # 5. Accès HTTP réel au classement global PNG généré par Matplotlib dans /outputs/europa_league/manual/
        st_png, hdr_png, png_bytes = _http_get(f"{base}/outputs/europa_league/manual/fr/classement_global.png")
        assert st_png == 200
        assert "image/png" in hdr_png.get("content-type", "")
        assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
        assert len(png_bytes) > 10_000

        # 6. GET /api/state?competition=europa_league après simulation reflète la source manual dispo
        st_uel_after, _h, uel_after_raw = _http_get(f"{base}/api/state?competition=europa_league")
        assert st_uel_after == 200
        uel_after = json.loads(uel_after_raw.decode("utf-8"))
        manual_src = next(item for item in uel_after["sources"] if item["id"] == "manual")
        assert manual_src["available"] is True
        assert len(uel_after["teams"]) == 36

        # 7. POST /api/reset-manual restaure les Elo par défaut et validation d'erreurs POST
        st_list_body, _ = _http_post_raw(f"{base}/api/simulate", b"[]")
        assert st_list_body == 400

        st_bad_nsims_str, _ = _http_post_raw(
            f"{base}/api/simulate",
            json.dumps({"competition": "uel", "source": "manual", "n_sims": "abc"}).encode("utf-8"),
        )
        assert st_bad_nsims_str == 400

        st_bad_source, _ = _http_post_raw(
            f"{base}/api/simulate",
            json.dumps({"competition": "uel", "source": "inconnue", "n_sims": 100}).encode("utf-8"),
        )
        assert st_bad_source == 400

        st_bad_comp_post, _ = _http_post_raw(
            f"{base}/api/simulate",
            json.dumps({"competition": "conf", "source": "manual", "n_sims": 100}).encode("utf-8"),
        )
        assert st_bad_comp_post == 400

        st_reset, reset_resp = _http_post_raw(
            f"{base}/api/reset-manual",
            json.dumps({"competition": "europa_league"}).encode("utf-8"),
        )
        assert st_reset == 200
        assert reset_resp["ok"] is True
        assert reset_resp["manual_elo"]["Lyon"] == uel_spec.default_elo["Lyon"]

        # 8. Déclenchement `auto_updated` sur `GET /api/state` quand `has_external_data=True`
        ext_state = match_api.static_match_state("europa_league")
        ext_state["has_external_data"] = True
        ext_state["connected"] = True
        ext_state["provider"] = "UEFA.com"
        ext_state["signature"] = "sig-live-1"
        h_live, a_live = uel_spec.remaining[0]
        ext_state["live"] = [{"home": h_live, "away": a_live, "status": "LIVE", "score_home": 1, "score_away": 0}]
        monkeypatch.setattr(
            match_api,
            "get_match_state",
            lambda force=False, competition="champions_league": dict(ext_state),
        )

        st_auto, _h, auto_raw = _http_get(f"{base}/api/state?competition=europa_league&source=manual")
        assert st_auto == 200
        auto_json = json.loads(auto_raw.decode("utf-8"))
        assert auto_json["live_sync"]["auto_updated"] is True
        assert auto_json["live_sync"]["live_matches"] == 1

        # Démarrage à froid simulé : `matchs_restants.json` déjà à jour évite le recalcul
        web_server.reset_state_for_tests()
        ext_state["signature"] = "sig-live-2"
        st_cold, _h, cold_raw = _http_get(f"{base}/api/state?competition=europa_league&source=manual")
        assert st_cold == 200
        assert json.loads(cold_raw.decode("utf-8"))["live_sync"]["auto_updated"] is False

        # 9. Échec pipeline sur POST /api/simulate -> HTTP 502 BAD_GATEWAY
        monkeypatch.setattr(pipeline, "run_pipeline", lambda **_kw: 1)
        st_502, err_502 = _http_post_raw(
            f"{base}/api/simulate",
            json.dumps({"competition": "europa_league", "source": "manual", "n_sims": 100}).encode("utf-8"),
        )
        assert st_502 == 502
        assert err_502["ok"] is False
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
