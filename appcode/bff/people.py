"""BFF: personas (who you are in a chat) and relationship presets (scenario seeds).

Both live in the player's narrative_engine project (WHIMSY_SERVICES_PLAN.md S-5): a persona is a player
character, a preset a scenario (services/catalog.py maps them). Validation is Whimsy's own models. Chats
are still Whimsy's own files until S-7. Holds nothing.
"""
from __future__ import annotations

from pytincture.dataclass import backend_for_frontend

PERSONA_FIELDS = ("name", "title", "pronouns", "description", "background", "appearance",
                  "writing_style", "is_default", "age", "origin", "family", "personality",
                  "abilities", "limitations", "secrets", "control", "guard")
PRESET_FIELDS = ("name", "description", "character_id", "persona_id", "scenario_note", "opening",
                 "lore", "style", "scene_beats", "people",
                 "power_dynamic", "social_acceptance", "affection", "trust", "attraction",
                 "tension", "emotional_intimacy", "physical_willingness",
                 "world_id", "start_date", "start_location", "cast", "members", "story",
                 "starts_on", "rules", "narrator_guidance", "writing_style", "writing_style_off", "leaves_out", "timeline")


@backend_for_frontend
class People:
    def __init__(self, _user: dict = None) -> None:
        self._user = _user or {}

    async def _cur(self):
        from whimsy_web.auth import ctx_for

        return await ctx_for(self._user)

    # --- personas ----------------------------------------------------------------
    async def personas(self) -> dict:
        from services import catalog, chat_view
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            found = await catalog.personas(cur)
            rows = await chat_view.all_chats(cur)
        except Exception as exc:  # noqa: BLE001 - narrative_engine's answer, else re-raised
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        chats: dict[str, int] = {}
        for r in rows:
            chats[r.get("player_id") or ""] = chats.get(r.get("player_id") or "", 0) + 1
        active = next((p.id for p in found if p.is_default), "")
        return {"ok": True, "active": active, "personas": [
            {**p.model_dump(exclude={"image"}), "has_portrait": bool(p.image), "chats": chats.get(p.id, 0)}
            for p in found]}

    async def save_persona(self, persona_id: str, fields: dict, portrait: str = "",
                           remove_portrait: bool = False) -> dict:
        from models.schema import Persona
        from pydantic import ValidationError
        from services import catalog
        from services.persona_io import clean
        from whimsy_web.present import ne_failure, normalise_portrait

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            stored = await catalog.raw(cur, "player", persona_id) if persona_id else None
            if persona_id and stored is None:
                return {"ok": False, "error": "that persona no longer exists"}
            in_use = await catalog.default_id(cur)
            base = catalog.player_to_persona(stored, in_use) if stored is not None else Persona()
            data = base.model_dump()
            for key in PERSONA_FIELDS:
                if key in (fields or {}):
                    data[key] = fields[key]
            data = clean(data)
            if not str(data.get("name") or "").strip():
                return {"ok": False, "error": "a persona needs a name", "field": "name"}
            if remove_portrait:
                data["image"] = None
            elif portrait:
                try:
                    data["image"] = normalise_portrait(portrait)
                except Exception as exc:  # noqa: BLE001
                    return {"ok": False, "error": f"that image could not be read ({exc})"}
            try:
                persona = Persona(**data)
            except ValidationError as exc:
                return {"ok": False, "error": str(exc.errors()[0]["msg"])}
            saved = await catalog.save_persona(cur, persona, stored, new=not persona_id)
        except Exception as exc:  # noqa: BLE001
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        if saved is None:
            return {"ok": False, "error": "that persona no longer exists"}
        return {"ok": True, "id": saved.id}

    async def adopting(self, card_id: str) -> dict:
        """What the wizard shows before one of the cast is played: `{name, pronouns, background}`, as the persona would
        have them. Makes nothing."""
        from services import adopt, cards
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            card = await cards.get(cur, card_id or "")
        except Exception as exc:  # noqa: BLE001
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        if card is None:
            return {"ok": False, "error": "that cast member no longer exists"}
        p = adopt.persona_from_card(card)
        return {"ok": True, "name": p.name, "pronouns": p.pronouns, "background": p.background}

    async def adopt(self, card_id: str, background: str | None = None) -> dict:
        """The persona for playing this cast member (services/adopt.py): the one there is, or a new one, with the
        background as the player left it."""
        from services import adopt
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            p = await adopt.adopt(cur, card_id, background)
        except adopt.CantPlay as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        return {"ok": True, "id": p.id, "name": p.name}

    async def copy_as_persona(self, card_id: str, again: bool = False) -> dict:
        """A new persona copied from this cast member: {ok, id, name, shortened}, `shortened` naming the texts that didn't
        fit. {ok, exists: True} and nothing made when there is one already, unless `again`."""
        from services import adopt
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            p, cut = await adopt.copy(cur, card_id, again)
        except adopt.CantPlay as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        if p is None:
            return {"ok": True, "exists": True}
        return {"ok": True, "id": p.id, "name": p.name, "shortened": cut}

    async def import_personas(self, text: str) -> dict:
        """Personas from an imported JSON file (services.persona_io lists the formats), each
        saved as a new persona. None of them becomes the active one."""
        import json

        from services import catalog, persona_io
        from whimsy_web.present import ne_failure, normalise_portrait

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            found = persona_io.parse(json.loads(text or ""))
        except json.JSONDecodeError:
            return {"ok": False, "error": "that file isn't JSON"}
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001 - a field of the wrong shape
            return {"ok": False, "error": f"that file could not be read ({exc})"}
        names = []
        try:
            for p in found:
                if p.image:
                    try:
                        p.image = normalise_portrait(p.image)
                    except Exception:  # noqa: BLE001 - keep the persona, drop a bad picture
                        p.image = None
                await catalog.save_persona(cur, p, new=True)
                names.append(p.name)
        except Exception as exc:  # noqa: BLE001
            if (failed := ne_failure(exc)) is None:
                raise
            return {**failed, "names": names}
        return {"ok": True, "names": names}

    async def export_persona(self, persona_id: str, secrets: bool = True) -> dict:
        """The persona as Whimsy's JSON, for a download, built from the player character (D-10). `secrets`
        False leaves them out (to share a persona without its hidden truths)."""
        from services import catalog, persona_io
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            p = await catalog.persona(cur, persona_id or "")
        except Exception as exc:  # noqa: BLE001
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        if p is None:
            return {"ok": False, "error": "that persona no longer exists"}
        return {"ok": True, "name": p.name, "file": persona_io.export(p, secrets=bool(secrets))}

    async def delete_persona(self, persona_id: str) -> dict:
        """Delete the player character: narrative_engine drops its chats and pairings and its "Use" mark, and
        refuses while a campaign is played with it. `chats`: how many went with it."""
        from services import catalog, chat_view
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            chats = sum(1 for r in await chat_view.all_chats(cur) if r.get("player_id") == persona_id) \
                if persona_id else 0
            gone = await catalog.delete(cur, "player", persona_id or "")
        except Exception as exc:  # noqa: BLE001
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        if not gone:
            return {"ok": False, "error": "that persona no longer exists"}
        return {"ok": True, "chats": chats}

    # --- presets -----------------------------------------------------------------
    async def presets(self) -> dict:
        from services import campaign_view, cards, catalog
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            characters = await cards.names(cur)
            worlds, found, personas = (await catalog.worlds(cur), await catalog.presets(cur),
                                       await catalog.personas(cur))
        except Exception as exc:  # noqa: BLE001 - narrative_engine's answer, else re-raised
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        by_id = {w.id: w for w in worlds}

        def offered(w) -> dict:
            """A world, and what a story in it can leave out: its cast, its lore (its setting's too) and its events."""
            return {"id": w.id, "name": w.name, "starts": w.starts, "ends": w.ends, "cast": w.cast,
                    "lore": [{"id": e.id, "name": e.name or e.content[:60]}
                             for e in catalog.whole(w, by_id.get(w.builds_on)).lore],
                    "events": [{"id": e.get("id", ""), "name": e.get("name", ""), "on": e.get("on", "")} for e in w.timeline]}
        return {"ok": True, "eras": await campaign_view.has_eras(cur),
                "worlds": [offered(w) for w in catalog.played(worlds)],
                "presets": [p.model_dump() for p in found],
                "characters": characters, "storyteller": await campaign_view.has_storyteller(cur),
                "secrets": await campaign_view.has_secrets(cur),
                "personas": [{"id": p.id, "name": p.name, "template_id": p.template_id, "pronouns": p.pronouns}
                             for p in personas]}

    async def save_preset(self, preset_id: str, fields: dict) -> dict:
        from datetime import datetime

        from models.schema import RelationshipPreset
        from pydantic import ValidationError
        from services import adopt, cards, catalog, secret_words
        from services.card_fields import STYLES, clean_people
        from whimsy_web.present import clean_beats, half_beat, ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            stored = await catalog.raw(cur, "scenario", preset_id) if preset_id else None
            if preset_id and stored is None:
                return {"ok": False, "error": "that preset no longer exists"}
            base = catalog.scenario_to_preset(stored) if stored is not None else RelationshipPreset()
            data = base.model_dump()
            for key in PRESET_FIELDS:
                if key in (fields or {}):
                    data[key] = fields[key]
            if not str(data.get("name") or "").strip():
                return {"ok": False, "error": "a preset needs a name", "field": "name"}
            if data.get("style") not in ("",) + STYLES:
                return {"ok": False, "error": "unknown style", "field": "style"}
            if "lore" in (fields or {}) and (why := secret_words.wrong(data["lore"])):
                return {"ok": False, "error": why, "field": "secrets"}
            if half_beat(data.get("scene_beats")):
                return {"ok": False, "field": "scene_beats",
                        "error": "each scene button needs both a label and what happens"}
            data["scene_beats"] = clean_beats(data.get("scene_beats"))
            if any(isinstance(p, dict) and not str(p.get("name") or "").strip()
                   and (str(p.get("relation") or "").strip() or str(p.get("about") or "").strip())
                   for p in data.get("people") or []):
                return {"ok": False, "field": "people", "error": "each person needs a name"}
            data["people"] = clean_people(data.get("people"))
            if data.get("world_id") and await catalog.raw(cur, "world", data["world_id"]) is None:
                return {"ok": False, "field": "world_id", "error": "that era no longer exists"}
            known = {c["id"] for c in await cards.names(cur)}
            data["cast"] = [c for c in dict.fromkeys(data.get("cast") or []) if isinstance(c, str) and c in known]
            # Everyone in the storyline (#90); the cast at the start is always part of it.
            data["members"] = [c for c in dict.fromkeys(list(data.get("members") or []) + data["cast"])
                               if isinstance(c, str) and c in known]
            joins = data["members"]
            # Who is played isn't one of the cast, wherever this was saved from. narrative_engine leaves them out of the
            # story itself, and needs them in the era to know what the others make of them, so they still join that.
            if me := await adopt.played(cur, data.get("persona_id") or ""):
                data["cast"], data["members"] = ([c for c in data[k] if c != me] for k in ("cast", "members"))
                data["leaves_out"] = [x for x in data.get("leaves_out") or [] if x != me]
                if data.get("character_id") == me:
                    data["character_id"] = ""
            try:
                data["starts_on"] = catalog.iso_day(data["starts_on"])
            except ValueError:
                return {"ok": False, "field": "starts_on", "error": "the day it starts on should be like 1912-04-14"}
            try:
                data["timeline"] = catalog.clean_timeline(data["timeline"])
            except ValueError as exc:
                return {"ok": False, "field": "timeline", "error": str(exc)}
            # Who is in the story isn't left out of it.
            data["leaves_out"] = [x for x in dict.fromkeys(data.get("leaves_out") or [])
                                  if isinstance(x, str) and x and x not in data["members"]]
            try:
                preset = RelationshipPreset(**data)
            except ValidationError as exc:
                return {"ok": False, "error": str(exc.errors()[0]["msg"])}
            preset.updated_at = datetime.now().isoformat()
            saved = await catalog.put(cur, "scenario", catalog.preset_to_scenario(preset, stored), preset_id)
            if saved is None:
                return {"ok": False, "error": "that preset no longer exists"}
            if preset.world_id:
                await catalog.join_world(cur, preset.world_id, joins)
        except Exception as exc:  # noqa: BLE001
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        return {"ok": True, "id": saved["id"]}

    async def delete_preset(self, preset_id: str) -> dict:
        from services import catalog
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            await catalog.delete(cur, "scenario", preset_id or "")
        except Exception as exc:  # noqa: BLE001
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        return {"ok": True}
