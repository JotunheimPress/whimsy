"""narrative_engine's chats in the shapes the chat page reads (WHIMSY_SERVICES_PLAN.md S-7).

narrative_engine's `Chat` is Whimsy's `ChatSession` under its own names: `template_id` is `character_id`,
`player_id` is `persona_id`, `scenario_id` is `preset_id`, and the options sit in `options` instead of on
the chat. `session` maps one back. A pairing (`GET …/pairings/{template}/{player}`) is the relationship summary
the page already reads (stage, axes, power and social acceptance as the turn reads them) plus the long-term
memory, so `relationship` only drops the memory from it.

A plain module: BFF classes import it inside their methods.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

NAMES = {"template_id": "character_id", "player_id": "persona_id", "scenario_id": "preset_id"}
OPTIONS = ("allow_side_characters", "style", "suggest_actions", "guard_user", "reply_length")
PREVIEW = 80               # characters of the newest line in the rail and the chat list


def session(chat: Dict[str, Any]) -> Dict[str, Any]:
    """A narrative_engine chat as the page's session: Whimsy's names, the options on the chat."""
    out = {NAMES.get(k, k): v for k, v in chat.items() if k != "options"}
    options = chat.get("options") or {}
    out.update({k: options[k] for k in OPTIONS if k in options})
    return out


def is_scenario(chat: Dict[str, Any]) -> bool:
    """A scenario chat: its own relationship, never the pairing's (and no long-term memory)."""
    return bool(chat.get("scenario_id")) or chat.get("relationship") is not None


def relationship(pairing: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The relationship summary from a pairing view, without its memory, default and revision."""
    if not pairing:
        return None
    return {k: v for k, v in pairing.items() if k not in ("memory", "default", "revision")}


def preview(row: Dict[str, Any]) -> str:
    """The start of a chat list row's newest line (narrative_engine's `last`), one line, PREVIEW characters."""
    last = row.get("last") or {}
    return " ".join(str(last.get("text") or "").split())[:PREVIEW]


async def all_chats(cur, template_id: str = "") -> List[Dict[str, Any]]:
    """Every chat row in the project (`GET …/chats`, every page), or only one character's, newest first."""
    from services.cards import PAGE, _ne

    client, out, cursor = _ne(cur), [], None
    while True:
        page = await client.list_chats(limit=PAGE, cursor=cursor, template_id=template_id or None)
        out.extend(page.get("items") or [])
        cursor = page.get("next_cursor")
        if not cursor:
            break
    return sorted(out, key=lambda r: r.get("updated_at") or "", reverse=True)


def resume_id(rows: List[Dict[str, Any]]) -> str:
    """The chat "Continue" opens: the newest that went past its greeting, else the newest (so a card's
    button never piles up new empty chats). `rows` newest first."""
    talked = next((r for r in rows if (r.get("messages") or 0) > 1), None)
    return (talked or (rows[0] if rows else {})).get("id", "")
