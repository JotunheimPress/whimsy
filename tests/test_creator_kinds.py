"""Create with AI kinds (#63): a character (an NPC card) and a player character (a persona).
What each interview generates, how it checks, what Import makes, and a character made for
a world. Reads and imports go to narrative_engine (WHIMSY_SERVICES_PLAN.md S-9), the fake in
tests/conftest.py and tests/ne_files.py.

    .venv/bin/python -m pytest -q tests/test_creator_kinds.py
"""
from __future__ import annotations

import asyncio

import pytest
from fastapi import HTTPException

import main
from models.schema import CharacterCard, InterviewStart, LorebookEntry, Persona, World
from services import card_io, creator, creator_kinds, npc, persona_io


def run(coro):
    return asyncio.run(coro)


def maybe(out):
    """A kind's step, run if it is async."""
    return run(out) if asyncio.iscoroutine(out) else out


# narrative_engine's records, as the fake keeps them
def put_world(ne, cur, world: World) -> None:
    from services import catalog
    ne.store("worlds", cur.project)[world.id] = {**catalog.world_to_ne(world), "id": world.id, "project_id": cur.project}


def put_persona(ne, cur, p: Persona) -> None:
    from services import catalog
    ne.store("players", cur.project)[p.id] = {**catalog.persona_to_player(p), "id": p.id, "project_id": cur.project}


def ne_world(ne, cur, world_id: str) -> World:
    from services import catalog
    return catalog.world_from_ne(ne.store("worlds", cur.project)[world_id])


def _answered(kind: str, **values):
    iv = creator.start(kind)
    k = creator.KINDS[kind]
    for key, v in values.items():
        assert creator.set_value(iv, k.aspect(key), v, "yours"), key
    return iv


MARA = dict(name="Mara Vell", role="the harbour's lamplighter", appearance="Fifties, salt-grey braid, oilskin coat",
            personality="Dry, patient, fiercely private", speech="Short sentences; answers questions with questions",
            goals=["Keep the lights burning", "Keep her bargain hidden"], first_line="Late ferry. You'll want a bed.",
            pronouns="she/her", age="Fifty-three", background="Born in the harbour; lost her brother to the sea.",
            secrets=["She bargained with the sea for her brother's life."],
            people=["Old Tom - ferryman - trusts him with everything but the debt", "Jory Pike - apprentice"],
            agency="Responds, but argues back", example_lines=["Mind the step.", "Who's asking?"], tags=["harbour", "mystery"])


# --------------------------------------------------------------------------
# A character
# --------------------------------------------------------------------------
def test_a_character_becomes_a_v2_card_with_its_rpg_fields(cur):
    iv = _answered("character", **MARA)
    files = creator_kinds.CHARACTER.generate(iv, cur)
    spec = files["card.json"]
    assert spec["spec"] == "chara_card_v2"
    card = card_io.card_from_spec(spec)                                   # it round-trips
    assert (card.name, card.first_mes, card.personality) == ("Mara Vell", "Late ferry. You'll want a bed.",
                                                              "Dry, patient, fiercely private")
    assert card.description.startswith("Role: The harbour's lamplighter.")
    assert "Age: Fifty-three." in card.description and "salt-grey braid" in card.description
    assert card.mes_example == "<START>\n{{char}}: Mind the step.\n{{char}}: Who's asking?"
    assert card.tags == ["harbour", "mystery"]
    f = npc.fields(card)
    assert f["speech_style"].startswith("Short sentences") and f["goals"] == MARA["goals"]
    assert f["agency"] == {"can_initiate_scenes": False, "can_disagree_with_player": True, "omniscient": False}
    secret = card.character_book.entries[0]
    assert secret.visibility == "narrator" and f["secret_ids"] == [secret.id]
    assert secret.content == "She bargained with the sea for her brother's life."
    assert card.extensions["whimsy"]["people"] == [
        {"name": "Old Tom", "relation": "ferryman", "about": "trusts him with everything but the debt"},
        {"name": "Jory Pike", "relation": "apprentice", "about": ""}]
    assert "_context" not in files                                         # not made for a world


