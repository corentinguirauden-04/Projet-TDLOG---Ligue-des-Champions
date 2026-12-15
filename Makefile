# Paramètres par défaut (surchargeables en ligne de commande : `make run-uel N_SIMS=100000`)
COMPETITION ?= champions_league
SOURCE ?= clubelo
N_SIMS ?= 500000
LANG ?= all
HOST ?= 127.0.0.1
PORT ?= 8000

default: help

help:
	@echo "Cibles disponibles :"
	@echo "  make install           Synchronise l'environnement .venv via uv (dépendances + dev)"
	@echo "  make dev               Exécute typecheck, lint, test, check-format et check-js"
	@echo "  make typecheck         Vérifie le typage strict avec mypy"
	@echo "  make lint              Analyse le code avec ruff"
	@echo "  make check-format      Vérifie le formatage Python sans modifier les fichiers"
	@echo "  make format            Reformate les sources Python avec ruff"
	@echo "  make check-js          Vérifie la syntaxe JavaScript du frontend (node --check)"
	@echo "  make test              Exécute toute la suite de tests pytest"
	@echo "  make test-unit         Exécute uniquement les tests unitaires"
	@echo "  make test-integration  Exécute uniquement les tests d'intégration"
	@echo "  make test-cov          Exécute les tests avec rapport de couverture (>= 90 %)"
	@echo "  make sync-matches      Synchronise les résultats officiels UEFA (LDC & Europa League)"
	@echo "  make sync-elo          Met à jour les notes Elo (COMPETITION, SOURCE)"
	@echo "  make run-ldc           Lance la pipeline Ligue des Champions"
	@echo "  make run-uel           Lance la pipeline Europa League"
	@echo "  make run-web           Démarre l'observatoire web interactif (LDC & UEL)"
	@echo "  make clean             Supprime les caches locaux et artefacts temporaires"

# Installation et synchronisation de l'environnement virtuel géré par uv
install:
	uv sync --dev

# Cible principale de développement (inspirée de TDLOG-2627-TP2)
dev:
	$(MAKE) typecheck
	$(MAKE) lint
	$(MAKE) test
	$(MAKE) check-format
	$(MAKE) check-js

# Vérification des annotations de types
typecheck:
	$(MAKE) typecheck-mypy

typecheck-mypy:
	uv run mypy

# Analyse statique
lint:
	uv run ruff check .

# Formatage
check-format:
	uv run ruff format --check .

format:
	uv run ruff format .

# Validation syntaxique du JavaScript frontend
check-js:
	node --check web/app.js

# Tests et couverture
test:
	uv run pytest

test-unit:
	uv run pytest tests/unit tests/test_ldc.py tests/test_europa_league.py

test-integration:
	uv run pytest tests/integration

test-cov:
	uv run pytest --cov=ldc --cov-report=term-missing --cov-report=html

# Synchronisation des données & exécution des pipelines
sync-matches:
	uv run ldc-sync --competition all --force

sync-elo:
	uv run ldc-elo --competition $(COMPETITION) --source $(SOURCE)

run-ldc:
	uv run ldc --competition champions_league --source $(SOURCE) --n-sims $(N_SIMS) --lang $(LANG)

run-uel:
	uv run ldc --competition europa_league --source $(SOURCE) --n-sims $(N_SIMS) --lang $(LANG)

run-web:
	uv run ldc-web --host $(HOST) --port $(PORT)

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache htmlcov coverage.xml .coverage .coverage.*
	find src tests -type d -name "__pycache__" -exec rm -rf {} +

.PHONY: default help install dev typecheck typecheck-mypy lint check-format format check-js
.PHONY: test test-unit test-integration test-cov sync-matches sync-elo run-ldc run-uel run-web clean
