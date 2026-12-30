"""Shared secrets in play (SHARED_SECRETS_PLAN.md S-2, S-3): who is answering, and letting someone in on one.

    .venv/bin/python -m pytest -q tests/test_secrets_in_play.py
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from tests.test_campaigns_ne import body, drain, harbor, run  # noqa: F401

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "appcode"))
from ui import shared_secrets as ui  # noqa: E402


def member(mid, name, presence="present", status="active"):
    return {"id": mid, "display_name": name, "presence": presence, "status": status}


CAST = {m["id"]: m for m in (member("me", "Ann"), member("w", "Wren"), member("z", "Zed"), member("t", "<Tom>", "absent"),
                             member("a", "Abe", "absent"), member("g", "Gone", "present", "archived"))}
FACT = {"id": "origin", "title": "Where Wren came from", "content": "She is the heir.", "visibility": "restricted",
        "guarded": True, "cover": "A baker's daughter.", "known_by": ["me", "w"]}
KNOWN = {"id": "origin", "name": "Where Wren came from", "content": "She is the heir.", "guarded": True,
         "cover": "A baker's daughter.", "known_by": ["me", "w"]}


# ---- S-2 ----
def test_the_page_is_told_who_is_answering(harbor, narrative_engine):  # noqa: F811
    b, cid, *_ = harbor
    narrative_engine.campaigns.turn_script = [
        ("writing", {"name": "Gérard"}), ("text", {"delta": "Aye."}), ("writing", {"name": ""}), ("retry", {}),
        ("writing", {}), ("text", {"delta": "Rain."}), ("error", {"error": "stopped"})]
    assert drain(b.turn(cid, "I wait.")) == [{"writing": "Gérard"}, {"token": "Aye."}, {"writing": ""}, {"retry": True},
                                             {"writing": ""}, {"token": "Rain."}, {"error": "stopped"}]
    assert ui.answering("Gérard") == "Gérard is answering…" and ui.answering("") == "The narrator is writing…"


def test_a_turn_without_it_is_as_before(harbor, narrative_engine):  # noqa: F811
    b, cid, *_ = harbor
    evs = drain(b.turn(cid, "I knock."))
    assert not any("writing" in e for e in evs) and [e["token"] for e in evs if "token" in e] == ["Rain ", "falls."]


def test_stopping_halfway_closes_the_engines_stream():
    from services import campaign_view
    closed = []

    async def engine():
        try:
            yield "writing", {"name": "Gérard"}
            yield "text", {"delta": "Aye"}
            await asyncio.sleep(30)
        finally:
            closed.append(True)

    async def stop():
        s = campaign_view.pinged(campaign_view.relay(engine()))
        got = [await anext(s), await anext(s)]
        await s.aclose()
        await asyncio.sleep(0.05)
        return got, list(closed)                   # now, not once the loop has ended and closed everything
    assert run(stop()) == ([{"writing": "Gérard"}, {"token": "Aye"}], [True])


# ---- S-3 ----
def test_opening_says_who_knows_a_shared_secret_and_letting_someone_in_adds_them(harbor, narrative_engine, cur):  # noqa: F811
    b, cid, world, persona, sc, mara, tom = harbor
    mid = f"m-{mara.id}"
    narrative_engine.campaigns.facts = [{**FACT, "known_by": [persona.id]},
                                        {"id": "vault", "title": "The vault", "content": "Below.", "visibility": "undiscovered"}]
    known = run(b.open(cid))["known"]
    assert known[0] == {**KNOWN, "known_by": [persona.id]} and "guarded" not in known[1]
    r = run(b.let_in(cid, mid, "origin"))
    assert r["ok"] and r["revision"] > 1
    assert body(narrative_engine.calls("POST", f"/cast/{mid}")[0]) == {"action": "tell", "fact_id": "origin"}
    assert run(b.open(cid))["known"][0]["known_by"] == [persona.id, mid]
    again = run(b.let_in(cid, mid, "origin"))
    assert not again["ok"] and "already knows it" in again["error"]             # the service's words
    assert not run(b.let_in(cid, "nobody", "origin"))["ok"] and not run(b.let_in(cid, mid, "nothing"))["ok"]
    n = len(narrative_engine.requests)
    assert run(b.let_in(cid, "", "origin"))["error"] == "choose who to let in on it" and len(narrative_engine.requests) == n
    narrative_engine.down = True
    assert not run(b.let_in(cid, mid, "origin"))["ok"]


def test_who_can_learn_it():
    assert [m["id"] for m in ui.can_learn(KNOWN, CAST)] == ["z", "t", "a"]       # here first; never the archived or who knows
    assert ui.can_learn({**KNOWN, "known_by": ["*"]}, CAST) == []


def test_the_scene_tab_and_the_dialog():
    h = ui.known_html(KNOWN, CAST)
    assert "Known by Ann, Wren." in h and "A baker&#x27;s daughter." in h and 'data-let-in="origin"' in h
    assert "data-let-in" not in ui.known_html({**KNOWN, "known_by": list(CAST)}, CAST)       # nobody left
    plain = ui.known_html({"id": "v", "name": "Vault", "content": "<b>"}, CAST)
    assert plain == '<li><b>Vault</b> <span class="pt-dim">&lt;b&gt;</span></li>'
    d = ui.let_in_html(KNOWN, CAST)
    assert "&lt;Tom&gt; (away)" in d and "Zed (here)" in d and "Wren (" not in d and "Gone" not in d
