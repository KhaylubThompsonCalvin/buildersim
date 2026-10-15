"""Turning on AI drafting (skeleton for the owner's key, 2026-10-15).

REQ-AI1 `flask ai-status` says whether AI drafting is on, whether the key is set, and the model; it
        never prints the key, and costs nothing.
REQ-AI2 `flask ai-check` sends ONE fictional turnover request only after a yes (a prompt or --yes), then
        prints the validated draft and the token counts; with no key it stops before sending anything.
REQ-AI3 A refused key is reported as a refused key (not a generic failure).
"""
from __future__ import annotations

import httpx

from tests.test_request_draft import GOOD, FakeDrafter
from webapp.services import request_draft as rd


def test_status_off_without_a_key(app):
    app.config["ANTHROPIC_API_KEY"] = ""
    out = app.test_cli_runner().invoke(args=["ai-status"]).output
    assert "AI drafting: off" in out and "BUILDERSIM_ANTHROPIC_API_KEY: MISSING" in out and "claude-haiku-5-5" in out


def test_status_on_never_prints_the_key(app):
    app.config["ANTHROPIC_API_KEY"] = "sk-ant-secret-value-123"
    out = app.test_cli_runner().invoke(args=["ai-status"]).output
    assert "AI drafting: on" in out and "BUILDERSIM_ANTHROPIC_API_KEY: set" in out
    assert "secret-value" not in out and "sk-ant" not in out


def test_check_stops_without_a_key(app):
    app.config["ANTHROPIC_API_KEY"] = ""
    app.extensions.pop("request_drafter", None)
    r = app.test_cli_runner().invoke(args=["ai-check", "--yes"])
    assert r.exit_code != 0 and "no API key" in r.output


def test_check_asks_first_and_can_be_declined(app):
    fake = FakeDrafter(GOOD)
    app.extensions["request_drafter"] = fake
    r = app.test_cli_runner().invoke(args=["ai-check"], input="n\n")
    assert r.exit_code != 0 and fake.seen is None


def test_check_prints_the_validated_draft(app):
    fake = FakeDrafter(GOOD)
    app.extensions["request_drafter"] = fake
    r = app.test_cli_runner().invoke(args=["ai-check", "--yes"])
    assert r.exit_code == 0, r.output
    assert "Unit 204 - Apartment painting" in r.output and "tokens" in r.output and fake.seen[0] == rd.SAMPLE_REQUEST


def test_a_refused_key_is_named():
    drafter = rd.AnthropicDrafter("bad", client=httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(401, json={"error": {"type": "authentication_error"}}))))
    try:
        drafter.draft("x", [])
    except rd.DraftError as exc:
        assert "key was refused" in str(exc)
    else:
        raise AssertionError("expected DraftError")


def _status(code, message, error_code=None):
    body = {"type": "error", "error": {"type": "x", "message": message}}
    if error_code:
        body["error"]["details"] = {"error_code": error_code}
    return rd.AnthropicDrafter("k", client=httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(code, json=body))))


def test_spend_limits_are_named():
    # Anthropic docs (platform.claude.com/docs/en/api/rate-limits, read 2026-10-15): your own limit answers 400
    # "You have reached your specified API usage limits"; the tier cap answers 429 enforced_spend_limit_reached.
    for drafter in (_status(400, "You have reached your specified API usage limits. Access resumes ..."),
                    _status(429, "You have reached your API usage limits", "enforced_spend_limit_reached")):
        try:
            drafter.draft("x", [])
        except rd.DraftError as exc:
            assert "spend limit" in str(exc)
        else:
            raise AssertionError("expected DraftError")
