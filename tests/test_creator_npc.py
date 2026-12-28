"""Create with AI makes characters with npc_maker's interview (NPC_MAKER_PLAN.md S-6, D-6, D-8), through the real
Creator BFF and sign-in (tests/fake_auth.py), the fake narrative_engine (tests/conftest.py) and a stand-in
npc_maker here that answers with a real npc_maker interview view (tests/fixtures/npc_interview_character.json,
made by npc_maker's own `main._interview_view` on 2026-12-14).

    .venv/bin/python -m pytest -q tests/test_creator_npc.py
"""
from __future__ import annotations

import asyncio
import base64
import copy
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "appcode"))

from appcode.bff.creator import Creator
from services import npc_client, npc_creator, web_sessions
from tests.fake_auth import signed_in
from ui import basis

# From npc_maker before it asked what a character is based on, and since (made the same way on 2026-12-28).
VIEW = json.loads((Path(__file__).parent / "fixtures" / "npc_interview_character.json").read_text())
BASED = json.loads((Path(__file__).parent / "fixtures" / "npc_interview_based_on.json").read_text())


def run(coro):
    return asyncio.run(coro)


async def collect(gen):
    return [e async for e in gen]


class Maker:
    """npc_maker's interview routes, in memory, answering in its own view's shape."""

    def __init__(self, ne):
        self.ne = ne
        self.views: dict = {}
        self.requests: list = []
        self.down = False
        self.shows_after: int | None = 0          # reads of the new character before narrative_engine has it
        self.project = ""
        npc_client.use_transport(httpx.MockTransport(self))

    def _view(self, iid, **change):
        v = self.views[iid]
        v.update(change)
        return httpx.Response(200, json=v)

    def __call__(self, req):
        self.requests.append(req)
        if self.down:
            raise httpx.ConnectError("down", request=req)
        tail = req.url.path.split(f"/projects/{self.project}", 1)[-1]
        parts = tail.strip("/").split("/")
        body = json.loads(req.content) if req.content else {}
        if tail == "/interviews":
            if req.method == "POST":
                iid = f"iv{len(self.views) + 1}"
                self.views[iid] = {**copy.deepcopy(VIEW), "id": iid, "title": body["title"],
                                   "updated_at": "2026-12-14T12:00:00"}
                return httpx.Response(201, json=self.views[iid])
            return httpx.Response(200, json=[{"id": i, "kind": "character", "title": v["title"], "status": v["status"],
                                              "updated_at": v["updated_at"], "answered": 0, "aspects": 21}
                                             for i, v in self.views.items()])
        iid = parts[1] if len(parts) > 1 else ""
        if iid not in self.views:
            return httpx.Response(404, headers={"content-type": "application/problem+json"},
                                  json={"type": "urn:jotunheim:problem:not-found", "detail": "no such interview"})
        if len(parts) == 2:
            if req.method == "DELETE":
                del self.views[iid]
                return httpx.Response(204)
            return httpx.Response(200, json=self.views[iid])
        step = parts[2]
        if step in ("next", "answer", "generate", "sources"):
            status = "generated" if step == "generate" else "asking"
            v = {**self.views[iid], "status": status}
            self.views[iid] = v
            events = [{"progress": "Noting that down"}, {"ping": True}, {"done": True, "interview": v}]
            return httpx.Response(200, headers={"content-type": "text/event-stream"},
                                  content=b"".join(f"data: {json.dumps(e)}\n\n".encode() for e in events))
        if step == "aspects":
            return self._view(iid, aspects={**self.views[iid]["aspects"], parts[3]: {"status": "user", "value": body["value"]}})
        if step == "basis":
            if self.views[iid]["status"] != "asking":
                return httpx.Response(409, headers={"content-type": "application/problem+json"},
                                      json={"type": "urn:jotunheim:problem:conflict", "detail": "it is generated already"})
            return self._view(iid, **body)
        if step == "import":
            card_id = "npc-made-1"
            self.ne.later = (self.shows_after, self.project, card_id)
            return self._view(iid, status="imported",
                              imported={"open": f"#/create/{card_id}", "label": "Mara", "card_id": card_id})
        return httpx.Response(404)


@pytest.fixture
def setup(jp_auth, narrative_engine, monkeypatch):
    monkeypatch.setenv("WHIMSY_NPC_MAKER", "on")
    monkeypatch.setattr(npc_creator, "SEEN_POLL_S", 0.01)
    cur = signed_in(jp_auth, "Gale")
    web_sessions.keep_moved(cur.user.id, cur.project, "2026-12-14T00:00:00+00:00")
    maker = Maker(narrative_engine)
    maker.project = cur.project
    narrative_engine.later = None
    real = narrative_engine._catalog

    def catalog(req):                     # the imported character turns up in narrative_engine after a few reads
        if narrative_engine.later and req.method == "GET" and "/templates/" in req.url.path:
            left, project, tid = narrative_engine.later
            if left is not None and left <= 0:
                narrative_engine.templates.setdefault(project, {})[tid] = {
                    "id": tid, "name": "Mara", "updated_at": "2026-12-14T12:01:00+00:00"}
                narrative_engine.later = None
            elif left is not None:
                narrative_engine.later = (left - 1, project, tid)
        return real(req)
    narrative_engine._catalog = catalog
    yield SimpleNamespace(cur=cur, maker=maker, creator=Creator(_user=cur.claims), ne=narrative_engine)
    npc_client.use_transport(None)


