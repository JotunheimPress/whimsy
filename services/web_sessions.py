"""Signed-in sessions and each account's project (WHIMSY_SERVICES_PLAN.md S-3, D-3).

Whimsy keeps no game data, but it keeps two small things for sign-in, under ``data/auth/``:

- **sessions/<sha256 of the session id>.json**: the jp-auth account behind a browser's session and its
  refresh token. Only the id's hash names the file, so a copy of the folder can't be used as a cookie;
  the browser's cookie holds the id, never a token. Files are owner-only (``services.atomic``).
- **projects/<jp-auth account id>.json**: the narrative_engine project made for the account at its first
  sign-in (``{"project_id", "ready"}``; ``ready`` once its chat settings are set), so it is found again even
  if it is renamed in jp-auth.

A plain module: whimsy_web/auth.py is its only caller. Reads and writes are small files, done inline.
"""
from __future__ import annotations

import json
import time
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

from services import atomic

_HASH = re.compile(r"[0-9a-f]{64}")
_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")


@dataclass
class WebSession:
    id_hash: str
    account_id: str
    account_name: str
    is_admin: bool
    refresh_token: str
    project_id: str = ""


def _root() -> Path:
    import main
    return main.AUTH


def _dir(name: str) -> Path:
    d = _root() / name
    d.mkdir(parents=True, exist_ok=True)
    return d


def _session_file(h: str) -> Path:
    if not _HASH.fullmatch(h or ""):
        raise ValueError("not a session hash")
    return _dir("sessions") / f"{h}.json"


def create(s: WebSession) -> None:
    atomic.write_text(_session_file(s.id_hash), json.dumps(asdict(s)))


def get(h: str) -> Optional[WebSession]:
    try:
        f = _session_file(h)
    except ValueError:
        return None
    try:
        return WebSession(**json.loads(f.read_text()))
    except (OSError, ValueError, TypeError):
        return None


def set_refresh(h: str, refresh_token: str) -> None:
    s = get(h)
    if s is None:
        raise KeyError("no such session")
    s.refresh_token = refresh_token
    create(s)


def set_project(h: str, project_id: str) -> None:
    """Only the project, on a fresh read: the refresh token may have changed since the caller read the row."""
    s = get(h)
    if s is None:
        raise KeyError("no such session")
    s.project_id = project_id
    create(s)


def unused_for(seconds: float) -> list[str]:
    """The sessions whose file nothing has written for `seconds`: a session in use is rewritten at every
    token refresh (set_refresh)."""
    cutoff = time.time() - seconds
    out = []
    for f in _dir("sessions").glob("*.json"):
        try:
            if _HASH.fullmatch(f.stem) and f.stat().st_mtime < cutoff:
                out.append(f.stem)
        except OSError:
            pass
    return out


def delete(h: str) -> None:
    try:
        _session_file(h).unlink(missing_ok=True)
    except ValueError:
        pass


def _project_file(account_id: str) -> Path:
    if not _ID.fullmatch(account_id or ""):
        raise ValueError("not an account id")
    return _dir("projects") / f"{account_id}.json"


def project_of(account_id: str) -> tuple[str, bool]:
    """(project id, ready), or ("", False) before the account's first sign-in."""
    try:
        d = json.loads(_project_file(account_id).read_text())
        return str(d.get("project_id") or ""), bool(d.get("ready"))
    except (OSError, ValueError, AttributeError):
        return "", False


def _project_row(account_id: str) -> dict:
    try:
        d = json.loads(_project_file(account_id).read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def keep_project(account_id: str, project_id: str, ready: bool) -> None:
    """The account's project, and whether its chat settings are set. A move to npc_maker recorded for this
    same project is kept; another project starts unmoved."""
    old = _project_row(account_id)
    row = {"project_id": project_id, "ready": ready}
    if old.get("project_id") == project_id and old.get("moved_at"):
        row["moved_at"] = old["moved_at"]
    atomic.write_text(_project_file(account_id), json.dumps(row))


def moved_at(account_id: str, project_id: str) -> str:
    """When this project's characters were found on npc_maker (NPC_MAKER_PLAN.md S-4), or "" if not yet."""
    row = _project_row(account_id)
    return str(row.get("moved_at") or "") if project_id and row.get("project_id") == project_id else ""


def keep_moved(account_id: str, project_id: str, when: str) -> None:
    """Records that the project is on npc_maker. Nothing if the account's project is another by now."""
    row = _project_row(account_id)
    if row.get("project_id") != project_id:
        return
    row["moved_at"] = when
    atomic.write_text(_project_file(account_id), json.dumps(row))
