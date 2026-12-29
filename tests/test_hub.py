"""The Hub page (jp-parent docs/spec-content-hub.md S-7): what the BFF asks narrative_engine and npc_maker for and tells the
page, and the page's words. What an add does is narrative_engine's (its campaign/tests/test_hub_in.py); the answers here
have its shapes.

    .venv/bin/python -m pytest -q tests/test_hub.py
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import httpx
import pytest

from appcode.bff.hub import OLD_ENGINE, OLD_MAKER, ONLY_ADMINS, HubPage
from services import npc_client, web_sessions
from tests.ne_files import problem

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "appcode"))
from ui import hub_text as text  # noqa: E402

ABOUT = {"by": "Ann", "basis": "original", "licence": "CC0", "rating": "teen", "about": "", "notes": ""}
SALT, WINTER = "saltmarch-00000001", "winter-00000002"
PIKE, WREN = "pike-00000003", "wren-00000004"


def run(coro):
    return asyncio.run(coro)


def item(kind, hub_id, name, source="Halo", version=1, **more):
    return {"kind": kind, "id": hub_id, "name": name, "version": version, "source": source, **ABOUT, "suggests": [],
            "characters": [], **more}


def person(hub_id, name, in_cast=True):
    return {"id": hub_id, "name": name, "in_cast": in_cast}


class Engine:
    """narrative_engine's hub routes, over a list of items."""

    def __init__(self, ne):
        ne.answer = self
        self.items = [
            item("setting", SALT, "Saltmarch"),
            item("era", WINTER, "The long winter", version=2, characters=[person(PIKE, "Pike"), person(WREN, "Wren", False)],
                 suggests=[{"kind": "setting", "id": SALT, "name": "Saltmarch", "why": "Tide magic is in it."},
                           {"kind": "style", "id": "ink-00000005", "name": "Ink", "why": ""}]),
            item("character", PIKE, "Pike"), item("character", PIKE, "Pike", source="Public", version=9)]
        self.problems, self.updates, self.adds = [], [], []
        self.here = {PIKE: {"template_id": "t1", "name": "Old Pike", "by": "name"}}
        self.old = False
        self.refuse = ""
        self.made, self.rules = [], "No thaw."          # hub-item calls: (path end, preview, body)

    def __call__(self, req):
        if req.url.path.endswith("/hub-item"):
            return self.hub_item(req)
        if "/hub/" not in req.url.path:
            return None
        if self.old:
            return httpx.Response(404, json={"detail": "Not Found"})
        path = req.url.path.split("/hub", 1)[1]
        if path == "/items":
            return httpx.Response(200, json={"items": self.items, "problems": self.problems})
        if path == "/updates":
            return httpx.Response(200, json={"items": self.updates})
        if path.startswith("/items/"):
            _, _, kind, hub_id = path.split("/")
            i = next(i for i in self.items if (i["kind"], i["id"]) == (kind, hub_id))
            out = {**i, "picture": False, "counts": {"lore": 6, "secrets": 4, "events": 1, "characters": 2}}
            if req.url.params.get("full") == "true":
                out["item"] = {"description": "Cold.", "rules": "No thaw.", "narrator_guidance": "Slowly.", "writing_style": "Dry.",
                               "lore": [{"content": "SECRET"}], "timeline": [{"name": "SECRET"}]}
            return httpx.Response(200, json=out)
        body = json.loads(req.content)
        if path == "/update":
            return httpx.Response(200, json={**body, "name": "The long winter", "version": 3, "waiting": []})
        self.adds.append(body)
        if self.refuse:
            return problem(400, self.refuse)
        return httpx.Response(200, json={
            "dry_run": body["dry_run"], "era": {"world_id": "w9", "name": "The long winter"} if body.get("era") else None,
            "setting": None, "waiting": [{"id": PIKE, "name": "Pike", "secrets": 3}] if not body["characters"] else [],
            "characters": [{"id": c["id"], "name": c["id"], "how": "added", "here": self.here.get(c["id"]), "wanted_by": []}
                           for c in body["characters"]]})


    def hub_item(self, req):
        body, preview = json.loads(req.content), req.url.params.get("preview") == "true"
        self.made.append(("/".join(req.url.path.split("/")[-3:-1]), preview, body))
        if not preview:
            return httpx.Response(200, content=b"PK the file", headers={"content-type": "application/zip"})
        return httpx.Response(200, json={
            "manifest": {"kind": "era", "id": f"minted-{len(self.made)}", "suggests": body.get("suggests") or [],
                         "characters": [person(PIKE, "Pike"), person("tom-1", "Tom")]},
            "texts": [{"where": "about the item › id", "text": f"minted-{len(self.made)}", "id": True},
                      {"where": "rules", "text": self.rules, "id": False}],
            "picture": False, "size": 9, "left_out": ["cast: a character who isn't in the project any more"]})


