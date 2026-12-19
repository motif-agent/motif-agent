.PHONY: setup lint typecheck test test-fast test-core test-core-alone test-sdk test-pack test-docs coverage quality build dist-check release-check mutation bench

# The core (src) and the packs (packs) may each be absent, so either half checks on its own.
SOURCES := $(wildcard src) tests scripts examples $(wildcard packs)
DOC_TESTS := tests/project/test_project_quick_start.py tests/project/test_project_readme_examples.py \
	tests/project/test_project_docs_packs.py tests/project/test_project_docs_recipes.py \
	tests/project/test_project_examples.py tests/project/test_project_guide_examples.py

setup:
	uv sync --frozen

lint:
	uv run ruff check $(SOURCES)
	uv run ruff format --check $(SOURCES)
	uv run python scripts/check_naming.py
	uv run python scripts/check_boundary.py
	uv run python scripts/check_shared.py
	uv run python scripts/check_style.py
	uv run python scripts/check_rules.py
	uv run python scripts/check_shape.py
	uv run python scripts/check_structure.py
	uv run python scripts/check_wording.py
	uv run python scripts/check_dead_code.py

typecheck:
	uv run mypy $(SOURCES)

test:
	uv run pytest -n auto --cov --cov-report=term --durations=10

test-fast:
	uv run pytest -q -n auto -p no:randomly

test-core:
	uv run pytest -q -n auto -p no:randomly tests

test-core-alone:
	uv sync --frozen --no-install-package tystio-packs
	uv run --no-sync pytest -q -n auto -p no:randomly tests --ignore=tests/project
	uv sync --frozen

test-sdk:
	uv run pytest -q -n auto -p no:randomly tests/sdk

test-pack:
	@test -n "$(PACK)" || { echo "usage: make test-pack PACK=<pack>, one of: $$(python3 scripts/test_pack.py --list)"; exit 2; }
	uv run python scripts/test_pack.py $(PACK)

test-docs:
	uv run pytest -q $(DOC_TESTS)
	uv run python guide/generator/build.py --check
	uv run python guide/generator/check_sources.py

coverage: test

quality: lint typecheck test

build:
	rm -rf dist
	uv build --all-packages -o dist

dist-check: build
	uv run --with 'twine==7.0.0' twine check --strict dist/*
	uv run python scripts/check_dist.py --extras --install

release-check: quality dist-check

mutation:
	rm -rf mutants
	uv run --with 'mutmut>=3.3' mutmut run
	uv run --with 'mutmut>=3.3' mutmut results

bench:
	uv run python scripts/bench_verification.py --quick
	uv run python scripts/bench_verification_extended.py --quick
