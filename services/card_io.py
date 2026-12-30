"""Character Card V2/V3 import + export.

Cards are PNG files with the character JSON embedded in a tEXt chunk:
  - V2: keyword `chara`  -> base64( JSON {"spec":"chara_card_v2", "data":{...}} )
  - V3: keyword `ccv3`   -> base64( JSON {"spec":"chara_card_v3", "data":{...}} )

We also accept/emit plain `.json` cards. On import the PNG itself is kept as the
portrait (base64) so the card art is preserved.
"""
from __future__ import annotations

import base64
import io
import json
from typing import Any, Dict

from PIL import Image, PngImagePlugin

from models.schema import CharacterCard, CharacterBook, LorebookEntry


# ---------------------------------------------------------------------------
# spec dict  <->  CharacterCard
# ---------------------------------------------------------------------------
# Entry keys Whimsy maps to its own fields. Anything else on an imported entry (the V2
# spec's numeric `id`, V3's `use_regex`, another app's keys) is kept under
# extensions["_card"] and written back on export.
_ENTRY_MAPPED = {"keys", "content", "extensions", "enabled", "insertion_order", "case_sensitive", "name",
                 "priority", "comment", "selective", "secondary_keys", "constant", "position", "min_stage"}
# Keys inside an entry's extensions that are Whimsy's own bookkeeping, never exported as is.
PRIVATE_EXT = ("whimsy", "_card", "_st")


def entry_from_spec(e: Dict[str, Any]) -> LorebookEntry:
    """One character_book entry -> a LorebookEntry, losing nothing: Whimsy's fields from
    extensions.whimsy, the source's own extensions kept, unmapped keys under "_card"."""
    ext = dict(e.get("extensions") or {}) if isinstance(e.get("extensions"), dict) else {}
    ours = ext.pop("whimsy", None) or {}
    rpg = {k: ours[k] for k in LORE_EXT_FIELDS if ours.get(k) not in (None, "")}
    if "min_stage" not in rpg and e.get("min_stage"):
        rpg["min_stage"] = e["min_stage"]            # written top-level before phase 7
    unmapped = {k: v for k, v in e.items() if k not in _ENTRY_MAPPED}
    if unmapped:
        ext["_card"] = unmapped
    position = e.get("position") if e.get("position") in ("before_char", "after_char") else "before_char"
    return LorebookEntry(
        **rpg,
        keys=[str(k) for k in (e.get("keys") or []) if str(k).strip()],
        content=e.get("content", "") or "",
        enabled=e.get("enabled", True) is not False,
        insertion_order=e.get("insertion_order", 100) if isinstance(e.get("insertion_order"), int) else 100,
        case_sensitive=bool(e.get("case_sensitive") or False),
        name=e.get("name", "") or e.get("comment", "") or "",
        priority=e.get("priority", 10) if isinstance(e.get("priority"), int) else 10,
        selective=bool(e.get("selective") or False),
        secondary_keys=[str(k) for k in (e.get("secondary_keys") or []) if str(k).strip()],
        constant=bool(e.get("constant") or False),
        position=position,
        comment=e.get("comment", "") or "",
        extensions=ext,
    )


def _book_from_spec(d: Dict[str, Any] | None) -> CharacterBook | None:
    if not d:
        return None
    return CharacterBook(
        name=d.get("name", "") or "",
        description=d.get("description", "") or "",
        scan_depth=d.get("scan_depth", 4) or 4,
        token_budget=d.get("token_budget", 512) or 512,
        recursive_scanning=d.get("recursive_scanning", False) or False,
        entries=[entry_from_spec(e) for e in d.get("entries", []) or [] if isinstance(e, dict)],
        extensions=d.get("extensions", {}) or {},
    )


# LorebookEntry fields the V2/V3 spec doesn't have (the spec's own `id` is a number).
# They travel in the entry's extensions.whimsy and come back on import.
LORE_EXT_FIELDS = ("id", "tags", "visibility", "access", "min_stage", "guarded", "cover")


def entry_to_spec(e: LorebookEntry) -> Dict[str, Any]:
    out = e.model_dump()
    ours = {k: out.pop(k) for k in LORE_EXT_FIELDS if k in out}
    ext = dict(out.pop("extensions") or {})
    unmapped = ext.pop("_card", None) or {}
    ext.pop("_st", None)                            # a World Info file's own keys: not card keys
    if out.get("case_sensitive") and "case_sensitive" not in ext:
        ext["case_sensitive"] = True                # where SillyTavern reads it (convertCharacterBook)
    ext["whimsy"] = {**(ext.get("whimsy") or {}), **{k: v for k, v in ours.items() if v not in ("", [], None, False)}}
    out["extensions"] = ext
    for k, v in unmapped.items():
        out.setdefault(k, v)
    return out


def book_to_spec(book: CharacterBook) -> Dict[str, Any]:
    out = book.model_dump()
    out["entries"] = [entry_to_spec(e) for e in book.entries]
    return out


# Card `data` keys Whimsy reads. Anything else (V3's assets, source, creation_date,
# creator_notes_multilingual, another app's fields) is kept in extensions["whimsy_spec"]
# and written back into a V3 export (phase 7).
_CARD_MAPPED = {"name", "description", "personality", "scenario", "first_mes", "mes_example", "creator_notes",
                "system_prompt", "post_history_instructions", "alternate_greetings", "tags", "creator",
                "character_version", "character_book", "extensions", "nickname", "group_only_greetings"}
