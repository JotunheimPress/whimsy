"""A story set up step by step (CLEAR_START_PLAN.md S-6, S-7): the draft, the AI's help with one step at a time on a
stand-in model, and Start playing, which makes all of it once.

    .venv/bin/python -m pytest -q tests/test_creator_story.py
"""
from __future__ import annotations

import asyncio
import base64
import json

import pytest
from fastapi import HTTPException

import main
from models.schema import InterviewEdit, InterviewIdea, InterviewSourceUpload, InterviewStart
from services import creator, creator_story


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def model(monkeypatch):
    """Answers with `say` (an object, raw text, or an exception), records the prompts, and runs `during` meanwhile."""
    state = {"say": {}, "prompts": [], "during": None}

    async def answer(prompt, params):
        state["prompts"].append(prompt)
        if state["during"]:
            await state["during"]()
        if isinstance(state["say"], Exception):
            raise state["say"]
        return state["say"] if isinstance(state["say"], str) else json.dumps(state["say"])
    monkeypatch.setattr(main.kobold, "generate_answer", answer)
    return state


async def _drain(resp):
    events = []
    async for chunk in resp.body_iterator:
        for line in (chunk if isinstance(chunk, str) else chunk.decode()).splitlines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    return events


def last(make):
    async def go():
        return (await _drain(await make))[-1]
    return run(go())


def new(cur, **values):
    iid = run(main.start_interview(InterviewStart(kind="story"), cur=cur))["id"]
    for k, v in values.items():
        type_in(cur, iid, k, v)
    return iid


def type_in(cur, iid, key, value):
    return run(main.edit_interview_aspect(iid, key, InterviewEdit(value=value), cur=cur))


def state(cur, iid, key):
    st = creator.load(cur.creators, iid).aspects[key]
    return st.status, st.value


AMBER = dict(world_name="Amber", world_about="One true city and its shadows.", known_work="yes", era_name="Where the books start",
             era_about="Eric holds Amber.", cast=["Corwin - a prince - has lost his memory", "Flora - his sister - guarded"])


def test_the_steps_and_what_they_need():
    k = creator_story.STORY
    assert k.steps == ["world", "era", "cast", "you", "beginning"]
    assert [a.key for a in k.aspects if a.required] == ["world_name", "world_about", "era_name", "era_about", "opening"]


def test_ideas_save_nothing_until_one_is_picked(cur, model):
    iid = new(cur)
    before = creator.load(cur.creators, iid).model_dump()
    model["say"] = {"ideas": [{"label": f"Idea {n}", "set": {"world_name": f"World {n}", "world_about": "Foggy.", "opening": "no"}}
                              for n in range(4)]}
    ideas = run(main.suggest_for_step(iid, "world", cur=cur))["ideas"]
    assert [i["label"] for i in ideas] == ["Idea 0", "Idea 1", "Idea 2"]
    assert ideas[0]["set"] == {"world_name": "World 0", "world_about": "Foggy."}      # nothing of another step
    assert creator.load(cur.creators, iid).model_dump() == before

    type_in(cur, iid, "world_name", "Mine")
    run(main.use_idea(iid, "world", InterviewIdea(values=ideas[1]["set"]), cur=cur))
    assert state(cur, iid, "world_name") == ("yours", "Mine")
    assert state(cur, iid, "world_about") == ("ai", "Foggy.")
    run(main.use_idea(iid, "world", InterviewIdea(values={"world_about": "Sunny."}), cur=cur))    # another idea instead
    assert state(cur, iid, "world_about") == ("ai", "Sunny.")


def test_a_fill_never_touches_a_typed_field(cur, model):
    iid = new(cur, world_name="Lantern Harbor")
    model["say"] = {"set": {"world_name": "Other", "The world's name": "Other", "world_about": "Fog.", "era_name": "Autumn"}}
    out = last(main.fill_step(iid, "world", cur=cur))
    assert out["done"] and out["interview"]["working"] == ""
    assert state(cur, iid, "world_name") == ("yours", "Lantern Harbor")
    assert state(cur, iid, "world_about") == ("ai", "Fog.")
    assert state(cur, iid, "era_name") == ("open", None)
    assert '"world_name"' not in model["prompts"][-1] and "Lantern Harbor" in model["prompts"][-1]


