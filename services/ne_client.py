"""narrative_engine as Whimsy's store and storyteller (WHIMSY_SERVICES_PLAN.md S-2).

Every world, scenario, player character, character (template), campaign and chat lives in
narrative_engine, under `/api/v1/projects/{project_id}`; each player has a project of their own (D-3).
`NE(project_id)` has one method per route, named after the route's `operationId` in narrative_engine's
`openapi/v1.json` (`ROUTES` maps each to its method and path; `tests/test_ne_client.py` checks them
against the spec when the sibling checkout is there). The GM's drafts are left out (D-2).

Two kinds of failure:
- `ServiceDown`: narrative_engine couldn't be reached, answered 5xx (503 is its store being down), or cut
  a stream before `done` or `error`. Nothing can be said about what happened; try again.
- `Refused(status, problem)`: its answer, as problem+json (404 not found, 400 refused, 409 a clash …).
  `code` is the problem type's last part (`refused`, `not-found`, `in-use` …), `detail` its words.

Streams (`play_turn`, `write_for_me`, `chat_turn`, `chat_draft`, `chat_narrate`, or `stream(path, body)`)
yield `(event, data)` with narrative_engine's names: `text` ({delta}), `retry`, `update`, `done`, `error`.
A refusal before the stream starts raises `Refused`, as any call does. Keep-alive comments are skipped.

**The caller's sign-in** (NPC_MAKER_PLAN.md D-4): `NE(project_id, token)` takes an async callable that gives
the session's jp-auth access token, asked for each request (a refresh mid-session is picked up), and sends it as
`Authorization: Bearer …`. narrative_engine needs it to change a project's characters once they live in
npc_maker (401 without, 403 for a role that can't). An empty token sends no header. The token is never logged.

A plain module: BFF classes import it inside their methods (pytincture re-runs BFF modules on every
call), as MythWarden's `catalog.py` does. Each call opens its own connection, so nothing here is tied
to one event loop.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
from typing import Any, AsyncIterator, Awaitable, Callable, Dict, Optional, Tuple
from urllib.parse import quote

import httpx

PREFIX = "/api/v1/projects"
TIMEOUT = 5.0                      # a call, and a stream until its answer starts; none after that
MODEL_TIMEOUT = 300.0              # a call that runs the model before it answers (MODEL_OPS)
FILE_TIMEOUT = 120.0               # a whole file in or out (FILE_OPS)
HUB_TIMEOUT = 25.0                 # looking in or adding from a content hub (HUB_OPS)
STREAMS = ("text", "retry", "writing", "update", "done", "error")
DOWN = "The story engine isn't answering. Try again in a moment."
CUT = "The story engine stopped partway. Try again."


TokenSource = Callable[[], Awaitable[str]]


def fixed(token: str) -> TokenSource:
    """A token known already (sign-in has it before the session exists)."""
    async def give() -> str:
        return token
    return give


async def _auth(token: Optional[TokenSource]) -> Dict[str, str]:
    got = await token() if token else ""
    return {"Authorization": f"Bearer {got}"} if got else {}


def base_url() -> str:
    return (os.environ.get("NARRATIVE_ENGINE_URL") or "http://narrative_engine:7860").rstrip("/")


_SCREEN = {"scenario": "campaign", "campaign": "playthrough", "setting": "world", "world": "era", "a world": "an era"}


def screen_words(text: str) -> str:
    """narrative_engine's words for a person, in the screens' names (WORLD_ERAS_PLAN.md D-1): its "scenario" is a
    campaign here, its "campaign" a playthrough; its "setting" is a world, its "world" an era (CLEAR_START_PLAN.md D-1).
    In one pass, so none is changed twice, and only in lower case: a title someone gave is theirs. "settings" stays."""
    return re.sub(r"(?<![\w/#-])(scenario(?=s?\b(?!-))|campaign(?=s?\b(?!-))|setting\b(?!-)|(?:a\s)?world(?=s?\b(?!-|\.\w)))", lambda m: _SCREEN[m[1]], text)


class NEError(Exception):
    pass


class ServiceDown(NEError):
    """narrative_engine couldn't be asked, couldn't answer, or stopped partway."""


class Refused(NEError):
    """narrative_engine's own answer to this request: a problem+json body."""

    def __init__(self, status: int, problem: Optional[Dict[str, Any]] = None):
        self.status = status
        self.problem = problem or {}
        self.code = str(self.problem.get("type", "")).rsplit(":", 1)[-1]
        self.detail = screen_words(str(self.problem.get("detail") or self.problem.get("title") or ""))
        super().__init__(self.detail or f"refused ({status})")


