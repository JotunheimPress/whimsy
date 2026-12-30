"""Worlds and their eras: where campaigns are played (RPG_PLAN.md phase 6). On screen a `world` is an era, and one of
`kind: "setting"` a World (CLEAR_START_PLAN.md D-1).

A world has rules, narrator guidance, a cast of library characters and a lorebook whose
entries say who may know them (visibility, D5). Campaigns read a world and never change it.
Seed packs come in from the Campaigns screen (narrative_engine imports them); this is where they are edited.
"""
from __future__ import annotations

import js
from pyodide.ffi import create_once_callable

from wapyt import message

from bff.campaigns import Campaigns
from ui.common import Listeners, Modal, attr, closest, download_json, esc, failed, spawn, toast
from ui.hub_share import ShareDialog, share_button
from ui.shared_secrets import SecretsEditor, people_of, split
from ui.timeline import TimelineEditor
from ui.world_rows import inherited, tree
from ui.writing_style import read_style, style_box

VISIBILITY = [("public", "Everyone"), ("family", "Family"), ("restricted", "Only those listed"),
              ("narrator", "Narrator only"), ("undiscovered", "Hidden until found")]
VIS_HELP = ("Who may know it: <b>Everyone</b>; <b>Family</b> (characters in the family group); "
            "<b>Only those listed</b>; <b>Narrator only</b> (shapes the world, never said); "
            "<b>Hidden until found</b> (the player learns it only by finding it in play). "
            "Characters also know their own secrets.")


def world_lore_row(e: dict, i: int, characters: list) -> str:
    vis = e.get("visibility") or "public"
    vsel = "".join(f'<option value="{v}"{" selected" if v == vis else ""}>{t}</option>' for v, t in VISIBILITY)
    access = set(e.get("access") or [])
    who = "".join(f'<label class="pt-check"><input type="checkbox" data-access="{esc(c["id"])}"'
                  f'{" checked" if c["id"] in access else ""}>{esc(c["name"])}</label>' for c in characters)
    return (f'<div class="pt-rep-row" data-rep="wlore" data-idx="{i}">'
            '<div class="pt-lore-top">'
            f'<input type="text" data-wl="name" value="{esc(e.get("name") or "")}" placeholder="Title" maxlength="120">'
            f'<select data-wl="visibility" title="Who may know it">{vsel}</select>'
            f'<label class="pt-check"><input type="checkbox" data-wl="constant"{" checked" if e.get("constant") else ""}>Always</label>'
            '<button class="pt-mbtn" data-rm="1" title="Remove entry"><i class="mdi mdi-close"></i></button></div>'
            f'<input type="text" data-wl="keys" value="{esc(", ".join(e.get("keys") or []))}" placeholder="Trigger words, comma separated">'
            f'<textarea rows="2" data-wl="content" placeholder="The fact itself, one short self-contained note">{esc(e.get("content") or "")}</textarea>'
            '<div class="pt-lore-top">'
            f'<input type="text" data-wl="tags" value="{esc(", ".join(e.get("tags") or []))}" placeholder="Tags">'
            f'<input type="number" data-wl="priority" value="{int(e.get("priority") or 10)}" min="0" max="100" title="Priority: higher comes first">'
            '</div>'
            + (f'<details class="pt-access"><summary>Known from the start by ({len(access)})</summary>{who}</details>'
               if characters else "")
            + '</div>')


def read_world_lore(root, originals: list) -> list:
    out = []
    for row in root.querySelectorAll('[data-rep="wlore"]'):
        idx = attr(row, "data-idx")
        e = dict(originals[int(idx)]) if idx.isdigit() and int(idx) < len(originals) else {}

        def get(k, row=row):
            return row.querySelector(f'[data-wl="{k}"]')
        e["name"] = str(get("name").value).strip()
        e["visibility"] = str(get("visibility").value)
        e["constant"] = bool(get("constant").checked)
        e["keys"] = [k.strip() for k in str(get("keys").value).split(",") if k.strip()]
        e["content"] = str(get("content").value).strip()
        e["tags"] = [k.strip() for k in str(get("tags").value).split(",") if k.strip()]
        try:
            e["priority"] = int(str(get("priority").value) or 10)
        except ValueError:
            e["priority"] = 10
        e["access"] = [attr(b, "data-access") for b in row.querySelectorAll("[data-access]") if b.checked]
        e.setdefault("enabled", True)
        if e["content"]:
            out.append(e)
    return out


