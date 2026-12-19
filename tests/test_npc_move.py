"""A project moves to npc_maker after sign-in, in the background (NPC_MAKER_PLAN.md S-4, D-2, D-9, D-10), through
the real sign-in (tests/fake_auth.py) and the fake narrative_engine (tests/conftest.py), whose `answer` stands
in for narrative_engine's two routes here.

    .venv/bin/python -m pytest -q tests/test_npc_move.py
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging

import httpx
import pytest

from services import npc_move, web_sessions
from tests.fake_auth import PASSWORD
from whimsy_web import auth


class Engine:
    """narrative_engine's source and move routes for one test: `source`, what the move answers, and a gate the
    move waits on so a test can see sign-in return first."""

    def __init__(self, fake):
        self.source = "local"
        self.reply = {"dry_run": False, "moved": [{"id": "t1"}, {"id": "t2"}], "failed": [], "switched": True,
                      "source": "npc_maker"}
        self.status = 200
        self.down = False
        self.gate: asyncio.Event | None = None
        self.asked: list = []
        fake.answer = self

    def __call__(self, req):
        tail = req.url.path.rsplit("/templates/", 1)[-1] if "/templates/" in req.url.path else ""
        if tail not in ("source", "move-to-npc-maker"):
            return None
        self.asked.append((tail, req.headers.get("authorization", "")))
        if self.down:
            raise httpx.ConnectError("down", request=req)
        if tail == "source":
            return httpx.Response(200, json={"source": self.source, "moved": 0, "left": 2})
        if self.status != 200:
            return httpx.Response(self.status, headers={"content-type": "application/problem+json"},
                                  json={"type": "urn:narrative-engine:problem:forbidden", "detail": "no"})
        return self._after_gate()

    async def _after_gate(self):
        if self.gate is not None:
            await self.gate.wait()
        if self.reply.get("switched"):
            self.source = "npc_maker"
        return httpx.Response(200, json=self.reply)

    def moves(self):
        return [a for a in self.asked if a[0] == "move-to-npc-maker"]


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("WHIMSY_NPC_MAKER", "on")
    npc_move._running.clear()
    yield
    npc_move._running.clear()


def _person(jp, name="Gale"):
    boss = next((a for a in jp.store.accts.values() if a.is_admin), None) or jp.store.create_admin("Root Admin", "admin password 1")
    _, code = jp.store.create_invite(boss.id)
    made = jp.store.create_account(code, name, PASSWORD)
    jp.store.update_account(boss.id, made.id, can_create_projects=True)
    return made


async def _sign_in_and_settle(name="Gale"):
    claims = await auth.authenticate(name, PASSWORD)
    await asyncio.gather(*list(npc_move._tasks), return_exceptions=True)
    return claims


def _project(claims):
    return web_sessions.get(auth._hash(claims["session"]))


def _role(header):
    body = header.removeprefix("Bearer ").split(".")[1]
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


def test_a_local_project_moves_after_sign_in_with_the_owners_token(on, jp_auth, narrative_engine):
    ne = Engine(narrative_engine)
    gale = _person(jp_auth)
    claims = asyncio.run(_sign_in_and_settle())
    row = _project(claims)
    assert [a[0] for a in ne.asked] == ["source", "move-to-npc-maker"]
    for _, header in ne.asked:
        got = _role(header)
        assert got["project_id"] == row.project_id and got["role"] == "owner"
    assert web_sessions.moved_at(gale.id, row.project_id)
    assert npc_move.on_npc_maker(gale.id, row.project_id)
    asyncio.run(_sign_in_and_settle())                                   # moved: the next sign-in asks nothing
    assert len(ne.asked) == 2


def test_sign_in_returns_while_the_move_runs(on, jp_auth, narrative_engine):
    ne = Engine(narrative_engine)
    gale = _person(jp_auth)

    async def go():
        ne.gate = asyncio.Event()
        claims = await asyncio.wait_for(auth.authenticate("Gale", PASSWORD), 2)    # not held by the move
        pid = _project(claims).project_id
        assert claims and not web_sessions.moved_at(gale.id, pid)
        await asyncio.sleep(0)
        assert pid in npc_move._running
        ne.gate.set()
        await asyncio.gather(*list(npc_move._tasks))
        return pid
    pid = asyncio.run(go())
    assert web_sessions.moved_at(gale.id, pid) and not npc_move._running


def test_a_project_already_on_npc_maker_is_only_recorded(on, jp_auth, narrative_engine):
    ne = Engine(narrative_engine)
    ne.source = "npc_maker"
    gale = _person(jp_auth)
    claims = asyncio.run(_sign_in_and_settle())
    assert [a[0] for a in ne.asked] == ["source"]
    assert web_sessions.moved_at(gale.id, _project(claims).project_id)


@pytest.mark.parametrize("trouble", ["failed", "refused", "down"])
def test_a_move_that_fails_records_nothing_and_the_next_sign_in_tries_again(on, jp_auth, narrative_engine, trouble, caplog):
    caplog.set_level(logging.INFO)
    ne = Engine(narrative_engine)
    if trouble == "failed":
        ne.reply = {"dry_run": False, "moved": [{"id": "t1"}], "failed": [{"id": "t2", "detail": "x"}],
                    "switched": False, "source": "local"}
    elif trouble == "refused":
        ne.status = 403
    else:
        ne.down = True
    gale = _person(jp_auth)
    claims = asyncio.run(_sign_in_and_settle())
    pid = _project(claims).project_id
    assert not web_sessions.moved_at(gale.id, pid)
    ne.reply = {"dry_run": False, "moved": [{"id": "t2"}], "failed": [], "switched": True, "source": "npc_maker"}
    ne.status, ne.down = 200, False
    asyncio.run(_sign_in_and_settle())
    assert web_sessions.moved_at(gale.id, pid)
    for _, header in ne.asked:
        assert header.removeprefix("Bearer ") not in caplog.text


def test_two_sign_ins_at_once_start_one_move(on, jp_auth, narrative_engine, monkeypatch):
    ne = Engine(narrative_engine)
    _person(jp_auth)
    real, started = npc_move.move, []

    async def counted(*args):
        started.append(args[1])
        return await real(*args)
    monkeypatch.setattr(npc_move, "move", counted)

    async def go():
        ne.gate = asyncio.Event()
        await auth.authenticate("Gale", PASSWORD)
        await auth.authenticate("Gale", PASSWORD)
        await asyncio.sleep(0)
        ne.gate.set()
        while any(not t.done() for t in npc_move._tasks):              # a move may start another meanwhile
            await asyncio.gather(*list(npc_move._tasks))
    asyncio.run(go())
    assert len(started) == 1 and len(ne.moves()) == 1


def test_switched_off_nothing_is_asked(jp_auth, narrative_engine, monkeypatch):
    monkeypatch.delenv("WHIMSY_NPC_MAKER", raising=False)
    ne = Engine(narrative_engine)
    gale = _person(jp_auth)
    claims = asyncio.run(_sign_in_and_settle())
    assert ne.asked == [] and not npc_move._tasks
    assert not npc_move.on_npc_maker(gale.id, _project(claims).project_id)


def test_a_project_found_after_sign_in_moves_then(on, jp_auth, narrative_engine, monkeypatch):
    ne = Engine(narrative_engine)
    boss = jp_auth.store.create_admin("Root Admin", "admin password 1")
    _, code = jp_auth.store.create_invite(boss.id)
    gale = jp_auth.store.create_account(code, "Gale", PASSWORD)           # may not make projects yet

    async def go():
        claims = await auth.authenticate("Gale", PASSWORD)
        assert ne.asked == []
        jp_auth.store.update_account(boss.id, gale.id, can_create_projects=True)
        monkeypatch.setattr(auth, "CHECK_S", 0.0)
        cur = await auth.ctx_for(claims)
        await asyncio.gather(*list(npc_move._tasks))
        return cur.project
    pid = asyncio.run(go())
    assert pid and web_sessions.moved_at(gale.id, pid)


def test_another_project_starts_unmoved_and_keep_project_keeps_the_move(on, jp_auth):
    gale = _person(jp_auth)
    web_sessions.keep_project(gale.id, "p1", False)
    web_sessions.keep_moved(gale.id, "p1", "2026-12-14T00:00:00+00:00")
    web_sessions.keep_project(gale.id, "p1", True)                        # chat settings set: the move stays
    assert web_sessions.moved_at(gale.id, "p1") and web_sessions.project_of(gale.id) == ("p1", True)
    web_sessions.keep_moved(gale.id, "p2", "x")                           # not its project: nothing
    assert web_sessions.moved_at(gale.id, "p2") == ""
    web_sessions.keep_project(gale.id, "p2", False)
    assert web_sessions.moved_at(gale.id, "p2") == "" and web_sessions.moved_at(gale.id, "p1") == ""


def test_an_odd_answer_is_logged_and_the_move_tried_again(on, jp_auth, narrative_engine, caplog):
    ne = Engine(narrative_engine)
    ne.reply = ["not", "a", "dict"]
    gale = _person(jp_auth)
    claims = asyncio.run(_sign_in_and_settle())
    assert not web_sessions.moved_at(gale.id, _project(claims).project_id)
    assert "the move to npc_maker failed" in caplog.text
