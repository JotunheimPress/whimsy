"""Playing one of the cast (CLEAR_START_PLAN.md S-5), and **Copy as persona** on a profile: a persona made from a card,
which remembers the card.

narrative_engine does the rest from the persona's `template_id`: while a player plays Corwin, the card he was made
from stays out of the cast, so there is one of him (its PLAY_AS_CAST_PLAN.md). The card is never changed.
"""
from __future__ import annotations

import re
from typing import List, Optional, Tuple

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
    """Name, pronouns, age, looks, personality and portrait from the card, and its description as the background, or
    `background` when the player wrote their own."""
    from services.npc_looks import look_of
    from services.persona_io import clean

    told = words(card.description, card.name) if background is None else background
    return Persona(**clean({"name": card.name, "pronouns": card.pronouns, "age": look_of(card).get("age", ""),
                            "appearance": words(card.appearance, card.name),
                            "personality": words(card.personality, card.name), "background": told}),
                   image=card.image, template_id=card.id)


async def played(cur, persona_id: str) -> str:
    """The card this persona was made from, "" for none: in a story they play, that card isn't one of the cast."""
    from services import catalog

    stored = await catalog.raw(cur, "player", persona_id) if persona_id else None
    return str((stored or {}).get("template_id") or "")


def shortened(card: CharacterCard, made: Persona) -> List[str]:
    """Which of the card's texts didn't fit in the persona, by the persona editor's names for them."""
    def size(text: str) -> int:
        return len(" ".join(words(text, card.name).split()))

    return [label for label, was, now in (("Appearance", card.appearance, made.appearance),
                                          ("Personality", card.personality, made.personality),
                                          ("Background", card.description, made.background))
            if size(was) > size(now)]


async def _card(cur, card_id: str) -> CharacterCard:
    from services import cards

    card = await cards.get(cur, card_id or "")
    if card is None:
        raise CantPlay("that cast member no longer exists")
    return card


async def adopt(cur, card_id: str, background: Optional[str] = None) -> Persona:
    """The persona made from this card: the one there already is, as it is, or a new one."""
    from services import catalog

    card = await _card(cur, card_id)
    there = next((p for p in await catalog.personas(cur) if p.template_id == card.id), None)
    return there or await _save(cur, persona_from_card(card, background))


async def copy(cur, card_id: str, again: bool = False) -> Tuple[Optional[Persona], List[str]]:
    """(a new persona from this card, what was shortened to fit); (None, []) when the card has one already and `again`
    is False. A player's first persona is put in use, as the persona editor does."""
    from services import catalog

    card = await _card(cur, card_id)
    mine = await catalog.personas(cur)
    if not again and any(p.template_id == card.id for p in mine):
        return None, []
    p = persona_from_card(card)
    p.is_default = not mine
    made = await _save(cur, p)
    return made, shortened(card, made)


async def _save(cur, p: Persona) -> Persona:
    from services import catalog

    made = await catalog.save_persona(cur, p, None, new=True)
    if made is None:
        raise CantPlay("the persona couldn't be saved")
    if made.template_id != p.template_id:              # an older narrative_engine drops the field: there would be two of them
        await catalog.delete(cur, "player", made.id)
        raise CantPlay(TOO_OLD)
    return made
