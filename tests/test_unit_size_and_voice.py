"""Unit size decided by code (slice 1) and the voice walk-through (2026-10-20).

REQ-US1 The model reports bedrooms and bathrooms as stated; code sets the rate-card unit type from them,
        overriding the model's own pick (the "2 bed 1 bath read as 2x2" bug).
REQ-US2 When the counts cannot decide a size (not stated, a half bath, or a size not on the card), the
        line carries a size check; confirming a line with an open check is refused with a reason, and
        picking a size or ticking "The size is right" answers it.
REQ-VW1 Without a transcriber the walk page says voice is off and a recording is refused.
REQ-VW2 A recording is written to a temporary file, transcribed, and the file is deleted, success or not.
REQ-VW3 The heard text (with the unit put in front when not spoken) is shown for fixing; unsure words are
        listed as checks; drafting then goes through the existing request drafter.
REQ-VW4 Only audio uploads are accepted.
"""
from __future__ import annotations

import io
import json
import os
import re
import html as html_lib

import pytest

from tests.conftest import CSRF
from webapp.services import request_draft as rd
from webapp.services import transcribe


@pytest.fixture()
def packs(app):
    return app.extensions["packs"]


def paint(unit="316", unit_type="2x2", **extra):
    return {"unit": unit, "pack": "turnover.apartment_paint",
            "choices": {"unit_type": unit_type, "package": "walls-trim"}, "counts": {"units": 1}, **extra}


# ---- REQ-US1 / US2: the size table ---------------------------------------------------------------------
@pytest.mark.parametrize("beds, baths, size", [
    (0, None, "studio"), (0, 1, "studio"), (1, 1, "1x1"), (2, 1, "2x1"), (2, 2, "2x2"), (3, 2, "3x2"),
    (2, 1.5, None), (2, None, None), (None, 1, None), (None, None, None), (3, 0, None),
])
def test_size_from_counts(beds, baths, size):
    assert rd.size_from(beds, baths) == size


@pytest.mark.parametrize("raw_beds, raw_baths, beds, baths", [
    (2, 1, 2, 1), ("2", "1", 2, 1), (1, 1.5, 1, 1.5), (-1, 1, None, 1), (2.5, 1, None, 1), (True, 1, None, 1),
    ("two", 1, None, 1), (50, 1, None, 1), (2, 1.25, 2, None),
])
def test_stated_counts_are_cleaned(packs, raw_beds, raw_baths, beds, baths):
    item = rd.validate({"items": [paint(beds=raw_beds, baths=raw_baths)]}, packs).items[0]
    assert (item.beds, item.baths) == (beds, baths)


def test_code_overrides_the_models_size(packs):
    item = rd.validate({"items": [paint(unit_type="2x2", beds=2, baths=1)]}, packs).items[0]
    assert item.inputs["unit_type"] == "2x1" and not item.size_check


def test_studio_from_zero_beds(packs):
    item = rd.validate({"items": [paint(unit_type="1x1", beds=0)]}, packs).items[0]
    assert item.inputs["unit_type"] == "studio" and not item.size_check


@pytest.mark.parametrize("extra, words", [
    ({}, "does not say"), ({"beds": 2}, "does not say"), ({"beds": 2, "baths": 1.5}, "2 bed 1.5 bath"),
    ({"beds": 4, "baths": 2}, "not a size on your rate card"),
])
def test_undecided_sizes_carry_a_check(packs, extra, words):
    item = rd.validate({"items": [paint(**extra)]}, packs).items[0]
    assert words in item.size_check and item.sizes == ["studio", "1x1", "2x1", "2x2", "3x2"]


def test_packs_without_a_unit_type_have_no_size(packs):
    raw = {"unit": "316", "pack": "turnover.addons", "choices": {}, "counts": {"doors_repainted": 3}}
    item = rd.validate({"items": [raw]}, packs).items[0]
    assert item.sizes == [] and not item.size_check


