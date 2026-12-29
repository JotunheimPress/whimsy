"""Campaigns play on narrative_engine (WHIMSY_SERVICES_PLAN.md S-6): the campaign BFF's calls and how their
answers reach the page (appcode/bff/campaigns.py, services/campaign_view.py), against the fake in
tests/ne_campaigns.py. What a turn does is narrative_engine's (its own tests); these check what is sent and
what the page gets back.

    .venv/bin/python -m pytest -q tests/test_campaigns_ne.py
"""
from __future__ import annotations

import asyncio
import json

import pytest

from tests.ne_helpers import ne_world as _world

from appcode.bff.campaigns import Campaigns
from services import campaign_view
from tests.ne_campaigns import problem

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="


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
    """The test world in narrative_engine, and a campaign started there through the BFF."""
    world, persona, sc, mara, tom = _world(cur)
    narrative_engine.templates[cur.project][mara.id]["image"] = PNG
    b = Campaigns(_user=cur.claims)
    r = run(b.create(world.id, persona.id, sc.id, ""))
    assert r["ok"], r
    return b, r["id"], world, persona, sc, mara, tom


# ---- the list and the wizard ----
def test_the_wizard_lists_from_narrative_engine_and_starts_a_campaign_there(cur, narrative_engine):  # noqa: F811
    world, persona, sc, mara, tom = _world(cur)
    b = Campaigns(_user=cur.claims)
    o = run(b.overview())
    assert o["ok"] and o["campaigns"] == []
    assert [(s["name"], s["world_id"]) for s in o["scenarios"]] == [("Arrival", world.id)]
    assert [p["name"] for p in o["personas"]] == ["Wren"]
    r = run(b.create(world.id, persona.id, sc.id, "Night run"))
    sent = body(narrative_engine.calls("POST", "/campaigns")[0])
    assert sent == {"world_id": world.id, "player_id": persona.id, "scenario_id": sc.id, "name": "Night run"}
    assert r == {"ok": True, "id": r["id"]}
    o = run(b.overview())
    assert [(c["name"], c["world"], c["place"], c["revision"], c["turns"]) for c in o["campaigns"]] == [
        ("Night run", "Lantern Harbor", "The pier", 1, 0)]
    assert run(b.create(world.id, "", sc.id, "")) == {"ok": False, "error": "choose who you play"}
    r = run(b.create(world.id, "no-such-player", sc.id, ""))
    assert r == {"ok": False, "error": "player character not found", "gone": True}


def test_a_campaign_whose_view_fails_is_still_listed_and_a_deleted_one_goes(harbor, narrative_engine):
    b, cid, *_ = harbor
    narrative_engine.answer = lambda req: (problem(404, "not-found", "campaign not found")
                                           if req.method == "GET" and req.url.path.endswith(f"/campaigns/{cid}")
                                           else None)
    o = run(b.overview())
    assert [(c["id"], c["place"]) for c in o["campaigns"]] == [(cid, "")]
    narrative_engine.answer = None
    assert run(b.delete(cid)) == {"ok": True}
    assert run(b.overview())["campaigns"] == []
    assert run(b.delete(cid))["gone"]


def test_narrative_engine_down_or_no_project_is_said(cur, narrative_engine, monkeypatch):  # noqa: F811
    from whimsy_web import auth

    b = Campaigns(_user=cur.claims)
    narrative_engine.down = True
    r = run(b.overview())
    assert r["ok"] is False and r["service_down"]
    evs = drain(b.turn("c1", "I wait."))
    assert evs == [{"error": r["error"]}]
    narrative_engine.down = False
    real = auth.ctx_for

    async def no_project(claims):
        ctx = await real(claims)
        ctx.project = ""
        return ctx
    monkeypatch.setattr(auth, "ctx_for", no_project)
    for r in (run(b.open("c1")), run(b.create("w", "p")), run(b.overview())):
        assert r["ok"] is False and r["no_project"], r
    assert drain(b.turn("c1", "x"))[0]["error"].startswith(r["error"][:20])


