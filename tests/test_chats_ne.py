"""Chats play on narrative_engine (WHIMSY_SERVICES_PLAN.md S-7): the chat, memory, library, shell and people
BFFs' calls and how their answers reach the page (services/chat_view.py), against the fake in
tests/ne_chats.py. What a turn does is narrative_engine's (its own tests); these check what is sent and what
the page gets back.

    .venv/bin/python -m pytest -q tests/test_chats_ne.py
"""
from __future__ import annotations

import ast
import asyncio
import json
from pathlib import Path

import pytest

from tests.ne_helpers import ne_world as _world

from appcode.bff.chat import Chat
from appcode.bff.library import Library
from appcode.bff.memory import Memory
from appcode.bff.people import People
from appcode.bff.shell import Shell
from services import catalog, chat_view
from tests.ne_campaigns import problem

NE_MODELS = Path(__file__).resolve().parents[2] / "narrative_engine" / "chat" / "models.py"


def run(coro):
    return asyncio.run(coro)


def drain(gen) -> list:
    async def go():
        return [ev async for ev in gen]
    return run(go())


def body(req) -> dict:
    return json.loads(req.content) if req.content else {}


@pytest.fixture
def harbor(cur, narrative_engine):  # noqa: F811
    """The test world in narrative_engine, Wren in use, and a plain chat with Mara started through the BFF."""
    world, persona, sc, mara, tom = _world(cur)
    narrative_engine.chat_settings.setdefault(cur.project, {})["default_player_id"] = persona.id
    r = run(Library(_user=cur.claims).start_chat(mara.id))
    assert r["ok"], r
    return Chat(_user=cur.claims), r["session_id"], persona, sc, mara, tom


def stored(narrative_engine, cur, cid):  # noqa: F811
    return narrative_engine.chats.store(cur.project)[cid]


# ---- starting a chat ----
def test_a_chat_starts_in_narrative_engine_as_the_persona_in_use(cur, narrative_engine, harbor):  # noqa: F811
    _, cid, persona, sc, mara, _ = harbor
    [req] = narrative_engine.calls("POST", "/chats")
    assert body(req) == {"template_id": mara.id, "player_id": persona.id, "scenario_id": "", "greeting_index": 0}
    r = run(Library(_user=cur.claims).start_chat(mara.id, 1, persona.id, sc.id, "continue"))
    assert r["ok"]
    assert body(narrative_engine.calls("POST", "/chats")[-1])["scenario_id"] == sc.id      # no "continue" (D-32)
    assert stored(narrative_engine, cur, r["session_id"])["relationship"] is not None


def test_no_persona_in_use_asks_for_one(cur, narrative_engine):  # noqa: F811
    world, persona, sc, mara, tom = _world(cur)
    narrative_engine.chat_settings[cur.project] = {"default_player_id": ""}
    r = run(Library(_user=cur.claims).start_chat(mara.id))
    assert r["no_persona"] and "Personas" in r["error"] and not narrative_engine.calls("POST", "/chats")
    narrative_engine.answer = lambda req: problem(409, "no-player", "no player") \
        if req.method == "POST" and req.url.path.endswith("/chats") else None
    r = run(Library(_user=cur.claims).start_chat(mara.id, 0, persona.id))
    assert r["no_persona"] and r["ok"] is False


# ---- open ----
def test_open_maps_narrative_engines_names_back_and_reads_the_pairing(cur, narrative_engine, harbor):  # noqa: F811
    b, cid, persona, sc, mara, _ = harbor
    narrative_engine.chats.pairing(cur.project, mara.id, persona.id)["memory"]["facts"] = [
        {"id": "f1", "text": "Likes tea", "origin": "user"}]
    o = run(b.open(cid))
    s = o["session"]
    assert (s["character_id"], s["persona_id"], s["preset_id"]) == (mara.id, persona.id, "")
    assert "template_id" not in s and "options" not in s
    assert (s["allow_side_characters"], s["style"], s["suggest_actions"], s["guard_user"]) == (True, "chat", False, False)
    assert s["messages"][0]["content"] == "Hi."
    assert o["card"]["name"] == "Mara Vell" and o["persona"]["name"] == persona.name
    assert o["scenario"] is False and o["relationship"]["stage"] == "Stranger" and "memory" not in o["relationship"]
    assert o["memories"] == 1
    assert [b["id"] for b in o["beats"]][:1] and all(not b["id"].startswith("scen") for b in o["beats"])