class WorldsView:
    def __init__(self, app, arg: str = "") -> None:
        self.app = app
        self.arg = arg
        self.root = None
        self.data: dict = {}
        self.listeners = Listeners()
        self.editor = None

    def mount(self, root) -> None:
        self.root = root
        root.innerHTML = ('<div class="pt-page"><div class="pt-studio-head"><h1 class="pt-h1">Your <em>worlds</em></h1>'
                          '<div class="pt-studio-headbtns"><button class="pt-btn primary" data-ai-world="1" title="The AI asks about '
                          'the world, one question at a time, and can read your notes">Build a world</button>'
                          '<button class="pt-btn" data-new="1" disabled>Write one yourself</button>'
                          '<label class="pt-btn" title="A SillyTavern World Info file, a character card (its lorebook) '
                          'or a world or era exported from Whimsy"><i class="mdi mdi-file-import-outline"></i>Import'
                          '<input type="file" id="wd-import" accept=".json,application/json" hidden></label></div></div>'
                          '<p class="pt-lead">A world is where stories happen: the Wizarding World, Amber. An era is one time in it, '
                          'with its own cast. Campaigns are played in an era and never change it.</p>'
                          '<div id="wd-list"></div></div>')
        self.listeners.on(root, "click", self._on_click)
        self.listeners.on(root, "change", self._on_change)
        spawn(self.load(), "worlds")

    def unmount(self) -> None:
        self.listeners.clear()
        if self.editor is not None:
            self.editor.modal.close()
        self.root = None

    async def load(self) -> None:
        r = await Campaigns().worlds()
        if self.root is None or failed(r, "list your worlds"):
            return
        self.data = r
        self.root.querySelector("[data-new]").disabled = False       # its form lists the characters, so not before
        self.render()
        if self.arg:
            w = next((x for x in r["worlds"] if x["id"] == self.arg), None)
            self.arg = ""
            if w:
                self.editor = WorldEditor(self, w)

    def render(self) -> None:
        self.root.querySelector("#wd-list").innerHTML = "".join(self._world(w) for w in tree(self.data)) or (
            '<div class="pt-empty"><div class="pt-empty-ico"><i class="mdi mdi-earth"></i></div>No worlds yet. Build one, '
            'or <a href="#/play">play the one that comes with Whimsy</a>.</div>')

    def _world(self, w: dict) -> str:
        """A World and its eras. One that is only an era has no World to edit yet (D-13)."""
        alone = not w["id"]
        more = ("" if alone and not self.data.get("eras") else
                f'<button class="pt-btn" data-{"second" if alone else "era"}="{esc(w["eras"][0]["id"] if alone else w["id"])}">'
                '<i class="mdi mdi-plus"></i>Add an era</button>')
        edit = "" if alone else f'<button class="pt-btn" data-edit="{esc(w["id"])}">Edit world</button>'
        eras = "".join(self._era(e) for e in w["eras"]) or (
            '<p class="pt-play-more">No era yet. A story is played in one: add the first.</p>')
        return (f'<section class="pt-world"><div class="pt-world-h"><div><p class="pt-kicker">World</p><h2>{esc(w["name"])}</h2>'
                + (f'<p>{esc(w["about"])}</p>' if w["about"] else "") + f'</div>{edit}{more}</div>'
                f'<div class="pt-world-eras">{eras}</div></section>')

    def _era(self, e: dict) -> str:
        eid = esc(e["id"])
        rows = "".join(f'<li><span>{esc(c["name"])}</span><a class="pt-btn small{" primary" if c["go"] == "Continue" else ""}" '
                       f'href="{esc(c["href"])}" aria-label="{c["go"]}: {esc(c["name"])}">{c["go"]}</a></li>' for c in e["campaigns"])
        return (f'<article class="pt-era"><div class="pt-era-h"><div><p class="pt-kicker">Era</p><h3>{esc(e["name"])}</h3>'
                + (f'<p class="pt-era-about">{esc(e["about"])}</p>' if e["about"] else "")
                + f'</div><button class="pt-btn small" data-edit="{eid}" aria-label="Edit {esc(e["name"])}">Edit</button></div>'
                f'<div><p class="pt-kicker">Cast</p><p>{esc(", ".join(e["cast"])) or "<span class=pt-dim>Nobody yet.</span>"}</p></div>'
                '<div><p class="pt-kicker">Campaigns</p>'
                + (f'<ul>{rows}</ul>' if rows else '<p class="pt-dim">None yet.</p>') + '</div>'
                f'<div class="pt-era-btns"><button class="pt-btn small" data-camp-in="{eid}">New campaign in this era</button>'
                f'<button class="pt-btn small" data-someone="{eid}">Add someone</button></div></article>')

    def _choose(self, title: str, options: list) -> None:
        """A small dialog with one button per way: `[(label, what it does, handler)]`."""
        modal = Modal(f'<div class="pt-form pt-pad"><h2>{esc(title)}</h2><div class="pt-chatlist">' + "".join(
            f'<button class="pt-crow" data-way="{i}"><span class="pt-crow-txt"><span class="pt-crow-name">{esc(label)}</span>'
            f'<span class="pt-crow-sub">{esc(text)}</span></span></button>' for i, (label, text, _) in enumerate(options))
            + '</div><div class="pt-form-actions"><button class="pt-btn ghost" data-close="1">Cancel</button></div></div>')

        def pick(ev) -> None:
            way = closest(ev, "[data-way]")
            if way:
                modal.close()
                options[int(attr(way, "data-way"))][2]()
        modal.listeners.on(modal.panel, "click", pick)

    def _get(self, wid: str) -> dict:
        return next((x for x in self.data.get("worlds") or [] if x["id"] == wid), {})

    def _edit(self, wid: str) -> None:
        w = self._get(wid)
        if w:
            self.editor = WorldEditor(self, w)

    def _with_ai(self, kind: str, wid: str) -> None:
        from ui.creator import start_ai
        spawn(start_ai(self.app, kind, wid), "start with AI")

    def _on_change(self, ev) -> None:
        inp = ev.target
        if attr(inp, "id") != "wd-import" or not inp.files.length:
            return
        reader = js.FileReader.new()
        stem = str(inp.files.item(0).name).rsplit(".", 1)[0]

        def loaded(*_):
            spawn(self._import(str(reader.result), stem), "import world")
        reader.addEventListener("load", create_once_callable(loaded))
        reader.readAsText(inp.files.item(0))
        inp.value = ""

    async def _import(self, text: str, stem: str) -> None:
        r = await Campaigns().import_world(text, "")
        if failed(r, "import that file"):
            return
        toast(f"Imported {r['name']}: {r['notes']} note{'s' if r['notes'] != 1 else ''}.", "success")
        for w in (r.get("warnings") or [])[:4]:
            toast(w, "info", 6000)
        await self.load()

    def _on_click(self, ev) -> None:
        if closest(ev, "[data-new]"):
            ev.preventDefault()
            self.editor = WorldEditor(self, {})
            return
        for name, act in (("second", lambda i: SecondEra(self, self._get(i))),
                          ("camp-in", lambda i: self._choose("New campaign in " + self._get(i).get("name", ""), [
                              ("With AI", "It asks how the story begins, one question at a time, then starts it.",
                               lambda: self._with_ai("campaign", i)),
                              ("Write it yourself", "Fill in where it starts, who is there and what is happening.",
                               lambda: self.app.go(f"presets/new/{i}"))])),
                          ("someone", lambda i: self._choose("Add someone to " + self._get(i).get("name", ""), [
                              ("Someone new, with AI", "It knows this era, asks about them, and adds them to its cast.",
                               lambda: self._with_ai("character", i)),
                              ("Someone from your cast", "Tick who belongs to this era.", lambda: self._edit(i))]))):
            hit = closest(ev, f"[data-{name}]")
            if hit:
                act(attr(hit, f"data-{name}"))
                return
        era = closest(ev, "[data-era]")
        if era:
            ev.preventDefault()
            self.editor = WorldEditor(self, {"builds_on": attr(era, "data-era")})
            return
        if closest(ev, "[data-ai-world]"):
            from ui.creator import start_ai
            spawn(start_ai(self.app, "world"), "make a world with AI")
            return
        e = closest(ev, "[data-edit]")
        if e:
            ev.preventDefault()
            self._edit(attr(e, "data-edit"))


