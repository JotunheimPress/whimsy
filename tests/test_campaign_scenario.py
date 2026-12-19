"""A campaign's Scenario tab reads the scenario it started from (CAMPAIGN_SCENARIO_PLAN.md S-1), against the
fake in tests/ne_campaigns.py.

    .venv/bin/python -m pytest -q tests/test_campaign_scenario.py
"""
from __future__ import annotations

import asyncio

from tests.ne_helpers import ne_world as _world

from appcode.bff.campaigns import Campaigns


def run(coro):
    return asyncio.run(coro)


def started(cur):
    world, persona, sc, mara, tom = _world(cur)
    b = Campaigns(_user=cur.claims)
    r = run(b.create(world.id, persona.id, sc.id, ""))
    assert r["ok"], r
    return b, r["id"], sc, mara


def test_the_tab_gets_the_kept_copy_as_the_player_sees_it(cur, narrative_engine):  # noqa: F811
    b, cid, sc, mara = started(cur)
    r = run(b.scenario(cid))
    assert r["ok"] and r["kept"] and not r["changed"] and not r["deleted"] and not r["secrets_included"]
    s = r["scenario"]
    assert (s["name"], s["start_location"], s["start_date"]) == ("Arrival", "The pier", "Spring")
    assert s["at_start"] == ["Mara Vell"]
    assert s["opening"] == [{"kind": "narrator", "text": "The ferry docks."}]
    assert s["setup_hidden"] == 1
    assert "Tom saw the wreck" not in str(r)
    assert r["current"]["id"] == sc.id
    sent = narrative_engine.calls("GET", f"/campaigns/{cid}/scenario")[0]
    assert "secrets" not in str(sent.url)


def test_secrets_bring_the_setup(cur, narrative_engine):  # noqa: F811
    b, cid, _sc, _mara = started(cur)
    r = run(b.scenario(cid, True))
    assert r["secrets_included"]
    assert {"kind": "note_ai", "text": "Tom saw the wreck."} in r["scenario"]["opening"]
    assert r["scenario"]["setup_hidden"] == 0
    assert "secrets=true" in str(narrative_engine.calls("GET", f"/campaigns/{cid}/scenario")[-1].url)


def test_an_edited_or_deleted_scenario_is_said(cur, narrative_engine):  # noqa: F811
    b, cid, sc, _mara = started(cur)
    narrative_engine.store("scenarios", cur.project)[sc.id]["description"] = "Now it's winter."
    assert run(b.scenario(cid))["changed"]
    del narrative_engine.store("scenarios", cur.project)[sc.id]
    r = run(b.scenario(cid))
    assert r["deleted"] and r["kept"] and r["current"] is None and r["scenario"]["name"] == "Arrival"


def test_a_campaign_without_a_copy_shows_the_scenario_as_it_is_now(cur, narrative_engine):  # noqa: F811
    b, cid, sc, _mara = started(cur)
    narrative_engine.campaigns.store(cur.project)[cid]["kept"] = None
    r = run(b.scenario(cid))
    assert r["ok"] and not r["kept"]
    assert r["scenario"]["name"] == "Arrival" and r["scenario"]["at_start"] == ["Mara Vell"]
    assert r["scenario"]["setup_hidden"] == 1 and "Tom saw the wreck" not in str(r)


def test_an_older_narrative_engine_or_none_at_all_is_said(cur, narrative_engine):  # noqa: F811
    b, cid, _sc, _mara = started(cur)
    narrative_engine.campaigns.old_engine = True
    r = run(b.scenario(cid))
    assert r["ok"] is False and r["old_engine"]
    narrative_engine.campaigns.old_engine = False
    narrative_engine.down = True
    r = run(b.scenario(cid))
    narrative_engine.down = False
    assert r["ok"] is False and not r.get("old_engine")


# ---- S-3: the list names each campaign's scenario and character ----
def test_the_list_names_the_scenario_and_character(cur, narrative_engine):  # noqa: F811
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "appcode"))
    from ui.campaign_row import matches, subtitle

    b, cid, sc, _mara = started(cur)
    c = next(x for x in run(b.overview())["campaigns"] if x["id"] == cid)
    assert (c["scenario"], c["persona"]) == ("Arrival", "Wren")
    assert subtitle(c).startswith("Lantern Harbor · Arrival · Wren")
    assert matches(c, "arrival wren") and not matches(c, "winter")
    del narrative_engine.store("scenarios", cur.project)[sc.id]
    c = next(x for x in run(b.overview())["campaigns"] if x["id"] == cid)
    assert c["scenario"] == "" and subtitle(c).startswith("Lantern Harbor · Wren")
    assert subtitle({"world": "W", "place": "Pier", "date": "Spring"}) == "W — Pier · Spring"


# ---- S-4: #/campaigns/start/<scenario>/<persona> and #/presets/<id> ----
def test_the_start_route_fills_the_wizard_from_the_overview(cur, narrative_engine):  # noqa: F811
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "appcode"))
    from ui.campaign_row import start_choice

    world, persona, sc, _mara, _tom = _world(cur)
    o = run(Campaigns(_user=cur.claims).overview())
    assert start_choice(f"start/{sc.id}/{persona.id}", o) == (world.id, sc.id, persona.id)
    assert start_choice(f"start/{sc.id}/gone", o) == (world.id, sc.id, "")       # the player chooses
    assert start_choice(f"start/nope/{persona.id}", o) == ("", "", persona.id)
    assert start_choice("start", o) == ("", "", "")
    assert start_choice("", o) is None and start_choice("other", o) is None
    assert start_choice(f"start/{sc.id}/{persona.id}", {**o, "worlds": []}) is None



def test_a_campaign_without_a_copy_whose_scenario_cant_be_read_says_so(cur, narrative_engine, monkeypatch):  # noqa: F811
    from services import catalog
    from services.ne_client import ServiceDown

    b, cid, _sc, _mara = started(cur)
    narrative_engine.campaigns.store(cur.project)[cid]["kept"] = None

    async def gone(*_a, **_k):
        return None

    async def down(*_a, **_k):
        raise ServiceDown("narrative_engine is not answering")

    monkeypatch.setattr(catalog, "raw", gone)
    r = run(b.scenario(cid))
    assert r == {"ok": False, "error": "Could not read the scenario."}
    monkeypatch.setattr(catalog, "raw", down)
    r = run(b.scenario(cid))
    assert r["ok"] is False and r.get("error")


def test_the_players_view_hides_the_storyline_and_a_persons_note(cur, narrative_engine):  # noqa: F811
    # narrative_engine #145: who else belongs to the story, and a person's note, are the author's.
    world, persona, sc, mara, tom = _world(cur)
    stored = narrative_engine.store("scenarios", cur.project)[sc.id]
    stored["members"] = [mara.id, tom.id]
    stored["people"] = [{"name": "Ada", "relation": "the ferryman's wife", "about": "She sank the Grey Gull."}]
    b = Campaigns(_user=cur.claims)
    cid = run(b.create(world.id, persona.id, sc.id, ""))["id"]
    for kept in (True, False):
        if not kept:
            narrative_engine.campaigns.store(cur.project)[cid]["kept"] = None
        r = run(b.scenario(cid))
        assert r["scenario"]["storyline"] == [], kept
        assert r["scenario"]["people"] == [{"name": "Ada", "relation": "the ferryman's wife"}], kept
        assert "Old Tom" not in str(r) and "Grey Gull" not in str(r), kept
        full = run(b.scenario(cid, True))
        assert full["scenario"]["storyline"] == ["Old Tom"], kept
