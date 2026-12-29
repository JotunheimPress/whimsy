"""BFF: the character Studio — load a card for editing, save it, duplicate it.

Cards are narrative_engine templates in the player's project (services/cards.py, WHIMSY_SERVICES_PLAN.md
S-4); the Studio still edits a ``CharacterCard`` (services/card_template.py maps it).

**Saving takes a whitelist.** The page sends only the fields it edits (``EDITABLE``); they
are applied onto the card as stored and the result validated by Whimsy's own
``CharacterCard`` model, then written over its template (``cards.save``, or ``cards.create``). So
spec fields this form does not show (V3 extras,
``extensions`` beyond Whimsy's starters) and anything a later feature adds survive a
save untouched — the classic editor got the same effect by round-tripping the whole card.

Holds nothing between calls.
"""
from __future__ import annotations

from pytincture.dataclass import backend_for_frontend, bff_stream

SEEN_WAIT_S = 8.0          # after a portrait is chosen, how long to wait for narrative_engine to show it (D-6)
SEEN_POLL_S = 1.0
CANDIDATE_URL = "/pmedia/portrait-candidates/{}"
# The card fields npc_maker's portrait prompt reads of an unsaved edit (its PromptAsk.card)
PROMPT_FIELDS = ("name", "pronouns", "creator_notes", "appearance", "personality")

# Card fields the Studio edits, by name. Anything else on the card is preserved.
EDITABLE = (
    "name", "nickname", "creator", "character_version", "creator_notes",
    "description", "personality", "scenario", "first_mes", "mes_example",
    "alternate_greetings", "system_prompt", "post_history_instructions",
    "pronouns", "tags", "power_dynamic", "social_acceptance", "appearance",
)


