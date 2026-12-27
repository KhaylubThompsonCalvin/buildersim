"""AI accuracy rule (owner, 2026-10-18: people who accept AI do not read, so it must be right or ask).

REQ-DA1 An open question from the drafter blocks adding ticked work until it is marked answered; the server checks.
REQ-DA2 What was already answered stays answered when the page comes back with something still open.
REQ-DA3 Each confirm records what the contractor kept, removed, and changed (no request text), as evidence.
REQ-DA4 A fixed set of fictional manager messages scores a drafter: right, wrong but it asked, or silently wrong.
REQ-DA5 `flask ai-eval` states the number of paid requests and asks first; a pass bar can fail the command.
"""
from __future__ import annotations

import copy
import json

import pytest

from tests.conftest import CSRF
from tests.test_request_draft import GOOD, FakeDrafter
from webapp.services import draft_eval as ev
from webapp.services import request_draft as rd

URL = "/jobs/kitchen-smith/draft-from-request"


@pytest.fixture()
def packs(app):
    return app.extensions["packs"]


def _db(app):
    return app.extensions["session_factory"]()


def _items(app):
    from webapp.models import WorkItemRow
    return _db(app).query(WorkItemRow).count()


def _confirm(client, payload, **extra):
    return client.post(URL + "/confirm", data={"_csrf": CSRF, "payload": payload, "take": ["0"], **extra})


def test_an_open_question_blocks_adding(app, admin_client, packs):
    payload, before = rd.validate(GOOD, packs).payload(), _items(app)
    r = _confirm(admin_client, payload)
    assert r.status_code == 400 and "Answer 1 open question first" in r.get_data(as_text=True)
    assert _items(app) == before
    assert _confirm(admin_client, payload, answered_0="1").status_code == 302
    assert _items(app) == before + 1


def test_answers_survive_a_blocked_confirm(app, admin_client, packs):
    raw = copy.deepcopy(GOOD)
    del raw["items"][0]["baths"]                     # opens a size check as well
    raw["questions"].append("Which color for the doors?")
    payload = rd.validate(raw, packs).payload()
    html = _confirm(admin_client, payload, answered_0="1", size_0="2x2", size_ok_0="1").get_data(as_text=True)
    assert 'name="answered_0" value="1" checked' in html and 'name="answered_1" value="1">' in html
    assert 'name="size_ok_0" value="1" checked' in html and '<option value="2x2" selected>' in html


def test_the_draft_page_asks_for_the_answer(app, admin_client):
    app.extensions["request_drafter"] = FakeDrafter(GOOD)
    html = admin_client.post(URL, data={"_csrf": CSRF, "request_text": "x"}).get_data(as_text=True)
    assert 'name="answered_0"' in html and "1 question to answer before adding" in html


def test_a_confirm_is_recorded_without_the_request_text(app, admin_client, packs):
    from webapp.models import DraftReview
    payload = rd.validate(GOOD, packs).payload()
    admin_client.post(URL + "/confirm", data={"_csrf": CSRF, "payload": payload, "take": ["0", "1"],
                                              "answered_0": "1", "size_0": "2x2", "size_2": "studio"})
    row = _db(app).query(DraftReview).one()
    assert (row.drafted, row.kept, row.removed, row.sizes_changed, row.questions) == (3, 2, 1, 1, 1)
    detail = json.loads(row.detail_json)
    assert detail["sizes_changed"] == [{"pack": "turnover.apartment_paint", "from": "2x1", "to": "2x2"}]
    assert detail["removed"] == ["turnover.cleaning"] and "Walls and trim" not in row.detail_json


def test_a_blocked_confirm_records_nothing(app, admin_client, packs):
    from webapp.models import DraftReview
    _confirm(admin_client, rd.validate(GOOD, packs).payload())
    assert _db(app).query(DraftReview).count() == 0


# --- the evaluation set -----------------------------------------------------------------------

CASES = ev.load_cases()


def test_the_set_is_big_enough_and_unique():
    assert 30 <= len(CASES) <= 50 and len({c["id"] for c in CASES}) == len(CASES)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_every_case_is_answerable(packs, case):
    """The expected answer, sent through the real checks, scores right: no case asks for the impossible."""
    result = ev.score(case, rd.validate(ev.ideal_answer(case), packs))
    assert result.verdict == "right", result.notes


def test_verdicts(packs):
    case = {"id": "x", "text": "", "expect": [{"unit": "204", "pack": "apartment_paint", "size": "2x1",
                                              "package": "walls-trim"}]}
    good = ev.ideal_answer(case)
    assert ev.score(case, rd.validate(good, packs)).verdict == "right"
    wrong = copy.deepcopy(good)
    wrong["items"][0]["choices"]["package"] = "walls"
    assert ev.score(case, rd.validate(wrong, packs)).verdict == "silent"
    wrong["questions"] = ["Walls only?"]
    assert ev.score(case, rd.validate(wrong, packs)).verdict == "asked"
    assert ev.score(case, rd.validate({"items": []}, packs)).verdict == "silent"


def test_a_needless_question_is_not_right(packs):
    case = {"id": "x", "text": "", "expect": [{"unit": "9", "pack": "addons", "doors_repainted": 2}]}
    raw = ev.ideal_answer(case)
    raw["questions"] = ["Really?"]
    assert ev.score(case, rd.validate(raw, packs)).verdict == "asked"


class Oracle:
    """Answers every case correctly except the ids it is told to get wrong."""

    def __init__(self, wrong=()):
        self.wrong, self.calls = set(wrong), 0
        self.by_text = {c["text"]: c for c in CASES}

    def draft(self, text, catalog, images=None):
        self.calls += 1
        case = self.by_text[text]
        raw = {"items": []} if case["id"] in self.wrong else ev.ideal_answer(case)
        return raw, {"model": "fake", "input_tokens": 10, "output_tokens": 5}


def test_eval_command(app):
    run = app.test_cli_runner().invoke
    app.extensions["request_drafter"] = fake = Oracle()
    r = run(args=["ai-eval"], input="n\n")
    assert r.exit_code != 0 and fake.calls == 0 and f"{len(CASES)} paid requests" in r.output
    r = run(args=["ai-eval", "--yes", "--bar", "100"])
    assert r.exit_code == 0 and f"right: {len(CASES)} of {len(CASES)}" in r.output, r.output
    app.extensions["request_drafter"] = Oracle(wrong=[CASES[0]["id"]])
    r = run(args=["ai-eval", "--yes", "--limit", "3", "--bar", "90"])
    assert r.exit_code != 0 and "silently wrong: 1" in r.output and CASES[0]["id"] in r.output


def test_eval_needs_a_key(app):
    app.extensions.pop("request_drafter", None)
    app.config["ANTHROPIC_API_KEY"] = ""
    r = app.test_cli_runner().invoke(args=["ai-eval", "--yes"])
    assert r.exit_code != 0 and "no API key" in r.output