class SecondEra:
    """A second era for a world that was only an era: what to call the World, the era there is, and the new one (D-13)."""

    def __init__(self, view: WorldsView, w: dict) -> None:
        self.view, self.w, self.busy = view, w, False
        name = esc(w.get("name") or "")
        self.modal = Modal(
            f'<div class="pt-form pt-pad"><h2>Add an era to {name}</h2>'
            f'<p class="pt-dim">{name} has one time in it so far. With a second, each needs a name. Its cast, campaigns and '
            'lore stay with the first.</p>'
            f'<label>World<input type="text" id="se-world" maxlength="120" value="{name}"></label>'
            f'<label>The era it has now<input type="text" id="se-first" maxlength="120" placeholder="Where the books start"></label>'
            '<label>The new era<input type="text" id="se-second" maxlength="120" placeholder="After the Patternfall War"></label>'
            '<div class="pt-form-actions"><button class="pt-btn ghost" data-close="1">Cancel</button>'
            '<button class="pt-btn primary" data-save="1">Add the era</button></div></div>')
        self.modal.listeners.on(self.modal.panel, "click", self._on_click)
        self.modal.panel.querySelector("#se-first").focus()

    def _on_click(self, ev) -> None:
        if closest(ev, "[data-save]") and not self.busy:
            self.busy = True
            spawn(self._save(), "add the era")

    async def _save(self) -> None:
        box = {k: self.modal.panel.querySelector(f"#se-{k}") for k in ("world", "first", "second")}
        try:
            r = await Campaigns().add_second_era(self.w["id"], *(str(b.value) for b in box.values()))
        finally:
            self.busy = False
        if failed(r, "add the era"):
            if r.get("field"):
                box[r["field"]].focus()
            if not r.get("moved"):
                return
        self.modal.close()
        if r.get("ok"):
            toast(f"{r['world']['name']} added.", "success")
        await self.view.load()


