"""services/npc_client.py against a stand-in npc_maker (NPC_MAKER_PLAN.md S-3); never a running one.

    .venv/bin/python -m pytest -q tests/test_npc_client.py
"""
from __future__ import annotations

import asyncio
import json
import logging

import httpx
import pytest

from services import npc_client
from services.npc_client import NpcDown, NpcMaker, NpcRefused

PROBLEM = "urn:jotunheim:problem:"


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def seen(monkeypatch):
    monkeypatch.setenv("NPC_MAKER_URL", "http://npc.test:7865/")
    log = {"requests": [], "answer": lambda req: httpx.Response(200, json={})}

    async def handler(req: httpx.Request):
        log["requests"].append(req)
        r = log["answer"](req)
        return await r if asyncio.iscoroutine(r) else r

    npc_client.use_transport(httpx.MockTransport(handler))
    yield log
    npc_client.use_transport(None)


def problem(status, code, detail, **headers):
    return httpx.Response(status, headers={"content-type": "application/problem+json", **headers},
                          json={"type": PROBLEM + code, "title": code, "status": status, "detail": detail})


def sse(*events, raw: bytes = b"") -> httpx.Response:
    body = b"".join(f"data: {json.dumps(e)}\n\n".encode() for e in events) + raw

    async def gen():
        yield body
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=gen())


async def collect(it):
    return [e async for e in it]


async def tok():
    return "tok-9"


NPC = NpcMaker("proj 1", tok)


# ---- each call ------------------------------------------------------------------------------------
CALLS = [
    (lambda n: n.interviews(), "GET", "/interviews", None),
    (lambda n: n.start_interview(), "POST", "/interviews", {"kind": "character", "title": ""}),
    (lambda n: n.interview("i/1"), "GET", "/interviews/i%2F1", None),
    (lambda n: n.delete_interview("i1"), "DELETE", "/interviews/i1", None),
    (lambda n: n.edit_aspect("i1", "name", "Mara"), "PUT", "/interviews/i1/aspects/name", {"value": "Mara"}),
    (lambda n: n.set_basis("i1", "established", "Amber", "after Patternfall"), "PUT", "/interviews/i1/basis",
     {"basis": "established", "work": "Amber", "moment": "after Patternfall", "changes": ""}),
    (lambda n: n.import_("i1"), "POST", "/interviews/i1/import", {}),
    (lambda n: n.portrait_job("n1"), "POST", "/npcs/n1/portrait-jobs", {"count": 2}),
    (lambda n: n.portrait_job("n1", 9, "a fox", "r1"), "POST", "/npcs/n1/portrait-jobs",
     {"count": 4, "prompt": "a fox", "request_id": "r1"}),
    (lambda n: n.portrait_job("n1", 0), "POST", "/npcs/n1/portrait-jobs", {"count": 1}),
    (lambda n: n.job("j1"), "GET", "/jobs/j1", None),
    (lambda n: n.candidates("n1"), "GET", "/npcs/n1/portrait-candidates", None),
    (lambda n: n.approve("c1"), "POST", "/portrait-candidates/c1/approve", {}),
    (lambda n: n.drop_candidate("c1"), "DELETE", "/portrait-candidates/c1", None),
    # PORTRAIT_PARITY_PLAN.md S-1
    (lambda n: n.portrait_job("n1", 2, template_id="t1"), "POST", "/npcs/n1/portrait-jobs",
     {"count": 2, "template_id": "t1"}),
    (lambda n: n.cancel("j1"), "POST", "/jobs/j1/cancel", {}),
    (lambda n: n.prompt("n1"), "POST", "/npcs/n1/portrait-prompt", {}),
    (lambda n: n.prompt("n1", "t1", {"name": "Mara"}, {"hair": "grey"}), "POST", "/npcs/n1/portrait-prompt",
     {"template_id": "t1", "card": {"name": "Mara"}, "look": {"hair": "grey"}}),
    (lambda n: n.sample("n1", {"name": "Ink"}, "r2"), "POST", "/npcs/n1/portrait-sample",
     {"template": {"name": "Ink"}, "request_id": "r2"}),
    (lambda n: n.templates(), "GET", "/portrait-templates", None),
    (lambda n: n.template("t/1"), "GET", "/portrait-templates/t%2F1", None),
    (lambda n: n.save_template(None, {"name": "Ink"}), "POST", "/portrait-templates", {"name": "Ink"}),
    (lambda n: n.save_template("t1", {"name": "Ink"}, 3), "PUT", "/portrait-templates/t1",
     {"revision": 3, "template": {"name": "Ink"}}),
    (lambda n: n.delete_template("t1"), "DELETE", "/portrait-templates/t1", None),
    (lambda n: n.set_default("t1"), "PUT", "/portrait-templates-default", {"id": "t1"}),
    (lambda n: n.style_job("Trumps", "cards", "Ink", [{"name": "a.txt", "text": "x"}]), "POST", "/style-jobs",
     {"description": "Trumps", "look_for": "cards", "name": "Ink", "sources": [{"name": "a.txt", "text": "x"}]}),
    (lambda n: n.style_job("Trumps", passages=[{"text": "p"}], request_id="r3"), "POST", "/style-jobs",
     {"description": "Trumps", "look_for": "", "name": "", "sources": [], "passages": [{"text": "p"}],
      "request_id": "r3"}),
]


