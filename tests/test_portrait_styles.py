"""The Portrait style screen's BFF (PORTRAIT_PARITY_PLAN.md S-4, S-5): npc_maker's styles, Make a style with AI and
Try it, through the real sign-in (tests/fake_auth.py), the fake narrative_engine and a stand-in npc_maker here.

    .venv/bin/python -m pytest -q tests/test_portrait_styles.py
"""
from __future__ import annotations

import ast
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from appcode.bff.portraits import IMPORT_MAX, Portraits
from appcode.bff.shell import Shell
from models.schema import CharacterCard
from services import cards, npc_client, web_sessions
from tests.fake_auth import signed_in

ROOT = Path(__file__).resolve().parents[1]
NPC_MAKER = ROOT.parent / "npc_maker"
STYLE = {"name": "Inked", "style": {"medium": "ink"}, "model": {"family": "sdxl", "checkpoint": "x.safetensors"}}
PRESET = {"id": "p-flux", "revision": 1, "is_default": True, "built_in": True, "preset": True,
          "template": {"name": "FLUX.2", "model": {"family": "flux2"}}}


def run(coro):
    return asyncio.run(coro)


def _problem(status, code, detail, **extra):
    return httpx.Response(status, headers={"content-type": "application/problem+json"},
                          json={"type": "urn:jotunheim:problem:" + code, "detail": detail, **extra})


class Maker:
    """npc_maker's style routes: `styles` id -> TemplateOut; jobs id -> JobOut."""

    def __init__(self):
        self.requests: list = []
        self.styles: dict = {"p-flux": dict(PRESET)}
        self.default = "p-flux"
        self.jobs: dict = {}
        self.down = False
        self.project = ""
        npc_client.use_transport(httpx.MockTransport(self))

    def _listed(self):
        return {"default": self.default, "templates": [{**t, "is_default": t["id"] == self.default}
                                                       for t in self.styles.values()]}

    def __call__(self, req: httpx.Request):
        self.requests.append(req)
        if self.down:
            raise httpx.ConnectError("down", request=req)
        if req.url.path == "/api/v1/portrait-profiles":
            return httpx.Response(200, json={"profiles": {"sdxl": {"family": "sdxl"}, "flux2": {"family": "flux2"}},
                                             "samplers": ["euler"], "schedulers": ["simple"], "built_in_id": "p-flux"})
        path = req.url.path.split(f"/projects/{self.project}", 1)[-1]
        m = req.method
        if m == "GET" and path == "/portrait-templates":
            return httpx.Response(200, json=self._listed())
        if m == "POST" and path == "/portrait-templates":
            doc = json.loads(req.content)
            if not doc.get("name"):
                return _problem(400, "invalid-request", "a style needs a name", field="name")
            tid = f"s{len(self.styles)}"
            self.styles[tid] = {"id": tid, "revision": 1, "is_default": False, "built_in": False, "preset": False,
                                "template": doc}
            return httpx.Response(201, json=self.styles[tid])
        if path.startswith("/portrait-templates/") and path != "/portrait-templates/import":
            tid = path.rsplit("/", 1)[-1]
            t = self.styles.get(tid)
            if t is None:
                return _problem(404, "not-found", "no such template")
            if m == "PUT":
                body = json.loads(req.content)
                if body["revision"] != t["revision"]:
                    return _problem(409, "conflict", "this was changed since that revision", revision=t["revision"])
                t.update(revision=t["revision"] + 1, template=body["template"])
                return httpx.Response(200, json=t)
            if m == "DELETE":
                self.styles.pop(tid)
                return httpx.Response(204)
        if m == "PUT" and path == "/portrait-templates-default":
            tid = json.loads(req.content)["id"]
            if tid not in self.styles:
                return _problem(404, "not-found", "no such template")
            self.default = tid
            return httpx.Response(200, json=self._listed())
        if m == "POST" and path == "/portrait-templates/import":
            got = json.loads(req.content)
            styles = got.get("styles") if got.get("schema") == "npc_maker.portrait_styles" else [got]
            if not all(isinstance(x, dict) and x.get("name") for x in styles):
                return _problem(400, "invalid-request", "that isn't an exported portrait style")
            out = []
            for doc in styles:
                tid = f"s{len(self.styles)}"
                self.styles[tid] = {"id": tid, "revision": 1, "is_default": False, "built_in": False,
                                    "preset": False, "template": doc}
                out.append({"id": tid, "name": doc["name"]})
            return httpx.Response(201, json={"imported": out, "notes": ["the fallback preset was left out"]})
        if m == "POST" and path in ("/style-jobs",) or path.endswith("/portrait-sample"):
            jid = f"j{len(self.jobs) + 1}"
            self.jobs[jid] = {"id": jid, "state": "queued", "progress": "", "ahead": 1, "error": "",
                              "candidate_ids": [], "kind": "style" if path == "/style-jobs" else "portrait",
                              "body": json.loads(req.content)}
            return httpx.Response(202, json=self.jobs[jid])
        if path.startswith("/jobs/"):
            parts = path.split("/")
            job = self.jobs.get(parts[2])
            if job is None:
                return _problem(404, "not-found", "no such job")
            if m == "POST" and path.endswith("/cancel"):
                job["state"] = "cancelled"
            return httpx.Response(200, json=job)
        return _problem(404, "not-found", "no route")