_transport: Optional[httpx.AsyncBaseTransport] = None        # tests put a fake here


def use_transport(transport: Optional[httpx.AsyncBaseTransport]) -> None:
    global _transport
    _transport = transport


def _client(stream: bool = False, timeout: Optional[float] = None) -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=base_url(), timeout=None if stream else (timeout or TIMEOUT),
                             transport=_transport)


def _raise_for(r: httpx.Response) -> None:
    if r.status_code < 400:
        return
    if r.status_code >= 500:
        raise ServiceDown(DOWN)
    try:
        problem = r.json()
    except ValueError:
        problem = None
    raise Refused(r.status_code, problem if isinstance(problem, dict) else None)


def _body(r: httpx.Response) -> Any:
    if not r.content:
        return None
    if r.headers.get("content-type", "").split(";")[0].strip() == "application/json":
        return r.json()
    return r.content                                           # a zip: an export


async def _request(method: str, url: str, timeout: Optional[float] = None, **kw) -> Any:
    try:
        async with _client(timeout=timeout) as c:
            r = await c.request(method, url, **kw)
    except httpx.HTTPError:
        raise ServiceDown(DOWN) from None
    _raise_for(r)
    return _body(r)


async def health() -> Dict[str, Any]:
    """`GET /api/v1/health`: {ok, store: {up}, model: {online, model, context}}. A 503 still has a body
    (the store is down), so it is returned, not raised; ServiceDown only when there is no answer."""
    try:
        async with _client() as c:
            r = await c.get("/api/v1/health")
    except httpx.HTTPError:
        raise ServiceDown(DOWN) from None
    if r.status_code in (200, 503):
        try:
            return r.json()
        except ValueError:
            pass
    raise ServiceDown(DOWN)


_guards: set = set()               # the narrative_engines seen to keep shared secrets


async def keeps_secrets() -> bool:
    """Whether its lore entries have `guarded` (narrative_engine's SHARED_SECRETS_PLAN.md S-1), by its own published
    schema: an older one takes the field and drops it, so it can't be asked by trying. Remembered once it is so."""
    if base_url() in _guards and _transport is None:
        return True
    try:
        async with _client() as c:
            r = await c.get("/openapi.json")
        schemas = r.json()["components"]["schemas"]
        has = r.status_code == 200 and any("guarded" in (v.get("properties") or {}) for k, v in schemas.items()
                                           if k.startswith("LoreEntry"))
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        return False                                       # a hidden form is no loss: what is stored stays
    if has:
        _guards.add(base_url())
    return has


async def _sse(lines: AsyncIterator[str]) -> AsyncIterator[Tuple[str, Any]]:
    """SSE lines → (event, data). A blank line ends an event. A `:` line (keep-alive) is a comment: its field
    name is empty, so it is passed over with any other field but `event` and `data`."""
    event, data = "", []
    async for line in lines:
        if line == "":
            if data:                                            # as the SSE spec: no data, no event
                raw = "\n".join(data)
                try:
                    parsed = json.loads(raw) if raw else {}
                except ValueError:
                    parsed = raw
                yield event or "message", parsed
            event, data = "", []
        else:
            name, _, value = line.partition(":")
            value = value[1:] if value.startswith(" ") else value
            if name == "event":
                event = value
            elif name == "data":
                data.append(value)


async def stream(path: str, body: Optional[Dict[str, Any]] = None,
                 after_done: bool = False, token: Optional[TokenSource] = None) -> AsyncIterator[Tuple[str, Any]]:
    """POST `path` (from the app's root) and yield its SSE events, ending after `done` or `error`.
    The answer must start within TIMEOUT; after that there is no limit (a turn's prompt can take a minute,
    with keep-alive comments meanwhile). A stream that ends or breaks before `done` or `error` raises
    ServiceDown.

    `after_done` (a turn with `changes_after`): the turn's changes come after `done`, in an `update`, so the
    stream is read on until `update`, `error` or its end. The turn is stored by `done`, so an end or a break
    after it is not a failure: the next load shows the changes."""
    headers = {"Accept": "text/event-stream", **(await _auth(token))}
    async with _client(stream=True) as c:
        req = c.build_request("POST", path, json=body or {}, headers=headers)
        try:
            r = await asyncio.wait_for(c.send(req, stream=True), TIMEOUT)
        except (httpx.HTTPError, asyncio.TimeoutError):
            raise ServiceDown(DOWN) from None
        done = False
        try:
            if r.status_code >= 400:
                await r.aread()
                _raise_for(r)
            try:
                async for event, data in _sse(r.aiter_lines()):
                    yield event, data
                    if event == "error" or event == "update" or (event == "done" and not after_done):
                        return
                    done = done or event == "done"
            except httpx.HTTPError:
                if done:
                    return
                raise ServiceDown(CUT) from None
            if not done:
                raise ServiceDown(CUT)
        finally:
            await r.aclose()


