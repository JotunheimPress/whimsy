"""A Whimsy card <-> a narrative_engine template (WHIMSY_SERVICES_PLAN.md S-4, D-9, D-10).

The page and Whimsy's own code keep working on `CharacterCard`; narrative_engine stores a `Template`. The
mapping follows narrative_engine's own (`campaign/convert.template_from_card` in,
`campaign/adventure.template_out` out), so a card saved here reads there as if narrative_engine had imported
it (`tests/test_card_template.py` checks that against the sibling checkout):

    Template                    Card
    name, pronouns, description, personality      the same
    example_dialogue, first_line                  mes_example, first_mes
    image                                         image (the portrait)
    lore                                          character_book.entries (min_stage <-> extensions.min_stage)
    people                                        extensions.whimsy.people
    speech_style … seed_id, agency, relationships extensions.whimsy (services/npc.py's RPG fields)
    extra.card.<CARD_KEPT>                        scenario, system_prompt, … (the spec fields NE has no place for)
    extra.card.extensions                         the card's other extensions, and Whimsy's other settings
    extra.card.unmapped                           appearance, power_dynamic, social_acceptance, and any key an
                                                  imported card had that Whimsy doesn't model (kept as is)
    extra.book                                    the book's own fields (name, scan_depth, …): Whimsy's only

A save passes the stored template as `base`, so what Whimsy doesn't model survives it.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from models.schema import CharacterBook, CharacterCard, LorebookEntry
from services import npc

# narrative_engine's convert.CARD_KEPT: spec fields it keeps in extra.card as they are.
CARD_KEPT = ("scenario", "system_prompt", "post_history_instructions", "alternate_greetings", "tags",
             "creator", "creator_notes", "character_version", "nickname", "group_only_greetings")
# Whimsy's own card fields, which narrative_engine reads from extra.card.unmapped (chat/bond.card_context).
LOCAL = ("appearance", "power_dynamic", "social_acceptance")
_RPG = ("speech_style", "goals", "secret_ids", "aliases", "groups", "role", "relationships", "seed_id", "agency")
_MAPPED = {"id", "name", "pronouns", "description", "personality", "mes_example", "first_mes", "image",
           "character_book", "extensions", "created_at", "updated_at", *CARD_KEPT, *LOCAL}


def lore_in(e: LorebookEntry) -> Dict[str, Any]:
    d = e.model_dump()
    stage = d.pop("min_stage", "")
    ext = dict(d.get("extensions") or {})
    ext.pop("min_stage", None)
    if stage:
        ext["min_stage"] = stage
    d["extensions"] = ext
    return d


def lore_out(d: Dict[str, Any]) -> LorebookEntry:
    d = dict(d)
    ext = dict(d.get("extensions") or {})
    stage = ext.pop("min_stage", "")
    return LorebookEntry(**{k: v for k, v in d.items() if k in LorebookEntry.model_fields and k != "extensions"},
                         extensions=ext, min_stage=stage if isinstance(stage, str) else "")


def to_template(card: CharacterCard, base: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The template to store for this card. `base`: the template as stored, whose extra keys survive."""
    ext = dict(card.extensions or {})
    rpg = npc.clean(ext.get(npc.KEY))
    settings = npc.app(ext)
    people = settings.pop("people", None) or []
    settings.pop("people_joined", None)                  # only ever on an unsaved copy
    rest = {k: v for k, v in ext.items() if k != npc.KEY}
    if settings:
        rest[npc.KEY] = settings
    old_extra = dict((base or {}).get("extra") or {})
    old_card = old_extra.get("card") if isinstance(old_extra.get("card"), dict) else {}
    old_unmapped = old_card.get("unmapped") if isinstance(old_card.get("unmapped"), dict) else {}
    kept = {k: getattr(card, k) for k in CARD_KEPT if getattr(card, k) not in (None, "", [])}
    if rest:
        kept["extensions"] = rest
    unmapped = {k: v for k, v in old_unmapped.items() if k not in _MAPPED}
    unmapped.update({k: getattr(card, k) for k in LOCAL})
    if not card.appearance:
        unmapped.pop("appearance")
    kept["unmapped"] = unmapped
    extra = {k: v for k, v in old_extra.items() if k not in ("card", "book")}
    extra["card"] = kept
    book = card.character_book
    if book is not None:
        extra["book"] = book.model_dump(exclude={"entries"})
    return {
        "id": card.id, "name": card.name, "pronouns": card.pronouns, "description": card.description,
        "personality": card.personality, "example_dialogue": card.mes_example, "first_line": card.first_mes,
        "image": card.image, "people": people,
        "lore": [lore_in(e) for e in (book.entries if book else [])],
        **{k: rpg[k] for k in _RPG if k in rpg},
        "extra": extra, "created_at": card.created_at, "updated_at": card.updated_at,
    }


def from_template(t: Dict[str, Any]) -> CharacterCard:
    """The card for a stored template."""
    extra = t.get("extra") if isinstance(t.get("extra"), dict) else {}
    c = dict(extra.get("card") or {}) if isinstance(extra.get("card"), dict) else {}
    unmapped = c.pop("unmapped", None)
    unmapped = unmapped if isinstance(unmapped, dict) else {}
    ext = dict(c.pop("extensions", None) or {}) if isinstance(c.get("extensions"), dict) else {}
    ours = npc.app(ext)
    rpg = npc.clean({k: t.get(k) for k in _RPG})
    if rpg.get("agency") == npc.AGENCY:
        rpg.pop("agency")                                  # the default: nothing to keep
    if t.get("people"):
        ours["people"] = list(t["people"])
    ext.pop(npc.KEY, None)
    if ours or rpg:
        ext[npc.KEY] = {**ours, **rpg}
    lore = [lore_out(e) for e in t.get("lore") or [] if isinstance(e, dict)]
    meta = extra.get("book") if isinstance(extra.get("book"), dict) else None
    book = CharacterBook(**{**(meta or {}), "entries": lore}) if lore or meta is not None else None
    fields = {k: unmapped[k] for k in LOCAL if k in unmapped}
    fields.update({k: c[k] for k in CARD_KEPT if k in c})
    return CharacterCard(
        id=t.get("id") or "", name=t.get("name") or "", pronouns=t.get("pronouns") or "",
        description=t.get("description") or "", personality=t.get("personality") or "",
        mes_example=t.get("example_dialogue") or "", first_mes=t.get("first_line") or "",
        image=t.get("image"), extensions=ext, character_book=book,
        created_at=t.get("created_at") or "", updated_at=t.get("updated_at") or "", **fields)
