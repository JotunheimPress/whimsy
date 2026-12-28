"""Create with AI's character interviews on npc_maker (NPC_MAKER_PLAN.md S-6, D-1, D-6, D-8).

With the switch on and the player's project moved, a new interview of kind `character` (not started from a world:
that one joins the world's cast, which only Whimsy's own interview does) runs on npc_maker's `/interviews`. Its id
is npc_maker's with `PREFIX` in front, so the Creator BFF knows where each interview lives and the page
(`appcode/ui/creator.py`) shows both alike: both apps answer with the same interview view and events, from the same
companion code. Only npc_maker's view has `basis`, and the page asks for it there (`appcode/ui/basis.py`). Every other kind, and every interview started before, stays Whimsy's own.

The import makes the NPC in npc_maker; narrative_engine shows it within its refresh (5 s), so `seen` waits for it
(at most `SEEN_WAIT_S`) before the page opens the Studio on it.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any, AsyncIterator, Dict, List

PREFIX = "npc-"
SEEN_WAIT_S = 8.0
SEEN_POLL_S = 1.0


def is_npc(iid: str) -> bool:
    return str(iid or "").startswith(PREFIX)


def bare(iid: str) -> str:
    return str(iid)[len(PREFIX):] if is_npc(iid) else str(iid)


def wanted(cur, kind: str, world_id: str = "") -> bool:
    """Whether a new interview of this kind goes to npc_maker."""
    from services import npc_move

    return kind == "character" and not world_id and bool(getattr(cur, "project", "")) and \
        npc_move.on_npc_maker(cur.user.id, cur.project)


def available(cur) -> bool:
    """Whether npc_maker's interviews are listed and opened for this player (the project moved)."""
    from services import npc_move

    return bool(getattr(cur, "project", "")) and npc_move.on_npc_maker(cur.user.id, cur.project)


def mark(view: Any) -> Any:
    """An interview (or a list row) from npc_maker with its id prefixed."""
    if isinstance(view, dict) and view.get("id"):
        return {**view, "id": PREFIX + str(view["id"])}
    return view


def mark_all(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [mark(r) for r in rows or []]


async def relay(steps: AsyncIterator[Dict[str, Any]]) -> AsyncIterator[Dict[str, Any]]:
    """npc_maker's step events with the interview's id prefixed; its failures as an `error` event."""
    from services.npc_client import NpcError
    from whimsy_web.present import npc_failure

    try:
        async for ev in steps:
            if "interview" in ev:
                ev = {**ev, "interview": mark(ev["interview"])}
            yield ev
    except NpcError as exc:
        yield {"error": npc_failure(exc)["error"]}


async def seen(cur, card_id: str) -> bool:
    """Waits until narrative_engine has the new character, at most SEEN_WAIT_S. True once it does."""
    from services import cards
    from services.ne_client import NEError

    until = time.monotonic() + SEEN_WAIT_S
    while True:
        try:
            if await cards.raw(cur, card_id) is not None:
                return True
        except NEError:
            pass
        if time.monotonic() >= until:
            return False
        await asyncio.sleep(SEEN_POLL_S)