def test_a_scenario_chat_shows_its_own_relationship_and_buttons(cur, narrative_engine, harbor):  # noqa: F811
    b, _, persona, sc, mara, _ = harbor
    from services import catalog

    preset = run(catalog.preset(cur, sc.id))
    preset.scene_beats = [{"label": "Storm", "direction": "A storm rolls in.", "target": "narrator", "fill": False}]
    narrative_engine.store("scenarios", cur.project)[sc.id] = {
        **catalog.preset_to_scenario(preset), "project_id": cur.project}
    r = run(Library(_user=cur.claims).start_chat(mara.id, 0, persona.id, sc.id))
    before = len(narrative_engine.calls("GET", f"/pairings/{mara.id}/{persona.id}"))
    o = run(b.open(r["session_id"]))
    assert o["scenario"] is True and o["relationship"]["stage"] == "Acquaintance" and o["memories"] == 0
    assert o["session"]["preset_id"] == sc.id
    assert any(x["id"] == "scen0" and x["label"] == "Storm" for x in o["beats"])
    assert len(narrative_engine.calls("GET", f"/pairings/{mara.id}/{persona.id}")) == before   # no pairing read


def test_a_missing_chat_or_character_is_gone(cur, narrative_engine, harbor):  # noqa: F811
    b, cid, _, _, mara, _ = harbor
    r = run(b.open("nope"))
    assert r["gone"] and r["error"] == "that chat no longer exists"
    del narrative_engine.store("templates", cur.project)[mara.id]
    assert run(b.open(cid)) == {"ok": False, "error": "this chat's character was deleted", "gone": True}


def test_down_and_signed_out_are_said(cur, narrative_engine, harbor):  # noqa: F811
    b, cid, *_ = harbor
    narrative_engine.down = True
    assert run(b.open(cid))["service_down"] and drain(b.send(cid, "x"))[-1]["error"]
    assert run(b.suggest(cid))["service_down"]
    narrative_engine.down = False
    out = Chat(_user={})
    assert run(out.open(cid))["signed_out"] and drain(out.send(cid, "x")) == [{"error": "not signed in"}]


# ---- streams ----
def test_a_turn_streams_and_is_stored_by_narrative_engine(cur, narrative_engine, harbor):  # noqa: F811
    b, cid, *_ = harbor
    evs = drain(b.send(cid, "Hello there.", False, False, "be warm"))
    assert [e["token"] for e in evs if "token" in e] == ["Hel", "lo."]
    done = evs[-1]
    assert done["done"] and done["mood"] == "joy" and "relationship" in done
    assert body(narrative_engine.calls("POST", f"/chats/{cid}/turn")[0]) == {
        "text": "Hello there.", "regenerate": False, "continue_turn": False, "direction": "be warm"}
    drain(b.send(cid, "", True, False, ""))
    drain(b.send(cid, "", False, True, "go on"))
    sent = [body(r) for r in narrative_engine.calls("POST", f"/chats/{cid}/turn")]
    assert (sent[1]["regenerate"], sent[2]["continue_turn"], sent[2]["direction"]) == (True, True, "go on")


