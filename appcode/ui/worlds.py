"""Worlds — the settings campaigns are played in (RPG_PLAN.md phase 6).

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
        root.innerHTML = ('<div class="pt-page"><div class="pt-kicker">settings for campaigns</div>'
                          '<h1 class="pt-h1">Your <em>worlds</em></h1>'
                          '<p class="pt-lead">Rules, narrator guidance, a cast and a lorebook. Campaigns are played in a world '
                          'and never change it. Scenarios pick their world in <a href="#/presets">Presets</a>.</p>'
                          '<div class="pt-form-actions pt-left"><button class="pt-btn primary" data-new="1">'
                          '<i class="mdi mdi-plus"></i>New world</button>'
                          '<button class="pt-btn" data-ai-world="1" title="The AI asks about the world, one question '
                          'at a time, and can read your setting notes"><i class="mdi mdi-creation"></i>New world with AI</button>'
                          '<label class="pt-btn" title="A SillyTavern World Info file, a character card (its lorebook) '
                          'or a world exported from Whimsy"><i class="mdi mdi-file-import-outline"></i>Import'
                          '<input type="file" id="wd-import" accept=".json,application/json" hidden></label>'
                          '<a class="pt-btn ghost" href="#/campaigns"><i class="mdi mdi-sword-cross"></i>Campaigns</a></div>'
                          '<div class="pt-chatlist" id="wd-list"></div></div>')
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
        self.render()
        if self.arg:
            w = next((x for x in r["worlds"] if x["id"] == self.arg), None)
            self.arg = ""
            if w:
                self.editor = WorldEditor(self, w)

    def render(self) -> None:
        rows = []
        for w in self.data.get("worlds") or []:
            hidden = sum(1 for e in w["lore"] if e.get("visibility") != "public")
            rows.append(f'<a class="pt-crow" href="#" data-edit="{esc(w["id"])}">'
                        '<span class="pt-ava pt-ava-ico" style="width:44px;height:44px"><i class="mdi mdi-earth"></i></span>'
                        f'<span class="pt-crow-txt"><span class="pt-crow-name">{esc(w["name"])}</span>'
                        f'<span class="pt-crow-sub">{esc(w.get("description") or "")}</span></span>'
                        f'<span class="pt-crow-meta">{len(w["cast"])} cast<br>{len(w["lore"])} notes'
                        f'{f", {hidden} hidden" if hidden else ""}</span></a>')
        self.root.querySelector("#wd-list").innerHTML = "".join(rows) or (
            '<div class="pt-empty"><div class="pt-empty-ico"><i class="mdi mdi-earth"></i></div>No worlds yet.</div>')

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
        if closest(ev, "[data-ai-world]"):
            from ui.creator import start_ai
            spawn(start_ai(self.app, "world"), "make a world with AI")
            return
        e = closest(ev, "[data-edit]")
        if e:
            ev.preventDefault()
            w = next((x for x in self.data["worlds"] if x["id"] == attr(e, "data-edit")), None)
            if w:
                self.editor = WorldEditor(self, w)


class WorldEditor:
    def __init__(self, view: WorldsView, w: dict) -> None:
        self.view, self.w = view, w
        new = not w
        chars = view.data.get("characters") or []
        cast = set(w.get("cast") or [])
        self.lore = [dict(e) for e in w.get("lore") or []]
        mode = w.get("relationship_mode") or "qualitative"
        boxes = "".join(f'<label class="pt-check"><input type="checkbox" data-cast="{esc(c["id"])}"'
                        f'{" checked" if c["id"] in cast else ""}>{esc(c["name"])}</label>' for c in chars)
        self.modal = Modal(
            '<div class="pt-form pt-pad">'
            f'<h2>{"New world" if new else "Edit " + esc(w.get("name"))}</h2>'
            f'<label>Name<input type="text" id="we-name" value="{esc(w.get("name") or "")}" maxlength="120"></label>'
            f'<label>Description<textarea id="we-desc" rows="2">{esc(w.get("description") or "")}</textarea></label>'
            f'<label>How the world works<textarea id="we-rules" rows="4" placeholder="Magic is inherited…">{esc(w.get("rules") or "")}</textarea></label>'
            f'<label>How to narrate it<textarea id="we-guide" rows="3" placeholder="Wry, grounded, never gratuitously archaic…">{esc(w.get("narrator_guidance") or "")}</textarea></label>'
            '<label>Relationships<select id="we-mode">'
            f'<option value="qualitative"{" selected" if mode == "qualitative" else ""}>In words (notes)</option>'
            f'<option value="numeric"{" selected" if mode == "numeric" else ""}>With numbers too</option></select></label>'
            '<h3 class="pt-sub">Cast <small>who belongs to this world; they start as side characters in its campaigns. Its scenarios say who is in each storyline.</small></h3>'
            f'<div class="pt-checks">{boxes or "<span class=pt-dim>Make cast members in Create first.</span>"}</div>'
            + ('' if new else '<button class="pt-btn small" data-ai-char="1" title="The AI asks about them, '
                              'knowing this world, and adds them to its cast"><i class="mdi mdi-creation"></i>'
                              'Add a cast member with AI</button>'
                              '<button class="pt-btn small" data-ai-camp="1" title="The AI asks how a story begins '
                              'in this world, then starts the campaign"><i class="mdi mdi-sword-cross"></i>'
                              'Start a campaign with AI</button>')
            + '<h3 class="pt-sub">Lorebook <small>facts, each with who may know it</small></h3>'
            f'<p class="pt-dim pt-open-tip">{VIS_HELP}</p>'
            f'<div class="pt-rep" id="we-lore">{"".join(world_lore_row(e, i, chars) for i, e in enumerate(self.lore))}</div>'
            '<button class="pt-btn small" data-add-lore="1"><i class="mdi mdi-plus"></i>Add a note</button>'
            '<div class="pt-form-actions">'
            + ('' if new else '<button class="pt-btn danger" data-delete="1">Delete</button>'
                              '<button class="pt-btn ghost" data-export="1" title="A SillyTavern World Info file '
                              'with everything Whimsy keeps inside"><i class="mdi mdi-download"></i>Export</button>'
                              '<span class="pt-flex"></span>')
            + '<button class="pt-btn ghost" data-close="1">Cancel</button>'
            '<button class="pt-btn primary" data-save="1">Save</button></div></div>', cls="pt-wide")
        self.modal.listeners.on(self.modal.panel, "click", self._on_click)

    def _on_click(self, ev) -> None:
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
            return
        if closest(ev, "[data-export]"):
            spawn(self._export(), "export world")
            return
        if closest(ev, "[data-ai-camp]"):
            ev.preventDefault()
            from ui.creator import start_ai
            self.modal.close()
            self.view.editor = None
            spawn(start_ai(self.view.app, "campaign", self.w["id"]), "start a campaign with AI")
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

    async def _save(self) -> None:
        p = self.modal.panel
        fields = {"name": str(p.querySelector("#we-name").value).strip(),
                  "description": str(p.querySelector("#we-desc").value).strip(),
                  "rules": str(p.querySelector("#we-rules").value).strip(),
                  "narrator_guidance": str(p.querySelector("#we-guide").value).strip(),
                  "relationship_mode": str(p.querySelector("#we-mode").value),
                  "cast": [attr(b, "data-cast") for b in p.querySelectorAll("[data-cast]") if b.checked],
                  "lore": read_world_lore(p, self.lore)}
        r = await Campaigns().save_world(self.w.get("id", ""), fields)
        if failed(r, "save the world"):
            return
        self.modal.close()
        self.view.editor = None
        toast(f"{fields['name']} saved.", "success")
        await self.view.load()

    async def _export(self) -> None:
        r = await Campaigns().export_world(self.w["id"])
        if failed(r, "export the world"):
            return
        download_json(r["name"], r["file"], "world")

    async def _delete(self) -> None:
        left = list(self.w.get("scenarios") or [])
        if left:
            # narrative_engine keeps a world while it has scenarios (WHIMSY_SERVICES_PLAN.md D-10).
            names = ", ".join(left[:5]) + (f" and {len(left) - 5} more" if len(left) > 5 else "")
            await message.alert(f"{self.w.get('name')} still has {len(left)} scenario(s): {names}. "
                                "Delete them first under Presets, then delete the world.",
                                title="Delete world")
            return
        if not await message.confirm(f"Delete the world {self.w.get('name')}? Campaigns in it can no longer "
                                     "be played.", title="Delete world", ok_text="Delete", danger=True):
            return
        r = await Campaigns().delete_world(self.w["id"])
        if failed(r, "delete the world"):
            return
        self.modal.close()
        self.view.editor = None
        await self.view.load()
