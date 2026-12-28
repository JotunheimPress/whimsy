"""Moving a playthrough to another world (WORLD_ERAS_PLAN.md S-5).

    .venv/bin/python -m pytest -q tests/test_move.py
"""
from __future__ import annotations

import asyncio
import copy
import sys
from pathlib import Path

import pytest

from tests.ne_helpers import ne_world

from appcode.bff.campaigns import Campaigns

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "appcode"))
from ui.move import places, report_html  # noqa: E402


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def played(cur, narrative_engine):
    world, persona, sc, *_ = ne_world(cur)
    camps = Campaigns(_user=cur.claims)
    cid = run(camps.create(world.id, persona.id, sc.id))["id"]
    there = run(camps.save_world("", {"name": "The Coast, later", "starts": "1950-01-01"}))["world"]["id"]
    same = run(camps.save_world("", {"name": "A copy", "cast": world.cast, "lore": [e.model_dump() for e in world.lore]}))["world"]["id"]
    return camps, cid, there, same, narrative_engine.campaigns.store(cur.project)[cid]


def test_a_dry_run_says_what_is_missing_and_writes_nothing(played):
    camps, cid, there, _, c = played
    before = copy.deepcopy(c)
    r = run(camps.move(cid, there))                                    # looking is the default
    assert r["ok"] and r["moved"] is False and r["on"] == "1950-01-01"
    assert "The debt" in r["lore_missing"] and "Mara Vell" in r["cast_missing"]
    assert c == before


def test_nothing_missing(played):
    camps, cid, _, same, _ = played
    r = run(camps.move(cid, same))
    assert (r["lore_missing"], r["cast_missing"]) == ([], [])
    assert "Everyone in your story" in report_html(r)


def test_moving_needs_the_answer_that_was_shown(played):
    camps, cid, there, _, c = played
    seen = run(camps.move(cid, there))
    assert "aren't there" in run(camps.move(cid, there, dry_run=False))["error"]                    # not forced
    assert run(camps.move(cid, there, "", "", False, True, seen["revision"] - 1))["ok"] is False    # a turn came since
    assert c["campaign"]["world_id"] != there
    assert run(camps.move(cid, there, "", "", False, True, seen["revision"]))["moved"] is True
    assert c["campaign"]["world_id"] == there


def test_a_refusal_is_said(played):
    camps, cid, *_ = played
    r = run(camps.move(cid, "nope"))
    assert r["ok"] is False and "world not found" in report_html(r)


def test_the_words():
    h = report_html({"ok": True, "on": "1950-01-01", "cast_missing": ["<Tom>"], "lore_missing": ["The debt", "Fog"]}, "1912-04-14")
    assert "It will be <b>Sunday 1 January 1950</b>" in h and "One person isn't" in h and "&lt;Tom&gt;" in h
    assert "2 things someone here knows aren't" in h
    assert h.index("may give secrets away") < h.index("The debt")      # names are behind a click
    assert "It stays" in report_html({"ok": True, "on": "1950-01-01"}, "1950-01-01")
    assert "It will be" not in report_html({"ok": True, "on": ""})     # a world without dates


def test_where_it_is_already_isnt_offered():
    data = {"worlds": [{"id": "a"}, {"id": "b"}], "scenarios": [{"id": "s", "world_id": "a"}, {"id": "t", "world_id": "a"}]}
    ids = lambda now: [(w["id"], [s["id"] if s else "" for s in ss]) for w, ss in places(data, now)]   # noqa: E731
    assert ids({"world_id": "a", "scenario_id": "s"}) == [("a", ["", "t"]), ("b", [""])]
    assert ids({"world_id": "b", "scenario_id": ""}) == [("a", ["", "s", "t"])]