def test_signed_out_is_refused():
    assert run(Campaigns(_user={}).open("c1"))["signed_out"]
    assert drain(Campaigns(_user={}).turn("c1", "x")) == [{"error": "not signed in"}]


# ---- one campaign ----
def test_open_gives_the_page_its_shapes_with_whimsys_names(harbor, narrative_engine, cur):  # noqa: F811
    b, cid, world, persona, sc, mara, tom = harbor
    narrative_engine.campaigns.facts = [
        {"id": "pier", "title": "The pier", "content": "Old.", "visibility": "public"},
        {"id": "vault", "title": "The vault", "content": "Below.", "visibility": "undiscovered"}]
    from tests.ne_campaigns import member
    narrative_engine.campaigns.store(cur.project)[cid]["state"]["cast"][f"m-{tom.id}"] = member(
        f"m-{tom.id}", "Old Tom", template_id=tom.id)                         # a card with no picture
    o = run(b.open(cid))
    assert o["ok"] and o["campaign"]["persona_id"] == persona.id and "player_id" not in o["campaign"]
    cast = o["state"]["cast"]
    assert cast[persona.id]["persona_id"] == persona.id and "player_id" not in cast[persona.id]
    assert cast[f"m-{mara.id}"]["card_id"] == mara.id and "template_id" not in cast[f"m-{mara.id}"]
    assert o["portraits"] == {f"m-{mara.id}": mara.id}           # only a card with a picture
    assert o["persona"] == {"id": persona.id, "name": "Wren", "has_image": False}
    assert o["known"] == [{"id": "vault", "name": "The vault", "content": "Below."}]   # public facts aren't "found"
    assert [c["revision"] for c in o["checkpoints"]] == [1]
    assert {c["name"] for c in o["library"]} == {"Mara Vell", "Old Tom"}
    me = narrative_engine.store("players", cur.project)[persona.id]
    me["template_id"] = tom.id                                    # in the story as himself already: still listed
    assert {c["name"] for c in run(b.open(cid))["library"]} == {"Mara Vell", "Old Tom"}
    narrative_engine.campaigns.store(cur.project)[cid]["state"]["cast"].pop(f"m-{tom.id}")
    assert {c["name"] for c in run(b.open(cid))["library"]} == {"Mara Vell"}      # who you play is nobody else's card
    me["template_id"] = ""
    assert o["options"] == {"reply_length": "", "guard": True, "story": "off", "story_want": ""}
    assert narrative_engine.calls("GET", f"/campaigns/{cid}/export")[0].url.params.get("secrets") is None
    gone = run(b.open("nope"))
    assert gone["ok"] is False and gone["gone"]


def test_the_scene_buttons_come_back_with_whimsys_targets(harbor, narrative_engine, cur):  # noqa: F811
    b, cid, world, persona, sc, *_ = harbor
    store = narrative_engine.campaigns.store(cur.project)[cid]
    store["scenario"] = {"scene_beats": [{"label": "Ask", "direction": "Ask her.", "target": "core", "fill": False},
                                         {"label": "Me", "direction": "I go.", "target": "player", "fill": True}]}
    beats = run(b.open(cid))["beats"]
    assert [(x["label"], x["target"]) for x in beats] == [("Time skip", "narrator"), ("Ask", "her"), ("Me", "me")]


def test_a_turn_streams_with_its_changes_after_and_the_page_gets_its_events(harbor, narrative_engine):
    b, cid, *_ = harbor
    evs = drain(b.turn(cid, "I knock. (( slow ))", "", "narrate", False))
    sent = body(narrative_engine.calls("POST", f"/campaigns/{cid}/turn")[0])
    assert sent == {"input": "I knock. (( slow ))", "direction": "", "mode": "narrate", "retake": False,
                    "changes_after": True}
    assert [e.get("token") for e in evs if "token" in e] == ["Rain ", "falls."]
    done = next(e for e in evs if e.get("done"))
    upd = next(e for e in evs if e.get("update"))
    assert done["pending"] and upd["changes"] == ["Time: dusk"]
    assert all("card_id" in m and "template_id" not in m for m in done["cast"].values())
    o = run(b.open(cid))
    assert [e["type"] for e in o["events"]] == ["player_action", "narration"] and o["retake_id"] == o["events"][1]["id"]


