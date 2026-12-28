"""npc_maker's Create with AI interviews and portraits, for Whimsy's own screens (NPC_MAKER_PLAN.md S-3, D-1, D-5).

Characters themselves are read and saved through narrative_engine (`services/ne_client.py`), which keeps them in
npc_maker once a project has moved. This client is only for what narrative_engine doesn't do: an interview that
makes a character, and drawing portraits to choose from. Each call goes to
`/api/v1/projects/{project_id}/…` on npc_maker (`NPC_MAKER_URL`, default `http://npc_maker:7865`) with the
player's jp-auth access token for that project (`token`, an async callable asked per request, as
`ne_client.NE` takes it). The token is never logged.

Two kinds of failure, as `ne_client`'s:
- `NpcDown`: npc_maker couldn't be reached, answered 5xx (503 is ComfyUI or its store being busy), or cut a step
  before `done` or `error`. Try again.
- `NpcRefused(status, problem)`: its own answer, as problem+json (404 not found, 403 forbidden, 409 conflict …).
  `code` is the problem type's last part, `detail` its words.

The interview steps that wait on the model (`next`, `answer`, `generate`, `add_source`) are streams of dicts,
npc_maker's server-sent events as they come: `{"progress": …}` lines, then `{"done": …, "interview": …}` or
`{"error": …}`, the same events Whimsy's own Create with AI relays (`appcode/bff/creator.py`). npc_maker runs the
step on and saves it if the stream is cut, so a cut stream is `NpcDown` and the interview's `working` says more.

A plain module: BFF classes import it inside their methods. Each call opens its own connection.
"""
from __future__ import annotations

import asyncio
import json
import os
from typing import Any, AsyncIterator, Awaitable, Callable, Dict, List, Optional, Tuple
from urllib.parse import quote

import httpx

PREFIX = "/api/v1/projects"
TIMEOUT = 5.0             # a call, and a stream until its answer starts; none after that
SLOW_TIMEOUT = 15.0       # an interview's import (it writes the NPC), a candidate's approval: with the 8 s wait
                          # for narrative_engine after it, under pytincture's 30 s for a BFF call
DOWN = "Characters and portraits can't be reached right now. Try again in a moment."
CUT = "The character maker stopped partway. Try again."
IMAGE_TYPES = ("image/png", "image/jpeg", "image/webp")

TokenSource = Callable[[], Awaitable[str]]


def base_url() -> str:
    return (os.environ.get("NPC_MAKER_URL") or "http://npc_maker:7865").rstrip("/")


class NpcError(Exception):
    pass


class NpcDown(NpcError):
    """npc_maker couldn't be asked, couldn't answer, or stopped partway."""


class NpcRefused(NpcError):
    """npc_maker's own answer to this request: a problem+json body."""

    def __init__(self, status: int, problem: Optional[Dict[str, Any]] = None):
        self.status = status
        self.problem = problem or {}
        self.code = str(self.problem.get("type", "")).rsplit(":", 1)[-1].rsplit("/", 1)[-1]
        self.detail = str(self.problem.get("detail") or self.problem.get("title") or "")
        super().__init__(self.detail or f"refused ({status})")


_transport: Optional[httpx.AsyncBaseTransport] = None        # tests put a stand-in here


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
        raise NpcDown(DOWN)
    try:
        problem = r.json()
    except ValueError:
        problem = None
    raise NpcRefused(r.status_code, problem if isinstance(problem, dict) else None)


def _q(part: str) -> str:
    return quote(str(part), safe="")


