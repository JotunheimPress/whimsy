"""Playing one of the cast (CLEAR_START_PLAN.md S-5): a persona made from a card, which remembers the card.

narrative_engine does the rest from the persona's `template_id`: while a player plays Corwin, the card he was made
from stays out of the cast, so there is one of him (its PLAY_AS_CAST_PLAN.md). The card is never changed.
"""
from __future__ import annotations

import re
from typing import Optional

from models.schema import CharacterCard, Persona

TOO_OLD = "The story engine needs an update before you can play one of the cast."


class CantPlay(Exception):
    """Why this one can't be played, for the page."""


def words(text: str, name: str) -> str:
    """A card's text as a persona's. `{{char}}` is them; `{{user}}` was whoever they talked to, who isn't the player
    any more."""
    text = re.sub(r"\{\{\s*char\s*\}\}", lambda _m: name, text or "", flags=re.I)
    return re.sub(r"\{\{\s*user\s*\}\}", "someone", text, flags=re.I)


def persona_from_card(card: CharacterCard, background: Optional[str] = None) -> Persona:
    """Name, pronouns, looks, personality and portrait from the card, and its description as the background, or
    `background` when the player wrote their own."""
    from services.persona_io import clean

    told = words(card.description, card.name) if background is None else background
    return Persona(**clean({"name": card.name, "pronouns": card.pronouns, "appearance": words(card.appearance, card.name),
                            "personality": words(card.personality, card.name), "background": told}),
                   image=card.image, template_id=card.id)


async def adopt(cur, card_id: str, background: Optional[str] = None) -> Persona:
    """The persona made from this card: the one there already is, as it is, or a new one."""
    from services import cards, catalog

    card = await cards.get(cur, card_id or "")
    if card is None:
        raise CantPlay("that cast member no longer exists")
    there = next((p for p in await catalog.personas(cur) if p.template_id == card.id), None)
    if there is not None:
        return there
    made = await catalog.save_persona(cur, persona_from_card(card, background), None, new=True)
    if made is None:
        raise CantPlay("the persona couldn't be saved")
    if made.template_id != card.id:                   # an older narrative_engine drops the field: there would be two of them
        await catalog.delete(cur, "player", made.id)
        raise CantPlay(TOO_OLD)
    return made
