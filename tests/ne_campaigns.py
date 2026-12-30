"""narrative_engine's campaign routes for tests (WHIMSY_SERVICES_PLAN.md S-6), behind FakeNE.

Small on purpose: it keeps campaigns per project in narrative_engine's shapes (`player_id`, `template_id`,
its scene-button targets), answers each route with what its `campaign/api.py` returns, and records nothing
of the engine's own rules (those are narrative_engine's tests). A turn streams `fake.turn_script` (SSE
events) and stores a player action and a narration; Write for me streams `fake.write_script`.
"""
from __future__ import annotations

import copy
import json
import re
import uuid
from datetime import datetime, timezone

import httpx

PATH = re.compile(r"/api/v1/projects/([^/]+)/campaigns(?:/([^/]+)(?:/(.+))?)?")
BUILT_IN = [{"label": "Time skip", "direction": "Time passes.", "target": "narrator", "fill": False}]


def problem(status: int, code: str, detail: str) -> httpx.Response:
    return httpx.Response(status, json={"type": f"urn:narrative-engine:problem:{code}", "title": code,
                                        "status": status, "detail": detail},
                          headers={"content-type": "application/problem+json"})


def refuse_world(fake, project: str, world_id: str, body: dict):
    """narrative_engine's layers.check on a world being saved: its refusal, or None."""
    worlds = fake.store("worlds", project)
    eras = [w["name"] for w in worlds.values() if w.get("builds_on") == world_id]
    played = [s["name"] for s in fake.store("scenarios", project).values() if s.get("world_id") == world_id]
    on = body.get("builds_on") or ""
    why = ""
    if body.get("starts") and body.get("ends") and body["ends"] < body["starts"]:
        why = "this world ends before it starts"
    elif body.get("kind") == "setting":
        if on:
            why = "a setting can't build on another one"
        elif world_id and played:
            why = f"a setting isn't played in, and this world has {len(played)} scenario(s) ({', '.join(played)})"
    elif world_id and eras:
        why = f"{len(eras)} world(s) build on this setting: it can't become a world ({', '.join(eras)})"
    elif on and on not in worlds:
        why = "the setting this world builds on isn't in this project"
    elif on and worlds[on].get("kind") != "setting":
        why = f"{worlds[on]['name']} is a world, not a setting: a world can only build on a setting"
    return problem(400, "refused", why) if why else None


def sse(events) -> httpx.Response:
    body = "".join(f"event: {e}\ndata: {json.dumps(d)}\n\n" for e, d in events)
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body.encode())


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def member(mid: str, name: str, role: str = "npc", tier: str = "side", template_id: str = "",
           player_id: str = "") -> dict:
    return {"id": mid, "display_name": name, "aliases": [], "tier": tier, "role": role, "status": "active",
            "presence": "present", "pinned": False, "profile": "", "notes": "", "template_id": template_id,
            "player_id": player_id, "held": False, "history": []}


