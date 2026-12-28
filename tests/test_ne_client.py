"""services/ne_client.py against httpx.MockTransport (WHIMSY_SERVICES_PLAN.md S-2): no narrative_engine needed."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from services import ne_client
from services.ne_client import NE, ROUTES, Refused, ServiceDown

SPEC = Path(__file__).resolve().parents[2] / "narrative_engine" / "openapi" / "v1.json"
NOT_USED = {"list_drafts", "get_draft", "approve_draft", "reject_draft",      # the GM's drafts (D-2)
            # players who aren't the author (narrative_engine #35): Whimsy's player is the author
            "campaign_player_view", "list_campaign_members", "set_campaign_member", "remove_campaign_member",
            "add_campaign_player", "remove_campaign_player",
            "world_hub_item", "template_hub_item"}     # publishing to a hub: spec-content-hub.md S-8


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def seen(monkeypatch):
    """Requests the client made; the answer is set per test with `answer`."""
    monkeypatch.setenv("NARRATIVE_ENGINE_URL", "http://ne.test:7860")
    log = {"requests": [], "answer": lambda req: httpx.Response(200, json={})}

    async def handler(req: httpx.Request):
        log["requests"].append(req)
        r = log["answer"](req)
        return await r if asyncio.iscoroutine(r) else r

    ne_client.use_transport(httpx.MockTransport(handler))
    yield log
    ne_client.use_transport(None)


async def collect(events):
    return [e async for e in events]


def sse_response(*chunks: bytes, status: int = 200) -> httpx.Response:
    async def body():
        for c in chunks:
            yield c
    return httpx.Response(status, headers={"content-type": "text/event-stream"}, content=body())


def problem(status: int, code: str, detail: str) -> httpx.Response:
    return httpx.Response(status, headers={"content-type": "application/problem+json"},
                          json={"type": f"urn:narrative-engine:problem:{code}", "title": code, "status": status,
                                "detail": detail})


# ---- streams ----
def test_a_stream_split_mid_event_reads_whole_events(seen):
    seen["answer"] = lambda req: sse_response(
        b"event: te", b"xt\ndata: {\"del", b"ta\": \"Hel\"}\n", b"\n: keep-alive\n\nevent: text\r\ndata: {\"delta\": \"lo\"}\n\n",
        b"event: done\ndata: {\"text\": \"Hello\", \"revision\": 4}\n\n")
    got = run(collect(NE("p1").play_turn("c1", {"input": "I wave"})))
    assert got == [("text", {"delta": "Hel"}), ("text", {"delta": "lo"}), ("done", {"text": "Hello", "revision": 4})]
    req = seen["requests"][0]
    assert (req.method, req.url.path) == ("POST", "/api/v1/projects/p1/campaigns/c1/turn")
    assert json.loads(req.content) == {"input": "I wave"}
    assert req.headers["accept"] == "text/event-stream"


def test_a_retry_event_comes_through_and_the_text_starts_again(seen):
    seen["answer"] = lambda req: sse_response(
        b"event: text\ndata: {\"delta\": \"Write a reply\"}\n\n", b"event: retry\ndata: {\"echo\": true}\n\n",
        b"event: text\ndata: {\"delta\": \"I duck.\"}\n\n", b"event: done\ndata: {\"text\": \"I duck.\"}\n\n")
    got = run(collect(NE("p1").write_for_me("c1", {"input": ""})))
    assert [e for e, _ in got] == ["text", "retry", "text", "done"]
    assert got[1] == ("retry", {"echo": True})
    assert seen["requests"][0].url.path == "/api/v1/projects/p1/campaigns/c1/write"


def test_a_turn_with_changes_after_is_read_on_to_its_update(seen):
    seen["answer"] = lambda req: sse_response(
        b"event: text\ndata: {\"delta\": \"Rain.\"}\n\n", b"event: done\ndata: {\"done\": true, \"pending\": true}\n\n",
        b": keep-alive\n\n", b"event: update\ndata: {\"update\": true, \"changes\": [\"Place: Pier\"]}\n\n",
        b"event: text\ndata: {\"delta\": \"never read\"}\n\n")
    got = run(collect(NE("p1").play_turn("c1", {"input": "I wait", "changes_after": True})))
    assert [e for e, _ in got] == ["text", "done", "update"]
    assert got[2][1]["changes"] == ["Place: Pier"]


def test_a_turn_without_changes_after_ends_at_done(seen):
    seen["answer"] = lambda req: sse_response(b"event: done\ndata: {\"done\": true}\n\n",
                                              b"event: update\ndata: {\"update\": true}\n\n")
    assert [e for e, _ in run(collect(NE("p1").play_turn("c1", {"input": "I wait"})))] == ["done"]


def test_a_stream_that_ends_or_breaks_after_done_is_not_a_failure(seen):
    seen["answer"] = lambda req: sse_response(b"event: done\ndata: {\"done\": true, \"pending\": true}\n\n")
    assert [e for e, _ in run(collect(NE("p1").play_turn("c1", {"input": "x", "changes_after": True})))] == ["done"]

    async def body():
        yield b"event: done\ndata: {\"done\": true, \"pending\": true}\n\n"
        raise httpx.ReadError("connection reset")
    seen["answer"] = lambda req: httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body())
    assert [e for e, _ in run(collect(NE("p1").play_turn("c1", {"input": "x", "changes_after": True})))] == ["done"]


def test_an_error_event_ends_the_stream_without_raising(seen):
    seen["answer"] = lambda req: sse_response(b"event: error\ndata: {\"error\": \"the model stopped\"}\n\n",
                                              b"event: text\ndata: {\"delta\": \"never read\"}\n\n")
    assert run(collect(NE("p1").chat_turn("h1", {"text": "hi"}))) == [("error", {"error": "the model stopped"})]


def test_a_stream_that_ends_before_done_is_the_service_going_down(seen):
    seen["answer"] = lambda req: sse_response(b"event: text\ndata: {\"delta\": \"Hal\"}\n\n")
    with pytest.raises(ServiceDown):
        run(collect(NE("p1").chat_narrate("h1", {})))


def test_a_connection_lost_partway_is_the_service_going_down(seen):
    async def body():
        yield b"event: text\ndata: {\"delta\": \"Hal\"}\n\n"
        raise httpx.ReadError("connection reset")
    seen["answer"] = lambda req: httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body())
    got = []
    with pytest.raises(ServiceDown):
        run(collect_into(NE("p1").chat_turn("h1", {}), got))
    assert got == [("text", {"delta": "Hal"})]


async def collect_into(events, out):
    async for e in events:
        out.append(e)


def test_a_refusal_before_the_stream_starts_is_refused(seen):
    seen["answer"] = lambda req: problem(400, "refused", "say what you do, or leave a (( note ))")
    with pytest.raises(Refused) as e:
        run(collect(NE("p1").play_turn("c1", {"input": ""})))
    assert (e.value.status, e.value.code, e.value.detail) == (400, "refused", "say what you do, or leave a (( note ))")


def test_a_503_on_a_stream_is_the_service_down(seen):
    seen["answer"] = lambda req: problem(503, "store-unavailable", "the database isn't answering")
    with pytest.raises(ServiceDown):
        run(collect(NE("p1").chat_draft("h1", {})))


def test_a_stream_whose_answer_never_starts_gives_up(seen, monkeypatch):
    monkeypatch.setattr(ne_client, "TIMEOUT", 0.05)

    async def slow(req):
        await asyncio.sleep(1)
        return sse_response(b"event: done\ndata: {}\n\n")
    seen["answer"] = slow
    with pytest.raises(ServiceDown):
        run(collect(NE("p1").play_turn("c1", {"input": "x"})))


def test_a_slow_stream_after_its_answer_starts_is_waited_for(seen, monkeypatch):
    monkeypatch.setattr(ne_client, "TIMEOUT", 0.05)

    async def body():
        yield b": keep-alive\n\n"
        await asyncio.sleep(0.2)                       # longer than TIMEOUT: a prompt being read
        yield b"event: done\ndata: {\"text\": \"late\"}\n\n"
    seen["answer"] = lambda req: httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body())
    assert run(collect(NE("p1").play_turn("c1", {"input": "x"}))) == [("done", {"text": "late"})]


def test_a_refusal_sent_as_a_stream_is_read_before_it_is_judged(seen):
    body = json.dumps({"type": "urn:narrative-engine:problem:refused", "detail": "a campaign is being played"})
    seen["answer"] = lambda req: sse_response(body.encode()[:20], body.encode()[20:], status=400)
    with pytest.raises(Refused) as e:
        run(collect(NE("p1").write_for_me("c1", {})))
    assert e.value.detail == "a playthrough is being played"


def test_data_that_isnt_json_comes_as_text(seen):
    seen["answer"] = lambda req: sse_response(b"event: done\ndata: plain words\n\n")
    assert run(collect(NE("p1").chat_draft("h1", {}))) == [("done", "plain words")]


def test_a_call_has_a_timeout_and_a_stream_none_once_it_starts():
    assert ne_client._client().timeout.read == ne_client.TIMEOUT
    assert ne_client._client(stream=True).timeout.read is None


def test_a_call_that_runs_the_model_waits_longer_than_a_plain_one(seen, monkeypatch):
    seen["answer"] = lambda req: httpx.Response(200, json={})
    waits, real = [], ne_client._client
    monkeypatch.setattr(ne_client, "_client", lambda stream=False, timeout=None: waits.append(
        real(stream, timeout).timeout.read) or real(stream, timeout))
    ne = NE("p1")
    for call in (ne.assist_player("c1", {"kind": "suggest"}), ne.recap_campaign("c1"),
                 ne.gm_narration("c1", {}), ne.rebuild_memory("c1", {}), ne.chat_suggest("h1"), ne.sweep_chat("h1"),
                 ne.get_campaign("c1"), ne.preview_turn("c1", {})):
        run(call)
    assert waits == [ne_client.MODEL_TIMEOUT] * 6 + [ne_client.TIMEOUT] * 2
    assert ne_client.MODEL_TIMEOUT >= 120
    assert ne_client.MODEL_OPS <= set(ROUTES)


def test_a_file_in_or_out_waits_longer_than_a_plain_call(seen, monkeypatch):
    seen["answer"] = lambda req: httpx.Response(200, json={})
    waits, real = [], ne_client._client
    monkeypatch.setattr(ne_client, "_client", lambda stream=False, timeout=None: waits.append(
        real(stream, timeout).timeout.read) or real(stream, timeout))
    ne = NE("p1")
    for call in (ne.import_project(b"zip"), ne.export_project(), ne.import_seed_pack(b"zip"),
                 ne.import_adventure(b"zip"), ne.export_adventure("s1"), ne.get_world("w1")):
        run(call)
    assert waits == [ne_client.FILE_TIMEOUT] * 5 + [ne_client.TIMEOUT]
    assert ne_client.FILE_OPS <= set(ROUTES) and not ne_client.FILE_OPS & ne_client.MODEL_OPS


# ---- plain calls ----
def test_a_problem_answer_is_refused_with_its_status_code_and_words(seen):
    seen["answer"] = lambda req: problem(409, "in-use", "Mara is in 2 campaigns")
    with pytest.raises(Refused) as e:
        run(NE("p1").delete_template("t1"))
    assert (e.value.status, e.value.code, e.value.detail, str(e.value)) == (
        409, "in-use", "Mara is in 2 playthroughs", "Mara is in 2 playthroughs")
    assert (seen["requests"][0].method, seen["requests"][0].url.path) == ("DELETE", "/api/v1/projects/p1/templates/t1")


def test_a_not_found_is_refused_404(seen):
    seen["answer"] = lambda req: problem(404, "not-found", "no campaign c9")
    with pytest.raises(Refused) as e:
        run(NE("p1").get_campaign("c9"))
    assert e.value.status == 404


def test_a_refusal_without_a_problem_body_still_says_its_status(seen):
    seen["answer"] = lambda req: httpx.Response(422, text="nope")
    with pytest.raises(Refused) as e:
        run(NE("p1").create_world({}))
    assert (e.value.status, e.value.problem, str(e.value)) == (422, {}, "refused (422)")


def test_a_503_is_the_service_down(seen):
    seen["answer"] = lambda req: problem(503, "store-unavailable", "the database isn't answering")
    with pytest.raises(ServiceDown):
        run(NE("p1").list_world())


def test_no_answer_at_all_is_the_service_down(seen):
    def refuse(req):
        raise httpx.ConnectError("connection refused", request=req)
    seen["answer"] = refuse
    with pytest.raises(ServiceDown):
        run(NE("p1").get_chat_settings())
    with pytest.raises(ServiceDown):
        run(collect(NE("p1").chat_turn("h1", {})))
    with pytest.raises(ServiceDown):
        run(ne_client.health())


def test_path_parts_are_quoted_and_query_values_left_out_when_not_given(seen):
    seen["answer"] = lambda req: httpx.Response(200, json={"items": [], "next_cursor": None})
    assert run(NE("my project").list_chats(template_id="a/b")) == {"items": [], "next_cursor": None}
    run(NE("p1").get_template("a/b"))
    run(NE("p1").list_campaigns(limit=20))
    run(NE("p1").export_campaign("c1", secrets=False))
    first, slash, second, third = seen["requests"]
    assert slash.url.raw_path == b"/api/v1/projects/p1/templates/a%2Fb"
    assert first.url.raw_path == b"/api/v1/projects/my%20project/chats?template_id=a%2Fb"
    assert dict(second.url.params) == {"limit": "20"}
    assert dict(third.url.params) == {"secrets": "false"}


def test_bodies_go_as_json_and_packs_as_zip(seen):
    seen["answer"] = lambda req: httpx.Response(201, json={"id": "w1"})
    assert run(NE("p1").create_world({"name": "Fog"})) == {"id": "w1"}
    run(NE("p1").import_adventure(b"PK\x03\x04zip", dry_run=True))
    world, pack = seen["requests"]
    assert (world.method, world.url.path, json.loads(world.content)) == ("POST", "/api/v1/projects/p1/worlds",
                                                                         {"name": "Fog"})
    assert (pack.url.path, pack.headers["content-type"], pack.content, dict(pack.url.params)) == (
        "/api/v1/projects/p1/imports/adventure", "application/zip", b"PK\x03\x04zip", {"dry_run": "true"})


def test_an_export_comes_back_as_bytes_and_an_empty_answer_as_none(seen):
    seen["answer"] = lambda req: httpx.Response(200, headers={"content-type": "application/zip"}, content=b"PKzip")
    assert run(NE("p1").export_project()) == b"PKzip"
    seen["answer"] = lambda req: httpx.Response(204)
    assert run(NE("p1").delete_chat("h1")) is None


def test_health_returns_its_body_even_when_the_store_is_down(seen):
    down = {"ok": False, "store": {"up": False}, "model": {"online": True, "model": "m", "context": 8192}}
    seen["answer"] = lambda req: httpx.Response(503, json=down)
    assert run(ne_client.health()) == down
    assert seen["requests"][0].url.path == "/api/v1/health"
    seen["answer"] = lambda req: httpx.Response(502, text="bad gateway")
    with pytest.raises(ServiceDown):
        run(ne_client.health())


def test_the_url_comes_from_the_environment_with_a_default(monkeypatch):
    monkeypatch.delenv("NARRATIVE_ENGINE_URL", raising=False)
    assert ne_client.base_url() == "http://narrative_engine:7860"
    monkeypatch.setenv("NARRATIVE_ENGINE_URL", "http://elsewhere:1/")
    assert ne_client.base_url() == "http://elsewhere:1"


def test_a_project_is_needed():
    with pytest.raises(ValueError):
        NE("")


# ---- the routes ----
def test_every_route_has_its_method():
    for op in ROUTES:
        assert callable(getattr(NE, op, None)), op
    public = {n for n in vars(NE) if not n.startswith("_")} - {"path"}
    assert public == set(ROUTES)


@pytest.mark.skipif(not SPEC.exists(), reason="no narrative_engine checkout next to this one")
def test_the_routes_match_narrative_engines_spec():
    spec = json.loads(SPEC.read_text())
    ops = {}
    for path, methods in spec["paths"].items():
        for method, op in methods.items():
            ops[op["operationId"]] = (method.upper(), path)
    prefix = "/api/v1/projects/{project_id}"
    for name, (method, tail) in ROUTES.items():
        assert ops.get(name) == (method, prefix + tail), name
    assert set(ops) - set(ROUTES) == NOT_USED | {"health"}


def test_the_jp_auth_client_imports():
    from services import jp_auth
    assert jp_auth.base_url() and jp_auth.AuthClient


# ---- the caller's token (NPC_MAKER_PLAN.md S-2, D-4) -------------------------------------------------
def _call_every_route(ne):
    """Each route's method with stand-in arguments; streams read to their end."""
    import inspect

    async def go():
        for op in ROUTES:
            fn = getattr(ne, op)
            args = {}
            for name, p in inspect.signature(fn).parameters.items():
                if p.default is inspect.Parameter.empty:
                    args[name] = b"zip" if name in ("data", "content", "zipped") else \
                        {} if name in ("body", "fields", "changes") else "x"
            got = fn(**args)
            if inspect.isasyncgen(got) or hasattr(got, "__aiter__"):
                await collect(got)
            else:
                await got
    run(go())


