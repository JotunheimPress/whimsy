"""Personas, worlds, lorebooks and presets on narrative_engine (WHIMSY_SERVICES_PLAN.md S-5).

A persona is a player character, a world a world, a preset a scenario, in the player's project
(services/catalog.py maps them; conftest.FakeNE stands in for narrative_engine).
"""
from __future__ import annotations

import asyncio
import base64
import io
import json

from tests.test_files_ne import client as _client

from appcode.bff.campaigns import Campaigns
from appcode.bff.library import Library
from appcode.bff.people import People
from appcode.bff.shell import Shell
from models.schema import (CharacterCard, LorebookEntry, OpeningMessage, Persona, PersonaSecret,
                           RelationshipPreset, World)
from services import catalog


def run(coro):
    return asyncio.run(coro)


def _png() -> str:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (2, 2), "green").save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


# --- the mappings ---------------------------------------------------------------------------------------------
def test_a_persona_comes_back_as_it_went():
    p = Persona(name="Wren", title="Courier", pronouns="they/them", age="19", secrets=[PersonaSecret(id="s1", text="Owes.")],
                control={"actions": True}, guard=True, extra={"st": 1}, image="aW1n", is_default=True)
    d = catalog.persona_to_player(p)
    assert "is_default" not in d
    assert catalog.player_to_persona(d, p.id).model_dump() == p.model_dump()
    assert catalog.player_to_persona(d, "someone-else").is_default is False


def test_a_world_comes_back_as_it_went():
    w = World(name="Harbor", seed_id="harbor", rules="No magic.", cast=["a", "b"], relationship_mode="numeric",
              extra={"currency": "shells"}, lore=[LorebookEntry(id="debt", content="Owed.", min_stage="Friend",
                                                                visibility="narrator", access=["a"])])
    d = catalog.world_to_ne(w)
    assert d["lore"][0]["extensions"] == {"min_stage": "Friend"} and "min_stage" not in d["lore"][0]
    assert catalog.world_from_ne(d).model_dump() == w.model_dump()


def test_a_preset_comes_back_as_it_went_with_what_a_scenario_has_no_place_for_in_extra():
    p = RelationshipPreset(name="Docks", character_id="c1", persona_id="p1", power_dynamic=20, trust=30,
                           scenario_note="Night.", style="story", world_id="w1", start_location="Pier",
                           cast=["c1"], members=["c1", "c2"], people=[{"name": "Mags", "relation": "keeper", "about": ""}],
                           opening=[OpeningMessage(kind="note_ai", text="Rain.")],
                           scene_beats=[{"label": "Ask", "direction": "Ask her.", "target": "her", "fill": False},
                                        {"label": "Me", "direction": "I wait.", "target": "me", "fill": True}],
                           lore=[LorebookEntry(id="x", content="Wet.")])
    d = catalog.preset_to_scenario(p)
    assert d["player_id"] == "p1" and d["extra"]["preset"]["trust"] == 30 and d["extra"]["preset"]["style"] == "story"
    assert [b["target"] for b in d["scene_beats"]] == ["core", "player"]      # narrative_engine's names
    assert "trust" not in d and "persona_id" not in d
    assert catalog.scenario_to_preset(d).model_dump() == p.model_dump()


def test_what_whimsy_does_not_show_survives_a_save():
    base = {"id": "s1", "project_id": "x", "premise": "Kept.", "extra": {"other_app": 1}, "seed_id": "seed"}
    d = catalog.preset_to_scenario(RelationshipPreset(id="s1", name="N"), base)
    assert d["premise"] == "Kept." and d["extra"]["other_app"] == 1 and "project_id" not in d
    player = catalog.persona_to_player(Persona(id="p1", name="W"), {"groups": ["family"], "seed_id": "w"})
    assert player["groups"] == ["family"] and player["seed_id"] == "w"


# --- personas -------------------------------------------------------------------------------------------------
def test_personas_are_player_characters_and_use_is_the_default_player(narrative_engine, cur):  # noqa: F811
    ppl = People(_user=cur.claims)
    a = run(ppl.save_persona("", {"name": "Wren", "is_default": True}))
    b = run(ppl.save_persona("", {"name": "Ash"}))
    assert a["ok"] and b["ok"]
    assert set(narrative_engine.store("players", cur.project)) == {a["id"], b["id"]}
    assert narrative_engine.chat_settings[cur.project]["default_player_id"] == a["id"]
    listed = run(ppl.personas())
    assert listed["active"] == a["id"] and [p["name"] for p in listed["personas"]] == ["Ash", "Wren"]
    run(ppl.save_persona(b["id"], {"is_default": True}))                          # the mark moves
    assert narrative_engine.chat_settings[cur.project]["default_player_id"] == b["id"]
    run(ppl.save_persona(b["id"], {"is_default": False}))                         # and can be taken off
    assert narrative_engine.chat_settings[cur.project]["default_player_id"] == ""
    assert run(Shell(_user=cur.claims).use_persona(a["id"]))["ok"]
    assert run(Shell(_user=cur.claims).shell())["persona"]["name"] == "Wren"


