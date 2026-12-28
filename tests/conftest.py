"""Shared test setup: no test may touch the real library or a real KoboldCPP.

The throwaway library is set HERE, before pytest imports any test module. Each
module used to set it itself, before its own `import main`; a module that imported
main first (or a helper module that did) bound main to ./data, the live library
the container mounts, and its fixtures created accounts there (44 of them, found
2026-11-04). `main` reads WHIMSY_DATA_DIR once, at import.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_data = os.environ.get("WHIMSY_DATA_DIR") or tempfile.mkdtemp(prefix="whimsy-test-")
if Path(_data).resolve() == (ROOT / "data").resolve():
    raise pytest.UsageError("tests must not run against the real library (WHIMSY_DATA_DIR=./data)")
os.environ["WHIMSY_DATA_DIR"] = _data


def pytest_sessionstart(session):
    import main
    if Path(main.DATA).resolve() == (ROOT / "data").resolve():
        raise pytest.UsageError(f"main was bound to the real library {main.DATA}")


@pytest.fixture(autouse=True)
def _backend_context(monkeypatch, request):
    from services.kobold import KoboldClient

    async def limit(self):
        return 8192

    monkeypatch.setattr(KoboldClient, "context_limit", limit)

    async def abort(self, genkey):
        return None

    monkeypatch.setattr(KoboldClient, "abort", abort)

    # A model call a test didn't stub fails at once, as a dead backend would,
    # instead of trying the network. Tests stub the instance (main.kobold), which wins.
    # test_generate_answer tests those methods themselves, over a stubbed HTTP client.
    if request.node.module.__name__.endswith("test_generate_answer"):
        return

    async def no_backend(self, *a, **k):
        raise RuntimeError("no KoboldCPP in tests")

    monkeypatch.setattr(KoboldClient, "generate_answer", no_backend)
    monkeypatch.setattr(KoboldClient, "generate_answer_full", no_backend)


class FakeNE:
    """narrative_engine for tests (services/ne_client.py's transport): records each request; keeps templates
    per project as narrative_engine's catalog routes do (`templates[project][id]`); answers 200 {} to
    anything else, unless a test sets `answer` (a function of the request; None from it falls through) or
    `down`."""

    def __init__(self) -> None:
        import httpx

        self.requests: list = []
        self.down = False
        self.answer = None
        self.templates: dict = {}       # project -> id -> template
        # As narrative_engine on npc_maker: a moved or saved template's NPC has another id there
        # (…/templates/{id}/npc); a test sets one to the template's own id for an NPC made in npc_maker.
        self.npc_ids: dict = {}         # template id -> npc id
        self.items: dict = {}           # (kind, project) -> id -> record, for players, worlds, scenarios
        self.chat_settings: dict = {}   # project -> {"default_player_id": …}
        from tests.ne_campaigns import Campaigns

        self.campaigns = Campaigns(self)  # campaigns per project (tests/ne_campaigns.py, S-6)
        from tests.ne_chats import Chats

        self.chats = Chats(self)          # chats and pairings per project (tests/ne_chats.py, S-7)
        from tests.ne_files import Files

        self.files = Files(self)          # imports and exports (tests/ne_files.py, S-8)
        # As narrative_engine on a project moved to npc_maker (NPC_MAKER_PLAN.md S-7): a character write needs an
        # owner's or editor's token for the project. On for every test with WHIMSY_TEST_NE_NEEDS_TOKEN=1.
        import os
        self.needs_token = os.environ.get("WHIMSY_TEST_NE_NEEDS_TOKEN") == "1"
        self.transport = httpx.MockTransport(self._handle)

    CHARACTER_WRITES = (r"/templates(?:/[^/]+)?", r"/templates/move-to-npc-maker", r"/imports/(?:template|adventure|"
                        r"project|seed-pack|whimsy-cast)", r"/imports/adventure/[^/]+")

    def _refuse_without_token(self, req):
        """None when the request may go on; else narrative_engine's 401 or 403."""
        import base64
        import json
        import re

        import httpx

        m = re.fullmatch(r"/api/v1/projects/([^/]+)(/.*)", req.url.path)
        if req.method == "GET" or not m or not any(re.fullmatch(w, m.group(2)) for w in self.CHARACTER_WRITES):
            return None
        head = req.headers.get("authorization", "")

        def problem(status, code, detail):
            return httpx.Response(status, headers={"content-type": "application/problem+json"},
                                  json={"type": f"urn:narrative-engine:problem:{code}", "detail": detail})
        if not head.startswith("Bearer "):
            return problem(401, "unauthenticated", "sign in to change characters")
        try:
            body = head.removeprefix("Bearer ").split(".")[1]
            claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        except (IndexError, ValueError):
            return problem(401, "unauthenticated", "sign in to change characters")
        if claims.get("project_id") != m.group(1) or claims.get("role") not in ("owner", "editor"):
            return problem(403, "forbidden", "your role can't change characters")
        return None

    def _handle(self, req):
        import httpx

        self.requests.append(req)
        if self.down:
            raise httpx.ConnectError("narrative_engine is down", request=req)
        if self.needs_token and (no := self._refuse_without_token(req)) is not None:
            return no
        if self.answer is not None:
            got = self.answer(req)
            if got is not None:
                return got
        catalog = self._catalog(req)
        if catalog is None:
            catalog = self.campaigns.handle(req)
        if catalog is None:
            catalog = self.chats.handle(req)
        if catalog is None:
            catalog = self.files.handle(req)
        return catalog if catalog is not None else httpx.Response(200, json={})

    def store(self, kind: str, project: str) -> dict:
        """The records of one kind ("templates", "players", "worlds", "scenarios") in a project."""
        if kind == "templates":
            return self.templates.setdefault(project, {})
        return self.items.setdefault((kind, project), {})

    def _catalog(self, req):
        """GET/POST …/{kind}, GET/PUT/DELETE …/{kind}/{id} (narrative_engine's api.catalog_routes), and
        GET/PATCH …/chat-settings."""
        import json
        import re
        import uuid
        from datetime import datetime, timezone

        import httpx

        from tests.ne_campaigns import problem, refuse_world

        m = re.fullmatch(r"/api/v1/projects/([^/]+)/chat-settings", req.url.path)
        if m:
            settings = self.chat_settings.setdefault(m.group(1), {"default_player_id": ""})
            if req.method == "PATCH":
                body = json.loads(req.content)
                if body.get("default_player_id") and body["default_player_id"] not in self.store("players", m.group(1)):
                    return httpx.Response(400, json={"type": "urn:narrative-engine:problem:refused",
                                                     "detail": "default_player_id names no player character"})
                settings.update({k: v for k, v in body.items() if v is not None})
            return httpx.Response(200, json=settings)
        m = re.fullmatch(r"/api/v1/projects/([^/]+)/templates/([^/]+)/npc", req.url.path)
        if m and req.method == "GET":
            if m.group(2) not in self.store("templates", m.group(1)):
                return httpx.Response(404, json={"type": "urn:narrative-engine:problem:not-found",
                                                 "title": "Not found", "detail": "template not found"},
                                      headers={"content-type": "application/problem+json"})
            return httpx.Response(200, json={"template_id": m.group(2),
                                             "npc_id": self.npc_ids.get(m.group(2), "npc-of-" + m.group(2))})
        m = re.fullmatch(r"/api/v1/projects/([^/]+)/(templates|players|worlds|scenarios)(?:/([^/]+))?", req.url.path)
        if not m:
            return None
        project, kind, item = m.group(1), m.group(2), m.group(3)
        store = self.store(kind, project)
        now = datetime.now(timezone.utc).isoformat()
        missing = httpx.Response(404, json={"type": "urn:narrative-engine:problem:not-found",
                                            "title": "Not found", "detail": "template not found"},
                                 headers={"content-type": "application/problem+json"})
        if item is None and req.method == "GET":
            items = sorted(store.values(), key=lambda t: t["id"])
            cursor, limit = req.url.params.get("cursor"), int(req.url.params.get("limit") or 50)
            if cursor:
                items = [t for t in items if t["id"] > cursor]
            shown = items[:limit]
            return httpx.Response(200, json={"items": shown, "next_cursor": shown[-1]["id"]
                                             if len(items) > limit and shown else None})
        if item is None and req.method == "POST":
            body = json.loads(req.content)
            if kind == "worlds" and (no := refuse_world(self, project, "", body)):
                return no
            t = {**body, "id": uuid.uuid4().hex, "project_id": project, "created_at": now, "updated_at": now}
            if kind == "scenarios":
                t["pack"] = None                             # a POST can't make a pack
            store[t["id"]] = t
            return httpx.Response(201, json=t)
        if item not in store:
            return missing
        if req.method == "GET":
            return httpx.Response(200, json=store[item])
        if req.method == "PUT":
            body = json.loads(req.content)
            if kind == "worlds" and (no := refuse_world(self, project, item, body)):
                return no
            old = store[item]                                # as narrative_engine's: only …/pack changes `pack`,
            kept = {"pack": old.get("pack")} if kind == "scenarios" else {}      # and the import tag stays
            if "adventure_pack" in (old.get("extra") or {}):
                kept["extra"] = {**(body.get("extra") or {}), "adventure_pack": old["extra"]["adventure_pack"]}
            store[item] = {**body, **kept, "id": item, "project_id": project, "created_at": old.get("created_at", now),
                           "updated_at": now}
            return httpx.Response(200, json=store[item])
        if req.method == "DELETE":
            if kind == "worlds":
                left = [s["name"] for s in self.store("scenarios", project).values() if s.get("world_id") == item]
                if left:
                    return httpx.Response(400, json={"type": "urn:narrative-engine:problem:refused",
                                                     "detail": f"this world still has {len(left)} scenario(s): "
                                                               f"delete them first ({', '.join(left)})"})
                if left := [w["name"] for w in store.values() if w.get("builds_on") == item]:
                    return problem(400, "refused", f"{len(left)} world(s) build on this setting: delete them first "
                                                   f"({', '.join(left)})")
            if kind == "players" and self.chat_settings.get(project, {}).get("default_player_id") == item:
                self.chat_settings[project]["default_player_id"] = ""
            del store[item]
            return httpx.Response(200, json={"ok": True})
        return None

    def put_card(self, project: str, card) -> None:
        """Store a CharacterCard as its template, under the card's own id."""
        from services import card_template

        t = card_template.to_template(card)
        self.templates.setdefault(project, {})[card.id] = {**t, "project_id": project}

    def calls(self, method: str, path_end: str) -> list:
        return [r for r in self.requests if r.method == method and r.url.path.endswith(path_end)]


@pytest.fixture(autouse=True)
def narrative_engine():
    """No test reaches a real narrative_engine (WHIMSY_SERVICES_PLAN.md S-2)."""
    from services import ne_client

    from tests.ne_helpers import NOW

    fake = FakeNE()
    ne_client.use_transport(fake.transport)
    if os.environ.get("WHIMSY_TEST_DROP_TOKEN") == "1":         # S-7's check that the rule bites
        async def no_auth(token):
            return {}
        ne_client._auth = no_auth
    NOW["ne"] = fake
    yield fake
    NOW.pop("ne", None)
    ne_client.use_transport(None)


@pytest.fixture(autouse=True)
def jp_auth(monkeypatch):
    """Every test has its own jp-auth (tests/fake_auth.py, npc_maker's) and nothing cached from another."""
    from whimsy_web import auth
    from tests.fake_auth import FakeAuth

    fake = FakeAuth()
    monkeypatch.setattr(auth, "CLIENT", fake.client())
    monkeypatch.setitem(auth._auth_down, "until", 0.0)          # no jp-auth back-off left from another test
    caches = (auth._tokens, auth._wanted, auth._checked, auth._project_tried, auth._locks, auth._project_locks)
    for cache in caches:
        cache.clear()
    yield fake
    for cache in caches:
        cache.clear()


@pytest.fixture()
def cur(jp_auth):
    """A new player, signed in through the fake jp-auth as the page does; `cur.claims` for BFFs."""
    from tests.fake_auth import signed_in
    return signed_in(jp_auth, f"t{os.urandom(4).hex()}")