@pytest.mark.parametrize("call, method, tail, body", CALLS)
def test_each_call_goes_to_its_route_with_the_token(seen, call, method, tail, body):
    run(call(NPC))
    [req] = seen["requests"]
    assert req.method == method
    assert req.url.raw_path.decode() == "/api/v1/projects/proj%201" + tail
    assert str(req.url).startswith("http://npc.test:7865/api/")
    assert req.headers["authorization"] == "Bearer tok-9"
    assert (json.loads(req.content) if req.content else None) == body


STEPS = [
    (lambda n: n.next("i1"), "/interviews/i1/next", {}),
    (lambda n: n.answer("i1", "a sailor", "answer"), "/interviews/i1/answer", {"text": "a sailor", "action": "answer"}),
    (lambda n: n.generate("i1"), "/interviews/i1/generate", {}),
    (lambda n: n.add_source("i1", "notes.md", "aGk="), "/interviews/i1/sources", {"name": "notes.md", "data_b64": "aGk="}),
]


@pytest.mark.parametrize("step, tail, body", STEPS)
def test_each_step_streams_its_events_to_done(seen, step, tail, body):
    seen["answer"] = lambda req: sse({"progress": "Noting that down"}, {"ping": True},
                                     {"done": True, "interview": {"id": "i1"}}, {"progress": "never read"})
    got = run(collect(step(NPC)))
    assert got == [{"progress": "Noting that down"}, {"ping": True}, {"done": True, "interview": {"id": "i1"}}]
    [req] = seen["requests"]
    assert req.method == "POST" and req.url.path == "/api/v1/projects/proj 1" + tail
    assert req.headers["authorization"] == "Bearer tok-9" and req.headers["accept"] == "text/event-stream"
    assert json.loads(req.content) == body


def test_a_step_ends_at_its_error(seen):
    seen["answer"] = lambda req: sse({"progress": "One moment"}, {"error": "the model isn't answering"})
    assert run(collect(NPC.answer("i1", "x")))[-1] == {"error": "the model isn't answering"}


def test_a_step_cut_before_done_is_npc_maker_down(seen):
    seen["answer"] = lambda req: sse({"progress": "One moment"})
    with pytest.raises(NpcDown) as got:
        run(collect(NPC.generate("i1")))
    assert str(got.value) == npc_client.CUT


def test_a_step_refused_before_it_starts_is_refused(seen):
    seen["answer"] = lambda req: problem(404, "not-found", "no such interview")
    with pytest.raises(NpcRefused) as got:
        run(collect(NPC.next("gone")))
    assert (got.value.status, got.value.code, got.value.detail) == (404, "not-found", "no such interview")


