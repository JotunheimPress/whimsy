"""Cast by world (#90): a cast member belongs to worlds and scenarios, seen and edited from
either side, and the Cast screen filters by them.

    .venv/bin/python -m pytest -q tests/test_cast_membership.py
"""
from __future__ import annotations

import asyncio
import json

from appcode.bff.library import Library
from appcode.bff.people import People
from appcode.bff.shell import Shell
from models.schema import CharacterCard, RelationshipPreset, World
from tests.ne_helpers import put


def run(coro):
    return asyncio.run(coro)


def _card(cur, name):  # noqa: F811
    c = CharacterCard(name=name)
    put(cur, c)
    return c


def _amber(cur):  # noqa: F811
    """Amber with two scenarios, Wizarding World with one, and a worldless card."""
    corwin, random_, merlin, harry, lone = (_card(cur, n) for n in ("Corwin", "Random", "Merlin", "Harry", "Lone"))
    amber = World(name="Amber", cast=[corwin.id, random_.id])
    hp = World(name="Wizarding World", cast=[harry.id])
    courts = RelationshipPreset(name="The Courts of Chaos", world_id=amber.id, cast=[corwin.id])
    pattern = RelationshipPreset(name="The Pattern", world_id=amber.id)
    haldon = RelationshipPreset(name="Haldon Legacy", world_id=hp.id, members=[harry.id])
    plain = RelationshipPreset(name="A plain chat scenario")             # no world: never touched
    put(cur, amber, hp, courts, pattern, haldon, plain)
    return dict(corwin=corwin, random=random_, merlin=merlin, harry=harry, lone=lone,
                amber=amber, hp=hp, courts=courts, pattern=pattern, haldon=haldon, plain=plain)


def _nw(cur, w):  # noqa: F811
    """The world as narrative_engine holds it (what the screens save to since S-5)."""
    from services import catalog
    return run(catalog.world(cur, w.id))


def _nsc(cur, sc):  # noqa: F811
    from services import catalog
    return run(catalog.preset(cur, sc.id))


def test_in_narrative_engine_joining_a_scenario_joins_its_world_and_leaving_a_world_leaves_its_scenarios(cur):  # noqa: F811,E501
    x = _amber(cur)
    lib = Library(_user=cur.claims)
    got = run(lib.set_membership(x["merlin"].id, [], [x["pattern"].id]))
    assert got["worlds"] == [x["amber"].id] and got["scenarios"] == [x["pattern"].id]
    assert x["merlin"].id in _nw(cur, x["amber"]).cast
    assert x["merlin"].id in _nsc(cur, x["pattern"]).members
    assert x["merlin"].id not in _nsc(cur, x["pattern"]).cast                 # not at the start

    run(lib.set_membership(x["corwin"].id, [x["hp"].id], []))                  # out of Amber
    assert x["corwin"].id not in _nw(cur, x["amber"]).cast
    courts = _nsc(cur, x["courts"])
    assert x["corwin"].id not in courts.members and x["corwin"].id not in courts.cast
    assert x["corwin"].id in _nw(cur, x["hp"]).cast
    assert _nsc(cur, x["plain"]).members == []


def test_in_narrative_engine_taking_someone_out_of_a_world_in_its_editor_leaves_its_scenarios(cur):  # noqa: F811
    from appcode.bff.campaigns import Campaigns

    x = _amber(cur)
    assert run(Campaigns(_user=cur.claims).save_world(x["amber"].id, {"cast": [x["random"].id]}))["ok"]
    assert x["corwin"].id not in _nsc(cur, x["courts"]).members
    assert run(Library(_user=cur.claims).membership(x["corwin"].id))["worlds"] == []


def test_a_scenario_saved_before_members_existed_loads_with_its_cast_as_members():
    old = {"id": "s1", "name": "Old", "world_id": "w1", "cast": ["a", "b", "a"]}
    sc = RelationshipPreset.model_validate_json(json.dumps(old))
    assert sc.cast == ["a", "b"] and sc.members == ["a", "b"]
    assert RelationshipPreset(members=["c"], cast=["a"]).members == ["c", "a"]   # cast ⊆ members


