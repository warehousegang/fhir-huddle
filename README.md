# FHIR Huddle

A morning care-gap huddle for a primary-care clinic. It loads synthetic FHIR R4 data, runs versioned
care-gap rules for one clinic day, and shows a board where staff mark actions done. All data is
synthetic; there is no real patient data in this repo.

## Commands

- `make test`: run the tests
- `make lint`: check the code with ruff
- `make run`: start the app on http://localhost:8000 (try `/health`)
