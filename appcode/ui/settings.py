"""Settings (one page, in sections) and the in-app Guide.

The project's chat settings, kept by narrative_engine and read by its chats and campaigns, each with its
explanation: the context window, the memory tuning, recall and automatic facts. The model and its window are
narrative_engine's. The password is jp-auth's, and so are the accounts an admin adds, changes and deletes here
(WHIMSY_SERVICES_PLAN.md S-3, S-10, D-48).
"""
from __future__ import annotations


import js

from wapyt import message

from bff.account import Account
from ui.common import Listeners, attr, by_id, closest, esc, failed, post, spawn, toast, upload_parts
from ui.model_note import detail as model_detail

# (key, label, kind, extra, hint). kind: check | range(min, max, step, fmt) | text | select(options)
GROUPS = [
    ("model", "Model", [
        ("context_limit", "Context window", "context", None,
         "How much the model reads per reply: the system prompt, memory and the recent chat. "
         "When a chat outgrows it, the oldest messages are left out (the summary already "
         "holds them), never the character or her memory. Larger windows remember more "
         "word for word but reply slower and use more VRAM."),
    ]),
    ("memory", "Memory", [
        ("summarize_after", "Summarize after", "range", (6, 60, 2, "{} messages"),
         "Fold older turns into the running summary once this many un-summarized messages pile up. "
         "Lower summarizes sooner (cheaper prompt, more lossy)."),
        ("keep_recent", "Keep recent verbatim", "range", (2, 40, 2, "{} messages"),
         "The most recent turns are always sent word for word, never summarized."),
        ("summary_max_tokens", "Summary length", "range", (100, 1000, 50, "{} tokens"),
         "How long the “story so far” grows before its oldest notes are condensed. Raise it to keep more detail."),
        ("recall_enabled", "Semantic recall", "check", None,
         "Look up related moments from earlier chats and slip the few that match into the context. "
         "Runs on the CPU; uses no VRAM."),
        ("recall_top_k", "Recall depth", "range", (1, 10, 1, "{} snippets"),
         "How many remembered snippets may be injected per turn. Shares the long-term budget."),
        ("story_memory", "Remember the story", "check", None,
         "Keep a running record of what happened (a short note per stretch of the chat) and of "
         "the people, places and things the story mentions, and recall them when they come up "
         "again. One-off scenes get their own. Adds one short model call each time memory is "
         "folded."),
        ("auto_facts_enabled", "Remember facts automatically", "check", None,
         "Pull durable facts (names, allergies, preferences) out of finished conversations into "
         "long-term memory. They show as AUTO in a chat's Memory, where you can edit or remove them."),
        ("auto_facts_max_new", "Facts per conversation", "range", (1, 10, 1, "{} at most"),
         "Ceiling on how many may be added from one swept conversation."),
        ("longterm_consolidate", "Consolidate long-term memory", "check", None,
         "Each chat adds new notes without rewriting the old ones, and a finished chat gets one "
         "tidy-up that removes notes that stopped being true. Off: the whole memory is rewritten "
         "every time, which can slowly lose older details."),
    ]),
]


def _fmt(fmt: str, v) -> str:
    try:
        return fmt.format(float(v)) if "{:" in fmt else fmt.format(int(float(v)) if float(v).is_integer() else v)
    except (TypeError, ValueError):
        return str(v)



