"""Shared secrets written in Whimsy (SHARED_SECRETS_PLAN.md S-1): kept whole through every save, refused when they can't
work, hidden from a player who doesn't know them.

    .venv/bin/python -m pytest -q tests/test_shared_secrets.py
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import httpx
import pytest

from appcode.bff.campaigns import Campaigns
from appcode.bff.library import Library
from appcode.bff.people import People
from models.schema import CharacterBook, CharacterCard, LorebookEntry
from services import card_io, catalog, secret_words
from tests.ne_helpers import ne_world

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "appcode"))
from ui import shared_secrets as ui  # noqa: E402

TRUTH = "Wren is the lost Heir of Everwind. She was hidden by a Cartographer."


def run(coro):
    return asyncio.run(coro)


def secret(who, **kw) -> dict:
    return {"id": "origin", "name": "Where Wren came from", "content": TRUTH, "cover": "Wren is a baker's daughter.",
            "keys": ["heir", "lost princess"], "access": list(who), "guarded": True, "priority": 60, "tags": ["past"],
            "extensions": {"other_app": {"a": 1}}, **kw}


def kept(entry: dict, who) -> None:
    want = secret(who, visibility="restricted")
    assert {k: entry.get(k) for k in want} == want


def test_every_field_survives_a_round_trip_on_an_era_and_a_campaign(cur, narrative_engine):
    world, persona, sc, mara, tom = ne_world(cur)
    who = [persona.id, mara.id]
    camps, people = Campaigns(_user=cur.claims), People(_user=cur.claims)
    assert run(camps.save_world(world.id, {"lore": [secret(who)]}))["ok"]
    assert run(people.save_preset(sc.id, {"lore": [secret(who)]}))["ok"]
    kept(narrative_engine.store("worlds", cur.project)[world.id]["lore"][0], who)
    kept(narrative_engine.store("scenarios", cur.project)[sc.id]["lore"][0], who)
    kept(next(w for w in run(camps.worlds())["worlds"] if w["id"] == world.id)["lore"][0], who)
    kept(next(p for p in run(people.presets())["presets"] if p["id"] == sc.id)["lore"][0], who)
    # Changed, then removed.
    assert run(camps.save_world(world.id, {"lore": [secret(who, cover="A sailor's child.")]}))["ok"]
    assert narrative_engine.store("worlds", cur.project)[world.id]["lore"][0]["cover"] == "A sailor's child."
    assert run(camps.save_world(world.id, {"lore": []}))["ok"]
    assert narrative_engine.store("worlds", cur.project)[world.id]["lore"] == []


def test_a_save_that_has_nothing_to_do_with_notes_keeps_it(cur, narrative_engine):
    """What a save dropped before S-1, turning the secret into a note nobody guards."""
    world, persona, sc, mara, tom = ne_world(cur)
    worlds, scenarios = narrative_engine.store("worlds", cur.project), narrative_engine.store("scenarios", cur.project)
    for d in (worlds[world.id], scenarios[sc.id]):
        d["lore"] = [secret([mara.id], visibility="restricted")]
    assert run(Campaigns(_user=cur.claims).save_world(world.id, {"name": "Renamed"}))["ok"]
    assert run(People(_user=cur.claims).save_preset(sc.id, {"name": "Renamed"}))["ok"]
    assert run(Library(_user=cur.claims).set_membership(tom.id, [], []))["ok"]        # writes both
    assert tom.id not in worlds[world.id]["cast"]
    kept(worlds[world.id]["lore"][0], [mara.id])
    kept(scenarios[sc.id]["lore"][0], [mara.id])


@pytest.mark.parametrize("change, says", [
    ({"keys": []}, "at least one word that gives it away"), ({"keys": [" "]}, "at least one word that gives it away"),
    ({"keys": ["heir", "a"]}, "too short"), ({"access": []}, "say who knows"), ({"content": " "}, "needs the truth"),
    ({"cover": "x" * 601}, "600 characters")])
def test_one_that_cannot_work_is_refused_saying_why(cur, narrative_engine, change, says):
    world, persona, sc, mara, tom = ne_world(cur)
    before = json.dumps([narrative_engine.store(k, cur.project) for k in ("worlds", "scenarios")], sort_keys=True)
    bad = {"lore": [secret([mara.id], **change)]}
    for r in (run(Campaigns(_user=cur.claims).save_world(world.id, bad)), run(People(_user=cur.claims).save_preset(sc.id, bad))):
        assert not r["ok"] and says in r["error"] and r["field"] == "secrets" and "Where Wren came from" in r["error"]
    assert json.dumps([narrative_engine.store(k, cur.project) for k in ("worlds", "scenarios")], sort_keys=True) == before
    assert secret_words.wrong([{"content": "An ordinary note.", "keys": []}]) == ""


def test_a_player_who_does_not_know_it_cannot_open_it(cur, narrative_engine):
    world, persona, sc, mara, tom = ne_world(cur)
    # Stored as a public note would be: `guarded` alone must hide it.
    assert LorebookEntry(guarded=True, visibility="public").visibility == "restricted"
    assert run(People(_user=cur.claims).save_preset(sc.id, {"lore": [secret([mara.id], visibility="public")]}))["ok"]
    camps = Campaigns(_user=cur.claims)
    cid = narrative_engine.campaigns.start(cur.project, world.id, persona.id, sc.id)["campaign"]["id"]
    for r in (run(camps.scenario(cid)), run(camps.open(cid))):
        assert r["ok"]
        for word in ("lost Heir", "baker's daughter", "Where Wren came from"):
            assert word not in json.dumps(r), word
    assert run(camps.scenario(cid))["scenario"]["lore_hidden"] == 1
    shown = run(camps.scenario(cid, True))["scenario"]["lore"][0]              # the owner's own button
    assert (shown["content"], shown["visibility"]) == (TRUTH, "shared secret")


def test_it_travels_in_a_card_file():
    e = LorebookEntry(**secret(["a"]))
    spec = card_io.entry_to_spec(e)
    assert spec["extensions"]["whimsy"]["guarded"] is True and "cover" not in spec
    back = card_io.entry_from_spec(json.loads(json.dumps(spec)))
    assert (back.guarded, back.cover, back.visibility) == (True, e.cover, "restricted")
    assert "guarded" not in card_io.entry_to_spec(LorebookEntry(content="x"))["extensions"]["whimsy"]
    assert CharacterCard(name="W", character_book=CharacterBook(entries=[e])).character_book.entries[0].guarded


def test_only_a_narrative_engine_that_keeps_secrets_is_offered_them(cur, narrative_engine):
    ne_world(cur)

    def schema(props):
        return lambda req: httpx.Response(200, json={"components": {"schemas": {"LoreEntry": {"properties": props}}}}) \
            if req.url.path == "/openapi.json" else None
    asked = lambda: (run(Campaigns(_user=cur.claims).worlds())["secrets"], run(People(_user=cur.claims).presets())["secrets"])  # noqa: E731
    narrative_engine.answer = schema({"guarded": {}})
    assert asked() == (True, True)
    narrative_engine.answer = schema({"content": {}})
    assert asked() == (False, False)
    narrative_engine.answer = lambda req: httpx.Response(404, text="no") if req.url.path == "/openapi.json" else None
    assert asked() == (False, False)


def test_words_are_suggested_and_common_ones_named(cur, narrative_engine):
    world, persona, sc, mara, tom = ne_world(cur)
    stored = narrative_engine.store("worlds", cur.project)[world.id]
    stored["rules"] = " ".join(f"Lanterns burn on night {n}." for n in range(6))
    stored["lore"] = [secret([mara.id], content=" ".join(f"The heir did thing {n}." for n in range(9)))]
    r = run(Campaigns(_user=cur.claims).secret_words(world.id, TRUTH + " Mara keeps a lantern. " + tom.name, "She is from Everwind.",
                                                     ["lantern", "heir", "burn on"]))
    assert r["ok"] and r["common"] == [{"word": "lantern", "count": 6}, {"word": "burn on", "count": 6}]   # not the secret's own text
    assert r["suggested"][:2] == ["Cartographer", "Heir"]
    low = [w.lower() for w in r["suggested"]]
    for never in ("mara", "everwind", "lantern", "was", "lost", "hidden", *tom.name.lower().split()):     # a name, the cover's, a common one
        assert never not in low
    assert run(Campaigns(_user=cur.claims).secret_words("", "", "", None)) == {"ok": True, "suggested": [], "common": []}
    assert not run(Campaigns(_user={}).secret_words(world.id, TRUTH))["ok"]


def test_words_match_as_narrative_engine_does():
    texts = ["The heir's ring. Their hour came.", "Lost  Princess? The heirloom!\nNo."]
    assert secret_words.count("heir", texts) == 2                               # the start of a word, not inside "Their"
    assert secret_words.count("lost princess", texts) == 1 and secret_words.count(" ", texts) == 0
    assert secret_words.count("heir", ["One heir."] * 9) == 1                   # the same sentence twice is one


def test_the_form():
    notes, secrets = ui.split([{"id": "n", "content": "x"}, secret(["a"])])
    assert [e["id"] for e in notes] == ["n"] and [e["id"] for e in secrets] == ["origin"]
    people = ui.people_of({"personas": [{"id": "me", "name": "Ann"}], "characters": [{"id": "a", "name": "<Mara>"}]})
    assert people == [("me", "Ann (you play them)"), ("a", "<Mara>")]
    h = ui.row_html(secret(["a"], content="</textarea><script>"), 0, people)
    assert "<script>" not in h and "&lt;Mara&gt;" in h and 'data-sec-who="a" checked' in h and 'data-sec-who="me">' in h
    assert "Who knows it (1)" in h and 'value="heir, lost princess"' in h and "baker&#x27;s daughter" in h
    assert "“heir” (9 sentences)" in ui.note([{"word": "heir", "count": 9}]) and ui.note([]) == ""
    assert ui.words(" heir, , lost   princess,heir") == ["heir", "lost princess"]
    assert ui.COVER_MAX == secret_words.COVER_MAX


def test_without_the_form_what_is_stored_stays():
    class Root:
        innerHTML = ""
    root = Root()
    ed = ui.SecretsEditor(root, [secret(["a"])], [], None, shown=False)
    assert root.innerHTML == "" and ed.value() == [secret(["a"])]


def test_the_catalog_keeps_it_when_a_world_is_read_with_its_setting():
    from models.schema import World
    far = World(id="s", kind="setting", lore=[LorebookEntry(**secret(["a"]))])
    e = catalog.whole(World(builds_on="s"), far).lore[0]
    assert e.guarded and e.cover
