"""BFF: adventure packs as things of their own (ADVENTURE_PACKS_PLAN.md), for ui/packs.py and the pack dialog
in ui/adventure.py.

A pack you made is a scenario with narrative_engine's `pack` on it (its name, a line about it, whether its persona
and their secrets go with it); every export is built from the scenario as it is then. A pack you imported is
narrative_engine's import, listed by its `import_id`, and deleted as one with the campaigns started from it, except
what something outside it still uses (narrative_engine decides, and says why). Holds nothing between calls.
"""
from __future__ import annotations

from pytincture.dataclass import backend_for_frontend

SIGNED_OUT = {"ok": False, "error": "not signed in", "signed_out": True}
OLD_ENGINE = "narrative_engine needs updating for adventure packs"


def _failed(exc) -> dict:
    from services.ne_client import Refused
    from whimsy_web.present import ne_failure

    failed = ne_failure(exc)
    if failed is None:
        raise exc
    if isinstance(exc, Refused) and exc.status == 404:
        failed["gone"] = True
    return failed


@backend_for_frontend
class Packs:
    def __init__(self, _user: dict = None) -> None:
        self._user = _user or {}

    async def _ne(self):
        from services import campaign_view
        from whimsy_web.auth import ctx_for

        cur = await ctx_for(self._user)
        return None if cur is None else campaign_view.ne(cur)

    async def list(self) -> dict:
        """The packs you made (a gone persona flagged, D-7) and the ones you imported, newest first."""
        from services.ne_client import Refused

        ne = await self._ne()
        if ne is None:
            return SIGNED_OUT
        try:
            got = await ne.list_packs()
        except Refused as exc:
            if exc.status == 404:                   # a narrative_engine from before the packs
                return {"ok": False, "error": OLD_ENGINE, "old_engine": True}
            return _failed(exc)
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        made = [{**m, "persona_gone": bool(m["pack"].get("persona") and not m.get("persona_name"))}
                for m in got.get("made") or []]
        return {"ok": True, "made": made, "imported": list(got.get("imported") or [])}

    async def offer(self, scenario_id: str) -> dict:
        """What the pack dialog shows for a scenario: its name and world, its persona (and how many secrets), and
        its pack if it is one already."""
        from services.ne_client import Refused

        ne = await self._ne()
        if ne is None:
            return SIGNED_OUT
        try:
            sc = await ne.get_scenario(scenario_id or "")
            world = await ne.get_world(sc["world_id"]) if sc.get("world_id") else None
            pc = None
            if sc.get("player_id"):
                try:
                    pc = await ne.get_player(sc["player_id"])
                except Refused as exc:              # the persona was deleted: a pack without one
                    if exc.status != 404:
                        raise
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        if world is None:
            return {"ok": False, "error": "Pick a world to make this scenario an adventure pack."}
        return {"ok": True, "scenario": {"id": sc["id"], "name": sc.get("name") or ""}, "world": world.get("name") or "",
                "persona": {"name": pc.get("name") or "", "secrets": len(pc.get("secrets") or [])} if pc else None,
                "pack": sc.get("pack")}

    async def save(self, scenario_id: str, name: str, about: str = "", persona: bool = False,
                   persona_secrets: bool = False) -> dict:
        """Make the scenario a pack, or change it. narrative_engine checks the name, the world and the persona."""
        ne = await self._ne()
        if ne is None:
            return SIGNED_OUT
        body = {"name": str(name or "").strip(), "about": str(about or "").strip(), "persona": bool(persona),
                "persona_secrets": bool(persona and persona_secrets)}
        if not body["name"]:
            return {"ok": False, "error": "give the pack a name", "field": "name"}
        try:
            pack = await ne.set_scenario_pack(scenario_id or "", body)
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, "pack": pack}

    async def unmark(self, scenario_id: str) -> dict:
        """The scenario is no longer a pack. The scenario itself stays."""
        ne = await self._ne()
        if ne is None:
            return SIGNED_OUT
        try:
            await ne.unmark_scenario_pack(scenario_id or "")
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True}

    async def check_delete(self, import_id: str) -> dict:
        """What deleting an imported pack would remove and keep (narrative_engine's dry run); nothing changes."""
        return await self._delete(import_id, True)

    async def delete(self, import_id: str) -> dict:
        """Delete an imported pack: `done` False with `failed` when some of it couldn't go (deleting again finishes)."""
        return await self._delete(import_id, False)

    async def _delete(self, import_id: str, dry_run: bool) -> dict:
        ne = await self._ne()
        if ne is None:
            return SIGNED_OUT
        try:
            got = await ne.delete_adventure_import(import_id or "", True if dry_run else None)
        except Exception as exc:  # noqa: BLE001
            return _failed(exc)
        return {"ok": True, **got}
