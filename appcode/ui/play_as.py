"""Playing one of the cast: what the wizard lists and says, as plain Python (CLEAR_START_PLAN.md S-5; tests/test_adopt.py)."""
from __future__ import annotations

CAST = "cast:"                        # a "You play" choice that is a card, not a persona yet


def only_one(name: str, pronouns: str = "") -> str:
    """With no pronouns on the card their name is used, not a guess."""
    their, them = {"he": ("his", "him"), "she": ("her", "her"), "they": ("their", "them")}.get(
        str(pronouns or "").split("/")[0].strip().lower(), (f"{name}'s", ""))
    return (f"While you play {name}, {their} card stays out of the story, so there is only one "
            + (f"of {them}." if them else f"{name}."))


def choices(data: dict, world_id: str) -> tuple:
    """(personas, cast) for "You play" in this era, each `[(value, name)]`. Someone from the cast who has a persona is
    listed there, not twice."""
    people = data.get("personas") or []
    taken = {p.get("template_id") for p in people}
    era = next((w for w in data.get("worlds") or [] if w["id"] == world_id), {})
    return ([(p["id"], p["name"]) for p in people],
            [(CAST + c["id"], c["name"]) for c in era.get("people") or [] if c["id"] not in taken])


def start_as(shell: dict, card_id: str) -> str:
    """The address that opens the wizard with this card chosen, in the first era they are in; "" when in none."""
    me = next((c for c in shell.get("characters") or [] if c["id"] == card_id), {})
    return f"campaigns/start//{CAST}{card_id}" if me.get("worlds") else ""
