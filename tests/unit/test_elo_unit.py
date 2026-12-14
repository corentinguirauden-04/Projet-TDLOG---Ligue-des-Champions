"""Tests unitaires hermétiques pour `ldc.elo` (parsing HTML/CSV, APIs, CLI)."""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from ldc import competitions, data, elo


class _DummyHTTPResponse:
    """Réponse HTTP minimale simulant un flux urllib."""

    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _DummyHTTPResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        return None


@pytest.mark.unit
def test_to_float_and_extract_records_from_html_variants() -> None:
    """Extraction Elo depuis JSON script, Vega chart, ou tableau HTML."""
    assert elo._to_float("1 850,5") == pytest.approx(1850.5)
    assert elo._to_float("N/A") is None
    assert elo._to_float(True) is None

    js_html = '<script>var elo_data = [{"club": "Paris SG", "elo": 1950}, {"club": "Lyon", "elo": "1820"}];</script>'
    records, mode = elo.extract_records_from_html(js_html)
    assert "scripts=1" in mode
    assert "lignes Club/Elo=2" in mode
    assert ("Paris SG", 1950.0) in records
    assert ("Lyon", 1820.0) in records

    vega_payload = json.dumps({"datasets": {"src": [{"Club": "Monaco", "Elo": 1790}]}})
    vega_html = f'<script type="application/json">{vega_payload}</script>'
    records_vega, mode_vega = elo.extract_records_from_html(vega_html)
    assert "scripts=1" in mode_vega
    assert ("Monaco", 1790.0) in records_vega

    table_html = """
    <html><body><table>
      <tr><th>Club</th><th>Elo</th></tr>
      <tr><td>Arsenal</td><td>1999</td></tr>
      <tr><td>Bologna</td><td>1712</td></tr>
    </table></body></html>
    """
    records_tbl, mode_tbl = elo.extract_records_from_html(table_html)
    assert "tableaux HTML=1" in mode_tbl
    assert ("Arsenal", 1999.0) in records_tbl

    empty_records, empty_mode = elo.extract_records_from_html("<html><body><p>vide</p></body></html>")
    assert empty_records == []
    assert "lignes Club/Elo=0" in empty_mode


@pytest.mark.unit
def test_match_project_teams_for_ucl_and_uel() -> None:
    """Le rapprochement fonctionne pour les noms ClubElo de LDC et d'Europa League."""
    uel = competitions.get_competition("europa_league")
    records = [("Lyon", 1812.4), ("Juventus", 1844.6), ("Marseille", 1780.1)]
    matched, missing, _unknown = elo.match_project_teams(records, club_names=uel.clubelo_names)
    assert matched["Lyon"] == 1812
    assert matched["Juventus"] == 1845
    assert matched["Marseille"] == 1780
    assert len(missing) == 33


