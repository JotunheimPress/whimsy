"""BFF: one chat — open it, stream replies, swipe, edit, delete, resend, clear, sweep, and (roleplay)
narrator events, Continue, drafts of the user's reply, suggestions and the chat's options.

Chats play in narrative_engine (WHIMSY_SERVICES_PLAN.md S-7): every method is a call to its `…/chats`
routes in the player's project, and `services/chat_view.py` maps the answers to the page's names (D-30).
Generation, swipes, mood, the relationship, memory folding and the idle sweep are narrative_engine's.

``send``, ``narrate`` and ``draft`` are ``@bff_stream`` relays of its streams (`campaign_view.relay`):
tokens, `retry` (the shown text starts again), then ``done`` or ``error``, with a ping every 10 s of silence.
Stopping in the browser closes the generator, which closes the request, and narrative_engine saves nothing
of a turn it didn't finish.

Holds nothing between calls (pytincture re-executes this module per call).
"""
from __future__ import annotations

from pytincture.dataclass import backend_for_frontend, bff_stream

SIGNED_OUT = {"ok": False, "error": "not signed in", "signed_out": True}


def _failed(exc) -> dict:
    """narrative_engine's refusal or absence as `{"ok": False, …}` (`gone` for a 404); else re-raised."""
    from services.ne_client import Refused
    from whimsy_web.present import ne_failure

    failed = ne_failure(exc)
    if failed is None:
        raise exc
    if isinstance(exc, Refused) and exc.status == 404:
        failed["gone"] = True
    return failed


