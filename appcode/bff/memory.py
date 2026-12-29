"""BFF: what a chat remembers, the relationship's context, and where a relationship starts — the chat
header's "Memory…" and "Relationship context…", and the profile's "Where you start…".

Everything is narrative_engine's (WHIMSY_SERVICES_PLAN.md S-7): a chat's memory (`…/chats/{id}/memory`) and,
per character and persona, the pairing (`…/pairings/{template}/{player}`: the relationship, its context,
what the character remembers across chats, and its default). Scoping is the classic page's:

* **This chat** — pinned facts and the rolling summary of the chat.
* **Long-term** — only for chats that are not scenario chats (those run on a premise of their own the main
  timeline would contradict): remembered facts, moments and a history across chats. Facts round-trip
  **by id**, so editing never relabels an auto-written fact as hand-written.
* Long-term is **only written back if it was loaded**: a failed read must not let an empty form overwrite
  real remembered history.
* **Only what was changed in the editor is saved** (#75): the page sends what it loaded as ``base``, and
  narrative_engine applies only the editor's changes. A summary written meanwhile is answered 409
  `summary-moved`, which the page shows as ``conflict``; Save again to replace it.

Holds nothing between calls.
"""
from __future__ import annotations

from pytincture.dataclass import backend_for_frontend

SIGNED_OUT = {"ok": False, "error": "not signed in", "signed_out": True}
NO_LASTING = "this chat has no lasting relationship to adjust"
AXES = ("affection", "trust", "attraction", "tension", "emotional_intimacy", "physical_willingness")


def _failed(exc, which: str = "") -> dict:
    """narrative_engine's answer as `{"ok": False, …}`; a summary that moved is a `conflict` on `which`."""
    from services.ne_client import Refused
    from whimsy_web.present import ne_failure

    failed = ne_failure(exc)
    if failed is None:
        raise exc
    if isinstance(exc, Refused) and exc.status == 409 and exc.code == "summary-moved":
        failed["conflict"] = [which] if which else True
    return failed


SUMMARY_MOVED = ("was updated while the Memory window was open. Save again to keep your text, or Cancel to keep "
                 "the new one.")


def summary_moved(stored: str, base, sent) -> bool:
    """narrative_engine's rule (`chat.memory.summary_moved`): an edit that would overwrite a summary written
    since the editor loaded it."""
    if base is None or sent is None:
        return False
    sent, base = str(sent).strip(), str(base).strip()
    return sent != base and stored.strip() != base


def _clamp(v, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(v)))