def test_a_retry_restarts_the_reply_and_an_error_ends_it(harbor, narrative_engine):
    b, cid, *_ = harbor
    narrative_engine.campaigns.turn_script = [("text", {"delta": "Write a"}), ("retry", {"copied": 3}),
                                              ("text", {"delta": "Rain."}), ("error", {"error": "the model stopped"})]
    evs = drain(b.turn(cid, "I wait."))
    assert evs == [{"token": "Write a"}, {"retry": True}, {"token": "Rain."}, {"error": "the model stopped"}]


def test_a_refused_turn_says_why_and_another_take_is_asked_for(harbor, narrative_engine):
    b, cid, *_ = harbor
    assert drain(b.turn(cid, "  ")) == [{"error": "say what you do, or leave a (( note ))"}]
    drain(b.turn(cid, "", "", "", True))
    assert body(narrative_engine.calls("POST", f"/campaigns/{cid}/turn")[-1])["retake"] is True


def test_a_turn_says_who_it_is_to(harbor, narrative_engine):
    b, cid, *_ = harbor
    sent = lambda: body(narrative_engine.calls("POST", f"/campaigns/{cid}/turn")[-1])   # noqa: E731
    cast = run(b.open(cid))["state"]["cast"]
    here = next(m for m in cast.values() if m["presence"] == "present" and m["role"] != "player")
    drain(b.turn(cid, "Well?", "", "", False, here["id"]))
    assert sent()["to"] == here["id"]
    drain(b.turn(cid, "", "", "", True, "all"))
    assert sent()["to"] == "all" and sent()["retake"] is True
    drain(b.turn(cid, "Well?"))
    assert "to" not in sent()
    assert drain(b.turn(cid, "Well?", "", "", False, "gone")) == [{"error": "nobody in this playthrough has that id"}]


def test_write_for_me_streams_and_its_retry_drops_what_came_before(harbor, narrative_engine):
    b, cid, *_ = harbor
    evs = drain(b.draft(cid, "something bold"))
    assert body(narrative_engine.calls("POST", f"/campaigns/{cid}/write")[0]) == {"input": "something bold"}
    assert evs == [{"token": "I wa"}, {"retry": True}, {"token": "I wait."}, {"text": "I wait.", "done": True}]


def test_the_cast_menu_sends_narrative_engines_names_and_gets_whimsys_back(harbor, narrative_engine, cur):  # noqa: F811
    from tests.ne_campaigns import member
    b, cid, world, persona, sc, mara, tom = harbor
    r = run(b.cast_change(cid, f"m-{mara.id}", "link", "", "", tom.id, False, "", None))
    sent = body(narrative_engine.calls("POST", f"/campaigns/{cid}/cast/m-{mara.id}")[0])
    assert sent == {"action": "link", "tier": "", "presence": "", "template_id": tom.id, "create_template": False,
                    "text": "", "revision": None, "into": ""}
    assert r["ok"] and r["card_id"] == tom.id and r["member"]["card_id"] == tom.id and "template_id" not in r["member"]
    run(b.cast_change(cid, f"m-{mara.id}", "promote", "core", "", "", False, "", 3))
    sent = body(narrative_engine.calls("POST", f"/campaigns/{cid}/cast/m-{mara.id}")[1])
    assert (sent["create_template"], sent["tier"], sent["revision"]) == (False, "core", 3)
    stranger = "m-stranger"
    narrative_engine.campaigns.store(cur.project)[cid]["state"]["cast"][stranger] = member(stranger, "Auctioneer",
                                                                                           tier="ephemeral")
    r = run(b.cast_change(cid, stranger, "promote", "side", "", "", True, "", None))
    assert body(narrative_engine.calls("POST", f"/campaigns/{cid}/cast/{stranger}")[0])["create_template"] is True
    assert r["card_id"] and r["card_id"] in narrative_engine.store("templates", cur.project)   # the new card
    assert run(b.cast_change(cid, "nobody", "pin"))["error"] == "that character isn't in this playthrough"


