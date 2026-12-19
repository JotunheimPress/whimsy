"""A character's Looks, as npc_maker keeps them (PORTRAIT_PARITY_PLAN.md S-2, D-5): the optional fields a portrait
is drawn from, in the card's settings, `extensions.whimsy.look`, where npc_maker keeps them too (its
PORTRAIT_API_PLAN.md D-7). The same rules as npc_maker's `services/card_text.clean_look`, so a character edited in
either app reads the same. An older npc_maker card's `extensions.pantheon.look` is folded into `whimsy` by
CharacterCard's own validator; narrative_engine keeps `whimsy`'s settings and writes them back to npc_maker.

A plain module: BFF classes import it inside their methods.
"""
from __future__ import annotations

from typing import Any, Dict

LOOK_FIELDS = ("age", "hair", "eyes", "build", "face", "clothing", "setting")
LOOK_CHARS = 200


def clean_look(value: Any) -> Dict[str, str]:
    """A look as kept: only LOOK_FIELDS, each one line of at most LOOK_CHARS; empty ones left out."""
    if not isinstance(value, dict):
        return {}
    out = {}
    for k in LOOK_FIELDS:
        text = " ".join(str(value.get(k) or "").split())[:LOOK_CHARS]
        if text:
            out[k] = text
    return out


KEY = "whimsy"


def look_of(card) -> Dict[str, str]:
    ext = (getattr(card, "extensions", None) or {}).get(KEY) or {}
    return clean_look(ext.get("look")) if isinstance(ext, dict) else {}


def with_look(extensions: Dict[str, Any], look: Any) -> Dict[str, Any]:
    """The extensions with this look in `whimsy.look` (none: the key goes), the rest of `whimsy` kept."""
    ext = dict(extensions or {})
    mine = dict(ext.get(KEY) or {}) if isinstance(ext.get(KEY), dict) else {}
    mine["look"] = clean_look(look)
    if not mine["look"]:
        mine.pop("look")
    ext[KEY] = mine
    return ext
