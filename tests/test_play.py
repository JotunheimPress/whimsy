"""The home page and the menu (CLEAR_START_PLAN.md S-2): appcode/ui/play_rows.py and appcode/ui/menu.py."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "appcode"))

from ui import menu, play_rows  # noqa: E402

EMPTY = {"ok": True, "campaigns": [], "campaign_count": 0, "played": [], "recent": [], "characters": [], "worlds": [],
         "personas": [], "cast_error": "", "campaigns_error": ""}
WORLD = {"id": "w", "name": "Where the books start", "where": "Amber, Where the books start", "scenarios": []}
STORY = {"id": "c1", "name": "Greenwood", "where": WORLD["where"], "persona": "Corwin", "player_id": "corwin",
         "place": "Flora's house", "preview": "She pours the tea.", "scenario_id": "s1", "updated_at": "2026-12-28T10:00:00Z"}
CHAT = {"id": "k", "character": "Mara Vell", "persona": "Wren Hale", "preview": "Hello.", "updated_at": ""}


def shell(**more) -> dict:
    return {**EMPTY, **more}


def test_the_four_states():
    assert play_rows.home({}) == "loading"
    assert play_rows.home(shell(cast_error="The story engine is offline.")) == "error"
    assert play_rows.home(shell(recent=[CHAT], campaigns_error="can't be read")) == "error"     # not "you have none"
    assert play_rows.home(EMPTY) == "first"
    assert play_rows.home(shell(characters=[{"id": "m"}], personas=[{"id": "p"}], worlds=[WORLD])) == "first"
    for some in ({"recent": [CHAT]}, {"campaigns": [STORY], "campaign_count": 1}, {"campaign_count": 1},
                 {"worlds": [{**WORLD, "scenarios": [{"id": "s1", "name": "Greenwood"}]}]}):
        assert play_rows.home(shell(**some)) == "back", some


def test_the_story_played_last_says_who_you_play_and_where_you_are():
    got = play_rows.latest(shell(campaigns=[STORY]))
    assert got["line"] == "You play Corwin. You are here: Flora's house." and got["where"] == "Amber, Where the books start"
    assert got["again"] == "#/campaigns/start/s1/corwin"
    bare = play_rows.latest(shell(campaigns=[{"id": "c", "name": "Night run", "place": "The pier."}]))
    assert (bare["line"], bare["again"]) == ("You are here: The pier.", "")
    assert play_rows.latest(shell(campaigns=[{"id": "c", "name": "New"}]))["line"] == "The story starts with what you do."
    assert play_rows.latest(shell(recent=[CHAT])) is None


def test_under_it_are_the_other_stories_then_the_campaigns_nobody_started():
    world = {**WORLD, "scenarios": [{"id": "s1", "name": "Greenwood"}, {"id": "s3", "name": "The road"},
                                    {"id": "s2", "name": "An empty throne"}]}
    rows = play_rows.others(shell(campaigns=[STORY, {**STORY, "id": "c2", "name": "Arrival"}], worlds=[world],
                                  played=["s1"]))
    assert [(r["name"], r["go"], r["href"]) for r in rows] == [
        ("Arrival", "Continue", "#/campaign/c2"), ("An empty throne", "Play", "#/campaigns/start/s2"),
        ("The road", "Play", "#/campaigns/start/s3")]
    assert rows[1]["line"] == "Amber, Where the books start. Not played yet."


def test_no_more_than_five_chats_and_someone_to_talk_to():
    got = play_rows.chats(shell(recent=[{**CHAT, "id": str(i)} for i in range(9)]))
    assert len(got) == 5 and got[0]["line"] == "You are Wren Hale. Hello."
    assert play_rows.talk(EMPTY) == "#/create" and play_rows.talk(shell(characters=[{"id": "m"}])) == "#/discover"


def test_the_menu_has_five_parts_and_every_address_belongs_to_one():
    assert [label for _, label, _ in menu.MENU + menu.FOOT] == ["Play", "Worlds", "People", "Chats", "Hub", "Settings", "Guide"]
    text = (ROOT / "appcode/whimsy.py").read_text(encoding="utf-8")
    screens = re.findall(r'"([\w-]+)": \w+View\b', text[text.index("SCREENS = {"):text.index("THEMES = [")])
    assert {"play", "discover", "create", "chats", "personas", "presets", "settings", "chat", "campaigns", "campaign",
            "worlds", "packs", "character", "help", "create-ai", "portrait-style", "new-story", "hub"} <= set(screens)
    assert [s for s in screens if not menu.part(s)] == ["create-ai"]
    linked = [menu.href(r)[2:] for r, _, _ in menu.MENU + menu.FOOT] + [r for t in menu.TABS.values() for r, _ in t]
    assert set(linked) <= set(screens)


def test_portrait_style_is_a_tab_only_on_npc_maker():
    assert [t[0] for t in menu.tabs("personas", False)] == ["discover", "personas"]
    assert [t[0] for t in menu.tabs("personas", True)] == ["discover", "personas", "portrait-style"]
    assert menu.tabs("campaigns", False)[1] == ("campaigns", "Campaigns", True) and menu.tabs("chat", True) == []
    assert menu.part("hub") == "hub" and menu.href("hub") == "#/hub" and menu.tabs("hub", True) == []
