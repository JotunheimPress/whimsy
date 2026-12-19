"""Narrative batch 3 (#17, #19): a scenario's scene buttons, and scene buttons with a target that can
fill the box instead of sending. (#19's box filling is a browser check.) The prompt parts of the batch
(#14-#16, #18) went with the in-repo engine (S-12); narrative_engine owns them.

    .venv/bin/python -m pytest -q tests/test_batch3.py
"""
from __future__ import annotations

import asyncio

from models.schema import CharacterCard, RelationshipPreset
from tests.ne_helpers import ne_chat, put
from whimsy_web.present import clean_beats, half_beat, preset_beats


# ---- #17 scenario scene buttons ------------------------------------------------------

def _open(cur, chat_id: str):
    """The chat page's view of a chat in narrative_engine (S-7)."""
    from appcode.bff.chat import Chat

    return asyncio.run(Chat(_user=cur.claims).open(chat_id))


def test_a_scenarios_buttons_appear_only_in_its_chats(cur):
    beats = [{"label": "Patrol arrives", "direction": "A patrol rounds the corner.", "fill": True},
             {"label": "Ask her", "direction": "She reveals <what>.", "target": "her"}]
    card, preset = CharacterCard(name="Mira"), RelationshipPreset(name="Heist", scene_beats=beats)
    put(cur, card, preset)

    got = [b for b in _open(cur, ne_chat(cur, card.id, preset.id))["beats"] if b["id"].startswith("scen")]
    assert [(b["label"], b["target"], b["fill"]) for b in got] == [
        ("Patrol arrives", "narrator", True), ("Ask her", "her", False)]
    plain = _open(cur, ne_chat(cur, card.id))["beats"]
    assert not any(b["id"].startswith("scen") for b in plain)
    assert all(b["target"] == "narrator" and b["fill"] is False
               for b in plain if not b["id"].startswith(("card", "scen")))


def test_scenario_save_cleans_and_checks_its_fields(cur):
    from appcode.bff.people import People

    people = People(_user=cur.claims)
    r = asyncio.run(people.save_preset("", {"name": "X", "style": "poem"}))
    assert not r["ok"] and r["field"] == "style"
    r = asyncio.run(people.save_preset("", {"name": "X", "scene_beats": [{"label": "only a label"}]}))
    assert not r["ok"] and r["field"] == "scene_beats"
    r = asyncio.run(people.save_preset("", {"name": "X", "style": "story", "lore": [
        {"keys": ["dock"], "content": "The dock."}], "scene_beats": [
        {"label": " Go ", "direction": "Go\n now", "target": "villain", "fill": 1}]}))
    from services import catalog
    p = asyncio.run(catalog.preset(cur, r["id"]))                   # saved in narrative_engine (S-5)
    assert p.style == "story" and p.lore[0].content == "The dock."
    assert p.scene_beats == [{"label": "Go", "direction": "Go now", "target": "narrator", "fill": True}]


# ---- #19 button targets ------------------------------------------------------------

def test_beats_are_cleaned_with_a_target_and_fill():
    assert clean_beats([{"label": "A", "direction": "B", "target": "me", "fill": "1"},
                        {"label": "C", "direction": "D", "target": "boss"}]) == [
        {"label": "A", "direction": "B", "target": "me", "fill": True},
        {"label": "C", "direction": "D", "target": "narrator", "fill": False}]
    assert half_beat([{"label": "A"}]) and half_beat([{"direction": "B"}])
    assert not half_beat([{"label": "", "direction": " "}, {"label": "A", "direction": "B"}])
    assert preset_beats(RelationshipPreset()) == []


