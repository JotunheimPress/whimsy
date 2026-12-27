"""BFF: your settings, your password, and for an admin everyone's accounts (WHIMSY_SERVICES_PLAN.md S-3, S-10, D-48).

The settings are the project's chat settings in narrative_engine, which its chats and campaigns read; the model
and its context window are narrative_engine's (its health route). Accounts are jp-auth's: the password is
changed there, and so are the accounts an admin adds, changes and deletes. jp-auth checks that the caller is an
admin; the check here only gives a plainer answer. Holds nothing between calls.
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


def _password_error(password: str) -> dict | None:
    if MIN_PASSWORD <= len(password or "") <= MAX_PASSWORD:
        return None
    return {"ok": False, "error": f"A password is {MIN_PASSWORD}–{MAX_PASSWORD} characters."}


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
        if (bad := _password_error(new)):
            return bad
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

    # ---- everyone's accounts (admin) ----
    async def _as_admin(self, call: str, *args, **kw):
        """(jp-auth's answer, None), or (None, what to tell the page)."""
        from services.jp_auth import AuthRefused, AuthUnavailable
        from whimsy_web import auth

        cur = await self._cur()
        if cur is None:
            return None, {"ok": False, "error": "not signed in", "signed_out": True}
        if cur.user.role != "admin":
            return None, {"ok": False, "error": "Only an admin manages accounts."}
        try:
            return await getattr(auth.client(), call)(await auth.access_token(cur.session), *args, **kw), None
        except auth.SignedOut:
            return None, {"ok": False, "error": "not signed in", "signed_out": True}
        except AuthUnavailable:
            return None, {"ok": False, "error": "Sign-in can't be reached right now.", "unavailable": True}
        except AuthRefused as exc:
            detail = exc.detail or "jp-auth refused that."
            return None, {"ok": False, "error": detail[:1].upper() + detail[1:]}

    async def users(self) -> dict:
        got, err = await self._as_admin("accounts")
        if err:
            return err
        cur = await self._cur()
        return {"ok": True, "me": cur.user.id if cur else "", "users": [
            {"id": a.id, "name": a.name, "is_admin": a.is_admin, "can_play": a.can_create_projects,
             "disabled": a.disabled} for a in got]}

    async def add_user(self, name: str, password: str) -> dict:
        """An account that can play at once: Whimsy makes its project at the first sign-in (D-15)."""
        if not (name or "").strip():
            return {"ok": False, "error": "A name is needed."}
        if (bad := _password_error(password)):
            return bad
        got, err = await self._as_admin("add_account", name, password, can_create_projects=True)
        return err or {"ok": True, "id": got.id, "name": got.name}

    async def _change(self, account_id: str, **change) -> dict:
        from whimsy_web import auth

        got, err = await self._as_admin("update_account", account_id, **change)
        if err:
            return err
        auth.recheck(account_id)
        return {"ok": True, "name": got.name}

    async def rename_user(self, account_id: str, name: str) -> dict:
        if not (name or "").strip():
            return {"ok": False, "error": "A name is needed."}
        return await self._change(account_id, name=name)

    async def set_user_password(self, account_id: str, password: str) -> dict:
        return _password_error(password) or await self._change(account_id, new_password=password)

    async def set_user_can_play(self, account_id: str, allowed: bool) -> dict:
        return await self._change(account_id, can_create_projects=allowed)

    async def set_user_disabled(self, account_id: str, disabled: bool) -> dict:
        return await self._change(account_id, disabled=disabled)

    async def delete_user(self, account_id: str) -> dict:
        """The account and its projects at jp-auth. narrative_engine has no project delete, so what it holds for
        them stays there, unreachable (D-48)."""
        from whimsy_web import auth

        _, err = await self._as_admin("delete_account", account_id)
        if err:
            return err
        auth.recheck(account_id)
        return {"ok": True}