def test_a_retry_milestones_and_an_error_reach_the_page(cur, narrative_engine, harbor):  # noqa: F811
    b, cid, *_ = harbor
    narrative_engine.chats.turn_script = [("text", {"delta": "Hm"}), ("retry", {"echo": True}),
                                          ("text", {"delta": "Yes."}),
                                          ("done", {"message_id": "r", "milestones": ["Mara trusts you."]})]
    evs = drain(b.send(cid, "Trust me?"))
    assert evs == [{"token": "Hm"}, {"retry": True}, {"token": "Yes."},
                   {"message_id": "r", "milestones": ["Mara trusts you."], "done": True}]
    narrative_engine.chats.turn_script = [("error", {"error": "the model is busy"})]
    assert drain(b.send(cid, "x")) == [{"error": "the model is busy"}]
    narrative_engine.answer = lambda req: problem(400, "refused", "say something") \
        if req.url.path.endswith("/turn") else None
    assert drain(b.send(cid, "")) == [{"error": "say something"}]


def test_narrate_and_write_for_me_send_their_bodies(cur, narrative_engine, harbor):  # noqa: F811
    b, cid, *_ = harbor
    evs = drain(b.narrate(cid, "Rain starts.", True))
    assert evs[-1] == {"message_id": "n1", "text": "Rain.", "done": True}
    assert body(narrative_engine.calls("POST", f"/chats/{cid}/narrate")[0]) == {"direction": "Rain starts.",
                                                                               "replace": True}
    evs = drain(b.draft(cid, "wave"))
    assert {"retry": True} in evs and evs[-1] == {"text": "I wave.", "done": True}
    assert body(narrative_engine.calls("POST", f"/chats/{cid}/draft")[0]) == {"direction": "wave"}


# ---- the rest of the chat ----
def test_options_send_only_what_changed_and_answer_with_all(cur, narrative_engine, harbor):  # noqa: F811
    b, cid, *_ = harbor
    r = run(b.set_options(cid, None, "story"))
    assert body(narrative_engine.calls("PATCH", f"/chats/{cid}/options")[0]) == {"style": "story"}
    assert r["ok"] and r["style"] == "story" and r["allow_side_characters"] is True
    r = run(b.set_options(cid, False, None, None, True))
    assert body(narrative_engine.calls("PATCH", f"/chats/{cid}/options")[1]) == {
        "allow_side_characters": False, "guard_user": True}
    r = run(b.set_options(cid, None, None, None, None, "short"))
    assert body(narrative_engine.calls("PATCH", f"/chats/{cid}/options")[2]) == {"reply_length": "short"}
    assert r["reply_length"] == "short" and run(b.open(cid))["session"]["reply_length"] == "short"
    run(b.set_options(cid, None, None, None, None, ""))            # back to the card's own: sent, not left out
    assert body(narrative_engine.calls("PATCH", f"/chats/{cid}/options")[3]) == {"reply_length": ""}
    assert run(b.open(cid))["session"]["guard_user"] is True


def test_swipe_edit_delete_resend_and_clear(cur, narrative_engine, harbor):  # noqa: F811
    b, cid, *_ = harbor
    drain(b.send(cid, "One."))
    drain(b.send(cid, "Two."))
    msgs = stored(narrative_engine, cur, cid)["messages"]
    assert run(b.swipe(cid, 1)) == {"ok": True}
    assert body(narrative_engine.calls("PUT", f"/chats/{cid}/swipe")[0]) == {"swipe_index": 1}
    assert run(b.edit(cid, msgs[1]["id"], "Uno."))["ok"]
    assert stored(narrative_engine, cur, cid)["messages"][1]["content"] == "Uno."
    assert run(b.truncate_after(cid, msgs[1]["id"])) == {"ok": True, "removed": 3}
    assert run(b.delete(cid, msgs[1]["id"]))["ok"]
    assert len(stored(narrative_engine, cur, cid)["messages"]) == 1
    assert run(b.delete(cid, "nope"))["error"] == "message not found"
    drain(b.send(cid, "Three."))
    assert run(b.clear(cid)) == {"ok": True} and len(stored(narrative_engine, cur, cid)["messages"]) == 1