@pytest.mark.parametrize("fails", [False, True])
def test_what_is_typed_while_the_ai_works_stays(cur, model, fails):
    iid = new(cur)

    async def typing():
        await main.edit_interview_aspect(iid, "world_name", InterviewEdit(value="Typed"), cur=cur)
    model["during"] = typing
    model["say"] = "no idea" if fails else {"set": {"world_name": "The AI's", "world_about": "Fog."}}
    last(main.fill_step(iid, "world", cur=cur))
    assert state(cur, iid, "world_name") == ("yours", "Typed")
    assert state(cur, iid, "world_about") == (("open", None) if fails else ("ai", "Fog."))
    assert creator.load(cur.creators, iid).working == ""


@pytest.mark.parametrize("say, told", [("Sure! Here you go", creator.UNREADABLE), ({"set": {"nonsense": 1}}, creator.UNREADABLE),
                                       (RuntimeError("down"), creator.NO_MODEL)])
def test_an_answer_that_cant_be_used_leaves_the_fields_open(cur, model, say, told):
    iid = new(cur)
    model["say"] = say
    assert last(main.fill_step(iid, "world", cur=cur)) == {"error": told}
    with pytest.raises(HTTPException) as e:
        run(main.suggest_for_step(iid, "world", cur=cur))
    assert e.value.detail == told
    assert state(cur, iid, "world_name") == ("open", None)


@pytest.mark.parametrize("person", [
    {"Name": "Eric", "role": "king", "what they're like": ["ruthless", "proud"]},
    '{"Name": "Eric", "role": "king", "what they\'re like": ["ruthless", "proud"]}', "Eric - king - ruthless, proud"])
def test_the_cast_as_objects_is_still_lines(cur, model, person):
    iid = new(cur, **{k: v for k, v in AMBER.items() if k != "cast"})
    model["say"] = {"set": {"cast": [person, {"name": "Flora"}]}}
    last(main.fill_step(iid, "cast", cur=cur))
    assert state(cur, iid, "cast") == ("ai", ["Eric - king - ruthless, proud", "Flora"])
    assert [p["name"] for p in creator_story.people(creator.load(cur.creators, iid))] == ["Eric", "Flora"]


def test_who_is_there_is_found_by_name_whatever_else_the_line_says():
    iv = creator.start("story")
    for k, v in {"cast": ["Eric - king - ruthless", "Flora - princess - vain"], "you_name": "Sera Vale",
                 "present": ["Eric - king - ruthless", "Flora (his sister)", "Sera Vale (you)", "Dworkin (mad)"]}.items():
        creator.edit(iv, k, v)
    ids = {p["name"]: p["id"] for p in creator_story.people(iv)}
    assert creator_story._present(iv) == ([ids["Eric"], ids["Flora"]], ["Dworkin"])


def test_an_invented_world_is_asked_to_be_new():
    iv = creator.start("story")
    assert "Make up a new world" in creator_story._rules(iv, "world")
    creator.edit(iv, "known_work", "yes")
    assert "Make up a new world" not in creator_story._rules(iv, "world")
    named = creator.start("story")
    creator.edit(named, "world_name", "Amber")
    assert "Make up a new world" not in creator_story._rules(named, "world")


def test_no_prompt_holds_a_later_step(cur, model):
    iid = new(cur, **AMBER, you_name="Wren", opening="LATER-OPENING", start_place="LATER-PLACE")
    iv = creator.load(cur.creators, iid)
    k = creator_story.STORY
    for n, step in enumerate(k.steps):
        rest = [a for a in k.aspects if a.step in k.steps[n + 1:]]
        prompt = creator.step_prompt(iv, k, step, creator.step_writable(iv, k, step), "Write:", "{}")
        assert not [a.key for a in rest if f'"{a.key}"' in prompt], step
        assert not [a.key for a in rest if a.told and f"{a.label}: " in prompt], step
        if step != "beginning":
            assert "LATER" not in prompt
        assert ("Eric holds Amber" in prompt) == (n >= 1)
        assert "known work" in prompt