# Plain calls that run the model before they answer (KoboldCPP may also be busy with a memory job): these
# wait MODEL_TIMEOUT, not TIMEOUT. A stream needs no entry.
MODEL_OPS = frozenset({"assist_player", "recap_campaign", "gm_narration", "rebuild_memory", "chat_suggest",
                       "sweep_chat"})
# Imports and exports move a whole file and write or read many records: FILE_TIMEOUT.
FILE_OPS = frozenset({"import_seed_pack", "import_adventure", "export_adventure", "import_project", "export_project",
                      "delete_adventure_import", "move_templates_to_npc_maker",
                      "import_world_info", "export_world_info", "import_whimsy_cast", "import_players", "export_campaign"})

# The content hub's read files, maybe from an address: more than TIMEOUT, under pytincture's 30 s for a BFF call.
HUB_OPS = frozenset({"list_hub_items", "hub_item", "hub_add", "list_hub_updates", "hub_update", "world_hub_item",
                     "template_hub_item"})


def _timeout(op: str) -> Optional[float]:
    return (MODEL_TIMEOUT if op in MODEL_OPS else FILE_TIMEOUT if op in FILE_OPS
            else HUB_TIMEOUT if op in HUB_OPS else None)


# operationId → (method, path under the project). Kept in step with narrative_engine's openapi/v1.json.
ROUTES: Dict[str, Tuple[str, str]] = {
    # catalog
    "list_template": ("GET", "/templates"),
    "create_template": ("POST", "/templates"),
    "get_template": ("GET", "/templates/{item_id}"),
    "replace_template": ("PUT", "/templates/{item_id}"),
    "delete_template": ("DELETE", "/templates/{item_id}"),
    "templates_source": ("GET", "/templates/source"),                    # NPC_MAKER_PLAN.md S-4
    "move_templates_to_npc_maker": ("POST", "/templates/move-to-npc-maker"),
    "template_npc": ("GET", "/templates/{item_id}/npc"),                # the NPC it is in npc_maker (D-22)
    "list_player": ("GET", "/players"),
    "create_player": ("POST", "/players"),
    "get_player": ("GET", "/players/{item_id}"),
    "replace_player": ("PUT", "/players/{item_id}"),
    "delete_player": ("DELETE", "/players/{item_id}"),
    "list_world": ("GET", "/worlds"),
    "create_world": ("POST", "/worlds"),
    "get_world": ("GET", "/worlds/{item_id}"),
    "replace_world": ("PUT", "/worlds/{item_id}"),
    "delete_world": ("DELETE", "/worlds/{item_id}"),
    "export_world_info": ("GET", "/worlds/{world_id}/world-info"),
    "list_scenario": ("GET", "/scenarios"),
    "create_scenario": ("POST", "/scenarios"),
    "get_scenario": ("GET", "/scenarios/{item_id}"),
    "replace_scenario": ("PUT", "/scenarios/{item_id}"),
    "delete_scenario": ("DELETE", "/scenarios/{item_id}"),
    "export_adventure": ("GET", "/scenarios/{scenario_id}/adventure"),
    "set_scenario_pack": ("PUT", "/scenarios/{scenario_id}/pack"),        # ADVENTURE_PACKS_PLAN.md
    "unmark_scenario_pack": ("DELETE", "/scenarios/{scenario_id}/pack"),
    "list_packs": ("GET", "/packs"),
    "delete_adventure_import": ("DELETE", "/imports/adventure/{import_id}"),
    # campaigns
    "list_campaigns": ("GET", "/campaigns"),
    "create_campaign": ("POST", "/campaigns"),
    "get_campaign": ("GET", "/campaigns/{campaign_id}"),
    "delete_campaign": ("DELETE", "/campaigns/{campaign_id}"),
    "play_turn": ("POST", "/campaigns/{campaign_id}/turn"),
    "write_for_me": ("POST", "/campaigns/{campaign_id}/write"),
    "assist_player": ("POST", "/campaigns/{campaign_id}/assist"),
    "recap_campaign": ("GET", "/campaigns/{campaign_id}/recap"),
    "preview_turn": ("POST", "/campaigns/{campaign_id}/preview"),
    "gm_narration": ("POST", "/campaigns/{campaign_id}/narration"),
    "change_cast": ("POST", "/campaigns/{campaign_id}/cast/{member_id}"),
    "change_scene": ("POST", "/campaigns/{campaign_id}/scene"),
    "settle_drift": ("POST", "/campaigns/{campaign_id}/drift/{event_id}"),
    "set_campaign_options": ("PATCH", "/campaigns/{campaign_id}/options"),
    "list_checkpoints": ("GET", "/campaigns/{campaign_id}/checkpoints"),
    "keep_checkpoint": ("POST", "/campaigns/{campaign_id}/checkpoints"),
    "rollback_campaign": ("POST", "/campaigns/{campaign_id}/rollback"),
    "branch_campaign": ("POST", "/campaigns/{campaign_id}/branch"),
    "debug_campaign": ("GET", "/campaigns/{campaign_id}/debug"),
    "export_campaign": ("GET", "/campaigns/{campaign_id}/export"),
    "campaign_scenario": ("GET", "/campaigns/{campaign_id}/scenario"),
    "campaign_story": ("GET", "/campaigns/{campaign_id}/story"),
    "campaign_timeline": ("GET", "/campaigns/{campaign_id}/timeline"),
    "mark_event": ("PUT", "/campaigns/{campaign_id}/timeline/{event_id}"),
    "move_campaign": ("POST", "/campaigns/{campaign_id}/move"),
    "list_summaries": ("GET", "/campaigns/{campaign_id}/summaries"),
    "restore_summary": ("POST", "/campaigns/{campaign_id}/summaries/{index}/restore"),
    "rebuild_memory": ("POST", "/campaigns/{campaign_id}/memory/rebuild"),
    # chats
    "get_chat_settings": ("GET", "/chat-settings"),
    "change_chat_settings": ("PATCH", "/chat-settings"),
    "list_chats": ("GET", "/chats"),
    "create_chat": ("POST", "/chats"),
    "get_chat": ("GET", "/chats/{chat_id}"),
    "delete_chat": ("DELETE", "/chats/{chat_id}"),
    "chat_turn": ("POST", "/chats/{chat_id}/turn"),
    "chat_narrate": ("POST", "/chats/{chat_id}/narrate"),
    "chat_draft": ("POST", "/chats/{chat_id}/draft"),
    "chat_suggest": ("POST", "/chats/{chat_id}/suggest"),
    "change_chat_options": ("PATCH", "/chats/{chat_id}/options"),
    "swipe_chat": ("PUT", "/chats/{chat_id}/swipe"),
    "edit_chat_message": ("PUT", "/chats/{chat_id}/messages/{message_id}"),
    "delete_chat_message": ("DELETE", "/chats/{chat_id}/messages/{message_id}"),
    "truncate_chat": ("POST", "/chats/{chat_id}/messages/{message_id}/truncate"),
    "clear_chat": ("DELETE", "/chats/{chat_id}/messages"),
    "sweep_chat": ("POST", "/chats/{chat_id}/sweep"),
    "get_chat_memory": ("GET", "/chats/{chat_id}/memory"),
    "set_chat_memory": ("PUT", "/chats/{chat_id}/memory"),
    "get_pairing": ("GET", "/pairings/{template_id}/{player_id}"),
    "set_pairing_context": ("PUT", "/pairings/{template_id}/{player_id}"),
    "set_pairing_default": ("PUT", "/pairings/{template_id}/{player_id}/default"),
    "clear_pairing_default": ("DELETE", "/pairings/{template_id}/{player_id}/default"),
    "set_pairing_memory": ("PUT", "/pairings/{template_id}/{player_id}/memory"),
    # imports and exports
    "import_template": ("POST", "/imports/template"),
    "import_players": ("POST", "/imports/players"),
    "import_seed_pack": ("POST", "/imports/seed-pack"),
    "import_world_info": ("POST", "/imports/world-info"),
    "import_whimsy_cast": ("POST", "/imports/whimsy-cast"),
    "import_adventure": ("POST", "/imports/adventure"),
    "import_project": ("POST", "/imports/project"),
    "export_project": ("GET", "/export"),
    # content hubs (jp-parent docs/spec-content-hub.md)
    "list_hub_items": ("GET", "/hub/items"),
    "hub_item": ("GET", "/hub/items/{kind}/{hub_id}"),
    "hub_add": ("POST", "/hub/add"),
    "list_hub_updates": ("GET", "/hub/updates"),
    "hub_update": ("POST", "/hub/update"),
    "world_hub_item": ("POST", "/worlds/{world_id}/hub-item"),
    "template_hub_item": ("POST", "/templates/{template_id}/hub-item"),
}

