"""Checks the Mermaid diagrams in docs/architecture.md and README.md (no network, no rendering)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARCH = (ROOT / "docs" / "architecture.md").read_text()
README = (ROOT / "README.md").read_text()
FENCE = re.compile(r"```mermaid\n(.*?)```", re.DOTALL)
SPECIAL = set("/(){}?")


def blocks(text):
    return FENCE.findall(text)


def body(block):
    """The diagram without its optional ---frontmatter--- header."""
    return re.sub(r"\A---\n.*?\n---\n", "", block, flags=re.DOTALL)


def test_architecture_has_three_diagrams_in_order():
    found = blocks(ARCH)
    assert len(found) == 3
    assert body(found[0]).startswith("flowchart LR")
    assert body(found[1]).startswith("sequenceDiagram")
    assert body(found[2]).startswith("flowchart LR")


def test_first_diagram_opens_the_doc_after_the_intro():
    first_fence = ARCH.index("```mermaid")
    assert "```text" not in ARCH
    assert ARCH.index("1. **") > first_fence


def test_first_diagram_groups_and_key_nodes():
    first = blocks(ARCH)[0]
    for group in ("Source", "Ingest", "Rules", "Serve"):
        assert re.search(rf"subgraph \w+\s*\[?\"?{group}\b", first)
    assert len(re.findall(r"^\s*subgraph ", first, re.M)) == 4
    for text in (
        "FHIR R4 Bundle (synthetic)",
        "scripts/load.py",
        "raw_fhir_resources",
        "rules/care_gaps.json",
        "app/rules.py",
        "huddle_items",
        "GET /huddle",
        "POST /items/{id}/done",
        "app/static/",
    ):
        assert text in first
    assert re.search(r"-\.[^\n]*re-run without calling the EHR[^\n]*\.->", first) or re.search(
        r"-\.->\|\"re-run without calling the EHR\"\|", first
    )
    assert "[(" in first  # database nodes are cylinders


def test_sequence_diagram_steps():
    seq = blocks(ARCH)[1]
    for text in ("GET /huddle?date=", "POST /items/{id}/done", "huddle_items", "idempotent"):
        assert text in seq


def test_production_diagram_is_titled_and_all_nodes_not_built():
    prod = blocks(ARCH)[2]
    assert "In production (not built)" in prod
    for text in ("athena", "eClinicalWorks", "Epic", "SMART Backend Services", "PostgreSQL"):
        assert text in prod
    assert "warehouse" in prod.lower()
    labels = re.findall(r'\b[A-Za-z0-9_]+(?:\[\(|\[)"([^"]*)"', prod)
    assert len(labels) >= 6
    for label in labels:
        assert "not built" in label.lower(), label


def test_readme_uses_the_same_first_diagram():
    assert blocks(README) == [blocks(ARCH)[0]]
    assert "```text\nFHIR JSON" not in README
    assert "(docs/architecture.md)" in README


def test_mermaid_ids_and_quoting_are_github_safe():
    for text in (ARCH, README):
        for block in blocks(text):
            code = body(block)
            if not code.startswith("flowchart"):
                continue
            for node_id in re.findall(r"^\s*(?:subgraph\s+)?([^\s\[\]-]+)\s*(?:\[|$)", code, re.M):
                if node_id in ("flowchart", "end", "classDef", "class", "subgraph"):
                    continue
                assert re.fullmatch(r"\w+", node_id), node_id
            unquoted = re.sub(r'"[^"]*"', "", code)
            unquoted = unquoted.replace("[(", "").replace(")]", "").replace("[", "").replace("]", "")
            assert not (SPECIAL & set(unquoted)), unquoted


def test_no_images_in_docs():
    for text in (ARCH, README):
        assert "![" not in text
        assert "<img" not in text.lower()
