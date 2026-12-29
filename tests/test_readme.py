import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")
ARCH = (ROOT / "docs" / "architecture.md").read_text(encoding="utf-8")


def headings(text):
    return re.findall(r"^## (.+)$", text, flags=re.M)


def test_required_sections_in_order():
    found = headings(README)
    wanted = [
        "What it does",
        "How to run",
        "Architecture",
        "Data model",
        "Rules",
        "Decisions",
        "Conscious cuts",
        "Next steps",
        "How this was built",
    ]
    positions = [found.index(w) for w in wanted]
    assert positions == sorted(positions)


def test_run_commands_are_documented():
    for cmd in ("make load", "make run", "make test"):
        assert f"`{cmd}`" in README or cmd in README


def test_architecture_flow_in_doc_and_linked():
    assert "docs/architecture.md" in README
    flat = " ".join(ARCH.split())
    for step in ("FHIR JSON", "raw table", "clinical tables", "rules", "huddle_items", "API", "board"):
        assert step in flat


def test_data_model_lists_every_table():
    from app import db

    tables = re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", db.SCHEMA)
    for table in tables:
        assert f"`{table}`" in README


def test_rules_match_config():
    rules = json.loads((ROOT / "rules" / "care_gaps.json").read_text(encoding="utf-8"))
    for rule in rules:
        assert f"`{rule['id']}`" in README
    assert "demo values" in README and "clinicians" in README


def test_decisions_cuts_and_next_steps():
    for phrase in ("FHIR R4", "raw JSON", "PostgreSQL", "warehouse", "framework"):
        assert phrase in README
    for cut in ("PHI", "write-back", "auth", "single clinic", "React"):
        assert cut.lower() in README.lower()
    for step in ("athena", "eClinicalWorks", "Epic", "SMART Backend Services", "incremental", "gap-closure"):
        assert step in README
    assert "agent swarm" in README


def test_no_forbidden_claims():
    lowered = README.lower()
    assert "clinically validated" not in lowered
    assert "used in production" not in lowered