def test_a_persona_save_keeps_its_fields_and_portrait(narrative_engine, cur):  # noqa: F811
    ppl = People(_user=cur.claims)
    r = run(ppl.save_persona("", {"name": "Wren", "age": "19"}, portrait=_png()))
    stored = narrative_engine.store("players", cur.project)[r["id"]]
    stored["groups"] = ["family"]
    run(ppl.save_persona(r["id"], {"title": "Courier"}))
    after = narrative_engine.store("players", cur.project)[r["id"]]
    assert (after["title"], after["age"], after["groups"]) == ("Courier", "19", ["family"]) and after["image"]
    pic = _client(cur).get(f"/pmedia/persona/{r['id']}.png")
    assert pic.status_code == 200 and pic.headers["content-type"] == "image/png"
    assert _client(cur).get("/pmedia/persona/nope.png").status_code == 404
    assert run(ppl.save_persona("nope", {"name": "X"}))["error"] == "that persona no longer exists"


def test_a_persona_is_exported_and_imported_through_narrative_engine(narrative_engine, cur):  # noqa: F811
    ppl = People(_user=cur.claims)
    r = run(ppl.save_persona("", {"name": "Wren", "secrets": [{"id": "s1", "text": "Owes."}], "is_default": True}))
    out = run(ppl.export_persona(r["id"], secrets=False))
    assert out["ok"] and out["file"]["data"]["name"] == "Wren" and out["file"]["data"]["secrets"] == []
    back = run(ppl.import_personas(json.dumps(run(ppl.export_persona(r["id"]))["file"])))
    assert back == {"ok": True, "names": ["Wren"]}
    assert len(narrative_engine.store("players", cur.project)) == 2
    assert narrative_engine.chat_settings[cur.project]["default_player_id"] == r["id"]   # an import isn't Use


def test_deleting_a_persona_deletes_its_player_and_its_mark(narrative_engine, cur):  # noqa: F811
    ppl = People(_user=cur.claims)
    r = run(ppl.save_persona("", {"name": "Wren", "is_default": True}))
    assert run(ppl.delete_persona(r["id"]))["ok"]
    assert narrative_engine.store("players", cur.project) == {}
    assert narrative_engine.chat_settings[cur.project]["default_player_id"] == ""
    assert run(ppl.delete_persona(r["id"]))["error"] == "that persona no longer exists"


# --- worlds and lorebooks -------------------------------------------------------------------------------------
def test_a_world_with_scenarios_is_kept_and_the_page_is_told_which(narrative_engine, cur):  # noqa: F811
    camps, ppl = Campaigns(_user=cur.claims), People(_user=cur.claims)
    w = run(camps.save_world("", {"name": "Harbor", "lore": [{"name": "Debt", "content": "Owed.", "min_stage": "Friend"}]}))
    wid = w["world"]["id"]
    assert narrative_engine.store("worlds", cur.project)[wid]["lore"][0]["extensions"]["min_stage"] == "Friend"
    sc = run(ppl.save_preset("", {"name": "Arrival", "world_id": wid}))
    listed = run(camps.worlds())["worlds"]
    assert [c["name"] for c in listed[0]["campaigns"]] == ["Arrival"] and listed[0]["lore"][0]["min_stage"] == "Friend"
    refused = run(camps.delete_world(wid))
    assert refused["ok"] is False and "delete them first" in refused["error"]
    assert run(ppl.delete_preset(sc["id"]))["ok"]
    assert run(camps.delete_world(wid)) == {"ok": True}
    assert run(camps.delete_world(wid))["ok"] is False