@pytest.fixture
def setup(jp_auth, narrative_engine, monkeypatch):
    monkeypatch.setenv("WHIMSY_NPC_MAKER", "on")
    cur = signed_in(jp_auth, "Gale")
    web_sessions.keep_moved(cur.user.id, cur.project, "2026-12-14T00:00:00+00:00")
    card = run(cards.create(cur, CharacterCard(name="Mara")))
    maker = Maker()
    maker.project = cur.project
    yield SimpleNamespace(cur=cur, card=card, maker=maker, bff=Portraits(_user=cur.claims), jp_auth=jp_auth)
    npc_client.use_transport(None)


# ---- the list, the pickers, who may write -------------------------------------------------------------------
def test_the_list_has_npc_makers_shape_and_the_owner_may_write(setup):
    s = setup
    r = run(s.bff.templates())
    assert r["ok"] and r["default"] == "p-flux" and [t["id"] for t in r["templates"]] == ["p-flux"]
    assert r["can_write"] is True and r["is_admin"] is False
    assert set(r["profiles"]) == {"sdxl", "flux2"} and r["samplers"] == ["euler"] and r["built_in_id"] == "p-flux"
    assert all(req.headers.get("authorization", "").startswith("Bearer ") for req in s.maker.requests)


def test_a_reader_sees_no_edit_buttons(setup, monkeypatch):
    async def reader(self):
        return "reader"
    monkeypatch.setattr(npc_client.NpcMaker, "role", reader)
    assert run(setup.bff.templates())["can_write"] is False


def test_the_tokens_role_is_read_from_it(setup):
    from whimsy_web import auth
    role = run(npc_client.NpcMaker(setup.cur.project, auth.token_source(setup.cur.session)).role())
    assert role == "owner"
    assert run(npc_client.NpcMaker(setup.cur.project).role()) == ""
    async def odd():
        return "not.a-token"
    assert run(npc_client.NpcMaker(setup.cur.project, odd).role()) == ""


def test_only_on_a_project_on_npc_maker(setup, monkeypatch):
    s = setup
    monkeypatch.setenv("WHIMSY_NPC_MAKER", "off")
    r = run(s.bff.templates())
    assert r == {"ok": False, "error": "Portrait styles are for a project on npc_maker."} and s.maker.requests == []


def test_the_tile_shows_only_on_a_project_on_npc_maker(setup, monkeypatch):
    shell = Shell(_user=setup.cur.claims)
    assert run(shell.shell())["npc_maker"] is True
    monkeypatch.setenv("WHIMSY_NPC_MAKER", "off")
    assert run(shell.shell())["npc_maker"] is False


def test_npc_maker_down_says_so(setup):
    setup.maker.down = True
    r = run(setup.bff.templates())
    assert r["ok"] is False and r.get("service_down") is True


# ---- save, copy, delete, default ---------------------------------------------------------------------------
def test_save_new_then_edit_at_its_revision_and_a_clash_says_so(setup):
    s = setup
    r = run(s.bff.save(None, STYLE, None))                       # new, or Copy (no id)
    assert r["ok"] and r["id"] == "s1" and r["template"]["name"] == "Inked" and r["revision"] == 1
    r = run(s.bff.save("s1", {**STYLE, "name": "Inked II"}, 1))
    assert r["ok"] and r["revision"] == 2
    put = json.loads(s.maker.requests[-1].content)
    assert put == {"revision": 1, "template": {**STYLE, "name": "Inked II"}}
    stale = run(s.bff.save("s1", STYLE, 1))
    assert stale == {"ok": False, "error": "Someone changed this style meanwhile; reopen it to see theirs.",
                     "stale": True}


def test_a_refused_field_is_named(setup):
    r = run(setup.bff.save(None, {**STYLE, "name": ""}, None))
    assert r == {"ok": False, "error": "A style needs a name", "field": "name"}


def test_delete_and_default(setup):
    s = setup
    run(s.bff.save(None, STYLE, None))
    r = run(s.bff.set_default("s1"))
    assert r["ok"] and r["default"] == "s1"
    assert run(s.bff.delete("s1")) == {"ok": True}
    assert run(s.bff.delete("s1"))["error"] == "That isn't there any more."


# ---- import and export ---------------------------------------------------------------------------------------
def test_import_a_bundle_or_one_style(setup):
    s = setup
    bundle = json.dumps({"schema": "npc_maker.portrait_styles", "version": 1, "styles": [STYLE, {**STYLE, "name": "B"}]})
    r = run(s.bff.import_styles(bundle))
    assert r == {"ok": True, "imported": [{"id": "s1", "name": "Inked"}, {"id": "s2", "name": "B"}],
                 "notes": ["the fallback preset was left out"]}
    assert s.maker.requests[-1].content == bundle.encode()          # sent as it is: npc_maker reads it
    assert run(s.bff.import_styles(json.dumps(STYLE)))["imported"][0]["name"] == "Inked"


