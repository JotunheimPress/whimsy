"""BFF: Create with AI (#62), for ui/creator.py.

Thin calls into ``main``'s ``/api/creators`` handlers. The steps that wait on the model
(add a source, the next question, an answer, generate) are ``@bff_stream`` relays of their
SSE: ``{"progress"}`` lines, then ``{"done", "interview"}`` or ``{"error"}``. The step runs
on the server on its own and saves itself: a cut stream or a closed page doesn't lose it
(``main._creator_stream``), and the page checks back while ``working`` is set.

**Characters on npc_maker** (NPC_MAKER_PLAN.md S-6): with the switch on and the player's project moved, a new
character interview (not from a world) is npc_maker's, its id prefixed ``npc-`` (``services/npc_creator.py``);
each method sends such an id there and answers in the same shapes. The page shows one thing more for them:
what the character is based on (``basis``, ``ui/basis.py``).

Holds nothing between calls (pytincture re-executes this module per call).
"""
from __future__ import annotations

from pytincture.dataclass import backend_for_frontend, bff_stream


def _err(exc) -> dict:
    return {"ok": False, "error": str(getattr(exc, "detail", exc))}


@backend_for_frontend
class Creator:
    def __init__(self, _user: dict = None) -> None:
        self._user = _user or {}

    async def _cur(self):
        from whimsy_web.auth import ctx_for

        return await ctx_for(self._user)

    async def _call(self, fn, *args):
        from fastapi import HTTPException

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            return {"ok": True, "data": await fn(*args, cur=cur)}
        except HTTPException as exc:
            return _err(exc)

    async def _relay(self, make):
        """A handler's SSE as items. `make(cur)` returns the StreamingResponse."""
        import json

        from fastapi import HTTPException

        cur = await self._cur()
        if cur is None:
            yield {"error": "not signed in"}
            return
        try:
            resp = await make(cur)
        except HTTPException as exc:
            yield {"error": str(exc.detail)}
            return
        body = resp.body_iterator
        buf = ""
        try:
            async for chunk in body:
                buf += chunk if isinstance(chunk, str) else chunk.decode()
                while "\n\n" in buf:
                    event, buf = buf.split("\n\n", 1)
                    for line in event.splitlines():
                        if line.startswith("data: "):
                            yield json.loads(line[6:])
        finally:
            await body.aclose()

    async def _npc(self, fn):
        """`fn(npc_maker client, cur)` for an interview on npc_maker, answered as `_call` answers."""
        from services import npc_client
        from whimsy_web.present import npc_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            return {"ok": True, "data": await fn(npc_client.for_player(cur), cur)}
        except Exception as exc:  # noqa: BLE001 - npc_maker's or narrative_engine's answer, else re-raised
            if (failed := npc_failure(exc)) is None:
                raise
            return failed

    async def _npc_relay(self, make):
        """An npc_maker step's events as items (services/npc_creator.relay)."""
        from services import npc_client, npc_creator
        from whimsy_web.present import npc_failure

        cur = await self._cur()
        if cur is None:
            yield {"error": "not signed in"}
            return
        try:
            npc = npc_client.for_player(cur)
        except Exception as exc:  # noqa: BLE001
            if (failed := npc_failure(exc)) is None:
                raise
            yield {"error": failed["error"]}
            return
        async for ev in npc_creator.relay(make(npc)):
            yield ev

    # --- the list -------------------------------------------------------------------
    async def overview(self) -> dict:
        """What can be made, and the interviews so far (npc_maker's too, once the project has moved). A story being
        set up step by step isn't one of them: it has its own page, and Play lists it (`Shell.shell`)."""
        import main
        from services import npc_creator

        kinds = await self._call(main.creator_kinds)
        if not kinds.get("ok"):
            return kinds
        mine = (await self._call(main.list_interviews)).get("data") or []
        cur = await self._cur()
        if cur is not None and npc_creator.available(cur):
            got = await self._npc(lambda npc, cur: npc.interviews())
            if got.get("ok"):                       # npc_maker down: Whimsy's own still list
                mine = sorted(mine + npc_creator.mark_all(got["data"]),
                              key=lambda i: str(i.get("updated_at") or ""), reverse=True)
        return {"ok": True, "kinds": kinds["data"], "interviews": [i for i in mine if not i.get("steps")]}

    async def start(self, kind: str, title: str = "", world_id: str = "") -> dict:
        import main
        from models.schema import InterviewStart
        from services import npc_creator

        cur = await self._cur()
        if cur is not None and npc_creator.wanted(cur, kind or "", world_id or ""):
            async def go(npc, cur):
                return npc_creator.mark(await npc.start_interview("character", title or ""))
            return await self._npc(go)
        return await self._call(main.start_interview, InterviewStart(kind=kind or "", title=title or "",
                                                                     world_id=world_id or ""))

    async def get(self, iid: str) -> dict:
        import main
        from services import npc_creator

        if npc_creator.is_npc(iid):
            async def go(npc, cur):
                return npc_creator.mark(await npc.interview(npc_creator.bare(iid)))
            return await self._npc(go)
        return await self._call(main.get_interview, iid or "")

    async def delete(self, iid: str) -> dict:
        import main
        from services import npc_creator

        if npc_creator.is_npc(iid):
            async def go(npc, cur):
                await npc.delete_interview(npc_creator.bare(iid))
                return {"ok": True}
            return await self._npc(go)
        return await self._call(main.delete_interview, iid or "")

    # --- the interview --------------------------------------------------------------
    @bff_stream()
    async def begin(self, iid: str):
        import main
        from services import npc_creator

        if npc_creator.is_npc(iid):
            async for ev in self._npc_relay(lambda npc: npc.next(npc_creator.bare(iid))):
                yield ev
            return
        async for ev in self._relay(lambda cur: main.begin_interview(iid or "", cur=cur)):
            yield ev

    @bff_stream()
    async def answer(self, iid: str, text: str = "", action: str = "answer"):
        import main
        from models.schema import InterviewAnswer
        from services import npc_creator

        if npc_creator.is_npc(iid):
            async for ev in self._npc_relay(lambda npc: npc.answer(npc_creator.bare(iid), text or "", action or "answer")):
                yield ev
            return

        req = InterviewAnswer(text=text or "", action=action or "answer")
        async for ev in self._relay(lambda cur: main.answer_interview(iid or "", req, cur=cur)):
            yield ev

    @bff_stream()
    async def add_source(self, iid: str, name: str, data_b64: str, step: str = ""):
        import main
        from models.schema import InterviewSourceUpload
        from services import npc_creator

        if npc_creator.is_npc(iid):
            async for ev in self._npc_relay(lambda npc: npc.add_source(npc_creator.bare(iid), name or "source.txt",
                                                                     data_b64 or "")):
                yield ev
            return

        req = InterviewSourceUpload(name=name or "source.txt", data_b64=data_b64 or "", step=step or "")
        async for ev in self._relay(lambda cur: main.add_interview_source(iid or "", req, cur=cur)):
            yield ev

    @bff_stream()
    async def generate(self, iid: str):
        import main
        from services import npc_creator

        if npc_creator.is_npc(iid):
            async for ev in self._npc_relay(lambda npc: npc.generate(npc_creator.bare(iid))):
                yield ev
            return
        async for ev in self._relay(lambda cur: main.generate_interview(iid or "", cur=cur)):
            yield ev

    # --- a story, step by step (services/creator_story.py) ---------------------------
    async def suggest(self, iid: str, step: str) -> dict:
        """Three ideas for a step: `data.ideas`, each `{label, set}`. Nothing is saved until one is picked."""
        import main

        return await self._call(main.suggest_for_step, iid or "", step or "")

    async def use(self, iid: str, step: str, values: dict) -> dict:
        """The idea picked."""
        import main
        from models.schema import InterviewIdea

        return await self._call(main.use_idea, iid or "", step or "", InterviewIdea(values=values or {}))

    @bff_stream()
    async def fill(self, iid: str, step: str):
        """Write it for me: the step's open fields."""
        import main

        async for ev in self._relay(lambda cur: main.fill_step(iid or "", step or "", cur=cur)):
            yield ev

    async def stop(self, iid: str) -> dict:
        """Stop the AI's help with a step."""
        import main

        return await self._call(main.stop_step, iid or "")

    async def edit(self, iid: str, key: str, value: str | list | None = None) -> dict:
        import main
        from models.schema import InterviewEdit
        from services import npc_creator

        if npc_creator.is_npc(iid):
            async def go(npc, cur):
                return npc_creator.mark(await npc.edit_aspect(npc_creator.bare(iid), key or "", value))
            return await self._npc(go)

        return await self._call(main.edit_interview_aspect, iid or "", key or "", InterviewEdit(value=value))

    async def basis(self, iid: str, basis: str, work: str = "", moment: str = "", changes: str = "") -> dict:
        """What the character is based on, until it is generated: npc_maker's interviews only."""
        from services import npc_creator

        if not npc_creator.is_npc(iid):
            return {"ok": False, "error": "This one can't be based on someone else's story."}

        async def go(npc, cur):
            return npc_creator.mark(await npc.set_basis(npc_creator.bare(iid), basis or "", work or "", moment or "",
                                                        changes or ""))
        return await self._npc(go)

    async def do_import(self, iid: str) -> dict:
        import main
        from services import npc_creator

        if npc_creator.is_npc(iid):
            async def go(npc, cur):
                view = npc_creator.mark(await npc.import_(npc_creator.bare(iid)))
                made = dict(view.get("imported") or {})
                if made.get("card_id") and not await npc_creator.seen(cur, made["card_id"]):
                    made.pop("open", None)          # not in narrative_engine yet: "Imported: <name>." instead
                    made["note"] = "It may take a moment to show everywhere."
                return {**view, "imported": made or view.get("imported")}
            return await self._npc(go)

        return await self._call(main.import_interview, iid or "")

    async def files(self, iid: str) -> dict:
        import main
        from services import npc_creator

        if npc_creator.is_npc(iid):
            return {"ok": False, "error": "This one was made by the character maker; export the character from "
                                          "the Studio instead."}

        return await self._call(main.interview_files, iid or "")