def test_one_of_the_cast_knows_only_what_they_know_then(cur, model):
    iid = new(cur, **AMBER, you_kind="cast")
    model["say"] = {"set": {"you_about": "He woke in a hospital.", "you_name": "Eric", "you_role": "king"}}
    assert last(main.fill_step(iid, "you", cur=cur)) == {"error": creator.FULL}         # who, is the player's to choose
    type_in(cur, iid, "you_name", "Corwin")
    assert last(main.fill_step(iid, "you", cur=cur))["done"]
    assert "Say nothing that happens later" in model["prompts"][-1] and "The player plays Corwin" in model["prompts"][-1]
    assert state(cur, iid, "you_name") == ("yours", "Corwin")
    assert state(cur, iid, "you_about") == ("ai", "He woke in a hospital.")
    assert state(cur, iid, "you_role") == ("open", None)


def test_another_choice_of_who_to_play_keeps_what_was_written(cur):
    iid = new(cur, **AMBER, you_name="Wren Hale", you_about="A cartographer.")
    type_in(cur, iid, "you_kind", "cast")
    assert state(cur, iid, "you_name") == ("open", None) and state(cur, iid, "you_about") == ("open", None)
    type_in(cur, iid, "you_name", "Corwin")
    type_in(cur, iid, "you_about", "No memory.")
    type_in(cur, iid, "you_name", "Flora")
    assert state(cur, iid, "you_about") == ("open", None)
    type_in(cur, iid, "you_name", "Corwin")
    assert state(cur, iid, "you_about") == ("yours", "No memory.")
    type_in(cur, iid, "you_kind", "new")
    assert state(cur, iid, "you_name") == ("yours", "Wren Hale") and state(cur, iid, "you_about") == ("yours", "A cartographer.")


def test_a_box_left_as_it_was_stays_the_ais(cur, model):
    iid = new(cur)
    model["say"] = {"set": {"world_name": "Amber"}}
    last(main.fill_step(iid, "world", cur=cur))
    type_in(cur, iid, "world_name", "Amber")
    assert state(cur, iid, "world_name")[0] == "ai"
    type_in(cur, iid, "world_name", "Amber and Chaos")
    assert state(cur, iid, "world_name")[0] == "yours"


def test_a_document_fills_only_the_step_it_was_added_on(cur, monkeypatch):
    iid = new(cur)
    prompts = []

    async def answer(prompt, params):
        prompts.append(prompt)
        if "gave you a source document" in prompt:
            await main.edit_interview_aspect(iid, "world_about", InterviewEdit(value="Typed"), cur=cur)
            return json.dumps({"world_name": ["Lantern Harbor"], "world_about": ["foggy"], "era_name": ["Late autumn"]})
        return json.dumps({"set": {"world_name": "Lantern Harbor", "world_about": "Foggy.", "era_name": "Late autumn"}})
    monkeypatch.setattr(main.kobold, "generate_answer", answer)
    up = InterviewSourceUpload(name="notes.txt", data_b64=base64.b64encode(b"Lantern Harbor is foggy.").decode(), step="world")
    out = last(main.add_interview_source(iid, up, cur=cur))
    assert out["interview"]["turns"][-1]["text"].startswith("I read notes.txt.")
    assert state(cur, iid, "world_name") == ("source", "Lantern Harbor")
    assert state(cur, iid, "world_about") == ("yours", "Typed")
    assert state(cur, iid, "era_name") == ("open", None)
    iv = creator.load(cur.creators, iid)
    assert iv.sources[0].notes["era_name"] == ["Late autumn"]                       # kept for when that step comes
    era = creator.step_prompt(iv, creator_story.STORY, "era", creator.step_open(iv, creator_story.STORY, "era"), "Write:", "{}")
    assert "The user's documents say: Late autumn" in era
    assert "you_kind" not in prompts[0] and "you_id" not in prompts[0]


def test_a_story_has_its_own_page_not_create_with_ai(cur):
    new(cur)
    assert "story" not in [k["name"] for k in run(main.creator_kinds(cur=cur))]
    assert [i["steps"] for i in run(main.list_interviews(cur=cur))] == [True]


# --- Start playing (S-7) ----------------------------------------------------------------------------------------
STORY = dict(AMBER, world_rules=["Only the family walks in shadow."], you_name="Wren Hale", you_pronouns="she/her",
             you_role="cartographer", you_about="Come to map the shadows.", campaign_name="Greenwood", start_place="A hospital",
             opening="You wake in a white room.", present=["Flora", "Eric"], want="Find out who you are.")
