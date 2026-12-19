"""Expression sprites are gone (2026-11-16): a card whose picture was a sprite keeps it as
its portrait, and the sprite fields drop the next time it is written.

    .venv/bin/python -m pytest -q tests/test_no_sprites.py
"""
from __future__ import annotations

import json

import pytest

from models.schema import CharacterCard

SPRITES = {"neutral": "TkVV", "joy": "Sk9Z", "sad": "U0FE"}
OLD_KEYS = ("expressions", "expr_from_upload", "expr_denoise", "expr_kontext",
            "expr_checkpoint", "portrait_source", "portrait_sprite")


def _old_card(**fields) -> dict:
    """A card as the app wrote it before sprites were removed."""
    data = CharacterCard(name="Wanda").model_dump()
    data.update({"expressions": SPRITES, "expr_denoise": 0.4, "expr_kontext": True,
                 "expr_checkpoint": "flux", "portrait_source": "", "portrait_sprite": "neutral"})
    data.update(fields)
    return data


@pytest.mark.parametrize("fields, image", [
    ({"image": None}, SPRITES["neutral"]),                                   # automatic: the neutral sprite
    ({"image": None, "portrait_source": "sprite", "portrait_sprite": "joy"}, SPRITES["joy"]),
    ({"image": "VVBM", "portrait_source": "sprite", "portrait_sprite": "sad"}, SPRITES["sad"]),
    ({"image": "VVBM", "portrait_source": ""}, "VVBM"),                      # the upload was showing
    ({"image": "VVBM", "portrait_source": "image"}, "VVBM"),
    ({"image": None, "expressions": {"joy": "Sk9Z"}}, "Sk9Z"),               # no neutral: any one
])
def test_the_picture_a_card_showed_becomes_its_portrait(fields, image):
    assert CharacterCard.model_validate(_old_card(**fields)).image == image


def test_the_sprite_fields_drop_on_the_next_save():
    raw = json.loads(CharacterCard.model_validate(_old_card(image=None)).model_dump_json())
    assert raw["image"] == SPRITES["neutral"]
    assert not any(k in raw for k in OLD_KEYS)
    # and it still loads the same afterwards
    assert CharacterCard.model_validate(raw).image == SPRITES["neutral"]


def test_a_card_without_sprites_is_untouched():
    card = CharacterCard(name="Iris")
    assert card.image is None
    assert CharacterCard(**{**card.model_dump(), "expressions": {}}).image is None
