"""BFF: your settings and your password (WHIMSY_SERVICES_PLAN.md S-3, S-10).

The settings are the project's chat settings in narrative_engine, which its chats and campaigns read; the model
and its context window are narrative_engine's (its health route). Accounts are jp-auth's: the password is
changed there, and an admin invites players and manages accounts in npc_maker (D-15). Holds nothing between calls.
"""
from __future__ import annotations

from pytincture.dataclass import backend_for_frontend

MIN_PASSWORD, MAX_PASSWORD = 10, 256         # jp-auth's rule

# The chat settings the Settings screen edits (narrative_engine's ChatSettings); others sent are left out.
SETTINGS = (
    "context_limit", "summarize_after", "keep_recent", "summary_max_tokens",
    "recall_enabled", "recall_top_k", "story_memory", "auto_facts_enabled", "auto_facts_max_new",
    "longterm_consolidate",
)
# The context windows offered (narrative_engine takes 0, the backend's, or 4096–131072).
CONTEXT_SIZES = (4096, 6144, 8192, 12288, 16384, 24576, 32768, 49152, 65536, 98304, 131072)


async def _model() -> dict:
    """{online, model, context, where, leaves_machine} from narrative_engine's health; offline and unknown when it
    can't say. `leaves_machine`: the text is sent to a third party (#74)."""
    from services import ne_client

    try:
        body = await ne_client.health()
    except ne_client.ServiceDown:
        body = {}
    found = body.get("model") if isinstance(body, dict) else None
    found = found if isinstance(found, dict) else {}      # an odd answer reads as not known
    ctx = found.get("context")
    return {"online": bool(found.get("online")), "model": str(found.get("model") or ""),
            "context": ctx if isinstance(ctx, int) and ctx > 0 else None,
            "where": str(found.get("where") or ""), "leaves_machine": found.get("leaves_machine") is True}


def _effective(limit: int, backend: int | None) -> int | None:
    """The window a reply gets: the chosen one, never above the backend's; None while the backend's is unknown."""
    if not backend:
        return limit or None
    return min(limit, backend) if limit else backend


@backend_for_frontend
class Account:
    def __init__(self, _user: dict = None) -> None:
        self._user = _user or {}

    async def _cur(self):
        from whimsy_web.auth import ctx_for

        return await ctx_for(self._user)

    async def settings(self) -> dict:
        from services.cards import _ne
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        settings, why = None, ""       # no project or narrative_engine down: the account part still shows
        try:
            found = await _ne(cur).get_chat_settings()
            settings = {k: found.get(k) for k in SETTINGS if k in found}
        except Exception as exc:  # noqa: BLE001 - narrative_engine's answer, else re-raised
            if (failed := ne_failure(exc)) is None:
                raise
            why = failed["error"]
        model = await _model()
        limit = int((settings or {}).get("context_limit") or 0)
        return {"ok": True, "settings": settings, "settings_error": why, "model": model,
                "context": {"backend": model["context"], "sizes": list(CONTEXT_SIZES),
                            "effective": _effective(limit, model["context"])},
                "me": {"username": cur.user.username, "role": cur.user.role},
                "password": {"min": MIN_PASSWORD, "max": MAX_PASSWORD}}

    async def save_settings(self, values: dict) -> dict:
        """PATCH narrative_engine's chat settings with the ones this screen edits; it checks the bounds."""
        from services.cards import _ne
        from whimsy_web.present import ne_failure

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        body = {k: v for k, v in (values or {}).items() if k in SETTINGS}
        try:
            saved = await _ne(cur).change_chat_settings(body)
        except Exception as exc:  # noqa: BLE001 - narrative_engine's answer, else re-raised
            if (failed := ne_failure(exc)) is None:
                raise
            errors = (getattr(exc, "problem", None) or {}).get("errors") or []
            if errors and isinstance(errors[0], dict):      # a bound it checks: "field: why", as before
                loc = [str(x) for x in errors[0].get("loc") or [] if str(x) != "body"]
                failed["error"] = f"{loc[-1] + ': ' if loc else ''}{errors[0].get('msg') or 'not allowed'}"
            return failed
        return {"ok": True, "settings": {k: saved.get(k) for k in SETTINGS if k in saved}}

    async def change_password(self, current: str, new: str) -> dict:
        """At jp-auth. This browser stays signed in; jp-auth ends the account's other sessions."""
        from whimsy_web import auth
        from services.jp_auth import AuthRefused, AuthUnavailable

        cur = await self._cur()
        if cur is None:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        if not MIN_PASSWORD <= len(new or "") <= MAX_PASSWORD:
            return {"ok": False, "error": f"A password is {MIN_PASSWORD}–{MAX_PASSWORD} characters."}
        try:
            token = await auth.access_token(cur.session)        # may refresh, which replaces the refresh token
            keep = auth.refresh_token(cur.session)             # so this is read after: this browser stays signed in
            await auth.client().change_password(token, current or "", new, keep)
        except auth.SignedOut:
            return {"ok": False, "error": "not signed in", "signed_out": True}
        except AuthUnavailable:
            return {"ok": False, "error": "Sign-in can't be reached right now.", "unavailable": True}
        except AuthRefused as exc:
            if exc.code == "forbidden":
                return {"ok": False, "error": "The current password is wrong."}
            detail = exc.detail or "jp-auth refused that."
            return {"ok": False, "error": detail[:1].upper() + detail[1:]}
        return {"ok": True}
