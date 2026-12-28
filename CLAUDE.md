# fhir-huddle: Claude Code rules

`CLAUDE.md` and `AGENTS.md` hold the same rules. Agents read whichever one their tool loads.

## What this is

A morning care-gap huddle for a primary-care clinic. It loads synthetic FHIR R4 data into SQLite,
runs versioned care-gap rules for one clinic day, and shows the results on a board where staff mark
actions done. All data is synthetic: there is no real patient data anywhere in this repo.

## Stack

- Python 3.12 with uv. FastAPI app in `app/`, scripts in `scripts/`, care-gap rules as JSON in `rules/`,
  synthetic seed data in `data/fhir/`. SQLite from the standard library; no ORM, no database server.
- Board page: plain HTML, CSS and JavaScript in `app/static/`, served by FastAPI. No framework, no
  build step, no CDN.
- Tests: pytest in `tests/`. Lint and format: ruff.
- The nightly swarm lives in `factory/` and `.github/workflows/`. It picks Linear tickets labelled
  `agent-ready-fhir`. When the review blocks an agent PR, `autofix.yml` sends its must-fix findings
  back to an agent on the same branch, up to 2 rounds, then labels the PR and ticket `needs-human`.

## Commands

| Command | What it does |
| --- | --- |
| `make fmt` | Fix import order and formatting (ruff) |
| `make lint` | `ruff check .` and `ruff format --check .` |
| `make test` | `pytest -q` (no network) |
| `make seed` | Write the synthetic bundle to `data/fhir/demo_bundle.json` |
| `make load` | Load the bundle into SQLite (`huddle.db`, or `$HUDDLE_DB`) |
| `make run` | Start the app on http://localhost:8000 |

Full check before a PR: `make lint && make test`

## Rules

1. Keep PRs small: one ticket per PR.
2. A PR may change at most 400 code lines (additions + deletions). Tests (`*.test.*`, `*.spec.*`,
   `tests/**`), lock files (`package-lock.json`, `uv.lock`) and the generated seed data
   (`data/fhir/**`) are not counted. `factory/pr-size.ts` computes the number. Split work that is bigger.
3. Never edit a test's expected value to make it pass. If a test looks wrong, stop and ask a human.
4. Never touch the protected paths. Humans own them, and a PR that changes one always waits for a
   human merge: `CLAUDE.md` and `AGENTS.md` (anywhere, any case); anything under `.github/` or
   `factory/`; `docs/review-checklist.md`, `Makefile`, `pyproject.toml` and `uv.lock`.
   `factory/protected-paths.ts` is the source of truth for this list.
5. Only change files inside the ticket's allowed paths.
6. No secrets in code. Config comes from environment variables.
7. Write the failing test first, then the code.
8. Fill in the task contract in the PR, with evidence for each acceptance item.
9. Synthetic data only. Never add real names, real identifiers or data downloaded from the internet.
   Every random step takes a fixed seed, so the same command gives the same output.
10. Tests never use the network. Build test data in the test, or use small fixtures under `tests/`.
11. No new dependencies. Use what is already in `pyproject.toml` and the standard library.
12. Clinical thresholds and codes live in `rules/care_gaps.json`, never hard-coded in Python.
