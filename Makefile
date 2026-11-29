.PHONY: lint typecheck test quality build

lint:
	uv run ruff check src tests
	uv run ruff format --check src tests

typecheck:
	uv run mypy

test:
	uv run pytest

quality: lint typecheck test

build:
	rm -rf dist
	uv build