# --- presets --------------------------------------------------------------------------------------------------
def test_a_preset_is_a_scenario_and_its_members_join_its_world(narrative_engine, cur):  # noqa: F811
    camps, ppl = Campaigns(_user=cur.claims), People(_user=cur.claims)
    narrative_engine.put_card(cur.project, CharacterCard(id="mara", name="Mara"))
    wid = run(camps.save_world("", {"name": "Harbor"}))["world"]["id"]
    r = run(ppl.save_preset("", {"name": "Docks", "world_id": wid, "members": ["mara", "ghost"], "trust": 40,
                                 "scene_beats": [{"label": "Ask", "direction": "Ask her.", "target": "her"}]}))
    assert r["ok"]
    stored = narrative_engine.store("scenarios", cur.project)[r["id"]]
    assert stored["members"] == ["mara"] and stored["extra"]["preset"]["trust"] == 40
    assert stored["scene_beats"][0]["target"] == "core"
    assert run(catalog.world(cur, wid)).cast == ["mara"]
    stored["premise"] = "Kept."
    run(ppl.save_preset(r["id"], {"name": "Docks at night"}))
    assert narrative_engine.store("scenarios", cur.project)[r["id"]]["premise"] == "Kept."
    listed = run(ppl.presets())["presets"]
    assert listed[0]["trust"] == 40 and listed[0]["scene_beats"][0]["target"] == "her"


def test_the_profile_and_the_wizard_list_narrative_engine_personas_and_presets(narrative_engine, cur):  # noqa: F811
    ppl = People(_user=cur.claims)
    narrative_engine.put_card(cur.project, CharacterCard(id="mara", name="Mara"))
    run(ppl.save_persona("", {"name": "Wren", "is_default": True}))
    wid = run(Campaigns(_user=cur.claims).save_world("", {"name": "Harbor"}))["world"]["id"]
    run(ppl.save_preset("", {"name": "Docks", "world_id": wid, "character_id": "mara"}))
    prof = run(Library(_user=cur.claims).profile("mara"))
    assert prof["persona"]["name"] == "Wren" and [p["name"] for p in prof["presets"]] == ["Docks"]
    o = run(Campaigns(_user=cur.claims).overview())
    assert [w["name"] for w in o["worlds"]] == ["Harbor"] and [s["name"] for s in o["scenarios"]] == ["Docks"]
    assert o["personas"] == [{"id": prof["persona"]["id"], "name": "Wren", "default": True, "template_id": "",
                              "pronouns": ""}]


def test_narrative_engine_down_is_said(narrative_engine, cur):  # noqa: F811
    narrative_engine.down = True
    shell = run(Shell(_user=cur.claims).shell())
    assert shell["ok"] and shell["personas"] == [] and shell["worlds"] == [] and shell["cast_error"]
    for answer in (run(People(_user=cur.claims).personas()), run(People(_user=cur.claims).presets()),
                   run(People(_user=cur.claims).save_persona("", {"name": "X"})),
                   run(Campaigns(_user=cur.claims).worlds()), run(Campaigns(_user=cur.claims).overview()),
                   run(Campaigns(_user=cur.claims).delete_world("w"))):
        assert answer["ok"] is False and answer.get("service_down"), answer
    assert _client(cur).get("/pmedia/persona/p1.png").status_code == 503


def test_the_bodies_are_what_narrative_engines_models_take(monkeypatch):
    """Validated by narrative_engine's own models (sibling checkout), then read back: nothing dropped."""
    import pytest
    from tests.test_card_template import NE

    if not (NE / "campaign" / "models.py").exists():
        pytest.skip("no narrative_engine checkout beside this one")
    monkeypatch.syspath_prepend(str(NE))
    from campaign.models import PlayerCharacter, Scenario
    from campaign.models import World as NEWorld

    p = Persona(name="Wren", age="19", secrets=[PersonaSecret(id="s1", text="Owes.")], control={"dialogue": True},
                extra={"st": 1}, image="aW1n", is_default=True)
    stored = PlayerCharacter.model_validate(catalog.persona_to_player(p)).model_dump(mode="json")
    assert catalog.player_to_persona(stored, p.id).model_dump() == p.model_dump()
    w = World(name="Harbor", cast=["a"], lore=[LorebookEntry(id="d", content="Owed.", min_stage="Friend",
                                                             visibility="restricted", access=["a"])])
    stored = NEWorld.model_validate(catalog.world_to_ne(w)).model_dump(mode="json")
    assert catalog.world_from_ne(stored).model_dump() == w.model_dump()
    sc = RelationshipPreset(name="Docks", persona_id="p", trust=30, style="story", world_id="w", cast=["a"],
                            people=[{"name": "Mags", "relation": "keeper", "about": ""}],
                            opening=[OpeningMessage(kind="char", text="Hi.")],
                            scene_beats=[{"label": "Ask", "direction": "Ask her.", "target": "her", "fill": True}],
                            lore=[LorebookEntry(id="x", content="Wet.")])
    stored = Scenario.model_validate(catalog.preset_to_scenario(sc)).model_dump(mode="json")
    assert catalog.scenario_to_preset(stored).model_dump() == sc.model_dump()