def test_the_check_and_import(cur, narrative_engine):
    ne = narrative_engine
    ne.put_card(cur.project, CharacterCard(name="Mara Vell"))
    files = creator_kinds.CHARACTER.generate(_answered("character", name="Mara Vell", role="runs the lamps",
                                                       people=["Mara Vell - herself"], secrets=["She owes the sea."]), cur)
    assert card_io.card_from_spec(files["card.json"]).description == "Role: Runs the lamps."
    rep = maybe(creator_kinds.CHARACTER.check(files, cur))
    assert "There's already a card called Mara Vell: this one is imported beside it." in rep["warnings"]
    assert "It has no first line: chats start without a greeting." in rep["warnings"]
    assert len(ne.templates[cur.project]) == 1                                # the check writes nothing
    out = run(creator_kinds.CHARACTER.do_import(files, cur))
    saved = ne.templates[cur.project][out["card_id"]]
    assert saved["name"] == "Mara Vell" and out["open"] == f"#/create/{out['card_id']}"
    assert len(ne.templates[cur.project]) == 2
    from services import card_template
    card = card_template.from_template(saved)                                  # her secret and RPG fields kept
    assert [e.content for e in card.character_book.entries] == ["She owes the sea."]
    assert npc.fields(card)["secret_ids"] == [card.character_book.entries[0].id]


def test_a_character_made_for_a_world_knows_it_and_joins_its_cast(cur, narrative_engine):
    ne = narrative_engine
    tom = CharacterCard(name="Old Tom")
    ne.put_card(cur.project, tom)
    world = World(name="Lantern Harbor", rules="Fog never lifts.", cast=[tom.id],
                  lore=[LorebookEntry(id="debt", name="The lantern debt", content="x", visibility="narrator")])
    put_world(ne, cur, world)
    iv = run(main.start_interview(InterviewStart(kind="character", world_id=world.id), cur=cur))
    assert "It will be part of Lantern Harbor." in iv["turns"][0]["text"]
    about = iv["context"]["about"]
    assert "World: Lantern Harbor" in about and "Fog never lifts." in about
    assert "Its characters: Old Tom" in about and "The lantern debt (narrator)" in about
    stored = creator.load(cur.creators, iv["id"])
    assert about in creator.question_prompt(stored, creator_kinds.CHARACTER, creator_kinds.CHARACTER.aspect("name"))
    for k, v in (("name", "Jory Pike"), ("role", "an apprentice")):
        creator.set_value(stored, creator_kinds.CHARACTER.aspect(k), v, "yours")
    files = creator_kinds.CHARACTER.generate(stored, cur)
    assert files["_context"] == {"world_id": world.id}
    out = run(creator_kinds.CHARACTER.do_import(files, cur))
    assert ne_world(ne, cur, world.id).cast == [tom.id, out["card_id"]]
    with pytest.raises(HTTPException) as e:
        run(main.start_interview(InterviewStart(kind="character", world_id="nope"), cur=cur))
    assert e.value.status_code == 404
    ne.down = True                                                            # narrative_engine down: says so
    with pytest.raises(HTTPException) as e:
        run(main.start_interview(InterviewStart(kind="character", world_id=world.id), cur=cur))
    assert e.value.status_code == 503