def test_a_step_whose_answer_never_starts_gives_up(seen, monkeypatch):
    monkeypatch.setattr(npc_client, "TIMEOUT", 0.05)

    async def slow(req):
        await asyncio.sleep(1)
        return sse({"done": True})
    seen["answer"] = slow
    with pytest.raises(NpcDown):
        run(collect(NPC.next("i1")))


def test_a_comment_and_a_line_split_event_are_read(seen):
    async def gen():
        yield b": keep-alive\n\n"
        yield b'data: {"progr'
        yield b'ess": "Reading"}\n\n'
        yield b'data: {"done": true, "interview": {}}\n\n'
    seen["answer"] = lambda req: httpx.Response(200, headers={"content-type": "text/event-stream"}, content=gen())
    assert run(collect(NPC.next("i1"))) == [{"progress": "Reading"}, {"done": True, "interview": {}}]


# ---- pictures --------------------------------------------------------------------------------------
def test_a_candidates_picture_comes_with_its_type(seen):
    seen["answer"] = lambda req: httpx.Response(200, headers={"content-type": "image/webp"}, content=b"RIFFxxxxWEBP")
    assert run(NPC.candidate_image("c1")) == (b"RIFFxxxxWEBP", "image/webp")
    assert seen["requests"][0].url.path.endswith("/portrait-candidates/c1")


@pytest.mark.parametrize("kind, body", [("text/html", b"<html>"), ("image/png", b""), ("image/svg+xml", b"<svg/>")])
def test_anything_but_a_picture_is_not_passed_on(seen, kind, body):
    seen["answer"] = lambda req: httpx.Response(200, headers={"content-type": kind}, content=body)
    with pytest.raises(NpcDown):
        run(NPC.candidate_image("c1"))


# ---- failures --------------------------------------------------------------------------------------
@pytest.mark.parametrize("status, code", [(403, "forbidden"), (404, "not-found"), (409, "conflict"), (400, "invalid-request")])
def test_its_refusals_keep_status_code_and_words(seen, status, code):
    seen["answer"] = lambda req: problem(status, code, "words")
    with pytest.raises(NpcRefused) as got:
        run(NPC.job("j1"))
    assert (got.value.status, got.value.code, got.value.detail) == (status, code, "words")


def test_a_refusal_without_a_problem_body_still_says_its_status(seen):
    seen["answer"] = lambda req: httpx.Response(418, text="teapot")
    with pytest.raises(NpcRefused) as got:
        run(NPC.job("j1"))
    assert got.value.status == 418 and "418" in str(got.value)


@pytest.mark.parametrize("answer", [lambda req: problem(503, "unavailable", "busy", **{"Retry-After": "5"}),
                                    lambda req: httpx.Response(500),
                                    lambda req: httpx.Response(200, text="not json")])
def test_5xx_or_a_garbled_answer_is_npc_maker_down(seen, answer):
    seen["answer"] = answer
    with pytest.raises(NpcDown) as got:
        run(NPC.job("j1"))
    assert str(got.value) == npc_client.DOWN


def test_no_answer_at_all_is_npc_maker_down(seen):
    def refuse(req):
        raise httpx.ConnectError("refused", request=req)
    seen["answer"] = refuse
    with pytest.raises(NpcDown):
        run(NPC.interviews())


def test_an_empty_answer_is_none_and_an_empty_list_a_list(seen):
    seen["answer"] = lambda req: httpx.Response(204)
    assert run(NPC.delete_interview("i1")) is None
    assert run(NPC.candidates("n1")) == []


# ---- the token -------------------------------------------------------------------------------------
def test_no_token_sends_no_header(seen):
    run(NpcMaker("p").job("j1"))
    run(NpcMaker("p").interviews())
    assert seen["requests"] and not any("authorization" in r.headers for r in seen["requests"])


async def _empty():
    return ""


def test_an_empty_token_sends_no_header(seen):
    run(NpcMaker("p", _empty).job("j1"))
    assert "authorization" not in seen["requests"][0].headers


