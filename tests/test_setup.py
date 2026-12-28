"""The guided setup (CLEAR_START_PLAN.md S-8): its words, what holds a step back, and what it reads from the draft. The
page itself (ui/setup.py) needs a browser.

    .venv/bin/python -m pytest -q tests/test_setup.py
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "appcode"))

import main  # noqa: E402
from bff.shell import Shell  # noqa: E402
from models.schema import InterviewEdit, InterviewStart  # noqa: E402
from services import creator, creator_story  # noqa: E402
from services.creator_kinds import _named  # noqa: E402
from ui import play_rows, setup_text as t  # noqa: E402


def run(coro):
    return asyncio.run(coro)


def draft(cur, **values):
    iv = run(main.start_interview(InterviewStart(kind="story"), cur=cur))
    for k, v in values.items():
        iv = run(main.edit_interview_aspect(iv["id"], k, InterviewEdit(value=v), cur=cur))
    return iv


WORLD = dict(world_name="Amber", world_about="One true city.")
ERA = dict(era_name="Where the books start", era_about="Eric holds Amber.")
CAST = ["Corwin - a prince - has lost his memory", "Flora - his sister"]


def test_every_step_has_its_words_and_its_fields():
    k = creator_story.STORY
    assert t.KEYS == k.steps == list(t.FIELDS)
    for s in t.STEPS:
        assert all(s[x] for x in ("tab", "question", "about", "own", "known")), s["key"]
        assert list(t.FIELDS[s["key"]]) and set(t.FIELDS[s["key"]]) == {a.key for a in k.aspects if a.step == s["key"]}
    text = (ROOT / "appcode/ui/setup.py").read_text(encoding="utf-8")
    for s in t.STEPS:
        assert f"def _{s['key']}(self)" in text
    for a in k.aspects:                             # a box takes as much as the draft keeps
        if a.shape == "text" and f'_text("{a.key}"' in text and a.max_chars not in (120, 40):
            assert f", {a.max_chars}" in text[text.index(f'_text("{a.key}"'):][:260], a.key


def test_next_waits_for_what_a_step_needs(cur):
    iv = draft(cur)
    assert t.missing(iv, "world") == ["world_name", "world_about"] and t.missing(iv, "cast") == []
    assert t.needed(iv, "world_name") == "Give the world a name."
    assert all(t.needed(iv, k) != "This is needed." for k in iv["missing"])
    assert [k for k in t.KEYS if t.reachable(iv, k)] == ["world"]
    iv = draft(cur, **WORLD)
    assert t.missing(iv, "world") == [] and [k for k in t.KEYS if t.reachable(iv, k)] == ["world", "era"]
    iv = draft(cur, **WORLD, **ERA, cast=CAST, you_kind="cast")
    assert t.missing(iv, "you") == ["you_name"] and t.needed(iv, "you_name") == "Choose who you play."
    iv = draft(cur, **WORLD, **ERA, you_kind="mine")
    assert t.missing(iv, "you") == ["you_id"]


def test_a_reload_comes_back_to_the_step(cur):
    iv = draft(cur, **WORLD)
    assert t.arrive(iv, "era") == "era" and t.arrive(iv, "world") == "world"
    assert t.arrive(iv, "beginning") == "era" and t.arrive(iv, "") == "era"         # not past what is missing
    iv = draft(cur, **WORLD, **ERA, you_name="Wren", opening="Fog.")
    assert t.arrive(iv, "") == "beginning"
    assert (t.beside("world", -1), t.beside("world", 1), t.beside("beginning", 1)) == ("", "era", "")


def test_explained_until_there_is_a_campaign():
    assert t.explained({}) and t.explained({"worlds": [{"scenarios": []}], "characters": [{"id": "a"}]})
    assert not t.explained({"campaign_count": 1}) and not t.explained({"worlds": [{"scenarios": [{"id": "s"}]}]})


def test_who_wrote_it(cur):
    iid = draft(cur, **WORLD)["id"]
    iv = creator.load(cur.creators, iid)
    creator.use(iv, "world", {"world_rules": ["One."]})
    view = main._interview_view(iv)
    assert (t.tag(view, "world_name"), t.tag(view, "world_rules"), t.tag(view, "era_name")) == ("", "AI", "")
    creator.edit(iv, "known_work", "yes")
    assert t.tag(main._interview_view(iv), "world_rules") == "AI, not checked"


@pytest.mark.parametrize("line", [*CAST, "Mara Vell: the lamplighter", "Jory", "Tom – ferryman – gruff"])
def test_a_cast_line_keeps_everything_and_reads_as_the_server_reads_it(line):
    name, about = t.person(line)
    assert name == _named(line)[0]
    again = t.line(name, about)
    assert _named(again) == _named(line) and t.person(again) == (name, about)


def test_a_typed_name_cant_split_the_line():
    assert t.person(t.line("Ann - the elder: of two", "a witch")) == ("Ann the elder of two", "a witch")
    assert t.line("  ", "nobody") == "" and t.line("Jean-Luc", "") == "Jean-Luc"


def test_your_story_so_far(cur):
    assert [v for _, v in t.so_far(draft(cur))] == [""] * 5
    iv = draft(cur, **WORLD, **ERA, cast=CAST, you_kind="cast")
    iv = run(main.edit_interview_aspect(iv["id"], "you_name", InterviewEdit(value="Corwin"), cur=cur))
    assert t.so_far(iv) == [("World", "Amber"), ("Era", "Where the books start"), ("Cast", "Flora"),
                            ("You", "Corwin, from the cast"), ("Beginning", "")]
    assert t.others(iv) == ["Flora"]
    iv = draft(cur, you_name="Wren", you_role="a cartographer", opening="word " * 60)
    assert dict(t.so_far(iv))["You"] == "Wren, a cartographer" and len(dict(t.so_far(iv))["Beginning"]) < 145


def test_play_lists_what_is_being_set_up(cur, narrative_engine):
    draft(cur)
    iid = draft(cur, **WORLD, **ERA)["id"]
    shell = run(Shell(_user=cur.claims).shell())
    rows = play_rows.drafts(shell)
    assert [(r["name"], r["line"]) for r in rows] == [("Amber", "Where the books start. Not finished yet."),
                                                      ("New story", "Not finished yet.")]
    assert rows[0]["href"] == f"#/new-story/{iid}" and play_rows.home(shell) == "first"


def test_stop_keeps_what_was_typed_and_nothing_the_ai_was_writing(cur, monkeypatch):
    iid = draft(cur, world_name="Amber")["id"]
    gate = {}

    async def slow(prompt, params):
        gate["asked"].set()
        await asyncio.sleep(30)
    monkeypatch.setattr(main.kobold, "generate_answer", slow)

    async def go(step):
        gate["asked"] = asyncio.Event()
        task = asyncio.ensure_future(step())
        await asyncio.wait_for(gate["asked"].wait(), 5)
        await main.edit_interview_aspect(iid, "world_rules", InterviewEdit(value=["Typed."]), cur=cur)
        assert (await main.stop_step(iid, cur=cur)) == {"ok": True}
        return await asyncio.wait_for(task, 5)

    async def fill():
        return [c async for c in (await main.fill_step(iid, "world", cur=cur)).body_iterator]
    assert '"error": "stopped"' in "".join(c if isinstance(c, str) else c.decode() for c in run(go(fill))).replace('":"', '": "')
    with pytest.raises(HTTPException) as e:
        run(go(lambda: main.suggest_for_step(iid, "world", cur=cur)))
    assert e.value.detail == "stopped"
    iv = creator.load(cur.creators, iid)
    assert iv.working == "" and iv.aspects["world_about"].status == "open" and iv.aspects["world_rules"].value == ["Typed."]
    assert run(main.stop_step(iid, cur=cur)) == {"ok": False}
