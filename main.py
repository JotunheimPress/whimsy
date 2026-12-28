"""Whimsy's own handlers: the signed-in player's context, and Create with AI.

Whimsy is a frontend over narrative_engine (WHIMSY_SERVICES_PLAN.md): narrative_engine keeps every character,
persona, world, scenario, campaign and chat, and plays every turn; jp-auth keeps the accounts (whimsy_web/auth.py);
npc_maker keeps the characters of a moved project. What is left here (S-12):

- `Ctx`: the player, their narrative_engine project and web session, and `data/u/<account id>/`, which holds
  only Create with AI's interviews (`creators/`) and uploads in progress.
- One KoboldCPP client, for Create with AI and the Studio's card converter (D-6).
- Create with AI's handlers (services/creator.py, services/creator_kinds.py), which the Creator BFF calls
  directly with the player's `Ctx`. Their paths name them; nothing serves them.
"""
from __future__ import annotations

import asyncio
import json
import os
from dataclasses import dataclass
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse

from models.schema import (InterviewAnswer, InterviewEdit, InterviewIdea, InterviewSourceUpload, InterviewStart,
                           InterviewTurn, User)
from services import creator, creator_kinds, creator_story  # noqa: F401 - registers the kinds (#63)
from services.kobold import KoboldClient

BASE = Path(__file__).parent
# WHIMSY_DATA_DIR points a dev or test instance at a throwaway library. Unset in the
# container, where data/ is the mounted volume.
DATA = Path(os.environ.get("WHIMSY_DATA_DIR") or (BASE / "data"))
AUTH = DATA / "auth"
UROOT = DATA / "u"                       # per-player folders: data/u/<account id>/creators/, uploads
for d in (AUTH, UROOT):
    d.mkdir(parents=True, exist_ok=True)

KOBOLD_URL = os.environ.get("KOBOLD_URL", "http://koboldcpp:5001")
kobold = KoboldClient(KOBOLD_URL)

# Not served: the page's BFFs call the handlers below directly. The decorators name each one.
app = FastAPI(title="Whimsy")


@dataclass
class Ctx:
    """Per-request handle to the signed-in player."""
    user: User
    root: Path                   # data/u/<account id>/: uploads in progress
    creators: Path               # Create with AI interviews (#62, services/creator.py)
    project: str = ""            # the player's narrative_engine project (whimsy_web/auth.py); "" in tests
    session: str = ""            # their web session's id hash (whimsy_web/auth.py); "" in tests


def _ctx_for(user: User, project: str = "", session: str = "") -> Ctx:
    root = UROOT / user.id
    (root / "creators").mkdir(parents=True, exist_ok=True)
    return Ctx(user, root, root / "creators", project, session)


async def current_user(request: Request) -> User:
    """main.app isn't served: the page signs players in through jp-auth (whimsy_web/auth.py)."""
    raise HTTPException(401, "sign in through the page")


async def get_ctx(user: User = Depends(current_user)) -> Ctx:
    return _ctx_for(user)


@app.on_event("shutdown")
async def _shutdown():
    await kobold.close()


# --------------------------------------------------------------------------
# Streams
# --------------------------------------------------------------------------
def _sse(obj: dict) -> str:
    return f"data: {json.dumps(obj)}\n\n"


# Seconds of silence before a stream sends a keep-alive. Must stay well under
# pytincture's BFF_STREAM_IDLE_TIMEOUT_SECONDS (30 s default), which closes a quiet stream.
STREAM_KEEPALIVE_S = 10.0