class SettingsView:
    def __init__(self, app, arg: str = "") -> None:
        self.app = app
        self.root = None
        self.data: dict = {}
        self.listeners = Listeners()

    def mount(self, root) -> None:
        self.root = root
        root.innerHTML = '<div class="pt-chat-loading"><span class="pt-spin"></span></div>'
        self.listeners.on(root, "click", self._on_click)
        self.listeners.on(root, "input", self._on_input)
        self.listeners.on(root, "change", self._on_change)
        spawn(self.load(), "settings")

    def unmount(self) -> None:
        self.listeners.clear()
        self.root = None

    async def load(self) -> None:
        r = await Account().settings()
        if self.root is None or failed(r, "load your settings"):
            return
        self.data = r
        self.render()
        self._context_check()
        if r["me"]["role"] == "admin":
            await self.load_people()

    def _control(self, key, label, kind, extra, hint) -> str:
        v = self.data["settings"].get(key)
        if kind == "check":
            return (f'<label class="pt-setting check"><input type="checkbox" data-s="{key}"{" checked" if v else ""}>'
                    f'<span><b>{label}</b><small>{hint}</small></span></label>')
        if kind == "range":
            lo, hi, step, fmt = extra
            return (f'<label class="pt-setting"><span><b>{label}</b> · <output data-o="{key}" data-fmt="{esc(fmt)}">{esc(_fmt(fmt, v))}</output></span>'
                    f'<input type="range" data-s="{key}" data-kind="num" min="{lo}" max="{hi}" step="{step}" value="{v}">'
                    f'<small>{hint}</small></label>')
        if kind == "text":
            return (f'<label class="pt-setting"><span><b>{label}</b></span>'
                    f'<input type="text" data-s="{key}" value="{esc(v or "")}" placeholder="{esc(extra or "")}">'
                    + (f'<small>{hint}</small>' if hint else "") + '</label>')
        if kind == "context":
            ctx = self.data.get("context") or {}
            backend = ctx.get("backend")
            opts = [("0", "Auto — " + (f"{backend:,} tokens (the backend's limit)" if backend
                                        else "the backend's limit"))]
            sizes = list(ctx.get("sizes") or [])
            if v and int(v) not in sizes:            # set elsewhere (narrative_engine takes any 4096–131072)
                sizes = sorted(sizes + [int(v)])
            opts += [(str(n), f"{n:,} tokens" + ("" if not backend or n <= backend
                                                 else " — above the backend's limit"))
                     for n in sizes]
            html = "".join(f'<option value="{o}"{" selected" if o == str(v or 0) else ""}>{esc(t)}</option>'
                           for o, t in opts)
            return (f'<label class="pt-setting"><span><b>{label}</b></span>'
                    f'<select data-s="{key}" id="set-ctx">{html}</select>'
                    '<small id="set-ctx-note" class="pt-warn" hidden></small>'
                    f'<small>{hint}</small></label>')
        if kind == "select":
            opts = "".join(f'<option value="{esc(o)}"{" selected" if str(o) == str(v or "") else ""}>{esc(t)}</option>'
                           for o, t in extra)
            return (f'<label class="pt-setting"><span><b>{label}</b></span><select data-s="{key}">{opts}</select>'
                    + (f'<small>{hint}</small>' if hint else "") + '</label>')
        return ""

    def _model_line(self) -> str:
        """The story engine's model, as its health says."""
        m = self.data.get("model") or {}
        if not m.get("online"):
            return ('<p class="pt-dim" id="set-model-line">The story engine\'s model is offline right now; '
                    'these settings still save.</p>')
        ctx = m.get("context")
        note = model_detail(m)
        return (f'<p class="pt-dim" id="set-model-line">The story engine runs <b>{esc(m.get("model") or "a model")}</b>'
                + (f", with {ctx:,} tokens of context" if ctx else "") + '.'
                + (f' <b class="pt-warn" id="set-model-leaves">{esc(note)}</b>' if note else "") + '</p>')

    def render(self) -> None:
        me = self.data["me"]
        if self.data.get("settings") is None:       # no project yet, or the story engine is down
            groups = ('<section class="pt-sec" id="set-unavailable"><h2>Story settings</h2>'
                      f'<p class="pt-warn">They can\'t be shown right now: {esc(self.data.get("settings_error") or "")}</p>'
                      '</section>')
        else:
            groups = "".join(
                f'<section class="pt-sec" id="set-{gid}"><h2>{title}</h2>'
                + (self._model_line() if gid == "model" else "")
                + "".join(self._control(*row) for row in rows) + '</section>'
                for gid, title, rows in GROUPS)
        bar = ('' if self.data.get("settings") is None else
               '<div class="pt-studio-bar"><span class="pt-dim" id="set-status"></span><span class="pt-flex"></span>'
               '<button class="pt-btn primary" data-act="save"><i class="mdi mdi-content-save-outline"></i>'
               'Save settings</button></div>')
        self.root.innerHTML = (
            '<div class="pt-page pt-settings"><div class="pt-studio-head"><div><div class="pt-kicker">whimsy</div>'
            '<h1 class="pt-h1">Settings</h1></div>'
            '<div class="pt-studio-headbtns"><a class="pt-btn" href="#/help"><i class="mdi mdi-book-open-variant"></i>Guide</a></div></div>'
            '<section class="pt-sec" id="set-account"><h2>Account</h2>'
            f'<p>Signed in as <b>{esc(me["username"])}</b>{" · admin" if me["role"] == "admin" else ""}.</p>'
            '<div class="pt-row3">'
            '<label class="pt-setting"><span><b>Current password</b></span><input type="password" id="pw-cur" autocomplete="current-password"></label>'
            f'<label class="pt-setting"><span><b>New password</b></span><input type="password" id="pw-new" autocomplete="new-password" minlength="{self._pw()[0]}" maxlength="{self._pw()[1]}"></label>'
            '<label class="pt-setting"><span>&nbsp;</span><button class="pt-btn" data-act="password">Change password</button></label>'
            '</div><p class="pt-dim">Your account is the same in every app that signs in through jp-auth.</p></section>'
            + (self._people() if me["role"] == "admin" else "") +
            '<section class="pt-sec" id="set-library"><h2>Your library <small>to move it to another Whimsy</small></h2>'
            '<p>Export saves your characters, personas, worlds, campaigns, settings and where each relationship '
            'starts as one file, for a clean start elsewhere: playthroughs, chats and memories stay here. Import adds '
            'a file like that to this account: anything you already have stays as it is. Passwords and other '
            'people\'s libraries never go in the file.</p>'
            '<div class="pt-row">'
            '<a class="pt-btn" id="lib-export" href="/pmedia/library/export" download>'
            '<i class="mdi mdi-download"></i>Export my library</a>'
            '<label class="pt-btn" id="lib-import"><i class="mdi mdi-upload"></i>Import a library…'
            '<input type="file" id="lib-file" accept=".zip,application/zip" hidden></label>'
            '<span class="pt-dim" id="lib-status"></span></div></section>'
            + groups + bar
            + '</div>')

    # ---- everyone's accounts (admin) ----
    def _people(self) -> str:
        lo, hi = self._pw()
        return (
            '<section class="pt-sec" id="set-people"><h2>People <small>who can sign in</small></h2>'
            '<div id="people-list"><span class="pt-spin small"></span></div>'
            '<div class="pt-row3">'
            '<label class="pt-setting"><span><b>Name</b></span>'
            '<input type="text" id="new-name" maxlength="64" autocomplete="off" autocapitalize="off"></label>'
            f'<label class="pt-setting"><span><b>First password</b></span>'
            f'<input type="text" id="new-pass" placeholder="at least {lo} characters" maxlength="{hi}" autocomplete="off" autocapitalize="off" spellcheck="false"></label>'
            '<label class="pt-setting"><span>&nbsp;</span><button class="pt-btn" data-act="add-person">'
            '<i class="mdi mdi-account-plus-outline"></i>Add person</button></label></div>'
            '<p class="pt-dim">Tell them the name and password; they can change the password here once signed in. '
            'The account also works in the other apps that sign in through jp-auth.</p></section>')

    async def load_people(self) -> None:
        r = await Account().users()
        box = by_id("people-list")
        if self.root is None or not box:
            return
        if failed(r, "list the accounts"):
            box.innerHTML = '<p class="pt-warn">The accounts can\'t be shown right now.</p>'
            return
        rows = []
        for u in r["users"]:
            me = u["id"] == r["me"]
            tags = (('<span class="pt-tag">admin</span>' if u["is_admin"] else "")
                    + ('<span class="pt-tag">disabled</span>' if u["disabled"] else "")
                    + ('<span class="pt-dim">you</span>' if me else ""))

            def button(what: str, label: str, danger: bool = False) -> str:
                return (f'<button class="pt-btn small{" danger" if danger else ""}" data-person="{what}">{label}</button>')
            rows.append(
                f'<div class="pt-urow" data-uid="{esc(u["id"])}" data-name="{esc(u["name"])}">'
                f'<i class="mdi mdi-account-circle-outline"></i><b>{esc(u["name"])}</b>{tags}<span class="pt-flex"></span>'
                '<label class="pt-check" title="Whimsy may make a place for their characters and games">'
                f'<input type="checkbox" data-play{" checked" if u["can_play"] else ""}> can play</label>'
                + button("rename", "Rename")
                + ("" if me else button("password", "Set password")
                   + button("enable" if u["disabled"] else "disable", "Enable" if u["disabled"] else "Disable")
                   + button("delete", "Delete", True))
                + '</div>')
        box.innerHTML = "".join(rows)

    async def _add_person(self) -> None:
        name, pw = str(by_id("new-name").value).strip(), str(by_id("new-pass").value)
        lo, hi = self._pw()
        if not name or not lo <= len(pw) <= hi:
            toast("A name is needed." if not name else f"A password is {lo}–{hi} characters.", "warning")
            return
        r = await Account().add_user(name, pw)
        if failed(r, "add the account"):
            return
        by_id("new-name").value = by_id("new-pass").value = ""
        toast(f"{r['name']} can sign in now.", "success")
        await self.load_people()

    async def _person(self, what: str, uid: str, name: str) -> None:
        if what == "rename":
            new = await message.prompt("They sign in with the new name from now on.", title=f"Rename {name}",
                                       value=name, ok_text="Rename")
            if not new or not new.strip() or new.strip() == name:
                return
            r, done = await Account().rename_user(uid, new), f"{name} is now {new.strip()}."
        elif what == "password":
            lo, hi = self._pw()
            new = await message.prompt(f"{lo}–{hi} characters. They are signed out everywhere and sign in with this one.",
                                       title=f"New password for {name}", ok_text="Set password", password=True)
            if not new:
                return
            r, done = await Account().set_user_password(uid, new), f"{name} has a new password."
        elif what == "disable":
            if not await message.confirm("They are signed out everywhere and can't sign in until you enable them again. "
                                         "Nothing of theirs is deleted.", title=f"Disable {name}?", ok_text="Disable"):
                return
            r, done = await Account().set_user_disabled(uid, True), f"{name} is disabled."
        elif what == "enable":
            r, done = await Account().set_user_disabled(uid, False), f"{name} can sign in again."
        elif what == "delete":
            if not await message.confirm("This can't be undone. The account goes from every app that signs in through "
                                         "jp-auth, and nobody can open their characters and games any more. "
                                         "To only keep them out, disable the account instead.",
                                         title=f"Delete {name}?", ok_text="Delete", danger=True):
                return
            r, done = await Account().delete_user(uid), f"{name} is deleted."
        else:
            return
        if not failed(r, "change the account"):
            toast(done, "success")
        await self.load_people()

    async def _can_play(self, uid: str, name: str, allowed: bool) -> None:
        r = await Account().set_user_can_play(uid, allowed)
        if not failed(r, "change the account"):
            toast(f"{name} can play now." if allowed else
                  f"{name} can't start a new library. One they already have stays theirs.", "success")
        await self.load_people()

    def _on_change(self, ev) -> None:
        play = closest(ev, "[data-play]")
        if play:
            row = play.closest("[data-uid]")
            spawn(self._can_play(attr(row, "data-uid"), attr(row, "data-name"), bool(play.checked)), "can play")
        elif str(getattr(ev.target, "id", "")) == "lib-file":
            spawn(self._import_library(ev.target), "import library")
        else:
            self._touched(ev.target)
            self._context_check()

    def _touched(self, el) -> None:
        """Mark a control the player changed: Save sends only those, so a value the screen can't show as stored
        (a slider's range is narrower than narrative_engine's bounds) is never written back clamped."""
        if attr(el, "data-s"):
            el.setAttribute("data-dirty", "1")

    async def _import_library(self, inp) -> None:
        """Upload in parts (the server takes at most 8 MiB a request), then merge."""
        if not inp.files.length or getattr(self, "_importing", False):
            return
        file, status, label = inp.files.item(0), by_id("lib-status"), by_id("lib-import")
        inp.value = ""          # taken now: clearing it later could drop a file picked meanwhile
        self._importing = True
        label.classList.add("disabled")
        inp.disabled = True
        try:
            upload = await upload_parts("/pmedia/library/import", file, status)
            if not upload:
                return
            status.textContent = "Importing…"
            r = await post(f"/pmedia/library/import/{upload}/finish")
            if r.get("_error"):
                toast(f"Import failed: {r['_error']}", "error", 10000)
                return
            # Name what has a name (characters, worlds…), count the rest (settings, relationship starts).
            kept = r["report"].get("skipped_items") or []
            named = [x["name"] for x in kept if x.get("kind") not in ("pairings", "chat_settings") and x.get("name")]
            text = r["summary"]
            if named:
                more = sum((r["report"].get("skipped") or {}).values()) - min(len(named), 20)
                text += "\n\nAlready here, so left as they are: " + ", ".join(named[:20]) + (
                    f" and {more} more" if more else "") + "."
            await message.alert(text, title="Library imported")
            await self.app.refresh()
        finally:
            self._importing = False
            status.textContent = ""
            inp.disabled = False
            label.classList.remove("disabled")

    def _on_input(self, ev) -> None:
        key = attr(ev.target, "data-s")
        if not key:
            return
        self._touched(ev.target)
        out = self.root.querySelector(f'[data-o="{key}"]')
        if out:
            out.textContent = _fmt(attr(out, "data-fmt"), ev.target.value)
        by_id("set-status").textContent = "Unsaved changes"

    def _context_check(self) -> None:
        """Say when the chosen window is more than the story engine's model has."""
        box, sel = by_id("set-ctx-note"), by_id("set-ctx")
        if not box or not sel:
            return
        backend = (self.data.get("context") or {}).get("backend")
        want = int(str(sel.value) or 0)
        if not backend:
            box.hidden = False
            box.innerHTML = "The story engine can't say its model's limit right now; Auto uses it once it can."
            return
        box.hidden = not (want > backend)
        box.innerHTML = (f"The model runs at <b>{backend:,}</b> tokens, so {backend:,} is used. "
                         "To go higher, set <code>KOBOLDCPP_CONTEXT</code> in "
                         "<code>koboldcpp/model.env</code> and restart KoboldCPP.")

    def collect(self) -> dict:
        """The controls the player changed since the page loaded or last saved."""
        values = {}
        for el in self.root.querySelectorAll("[data-s][data-dirty]"):
            key = attr(el, "data-s")
            if key == "context_limit":
                values[key] = int(str(el.value) or 0)
            elif str(el.type) == "checkbox":
                values[key] = bool(el.checked)
            elif attr(el, "data-kind") == "num":
                n = float(el.value)
                values[key] = int(n) if n.is_integer() else n
            else:
                values[key] = str(el.value)
        return values

    def _on_click(self, ev) -> None:
        person = closest(ev, "[data-person]")
        if person:
            row = person.closest("[data-uid]")
            spawn(self._person(attr(person, "data-person"), attr(row, "data-uid"), attr(row, "data-name")), "account")
            return
        act = closest(ev, "[data-act]")
        if act:
            which = attr(act, "data-act")
            if which == "save":
                spawn(self._save(), "save settings")
            elif which == "password":
                spawn(self._password(), "password")
            elif which == "add-person":
                spawn(self._add_person(), "add person")

    async def _save(self) -> None:
        r = await Account().save_settings(self.collect())
        if failed(r, "save settings"):
            return
        by_id("set-status").textContent = "Saved"
        self.data["settings"] = r["settings"]
        for el in self.root.querySelectorAll("[data-dirty]"):
            el.removeAttribute("data-dirty")
        toast("Settings saved.", "success")

    def _pw(self) -> tuple:
        rule = self.data.get("password") or {}
        return int(rule.get("min") or 10), int(rule.get("max") or 256)

    async def _password(self) -> None:
        cur, new = str(by_id("pw-cur").value), str(by_id("pw-new").value)
        lo, hi = self._pw()
        if not lo <= len(new) <= hi:
            toast(f"A password is {lo}–{hi} characters.", "warning")
            return
        r = await Account().change_password(cur, new)
        if failed(r, "change the password"):
            return
        by_id("pw-cur").value = ""
        by_id("pw-new").value = ""
        toast("Password changed. Your other signed-in devices are signed out.", "success")



class HelpView:
    """The guide (whimsy_web/assets/help.html, served at /pmedia/help.html)."""

    def __init__(self, app, arg: str = "") -> None:
        self.app = app
        self.root = None
        self.listeners = Listeners()

    def mount(self, root) -> None:
        self.root = root
        root.innerHTML = '<div class="pt-page pt-help"><div class="pt-kicker">guide</div><div id="help-body">…</div></div>'
        self.listeners.on(root, "click", self._on_click)
        from ui.common import spawn as _spawn

        _spawn(self.load(), "help")

    def unmount(self) -> None:
        self.listeners.clear()
        self.root = None

    async def load(self) -> None:
        resp = await js.fetch("/pmedia/help.html", js.JSON.parse('{"credentials":"same-origin"}'))
        if self.root is None:
            return
        # Our own page from our own template — trusted markup, not user content.
        by_id("help-body").innerHTML = str(await resp.text()) if resp.ok else "The guide could not be loaded."

    def _on_click(self, ev) -> None:
        btn = closest(ev, ".help-copy")
        if not btn:
            return
        pre = btn.closest(".help-example").querySelector("pre")
        js.navigator.clipboard.writeText(pre.textContent)
        btn.textContent = "Copied ✓"
