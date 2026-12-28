"""Playing Lantern Harbor with one button (CLEAR_START_PLAN.md S-3): services/ready_made.py, Campaigns.play_ready_made."""
from __future__ import annotations

import asyncio
import io
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "appcode"))

from bff.campaigns import Campaigns  # noqa: E402
from bff.shell import Shell  # noqa: E402
from services import ready_made  # noqa: E402


def run(coro):
    return asyncio.run(coro)


def counts(ne, project: str) -> tuple:
    return tuple(len(ne.store(k, project)) for k in ("worlds", "templates", "players", "scenarios")) + (
        len(ne.campaigns.store(project)),)


def test_a_new_player_gets_all_of_it_and_a_second_press_adds_nothing(cur, narrative_engine):
    b = Campaigns(_user=cur.claims)
    r = run(b.play_ready_made())
    assert r["ok"], r
    assert counts(narrative_engine, cur.project) == (1, 3, 1, 1, 1)          # an era, 3 cast, Wren, Arrival, one story
    started = narrative_engine.campaigns.store(cur.project)[r["id"]]["campaign"]
    wren = next(iter(narrative_engine.store("players", cur.project).values()))
    assert (wren["name"], started["player_id"], started["name"]) == ("Wren Hale", wren["id"], "Arrival")
    assert run(b.play_ready_made()) == {"ok": True, "id": r["id"]}
    assert counts(narrative_engine, cur.project) == (1, 3, 1, 1, 1)
    s = run(Shell(_user=cur.claims).shell())
    assert s["persona"]["name"] == "Wren Hale" and s["campaigns"][0]["persona"] == "Wren Hale"
    assert len(s["worlds"]) == 1 and s["worlds"][0]["scenarios"][0]["name"] == "Arrival"


def test_when_its_story_was_deleted_it_starts_again_from_what_is_there(cur, narrative_engine):
    b = Campaigns(_user=cur.claims)
    first = run(b.play_ready_made())["id"]
    run(b.delete(first))
    again = run(b.play_ready_made())
    assert again["ok"] and again["id"] != first and counts(narrative_engine, cur.project) == (1, 3, 1, 1, 1)


def test_what_goes_wrong_is_said(cur, narrative_engine, monkeypatch, tmp_path):
    b = Campaigns(_user=cur.claims)
    narrative_engine.down = True
    r = run(b.play_ready_made())
    assert r["ok"] is False and r["error"]
    narrative_engine.down = False
    monkeypatch.setattr(ready_made, "pack_zip", lambda f=ready_made.pack_zip: f(tmp_path))
    assert run(b.play_ready_made()) == {"ok": False, "error": "The ready-made story isn't in this copy of Whimsy."}
    assert counts(narrative_engine, cur.project) == (0, 0, 0, 0, 0)


def test_the_pack_is_whole_and_the_image_has_it():
    names = set(zipfile.ZipFile(io.BytesIO(ready_made.pack_zip())).namelist())
    assert {"world.json", "scenarios/arrival.json", "personas/wren.json", "lore/harbor.json"} <= names
    assert len([n for n in names if n.startswith("characters/")]) == 3 and "README.md" not in names
    assert "COPY examples/worlds/lantern_harbor/ ./examples/worlds/lantern_harbor/" in (ROOT / "Containerfile").read_text()
