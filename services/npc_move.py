"""A player's project moves its characters to npc_maker after sign-in (NPC_MAKER_PLAN.md S-4, D-2, D-9, D-10).

With `WHIMSY_NPC_MAKER=on`, once a session knows its project, `start` runs one background task per project:
narrative_engine's `GET …/templates/source`; if the project is still `local`, `POST …/move-to-npc-maker`, which
moves every character keeping its id and switches the project only when none failed. When the project is on
npc_maker the time is recorded in the account's project file (`web_sessions.keep_moved`), and later sign-ins ask
nothing. A move that fails, or reports characters it couldn't move, records nothing: the project stays as it
was (narrative_engine's `local` works as before) and the next sign-in tries again.

Never inside sign-in: pytincture gives sign-in 15 s, and a project with many portraits takes longer (D-10). The
calls carry the session's own token (`auth.token_source`), an owner's of the project, which the move needs.
"""
from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timezone
from typing import Dict, Optional, Set

from services import web_sessions

log = logging.getLogger("whimsy.npc_move")

ON = ("on", "1", "true", "yes")
_running: Dict[str, asyncio.Task] = {}          # project id -> its move, while it runs
_tasks: Set[asyncio.Task] = set()                # kept so a running move isn't collected


def enabled() -> bool:
    """`WHIMSY_NPC_MAKER`: off (the default) changes nothing (D-9)."""
    return (os.environ.get("WHIMSY_NPC_MAKER") or "").strip().lower() in ON


def on_npc_maker(account_id: str, project_id: str) -> bool:
    """Whether this project's characters are known to be on npc_maker (the switch on, and the move recorded)."""
    return enabled() and bool(web_sessions.moved_at(account_id, project_id))


def start(account_id: str, project_id: str, token) -> Optional[asyncio.Task]:
    """Begins the move in the background, unless it isn't wanted, is done, or is running. Returns its task."""
    if not enabled() or not project_id or web_sessions.moved_at(account_id, project_id):
        return None
    running = _running.get(project_id)
    if running is not None and not running.done():
        return running
    task = asyncio.get_running_loop().create_task(move(account_id, project_id, token))
    _running[project_id] = task
    _tasks.add(task)
    task.add_done_callback(_finished(project_id))
    return task


def _finished(project_id: str):
    def done(task: asyncio.Task) -> None:
        _tasks.discard(task)
        if _running.get(project_id) is task:
            del _running[project_id]
    return done


async def move(account_id: str, project_id: str, token) -> bool:
    """One try. True when the project is on npc_maker afterwards (and recorded)."""
    from services.ne_client import NE, NEError

    ne = NE(project_id, token)
    try:
        where = await ne.templates_source()
        if (where or {}).get("source") != "npc_maker":
            got = await ne.move_templates_to_npc_maker() or {}
            moved, failed = len(got.get("moved") or []), len(got.get("failed") or [])
            if not got.get("switched"):
                log.warning("project %s: %d character(s) moved to npc_maker, %d not; tried again at the next "
                            "sign-in", project_id, moved, failed)
                return False
            log.info("project %s: on npc_maker (%d character(s) moved)", project_id, moved)
        web_sessions.keep_moved(account_id, project_id, datetime.now(timezone.utc).isoformat())
    except NEError as exc:
        log.warning("project %s: not moved to npc_maker yet (%s %s)", project_id, type(exc).__name__,
                    getattr(exc, "status", ""))
        return False
    except Exception:  # noqa: BLE001 - a background task: nothing else would see it
        log.exception("project %s: the move to npc_maker failed; tried again at the next sign-in", project_id)
        return False
    return True
