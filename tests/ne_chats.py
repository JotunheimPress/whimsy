"""narrative_engine's chat and pairing routes for tests (WHIMSY_SERVICES_PLAN.md S-7), behind FakeNE.

Small on purpose: it keeps chats and pairings per project in narrative_engine's shapes (`template_id`,
`player_id`, `scenario_id`, `options`), answers each route with what its `chat/api.py` returns, and keeps
none of the engine's own rules but the few the page shows: a scenario chat has its own relationship, a
memory edit whose summary moved is a 409, and a pairing default applies only while the pairing is untouched.
A turn streams `fake.turn_script` (SSE events) and stores the message and the reply.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone

import httpx

from tests.ne_campaigns import problem, sse

CHATS = re.compile(r"/api/v1/projects/([^/]+)/chats(?:/([^/]+)(?:/(.+))?)?")
PAIRINGS = re.compile(r"/api/v1/projects/([^/]+)/pairings/([^/]+)/([^/]+)(?:/(default|memory))?")
AXES = ("affection", "trust", "attraction", "tension", "emotional_intimacy", "physical_willingness")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def msg(role: str, content: str, **kw) -> dict:
    return {"id": uuid.uuid4().hex, "role": role, "content": content, "timestamp": _now(), "image": None,
            "swipes": [], "swipe_index": 0, **kw}


def summary(rel: dict) -> dict:
    """bond.summary's shape, as far as the page reads it."""
    return {"stage": rel.get("stage", "Stranger"), **{k: rel.get(k, 0.0) for k in AXES}}