@pytest.mark.unit
def test_read_html_file_encodings_and_find_local_html(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Lecture utf-8-sig / cp1252 et découverte de fichiers HTML locaux."""
    ranking = tmp_path / "clubelo_ranking.html"
    ranking.write_bytes("\ufeff<html>Montréal</html>".encode())
    assert "Montréal" in elo._read_html_file(ranking)

    extra = tmp_path / "clubelo_extra.html"
    extra.write_bytes("<html>Saint-Étienne</html>".encode("cp1252"))
    assert "Saint-Étienne" in elo._read_html_file(extra)

    (tmp_path / "clubelo_debug.html").write_text("<html>ignored</html>", encoding="utf-8")

    monkeypatch.setattr(elo, "CLUBELO_HTML_FILE", ranking)
    monkeypatch.setattr(elo, "DATA_DIR", tmp_path)
    monkeypatch.setattr(elo, "ROOT_DIR", tmp_path)
    found = elo._find_local_html_files()
    assert found == [ranking, extra]


@pytest.mark.unit
def test_fetch_api_clubelo_fallback_and_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    """ClubElo tente HTTPS puis HTTP, valide le CSV et échoue proprement si tout bloque."""
    csv_body = b"Rank,Club,Country,Level,Elo,From,To\n1,Arsenal,ENG,1,1995.2,2026-01-01,2026-12-31\n"

    def fake_https_then_http(req: Any, timeout: int = 4) -> _DummyHTTPResponse:
        del timeout
        if req.full_url.startswith("https://"):
            raise RuntimeError("TLS bloqué")
        return _DummyHTTPResponse(csv_body)

    monkeypatch.setattr(urllib.request, "urlopen", fake_https_then_http)
    csv_text = elo._fetch_api_clubelo("2026-12-14")
    assert "Arsenal,ENG,1,1995.2" in csv_text
    assert ("Arsenal", 1995.2) in elo._parse_csv(csv_text)

    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda _req, timeout=4: _DummyHTTPResponse(b"<html>not a csv</html>"),
    )
    with pytest.raises(RuntimeError, match="API indisponible"):
        elo._fetch_api_clubelo("2026-12-14")


@pytest.mark.unit
def test_fetch_api_beyondelo_requires_key_and_parses_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """BeyondElo exige `BEYONDELO_API_KEY` et convertit sa réponse JSON en CSV."""
    monkeypatch.setenv("BEYONDELO_API_KEY", "")
    with pytest.raises(RuntimeError, match="BEYONDELO_API_KEY"):
        elo._fetch_api_beyondelo("2026-12-14")

    monkeypatch.setenv("BEYONDELO_API_KEY", "secret_test_key")
    payload = json.dumps(
        {
            "date": "2026-12-14",
            "data": [
                {"name": "Lyon", "elo": 1820.4},
                {"name": "Lille", "elo": 1805.7},
            ],
        }
    ).encode("utf-8")

    def fake_urlopen(req: Any, timeout: int = 20) -> _DummyHTTPResponse:
        del timeout
        assert req.headers.get("X-api-key") == "secret_test_key"
        return _DummyHTTPResponse(payload)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    csv_text = elo._fetch_api_beyondelo("2026-12-14")
    assert "Club,Elo" in csv_text
    records = elo._parse_csv(csv_text)
    assert ("Lyon", 1820.4) in records
    assert ("Lille", 1805.7) in records


@pytest.mark.unit
def test_fetch_and_save_elo_fallback_and_cli(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sauvegarde Elo avec repli partiel `default_elo`, erreur 0 club, et CLI `elo.main`."""
    out_json = tmp_path / "elo.json"
    html_file = tmp_path / "ranking.html"
    html_file.write_text(
        '<script>var elo_data = [{"club": "Lyon", "elo": 1842}];</script>',
        encoding="utf-8",
    )
    monkeypatch.setattr(elo, "_fetch_api_clubelo", lambda _date: (_ for _ in ()).throw(RuntimeError("offline")))

    uel = competitions.get_competition("europa_league")
    rc = elo.fetch_and_save_elo(
        source="clubelo",
        date=data.today_date().isoformat(),
        no_download=True,
        html_files=[html_file],
        club_names=uel.clubelo_names,
        default_elo=uel.default_elo,
        elo_file=out_json,
    )
    assert rc == 0
    saved = json.loads(out_json.read_text(encoding="utf-8"))
    assert saved["elo"]["Lyon"] == 1842
    assert len(saved["elo"]) == 36

    # Aucun club correspondant dans une page HTML vide -> code de retour 1
    empty_html = tmp_path / "empty.html"
    empty_html.write_text("<html><body>rien</body></html>", encoding="utf-8")
    rc_empty = elo.fetch_and_save_elo(
        source="clubelo",
        date=data.today_date().isoformat(),
        no_download=True,
        html_files=[empty_html],
        club_names=uel.clubelo_names,
        default_elo=uel.default_elo,
        elo_file=out_json,
    )
    assert rc_empty == 1

    # Date historique avec échec API -> ne pas substituer avec HTML live
    empty_dir = tmp_path / "empty_data"
    empty_dir.mkdir()
    monkeypatch.setattr(elo, "CLUBELO_HTML_FILE", empty_dir / "absent.html")
    monkeypatch.setattr(elo, "DATA_DIR", empty_dir)
    monkeypatch.setattr(elo, "ROOT_DIR", empty_dir)
    rc_hist = elo.fetch_and_save_elo(
        source="clubelo",
        date="2020-01-01",
        no_download=True,
        html_files=None,
        club_names=uel.clubelo_names,
        default_elo=uel.default_elo,
        elo_file=out_json,
    )
    assert rc_hist == 1

    # CLI `elo.main` vers une copie isolée d'elo.json
    cli_out = tmp_path / "cli_uel_elo.json"
    from dataclasses import replace

    monkeypatch.setitem(
        competitions.COMPETITIONS,
        "europa_league",
        replace(uel, elo_file=cli_out),
    )
    monkeypatch.setattr(elo, "_fetch_api_clubelo", lambda _date: "Club,Elo\nLyon,1860\nJuventus,1870\n")
    cli_rc = elo.main(["--competition", "uel", "--source", "clubelo"])
    assert cli_rc == 0
    cli_elo = json.loads(cli_out.read_text(encoding="utf-8"))["elo"]
    assert cli_elo["Lyon"] == 1860
    assert cli_elo["Juventus"] == 1870


@pytest.mark.unit
def test_download_clubelo_html_and_beyondelo_source(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Téléchargement HTML ClubElo atomique, rejet si vide, et sauvegarde source `beyondelo`."""
    html_dest = tmp_path / "ranking_downloaded.html"
    valid_html = b'<script>var elo_data = [{"club": "Arsenal", "elo": 2010}];</script>'
    monkeypatch.setattr(urllib.request, "urlopen", lambda _req, timeout=15: _DummyHTTPResponse(valid_html))

    summary = elo._download_clubelo_html(html_dest)
    assert "lignes Club/Elo=1" in summary
    assert html_dest.is_file()

    monkeypatch.setattr(urllib.request, "urlopen", lambda _req, timeout=15: _DummyHTTPResponse(b"<html>vide</html>"))
    with pytest.raises(ValueError, match="Aucune donnée Club/Elo"):
        elo._download_clubelo_html(html_dest)

    beyond_out = tmp_path / "beyond_elo.json"
    monkeypatch.setattr(elo, "_fetch_api_beyondelo", lambda _d: "Club,Elo\nLyon,1850\nRennes,1760\n")
    uel = competitions.get_competition("europa_league")
    rc = elo.fetch_and_save_elo(
        source="beyondelo",
        date="2026-12-14",
        club_names=uel.clubelo_names,
        default_elo=uel.default_elo,
        elo_file=beyond_out,
    )
    assert rc == 0
    assert json.loads(beyond_out.read_text(encoding="utf-8"))["elo"]["Lyon"] == 1850

    monkeypatch.setattr(elo, "_fetch_api_beyondelo", lambda _d: (_ for _ in ()).throw(RuntimeError("api err")))
    rc_fail = elo.fetch_and_save_elo(
        source="beyondelo",
        date="2026-12-14",
        club_names=uel.clubelo_names,
        default_elo=uel.default_elo,
        elo_file=beyond_out,
    )
    assert rc_fail == 1


@pytest.mark.unit
def test_fetch_and_save_elo_auto_html_download_fallback_and_hist_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Quand l'API ClubElo échoue avec `no_download=False`, bascule HTML automatique."""
    uel = competitions.get_competition("europa_league")
    dest_html = tmp_path / "clubelo_ranking.html"
    dest_elo = tmp_path / "elo_auto.json"

    monkeypatch.setattr(elo, "CLUBELO_HTML_FILE", dest_html)
    monkeypatch.setattr(elo, "DATA_DIR", tmp_path)
    monkeypatch.setattr(elo, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(elo, "_fetch_api_clubelo", lambda _d: (_ for _ in ()).throw(RuntimeError("api down")))
    monkeypatch.setattr(
        elo,
        "_download_clubelo_html",
        lambda path=dest_html: (
            Path(path).write_text('<script>var elo_data = [{"club": "Lyon", "elo": 1833}];</script>', encoding="utf-8"),
            "ok",
        )[1],
    )

    rc = elo.fetch_and_save_elo(
        source="clubelo",
        date=data.today_date().isoformat(),
        no_download=False,
        club_names=uel.clubelo_names,
        default_elo=uel.default_elo,
        elo_file=dest_elo,
    )
    assert rc == 0
    assert json.loads(dest_elo.read_text(encoding="utf-8"))["elo"]["Lyon"] == 1833

    # Si téléchargement impossible et aucun HTML local disponible -> retourne 1
    empty_dir = tmp_path / "no_html_dir"
    empty_dir.mkdir()
    monkeypatch.setattr(elo, "CLUBELO_HTML_FILE", empty_dir / "missing.html")
    monkeypatch.setattr(elo, "DATA_DIR", empty_dir)
    monkeypatch.setattr(elo, "ROOT_DIR", empty_dir)
    monkeypatch.setattr(elo, "_download_clubelo_html", lambda _p: (_ for _ in ()).throw(RuntimeError("dl fail")))
    rc_missing = elo.fetch_and_save_elo(
        source="clubelo",
        date=data.today_date().isoformat(),
        no_download=False,
        club_names=uel.clubelo_names,
        default_elo=uel.default_elo,
        elo_file=dest_elo,
    )
    assert rc_missing == 1

    # Date historique avec no_download=False -> refus de bascule HTML et retour 1
    rc_hist = elo.fetch_and_save_elo(
        source="clubelo",
        date="2020-01-01",
        no_download=False,
        club_names=uel.clubelo_names,
        default_elo=uel.default_elo,
        elo_file=dest_elo,
    )
    assert rc_hist == 1
