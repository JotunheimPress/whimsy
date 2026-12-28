"""A story set up step by step (CLEAR_START_PLAN.md S-6): the draft, and the AI's help with one step at a time, on a
stand-in model.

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
def cur(tmp_path):
    from types import SimpleNamespace
    return SimpleNamespace(user=SimpleNamespace(id="u1"), creators=tmp_path / "creators", project="p1")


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
