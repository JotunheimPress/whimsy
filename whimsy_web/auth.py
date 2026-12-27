"""Sign-in through jp-auth, each player's project, and the signed-in player's context
(WHIMSY_SERVICES_PLAN.md S-3, D-3; npc_maker's whimsy_web/auth.py, with files in place of its database).

Server-only. The page (``appcode/``) never imports this; BFF classes do, inside their methods.

**The browser never holds a token.** ``authenticate`` signs in at jp-auth, keeps the refresh token in a
session file named by the SHA-256 of a new random session id (``services/web_sessions.py``), and gives
pytincture only ``{"session": <id>}`` for its cookie.

**A project per player** (D-3). At the first sign-in Whimsy makes the account a jp-auth project named
``Whimsy: <account name>``, remembers its id (``data/auth/projects/<account id>.json``), and turns its
chat settings' ``intimacy`` on in narrative_engine; its id is the player's narrative_engine project id
(``Ctx.project``). An account jp-auth doesn't let make projects still signs in, with no project: the page
says so, and Whimsy tries again on a later call (D-16).

**Every page call** goes through ``ctx_for``: the session file, and at most every ``CHECK_S`` seconds a
call to jp-auth's ``/me``, so an account disabled there is signed out here on its next call. Access tokens
are kept in memory per session until ``MARGIN_S`` before they expire; one refresh at a time per session.
Once the session's project is known, its access token is for that project (NPC_MAKER_PLAN.md D-3), so
narrative_engine and npc_maker see the player as its owner; a token cached for no project, or another one, is
replaced at the next call.
Whimsy is one process, and jp-auth's 30 s grace covers a second one.

jp-auth down: a signed-in page keeps working while its cached access token does (up to 15 minutes); after
that it is signed out, and the sign-in form says jp-auth can't be reached. Nothing is allowed that couldn't
be checked.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import secrets
import time
from types import SimpleNamespace
from typing import Any, Dict, Mapping, Optional, Tuple

from fastapi import HTTPException

from services import web_sessions
from services.jp_auth import AuthClient, AuthRefused, AuthUnavailable
from services.web_sessions import WebSession

log = logging.getLogger("whimsy.auth")

CHECK_S = 30.0        # how stale "this account is still enabled" may be
MARGIN_S = 60.0       # an access token this close to expiring is replaced
PROJECT_SIGN_IN_S = 6.0   # finding the project at sign-in; past it the first calls try again (pytincture
                          # gives the whole sign-in 15 s, and jp-auth's sign-in itself may take 5)
PROJECT_NAME = "Whimsy: {name}"
NEW_PROJECT_SETTINGS = {"intimacy": True}      # D-3

CLIENT: Optional[AuthClient] = None          # tests put a FakeAuth client here
_tokens: Dict[str, Tuple[str, float, str]] = {}      # session hash -> (access token, expires, its project)
_wanted: Dict[str, str] = {}                         # session hash -> the project its token should be for
_checked: Dict[str, Tuple[float, Any]] = {}          # session hash -> (when, User)
_project_tried: Dict[str, float] = {}                # session hash -> when a missing project was last tried
_locks: Dict[str, asyncio.Lock] = {}
_project_locks: Dict[str, asyncio.Lock] = {}          # account id -> one finding or making its project


class SignedOut(Exception):
    """The session is over: jp-auth no longer accepts it."""


def client() -> AuthClient:
    global CLIENT
    if CLIENT is None:
        CLIENT = AuthClient()
    return CLIENT


def _hash(session_id: str) -> str:
    return hashlib.sha256(session_id.encode()).hexdigest()


def _forget(h: str) -> None:
    _tokens.pop(h, None)
    _wanted.pop(h, None)
    _checked.pop(h, None)
    _project_tried.pop(h, None)
    _locks.pop(h, None)


def recheck(account_id: str) -> None:
    """An admin changed this account: its open pages ask jp-auth again on their next call, not up to CHECK_S later."""
    for h, (_, user) in list(_checked.items()):
        if user is not None and user.id == account_id:
            _checked.pop(h, None)
            _project_tried.pop(h, None)


def _user(a):
    """A jp-auth account (services.jp_auth.Account) as the ``models.schema.User`` main's handlers take."""
    from models.schema import User
    return User(id=a.id, username=a.name, role="admin" if a.is_admin else "user")


# ---- the player's project ---------------------------------------------------------------------
async def _project(access: str, account) -> str:
    """The account's project id: the one remembered, else the oldest they own with the expected name, else a
    new one. AuthRefused when jp-auth won't let the account make one (D-16). A project made here gets its chat
    settings once narrative_engine answers; until then they are tried again at the next sign-in."""
    async with _project_locks.setdefault(account.id, asyncio.Lock()):    # two first sign-ins: one project
        return await _find_project(access, account)


