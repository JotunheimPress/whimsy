"""Portraits the browser may keep (whimsy_web/image_cache.py), through the real web app: pytincture marks every
signed-in answer no-store, so testing the /pmedia routes alone passed while every screen downloaded them again.

    .venv/bin/python -m pytest -q tests/test_image_cache.py
"""
from __future__ import annotations

import sys
import types
from urllib.parse import quote

import pytest

from tests.fake_auth import PASSWORD
from tests.test_library_ne import _png
from tests.test_web_sign_in import _person, _projects, _sign_in, browser, web  # noqa: F401


@pytest.fixture
def player(browser, jp_auth, narrative_engine):  # noqa: F811
    """A signed-in browser, whose project has a card and a persona with a portrait."""
    who = _person(jp_auth, "Gale")
    assert _sign_in(browser, "gale", PASSWORD).status_code == 303
    browser.get("/pmedia/card/none.png")                                     # the first visit makes the project
    [(project, _)] = [(p.id, r) for p, r in jp_auth.store.projects_of(who.id)]
    narrative_engine.templates.setdefault(project, {})["c1"] = {
        "id": "c1", "name": "Mara", "image": _png(), "updated_at": "2026-12-01T00:00:00"}
    narrative_engine.store("players", project)["p1"] = {
        "id": "p1", "name": "Ash", "image": _png(), "updated_at": "2026-12-01T00:00:00"}
    browser.card = narrative_engine.templates[project]["c1"]
    return browser


@pytest.mark.parametrize("url", ["/pmedia/card/c1.webp", "/pmedia/persona/p1.webp", "/pmedia/card/c1.png",
                                 "/pmedia/persona/p1.png"])
def test_a_portrait_is_kept_and_only_asked_about(player, url):
    first = player.get(url)
    assert first.status_code == 200 and first.headers["content-type"] == f"image/{url[-4:].strip('.')}"
    assert first.headers["cache-control"] == "private, no-cache"
    assert "vary" not in first.headers and "pragma" not in first.headers
    again = player.get(url, headers={"if-none-match": first.headers["etag"]})
    assert again.status_code == 304 and not again.content
    assert again.headers["cache-control"] == "private, no-cache"


def test_a_changed_portrait_is_sent_again(player):
    tag = player.get("/pmedia/card/c1.png").headers["etag"]
    player.card["updated_at"] = "2026-12-02T00:00:00"
    assert player.get("/pmedia/card/c1.png", headers={"if-none-match": tag}).status_code == 200


def test_the_next_person_on_the_same_browser_is_not_shown_it(player, jp_auth):
    tag = player.get("/pmedia/card/c1.png").headers["etag"]
    player.cookies.clear()
    asked = {"if-none-match": tag}
    assert player.get("/pmedia/card/c1.png", headers=asked).status_code == 401
    _person(jp_auth, "Wren")
    assert _sign_in(player, "wren", PASSWORD).status_code == 303
    assert player.get("/pmedia/card/c1.png", headers=asked).status_code == 404


def test_everything_else_is_still_never_kept(player):
    for url in ("/pmedia/card/none.png", "/pmedia/card/c1/export.png", "/whimsy/"):
        assert "no-store" in player.get(url).headers["cache-control"], url


# ---- one address per picture (appcode/ui/common.py) ----------------------------------------------------------
@pytest.fixture
def common(monkeypatch):
    """ui.common outside the browser, which it only touches for encodeURIComponent here."""
    ffi = types.ModuleType("pyodide.ffi")
    ffi.create_proxy = lambda f: f
    wapyt = types.ModuleType("wapyt")
    wapyt.message = None
    for name, mod in {"js": types.SimpleNamespace(encodeURIComponent=lambda s: quote(str(s), safe="")),
                      "pyodide": types.ModuleType("pyodide"), "pyodide.ffi": ffi, "wapyt": wapyt}.items():
        monkeypatch.setitem(sys.modules, name, mod)
    monkeypatch.delitem(sys.modules, "ui.common", raising=False)
    import ui.common
    yield ui.common
    sys.modules.pop("ui.common", None)


def test_every_screen_uses_the_same_address(common):
    assert common.portrait_url("c1") == "/pmedia/card/c1.webp"
    seen = common.portrait_url("c1", "2026-12-01T10:00")
    assert seen == "/pmedia/card/c1.webp?v=2026-12-01T10%3A00" == common.portrait_url("c1")
    assert common.portrait_url("c1", "2026-12-02") == common.portrait_url("c1") != seen
    assert common.portrait_url("c2") == "/pmedia/card/c2.webp"
    before = common.persona_url("p1")
    assert before == common.persona_url("p1") != common.persona_url("p1", "5") == common.persona_url("p1")


def test_a_download_is_the_full_picture_under_the_characters_name(common):
    url = common.portrait_url("c1", "5")
    assert common.full_size(url) == "/pmedia/card/c1.png?v=5"
    assert common.picture_name('Mara "the/Lamp": Vey.') == "Mara the Lamp Vey.png"
    assert common.picture_name("..") == "portrait.png"
    assert 'href="/pmedia/card/c1.png?v=5"' in common.download_html("Mara", url)
    assert " hidden" in common.download_html("Mara", "") and "href" not in common.download_html("Mara", "")
