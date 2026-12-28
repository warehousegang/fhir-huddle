import importlib.util
import json
import subprocess
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "seed_fhir.py"
DEMO_DAY = date(2027, 1, 4)


def _load_module():
    spec = importlib.util.spec_from_file_location("seed_fhir", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _build():
    return _load_module().build_bundle()


def _by_type(bundle):
    out = {}
    for entry in bundle["entry"]:
        out.setdefault(entry["resource"]["resourceType"], []).append(entry["resource"])
    return out


def _pid(ref):
    return ref.split("/")[-1]


def _dt(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def test_bundle_is_collection():
    bundle = _build()
    assert bundle["resourceType"] == "Bundle"
    assert bundle["type"] == "collection"
    assert all("fullUrl" in e for e in bundle["entry"])


def test_patients():
    res = _by_type(_build())
    pts = res["Patient"]
    assert 18 <= len(pts) <= 22
    ids = {p["id"] for p in pts}
    assert len(ids) == len(pts)
    for p in pts:
        assert p["name"][0]["family"] and p["name"][0]["given"]
        assert p["gender"] in {"male", "female"}
        date.fromisoformat(p["birthDate"])


def test_appointments_on_demo_day():
    res = _by_type(_build())
    appts = res["Appointment"]
    patients = set()
    for a in appts:
        start = _dt(a["start"])
        assert start.date() == DEMO_DAY
        assert 8 <= start.hour < 16
        assert _dt(a["end"]) > start
        kinds = {p["actor"]["reference"].split("/")[0] for p in a["participant"]}
        assert {"Patient", "Practitioner"} <= kinds
        patients |= {
            _pid(p["actor"]["reference"])
            for p in a["participant"]
            if p["actor"]["reference"].startswith("Patient/")
        }
    assert 10 <= len(patients) <= 14
    pract_ids = {p["id"] for p in res["Practitioner"]}
    for a in appts:
        for p in a["participant"]:
            if p["actor"]["reference"].startswith("Practitioner/"):
                assert _pid(p["actor"]["reference"]) in pract_ids


def test_codes():
    res = _by_type(_build())
    for c in res["Condition"]:
        assert c["code"]["coding"][0]["system"] == "http://hl7.org/fhir/sid/icd-10-cm"
    for o in res["Observation"]:
        assert o["code"]["coding"][0]["system"] == "http://loinc.org"
    classes = Counter()
    for e in res["Encounter"]:
        classes[e["class"]["code"]] += 1
        for t in e.get("type", []):
            for coding in t["coding"]:
                assert coding["code"] in {"G0438", "G0439"}
                assert coding["system"] == "https://www.cms.gov/Medicare/Coding/HCPCSReleaseCodeSets"
    assert set(classes) == {"AMB", "EMER", "IMP"}


def _age(birth, on):
    return on.year - birth.year - ((on.month, on.day) < (birth.month, birth.day))


def test_awv_covers_both_ways():
    res = _by_type(_build())
    cutoff = DEMO_DAY - timedelta(days=365)
    awv = {}
    for e in res["Encounter"]:
        for t in e.get("type", []):
            if any(c["code"] in {"G0438", "G0439"} for c in t["coding"]):
                d = _dt(e["period"]["start"]).date()
                pid = _pid(e["subject"]["reference"])
                awv[pid] = max(awv.get(pid, d), d)
    seniors = [p for p in res["Patient"] if _age(date.fromisoformat(p["birthDate"]), DEMO_DAY) >= 65]
    recent = [p for p in seniors if awv.get(p["id"], date.min) >= cutoff]
    due = [p for p in seniors if awv.get(p["id"], date.min) < cutoff]
    assert recent and due


def test_hba1c_covers_both_ways():
    res = _by_type(_build())
    cutoff = DEMO_DAY - timedelta(days=183)
    diabetics = {
        _pid(c["subject"]["reference"]) for c in res["Condition"] if c["code"]["coding"][0]["code"] == "E11.9"
    }
    tested = {
        _pid(o["subject"]["reference"])
        for o in res["Observation"]
        if o["code"]["coding"][0]["code"] == "4548-4" and _dt(o["effectiveDateTime"]).date() >= cutoff
    }
    assert diabetics & tested
    assert diabetics - tested


def test_er_after_office_covers_both_ways():
    res = _by_type(_build())
    by_pt = {}
    for e in res["Encounter"]:
        by_pt.setdefault(_pid(e["subject"]["reference"]), []).append(
            (_dt(e["period"]["start"]), e["class"]["code"])
        )
    flagged, clear = 0, 0
    for encs in by_pt.values():
        offices = [d for d, c in encs if c == "AMB"]
        if not offices:
            continue
        last = max(offices)
        if any(c in {"EMER", "IMP"} and d > last for d, c in encs):
            flagged += 1
        else:
            clear += 1
    assert flagged and clear


def test_references_resolve():
    bundle = _build()
    ids = {(e["resource"]["resourceType"], e["resource"]["id"]) for e in bundle["entry"]}
    for e in bundle["entry"]:
        r = e["resource"]
        for key in ("subject", "patient"):
            if key in r:
                t, i = r[key]["reference"].split("/")
                assert (t, i) in ids


def test_two_runs_are_byte_identical(tmp_path):
    outs = []
    for name in ("a.json", "b.json"):
        out = tmp_path / name
        subprocess.run([sys.executable, str(SCRIPT), "--out", str(out)], check=True, cwd=tmp_path)
        outs.append(out.read_bytes())
    assert outs[0] == outs[1]
    assert json.loads(outs[0])["resourceType"] == "Bundle"


def test_default_output_matches_committed_file():
    committed = ROOT / "data" / "fhir" / "demo_bundle.json"
    assert committed.read_bytes() == _load_module().render().encode()