@pytest.fixture()
def engine(narrative_engine):
    return Engine(narrative_engine)


@pytest.fixture()
def page(cur, engine):
    return HubPage(_user=cur.claims)


# ---- the list -------------------------------------------------------------------------------------------------
def test_the_list_says_what_you_have(cur, narrative_engine, engine, page):
    worlds = narrative_engine.store("worlds", cur.project)
    worlds["a"] = {"id": "a", "name": "My Saltmarch", "kind": "setting", "extra": {"hub": {"id": SALT, "version": 1, "source": "Halo"}}}
    worlds["b"] = {"id": "b", "name": "Winter copy", "extra": {"hub": {"published": {"id": WINTER, "version": 2, "of": "x"}}}}
    narrative_engine.store("templates", cur.project)["t"] = {"id": "t", "name": "Pike", "extra": {
        "hub": {"published": {"id": PIKE, "version": 1, "of": "t"}}}}
    r = run(page.list())
    have = {(i["kind"], i["source"]): (i["have"] or {}).get("name") for i in r["items"]}
    assert have == {("setting", "Halo"): "My Saltmarch", ("era", "Halo"): None,      # a duplicate isn't the published one
                    ("character", "Halo"): "Pike", ("character", "Public"): "Pike"}
    assert (r["styles"], r["styles_error"], r["updates"]) == (False, "", [])          # not on npc_maker: no styles


def test_a_hub_that_cant_be_read_is_said_beside_the_rest(engine, page):
    engine.problems = [{"source": "Halo", "detail": "its folder can't be read"}]
    r = run(page.list())
    assert r["ok"] and len(r["items"]) == 4 and r["problems"] == engine.problems


def test_an_older_engine_one_that_is_down_and_nobody_signed_in(narrative_engine, engine, page):
    engine.old = True
    assert run(page.list()) == {"ok": False, "error": OLD_ENGINE}
    narrative_engine.down = True
    assert run(page.list())["service_down"]
    assert run(HubPage(_user={}).list())["signed_out"] and run(HubPage(_user={}).add(None, None, [], True))["signed_out"]


# ---- an era ---------------------------------------------------------------------------------------------------
def test_an_era_opens_with_what_the_three_questions_need(cur, narrative_engine, engine, page):
    narrative_engine.store("worlds", cur.project)["a"] = {"id": "a", "name": "Mine", "kind": "setting"}
    narrative_engine.store("worlds", cur.project)["b"] = {"id": "b", "name": "An era"}
    r = run(page.era({"id": WINTER, "version": 2, "source": "Halo"}))
    s = r["suggested"]
    assert (s["name"], s["in_hub"], s["have"], s["counts"]["lore"]) == ("Saltmarch", True, None, 6)
    assert r["mine"] == [{"id": "a", "name": "Mine"}] and [x["name"] for x in r["styles"]] == ["Ink"]
    pike, wren = r["people"]
    assert (pike["in_hub"], pike["source"], pike["version"], pike["secrets"]) == (True, "Halo", 1, 3)   # the era's own hub
    assert pike["here"]["name"] == "Old Pike"
    assert (wren["in_hub"], wren["in_cast"], wren["here"], wren["secrets"]) == (False, False, None, 0)
    assert all(a["dry_run"] for a in engine.adds) and [len(a["characters"]) for a in engine.adds] == [0, 1]
    assert engine.adds[1]["characters"][0]["name_taken"] == "beside"       # two of them may share a name you have


