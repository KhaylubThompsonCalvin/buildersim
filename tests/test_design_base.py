"""Design base (slice 3): field-ledger shell, phone tab bar, Create menu,
unit tag. Look and navigation only; no pricing or permission logic."""
from __future__ import annotations

import re

from tests.conftest import login, make_end_user


def _nav(html: str) -> str:
    return html[html.index('class="tabbar"'):html.index("</nav>")]


def test_shell_loads_fonts_and_screen_group_css(admin_client):
    html = admin_client.get("/").get_data(as_text=True)
    assert "family=Public+Sans" in html and "Source+Serif+4" in html
    for name in ("app.css", "office.css", "portal.css", "public.css"):
        assert f"/static/css/{name}" in html
    assert html.index("css/app.css") < html.index("css/office.css")


def test_office_tab_bar_order_and_rail_extras(admin_client):
    nav = _nav(admin_client.get("/").get_data(as_text=True))
    phone = re.findall(r'<a href="([^"]+)" class="(?![^"]*rail-only)[^"]*"', nav)
    assert phone == ["/", "/jobs/", "/new", "/admin/users", "/admin/"]
    for href in ("/schedule", "/price-book", "/admin/analytics", "/settings"):
        assert re.search(rf'<a href="{href}" class="rail-only', nav), href
    assert 'aria-current="page"' in nav


def test_create_menu_lists_real_actions(admin_client):
    html = admin_client.get("/new").get_data(as_text=True)
    for words in ("Quote from a text", "Quote from photos", "New job by hand",
                  "Message a manager", "Invoice a finished unit"):
        assert words in html
    nav = _nav(html)
    assert re.findall(r'<a href="([^"]+)" class="[^"]*\bactive\b', nav) == ["/new"]
    assert 'href="/jobs/new"' in html and 'href="/admin/users"' in html


def test_create_menu_job_picker_links_each_job(admin_client):
    html = admin_client.get("/new?for=text").get_data(as_text=True)
    assert "Which job?" in html
    assert re.search(r'href="/jobs/[^"/]+/draft-from-request"', html)
    html = admin_client.get("/new?for=invoice").get_data(as_text=True)
    assert re.search(r'href="/jobs/[^"/]+/invoices/new"', html)
    # an unknown pick falls back to the menu
    html = admin_client.get("/new?for=nope").get_data(as_text=True)
    assert "Which job?" not in html and "New job by hand" in html


def test_create_menu_is_office_only(app, client):
    assert client.get("/new").status_code in (302, 401, 403)
    make_end_user(app)
    c = app.test_client()
    login(c, "customer@test.local", "customer-pass-123")
    assert c.get("/new").status_code in (302, 403, 404)


def test_portal_nav_still_works(app):
    make_end_user(app)
    c = app.test_client()
    login(c, "customer@test.local", "customer-pass-123")
    html = c.get("/portal/").get_data(as_text=True)
    nav = _nav(html)
    for label in ("My jobs", "Messages", "Account"):
        assert label in nav
    assert "/new" not in nav and ">Admin<" not in html


def test_unit_tag_macro(app):
    with app.test_request_context():
        tpl = app.jinja_env.from_string(
            "{% from 'components/macros.html' import unit_tag %}"
            "{{ unit_tag('312', '2x1') }}|{{ unit_tag('314') }}|{{ unit_tag(none) }}")
        out = tpl.render()
    assert out == ('<span class="unit-tag">312 · 2x1</span>|'
                   '<span class="unit-tag">314</span>|')