ZIP = {"Content-Type": "application/zip"}
Body = Optional[Dict[str, Any]]


def _q(**kw) -> Dict[str, Any]:
    """Query parameters, leaving out what wasn't given."""
    return {k: v for k, v in kw.items() if v is not None}            # httpx writes True as "true"


class NE:
    """One project's routes. Path parts are quoted; bodies are the route's JSON, as its schema says."""

    def __init__(self, project_id: str, token: Optional[TokenSource] = None):
        if not project_id:
            raise ValueError("a narrative_engine project id is needed")
        self.project_id = project_id
        self._token = token

    def path(self, op: str, **parts: str) -> str:
        _, tail = ROUTES[op]
        quoted = {k: _quote(str(v)) for k, v in parts.items()}
        return f"{PREFIX}/{_quote(self.project_id)}{tail.format(**quoted)}"

    async def _op(self, op: str, *, json: Body = None, params: Body = None, content: Optional[bytes] = None,
                  **parts: str) -> Any:
        method, _ = ROUTES[op]
        kw: Dict[str, Any] = {}
        if json is not None:
            kw["json"] = json
        headers = await _auth(self._token)
        if content is not None:
            kw["content"] = content
            headers.update(ZIP)
        if headers:
            kw["headers"] = headers
        if params:
            kw["params"] = params
        return await _request(method, self.path(op, **parts), _timeout(op), **kw)

    def _stream(self, op: str, body: Body, after_done: bool = False, **parts: str) -> AsyncIterator[Tuple[str, Any]]:
        return stream(self.path(op, **parts), body, after_done, self._token)

    # ---- templates (Whimsy's characters, D-1) ----
    async def list_template(self, limit: Optional[int] = None, cursor: Optional[str] = None):
        return await self._op("list_template", params=_q(limit=limit, cursor=cursor))

    async def templates_source(self):
        """{source: "local" | "npc_maker", moved, left}: where this project's characters live."""
        return await self._op("templates_source")

    async def move_templates_to_npc_maker(self, dry_run: bool = False):
        """Moves every character to npc_maker, keeping ids; switches the project only when none failed.
        {dry_run, moved, failed, switched, source}. Needs an owner's or editor's token (401, 403)."""
        return await self._op("move_templates_to_npc_maker", params=_q(dry_run=dry_run or None))

    async def template_npc(self, item_id: str):
        """{template_id, npc_id}: the NPC this character is in npc_maker, which has another id once moved or saved
        there; npc_id is null on a local project."""
        return await self._op("template_npc", item_id=item_id)

    async def create_template(self, body: dict):
        return await self._op("create_template", json=body)

    async def get_template(self, item_id: str):
        return await self._op("get_template", item_id=item_id)

    async def replace_template(self, item_id: str, body: dict):
        return await self._op("replace_template", json=body, item_id=item_id)

    async def delete_template(self, item_id: str):
        return await self._op("delete_template", item_id=item_id)

    # ---- players (Whimsy's personas) ----
    async def list_player(self, limit: Optional[int] = None, cursor: Optional[str] = None):
        return await self._op("list_player", params=_q(limit=limit, cursor=cursor))

    async def create_player(self, body: dict):
        return await self._op("create_player", json=body)

    async def get_player(self, item_id: str):
        return await self._op("get_player", item_id=item_id)

    async def replace_player(self, item_id: str, body: dict):
        return await self._op("replace_player", json=body, item_id=item_id)

    async def delete_player(self, item_id: str):
        return await self._op("delete_player", item_id=item_id)

    # ---- worlds ----
    async def list_world(self, limit: Optional[int] = None, cursor: Optional[str] = None):
        return await self._op("list_world", params=_q(limit=limit, cursor=cursor))

    async def create_world(self, body: dict):
        return await self._op("create_world", json=body)

    async def get_world(self, item_id: str):
        return await self._op("get_world", item_id=item_id)

    async def replace_world(self, item_id: str, body: dict):
        return await self._op("replace_world", json=body, item_id=item_id)

    async def delete_world(self, item_id: str):
        return await self._op("delete_world", item_id=item_id)

    async def export_world_info(self, world_id: str):
        return await self._op("export_world_info", world_id=world_id)

    # ---- scenarios ----
    async def list_scenario(self, limit: Optional[int] = None, cursor: Optional[str] = None):
        return await self._op("list_scenario", params=_q(limit=limit, cursor=cursor))

    async def create_scenario(self, body: dict):
        return await self._op("create_scenario", json=body)

    async def get_scenario(self, item_id: str):
        return await self._op("get_scenario", item_id=item_id)

    async def replace_scenario(self, item_id: str, body: dict):
        return await self._op("replace_scenario", json=body, item_id=item_id)

    async def delete_scenario(self, item_id: str):
        return await self._op("delete_scenario", item_id=item_id)

    async def export_adventure(self, scenario_id: str, player: Optional[str] = None,
                               player_secrets: Optional[bool] = None):
        """The adventure pack: a zip (bytes)."""
        return await self._op("export_adventure", params=_q(player=player, player_secrets=player_secrets),
                              scenario_id=scenario_id)

    # ---- adventure packs (ADVENTURE_PACKS_PLAN.md) ----
    async def set_scenario_pack(self, scenario_id: str, body: dict):
        """Make the scenario a pack, or change it: {name, about, persona, persona_secrets}."""
        return await self._op("set_scenario_pack", json=body, scenario_id=scenario_id)

    async def unmark_scenario_pack(self, scenario_id: str):
        return await self._op("unmark_scenario_pack", scenario_id=scenario_id)

    async def list_packs(self):
        """{made: [...], imported: [...]}."""
        return await self._op("list_packs")

    async def delete_adventure_import(self, import_id: str, dry_run: Optional[bool] = None):
        """{delete, keep, done, failed}; with `dry_run` nothing is deleted."""
        return await self._op("delete_adventure_import", params=_q(dry_run=dry_run), import_id=import_id)

    # ---- campaigns ----
    async def list_campaigns(self, limit: Optional[int] = None, cursor: Optional[str] = None):
        return await self._op("list_campaigns", params=_q(limit=limit, cursor=cursor))

    async def create_campaign(self, body: dict):
        return await self._op("create_campaign", json=body)

    async def get_campaign(self, campaign_id: str):
        return await self._op("get_campaign", campaign_id=campaign_id)

    async def delete_campaign(self, campaign_id: str):
        return await self._op("delete_campaign", campaign_id=campaign_id)

    def play_turn(self, campaign_id: str, body: dict) -> AsyncIterator[Tuple[str, Any]]:
        """With `changes_after` in the body, read on past `done` to the turn's `update` (stream's `after_done`)."""
        return self._stream("play_turn", body, bool((body or {}).get("changes_after")), campaign_id=campaign_id)

    def write_for_me(self, campaign_id: str, body: dict) -> AsyncIterator[Tuple[str, Any]]:
        return self._stream("write_for_me", body, campaign_id=campaign_id)

    async def assist_player(self, campaign_id: str, body: dict):
        return await self._op("assist_player", json=body, campaign_id=campaign_id)

    async def recap_campaign(self, campaign_id: str, through_seq: Optional[int] = None):
        return await self._op("recap_campaign", params=_q(through_seq=through_seq), campaign_id=campaign_id)

    async def preview_turn(self, campaign_id: str, body: dict):
        return await self._op("preview_turn", json=body, campaign_id=campaign_id)

    async def gm_narration(self, campaign_id: str, body: dict):
        return await self._op("gm_narration", json=body, campaign_id=campaign_id)

    async def change_cast(self, campaign_id: str, member_id: str, body: dict):
        return await self._op("change_cast", json=body, campaign_id=campaign_id, member_id=member_id)

    async def change_scene(self, campaign_id: str, body: dict):
        return await self._op("change_scene", json=body, campaign_id=campaign_id)

    async def settle_drift(self, campaign_id: str, event_id: str, body: dict):
        return await self._op("settle_drift", json=body, campaign_id=campaign_id, event_id=event_id)

    async def set_campaign_options(self, campaign_id: str, body: dict):
        return await self._op("set_campaign_options", json=body, campaign_id=campaign_id)

    async def list_checkpoints(self, campaign_id: str):
        return await self._op("list_checkpoints", campaign_id=campaign_id)

    async def keep_checkpoint(self, campaign_id: str, body: dict):
        return await self._op("keep_checkpoint", json=body, campaign_id=campaign_id)

    async def rollback_campaign(self, campaign_id: str, body: dict):
        return await self._op("rollback_campaign", json=body, campaign_id=campaign_id)

    async def branch_campaign(self, campaign_id: str, body: dict):
        return await self._op("branch_campaign", json=body, campaign_id=campaign_id)

    async def debug_campaign(self, campaign_id: str):
        return await self._op("debug_campaign", campaign_id=campaign_id)

    async def export_campaign(self, campaign_id: str, secrets: Optional[bool] = None):
        return await self._op("export_campaign", params=_q(secrets=secrets), campaign_id=campaign_id)

    async def campaign_scenario(self, campaign_id: str, secrets: Optional[bool] = None):
        """The scenario the campaign started from (its kept copy) and the one it names now
        (CAMPAIGN_SCENARIO_PLAN.md S-1): {started_from, current, changed, deleted, secrets_included}."""
        return await self._op("campaign_scenario", params=_q(secrets=secrets), campaign_id=campaign_id)

    async def campaign_story(self, campaign_id: str):
        """What the storyteller has told (STORY_CIRCLE_PLAN.md): {mode, told, complete}. Never asked for with
        `secrets`: nothing in Whimsy shows what is planned (D-2)."""
        return await self._op("campaign_story", campaign_id=campaign_id)

    async def campaign_timeline(self, campaign_id: str, secrets: Optional[bool] = None):
        """The events of the campaign's era the player's character may know, or every one with `secrets`:
        {on, starts, ends, events}."""
        return await self._op("campaign_timeline", params=_q(secrets=secrets), campaign_id=campaign_id)

    async def mark_event(self, campaign_id: str, event_id: str, body: dict, secrets: Optional[bool] = None):
        """What became of an event: {status, note, revision}."""
        return await self._op("mark_event", json=body, params=_q(secrets=secrets), campaign_id=campaign_id,
                              event_id=event_id)

    async def move_campaign(self, campaign_id: str, body: dict):
        """Play on in another world or story: {world_id, scenario_id, on, dry_run, force, revision}."""
        return await self._op("move_campaign", json=body, campaign_id=campaign_id)

    async def list_summaries(self, campaign_id: str):
        return await self._op("list_summaries", campaign_id=campaign_id)

    async def restore_summary(self, campaign_id: str, index: int, body: dict):
        return await self._op("restore_summary", json=body, campaign_id=campaign_id, index=str(index))

    async def rebuild_memory(self, campaign_id: str, body: dict):
        return await self._op("rebuild_memory", json=body, campaign_id=campaign_id)

    # ---- chats ----
    async def get_chat_settings(self):
        return await self._op("get_chat_settings")

    async def change_chat_settings(self, body: dict):
        return await self._op("change_chat_settings", json=body)

    async def list_chats(self, limit: Optional[int] = None, cursor: Optional[str] = None,
                         template_id: Optional[str] = None):
        return await self._op("list_chats", params=_q(limit=limit, cursor=cursor, template_id=template_id))

    async def create_chat(self, body: dict):
        return await self._op("create_chat", json=body)

    async def get_chat(self, chat_id: str):
        return await self._op("get_chat", chat_id=chat_id)

    async def delete_chat(self, chat_id: str):
        return await self._op("delete_chat", chat_id=chat_id)

    def chat_turn(self, chat_id: str, body: dict) -> AsyncIterator[Tuple[str, Any]]:
        return self._stream("chat_turn", body, chat_id=chat_id)

    def chat_narrate(self, chat_id: str, body: dict) -> AsyncIterator[Tuple[str, Any]]:
        return self._stream("chat_narrate", body, chat_id=chat_id)

    def chat_draft(self, chat_id: str, body: dict) -> AsyncIterator[Tuple[str, Any]]:
        return self._stream("chat_draft", body, chat_id=chat_id)

    async def chat_suggest(self, chat_id: str):
        return await self._op("chat_suggest", chat_id=chat_id)

    async def change_chat_options(self, chat_id: str, body: dict):
        return await self._op("change_chat_options", json=body, chat_id=chat_id)

    async def swipe_chat(self, chat_id: str, body: dict):
        return await self._op("swipe_chat", json=body, chat_id=chat_id)

    async def edit_chat_message(self, chat_id: str, message_id: str, body: dict):
        return await self._op("edit_chat_message", json=body, chat_id=chat_id, message_id=message_id)

    async def delete_chat_message(self, chat_id: str, message_id: str):
        return await self._op("delete_chat_message", chat_id=chat_id, message_id=message_id)

    async def truncate_chat(self, chat_id: str, message_id: str):
        return await self._op("truncate_chat", chat_id=chat_id, message_id=message_id)

    async def clear_chat(self, chat_id: str):
        return await self._op("clear_chat", chat_id=chat_id)

    async def sweep_chat(self, chat_id: str):
        return await self._op("sweep_chat", chat_id=chat_id)

    async def get_chat_memory(self, chat_id: str):
        return await self._op("get_chat_memory", chat_id=chat_id)

    async def set_chat_memory(self, chat_id: str, body: dict):
        return await self._op("set_chat_memory", json=body, chat_id=chat_id)

    async def get_pairing(self, template_id: str, player_id: str):
        return await self._op("get_pairing", template_id=template_id, player_id=player_id)

    async def set_pairing_context(self, template_id: str, player_id: str, body: dict):
        return await self._op("set_pairing_context", json=body, template_id=template_id, player_id=player_id)

    async def set_pairing_default(self, template_id: str, player_id: str, body: dict):
        return await self._op("set_pairing_default", json=body, template_id=template_id, player_id=player_id)

    async def clear_pairing_default(self, template_id: str, player_id: str):
        return await self._op("clear_pairing_default", template_id=template_id, player_id=player_id)

    async def set_pairing_memory(self, template_id: str, player_id: str, body: dict):
        return await self._op("set_pairing_memory", json=body, template_id=template_id, player_id=player_id)

    # ---- content hubs ----
    async def list_hub_items(self, kind: Optional[str] = None):
        """{items: [a manifest with its `source`], problems: [{source, detail}]}: the newest version of each."""
        return await self._op("list_hub_items", params=_q(kind=kind))

    async def hub_item(self, kind: str, hub_id: str, version: Optional[int] = None, source: Optional[str] = None,
                       full: Optional[bool] = None):
        """One item before it is added, with `counts` and `picture`; `full`: its content too, secrets included."""
        return await self._op("hub_item", params=_q(version=version, source=source, full=full), kind=kind, hub_id=hub_id)

    async def hub_add(self, body: dict):
        """{era?, setting?, characters, dry_run}: what was (or would be) added, all of it or nothing."""
        return await self._op("hub_add", json=body)

    async def list_hub_updates(self):
        return await self._op("list_hub_updates")

    async def hub_update(self, kind: str, item_id: str):
        return await self._op("hub_update", json={"kind": kind, "id": item_id})

    async def world_hub_item(self, world_id: str, body: dict, preview: Optional[bool] = None):
        """The world as a hub item: its file (bytes), which uses up a version; `preview`: {manifest, texts, picture, size,
        left_out}, with nothing saved."""
        return await self._op("world_hub_item", json=body, params=_q(preview=preview), world_id=world_id)

    async def template_hub_item(self, template_id: str, body: dict, preview: Optional[bool] = None):
        return await self._op("template_hub_item", json=body, params=_q(preview=preview), template_id=template_id)

    # ---- imports and exports ----
    async def import_template(self, body: dict):
        return await self._op("import_template", json=body)

    async def import_players(self, body: dict):
        return await self._op("import_players", json=body)

    async def import_seed_pack(self, pack: bytes, replace: Optional[bool] = None, dry_run: Optional[bool] = None):
        return await self._op("import_seed_pack", content=pack, params=_q(replace=replace, dry_run=dry_run))

    async def import_world_info(self, body: dict, name: Optional[str] = None):
        return await self._op("import_world_info", json=body, params=_q(name=name))

    async def import_whimsy_cast(self, body: dict, player_id: Optional[str] = None,
                                 world_id: Optional[str] = None, name: Optional[str] = None):
        return await self._op("import_whimsy_cast", json=body,
                              params=_q(player_id=player_id, world_id=world_id, name=name))

    async def import_adventure(self, pack: bytes, dry_run: Optional[bool] = None):
        return await self._op("import_adventure", content=pack, params=_q(dry_run=dry_run))

    async def import_project(self, file: bytes, dry_run: Optional[bool] = None):
        return await self._op("import_project", content=file, params=_q(dry_run=dry_run))

    async def export_project(self):
        """The project file: a zip (bytes)."""
        return await self._op("export_project")


def _quote(part: str) -> str:
    return quote(part, safe="")