def test_the_drift_warning_is_settled_by_its_own_event(harbor, narrative_engine, cur):  # noqa: F811
    b, cid, *_ = harbor
    r = run(b.drift(cid, "accept"))
    assert r == {"ok": False, "error": "that warning isn't standing any more"}
    assert not narrative_engine.calls("POST", "/drift/x")
    store = narrative_engine.campaigns.store(cur.project)[cid]
    store["events"].append({"id": "su1", "type": "state_update", "turn": "n1",
                            "drift": {"place": "The vault", "time": "Midnight"}})
    r = run(b.drift(cid, "accept"))
    assert r["ok"] and r["location"] == "The vault"
    assert body(narrative_engine.calls("POST", f"/campaigns/{cid}/drift/su1")[0]) == {"action": "accept"}


def test_scene_saves_rollback_and_branch(harbor, narrative_engine):
    b, cid, world, persona, sc, mara, tom = harbor
    r = run(b.scene(cid, "The vault", None, [f"m-{mara.id}"]))
    assert r["ok"] and r["scene"] == 2
    assert body(narrative_engine.calls("POST", f"/campaigns/{cid}/scene")[0]) == {
        "location": "The vault", "date": None, "present": [f"m-{mara.id}"]}
    r = run(b.checkpoint(cid, "Vault"))
    assert r == {"ok": True, "revision": 2}
    assert body(narrative_engine.calls("POST", f"/campaigns/{cid}/checkpoints")[0]) == {"label": "Vault"}
    assert [c["label"] for c in run(b.open(cid))["checkpoints"]] == ["Vault", "Start"]
    assert run(b.rollback(cid, 1)) == {"ok": True, "revision": 1}
    assert body(narrative_engine.calls("POST", f"/campaigns/{cid}/rollback")[0]) == {"revision": 1}
    r = run(b.branch(cid, 1, "What if"))
    assert r["ok"] and r["id"] != cid
    assert body(narrative_engine.calls("POST", f"/campaigns/{cid}/branch")[0]) == {"revision": 1, "name": "What if"}
    assert {c["name"] for c in run(b.overview())["campaigns"]} >= {"What if"}


def test_the_debug_view_joins_the_preview_and_the_last_turn(harbor, narrative_engine):
    b, cid, *_ = harbor
    d = run(b.debug(cid, ""))
    assert body(narrative_engine.calls("POST", f"/campaigns/{cid}/preview")[0]) == {"input": "(the next action)"}
    assert d["ok"] and d["system"] == "RULES" and d["layers"] == {"rules": 12} and d["budget"] == {"total": 8192}
    assert d["summary"] == {"text": "So far.", "through": 4,
                            "history": [{"text": "Before.", "through": 2, "source": "fold", "at": "t"}]}
    assert d["last"] == {"text": "Rain.", "raw": "[Narrator] Rain.", "tidied": True, "accepted": ["Place: Pier"],
                         "rejected": [{"why": "no"}], "proposal": {"place": "Pier"}, "proposal_raw": "{}"}


def test_an_earlier_summary_is_restored_by_its_index(harbor, narrative_engine):
    b, cid, *_ = harbor
    r = run(b.restore_summary(cid, 2))
    assert r["ok"] and r["through"] == 2
    assert narrative_engine.calls("POST", f"/campaigns/{cid}/summaries/2/restore")


def test_options_go_to_narrative_engine_but_suggestions_stay_in_the_browser(harbor, narrative_engine):
    b, cid, *_ = harbor
    r = run(b.set_options(cid, "short", None, False))
    assert body(narrative_engine.calls("PATCH", f"/campaigns/{cid}/options")[0]) == {"reply_length": "short",
                                                                                      "guard": False}
    assert r == {"ok": True, "options": {"reply_length": "short", "guard": False, "story": "off", "story_want": ""}}
    r = run(b.set_options(cid, None, True, None))
    assert len(narrative_engine.calls("PATCH", f"/campaigns/{cid}/options")) == 1         # nothing sent
    assert r == {"ok": True, "options": {"reply_length": "short", "guard": False, "story": "off", "story_want": "", "suggest_actions": True}}