async def _find_project(access: str, account) -> str:
    from services.ne_client import NE, NEError, fixed

    pid, ready = web_sessions.project_of(account.id)
    projects = await client().projects(access)
    if pid and not any(p.id == pid for p in projects):
        log.warning("account %s: its project %s is gone from jp-auth; another is made", account.id, pid)
        pid, ready = "", False
    if not pid:
        name = PROJECT_NAME.format(name=account.name)
        own = [p for p in projects if p.role == "owner" and p.name == name]
        if own:
            pid = sorted(own, key=lambda p: p.created_at)[0].id
        else:
            pid = (await client().create_project(access, name)).id
            log.info("account %s: project %s made", account.id, pid)
        web_sessions.keep_project(account.id, pid, False)
    if not ready:
        try:
            await NE(pid, fixed(access)).change_chat_settings(NEW_PROJECT_SETTINGS)
            web_sessions.keep_project(account.id, pid, True)
        except NEError as exc:
            log.warning("project %s: chat settings not set yet (%s)", pid, type(exc).__name__)
    return pid


# ---- sign-in ------------------------------------------------------------------------------------
async def authenticate(email: str, password: str, request: Any = None) -> Optional[dict]:
    """pytincture's AUTH_USER_AUTHENTICATOR. None is "wrong name or password"; the HTTP errors are
    turned into a message on the sign-in form by whimsy_web/sign_in_failover.py."""
    try:
        t = await client().sign_in(email or "", password or "")
    except AuthRefused as exc:
        if exc.code == "account-disabled":
            raise HTTPException(403, "This account is disabled") from None
        if exc.code == "too-many-attempts":
            raise HTTPException(429, "Too many attempts: wait a little") from None
        return None
    except AuthUnavailable:
        raise HTTPException(503, "Sign-in can't be reached") from None
    a = t.account
    try:
        project = await asyncio.wait_for(_project(t.access_token, a), PROJECT_SIGN_IN_S)
    except asyncio.TimeoutError:
        log.info("account %s signed in without a project (finding it took too long)", a.id)
        project = ""
    except (AuthRefused, AuthUnavailable) as exc:
        log.info("account %s signed in without a project (%s)", a.id, getattr(exc, "code", "") or type(exc).__name__)
        project = ""
    session_id = secrets.token_urlsafe(32)
    h = _hash(session_id)
    web_sessions.create(WebSession(h, a.id, a.name, a.is_admin, t.refresh_token, project))
    now = time.monotonic()
    _tokens[h] = (t.access_token, now + t.expires_in, "")      # the account's; for the project at the first call
    _wanted[h] = project
    _checked[h] = (now, _user(a))
    if not project:
        _project_tried[h] = now
    log.info("signed in: account %s", a.id)
    sweep_soon()
    _move_soon(a.id, project, h)
    return {"session": session_id}


# ---- each call ----------------------------------------------------------------------------------
async def ctx_for(claims: Optional[Mapping[str, Any]]):
    """The signed-in player's ``main.Ctx``, or None when the session is over (or there is none)."""
    import main

    sid = str((claims or {}).get("session") or "")
    if not sid:
        return None
    h = _hash(sid)
    row = web_sessions.get(h)
    if row is None:
        _forget(h)
        return None
    when, user = _checked.get(h, (0.0, None))
    if user is None or time.monotonic() - when > CHECK_S:
        try:
            user = _user(await client().me(await access_token(h)))
            _checked[h] = (time.monotonic(), user)
        except (SignedOut, AuthRefused):
            await end(h)
            return None
        except AuthUnavailable:
            if user is None or not _valid(h):
                return None
            # jp-auth is down but this session's token is still good: keep going until it isn't
    project = row.project_id or await _retry_project(h, row, user)
    return main._ctx_for(user, project, h)


async def _retry_project(h: str, row: WebSession, user) -> str:
    """D-16: a session signed in without a project tries again, at most every CHECK_S seconds."""
    if time.monotonic() - _project_tried.get(h, 0.0) <= CHECK_S:
        return ""
    _project_tried[h] = time.monotonic()
    try:
        account = SimpleNamespace(id=row.account_id, name=row.account_name)     # all _project reads
        project = await _project(await access_token(h), account)
    except (SignedOut, AuthRefused, AuthUnavailable):
        return ""
    if project:
        try:
            web_sessions.set_project(h, project)
        except KeyError:                           # signed out meanwhile
            return ""
        _wanted[h] = project
        _project_tried.pop(h, None)
        _move_soon(row.account_id, project, h)
    return project


def _valid(h: str) -> bool:
    """A cached token that hasn't nearly run out, for any project (enough to keep a page going)."""
    got = _tokens.get(h)
    return bool(got) and got[1] - MARGIN_S > time.monotonic()


def _fits(h: str) -> bool:
    """A valid cached token for the project this session should use (D-3)."""
    return _valid(h) and _tokens[h][2] == _wanted.get(h, "")