# --------------------------------------------------------------------------
# A player character
# --------------------------------------------------------------------------
def test_a_player_character_becomes_a_persona(cur, narrative_engine):
    iv = _answered("player_character", name="Wren Hale", pronouns="she/her", title="Cartographer", age="Twenty-six",
                   appearance="Ink-stained fingers, a sailor's coat", personality="Curious and stubborn",
                   background="Grew up in the river towns.", abilities="Reads currents and old maps",
                   secrets=["Her sister drowned in this bay."], writing_style="First person, terse",
                   control="Small actions only")
    files = creator_kinds.PLAYER.generate(iv, cur)
    assert files["persona.json"]["spec"] == "whimsy_persona"
    p = persona_io.parse(files["persona.json"])[0]
    assert (p.name, p.title, p.age, p.writing_style) == ("Wren Hale", "Cartographer", "Twenty-six", "First person, terse")
    assert [s.text for s in p.secrets] == ["Her sister drowned in this bay."]
    assert (p.control.actions, p.control.dialogue, p.control.thoughts) == (True, False, False)
    assert maybe(creator_kinds.PLAYER.check(files, cur))["warnings"] == []
    out = run(creator_kinds.PLAYER.do_import(files, cur))
    saved = narrative_engine.store("players", cur.project)[out["persona_id"]]
    assert saved["name"] == "Wren Hale" and out["open"] == f"#/personas/{out['persona_id']}"
    assert "You already have a persona called Wren Hale" in maybe(creator_kinds.PLAYER.check(files, cur))["warnings"][0]


def test_both_kinds_are_offered():
    kinds = {k["name"]: k for k in run(main.creator_kinds(cur=None))}
    assert kinds["character"]["required"] == 7 and kinds["player_character"]["required"] == 7
    assert creator_kinds.CHARACTER.aspect("agency").choices == list(creator_kinds.AGENCY)


# --------------------------------------------------------------------------
# A world (#64)
# --------------------------------------------------------------------------
HARBOR = dict(name="Lantern Harbor", premise="A fog-bound harbour town where lanterns hold memories.",
              tone="Cosy mystery", rules=["Fog never lifts", "Lanterns hold the memories of the drowned"],
              narration="Close third person, slow and sensory.", era="Lamps and sail",
              places=["The pier: old and creaking", "The lighthouse: Mara's home"],
              cast=["Mara Vell - lamplighter - dry and private", "Old Tom - ferryman - gruff, honest"],
              lore=["The sea wall: forty lanterns, one for each drowned sailor",
                    "The crest: a gull on blue — family"],
              secrets=["The lantern debt: Mara bargained with the sea for her brother — known by Mara",
                       "The forty-first lantern: one lantern belongs to someone not yet drowned — hidden until found",
                       "The plan: the sea wants Tom next"],
              factions=["The Lamplighters: keepers of the wall"], relationships="With numbers too")


def test_a_world_becomes_a_seed_pack_with_who_knows_what(cur):
    files = creator_kinds.WORLD.generate(_answered("world", **HARBOR), cur)
    assert set(files) == {"world.json", "characters/mara_vell.json", "characters/old_tom.json"}
    w = files["world.json"]
    assert w["name"] == "Lantern Harbor" and w["id"].startswith("lantern_harbor_")
    assert w["rules"] == HARBOR["rules"] and w["relationship_mode"] == "numeric"
    assert w["narrator_guidance"] == "Close third person, slow and sensory.\nTone: Cosy mystery."
    assert w["cast"] == ["mara_vell", "old_tom"]
    vis = {e["title"]: (e["visibility"], e["access"]) for e in w["lore"]}
    assert vis["The pier"] == ("public", []) and vis["The Lamplighters"] == ("public", [])
    assert vis["The crest"] == ("family", [])
    assert vis["The lantern debt"] == ("restricted", ["mara_vell"])          # "Mara" is Mara Vell
    assert vis["The forty-first lantern"] == ("undiscovered", [])
    assert vis["The plan"] == ("narrator", [])                               # a secret nobody was named for
    assert files["characters/mara_vell.json"]["description"] == "Role: lamplighter.\n\ndry and private"


def _sent_pack(ne) -> dict:
    """The world.json of the last seed pack sent to narrative_engine."""
    import io
    import json
    import zipfile
    req = ne.calls("POST", "/imports/seed-pack")[-1]
    with zipfile.ZipFile(io.BytesIO(req.content)) as z:
        assert sorted(z.namelist()) == ["characters/mara_vell.json", "characters/old_tom.json", "world.json"]
        return json.loads(z.read("world.json"))