def test_every_call_and_stream_sends_the_callers_token(seen):
    seen["answer"] = lambda req: sse_response(b"event: done\ndata: {}\n\n") \
        if req.headers.get("accept") == "text/event-stream" else httpx.Response(200, json={})
    asked = []

    async def token():
        asked.append(1)
        return "tok-123"
    _call_every_route(NE("p", token))
    assert len(seen["requests"]) == len(ROUTES)
    for req in seen["requests"]:
        assert req.headers.get("authorization") == "Bearer tok-123", req.url.path
    assert len(asked) == len(ROUTES)                     # asked per request, so a refresh is picked up


def test_no_token_sends_no_header(seen):
    seen["answer"] = lambda req: sse_response(b"event: done\ndata: {}\n\n") \
        if req.headers.get("accept") == "text/event-stream" else httpx.Response(200, json={})
    _call_every_route(NE("p"))
    _call_every_route(NE("p", ne_client.fixed("")))
    assert seen["requests"] and not any("authorization" in r.headers for r in seen["requests"])


def test_a_zip_upload_keeps_its_type_with_the_token(seen):
    run(NE("p", ne_client.fixed("t")).import_adventure(b"PK"))
    [req] = seen["requests"]
    assert req.headers["content-type"] == "application/zip" and req.headers["authorization"] == "Bearer t"


def test_the_token_is_in_no_log_line(seen, caplog):
    import logging
    caplog.set_level(logging.DEBUG)
    seen["answer"] = lambda req: problem(401, "unauthenticated", "sign in to change characters")
    with pytest.raises(Refused) as got:
        run(NE("p", ne_client.fixed("secret-tok")).create_template({}))
    assert got.value.status == 401 and got.value.detail == "sign in to change characters"
    assert "secret-tok" not in caplog.text and "secret-tok" not in str(got.value)