def test_every_page_is_read_and_world_lore_ids_stay_unique(narrative_engine, cur):  # noqa: F811
    from services.cards import PAGE

    for i in range(PAGE + 2):
        narrative_engine.store("players", cur.project)[f"p{i:04}"] = catalog.persona_to_player(Persona(id=f"p{i:04}", name=f"P{i}"))
    assert len(run(People(_user=cur.claims).personas())["personas"]) == PAGE + 2
    r = run(Campaigns(_user=cur.claims).save_world("", {"name": "Harbor", "lore": [
        {"id": "same", "content": "One."}, {"id": "same", "content": "Two."}, {"content": "Three."}]}))
    ids = [e["id"] for e in r["world"]["lore"]]
    assert len(set(ids)) == 3 and ids[0] == "same" and all(ids)    # knowledge records point at them (D5)


# --- a campaign's own rules, and what it leaves out (WORLD_ERAS_PLAN.md S-3) ------------------------------------
def test_a_campaigns_own_fields_survive_a_save_and_a_reload(narrative_engine, cur):  # noqa: F811
    camps, ppl = Campaigns(_user=cur.claims), People(_user=cur.claims)
    for cid in ("mara", "tom"):
        narrative_engine.put_card(cur.project, CharacterCard(id=cid, name=cid.title()))
    s = run(camps.save_world("", {"name": "The Coast", "kind": "setting", "lore": [{"id": "sea", "name": "The sea", "content": "x"}]}))
    wid = run(camps.save_world("", {"name": "Harbor", "builds_on": s["world"]["id"], "cast": ["mara", "tom"], "starts": "1912-04-10",
                                    "lore": [{"id": "pier", "name": "", "content": "An old pier"}]}))["world"]["id"]
    narrative_engine.store("worlds", cur.project)[wid]["timeline"] = [{"id": "bell", "name": "The bell", "on": "1912-04-12"}]
    r = run(ppl.presets())
    assert r["eras"] is True and [w["name"] for w in r["worlds"]] == ["Harbor"]
    w = r["worlds"][0]
    assert w["lore"] == [{"id": "sea", "name": "The sea"}, {"id": "pier", "name": "An old pier"}]
    assert w["events"] == [{"id": "bell", "name": "The bell", "on": "1912-04-12"}] and w["cast"] == ["mara", "tom"]

    own = {"starts_on": "1912-04-11", "rules": "Nobody lies.", "narrator_guidance": "Quiet.",
           "writing_style": "Dry.", "writing_style_off": True}
    pid = run(ppl.save_preset("", {"name": "Docks", "world_id": wid, "members": ["mara"], **own,
                                   "leaves_out": ["tom", "sea", "bell", "mara", "sea"]}))["id"]
    got = run(ppl.presets())["presets"][0]
    assert {k: got[k] for k in own} == own and got["leaves_out"] == ["tom", "sea", "bell"]      # Mara is in it
    assert run(ppl.save_preset(pid, {"name": "Docks at night"}))["ok"]                          # not sent: kept
    assert run(ppl.presets())["presets"][0]["rules"] == "Nobody lies."
    assert run(ppl.save_preset(pid, {"starts_on": "spring"}))["field"] == "starts_on"


def test_an_old_campaign_opens_and_saves_unchanged(narrative_engine, cur):  # noqa: F811
    ppl = People(_user=cur.claims)
    pid = run(ppl.save_preset("", {"name": "Docks"}))["id"]
    store = narrative_engine.store("scenarios", cur.project)
    new = ("starts_on", "timeline", "rules", "narrator_guidance", "writing_style", "writing_style_off", "leaves_out")
    before = store[pid] = {k: v for k, v in store[pid].items() if k not in new}
    p = run(ppl.presets())["presets"][0]
    assert run(ppl.save_preset(pid, {k: p[k] for k in ("name", "rules", "leaves_out", "starts_on")}))["ok"]
    after = {k: v for k, v in store[pid].items() if k != "updated_at"}
    assert {k: after.pop(k) for k in new} == {"starts_on": "", "timeline": [], "rules": "", "narrator_guidance": "",
                                               "writing_style": "", "writing_style_off": False,
                                               "leaves_out": []}
    assert after == {k: v for k, v in before.items() if k != "updated_at"}