async def _keepalive(turn):
    """``turn()`` with a keep-alive. After the last token, a chat turn still runs model calls
    (emotion, relationship activity) and sends nothing until ``done``, and a long prompt
    can sit silent before the first token. In a long chat that took over 30 s, pytincture's
    BFF_STREAM_IDLE_TIMEOUT_SECONDS closed the stream, which cancelled the turn before it
    was saved — the reply had streamed in full and then vanished on reload. A ``ping``
    every few seconds of silence keeps the stream open; every client ignores it."""
    q: asyncio.Queue = asyncio.Queue()
    end = object()

    async def pump():
        try:
            async for item in turn():
                await q.put(item)
        finally:
            await q.put(end)

    task = asyncio.create_task(pump())
    try:
        while True:
            try:
                item = await asyncio.wait_for(q.get(), STREAM_KEEPALIVE_S)
            except asyncio.TimeoutError:
                yield _sse({"ping": True})
                continue
            if item is end:
                break
            yield item
        await task                    # surface an exception from the turn
    finally:
        # Client gone (Stop, closed tab): cancel the turn — "Stop" means it is not saved.
        if not task.done():
            task.cancel()


# --------------------------------------------------------------------------
# Create with AI (#62): a guided interview that ends in an import into narrative_engine
# (services/creator.py). The kinds (characters, worlds, campaigns) register there.
# --------------------------------------------------------------------------
_creator_locks: dict[str, asyncio.Lock] = {}


def _interview(cur: Ctx, iid: str):
    try:
        iv = creator.load(cur.creators, iid)
    except creator.CreatorError as exc:
        raise HTTPException(400, str(exc))
    if iv is None:
        raise HTTPException(404, "that interview isn't here any more")
    return iv


def _interview_view(iv) -> dict:
    kind = creator.KINDS.get(iv.kind)
    return {**iv.model_dump(exclude={"result"}),
            "kind_label": kind.label if kind else iv.kind,
            "aspect_list": [a.model_dump() for a in (kind.aspects if kind else [])],
            "review": creator.review(iv) if iv.status in ("generated", "imported") and kind else None,
            "imported": (iv.result or {}).get("imported"),
            **(kind.ready(iv) if kind and kind.ready else {})}


_creator_tasks: set = set()                    # strong refs: the loop keeps only weak ones
_step_tasks: dict[str, asyncio.Task] = {}      # a story's help from the AI, one at a time, for Stop


def _creator_stream(cur: Ctx, iid: str, work, live: bool = False):
    """Run `work(iv, progress)` on the interview as a background task, relayed as SSE:
    {"progress"} lines, then {"done", "interview"} or {"error"}.

    The task saves the interview itself, so a step outlives the stream: pytincture closes a
    stream after BFF_STREAM_MAX_SECONDS, and a long document's reading once ran past it and
    was lost (2026-11-12). While it runs, the stored interview says what it's doing
    (`working`), so a reloaded page shows it and checks back. A failed step puts the
    interview back exactly as it was.

    `live`: the user goes on typing meanwhile (a story's steps), so nothing is saved from a copy read before the
    work: the marker goes on the interview as it is, and `work` returns one it read again at the end."""
    lock = _creator_locks.setdefault(f"{cur.user.id}:{iid}", asyncio.Lock())
    sent: list = []

    async def progress(text: str) -> None:
        sent.append(text)

    async def run():
        async with lock:
            iv = _interview(cur, iid)               # holding the lock: any `working` is stale
            iv.working = ""
            before = iv.model_copy(deep=True)       # a failed step puts this back as it was
            marker = iv.model_copy(deep=True)
            marker.working = "Working"
            creator.save(cur.creators, marker, touch=False)

            async def mark(text: str) -> None:
                await progress(text)
                now = _interview(cur, iid) if live else marker
                now.working = text
                creator.save(cur.creators, now, touch=False)
            try:
                out = await work(iv, mark)
            except BaseException:
                if live:                            # gone (deleted meanwhile): nothing to put back
                    before = creator.load(cur.creators, iid)
                if before is not None:
                    before.working = ""
                    creator.save(cur.creators, before, touch=False)
                raise
            out.working = ""
            return creator.save(cur.creators, out)

    async def _turn():
        task = asyncio.ensure_future(run())
        _creator_tasks.add(task)
        if live:
            _step_tasks[f"{cur.user.id}:{iid}"] = task
        task.add_done_callback(_creator_tasks.discard)
        while not task.done():
            await asyncio.wait({task}, timeout=0.25)
            while sent:
                yield _sse({"progress": sent.pop(0)})
        if task.cancelled():                    # Stop
            yield _sse({"error": STOPPED})
            return
        try:
            iv = task.result()
        except (creator.CreatorError, HTTPException) as exc:
            yield _sse({"error": str(getattr(exc, "detail", exc))})
            return
        except Exception as exc:  # noqa: BLE001 — a model or importer failure: nothing saved
            yield _sse({"error": f"that didn't work: {exc}"})
            return
        yield _sse({"done": True, "interview": _interview_view(iv)})
    return StreamingResponse(_keepalive(_turn), media_type="text/event-stream")


