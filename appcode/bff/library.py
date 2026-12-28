"""BFF: characters — the profile modal's data, starting a chat, deleting a card.

Cards are narrative_engine templates in the player's project (services/cards.py, WHIMSY_SERVICES_PLAN.md
S-4), and chats are its chats (S-7): the profile lists them and their relationship from there, and a new chat
is `POST …/chats`.

Holds nothing between calls (pytincture re-executes this module per call).
"""
from __future__ import annotations

from pytincture.dataclass import backend_for_frontend

NO_PERSONA = "Choose who you are first: open People → Personas and press Use on one, or create one."


@backend_for_frontend
class Library:
    def __init__(self, _user: dict = None) -> None:
        self._user = _user or {}

    async def _cur(self):
        from whimsy_web.auth import ctx_for

        return await ctx_for(self._user)

    async def profile(self, card_id: str) -> dict:
        """Everything the profile modal shows, for one character."""
        from services import campaign_view, card_fields, cards, catalog, chat_view
        from whimsy_web.present import has_portrait, ne_failure, starters, tagline

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            card = await cards.get(cur, card_id or "")
            if card is None:
                return {"ok": False, "error": "that character no longer exists"}
            personas, presets = await catalog.personas(cur), await catalog.presets(cur)
            persona = next((p for p in personas if p.is_default), None)
            chats = await chat_view.all_chats(cur, card.id)
            pairing = await campaign_view.ne(cur).get_pairing(card.id, persona.id) if persona else None
        except Exception as exc:  # noqa: BLE001 - narrative_engine's answer, else re-raised
            if (failed := ne_failure(exc)) is None:
                raise
            return failed

        def sub(text: str) -> str:
            return card_fields.substitute_macros(text or "", card.name,
                                                    persona.name if persona else "you")

        greetings = [sub(g) for g in [card.first_mes, *card.alternate_greetings]]
        # "Continue" means the conversation, not the newest chat: one that is only the greeting (started
        # and abandoned) must not hide an older real one behind it.
        talked = [r for r in chats if (r.get("messages") or 0) > 1]
        return {
            "ok": True,
            "card": {
                "id": card.id, "name": card.name, "tagline": tagline(card),
                "description": sub(card.description), "personality": sub(card.personality),
                "scenario": sub(card.scenario), "greetings": greetings,
                "tags": list(card.tags or []),
                "creator": card.creator, "starters": starters(card),
                "has_portrait": has_portrait(card),
                "updated_at": card.updated_at,
            },
            "chats": {"count": len(chats),
                      "latest_at": chats[0].get("updated_at", "") if chats else "",
                      "resume_id": talked[0]["id"] if talked else ""},
            # None when no persona is marked Use: starting a chat then asks for one.
            "persona": {"id": persona.id, "name": persona.name} if persona else None,
            "personas": [{"id": p.id, "name": p.name, "title": p.title} for p in personas],
            "presets": [{"id": p.id, "name": p.name, "character_id": p.character_id,
                         "persona_id": p.persona_id, "note": p.scenario_note} for p in presets],
            "relationship": chat_view.relationship(pairing),
        }

    async def start_chat(self, card_id: str, greeting_index: int = 0, persona_id: str = "",
                         preset_id: str = "", mode: str = "") -> dict:
        """A new chat in narrative_engine with the profile's choices. A scenario always makes a scenario chat
        (its own relationship): narrative_engine has no "continue" mode (D-32), so `mode` is ignored. With
        no persona given, the one in use."""
        from services import campaign_view, catalog
        from services.ne_client import Refused
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            player = persona_id or await catalog.default_id(cur)
            if not player:
                return {"ok": False, "error": NO_PERSONA, "no_persona": True}
            chat = await campaign_view.ne(cur).create_chat({
                "template_id": card_id or "", "player_id": player, "scenario_id": preset_id or "",
                "greeting_index": int(greeting_index or 0)})
        except Exception as exc:  # noqa: BLE001
            if isinstance(exc, Refused) and exc.code == "no-player":
                return {"ok": False, "error": NO_PERSONA, "no_persona": True}
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        return {"ok": True, "session_id": chat["id"]}

    async def membership(self, card_id: str) -> dict:
        """The worlds and scenarios a cast member belongs to, and every world with its
        scenarios to choose from (#90)."""
        from services import cards, catalog
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            missing = await cards.get(cur, card_id or "") is None
            all_worlds, all_presets = await catalog.worlds(cur), await catalog.presets(cur)
        except Exception as exc:  # noqa: BLE001
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        if missing:
            return {"ok": False, "error": "that cast member no longer exists"}
        scenarios = [sc for sc in all_presets if sc.world_id]
        worlds = [{"id": w.id, "name": w.name,
                   "scenarios": [{"id": sc.id, "name": sc.name, "at_start": card_id in sc.cast}
                                 for sc in scenarios if sc.world_id == w.id]}
                  for w in catalog.played(all_worlds)]
        # `choices`: every world with its scenarios; `worlds`/`scenarios`: the ids they're in.
        return {"ok": True, "choices": worlds, **catalog.membership_of(card_id, all_worlds, all_presets)}

    async def set_membership(self, card_id: str, worlds: list, scenarios: list) -> dict:
        """Make a cast member belong to exactly these worlds and scenarios (#90). Joining a
        scenario joins its world; leaving a world leaves its scenarios."""
        from services import cards, catalog
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            if await cards.get(cur, card_id or "") is None:
                return {"ok": False, "error": "that cast member no longer exists"}
            got = await catalog.set_membership(cur, card_id, list(worlds or []), list(scenarios or []))
        except Exception as exc:  # noqa: BLE001
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        return {"ok": True, **got}

    async def delete_card(self, card_id: str) -> dict:
        """Delete a character: its template, with which narrative_engine drops its chats, pairings and places
        in casts (#80). `chats`: how many went with it."""
        from services import cards, chat_view
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            chats = len(await chat_view.all_chats(cur, card_id or "")) if card_id else 0
            gone = await cards.delete(cur, card_id or "")
        except Exception as exc:  # noqa: BLE001
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        if not gone:
            return {"ok": False, "error": "that character no longer exists"}
        return {"ok": True, "chats": chats}