SPEC_KEEP = "whimsy_spec"


def card_from_spec(spec: Dict[str, Any], image_b64: str | None = None) -> CharacterCard:
    """Build a CharacterCard from a V2/V3 spec dict (or a bare data dict)."""
    data = spec.get("data", spec) if isinstance(spec, dict) else {}
    ext = dict(data.get("extensions") or {}) if isinstance(data.get("extensions"), dict) else {}
    unmapped = {k: v for k, v in data.items() if k not in _CARD_MAPPED}
    if unmapped:
        ext[SPEC_KEEP] = {**(ext.get(SPEC_KEEP) or {}), **unmapped}
    return CharacterCard(
        image=image_b64,
        name=data.get("name", "Companion") or "Companion",
        description=data.get("description", "") or "",
        personality=data.get("personality", "") or "",
        scenario=data.get("scenario", "") or "",
        first_mes=data.get("first_mes", "") or "",
        mes_example=data.get("mes_example", "") or "",
        creator_notes=data.get("creator_notes", "") or "",
        system_prompt=data.get("system_prompt", "") or "",
        post_history_instructions=data.get("post_history_instructions", "") or "",
        alternate_greetings=data.get("alternate_greetings", []) or [],
        tags=data.get("tags", []) or [],
        creator=data.get("creator", "") or "",
        character_version=data.get("character_version", "") or "",
        character_book=_book_from_spec(data.get("character_book")),
        extensions=ext,
        nickname=data.get("nickname", "") or "",
        group_only_greetings=data.get("group_only_greetings", []) or [],
    )


def card_to_spec(card: CharacterCard, version: int = 2) -> Dict[str, Any]:
    """Serialize a CharacterCard to a V2 (default) or V3 spec dict."""
    data: Dict[str, Any] = {
        "name": card.name,
        "description": card.description,
        "personality": card.personality,
        "scenario": card.scenario,
        "first_mes": card.first_mes,
        "mes_example": card.mes_example,
        "creator_notes": card.creator_notes,
        "system_prompt": card.system_prompt,
        "post_history_instructions": card.post_history_instructions,
        "alternate_greetings": card.alternate_greetings,
        "tags": card.tags,
        "creator": card.creator,
        "character_version": card.character_version,
        "extensions": card.extensions,
    }
    if card.character_book:
        data["character_book"] = book_to_spec(card.character_book)
    if version >= 3:
        data["nickname"] = card.nickname
        data["group_only_greetings"] = card.group_only_greetings
        # Fields an imported card had that Whimsy doesn't use go back where they were.
        ext = dict(card.extensions or {})
        kept = ext.pop(SPEC_KEEP, None) or {}
        data["extensions"] = ext
        for k, v in kept.items():
            data.setdefault(k, v)
        return {"spec": "chara_card_v3", "spec_version": "3.0", "data": data}
    return {"spec": "chara_card_v2", "spec_version": "2.0", "data": data}


# ---------------------------------------------------------------------------
# PNG / JSON  <->  CharacterCard
# ---------------------------------------------------------------------------
class NeedsConversion(ValueError):
    """Not a standard card: the model can convert it (services/card_convert)."""


TEXT_SUFFIXES = (".json", ".txt", ".md", ".markdown", ".yaml", ".yml")


def import_card_bytes(raw: bytes, filename: str = "") -> CharacterCard:
    """Import a card from raw file bytes (.png or .json). Raises NeedsConversion for a text
    file that is not a standard card (another JSON shape, plain text, Markdown, a broken
    card), which ``card_convert`` can rewrite with the model."""
    from pydantic import ValidationError

    from services.card_convert import standard_spec

    if filename.lower().endswith(TEXT_SUFFIXES) or raw.lstrip()[:1] in (b"{", b"["):
        try:
            obj = json.loads(raw.decode("utf-8"))
        except UnicodeDecodeError:
            raise ValueError("that file is not text")
        except ValueError:
            raise NeedsConversion("plain text")
        spec = standard_spec(obj)
        if spec is None:
            raise NeedsConversion("not a standard card")
        try:
            return card_from_spec(spec)
        except (ValidationError, TypeError, AttributeError):
            raise NeedsConversion("a card with fields in the wrong shape")

    img = Image.open(io.BytesIO(raw))
    text = getattr(img, "text", {}) or {}
    payload = text.get("ccv3") or text.get("chara")
    if not payload:
        raise ValueError("No embedded character data ('chara'/'ccv3') found in PNG.")
    spec = json.loads(base64.b64decode(payload).decode("utf-8"))
    image_b64 = base64.b64encode(raw).decode("ascii")
    return card_from_spec(spec, image_b64=image_b64)


def export_card_png(card: CharacterCard, version: int = 2) -> bytes:
    """Render the card as a PNG with embedded character data. Returns PNG bytes."""
    # Base image: the stored portrait, else a blank canvas.
    if card.image:
        img = Image.open(io.BytesIO(base64.b64decode(card.image))).convert("RGBA")
    else:
        img = Image.new("RGBA", (400, 600), (32, 32, 40, 255))

    spec = card_to_spec(card, version=version)
    payload = base64.b64encode(json.dumps(spec).encode("utf-8")).decode("ascii")

    meta = PngImagePlugin.PngInfo()
    meta.add_text("chara", payload)              # V2 key — widely supported
    if version >= 3:
        meta.add_text("ccv3", payload)

    out = io.BytesIO()
    img.save(out, format="PNG", pnginfo=meta)
    return out.getvalue()