def test_a_world_checks_and_imports_as_a_seed_pack_in_narrative_engine(cur, narrative_engine):
    ne = narrative_engine
    files = creator_kinds.WORLD.generate(_answered("world", **HARBOR), cur)
    rep = maybe(creator_kinds.WORLD.check(files, cur))
    assert rep["warnings"] == []
    assert rep["summary"] == "Lantern Harbor: 2 characters, 8 notes (4 hidden)"
    check = ne.calls("POST", "/imports/seed-pack")
    assert len(check) == 1 and check[0].url.params.get("dry_run") == "true"     # the check is a dry run there
    assert ne.store("worlds", cur.project) == {}
    assert _sent_pack(ne) == files["world.json"]
    out = run(creator_kinds.WORLD.do_import(files, cur))
    assert "dry_run" not in ne.calls("POST", "/imports/seed-pack")[-1].url.params
    assert out["open"] == f"#/worlds/{out['world_id']}" and out["label"] == "Lantern Harbor"
    assert out["world_id"] in ne.store("worlds", cur.project)
    # A second world of the same name is its own (its own seed id), not a quiet re-import of the first.
    again = run(creator_kinds.WORLD.do_import(creator_kinds.WORLD.generate(_answered("world", **HARBOR), cur), cur))
    assert again["world_id"] != out["world_id"] and len(ne.store("worlds", cur.project)) == 2


def test_narrative_engine_down_or_refusing_says_so(cur, narrative_engine):
    files = creator_kinds.WORLD.generate(_answered("world", **HARBOR), cur)
    narrative_engine.down = True
    with pytest.raises(creator.CreatorError) as e:
        run(creator_kinds.WORLD.do_import(files, cur))
    assert "story engine" in str(e.value).lower()
    narrative_engine.down = False
    with pytest.raises(creator.CreatorError) as e:                            # refused: its reason, as it gave it
        run(creator_kinds.WORLD.do_import({"characters/x.json": {"id": "x"}}, cur))
    assert "no world.json" in str(e.value)


def test_a_fact_known_by_someone_not_in_the_cast_is_reported(cur):
    files = creator_kinds.WORLD.generate(_answered("world", name="Small", cast=["Ada - keeper - kind"],
                                                   secrets=["The key: under the mat — known by Bob"]), cur)
    assert any("access names bob" in w for w in maybe(creator_kinds.WORLD.check(files, cur))["warnings"])


def test_a_knower_may_be_named_shorter(cur):
    # The first live run: "known by The Abbess, Captain Marrow" for The Abbess of the Spire and
    # Captain Ilse Marrow was reported as two people not in the cast.
    files = creator_kinds.WORLD.generate(_answered(
        "world", name="Saltmarch", cast=["Captain Ilse Marrow - watch captain - strict",
                                         "The Abbess of the Spire - rations water - stern", "Ilse Fenn - tidecaller - young"],
        secrets=["The cistern: hidden under the spire — known by The Abbess, Captain Marrow",
                 "The bell: cracked — known by Ilse"]), cur)
    vis = {e["title"]: e["access"] for e in files["world.json"]["lore"]}
    assert vis["The cistern"] == ["the_abbess_of_the_spire", "captain_ilse_marrow"]
    assert vis["The bell"] == ["ilse"]                                     # two Ilses: nobody in particular
    assert any("access names ilse" in w for w in maybe(creator_kinds.WORLD.check(files, cur))["warnings"])



# --------------------------------------------------------------------------
# A campaign (#65)
# --------------------------------------------------------------------------
def _harbor(cur):
    from tests.ne_helpers import NOW
    ne = NOW["ne"]
    mara, tom = CharacterCard(name="Mara Vell"), CharacterCard(name="Old Tom")
    for c in (mara, tom):
        ne.put_card(cur.project, c)
    world = World(name="Lantern Harbor", cast=[mara.id, tom.id], lore=[
        LorebookEntry(id="sea_wall", name="The sea wall", content="Forty lanterns."),
        LorebookEntry(id="lantern_debt", name="The lantern debt", content="Mara owes the sea.", visibility="narrator"),
        LorebookEntry(id="forty_first", name="The forty-first lantern", content="Not yet lit.", visibility="undiscovered")])
    put_world(ne, cur, world)
    wren = Persona(name="Wren Hale")
    put_persona(ne, cur, wren)
    return world, mara, tom, wren


