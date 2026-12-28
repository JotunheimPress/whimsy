"""Imports and exports through narrative_engine (WHIMSY_SERVICES_PLAN.md S-8): the library file (its project
file), adventure packs, seed packs, World Info and campaign files, over whimsy_web/media.py and the BFFs, against
the fake in tests/ne_files.py. What each file holds and how it is checked is narrative_engine's (its own tests);
these check what Whimsy sends, what it tells the player, and that an upload never outlives its import.

    .venv/bin/python -m pytest -q tests/test_files_ne.py
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import zipfile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient


from appcode.bff.campaigns import Campaigns
from tests.ne_files import adventure_pack, seed_pack
from whimsy_web import media

CSRF = {"x-csrf-token": "tok"}


def run(coro):
    return asyncio.run(coro)


def client(ctx) -> TestClient:
    app = FastAPI()
    app.include_router(media.router)

    class Session:
        def __init__(self, inner):
            self.inner = inner

        async def __call__(self, scope, receive, send):
            scope["session"] = {"user": ctx.claims if ctx else None, "csrf_token": "tok"}
            await self.inner(scope, receive, send)

    return TestClient(Session(app))


@pytest.fixture()
def other(jp_auth):
    from tests.fake_auth import signed_in
    return signed_in(jp_auth, f"o{os.urandom(4).hex()}")


def upload(c, kind: str, data: bytes) -> str:
    up = c.post(f"/pmedia/{kind}/import/start", headers=CSRF).json()["upload"]
    r = c.post(f"/pmedia/{kind}/import/{up}/part?offset=0", content=data, headers=CSRF)
    assert r.status_code == 200, r.text
    return up


def uploads(ctx) -> list:
    return list(media._library(ctx).glob(".upload-*"))


def put(ne, kind: str, project: str, **item) -> dict:
    item = {"id": item.get("id") or os.urandom(6).hex(), "project_id": project, **item}
    ne.store(kind, project)[item["id"]] = item
    return item


# ---- the library file ------------------------------------------------------------------
def test_the_library_moves_to_another_account_as_narrative_engines_project_file(cur, other, narrative_engine):  # noqa: F811
    put(narrative_engine, "templates", cur.project, name="Mara")
    put(narrative_engine, "worlds", cur.project, name="Harbor")
    out = client(cur).get("/pmedia/library/export")
    assert out.status_code == 200 and narrative_engine.calls("GET", f"/projects/{cur.project}/export")
    assert 'filename="whimsy-library-' in out.headers["content-disposition"]
    assert out.headers["cache-control"] == "no-store" and cur.user.username not in out.headers["content-disposition"]
    c = client(other)
    up = upload(c, "library", out.content)
    r = c.post(f"/pmedia/library/import/{up}/finish", headers=CSRF).json()
    assert r["summary"] == "Added 1 character, 1 world." and not uploads(other)
    assert [t["name"] for t in narrative_engine.store("templates", other.project).values()] == ["Mara"]
    again = c.post(f"/pmedia/library/import/{upload(c, 'library', out.content)}/finish", headers=CSRF).json()
    assert again["summary"] == "Nothing new to add."
    assert {x["name"] for x in again["report"]["skipped_items"]} == {"Mara", "Harbor"}


def test_what_a_library_import_did_is_said_in_words():
    say = media.library_summary
    assert say({"added": {"templates": 2, "players": 1, "worlds": 0, "scenarios": 1, "chat_settings": 1,
                          "pairings": 3}, "left_out": {"campaigns": 0}}) == (
        "Added 2 characters, 1 persona, 1 scenario, 1 settings, 3 starting relationships.")
    assert say({"added": {}, "left_out": {"campaigns": 2}}) == (
        "Nothing new to add. 2 playthroughs in the file were left out.")
    assert say({"added": {"worlds": 1}, "left_out": {"campaigns": 1}}) == (
        "Added 1 world. 1 playthrough in the file was left out.")


def test_a_file_narrative_engine_refuses_says_why_and_leaves_no_upload(cur, narrative_engine):  # noqa: F811
    c = client(cur)
    r = c.post(f"/pmedia/library/import/{upload(c, 'library', b'not a zip')}/finish", headers=CSRF)
    assert r.status_code == 400 and r.json()["detail"] == "Can't import it: not a project file" and not uploads(cur)
    narrative_engine.down = True
    r = c.post(f"/pmedia/library/import/{upload(c, 'library', b'x')}/finish", headers=CSRF)
    assert r.status_code == 503 and not uploads(cur)
    assert c.get("/pmedia/library/export").status_code == 503


def test_an_upload_stops_at_its_kinds_limit(cur, monkeypatch):  # noqa: F811
    # narrative_engine's own limits for packs; a project file is held in memory here, so well under its 1 GiB.
    assert media.UPLOAD_MAX == {"library": 512 * 1024 ** 2, "adventure": 64 * 1024 ** 2, "seedpack": 64 * 1024 ** 2}
    monkeypatch.setitem(media.UPLOAD_MAX, "adventure", 10)
    c = client(cur)
    up = c.post("/pmedia/adventure/import/start", headers=CSRF).json()["upload"]
    assert c.post(f"/pmedia/adventure/import/{up}/part?offset=0", content=b"x" * 11, headers=CSRF).status_code == 413
    assert not uploads(cur)
    up = upload(c, "library", b"x" * 11)                # the library's own limit is another
    assert c.post(f"/pmedia/library/import/{up}/part?offset=0", content=b"y", headers=CSRF).status_code == 409


def test_uploads_need_the_token_the_account_and_their_own_upload(cur, other):  # noqa: F811
    c = client(cur)
    for kind in ("library", "adventure", "seedpack"):
        assert c.post(f"/pmedia/{kind}/import/start").status_code == 403
        assert client(None).post(f"/pmedia/{kind}/import/start", headers=CSRF).status_code == 401
        up = upload(c, kind, b"x")
        assert c.post(f"/pmedia/{kind}/import/{up}/finish").status_code == 403
        assert client(other).post(f"/pmedia/{kind}/import/{up}/finish", headers=CSRF).status_code == 404
        assert uploads(cur)
        c.post(f"/pmedia/{kind}/import/{up}/finish", headers=CSRF)
        assert not uploads(cur)
    assert c.get("/pmedia/library/export").status_code == 200
    assert client(None).get("/pmedia/library/export").status_code == 401


# ---- adventure packs (D-11) ------------------------------------------------------------
@pytest.fixture()
def tides(cur, narrative_engine):  # noqa: F811
    """A world, a scenario naming Wren (two secrets), and a campaign started from it."""
    w = put(narrative_engine, "worlds", cur.project, name="Harbor")
    p = put(narrative_engine, "players", cur.project, name="Wren", secrets=[{"id": "a"}, {"id": "b"}])
    s = put(narrative_engine, "scenarios", cur.project, name="Tides", world_id=w["id"], player_id=p["id"])

    def campaign(req):
        import httpx
        if req.method == "GET" and req.url.path.endswith("/campaigns/c1"):
            return httpx.Response(200, json={"campaign": {"id": "c1", "name": "Our tides", "scenario_id": s["id"]}})
    narrative_engine.answer = campaign
    return s


def test_a_scenario_goes_out_as_its_pack_says(cur, tides, narrative_engine):  # noqa: F811
    from appcode.bff.packs import Packs
    c = client(cur)
    assert run(Packs(_user=cur.claims).save(tides["id"], "Tides of Harbor", "Fog.", True, False))["ok"]
    r = c.post("/pmedia/adventure/export", json={"scenario_id": tides["id"], "persona": False}, headers=CSRF)
    assert r.status_code == 200 and 'filename="Tides-of-Harbor.whimsy-adventure.zip"' in r.headers["content-disposition"]
    sent = narrative_engine.calls("GET", f"/scenarios/{tides['id']}/adventure")[-1].url.params
    assert "player" not in sent and "player_secrets" not in sent          # narrative_engine reads the pack
    files = zipfile.ZipFile(io.BytesIO(r.content))
    assert json.loads(files.read("persona.json"))["secrets"] == []
    assert json.loads(files.read("manifest.json"))["about"] == "Fog."
    assert c.post("/pmedia/adventure/export", json={"scenario_id": "gone"}, headers=CSRF).status_code == 404
    tides["player_id"] = ""
    r = c.post("/pmedia/adventure/export", json={"scenario_id": tides["id"]}, headers=CSRF)
    assert r.status_code == 400 and "no player character" in r.json()["detail"]


@pytest.mark.parametrize("body", [b"[]", b"{", b'{"scenario_id": "../x"}', b'{"scenario_id": ""}'])
def test_a_bad_export_request_is_refused(cur, body):  # noqa: F811
    r = client(cur).post("/pmedia/adventure/export", content=body, headers=CSRF)
    assert r.status_code in (400, 404), r.text
    assert client(cur).post("/pmedia/adventure/export", json={"scenario_id": "s"}).status_code == 403


def test_a_pack_is_shown_before_it_is_added_and_its_upload_goes(cur, narrative_engine):  # noqa: F811
    c = client(cur)
    up = upload(c, "adventure", adventure_pack(persona="Wren"))
    seen = c.post(f"/pmedia/adventure/import/{up}/check", headers=CSRF).json()["pack"]
    assert narrative_engine.calls("POST", "/imports/adventure")[-1].url.params["dry_run"] == "true"
    assert (seen["name"], seen["characters"], seen["persona"], seen["seen_before"]) == ("Tides", ["Mara", "Tom"], "Wren", False)
    assert uploads(cur) and not narrative_engine.store("worlds", cur.project)        # nothing added yet
    rep = c.post(f"/pmedia/adventure/import/{up}/finish", headers=CSRF).json()["report"]
    assert "dry_run" not in narrative_engine.calls("POST", "/imports/adventure")[-1].url.params
    assert rep["world_id"] in narrative_engine.store("worlds", cur.project) and not uploads(cur)
    up = upload(c, "adventure", adventure_pack())
    assert c.post(f"/pmedia/adventure/import/{up}/check", headers=CSRF).json()["pack"]["seen_before"]
    assert c.post(f"/pmedia/adventure/import/{up}/discard", headers=CSRF).json()["ok"] and not uploads(cur)


def test_a_pack_narrative_engine_refuses_says_why(cur, narrative_engine):  # noqa: F811
    import json as j

    from tests.ne_files import zipped
    c = client(cur)
    old = zipped({"manifest.json": j.dumps({"format": "whimsy_adventure", "mode": "continue", "name": "Old"})})
    r = c.post(f"/pmedia/adventure/import/{upload(c, 'adventure', old)}/check", headers=CSRF)
    assert r.status_code == 400 and r.json()["detail"] == "Can't import it: this engine takes fresh-start packs only"
    assert not uploads(cur)


# ---- seed packs ------------------------------------------------------------------------
def test_a_seed_pack_is_imported_once_and_kept_after(cur, narrative_engine):  # noqa: F811
    c = client(cur)
    rep = c.post(f"/pmedia/seedpack/import/{upload(c, 'seedpack', seed_pack())}/finish", headers=CSRF).json()["report"]
    assert rep["created"] == ["world Lantern Harbor", "template Mara"] and not uploads(cur)
    assert "replace" not in narrative_engine.calls("POST", "/imports/seed-pack")[-1].url.params
    rep = c.post(f"/pmedia/seedpack/import/{upload(c, 'seedpack', seed_pack())}/finish", headers=CSRF).json()["report"]
    assert rep["kept"] == ["world Lantern Harbor"] and len(narrative_engine.store("worlds", cur.project)) == 1
    r = c.post(f"/pmedia/seedpack/import/{upload(c, 'seedpack', b'nope')}/finish", headers=CSRF)
    assert r.status_code == 400 and r.json()["detail"].startswith("Can't import it:")


# ---- World Info and campaign files -----------------------------------------------------
def test_a_world_goes_out_and_comes_in_as_world_info_through_narrative_engine(cur, narrative_engine):  # noqa: F811
    camps = Campaigns(_user=cur.claims)
    w = put(narrative_engine, "worlds", cur.project, name="Harbor", lore=[{"id": "l1"}, {"id": "l2"}])
    out = run(camps.export_world(w["id"]))
    assert out["ok"] and out["name"] == "Harbor" and narrative_engine.calls("GET", f"/worlds/{w['id']}/world-info")
    back = run(camps.import_world(json.dumps(out["file"]), "Harbor again"))
    assert back["ok"] and back["name"] == "Harbor again" and back["notes"] == 2 and back["warnings"]
    assert narrative_engine.calls("POST", "/imports/world-info")[-1].url.params["name"] == "Harbor again"
    run(camps.import_world(json.dumps(out["file"])))
    assert "name" not in narrative_engine.calls("POST", "/imports/world-info")[-1].url.params
    assert run(camps.import_world("{"))["error"] == "that file isn't JSON"
    assert run(camps.import_world("[1]"))["error"] == "that file isn't a world or a lorebook"
    assert run(camps.import_world("{}"))["error"] == "can't import that file: not a World Info file"
    assert run(camps.export_world("gone"))["gone"]
    narrative_engine.down = True
    r = run(camps.import_world("{}"))
    assert r["service_down"] and not r["error"].startswith("can't")


def test_a_campaign_file_comes_in_as_a_new_campaign(cur, narrative_engine):  # noqa: F811
    camps = Campaigns(_user=cur.claims)
    r = run(camps.import_campaign(json.dumps({"spec": "whimsy_cast", "spec_version": 1})))
    assert r == {"ok": True, "id": "imported-campaign", "warnings": ["the file is the player's view"]}
    assert run(camps.import_campaign("{"))["error"] == "that file isn't JSON"
    assert run(camps.import_campaign("{}"))["error"] == "can't import that file: not a whimsy_cast file"
    assert run(Campaigns(_user={}).import_campaign("{}"))["signed_out"]


def test_every_file_call_waits_for_a_whole_file():
    from services import ne_client

    assert {"import_world_info", "export_world_info", "import_whimsy_cast", "import_project", "export_project",
            "import_adventure", "export_adventure", "import_seed_pack"} <= ne_client.FILE_OPS
