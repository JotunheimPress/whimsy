"""The Writing style box (narrative_engine's WRITING_STYLE_PLAN.md): kept, off when it says so, and said to be off."""
from __future__ import annotations

import asyncio
import sys
from html import escape
from pathlib import Path

from appcode.bff.campaigns import Campaigns

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "appcode"))
from ui.world_rows import STYLE_WAITS, tree  # noqa: E402
from ui.writing_style import read_style, style_box  # noqa: E402


def run(coro):
    return asyncio.run(coro)


class Panel:
    def __init__(self, text, on):
        self.els = {"#x-style-text": type("E", (), {"value": text}), "#x-style-on": type("E", (), {"checked": on})}

    def querySelector(self, q):
        return self.els[q]


def test_the_box_says_when_a_style_is_off():
    off = style_box({"writing_style": "<b>Dry", "writing_style_off": True}, "x", "era", escape)
    assert "Not in use" in off and " checked" not in off and "&lt;b&gt;Dry" in off
    for item in ({}, {"writing_style": "Dry."}, {"writing_style_off": True}):        # a new one is on once it is typed
        on = style_box(item, "x", "World", escape)
        assert " checked" in on and "Not in use" not in on


def test_what_the_box_holds():
    assert read_style(Panel(" Dry.\n Short. ", True), "x") == {"writing_style": "Dry. Short.", "writing_style_off": False}
    assert read_style(Panel("Dry.", False), "x")["writing_style_off"] is True
    assert read_style(Panel(" ", False), "x") == {"writing_style": "", "writing_style_off": False}


def test_a_world_keeps_its_style_and_its_row_says_it_waits(cur):
    camps = Campaigns(_user=cur.claims)
    wid = run(camps.save_world("", {"name": "Harbor", "writing_style": "Dry.", "writing_style_off": True}))["world"]["id"]
    assert run(camps.save_world(wid, {"name": "Harbor 2"}))["ok"]                               # not sent: kept
    got = run(camps.worlds())
    w = got["worlds"][0]
    assert (w["writing_style"], w["writing_style_off"]) == ("Dry.", True)
    assert STYLE_WAITS in tree(got)[0]["eras"][0]["about"]
    run(camps.save_world(wid, {"writing_style_off": False}))
    assert STYLE_WAITS not in tree(run(camps.worlds()))[0]["eras"][0]["about"]
