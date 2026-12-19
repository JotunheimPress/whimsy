"""Helpers for tests that need this test's narrative_engine stand-in (conftest.FakeNE).

conftest is loaded by pytest under its own module name, so state shared with test modules lives here.
"""
from __future__ import annotations

NOW: dict = {}          # "ne": the running test's FakeNE (conftest's narrative_engine fixture sets it)


def put(cur, *items) -> None:
    """Put library items into this test's narrative_engine as the page's mappings write them: cards as
    templates, personas as player characters (one marked `is_default` is the one in use), worlds, and
    scenarios (presets)."""
    from models.schema import CharacterCard, Persona, RelationshipPreset, World
    from services import catalog

    ne, project = NOW["ne"], cur.project
    for item in items:
        if isinstance(item, CharacterCard):
            ne.put_card(project, item)
        elif isinstance(item, Persona):
            ne.store("players", project)[item.id] = {**catalog.persona_to_player(item), "project_id": project}
            if item.is_default:
                ne.chat_settings.setdefault(project, {})["default_player_id"] = item.id
        elif isinstance(item, World):
            ne.store("worlds", project)[item.id] = {**catalog.world_to_ne(item), "project_id": project}
        elif isinstance(item, RelationshipPreset):
            ne.store("scenarios", project)[item.id] = {**catalog.preset_to_scenario(item), "project_id": project}
        else:
            raise TypeError(f"not a library item: {type(item).__name__}")


def _card(name, **whimsy):
    from models.schema import CharacterCard
    from services import npc
    return npc.set_fields(CharacterCard(name=name, description=f"{name} is here."), whimsy)


def harbor_lore():
    from models.schema import LorebookEntry
    return [
        LorebookEntry(id="pier", name="The pier", keys=["pier"], content="Old and creaking.", priority=5),
        LorebookEntry(id="debt", name="The debt", keys=["debt", "lantern"], content="Mara owes the sea.",
                      visibility="narrator", priority=50),
        LorebookEntry(id="crest", name="The crest", keys=["crest"], content="A gull on blue.",
                      visibility="family", priority=20),
        LorebookEntry(id="vault", name="The vault", keys=["vault"], content="Under the lighthouse.",
                      visibility="undiscovered", access=["tom"], priority=40),
        LorebookEntry(id="fog", name="Fog", constant=True, content="It never lifts.", priority=1),
    ]


def ne_world(cur):
    """Lantern Harbor in this test's narrative_engine: Mara and Old Tom, the world with its lore, Wren to
    play, and the Arrival scenario. (world, persona, scenario, mara, tom)."""
    from models.schema import OpeningMessage, Persona, PersonaSecret, RelationshipPreset, World

    mara, tom = _card("Mara Vell", secret_ids=["debt"]), _card("Old Tom")
    world = World(name="Lantern Harbor", lore=harbor_lore(), cast=[mara.id, tom.id])
    persona = Persona(id="wren-" + cur.user.id, name="Wren",
                      secrets=[PersonaSecret(id="sister", text="Wren's sister drowned here.")])
    sc = RelationshipPreset(name="Arrival", world_id=world.id, start_date="Spring", start_location="The pier",
                            cast=[mara.id], initial_state={"undiscovered_secret_ids": ["vault"],
                                                           "relationships": {tom.id: {"has_met": False}}},
                            opening=[OpeningMessage(kind="narrator", text="The ferry docks."),
                                     OpeningMessage(kind="note_ai", text="Tom saw the wreck.")])
    put(cur, mara, tom, world, persona, sc)
    return world, persona, sc, mara, tom


def ne_chat(cur, card_id: str, preset_id: str = "") -> str:
    """A chat in this test's narrative_engine with a card already there (and its scenario): a persona to
    chat as if there is none, the chat started. Its id."""
    from models.schema import Persona

    ne, project = NOW["ne"], cur.project
    if not ne.store("players", project):
        put(cur, Persona(name="Eli", is_default=True))
    player = next(iter(ne.store("players", project)))
    ne.chat_settings.setdefault(project, {})["default_player_id"] = player
    return ne.chats.start(project, card_id, player, preset_id)["id"]
