"""RPG phase 6 (RPG_PLAN.md): the BFF behind the campaign screens (appcode/bff/campaigns.py)
and the scenario editor's world fields. The screens themselves are checked in a browser
(tests/smoke_web.py on a scratch library).

    .venv/bin/python -m pytest -q tests/test_campaign_screens.py
"""
from __future__ import annotations

import asyncio

from tests.ne_helpers import ne_world as _world

from appcode.bff.campaigns import Campaigns
from appcode.bff.people import People


def _bff(cur):
    return Campaigns(_user=cur.claims)


def _run(coro):
    return asyncio.run(coro)


def test_signed_out_is_refused():
    r = _run(Campaigns(_user={}).overview())
    assert r == {"ok": False, "error": "not signed in", "signed_out": True}


# The wizard, opening a campaign and its turn are narrative_engine's since S-6: tests/test_campaigns_ne.py.


def test_the_world_editor_saves_and_keeps_what_it_doesnt_show(cur, narrative_engine):
    from services import catalog

    b = _bff(cur)
    r = _run(b.save_world("", {"name": "  "}))
    assert r == {"ok": False, "error": "a world needs a name", "field": "name"}
    r = _run(b.save_world("", {"name": "Harbor", "lore": [{"name": "Debt", "content": "Owed.",
                                                            "visibility": "narrator", "access": []}]}))
    wid = r["world"]["id"]
    stored = narrative_engine.store("worlds", cur.project)[wid]
    stored.update(extra={"currency": "shells"}, seed_id="harbor")
    r = _run(b.save_world(wid, {"name": "Harbour", "relationship_mode": "numeric"}))
    saved = _run(catalog.world(cur, wid))
    assert (saved.name, saved.relationship_mode, saved.extra, saved.seed_id) == ("Harbour", "numeric",
                                                                                  {"currency": "shells"}, "harbor")
    assert saved.lore[0].visibility == "narrator"
    assert [x["name"] for x in _run(b.worlds())["worlds"]] == ["Harbour"]
    assert _run(b.delete_world(wid))["ok"]


def test_the_scenario_editor_sets_world_start_and_cast(cur):
    world, persona, sc, mara, tom = _world(cur)
    ppl = People(_user=cur.claims)
    assert [w["name"] for w in _run(ppl.presets())["worlds"]] == ["Lantern Harbor"]
    r = _run(ppl.save_preset(sc.id, {"world_id": world.id, "start_location": "The docks",
                                     "cast": [tom.id, "ghost", tom.id]}))
    assert r["ok"]
    from services import catalog
    saved = _run(catalog.preset(cur, sc.id))
    assert (saved.start_location, saved.cast, saved.start_date) == ("The docks", [tom.id], "Spring")
    r = _run(ppl.save_preset(sc.id, {"world_id": "gone"}))
    assert r == {"ok": False, "field": "world_id", "error": "that world no longer exists"}