@app.get("/api/creators/kinds")
async def creator_kinds(cur: Ctx = Depends(get_ctx)):
    """What Create with AI can make (#63–#65 add the kinds)."""
    return [{"name": k.name, "label": k.label, "aspects": len(k.aspects), "needs_world": k.needs_world,
             "required": sum(a.required for a in k.aspects)}
            for k in creator.KINDS.values() if not k.steps]       # a story has its own page


@app.get("/api/creators")
async def list_interviews(cur: Ctx = Depends(get_ctx)):
    return [{"id": iv.id, "kind": iv.kind, "title": iv.title, "status": iv.status, "updated_at": iv.updated_at,
             "steps": bool(getattr(creator.KINDS.get(iv.kind), "steps", None)),
             "answered": sum(1 for st in iv.aspects.values() if st.status != "open"),
             "aspects": len(iv.aspects)} for iv in creator.list_all(cur.creators)]


@app.post("/api/creators")
async def start_interview(req: InterviewStart, cur: Ctx = Depends(get_ctx)):
    """A new interview: its opening line. Add sources next, if any, then ask the first question."""
    try:
        iv = creator.start(req.kind, req.title)
    except creator.CreatorError as exc:
        raise HTTPException(400, str(exc))
    if creator.KINDS[req.kind].needs_world and not req.world_id:
        raise HTTPException(400, "pick the world it happens in first")
    if req.world_id:                             # the world and personas are narrative_engine's (S-9)
        from services import cards, catalog
        try:
            world = await catalog.world_whole(cur, req.world_id)
            if world is None:
                raise HTTPException(404, "world not found")
            card_names = {c["id"]: c["name"] for c in await cards.names(cur)}
            about = _world_about(world, [card_names[c] for c in world.cast if card_names.get(c)])
            if creator.KINDS[req.kind].needs_world:     # a campaign: who the user could play (#65)
                names = [p.name for p in await catalog.personas(cur)]
                about += "\nThe user's player characters: " + (", ".join(names) if names else "none yet")
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001 - narrative_engine's answer, else re-raised
            from whimsy_web.present import ne_failure
            if (failed := ne_failure(exc)) is None:
                raise
            raise HTTPException(503 if failed.get("service_down") else 400, failed["error"])
        iv.context = {"world_id": world.id, "about": about}
        iv.turns[0].text += f" It will be part of {world.name}."
    return _interview_view(creator.save(cur.creators, iv))


def _world_about(world, cast: list) -> str:
    """A world in a few lines for a Create with AI prompt (#63): its rules, who is in it (`cast`, their names),
    and its lore by title. Hidden lore is named, not quoted, so a new character can be tied to it."""
    lore = [f"{e.name or e.id} ({e.visibility})" for e in world.lore if e.enabled][:30]
    parts = [f"World: {world.name}"]
    if world.description:
        parts.append(world.description[:400])
    if world.rules:
        parts.append(f"How it works: {world.rules[:600]}")
    if cast:
        parts.append("Its characters: " + ", ".join(cast[:30]))
    if lore:
        parts.append("Its lore: " + "; ".join(lore))
    return "\n".join(parts)