def _campaign_interview(cur, world, **values):
    iv = creator.load(cur.creators, run(main.start_interview(InterviewStart(kind="campaign", world_id=world.id),
                                                              cur=cur))["id"])
    for key, v in values.items():
        assert creator.set_value(iv, creator_kinds.CAMPAIGN.aspect(key), v, "yours"), key
    return iv


ARRIVAL = dict(player="Wren", hook="A cartographer arrives to map a bay that keeps its dead.",
               start_place="The pier", start_time="Late autumn, dusk", present=["Mara", "Old Tom", "Harbourmaster Bell"],
               opening="The ferry bumps the pier. Fog swallows the lamps.",
               relations=["Mara - hasn't met you - wary of strangers", "Old Tom - has met you - paid in stories"],
               known=["The sea wall"], hidden=["The forty-first lantern", "The drowned map: an old chart that moves — known by Old Tom"],
               new_people=["Jory Pike - apprentice - eager"], setup="Tom saw the wreck.", note="Try asking about the lanterns.",
               core_ai="Mara", buttons=["Fog rolls in: the fog thickens and something moves in it"], name="Arrival")


def test_a_campaign_needs_a_world_and_knows_who_you_could_play(cur):
    with pytest.raises(HTTPException) as e:
        run(main.start_interview(InterviewStart(kind="campaign"), cur=cur))
    assert e.value.status_code == 400 and "world" in e.value.detail
    world, *_ = _harbor(cur)
    iv = run(main.start_interview(InterviewStart(kind="campaign", world_id=world.id), cur=cur))
    assert "The user's player characters: Wren Hale" in iv["context"]["about"]


def test_a_campaign_becomes_a_scenario_with_ids_from_the_world(cur, narrative_engine):
    world, mara, tom, wren = _harbor(cur)
    files = maybe(creator_kinds.CAMPAIGN.generate(_campaign_interview(cur, world, **ARRIVAL), cur))
    sc = files["scenario.json"]
    assert (sc["name"], sc["world_id"], sc["persona_id"]) == ("Arrival", world.id, wren.id)   # "Wren" is Wren Hale
    assert (sc["start_location"], sc["start_date"]) == ("The pier", "Late autumn, dusk")
    assert sc["cast"] == [mara.id, tom.id]                                     # shortened names resolved
    assert [p["name"] for p in sc["people"]] == ["Harbourmaster Bell", "Jory Pike"]
    st = sc["initial_state"]
    assert st["relationships"] == {mara.id: {"has_met": False, "note": "wary of strangers"},
                                   tom.id: {"has_met": True, "note": "paid in stories"}}
    assert st["discovered_secret_ids"] == ["sea_wall"]
    assert st["undiscovered_secret_ids"] == ["forty_first", "the_drowned_map"]
    new = sc["lore"][0]
    assert (new["id"], new["visibility"], new["access"]) == ("the_drowned_map", "undiscovered", [tom.id])
    assert [(o["kind"], o["text"]) for o in sc["opening"]] == [
        ("narrator", ARRIVAL["opening"]), ("note_user", ARRIVAL["note"]), ("note_ai", ARRIVAL["setup"])]
    assert sc["scene_beats"][0]["label"] == "Fog rolls in"
    assert files["_context"]["core_ai"] == mara.id
    rep = maybe(creator_kinds.CAMPAIGN.check(files, cur))
    assert rep["warnings"] == ["Harbourmaster Bell isn't in Lantern Harbor's cast: they join as someone met there, "
                               "not a side character."]
    assert rep["summary"] == "Arrival: starts at The pier, Late autumn, dusk"
    assert narrative_engine.store("scenarios", cur.project) == {}            # nothing saved by a check