class NpcMaker:
    """One project's interviews and portraits on npc_maker."""

    def __init__(self, project_id: str, token: Optional[TokenSource] = None):
        if not project_id:
            raise ValueError("an npc_maker project id is needed")
        self.project_id = project_id
        self._token = token

    def path(self, tail: str) -> str:
        return f"{PREFIX}/{_q(self.project_id)}{tail}"

    async def role(self) -> str:
        """The caller's role in the project as its token says (owner, editor, reader), or "" without one. For the
        page only (what to offer); npc_maker checks every call itself."""
        import base64

        got = await self._token() if self._token else ""
        try:
            body = got.split(".")[1]
            claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        except (IndexError, ValueError):
            return ""
        role = claims.get("role") if isinstance(claims, dict) else ""
        return role if isinstance(role, str) else ""

    async def _headers(self, **more: str) -> Dict[str, str]:
        got = await self._token() if self._token else ""
        return {**more, **({"Authorization": f"Bearer {got}"} if got else {})}

    async def _call(self, method: str, tail: str, *, json_body: Any = None, timeout: Optional[float] = None,
                    raw: bool = False, content: Optional[bytes] = None, root: bool = False,
                    content_type: str = "application/json") -> Any:
        """`root`: `tail` is under /api/v1 itself, not the project (the presets, the style editor's pickers)."""
        kw: Dict[str, Any] = {"headers": await self._headers()}
        if json_body is not None:
            kw["json"] = json_body
        if content is not None:
            kw["content"] = content
            kw["headers"]["Content-Type"] = content_type
        try:
            async with _client(timeout=timeout) as c:
                r = await c.request(method, "/api/v1" + tail if root else self.path(tail), **kw)
        except httpx.HTTPError:
            raise NpcDown(DOWN) from None
        _raise_for(r)
        if raw:
            return r
        if not r.content:
            return None
        try:
            return r.json()
        except ValueError:
            raise NpcDown(DOWN) from None

    async def _steps(self, tail: str, body: Optional[Dict[str, Any]] = None) -> AsyncIterator[Dict[str, Any]]:
        """POST a step and yield its events' data as dicts, ending after `done` or `error`. The answer must
        start within TIMEOUT; after that there is no limit (the model may take minutes)."""
        headers = await self._headers(Accept="text/event-stream")
        async with _client(stream=True) as c:
            req = c.build_request("POST", self.path(tail), json=body or {}, headers=headers)
            try:
                r = await asyncio.wait_for(c.send(req, stream=True), TIMEOUT)
            except (httpx.HTTPError, asyncio.TimeoutError):
                raise NpcDown(DOWN) from None
            try:
                if r.status_code >= 400:
                    await r.aread()
                    _raise_for(r)
                try:
                    async for data in _sse(r.aiter_lines()):
                        yield data
                        if "done" in data or "error" in data:
                            return
                except httpx.HTTPError:
                    raise NpcDown(CUT) from None
                raise NpcDown(CUT)
            finally:
                await r.aclose()

    # ---- Create with AI's interviews ----
    async def interviews(self) -> List[Dict[str, Any]]:
        return await self._call("GET", "/interviews") or []

    async def start_interview(self, kind: str = "character", title: str = "") -> Dict[str, Any]:
        return await self._call("POST", "/interviews", json_body={"kind": kind, "title": title})

    async def interview(self, iid: str) -> Dict[str, Any]:
        return await self._call("GET", f"/interviews/{_q(iid)}")

    async def delete_interview(self, iid: str) -> None:
        await self._call("DELETE", f"/interviews/{_q(iid)}")

    def next(self, iid: str) -> AsyncIterator[Dict[str, Any]]:
        return self._steps(f"/interviews/{_q(iid)}/next")

    def answer(self, iid: str, text: str = "", action: str = "answer") -> AsyncIterator[Dict[str, Any]]:
        return self._steps(f"/interviews/{_q(iid)}/answer", {"text": text, "action": action})

    def generate(self, iid: str) -> AsyncIterator[Dict[str, Any]]:
        return self._steps(f"/interviews/{_q(iid)}/generate")

    def add_source(self, iid: str, name: str, data_b64: str) -> AsyncIterator[Dict[str, Any]]:
        return self._steps(f"/interviews/{_q(iid)}/sources", {"name": name, "data_b64": data_b64})

    async def edit_aspect(self, iid: str, key: str, value: Any) -> Dict[str, Any]:
        return await self._call("PUT", f"/interviews/{_q(iid)}/aspects/{_q(key)}", json_body={"value": value})

    async def set_basis(self, iid: str, basis: str, work: str = "", moment: str = "", changes: str = "") -> Dict[str, Any]:
        """What the character is based on: `original`, `established` or `altered`. 409 once it is generated."""
        return await self._call("PUT", f"/interviews/{_q(iid)}/basis",
                                json_body={"basis": basis, "work": work, "moment": moment, "changes": changes})

    async def import_(self, iid: str) -> Dict[str, Any]:
        """The generated card as a new NPC; `imported.card_id` is its id (narrative_engine's template id too)."""
        return await self._call("POST", f"/interviews/{_q(iid)}/import", json_body={}, timeout=SLOW_TIMEOUT)

    # ---- portraits ----
    async def portrait_job(self, npc_id: str, count: int = 2, prompt: Optional[str] = None,
                           request_id: Optional[str] = None, template_id: Optional[str] = None) -> Dict[str, Any]:
        """Draw `count` (1–4) pictures to choose from: a job (`id`, `state`, `progress`, `ahead`, `title`,
        `candidate_ids` when done), queued behind whatever runs. The same `request_id` again within the hour is the
        same job. `prompt`: the GM's edit, kept with the pictures; `template_id`: a style, else the default."""
        body: Dict[str, Any] = {"count": max(1, min(4, int(count)))}
        for k, v in (("prompt", prompt), ("request_id", request_id), ("template_id", template_id)):
            if v is not None:
                body[k] = v
        return await self._call("POST", f"/npcs/{_q(npc_id)}/portrait-jobs", json_body=body)

    async def cancel(self, job_id: str) -> Dict[str, Any]:
        """Stop a job: off the queue if it waits, interrupted if it draws. The job as it is now."""
        return await self._call("POST", f"/jobs/{_q(job_id)}/cancel", json_body={})

    async def prompt(self, npc_id: str, template_id: Optional[str] = None, card: Optional[Dict[str, str]] = None,
                     look: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        """The prompt a portrait would be drawn from ({positive, negative, width, height, template_id, family}):
        of the saved character, or of an unsaved edit's `card` fields and `look` over it."""
        body: Dict[str, Any] = {}
        for k, v in (("template_id", template_id), ("card", card), ("look", look)):
            if v is not None:
                body[k] = v
        return await self._call("POST", f"/npcs/{_q(npc_id)}/portrait-prompt", json_body=body)

    async def sample(self, npc_id: str, draft: Dict[str, Any], request_id: Optional[str] = None) -> Dict[str, Any]:
        """Try it: one picture with an unsaved style, kept as a candidate marked as a draft's. A job."""
        body: Dict[str, Any] = {"template": draft}
        if request_id is not None:
            body["request_id"] = request_id
        return await self._call("POST", f"/npcs/{_q(npc_id)}/portrait-sample", json_body=body)

    # ---- portrait styles (npc_maker's portrait templates) ----
    async def profiles(self) -> Dict[str, Any]:
        """The style editor's pickers: {profiles (each family's shipped settings), samplers, schedulers,
        built_in_id}."""
        return await self._call("GET", "/portrait-profiles", root=True)

    async def templates(self) -> Dict[str, Any]:
        """{default, templates: [{id, revision, is_default, built_in, preset, template}]}, presets first."""
        return await self._call("GET", "/portrait-templates")

    async def template(self, template_id: str) -> Dict[str, Any]:
        return await self._call("GET", f"/portrait-templates/{_q(template_id)}")

    async def save_template(self, template_id: Optional[str], doc: Dict[str, Any],
                            revision: Optional[int] = None) -> Dict[str, Any]:
        """A new style (no id), or a change to one at `revision` (a later one is a 409 with the current)."""
        if not template_id:
            return await self._call("POST", "/portrait-templates", json_body=doc)
        return await self._call("PUT", f"/portrait-templates/{_q(template_id)}",
                                json_body={"revision": int(revision or 0), "template": doc})

    async def delete_template(self, template_id: str) -> None:
        await self._call("DELETE", f"/portrait-templates/{_q(template_id)}")

    async def set_default(self, template_id: str) -> Dict[str, Any]:
        return await self._call("PUT", "/portrait-templates-default", json_body={"id": template_id})

    async def import_templates(self, text: str) -> Dict[str, Any]:
        """An exported style file as new styles: {imported: [{id, name}], notes}. All or none."""
        return await self._call("POST", "/portrait-templates/import", content=text.encode("utf-8"),
                                timeout=SLOW_TIMEOUT)

    async def hub_styles(self) -> Dict[str, Any]:
        """The portrait styles in the content hubs: {items, problems}."""
        return await self._call("GET", "/hub/items?kind=style", root=True, timeout=SLOW_TIMEOUT)

    async def add_style(self, hub_id: str, version: int, source: str, again: bool = False) -> Dict[str, Any]:
        """A hub's style as one of the project's own: {styles: [{added_as, …}], notes}. Never made the default."""
        pick = {"id": hub_id, "version": version, "source": source, "name_taken": "beside" if again else "keep"}
        return await self._call("POST", "/hub/add", json_body={"styles": [pick], "characters": []}, timeout=SLOW_TIMEOUT)

    async def style_hub_item(self, template_id: str, about: Dict[str, Any], preview: bool = False) -> Any:
        """One of the project's own styles as a content hub item: its next version's file, or with `preview` every
        text that would go out, with nothing saved."""
        got = await self._call("POST", f"/portrait-templates/{_q(template_id)}/hub-item{'?preview=true' if preview else ''}",
                               json_body=about, timeout=SLOW_TIMEOUT, raw=not preview)
        return got if preview else got.content

    async def publish_hub_item(self, data: bytes) -> Dict[str, Any]:
        """An item's file into the hub on npc_maker's machine: the item as it is listed. Admins only (403)."""
        return await self._call("POST", "/hub/items", root=True, content=data, content_type="application/zip",
                                timeout=SLOW_TIMEOUT)

    async def style_job(self, description: str, look_for: str = "", name: str = "",
                        sources: Optional[List[Dict[str, Any]]] = None,
                        passages: Optional[List[Dict[str, Any]]] = None,
                        request_id: Optional[str] = None) -> Dict[str, Any]:
        """Make a style with AI: a job whose `result`, when done, is {draft, marks, passages} or {error,
        passages}. `sources`: up to 3 {name, data_b64} or {name, text}; `passages`: a retry's, read before."""
        body: Dict[str, Any] = {"description": description, "look_for": look_for, "name": name,
                                "sources": list(sources or [])}
        if passages is not None:
            body["passages"] = passages
        if request_id is not None:
            body["request_id"] = request_id
        return await self._call("POST", "/style-jobs", json_body=body, timeout=SLOW_TIMEOUT)

    async def job(self, job_id: str) -> Dict[str, Any]:
        return await self._call("GET", f"/jobs/{_q(job_id)}")

    async def candidates(self, npc_id: str) -> List[Dict[str, Any]]:
        return await self._call("GET", f"/npcs/{_q(npc_id)}/portrait-candidates") or []

    async def candidate_image(self, candidate_id: str) -> Tuple[bytes, str]:
        """The picture and its type. Anything but a PNG, JPEG or WebP is refused, as npc_maker never sends one."""
        r = await self._call("GET", f"/portrait-candidates/{_q(candidate_id)}", raw=True)
        kind = r.headers.get("content-type", "").split(";")[0].strip()
        if kind not in IMAGE_TYPES or not r.content:
            raise NpcDown(DOWN)
        return r.content, kind

    async def approve(self, candidate_id: str) -> Dict[str, Any]:
        """The candidate becomes its NPC's portrait; the NPC as it is now."""
        return await self._call("POST", f"/portrait-candidates/{_q(candidate_id)}/approve", json_body={},
                                timeout=SLOW_TIMEOUT)

    async def drop_candidate(self, candidate_id: str) -> None:
        await self._call("DELETE", f"/portrait-candidates/{_q(candidate_id)}")


def for_player(cur) -> NpcMaker:
    """The signed-in player's project on npc_maker, with their session's token (cards.NoProject without one)."""
    from services.cards import NoProject

    if not getattr(cur, "project", ""):
        raise NoProject("your account has no Whimsy project yet")
    session = getattr(cur, "session", "")
    if not session:
        return NpcMaker(cur.project)
    from whimsy_web.auth import token_source
    return NpcMaker(cur.project, token_source(session))


async def _sse(lines: AsyncIterator[str]) -> AsyncIterator[Dict[str, Any]]:
    """SSE lines → each event's data, parsed. Comments (keep-alives) and events without data are passed over."""
    data: List[str] = []
    async for line in lines:
        if line == "":
            if data:
                raw = "\n".join(data)
                try:
                    got = json.loads(raw)
                except ValueError:
                    got = {"progress": raw}
                if isinstance(got, dict):
                    yield got
            data = []
        elif line.startswith("data:"):
            value = line[5:]
            data.append(value[1:] if value.startswith(" ") else value)
