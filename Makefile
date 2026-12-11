.PHONY: lint typecheck test test-fast coverage quality build dist-check release-check mutation bench

# The core (src) and the packs (packs) may each be absent, so either half checks on its own.
SOURCES := $(wildcard src) tests scripts $(wildcard packs)

lint:
	uv run ruff check $(SOURCES)
	uv run ruff format --check $(SOURCES)
	uv run python scripts/check_naming.py
	uv run python scripts/check_boundary.py
	uv run python scripts/check_shared.py
	uv run python scripts/check_style.py
	uv run python scripts/check_rules.py
	uv run python scripts/check_shape.py
	uv run python scripts/check_wording.py
	uv run python scripts/check_dead_code.py

typecheck:
	uv run mypy $(SOURCES)

test:
	uv run pytest --cov --cov-report=term --durations=10

test-fast:
	uv run pytest -q -n auto -p no:randomly

coverage: test

quality: lint typecheck test

build:
	rm -rf dist
	uv build -o dist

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