def test_the_scenario_editor_saves_both_lists_and_its_members_join_the_world(cur):  # noqa: F811
    x = _amber(cur)
    people = People(_user=cur.claims)
    r = run(people.save_preset(x["pattern"].id, {"name": "The Pattern", "world_id": x["amber"].id,
                                                 "members": [x["merlin"].id], "cast": [x["random"].id]}))
    assert r["ok"]
    sc = _nsc(cur, x["pattern"])
    assert sc.cast == [x["random"].id] and set(sc.members) == {x["merlin"].id, x["random"].id}
    assert x["merlin"].id in _nw(cur, x["amber"]).cast                          # joined the world


def test_whoever_is_played_is_not_in_the_campaigns_cast_but_still_in_its_era(cur):  # noqa: F811
    x = _amber(cur)
    people = People(_user=cur.claims)
    me = run(people.copy_as_persona(x["merlin"].id))["id"]
    fields = {"name": "The Pattern", "world_id": x["amber"].id, "character_id": x["merlin"].id, "persona_id": me,
              "members": [x["merlin"].id, x["corwin"].id], "cast": [x["merlin"].id, x["random"].id]}
    assert run(people.save_preset(x["pattern"].id, fields))["ok"]
    sc = _nsc(cur, x["pattern"])
    assert sc.cast == [x["random"].id] and set(sc.members) == {x["corwin"].id, x["random"].id}
    assert (sc.character_id or "", sc.persona_id) == ("", me)
    assert x["merlin"].id in _nw(cur, x["amber"]).cast                          # the engine finds who they play there
    assert run(people.save_preset(x["pattern"].id, {"leaves_out": [x["merlin"].id]}))["ok"]
    assert _nsc(cur, x["pattern"]).leaves_out == []
    assert run(people.save_preset(x["pattern"].id, {**fields, "persona_id": ""}))["ok"]   # nobody's: they are cast again
    assert set(_nsc(cur, x["pattern"]).cast) == {x["merlin"].id, x["random"].id}
    shown, = [p for p in run(people.presets())["personas"] if p["id"] == me]
    assert shown["template_id"] == x["merlin"].id


def test_the_shell_carries_what_the_cast_screen_filters_by(cur):  # noqa: F811
    x = _amber(cur)
    shell = run(Shell(_user=cur.claims).shell())
    worlds = {w["name"]: w for w in shell["worlds"]}
    assert [w["name"] for w in shell["worlds"]] == ["Amber", "Wizarding World"]
    assert [s["name"] for s in worlds["Amber"]["scenarios"]] == ["The Courts of Chaos", "The Pattern"]
    assert [s["name"] for s in worlds["Wizarding World"]["scenarios"]] == ["Haldon Legacy"]
    by_name = {c["name"]: c for c in shell["characters"]}
    assert by_name["Corwin"]["worlds"] == [x["amber"].id]
    assert by_name["Corwin"]["scenarios"] == [x["courts"].id]
    assert by_name["Harry"]["scenarios"] == [x["haldon"].id]
    assert by_name["Lone"]["worlds"] == [] and by_name["Lone"]["scenarios"] == []


def test_the_profile_dialog_gets_the_choices_and_saves(cur):  # noqa: F811
    x = _amber(cur)
    lib = Library(_user=cur.claims)
    r = run(lib.membership(x["corwin"].id))
    assert r["worlds"] == [x["amber"].id] and r["scenarios"] == [x["courts"].id]
    amber = next(w for w in r["choices"] if w["name"] == "Amber")
    assert [(s["name"], s["at_start"]) for s in amber["scenarios"]] == [
        ("The Courts of Chaos", True), ("The Pattern", False)]
    r = run(lib.set_membership(x["lone"].id, [], [x["haldon"].id]))
    assert r["ok"] and r["worlds"] == [x["hp"].id]
    assert run(lib.set_membership("nobody", [], []))["ok"] is False


