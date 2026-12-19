"""A card <-> a narrative_engine template (services/card_template.py, WHIMSY_SERVICES_PLAN.md S-4).

Round trips lose nothing, and the mapping agrees with narrative_engine's own (`campaign/convert`,
`campaign/adventure`) when the sibling checkout is there.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from models.schema import CharacterBook, CharacterCard, LorebookEntry
from services import card_io, card_template as ct

NE = Path(__file__).resolve().parents[2] / "narrative_engine"


def _png() -> str:
    import base64
    import io

    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (2, 2), "red").save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def rich() -> CharacterCard:
    book = CharacterBook(name="Mara's book", scan_depth=6, token_budget=900, extensions={"st": 1}, entries=[
        LorebookEntry(id="vow", keys=["vow"], content="She swore it at nine.", min_stage="Friend",
                      visibility="narrator", access=["tom"], tags=["past"], priority=40, position="after_char",
                      extensions={"_card": {"weird": True}, "depth": 4}),
        LorebookEntry(id="pier", name="The pier", content="Rotten boards.", constant=True)])
    return CharacterCard(
        name="Mara Vell", pronouns="she/her", description="The lamplighter.", personality="Dry.",
        scenario="The pier at dusk.", first_mes="Late again.", mes_example="<START>\n{{char}}: Hm.",
        creator_notes="notes", system_prompt="sys", post_history_instructions="Short sentences.",
        alternate_greetings=["Evening."], tags=["harbor"], creator="me", character_version="2",
        nickname="Lamp", group_only_greetings=["All of you."], appearance="Grey coat.", power_dynamic=20,
        social_acceptance=70, image=_png(), character_book=book,
        extensions={"whimsy": {"speech_style": "Clipped.", "goals": ["Keep the lights"], "secret_ids": ["vow"],
                               "aliases": ["The Lamplighter"], "groups": ["family"], "role": "keeper",
                               "agency": {"can_initiate_scenes": True, "can_disagree_with_player": False,
                                          "omniscient": False},
                               "relationships": [{"character_id": "tom", "type": "friend",
                                                  "initial_attitude": "warm"}],
                               "seed_id": "mara",
                               "people": [{"name": "Jory Pike", "relation": "apprentice", "about": "Eager."}],
                               "writing": {"reply_length": "short", "start_style": "chat"},
                               "starters": ["Hi"], "scene_beats": [{"label": "Storm"}]},
                    "talkativeness": 0.5})


def test_a_card_comes_back_as_it_went():
    card = rich()
    back = ct.from_template(ct.to_template(card))
    assert back.model_dump() == card.model_dump()


def test_a_plain_card_comes_back_without_extras():
    card = CharacterCard(name="Ann")
    t = ct.to_template(card)
    assert "extensions" not in t["extra"]["card"] and "book" not in t["extra"]
    assert ct.from_template(t).model_dump() == card.model_dump()


def test_a_save_keeps_what_whimsy_does_not_model():
    base = ct.to_template(rich())
    base["extra"]["card"]["unmapped"]["odd_key"] = 7
    base["extra"]["other_app"] = {"x": 1}
    card = ct.from_template(base)
    card.description = "Changed."
    t = ct.to_template(card, base)
    assert t["extra"]["card"]["unmapped"]["odd_key"] == 7 and t["extra"]["other_app"] == {"x": 1}
    assert t["description"] == "Changed."


def test_the_default_agency_adds_nothing_to_the_card():
    t = ct.to_template(CharacterCard(name="Ann"))
    t["agency"] = {"can_initiate_scenes": True, "can_disagree_with_player": True, "omniscient": False}
    assert ct.from_template(t).extensions == {}


@pytest.fixture
def ne():
    if not (NE / "campaign" / "convert.py").exists():
        pytest.skip("no narrative_engine checkout beside this one")
    sys.path.insert(0, str(NE))
    try:
        from campaign import adventure, convert
        from campaign.models import Template
        yield convert, adventure, Template
    finally:
        sys.path.remove(str(NE))


def _same(mine: dict, theirs: dict) -> None:
    for k in ("name", "pronouns", "description", "personality", "example_dialogue", "first_line", "people",
              "speech_style", "goals", "secret_ids", "aliases", "groups", "role", "agency", "relationships",
              "seed_id"):
        assert mine.get(k, theirs[k]) == theirs[k], k
    for a, b in zip(mine["lore"], theirs["lore"], strict=True):
        assert {k: v for k, v in a.items() if k != "extensions"} == {k: v for k, v in b.items() if k != "extensions"}
        assert a["extensions"] == b["extensions"]
    kept_mine = {k: v for k, v in mine["extra"]["card"].items() if k != "unmapped"}
    kept_theirs = {k: v for k, v in theirs["extra"]["card"].items() if k != "unmapped"}
    assert kept_mine == kept_theirs


def test_a_card_maps_as_narrative_engine_imports_it(ne):
    convert, _, Template = ne
    card = rich()
    spec = card_io.card_to_spec(card, 3)
    # What the V2/V3 format has no field for travels top-level, as narrative_engine's own export writes it.
    spec["data"].update({k: getattr(card, k) for k in ("pronouns", *ct.LOCAL)})
    theirs = convert.template_from_card(spec).model_dump(mode="json")
    mine = Template.model_validate(ct.to_template(card)).model_dump(mode="json")
    _same(mine, theirs)
    for k in ct.LOCAL:
        assert mine["extra"]["card"]["unmapped"][k] == getattr(card, k)


def test_a_template_reads_as_narrative_engine_exports_it(ne):
    convert, adventure, Template = ne
    t = Template.model_validate(ct.to_template(rich()))
    out = adventure.template_out(t)
    theirs = CharacterCard.model_validate(out)       # how an adventure pack's card is read (Whimsy's own shape)
    mine = ct.from_template(t.model_dump(mode="json"))
    assert {k: out[k] for k in ("pronouns", *ct.LOCAL)} == {k: getattr(mine, k) for k in ("pronouns", *ct.LOCAL)}
    assert out["image"] == mine.image
    skip = {"id", "created_at", "updated_at", "character_book", "extensions", "pronouns", *ct.LOCAL}
    assert {k: v for k, v in mine.model_dump().items() if k not in skip} == \
           {k: v for k, v in theirs.model_dump().items() if k not in skip}
    # A pack leaves lore extensions behind (adventure._lore_out, as Whimsy's own pack export); all else agrees.
    assert [e.model_dump(exclude={"extensions"}) for e in mine.character_book.entries] == \
           [e.model_dump(exclude={"extensions"}) for e in theirs.character_book.entries]
    assert mine.extensions["whimsy"] == theirs.extensions["whimsy"]