CORWIN = dict(STORY, you_kind="cast")


def corwin(cur, **more):
    iid = new(cur, **{k: v for k, v in CORWIN.items() if not k.startswith("you_") or k == "you_kind"})
    for k, v in {"you_name": "Corwin", "you_about": "He woke here.", "you_pronouns": "he/him", **more}.items():
        type_in(cur, iid, k, v)
    return iid


def start(cur, iid):
    return run(main.import_interview(iid, cur=cur))


def kinds(ne, cur):
    """How many there are of each: Worlds, eras, cast, personas, campaigns, stories."""
    w = list(ne.store("worlds", cur.project).values())
    return (sum(x.get("kind") == "setting" for x in w), sum(x.get("kind") != "setting" for x in w),
            *(len(ne.store(k, cur.project)) for k in ("templates", "players", "scenarios")), len(ne.campaigns.store(cur.project)))


def test_start_playing_makes_it_all_and_a_second_press_nothing(cur, narrative_engine):
    iid = new(cur, **STORY)
    out = start(cur, iid)
    assert out["status"] == "imported" and out["missing"] == []
    assert out["notes"] == ["Eric isn't in the cast, so they are left out of the first scene."]
    assert kinds(narrative_engine, cur) == (1, 1, 2, 1, 1, 1)
    worlds = narrative_engine.store("worlds", cur.project).values()
    world, era = next(w for w in worlds if w.get("kind") == "setting"), next(w for w in worlds if w.get("kind") != "setting")
    assert (world["name"], world["rules"]) == ("Amber", "Only the family walks in shadow.")
    assert (era["name"], era["builds_on"]) == ("Where the books start", world["id"])
    wren, = narrative_engine.store("players", cur.project).values()
    assert (wren["name"], wren["pronouns"], wren["title"], wren["background"]) == (
        "Wren Hale", "she/her", "cartographer", "Come to map the shadows.")
    story = narrative_engine.campaigns.store(cur.project)[out["imported"]["campaign_id"]]["campaign"]
    assert (story["name"], story["player_id"], story["world_id"]) == ("Greenwood", wren["id"], era["id"])
    assert out["imported"]["open"] == f"#/campaign/{out['imported']['campaign_id']}"
    assert narrative_engine.chat_settings[cur.project]["default_player_id"] == wren["id"]
    assert start(cur, iid)["imported"] == out["imported"] and kinds(narrative_engine, cur) == (1, 1, 2, 1, 1, 1)


def test_the_pack_says_what_the_draft_says(cur):
    files = creator_story._files(creator.load(cur.creators, corwin(cur, present=["Corwin", "Flora"])))
    sc = files["scenarios/beginning.json"]
    assert sc["cast"] == ["flora"] == sc["initial_state"]["active_npc_ids"]                 # not who is played
    assert (sc["premise"], sc["start_location"]) == ("Find out who you are.", "A hospital")
    assert sc["opening"] == [{"kind": "narrator", "text": "You wake in a white room."}]
    assert files["world.json"]["cast"] == ["corwin", "flora"]
    assert files["characters/flora.json"] == {"id": "flora", "name": "Flora", "role": "his sister",
                                              "description": "Role: his sister.\n\nguarded"}


def test_playing_one_of_the_cast(cur, narrative_engine):
    assert start(cur, corwin(cur))["status"] == "imported"
    assert kinds(narrative_engine, cur) == (1, 1, 2, 1, 1, 1)
    p, = narrative_engine.store("players", cur.project).values()
    card = narrative_engine.store("templates", cur.project)[p["template_id"]]
    assert card["name"] == "Corwin" and (p["name"], p["pronouns"], p["background"]) == ("Corwin", "he/him", "He woke here.")


def test_playing_a_persona_they_have(cur, narrative_engine):
    from models.schema import Persona
    from tests.ne_helpers import put
    put(cur, Persona(id="mine", name="Kit"))
    iid = new(cur, **STORY)
    for k, v in (("you_kind", "mine"), ("you_id", "gone"), ("you_name", "Kit")):
        type_in(cur, iid, k, v)
    with pytest.raises(HTTPException) as e:
        start(cur, iid)
    assert e.value.detail == "That persona isn't there any more. Choose again who you play."
    type_in(cur, iid, "you_id", "mine")
    out = start(cur, iid)
    assert kinds(narrative_engine, cur) == (1, 1, 2, 1, 1, 1)
    assert narrative_engine.campaigns.store(cur.project)[out["imported"]["campaign_id"]]["campaign"]["player_id"] == "mine"


