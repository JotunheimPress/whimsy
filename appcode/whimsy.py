"""Whimsy — the pytincture page (Ember's UX). Runs in the browser (Pyodide + wapyt).

PHASE 1 — the shell (PYTINCTURE_PLAN.md): the left rail (brand, tile nav, recent campaigns and chat scenes,
persona switcher, theme swatches, account), the top bar (search, backend
status, + Create), hash routing between screens, the five colourways, and the mobile
drawer. The screens themselves are placeholders until their phases (ui/views.py).

Conventions (shared with the Pytinc apps):
* BFF calls are ``await X().method()`` for async exports (no ``_async`` companion);
  every result is ``{"ok": ...}``.
* The UI is built in ``load_ui``, never ``__init__``.
* Import *names* from modules, never modules.
* DOM misses are ``JsNull``: falsy, but not ``None``.

The markup is hand-written (escaped) rather than wapyt widgets because Ember's look is the
point of the rewrite; wapyt supplies the context menu, toasts and dialogs.
"""
from __future__ import annotations

import js
from pyodide.ffi import create_once_callable, create_proxy

from wapyt import CellConfig, ContextMenu, ContextMenuConfig, LayoutConfig, MainWindow, MenuItem, message

from bff.shell import Shell
from ui.common import (Listeners, ago, attr, avatar_html, by_id, closest, esc, failed,
                       persona_url, portrait_url, sign_out, spawn, toast)
from bff.chat import Chat
from ui.campaign import CampaignView
from ui.creator import CreatorView
from ui.campaigns import CampaignsView
from ui.chat import ChatView
from ui.chats import ChatsView
from ui.discover import DiscoverView
from ui.hub import HubView
from ui.menu import FOOT, HOME, MENU, href, part, tabs
from ui.packs import PacksView
from ui.people import PersonasView, PresetsView, RelationshipsView
from ui.play import PlayView
from ui.portraits import PortraitStyleView
from ui.model_note import detail as model_detail, status_down, status_label
from ui.setup import SetupView
from ui.settings import HelpView, SettingsView
from ui.studio import StudioView
from ui.worlds import WorldsView

APP_ENTRYPOINT = "Whimsy"

SCREENS = {
    "play": PlayView,               # the home page (CLEAR_START_PLAN.md S-2)
    "relationships": RelationshipsView,     # the presets without an era
    "discover": DiscoverView, "create": StudioView, "chats": ChatsView,
    "personas": PersonasView, "presets": PresetsView, "settings": SettingsView,
    "chat": ChatView,
    "campaigns": CampaignsView, "campaign": CampaignView, "worlds": WorldsView, "packs": PacksView,
    "character": DiscoverView,      # Discover with a profile open: #/character/<id>
    "help": HelpView,
    "new-story": SetupView,         # a first story, step by step: #/new-story, then #/new-story/<id>/<step>
    "hub": HubView,                 # #/hub, or #/hub/<era|character|style>
    "create-ai": CreatorView,       # Create with AI (#62): the list, or #/create-ai/<id>
    "portrait-style": PortraitStyleView,   # #/portrait-style or #/portrait-style/<id> (PORTRAIT_PARITY_PLAN.md S-4)
}
THEMES = [("bone", "Bone", "#f5f1e8"), ("ember", "Ember", "#e8a33d"), ("moss", "Moss", "#9ec978"),
          ("dusk", "Dusk", "#b79df0"), ("harbor", "Harbor", "#7fb4d8")]
THEME_KEY = "whimsy.theme"     # the theme is this browser's own (WHIMSY_SERVICES_PLAN.md S-10)
STATUS_MS = 30_000
# The idle fold into long-term memory: 5 minutes after a reply (the classic page's
# SWEEP_IDLE_MS). The sweep is idempotent server-side.
SWEEP_IDLE_MS = 5 * 60 * 1000

_KEEP: list = []


def _proxy(fn):
    p = create_proxy(fn)
    _KEEP.append(p)            # held for the page's lifetime (timers)
    return p


def _local_get(key: str) -> str:
    try:
        return str(js.window.localStorage.getItem(key) or "")
    except Exception:  # noqa: BLE001 - private windows can refuse storage
        return ""


def _local_set(key: str, value: str) -> None:
    try:
        js.window.localStorage.setItem(key, value)
    except Exception:  # noqa: BLE001
        pass