@app.get("/api/creators/{iid}")
async def get_interview(iid: str, cur: Ctx = Depends(get_ctx)):
    iv = _interview(cur, iid)
    lock = _creator_locks.get(f"{cur.user.id}:{iid}")
    if iv.working and not (lock and lock.locked()):
        iv.working = ""                          # left over from a restart: nothing is running
    return _interview_view(iv)


@app.delete("/api/creators/{iid}")
async def delete_interview(iid: str, cur: Ctx = Depends(get_ctx)):
    try:
        return {"ok": creator.delete(cur.creators, iid)}
    except creator.CreatorError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/creators/{iid}/sources")
async def add_interview_source(iid: str, req: InterviewSourceUpload, cur: Ctx = Depends(get_ctx)):
    """A source document: read, digested by aspect, and used to fill what it settles. SSE."""
    stepped = bool(creator.kind_of(_interview(cur, iid)).steps)

    async def work(iv, progress):
        if iv.status != "asking" and iv.status != "offered":
            raise creator.CreatorError("this one is already generated")
        src = creator.add_source(cur.creators, iv, req.name, req.data_b64)
        await creator.digest(kobold, cur.creators, iv, src, progress)
        await progress("Filling in what your sources settle")
        kind = creator.kind_of(iv)
        if not stepped:
            filled = await creator.fill_from_sources(kobold, iv)
        else:                                   # only the step it was added on; the notes stay for the others
            filled = await creator.fill_from_sources(kobold, iv, req.step) if req.step in kind.steps else []
        names = ", ".join(kind.aspect(k).label.lower() for k in filled)
        read = f"I read {src.name}." + (f" It settles {names}." if names else
                                         " It doesn't settle anything on the list yet, but I'll keep it in mind.")
        if stepped:                             # no questions there: the page shows the step, and this line
            now = _interview(cur, iid)
            _still_open(now)
            now.sources.append(src)
            for a in creator.step_open(now, kind, req.step) if filled else []:
                if a.key in filled:             # not one the user typed meanwhile
                    now.aspects[a.key] = iv.aspects[a.key]
            now.turns.append(InterviewTurn(role="ai", text=read))
            return now
        return await creator.after_source(kobold, iv, kind, read)
    return _creator_stream(cur, iid, work, live=stepped)


@app.post("/api/creators/{iid}/next")
async def begin_interview(iid: str, cur: Ctx = Depends(get_ctx)):
    """Ask the next question (the first, after sources are added). SSE."""
    async def work(iv, progress):
        await progress("Thinking of a question")
        return await creator.advance(kobold, iv, creator.kind_of(iv))
    return _creator_stream(cur, iid, work)


@app.post("/api/creators/{iid}/answer")
async def answer_interview(iid: str, req: InterviewAnswer, cur: Ctx = Depends(get_ctx)):
    """An answer (or You decide, Skip, Go deeper, Generate), then the next question. SSE."""
    async def work(iv, progress):
        await progress("Noting that down" if req.action == "answer" else "One moment")
        iv = await creator.answer(kobold, iv, req.text, req.action)
        if req.action == "generate" or (req.text or "").strip() == creator.GENERATE_NOW:
            await progress("Filling the rest and generating")
            iv = await creator.generate(kobold, iv, cur)
        return iv
    return _creator_stream(cur, iid, work)


@app.put("/api/creators/{iid}/aspects/{key}")
async def edit_interview_aspect(iid: str, key: str, req: InterviewEdit, cur: Ctx = Depends(get_ctx)):
    """A hand edit from the draft panel: the value becomes yours (empty reopens it)."""
    iv = _interview(cur, iid)
    if iv.status in ("generated", "imported"):
        raise HTTPException(400, "this one is already generated")
    try:
        creator.edit(iv, key, req.value)
    except creator.CreatorError as exc:
        raise HTTPException(400, str(exc))
    return _interview_view(creator.save(cur.creators, iv))


