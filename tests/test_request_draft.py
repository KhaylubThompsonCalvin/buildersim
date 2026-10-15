"""AI request to draft quote (brother pilot, direction A, 2026-10-15).

A property manager's turn request (an email or text, pasted) becomes draft work items. The model only
picks which rate-card pack applies, the unit, and the pack's own choices and counts; prices always come
from the contractor's rate card, and nothing reaches the estimate until the contractor confirms.
Pattern: auto-drafted quotes from requests (Jobber AI, public page seen 2026-10-15).

REQ-RD1 The model is told only the rate-card packs and their inputs (no prices, no customer records).
REQ-RD2 Every drafted item is checked against the real pack: unknown packs, choices outside the pack's
        list, negative or non-numeric counts are dropped with a reason; the model never adds a price.
REQ-RD3 The contractor sees the draft and adds only the items they tick; the confirmed form is checked
        again on the server (the browser is not trusted either).
REQ-RD4 Without an API key the page says the feature is off; no request is sent.
REQ-RD5 The API call sends the key only in its header, forces the structured tool, and reports tokens.
"""
from __future__ import annotations

import json

import httpx
import pytest

from tests.conftest import CSRF
from webapp.services import request_draft as rd

REQUEST = ("Hi, unit 204 (2 bed 1 bath) moves out Nov 1. Walls and trim, 3 doors need repaint and 2 holes "
           "patched. Unit 205 studio just needs a clean. Thanks, Pat")

GOOD = {"items": [
    {"unit": "204", "pack": "turnover.apartment_paint", "choices": {"unit_type": "2x1", "package": "walls-trim"},
     "counts": {"units": 1}, "evidence": "Walls and trim"},
    {"unit": "204", "pack": "turnover.addons", "choices": {}, "counts": {"doors_repainted": 3, "drywall_repairs": 2},
     "evidence": "3 doors need repaint and 2 holes patched"},
    {"unit": "205", "pack": "turnover.cleaning", "choices": {"unit_type": "studio"}, "counts": {"units": 1},
     "evidence": "studio just needs a clean"},
], "questions": ["Is unit 205's clean a standard clean or a heavy clean?"]}


class FakeDrafter:
    def __init__(self, raw):
        self.raw, self.seen = raw, None

    def draft(self, text, catalog):
        self.seen = (text, catalog)
        return self.raw, {"model": "fake", "input_tokens": 10, "output_tokens": 5}


@pytest.fixture()
def packs(app):
    return app.extensions["packs"]


def test_catalog_lists_rate_packs_and_inputs_without_prices(packs):
    text = json.dumps(rd.catalog(packs))
    assert "turnover.apartment_paint" in text and "walls-trim" in text and "doors_repainted" in text
    assert "roofing.asphalt_shingle" not in text and "725" not in text and "RATE-" not in text


def test_a_good_draft_validates(packs):
    d = rd.validate(GOOD, packs)
    assert [(i.unit, i.assembly_id) for i in d.items] == [("204", "turnover.apartment_paint"),
                                                          ("204", "turnover.addons"), ("205", "turnover.cleaning")]
    addons = d.items[1].inputs
    assert addons["doors_repainted"] == 3 and addons["drywall_repairs"] == 2 and addons["accent_walls"] == 0
    assert d.items[0].name == "Unit 204 - Apartment painting" and d.questions and not d.dropped


@pytest.mark.parametrize("bad, reason", [
    ({"unit": "1", "pack": "roofing.asphalt_shingle", "choices": {}, "counts": {}}, "not a rate-card pack"),
    ({"unit": "1", "pack": "turnover.apartment_paint", "choices": {"unit_type": "penthouse", "package": "walls"},
      "counts": {"units": 1}}, "penthouse"),
    ({"unit": "1", "pack": "turnover.addons", "choices": {}, "counts": {"doors_repainted": -2}}, "doors_repainted"),
    ({"unit": "1", "pack": "turnover.addons", "choices": {}, "counts": {"price": 900}}, "price"),
    ({"unit": "", "pack": "turnover.cleaning", "choices": {"unit_type": "studio"}, "counts": {"units": 1}}, "unit"),
])
def test_bad_items_are_dropped_with_a_reason(packs, bad, reason):
    d = rd.validate({"items": [bad]}, packs)
    assert d.items == [] and reason in d.dropped[0]


def test_missing_key_turns_the_feature_off(app, admin_client):
    app.extensions.pop("request_drafter", None)
    app.config["ANTHROPIC_API_KEY"] = ""
    html = admin_client.get("/jobs/kitchen-smith/draft-from-request").get_data(as_text=True)
    assert "turned off" in html
    r = admin_client.post("/jobs/kitchen-smith/draft-from-request", data={"_csrf": CSRF, "request_text": REQUEST})
    assert r.status_code == 400


def test_draft_then_confirm_adds_only_ticked_items(app, admin_client):
    fake = FakeDrafter(GOOD)
    app.extensions["request_drafter"] = fake
    html = admin_client.post("/jobs/kitchen-smith/draft-from-request",
                             data={"_csrf": CSRF, "request_text": REQUEST}).get_data(as_text=True)
    assert fake.seen[0] == REQUEST and "Unit 204 - Apartment painting" in html and "standard clean or a heavy" in html
    import html as html_lib
    import re
    payload = json.loads(html_lib.unescape(re.search(r'name="payload" value="([^"]*)"', html).group(1)))
    before = len(admin_client.application.extensions["session_factory"]().query(
        __import__("webapp.models", fromlist=["WorkItemRow"]).WorkItemRow).all())
    r = admin_client.post("/jobs/kitchen-smith/draft-from-request/confirm",
                          data={"_csrf": CSRF, "payload": json.dumps(payload), "take": ["0", "2"]})
    assert r.status_code == 302
    from webapp.models import WorkItemRow
    rows = admin_client.application.extensions["session_factory"]().query(WorkItemRow).all()
    names = [w.name for w in rows]
    assert len(rows) == before + 2 and "Unit 204 - Apartment painting" in names and "Unit 205 - Turnover cleaning" in names


def test_a_tampered_confirm_is_refused(app, admin_client):
    tampered = json.dumps({"items": [{"unit": "9", "pack": "turnover.apartment_paint",
                                      "choices": {"unit_type": "2x1", "package": "gold"}, "counts": {"units": 1}}]})
    r = admin_client.post("/jobs/kitchen-smith/draft-from-request/confirm",
                          data={"_csrf": CSRF, "payload": tampered, "take": ["0"]})
    assert r.status_code == 400


def test_api_call_shape():
    sent = {}

    def handler(request: httpx.Request):
        sent["headers"], sent["body"] = request.headers, json.loads(request.content)
        return httpx.Response(200, json={"content": [{"type": "tool_use", "name": "draft_turn_request", "input": GOOD}],
                                         "usage": {"input_tokens": 812, "output_tokens": 140}})

    drafter = rd.AnthropicDrafter("sk-test-key", model="claude-haiku-5-5",
                                  client=httpx.Client(transport=httpx.MockTransport(handler)))
    raw, usage = drafter.draft(REQUEST, [{"pack": "turnover.cleaning"}])
    assert raw == GOOD and usage == {"model": "claude-haiku-5-5", "input_tokens": 812, "output_tokens": 140}
    assert sent["headers"]["x-api-key"] == "sk-test-key" and "sk-test-key" not in json.dumps(sent["body"])
    assert sent["body"]["tool_choice"] == {"type": "tool", "name": "draft_turn_request"}
    assert REQUEST in json.dumps(sent["body"]["messages"])