class Whimsy(MainWindow):
    layout_config = LayoutConfig(rows=[CellConfig(id="app", grow=1)])

    # --- construction ------------------------------------------------------------
    def load_ui(self):
        self.shell: dict = {}
        self.ai_up: bool | None = None      # whether the AI that helps writing answers; None until it was asked
        self.screen = None
        self.route = ("", "")
        self.query = ""
        self.sweeps: dict = {}           # session id -> pending timer (one per chat)
        self.listeners = Listeners()
        self._sure_id = ""
        self._told_no_project = False
        self._leave_ok = False              # the player said yes to leaving unsaved work (npc_maker's router)
        self._asking_leave = False          # that question is open: a second click doesn't ask again
        self._load_css()
        self.set_theme("dark")
        self.apply_theme(_local_get(THEME_KEY) or "bone")
        js.document.title = "Whimsy"

        self.attach_html("app", self._skeleton())
        root = by_id("pt-app")
        self.listeners.on(root, "click", self._on_click)
        self.listeners.on(by_id("pt-q"), "keydown", self._on_search_key)
        self.listeners.on(by_id("pt-q"), "input", self._on_search_input)
        self.listeners.on(js.window, "hashchange", lambda _e: self._route())

        self.persona_menu = ContextMenu(ContextMenuConfig(items=[MenuItem(id="none", label="…")]))
        self.persona_menu.on_select(self._on_persona_pick)

        self._route()
        spawn(self.refresh(), "shell")
        spawn(self.refresh_status(), "status")
        js.setInterval(_proxy(lambda *_: spawn(self.refresh_status(), "status")), STATUS_MS)

    def _load_css(self) -> None:
        if by_id("pt-css"):
            return
        link = js.document.createElement("link")
        link.id = "pt-css"
        link.rel = "stylesheet"
        link.href = "/pstatic/whimsy.css"
        js.document.head.appendChild(link)

    def _skeleton(self) -> str:
        def entries(rows) -> str:
            return "".join(f'<a class="pt-tile" href="{href(r)}" data-tile="{r}"><i class="mdi {i}"></i>'
                           f'<span>{esc(label)}</span></a>' for r, label, i in rows)
        swatches = "".join(
            f'<button class="pt-swatch" data-theme="{t}" title="{esc(label)}"><i style="background:{dot}"></i></button>'
            for t, label, dot in THEMES)
        return (
            '<div class="pt-app" id="pt-app">'
            '<aside class="pt-side" id="pt-side">'
            '<a class="pt-brand" href="#/play"><span class="pt-logo">W</span>'
            '<span><b>Whimsy</b><small>stories you play</small></span></a>'
            f'<nav class="pt-nav" aria-label="Main">{entries(MENU)}</nav>'
            '<div class="pt-side-scroll" id="pt-lately">'
            '<div id="pt-camps"></div><div id="pt-recent"></div>'
            '</div>'
            f'<nav class="pt-nav pt-nav-foot" aria-label="Settings and guide">{entries(FOOT)}</nav>'
            '<div class="pt-side-foot">'
            '<button class="pt-btn pt-persona-btn" id="pt-persona" title="Who you are in chats">'
            '<span id="pt-persona-ava"></span><span class="pt-pname" id="pt-persona-name">…</span>'
            '<i class="mdi mdi-chevron-up"></i></button>'
            f'<div class="pt-themes"><span id="pt-theme-name">BONE</span>{swatches}</div>'
            '<div class="pt-me"><i class="mdi mdi-account-circle-outline"></i>'
            '<span class="pt-flex"><b id="pt-user">…</b> <span id="pt-role"></span></span>'
            '<button class="pt-btn ghost small" id="pt-signout">Sign out</button></div>'
            '</div>'
            '</aside>'
            '<div class="pt-veil" id="pt-veil"></div>'
            '<main class="pt-main">'
            '<header class="pt-top">'
            '<button class="pt-ibtn pt-burger" id="pt-burger" title="Menu"><i class="mdi mdi-menu"></i></button>'
            '<label class="pt-search" id="pt-search"><i class="mdi mdi-magnify"></i>'
            '<input id="pt-q" type="search" autocomplete="off" placeholder="Search the cast, tags…"></label>'
            '<span class="pt-spacer"></span>'
            '<span class="pt-status" id="pt-status" title="Backends">'
            '<span class="pt-dot" id="pt-dot-k"></span>'
            '<span class="pt-status-txt" id="pt-status-txt">checking…</span></span>'
            '</header>'
            '<div class="pt-view" id="pt-view"></div>'
            '</main>'
            '</div>')

    # --- theme -------------------------------------------------------------------
    def apply_theme(self, theme: str) -> None:
        names = {t: label for t, label, _ in THEMES}
        theme = theme if theme in names else "bone"
        js.document.documentElement.setAttribute("data-ptheme", theme)
        _local_set(THEME_KEY, theme)
        label = by_id("pt-theme-name")
        if label:
            label.textContent = names[theme].upper()
        for el in js.document.querySelectorAll(".pt-swatch"):
            el.classList.toggle("on", attr(el, "data-theme") == theme)


    # --- routing -------------------------------------------------------------------
    async def _ask_leave(self, target: str) -> None:
        if self._asking_leave:
            return
        self._asking_leave = True
        try:
            leave = await message.confirm("You have an unsaved portrait style. Leave it?",
                                          title="Leave without saving", ok_text="Leave", danger=True)
        finally:
            self._asking_leave = False
        if leave:
            self._leave_ok = True
            js.window.location.hash = f"#/{target}"

    def go(self, route: str) -> None:
        js.window.location.hash = f"#/{route}"

    def _route(self) -> None:
        raw = str(js.window.location.hash or "").lstrip("#").strip("/")
        name, _, arg = raw.partition("/")
        if name not in SCREENS:
            name, arg = HOME, ""
        js.document.getElementById("pt-app").classList.remove("drawer")
        if (name, arg) == self.route and self.screen is not None:
            return
        # Discover <-> a profile on it: open/close the modal in place, so the grid (and
        # its scroll position) survives instead of being rebuilt under the modal.
        if (name in ("discover", "character") and self.route[0] in ("discover", "character")
                and isinstance(self.screen, DiscoverView)):
            self.route = (name, arg)
            if name == "character" and arg:
                self.screen.open_profile(arg)
            elif self.screen.modal is not None:
                self.screen.modal.close()
            return
        unsaved = getattr(self.screen, "unsaved", None)
        if unsaved is not None and not self._leave_ok and unsaved():
            # Back to where we were (that hashchange finds the same route and stops), then ask.
            js.window.location.hash = "#/" + "/".join(p for p in self.route if p)
            spawn(self._ask_leave(raw), "leave unsaved")
            return
        self._leave_ok = False
        if self.screen is not None:
            try:
                self.screen.unmount()
            except Exception:  # noqa: BLE001
                js.console.error(f"[whimsy] unmount {self.route[0]} failed")
        self.route = (name, arg)
        view = by_id("pt-view")
        view.innerHTML = ""
        view.scrollTop = 0
        self._render_tabs()
        host = js.document.createElement("div")
        view.appendChild(host)
        self.screen = SCREENS[name](self, arg)
        self.screen.mount(host)
        for el in js.document.querySelectorAll(".pt-tile"):
            el.classList.toggle("on", attr(el, "data-tile") == part(name))
        by_id("pt-search").hidden = by_id("pt-lately").hidden = name == HOME      # home has both on it already
        self._mark_active_chat()

    # --- data ----------------------------------------------------------------------
    async def refresh(self) -> None:
        try:
            r = await Shell().shell()
        except Exception:  # noqa: BLE001 - offline, or the server is restarting: the call itself fails
            js.console.warn("[whimsy] the server didn't answer")
            r = {"ok": False, "error": "Whimsy's server didn't answer. Check your connection."}
        if failed(r, "load your library"):
            if self.screen is not None and hasattr(self.screen, "on_shell_failed"):
                self.screen.on_shell_failed((r or {}).get("error") or "Whimsy didn't answer.")
            return
        self.shell = r
        self._render_rail()
        if self.screen is not None and hasattr(self.screen, "on_shell"):
            self.screen.on_shell(r)

    async def refresh_status(self) -> None:
        r = await Shell().status()
        if not isinstance(r, dict) or not r.get("ok"):
            return
        k = r.get("kobold") or {}
        self.ai_up = bool(k.get("online"))
        if self.screen is not None and hasattr(self.screen, "on_status"):
            self.screen.on_status()
        ne = r.get("narrative_engine") or {}
        store, model = (ne.get("store") or {}).get("up"), ne.get("model") or {}
        signin = bool(r.get("jp_auth"))
        # The first thing that's down is named; all up shows the model.
        down = ("Sign-in offline" if not signin else "Story engine offline" if not ne
                else "Story store offline" if not store else "Model offline" if not model.get("online")
                else "KoboldCPP offline" if not k.get("online") else "")
        by_id("pt-dot-k").className = "pt-dot " + ("off" if down else "on")
        if down:
            text = status_down(down, model)
        else:
            name = str(model.get("model") or k.get("model") or "").split("/", 1)[-1]
            text = status_label(name, model)
        by_id("pt-status-txt").textContent = text
        ctx = model.get("context")
        by_id("pt-status").title = "\n".join([
            f"Sign-in (jp-auth): {'up' if signin else 'offline'}",
            "Story engine (narrative_engine): " + ("offline" if not ne else
                                                   "up" if store else "up, its store offline"),
            "Its model: " + (f"up · {model.get('model')}" + (f" · {ctx:,} tokens" if ctx else "")
                             if model.get("online") else "offline"),
            f"KoboldCPP: {'up · ' + str(k.get('model')) if k.get('online') else 'offline'}"]
            + ([model_detail(model)] if model_detail(model) else []))

    # --- memory sweep --------------------------------------------------------------
    def schedule_sweep(self, session_id: str, scenario: bool = False) -> None:
        """Arm (or re-arm) the idle fold of one chat into long-term memory. Scenario
        chats are never swept, as on the classic page. Timers are per chat, so
        moving on to another chat does not cancel the first one's fold."""
        if scenario or not session_id:
            return
        old = self.sweeps.pop(session_id, None)
        if old is not None:
            js.clearTimeout(old)

        def fire(*_):
            self.sweeps.pop(session_id, None)
            spawn(Chat().sweep(session_id), "memory sweep")

        # One-shot: frees itself after running (a re-armed timer's old callback is cleared
        # before it fires and is collected with it).
        self.sweeps[session_id] = js.setTimeout(create_once_callable(fire), SWEEP_IDLE_MS)

    # --- rail ----------------------------------------------------------------------
    def _render_rail(self) -> None:
        s = self.shell
        self._render_tabs()
        camps = s.get("campaigns") or []
        by_id("pt-camps").innerHTML = "<h4>Campaigns</h4>" + "".join(self._campaign_row(c) for c in camps[:5]) if camps else ""
        recent = s.get("recent") or []
        by_id("pt-recent").innerHTML = "<h4>Chats</h4>" + "".join(self._chat_row(c) for c in recent[:8]) if recent else ""
        p = s.get("persona") or {}
        by_id("pt-persona").hidden = not s.get("personas")      # nobody to switch to yet
        by_id("pt-persona-ava").innerHTML = avatar_html(
            p.get("name", "?"), persona_url(p["id"]) if p.get("has_portrait") else "", 28)
        by_id("pt-persona-name").textContent = p.get("name") or "No persona"
        me = s.get("me") or {}
        by_id("pt-user").textContent = me.get("username", "")
        by_id("pt-role").textContent = "· admin" if me.get("role") == "admin" else ""
        if s.get("project") is False and not self._told_no_project:
            self._told_no_project = True           # once per page load (D-16)
            toast("Your account can't make its Whimsy project yet. Ask an admin to let it create projects "
                  "(Settings → People → can play). Whimsy tries again by itself.", "warning", 15000)
        self._mark_active_chat()

    def _render_tabs(self) -> None:
        """The tabs of the part of the menu this page is in, above it; none on a page that isn't a tab."""
        old = by_id("pt-part")
        if old:
            old.remove()
        row = tabs(self.route[0], bool((self.shell or {}).get("npc_maker")))
        if row:
            by_id("pt-view").insertAdjacentHTML("afterbegin", '<nav class="pt-part" id="pt-part" aria-label="Pages">' + "".join(
                f'<a class="pt-pill{" on" if on else ""}" href="#/{r}"{" aria-current=page" if on else ""}>{esc(label)}</a>'
                for r, label, on in row) + '</nav>')

    def _chat_row(self, c: dict) -> str:
        who = c["character"] + (f" · {c['persona']}" if c.get("persona") else "")
        url = portrait_url(c["character_id"]) if c.get("has_portrait") else ""
        return (
            f'<a class="pt-citem" href="#/chat/{esc(c["id"])}" data-chat="{esc(c["id"])}" '
            f'title="{esc(ago(c.get("updated_at", "")))}">'
            + avatar_html(c["character"], url, 38)
            + f'<span class="pt-citem-txt"><span class="pt-citem-name">{esc(who)}</span>'
            f'<span class="pt-citem-sub">{esc(c.get("preview") or "No messages yet")}</span></span>'
            f'<button class="pt-citem-x" data-del="{esc(c["id"])}" title="Delete this chat">×</button>'
            '</a>')

    def _campaign_row(self, c: dict) -> str:
        url = (portrait_url(c["card_id"]) if c.get("card_id") else
               persona_url(c["persona_id"]) if c.get("persona_id") else "")
        sub = " · ".join(x for x in (c.get("place"), c.get("preview")) if x) or "The story starts with what you do"
        return (f'<a class="pt-citem" href="#/campaign/{esc(c["id"])}" data-camp="{esc(c["id"])}" '
                f'title="{esc(ago(c.get("updated_at", "")))}">'
                + avatar_html(c["name"], url, 38)
                + f'<span class="pt-citem-txt"><span class="pt-citem-name">{esc(c["name"])}</span>'
                f'<span class="pt-citem-sub">{esc(sub)}</span></span></a>')

    def _mark_active_chat(self) -> None:
        active = self.route[1] if self.route[0] == "chat" else ""
        for el in js.document.querySelectorAll("[data-chat]"):
            el.classList.toggle("on", attr(el, "data-chat") == active)
        camp = self.route[1] if self.route[0] == "campaign" else ""
        for el in js.document.querySelectorAll("[data-camp]"):
            el.classList.toggle("on", attr(el, "data-camp") == camp)

    # --- events --------------------------------------------------------------------
    def _on_click(self, ev) -> None:
        app = by_id("pt-app")
        if closest(ev, "#pt-burger"):
            app.classList.toggle("drawer")
            return
        if closest(ev, "#pt-veil"):
            app.classList.remove("drawer")
            return
        delete = closest(ev, "[data-del]")
        if delete:
            ev.preventDefault()
            ev.stopPropagation()
            self._two_tap_delete(delete)
            return
        swatch = closest(ev, "[data-theme]")
        if swatch:
            self.apply_theme(attr(swatch, "data-theme"))
            return
        if closest(ev, "#pt-persona"):
            self._open_persona_menu(ev)
            return
        if closest(ev, "#pt-signout"):
            spawn(sign_out(), "sign out")
            return
        if closest(ev, "a[href^='#']"):
            app.classList.remove("drawer")      # every navigation closes the drawer

    def _two_tap_delete(self, button) -> None:
        """Ember's pattern: × turns into a red "Sure?"; a second tap deletes."""
        sid = attr(button, "data-del")
        if self._sure_id != sid:
            for el in js.document.querySelectorAll(".pt-citem-x.sure"):
                el.classList.remove("sure")
                el.textContent = "×"
            self._sure_id = sid
            button.classList.add("sure")
            button.textContent = "Sure?"
            return
        self._sure_id = ""
        spawn(self._delete_chat(sid), "delete chat")

    async def _delete_chat(self, sid: str) -> None:
        r = await Shell().delete_chat(sid)
        if failed(r, "delete the chat"):
            return
        toast("Chat deleted.", "success")
        if self.route == ("chat", sid):
            self.go("chats")
        await self.refresh()

    def _open_persona_menu(self, ev) -> None:
        personas = self.shell.get("personas") or []
        active = (self.shell.get("persona") or {}).get("id")
        items = [MenuItem(id=f"p:{p['id']}",
                          label=p["name"] + (f" — {p['title']}" if p.get("title") else ""),
                          icon="mdi-check" if p["id"] == active else "mdi-account-outline")
                 for p in personas]
        items += [MenuItem(separator=True),
                  MenuItem(id="manage", label="Manage personas…", icon="mdi-cog-outline")]
        self.persona_menu.set_items(items)
        rect = by_id("pt-persona").getBoundingClientRect()
        self.persona_menu.show_at(rect.left, rect.top - 8)

    def _on_persona_pick(self, p) -> None:
        item = (p or {}).get("id") or ""
        if item == "manage":
            self.go("personas")
        elif item.startswith("p:"):
            spawn(self._use_persona(item[2:]), "persona")

    async def _use_persona(self, persona_id: str) -> None:
        r = await Shell().use_persona(persona_id)
        if failed(r, "switch persona"):
            return
        await self.refresh()
        toast(f"You are now {(self.shell.get('persona') or {}).get('name', 'that persona')}.", "success")

    def _on_search_input(self, _ev) -> None:
        self.query = str(by_id("pt-q").value or "")
        if self.screen is not None and hasattr(self.screen, "on_query"):
            self.screen.on_query(self.query)

    def _on_search_key(self, ev) -> None:
        if ev.key == "Enter" and not hasattr(self.screen, "on_query"):
            # Cast, Campaigns and Chats filter what they list; anywhere else, look in the cast.
            self.go("discover")
        elif ev.key == "Escape":
            by_id("pt-q").value = ""
            self._on_search_input(ev)
