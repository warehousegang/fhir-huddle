# Architecture

One direction, no loops. Each step keeps its input, so any later step can be rebuilt from an earlier one.

```text
FHIR JSON  ->  raw table  ->  clinical tables  ->  rules  ->  huddle_items  ->  API  ->  board
```

1. **FHIR JSON**: a FHIR R4 Bundle (`data/fhir/demo_bundle.json`, synthetic, written by `make seed`).
2. **raw table**: `scripts/load.py` calls `app/ingest.py`, which stores every resource as received in
   `raw_fhir_resources`, keyed by resource type and id. Re-loading replaces rows by id.
3. **clinical tables**: the same step reads the raw resources and writes plain rows to `patients`,
   `appointments`, `conditions`, `observations` and `encounters`. Unusable resources are logged and skipped.
4. **rules**: `app/rules.py` reads `rules/care_gaps.json` and applies each rule to one patient on one date.
   Thresholds and codes come from the JSON, not from Python.
5. **huddle_items**: `app/huddle.py` runs the rules for every appointment on the clinic day and writes one
   row per (date, appointment, rule). Running it again adds no duplicates, and a `done` item stays done.
6. **API**: `app/api.py` serves `GET /huddle?date=YYYY-MM-DD` (runs the rules, returns appointments with
   their items) and `POST /items/{id}/done`.
7. **board**: `app/static/` holds a plain HTML, CSS and JavaScript page that calls the API and lets staff
   mark an action done.

The board only ever reads `huddle_items` through the API. Display names come from the raw JSON, so the
clinical tables hold no names.
