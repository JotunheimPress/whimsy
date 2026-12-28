"""BFF: what the shell (rail + top bar) needs, and the small actions it offers.

``shell()`` is one round trip for the whole rail: the account, personas and which one is
active, recent campaigns and chats with a preview line, the user's characters. Chats and
campaigns are narrative_engine's (S-6, S-7); the preview, persona and character joins are presentation, done
here.

Holds nothing between calls (pytincture re-executes this module per call).
"""
from __future__ import annotations

from pytincture.dataclass import backend_for_frontend

def _row(r: dict, by_card: dict, by_persona: dict) -> dict:
    """A narrative_engine chat row as the rail's and the chat list's entry."""
    from services import chat_view
    from whimsy_web.present import has_portrait

    card, persona = by_card[r["template_id"]], by_persona.get(r.get("player_id") or "")
    return {"id": r["id"], "character_id": card.id, "character": card.name, "has_portrait": has_portrait(card),
            "persona": persona.name if persona else "", "preview": chat_view.preview(r),
            "updated_at": r.get("updated_at", ""), "messages": r.get("messages") or 0,
            "scenario": bool(r.get("scenario_id"))}


async def _chat_rows(cur) -> list:
    """Every chat row, newest first (S-7); none when narrative_engine is down or there is no project yet
    (the cast says why)."""
    from services import chat_view
    from whimsy_web.present import ne_failure

    try:
        return await chat_view.all_chats(cur)
    except Exception as exc:  # noqa: BLE001
        if ne_failure(exc) is None:
            raise
        return []


async def _recent_campaigns(cur, by_card: dict, by_persona: dict, limit: int = 6) -> tuple:
    """(campaigns still being played, newest first, for "Pick up where you left off": the place, the last
    narration, who plays and a face (someone in the scene, else the player's); every campaign's record). From
    narrative_engine (S-6): its list, then each shown campaign's view. Down or no project: `([], None)`, so the
    home page can tell that from having none."""
    import asyncio

    from services import campaign_view
    from whimsy_web.present import has_portrait, ne_failure

    try:
        records = await campaign_view.all_campaigns(cur)
        live = [c for c in records if c.get("status", "active") in ("active", "paused")][:limit]
        client = campaign_view.ne(cur)
        views = await asyncio.gather(*(client.get_campaign(c["id"]) for c in live), return_exceptions=True)
    except Exception as exc:  # noqa: BLE001 - narrative_engine's answer, else re-raised
        if ne_failure(exc) is None:
            raise
        return [], None
    out = []
    for c, v in zip(live, views):
        if isinstance(v, BaseException):       # a campaign that can't be read shouldn't break the rail
            if ne_failure(v) is None:
                raise v
            continue
        v = campaign_view.view(v)
        cast = (v["state"].get("cast") or {}).values()
        face_card = next((m["card_id"] for m in cast
                          if m.get("role") != "player" and m.get("presence") == "present"
                          and m.get("status") == "active" and m.get("card_id") in by_card
                          and has_portrait(by_card[m["card_id"]])), "")
        persona = by_persona.get(v["campaign"].get("persona_id"))
        out.append({"id": c["id"], "name": c.get("name", ""), "updated_at": c.get("updated_at", ""),
                    "place": v["state"].get("location", ""), "preview": campaign_view.preview(v.get("events")),
                    "card_id": face_card,
                    "persona_id": persona.id if persona and persona.image and not face_card else "",
                    "persona": persona.name if persona else "", "player_id": persona.id if persona else "",
                    "scenario_id": c.get("scenario_id") or "", "world_id": c.get("world_id") or ""})
    return out, records


def _drafts(cur) -> list:
    """The stories being set up (services/creator_story.py), the latest first."""
    from services import creator, creator_story

    return [{"id": iv.id, "name": creator_story.value(iv, "world_name") or "", "era": creator_story.value(iv, "era_name") or "",
             "updated_at": iv.updated_at}
            for iv in creator.list_all(cur.creators) if iv.kind == "story" and iv.status != "imported"]


async def _library(cur) -> dict:
    """The player's cards, personas, worlds and presets from narrative_engine, with `error` "" — or all
    empty and `error` saying why they can't be read: the rest of the shell still loads, and the status says
    which service is down."""
    from services import cards, catalog
    from whimsy_web.present import ne_failure

    try:
        return {"cards": await cards.every(cur), "personas": await catalog.personas(cur),
                "worlds": await catalog.worlds(cur), "presets": await catalog.presets(cur), "error": ""}
    except Exception as exc:  # noqa: BLE001 - narrative_engine's answer, else re-raised
        if (failed := ne_failure(exc)) is None:
            raise
        return {"cards": [], "personas": [], "worlds": [], "presets": [], "error": failed["error"]}


