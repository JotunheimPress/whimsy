"""The Studio draws portraits with npc_maker (NPC_MAKER_PLAN.md S-5, D-6, D-7, D-11; npc_maker's panel since
PORTRAIT_PARITY_PLAN.md S-3: the prompt, a queue, cancel, kept candidates, discard): the BFF and the candidate
picture route, through the real sign-in (tests/fake_auth.py), the fake narrative_engine (tests/conftest.py) and a
stand-in npc_maker here.

    .venv/bin/python -m pytest -q tests/test_studio_portraits.py
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException

from appcode.bff.studio import Studio
from models.schema import CharacterCard
from services import cards, npc_client, web_sessions
from tests.fake_auth import signed_in
from whimsy_web import auth, media

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


def run(coro):
    return asyncio.run(coro)


class Maker:
    """npc_maker's portrait routes for one test. `jobs` id -> JobOut; an approval sets the template's picture in
    the fake narrative_engine after `shows_after` more reads (narrative_engine's refresh), or never (None)."""

    def __init__(self, ne):
        self.ne = ne
        self.requests: list = []
        self.jobs: dict = {}
        self.pictures = {"c1": (PNG, "image/png"), "c2": (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "image/webp")}
        self.queue_full = False
        self.listed: list = []                     # GET …/portrait-candidates
        self.down = False
        self.shows_after: int | None = 1
        self.project = ""
        self.card = ""
        npc_client.use_transport(httpx.MockTransport(self))

    def __call__(self, req: httpx.Request):
        self.requests.append(req)
        if self.down:
            raise httpx.ConnectError("down", request=req)
        path = req.url.path.split(f"/projects/{self.project}", 1)[-1]
        if req.method == "POST" and path.endswith("/portrait-jobs"):
            if self.queue_full:
                return _problem(409, "conflict", "20 portrait jobs are waiting; let some finish first.")
            body = json.loads(req.content)
            jid = f"j{len(self.jobs) + 1}"
            self.jobs[jid] = {"id": jid, "state": "queued", "progress": "", "candidate_ids": [], "error": "",
                              "count": body["count"], "ahead": len(self.jobs)}
            return httpx.Response(202, json=self.jobs[jid])
        if req.method == "POST" and path.endswith("/portrait-prompt"):
            body = json.loads(req.content)
            look = ", ".join(v for v in (body.get("look") or {}).values())
            return httpx.Response(200, json={"positive": f"portrait of {body['card']['name']}, {look}",
                                             "negative": "blurry", "width": 832, "height": 1216,
                                             "template_id": "t", "template_revision": 1, "family": "sdxl"})
        if req.method == "POST" and path.startswith("/jobs/") and path.endswith("/cancel"):
            job = self.jobs.get(path.split("/")[-2])
            if not job:
                return _problem(404, "not-found", "no such job")
            job["state"] = "cancelled"
            return httpx.Response(200, json=job)
        if req.method == "GET" and path.endswith("/portrait-candidates"):
            return httpx.Response(200, json=self.listed)
        if req.method == "DELETE" and path.startswith("/portrait-candidates/"):
            cid = path.rsplit("/", 1)[-1]
            if cid not in self.pictures:
                return _problem(404, "not-found", "no such candidate")
            self.pictures.pop(cid)
            return httpx.Response(204)
        if req.method == "GET" and path.startswith("/jobs/"):
            job = self.jobs.get(path.rsplit("/", 1)[-1])
            return httpx.Response(200, json=job) if job else _problem(404, "not-found", "no such job")
        if req.method == "GET" and path.startswith("/portrait-candidates/"):
            got = self.pictures.get(path.rsplit("/", 1)[-1])
            if not got:
                return _problem(404, "not-found", "no such candidate")
            return httpx.Response(200, headers={"content-type": got[1]}, content=got[0])
        if req.method == "POST" and path.endswith("/approve"):
            cid = path.split("/")[-2]
            if cid not in self.pictures:
                return _problem(404, "not-found", "no such candidate")
            if self.shows_after is not None:
                self.ne.later = (self.shows_after, self.project, self.card)
            return httpx.Response(200, json={"id": self.card, "has_portrait": True})
        return _problem(404, "not-found", "no route")


def _problem(status, code, detail, **extra):
    return httpx.Response(status, headers={"content-type": "application/problem+json"},
                          json={"type": "urn:jotunheim:problem:" + code, "detail": detail, **extra})


@pytest.fixture
def setup(jp_auth, narrative_engine, monkeypatch):
    """A signed-in player whose project is on npc_maker, with one character, and the stand-in npc_maker."""
    monkeypatch.setenv("WHIMSY_NPC_MAKER", "on")
    monkeypatch.setattr("appcode.bff.studio.SEEN_POLL_S", 0.01)
    cur = signed_in(jp_auth, "Gale")
    web_sessions.keep_moved(cur.user.id, cur.project, "2026-12-14T00:00:00+00:00")
    card = run(cards.create(cur, CharacterCard(name="Mara")))
    maker = Maker(narrative_engine)
    maker.project, maker.card = cur.project, card.id
    narrative_engine.later = None
    real = narrative_engine._catalog

    def catalog(req):                                  # narrative_engine shows the new picture after a few reads
        if narrative_engine.later and req.method == "GET" and req.url.path.endswith("/templates/" + card.id):
            left, project, tid = narrative_engine.later
            if left <= 0:
                t = narrative_engine.templates[project][tid]
                t["image"], t["updated_at"] = base64.b64encode(PNG).decode(), "2026-12-14T10:00:00+00:00"
                narrative_engine.later = None
            else:
                narrative_engine.later = (left - 1, project, tid)
        return real(req)
    narrative_engine._catalog = catalog
    yield SimpleNamespace(cur=cur, card=card, maker=maker, ne=narrative_engine,
                          studio=Studio(_user=cur.claims))
    npc_client.use_transport(None)


def _claims(header):
    body = header.removeprefix("Bearer ").split(".")[1]
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


# ---- the Studio offers it ------------------------------------------------------------------------------
def test_the_studio_offers_drawing_only_on_a_moved_project_with_the_switch_on(setup, monkeypatch):
    s = setup
    assert run(s.studio.load(s.card.id))["card"]["can_draw"] is True
    assert run(s.studio.load(""))["card"]["can_draw"] is False                 # a new card: nothing to draw yet
    monkeypatch.delenv("WHIMSY_NPC_MAKER")
    assert run(s.studio.load(s.card.id))["card"]["can_draw"] is False
    monkeypatch.setenv("WHIMSY_NPC_MAKER", "on")
    web_sessions.keep_project(s.cur.user.id, "another", True)                   # not moved
    assert run(s.studio.load(s.card.id))["card"]["can_draw"] is False


# ---- drawing --------------------------------------------------------------------------------------------
def test_a_character_made_in_npc_maker_is_drawn_by_its_own_id(setup):
    s = setup
    s.ne.npc_ids[s.card.id] = s.card.id
    assert run(s.studio.draw_portraits(s.card.id, 1))["ok"] is True
    assert s.maker.requests[0].url.path.endswith(f"/npcs/{s.card.id}/portrait-jobs")


def test_no_link_falls_back_to_the_characters_own_id(setup):
    s = setup
    s.ne.npc_ids[s.card.id] = None                                    # narrative_engine: npc_id null
    run(s.studio.draw_portraits(s.card.id, 1))
    assert s.maker.requests[0].url.path.endswith(f"/npcs/{s.card.id}/portrait-jobs")


def test_a_gone_character_is_said_so_and_npc_maker_is_not_asked(setup):
    s = setup
    r = run(s.studio.draw_portraits("no-such-card", 1))
    assert r == {"ok": False, "error": "that character no longer exists"}
    assert s.maker.requests == []


def test_narrative_engine_down_before_a_drawing_says_so(setup):
    s = setup
    s.ne.down = True
    r = run(s.studio.draw_portraits(s.card.id, 1))
    assert r["ok"] is False and r.get("service_down") is True
    assert s.maker.requests == []


def test_a_drawing_starts_with_the_players_project_token_and_its_count(setup):
    s = setup
    r = run(s.studio.draw_portraits(s.card.id, 3))
    assert r == {"ok": True, "job_id": "j1", "state": "queued", "ahead": 0}
    [req] = s.maker.requests
    # the NPC narrative_engine links the character to, never the template id: a moved one has another (D-22)
    assert req.url.path == f"/api/v1/projects/{s.cur.project}/npcs/npc-of-{s.card.id}/portrait-jobs"
    assert json.loads(req.content) == {"count": 3}
    got = _claims(req.headers["authorization"])
    assert got["project_id"] == s.cur.project and got["role"] == "owner"
    run(s.studio.draw_portraits(s.card.id, 99))
    assert json.loads(s.maker.requests[-1].content) == {"count": 4}


def test_a_second_drawing_queues_and_says_how_many_are_ahead(setup):
    s = setup
    run(s.studio.draw_portraits(s.card.id))
    r = run(s.studio.draw_portraits(s.card.id, 2, "my own words, oil painting", "mara.1"))
    assert (r["job_id"], r["state"], r["ahead"]) == ("j2", "queued", 1)
    assert json.loads(s.maker.requests[-1].content) == {"count": 2, "prompt": "my own words, oil painting",
                                                        "request_id": "mara.1"}
    assert run(s.studio.portrait_job(s.card.id, "j2"))["ahead"] == 1


def test_a_full_queue_says_so(setup):
    s = setup
    s.maker.queue_full = True
    r = run(s.studio.draw_portraits(s.card.id))
    assert r == {"ok": False, "error": "20 portrait jobs are waiting; let some finish first."}


def test_a_blank_prompt_edit_is_not_sent(setup):
    s = setup
    run(s.studio.draw_portraits(s.card.id, 1, "   ", ""))
    assert json.loads(s.maker.requests[-1].content) == {"count": 1}


# ---- npc_maker's panel (PORTRAIT_PARITY_PLAN.md S-3) ------------------------------------------------------
def test_the_prompt_is_of_the_form_as_it_stands(setup):
    s = setup
    fields = {"name": "Mara Vell", "appearance": "tall", "description": "SECRET backstory", "pronouns": "she/her"}
    r = run(s.studio.portrait_prompt(s.card.id, fields, {"hair": "salt-grey braid"}))
    assert r == {"ok": True, "positive": "portrait of Mara Vell, salt-grey braid", "negative": "blurry"}
    [req] = s.maker.requests
    assert req.url.path.endswith(f"/npcs/npc-of-{s.card.id}/portrait-prompt")
    body = json.loads(req.content)
    assert set(body["card"]) == {"name", "pronouns", "creator_notes", "appearance", "personality"}   # never the description
    assert body["look"] == {"hair": "salt-grey braid"}


def test_an_unsaved_character_has_no_prompt_or_drawing_yet(setup):
    s = setup
    for r in (run(s.studio.portrait_prompt("", {"name": "Wren"}, {})), run(s.studio.draw_portraits("")),
              run(s.studio.candidates(""))):
        assert r == {"ok": False, "error": "Save the character first."}
    assert s.maker.requests == []


def test_cancel_stops_the_job(setup):
    s = setup
    run(s.studio.draw_portraits(s.card.id))
    assert run(s.studio.cancel_portraits("j1")) == {"ok": True, "state": "cancelled"}
    assert s.maker.requests[-1].url.path.endswith("/jobs/j1/cancel")
    assert run(s.studio.cancel_portraits("theirs"))["error"] == "That isn't there any more."


def test_candidates_are_listed_by_the_characters_npc_id_with_family_and_seed(setup):
    s = setup
    s.maker.listed = [{"id": "c1", "family": "sdxl", "seed": 42, "template_id": "t", "approved_at": None},
                      {"id": "c2", "family": "flux2", "seed": 7, "template_id": "draft",
                       "approved_at": "2026-12-14T09:00:00+00:00"}, {"oops": 1}]
    r = run(s.studio.candidates(s.card.id))
    assert s.maker.requests[-1].url.path.endswith(f"/npcs/npc-of-{s.card.id}/portrait-candidates")
    assert r == {"ok": True, "candidates": [
        {"id": "c1", "url": "/pmedia/portrait-candidates/c1", "family": "sdxl", "seed": 42, "approved_at": None,
         "template_id": "t"},
        {"id": "c2", "url": "/pmedia/portrait-candidates/c2", "family": "flux2", "seed": 7,
         "approved_at": "2026-12-14T09:00:00+00:00", "template_id": "draft"}]}


def test_discard_throws_one_away(setup):
    s = setup
    assert run(s.studio.discard_portrait("c1")) == {"ok": True}
    assert "c1" not in s.maker.pictures and s.maker.requests[-1].method == "DELETE"
    assert run(s.studio.discard_portrait("c1"))["error"] == "That isn't there any more."


def test_npc_maker_down_says_so_for_every_panel_call(setup):
    s = setup
    s.maker.down = True
    for r in (run(s.studio.candidates(s.card.id)), run(s.studio.cancel_portraits("j1")),
              run(s.studio.discard_portrait("c1"))):
        assert r.get("service_down") is True
    assert run(s.studio.portrait_prompt(s.card.id, {"name": "M"}, {}))["error"] == \
        "The portrait style can't be read right now."


def test_a_job_reports_progress_then_its_candidates(setup):
    s = setup
    run(s.studio.draw_portraits(s.card.id))
    s.maker.jobs["j1"].update(state="running", progress="Drawing 1 of 2", candidate_ids=["c1"])   # not yet: only when done
    got = run(s.studio.portrait_job(s.card.id, "j1"))
    assert (got["state"], got["progress"], got["candidates"]) == ("running", "Drawing 1 of 2", [])
    s.maker.jobs["j1"].update(state="done", progress="", candidate_ids=["c1", "c2"])
    got = run(s.studio.portrait_job(s.card.id, "j1"))
    assert got["candidates"] == [{"id": "c1", "url": "/pmedia/portrait-candidates/c1"},
                                 {"id": "c2", "url": "/pmedia/portrait-candidates/c2"}]


@pytest.mark.parametrize("state, error, says", [("failed", "ComfyUI ran out of memory", "ComfyUI ran out of memory"),
                                                ("lost", "", "The picture maker restarted. Draw again.")])
def test_a_failed_or_lost_job_says_why(setup, state, error, says):
    s = setup
    run(s.studio.draw_portraits(s.card.id))
    s.maker.jobs["j1"].update(state=state, error=error)
    got = run(s.studio.portrait_job(s.card.id, "j1"))
    assert got["ok"] and got["state"] == state and got["error"] == says and got["candidates"] == []


def test_npc_maker_down_says_portraits_cant_be_drawn(setup):
    s = setup
    s.maker.down = True
    for r in (run(s.studio.draw_portraits(s.card.id)), run(s.studio.portrait_job(s.card.id, "j1"))):
        assert r == {"ok": False, "error": "Portraits can't be drawn right now. Try again in a moment.",
                     "service_down": True}


def test_another_accounts_job_or_candidate_is_not_found(setup):
    s = setup
    assert run(s.studio.portrait_job(s.card.id, "theirs"))["error"] == "That isn't there any more."
    assert run(s.studio.use_portrait(s.card.id, "theirs"))["error"] == "That isn't there any more."


# ---- choosing one ----------------------------------------------------------------------------------------
def test_using_one_waits_until_narrative_engine_shows_it(setup):
    s = setup
    s.maker.shows_after = 2
    r = run(s.studio.use_portrait(s.card.id, "c1"))
    assert r["ok"] and r["seen"] is True and r["updated_at"] == "2026-12-14T10:00:00+00:00"
    approve = [q for q in s.maker.requests if q.url.path.endswith("/approve")]
    assert len(approve) == 1 and approve[0].url.path.endswith("/portrait-candidates/c1/approve")
    loaded = run(s.studio.load(s.card.id))["card"]
    assert loaded["has_portrait"] is True


def test_a_portrait_narrative_engine_is_slow_to_show_is_set_anyway_after_the_wait(setup, monkeypatch):
    s = setup
    s.maker.shows_after = None
    monkeypatch.setattr("appcode.bff.studio.SEEN_WAIT_S", 0.05)
    r = run(s.studio.use_portrait(s.card.id, "c1"))
    assert r["ok"] and r["seen"] is False


def test_a_deleted_character_is_said_so(setup):
    s = setup
    del s.ne.templates[s.cur.project][s.card.id]
    assert run(s.studio.use_portrait(s.card.id, "c1")) == {"ok": False, "error": "that character no longer exists"}
    assert not [q for q in s.maker.requests if q.url.path.endswith("/approve")]


# ---- the candidate pictures --------------------------------------------------------------------------------
def _request(cur):
    return SimpleNamespace(session={"user": cur.claims}, headers={})


def test_a_candidate_that_cannot_be_shrunk_is_sent_as_it_is(setup):
    got = run(media.portrait_candidate("c2", _request(setup.cur), size="small"))          # the fake's bytes are no real WebP
    assert got.media_type == "image/webp" and got.body.startswith(b"RIFF")
    whole = run(media.portrait_candidate("c2", _request(setup.cur)))
    assert whole.headers["etag"] != got.headers["etag"]


def test_a_candidate_picture_is_served_with_its_type_to_its_player_only(setup):
    s = setup
    got = run(media.portrait_candidate("c2", _request(s.cur)))
    assert got.media_type == "image/webp" and got.body.startswith(b"RIFF")
    assert got.headers["cache-control"].startswith("private") and got.headers["x-content-type-options"] == "nosniff"
    req = s.maker.requests[-1]
    assert _claims(req.headers["authorization"])["project_id"] == s.cur.project
    with pytest.raises(HTTPException) as no:
        run(media.portrait_candidate("theirs", _request(s.cur)))
    assert no.value.status_code == 404
    with pytest.raises(HTTPException) as signed_out:
        run(media.portrait_candidate("c1", SimpleNamespace(session={}, headers={})))
    assert signed_out.value.status_code == 401


@pytest.mark.parametrize("picture", [(b"<html>", "text/html"), (b"", "image/png"), (b"<svg/>", "image/svg+xml")])
def test_only_a_whole_picture_is_passed_on(setup, picture):
    s = setup
    s.maker.pictures["c1"] = picture
    with pytest.raises(HTTPException) as got:
        run(media.portrait_candidate("c1", _request(s.cur)))
    assert got.value.status_code == 503


def test_an_odd_candidate_id_is_not_asked_for(setup):
    s = setup
    with pytest.raises(HTTPException) as got:
        run(media.portrait_candidate("../npcs", _request(s.cur)))
    assert got.value.status_code == 404 and not s.maker.requests


# ---- the token stays here ---------------------------------------------------------------------------------
def test_no_answer_or_log_line_holds_the_token(setup, caplog):
    s = setup
    caplog.set_level(logging.DEBUG)
    tok = run(auth.access_token(s.cur.session))
    answers = [run(s.studio.draw_portraits(s.card.id)), run(s.studio.portrait_job(s.card.id, "j1")),
               run(s.studio.use_portrait(s.card.id, "c1")), run(s.studio.load(s.card.id))]
    s.maker.down = True
    answers.append(run(s.studio.draw_portraits(s.card.id)))
    assert tok not in json.dumps(answers, default=str) and tok not in caplog.text


# ---- a save right after choosing a portrait (review, D-21) ------------------------------------------------
def test_a_save_waits_for_a_chosen_portrait_and_never_writes_the_old_one_back(setup, monkeypatch):
    s = setup
    monkeypatch.setattr("appcode.bff.studio.SEEN_WAIT_S", 0.05)
    s.maker.shows_after = None
    r = run(s.studio.use_portrait(s.card.id, "c1"))
    assert r["seen"] is False
    puts = lambda: [q for q in s.ne.requests if q.method == "PUT" and q.url.path.endswith("/templates/" + s.card.id)]
    got = run(s.studio.save(s.card.id, {"name": "Mara Vey"}, portrait_after=r["updated_at"]))
    assert got == {"ok": False, "error": "The new portrait is still on its way. Save again in a moment."}
    assert puts() == []
    s.ne.later = (0, s.cur.project, s.card.id)                           # narrative_engine shows it now
    monkeypatch.setattr("appcode.bff.studio.SEEN_WAIT_S", 2.0)
    got = run(s.studio.save(s.card.id, {"name": "Mara Vey"}, portrait_after=r["updated_at"]))
    assert got["ok"]
    [put] = puts()
    assert json.loads(put.content)["image"] == base64.b64encode(PNG).decode()


def test_npc_makers_slow_calls_fit_in_pytinctures_30_seconds():
    from appcode.bff import studio
    from services import npc_creator
    assert npc_client.SLOW_TIMEOUT + max(studio.SEEN_WAIT_S, npc_creator.SEEN_WAIT_S) < 27


def test_the_style_picker_starts_on_the_default_and_lists_the_rest():
    from appcode.ui.style_pick import still_there, style_name, style_options
    listed = {"default": "p1", "templates": [
        {"id": "p1", "preset": True, "template": {"name": "Oil"}}, {"id": "p2", "preset": True, "template": {"name": "Ink"}},
        {"id": "own", "preset": False, "template": {"name": "Trumps <b>"}}]}
    html = style_options(listed, "own")
    assert html.startswith('<option value="">Oil (the default)</option><optgroup label="This project">')
    assert '<option value="own" selected>Trumps &lt;b&gt;</option>' in html and html.count("<option") == 3
    assert html.index("This project") < html.index("Presets") < html.index("Ink")
    assert style_options({}) == '<option value="">The project&#x27;s default</option>'     # not read yet, or npc_maker is down
    assert [still_there(listed, x) for x in ("own", "gone", "p1", "")] == ["own", "", "", ""]
    assert [style_name(listed, x) for x in ("p2", "gone", "draft")] == ["Ink", "", "A style being tried"]


def test_a_picked_style_is_what_the_prompt_and_the_pictures_use(setup):
    s = setup
    assert run(s.studio.portrait_prompt(s.card.id, {"name": "Mara"}, {}, "ink"))["ok"]
    assert run(s.studio.draw_portraits(s.card.id, 1, "", "r1", "ink"))["ok"]
    assert run(s.studio.draw_portraits(s.card.id, 1, "", "r2", ""))["ok"]
    sent = [json.loads(r.content) for r in s.maker.requests if r.method == "POST"]
    assert [b.get("template_id") for b in sent] == ["ink", "ink", None]                 # none: the project's default
    s.maker.listed = [{"id": "c1", "template_id": "ink"}, {"id": "c2", "template_id": "draft"}]
    assert [c["template_id"] for c in run(s.studio.candidates(s.card.id))["candidates"]] == ["ink", "draft"]