async def access_token(h: str) -> str:
    """An access token for this session, for its project once that is known, refreshed when due. SignedOut if
    jp-auth no longer accepts the session; AuthUnavailable if it can't be asked."""
    if h in _wanted and _fits(h):
        return _tokens[h][0]
    lock = _locks.setdefault(h, asyncio.Lock())
    async with lock:
        row = web_sessions.get(h)
        if row is None:
            raise SignedOut()
        _wanted[h] = row.project_id
        if _fits(h):                               # another call refreshed it meanwhile
            return _tokens[h][0]
        try:
            t = await client().refresh(row.refresh_token, row.project_id or None)
        except AuthRefused:
            raise SignedOut() from None
        _keep_refresh(h, t.refresh_token)
        _tokens[h] = (t.access_token, time.monotonic() + t.expires_in, row.project_id)
        return t.access_token


def _move_soon(account_id: str, project: str, h: str) -> None:
    """The project's characters to npc_maker, in the background (NPC_MAKER_PLAN.md S-4); nothing with the switch
    off, no project, or the move done."""
    from services import npc_move

    if project:
        npc_move.start(account_id, project, token_source(h))


AUTH_BACKOFF_S = 10.0     # after jp-auth failed to refresh a token, how long calls use what is cached instead
_auth_down = {"until": 0.0}


def _cached(h: str) -> str:
    got = _tokens.get(h)
    return got[0] if got and _valid(h) else ""


def token_source(h: str):
    """This session's access token for narrative_engine, asked for per request (NPC_MAKER_PLAN.md D-4).

    jp-auth down: the cached token while it is still good (for no project, it still reads), and for
    AUTH_BACKOFF_S no call waits on another refresh, so narrative_engine calls don't queue behind jp-auth.
    "" when there is none: the call goes without one, so reads keep working (narrative_engine refuses only
    writes to characters in npc_maker), and the next page call signs out a session jp-auth ended."""
    async def give() -> str:
        if time.monotonic() < _auth_down["until"] and not (h in _wanted and _fits(h)):
            return _cached(h)
        try:
            return await access_token(h)
        except AuthUnavailable:
            _auth_down["until"] = time.monotonic() + AUTH_BACKOFF_S
            return _cached(h)
        except (SignedOut, AuthRefused):
            return ""
    return give


def _keep_refresh(h: str, refresh: str) -> None:
    """The old refresh token is spent at jp-auth by now: losing the new one would end the session at the
    next refresh, so a failed write is tried again before giving up."""
    for attempt in range(3):
        try:
            web_sessions.set_refresh(h, refresh)
            return
        except KeyError:                           # the session ended meanwhile (sign-out, the sweep)
            raise SignedOut() from None
        except OSError:
            if attempt == 2:
                raise
            time.sleep(0.05 * (attempt + 1))


def refresh_token(h: str) -> Optional[str]:
    row = web_sessions.get(h)
    return row.refresh_token if row else None


async def jp_auth_up() -> bool:
    """jp-auth's own health route answers, its database included: for the page's status."""
    c = client()
    try:
        r = await c.http.get(c.base + "/api/health")
    except Exception:  # noqa: BLE001 - any failure is "down"
        return False
    return r.status_code == 200


# ---- sign-out -----------------------------------------------------------------------------------
async def end(h: str) -> None:
    """Forget this session here, and end it at jp-auth if it can be reached."""
    row = web_sessions.get(h)
    _forget(h)
    if row is None:
        return
    web_sessions.delete(h)
    try:
        await client().sign_out(row.refresh_token)
    except (AuthRefused, AuthUnavailable) as exc:
        log.info("jp-auth sign-out not done (%s); the session runs out by itself", type(exc).__name__)


# A session file nothing has written for this long can't be used again: pytincture's cookie lives at most
# 24 h (session_absolute_max_age_seconds) and at most 8 h idle, and a session in use rewrites its file at each
# token refresh (access tokens last minutes). Such a file still holds a live refresh token, so it goes, and
# the session is ended at jp-auth.
DEAD_AFTER_S = 24 * 3600
_sweeping: Optional[asyncio.Task] = None


async def sweep() -> int:
    """End every session left behind (its cookie is gone). Returns how many."""
    dead = web_sessions.unused_for(DEAD_AFTER_S)
    for h in dead:
        await end(h)
    if dead:
        log.info("ended %d session(s) left behind", len(dead))
    return len(dead)


def sweep_soon() -> None:
    """Start a sweep in the background, unless one is running."""
    global _sweeping
    if _sweeping is None or _sweeping.done():
        _sweeping = asyncio.get_running_loop().create_task(sweep())


async def sign_out(claims: Optional[Mapping[str, Any]]) -> None:
    sid = str((claims or {}).get("session") or "")
    if sid:
        await end(_hash(sid))


async def close() -> None:
    global CLIENT
    if _sweeping is not None and not _sweeping.done():
        _sweeping.cancel()
    if CLIENT is not None:
        await CLIENT.close()
        CLIENT = None