@backend_for_frontend
class Memory:
    def __init__(self, _user: dict = None) -> None:
        self._user = _user or {}

    async def _client(self):
        from services import campaign_view
        from whimsy_web.auth import ctx_for

        cur = await ctx_for(self._user)
        if cur is None:
            return None, SIGNED_OUT
        try:
            return cur, campaign_view.ne(cur)
        except Exception as exc:  # noqa: BLE001
            return None, _failed(exc)

    async def _scope(self, session_id: str):
        """((cur, client, chat), None) or (None, an error dict)."""
        cur, client = await self._client()
        if cur is None:
            return None, client
        try:
            chat = await client.get_chat(session_id or "")
        except Exception as exc:  # noqa: BLE001
            failed = _failed(exc)
            if not (failed.get("service_down") or failed.get("no_project")):
                failed["error"] = "that chat no longer exists"
            return None, failed
        return (cur, client, chat), None

    async def open(self, session_id: str) -> dict:
        from services import cards, chat_view

        scope, err = await self._scope(session_id)
        if err:
            return err
        cur, client, chat = scope
        try:
            card = await cards.get(cur, chat.get("template_id") or "")
            long = None
            if card is not None and not chat_view.is_scenario(chat):
                long = (await client.get_pairing(chat["template_id"], chat.get("player_id") or "")).get("memory")
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, "session": chat.get("memory") or {}, "long": long,
                "long_kind": "companion" if long is not None else "", "character": card.name if card else ""}

    async def save(self, session_id: str, pinned: list, summary: str,
                   long: dict | None = None, base: dict | None = None) -> dict:
        """Write this chat's memory, and long-term only when ``long`` is given (it is only sent when the page
        loaded it). ``base`` is what the page loaded: ``pinned``, ``summary`` and, with long-term, ``long``
        (``facts`` as id/text, ``summary``, ``moments`` as ids).

        ``long`` must be annotated as optional: pytincture checks every argument against its annotation
        before the call, and ``None`` is not a ``dict``."""
        from services import chat_view

        scope, err = await self._scope(session_id)
        if err:
            return err
        cur, client, chat = scope
        base = base if isinstance(base, dict) else None
        with_long = long is not None and bool(chat.get("template_id")) and not chat_view.is_scenario(chat)
        # Both summaries are checked before anything is written, so a conflict saves nothing (narrative_engine
        # checks each again as it writes).
        moved = []
        if base and summary_moved((chat.get("memory") or {}).get("summary") or "", base.get("summary"), summary or ""):
            moved.append("session")
        long_base = (base or {}).get("long") if with_long else None
        if isinstance(long_base, dict):
            try:
                pairing = await client.get_pairing(chat["template_id"], chat.get("player_id") or "")
            except Exception as exc:  # noqa: BLE001
                return _failed(exc)
            if summary_moved((pairing.get("memory") or {}).get("summary") or "", long_base.get("summary"),
                             long.get("summary") or ""):
                moved.append("long")
        if moved:
            return {"ok": False, "conflict": moved,
                    "error": ("The story so far" if moved[0] == "session" else "The history across chats")
                    + " " + SUMMARY_MOVED}
        body = {"pinned": [str(x) for x in pinned or []], "summary": summary or ""}
        if base:
            body["base"] = {"pinned": [str(x) for x in base.get("pinned") or []], "summary": base.get("summary") or ""}
        try:
            await client.set_chat_memory(chat["id"], body)
        except Exception as exc:  # noqa: BLE001
            return _failed(exc, "session")
        if with_long:
            lbody = {"facts": [{"id": str(f.get("id") or ""), "text": str(f.get("text") or "")} if isinstance(f, dict)
                               else str(f) for f in long.get("facts") or []],
                     "summary": long.get("summary") or ""}
            if "moments" in long:             # ids still listed; only removal is possible
                lbody["moments"] = [str(x) for x in long.get("moments") or []]
            if isinstance(long_base, dict):
                lbody["base"] = long_base
            try:
                await client.set_pairing_memory(chat["template_id"], chat.get("player_id") or "", lbody)
            except Exception as exc:  # noqa: BLE001
                return _failed(exc, "long")
        return {"ok": True}

    # --- relationship context --------------------------------------------------------
    async def context(self, session_id: str) -> dict:
        """Power dynamic / social acceptance for this chat's pairing (effective values)."""
        from services import cards, chat_view

        scope, err = await self._scope(session_id)
        if err:
            return err
        cur, client, chat = scope
        if chat_view.is_scenario(chat):
            return {"ok": False, "error": NO_LASTING}
        try:
            card = await cards.get(cur, chat.get("template_id") or "")
            if card is None:
                return {"ok": False, "error": NO_LASTING}
            r = await client.get_pairing(card.id, chat.get("player_id") or "")
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, "power_dynamic": r["power_dynamic"], "social_acceptance": r["social_acceptance"],
                "overridden": r["context_overridden"], "card_power": card.power_dynamic,
                "card_social": card.social_acceptance, "character": card.name}

    async def set_context(self, session_id: str, power: float = 0.0, social: float = 50.0,
                          clear: bool = False) -> dict:
        """Override the card's defaults for this relationship only; ``clear`` goes back."""
        from services import chat_view

        scope, err = await self._scope(session_id)
        if err:
            return err
        cur, client, chat = scope
        if chat_view.is_scenario(chat) or not chat.get("template_id"):
            return {"ok": False, "error": NO_LASTING}
        body = ({"power_dynamic": None, "social_acceptance": None} if clear
                else {"power_dynamic": _clamp(power, -100, 100), "social_acceptance": _clamp(social, 0, 100)})
        try:
            await client.set_pairing_context(chat["template_id"], chat.get("player_id") or "", body)
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True}

    # --- where a relationship starts (narrative_engine's pairing default, D-31) -----------------------
    async def start(self, card_id: str, persona_id: str) -> dict:
        """Where this character's relationship with this persona starts, and whether it still applies at
        once (no chat and nothing remembered yet) or is only kept. `young`: who of the two is under 18, so
        the page offers no romance to start from."""
        from services import cards, catalog
        from services.ages import under_18
        from services.npc_looks import look_of

        cur, client = await self._client()
        if cur is None:
            return client
        try:
            card = await cards.get(cur, card_id or "")
            if card is None:
                return {"ok": False, "error": "that character no longer exists"}
            p = await client.get_pairing(card.id, persona_id or "")
            fresh = await _untouched(cur, card.id, persona_id or "", p)
            persona = next((x for x in await catalog.personas(cur) if x.id == persona_id), None)
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        young = [card.name] if under_18(look_of(card).get("age", ""), card.description, card.personality) else []
        if persona is not None and under_18(persona.age, persona.description, persona.background):
            young.append(persona.name)
        d = p.get("default") or {}
        return {"ok": True, "character": card.name, "set": bool(p.get("default")), "fresh": fresh, "young": young,
                "values": {k: float(d.get(k) or 0) for k in AXES}}

    async def set_start(self, card_id: str, persona_id: str, values: dict | None = None,
                        clear: bool = False) -> dict:
        """Set (or with ``clear`` remove) where the relationship starts. Each axis 0–100."""
        cur, client = await self._client()
        if cur is None:
            return client
        try:
            pairing = await client.get_pairing(card_id or "", persona_id or "")
            fresh = await _untouched(cur, card_id or "", persona_id or "", pairing)
            if clear:
                await client.clear_pairing_default(card_id or "", persona_id or "")
            else:
                body = {k: _clamp((values or {}).get(k) or 0, 0, 100) for k in AXES}
                stored = pairing.get("default") or {}
                for k in ("power_dynamic", "social_acceptance"):    # not edited here: kept as stored
                    if stored.get(k) is not None:
                        body[k] = stored[k]
                await client.set_pairing_default(card_id or "", persona_id or "", body)
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, "applied": fresh}


async def _untouched(cur, card_id: str, persona_id: str, pairing: dict) -> bool:
    """narrative_engine's rule for a default applying at once (`chat.service.untouched`): the pairing has no
    chat (a scenario chat doesn't count) and remembers nothing."""
    from services import chat_view

    mem = pairing.get("memory") or {}
    if mem.get("summary") or mem.get("facts") or mem.get("moments"):
        return False
    return not any(r.get("player_id") == persona_id and not r.get("scenario_id")
                   for r in await chat_view.all_chats(cur, card_id))
