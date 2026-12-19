"""Persona character (RPG_PLAN phase 2): persona JSON import and export, and the caps a save cleans to.
What the fields do in a prompt is narrative_engine's (S-12).

    .venv/bin/python -m pytest -q tests/test_persona_character.py
"""
from __future__ import annotations

import json

import pytest

from models.schema import Persona, PersonaControl
from services import card_fields as pb
from services import persona_io

SECRET = "Brian may be the Pendragon Heir"

# The persona seed from ../haldon_rpg_implementation_prompt.md, as written there.
BRIEF_SEED = {
    "schema_version": 1, "id": "brian_halden", "name": "Brian Merlin Halden",
    "role": "player_character", "world_id": "haldon_legacy", "birth_year": 1977,
    "origin": "American", "family": "House Halden",
    "appearance": {"height": "6 ft 3 in", "build": "Tall, rugged, athletic, broad-shouldered",
                   "hair": "Dark, thick, slightly unruly", "eyes": "Striking vivid blue; Nimue's Gaze",
                   "expression": "Kind, thoughtful, approachable",
                   "portrait": "assets/portraits/brian_halden.png"},
    "personality": ["Kind", "Independent", "Protective", "Curious", "Quietly confident", "Unpretentious"],
    "background": "Eldest son of Nathaniel and Vivienne Halden.",
    "magic": {"inheritance": "Sovereign Gift", "potential": "Exceptional",
              "abilities": ["Instinctive spellcraft", "Limited wandless magic"],
              "limitations": "Requires discipline and effort; does not override fundamental magical laws."},
    "secrets": ["haldens_true_ancestry", "possible_pendragon_heir"],
    "control": {"owned_by": "human_player", "ai_may_control_actions": False,
                "ai_may_control_dialogue": False, "ai_may_control_thoughts": False},
}


def _brian(**kw) -> Persona:
    base = dict(name="Brian", age="17", origin="Boston", family="House Halden",
                personality="Kind, protective", abilities="Instinctive spellcraft",
                limitations="Needs focus", secrets=[{"id": "heir", "text": SECRET}])
    return Persona(**{**base, **kw})


# ---- import / export --------------------------------------------------------------

def test_the_briefs_seed_imports():
    [p] = persona_io.parse(BRIEF_SEED)
    assert p.name == "Brian Merlin Halden" and p.id != "brian_halden"
    assert p.age == "Born 1977" and p.origin == "American" and p.family == "House Halden"
    assert p.personality.startswith("Kind, Independent")
    assert p.abilities == ("Sovereign Gift (exceptional potential): Instinctive spellcraft, "
                           "Limited wandless magic")
    assert p.limitations.startswith("Requires discipline")
    assert "Dark, thick, slightly unruly hair; Striking vivid blue eyes; Nimue's Gaze" in p.appearance
    assert len(p.appearance) <= pb.APPEARANCE_CHARS
    assert [s.id for s in p.secrets] == ["haldens_true_ancestry", "possible_pendragon_heir"]
    assert all(s.text == "" for s in p.secrets)
    assert p.control == PersonaControl()
    # What Whimsy doesn't use is kept, not lost.
    assert p.extra["world_id"] == "haldon_legacy" and p.extra["role"] == "player_character"
    assert p.extra["appearance"]["portrait"] == "assets/portraits/brian_halden.png"
    assert p.extra["control"] == {"owned_by": "human_player"}


def test_export_round_trips_and_can_leave_secrets_out():
    p = _brian(control={"dialogue": True}, guard=True, extra={"world_id": "w"})
    file = json.loads(json.dumps(persona_io.export(p)))
    assert file["spec"] == "whimsy_persona" and "id" not in file["data"]
    [back] = persona_io.parse(file)
    same = lambda x: x.model_dump(exclude={"id", "is_default"})  # noqa: E731
    assert same(back) == same(p)
    assert persona_io.export(p, secrets=False)["data"]["secrets"] == []


def test_sillytavern_persona_backup_imports_each_persona():
    found = persona_io.parse({"personas": {"a.png": "Ann", "b.png": "Bo"},
                              "persona_descriptions": {"a.png": {"description": "A sailor", "position": 0}}})
    assert [p.name for p in found] == ["Ann", "Bo"]
    assert found[0].description == "A sailor"
    assert found[0].extra["sillytavern"] == {"avatar": "a.png", "position": 0}


def test_a_file_without_a_persona_is_refused():
    with pytest.raises(ValueError):
        persona_io.parse({"title": "nothing here"})
    with pytest.raises(ValueError):
        persona_io.parse(["Ann"])


def test_clean_caps_fields_and_tidies_secrets():
    d = persona_io.clean({"age": "x" * 500, "personality": ["Kind", " ", "Brave"],
                          "secrets": ["possible heir", "the_id", {"text": ""}, {"id": "the_id", "text": "dup"}]
                          + [f"s{i}" for i in range(20)],
                          "control": {"actions": 1, "bogus": True}})
    assert len(d["age"]) == pb.PERSONA_SHORT_CHARS and d["personality"] == "Kind, Brave"
    assert d["secrets"][0]["text"] == "possible heir" and d["secrets"][1] == {"id": "the_id", "text": ""}
    assert len(d["secrets"]) == pb.PERSONA_SECRET_MAX
    assert d["control"] == {"actions": True, "dialogue": False, "thoughts": False}
