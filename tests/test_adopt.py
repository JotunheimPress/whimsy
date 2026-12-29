"""Playing one of the cast (CLEAR_START_PLAN.md S-5): services/adopt.py, People.adopt, and the wizard's choices."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "appcode"))

from bff.campaigns import Campaigns  # noqa: E402
from bff.people import People  # noqa: E402
from models.schema import CharacterCard  # noqa: E402
from services import adopt, persona_io  # noqa: E402
from tests.test_campaigns_ne import PNG  # noqa: E402
from tests.ne_helpers import ne_world, put  # noqa: E402
from ui.campaign_row import start_choice  # noqa: E402
from ui.play_as import CAST, choices, only_one, start_as  # noqa: E402


def run(coro):
    return asyncio.run(coro)


def corwin(**more) -> CharacterCard:
    return CharacterCard(**{"id": "corwin", "name": "Corwin", "pronouns": "he/him", "appearance": "Black and silver.",
                            "personality": "Wry. {{char}} trusts nobody.", "image": PNG,
                            "description": "{{char}} woke in Greenwood. {{user}} is his nurse.", **more})


def test_a_persona_from_a_card():
    p = adopt.persona_from_card(corwin())
    assert (p.name, p.pronouns, p.appearance, p.personality) == ("Corwin", "he/him", "Black and silver.",
                                                                "Wry. Corwin trusts nobody.")
    assert p.background == "Corwin woke in Greenwood. someone is his nurse." and p.image == PNG
    assert p.template_id == "corwin" and p.id != "corwin" and not p.is_default
    assert adopt.persona_from_card(corwin(), "He remembers nothing.").background == "He remembers nothing."
    assert len(adopt.persona_from_card(corwin(description="x" * 9000)).background) == 4000


def test_adopting_twice_makes_one_persona_and_leaves_the_card_alone(cur, narrative_engine):
    put(cur, corwin())
    before = json.dumps(narrative_engine.templates[cur.project]["corwin"], sort_keys=True)
    ppl = People(_user=cur.claims)
    assert run(ppl.adopting("corwin"))["background"] == "Corwin woke in Greenwood. someone is his nurse."
    assert not narrative_engine.store("players", cur.project)                                 # looking makes nothing
    r = run(ppl.adopt("corwin", "He remembers nothing."))
    stored, = narrative_engine.store("players", cur.project).values()
    assert r == {"ok": True, "id": stored["id"], "name": "Corwin"}
    assert (stored["template_id"], stored["background"]) == ("corwin", "He remembers nothing.")
    assert run(ppl.adopt("corwin"))["id"] == r["id"] and len(narrative_engine.store("players", cur.project)) == 1
    assert run(ppl.save_persona(r["id"], {"title": "Prince"}))["ok"]                         # an edit keeps the link
    assert narrative_engine.store("players", cur.project)[r["id"]]["template_id"] == "corwin"
    assert json.dumps(narrative_engine.templates[cur.project]["corwin"], sort_keys=True) == before
    assert run(ppl.adopt("gone")) == {"ok": False, "error": "that cast member no longer exists"}


def test_a_copy_is_a_persona_of_its_own_and_a_second_is_asked_for_first(cur, narrative_engine):
    put(cur, corwin(personality="Wry. " * 100, extensions={"whimsy": {"look": {"age": "about forty"}}}))
    before = json.dumps(narrative_engine.templates[cur.project]["corwin"], sort_keys=True)
    ppl, players = People(_user=cur.claims), narrative_engine.store("players", cur.project)
    r = run(ppl.copy_as_persona("corwin"))
    assert (r["ok"], r["name"], r["shortened"]) == (True, "Corwin", ["Personality"])
    assert (players[r["id"]]["template_id"], players[r["id"]]["age"]) == ("corwin", "about forty")
    assert run(ppl.personas())["active"] == r["id"]                                 # their first persona: put in use
    assert run(ppl.copy_as_persona("corwin")) == {"ok": True, "exists": True} and len(players) == 1
    again = run(ppl.copy_as_persona("corwin", True))
    assert again["id"] != r["id"] and len(players) == 2
    assert run(ppl.personas())["active"] == r["id"]
    assert json.dumps(narrative_engine.templates[cur.project]["corwin"], sort_keys=True) == before
    assert run(ppl.copy_as_persona("gone")) == {"ok": False, "error": "that cast member no longer exists"}


def test_only_what_did_not_fit_counts_as_shortened():
    card = corwin(description="{{char}}  woke.\n\n{{user}} is   his nurse.  ")
    assert adopt.shortened(card, adopt.persona_from_card(card)) == []
    card = corwin(description="x" * 9000, appearance="y" * 300)
    assert adopt.shortened(card, adopt.persona_from_card(card)) == ["Appearance", "Background"]


def test_an_older_engine_gets_the_message_and_keeps_no_persona(cur, narrative_engine, monkeypatch):
    put(cur, corwin())
    store = narrative_engine.store

    class Drops(dict):                                            # it saves what it knows, and not template_id
        def __setitem__(self, k, v):
            super().__setitem__(k, {**{a: b for a, b in v.items() if a != "template_id"}})
    players = Drops()
    monkeypatch.setattr(narrative_engine, "store", lambda kind, project: players if kind == "players" else store(kind, project))
    monkeypatch.setattr(adopt, "TOO_OLD", adopt.TOO_OLD)
    real = narrative_engine._catalog

    def catalog(req):                                             # nor does it send it back
        r = real(req)
        if r is not None and req.method == "POST" and req.url.path.endswith("/players"):
            import httpx
            return httpx.Response(r.status_code, json={k: v for k, v in r.json().items() if k != "template_id"})
        return r
    monkeypatch.setattr(narrative_engine, "_catalog", catalog)
    assert run(People(_user=cur.claims).adopt("corwin")) == {
        "ok": False, "error": "The story engine needs an update before you can play one of the cast."}
    assert not players


def test_the_card_a_persona_was_made_from_stays_home():
    out = persona_io.export(adopt.persona_from_card(corwin()))
    assert "template_id" not in out["data"]
    back, = persona_io.parse({**out, "data": {**out["data"], "template_id": "someone-elses"}})
    assert back.template_id == "" and back.extra == {}


def test_the_wizard_lists_the_eras_cast_and_nobody_twice(cur, narrative_engine):
    world, persona, sc, mara, tom = ne_world(cur)
    camps = Campaigns(_user=cur.claims)
    o = run(camps.overview())
    assert choices(o, world.id) == ([(persona.id, "Wren")], [(CAST + mara.id, "Mara Vell"), (CAST + tom.id, "Old Tom")])
    assert choices(o, "")[1] == []
    assert start_choice(f"start//{CAST}{tom.id}", o) == (world.id, "", CAST + tom.id)         # from their profile
    assert start_choice(f"start/{sc.id}/{CAST}{tom.id}", o) == (world.id, sc.id, CAST + tom.id)
    assert start_choice(f"start//{CAST}gone", o) == ("", "", "")
    as_tom = run(People(_user=cur.claims).adopt(tom.id))["id"]
    o = run(camps.overview())
    assert choices(o, world.id) == ([(as_tom, "Old Tom"), (persona.id, "Wren")], [(CAST + mara.id, "Mara Vell")])
    assert start_choice(f"start//{CAST}{tom.id}", o) == (world.id, "", as_tom)
    started = run(camps.create(world.id, as_tom, sc.id))
    assert narrative_engine.campaigns.store(cur.project)[started["id"]]["campaign"]["player_id"] == as_tom


def test_it_says_there_will_be_one_of_them_without_guessing_a_pronoun():
    say = "While you play {0}, {1} card stays out of the story, so there is only one {2}."
    assert only_one("Corwin", "he/him") == say.format("Corwin", "his", "of him")
    assert only_one("Flora", "she/her") == say.format("Flora", "her", "of her")
    assert only_one("Tom", "they/them") == say.format("Tom", "their", "of them")
    for unknown in ("", "xe/xem"):
        assert only_one("Random", unknown) == say.format("Random", "Random's", "Random")


def test_a_profile_offers_it_only_for_someone_in_an_era():
    shell = {"characters": [{"id": "a", "worlds": ["w"]}, {"id": "b", "worlds": []}]}
    assert start_as(shell, "a") == "campaigns/start//cast:a" and start_as(shell, "b") == start_as({}, "a") == ""
