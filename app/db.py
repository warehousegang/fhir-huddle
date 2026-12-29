"""SQLite connection and schema (standard library only)."""

import os
import sqlite3
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent.parent / "huddle.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS raw_fhir_resources (
    resource_type TEXT NOT NULL,
    resource_id   TEXT NOT NULL,
    payload       TEXT NOT NULL,  -- JSON
    loaded_at     TEXT NOT NULL,
    PRIMARY KEY (resource_type, resource_id)
);
CREATE TABLE IF NOT EXISTS patients (
    id         TEXT PRIMARY KEY,
    birth_date TEXT NOT NULL,
    sex        TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS appointments (
    id              TEXT PRIMARY KEY,
    start_time      TEXT NOT NULL,
    patient_id      TEXT NOT NULL,
    practitioner_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conditions (
    id         TEXT PRIMARY KEY,
    patient_id TEXT NOT NULL,
    icd10_code TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS observations (
    id             TEXT PRIMARY KEY,
    patient_id     TEXT NOT NULL,
    loinc_code     TEXT NOT NULL,
    value          REAL,
    unit           TEXT,
    effective_date TEXT
);
CREATE TABLE IF NOT EXISTS encounters (
    id          TEXT PRIMARY KEY,
    patient_id  TEXT NOT NULL,
    class_code  TEXT NOT NULL,
    start_time  TEXT NOT NULL,
    end_time    TEXT,
    hcpcs_codes TEXT NOT NULL DEFAULT '[]'  -- JSON list of HCPCS type codes
);
CREATE TABLE IF NOT EXISTS huddle_items (
    huddle_date    TEXT NOT NULL,
    appointment_id TEXT NOT NULL,
    patient_id     TEXT NOT NULL,
    rule_id        TEXT NOT NULL,
    rule_version   INTEGER NOT NULL,
    action         TEXT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'done')),
    done_at        TEXT,
    PRIMARY KEY (huddle_date, appointment_id, rule_id)
);
"""


def db_path():
    """Database file: $HUDDLE_DB if set, else huddle.db in the repo root."""
    return Path(os.environ.get("HUDDLE_DB") or DEFAULT_DB)


def init_db(conn):
    """Create the tables if they are missing."""
    conn.executescript(SCHEMA)
    conn.commit()


def connect(path=None):
    """Open the database and make sure the schema exists."""
    conn = sqlite3.connect(path or db_path())
    init_db(conn)
    return conn