@backend_for_frontend
class Shell:
    def __init__(self, _user: dict = None) -> None:
        self._user = _user or {}

    async def _cur(self):
        from whimsy_web.auth import ctx_for

        return await ctx_for(self._user)

    async def shell(self) -> dict:
        from services import chat_view
        from whimsy_web.present import has_portrait, tagline

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        lib = await _library(cur)
        cards, cast_error, personas = lib["cards"], lib["error"], lib["personas"]
        active = next((p for p in personas if p.is_default), None)
        rows = await _chat_rows(cur)
        by_card = {c.id: c for c in cards}
        by_persona = {p.id: p for p in personas}
        per_card: dict[str, list] = {}
        for r in rows:                                   # newest first
            per_card.setdefault(r.get("template_id") or "", []).append(r)
        recent = [_row(r, by_card, by_persona) for r in rows if r.get("template_id") in by_card][:30]
        # The Cast screen's filter (#90): worlds, each with its scenarios, and on every
        # cast member the ids of the worlds and scenarios they belong to.
        worlds = [w for w in lib["worlds"] if w.kind != "setting"]
        scenarios = [sc for sc in lib["presets"] if sc.world_id]
        in_worlds: dict[str, list] = {}
        in_scenarios: dict[str, list] = {}
        for w in worlds:
            for cid in w.cast:
                in_worlds.setdefault(cid, []).append(w.id)
        for sc in scenarios:
            for cid in sc.members:
                in_scenarios.setdefault(cid, []).append(sc.id)
        characters = [{
            "id": c.id, "name": c.name, "tagline": tagline(c), "tags": list(c.tags or [])[:6],
            "has_portrait": has_portrait(c),
            "chats": len(per_card.get(c.id, [])), "latest_chat": chat_view.resume_id(per_card.get(c.id, [])),
            "updated_at": c.updated_at,
            "worlds": in_worlds.get(c.id, []), "scenarios": in_scenarios.get(c.id, []),
        } for c in sorted(cards, key=lambda c: c.name.lower())]
        above = {w.id: w.name for w in lib["worlds"] if w.kind == "setting"}
        world_list = [{"id": w.id, "name": w.name,
                       "where": ", ".join(x for x in (above.get(w.builds_on), w.name) if x),   # "Amber, After the war"
                       "scenarios": [{"id": sc.id, "name": sc.name}
                                     for sc in sorted(scenarios, key=lambda sc: sc.name.lower())
                                     if sc.world_id == w.id]} for w in worlds]
        campaigns, records = await _recent_campaigns(cur, by_card, by_persona)
        where = {w["id"]: w["where"] for w in world_list}
        for c in campaigns:
            c["where"] = where.get(c["world_id"], "")
        return {
            "campaigns": campaigns,
            "campaign_count": len(records or []),
            "campaigns_error": "Your stories can't be read just now." if records is None else "",
            "drafts": _drafts(cur),
            "played": sorted({c["scenario_id"] for c in records or [] if c.get("scenario_id")}),
            "ok": True,
            "me": {"username": cur.user.username, "role": cur.user.role},
            "project": bool(cur.project),        # D-16: no project until jp-auth lets the account make one
            "personas": [{"id": p.id, "name": p.name, "title": p.title,
                          "has_portrait": bool(p.image)} for p in personas],
            "persona": {"id": active.id, "name": active.name, "title": active.title,
                        "has_portrait": bool(active.image)} if active else None,
            "recent": recent,
            "characters": characters,
            "cast_error": cast_error,         # "" or why the cast couldn't be read (narrative_engine down, …)
            "worlds": world_list,
            "npc_maker": _on_npc_maker(cur),  # the Portrait style tile (PORTRAIT_PARITY_PLAN.md D-2)
        }

    async def all_chats(self) -> dict:
        """Every chat, newest first, with the same preview fields as the rail's 30."""
        from services import chat_view
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        lib = await _library(cur)
        cards = {c.id: c for c in lib["cards"]}
        personas = {p.id: p for p in lib["personas"]}
        try:
            rows = await chat_view.all_chats(cur)
        except Exception as exc:  # noqa: BLE001
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        return {"ok": True, "chats": [{**_row(r, cards, personas), "created_at": r.get("created_at", "")}
                                      for r in rows if r.get("template_id") in cards]}

    async def status(self) -> dict:
        """The services the page needs, each asked at once (5 s timeouts): KoboldCPP (Whimsy still calls it
        itself until the BFFs are rewired), narrative_engine and its model (its health route), and jp-auth.
        Each is reported on its own, so the page can say which one is down."""
        import asyncio

        import main
        from whimsy_web import auth
        from services import ne_client

        async def engine():
            try:
                return await ne_client.health()
            except ne_client.ServiceDown:
                return None

        kobold, ne, signin = await asyncio.gather(main.kobold.check_status(), engine(), auth.jp_auth_up())
        return {"ok": True, "kobold": kobold, "narrative_engine": ne, "jp_auth": signin}

    async def use_persona(self, persona_id: str) -> dict:
        """Make one persona the active ({{user}}) one: narrative_engine's `default_player_id`, so there is
        only ever one."""
        from services import catalog
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in"}
        try:
            if await catalog.raw(cur, "player", persona_id or "") is None:
                return {"ok": False, "error": "no such persona"}
            await catalog.set_default(cur, persona_id)
        except Exception as exc:  # noqa: BLE001
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        return {"ok": True}

    async def delete_chat(self, session_id: str) -> dict:
        from services import campaign_view
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in"}
        try:
            await campaign_view.ne(cur).delete_chat(session_id or "")
        except Exception as exc:  # noqa: BLE001
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        return {"ok": True}


def _on_npc_maker(cur) -> bool:
    from services import npc_move
    return bool(cur.project) and npc_move.on_npc_maker(cur.user.id, cur.project)
