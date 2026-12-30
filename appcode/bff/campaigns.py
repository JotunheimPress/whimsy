"""BFF: RPG campaigns and worlds, for ui/campaigns.py, ui/campaign.py and ui/worlds.py.

Campaigns live and play in narrative_engine (WHIMSY_SERVICES_PLAN.md S-6): every method is one or a few
calls to the player's project there, its answer mapped to the shapes the page reads (D-9,
`services/campaign_view.py`). ``turn`` and ``draft`` are ``@bff_stream`` relays of its turn and Write for me
streams; stopping one in the browser closes the stream, and a turn not finished stores nothing
(narrative_engine's rule).

What a player may see is narrative_engine's player view. The debug view is the owner's own tool and shows
narrator-only text, as narrative_engine's `/preview` and `/debug` do.

Worlds live there too (S-5). Holds nothing between calls (pytincture re-executes this module per call).
"""
from __future__ import annotations

import logging

from pytincture.dataclass import backend_for_frontend, bff_stream

log = logging.getLogger(__name__)
SIGNED_OUT = {"ok": False, "error": "not signed in", "signed_out": True}


def _failed(exc) -> dict:
    """narrative_engine's refusal or absence as the page's `{"ok": False, …}` (`gone` for a 404); any other
    exception is re-raised."""
    from services.ne_client import Refused
    from whimsy_web.present import ne_failure

    failed = ne_failure(exc)
    if failed is None:
        raise exc
    if isinstance(exc, Refused) and exc.status == 404:
        failed["gone"] = True
    return failed


def _refused_file(exc) -> dict:
    """An import's failure: narrative_engine's reason for refusing the file, or that it is down."""
    from services.ne_client import Refused

    failed = _failed(exc)
    failed.pop("gone", None)
    if isinstance(exc, Refused):
        failed["error"] = f"can't import that file: {failed['error']}"
    return failed