@backend_for_frontend
class Chat:
    def __init__(self, _user: dict = None) -> None:
        self._user = _user or {}

    async def _cur(self):
        from whimsy_web.auth import ctx_for

        return await ctx_for(self._user)

    async def _client(self):
        """(cur, narrative_engine client) or (None, an error dict)."""
        from services import campaign_view

        cur = await self._cur()
        if cur is None:
            return None, SIGNED_OUT
        try:
            return cur, campaign_view.ne(cur)
        except Exception as exc:  # noqa: BLE001
            return None, _failed(exc)

    async def open(self, session_id: str) -> dict:
        """The chat plus everything the chat view shows around it."""
        import asyncio

        from services import cards, catalog, chat_view
        from services.card_fields import SCENE_BEATS
        from whimsy_web.present import has_portrait, preset_beats, scene_beats, starters, tagline

        cur, client = await self._client()
        if cur is None:
            return client
        try:
            chat = await client.get_chat(session_id or "")
            scenario = chat_view.is_scenario(chat)
            card, persona, preset = await asyncio.gather(
                cards.get(cur, chat.get("template_id") or ""),
                catalog.persona(cur, chat.get("player_id") or ""),
                catalog.preset(cur, chat["scenario_id"]) if chat.get("scenario_id") else _none())
            if card is None:
                return {"ok": False, "error": "this chat's character was deleted", "gone": True}
            pairing = None if scenario else await client.get_pairing(card.id, chat.get("player_id") or "")
        except Exception as exc:  # noqa: BLE001
            failed = _failed(exc)
            if failed.get("gone"):
                failed["error"] = "that chat no longer exists"
            return failed
        rel = chat.get("relationship_summary") if scenario else chat_view.relationship(pairing)
        return {
            "ok": True,
            "session": chat_view.session(chat),
            "card": {
                "id": card.id, "name": card.name, "tagline": tagline(card),
                "has_portrait": has_portrait(card), "updated_at": card.updated_at,
                "starters": starters(card),
            },
            # The scene buttons: built-in ones, the card's own, then its scenario's.
            "beats": [dict(b, target="narrator", fill=False) for b in SCENE_BEATS]
            + _known_beat(card, preset)
            + [dict(b, id=f"card{i}", icon="mdi-star-outline") for i, b in enumerate(scene_beats(card))]
            + [dict(b, id=f"scen{i}", icon="mdi-map-marker-star-outline")
               for i, b in enumerate(preset_beats(preset) if preset else [])],
            "persona": {"id": persona.id, "name": persona.name, "has_portrait": bool(persona.image)}
            if persona else {"id": chat.get("player_id") or "", "name": "You", "has_portrait": False},
            "relationship": rel,
            "scenario": scenario,
            "memories": len(((pairing or {}).get("memory") or {}).get("facts") or []),
        }

    @bff_stream()
    async def send(self, session_id: str, text: str, regenerate: bool = False, cont: bool = False,
                   direction: str = ""):
        """A chat turn. ``cont``: roleplay Continue — she goes on with no new message. ``direction``: the
        user's note on how this reply (Continue, Another take) should go; it steers the prompt and is never
        saved."""
        async for ev in self._stream("chat_turn", {"text": text or "", "regenerate": bool(regenerate),
                                                   "continue_turn": bool(cont), "direction": direction or ""},
                                     session_id):
            yield ev

    @bff_stream()
    async def narrate(self, session_id: str, direction: str = "", replace: bool = False):
        """A neutral narrator event, saved into the chat (roleplay only)."""
        async for ev in self._stream("chat_narrate", {"direction": direction or "", "replace": bool(replace)},
                                     session_id):
            yield ev

    @bff_stream()
    async def draft(self, session_id: str, direction: str = ""):
        """{{user}}'s next message written for the composer; not saved (roleplay only)."""
        async for ev in self._stream("chat_draft", {"direction": direction or ""}, session_id):
            yield ev

    async def _stream(self, op: str, body: dict, session_id: str):
        from services import campaign_view

        cur, client = await self._client()
        if cur is None:
            yield {"error": client["error"]}
            return
        async for ev in campaign_view.pinged(campaign_view.relay(getattr(client, op)(session_id or "", body))):
            yield ev

    async def set_options(self, session_id: str, allow_side_characters: bool | None = None,
                          style: str | None = None, suggest_actions: bool | None = None,
                          guard_user: bool | None = None, reply_length: str | None = None) -> dict:
        """Per-chat options from the roleplay bar: side characters, the writing style ("chat" | "story"),
        suggested actions, the guard on {{user}}'s character and the reply length ("" is the card's own).
        Any may be left out (None) to keep it."""
        given = {"allow_side_characters": allow_side_characters, "style": style,
                 "suggest_actions": suggest_actions, "guard_user": guard_user, "reply_length": reply_length}
        body = {k: (v if k in ("style", "reply_length") else bool(v)) for k, v in given.items() if v is not None}
        return await self._call(lambda c: c.change_chat_options(session_id or "", body))

    async def swipe(self, session_id: str, index: int) -> dict:
        """Show stored alternate ``index`` of the last reply."""
        r = await self._call(lambda c: c.swipe_chat(session_id or "", {"swipe_index": int(index)}))
        return {"ok": True} if r.get("ok") else r

    async def edit(self, session_id: str, message_id: str, content: str) -> dict:
        return await self._call(lambda c: c.edit_chat_message(session_id or "", message_id or "",
                                                              {"content": content or ""}))

    async def delete(self, session_id: str, message_id: str) -> dict:
        return await self._call(lambda c: c.delete_chat_message(session_id or "", message_id or ""))

    async def truncate_after(self, session_id: str, message_id: str) -> dict:
        return await self._call(lambda c: c.truncate_chat(session_id or "", message_id or ""))

    async def clear(self, session_id: str) -> dict:
        r = await self._call(lambda c: c.clear_chat(session_id or ""))
        return {"ok": True} if r.get("ok") else r

    async def suggest(self, session_id: str) -> dict:
        """A few things {{user}} could do next, for the chips above the composer (#12)."""
        return await self._call(lambda c: c.chat_suggest(session_id or ""))

    async def sweep(self, session_id: str) -> dict:
        """The idle trigger: fold a finished chat into long-term memory (idempotent)."""
        return await self._call(lambda c: c.sweep_chat(session_id or ""))

    async def _call(self, call) -> dict:
        cur, client = await self._client()
        if cur is None:
            return client
        try:
            result = await call(client)
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, **(result if isinstance(result, dict) else {})}


async def _none():
    return None


def _known_beat(card, preset=None) -> list:
    """With people on the card (or its scenario), a button that brings one of them in (#28).
    Which one is the narrator's choice: the narrator lists them, shuffled."""
    from services.card_fields import card_people, clean_people

    if not (card_people(card) or (preset and clean_people(preset.people))):
        return []
    first = (card.name or "").split()[0] if (card.name or "").strip() else "Companion"
    return [{"id": "known", "label": f"Someone {first} knows", "icon": "mdi-account-heart-outline",
             "side": True, "target": "narrator", "fill": False,
             "direction": (f"Someone from {card.name}'s life arrives: whichever of the people in "
                           f"{card.name}'s life fits this moment best. They say something.")}]