def test_suggestions_and_the_sweep(cur, narrative_engine, harbor):  # noqa: F811
    b, cid, *_ = harbor
    assert run(b.suggest(cid)) == {"ok": True, "actions": ["I wave.", "I sit down."]}
    assert run(b.sweep(cid)) == {"ok": True, "swept": True}
    assert narrative_engine.calls("POST", f"/chats/{cid}/sweep")


# ---- memory, context and where a relationship starts ----
def test_the_memory_editor_reads_and_saves_both_scopes(cur, narrative_engine, harbor):  # noqa: F811
    _, cid, persona, _, mara, _ = harbor
    m = Memory(_user=cur.claims)
    pair = narrative_engine.chats.pairing(cur.project, mara.id, persona.id)
    pair["memory"].update(summary="Met at the pier.", facts=[{"id": "f1", "text": "Tea", "origin": "auto"}])
    o = run(m.open(cid))
    assert o["long_kind"] == "companion" and o["long"]["summary"] == "Met at the pier." and o["character"] == "Mara Vell"
    base = {"pinned": [], "summary": "", "long": {"facts": [{"id": "f1", "text": "Tea"}], "summary": "Met at the pier.",
                                                   "moments": []}}
    r = run(m.save(cid, ["She hates boats"], "We talked.",
                   {"facts": [{"id": "f1", "text": "Green tea"}, {"id": "", "text": "Has a cat"}],
                    "summary": "Met at the pier.", "moments": []}, base))
    assert r == {"ok": True}
    assert body(narrative_engine.calls("PUT", f"/chats/{cid}/memory")[0]) == {
        "pinned": ["She hates boats"], "summary": "We talked.", "base": {"pinned": [], "summary": ""}}
    sent = body(narrative_engine.calls("PUT", f"/pairings/{mara.id}/{persona.id}/memory")[0])
    assert sent["facts"] == [{"id": "f1", "text": "Green tea"}, {"id": "", "text": "Has a cat"}]
    assert sent["base"] == base["long"] and sent["moments"] == []
    assert stored(narrative_engine, cur, cid)["memory"]["pinned"] == ["She hates boats"]


def test_a_moved_summary_is_a_conflict_and_long_term_is_only_written_when_loaded(cur, narrative_engine, harbor):  # noqa: F811,E501
    _, cid, persona, _, mara, _ = harbor
    m = Memory(_user=cur.claims)
    stored(narrative_engine, cur, cid)["memory"]["summary"] = "Written by the fold meanwhile."
    r = run(m.save(cid, [], "Mine.", None, {"pinned": [], "summary": ""}))
    assert r["ok"] is False and r["conflict"] == ["session"] and "Save again" in r["error"]
    assert not narrative_engine.calls("PUT", f"/chats/{cid}/memory")
    r = run(m.save(cid, [], "Mine."))                    # without a base it replaces
    assert r == {"ok": True} and not narrative_engine.calls("PUT", f"/pairings/{mara.id}/{persona.id}/memory")
    narrative_engine.chats.pairing(cur.project, mara.id, persona.id)["memory"]["summary"] = "Newer."
    writes = len(narrative_engine.calls("PUT", f"/chats/{cid}/memory"))
    r = run(m.save(cid, ["New pin"], "Mine.", {"facts": [], "summary": "Old edit."},
                   {"pinned": [], "summary": "Mine.", "long": {"summary": "Old."}}))
    assert r["conflict"] == ["long"] and r["error"].startswith("The history across chats")
    assert len(narrative_engine.calls("PUT", f"/chats/{cid}/memory")) == writes        # nothing saved
    assert stored(narrative_engine, cur, cid)["memory"]["pinned"] == []
    narrative_engine.answer = lambda req: (                    # one written meanwhile: narrative_engine's 409
        problem(409, "summary-moved", "The story so far was updated.") if req.method == "PUT" else None)
    r = run(m.save(cid, [], "Mine."))
    assert r["conflict"] == ["session"] and r["error"] == "The story so far was updated."


