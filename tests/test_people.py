"""People (#28): a card's and a scenario's side characters, cleaned and capped, kept through an export,
and a scene button that brings one in. How they reach the prompts is narrative_engine's (S-12).

    .venv/bin/python -m pytest -q tests/test_people.py
"""
from __future__ import annotations

import asyncio

from models.schema import CharacterCard, Persona
from services import card_fields as pb
from services import card_io
from tests.ne_helpers import ne_chat, put

PEOPLE = [{"name": "Ron Weasley", "relation": "close friend", "about": "Hopeless with paperwork."},
          {"name": "Captain Rusk", "relation": "rival", "about": ""},
          {"name": "", "relation": "nameless"}, "junk"]


def _card(**kw):
    return CharacterCard(name="Hermione", extensions={"whimsy": {"people": PEOPLE}}, **kw)


def test_people_are_cleaned_and_capped():
    assert pb.card_people(_card()) == [
        {"name": "Ron Weasley", "relation": "close friend", "about": "Hopeless with paperwork."},
        {"name": "Captain Rusk", "relation": "rival", "about": ""}]
    many = CharacterCard(name="A", extensions={"whimsy": {"people": [{"name": f"P{i}"} for i in range(30)]}})
    assert len(pb.card_people(many)) == pb.PEOPLE_MAX
    assert pb.card_people(CharacterCard(name="A")) == []


def test_the_scene_button_appears_only_with_people(cur):
    from appcode.bff.chat import Chat

    chat, card = Chat(_user=cur.claims), CharacterCard(name="Hermione")
    put(cur, card)
    cid = ne_chat(cur, card.id)
    ids = [b["id"] for b in asyncio.run(chat.open(cid))["beats"]]
    assert "known" not in ids
    put(cur, _card(id=card.id))
    known = next(b for b in asyncio.run(chat.open(cid))["beats"] if b["id"] == "known")
    assert known["label"] == "Someone Hermione knows" and known["side"] and known["target"] == "narrator"


def test_the_studio_saves_and_loads_people(cur):
    from appcode.bff.studio import Studio

    st = Studio(_user=cur.claims)
    bad = asyncio.run(st.save("", {"name": "A"}, people=[{"name": "", "relation": "friend"}]))
    assert not bad["ok"] and bad["field"] == "people"
    r = asyncio.run(st.save("", {"name": "A"}, people=[{"name": " Ron ", "relation": "friend"}, {}]))
    assert asyncio.run(st.load(r["id"]))["card"]["people"] == [{"name": "Ron", "relation": "friend", "about": ""}]


def test_people_survive_an_export():
    card = _card()
    back = card_io.card_from_spec(card_io.card_to_spec(card))
    assert pb.card_people(back) == pb.card_people(card)


def test_lore_keys_for_people():
    assert pb.lore_keys("Minerva McGonagall") == ["Minerva McGonagall", "Minerva", "McGonagall"]
    assert pb.lore_keys("Captain Rusk") == ["Captain Rusk", "Rusk"]
    assert pb.lore_keys("the Salt Gate", person=False) == ["Salt Gate"]


# ---- scenario people ---------------------------------------------------------------------

SCEN = [{"name": "Mags", "relation": "tavern keeper", "about": "Pours strong rum, hears everything."},
        {"name": "Ron Weasley", "relation": "her partner on this job", "about": "Nervous about the plan."}]


def test_a_scenario_with_people_gives_a_card_without_them_the_button(cur):
    from appcode.bff.chat import Chat
    from models.schema import RelationshipPreset

    card, preset = CharacterCard(name="Wren"), RelationshipPreset(name="Docks", people=SCEN)
    put(cur, Persona(name="Eli", is_default=True), card, preset)
    ids = [b["id"] for b in asyncio.run(Chat(_user=cur.claims).open(ne_chat(cur, card.id, preset.id)))["beats"]]
    assert "known" in ids


def test_scenario_save_checks_and_cleans_people(cur):
    from appcode.bff.people import People

    ppl = People(_user=cur.claims)
    bad = asyncio.run(ppl.save_preset("", {"name": "X", "people": [{"relation": "no name"}]}))
    assert not bad["ok"] and bad["field"] == "people"
    r = asyncio.run(ppl.save_preset("", {"name": "X", "people": [{"name": " Mags ", "relation": "keeper"}, {}]}))
    from services import catalog
    assert asyncio.run(catalog.preset(cur, r["id"])).people == [
        {"name": "Mags", "relation": "keeper", "about": ""}]