def _local_interviews(cur):
    return list(Path(cur.creators).glob("*")) if Path(cur.creators).exists() else []


# ---- which interviews go to npc_maker -------------------------------------------------------------------
def test_a_new_character_interview_is_npc_makers_with_a_marked_id(setup):
    s = setup
    r = run(s.creator.start("character", "Mara"))
    assert r["ok"] and r["data"]["id"] == "npc-iv1" and r["data"]["title"] == "Mara"
    [req] = s.maker.requests
    assert json.loads(req.content) == {"kind": "character", "title": "Mara"}
    body = req.headers["authorization"].removeprefix("Bearer ").split(".")[1]
    got = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    assert got["project_id"] == s.cur.project and got["role"] == "owner"
    assert _local_interviews(s.cur) == []


@pytest.mark.parametrize("kind, world", [("world", ""), ("player_character", ""), ("character", "w1")])
def test_other_kinds_and_a_character_from_a_world_stay_whimsys(setup, kind, world):
    s = setup
    r = run(s.creator.start(kind, "x", world))
    assert not s.maker.requests
    assert not str((r.get("data") or {}).get("id", "")).startswith("npc-")


def test_switched_off_or_not_moved_it_is_whimsys(setup, monkeypatch):
    s = setup
    monkeypatch.delenv("WHIMSY_NPC_MAKER")
    r = run(s.creator.start("character", "x"))
    assert r["ok"] and not r["data"]["id"].startswith("npc-") and not s.maker.requests
    monkeypatch.setenv("WHIMSY_NPC_MAKER", "on")
    web_sessions.keep_project(s.cur.user.id, "another", True)             # this project no longer recorded moved
    r = run(s.creator.start("character", "y"))
    assert not r["data"]["id"].startswith("npc-") and not s.maker.requests


# ---- every step goes to npc_maker, with the id marked both ways -------------------------------------------
def test_each_step_reaches_npc_maker_with_the_bare_id(setup):
    s = setup
    iid = run(s.creator.start("character", "Mara"))["data"]["id"]
    assert run(s.creator.get(iid))["data"]["id"] == iid
    for events in (run(collect(s.creator.begin(iid))), run(collect(s.creator.answer(iid, "a sailor"))),
                   run(collect(s.creator.add_source(iid, "notes.md", "aGk="))), run(collect(s.creator.generate(iid)))):
        assert events[0] == {"progress": "Noting that down"} and events[-1]["interview"]["id"] == iid
    assert run(s.creator.edit(iid, "name", "Mara Vey"))["data"]["aspects"]["name"]["value"] == "Mara Vey"
    paths = [r.url.path.split("/interviews", 1)[-1] for r in s.maker.requests]
    assert paths == ["", "/iv1", "/iv1/next", "/iv1/answer", "/iv1/sources", "/iv1/generate", "/iv1/aspects/name"]
    assert json.loads(s.maker.requests[3].content) == {"text": "a sailor", "action": "answer"}
    assert run(s.creator.delete(iid)) == {"ok": True, "data": {"ok": True}}
    assert "iv1" not in s.maker.views


def test_the_list_holds_both_newest_first_and_whimsys_alone_when_npc_maker_is_down(setup):
    s = setup
    run(s.creator.start("world", "Old world"))                          # Whimsy's own
    run(s.creator.start("character", "Mara"))
    got = run(s.creator.overview())
    ids = [i["id"] for i in got["interviews"]]
    assert "npc-iv1" in ids and len(ids) == 2
    s.maker.down = True
    got = run(s.creator.overview())
    assert got["ok"] and [i["id"] for i in got["interviews"]] == [i for i in ids if not i.startswith("npc-")]


def test_npc_maker_down_or_refusing_says_so(setup):
    s = setup
    s.maker.down = True
    assert run(s.creator.start("character", "x"))["error"] == "The character maker isn't answering. Try again in a moment."
    assert run(collect(s.creator.answer("npc-iv9", "x")))[-1] == {
        "error": "The character maker isn't answering. Try again in a moment."}
    s.maker.down = False
    assert run(s.creator.get("npc-gone"))["error"] == "That isn't there any more."
    assert run(collect(s.creator.generate("npc-gone"))) == [{"error": "That isn't there any more."}]