@backend_for_frontend
class Campaigns:
    def __init__(self, _user: dict = None) -> None:
        self._user = _user or {}

    async def _cur(self):
        from whimsy_web.auth import ctx_for

        return await ctx_for(self._user)

    # --- the list and the wizard -------------------------------------------------
    async def overview(self) -> dict:
        """Campaigns, plus what the new-campaign wizard picks from."""
        import asyncio

        from services import campaign_view, cards, catalog

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        try:
            worlds = {w.id: w for w in await catalog.worlds(cur)}
            scenarios = [p for p in await catalog.presets(cur) if p.world_id in worlds]
            personas, people = await catalog.personas(cur), await cards.names(cur)
            records = await campaign_view.all_campaigns(cur)
            client = campaign_view.ne(cur)
            views = await asyncio.gather(*(client.get_campaign(c["id"]) for c in records), return_exceptions=True)
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        scen_names = {s.id: s.name for s in scenarios}
        persona_names = {p.id: p.name for p in personas}
        camps = []
        for c, v in zip(records, views):
            if isinstance(v, BaseException):
                _failed(v)                     # re-raises anything but narrative_engine's own answer
                v = {}                         # gone meanwhile, or down: listed without its place
            st = v.get("state") or {}
            camps.append({"id": c["id"], "name": c.get("name", ""), "status": c.get("status", "active"),
                          "updated_at": c.get("updated_at", ""),
                          "world": worlds[c["world_id"]].name if c.get("world_id") in worlds else "(era deleted)",
                          "scenario_id": c.get("scenario_id") or "",
                          "scenario": scen_names.get(c.get("scenario_id") or "", ""),     # D-3: from the live catalog
                          "persona": persona_names.get(c.get("player_id") or "", ""),
                          "place": st.get("location", ""), "date": st.get("date", ""),
                          "revision": c.get("state_revision", 0), "turns": campaign_view.turns(v.get("events")),
                          "branched": bool(c.get("branched_from"))})
        return {"ok": True, "campaigns": camps, "storyteller": await campaign_view.has_storyteller(cur),
                "worlds": [{"id": w.id, "name": w.name, "cast": len(w.cast), "lore": len(w.lore),
                            "people": [c for c in people if c["id"] in w.cast]}
                           for w in sorted(catalog.played(list(worlds.values())), key=lambda w: w.name.lower())],
                "scenarios": [{"id": s.id, "name": s.name, "world_id": s.world_id, "world": worlds[s.world_id].name,
                               "description": s.description, "persona_id": s.persona_id}
                              for s in sorted(scenarios, key=lambda s: s.name.lower())],
                "personas": [{"id": p.id, "name": p.name, "default": p.is_default, "template_id": p.template_id,
                              "pronouns": p.pronouns}
                             for p in personas]}

    async def create(self, world_id: str, persona_id: str, scenario_id: str = "", name: str = "",
                     new_persona: dict | None = None, story: bool = False, story_want: str = "") -> dict:
        """Start a campaign. With `new_persona` ({name, pronouns, description}) and no `persona_id`, that persona is
        made first, in the same step, so a player with none (just after importing an adventure pack) is never sent
        away to make one (D-38). With no persona in use, the one the campaign starts as becomes it (as on Personas'
        "Use"), so the page names who you are. A failed start keeps a persona it made and says which (`persona`), so the
        wizard picks it for the next try instead of making another."""
        from services import campaign_view, catalog

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        if not persona_id and isinstance(new_persona, dict):
            from models.schema import Persona
            from pydantic import ValidationError

            fields = {k: str(new_persona.get(k) or "").strip() for k in ("name", "pronouns", "description")}
            if not fields["name"]:
                return {"ok": False, "error": "give who you play a name", "field": "name"}
            try:
                persona = Persona(**fields)
            except ValidationError as exc:
                return {"ok": False, "error": str(exc.errors()[0]["msg"])}
            try:
                saved = await catalog.save_persona(cur, persona, None, new=True)
            except Exception as exc:  # noqa: BLE001
                return _failed(exc)
            if saved is None:
                return {"ok": False, "error": "the persona couldn't be saved"}
            persona_id, made = saved.id, {"id": saved.id, "name": saved.name}
        else:
            made = None
        if not persona_id:
            return {"ok": False, "error": "choose who you play"}
        try:
            r = await campaign_view.ne(cur).create_campaign({"world_id": world_id or "", "player_id": persona_id,
                                                              "scenario_id": scenario_id or "", "name": name or ""})
        except Exception as exc:  # noqa: BLE001
            if made is None:
                return _failed(exc)
            try:
                failed = _failed(exc)
            except Exception:  # noqa: BLE001 - not narrative_engine's answer: still say which persona was made
                failed = {"ok": False, "error": "the story didn't start"}
            return {**failed, "persona": made}
        try:
            if not await catalog.default_id(cur):
                await catalog.set_default(cur, persona_id)
        except Exception:  # noqa: BLE001 - the campaign stands; only the "in use" mark is missing
            log.warning("playthrough %s started, but its persona wasn't marked in use", r["campaign"]["id"], exc_info=True)
        out = {"ok": True, "id": r["campaign"]["id"]}
        if story:                                      # the campaign stands without it: only said (STORY_CIRCLE_PLAN.md S-1)
            try:
                opts = await campaign_view.ne(cur).set_campaign_options(
                    out["id"], {"story": "hidden", "story_want": (story_want or "").strip()[:300]})
                on = opts.get("story") == "hidden"     # an older narrative_engine leaves out what it doesn't know
            except Exception:  # noqa: BLE001
                log.warning("playthrough %s started, but its storyteller wasn't turned on", out["id"], exc_info=True)
                on = False
            if not on:
                out["story_off"] = True
        return out

    async def play_ready_made(self) -> dict:
        """Add Lantern Harbor and start its campaign as Wren Hale; a story of it already there is opened instead."""
        from services import ready_made

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        try:
            got = await ready_made.add(cur)
        except ready_made.NotHere as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        if got["latest"]:
            return {"ok": True, "id": got["latest"]}
        return await self.create(got["world_id"], got["persona_id"], got["scenario_id"], got["name"])

    async def delete(self, campaign_id: str) -> dict:
        from services import campaign_view

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        try:
            r = await campaign_view.ne(cur).delete_campaign(campaign_id or "")
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": bool(r.get("ok"))}

    # --- one campaign ------------------------------------------------------------
    async def scenario(self, campaign_id: str, secrets: bool = False) -> dict:
        """The scenario this campaign started from, for its Scenario tab (CAMPAIGN_SCENARIO_PLAN.md S-1).
        `kept`: narrative_engine kept a copy at the start; without one (a campaign from before), the scenario
        as it is now. `old_engine`: narrative_engine answers 404 for the route itself."""
        from services import campaign_view, cards, catalog
        from services.ne_client import Refused

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        try:
            r = await campaign_view.ne(cur).campaign_scenario(campaign_id or "", True if secrets else None)
        except Refused as exc:
            if exc.status == 404 and not exc.code:
                return {"ok": False, "old_engine": True, "error": "This needs a newer narrative_engine."}
            return _failed(exc)
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        started, current = r.get("started_from"), r.get("current")
        live = None
        if not started and current:
            try:
                live = await catalog.raw(cur, "scenario", current.get("id") or "")
            except Exception as exc:  # noqa: BLE001
                return _failed(exc)
            if not live:
                return {"ok": False, "error": "Could not read the campaign."}
        names = dict((started or {}).get("names") or {})
        try:
            names = {**{c.id: c.name for c in await cards.every(cur)}, **names}
        except Exception as exc:  # noqa: BLE001 - names from the copy, else "(gone)"
            _failed(exc)
        return {"ok": True, "kept": bool(started),
                "scenario": campaign_view.scenario_page(started or live, names, bool(r.get("secrets_included"))),
                "current": current, "changed": bool(r.get("changed")), "deleted": bool(r.get("deleted")),
                "secrets_included": bool(r.get("secrets_included"))}

    async def story(self, campaign_id: str) -> dict:
        """What the storyteller has told so far, for the Story tab (STORY_CIRCLE_PLAN.md S-2). What it plans is
        never asked for."""
        from services import campaign_view
        from services.ne_client import Refused

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        try:
            r = await campaign_view.ne(cur).campaign_story(campaign_id or "")
        except Refused as exc:
            if exc.status == 404 and not exc.code:
                return {"ok": False, "old_engine": True, "error": "This needs a newer narrative_engine."}
            return _failed(exc)
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, "mode": r.get("mode") or "off", "told": r.get("told") or [],
                "complete": r.get("complete") or []}

    async def move(self, campaign_id: str, world_id: str, scenario_id: str = "", on: str = "", dry_run: bool = True,
                   force: bool = False, revision: int | None = None) -> dict:
        """Play on in another world or campaign (WORLD_ERAS_PLAN.md S-5): `on`, the day it will be there, and by name
        what someone in it knows (`lore_missing`) and who (`cast_missing`) isn't there. A `dry_run`, the default,
        writes nothing."""
        from services import campaign_view

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        try:
            r = await campaign_view.ne(cur).move_campaign(campaign_id or "", {
                "world_id": world_id or "", "scenario_id": scenario_id or "", "on": (on or "").strip(),
                "dry_run": bool(dry_run), "force": bool(force), "revision": revision})
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, "moved": bool(r.get("moved")), "on": r.get("on") or "", "revision": r.get("revision"),
                "lore_missing": r.get("lore_missing") or [], "cast_missing": r.get("cast_missing") or []}

    async def timeline(self, campaign_id: str) -> dict:
        """What the player's character knows of the era's events, for the Timeline tab (WORLD_ERAS_PLAN.md S-4).
        That there are others is never asked for."""
        from services import campaign_view

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        try:
            r = await campaign_view.ne(cur).campaign_timeline(campaign_id or "")
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, "on": r.get("on") or "", "events": r.get("events") or [], "coming": r.get("coming") or []}

    async def mark_event(self, campaign_id: str, event_id: str, status: str = "", note: str = "") -> dict:
        """What became of an event whose day has passed: "changed" (with how), "prevented", or "" for as written."""
        from services import campaign_view

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        try:
            r = await campaign_view.ne(cur).mark_event(campaign_id or "", event_id or "",
                                                       {"status": status or "", "note": (note or "").strip()})
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, "event": r.get("event") or {}, "revision": r.get("revision")}

    async def open(self, campaign_id: str) -> dict:
        """The campaign as the player sees it, plus what its screen shows around the story: portraits, the
        secrets the player has found out (narrative_engine's cast export, the player's view), the checkpoints,
        the player character and the library for "link a card"."""
        import asyncio

        from services import campaign_view, cards, catalog
        from whimsy_web.present import has_portrait

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        cid = campaign_id or ""
        try:
            client = campaign_view.ne(cur)
            raw, exported, saves = await asyncio.gather(client.get_campaign(cid), client.export_campaign(cid),
                                                        client.list_checkpoints(cid))
            view = campaign_view.view(raw)
            player = await catalog.raw(cur, "player", view["campaign"].get("persona_id") or "")
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        try:
            library = await cards.every(cur)
        except Exception as exc:  # noqa: BLE001 - the story still shows; only "link a card" has nothing to offer
            _failed(exc)
            library = []
        me = (player or {}).get("template_id") or ""        # who they play: not a card for someone else in the story
        cards_in = {m.get("card_id") for m in (view["state"].get("cast") or {}).values() if m.get("role") != "player"}
        faces = {c.id for c in library if has_portrait(c)}
        st = view["state"]
        portraits = {mid: m["card_id"] for mid, m in (st.get("cast") or {}).items() if m.get("card_id") in faces}
        found = set(st.get("discovered_secret_ids") or [])
        known = [{"id": f["id"], "name": f.get("title") or f["id"], "content": f.get("content", ""),
                  **({"guarded": True, "cover": f.get("cover") or "", "known_by": f.get("known_by") or []}
                     if f.get("guarded") else {})}
                 for f in exported.get("facts") or [] if f.get("visibility") != "public" or f["id"] in found]
        persona = ({"id": player["id"], "name": player.get("name") or "You", "has_image": bool(player.get("image"))}
                   if player else {"id": "", "name": "You", "has_image": False})
        return {"ok": True, **view, "persona": persona, "portraits": portraits, "known": known,
                "library": sorted(({"id": c.id, "name": c.name} for c in library
                                   if c.id != me or me in cards_in), key=lambda c: c["name"].lower()),
                "checkpoints": saves.get("items") or [], "summary": st.get("session_summary", ""),
                "options": (view["campaign"].get("options") or {})}

    @bff_stream()
    async def turn(self, campaign_id: str, text: str, direction: str = "", mode: str = "",
                   retake: bool = False, to: str = ""):
        """One turn: the player's action, then the narrator voicing the scene, or the core AI answering
        (`mode` "", "narrate" or "core"); `retake` is Another take. `to` is who the player says it is to
        (TURN_TO_PLAN.md): "" worked out, "all", or a cast member's id. Its changes follow `done` in an
        `update` (`changes_after`)."""
        from services import campaign_view

        cur = await self._cur()
        if cur is None:
            yield {"error": "not signed in"}
            return
        try:
            client = campaign_view.ne(cur)
        except Exception as exc:  # noqa: BLE001
            yield {"error": _failed(exc)["error"]}
            return
        body = {"input": text or "", "direction": direction or "", "mode": mode or "", "retake": bool(retake),
                "changes_after": True, **({"to": to} if to else {})}
        async for out in campaign_view.pinged(campaign_view.relay(client.play_turn(campaign_id or "", body))):
            yield out

    async def cast_change(self, campaign_id: str, member_id: str, action: str, tier: str = "",
                          presence: str = "", card_id: str = "", create_card: bool = False,
                          text: str = "", revision: int | None = None, into: str = "") -> dict:
        from services import campaign_view

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        body = {"action": action or "", "tier": tier or "", "presence": presence or "", "template_id": card_id or "",
                "create_template": bool(create_card), "text": text or "", "revision": revision, "into": into or ""}
        try:
            r = await campaign_view.ne(cur).change_cast(campaign_id or "", member_id or "", body)
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, "member": campaign_view.member(r.get("member") or {}), "revision": r.get("revision"),
                "card_id": r.get("template_id") or ""}

    async def let_in(self, campaign_id: str, member_id: str, fact_id: str) -> dict:
        """Let someone in the story in on a shared secret (SHARED_SECRETS_PLAN.md D-4): they know it from now on."""
        from services import campaign_view

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        if not member_id or not fact_id:
            return {"ok": False, "error": "choose who to let in on it"}
        try:
            r = await campaign_view.ne(cur).change_cast(campaign_id or "", member_id, {"action": "tell", "fact_id": fact_id})
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, "revision": r.get("revision")}

    async def drift(self, campaign_id: str, action: str) -> dict:
        """Accept or dismiss the warning that the story and the scene disagree. narrative_engine settles it by
        the warning's own event, which its campaign view names."""
        from services import campaign_view

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        try:
            client = campaign_view.ne(cur)
            standing = (await client.get_campaign(campaign_id or "")).get("drift")
            if not standing:
                return {"ok": False, "error": "that warning isn't standing any more"}
            r = await client.settle_drift(campaign_id or "", standing["event_id"], {"action": action or ""})
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, **r}

    async def scene(self, campaign_id: str, location: str | None = None, date: str | None = None,
                    present: list | None = None, on: str | None = None) -> dict:
        """`on`: the new scene's day (ISO), in a world with dates; None leaves it to `date`'s words."""
        from services import campaign_view

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        try:
            r = await campaign_view.ne(cur).change_scene(campaign_id or "", {
                "location": location, "date": date, "present": [str(x) for x in present or []],
                **({"on": on} if on else {})})
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, **r}

    async def checkpoint(self, campaign_id: str, label: str = "") -> dict:
        from services import campaign_view

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        try:
            r = await campaign_view.ne(cur).keep_checkpoint(campaign_id or "", {"label": label or ""})
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, "revision": r.get("revision")}

    async def rollback(self, campaign_id: str, revision: int) -> dict:
        from services import campaign_view

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        try:
            r = await campaign_view.ne(cur).rollback_campaign(campaign_id or "", {"revision": int(revision)})
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, "revision": r["revision"]}

    async def branch(self, campaign_id: str, revision: int, name: str = "") -> dict:
        from services import campaign_view

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        try:
            r = await campaign_view.ne(cur).branch_campaign(campaign_id or "", {"revision": int(revision),
                                                                                "name": name or ""})
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, "id": r["campaign"]["id"]}

    async def debug(self, campaign_id: str, text: str = "") -> dict:
        """The owner's view of what the narrator gets: the prompt by layer and the lore it retrieved (for
        `text` as the next action), the story summaries, and the last turn's raw reply and the changes it
        proposed, accepted and rejected. Narrator-only content is in it."""
        import asyncio

        from services import campaign_view

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        try:
            client = campaign_view.ne(cur)
            prev, dbg = await asyncio.gather(
                client.preview_turn(campaign_id or "", {"input": text or "(the next action)"}),
                client.debug_campaign(campaign_id or ""))
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        s = dbg.get("summary") or {}
        last = dbg.get("last_turn") or {}
        changes = last.get("changes") or {}
        messages = prev.get("messages") or []
        return {"ok": True, "layers": prev.get("layers") or {}, "lore": prev.get("lore") or [],
                "budget": prev.get("budget") or {},
                "summary": {"text": s.get("text", ""), "through": s.get("through", 0),
                            "history": [{"text": v.get("summary", ""), "through": v.get("through", 0),
                                         "source": v.get("source", ""), "at": v.get("at", "")}
                                        for v in s.get("history") or []]},
                "system": messages[0]["content"] if messages else "",
                "last": {"text": last.get("text", ""), "raw": last.get("raw", ""), "tidied": bool(last.get("tidied")),
                         "accepted": changes.get("accepted") or [], "rejected": changes.get("rejected") or [],
                         "proposal": changes.get("proposal"), "proposal_raw": changes.get("proposal_raw", "")}}

    async def restore_summary(self, campaign_id: str, index: int) -> dict:
        """Put an earlier story summary back; the current one is kept in turn."""
        from services import campaign_view

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        try:
            r = await campaign_view.ne(cur).restore_summary(campaign_id or "", int(index), {})
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, **r}

    # --- worlds ------------------------------------------------------------------
    async def worlds(self) -> dict:
        from services import campaign_view, cards, catalog
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            characters, eras = await cards.names(cur), await campaign_view.has_eras(cur)
            worlds, personas = await catalog.worlds(cur), await catalog.personas(cur)
            latest: dict[str, str] = {}                  # campaign -> its story played last
            for c in await campaign_view.all_campaigns(cur):
                if c.get("status", "active") in ("active", "paused"):
                    latest.setdefault(c.get("scenario_id") or "", c["id"])
            scenarios: dict[str, list] = {}
            for sc in await catalog.presets(cur):
                if sc.world_id:
                    scenarios.setdefault(sc.world_id, []).append(
                        {"id": sc.id, "name": sc.name, "latest": latest.get(sc.id, "")})
        except Exception as exc:  # noqa: BLE001 - narrative_engine's answer, else re-raised
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        # `campaigns`: each era's, to play, go on with, or name when they must be deleted first (D-10). `eras`: whether
        # this narrative_engine has settings (WORLD_ERAS_PLAN.md S-2).
        return {"ok": True, "worlds": [{**w.model_dump(), "campaigns": scenarios.get(w.id, [])} for w in worlds],
                "characters": characters, "personas": [{"id": p.id, "name": p.name} for p in personas], "eras": eras,
                "secrets": await campaign_view.has_secrets(cur)}

    async def secret_words(self, world_id: str, truth: str, cover: str = "", words: list | None = None) -> dict:
        """For a shared secret's form (SHARED_SECRETS_PLAN.md D-2): `suggested`, words of the truth that mark it, and
        `common`, those of `words` that many sentences of the world and its cast's sheets have, `[{word, count}]`."""
        from services import cards, catalog, secret_words

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        try:
            w = await catalog.world_whole(cur, world_id) if world_id else None
            everyone, personas = await cards.every(cur), await catalog.personas(cur)
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        texts = []
        if w is not None:
            texts = [w.description, w.rules, w.narrator_guidance, *(e.content for e in w.lore if not e.guarded)]
            texts += [t for c in everyone if c.id in w.cast for t in (c.description, c.personality, c.scenario)]
        names = [x.name for x in (*everyone, *personas)]
        return {"ok": True, "suggested": secret_words.suggest(truth or "", cover or "", names, texts),
                "common": secret_words.common([str(x) for x in words or []], texts)}

    async def save_world(self, world_id: str, fields: dict) -> dict:
        """Create (no id) or update a world from the editor's fields. Fields the editor
        doesn't show (extra, seed id) survive from the stored copy."""
        from datetime import datetime

        from models.schema import World
        from pydantic import ValidationError
        from services import catalog, secret_words
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            stored = await catalog.raw(cur, "world", world_id) if world_id else None
            if world_id and stored is None:
                return {"ok": False, "error": "it isn't there any more"}
            base = catalog.world_from_ne(stored) if stored is not None else World()
            data = base.model_dump()
            for key in ("name", "description", "rules", "narrator_guidance", "writing_style",
                        "writing_style_off", "relationship_mode", "cast", "lore",
                        "kind", "builds_on", "starts", "ends", "timeline"):
                if key in (fields or {}):
                    data[key] = fields[key]
            if not str(data.get("name") or "").strip():
                return {"ok": False, "error": "it needs a name", "field": "name"}
            if "lore" in (fields or {}) and (why := secret_words.wrong(data["lore"])):
                return {"ok": False, "error": why, "field": "secrets"}
            for key in ("starts", "ends"):
                try:
                    data[key] = catalog.iso_day(data[key])
                except ValueError:
                    return {"ok": False, "field": key, "error": f"the day it {key} should be like 1912-04-14"}
            try:
                data["timeline"] = catalog.clean_timeline(data["timeline"])
            except ValueError as exc:
                return {"ok": False, "field": "timeline", "error": str(exc)}
            try:
                world = catalog.clean_world(World(**data))
            except ValidationError as exc:
                return {"ok": False, "error": str(exc.errors()[0]["msg"])}
            world.updated_at = datetime.now().isoformat()
            saved = await catalog.put(cur, "world", catalog.world_to_ne(world, stored), world_id)
            if saved is None:
                return {"ok": False, "error": "it isn't there any more"}
            # Leaving a world leaves its scenarios (#90).
            await catalog.leave_scenarios(cur, saved["id"], set(base.cast) - set(world.cast))
        except Exception as exc:  # noqa: BLE001
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        return {"ok": True, "world": catalog.world_from_ne(saved).model_dump()}

    async def add_second_era(self, era_id: str, world: str, first: str, second: str) -> dict:
        """An era that stands alone gets a World and a second era (CLEAR_START_PLAN.md D-13): makes the World `world`,
        puts the era in it as `first`, and makes `second` beside it. What was written stays with the first era. If the
        era can't be put in it, the new World is taken away again."""
        from services import catalog

        world, first, second = (str(x or "").strip() for x in (world, first, second))
        for name, field in ((world, "world"), (first, "first"), (second, "second")):
            if not name:
                return {"ok": False, "field": field, "error": "give all three a name"}
        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        try:
            stored = await catalog.raw(cur, "world", era_id or "")
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        if stored is None:
            return {"ok": False, "error": "it isn't there any more"}
        if stored.get("kind") == "setting" or stored.get("builds_on"):
            return {"ok": False, "error": "it is in a World already: add the era there"}
        made = await self.save_world("", {"name": world, "kind": "setting"})
        if not made["ok"]:
            return made
        moved = await self.save_world(era_id, {"name": first, "builds_on": made["world"]["id"]})
        if not moved["ok"]:
            await self.delete_world(made["world"]["id"])
            return moved
        # The World and the first era stand, so if this fails the page shows them and the era is added as in any World.
        added = await self.save_world("", {"name": second, "builds_on": made["world"]["id"]})
        return added if added["ok"] else {**added, "moved": True}

    async def export_world(self, world_id: str) -> dict:
        """The world as a SillyTavern World Info file that also carries the whole world (narrative_engine's)."""
        from services import campaign_view

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        try:
            data = await campaign_view.ne(cur).export_world_info(world_id or "")
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, "name": data.get("name") or "world", "file": data}

    async def import_world(self, text: str, name: str = "") -> dict:
        """A new world from a World Info file, a card (its lorebook) or a world exported from Whimsy or
        narrative_engine; names in access lists and the cast are matched to the characters there."""
        import json

        from services import campaign_view

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        try:
            data = json.loads(text or "")
        except ValueError:
            return {"ok": False, "error": "that file isn't JSON"}
        if not isinstance(data, dict):
            return {"ok": False, "error": "that file isn't a world or a lorebook"}
        try:
            r = await campaign_view.ne(cur).import_world_info(data, name or None)
        except Exception as exc:  # noqa: BLE001
            return _refused_file(exc)
        w = r.get("world") or {}
        return {"ok": True, "id": w.get("id"), "name": w.get("name") or "world", "notes": len(w.get("lore") or []),
                "warnings": list(r.get("warnings") or [])}

    async def import_campaign(self, text: str) -> dict:
        """A `whimsy_cast` file (a campaign exported from Whimsy or narrative_engine) as a new campaign, with a
        persona and a world made for it to hold what the file knows."""
        import json

        from services import campaign_view

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        try:
            data = json.loads(text or "")
        except ValueError:
            return {"ok": False, "error": "that file isn't JSON"}
        try:
            r = await campaign_view.ne(cur).import_whimsy_cast(data)
        except Exception as exc:  # noqa: BLE001
            return _refused_file(exc)
        return {"ok": True, "id": r.get("campaign_id") or "", "warnings": list(r.get("warnings") or [])}

    async def export_campaign(self, campaign_id: str, secrets: bool = False) -> dict:
        """The campaign's cast, relationships, facts and story (whimsy_cast), from narrative_engine."""
        from services import campaign_view

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        try:
            data = await campaign_view.ne(cur).export_campaign(campaign_id or "", bool(secrets))
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, "name": (data.get("campaign") or {}).get("name") or "campaign", "file": data}

    async def delete_world(self, world_id: str) -> dict:
        """narrative_engine refuses a world that still has scenarios; the page asks to delete them first
        (D-10), and its refusal comes back as the error."""
        from services import catalog
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            gone = await catalog.delete(cur, "world", world_id or "")
        except Exception as exc:  # noqa: BLE001
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        return {"ok": True} if gone else {"ok": False, "error": "it isn't there any more"}

    # --- the helper bar (phase 9b) -------------------------------------------------
    async def set_options(self, campaign_id: str, reply_length: str | None = None,
                          suggest_actions: bool | None = None, guard: bool | None = None,
                          story: bool | None = None, story_want: str | None = None) -> dict:
        """Reply length and Guard my character are the campaign's, in narrative_engine. Suggestions after each
        turn is the page's own, kept in the browser (D-26): it is only echoed back here."""
        from services import campaign_view

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        body = {k: v for k, v in (("reply_length", reply_length), ("guard", guard),
                                  ("story", None if story is None else "hidden" if story else "off"),
                                  ("story_want", None if story_want is None else story_want.strip()[:300]))
                if v is not None}
        try:
            client = campaign_view.ne(cur)
            options = (await client.set_campaign_options(campaign_id or "", body) if body else
                       ((await client.get_campaign(campaign_id or "")).get("campaign") or {}).get("options") or {})
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        if suggest_actions is not None:
            options = {**options, "suggest_actions": bool(suggest_actions)}
        return {"ok": True, "options": options}

    async def suggest(self, campaign_id: str) -> dict:
        from services import campaign_view

        cur = await self._cur()
        if cur is None:
            return SIGNED_OUT
        try:
            r = await campaign_view.ne(cur).assist_player(campaign_id or "", {"kind": "suggest"})
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, "actions": [str(a) for a in r.get("suggestions") or []]}

    @bff_stream()
    async def draft(self, campaign_id: str, direction: str = ""):
        """Write for me: your next action streamed into the box. Nothing is saved. `done` carries the text to
        keep; a `retry` means what streamed so far is dropped."""
        from services import campaign_view

        cur = await self._cur()
        if cur is None:
            yield {"error": "not signed in"}
            return
        try:
            client = campaign_view.ne(cur)
        except Exception as exc:  # noqa: BLE001
            yield {"error": _failed(exc)["error"]}
            return
        events = client.write_for_me(campaign_id or "", {"input": direction or ""})
        async for out in campaign_view.pinged(campaign_view.relay(events)):
            yield out
