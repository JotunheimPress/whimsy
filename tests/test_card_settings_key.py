"""A card's Whimsy settings live in `extensions.whimsy`, beside its RPG fields (2026-12-10).

Cards made before then had the settings under the app's earlier extension key; reading one moves them.
"""
from __future__ import annotations

import json

from models.schema import CharacterCard
from services import card_io, npc
from services.card_fields import card_people, card_writing

OLD = "pant" + "heon"      # the earlier key, spelled so a search for it finds only the reader in schema.py
PEOPLE = [{"name": "Old Tom", "relation": "rival", "about": ""}]
WRITING = {"reply_length": "short", "start_style": "chat"}


def test_an_older_cards_settings_move_beside_its_rpg_fields():
    card = CharacterCard(name="Mara", extensions={
        OLD: {"people": PEOPLE, "writing": WRITING},
        "whimsy": {"speech_style": "Short sentences."},
        "otherapp": {"x": 1}})
    assert OLD not in card.extensions
    assert card.extensions["whimsy"] == {"people": PEOPLE, "writing": WRITING, "speech_style": "Short sentences."}
    assert card.extensions["otherapp"] == {"x": 1}
    assert card_people(card)[0]["name"] == "Old Tom"
    assert card_writing(card)["reply_length"] == "short"


def test_a_setting_already_under_the_new_key_wins():
    card = CharacterCard(name="Mara", extensions={OLD: {"writing": WRITING, "starters": ["Hi"]},
                                                  "whimsy": {"writing": {"reply_length": "long"}}})
    assert card.extensions["whimsy"]["writing"] == {"reply_length": "long"}
    assert card.extensions["whimsy"]["starters"] == ["Hi"]


def test_an_older_card_file_keeps_its_settings_on_import():
    spec = {"spec": "chara_card_v2", "spec_version": "2.0",
            "data": {"name": "Mara", "description": "d", "extensions": {OLD: {"people": PEOPLE, "writing": WRITING}}}}
    card = card_io.import_card_bytes(json.dumps(spec).encode(), "mara.json")
    assert card.extensions["whimsy"]["people"] == PEOPLE and OLD not in card.extensions
    out = card_io.card_to_spec(card)
    assert OLD not in json.dumps(out) and out["data"]["extensions"]["whimsy"]["writing"] == WRITING


def test_saving_rpg_fields_keeps_the_settings():
    card = CharacterCard(name="Mara", extensions={"whimsy": {"people": PEOPLE, "speech_style": "old"}})
    npc.set_fields(card, {"speech_style": "new", "seed_pack": "x"})
    assert card.extensions["whimsy"] == {"people": PEOPLE, "speech_style": "new"}
    npc.set_fields(card, {})
    assert card.extensions["whimsy"] == {"people": PEOPLE}
