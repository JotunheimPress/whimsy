"""narrative_engine's import and export routes for tests (WHIMSY_SERVICES_PLAN.md S-8), part of FakeNE.

What each answers is narrative_engine's shape, not its whole behaviour: the real parsing and checking of every
file is narrative_engine's own (its campaign/tests), and S-8's live check runs it. Here a project file is a
zip of `<kind>/<id>.json`, a pack a zip with `manifest.json`, and a World Info file carries its world whole.
"""
from __future__ import annotations

import io
import json
import re
import uuid
import zipfile

KINDS = ("templates", "players", "worlds", "scenarios")
TAG = "adventure_pack"                  # narrative_engine's mark on what an import brought in
P = r"/api/v1/projects/([^/]+)"


def problem(status: int, detail: str):
    import httpx

    return httpx.Response(status, json={"type": "urn:narrative-engine:problem:refused", "title": "Not allowed",
                                        "detail": detail}, headers={"content-type": "application/problem+json"})


def zipped(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, body in files.items():
            zf.writestr(name, body if isinstance(body, (bytes, str)) else json.dumps(body))
    return buf.getvalue()


def unzipped(data: bytes):
    """{name: parsed JSON}, or None when it isn't a zip."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            return {n: json.loads(zf.read(n)) for n in zf.namelist() if n.endswith(".json")}
    except (zipfile.BadZipFile, ValueError):
        return None


def adventure_pack(name: str = "Tides", world: str = "Harbor", characters=("Mara", "Tom"), persona: str = "") -> bytes:
    files = {"manifest.json": {"format": "whimsy_adventure", "version": 1, "mode": "fresh", "name": name},
             "world.json": {"id": "w", "name": world, "lore": [{"id": "l1"}]},
             "scenario.json": {"id": "s", "name": name, "world_id": "w"}}
    for n, c in enumerate(characters, 1):
        files[f"characters/{n:03d}.json"] = {"id": f"c{n}", "name": c}
    if persona:
        files["persona.json"] = {"id": "p", "name": persona}
    return zipped(files)


def seed_pack(world: str = "Lantern Harbor") -> bytes:
    return zipped({"world.json": {"id": "lantern", "name": world}, "characters/mara.json": {"id": "mara"}})


class Files:
    def __init__(self, ne) -> None:
        self.ne = ne
        self.seen_packs: set = set()
        self.keep: dict = {}            # id -> reason: what a test says an import's delete keeps (NE's rules)
        self.fail: set = set()          # ids whose delete fails once

    def _tagged(self, project: str, import_id: str) -> dict:
        return {kind: [x for x in self.ne.store(kind, project).values()
                       if ((x.get("extra") or {}).get(TAG) or {}).get("import_id") == import_id]
                for kind in ("worlds", "scenarios", "players", "templates")}

    def packs(self, project: str) -> dict:
        """narrative_engine's GET …/packs."""
        worlds, players = self.ne.store("worlds", project), self.ne.store("players", project)
        made = [{"scenario_id": s["id"], "scenario": s["name"], "world_id": s.get("world_id") or "",
                 "world": (worlds.get(s.get("world_id") or "") or {}).get("name") or "",
                 "persona_name": (players.get(s.get("player_id") or "") or {}).get("name", "") if s["pack"]["persona"] else "",
                 "pack": s["pack"]} for s in self.ne.store("scenarios", project).values() if s.get("pack")]
        imported = []
        for w in worlds.values():
            t = (w.get("extra") or {}).get(TAG)
            if not t:
                continue
            got = self._tagged(project, t["import_id"])
            sc, pc = (got["scenarios"] or [None])[0], (got["players"] or [None])[0]
            imported.append({"import_id": t["import_id"], "pack_id": t.get("pack_id") or "", "name": t.get("name") or w["name"],
                             "about": t.get("about") or "", "imported_at": t.get("imported_at") or "", "world_id": w["id"],
                             "world": w["name"], "scenario_id": sc["id"] if sc else "", "scenario": sc["name"] if sc else "",
                             "player_id": pc["id"] if pc else "",
                             "counts": {"characters": len(got["templates"]), "persona": int(pc is not None)}})
        return {"made": sorted(made, key=lambda r: r["pack"]["name"].lower()),
                "imported": sorted(imported, key=lambda r: r["imported_at"], reverse=True)}

    def delete_import(self, project: str, import_id: str, dry_run: bool):
        """narrative_engine's DELETE …/imports/adventure/{id}: everything tagged and the campaigns from its scenario,
        except `self.keep`."""
        import httpx

        got = self._tagged(project, import_id)
        if not any(got.values()):
            return problem(404, "that import no longer exists")
        scen = {s["id"] for s in got["scenarios"]}
        camps = [c for c in self.ne.campaigns.store(project).values() if c.get("scenario_id") in scen]
        keep = [{"kind": k, "id": x["id"], "name": x["name"], "reason": self.keep[x["id"]]}
                for k, kind in (("character", "templates"), ("persona", "players"), ("world", "worlds"))
                for x in got[kind] if x["id"] in self.keep]
        gone = {k: [x for x in v if x["id"] not in self.keep] for k, v in got.items()}
        named = lambda xs: [{"id": x["id"], "name": x["name"]} for x in xs]   # noqa: E731
        failed = []
        if not dry_run:
            for c in camps:
                self.ne.campaigns.store(project).pop(c["id"], None)
            for kind, label in (("scenarios", "scenario"), ("players", "persona"), ("templates", "character"),
                                ("worlds", "world")):
                for x in gone[kind]:
                    if x["id"] in self.fail:
                        self.fail.discard(x["id"])
                        failed.append({"kind": label, "id": x["id"], "error": "database went away"})
                    else:
                        self.ne.store(kind, project).pop(x["id"], None)
            for kind in ("templates", "players", "worlds"):          # what is kept is no longer the pack's
                for x in got[kind]:
                    if x["id"] in self.keep:
                        x["extra"] = {k: v for k, v in (x.get("extra") or {}).items() if k != TAG}
        return httpx.Response(200, json={
            "delete": {"campaigns": named(camps), "world": (named(gone["worlds"]) or [None])[0],
                       "scenarios": named(gone["scenarios"]), "characters": named(gone["templates"]),
                       "personas": named(gone["players"])},
            "keep": keep, "done": not dry_run and not failed, "failed": failed})

    def _pack_items(self, project: str, files: dict, world: dict | None = None) -> None:
        """A seed pack's cast, personas and campaigns, each found again by its seed id; what is there is left alone."""
        store = lambda kind: self.ne.store(kind, project)                       # noqa: E731
        world = world or next((w for w in store("worlds").values() if w.get("seed_id") == files["world.json"]["id"]), None)
        if world is None:
            return
        ids: dict = {}
        for folder, kind in (("characters", "templates"), ("personas", "players"), ("scenarios", "scenarios")):
            for path, d in files.items():
                if not path.startswith(folder + "/") or not d.get("name"):
                    continue
                old = next((x for x in store(kind).values() if x.get("seed_id") == d["id"]), None)
                new = {"id": uuid.uuid4().hex, "project_id": project, "seed_id": d["id"], "name": d["name"]}
                if kind == "players":
                    new["image"] = None                  # narrative_engine always sends it
                if kind == "scenarios":
                    new.update(world_id=world["id"], player_id=ids.get(d.get("player_id"), ""),
                               cast=[ids[c] for c in d.get("cast") or [] if c in ids])
                item = old or new
                ids[d["id"]] = item["id"]
                store(kind)[item["id"]] = item
        world.setdefault("cast", [ids[c] for c in files["world.json"].get("cast") or [] if c in ids])

    def handle(self, req):
        import httpx

        path, q = req.url.path, req.url.params
        m = re.fullmatch(P + r"/worlds/([^/]+)/world-info", path)
        if m and req.method == "GET":
            w = self.ne.store("worlds", m.group(1)).get(m.group(2))
            if w is None:
                return problem(404, "world not found")
            return httpx.Response(200, json={"name": w["name"], "entries": {"0": {"content": "x"}},
                                             "extensions": {"narrative_engine_world": w}})
        m = re.fullmatch(P + r"/imports/world-info", path)
        if m:
            body = json.loads(req.content)
            whole = (body.get("extensions") or {}).get("narrative_engine_world")
            if not whole and not body.get("entries"):
                return problem(400, "not a World Info file")
            w = {**(whole or {"lore": [{} for _ in body["entries"]]}), "id": uuid.uuid4().hex,
                 "project_id": m.group(1), "name": q.get("name") or (whole or body).get("name") or "World"}
            self.ne.store("worlds", m.group(1))[w["id"]] = w
            return httpx.Response(201, json={"world": w, "warnings": ["Cass in an access list isn't a character here"]})
        m = re.fullmatch(P + r"/imports/whimsy-cast", path)
        if m:
            body = json.loads(req.content)
            if body.get("spec") != "whimsy_cast":
                return problem(400, "not a whimsy_cast file")
            return httpx.Response(201, json={"campaign_id": "imported-campaign", "created": ["player Wren"],
                                             "used": [], "warnings": ["the file is the player's view"]})
        m = re.fullmatch(P + r"/imports/seed-pack", path)
        if m:
            files = unzipped(req.content)
            if not files or "world.json" not in files:
                return problem(400, "no world.json in the zip")
            project, name = m.group(1), files["world.json"]["name"]
            if q.get("dry_run") == "true":            # as narrative_engine's: what it would do, writing nothing
                wj = files["world.json"]
                cast = set(wj.get("cast") or [])
                warn = [f"lore {e['id']}: access names {a}, who isn't in the pack"
                        for e in wj.get("lore") or [] for a in e.get("access") or [] if a not in cast]
                return httpx.Response(200, json={"world": name, "created": [f"world {name}"], "updated": [], "kept": [],
                                                 "warnings": warn, "skipped": [], "world_id": wj["id"],
                                                 "dry_run": True})
            self._pack_items(project, files)
            kept = [w for w in self.ne.store("worlds", project).values() if w.get("seed_id") == files["world.json"]["id"]]
            if kept:
                return httpx.Response(200, json={"world": name, "created": [], "updated": [], "kept": [f"world {name}"],
                                                 "warnings": [], "skipped": [], "world_id": kept[0]["id"]})
            w = {"id": uuid.uuid4().hex, "project_id": project, "name": name, "seed_id": files["world.json"]["id"]}
            self.ne.store("worlds", project)[w["id"]] = w
            self._pack_items(project, files, w)
            return httpx.Response(200, json={"world": name, "created": [f"world {name}", "template Mara"], "updated": [],
                                             "kept": [], "warnings": ["scenario arrival: names nobody"],
                                             "skipped": [], "world_id": w["id"]})
        m = re.fullmatch(P + r"/imports/adventure", path)
        if m:
            files = unzipped(req.content)
            man = (files or {}).get("manifest.json") or {}
            if man.get("format") != "whimsy_adventure":
                return problem(400, "not an adventure pack")
            if man.get("mode") != "fresh":
                return problem(400, "this engine takes fresh-start packs only")
            chars = [v["name"] for k, v in sorted(files.items()) if k.startswith("characters/")]
            persona = (files.get("persona.json") or {}).get("name") or ""
            seen = man["name"] in self.seen_packs
            if q.get("dry_run") == "true":
                return httpx.Response(201, json={"mode": "fresh", "name": man["name"], "world": files["world.json"]["name"],
                                                 "scenario": files["scenario.json"]["name"], "persona": persona,
                                                 "characters": chars, "lore": 1, "seen_before": seen})
            self.seen_packs.add(man["name"])
            project, import_id = m.group(1), uuid.uuid4().hex
            tag = {"pack_id": man.get("pack_id") or "", "import_id": import_id}       # every item names its import
            w = {"id": uuid.uuid4().hex, "project_id": project, "name": files["world.json"]["name"], "lore": [],
                 "created_at": "2026-12-13T00:00:00+00:00",
                 "extra": {TAG: {**tag, "name": man["name"], "about": man.get("about") or "",
                                 "imported_at": f"2026-12-13T00:{len(self.ne.store('worlds', project)):02d}:00+00:00"}}}
            s = {"id": uuid.uuid4().hex, "project_id": project, "name": files["scenario.json"]["name"],
                 "world_id": w["id"], "extra": {TAG: dict(tag)}}
            self.ne.store("worlds", project)[w["id"]] = w
            self.ne.store("scenarios", project)[s["id"]] = s
            pc = None
            if persona:                         # as narrative_engine's: the scenario names the persona it brought
                pc = {"id": uuid.uuid4().hex, "project_id": project, "name": persona, "image": None,
                      "extra": {TAG: dict(tag)}}
                self.ne.store("players", project)[pc["id"]] = pc
                s["player_id"] = pc["id"]
            return httpx.Response(201, json={"mode": "fresh", "name": man["name"], "import_id": import_id,
                                             "world": w["name"], "world_id": w["id"],
                                             "scenario_id": s["id"], "player_id": pc["id"] if pc else "", "template_ids": [],
                                             "counts": {"characters": len(chars)}, "seen_before": seen})
        m = re.fullmatch(P + r"/scenarios/([^/]+)/adventure", path)
        if m:
            project, sc = m.group(1), self.ne.store("scenarios", m.group(1)).get(m.group(2))
            if sc is None:
                return problem(404, "scenario not found")
            pc = self.ne.store("players", project).get(sc.get("player_id") or "")
            offer = sc.get("pack") or {}
            player = q.get("player") == "true" if "player" in q else bool(offer.get("persona"))   # as its pack says
            secrets = (q.get("player_secrets") != "false" if "player_secrets" in q or not offer
                       else bool(offer.get("persona_secrets")))
            if player and pc is None:
                return problem(400, "this scenario has no player character to include")
            man = {"format": "whimsy_adventure", "version": 1, "mode": "fresh",
                   "name": offer.get("name") or sc["name"], "pack_id": offer.get("pack_id") or uuid.uuid4().hex}
            if offer.get("about"):
                man["about"] = offer["about"]
            files = {"manifest.json": man,
                     "world.json": {"id": "w", "name": "Harbor"}, "scenario.json": {"id": "s", "name": sc["name"]}}
            if player:
                files["persona.json"] = {**pc, "secrets": pc.get("secrets") if secrets else []}
            return httpx.Response(200, content=zipped(files), headers={"content-type": "application/zip"})
        m = re.fullmatch(P + r"/scenarios/([^/]+)/pack", path)
        if m:
            sc = self.ne.store("scenarios", m.group(1)).get(m.group(2))
            if sc is None:
                return problem(404, "scenario not found")
            if req.method == "DELETE":
                had = bool(sc.get("pack"))
                sc["pack"] = None
                return httpx.Response(200, json={"ok": had})
            body = json.loads(req.content)
            if not sc.get("world_id"):
                return problem(400, "a scenario needs a world to be an adventure pack")
            if not str(body.get("name") or "").strip():
                return problem(400, "give the pack a name")
            if body.get("persona") and sc.get("player_id") not in self.ne.store("players", m.group(1)):
                return problem(400, "this scenario has no persona to include")
            old = sc.get("pack") or {}
            sc["pack"] = {"pack_id": old.get("pack_id") or uuid.uuid4().hex, "name": body["name"].strip(),
                          "about": str(body.get("about") or "").strip(), "persona": bool(body.get("persona")),
                          "persona_secrets": bool(body.get("persona") and body.get("persona_secrets")),
                          "created_at": old.get("created_at") or "2026-12-13", "updated_at": "2026-12-13"}
            return httpx.Response(200, json=sc["pack"])
        m = re.fullmatch(P + r"/packs", path)
        if m:
            return httpx.Response(200, json=self.packs(m.group(1)))
        m = re.fullmatch(P + r"/imports/adventure/([^/]+)", path)
        if m and req.method == "DELETE":
            return self.delete_import(m.group(1), m.group(2), q.get("dry_run") == "true")
        m = re.fullmatch(P + r"/export", path)
        if m:
            project = m.group(1)
            files = {"manifest.json": {"format": "narrative_engine_project", "version": 2}}
            for kind in KINDS:
                for i, item in self.ne.store(kind, project).items():
                    files[f"{kind}/{i}.json"] = item
            return httpx.Response(200, content=zipped(files), headers={"content-type": "application/zip"})
        m = re.fullmatch(P + r"/imports/project", path)
        if m:
            files = unzipped(req.content)
            if not files or (files.get("manifest.json") or {}).get("format") != "narrative_engine_project":
                return problem(400, "not a project file")
            project = m.group(1)
            added = {k: 0 for k in (*KINDS, "chat_settings", "pairings")}
            skipped, listed = dict(added), []
            for name, item in files.items():
                kind = name.split("/", 1)[0]
                if kind not in KINDS:
                    continue
                store = self.ne.store(kind, project)
                if item["id"] in store:
                    skipped[kind] += 1
                    listed.append({"kind": kind, "id": item["id"], "name": item.get("name") or ""})
                else:
                    added[kind] += 1
                    if q.get("dry_run") != "true":
                        store[item["id"]] = {**item, "project_id": project}
            return httpx.Response(201, json={"added": added, "skipped": skipped, "skipped_items": listed,
                                             "left_out": {"campaigns": 0}, "dry_run": q.get("dry_run") == "true"})
        return None
