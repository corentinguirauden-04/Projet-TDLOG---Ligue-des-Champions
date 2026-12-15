"""Tests unitaires de configuration, chargement .env et sécurité des secrets."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

from ldc import config


@pytest.mark.unit
@pytest.mark.security
def test_load_dotenv_parses_quotes_comments_and_override(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Vérifie le parseur .env natif (export, guillemets, commentaires, override)."""
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "# Commentaire de tête",
                "   ",
                "LIGNE_SANS_EGAL",
                "export FOO_TEST='valeur_simple'",
                'BAR_TEST="valeur double"',
                "BAZ_TEST=brut # commentaire inline",
                'QUOTED_HASH="abc#def"',
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("FOO_TEST", "deja_presente")
    monkeypatch.delenv("BAR_TEST", raising=False)
    monkeypatch.delenv("BAZ_TEST", raising=False)
    monkeypatch.delenv("QUOTED_HASH", raising=False)

    loaded_no_override = config._load_dotenv(env_file, override=False)
    assert loaded_no_override["FOO_TEST"] == "valeur_simple"
    assert os.environ["FOO_TEST"] == "deja_presente"
    assert os.environ["BAR_TEST"] == "valeur double"
    assert os.environ["BAZ_TEST"] == "brut"
    assert os.environ["QUOTED_HASH"] == "abc#def"

    config._load_dotenv(env_file, override=True)
    assert os.environ["FOO_TEST"] == "valeur_simple"


@pytest.mark.unit
@pytest.mark.security
def test_load_dotenv_missing_file_returns_empty(tmp_path: Path) -> None:
    """Un fichier .env inexistant doit retourner un dictionnaire vide sans erreur."""
    assert config._load_dotenv(tmp_path / "absent.env") == {}


@pytest.mark.unit
@pytest.mark.security
def test_api_key_accessors_read_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Les accesseurs lisent dynamiquement les variables d'environnement configurées."""
    monkeypatch.setenv("BEYONDELO_API_KEY", "  test_beyondelo_key  ")
    monkeypatch.setenv("FOOTBALL_DATA_API_TOKEN", "  test_fd_token  ")

    assert config.get_beyondelo_api_key() == "test_beyondelo_key"
    assert config.get_football_data_api_token() == "test_fd_token"


@pytest.mark.unit
@pytest.mark.security
def test_env_example_and_gitignore_protect_secrets() -> None:
    """Vérifie la présence de .env.example sans secret et les règles .gitignore."""
    env_example = config.ROOT_DIR / ".env.example"
    assert env_example.is_file()
    example_text = env_example.read_text(encoding="utf-8")
    assert "BEYONDELO_API_KEY=" in example_text
    assert "FOOTBALL_DATA_API_TOKEN=" in example_text

    gitignore_text = (config.ROOT_DIR / ".gitignore").read_text(encoding="utf-8")
    for expected_pattern in (
        ".env",
        ".env.*",
        "!.env.example",
        ".venv/",
        ".uv/",
        ".coverage",
        "htmlcov/",
        "data/*/live_matches.json",
        "outputs/*/manual/custom_elo.json",
    ):
        assert expected_pattern in gitignore_text


@pytest.mark.unit
@pytest.mark.security
def test_no_hardcoded_api_secrets_in_git_tracked_files() -> None:
    """Scanne tous les fichiers suivis par Git pour garantir l'absence de secrets publics."""
    raw = subprocess.check_output(
        ["git", "ls-files", "-z"],
        cwd=config.ROOT_DIR,
    )
    tracked_paths = [p for p in raw.decode("utf-8").split("\x00") if p]
    secret_pattern = re.compile(r"\bbe_[A-Za-z0-9_-]{20,}\b")

    offenders: list[str] = []
    for rel in tracked_paths:
        if rel.endswith((".png", ".jpg", ".jpeg", ".ico", ".webp", ".woff2")):
            continue
        full = config.ROOT_DIR / rel
        if not full.is_file():
            continue
        content = full.read_text(encoding="utf-8", errors="ignore")
        if secret_pattern.search(content):
            offenders.append(rel)

    assert offenders == [], f"Secret potentiel détecté dans les fichiers suivis : {offenders}"