class Campaigns:
    def __init__(self, fake) -> None:
        self.fake = fake
        self.by_project: dict = {}          # project -> id -> {"campaign", "state", "events", "checkpoints"}
        self.turn_script = None             # [(event, data)] for the next turns; None: a plain turn
        self.write_script = [("text", {"delta": "I wa"}), ("retry", {"echo": True}), ("text", {"delta": "I wait."}),
                             ("done", {"text": "I wait."})]
        self.facts: list = []               # the cast export's facts (the player's view)
        self.planned: list = []             # the circles, sent only with secrets
        self.old_engine = False             # True: …/scenario answers as a narrative_engine without it

    # ---- the store ----
    def store(self, project: str) -> dict:
        return self.by_project.setdefault(project, {})

    def start(self, project: str, world_id: str, player_id: str, scenario_id: str = "", name: str = "") -> dict:
        players, worlds = self.fake.store("players", project), self.fake.store("worlds", project)
        scenario = self.fake.store("scenarios", project).get(scenario_id) if scenario_id else None
        cid, now = uuid.uuid4().hex, _now()
        cast = {player_id: member(player_id, players[player_id].get("name", ""), "player", "core",
                                  player_id=player_id)}
        for tid in (scenario or {}).get("cast") or []:
            t = self.fake.store("templates", project).get(tid) or {}
            cast[f"m-{tid}"] = member(f"m-{tid}", t.get("name", tid), template_id=tid)
        camp = {"schema_version": 1, "id": cid, "project_id": project, "name": name or worlds[world_id]["name"],
                "world_id": world_id, "scenario_id": scenario_id, "player_id": player_id, "status": "active",
                "state_revision": 1, "branched_from": {}, "options": {"reply_length": "", "guard": True,
                                                                    **({} if self.old_engine else
                                                                       {"story": "off", "story_want": ""})},
                "created_at": now, "updated_at": now}
        state = {"schema_version": 2, "campaign_id": cid, "state_revision": 1, "date": "", "scene": 1,
                 "location": (scenario or {}).get("start_location", ""), "cast": cast, "edges": [], "knowledge": [],
                 "discovered_secret_ids": [], "suggestions": [], "merged": {}, "session_summary": "",
                 "summary_through": 0, "summary_history": []}
        kept = None if scenario is None else {      # campaign_created's copy (CAMPAIGN_SCENARIO_PLAN.md)
            "copy": copy.deepcopy(scenario),
            "names": {t: (self.fake.store("templates", project).get(t) or {}).get("name", t)
                      for t in scenario.get("members") or scenario.get("cast") or []}}
        self.store(project)[cid] = {"campaign": camp, "state": state, "events": [], "scenario": scenario, "kept": kept,
                                    "checkpoints": [{"revision": 1, "label": "Start", "at": now}]}
        return self.view(project, cid)

    def view(self, project: str, cid: str) -> dict:
        c = self.store(project)[cid]
        world = self.fake.store("worlds", project).get(c["campaign"]["world_id"]) or {}
        drift = next((e for e in reversed(c["events"]) if e["type"] == "state_update"), None)
        return {"campaign": c["campaign"], "world": {"id": world.get("id", ""), "name": world.get("name", "")},
                "state": c["state"], "events": [e for e in c["events"] if e["type"] != "state_update"],
                "beats": BUILT_IN + [dict(b, id=f"scen{i}") for i, b in
                                     enumerate((c.get("scenario") or {}).get("scene_beats") or [])],
                "drift": ({**drift["drift"], "turn": drift["turn"], "event_id": drift["id"]}
                          if drift and drift.get("drift") else None),
                "retake_id": next((e["id"] for e in reversed(c["events"]) if e["type"] == "narration"), "")}

    def bump(self, c: dict) -> int:
        c["state"]["state_revision"] += 1
        c["campaign"]["state_revision"] = c["state"]["state_revision"]
        c["campaign"]["updated_at"] = _now()
        return c["state"]["state_revision"]

    # ---- the routes ----
    def handle(self, req):
        m = PATH.fullmatch(req.url.path)
        if not m:
            return None
        project, cid, sub = m.group(1), m.group(2), m.group(3) or ""
        body = json.loads(req.content) if req.content else {}
        store = self.store(project)
        if cid is None:
            if req.method == "POST":
                if body.get("player_id") not in self.fake.store("players", project):
                    return problem(404, "not-found", "player character not found")
                if body.get("world_id") not in self.fake.store("worlds", project):
                    return problem(404, "not-found", "world not found")
                return httpx.Response(201, json=self.start(project, body["world_id"], body["player_id"],
                                                           body.get("scenario_id", ""), body.get("name", "")))
            items = sorted((c["campaign"] for c in store.values()), key=lambda c: c["id"])
            return httpx.Response(200, json={"items": items, "next_cursor": None})
        if sub in ("story", "timeline") and self.old_engine:    # before the route: FastAPI's own 404, whatever the campaign
            return httpx.Response(404, json={"detail": "Not Found"})
        if cid not in store:
            return problem(404, "not-found", "campaign not found")
        c = store[cid]
        if req.method == "DELETE" and not sub:
            del store[cid]
            return httpx.Response(200, json={"ok": True})
        if req.method == "GET" and not sub:
            return httpx.Response(200, json=self.view(project, cid))
        if sub == "turn":
            return self.turn(c, body)
        if sub == "write":
            return sse(self.write_script)
        if sub == "assist":
            return httpx.Response(200, json={"kind": body.get("kind"), "suggestions": ["I wait.", "I run."]})
        if sub == "preview":
            return httpx.Response(200, json={"messages": [{"role": "system", "content": "RULES"}],
                                             "layers": {"rules": 12}, "lore": [], "active": [], "budget": {"total": 8192}})
        if sub == "debug":
            return httpx.Response(200, json={
                "state": c["state"], "notes": {}, "scene_records": [],
                "summary": {"text": "So far.", "through": 4,
                            "history": [{"summary": "Before.", "through": 2, "source": "fold", "at": "t"}]},
                "last_turn": {"event_id": "e1", "text": "Rain.", "raw": "[Narrator] Rain.", "tidied": True,
                              "changes": {"accepted": ["Place: Pier"], "rejected": [{"why": "no"}],
                                          "proposal": {"place": "Pier"}, "proposal_raw": "{}"}},
                "prompt": None, "prompt_note": ""})
        if sub.startswith("cast/"):
            mid = sub[5:]
            if mid not in c["state"]["cast"]:
                return problem(404, "not-found", "that character isn't in this campaign")
            mm = c["state"]["cast"][mid]
            if body.get("action") == "tell":                    # service._tell, for a shared secret
                f = next((f for f in self.facts if f["id"] == body.get("fact_id")), None)
                if f is None:
                    return problem(404, "not-found", "no such fact in this world")
                if mid in f["known_by"]:
                    return problem(400, "refused", f"{mm['display_name']} already knows it")
                f["known_by"].append(mid)
                return httpx.Response(200, json={"member": mm, "revision": self.bump(c), "template_id": ""})
            if body.get("template_id"):
                mm["template_id"] = body["template_id"]
            elif body.get("create_template"):                   # a template made from what the campaign knows
                t = {"id": uuid.uuid4().hex, "name": mm["display_name"], "project_id": req.url.path.split("/")[4]}
                self.fake.store("templates", t["project_id"])[t["id"]] = t
                mm["template_id"] = t["id"]
            if body.get("action") == "promote" and body.get("tier"):
                mm["tier"] = body["tier"]
            return httpx.Response(200, json={"member": mm, "revision": self.bump(c),
                                             "template_id": mm["template_id"]})
        if sub == "scene":
            c["state"]["scene"] += 1
            if body.get("location"):
                c["state"]["location"] = body["location"]
            if body.get("on"):
                c["state"]["on"] = body["on"]
            c["events"].append({"id": uuid.uuid4().hex, "type": "scene_changed", "text": "", "segments": []})
            return httpx.Response(200, json={"scene": c["state"]["scene"], "present": body.get("present") or [],
                                             "disposable": [], "revision": self.bump(c)})
        if sub.startswith("drift/"):
            standing = self.view(project, cid)["drift"]
            if not standing or standing["event_id"] != sub[6:]:
                return problem(400, "refused", "that warning isn't standing: nothing to settle")
            c["events"].append({"id": uuid.uuid4().hex, "type": "drift_settled", "text": "", "segments": []})
            return httpx.Response(200, json={"location": standing.get("place", ""), "date": standing.get("time", ""),
                                             "scene": c["state"]["scene"], "revision": self.bump(c)})
        if sub == "options":
            c["campaign"]["options"].update({k: v for k, v in body.items() if v is not None
                                             and k in c["campaign"]["options"]})   # one it doesn't know is ignored
            return httpx.Response(200, json=c["campaign"]["options"])
        if sub == "checkpoints":
            if req.method == "POST":
                c["checkpoints"].insert(0, {"revision": c["state"]["state_revision"], "label": body.get("label", ""),
                                            "at": _now()})
                return httpx.Response(201, json={"revision": c["state"]["state_revision"]})
            return httpx.Response(200, json={"items": c["checkpoints"]})
        if sub == "rollback":
            return httpx.Response(200, json={"revision": body["revision"], **self.view(project, cid)})
        if sub == "branch":
            v = self.start(project, c["campaign"]["world_id"], c["campaign"]["player_id"],
                           c["campaign"]["scenario_id"], body.get("name", ""))
            store[v["campaign"]["id"]]["campaign"]["branched_from"] = {"campaign_id": cid, "revision": body["revision"]}
            return httpx.Response(201, json=self.view(project, v["campaign"]["id"]))
        if sub == "scenario":
            if self.old_engine:                   # a narrative_engine from before the route: FastAPI's own 404
                return httpx.Response(404, json={"detail": "Not Found"})
            return httpx.Response(200, json=self.scenario_view(project, c, req.url.params.get("secrets") == "true"))
        if sub == "move":
            if body.get("revision") not in (None, c["state"]["state_revision"]):
                return problem(409, "revision-clash", "the campaign has moved on")
            world = self.fake.store("worlds", project).get(body["world_id"])
            if world is None:
                return problem(404, "not-found", "world not found")
            held = {e["name"] for e in world.get("lore") or []}
            old = self.fake.store("worlds", project)[c["campaign"]["world_id"]]
            lore = [e["name"] for e in old.get("lore") or [] if e["name"] not in held]
            cast = [m["display_name"] for m in c["state"]["cast"].values()
                    if m["template_id"] and m["template_id"] not in (world.get("cast") or [])]
            out = {"moved": False, "on": body.get("on") or world.get("starts", ""), "lore_missing": lore,
                   "cast_missing": cast, "revision": c["state"]["state_revision"]}
            if body.get("dry_run"):
                return httpx.Response(200, json=out)
            if lore and not body.get("force"):
                return problem(400, "refused", f"{len(lore)} thing(s) known in this campaign aren't there")
            c["campaign"].update(world_id=body["world_id"], scenario_id=body.get("scenario_id") or "")
            return httpx.Response(200, json={**out, "moved": True, "revision": self.bump(c)})
        if sub == "timeline":                     # what a test put there; secrets would bring the rest
            out = {"on": c["state"].get("on", ""), "events": [], "coming": [], **(c.get("timeline") or {})}
            if req.url.params.get("secrets") == "true":
                out["events"] = [*out["events"], {"id": "hidden", "name": "THE-SECRET"}]
            return httpx.Response(200, json=out)
        if sub.startswith("timeline/"):
            e = next((e for e in (c.get("timeline") or {}).get("events") or [] if e["id"] == sub[9:]), None)
            if e is None:
                return problem(404, "not-found", "no such event has happened yet")
            e.update(status=body["status"] or "happened", note=body["note"])
            return httpx.Response(200, json={"event": e, "revision": self.bump(c)})
        if sub == "story":
            told = c.get("story") or {"told": [], "complete": []}
            if req.url.params.get("secrets") == "true":
                told = {**told, "circles": self.planned}
            return httpx.Response(200, json={"mode": c["campaign"]["options"]["story"], **told})
        if sub == "export":
            secrets = req.url.params.get("secrets") == "true"
            return httpx.Response(200, json={"format": "whimsy_cast", "version": 1,
                                             "campaign": {"id": cid, "name": c["campaign"]["name"]},
                                             "facts": self.facts, "secrets": secrets})
        m2 = re.fullmatch(r"summaries/(\d+)/restore", sub)
        if m2:
            return httpx.Response(200, json={"revision": self.bump(c), "through": int(m2.group(1))})
        return None

    def scenario_view(self, project: str, c: dict, secrets: bool) -> dict:
        """narrative_engine's `service.scenario_view`, in its shape."""
        kept, sid = c.get("kept"), c["campaign"].get("scenario_id") or ""
        live = self.fake.store("scenarios", project).get(sid) if sid else None
        started = None
        if kept:
            sc = copy.deepcopy(kept["copy"])
            opening, lore = sc.get("opening") or [], sc.get("lore") or []
            names = kept["names"]
            if not secrets:                                  # narrative_engine #145: an allowlist
                sc = {k: sc[k] for k in ("schema_version", "id", "project_id", "world_id", "name", "description",
                                         "premise", "start_date", "start_location", "cast", "created_at",
                                         "updated_at") if k in sc}
                sc["opening"] = [{"kind": o.get("kind", "narrator"), "text": o.get("text", "")}
                                 for o in opening if o.get("kind") != "note_ai"]
                sc["lore"] = [{k: e[k] for k in ("id", "name", "content", "visibility") if k in e}
                              for e in lore if e.get("visibility", "public") == "public"]
                sc["people"] = [{"name": p.get("name", ""), "relation": p.get("relation", "")}
                                for p in kept["copy"].get("people") or []]
                sc["cast"] = list(sc.get("cast") or [])
                sc["members"] = list(sc["cast"])
                names = {k: v for k, v in names.items() if k in sc["cast"]}
            started = {**sc, "names": names, "setup_hidden": len(opening) - len(sc["opening"]),
                       "lore_hidden": len(lore) - len(sc["lore"])}
        content = lambda d: {k: v for k, v in d.items() if k not in ("id", "project_id", "created_at",  # noqa: E731
                                                                      "updated_at", "pack")}
        return {"started_from": started,
                "current": {"id": live["id"], "name": live.get("name", ""), "updated_at": live.get("updated_at", "")}
                           if live else None,
                "changed": bool(kept and live and content(kept["copy"]) != content(live)),
                "deleted": bool(sid and live is None), "secrets_included": secrets}

    def turn(self, c: dict, body: dict) -> httpx.Response:
        text = body.get("input") or ""
        if not text.strip() and not body.get("direction") and not body.get("mode") and not body.get("retake"):
            return problem(400, "refused", "say what you do, or leave a (( note ))")
        to = body.get("to") or ""
        if to and to != "all" and (c["state"]["cast"].get(to) or {}).get("presence") != "present":
            name = (c["state"]["cast"].get(to) or {}).get("display_name")
            return problem(400, "refused", f"{name} isn't in the scene" if name else "nobody in this campaign has that id")
        if self.turn_script is not None:
            return sse(self.turn_script)
        if text:
            c["events"].append({"id": uuid.uuid4().hex, "type": "player_action", "text": text, "segments": []})
        nid = uuid.uuid4().hex
        c["events"].append({"id": nid, "type": "narration", "text": "Rain falls.",
                            "segments": [{"speaker": "", "member_id": "", "text": "Rain falls."}]})
        rev = self.bump(c)
        cast = c["state"]["cast"]
        events = [("text", {"delta": "Rain "}), ("text", {"delta": "falls."}),
                  ("done", {"done": True, "pending": True, "voice": "", "text": "Rain falls.", "segments": [],
                            "tidied": False, "revision": rev, "present": list(cast), "changes": [], "cast": cast,
                            "note": "", "retake": bool(body.get("retake"))})]
        if body.get("changes_after"):
            events.append(("update", {"update": True, "changes": ["Time: dusk"], "revision": self.bump(c),
                                      "present": list(cast), "cast": cast}))
        return sse(events)