def test_payload_round_trips_the_counts(packs):
    d = rd.validate({"items": [paint(beds=2, baths=1)]}, packs)
    again = rd.validate(json.loads(d.payload()), packs)
    assert again.items[0].inputs == d.items[0].inputs and (again.items[0].beds, again.items[0].baths) == (2, 1)


def test_apply_size(packs):
    item = rd.validate({"items": [paint()]}, packs).items[0]
    assert rd.apply_size(item, "2x2", confirmed=False) == "Answer the size check for unit 316 first."
    assert rd.apply_size(item, "2x2", confirmed=True) is None
    item = rd.validate({"items": [paint()]}, packs).items[0]
    assert rd.apply_size(item, "1x1", confirmed=False) is None and item.inputs["unit_type"] == "1x1"
    with pytest.raises(rd.DraftError):
        rd.apply_size(item, "penthouse", confirmed=True)


def _rows(client):
    from webapp.models import WorkItemRow
    return client.application.extensions["session_factory"]().query(WorkItemRow).all()


def test_confirm_refuses_an_open_size_check_then_accepts_the_answer(app, admin_client, packs):
    payload = rd.validate({"items": [paint()]}, packs).payload()
    before = len(_rows(admin_client))
    r = admin_client.post("/jobs/kitchen-smith/draft-from-request/confirm",
                          data={"_csrf": CSRF, "payload": payload, "take": ["0"], "size_0": "2x2"})
    assert r.status_code == 400 and "Answer the size check for unit 316" in r.get_data(as_text=True)
    assert len(_rows(admin_client)) == before
    r = admin_client.post("/jobs/kitchen-smith/draft-from-request/confirm",
                          data={"_csrf": CSRF, "payload": payload, "take": ["0"], "size_0": "2x2", "size_ok_0": "1"})
    assert r.status_code == 302 and len(_rows(admin_client)) == before + 1


def test_confirm_with_a_changed_size_uses_it(app, admin_client, packs):
    payload = rd.validate({"items": [paint(beds=2, baths=1)]}, packs).payload()
    r = admin_client.post("/jobs/kitchen-smith/draft-from-request/confirm",
                          data={"_csrf": CSRF, "payload": payload, "take": ["0"], "size_0": "3x2"})
    assert r.status_code == 302
    row = [w for w in _rows(admin_client) if w.name == "Unit 316 - Apartment painting"][-1]
    assert json.loads(row.inputs_json)["unit_type"] == "3x2"


def test_confirm_refuses_a_size_not_on_the_card(app, admin_client, packs):
    payload = rd.validate({"items": [paint(beds=2, baths=1)]}, packs).payload()
    r = admin_client.post("/jobs/kitchen-smith/draft-from-request/confirm",
                          data={"_csrf": CSRF, "payload": payload, "take": ["0"], "size_0": "penthouse"})
    assert r.status_code == 400


def test_draft_page_shows_the_size_picker_and_check(app, admin_client):
    class Fake:
        def draft(self, text, catalog, images=None):
            return {"items": [paint()]}, {"model": "fake", "input_tokens": 1, "output_tokens": 1}
    app.extensions["request_drafter"] = Fake()
    html = admin_client.post("/jobs/kitchen-smith/draft-from-request",
                             data={"_csrf": CSRF, "request_text": "Unit 316 walls and trim"}).get_data(as_text=True)
    assert 'name="size_0"' in html and 'name="size_ok_0"' in html and "does not say" in html


# ---- REQ-VW: the voice walk-through --------------------------------------------------------------------
class FakeTranscriber:
    def __init__(self, text="Same as 312. Full walls and trim. Free doors need a repaint.", unsure=("Free",)):
        self.text, self.unsure, self.paths = text, list(unsure), []

    def transcribe(self, path):
        self.paths.append(path)
        assert os.path.getsize(path) > 0
        return transcribe.Transcript(text=self.text, unsure=self.unsure, seconds=102.0)


def _audio(data=b"\x1aE\xdf\xa3 fake webm", name="walk.webm", mime="audio/webm"):
    return (io.BytesIO(data), name, mime)


