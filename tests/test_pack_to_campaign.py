"""An adventure pack ends in a campaign (WHIMSY_SERVICES_PLAN.md D-38): a pack with its persona starts as that
persona; without one, the new-campaign wizard makes a persona in the same step instead of sending the player
away. Against the fakes in tests/ne_campaigns.py and tests/ne_files.py.

    .venv/bin/python -m pytest -q tests/test_pack_to_campaign.py
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path


from appcode.bff.campaigns import Campaigns
from services import catalog
from tests.ne_files import adventure_pack
from tests.test_files_ne import CSRF, client, upload

UI = Path(__file__).resolve().parents[1] / "appcode" / "ui"


def run(coro):
    return asyncio.run(coro)


def imported(cur, narrative_engine, persona: str = "") -> dict:  # noqa: F811
    c = client(cur)
    up = upload(c, "adventure", adventure_pack(persona=persona))
    return c.post(f"/pmedia/adventure/import/{up}/finish", headers=CSRF).json()["report"]


def test_a_pack_with_its_persona_starts_a_campaign_as_them(cur, narrative_engine):  # noqa: F811
    rep = imported(cur, narrative_engine, persona="Rowan")
    assert rep["player_id"] in narrative_engine.store("players", cur.project)
    r = run(Campaigns(_user=cur.claims).create(rep["world_id"], rep["player_id"], rep["scenario_id"]))
    assert r["ok"], r
    sent = json.loads(narrative_engine.calls("POST", "/campaigns")[-1].content)
    assert (sent["player_id"], sent["scenario_id"]) == (rep["player_id"], rep["scenario_id"])
    assert run(catalog.default_id(cur)) == rep["player_id"]   # none was in use: the page now names them


def test_without_a_persona_the_campaign_makes_one_and_it_is_in_use(cur, narrative_engine):  # noqa: F811
    rep = imported(cur, narrative_engine)
    assert rep["player_id"] == "" and not narrative_engine.store("players", cur.project)
    b = Campaigns(_user=cur.claims)
    r = run(b.create(rep["world_id"], "", rep["scenario_id"], "",
                     {"name": " Rowan Halden ", "pronouns": "he/him", "description": "Heir to Haldon.", "is_default": False}))
    assert r["ok"], r
    (pc,) = narrative_engine.store("players", cur.project).values()
    assert (pc["name"], pc["pronouns"], pc["description"]) == ("Rowan Halden", "he/him", "Heir to Haldon.")
    assert json.loads(narrative_engine.calls("POST", "/campaigns")[-1].content)["player_id"] == pc["id"]
    assert run(catalog.default_id(cur)) == pc["id"]            # none was in use: now this one is
    r = run(b.create(rep["world_id"], "", rep["scenario_id"], "", {"name": "Second"}))
    assert r["ok"] and run(catalog.default_id(cur)) == pc["id"]   # one in use stays in use


def test_a_new_persona_needs_a_name_and_nothing_is_made_without_one(cur, narrative_engine):  # noqa: F811
    rep = imported(cur, narrative_engine)
    r = run(Campaigns(_user=cur.claims).create(rep["world_id"], "", rep["scenario_id"], "", {"name": "  "}))
    assert r == {"ok": False, "error": "give who you play a name", "field": "name"}
    assert not narrative_engine.store("players", cur.project) and not narrative_engine.calls("POST", "/campaigns")
    assert run(Campaigns(_user=cur.claims).create(rep["world_id"], "", "", "")) == {"ok": False, "error": "choose who you play"}


def test_the_page_never_sends_a_player_away_to_make_a_persona():
    camps, adv = (UI / "campaigns.py").read_text(), (UI / "adventure.py").read_text()
    for src in (camps, adv):
        assert "Make a persona first" not in src and 'go("personas")' not in src
    assert 'New persona…' in camps and 'id="cw-new-name"' in camps
    assert "any(o[\"id\"] == s[\"persona_id\"]" in camps          # a deleted persona doesn't empty "You play"
    assert "await play_pack(view, rep[\"world_id\"], rep.get(\"scenario_id\") or \"\", rep.get(\"player_id\") or \"\"" in adv
    play = adv[adv.index("async def play_pack"):adv.index("async def import_seed_pack")]
    assert "if player_id:" in play and "Campaigns().create(world_id, player_id, scenario_id" in play
    assert "Wizard(view, world_id, scenario_id" in play
    assert 'checked" if pack.get("persona", True)' in adv        # a pack carries its persona by default (D-3)


def test_a_failed_start_says_which_persona_it_made_and_the_retry_makes_no_other(cur, narrative_engine):  # noqa: F811
    import httpx

    rep = imported(cur, narrative_engine)
    narrative_engine.answer = lambda req: (httpx.Response(503, json={"detail": "busy"})
                                           if req.method == "POST" and req.url.path.endswith("/campaigns") else None)
    b = Campaigns(_user=cur.claims)
    r = run(b.create(rep["world_id"], "", rep["scenario_id"], "", {"name": "Rowan"}))
    (pc,) = narrative_engine.store("players", cur.project).values()
    assert r["ok"] is False and r["persona"] == {"id": pc["id"], "name": "Rowan"}
    narrative_engine.answer = None
    assert run(b.create(rep["world_id"], r["persona"]["id"], rep["scenario_id"]))["ok"]   # what the wizard sends next
    assert len(narrative_engine.store("players", cur.project)) == 1


def test_a_started_campaign_is_reported_even_if_marking_its_persona_fails(cur, narrative_engine, monkeypatch):  # noqa: F811
    rep = imported(cur, narrative_engine, persona="Rowan")

    async def broken(_cur):
        raise KeyError("default_player_id")
    monkeypatch.setattr(catalog, "default_id", broken)
    r = run(Campaigns(_user=cur.claims).create(rep["world_id"], rep["player_id"], rep["scenario_id"]))
    assert r["ok"] and r["id"]


def test_the_wizard_starts_once_and_keeps_a_persona_a_failed_start_made():
    camps = (UI / "campaigns.py").read_text()
    assert 'not getattr(self, "busy", False)' in camps and "btn.disabled = True" in camps
    assert 'if r.get("persona"):' in camps and "self._keep(r[\"persona\"])" in camps
