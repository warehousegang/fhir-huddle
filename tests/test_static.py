from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_root_serves_page():
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert 'type="date"' in response.text
    assert 'value="2027-01-04"' in response.text


def test_page_assets_are_served_and_local():
    page = client.get("/").text
    assert "http://" not in page and "https://" not in page
    js = client.get("/static/app.js")
    assert js.status_code == 200
    assert "/items/" in js.text and "No gaps" in js.text
    css = client.get("/static/styles.css")
    assert css.status_code == 200


def test_page_shows_error_message_on_failure():
    js = client.get("/static/app.js").text
    assert "Could not load the huddle" in js
    assert 'id="error"' in client.get("/").text


def test_page_has_three_stat_cards_and_demo_badge():
    page = client.get("/").text
    assert page.count('class="stat-card"') == 3
    for label in ("Patients scheduled", "Patients with gaps", "Open actions"):
        assert label in page
    assert "Synthetic demo data" in page
    assert "Lakeside Family Medicine" in page
    assert "Morning huddle" in page


def test_page_has_day_arrows_toggle_and_practitioner_select():
    page = client.get("/").text
    assert 'id="prev-day"' in page and 'aria-label="Previous day"' in page
    assert 'id="next-day"' in page and 'aria-label="Next day"' in page
    assert 'id="only-gaps"' in page and "Only patients with gaps" in page
    assert 'id="practitioner"' in page and "All practitioners" in page


def test_app_js_has_empty_state_and_save_failed_messages():
    js = client.get("/static/app.js").text
    assert "No appointments on this day" in js
    assert "Couldn't save. Try again." in js
    assert "All done" in js


def test_app_js_maps_rule_ids_to_labels():
    js = client.get("/static/app.js").text
    for rule_id, label in (
        ("awv_due", "AWV due"),
        ("a1c_overdue", "A1c overdue"),
        ("recent_acute_visit", "Recent ER/hospital visit"),
    ):
        assert rule_id in js and label in js
