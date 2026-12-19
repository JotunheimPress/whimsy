"""RPG phase 3, the data layer (RPG_PLAN.md): the lore and scenario fields, NPC fields on cards, and
atomic writes. The campaign store, worlds in main and seed pack import went with the engine (S-12).

    .venv/bin/python -m pytest -q tests/test_rpg_data_layer.py
"""
from __future__ import annotations

import os

import pytest

from models.schema import CharacterBook, CharacterCard, LorebookEntry, RelationshipPreset
from services import atomic, card_io, npc


# --------------------------------------------------------------------------
# Schema
# --------------------------------------------------------------------------
def test_lore_visibility_defaults_public_and_an_unknown_label_never_widens_access():
    assert LorebookEntry().visibility == "public"
    assert LorebookEntry(visibility="Family").visibility == "family"
    assert LorebookEntry(visibility="secret").visibility == "narrator"
    assert LorebookEntry().id != LorebookEntry().id


def test_records_written_before_phase_3_still_load():
    card = CharacterCard.model_validate({"name": "Old", "character_book": {"entries": [{"keys": ["a"], "content": "x"}]}})
    assert card.character_book.entries[0].visibility == "public"
    preset = RelationshipPreset.model_validate({"name": "Old scene"})
    assert preset.world_id == "" and preset.cast == [] and preset.initial_state == {}


def test_lore_fields_travel_in_the_entry_extensions_on_a_v2_export():
    entry = LorebookEntry(id="house", keys=["Halden"], content="c", visibility="narrator",
                          tags=["family"], access=["nimue"])
    card = CharacterCard(name="X", character_book=CharacterBook(entries=[entry]))
    spec = card_io.card_to_spec(card)
    out = spec["data"]["character_book"]["entries"][0]
    assert "id" not in out and "visibility" not in out           # the spec's id is a number
    assert out["extensions"]["whimsy"] == {"id": "house", "tags": ["family"],
                                           "visibility": "narrator", "access": ["nimue"]}
    back = card_io.card_from_spec(spec).character_book.entries[0]
    assert (back.id, back.visibility, back.tags, back.access) == ("house", "narrator", ["family"], ["nimue"])


def test_npc_fields_are_cleaned_into_extensions():
    card = npc.set_fields(CharacterCard(name="Nimue"), {
        "speech_style": "  Elegant,   measured ", "goals": ["Protect the lineage", "", "Protect the lineage"],
        "secret_ids": ["Covenants True Purpose"], "agency": {"omniscient": 1}, "junk": "dropped"})
    ext = card.extensions["whimsy"]
    assert ext == {"speech_style": "Elegant, measured", "goals": ["Protect the lineage"],
                   "secret_ids": ["covenants_true_purpose"],
                   "agency": {"can_initiate_scenes": True, "can_disagree_with_player": True,
                              "omniscient": True}}
    assert npc.fields(CharacterCard())["agency"]["omniscient"] is False


# --------------------------------------------------------------------------
# Atomic writes
# --------------------------------------------------------------------------
def test_atomic_write_replaces_whole_and_a_failed_write_keeps_the_old_file(tmp_path, monkeypatch):
    f = tmp_path / "a.json"
    atomic.write_text(f, "old")
    atomic.write_text(f, "new")
    assert f.read_text() == "new"

    def boom(*a):
        raise OSError("disk full")
    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        atomic.write_text(f, "half")
    assert f.read_text() == "new"
    assert [p.name for p in tmp_path.iterdir()] == ["a.json"]      # no temp file left