class Chats:
    def __init__(self, fake) -> None:
        self.fake = fake
        self.by_project: dict = {}          # project -> chat id -> chat
        self.pairs: dict = {}               # (project, template, player) -> pairing
        self.turn_script = None             # [(event, data)]; None: a plain reply "Hello."
        self.narrate_script = [("text", {"delta": "Rain."}), ("done", {"message_id": "n1", "text": "Rain."})]
        self.draft_script = [("text", {"delta": "I wa"}), ("retry", {"echo": True}), ("text", {"delta": "I wave."}),
                             ("done", {"text": "I wave."})]
        self.suggestions = ["I wave.", "I sit down."]

    # ---- the store ----
    def store(self, project: str) -> dict:
        return self.by_project.setdefault(project, {})

    def pairing(self, project: str, template: str, player: str) -> dict:
        return self.pairs.setdefault((project, template, player), {
            "relationship": {"stage": "Stranger", **{k: 0.0 for k in AXES}, "power_dynamic": None,
                             "social_acceptance": None, "milestones": []},
            "memory": {"facts": [], "summary": "", "moments": [], "swept_sessions": {}},
            "default": None, "revision": 0})

    def pairing_view(self, project: str, template: str, player: str) -> dict:
        p = self.pairing(project, template, player)
        rel = p["relationship"]
        card = self.fake.store("templates", project).get(template) or {}
        ext = ((card.get("extensions") or {}).get("whimsy") or {})
        return {**summary(rel),
                "power_dynamic": rel["power_dynamic"] if rel["power_dynamic"] is not None
                else float(ext.get("power_dynamic") or 0),
                "social_acceptance": rel["social_acceptance"] if rel["social_acceptance"] is not None
                else float(ext.get("social_acceptance", 50)),
                "context_overridden": rel["power_dynamic"] is not None or rel["social_acceptance"] is not None,
                "milestones": list(rel["milestones"]), "memory": p["memory"], "default": p["default"],
                "revision": p["revision"]}

    def start(self, project: str, template_id: str, player_id: str = "", scenario_id: str = "",
              greeting: str = "Hi.") -> dict:
        player_id = player_id or self.fake.chat_settings.get(project, {}).get("default_player_id", "")
        now = _now()
        chat = {"schema_version": 1, "id": uuid.uuid4().hex, "project_id": project, "template_id": template_id,
                "player_id": player_id, "scenario_id": scenario_id, "title": "New chat",
                "messages": [msg("char", greeting)],
                "memory": {"summary": "", "pinned": [], "last_summarized_index": 0},
                "mood": {"valence": 0.0, "mood": "neutral"},
                "relationship": {"stage": "Acquaintance", **{k: 10.0 for k in AXES}} if scenario_id else None,
                "pending_milestone": "",
                "options": {"allow_side_characters": True, "style": "chat", "suggest_actions": False,
                            "guard_user": False, "reply_length": ""},
                "revision": 1, "created_at": now, "updated_at": now}
        self.store(project)[chat["id"]] = chat
        return chat

    def view(self, chat: dict) -> dict:
        out = dict(chat)
        if chat.get("relationship") is not None:
            out["relationship_summary"] = summary(chat["relationship"])
        return out

    def row(self, chat: dict) -> dict:
        last = next((m for m in reversed(chat["messages"]) if m["role"] != "system"), None)
        return {"id": chat["id"], "title": chat["title"], "template_id": chat["template_id"],
                "player_id": chat["player_id"], "scenario_id": chat["scenario_id"], "updated_at": chat["updated_at"],
                "created_at": chat["created_at"], "messages": len(chat["messages"]),
                "last": {"role": last["role"], "text": last["content"][:200]} if last else None}

    def untouched(self, project: str, template: str, player: str) -> bool:
        mem = self.pairing(project, template, player)["memory"]
        if mem["summary"] or mem["facts"] or mem["moments"]:
            return False
        return not any(c["template_id"] == template and c["player_id"] == player and not c["scenario_id"]
                       for c in self.store(project).values())

    @staticmethod
    def _moved(stored: str, base, new: str) -> bool:      # chat.memory.summary_moved
        if base is None or new is None:
            return False
        return str(new).strip() != str(base).strip() and stored.strip() != str(base).strip()

    # ---- the routes ----
    def handle(self, req):
        m = PAIRINGS.fullmatch(req.url.path)
        if m:
            return self._pairing_route(req, *m.groups())
        m = CHATS.fullmatch(req.url.path)
        if not m:
            return None
        project, cid, rest = m.groups()
        store = self.store(project)
        body = json.loads(req.content) if req.content else {}
        if cid is None:
            if req.method == "GET":
                rows = sorted(store.values(), key=lambda c: c["id"])
                if req.url.params.get("template_id"):
                    rows = [c for c in rows if c["template_id"] == req.url.params["template_id"]]
                cursor, limit = req.url.params.get("cursor"), int(req.url.params.get("limit") or 50)
                if cursor:
                    rows = [c for c in rows if c["id"] > cursor]
                shown = rows[:limit]
                return httpx.Response(200, json={"items": [self.row(c) for c in shown],
                                                 "next_cursor": shown[-1]["id"] if len(rows) > limit and shown
                                                 else None})
            if body.get("template_id") not in self.fake.store("templates", project):
                return problem(404, "not-found", "template not found")
            player = body.get("player_id") or self.fake.chat_settings.get(project, {}).get("default_player_id", "")
            if not player:
                return problem(409, "no-player", "this project has no player character to chat as")
            return httpx.Response(201, json=self.view(self.start(project, body["template_id"], player,
                                                                 body.get("scenario_id", ""))))
        chat = store.get(cid)
        if chat is None:
            return problem(404, "not-found", "chat not found")
        if rest is None:
            if req.method == "DELETE":
                del store[cid]
                return httpx.Response(200, json={"ok": True})
            return httpx.Response(200, json=self.view(chat))
        if rest == "options":
            chat["options"].update({k: v for k, v in body.items() if v is not None})
            return httpx.Response(200, json=chat["options"])
        if rest == "messages" and req.method == "DELETE":
            chat["messages"] = chat["messages"][:1]
            return httpx.Response(200, json=self.view(chat))
        mm = re.fullmatch(r"messages/([^/]+)(/truncate)?", rest)
        if mm:
            i = next((n for n, x in enumerate(chat["messages"]) if x["id"] == mm.group(1)), None)
            if i is None:
                return problem(404, "not-found", "message not found")
            if mm.group(2):
                removed = len(chat["messages"]) - i - 1
                chat["messages"] = chat["messages"][:i + 1]
                return httpx.Response(200, json={"removed": removed})
            if req.method == "PUT":
                chat["messages"][i]["content"] = body["content"]
                return httpx.Response(200, json={"message": chat["messages"][i]})
            del chat["messages"][i]
            return httpx.Response(200, json={"ok": True})
        if rest == "swipe":
            chat["messages"][-1]["swipe_index"] = body["swipe_index"]
            return httpx.Response(200, json=self.view(chat))
        if rest == "turn":
            if body.get("text"):
                chat["messages"].append(msg("user", body["text"]))
            script = self.turn_script or [("text", {"delta": "Hel"}), ("text", {"delta": "lo."}),
                                          ("done", {"message_id": "r1", "mood": "joy", "valence": 0.3,
                                                    "relationship": summary({}), "revision": 2})]
            if any(e == "done" for e, _ in script):
                chat["messages"].append(msg("char", "".join(d.get("delta", "") for e, d in script if e == "text")))
            return sse(script)
        if rest == "narrate":
            return sse(self.narrate_script)
        if rest == "draft":
            return sse(self.draft_script)
        if rest == "suggest":
            return httpx.Response(200, json={"actions": list(self.suggestions)})
        if rest == "sweep":
            return httpx.Response(200, json={"swept": True})
        if rest == "memory":
            if req.method == "GET":
                return httpx.Response(200, json=chat["memory"])
            base = body.get("base") or {}
            if self._moved(chat["memory"]["summary"], base.get("summary"), body.get("summary") or ""):
                return problem(409, "summary-moved", "The story so far was rewritten while you were editing.")
            chat["memory"].update({k: body[k] for k in ("pinned", "summary") if k in body})
            return httpx.Response(200, json=chat["memory"])
        return None

    def _pairing_route(self, req, project: str, template: str, player: str, part):
        if template not in self.fake.store("templates", project):
            return problem(404, "not-found", "template not found")
        if player not in self.fake.store("players", project):
            return problem(404, "not-found", "player character not found")
        p = self.pairing(project, template, player)
        body = json.loads(req.content) if req.content else {}
        if part is None and req.method == "PUT":
            p["relationship"].update({k: body[k] for k in ("power_dynamic", "social_acceptance") if k in body})
            p["revision"] += 1
        elif part == "default":
            default = None if req.method == "DELETE" else body
            if self.untouched(project, template, player):
                p["relationship"].update({k: (default or {}).get(k, 0.0) for k in AXES})
            p["default"] = default
            p["revision"] += 1
        elif part == "memory":
            base = body.get("base") or {}
            if self._moved(p["memory"]["summary"], base.get("summary"), body.get("summary") or ""):
                return problem(409, "summary-moved", "The history across chats was rewritten meanwhile.")
            if "facts" in body:
                p["memory"]["facts"] = [f if isinstance(f, dict) else {"id": "", "text": f} for f in body["facts"]]
            if "summary" in body:
                p["memory"]["summary"] = body["summary"]
            if "moments" in body:
                p["memory"]["moments"] = [x for x in p["memory"]["moments"] if x["id"] in body["moments"]]
            p["revision"] += 1
        return httpx.Response(200, json=self.pairing_view(project, template, player))