def test_what_was_picked_is_sent_and_nothing_else(engine, page):
    era = {"id": WINTER, "version": 2, "source": "Halo", "mark": 1}
    run(page.add(era, {"use": "none", "id": SALT}, [], False))
    run(page.add(era, {"use": "mine", "world_id": "a", "id": SALT}, [], True))
    run(page.add(None, {"use": "suggested", "id": SALT, "version": 1, "source": "Halo"},
                 [{"id": PIKE, "version": 1, "source": "Halo", "name_taken": "replace", "into": ["w"], "mark": 1}], True))
    asked = {"id": WINTER, "version": 2, "source": "Halo"}
    assert engine.adds == [
        {"era": asked, "setting": {"use": "none"}, "characters": [], "dry_run": False},
        {"era": asked, "setting": {"use": "mine", "world_id": "a"}, "characters": [], "dry_run": True},
        {"setting": {"use": "suggested", "id": SALT, "version": 1, "source": "Halo"}, "dry_run": True,
         "characters": [{"id": PIKE, "version": 1, "source": "Halo", "name_taken": "replace", "into": ["w"]}]}]


def test_the_rules_are_shown_without_the_secrets(engine, page):
    r = run(page.rules("era", {"id": WINTER, "version": 2, "source": "Halo"}))
    assert r == {"ok": True, "description": "Cold.", "rules": "No thaw.", "guidance": "Slowly.", "style": "Dry."}


def test_a_refusal_is_said_and_an_update_goes_through(engine, page):
    engine.refuse = "pick something to add"
    assert run(page.add(None, None, [], False)) == {"ok": False, "error": "Pick something to add"}
    assert run(page.update("era", "w1"))["version"] == 3


# ---- portrait styles --------------------------------------------------------------------------------------------
INK = "ink-00000005"


@pytest.fixture()
def maker(cur, monkeypatch):
    """npc_maker's hub and style routes; `answers`: path end -> response."""
    monkeypatch.setenv("WHIMSY_NPC_MAKER", "on")
    web_sessions.keep_moved(cur.user.id, cur.project, "2026-12-14T00:00:00+00:00")
    seen: list = []
    answers = {
        "/hub/items": httpx.Response(200, json={"items": [item("style", INK, "Ink", version=2)], "problems": []}),
        "/portrait-templates": httpx.Response(200, json={"default": "p", "templates": [
            {"id": "s1", "template": {"name": "My ink"}, "hub": {"id": INK, "version": 1, "source": "Halo"}},
            {"id": "s2", "template": {"name": "Own"}, "hub": None}]}),
        "/hub/add": httpx.Response(200, json={"styles": [{"added_as": "Ink 2", "how": "added"}], "characters": [],
                                              "notes": ["it will be drawn with another model"]})}

    def handle(req):
        seen.append(req)
        a = next(a for end, a in answers.items() if req.url.path.endswith(end))
        return a(req) if callable(a) else a
    npc_client.use_transport(httpx.MockTransport(handle))
    yield type("M", (), {"seen": seen, "answers": answers})
    npc_client.use_transport(None)


def test_a_style_is_added_and_the_default_never_asked_for(engine, page, maker):
    r = run(page.list())
    [ink] = [i for i in r["items"] if i["kind"] == "style"]
    assert r["styles"] and ink["have"] == {"id": "s1", "name": "My ink", "version": 1}
    got = run(page.add_style({"id": INK, "version": 2, "source": "Halo"}))
    assert got["added"]["added_as"] == "Ink 2" and got["notes"] == ["it will be drawn with another model"]
    writes = [q for q in maker.seen if q.method != "GET"]
    assert [q.url.path.rsplit("/api/v1/", 1)[1].split("/", 2)[-1] for q in writes] == ["hub/add"]
    assert json.loads(writes[0].content)["styles"] == [{"id": INK, "version": 2, "source": "Halo", "name_taken": "keep"}]


def test_npc_maker_old_or_down_leaves_the_rest_of_the_hub(engine, page, maker):
    maker.answers["/hub/items"] = httpx.Response(404, json={"detail": "Not Found"})
    r = run(page.list())
    assert r["ok"] and len(r["items"]) == 4 and r["styles"] and r["styles_error"] == OLD_MAKER
    maker.answers["/hub/items"] = httpx.Response(503)
    assert run(page.list())["styles_error"] == npc_client.DOWN


def test_a_project_not_on_npc_maker_adds_no_style(engine, page):
    assert not run(page.add_style({"id": INK, "version": 1, "source": "Halo"}))["ok"]


# ---- sharing (S-8) ----------------------------------------------------------------------------------------------
SAID = {"by": "Ann", "about": " Cold. ", "basis": "fan work", "rating": "teen", "style": INK, "id": "forged"}