def test_suggestions_and_the_cast_export(harbor, narrative_engine):
    b, cid, *_ = harbor
    assert run(b.suggest(cid)) == {"ok": True, "actions": ["I wait.", "I run."]}
    assert body(narrative_engine.calls("POST", f"/campaigns/{cid}/assist")[0]) == {"kind": "suggest"}
    r = run(b.export_campaign(cid, True))
    assert r["ok"] and r["name"] == "Lantern Harbor" and r["file"]["format"] == "whimsy_cast"
    assert narrative_engine.calls("GET", f"/campaigns/{cid}/export")[-1].url.params["secrets"] == "true"


# ---- the rail ----
def test_the_rail_picks_up_campaigns_being_played_from_narrative_engine(harbor, narrative_engine, cur):  # noqa: F811
    import sys
    sys.path.insert(0, "appcode")
    from bff import shell
    from models.schema import CharacterCard

    from tests.ne_campaigns import member
    b, cid, world, persona, sc, mara, tom = harbor
    drain(b.turn(cid, "I knock."))
    state = narrative_engine.campaigns.store(cur.project)[cid]["state"]
    first = {f"m-{tom.id}": member(f"m-{tom.id}", "Old Tom", template_id=tom.id)}   # in the scene, no picture
    state["cast"] = {**first, **state["cast"]}
    by_card = {mara.id: CharacterCard(id=mara.id, name="Mara Vell", image=PNG),
               tom.id: CharacterCard(id=tom.id, name="Old Tom")}
    got, records = run(shell._recent_campaigns(cur, by_card, {persona.id: persona}))
    assert len(records) == 1 and [c["id"] for c in got] == [cid]
    assert (got[0]["persona"], got[0]["scenario_id"]) == (persona.name, sc.id)
    assert (got[0]["preview"], got[0]["place"], got[0]["card_id"]) == ("Rain falls.", "The pier", mara.id)
    narrative_engine.campaigns.store(cur.project)[cid]["campaign"]["status"] = "finished"
    got, records = run(shell._recent_campaigns(cur, by_card, {persona.id: persona}))
    assert got == [] and len(records) == 1                                                  # finished: not here
    narrative_engine.down = True
    assert run(shell._recent_campaigns(cur, by_card, {})) == ([], None)                     # not the same as none
    narrative_engine.down = False
    s = run(shell.Shell(_user=cur.claims).shell())
    assert s["ok"] and s["campaign_count"] == 1 and s["campaigns_error"] == "" and s["played"] == [sc.id]
    assert [w["where"] for w in s["worlds"]] == [world.name]


# ---- the names still agree ----


# ---- keep-alive (review of the branch) ----
def test_a_silent_stream_is_kept_open_with_pings_and_its_end_and_failure_come_through(monkeypatch):
    async def slow():
        await asyncio.sleep(0.12)
        yield {"token": "Fog."}
        await asyncio.sleep(0.12)
        yield {"done": True}

    evs = drain(campaign_view.pinged(slow(), 0.05))
    assert evs[0] == {"ping": True} and {"token": "Fog."} in evs and evs[-1] == {"done": True}
    assert evs.count({"ping": True}) >= 2

    async def broken():
        yield {"token": "a"}
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        drain(campaign_view.pinged(broken(), 0.05))


def test_a_turn_and_write_for_me_ping_while_narrative_engine_is_silent(harbor, monkeypatch):
    from services.ne_client import NE

    b, cid, *_ = harbor

    def quiet(*a, **k):
        async def go():
            await asyncio.sleep(0.15)                  # a long prompt before the first token
            yield "text", {"delta": "Fog."}
            yield "done", {"text": "Fog.", "segments": [], "cast": {}}
        return go()
    monkeypatch.setattr(campaign_view, "PING_S", 0.05)
    monkeypatch.setattr(NE, "play_turn", quiet)
    monkeypatch.setattr(NE, "write_for_me", quiet)
    for evs in (drain(b.turn(cid, "I wait.")), drain(b.draft(cid, ""))):
        assert evs[0] == {"ping": True} and {"token": "Fog."} in evs