def test_the_token_is_asked_for_each_request(seen):
    asked = []

    async def counting():
        asked.append(1)
        return f"t{len(asked)}"
    n = NpcMaker("p", counting)
    run(n.job("a"))
    run(n.job("b"))
    assert [r.headers["authorization"] for r in seen["requests"]] == ["Bearer t1", "Bearer t2"]


def test_the_token_is_in_no_log_and_no_error(seen, caplog):
    caplog.set_level(logging.DEBUG)
    seen["answer"] = lambda req: problem(403, "forbidden", "a tester can't draw portraits")
    with pytest.raises(NpcRefused) as got:
        run(NPC.portrait_job("n1"))
    assert "tok-9" not in caplog.text and "tok-9" not in str(got.value) and "tok-9" not in repr(got.value.problem)


def test_a_project_is_needed_and_the_url_has_a_default(monkeypatch):
    with pytest.raises(ValueError):
        NpcMaker("")
    monkeypatch.delenv("NPC_MAKER_URL", raising=False)
    assert npc_client.base_url() == "http://npc_maker:7865"


def test_the_pickers_are_outside_the_project(seen):
    run(NPC.profiles())
    [req] = seen["requests"]
    assert (req.method, req.url.raw_path.decode()) == ("GET", "/api/v1/portrait-profiles")
    assert req.headers["authorization"] == "Bearer tok-9"


def test_a_style_file_is_sent_as_it_is(seen):
    text = '{"schema": "npc_maker.portrait_styles", "version": 1, "styles": []}'
    run(NPC.import_templates(text))
    [req] = seen["requests"]
    assert (req.method, req.url.raw_path.decode()) == ("POST", "/api/v1/projects/proj%201/portrait-templates/import")
    assert req.content == text.encode() and req.headers["content-type"] == "application/json"


def test_its_routes_match_npc_makers_spec():
    """Every path this client calls is in npc_maker's openapi/v1.json, with that method (sibling checkout)."""
    from pathlib import Path
    spec_file = Path(__file__).resolve().parents[2] / "npc_maker" / "openapi" / "v1.json"
    if not spec_file.exists():
        pytest.skip("no npc_maker checkout beside this one")
    paths = json.loads(spec_file.read_text())["paths"]
    used = {("GET", "/interviews"), ("POST", "/interviews"), ("GET", "/interviews/{interview_id}"),
            ("DELETE", "/interviews/{interview_id}"), ("POST", "/interviews/{interview_id}/next"),
            ("POST", "/interviews/{interview_id}/answer"), ("POST", "/interviews/{interview_id}/generate"),
            ("POST", "/interviews/{interview_id}/sources"), ("PUT", "/interviews/{interview_id}/aspects/{key}"),
            ("PUT", "/interviews/{interview_id}/basis"),
            ("POST", "/interviews/{interview_id}/import"), ("POST", "/npcs/{npc_id}/portrait-jobs"),
            ("GET", "/jobs/{job_id}"), ("GET", "/npcs/{npc_id}/portrait-candidates"),
            ("GET", "/portrait-candidates/{candidate_id}"), ("POST", "/portrait-candidates/{candidate_id}/approve"),
            ("DELETE", "/portrait-candidates/{candidate_id}"), ("POST", "/jobs/{job_id}/cancel"),
            ("POST", "/npcs/{npc_id}/portrait-prompt"), ("POST", "/npcs/{npc_id}/portrait-sample"),
            ("GET", "/portrait-templates"), ("POST", "/portrait-templates"),
            ("GET", "/portrait-templates/{template_id}"), ("PUT", "/portrait-templates/{template_id}"),
            ("DELETE", "/portrait-templates/{template_id}"), ("PUT", "/portrait-templates-default"),
            ("POST", "/portrait-templates/import"), ("POST", "/style-jobs")}
    for method, tail in used:
        assert method.lower() in paths.get("/api/v1/projects/{project_id}" + tail, {}), (method, tail)
    assert "get" in paths.get("/api/v1/portrait-profiles", {})