# ---- importing -----------------------------------------------------------------------------------------
def test_an_import_waits_for_narrative_engine_then_opens_the_studio(setup):
    s = setup
    s.maker.shows_after = 2
    iid = run(s.creator.start("character", "Mara"))["data"]["id"]
    got = run(s.creator.do_import(iid))
    assert got["ok"] and got["data"]["id"] == iid
    assert got["data"]["imported"] == {"open": "#/create/npc-made-1", "label": "Mara", "card_id": "npc-made-1"}


def test_an_import_narrative_engine_is_slow_to_show_says_so_instead_of_opening_it(setup, monkeypatch):
    s = setup
    s.maker.shows_after = None
    monkeypatch.setattr(npc_creator, "SEEN_WAIT_S", 0.05)
    iid = run(s.creator.start("character", "Mara"))["data"]["id"]
    made = run(s.creator.do_import(iid))["data"]["imported"]
    assert "open" not in made and made["label"] == "Mara" and made["note"]


def test_its_files_are_not_offered(setup):
    s = setup
    iid = run(s.creator.start("character", "Mara"))["data"]["id"]
    assert run(s.creator.files(iid))["ok"] is False


# ---- npc_maker's interview reads in Whimsy's page --------------------------------------------------------
def test_npc_makers_interview_has_every_field_whimsys_page_reads():
    import main
    from services import creator

    own = main._interview_view(creator.start("character", "x"))
    assert set(VIEW) == set(own)
    for a in VIEW["aspect_list"]:
        assert {"key", "label", "shape", "required", "choices", "hint"} <= set(a)
        assert a["shape"] in ("text", "list", "choice")
    assert set(VIEW["turns"][0]) >= {"role", "text", "options", "aspect"}
    assert VIEW["status"] == own["status"] and VIEW["kind"] == own["kind"] == "character"


# ---- what a character is based on (npc_maker's CHARACTER_BASIS_PLAN.md S-6) --------------------------------
def test_the_choice_shows_only_for_an_npc_maker_that_has_it(setup):
    s = setup
    iid = run(s.creator.start("character", "Fiona"))["data"]["id"]
    older = run(s.creator.get(iid))["data"]
    assert iid.startswith("npc-") and not basis.offered(older)
    s.maker.views["iv1"] = {**copy.deepcopy(BASED), "id": "iv1"}
    assert basis.offered(run(s.creator.get(iid))["data"])
    own = run(s.creator.start("player_character", "x"))
    assert own["ok"] and not basis.offered(own["data"])
    assert not basis.offered({**BASED, "id": "abc"}), "Whimsy's own interviews never have it"


def test_the_choice_is_saved_in_npc_maker(setup):
    s = setup
    run(s.creator.start("character", "Fiona"))
    s.maker.views["iv1"] = {**copy.deepcopy(BASED), "id": "iv1"}
    r = run(s.creator.basis("npc-iv1", "altered", "Amber", "", "Her brother never fell"))
    assert r["ok"] and r["data"]["id"] == "npc-iv1" and r["data"]["changes"] == "Her brother never fell"
    req = s.maker.requests[-1]
    assert req.method == "PUT" and req.url.path.endswith("/interviews/iv1/basis")
    assert json.loads(req.content) == {"basis": "altered", "work": "Amber", "moment": "",
                                       "changes": "Her brother never fell"}
    run(collect(s.creator.generate("npc-iv1")))
    assert run(s.creator.basis("npc-iv1", "original")) == {"ok": False, "error": "it is generated already"}
    sent = len(s.maker.requests)
    assert run(s.creator.basis("w1", "established", "Amber"))["ok"] is False and len(s.maker.requests) == sent


def test_the_question_shows_the_fields_its_answer_needs():
    def form(kind, began=False, **kw):
        return basis.form({"basis": kind, "work": "", "moment": "", "changes": "", **kw}, began)
    for words in basis.BASES.values():
        assert words in form("")
    assert 'value="original" checked' in form("") and "data-bf" not in form("original")
    assert 'data-bf="work"' in form("established") and 'data-bf="changes"' not in form("established")
    assert 'data-bf="changes"' in form("altered")
    assert "data-basis-done" in form("altered", True) and "data-basis-done" not in form("altered")
    nasty = form("altered", work='"><script>', changes="</textarea><b>")
    assert "<script>" not in nasty and "</textarea><b>" not in nasty


def test_the_draft_says_what_they_are_based_on_until_it_is_settled():
    asking = basis.row(BASED)
    assert "From a book, film or game: The Chronicles of Amber. Just after Patternfall" in asking
    assert "data-basis-edit" in asking and "data-basis-edit" not in basis.row({**BASED, "status": "generated"})
    left = {**BASED, "changes": "left from before"}
    assert "left from before" not in basis.row(left) and "left from before" in basis.row({**left, "basis": "altered"})


def test_npc_makers_view_has_what_the_choice_reads():
    assert {"basis", *basis.TEXTS} <= set(BASED)
    assert BASED["aspects"]["personality"]["unchecked"] is True and not BASED["aspects"]["name"]["unchecked"]
    assert all("unchecked" in a for a in BASED["aspects"].values())