@pytest.fixture()
def admin(cur, jp_auth, engine, maker):
    """The signed-in player as an admin, and npc_maker taking what is published."""
    from dataclasses import replace
    accounts = jp_auth.store.accts
    accounts[cur.user.id] = replace(accounts[cur.user.id], is_admin=True)
    from whimsy_web import auth
    auth.recheck(cur.user.id)
    maker.answers["/hub/items"] = lambda q: httpx.Response(
        200, json={"items": [item("style", INK, "Ink")], "problems": []}) if q.method == "GET" else httpx.Response(
        201, json=item("era", WINTER, "The long winter", version=3))
    engine.items.append(item("style", INK, "Ink"))
    return maker


def test_only_an_admin_shares_whatever_the_page_sends(engine, page, maker):
    no = {"ok": False, "error": ONLY_ADMINS}
    assert run(page.share_start("world", "w1")) == no and run(page.share_preview("world", "w1", SAID)) == no
    assert run(page.share("world", "w1", SAID, "x")) == no
    assert run(page.share_start("style", "s1")) == run(page.share("style", "s1", SAID, "x")) == no
    assert engine.made == [] and not [q for q in maker.seen if q.method != "GET"]
    assert run(HubPage(_user={}).share("world", "w1", SAID, "x"))["signed_out"]


def test_what_was_read_is_what_goes_out(engine, page, admin):
    got = run(page.share_preview("world", "w1", SAID))
    assert got["missing"] == ["Tom"] and got["left_out"] and [t["text"] for t in got["texts"] if not t["id"]] == ["No thaw."]
    r = run(page.share("world", "w1", SAID, got["read"]))
    assert r["ok"] and r["item"]["version"] == 3
    body = {"by": "Ann", "about": "Cold.", "basis": "fan work", "rating": "teen", "notes": "",
            "suggests": [{"kind": "style", "id": INK, "name": "Ink"}]}
    assert engine.made == [("worlds/w1", True, body), ("worlds/w1", True, body), ("worlds/w1", False, body)]
    [sent] = [q for q in admin.seen if q.method == "POST"]
    assert sent.url.path == "/api/v1/hub/items" and sent.content == b"PK the file"
    assert sent.headers["content-type"] == "application/zip" and sent.headers["authorization"].startswith("Bearer ")


def test_a_text_that_changed_has_to_be_read_again(engine, page, admin):
    read = run(page.share_preview("character", "t1", SAID))["read"]
    engine.rules = "It thaws."
    r = run(page.share("character", "t1", SAID, read))
    assert r["changed"] and not r["ok"]
    assert [m[:2] for m in engine.made] == [("templates/t1", True)] * 2          # no version used up, nothing sent
    assert not [q for q in admin.seen if q.method == "POST"]


def test_what_it_is_has_to_be_said_first(engine, page, admin):
    r = run(page.share_preview("world", "w1", {"by": "Ann", "basis": "", "rating": " "}))
    assert r == {"ok": False, "error": "Say what it is, who it is for first."} and engine.made == []


def test_npc_makers_no_is_said(engine, page, admin):
    admin.answers["/hub/items"] = httpx.Response(403, json={"detail": "no"})
    read = run(page.share_preview("world", "w1", SAID))["read"]
    assert run(page.share("world", "w1", SAID, read)) == {"ok": False, "error": ONLY_ADMINS}


def test_the_form_starts_with_what_was_said_last(cur, narrative_engine, engine, page, admin):
    worlds = narrative_engine.store("worlds", cur.project)
    mark = {"hub": {"published": {"id": WINTER, "version": 2, "of": "b"}}}
    worlds["b"], worlds["c"] = {"id": "b", "name": "Winter", "extra": mark}, {"id": "c", "name": "Copy", "extra": mark}
    r = run(page.share_start("world", "b"))
    assert (r["kind"], r["last"]["version"], r["last"]["basis"]) == ("era", 2, "original")
    assert r["suggested"] == [INK] and r["styles"] == [{"id": INK, "name": "Ink"}]
    assert run(page.share_start("world", "c"))["last"] is None                  # a duplicate is an item of its own


