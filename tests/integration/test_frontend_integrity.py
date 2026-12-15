"""Tests de contrat frontend : syntaxe JS, cohérence DOM HTML/JS et parité des thèmes CSS."""

from __future__ import annotations

import re
import shutil
import subprocess

import pytest

from ldc import config


@pytest.mark.integration
def test_frontend_js_syntax_and_dom_ids_contract() -> None:
    """Vérifie `node --check web/app.js` et que chaque ID DOM utilisé existe dans `web/index.html`."""
    app_js_path = config.WEB_DIR / "app.js"
    index_html_path = config.WEB_DIR / "index.html"

    node_bin = shutil.which("node")
    assert node_bin is not None, "Node.js doit être disponible pour valider web/app.js"
    syntax = subprocess.run(
        [node_bin, "--check", str(app_js_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert syntax.returncode == 0, syntax.stderr

    app_js = app_js_path.read_text(encoding="utf-8")
    index_html = index_html_path.read_text(encoding="utf-8")

    js_ids = set(re.findall(r'getElementById\(["\']([^"\']+)["\']\)', app_js))
    html_ids = set(re.findall(r'\bid=["\']([^"\']+)["\']', index_html))

    assert len(js_ids) >= 30
    missing = sorted(js_ids - html_ids)
    assert missing == [], f"IDs DOM référencés dans app.js mais absents de index.html : {missing}"

    assert "OBSERVATOIRE LIGUE DES CHAMPIONS" in index_html
    assert 'id="competition-switcher"' in index_html
    assert 'data-competition="champions_league"' in index_html
    assert 'data-competition="europa_league"' in index_html


@pytest.mark.integration
def test_frontend_css_theme_tokens_parity() -> None:
    """Vérifie que `html[data-competition=\"europa_league\"]` redéfinit toute la charte visuelle."""
    styles_css = (config.WEB_DIR / "styles.css").read_text(encoding="utf-8")

    root_match = re.search(r":root\s*\{([^}]*)\}", styles_css)
    uel_match = re.search(r'html\[data-competition="europa_league"\]\s*\{([^}]*)\}', styles_css)
    assert root_match is not None
    assert uel_match is not None

    root_vars = set(re.findall(r"(--[a-z0-9-]+)\s*:", root_match.group(1)))
    uel_vars = set(re.findall(r"(--[a-z0-9-]+)\s*:", uel_match.group(1)))

    color_theme_tokens = {tok for tok in root_vars if not tok.startswith("--radius-")}
    assert color_theme_tokens - uel_vars == set(), (
        f"Variables CSS manquantes dans le thème Europa League : {sorted(color_theme_tokens - uel_vars)}"
    )
    assert "#ff6b00" in uel_match.group(1).lower()
