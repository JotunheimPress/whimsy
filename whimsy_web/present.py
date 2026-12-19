"""Presentation helpers shared by the BFF classes (plain module — imported normally and
cached, unlike the BFF files pytincture re-executes per call)."""
from __future__ import annotations


def tagline(card) -> str:
    """One short line for a card: creator notes, else personality, else the description's
    first sentence. Ember shows one under every name."""
    for text in (card.creator_notes, card.personality, card.description):
        line = " ".join((text or "").split())
        if line:
            first = line.split(". ")[0].rstrip(".")
            return first[:90] + ("…" if len(first) > 90 else "")
    return ""


def has_portrait(card) -> bool:
    return bool(card.image)


def starters(card) -> list:
    """Conversation starters for the "Try saying" chips. Kept inside the card spec's
    ``extensions`` so a V2/V3 export round-trips them; edited in the Studio (Phase 4)."""
    ext = (card.extensions or {}).get("whimsy") or {}
    items = ext.get("starters") if isinstance(ext, dict) else None
    return [str(s) for s in (items or []) if str(s).strip()][:6]


BEAT_TARGETS = ("narrator", "her", "me")   # who a scene button asks: Narrate, Continue, Write for me


def clean_beats(items) -> list:
    """Scene buttons, cleaned: [{label, direction, target, fill}], at most SCENE_BEAT_MAX.
    ``target``: the narrator writes it (Narrate), she acts on it (Continue with it as the
    note), or it drafts your reply (Write for me). ``fill``: put the text in the box to edit
    first instead of acting at once. Rows missing a label or a direction are dropped."""
    from services.card_fields import (SCENE_BEAT_DIRECTION_CHARS, SCENE_BEAT_LABEL_CHARS,
                                         SCENE_BEAT_MAX)

    out = []
    for b in items or []:
        if not isinstance(b, dict):
            continue
        label = " ".join(str(b.get("label") or "").split())[:SCENE_BEAT_LABEL_CHARS]
        direction = " ".join(str(b.get("direction") or "").split())[:SCENE_BEAT_DIRECTION_CHARS]
        target = b.get("target") if b.get("target") in BEAT_TARGETS else "narrator"
        if label and direction:
            out.append({"label": label, "direction": direction, "target": target,
                        "fill": bool(b.get("fill"))})
    return out[:SCENE_BEAT_MAX]


def half_beat(items) -> bool:
    """A scene button with a label but no text, or the other way round (refused on save)."""
    for b in items or []:
        if isinstance(b, dict):
            label, text = str(b.get("label") or "").strip(), str(b.get("direction") or "").strip()
            if bool(label) != bool(text):
                return True
    return False


def scene_beats(card) -> list:
    """The card's own scene buttons beside the built-in ones (card_fields.SCENE_BEATS).
    Kept in ``extensions`` like the starters, so an export round-trips them; edited in the
    Studio."""
    ext = (card.extensions or {}).get("whimsy") or {}
    return clean_beats(ext.get("scene_beats") if isinstance(ext, dict) else None)


def preset_beats(preset) -> list:
    """A scenario's own scene buttons, shown in chats started from it."""
    return clean_beats(getattr(preset, "scene_beats", None))


def writing(card) -> dict:
    """The card's writing defaults (reply length, the style new chats start in), kept in
    ``extensions`` like the starters so an export keeps them."""
    from services.card_fields import card_writing

    return card_writing(card)


def normalise_portrait(b64: str) -> str:
    """Any uploaded image -> PNG, at most 1024 px tall. Stored cards stay a sane size and
    the export (a PNG card) always has a PNG to embed."""
    import base64
    import io

    from PIL import Image

    raw = base64.b64decode(b64.split(",", 1)[-1])
    im = Image.open(io.BytesIO(raw))
    im = im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB")
    if im.height > 1024:
        im = im.resize((round(im.width * 1024 / im.height), 1024), Image.LANCZOS)
    out = io.BytesIO()
    im.save(out, "PNG", optimize=True)
    return base64.b64encode(out.getvalue()).decode()


# --- narrative_engine's answers, as the page reads a failure (WHIMSY_SERVICES_PLAN.md D-9) -----------------
SERVICE_DOWN = "The story engine isn't answering. Try again in a moment."
NO_PROJECT = ("Your account has no Whimsy project yet. Ask an admin to let it create projects "
              "(npc_maker → Settings → Accounts).")


PORTRAITS_DOWN = "Portraits can't be drawn right now. Try again in a moment."          # NPC_MAKER_PLAN.md D-11
MAKER_DOWN = "The character maker isn't answering. Try again in a moment."


def npc_failure(exc: Exception, down: str = MAKER_DOWN) -> dict | None:
    """A BFF's `{"ok": False, …}` for npc_maker down or refusing (services/npc_client.py), else as
    `ne_failure`; None for any other exception."""
    from services.npc_client import NpcDown, NpcRefused

    if isinstance(exc, NpcDown):
        return {"ok": False, "error": down, "service_down": True}
    if isinstance(exc, NpcRefused):
        if exc.status == 404:
            return {"ok": False, "error": "That isn't there any more.", "not_found": True}
        if exc.status in (401, 403):
            return {"ok": False, "error": "Your account can't do that in this project."}
        return {"ok": False, "error": exc.detail or "The character maker refused that."}
    return ne_failure(exc)


def ne_failure(exc: Exception) -> dict | None:
    """A BFF's `{"ok": False, …}` for narrative_engine down, a refusal, or no project yet; None for any
    other exception (the caller re-raises it)."""
    from services.cards import NoProject
    from services.ne_client import Refused, ServiceDown

    if isinstance(exc, ServiceDown):
        return {"ok": False, "error": SERVICE_DOWN, "service_down": True}
    if isinstance(exc, NoProject):
        return {"ok": False, "error": NO_PROJECT, "no_project": True}
    if isinstance(exc, Refused):
        return {"ok": False, "error": exc.detail or "The story engine refused that."}
    return None
