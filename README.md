# FHIR Huddle

## What it does

FHIR Huddle loads synthetic FHIR R4 data into SQLite and runs versioned care-gap rules for one clinic day.
A board lists that day's appointments with the open gaps for each patient, and staff mark each action done.

![The huddle board for the demo day, 2027-01-04: stat cards, then one card per appointment with colored care-gap chips and actions to tick off](docs/img/board.png)

The board shows three counts at the top (patients scheduled, patients with gaps, open actions), then one card
per appointment in time order. Each care gap has its own colored chip, and each action can be ticked off; the
counts update as you go. Arrows step through days, and filters narrow the list to patients with gaps or to
one practitioner.

All data is synthetic. There is no real patient data anywhere in this repo.

## How to run

```bash
make load   # load data/fhir/demo_bundle.json into SQLite (huddle.db, or $HUDDLE_DB)
make run    # start the app on http://localhost:8000
make test   # run the tests (no network)
```

Run `make load` before `make run`. Open http://localhost:8000 and pick a date; the demo day is 2027-01-04,
which the page selects by default.

## Architecture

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

Each step is described in [docs/architecture.md](docs/architecture.md).

## Data model

SQLite, standard library only, defined in `app/db.py`.

- `raw_fhir_resources`: every FHIR resource as received (JSON text), keyed by resource type and id.
- `patients`: id, birth date, sex.
- `appointments`: id, start time, patient id, practitioner id.
- `conditions`: id, patient id, ICD-10 code.
- `observations`: id, patient id, LOINC code, value, unit, effective date.
- `encounters`: id, patient id, class code, start and end time, HCPCS codes (JSON list).
- `huddle_items`: one row per (huddle date, appointment, rule) with the rule version, action text, and
  `open` or `done` status with a `done_at` time.

## Rules

Three rules live in `rules/care_gaps.json`. Each has an id, a version and an action.

- `awv_due`: patient is 65 or older with no Annual Wellness Visit (HCPCS G0438 or G0439) in the last 12
  months. Action: schedule an Annual Wellness Visit.
- `a1c_overdue`: patient has a diabetes condition (ICD-10 prefix E11) and no HbA1c (LOINC 4548-4) in the
  last 6 months. Action: order HbA1c.
- `recent_acute_visit`: patient has an emergency or inpatient encounter (class EMER or IMP) after their
  last ambulatory (AMB) one. Action: review the discharge and call the patient.

The ages, code lists and look-back windows are demo values. They must be confirmed with clinicians before
anyone relies on them. These rules have had no clinical review.

## Decisions

**Why FHIR R4 first.** FHIR R4 is the format most EHRs can already export, so one parser and one set of
resource shapes cover many sources. Starting from the standard keeps EHR-specific work in thin adapters
and out of the rules.

**Why raw JSON is kept.** Every resource is stored as received before it is normalized. If a mapping is
wrong or a rule needs a field we dropped, we re-run the normalization from the raw table instead of
asking the source again. The board also reads display names from it.

**Why rules are JSON configuration with versions.** Thresholds and codes are clinical choices, and
clinicians should be able to read and review them without reading Python. Each rule carries a version,
and each huddle item records the version that produced it, so you can tell which rule text flagged a patient.
Python only knows how to apply a rule type.

**Why SQLite here, PostgreSQL plus a warehouse in production.** SQLite needs no server, which keeps the
demo to two commands and the tests fast. A real deployment needs concurrent writers, access control and
backups, which is PostgreSQL for the app. Reporting across clinics and months belongs in a separate
warehouse, so analytics queries do not compete with the board.

**Why the page has no framework.** The board is one screen with a date picker, a list and a button. Plain
HTML, CSS and JavaScript served by FastAPI means no build step, no CDN and nothing extra to review or
keep patched.

## Conscious cuts

- **No real PHI.** All data is synthetic with fixed seeds. Real data would need a compliant host, a BAA,
  access logging and de-identified test fixtures.
- **No EHR write-back.** "Done" is stored only here. Write-back would go through the EHR's FHIR write
  APIs (for example creating a Task or ServiceRequest), per-EHR and behind a clinical sign-off.
- **No auth.** Anyone who can reach the app can use it. Add SSO sign-in, role checks on the API, and an audit
  trail of who marked what done.
- **Single clinic.** There is no clinic id. Add a clinic column to the tables and filter every query by
  the signed-in user's clinic.
- **No React.** See the decision above. If the board grows past one screen, a framework can be added
  behind the same API without changing the backend.

## Next steps

- An adapter per EHR type (athena, eClinicalWorks, Epic) that maps each vendor's FHIR quirks into the
  same bundle shape.
- SMART Backend Services auth, so the service can pull data from an EHR without a user present.
- Nightly incremental pulls, fetching only resources changed since the last run, instead of a full bundle.
- ER alerts from an exchange or claims data, to catch acute visits at other facilities.
- Per-clinic gap-closure metrics: how many items are raised, done, and closed in the data afterwards.

## How this was built

Built by an agent swarm from Linear task contracts: each ticket is one small PR with allowed paths and
acceptance items. Every PR has tests and a review before it merges, and humans own the protected paths.