def test_a_bad_or_big_import_changes_nothing(setup):
    s = setup
    r = run(s.bff.import_styles(json.dumps({"nope": 1})))
    assert r == {"ok": False, "error": "That isn't an exported portrait style"}
    n = len(s.maker.requests)
    r = run(s.bff.import_styles("x" * (IMPORT_MAX + 1)))
    assert r["error"] == "That file is over 1 MB: it isn't an exported portrait style." and len(s.maker.requests) == n


def test_the_screen_is_npc_makers_with_only_the_listed_changes():
    """The port (D-1): the same lists, families, letterings and file format as npc_maker's ui/portraits.py."""
    def consts(path):
        tree = ast.parse(path.read_text())
        return {t.id: ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                for t in n.targets if isinstance(t, ast.Name) and t.id.isupper()
                and isinstance(n.value, (ast.Tuple, ast.Dict, ast.Constant))}
    ours = consts(ROOT / "appcode" / "ui" / "portraits.py")
    if not (NPC_MAKER / "appcode" / "ui" / "portraits.py").exists():
        pytest.skip("no npc_maker checkout beside this one")
    theirs = consts(NPC_MAKER / "appcode" / "ui" / "portraits.py")
    for k in ("LISTS", "CAMERA", "FAMILY_LABEL", "LETTERINGS", "SOURCES_MAX", "DOC_TYPES"):
        assert ours[k] == theirs[k], k
    text = (ROOT / "appcode" / "ui" / "portraits.py").read_text()
    assert '{"schema": "npc_maker.portrait_styles", "version": 1, "styles": docs}' in text
    assert "1024 * 1024" in text


# ---- Make a style with AI, Try it (S-5) --------------------------------------------------------------------
def test_make_a_style_sends_the_form_and_its_draft_arrives(setup):
    s = setup
    src = [{"name": "book.txt", "data_b64": "aGVsbG8="}, {"name": "pasted passage", "text": "Trumps are painted"}]
    r = run(s.bff.make_style("Amber Trumps", "Trumps", "Trump style", src, None, "rq-1"))
    assert r["ok"] and r["id"] == "j1" and r["state"] == "queued" and r["ahead"] == 1
    sent = s.maker.jobs["j1"]["body"]
    assert sent == {"description": "Amber Trumps", "look_for": "Trumps", "name": "Trump style", "sources": src,
                    "request_id": "rq-1"}
    s.maker.jobs["j1"].update(state="done", result={"draft": STYLE, "marks": {"style.medium": {"by": "ai"}},
                                                    "passages": [{"text": "Trumps are painted"}], "look_for": ["Trumps"]})
    got = run(s.bff.job("j1"))
    assert got["state"] == "done" and got["result"]["draft"] == STYLE and got["result"]["passages"]


def test_a_retry_sends_the_passages_back_not_the_documents(setup):
    s = setup
    passages = [{"text": "Trumps are painted", "source": "book.txt"}]
    run(s.bff.make_style("Amber Trumps", "", "", None, passages, ""))
    sent = s.maker.jobs["j1"]["body"]
    assert sent["sources"] == [] and sent["passages"] == passages and "request_id" not in sent


def test_make_a_style_refuses_what_npc_maker_would(setup):
    s = setup
    assert run(s.bff.make_style("  "))["error"] == "Describe the look you want first."
    four = [{"name": f"{i}.txt", "text": "x"} for i in range(4)]
    assert run(s.bff.make_style("Ink", sources=four))["error"] == "Up to 3 documents at a time."
    assert s.maker.requests == []


def test_try_it_draws_the_chosen_character_by_its_npc_id_and_its_candidate_shows(setup):
    s = setup
    r = run(s.bff.draw_sample(s.card.id, STYLE, "rq-2"))
    assert r["ok"] and r["id"] == "j1"
    req = s.maker.requests[-1]
    assert req.url.path.endswith(f"/npcs/npc-of-{s.card.id}/portrait-sample")
    assert json.loads(req.content) == {"template": STYLE, "request_id": "rq-2"}
    s.maker.jobs["j1"].update(state="done", candidate_ids=["c9"], note="drawn with the SDXL preset")
    got = run(s.bff.job("j1"))
    assert got["candidate_ids"] == ["c9"] and got["note"] == "drawn with the SDXL preset"


def test_try_it_on_a_gone_character_says_so(setup):
    s = setup
    assert run(s.bff.draw_sample("gone", STYLE))["error"] == "that character no longer exists"


def test_cancel_and_a_lost_job(setup):
    s = setup
    run(s.bff.make_style("Ink"))
    assert run(s.bff.cancel("j1"))["state"] == "cancelled"
    s.maker.jobs["j1"]["state"] = "lost"
    assert run(s.bff.job("j1"))["error"] == "The picture maker restarted. Start it again."
    assert run(s.bff.job("nope"))["error"] == "That isn't there any more."
