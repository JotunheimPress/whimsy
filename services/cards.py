"""The player's cards, kept as narrative_engine templates in their project (WHIMSY_SERVICES_PLAN.md S-4).

Every function takes the request's `Ctx`; its `project` is the player's narrative_engine project. Cards go in
and out as `CharacterCard` (services/card_template.py maps them), so the BFFs and the page keep today's
shapes (D-9). narrative_engine down raises `ne_client.ServiceDown`; `NoProject` when the account has no
project yet (D-16); a missing card is None (get) or False (delete).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from models.schema import CharacterCard
from services import card_template
from services.ne_client import NE, Refused

PAGE = 200                      # narrative_engine's PAGE_MAX


class NoProject(Exception):
    """The account has no Whimsy project yet (it may not create one: D-16)."""


def _ne(cur) -> NE:
    if not getattr(cur, "project", ""):
        raise NoProject("your account has no Whimsy project yet")
    session = getattr(cur, "session", "")
    if not session:
        return NE(cur.project)                         # tests, and anything with no web session
    from whimsy_web.auth import token_source
    return NE(cur.project, token_source(session))


async def raw_all(cur) -> List[Dict[str, Any]]:
    ne, out, cursor = _ne(cur), [], None
    while True:
        got = await ne.list_template(limit=PAGE, cursor=cursor)
        out += got.get("items") or []
        cursor = got.get("next_cursor")
        if not cursor:
            return out


async def every(cur) -> List[CharacterCard]:
    return [card_template.from_template(t) for t in await raw_all(cur)]


async def names(cur) -> List[Dict[str, str]]:
    """Every card as {id, name}, by name: what a picker lists."""
    return [{"id": t["id"], "name": t.get("name") or ""}
            for t in sorted(await raw_all(cur), key=lambda t: (t.get("name") or "").lower())]


async def raw(cur, card_id: str) -> Optional[Dict[str, Any]]:
    if not card_id:
        return None
    try:
        return await _ne(cur).get_template(card_id)
    except Refused as exc:
        if exc.status == 404:
            return None
        raise


async def get(cur, card_id: str) -> Optional[CharacterCard]:
    t = await raw(cur, card_id)
    return card_template.from_template(t) if t is not None else None


async def create(cur, card: CharacterCard, base: Optional[Dict[str, Any]] = None) -> CharacterCard:
    """A new card; narrative_engine gives it its id and times. `base`: a template whose extras it keeps
    (a duplicate's original)."""
    return card_template.from_template(await _ne(cur).create_template(card_template.to_template(card, base)))


async def save(cur, card: CharacterCard, base: Optional[Dict[str, Any]] = None) -> CharacterCard:
    """Store an existing card over its template. `base`: the template as read before the edit, so what
    Whimsy doesn't model survives; read now when not given. None when the card is gone."""
    if base is None:
        base = await raw(cur, card.id)
        if base is None:
            return None
    try:
        t = await _ne(cur).replace_template(card.id, card_template.to_template(card, base))
    except Refused as exc:
        if exc.status == 404:
            return None
        raise
    return card_template.from_template(t)


async def npc_id(cur, card_id: str) -> str:
    """The id npc_maker knows this character by (NPC_MAKER_PLAN.md D-22): narrative_engine's link, else the card's
    own id (an NPC made in npc_maker, or a project still local). A gone character raises narrative_engine's 404."""
    got = await _ne(cur).template_npc(card_id)
    return str((got or {}).get("npc_id") or card_id)


async def delete(cur, card_id: str) -> bool:
    """Delete the card's template; narrative_engine drops its chats and pairings with it."""
    try:
        return bool((await _ne(cur).delete_template(card_id)).get("ok"))
    except Refused as exc:
        if exc.status == 404:
            return False
        raise