def test_a_scenario_chat_has_no_long_term_memory_or_context(cur, narrative_engine, harbor):  # noqa: F811
    _, _, persona, sc, mara, _ = harbor
    m = Memory(_user=cur.claims)
    sid = run(Library(_user=cur.claims).start_chat(mara.id, 0, persona.id, sc.id))["session_id"]
    o = run(m.open(sid))
    assert o["long"] is None and o["long_kind"] == ""
    run(m.save(sid, [], "", {"facts": [{"id": "", "text": "x"}], "summary": ""}))
    assert not narrative_engine.calls("PUT", "/memory")[1:] and len(narrative_engine.calls("PUT", "/memory")) == 1
    assert run(m.context(sid))["error"] == "this chat has no lasting relationship to adjust"
    assert run(m.set_context(sid, 10, 10))["ok"] is False


def test_the_relationship_context_reads_and_sets_the_pairing(cur, narrative_engine, harbor):  # noqa: F811
    _, cid, persona, _, mara, _ = harbor
    m = Memory(_user=cur.claims)
    r = run(m.context(cid))
    assert r["ok"] and r["overridden"] is False and r["character"] == "Mara Vell"
    assert run(m.set_context(cid, 500, -3)) == {"ok": True}
    assert body(narrative_engine.calls("PUT", f"/pairings/{mara.id}/{persona.id}")[0]) == {
        "power_dynamic": 100.0, "social_acceptance": 0.0}
    assert run(m.context(cid))["overridden"] is True
    run(m.set_context(cid, clear=True))
    assert body(narrative_engine.calls("PUT", f"/pairings/{mara.id}/{persona.id}")[1]) == {
        "power_dynamic": None, "social_acceptance": None}


def test_where_a_relationship_starts_applies_only_before_the_first_chat(cur, narrative_engine):  # noqa: F811
    world, persona, sc, mara, tom = _world(cur)
    narrative_engine.chat_settings.setdefault(cur.project, {})["default_player_id"] = persona.id
    m, lib = Memory(_user=cur.claims), Library(_user=cur.claims)
    run(lib.start_chat(tom.id, 0, persona.id, sc.id))           # a scenario chat doesn't count
    r = run(m.start(tom.id, persona.id))
    assert r["ok"] and r["fresh"] is True and r["set"] is False and r["character"] == "Old Tom"
    r = run(m.set_start(tom.id, persona.id, {"affection": 60, "trust": 150, "tension": -5}))
    assert r == {"ok": True, "applied": True}
    sent = body(narrative_engine.calls("PUT", f"/pairings/{tom.id}/{persona.id}/default")[0])
    assert (sent["affection"], sent["trust"], sent["tension"], sent["attraction"]) == (60, 100, 0, 0)
    assert run(lib.profile(tom.id))["relationship"]["affection"] == 60
    run(lib.start_chat(tom.id, 0, persona.id))
    r = run(m.start(tom.id, persona.id))
    assert r["fresh"] is False and r["set"] is True and r["values"]["trust"] == 100
    assert run(m.set_start(tom.id, persona.id, {"affection": 5})) == {"ok": True, "applied": False}
    stored = narrative_engine.chats.pairing(cur.project, tom.id, persona.id)       # from a project file
    stored["default"] = {**stored["default"], "power_dynamic": 40.0, "social_acceptance": 20.0}
    run(m.set_start(tom.id, persona.id, {"trust": 50}))
    sent = body(narrative_engine.calls("PUT", f"/pairings/{tom.id}/{persona.id}/default")[-1])
    assert (sent["trust"], sent["power_dynamic"], sent["social_acceptance"]) == (50, 40.0, 20.0)
    assert run(m.set_start(tom.id, persona.id, clear=True))["ok"]
    assert narrative_engine.calls("DELETE", f"/pairings/{tom.id}/{persona.id}/default")
    assert run(m.start("nope", persona.id))["error"] == "that character no longer exists"