def test_nothing_is_made_while_something_is_missing(cur, narrative_engine, model):
    iid = corwin(cur, you_name="Benedict", opening="")
    view = run(main.get_interview(iid, cur=cur))
    assert view["missing"] == ["you_name", "opening"]
    with pytest.raises(HTTPException) as e:
        start(cur, iid)
    assert e.value.detail == "Still needed: your character's name, the opening."
    assert kinds(narrative_engine, cur) == (0, 0, 0, 0, 0, 0) and not model["prompts"]
    assert run(main.get_interview(iid, cur=cur))["status"] == "asking"
    twice = new(cur, **dict(STORY, you_name="flora"))
    assert "also in the cast" in run(main.get_interview(twice, cur=cur))["notes"][1]


def writes(cur, ne, who):
    """The calls that change something in a start that works, in order."""
    before = len(ne.requests)
    start(cur, who(cur))
    return [(r.method, r.url.path) for r in ne.requests[before:] if r.method != "GET"]


@pytest.mark.parametrize("who", [lambda cur: new(cur, **STORY), corwin], ids=["new", "cast"])
@pytest.mark.parametrize("arrives", [False, True], ids=["refused", "answer-lost"])
@pytest.mark.parametrize("nth", range(5))
def test_a_failure_anywhere_then_another_try_leaves_one_of_each(cur, narrative_engine, who, arrives, nth):
    import httpx
    ne, seen = narrative_engine, {"n": -1}

    def fail(req):
        if req.method == "GET":
            return None
        seen["n"] += 1
        if seen["n"] != nth:
            return None
        if arrives:                                          # it was done, and the answer never came back
            ne.answer = None
            ne._handle(req)
            ne.answer = fail
        return httpx.Response(503, json={"detail": "busy"})
    iid = who(cur)
    ne.answer = fail
    with pytest.raises(HTTPException) as e:
        start(cur, iid)
    assert e.value.detail
    assert run(main.get_interview(iid, cur=cur))["status"] == "asking"           # still theirs to change
    type_in(cur, iid, "world_about", "One true city.")                           # and changed before the next try
    type_in(cur, iid, "you_about", "Someone else's words.")
    ne.answer = None
    assert start(cur, iid)["status"] == "imported"
    assert kinds(ne, cur) == (1, 1, 2, 1, 1, 1)
    eras = [w for w in ne.store("worlds", cur.project).values() if w.get("kind") != "setting"]
    world = next(w for w in ne.store("worlds", cur.project).values() if w.get("kind") == "setting")
    assert eras[0]["builds_on"] == world["id"]
    if nth < 4:                                              # the story hadn't started, so the changes are in it
        assert world["description"] == "One true city."
        assert [p["background"] for p in ne.store("players", cur.project).values()] == ["Someone else's words."]


def test_the_failures_above_are_every_call_that_changes_something(cur, narrative_engine):
    got = [(m, p.split("/", 5)[-1]) for m, p in writes(cur, narrative_engine, lambda c: new(c, **STORY))]
    assert [m for m, _ in got] == ["POST", "POST", "PUT", "POST", "POST", "PATCH"], got        # the last only marks the persona in use


def test_after_a_failure_someone_else_can_be_played(cur, narrative_engine, monkeypatch):
    from services import adopt

    async def old_engine(*_a, **_k):
        raise adopt.CantPlay(adopt.TOO_OLD)
    iid = corwin(cur)
    monkeypatch.setattr(adopt, "adopt", old_engine)
    with pytest.raises(HTTPException) as e:
        start(cur, iid)
    assert e.value.detail == adopt.TOO_OLD
    type_in(cur, iid, "you_kind", "new")
    type_in(cur, iid, "you_name", "Wren Hale")
    assert start(cur, iid)["status"] == "imported"
    assert kinds(narrative_engine, cur) == (1, 1, 2, 1, 1, 1)
    assert [p["name"] for p in narrative_engine.store("players", cur.project).values()] == ["Wren Hale"]
