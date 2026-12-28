# The only commands agents may run are fmt, lint, test and seed (factory/run-agent.sh).
.PHONY: fmt lint test seed load run

fmt:
	uv run ruff check --fix --select I .
	uv run ruff format .

lint:
	uv run ruff check .
	uv run ruff format --check .

test:
	uv run pytest -q

# Writes data/fhir/demo_bundle.json (synthetic, fixed seed; FAC-203).
seed:
	uv run python scripts/seed_fhir.py

# Loads the bundle into SQLite (huddle.db, or $HUDDLE_DB; FAC-204).
load:
	uv run python scripts/load.py data/fhir/demo_bundle.json

run:
	uv run uvicorn app.main:app --port 8000
