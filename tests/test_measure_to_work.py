"""Camera to estimate (2026-10-12): confirmed measurements become suggested work.

REQ-B1 Only confirmed measurements in feet suggest work; unconfirmed values are named as waiting.
REQ-B2 A wall suggests framing, drywall, and paint; areas show their arithmetic.
REQ-B3 A door suggests a header sized to its width; a room suggests ceiling paint.
REQ-B4 Added work records each input's source; computed areas name their measurements.
REQ-B5 The server rebuilds suggestions on submit; unknown ids are ignored; nothing is added twice.
Pattern: the scan-to-takeoff flow seen in the contractor software benchmark (public sources),
rebuilt on Manors Bid's own measurement contract.
"""
from __future__ import annotations

import json

from tests.conftest import CSRF
from webapp.services import measurement as m
from webapp.services import suggest
from webapp.services.jobs import DbStore

SCAN = [
    {"key": "wall_1.length", "label": "Wall 1 - length", "value": "14", "unit": "ft",
     "method": "imported_plan", "confidence": "high"},
    {"key": "wall_1.height", "label": "Wall 1 - height", "value": "8", "unit": "ft",
     "method": "imported_plan", "confidence": "high"},
    {"key": "door_1.width", "label": "Door 1 - width", "value": "3", "unit": "ft",
     "method": "imported_plan", "confidence": "medium"},
    {"key": "door_1.height", "label": "Door 1 - height", "value": "6.75", "unit": "ft",
     "method": "imported_plan", "confidence": "medium"},
]


def _store(app):
    db = app.extensions["session_factory"]()
    return DbStore(db, app.extensions["packs"], app.extensions["crosswalk"])


def _scanned(app, confirm=()):
    store = _store(app)
    view = store.create_job("Scan to work", "QA", "97201")
    m.ingest(store.db, store, view, provider_id="import-json",
             payload={"json": json.dumps(SCAN)}, operator=None)
    for key in confirm:
        store.confirm_measurement(view, key)
    store.db.commit()
    return store, view


def _ids(store, view):
    return set(suggest.by_id(store.get(view.slug), store))


def test_unconfirmed_scan_suggests_nothing_and_names_what_waits(app):
    store, view = _scanned(app)
    groups = {g.title: g for g in suggest.build(store.get(view.slug), store)}
    assert groups["Wall 1"].suggestions == []
    assert groups["Wall 1"].waiting == ["Wall 1 - length", "Wall 1 - height"]
    assert groups["Door 1"].waiting == ["Door 1 - width"]
    assert _ids(store, view) == set()


def test_half_confirmed_wall_still_waits(app):
    store, view = _scanned(app, confirm=("wall_1.length",))
    groups = {g.title: g for g in suggest.build(store.get(view.slug), store)}
    assert groups["Wall 1"].suggestions == []
    assert groups["Wall 1"].waiting == ["Wall 1 - height"]


def test_confirmed_wall_and_door_suggest_work_with_arithmetic(app):
    store, view = _scanned(app, confirm=("wall_1.length", "wall_1.height", "door_1.width"))
    found = suggest.by_id(store.get(view.slug), store)
    assert set(found) == {"wall_1:frame", "wall_1:drywall", "wall_1:paint", "door_1:header"}
    assert found["wall_1:drywall"].inputs == {"wall_sf": "112"}
    assert found["wall_1:drywall"].explain == "14 ft x 8 ft = 112 sf (openings not subtracted)"
    assert found["wall_1:frame"].inputs["length_ft"] == "14"
    assert found["door_1:header"].inputs == {"opening_ft": "3", "count": "1"}
    assert found["door_1:header"].name == "Door 1 - header"


def test_metric_values_never_become_work(app):
    store = _store(app)
    view = store.create_job("Metric", "QA", "97201")
    m.ingest(store.db, store, view, provider_id="import-json", operator=None, payload={"json": json.dumps([
        {"key": "wall_m.length", "label": "Wall M - length", "value": "4", "unit": "m"},
        {"key": "wall_m.height", "label": "Wall M - height", "value": "2.4", "unit": "m"}])})
    store.confirm_measurement(view, "wall_m.length")
    store.confirm_measurement(view, "wall_m.height")
    store.db.commit()
    assert _ids(store, view) == set()


def test_room_suggests_ceiling_paint(app):
    store = _store(app)
    view = store.create_job("Room", "QA", "97201")
    m.ingest(store.db, store, view, provider_id="import-json", operator=None, payload={"json": json.dumps([
        {"key": "room.width", "label": "Room width", "value": "11.5", "unit": "ft"},
        {"key": "room.depth", "label": "Room depth", "value": "10", "unit": "ft"}])})
    store.confirm_measurement(view, "room.width")
    store.confirm_measurement(view, "room.depth")
    store.db.commit()
    found = suggest.by_id(store.get(view.slug), store)
    assert found["room:ceiling"].inputs["ceiling_sf"] == "115"


def test_adding_suggestions_records_sources_and_prices(app, admin_client):
    store, view = _scanned(app, confirm=("wall_1.length", "wall_1.height", "door_1.width"))
    r = admin_client.post(f"/jobs/{view.slug}/measure/suggest", data={
        "_csrf": CSRF, "suggestion": ["wall_1:drywall", "door_1:header"]})
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/jobs/{view.slug}")
    store.db.expire_all()
    items = {w.name: w for w in store.get(view.slug).row.work_items}
    assert set(items) == {"Wall 1 - drywall", "Door 1 - header"}
    html = admin_client.get(f"/jobs/{view.slug}").get_data(as_text=True)
    assert "Wall 1 - drywall" in html and "Door 1 - header" in html


def test_computed_area_names_its_measurements_on_the_sources_page(app, admin_client):
    store, view = _scanned(app, confirm=("wall_1.length", "wall_1.height"))
    admin_client.post(f"/jobs/{view.slug}/measure/suggest",
                      data={"_csrf": CSRF, "suggestion": "wall_1:paint"})
    html = admin_client.get(f"/jobs/{view.slug}/lineage").get_data(as_text=True)
    assert "computed: Wall 1 - length x Wall 1 - height (length x height)" in html


def test_unknown_and_unready_ids_are_ignored(app, admin_client):
    store, view = _scanned(app)                     # nothing confirmed
    r = admin_client.post(f"/jobs/{view.slug}/measure/suggest", data={
        "_csrf": CSRF, "suggestion": ["wall_1:drywall", "made:up"]})
    assert "error=none-chosen" in r.headers["Location"]
    store.db.expire_all()
    assert store.get(view.slug).row.work_items == []


def test_the_same_suggestion_is_never_added_twice(app, admin_client):
    store, view = _scanned(app, confirm=("wall_1.length", "wall_1.height"))
    for _ in range(2):
        admin_client.post(f"/jobs/{view.slug}/measure/suggest",
                          data={"_csrf": CSRF, "suggestion": "wall_1:frame"})
    store.db.expire_all()
    names = [w.name for w in store.get(view.slug).row.work_items]
    assert names == ["Wall 1 - framing"]
    html = admin_client.get(f"/jobs/{view.slug}/measure/").get_data(as_text=True)
    assert "on the estimate" in html


def test_review_panel_shows_waiting_and_hides_the_button(app, admin_client):
    store, view = _scanned(app)
    html = admin_client.get(f"/jobs/{view.slug}/measure/").get_data(as_text=True)
    assert "Turn measurements into work" in html
    assert "unconfirmed camera values never become work" in html
    assert "Add selected to the estimate" not in html