def test_where_you_start_says_who_is_under_18(cur, narrative_engine):  # noqa: F811
    world, persona, sc, mara, tom = _world(cur)
    m = Memory(_user=cur.claims)
    assert run(m.start(tom.id, persona.id))["young"] == []
    persona.age = "16"
    run(catalog.save_persona(cur, persona))
    assert run(m.start(tom.id, persona.id))["young"] == [persona.name]


def test_a_memory_left_behind_also_keeps_the_start_from_applying(cur, narrative_engine):  # noqa: F811
    world, persona, sc, mara, tom = _world(cur)
    narrative_engine.chats.pairing(cur.project, tom.id, persona.id)["memory"]["facts"] = [{"id": "f", "text": "x"}]
    assert run(Memory(_user=cur.claims).start(tom.id, persona.id))["fresh"] is False


# ---- lists: the rail, the chat list, the profile, personas, deletes ----
def test_the_rail_and_the_chat_list_come_from_narrative_engine(cur, narrative_engine, harbor):  # noqa: F811
    b, cid, persona, sc, mara, tom = harbor
    lib = Library(_user=cur.claims)
    empty = run(lib.start_chat(mara.id))["session_id"]          # newer, but only the greeting
    drain(b.send(cid, "Hello   there,\n Mara."))
    stored(narrative_engine, cur, empty)["updated_at"] = "9999"
    shell = run(Shell(_user=cur.claims).shell())
    first = shell["recent"][0]
    assert first["id"] == empty and first["character"] == "Mara Vell" and first["persona"] == persona.name
    talked = next(r for r in shell["recent"] if r["id"] == cid)
    assert talked["preview"] == "Hello." and talked["messages"] == 3 and talked["scenario"] is False
    scen = run(lib.start_chat(tom.id, 0, persona.id, sc.id))["session_id"]
    assert next(r for r in run(Shell(_user=cur.claims).shell())["recent"] if r["id"] == scen)["scenario"] is True
    del narrative_engine.chats.store(cur.project)[scen]
    me = next(c for c in shell["characters"] if c["id"] == mara.id)
    assert me["chats"] == 2 and me["latest_chat"] == cid          # the conversation, not the empty one
    assert next(c for c in shell["characters"] if c["id"] == tom.id)["chats"] == 0
    chats = run(Shell(_user=cur.claims).all_chats())
    assert [c["id"] for c in chats["chats"]] == [empty, cid] and chats["chats"][1]["created_at"]
    assert run(Shell(_user=cur.claims).delete_chat(empty)) == {"ok": True}
    assert empty not in narrative_engine.chats.store(cur.project)
    assert run(Shell(_user=cur.claims).delete_chat(empty))["ok"] is False


def test_chats_of_a_deleted_character_are_left_out(cur, narrative_engine, harbor):  # noqa: F811
    _, cid, _, _, mara, _ = harbor
    del narrative_engine.store("templates", cur.project)[mara.id]
    assert run(Shell(_user=cur.claims).shell())["recent"] == []
    assert run(Shell(_user=cur.claims).all_chats())["chats"] == []


def test_the_profile_lists_its_chats_and_relationship(cur, narrative_engine, harbor):  # noqa: F811
    b, cid, persona, _, mara, tom = harbor
    drain(b.send(cid, "Hi."))
    run(Library(_user=cur.claims).start_chat(tom.id))
    empty = run(Library(_user=cur.claims).start_chat(mara.id))["session_id"]
    stored(narrative_engine, cur, empty)["updated_at"] = "9999"         # newer, but only the greeting
    prof = run(Library(_user=cur.claims).profile(mara.id))
    assert prof["chats"]["count"] == 2 and prof["chats"]["resume_id"] == cid
    assert prof["relationship"]["stage"] == "Stranger" and "memory" not in prof["relationship"]
    assert narrative_engine.calls("GET", "/chats")[-1].url.params["template_id"] == mara.id


