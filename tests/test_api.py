import json

import pytest
from fastapi.testclient import TestClient

from app import db, ingest
from app.main import app

DAY = "2027-01-04"


def _resource(rtype, rid, **fields):
    return {"resource": {"resourceType": rtype, "id": rid, **fields}}


def _bundle():
    name = lambda family, given: [{"family": family, "given": [given]}]  # noqa: E731
    appt = lambda aid, pid, start: _resource(  # noqa: E731
        "Appointment",
        aid,
        start=start,
        participant=[
            {"actor": {"reference": "Patient/" + pid}},
            {"actor": {"reference": "Practitioner/pr1"}},
        ],
    )
    return {
        "resourceType": "Bundle",
        "entry": [
            _resource(
                "Practitioner", "pr1", name=[{"family": "Sample", "given": ["Fable"], "prefix": ["Dr."]}]
            ),
            # Born 1950: over 65, no wellness visit on file -> awv_due.
            _resource(
                "Patient", "p-old", name=name("Testcora", "Lio"), gender="female", birthDate="1950-01-05"
            ),
            # Young, no conditions -> no gaps.
            _resource(
                "Patient", "p-young", name=name("Mockly", "Ember"), gender="male", birthDate="2000-06-01"
            ),
            appt("a-late", "p-young", DAY + "T10:00:00Z"),
            appt("a-early", "p-old", DAY + "T08:00:00Z"),
            appt("a-other-day", "p-old", "2027-01-05T08:00:00Z"),
        ],
    }


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "huddle.db"
    monkeypatch.setenv("HUDDLE_DB", str(path))
    conn = db.connect()
    ingest.load_bundle(conn, _bundle())
    conn.close()
    return TestClient(app)


def _huddle(client, day=DAY):
    response = client.get("/huddle", params={"date": day})
    assert response.status_code == 200
    return response.json()


def test_huddle_lists_appointments_in_time_order_with_details(client):
    body = _huddle(client)
    assert [a["time"] for a in body["appointments"]] == [DAY + "T08:00:00Z", DAY + "T10:00:00Z"]
    first = body["appointments"][0]
    assert first["patient_name"] == "Lio Testcora"
    assert first["age"] == 76
    assert first["practitioner"] == "Dr. Fable Sample"
    assert any(i["rule_id"] == "awv_due" for i in first["items"])
    item = next(i for i in first["items"] if i["rule_id"] == "awv_due")
    assert {"id", "rule_id", "rule_version", "action", "status"} <= set(item)
    assert item["status"] == "open"
    assert item["rule_version"] == 1


def test_patient_without_gaps_is_listed_with_empty_items(client):
    body = _huddle(client)
    young = body["appointments"][1]
    assert young["patient_name"] == "Ember Mockly"
    assert young["items"] == []


def test_huddle_is_idempotent(client):
    assert _huddle(client) == _huddle(client)


def test_empty_day_returns_no_appointments(client):
    assert _huddle(client, "2027-02-01")["appointments"] == []


@pytest.mark.parametrize("bad", ["2027-13-01", "01/04/2027", "nope", ""])
def test_bad_date_returns_422(client, bad):
    assert client.get("/huddle", params={"date": bad}).status_code == 422


def test_missing_date_returns_422(client):
    assert client.get("/huddle").status_code == 422


def _first_item(client):
    return _huddle(client)["appointments"][0]["items"][0]


def test_mark_done_sets_status_and_done_at(client):
    item = _first_item(client)
    assert item["status"] == "open"
    response = client.post(f"/items/{item['id']}/done")
    assert response.status_code == 200
    done = response.json()
    assert done["id"] == item["id"]
    assert done["status"] == "done"
    assert done["done_at"]
    again = _first_item(client)
    assert again["status"] == "done"
    assert again["done_at"] == done["done_at"]


def test_mark_done_twice_keeps_first_done_at(client):
    item = _first_item(client)
    first = client.post(f"/items/{item['id']}/done")
    second = client.post(f"/items/{item['id']}/done")
    assert second.status_code == 200
    assert second.json()["done_at"] == first.json()["done_at"]


def test_unknown_item_returns_404(client):
    assert client.post("/items/99999/done").status_code == 404


def test_non_integer_item_id_returns_422(client):
    assert client.post("/items/abc/done").status_code == 422


def test_response_is_json_serializable(client):
    json.dumps(_huddle(client))