def test_a_style_of_ones_own_is_shared_from_npc_maker(engine, page, admin):
    texts = [{"where": "name", "text": "Own"}, {"where": "style › medium", "text": "ink"}]
    admin.answers["/portrait-templates"] = httpx.Response(200, json={"templates": [
        {"id": "s1", "built_in": False, "template": {"name": "Own"}, "hub": {"published": {"id": INK, "version": 1, "of": "s1"}}},
        {"id": "p", "built_in": True, "template": {"name": "Preset"}, "hub": None}]})
    # As npc_maker answers: ids and dates among the texts, unmarked, and new each time.
    admin.answers["/hub-item"] = lambda q: httpx.Response(200, json={"manifest": {"id": INK}, "size": 9, "texts": [
        {"where": "about the item › published_at", "text": str(len(admin.seen))}, *texts]}) \
        if q.url.params.get("preview") else httpx.Response(200, content=b"PK the style")
    r = run(page.share_start("style", "s1"))
    assert (r["kind"], r["name"], r["last"]["version"]) == ("style", "Own", 1)
    assert not run(page.share_start("style", "p"))["ok"]
    got = run(page.share_preview("style", "s1", SAID))
    assert [t["text"] for t in got["texts"] if not t["id"]] == ["Own", "ink"] and got["left_out"] == got["missing"] == [] and not got["picture"]
    assert run(page.share("style", "s1", SAID, "another"))["changed"]
    assert not [q for q in admin.seen if q.method == "POST" and not q.url.params.get("preview")]
    assert run(page.share("style", "s1", SAID, got["read"]))["ok"] and engine.made == []
    made, sent = [q for q in admin.seen if q.method == "POST" and not q.url.params.get("preview")]
    assert made.url.path.endswith("/portrait-templates/s1/hub-item") and sent.content == b"PK the style"
    assert json.loads(made.content) == {"by": "Ann", "about": "Cold.", "basis": "fan work", "rating": "teen", "notes": ""}


def test_what_a_portrait_is_drawn_from_is_read_first():
    def t(where, **more):
        return {"where": where, "text": where, **more}
    words, ids = text.review([t("name"), t("about the item › id", id=True), t("extensions › whimsy › look › hair"), t("appearance")])
    assert [x["where"] for x in words] == ["extensions › whimsy › look › hair", "appearance", "name"] and len(ids) == 1
    assert text.not_there([]) == "" and "Tom" in text.not_there(["Tom"])


# ---- the words ----------------------------------------------------------------------------------------------------
def test_worlds_are_listed_with_their_eras():
    era = item("era", WINTER, "The long winter", suggests=[{"kind": "setting", "id": SALT, "name": "Saltmarch"}])
    items = [era, item("era", "alone-1", "Alone"), item("setting", SALT, "Saltmarch"), item("character", PIKE, "Pike")]

    def shape(*a):
        return [(n, [i["name"] for i in g]) for n, g in text.listed(items, *a)]
    assert shape("era") == [("Saltmarch", ["Saltmarch", "The long winter"]), ("", ["Alone"])]
    assert shape("era", "WINTER long") == [("Saltmarch", ["The long winter"])]
    assert shape("character") == [("", ["Pike"])]
    assert text.listed([era], "era")[0][0] == "Saltmarch"                     # its World isn't in the hub: the name it gave


def test_it_says_what_is_there_and_what_no_world_costs():
    assert text.holds({"lore": 1, "secrets": 0, "events": 2}) == "1 note and 2 events"
    assert text.holds({"lore": 6, "secrets": 4, "events": 0}) == "6 notes, 4 of them secret" and text.holds({}) == ""
    said = text.without_world({"name": "Saltmarch", "counts": {"lore": 6}, "why": "Tide magic is in it."})
    assert said == ("What holds in every era of Saltmarch stays out: 6 notes, and its rules. The author says: Tide magic is "
                    "in it.")


def test_the_plan_and_what_waits():
    here = {"name": "Old Pike"}
    d = {"era": {"name": "The long winter"}, "setting": None, "characters": [
        {"name": "Pike", "how": "kept", "here": here}, {"name": "Wren", "how": "added", "here": None},
        {"name": "Tom", "how": "replaced", "here": {"name": "Tom"}}]}
    assert text.plan(d) == ["Era: The long winter", "No World", "Character: Pike, as your own Old Pike", "Character: Wren",
                            "Character: Tom, in place of your Tom"]
    assert text.plan({"setting": {"name": "Saltmarch", "how": "here"}}) == ["World: Saltmarch, which you have already"]
    assert text.waits([]) == "" and text.waits([{"name": "Pike", "secrets": 1}]).startswith(
        "1 secret waits for characters who aren't here: Pike (1).")
    assert "only be added beside" in text.update_note({"edited": True, "kind": "era"})
