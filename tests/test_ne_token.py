"""A signed-in player's calls to narrative_engine carry their project's access token (NPC_MAKER_PLAN.md S-2,
D-3, D-4), through the real sign-in (tests/fake_auth.py) and the fake narrative_engine (tests/conftest.py).

    .venv/bin/python -m pytest -q tests/test_ne_token.py
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging

from services import cards
from tests.fake_auth import signed_in
from whimsy_web import auth


def run(coro):
    return asyncio.run(coro)


def _claims(header: str) -> dict:
    body = header.removeprefix("Bearer ").split(".")[1]
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


def test_a_signed_in_players_calls_carry_their_project_token(jp_auth, narrative_engine):
    cur = signed_in(jp_auth, "Gale")
    narrative_engine.requests.clear()
    run(cards.raw_all(cur))
    run(cards.raw(cur, "nobody"))
    assert narrative_engine.requests
    for req in narrative_engine.requests:
        got = _claims(req.headers["authorization"])
        assert got["project_id"] == cur.project and got["role"] == "owner"


def test_a_chat_stream_carries_it_too(jp_auth, narrative_engine):
    from services.cards import _ne
    cur = signed_in(jp_auth, "Gale")
    narrative_engine.requests.clear()

    async def go():
        try:
            async for _ in _ne(cur).chat_turn("c1", {"text": "hi"}):
                pass
        except Exception:  # noqa: BLE001 - the fake has no such chat; only the request matters
            pass
    run(go())
    [req] = narrative_engine.requests
    assert _claims(req.headers["authorization"])["project_id"] == cur.project


def test_a_new_projects_chat_settings_go_with_the_sign_in_token(jp_auth, narrative_engine):
    signed_in(jp_auth, "Gale")
    [req] = [r for r in narrative_engine.requests if r.url.path.endswith("/chat-settings")]
    assert req.headers["authorization"].startswith("Bearer ")


def test_a_session_jp_auth_ended_sends_no_token_and_the_read_still_works(jp_auth, narrative_engine):
    cur = signed_in(jp_auth, "Gale")
    jp_auth.store.sessions.clear()
    auth._tokens.clear()
    narrative_engine.requests.clear()
    assert run(cards.raw_all(cur)) == []
    assert narrative_engine.requests and "authorization" not in narrative_engine.requests[0].headers


def test_no_session_no_token(narrative_engine):
    from types import SimpleNamespace
    narrative_engine.requests.clear()
    run(cards.raw_all(SimpleNamespace(project="p1", session="")))
    assert "authorization" not in narrative_engine.requests[0].headers


def test_the_token_reaches_no_log_and_no_page_answer(jp_auth, narrative_engine, caplog):
    from appcode.bff.studio import Studio
    caplog.set_level(logging.DEBUG)
    cur = signed_in(jp_auth, "Gale")
    tok = run(auth.access_token(cur.session))
    got = run(Studio(_user=cur.claims).load(""))
    assert tok not in json.dumps(got, default=str) and tok not in caplog.text


# ---- jp-auth down (review of NPC_MAKER_PLAN.md, D-21) --------------------------------------------------
def test_jp_auth_down_uses_the_cached_token_and_backs_off(jp_auth, narrative_engine, monkeypatch):
    import time
    from services.jp_auth import AuthUnavailable

    cur = signed_in(jp_auth, "Gale")
    tok = run(auth.access_token(cur.session))
    t = auth._tokens[cur.session]
    auth._tokens[cur.session] = (t[0], time.monotonic() + 600, "other")   # good, but due for a project refresh
    asked = []

    async def down(*a, **k):
        asked.append(1)
        raise AuthUnavailable("down")
    monkeypatch.setattr(auth.client(), "refresh", down)
    narrative_engine.requests.clear()
    run(cards.raw_all(cur))
    run(cards.raw_all(cur))
    assert len(asked) == 1                                               # backed off after the first failure
    assert all(r.headers["authorization"] == f"Bearer {tok}" for r in narrative_engine.requests)
    monkeypatch.setattr(auth, "_auth_down", {"until": 0.0})
    auth._tokens.clear()                                                 # nothing cached: no header, no error
    narrative_engine.requests.clear()
    run(cards.raw_all(cur))
    assert "authorization" not in narrative_engine.requests[0].headers