STOPPED = "stopped"


def _still_open(iv) -> None:
    if iv.status in ("generated", "imported"):
        raise HTTPException(400, "this one is already generated")


@app.post("/api/creators/{iid}/steps/{step}/ideas")
async def suggest_for_step(iid: str, step: str, cur: Ctx = Depends(get_ctx)):
    """Three ideas for a step (a kind with steps). Saves nothing."""
    iv = _interview(cur, iid)
    _still_open(iv)
    task = _step_tasks[f"{cur.user.id}:{iid}"] = asyncio.ensure_future(creator.suggest(kobold, iv, step))
    await asyncio.wait({task})
    if task.cancelled():
        raise HTTPException(400, STOPPED)
    try:
        return {"ideas": task.result()}
    except creator.CreatorError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/creators/{iid}/stop")
async def stop_step(iid: str, cur: Ctx = Depends(get_ctx)):
    """Stop the AI's help with a step: nothing it was writing is kept, everything typed is."""
    task = _step_tasks.pop(f"{cur.user.id}:{iid}", None)
    return {"ok": bool(task and task.cancel())}


@app.put("/api/creators/{iid}/steps/{step}")
async def use_idea(iid: str, step: str, req: InterviewIdea, cur: Ctx = Depends(get_ctx)):
    """An idea picked: its values, as the AI's. What the user typed stays."""
    iv = _interview(cur, iid)
    _still_open(iv)
    try:
        creator.use(iv, step, req.values)
    except creator.CreatorError as exc:
        raise HTTPException(400, str(exc))
    return _interview_view(creator.save(cur.creators, iv))


@app.post("/api/creators/{iid}/steps/{step}/fill")
async def fill_step(iid: str, step: str, cur: Ctx = Depends(get_ctx)):
    """Write it for me: the AI fills the step's open fields. SSE."""
    async def work(iv, progress):
        _still_open(iv)
        await progress("Thinking")
        values = await creator.fill(kobold, iv, step)
        now = _interview(cur, iid)              # with what the user typed meanwhile
        _still_open(now)
        creator.use(now, step, values, only_open=True)
        return now
    return _creator_stream(cur, iid, work, live=True)


@app.post("/api/creators/{iid}/generate")
async def generate_interview(iid: str, cur: Ctx = Depends(get_ctx)):
    """Stop asking: the AI fills what's open (marked), the draft becomes import files, and a
    dry run gives the review its warnings. SSE."""
    async def work(iv, progress):
        await progress("Filling the rest and generating")
        return await creator.generate(kobold, iv, cur)
    return _creator_stream(cur, iid, work)


@app.post("/api/creators/{iid}/import")
async def import_interview(iid: str, cur: Ctx = Depends(get_ctx)):
    """The generated files through the real importer; `imported.open` is where to edit the result.

    Under the interview's lock, read again inside it, so a second Import (a double click) waits and then answers
    the interview as imported instead of importing twice. A failed Import still saves the interview: what it made
    before failing (`files._made`, S-9) is reused by the next try instead of made again."""
    lock = _creator_locks.setdefault(f"{cur.user.id}:{iid}", asyncio.Lock())
    async with lock:
        iv = _interview(cur, iid)
        try:
            await (creator.play if creator.kind_of(iv).steps else creator.do_import)(iv, cur)
        except creator.CreatorError as exc:
            creator.save(cur.creators, iv)
            raise HTTPException(400, str(exc))
        return _interview_view(creator.save(cur.creators, iv))


@app.get("/api/creators/{iid}/files")
async def interview_files(iid: str, cur: Ctx = Depends(get_ctx)):
    """The generated import files, to download."""
    iv = _interview(cur, iid)
    if not (iv.result or {}).get("files"):
        raise HTTPException(400, "generate it first")
    return {"kind": iv.kind, "title": iv.title, "files": iv.result["files"]}


# --------------------------------------------------------------------------
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=7861)