def test_a_campaign_played_as_one_of_the_cast_leaves_them_out_of_it(cur, narrative_engine):
    from services import adopt
    world, mara, tom, wren = _harbor(cur)
    me = run(adopt.adopt(cur, mara.id))
    files = maybe(creator_kinds.CAMPAIGN.generate(_campaign_interview(cur, world, **{**ARRIVAL, "player": "Mara Vell"}), cur))
    sc = files["scenario.json"]
    assert sc["persona_id"] == me.id and sc["cast"] == sc["members"] == [tom.id]
    assert list(sc["initial_state"]["relationships"]) == [tom.id]
    assert "Mara" not in " ".join(p["name"] for p in sc["people"])
    assert files["_context"]["core_ai"] == ""
    assert "Mara Vell is who you play, so they can't be the core AI: left out." in files["_context"]["notes"]


def test_import_starts_the_campaign_with_its_core_ai(cur, narrative_engine):
    ne = narrative_engine
    world, mara, tom, wren = _harbor(cur)
    files = maybe(creator_kinds.CAMPAIGN.generate(_campaign_interview(cur, world, **ARRIVAL), cur))
    out = run(creator_kinds.CAMPAIGN.do_import(files, cur))
    scenario = ne.store("scenarios", cur.project)[out["scenario_id"]]
    assert (scenario["name"], scenario["world_id"], scenario["player_id"]) == ("Arrival", world.id, wren.id)
    assert scenario["cast"] == [mara.id, tom.id] and scenario["start_location"] == "The pier"
    assert scenario["initial_state"]["undiscovered_secret_ids"] == ["forty_first", "the_drowned_map"]
    camp = ne.campaigns.store(cur.project)[out["campaign_id"]]
    assert out["open"] == f"#/campaign/{out['campaign_id']}" and camp["campaign"]["name"] == "Arrival"
    assert (camp["campaign"]["scenario_id"], camp["campaign"]["player_id"]) == (out["scenario_id"], wren.id)
    core = [m for m in camp["state"]["cast"].values() if m["tier"] == "core" and m["role"] != "player"]
    assert [m["template_id"] for m in core] == [mara.id]                         # the core AI, by her card
    assert ne.chat_settings[cur.project]["default_player_id"] == wren.id      # none was in use: Wren is now


def test_a_campaign_that_does_not_start_leaves_its_scenario_and_says_where(cur, narrative_engine):
    world, mara, tom, wren = _harbor(cur)
    files = maybe(creator_kinds.CAMPAIGN.generate(_campaign_interview(cur, world, **ARRIVAL), cur))
    import httpx

    def refuse(req):                                                          # e.g. Wren deleted meanwhile
        if req.method == "POST" and req.url.path.endswith("/campaigns"):
            return httpx.Response(400, json={"type": "urn:narrative-engine:problem:refused",
                                             "detail": "player_id names no player character"})
    narrative_engine.answer = refuse
    with pytest.raises(creator.CreatorError) as e:
        run(creator_kinds.CAMPAIGN.do_import(files, cur))
    assert str(e.value) == ("the story didn't start: player_id names no player character. Its campaign, Arrival, "
                            "is on the Campaigns page to start it from")
    assert [s_["name"] for s_ in narrative_engine.store("scenarios", cur.project).values()] == ["Arrival"]


def test_without_a_player_character_import_says_what_to_do(cur):
    world, *_ = _harbor(cur)
    files = maybe(creator_kinds.CAMPAIGN.generate(_campaign_interview(cur, world, player="Somebody New", hook="x",
                                                                      core_ai="Old Tom"), cur))
    warnings = maybe(creator_kinds.CAMPAIGN.check(files, cur))["warnings"]
    assert any("No player character called Somebody New" in w for w in warnings)
    assert any("Old Tom can only be the core AI if they're in the opening scene" in w for w in warnings)
    with pytest.raises(creator.CreatorError) as e:
        run(creator_kinds.CAMPAIGN.do_import(files, cur))
    assert "say who you play" in str(e.value)