class WorldEditor:
    def __init__(self, view: WorldsView, w: dict) -> None:
        self.view, self.w = view, w
        new = not w.get("id")
        chars = view.data.get("characters") or []
        cast = set(w.get("cast") or [])
        self.lore, secrets = split(w.get("lore"))
        mode = w.get("relationship_mode") or "qualitative"
        boxes = "".join(f'<label class="pt-check"><input type="checkbox" data-cast="{esc(c["id"])}"'
                        f'{" checked" if c["id"] in cast else ""}>{esc(c["name"])}</label>' for c in chars)
        self.modal = Modal(
            '<div class="pt-form pt-pad">'
            f'<h2>{"Edit " + esc(w.get("name")) if not new else "New era" if w.get("builds_on") else "New world"}</h2>'
            f'<label>Name<input type="text" id="we-name" value="{esc(w.get("name") or "")}" maxlength="120"></label>'
            f'<label>Description<textarea id="we-desc" rows="2">{esc(w.get("description") or "")}</textarea></label>'
            f'<label>How the world works<textarea id="we-rules" rows="4" placeholder="Magic is inherited…">{esc(w.get("rules") or "")}</textarea></label>'
            f'<label>How to narrate it<textarea id="we-guide" rows="3" placeholder="Wry, grounded, never gratuitously archaic…">{esc(w.get("narrator_guidance") or "")}</textarea></label>'
            + style_box(w, "we", "World" if w.get("kind") == "setting" else "era", esc) +
            '<label>Relationships<select id="we-mode">'
            f'<option value="qualitative"{" selected" if mode == "qualitative" else ""}>In words (notes)</option>'
            f'<option value="numeric"{" selected" if mode == "numeric" else ""}>With numbers too</option></select></label>'
            + self._era_html() +
            '<div class="pt-form" data-not-setting="1"><h3 class="pt-sub">Cast <small>who belongs to this era; they start as side characters when it is played. Its campaigns say who is in each storyline.</small></h3>'
            f'<div class="pt-checks">{boxes or "<span class=pt-dim>Make cast members in Create first.</span>"}</div>'
            + ('' if new else '<button class="pt-btn small" data-ai-char="1" title="The AI asks about them, '
                              'knowing this era, and adds them to its cast"><i class="mdi mdi-creation"></i>'
                              'Add a cast member with AI</button>'
                              '<button class="pt-btn small" data-ai-camp="1" title="The AI asks how a story begins '
                              'in this era, then starts it"><i class="mdi mdi-sword-cross"></i>'
                              'New campaign with AI</button>')
            + '</div><div id="we-inherited"></div><h3 class="pt-sub">Lorebook <small>facts, each with who may know it</small></h3>'
            f'<p class="pt-dim pt-open-tip">{VIS_HELP}</p>'
            f'<div class="pt-rep" id="we-lore">{"".join(world_lore_row(e, i, chars) for i, e in enumerate(self.lore))}</div>'
            '<button class="pt-btn small" data-add-lore="1"><i class="mdi mdi-plus"></i>Add a note</button>'
            '<div class="pt-form" id="we-secrets"></div>'
            '<div class="pt-form-actions">'
            + ('' if new else '<button class="pt-btn danger" data-delete="1">Delete</button>'
                              '<button class="pt-btn ghost" data-export="1" title="A SillyTavern World Info file '
                              'with everything Whimsy keeps inside"><i class="mdi mdi-download"></i>Export</button>'
                              + share_button(view.app) + '<span class="pt-flex"></span>')
            + '<button class="pt-btn ghost" data-close="1">Cancel</button>'
            '<button class="pt-btn primary" data-save="1">Save</button></div></div>', cls="pt-wide")
        self.modal.listeners.on(self.modal.panel, "click", self._on_click)
        self.modal.listeners.on(self.modal.panel, "change", self._on_change)
        self.secrets = SecretsEditor(self.modal.panel.querySelector("#we-secrets"), secrets, people_of(view.data),
                                     self._words, bool(view.data.get("secrets")))
        self._layers()
        box = self.modal.panel.querySelector("#we-timeline")
        d = view.data
        self.timeline = TimelineEditor(box, w.get("timeline"), [(x["id"], x["name"]) for x in
                                       [*(d.get("personas") or []), *chars]]) if box else None

    # --- settings and eras (WORLD_ERAS_PLAN.md S-2) ---
    def _era_html(self) -> str:
        """What this world is, and what it builds on. Nothing with a narrative_engine that has no settings."""
        if not self.view.data.get("eras"):
            return ""
        w = self.w
        opts = '<option value="">None: it stands alone</option>' + "".join(
            f'<option value="{esc(s["id"])}"{" selected" if s["id"] == w.get("builds_on") else ""}>{esc(s["name"])}</option>'
            for s in self.view.data.get("worlds") or [] if s.get("kind") == "setting" and s["id"] != w.get("id"))
        return ('<label class="pt-check plain"><input type="checkbox" id="we-setting"'
                f'{" checked" if w.get("kind") == "setting" else ""}>This is a World</label>'
                '<p class="pt-dim pt-open-tip">A World holds what is true in every era: its rules, its narration and '
                'its lore. It isn\'t played in: its eras are, and what an era says itself comes first.</p>'
                f'<div class="pt-form" data-not-setting="1"><label>World<select id="we-builds">{opts}</select></label>'
                '<div class="pt-row2">'
                f'<label>Starts<input type="text" id="we-starts" maxlength="10" value="{esc(w.get("starts") or "")}" placeholder="1912-04-10"></label>'
                f'<label>Ends<input type="text" id="we-ends" maxlength="10" value="{esc(w.get("ends") or "")}" placeholder="1912-04-15"></label>'
                '</div><h3 class="pt-sub">Timeline <small>what happens in this era, each on its day, unless a story '
                'changes it</small></h3><p class="pt-dim pt-open-tip">Nobody in a story knows of an event before its day, '
                'but the narrator and those you tick. It needs the day this era starts.</p><div id="we-timeline"></div></div>')

    def _setting(self) -> dict:
        """The setting picked in "World", or {}."""
        p = self.modal.panel
        sel, box = p.querySelector("#we-builds"), p.querySelector("#we-setting")
        if not sel or box.checked:
            return {}
        return next((s for s in self.view.data.get("worlds") or [] if s["id"] == str(sel.value)), {})

    def _layers(self) -> None:
        """Show what goes with the choice: a setting has no cast and builds on nothing; a world lists what it gets
        from its setting."""
        p = self.modal.panel
        box = p.querySelector("#we-setting")
        for el in p.querySelectorAll("[data-not-setting]"):
            el.hidden = bool(box and box.checked)
        s = self._setting()
        rows = "".join(
            f'<div class="pt-rep-row"><div class="pt-lore-top"><b class="pt-flex">{esc(e.get("name") or "Untitled")}</b>'
            f'<button class="pt-btn small" data-replace="{esc(e["id"])}">Replace here</button></div>'
            f'<p class="pt-dim">{esc(e.get("content") or "")}</p></div>'
            for e in inherited(s.get("lore") or [], self._lore()))
        p.querySelector("#we-inherited").innerHTML = (
            f'<h3 class="pt-sub">From {esc(s["name"])} <small>also true here; replace one to change it in this era '
            f'only</small></h3><div class="pt-rep">{rows or "<span class=pt-dim>No notes, or all replaced here.</span>"}</div>'
            if s else "")

    def _lore(self) -> list:
        return read_world_lore(self.modal.panel, self.lore) + self.secrets.value()

    async def _words(self, truth: str, cover: str, words: list) -> dict:
        return await Campaigns().secret_words(self.w.get("id") or self.w.get("builds_on") or "", truth, cover, words)

    def _on_change(self, ev) -> None:
        look = self.secrets.change(ev.target)
        if look:
            spawn(look, "look at the words")
        if attr(ev.target, "id") in ("we-setting", "we-builds") or attr(ev.target, "data-wl") in ("name", "content"):
            self._layers()

    def _replace(self, entry_id: str) -> None:
        """This world's own version of a setting's entry, starting as a copy with the same id."""
        e = next((x for x in self._setting().get("lore") or [] if x["id"] == entry_id), None)
        if e is None:
            return
        if e.get("guarded"):
            self.secrets.add(e)
            self._layers()
            return
        self.lore.append(dict(e))
        box = self.modal.panel.querySelector("#we-lore")
        box.insertAdjacentHTML("beforeend", world_lore_row(e, len(self.lore) - 1, self.view.data.get("characters") or []))
        self._layers()
        box.lastElementChild.querySelector("textarea").focus()

    def _on_click(self, ev) -> None:
        if self.timeline and closest(ev, "#we-timeline") and self.timeline.click(ev.target):
            ev.preventDefault()
            return
        done = closest(ev, "#we-secrets") and self.secrets.click(ev.target)
        if done:
            ev.preventDefault()
            if done is not True:
                spawn(done, "suggest words")
            self._layers()
            return
        rep = closest(ev, "[data-replace]")
        if rep:
            ev.preventDefault()
            self._replace(attr(rep, "data-replace"))
            return
        if closest(ev, "[data-add-lore]"):
            ev.preventDefault()
            box = self.modal.panel.querySelector("#we-lore")
            box.insertAdjacentHTML("beforeend", world_lore_row({}, -1, self.view.data.get("characters") or []))
            box.lastElementChild.querySelector("input").focus()
            return
        rm = closest(ev, "[data-rm]")
        if rm:
            ev.preventDefault()
            rm.closest(".pt-rep-row").remove()
            self._layers()
            return
        if closest(ev, "[data-act=share]"):
            spawn(ShareDialog(self.view.app, "world", self.w["id"]).open(), "share to the hub")
            return
        if closest(ev, "[data-export]"):
            spawn(self._export(), "export world")
            return
        if closest(ev, "[data-ai-camp]"):
            ev.preventDefault()
            from ui.creator import start_ai
            self.modal.close()
            self.view.editor = None
            spawn(start_ai(self.view.app, "campaign", self.w["id"]), "new campaign with AI")
            return
        if closest(ev, "[data-ai-char]"):
            ev.preventDefault()
            from ui.creator import start_ai
            self.modal.close()
            self.view.editor = None
            spawn(start_ai(self.view.app, "character", self.w["id"]), "add a cast member with AI")
            return
        if closest(ev, "[data-save]"):
            spawn(self._save(), "save world")
        elif closest(ev, "[data-delete]"):
            spawn(self._delete(), "delete world")

    def _word(self) -> str:
        """What this one is called on screen, as it was opened."""
        return "World" if self.w.get("kind") == "setting" else "era"

    async def _save(self) -> None:
        p = self.modal.panel
        fields = {"name": str(p.querySelector("#we-name").value).strip(),
                  "description": str(p.querySelector("#we-desc").value).strip(),
                  "rules": str(p.querySelector("#we-rules").value).strip(),
                  "narrator_guidance": str(p.querySelector("#we-guide").value).strip(),
                  **read_style(p, "we"),
                  "relationship_mode": str(p.querySelector("#we-mode").value),
                  "cast": [attr(b, "data-cast") for b in p.querySelectorAll("[data-cast]") if b.checked],
                  "lore": self._lore()}
        if p.querySelector("#we-setting"):
            setting = bool(p.querySelector("#we-setting").checked)
            fields.update(kind="setting" if setting else "world", timeline=self.timeline.value())
            for name, box in (("builds_on", "#we-builds"), ("starts", "#we-starts"), ("ends", "#we-ends")):
                fields[name] = "" if setting else str(p.querySelector(box).value).strip()
        r = await Campaigns().save_world(self.w.get("id", ""), fields)
        if failed(r, f"save the {self._word()}"):
            return
        self.modal.close()
        self.view.editor = None
        toast(f"{fields['name']} saved.", "success")
        await self.view.load()

    async def _export(self) -> None:
        r = await Campaigns().export_world(self.w["id"])
        if failed(r, f"export the {self._word()}"):
            return
        download_json(r["name"], r["file"], "world")

    async def _delete(self) -> None:
        eras = [w["name"] for w in self.view.data.get("worlds") or [] if w.get("builds_on") == self.w["id"]]
        if eras:
            names = ", ".join(eras[:5]) + (f" and {len(eras) - 5} more" if len(eras) > 5 else "")
            await message.alert(f"{self.w.get('name')} still has {len(eras)} era{'' if len(eras) == 1 else 's'}: {names}. "
                                "Delete them, or put them in another World, then delete this one.", title="Delete World")
            return
        left = [c["name"] for c in self.w.get("campaigns") or []]
        if left:
            # narrative_engine keeps a world while it has scenarios (WHIMSY_SERVICES_PLAN.md D-10).
            names = ", ".join(left[:5]) + (f" and {len(left) - 5} more" if len(left) > 5 else "")
            await message.alert(f"{self.w.get('name')} still has {len(left)} campaign(s): {names}. "
                                "Delete them first on Campaigns, then delete the era.",
                                title="Delete era")
            return
        if not await message.confirm(f"Delete the {self._word()} {self.w.get('name')}?"
                                     + ("" if self._word() == "World" else " Stories in it can no longer be played."),
                                     title=f"Delete {self._word()}", ok_text="Delete", danger=True):
            return
        r = await Campaigns().delete_world(self.w["id"])
        if failed(r, f"delete the {self._word()}"):
            return
        self.modal.close()
        self.view.editor = None
        await self.view.load()
