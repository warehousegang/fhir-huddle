# Architecture

One direction, no loops. Each step keeps its input, so any later step can be rebuilt from an earlier one.

```mermaid
flowchart TB
    subgraph SRC ["1 · Source"]
        direction LR
        SEED["make seed"] --> BUNDLE["FHIR R4 Bundle<br/>(synthetic)"]
    end
    subgraph INGEST ["2 · Ingest"]
        direction LR
        LOAD["scripts/load.py"] -->|"store as received"| RAW[("raw_fhir_resources")]
        RAW -->|"normalize"| CLIN[("clinical tables<br/>patients, appointments,<br/>conditions, observations,<br/>encounters")]
        RAW -. "fix a mapping, re-run<br/>without calling the EHR" .-> CLIN
    end
    subgraph RULES ["3 · Rules"]
        direction LR
        CFG["rules/care_gaps.json<br/>(versioned)"] --> ENGINE["rules engine<br/>app/rules.py"] --> ITEMS[("huddle_items")]
    end
    subgraph SERVE ["4 · Serve"]
        direction LR
        API["FastAPI<br/>GET /huddle<br/>POST /items/{id}/done"] --> BOARD["huddle board<br/>app/static/"]
    end
    SRC --> INGEST --> RULES --> SERVE
    classDef store fill:#ecfdf5,stroke:#0f766e,color:#134e4a
    classDef step fill:#ffffff,stroke:#94a3b8,color:#0f172a
    class RAW,CLIN,ITEMS store
    class SEED,BUNDLE,LOAD,CFG,ENGINE,API,BOARD step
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

## Request flow

```mermaid
sequenceDiagram
    actor Staff
    participant Board as Huddle board
    participant API as FastAPI
    participant DB as SQLite
    Staff->>Board: Open the board
    Board->>API: GET /huddle?date=
    API->>API: Run the rules for that date (idempotent)
    API->>DB: Read huddle_items
    DB-->>API: Items for each appointment
    API-->>Board: Appointments with items
    Board-->>Staff: Show cards
    Staff->>Board: Tick an action
    Board->>API: POST /items/{id}/done
    API->>DB: Save the item as done
    API-->>Board: Updated item
```

## In production (not built)

Nothing below exists in this repo. It shows where the demo could go next.

```mermaid
---
title: "In production (not built)"
---
flowchart LR
    ADAPT["EHR adapters: athena, eClinicalWorks, Epic (not built)"]
    SMART["SMART Backend Services (not built)"]
    PULL["Nightly incremental pulls (not built)"]
    PG[("PostgreSQL (not built)")]
    RULES2["Same rules (not built)"]
    BOARD2["Huddle board (not built)"]
    WH[("Reporting warehouse (not built)")]
    ADAPT -->|"auth"| SMART
    SMART --> PULL
    PULL --> PG
    PG --> RULES2
    RULES2 --> BOARD2
    PG -->|"cross-clinic reporting"| WH
    classDef notbuilt stroke-dasharray: 5 5
    class ADAPT,SMART,PULL,PG,RULES2,BOARD2,WH notbuilt
```
