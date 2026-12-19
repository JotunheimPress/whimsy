"""BFF: the Portrait style screen (PORTRAIT_PARITY_PLAN.md S-4, S-5), npc_maker's own (its appcode/bff/portraits.py),
for the player's project on npc_maker: its portrait styles (npc_maker's portrait templates) and the presets every
project shares, Make a style with AI, and Try it. Everything goes to npc_maker's API (services/npc_client.py) with
the session's project token; npc_maker decides who may do what. Only on a project on npc_maker (D-2).

Holds nothing between calls (pytincture re-executes BFF modules per call).
"""
from __future__ import annotations

from pytincture.dataclass import backend_for_frontend

IMPORT_MAX = 1024 * 1024        # a style file (npc_maker's IMPORT_STYLES_MAX)


@backend_for_frontend
class Portraits:
    def __init__(self, _user: dict = None) -> None:
        self._user = _user or {}

    async def _cur(self):
        from whimsy_web.auth import ctx_for
        return await ctx_for(self._user)

    async def _call(self, call, *, stale: str = ""):
        """`call(client)` on the player's project, as {"ok": True, "value": …}, or the failure the page shows: a
        refused field names it (`field`), a revision clash says so (`stale`)."""
        from services import npc_client, npc_move
        from whimsy_web.present import PORTRAITS_DOWN, npc_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        if not npc_move.on_npc_maker(cur.user.id, cur.project):
            return {"ok": False, "error": "Portrait styles are for a project on npc_maker."}
        try:
            return {"ok": True, "value": await call(npc_client.for_player(cur))}
        except npc_client.NpcRefused as exc:
            if exc.status == 409 and stale and exc.code == "conflict" and "revision" in exc.problem:
                return {"ok": False, "error": stale, "stale": True}
            out = npc_failure(exc, PORTRAITS_DOWN)
            if exc.problem.get("field"):
                out["field"] = str(exc.problem["field"])
            if out["error"]:
                out["error"] = out["error"][:1].upper() + out["error"][1:]
            return out
        except Exception as exc:  # noqa: BLE001
            if (failed := npc_failure(exc, PORTRAITS_DOWN)) is None:
                raise
            return failed

    # --- the styles (S-4) -------------------------------------------------------------------------------------
    async def templates(self) -> dict:
        """The styles (presets first), the default, whether you may change them, and the model profiles that
        ship, for the editor's model picker: npc_maker's page's shape."""
        async def both(c):
            return await c.templates(), await c.profiles(), await c.role()
        r = await self._call(both)
        if not r["ok"]:
            return r
        listed, picks, role = r["value"]
        return {"ok": True, "default": str(listed.get("default") or ""), "templates": list(listed.get("templates") or []),
                "can_write": role in ("owner", "editor"), "is_admin": False,
                "profiles": picks.get("profiles") or {}, "samplers": list(picks.get("samplers") or []),
                "schedulers": list(picks.get("schedulers") or []), "built_in_id": str(picks.get("built_in_id") or "")}

    async def save(self, template_id: str | None, template: dict, revision: int | None) -> dict:
        """A new style (no id) or an edit at `revision`: {ok, id, revision, template, …}."""
        r = await self._call(lambda c: c.save_template(template_id or None, template, revision),
                             stale="Someone changed this style meanwhile; reopen it to see theirs.")
        return {"ok": True, **(r["value"] or {})} if r["ok"] else r

    async def import_styles(self, text: str) -> dict:
        """Styles from an exported file, made new styles of the project; nothing is overwritten. All or none."""
        if len((text or "").encode("utf-8")) > IMPORT_MAX:
            return {"ok": False, "error": "That file is over 1 MB: it isn't an exported portrait style."}
        r = await self._call(lambda c: c.import_templates(text or ""))
        if not r["ok"]:
            return r
        v = r["value"] or {}
        return {"ok": True, "imported": list(v.get("imported") or []), "notes": list(v.get("notes") or [])}

    async def delete(self, template_id: str) -> dict:
        r = await self._call(lambda c: c.delete_template(template_id))
        return {"ok": True} if r["ok"] else r

    async def set_default(self, template_id: str) -> dict:
        r = await self._call(lambda c: c.set_default(template_id))
        return {"ok": True, **(r["value"] or {})} if r["ok"] else r

    # --- Make a style with AI, and Try it (S-5) ----------------------------------------------------------------
    async def make_style(self, description: str, look_for: str = "", name: str = "", sources: list | None = None,
                         passages: list | None = None, request_id: str = "") -> dict:
        """Write a style with AI: a job; poll `job` for its draft (`result`)."""
        if not " ".join((description or "").split()):
            return {"ok": False, "error": "Describe the look you want first."}
        if len(sources or []) > SOURCES_MAX:
            return {"ok": False, "error": f"Up to {SOURCES_MAX} documents at a time."}
        r = await self._call(lambda c: c.style_job(description, look_for or "", name or "", sources or [],
                                                   passages, request_id or None))
        return _job(r)

    async def draw_sample(self, card_id: str, draft: dict, request_id: str = "") -> dict:
        """Try it: one picture of a character with the style as it is now, saved or not; kept with that
        character's candidates."""
        from services import cards
        from services.ne_client import Refused
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        try:
            npc_id = await cards.npc_id(cur, card_id)        # a moved character has another id in npc_maker
        except Refused as exc:
            return {"ok": False, "error": "that character no longer exists"} if exc.status == 404 else ne_failure(exc)
        except Exception as exc:  # noqa: BLE001
            if (failed := ne_failure(exc)) is None:
                raise
            return failed
        return _job(await self._call(lambda c: c.sample(npc_id, draft, request_id or None)))

    async def job(self, job_id: str) -> dict:
        """A style or sample job as it is now: {ok, id, state, progress, ahead, error, note, candidate_ids,
        result}."""
        return _job(await self._call(lambda c: c.job(job_id)))

    async def cancel(self, job_id: str) -> dict:
        return _job(await self._call(lambda c: c.cancel(job_id)))


SOURCES_MAX = 3                 # documents per style, a pasted passage counting as one (npc_maker's style_maker)


def _job(r: dict) -> dict:
    """npc_maker's job, in its page's shape."""
    if not r["ok"]:
        return r
    j = r["value"] or {}
    state = str(j.get("state") or "")
    return {"ok": True, "id": str(j.get("id") or ""), "state": state, "progress": str(j.get("progress") or ""),
            "ahead": int(j.get("ahead") or 0),
            "error": "The picture maker restarted. Start it again." if state == "lost" else str(j.get("error") or ""),
            "note": str(j.get("note") or ""), "candidate_ids": [str(i) for i in j.get("candidate_ids") or []],
            "result": j.get("result") if isinstance(j.get("result"), dict) else None}