def test_voice_off_without_a_transcriber(app, admin_client):
    app.extensions.pop("transcriber", None)
    html = admin_client.get("/jobs/kitchen-smith/walk").get_data(as_text=True)
    assert "Voice is turned off" in html
    r = admin_client.post("/jobs/kitchen-smith/walk", data={"_csrf": CSRF, "audio": _audio()},
                          content_type="multipart/form-data")
    assert r.status_code == 400


def test_walk_page_offers_the_recorder(app, admin_client):
    app.extensions["transcriber"] = FakeTranscriber()
    html = admin_client.get("/jobs/kitchen-smith/walk?unit=316").get_data(as_text=True)
    assert 'name="audio"' in html and 'accept="audio/*"' in html and 'value="316"' in html and "js/walk.js" in html
    assert "deleted right away" in html


def test_a_recording_becomes_text_to_fix_and_the_file_is_deleted(app, admin_client):
    fake = FakeTranscriber()
    app.extensions["transcriber"] = fake
    r = admin_client.post("/jobs/kitchen-smith/walk", data={"_csrf": CSRF, "unit": "316", "audio": _audio()},
                          content_type="multipart/form-data")
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and fake.paths and not os.path.exists(fake.paths[0])
    assert "Unit 316: Same as 312. Full walls and trim." in html_lib.unescape(html)
    assert "Check these words" in html and "Free" in html
    assert re.search(r'action="/jobs/kitchen-smith/draft-from-request"', html)


def test_the_file_is_deleted_when_transcription_fails(app, admin_client):
    class Broken(FakeTranscriber):
        def transcribe(self, path):
            self.paths.append(path)
            raise transcribe.TranscribeError("No speech was heard in the recording.")
    fake = Broken()
    app.extensions["transcriber"] = fake
    r = admin_client.post("/jobs/kitchen-smith/walk", data={"_csrf": CSRF, "audio": _audio()},
                          content_type="multipart/form-data")
    assert r.status_code == 400 and "No speech was heard" in r.get_data(as_text=True)
    assert fake.paths and not os.path.exists(fake.paths[0])


@pytest.mark.parametrize("mime", ["text/plain", "image/jpeg", "application/octet-stream"])
def test_only_audio_is_accepted(app, admin_client, mime):
    fake = FakeTranscriber()
    app.extensions["transcriber"] = fake
    r = admin_client.post("/jobs/kitchen-smith/walk", data={"_csrf": CSRF, "audio": _audio(mime=mime)},
                          content_type="multipart/form-data")
    assert r.status_code == 400 and fake.paths == []


def test_an_empty_or_missing_recording_is_refused(app, admin_client):
    app.extensions["transcriber"] = FakeTranscriber()
    r = admin_client.post("/jobs/kitchen-smith/walk", data={"_csrf": CSRF}, content_type="multipart/form-data")
    assert r.status_code == 400
    r = admin_client.post("/jobs/kitchen-smith/walk", data={"_csrf": CSRF, "audio": _audio(data=b"")},
                          content_type="multipart/form-data")
    assert r.status_code == 400


def test_walk_needs_the_office(app, client):
    assert client.get("/jobs/kitchen-smith/walk").status_code in (302, 401, 403)


@pytest.mark.parametrize("text, unit, out", [
    ("Walls and trim", "316", "Unit 316: Walls and trim"),
    ("Unit 316, walls", "316", "Unit 316, walls"),
    ("Same as 3160", "316", "Unit 316: Same as 3160"),
    ("walls", "", "walls"),
])
def test_with_unit(text, unit, out):
    assert transcribe.with_unit(text, unit) == out


def test_draft_page_links_to_the_walk(app, admin_client):
    class Fake:
        def draft(self, text, catalog, images=None):
            return {"items": []}, {}
    app.extensions["request_drafter"] = Fake()
    assert "/jobs/kitchen-smith/walk" in admin_client.get("/jobs/kitchen-smith/draft-from-request").get_data(as_text=True)