# --------------------------------------------------------------------------
# Import again after a failure, and twice at once (S-9's review)
# --------------------------------------------------------------------------
def _refuse(narrative_engine, method: str, path_end: str, times: int = 1):
    """narrative_engine refuses the next `times` requests to `path_end`."""
    import httpx
    left = [times]

    def answer(req):
        if req.method == method and req.url.path.endswith(path_end) and left[0] > 0:
            left[0] -= 1
            return httpx.Response(400, json={"type": "urn:narrative-engine:problem:refused", "detail": "not now"})
    narrative_engine.answer = answer


def test_a_campaign_imported_again_after_a_failure_reuses_its_scenario(cur, narrative_engine):
    world, mara, tom, wren = _harbor(cur)
    files = maybe(creator_kinds.CAMPAIGN.generate(_campaign_interview(cur, world, **ARRIVAL), cur))
    _refuse(narrative_engine, "POST", "/campaigns")
    with pytest.raises(creator.CreatorError):
        run(creator_kinds.CAMPAIGN.do_import(files, cur))
    out = run(creator_kinds.CAMPAIGN.do_import(files, cur))
    assert list(narrative_engine.store("scenarios", cur.project)) == [out["scenario_id"]]     # one, not two
    assert out["campaign_id"] in narrative_engine.campaigns.store(cur.project)


def test_joining_the_world_failing_still_says_the_scenario_is_in_presets(cur, narrative_engine):
    world, *_ = _harbor(cur)
    files = maybe(creator_kinds.CAMPAIGN.generate(_campaign_interview(cur, world, **ARRIVAL), cur))
    _refuse(narrative_engine, "GET", f"/worlds/{world.id}")             # the members already in its cast: read only
    with pytest.raises(creator.CreatorError) as e:
        run(creator_kinds.CAMPAIGN.do_import(files, cur))
    assert "Arrival, is on the Campaigns page" in str(e.value)


def test_a_character_imported_again_after_a_failure_is_made_once(cur, narrative_engine):
    ne = narrative_engine
    world = World(name="Lantern Harbor")
    put_world(ne, cur, world)
    iv = _answered("character", name="Jory Pike", role="an apprentice")
    iv.context = {"world_id": world.id}
    files = creator_kinds.CHARACTER.generate(iv, cur)
    _refuse(ne, "PUT", f"/worlds/{world.id}")
    with pytest.raises(creator.CreatorError):
        run(creator_kinds.CHARACTER.do_import(files, cur))
    out = run(creator_kinds.CHARACTER.do_import(files, cur))
    assert list(ne.templates[cur.project]) == [out["card_id"]]
    assert ne_world(ne, cur, world.id).cast == [out["card_id"]]


def test_import_twice_at_once_imports_once(cur, narrative_engine):
    iv = _answered("character", name="Jory Pike", role="an apprentice")
    iv.result, iv.status = {"files": creator_kinds.CHARACTER.generate(iv, cur), "report": {}}, "generated"
    creator.save(cur.creators, iv)

    async def both():
        return await asyncio.gather(main.import_interview(iv.id, cur=cur), main.import_interview(iv.id, cur=cur))
    a, b = run(both())
    assert a["imported"]["card_id"] == b["imported"]["card_id"]
    assert len(narrative_engine.templates[cur.project]) == 1


def test_a_failed_import_keeps_what_it_made_for_the_next_try(cur, narrative_engine):
    world, *_ = _harbor(cur)
    stored = _campaign_interview(cur, world, **ARRIVAL)
    stored.result = {"files": maybe(creator_kinds.CAMPAIGN.generate(stored, cur)), "report": {}}
    stored.status = "generated"
    creator.save(cur.creators, stored)
    _refuse(narrative_engine, "POST", "/campaigns")
    with pytest.raises(HTTPException):
        run(main.import_interview(stored.id, cur=cur))
    kept = creator.load(cur.creators, stored.id)
    assert kept.status == "generated" and kept.result["files"]["_made"]["scenario_id"]
    view = run(main.import_interview(stored.id, cur=cur))
    assert view["status"] == "imported" and len(narrative_engine.store("scenarios", cur.project)) == 1