def test_persona_counts_and_deletes_report_their_chats(cur, narrative_engine, harbor):  # noqa: F811
    _, cid, persona, _, mara, tom = harbor
    run(Library(_user=cur.claims).start_chat(tom.id))
    from models.schema import Persona
    from services import catalog

    narrative_engine.store("players", cur.project)["other"] = {
        **catalog.persona_to_player(Persona(id="other", name="Other")), "project_id": cur.project}
    run(Library(_user=cur.claims).start_chat(mara.id, 0, "other"))      # someone else's chat counts for them
    people = run(People(_user=cur.claims).personas())
    assert next(p for p in people["personas"] if p["id"] == "other")["chats"] == 1
    assert next(p for p in people["personas"] if p["id"] == persona.id)["chats"] == 2
    assert run(Library(_user=cur.claims).delete_card(tom.id)) == {"ok": True, "chats": 1}
    del narrative_engine.chats.store(cur.project)[next(c["id"] for c in narrative_engine.chats.store(cur.project)
                                                     .values() if c["template_id"] == tom.id)]
    assert run(People(_user=cur.claims).delete_persona(persona.id)) == {"ok": True, "chats": 1}   # Mara


def test_down_leaves_the_rail_empty_but_the_shell_loads(cur, narrative_engine, harbor):  # noqa: F811
    narrative_engine.answer = lambda req: problem(503, "down", "x") if req.url.path.endswith("/chats") else None
    shell = run(Shell(_user=cur.claims).shell())
    assert shell["ok"] and shell["recent"] == []
    assert run(Shell(_user=cur.claims).all_chats())["service_down"]


# ---- the mapping agrees with narrative_engine ----
def test_session_and_preview_mapping():
    chat = {"id": "c", "template_id": "t", "player_id": "p", "scenario_id": "s", "title": "x", "messages": [],
            "options": {"allow_side_characters": False, "style": "story", "suggest_actions": True,
                        "guard_user": True, "reply_length": "two"}}
    s = chat_view.session(chat)
    assert s == {"id": "c", "character_id": "t", "persona_id": "p", "preset_id": "s", "title": "x", "messages": [],
                 "allow_side_characters": False, "style": "story", "suggest_actions": True, "guard_user": True,
                 "reply_length": "two"}
    assert chat_view.preview({"last": {"role": "char", "text": "  a\n b " + "x" * 200}}) == ("a b " + "x" * 200)[:80]
    assert chat_view.preview({"last": None}) == ""
    assert chat_view.is_scenario({"scenario_id": "", "relationship": None}) is False
    assert chat_view.is_scenario({"scenario_id": "", "relationship": {}}) is True
    assert chat_view.resume_id([{"id": "a", "messages": 1}, {"id": "b", "messages": 4}]) == "b"
    assert chat_view.resume_id([{"id": "a", "messages": 1}]) == "a" and chat_view.resume_id([]) == ""


@pytest.mark.skipif(not NE_MODELS.exists(), reason="no narrative_engine checkout beside this one")
def test_the_names_mapped_are_narrative_engines():
    tree = ast.parse(NE_MODELS.read_text())
    fields = {c.name: {t.target.id for t in c.body if isinstance(t, ast.AnnAssign)}
              for c in tree.body if isinstance(c, ast.ClassDef)}
    assert set(chat_view.NAMES) <= fields["Chat"] and "options" in fields["Chat"]
    assert set(chat_view.OPTIONS) == fields["ChatOptions"]
    from appcode.bff.memory import AXES
    assert set(AXES) <= fields["RelationshipDefault"]
