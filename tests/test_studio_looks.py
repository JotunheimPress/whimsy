"""Looks in the Studio, as npc_maker's (PORTRAIT_PARITY_PLAN.md S-2, D-5): kept in `extensions.whimsy.look`, saved
through narrative_engine like every field, shown only on a project on npc_maker.

    .venv/bin/python -m pytest -q tests/test_studio_looks.py
"""
from __future__ import annotations

import asyncio

import pytest

from appcode.bff.studio import Studio
from models.schema import CharacterCard
from services import cards, npc_looks, web_sessions
from tests.fake_auth import signed_in


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def setup(jp_auth, narrative_engine, monkeypatch):
    monkeypatch.setenv("WHIMSY_NPC_MAKER", "on")
    cur = signed_in(jp_auth, "Gale")
    web_sessions.keep_moved(cur.user.id, cur.project, "2026-12-14T00:00:00+00:00")
    card = run(cards.create(cur, CharacterCard(name="Mara", extensions={"whimsy": {"writing": {"reply_length": "short"}}})))
    return cur, card, Studio(_user=cur.claims), narrative_engine


def test_looks_save_through_narrative_engine_and_read_back(setup):
    cur, card, studio, ne = setup
    look = {"hair": "  salt-grey\n braid ", "clothing": "an oilskin coat", "eyes": "", "mood": "not a look field",
            "face": "x" * 300}
    r = run(studio.save(card.id, {"name": "Mara"}, look=look))
    assert r["ok"], r
    stored = ne.templates[cur.project][card.id]
    ext = stored["extra"]["card"]["extensions"]["whimsy"]
    assert ext["look"] == {"hair": "salt-grey braid", "clothing": "an oilskin coat", "face": "x" * 200}
    assert ext["writing"] == {"reply_length": "short"}              # the card's other settings stay
    got = run(studio.load(card.id))["card"]
    assert got["look"] == ext["look"] and got["npc_maker"] is True


def test_emptied_looks_go_and_a_save_without_looks_keeps_them(setup):
    cur, card, studio, ne = setup
    run(studio.save(card.id, {"name": "Mara"}, look={"hair": "grey"}))
    run(studio.save(card.id, {"name": "Mara Vell"}))                # an old page: no look sent
    assert run(studio.load(card.id))["card"]["look"] == {"hair": "grey"}
    run(studio.save(card.id, {"name": "Mara Vell"}, look={"hair": " "}))
    assert run(studio.load(card.id))["card"]["look"] == {}
    assert "look" not in ne.templates[cur.project][card.id]["extra"]["card"]["extensions"].get("whimsy", {})


def test_a_new_character_gets_looks_but_cant_draw_yet(setup):
    _, _, studio, _ = setup
    new = run(studio.load(""))["card"]
    assert (new["npc_maker"], new["can_draw"], new["look"]) == (True, False, {})
    r = run(studio.save("", {"name": "Wren"}, look={"age": "about forty"}))
    assert run(studio.load(r["id"]))["card"]["look"] == {"age": "about forty"}


def test_an_older_npc_maker_card_reads_its_looks(setup):
    """npc_maker kept Looks under `pantheon` before 2026-12-14; the card model folds that into `whimsy`."""
    old = CharacterCard(name="Old", extensions={"pantheon": {"look": {"eyes": "pale green eyes"}}})
    assert npc_looks.look_of(old) == {"eyes": "pale green eyes"}


def test_a_local_project_has_no_looks(setup, monkeypatch):
    cur, card, studio, _ = setup
    web_sessions.keep_project(cur.user.id, "another", True)            # not moved
    assert run(studio.load(card.id))["card"]["npc_maker"] is False
    monkeypatch.setenv("WHIMSY_NPC_MAKER", "off")
    web_sessions.keep_moved(cur.user.id, cur.project, "2026-12-14T00:00:00+00:00")
    assert run(studio.load(card.id))["card"]["npc_maker"] is False


def test_the_rules_are_npc_makers():
    """The same as npc_maker's services/card_text.py (sibling checkout), so either app reads the other's."""
    from pathlib import Path
    src = Path(__file__).resolve().parents[2] / "npc_maker" / "services" / "card_text.py"
    if not src.exists():
        pytest.skip("no npc_maker checkout beside this one")
    import ast
    values = {t.id: ast.literal_eval(n.value) for n in ast.parse(src.read_text()).body
              if isinstance(n, ast.Assign) for t in n.targets
              if isinstance(t, ast.Name) and t.id in ("LOOK_FIELDS", "LOOK_CHARS", "SETTINGS_KEY")}
    assert values == {"LOOK_FIELDS": npc_looks.LOOK_FIELDS, "LOOK_CHARS": npc_looks.LOOK_CHARS,
                      "SETTINGS_KEY": npc_looks.KEY}