@backend_for_frontend
class Studio:
    def __init__(self, _user: dict = None) -> None:
        self._user = _user or {}

    async def _cur(self):
        from whimsy_web.auth import ctx_for

        return await ctx_for(self._user)

    # --- load / save -----------------------------------------------------------
    async def load(self, card_id: str = "") -> dict:
        """A card for editing (blank for a new one) plus the pickers' options."""
        from models.schema import CharacterCard
        from services import cards
        from services.card_fields import card_rating
        from whimsy_web.present import ne_failure, scene_beats, starters, writing
        from services.card_fields import card_people

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            card = await cards.get(cur, card_id) if card_id else CharacterCard(name="")
        except Exception as exc:  # noqa: BLE001 - narrative_engine's answer, else re-raised
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        if card is None:
            return {"ok": False, "error": "that character no longer exists"}
        data = card.model_dump(exclude={"image"})
        data["starters"] = starters(card)
        data["scene_beats"] = scene_beats(card)
        data["people"] = card_people(card)
        w = writing(card)
        data["w_reply_length"], data["w_start_style"] = w["reply_length"], w["start_style"]
        data["w_content_rating"] = card_rating(card)
        data["has_portrait"] = bool(card.image)
        from services import npc_looks, npc_move
        data["npc_maker"] = npc_move.on_npc_maker(cur.user.id, cur.project)   # Looks, portraits (PORTRAIT_PARITY S-2)
        data["can_draw"] = bool(card_id) and data["npc_maker"]
        data["look"] = npc_looks.look_of(card)
        return {"ok": True, "card": data, "is_new": not card_id}

    async def save(self, card_id: str, fields: dict, portrait: str = "",
                   remove_portrait: bool = False, starters: list | None = None,
                   lorebook: list | None = None, scene_beats: list | None = None,
                   import_source: dict | None = None, people: list | None = None,
                   portrait_after: str = "", look: dict | None = None) -> dict:
        """Apply the edited fields onto the stored card (or a new one) and save it.

        `portrait_after`: a portrait was chosen in npc_maker that narrative_engine hadn't shown yet, at that
        `updated_at` (use_portrait's `seen: false`). The save waits until it shows, up to SEEN_WAIT_S, so it can't
        write the old picture back; if it still hasn't, nothing is saved and the player is asked to try again."""
        from models.schema import CharacterBook, CharacterCard, LorebookEntry
        from pydantic import ValidationError
        from services import card_template, cards
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            stored = await cards.raw(cur, card_id) if card_id else None
            if stored is not None and portrait_after:
                import asyncio
                import time

                until = time.monotonic() + SEEN_WAIT_S
                while str(stored.get("updated_at") or "") == portrait_after and time.monotonic() < until:
                    await asyncio.sleep(SEEN_POLL_S)
                    stored = await cards.raw(cur, card_id) or stored
                if str(stored.get("updated_at") or "") == portrait_after:
                    return {"ok": False, "error": "The new portrait is still on its way. Save again in a moment."}
        except Exception as exc:  # noqa: BLE001
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        if card_id and stored is None:
            return {"ok": False, "error": "that character no longer exists"}
        base = card_template.from_template(stored) if stored is not None else CharacterCard()
        data = base.model_dump()
        for key in EDITABLE:
            if key in (fields or {}):
                data[key] = fields[key]
        if not str(data.get("name") or "").strip():
            return {"ok": False, "error": "a character needs a name", "field": "name"}
        if people is not None:
            from services.card_fields import clean_people

            if any(isinstance(p, dict) and not str(p.get("name") or "").strip()
                   and (str(p.get("relation") or "").strip() or str(p.get("about") or "").strip())
                   for p in people):
                return {"ok": False, "field": "people", "error": "each person needs a name"}
            ext = dict(data.get("extensions") or {})
            settings = dict(ext.get("whimsy") or {})
            settings["people"] = clean_people(people)
            ext["whimsy"] = settings
            data["extensions"] = ext
        if look is not None:                                # npc_maker's Looks (PORTRAIT_PARITY_PLAN.md S-2)
            from services.npc_looks import with_look

            data["extensions"] = with_look(data.get("extensions") or {}, look)
        if import_source and not card_id:
            # A converted file (#26): the original stays with the card, for reference.
            ext = dict(data.get("extensions") or {})
            settings = dict(ext.get("whimsy") or {})
            settings["import_source"] = {"file": str(import_source.get("file") or "")[:200],
                                         "text": str(import_source.get("text") or "")[:65536]}
            ext["whimsy"] = settings
            data["extensions"] = ext
        if starters is not None:
            ext = dict(data.get("extensions") or {})
            settings = dict(ext.get("whimsy") or {})
            settings["starters"] = [str(s).strip() for s in starters if str(s).strip()][:6]
            ext["whimsy"] = settings
            data["extensions"] = ext
        if "w_reply_length" in (fields or {}) or "w_start_style" in (fields or {}):
            from services.card_fields import REPLY_LENGTHS, STYLES

            ext = dict(data.get("extensions") or {})
            settings = dict(ext.get("whimsy") or {})
            w = dict(settings.get("writing") or {})
            length = str(fields.get("w_reply_length", w.get("reply_length", "")))
            start = str(fields.get("w_start_style", w.get("start_style", "chat")))
            if length not in REPLY_LENGTHS or start not in STYLES:
                return {"ok": False, "error": "unknown reply length or style", "field": "w_reply_length"}
            settings["writing"] = {"reply_length": length, "start_style": start}
            ext["whimsy"] = settings
            data["extensions"] = ext
        if "w_content_rating" in (fields or {}):
            from services.card_fields import CONTENT_RATINGS

            rating = str(fields["w_content_rating"] or "")
            if rating not in CONTENT_RATINGS:
                return {"ok": False, "error": "unknown content rating", "field": "w_content_rating"}
            ext = dict(data.get("extensions") or {})
            settings = {k: v for k, v in (ext.get("whimsy") or {}).items() if k != "content_rating"}
            if rating:
                settings["content_rating"] = rating
            if settings:
                ext["whimsy"] = settings
            else:
                ext.pop("whimsy", None)
            data["extensions"] = ext
        if scene_beats is not None:
            from services.card_fields import SCENE_BEAT_MAX

            ext = dict(data.get("extensions") or {})
            settings = dict(ext.get("whimsy") or {})
            from whimsy_web.present import clean_beats, half_beat

            if half_beat(scene_beats):
                return {"ok": False, "field": "scene_beats",
                        "error": "each scene button needs both a label and what happens"}
            settings["scene_beats"] = clean_beats(scene_beats)[:SCENE_BEAT_MAX]
            ext["whimsy"] = settings
            data["extensions"] = ext
        if lorebook is not None:
            try:
                entries = [LorebookEntry(**e).model_dump() for e in lorebook
                           if str(e.get("content") or "").strip() or e.get("keys")]
            except (ValidationError, TypeError) as exc:
                return {"ok": False, "error": f"lorebook: {exc}"}
            if entries:
                book = dict(data.get("character_book") or CharacterBook().model_dump())
                book["entries"] = entries
                book["name"] = book.get("name") or data["name"]
                data["character_book"] = book
            else:
                data["character_book"] = None
        if remove_portrait:
            data["image"] = None
        elif portrait:
            try:
                from whimsy_web.present import normalise_portrait

                data["image"] = normalise_portrait(portrait)
            except Exception as exc:  # noqa: BLE001 - an unreadable upload
                return {"ok": False, "error": f"that image could not be read ({exc})", "field": "portrait"}
        try:
            card = CharacterCard(**data)
        except ValidationError as exc:
            first = exc.errors()[0]
            return {"ok": False, "error": f"{'.'.join(map(str, first['loc']))}: {first['msg']}",
                    "field": str(first["loc"][0])}
        from datetime import datetime

        card.updated_at = datetime.now().isoformat()
        try:
            saved = await cards.save(cur, card, stored) if card_id else await cards.create(cur, card)
        except Exception as exc:  # noqa: BLE001
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        if saved is None:
            return {"ok": False, "error": "that character no longer exists"}
        return {"ok": True, "id": saved.id, "updated_at": saved.updated_at}

    @bff_stream()
    async def convert(self, text: str, filename: str = ""):
        """A character file that is not a standard card, rewritten by the model as an
        unsaved card for the Studio to open (#26). Yields ``{"progress": seconds}`` while
        the model works (30-90 s), then ``{"done": True, "card": …}`` or ``{"error": …}``."""
        import asyncio

        import main
        from services.card_fields import card_rating
        from whimsy_web.present import scene_beats, starters, writing
        from services import card_convert

        if await self._cur() is None:
            yield {"error": "not signed in"}
            return
        try:
            card_convert.prepare(text)              # too long or empty: say so at once
        except card_convert.ConvertError as exc:
            yield {"error": str(exc)}
            return
        task = asyncio.ensure_future(card_convert.convert(main.kobold, text, filename))
        waited = 0
        try:
            while not task.done():
                await asyncio.sleep(1)
                waited += 1
                if waited % 3 == 0:
                    yield {"progress": waited}
            card = task.result()
        except card_convert.ConvertError as exc:
            yield {"error": str(exc)}
            return
        except Exception as exc:  # noqa: BLE001 - the backend down, mostly
            yield {"error": f"the model could not be reached ({exc})"}
            return
        finally:
            if not task.done():
                task.cancel()                       # the page went away: stop the call
        source = card.extensions.get("whimsy", {}).pop("import_source", {})
        data = card.model_dump(exclude={"image"})
        data["starters"], data["scene_beats"] = starters(card), scene_beats(card)
        from services.card_fields import card_people

        data["people"] = card_people(card)
        w = writing(card)
        data["w_reply_length"], data["w_start_style"] = w["reply_length"], w["start_style"]
        data["w_content_rating"] = card_rating(card)
        data["has_portrait"] = False
        yield {"done": True, "card": data, "source": source}

    # --- portraits drawn by npc_maker (NPC_MAKER_PLAN.md S-5) -----------------------------------------------
    async def _npc_of(self, cur, card_id: str):
        """(npc_id, None), or (None, a failure) when the character is gone or narrative_engine can't say. A moved
        character has another id in npc_maker (D-22)."""
        from services import cards
        from services.ne_client import Refused
        from whimsy_web.present import ne_failure

        if not card_id:
            return None, {"ok": False, "error": "Save the character first."}
        try:
            return await cards.npc_id(cur, card_id), None
        except Refused as exc:
            if exc.status == 404:
                return None, {"ok": False, "error": "that character no longer exists"}
            return None, ne_failure(exc)
        except Exception as exc:  # noqa: BLE001
            if (failed := ne_failure(exc)) is None:
                raise
            return None, failed

    async def _maker(self, card_id: str, call, down: str = ""):
        """`call(client, npc_id)` for this character on npc_maker, as {"ok": True, "value": …} or a failure."""
        from services import npc_client
        from whimsy_web.present import PORTRAITS_DOWN, npc_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        npc_id = ""
        if card_id is not None:
            npc_id, failure = await self._npc_of(cur, card_id)
            if failure:
                return failure
        try:
            return {"ok": True, "value": await call(npc_client.for_player(cur), npc_id)}
        except Exception as exc:  # noqa: BLE001
            if (failed := npc_failure(exc, down or PORTRAITS_DOWN)) is None:
                raise
            return failed

    async def portrait_prompt(self, card_id: str, fields: dict, look: dict | None = None,
                              template_id: str = "") -> dict:
        """The prompt a portrait would be drawn from, of the form as it stands, in that style or the project's default
        (PORTRAIT_PARITY_PLAN.md S-3, as npc_maker's Studio): {ok, positive, negative}."""
        card = {k: str((fields or {}).get(k) or "") for k in PROMPT_FIELDS}
        r = await self._maker(card_id, lambda c, npc: c.prompt(npc, template_id or None, card=card, look=look or {}),
                              "The portrait style can't be read right now.")
        if not r["ok"]:
            return r
        v = r["value"] or {}
        return {"ok": True, "positive": str(v.get("positive") or ""), "negative": str(v.get("negative") or "")}

    async def draw_portraits(self, card_id: str, count: int = 2, prompt: str = "", request_id: str = "",
                             template_id: str = "") -> dict:
        """Start npc_maker drawing `count` (1–4) pictures of the saved character, queued behind whatever runs.
        `prompt`: the player's edit of the shown prompt, kept with the pictures; `request_id`: the same again is
        the same job; `template_id`: the portrait style, else the project's default. {ok, job_id, state, ahead}."""
        n = max(1, min(4, int(count or 2)))
        r = await self._maker(card_id, lambda c, npc: c.portrait_job(
            npc, n, prompt=(prompt or "").strip() or None, request_id=(request_id or "")[:100] or None,
            template_id=template_id or None))
        if not r["ok"]:
            return r
        job = r["value"] or {}
        return {"ok": True, "job_id": str(job.get("id") or ""), "state": str(job.get("state") or ""),
                "ahead": int(job.get("ahead") or 0)}

    async def portrait_job(self, card_id: str, job_id: str) -> dict:
        """How the drawing goes: {ok, state, progress, ahead, error, note, candidates: [{id, url}]}; `state` is
        npc_maker's (queued, running, done, failed, cancelled, lost)."""
        r = await self._maker(None, lambda c, _npc: c.job(job_id))
        if not r["ok"]:
            return r
        job = r["value"] or {}
        state = str(job.get("state") or "")
        error = str(job.get("error") or "")
        if state == "lost":
            error = "The picture maker restarted. Draw again."
        ids = [str(i) for i in job.get("candidate_ids") or []] if state == "done" else []
        return {"ok": True, "state": state, "progress": str(job.get("progress") or ""),
                "ahead": int(job.get("ahead") or 0), "error": error, "note": str(job.get("note") or ""),
                "candidates": [{"id": i, "url": CANDIDATE_URL.format(i)} for i in ids]}

    async def cancel_portraits(self, job_id: str) -> dict:
        """Stop a drawing: off the queue if it waits, interrupted if it draws. {ok, state}."""
        r = await self._maker(None, lambda c, _npc: c.cancel(job_id))
        return {"ok": True, "state": str((r["value"] or {}).get("state") or "")} if r["ok"] else r

    async def candidates(self, card_id: str) -> dict:
        """The character's pictures waiting to be chosen, newest first, as npc_maker keeps them until approved
        or thrown away: {ok, candidates: [{id, url, family, seed, approved_at, template_id}]}, `template_id`
        "draft" when drawn by a portrait style's Try it."""
        r = await self._maker(card_id, lambda c, npc: c.candidates(npc))
        if not r["ok"]:
            return r
        return {"ok": True, "candidates": [
            {"id": str(x.get("id") or ""), "url": CANDIDATE_URL.format(x.get("id")),
             "family": str(x.get("family") or ""), "seed": int(x.get("seed") or 0),
             "approved_at": x.get("approved_at") or None, "template_id": str(x.get("template_id") or "")}
            for x in (r["value"] or []) if isinstance(x, dict) and x.get("id")]}

    async def discard_portrait(self, candidate_id: str) -> dict:
        """Throw a picture away. {ok}."""
        r = await self._maker(None, lambda c, _npc: c.drop_candidate(candidate_id))
        return {"ok": True} if r["ok"] else r

    async def use_portrait(self, card_id: str, candidate_id: str) -> dict:
        """The chosen picture becomes the character's portrait. {ok, seen, updated_at}: `seen` once
        narrative_engine shows it (waited for up to SEEN_WAIT_S, D-6)."""
        import asyncio
        import time

        from services import cards, npc_client
        from whimsy_web.present import npc_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            before = await cards.raw(cur, card_id)
            if before is None:
                return {"ok": False, "error": "that character no longer exists"}
            await npc_client.for_player(cur).approve(candidate_id)
            until = time.monotonic() + SEEN_WAIT_S
            now = before
            while time.monotonic() < until:
                await asyncio.sleep(SEEN_POLL_S)
                now = await cards.raw(cur, card_id) or now
                if now.get("updated_at") != before.get("updated_at") and now.get("image"):
                    return {"ok": True, "seen": True, "updated_at": str(now.get("updated_at") or "")}
        except Exception as exc:  # noqa: BLE001
            if (failed := npc_failure(exc)) is None:
                raise
            return failed
        return {"ok": True, "seen": False, "updated_at": str(now.get("updated_at") or "")}

    async def duplicate(self, card_id: str) -> dict:
        """A full copy — portrait, lorebook — under a new id, named "(copy)"."""
        from services import card_template, cards
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            stored = await cards.raw(cur, card_id or "")
            if stored is None:
                return {"ok": False, "error": "that character no longer exists"}
            copy = card_template.from_template(stored)
            copy.name = f"{copy.name} (copy)"
            saved = await cards.create(cur, copy, stored)
        except Exception as exc:  # noqa: BLE001
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        return {"ok": True, "id": saved.id}
