"""Personas and Presets — two library screens with Ember-style editors in modals.

* **Personas**: who you are in a chat. A grid of persona cards (portrait, name, role,
  "active" badge, how many chats), and Import (persona JSON: services.persona_io). The
  editor sets who you are (name, role, pronouns, age, origin, family), looks, character
  (description, background, personality, abilities, limitations), secrets only the narrator
  sees, who writes you (Persona.control + guard), how you write, and "make active"; Export
  downloads it. The active one is also switched from the rail.
* **Presets**: reusable starting points for scenario chats — the relationship's eight
  numbers, an optional character/persona pairing, an opening scene, the style its chats
  start in, its own scene buttons, people and world notes. Used from a character's profile →
  Scenario…
"""
from __future__ import annotations

import js
from pyodide.ffi import create_once_callable

from wapyt import message

from bff.people import People
from ui.common import (Listeners, Modal, attr, avatar_html, beat_row, by_id, closest, download_html, esc,
                       failed, lore_row, persona_url, person_row, read_beats, read_lore, read_people,
                       spawn, toast)
from ui.shared_secrets import SecretsEditor, people_of, split

PRESET_SLIDERS = [
    ("power_dynamic", "Power dynamic", -100, 100, "◀ you hold power · they hold power ▶"),
    ("social_acceptance", "Social acceptance", 0, 100, "0 taboo · 100 accepted"),
    ("affection", "Affection", 0, 100, ""),
    ("trust", "Trust", 0, 100, ""),
    ("attraction", "Attraction", 0, 100, ""),
    ("tension", "Tension", 0, 100, ""),
    ("emotional_intimacy", "Emotional intimacy", 0, 100, ""),
    ("physical_willingness", "Physical willingness", 0, 100, ""),
]


class PersonasView:
    def __init__(self, app, arg: str = "") -> None:
        self.app = app
        self.open_id = arg                       # #/personas/<id> opens that persona's editor (#63)
        self.root = None
        self.data: dict = {}
        self.listeners = Listeners()
        self.editor = None

    def mount(self, root) -> None:
        self.root = root
        root.innerHTML = '<div class="pt-chat-loading"><span class="pt-spin"></span></div>'
        self.listeners.on(root, "click", self._on_click)
        self.listeners.on(root, "change", self._on_change)
        spawn(self.load(), "personas")

    def unmount(self) -> None:
        self.listeners.clear()
        if self.editor is not None:
            self.editor.modal.close()
        self.root = None

    async def load(self) -> None:
        r = await People().personas()
        if self.root is None or failed(r, "list your personas"):
            return
        self.data = r
        self.render()
        if self.open_id:
            p = next((x for x in r.get("personas") or [] if x["id"] == self.open_id), None)
            self.open_id = ""
            if p and self.editor is None:
                self.editor = PersonaEditor(self, p)

    def render(self) -> None:
        cards = []
        for p in self.data.get("personas") or []:
            url = persona_url(p["id"]) if p.get("has_portrait") else ""
            active = p["id"] == self.data.get("active")
            cards.append(
                f'<article class="pt-pcard{" on" if active else ""}" data-edit="{esc(p["id"])}" tabindex="0">'
                + avatar_html(p["name"], url, 72)
                + f'<b>{esc(p["name"])}</b><span>{esc(p.get("title") or "")}</span>'
                f'<small>{p.get("chats", 0)} chat{"s" if p.get("chats", 0) != 1 else ""}</small>'
                + ('<span class="pt-tag">active</span>' if active else
                   f'<button class="pt-btn small" data-use="{esc(p["id"])}">Use</button>')
                + '</article>')
        self.root.innerHTML = (
            '<div class="pt-page"><div class="pt-studio-head"><div><div class="pt-kicker">who you are in a chat</div>'
            '<h1 class="pt-h1">Your <em>personas</em></h1></div>'
            '<div class="pt-studio-headbtns"><label class="pt-btn"><i class="mdi mdi-file-import-outline"></i>Import'
            '<input type="file" id="pe-import" accept=".json,application/json" hidden></label>'
            '<button class="pt-btn" data-ai="1" title="The AI asks about who they are, one question at a time">'
            '<i class="mdi mdi-creation"></i>Make one with AI</button>'
            '<button class="pt-btn primary" data-new="1">'
            '<i class="mdi mdi-plus"></i>New persona</button></div></div>'
            '<p class="pt-lead">Characters see the active persona as {{user}}: its name, role and background. '
            'Relationships and memories are kept per character <em>and</em> persona.</p>'
            + ('<p class="pt-note-warn"><i class="mdi mdi-account-alert-outline"></i><span>No persona is in use. '
               'Press <b>Use</b> on one to start a chat.</span></p>' if cards and not self.data.get("active") else '')
            + f'<div class="pt-pgrid">{"".join(cards)}</div>'
            + ('' if cards else '<div class="pt-empty">No personas yet. Make one to start chatting: '
               'it is who the characters talk to.</div>')
            + '</div>')

    def _on_click(self, ev) -> None:
        use = closest(ev, "[data-use]")
        if use:
            ev.stopPropagation()
            spawn(self._use(attr(use, "data-use")), "use persona")
            return
        if closest(ev, "[data-new]"):
            self.editor = PersonaEditor(self, None)
            return
        if closest(ev, "[data-ai]"):
            from ui.creator import start_ai
            spawn(start_ai(self.app, "player_character"), "make a persona with AI")
            return
        card = closest(ev, "[data-edit]")
        if card:
            p = next((x for x in self.data.get("personas") or [] if x["id"] == attr(card, "data-edit")), None)
            if p:
                self.editor = PersonaEditor(self, p)

    def _on_change(self, ev) -> None:
        inp = ev.target
        if attr(inp, "id") != "pe-import" or not inp.files.length:
            return
        reader = js.FileReader.new()

        def loaded(*_):
            spawn(self._import(str(reader.result)), "import persona")
        reader.addEventListener("load", create_once_callable(loaded))
        reader.readAsText(inp.files.item(0))
        inp.value = ""                           # the same file again re-imports

    async def _import(self, text: str) -> None:
        r = await People().import_personas(text)
        if failed(r, "import that file"):
            return
        names = r.get("names") or []
        toast(("Imported " + ", ".join(names) + ".") if len(names) < 4 else f"Imported {len(names)} personas.",
              "success")
        await self.app.refresh()
        await self.load()

    async def _use(self, pid: str) -> None:
        from bff.shell import Shell

        r = await Shell().use_persona(pid)
        if failed(r, "switch persona"):
            return
        await self.app.refresh()
        await self.load()


def _secret_row(sec: dict) -> str:
    """One secret: the text, and its id kept on the row so an edit keeps it."""
    sid = sec.get("id") or ""
    hint = (f"What it is (imported as “{sid}”)" if sid and not sec.get("text")
            else "Something true about you that the story keeps hidden")
    return (f'<div class="pt-rep-row" data-rep="secret" data-sid="{esc(sid)}"><div class="pt-beat-top">'
            f'<textarea rows="2" maxlength="400" data-secret="text" placeholder="{esc(hint)}">'
            f'{esc(sec.get("text") or "")}</textarea>'
            '<button class="pt-mbtn" data-rm="1" title="Remove"><i class="mdi mdi-close"></i></button></div></div>')


def _download_json(name: str, data: dict) -> None:
    import json

    a = js.document.createElement("a")
    a.href = "data:application/json;charset=utf-8," + str(js.encodeURIComponent(json.dumps(data, indent=2)))
    a.download = ("".join(ch if ch.isalnum() or ch in " -_" else "_" for ch in name).strip() or "persona") + ".json"
    js.document.body.appendChild(a)
    a.click()
    a.remove()


class PersonaEditor:
    def __init__(self, view: PersonasView, p) -> None:
        self.view = view
        self.p = p or {}
        self.portrait = ""
        self.remove = False
        new = not p
        url = persona_url(self.p["id"]) if self.p.get("has_portrait") else ""
        ctl = self.p.get("control") or {}

        def line(fid: str, label: str, key: str, cap: int, ph: str) -> str:
            return (f'<label>{label}<input type="text" id="{fid}" maxlength="{cap}" '
                    f'value="{esc(self.p.get(key) or "")}" placeholder="{esc(ph)}"></label>')

        def box(fid: str, label: str, key: str, rows: int, cap: int, ph: str = "") -> str:
            return (f'<label>{label}<textarea id="{fid}" rows="{rows}" maxlength="{cap}" '
                    f'placeholder="{esc(ph)}">{esc(self.p.get(key) or "")}</textarea></label>')

        def check(fid: str, on, text: str) -> str:
            return (f'<label class="pt-check plain"><input type="checkbox" id="{fid}"'
                    f'{" checked" if on else ""}>{text}</label>')

        self.modal = Modal(
            '<div class="pt-form pt-pad">'
            f'<h2>{"New persona" if new else "Edit " + esc(self.p.get("name"))}</h2>'
            '<div class="pt-portrait-row"><div id="pe-ava">' + avatar_html(self.p.get("name") or "?", url, 72) + '</div>'
            '<div class="pt-portrait-btns"><label class="pt-btn small"><i class="mdi mdi-image-plus"></i>Choose portrait'
            '<input type="file" id="pe-file" accept="image/*" hidden></label>'
            f'<button class="pt-btn small ghost" data-rmimg="1"{"" if url else " hidden"}>Remove</button>'
            + download_html(self.p.get("name") or "", url) + '</div></div>'
            '<h3 class="pt-sub">Who you are</h3>'
            f'<label>Name<input type="text" id="pe-name" value="{esc(self.p.get("name") or "")}" placeholder="What characters call you"></label>'
            f'<label>Role / title<input type="text" id="pe-title" value="{esc(self.p.get("title") or "")}" placeholder="Ship captain"></label>'
            f'<label>Pronouns<input type="text" id="pe-pronouns" maxlength="40" value="{esc(self.p.get("pronouns") or "")}" '
            'placeholder="she/her, he/him, they/them…" list="pe-pronoun-list">'
            '<datalist id="pe-pronoun-list"><option value="she/her"><option value="he/him"><option value="they/them"></datalist>'
            '</label><p class="pt-dim pt-open-tip">Pronouns: how characters and the narrator refer to you. Blank: by name only.</p>'
            '<div class="pt-row2">'
            + line("pe-age", "Age", "age", 100, "17, or born 1977")
            + line("pe-origin", "From", "origin", 100, "Boston; American")
            + '</div>'
            + line("pe-family", "Family", "family", 100, "Eldest son of House Halden")
            + '<h3 class="pt-sub">Looks</h3>'
            f'<label>Appearance<input type="text" id="pe-look" maxlength="200" value="{esc(self.p.get("appearance") or "")}" '
            'placeholder="Tall, rain-soaked greatcoat, scar across the left brow"></label>'
            '<p class="pt-dim pt-open-tip">So characters and the narrator describe you the same way every time.</p>'
            '<h3 class="pt-sub">Character</h3>'
            f'<label>Description<textarea id="pe-desc" rows="3">{esc(self.p.get("description") or "")}</textarea></label>'
            f'<label>Background<textarea id="pe-bg" rows="4">{esc(self.p.get("background") or "")}</textarea></label>'
            + box("pe-personality", "Personality", "personality", 2, 300, "Kind, curious, quietly confident")
            + box("pe-abilities", "Abilities", "abilities", 2, 400, "Instinctive spellcraft, a little wandless magic")
            + box("pe-limits", "Limitations", "limitations", 2, 300, "Needs practice and focus; can't break the laws of magic")
            + '<p class="pt-dim pt-open-tip">These tell the story who you are. They never decide for you: '
            'what you say and do is always yours.</p>'
            '<h3 class="pt-sub">Secrets <small>only the narrator knows, up to ten</small></h3>'
            '<p class="pt-dim pt-open-tip">The narrator may hint at them with small, unexplained signs, '
            'but never reveals them. Characters don’t know them.</p>'
            f'<div class="pt-rep" id="pe-secrets">{"".join(_secret_row(x) for x in self.p.get("secrets") or [])}</div>'
            '<button class="pt-btn small" data-add-secret="1"><i class="mdi mdi-plus"></i>Add a secret</button>'
            '<h3 class="pt-sub">Who writes you</h3>'
            '<p class="pt-dim pt-open-tip">Off: only you write what you do, say and think (the default). '
            'On: characters may write that part for you, briefly, never a choice.</p>'
            + check("pe-c-actions", ctl.get("actions"), "They may write my small actions")
            + check("pe-c-dialogue", ctl.get("dialogue"), "They may write my spoken lines")
            + check("pe-c-thoughts", ctl.get("thoughts"), "They may write my thoughts and feelings")
            + check("pe-guard", self.p.get("guard"), "Guard my character in new chats")
            + '<p class="pt-dim pt-open-tip">Guard: after each reply, one extra check removes sentences '
            'that write you anyway.</p>'
            f'<label>How I write<input type="text" id="pe-style" maxlength="200" value="{esc(self.p.get("writing_style") or "")}" '
            'placeholder="First person, present tense, terse and wry"></label>'
            '<p class="pt-dim pt-open-tip">Write for me drafts your replies this way. Blank: it copies your earlier messages.</p>'
            + check("pe-default", self.p.get("is_default") or (new and not view.data.get("personas")),
                    "Make this the active persona")
            + '<div class="pt-form-actions">'
            + ('' if new else '<button class="pt-btn danger" data-delete="1">Delete</button>'
               '<button class="pt-btn ghost" data-export="1"><i class="mdi mdi-download"></i>Export</button>'
               '<span class="pt-flex"></span>')
            + '<button class="pt-btn ghost" data-close="1">Cancel</button>'
            '<button class="pt-btn primary" data-save="1">Save</button></div></div>', cls="pt-narrow")
        panel = self.modal.panel
        self.modal.listeners.on(panel, "click", self._on_click)
        self.modal.listeners.on(panel.querySelector("#pe-file"), "change", self._pick)

    def _pick(self, ev) -> None:
        inp = ev.target
        if not inp.files.length:
            return
        reader = js.FileReader.new()

        def loaded(*_):
            self.portrait = str(reader.result)
            self.remove = False
            self.modal.panel.querySelector("#pe-ava").innerHTML = avatar_html("?", self.portrait, 72)
            self.modal.panel.querySelector("[data-rmimg]").hidden = False
        # One-shot: frees itself after the load event (destroying a proxy from inside
        # its own call fails).
        reader.addEventListener("load", create_once_callable(loaded))
        reader.readAsDataURL(inp.files.item(0))

    def _on_click(self, ev) -> None:
        if closest(ev, "[data-add-secret]"):
            ev.preventDefault()
            box = self.modal.panel.querySelector("#pe-secrets")
            if box.children.length >= 10:
                toast("Ten secrets at most.", "info")
                return
            box.insertAdjacentHTML("beforeend", _secret_row({}))
            box.lastElementChild.querySelector("textarea").focus()
            return
        rm = closest(ev, "[data-rm]")
        if rm:
            ev.preventDefault()
            rm.closest(".pt-rep-row").remove()
            return
        if closest(ev, "[data-export]"):
            spawn(self._export(), "export persona")
            return
        if closest(ev, "[data-rmimg]"):
            self.portrait, self.remove = "", True
            self.modal.panel.querySelector("#pe-ava").innerHTML = avatar_html(self.p.get("name") or "?", "", 72)
            self.modal.panel.querySelector("[data-rmimg]").hidden = True
        elif closest(ev, "[data-save]"):
            spawn(self._save(), "save persona")
        elif closest(ev, "[data-delete]"):
            spawn(self._delete(), "delete persona")

    async def _save(self) -> None:
        q = self.modal.panel.querySelector
        fields = {"name": str(q("#pe-name").value).strip(), "title": str(q("#pe-title").value).strip(),
                  "pronouns": " ".join(str(q("#pe-pronouns").value).split()),
                  "description": str(q("#pe-desc").value).strip(), "background": str(q("#pe-bg").value).strip(),
                  "appearance": " ".join(str(q("#pe-look").value).split()),
                  "writing_style": " ".join(str(q("#pe-style").value).split()),
                  "age": str(q("#pe-age").value).strip(), "origin": str(q("#pe-origin").value).strip(),
                  "family": str(q("#pe-family").value).strip(),
                  "personality": str(q("#pe-personality").value).strip(),
                  "abilities": str(q("#pe-abilities").value).strip(),
                  "limitations": str(q("#pe-limits").value).strip(),
                  "secrets": [{"id": attr(row, "data-sid") or "",
                               "text": " ".join(str(row.querySelector('[data-secret="text"]').value).split())}
                              for row in self.modal.panel.querySelectorAll('[data-rep="secret"]')],
                  "control": {"actions": bool(q("#pe-c-actions").checked),
                              "dialogue": bool(q("#pe-c-dialogue").checked),
                              "thoughts": bool(q("#pe-c-thoughts").checked)},
                  "guard": bool(q("#pe-guard").checked),
                  "is_default": bool(q("#pe-default").checked)}
        r = await People().save_persona(self.p.get("id", ""), fields, self.portrait, self.remove)
        if failed(r, "save the persona"):
            return
        if self.p.get("id") and (self.portrait or self.remove):
            persona_url(self.p["id"], str(js.Date.now()))      # every screen asks for the new picture
        self.modal.close()
        toast(f"{fields['name']} saved.", "success")
        await self.view.app.refresh()
        await self.view.load()

    async def _export(self) -> None:
        secrets = bool(self.p.get("secrets")) and await message.confirm(
            "Include its secrets in the file? Leave them out to share this persona without them.",
            title="Export persona", ok_text="Include secrets", cancel_text="Leave them out")
        r = await People().export_persona(self.p["id"], secrets)
        if failed(r, "export the persona"):
            return
        _download_json(r.get("name") or "persona", r["file"])

    async def _delete(self) -> None:
        name = self.p.get("name") or "this persona"
        n = int(self.p.get("chats") or 0)
        chats = (f"its {n} chat{'s' if n != 1 else ''}" if n else "its chats (it has none)")
        if not await message.confirm(f"Delete {name}? This also deletes {chats}, and every "
                                     f"character's relationship with and memories of {name}. "
                                     f"It can't be undone.",
                                     title="Delete persona",
                                     ok_text="Delete", danger=True):
            return
        r = await People().delete_persona(self.p["id"])
        if failed(r, "delete the persona"):
            return
        self.modal.close()
        gone = int(r.get("chats") or 0)
        toast(f"{name} deleted" + (f", with {gone} chat{'s' if gone != 1 else ''}." if gone else "."),
              "success")
        await self.view.app.refresh()
        await self.view.load()


class PresetsView:
    only_relationships = False

    def __init__(self, app, arg: str = "") -> None:
        self.app = app
        self.root = None
        self.data: dict = {}
        self.packs: dict = {}           # scenario id -> its adventure pack (ADVENTURE_PACKS_PLAN.md)
        self.listeners = Listeners()
        self.editor = None
        self.open_id = arg              # #/presets/<id>: open that scenario's editor (CAMPAIGN_SCENARIO_PLAN.md S-4)

    def mount(self, root) -> None:
        self.root = root
        root.innerHTML = '<div class="pt-chat-loading"><span class="pt-spin"></span></div>'
        self.listeners.on(root, "click", self._on_click)
        spawn(self.load(), "presets")

    def unmount(self) -> None:
        self.listeners.clear()
        if self.editor is not None:
            self.editor.modal.close()
        self.root = None

    async def load(self) -> None:
        from bff.packs import Packs
        r = await People().presets()
        if self.root is None or failed(r, "list your presets"):
            return
        packs = await Packs().list()           # without it (an older narrative_engine) the list just has no badges
        if self.root is None:
            return
        self.packs = {m["scenario_id"]: m["pack"] for m in packs.get("made") or []} if packs.get("ok") else {}
        self.data = r
        self.render()
        new, _, era = self.open_id.partition("/")
        if new == "new" and self.editor is None:         # "New campaign", on Campaigns; new/<era>, on Worlds
            self.editor = PresetEditor(self, None, campaign=True, world_id=era)
            if era:
                self.editor.modal._on_close = self._back_to_worlds
        p = next((x for x in r.get("presets") or [] if x["id"] == self.open_id), None) if self.open_id else None
        self.open_id = ""
        if p is not None and self.editor is None:
            self.editor = PresetEditor(self, p)

    def _back_to_worlds(self) -> None:
        if str(js.window.location.hash).startswith("#/presets/new/"):      # not when it closed because the player left
            self.app.go("worlds")

    def render(self) -> None:
        names = {c["id"]: c["name"] for c in self.data.get("characters") or []}
        pnames = {p["id"]: p["name"] for p in self.data.get("personas") or []}
        rows, chats = [], self.only_relationships
        for p in self.data.get("presets") or []:
            if chats and p.get("world_id"):
                continue
            pair = " · ".join(x for x in (names.get(p.get("character_id")), pnames.get(p.get("persona_id"))) if x)
            rows.append(
                f'<a class="pt-crow" href="#" data-edit="{esc(p["id"])}"><span class="pt-preset-ico"><i class="mdi mdi-tune-variant"></i></span>'
                f'<span class="pt-crow-txt"><span class="pt-crow-name">{esc(p["name"])}'
                + (f' <span class="pt-tag">{esc(pair)}</span>' if pair else "")
                + (' <span class="pt-tag">adventure pack</span>' if p["id"] in self.packs else "")
                + f'</span><span class="pt-crow-sub">{esc(p.get("scenario_note") or p.get("description") or "No opening note")}</span></span>'
                f'<span class="pt-crow-meta">affection {round(p.get("affection", 0))} · trust {round(p.get("trust", 0))}</span></a>')
        self.root.innerHTML = (
            '<div class="pt-page"><div class="pt-studio-head"><div><div class="pt-kicker">where stories start</div>'
            f'<h1 class="pt-h1">{"Starting" if chats else "Relationship"} <em>{"relationships" if chats else "presets"}</em></h1></div>'
            '<div class="pt-studio-headbtns"><button class="pt-btn primary" data-new="1">'
            f'<i class="mdi mdi-plus"></i>New {"relationship" if chats else "preset"}</button></div></div>'
            '<p class="pt-lead">'
            + ("How you and a character already stand when a one-off chat scene begins: old friends, rivals, strangers. "
               "Start one from their profile → One-off scene… " if chats else
               "A preset with an era is a campaign, played from the Campaigns page. One without is a starting "
               "relationship for a one-off chat scene, started from a character's profile → One-off scene… ")
            + 'It changes only that chat; the lasting relationship stays as it is.</p>'
            f'<div class="pt-chatlist">{"".join(rows)}</div>'
            + ('' if rows else f'<div class="pt-empty">No {"starting relationships" if chats else "presets"} yet.</div>') + '</div>')

    def _on_click(self, ev) -> None:
        if closest(ev, "[data-new]"):
            self.editor = PresetEditor(self, None)
            return
        row = closest(ev, "[data-edit]")
        if row:
            ev.preventDefault()
            p = next((x for x in self.data.get("presets") or [] if x["id"] == attr(row, "data-edit")), None)
            if p:
                self.editor = PresetEditor(self, p)


from ui.play_as import only_one  # noqa: E402
from ui.writing_style import read_style, style_box  # noqa: E402
from ui.scenario_tab import OPENING_KINDS  # noqa: E402 - one set of labels with the campaign's Scenario tab


def _opening_row(o: dict) -> str:
    kind = o.get("kind") or "narrator"
    opts = "".join(f'<option value="{v}"{" selected" if v == kind else ""}>{esc(t)}</option>'
                   for v, t in OPENING_KINDS)
    return ('<div class="pt-rep-row" data-rep="opening"><div class="pt-rep-head">'
            f'<select data-open-kind="1">{opts}</select>'
            '<button class="pt-mbtn" data-rm-open="1" title="Remove"><i class="mdi mdi-close"></i></button></div>'
            f'<textarea rows="2" data-open-text="1" placeholder="Rain hammers the shutters of the inn…">'
            f'{esc(o.get("text") or "")}</textarea></div>')


class RelationshipsView(PresetsView):
    """Chats → Starting relationships: the presets without an era. Those with one are campaigns (CLEAR_START_PLAN.md S-2)."""

    only_relationships = True


class PresetEditor:
    def __init__(self, view: PresetsView, p, campaign: bool = False, world_id: str = "") -> None:
        self.view = view
        self.p = p or {}
        new = not p
        if campaign and view.data.get("worlds"):
            ids = [w["id"] for w in view.data["worlds"]]
            self.p = {"world_id": world_id if world_id in ids else ids[0]}

        def opts(items, current, any_label):
            return f'<option value="">{any_label}</option>' + "".join(
                f'<option value="{esc(i["id"])}"{" selected" if i["id"] == current else ""}>{esc(i["name"])}</option>'
                for i in items)
        sliders = []
        for key, label, lo, hi, hint in PRESET_SLIDERS:
            val = self.p.get(key, 50 if key == "social_acceptance" else 0)
            sliders.append(f'<label class="pt-slider"><span>{label} · <b data-out="{key}">{val:g}</b>'
                           + (f' <small>{hint}</small>' if hint else "")
                           + f'</span><input type="range" min="{lo}" max="{hi}" step="5" value="{val:g}" data-key="{key}"></label>')
        self.lore, secrets = split(self.p.get("lore"))
        cur_style = self.p.get("style") or ""
        styles = "".join(f'<option value="{v}"{" selected" if v == cur_style else ""}>{t}</option>'
                         for v, t in (("", "The character's default style"), ("chat", "Chat style"),
                                      ("story", "Story style")))
        self.modal = Modal(
            '<div class="pt-form pt-pad">'
            f'<h2>{("New campaign" if campaign else "New preset") if new else "Edit " + esc(self.p.get("name"))}</h2>'
            f'<label>Name<input type="text" id="pr-name" value="{esc(self.p.get("name") or "")}" placeholder="Rainy night, old friends"></label>'
            '<div class="pt-row2">'
            f'<label>Suggested cast member<select id="pr-char">{opts(view.data.get("characters") or [], self.p.get("character_id"), "anyone")}</select></label>'
            f'<label>Suggested persona<select id="pr-persona">{opts(view.data.get("personas") or [], self.p.get("persona_id"), "any persona")}</select></label>'
            '</div><p class="pt-dim pt-open-tip" id="pr-played" hidden></p>'
            f'<label>Description<textarea id="pr-desc" rows="2">{esc(self.p.get("description") or "")}</textarea></label>'
            + self._world_html(view) + self._pack_html(view)
            + f'<label>Opening note<textarea id="pr-note" rows="2" placeholder="A storm has knocked the power out…">{esc(self.p.get("scenario_note") or "")}</textarea>'
            '</label><p class="pt-dim pt-open-tip">Shown before the greeting. An opening scene below replaces it.</p>'
            '<h3 class="pt-sub">Opening scene <small>the first messages, in order</small></h3>'
            '<p class="pt-dim pt-open-tip">Set the scene with the narrator, let the character speak first, leave yourself a note, '
            'or give the AI hidden setup to build toward. Without a message from the character, its greeting follows.</p>'
            f'<div class="pt-rep" id="pr-opening">{"".join(_opening_row(o) for o in self.p.get("opening") or [])}</div>'
            '<button class="pt-btn small" data-add-open="1"><i class="mdi mdi-plus"></i>Add an opening message</button>'
            f'<label>Starts in<select id="pr-style">{styles}</select></label>'
            '<h3 class="pt-sub">Scene buttons <small>shown while this is played, after the built-in and the '
            'character\'s own, up to six</small></h3>'
            '<p class="pt-dim pt-open-tip">"Put in the box" lets you finish it first: write <code>&lt;who&gt;</code> '
            'where a detail goes, and it is selected for you to type over.</p>'
            f'<div class="pt-rep" id="pr-beats">{"".join(beat_row(b) for b in self.p.get("scene_beats") or [])}</div>'
            '<button class="pt-btn small" data-add-beat="1"><i class="mdi mdi-plus"></i>Add a scene button</button>'
            '<h3 class="pt-sub">People <small>others in this story\'s world, joined to the character\'s own, up to twenty</small></h3>'
            '<p class="pt-dim pt-open-tip">The narrator brings them in instead of strangers. On a name the character '
            'also has, this one is used in these chats.</p>'
            f'<div class="pt-rep" id="pr-people">{"".join(person_row(p) for p in self.p.get("people") or [])}</div>'
            '<button class="pt-btn small" data-add-person="1"><i class="mdi mdi-plus"></i>Add a person</button>'
            '<h3 class="pt-sub">World notes <small>lore for this story only, beside the character\'s own lorebook</small></h3>'
            '<p class="pt-dim pt-open-tip">Each entry is read on its own, so make it one short, self-contained fact that '
            'names its subject: “The Gull\'s Rest is the dock tavern where smugglers meet”. '
            'With no trigger keys it is found by meaning.</p>'
            f'<div class="pt-rep" id="pr-lore">{"".join(lore_row(e, i) for i, e in enumerate(self.lore))}</div>'
            '<button class="pt-btn small" data-add-lore="1"><i class="mdi mdi-plus"></i>Add a world note</button>'
            '<div class="pt-form" id="pr-secrets"></div>'
            f'<div class="pt-sliders">{"".join(sliders)}</div>'
            '<div class="pt-form-actions">'
            + ('' if new else '<button class="pt-btn danger" data-delete="1">Delete</button><span class="pt-flex"></span>')
            + '<button class="pt-btn ghost" data-close="1">Cancel</button>'
            '<button class="pt-btn primary" data-save="1">Save</button></div></div>', cls="pt-wide")
        panel = self.modal.panel
        self.modal.listeners.on(panel, "click", self._on_click)
        self.modal.listeners.on(panel, "input", self._on_input)
        self.modal.listeners.on(panel, "change", self._on_member)
        self.secrets = SecretsEditor(panel.querySelector("#pr-secrets"), secrets, people_of(view.data), self._words,
                                     bool(view.data.get("secrets") and panel.querySelector("#pr-world")))
        self._show_secrets()
        if panel.querySelector("#pr-world"):
            self._show_leave(set(self.p.get("leaves_out") or []))
        self._show_played()
        box = panel.querySelector("#pr-timeline")
        if box:
            from ui.timeline import TimelineEditor
            self.timeline = TimelineEditor(box, self.p.get("timeline"), [(x["id"], x["name"]) for x in
                                           [*(view.data.get("personas") or []), *(view.data.get("characters") or [])]],
                                           lambda: self._picked_world().get("events") or [])

    def _on_member(self, ev) -> None:
        """At the start implies in the storyline; leaving the storyline leaves the start. Who is in the story isn't
        left out of it, either way round."""
        t = ev.target
        panel = self.modal.panel
        look = self.secrets.change(t)
        if look:
            spawn(look, "look at the words")
        if attr(t, "id") == "pr-world":
            self._show_secrets()
            self._show_leave(set())
            self._show_played()
            return
        if attr(t, "id") == "pr-persona":
            self._show_played()
            return
        if attr(t, "data-leave"):
            for flag in ("data-pmember", "data-pcast") if t.checked else ():
                box = panel.querySelector(f'[{flag}="{attr(t, "data-leave")}"]')
                if box:
                    box.checked = False
            self._count_leave()
            return
        who = attr(t, "data-pcast") or attr(t, "data-pmember")
        if who and t.checked:
            box = panel.querySelector(f'[data-leave="{who}"]')
            if box:
                box.checked = False
                self._count_leave()
        if attr(t, "data-pcast") and t.checked:
            box = panel.querySelector(f'[data-pmember="{attr(t, "data-pcast")}"]')
            if box:
                box.checked = True
        elif attr(t, "data-pmember") and not t.checked:
            box = panel.querySelector(f'[data-pcast="{attr(t, "data-pmember")}"]')
            if box:
                box.checked = False

    def _show_played(self) -> None:
        """Someone from the cast who is the player's persona isn't offered as cast as well. Their ticks are only hidden, so
        another persona brings them back; People.save_preset leaves them out."""
        panel = self.modal.panel
        pid = str(panel.querySelector("#pr-persona").value)
        me = next((p for p in self.view.data.get("personas") or [] if p["id"] == pid), {})
        card = me.get("template_id") or ""
        note = panel.querySelector("#pr-played")
        note.hidden = not card
        note.textContent = only_one(me["name"], me.get("pronouns") or "") if card else ""
        for flag in ("data-member", "data-leave-row"):
            for row in panel.querySelectorAll(f"[{flag}]"):
                row.hidden = attr(row, flag) == card
        chars = panel.querySelector("#pr-char")
        for o in chars.options:
            o.hidden = o.disabled = bool(card) and str(o.value) == card
        if card and str(chars.value) == card:
            chars.value = ""
        if panel.querySelector("#pr-leave"):
            self._count_leave()

    def _world_html(self, view) -> str:
        """For RPG campaigns: the world this scenario belongs to, where and when it starts,
        and who is there at the start. Plain scenario chats ignore all of it."""
        worlds = view.data.get("worlds") or []
        if not worlds and not self.p.get("world_id"):
            return ""
        wid = self.p.get("world_id") or ""
        wsel = '<option value="">Not in an era</option>' + "".join(
            f'<option value="{esc(w["id"])}"{" selected" if w["id"] == wid else ""}>{esc(w["name"])}</option>'
            for w in worlds)
        cast = set(self.p.get("cast") or [])
        members = set(self.p.get("members") or []) | cast
        boxes = "".join(
            f'<div class="pt-member-row" data-member="{esc(c["id"])}"><span>{esc(c["name"])}</span>'
            f'<label class="pt-check"><input type="checkbox" data-pmember="{esc(c["id"])}"'
            f'{" checked" if c["id"] in members else ""}>In this storyline</label>'
            f'<label class="pt-check"><input type="checkbox" data-pcast="{esc(c["id"])}"'
            f'{" checked" if c["id"] in cast else ""}>At the start</label></div>'
            for c in view.data.get("characters") or [])
        return ('<details class="pt-world-fields"' + (" open" if wid else "") + '>'
                '<summary>In an era, as a campaign</summary>'
                f'<label>Era<select id="pr-world">{wsel}</select></label>'
                '<div class="pt-row2">'
                f'<label>Starts at<input type="text" id="pr-start-loc" maxlength="120" value="{esc(self.p.get("start_location") or "")}" placeholder="Caer Wenallt"></label>'
                f'<label>{"When, in words" if view.data.get("eras") else "When"}<input type="text" id="pr-start-date" maxlength="80" value="{esc(self.p.get("start_date") or "")}" placeholder="1995-10-14"></label>'
                '</div>'
                '<p class="pt-dim pt-open-tip"><b>Cast.</b> Who is part of this storyline (they join the '
                'era\'s cast too), and who is in the opening scene: the campaign '
                'begins with them there.</p>'
                f'<div class="pt-member-list">{boxes}</div>' + self._own_html(view) + self._story_html(view)
                + '</details>')

    def _own_html(self, view) -> str:
        """What this story says beside its world, and what it does without (WORLD_ERAS_PLAN.md S-3)."""
        if not view.data.get("eras"):
            return ""
        return ('<label>Starts on<input type="text" id="pr-starts-on" maxlength="10" '
                f'value="{esc(self.p.get("starts_on") or "")}" placeholder="1912-04-14"></label>'
                '<p class="pt-dim pt-open-tip" id="pr-starts-tip"></p>'
                '<label>This story\'s rules<textarea id="pr-rules" rows="3" placeholder="True in this story, on top of '
                f'how its world works.">{esc(self.p.get("rules") or "")}</textarea></label>'
                '<label>How to narrate it<textarea id="pr-guide" rows="2" placeholder="Slow and quiet; let silences sit.">'
                f'{esc(self.p.get("narrator_guidance") or "")}</textarea></label>'
                + style_box(self.p, "pr", "campaign", esc) +
                '<details class="pt-access" id="pr-leave"><summary></summary><div id="pr-leave-list"></div></details>'
                '<h3 class="pt-sub">This story\'s events <small>beside its era\'s timeline, each on its day</small></h3>'
                '<div id="pr-timeline"></div>')

    def _show_secrets(self) -> None:
        """Only a campaign keeps shared secrets: a chat has nobody to keep them from. Hidden ones are still saved."""
        world = self.modal.panel.querySelector("#pr-world")
        self.modal.panel.querySelector("#pr-secrets").hidden = not (world and str(world.value))

    async def _words(self, truth: str, cover: str, words: list) -> dict:
        from bff.campaigns import Campaigns
        return await Campaigns().secret_words(str(self.modal.panel.querySelector("#pr-world").value), truth, cover, words)

    def _picked_world(self) -> dict:
        wid = str(self.modal.panel.querySelector("#pr-world").value)
        return next((w for w in self.view.data.get("worlds") or [] if w["id"] == wid), {})

    def _show_leave(self, ticked) -> None:
        """What the chosen world has that this story can do without, with `ticked` left out."""
        panel = self.modal.panel
        if not panel.querySelector("#pr-leave"):
            return
        w = self._picked_world()
        names = {c["id"]: c["name"] for c in self.view.data.get("characters") or []}
        groups = [("Cast", [(c, names[c]) for c in w.get("cast") or [] if c in names]),
                  ("Lore", [(e["id"], e["name"]) for e in w.get("lore") or []]),
                  ("Events", [(e["id"], f'{e["name"]} ({e["on"]})') for e in w.get("events") or []])]
        panel.querySelector("#pr-leave-list").innerHTML = "".join(
            f'<p class="pt-dim">{title}</p><div class="pt-checks">' + "".join(
                f'<label class="pt-check plain" data-leave-row="{esc(i)}"><input type="checkbox" data-leave="{esc(i)}"{" checked" if i in ticked else ""}>'
                f'{esc(name)}</label>' for i, name in items) + '</div>'
            for title, items in groups if items) or '<p class="pt-dim">This era has nothing to leave out yet.</p>'
        panel.querySelector("#pr-starts-tip").textContent = (
            f"A day in {w['name']}, which starts on {w['starts']}. Empty: that day." if w.get("starts") else
            "For an era with dates: the day the story starts. This one has none.")
        self._count_leave()

    def _left_out(self) -> list:
        return [attr(b, "data-leave") for b in self.modal.panel.querySelectorAll("[data-leave]")
                if b.checked and not b.closest("[data-leave-row]").hidden]

    def _count_leave(self) -> None:
        self.modal.panel.querySelector("#pr-leave summary").textContent = (
            f"Leave out of this story ({len(self._left_out())})")

    def _story_html(self, view) -> str:
        """What the story is about, for the storyteller (STORY_CIRCLE_PLAN.md S-1)."""
        if not view.data.get("storyteller"):
            return ""
        s = self.p.get("story") or {}
        return ('<p class="pt-dim pt-open-tip"><b>The story.</b> For the storyteller, when it is on. '
                'All optional: what you leave empty, it decides.</p>'
                f'<label>The story\'s question<input type="text" id="pr-st-question" maxlength="300" '
                f'value="{esc(s.get("question") or "")}" placeholder="Can a family that hides ever be at home?"></label>'
                f'<label>What the player\'s character wants<input type="text" id="pr-st-want" maxlength="300" '
                f'value="{esc(s.get("want") or "")}" placeholder="To keep the secret"></label>'
                f'<label>What they really need (players won\'t see this)<input type="text" id="pr-st-need" '
                f'maxlength="300" value="{esc(s.get("need") or "")}" placeholder="To be known"></label>')

    def _pack_html(self, view) -> str:
        """Create adventure pack, for a saved scenario with a world (ADVENTURE_PACKS_PLAN.md D-2)."""
        if not (view.data.get("worlds") or self.p.get("world_id")):
            return ""
        head = ('<h3 class="pt-sub">Adventure pack</h3><p class="pt-dim pt-open-tip">Share this campaign and its world '
                'as a pack anyone can import and play from the start.</p>')
        if not self.p.get("id"):
            return head + '<p class="pt-dim">Save this campaign, then make it an adventure pack.</p>'
        if not self.p.get("world_id"):
            return head + '<p class="pt-dim">Pick an era to make this campaign an adventure pack.</p>'
        return head + ('<button class="pt-btn small" data-pack="1"><i class="mdi mdi-package-variant"></i>'
                       f'<span data-pack-label>{self._pack_label()}</span></button>')

    def _pack_label(self) -> str:
        return "Adventure pack…" if self.p.get("id") in self.view.packs else "Create adventure pack"

    async def _pack_changed(self) -> None:
        await self.view.load()
        label = self.modal.panel.querySelector("[data-pack-label]") if self.modal.open else None
        if label:
            label.textContent = self._pack_label()

    def _on_input(self, ev) -> None:
        key = attr(ev.target, "data-key")
        if key:
            self.modal.panel.querySelector(f'[data-out="{key}"]').textContent = str(ev.target.value)

    def _on_click(self, ev) -> None:
        if closest(ev, "#pr-timeline") and self.timeline.click(ev.target):
            ev.preventDefault()
            return
        done = closest(ev, "#pr-secrets") and self.secrets.click(ev.target)
        if done:
            ev.preventDefault()
            if done is not True:
                spawn(done, "suggest words")
            return
        if closest(ev, "[data-add-open]"):
            ev.preventDefault()
            box = self.modal.panel.querySelector("#pr-opening")
            box.insertAdjacentHTML("beforeend", _opening_row({}))
            box.lastElementChild.querySelector("textarea").focus()
            return
        for flag, box_id, make in (("data-add-beat", "#pr-beats", lambda: beat_row({})),
                                   ("data-add-lore", "#pr-lore", lambda: lore_row({}, -1)),
                                   ("data-add-person", "#pr-people", lambda: person_row({}))):
            if closest(ev, f"[{flag}]"):
                ev.preventDefault()
                box = self.modal.panel.querySelector(box_id)
                if flag == "data-add-beat" and box.children.length >= 6:
                    toast("Six scene buttons at most.", "info")
                    return
                if flag == "data-add-person" and box.children.length >= 20:
                    toast("Twenty people at most.", "info")
                    return
                box.insertAdjacentHTML("beforeend", make())
                box.lastElementChild.querySelector("input").focus()
                return
        rm = closest(ev, "[data-rm-open], [data-rm]")
        if rm:
            ev.preventDefault()
            rm.closest(".pt-rep-row").remove()
            return
        if closest(ev, "[data-pack]"):
            ev.preventDefault()
            from ui.adventure import open_pack_dialog
            spawn(open_pack_dialog(self.p["id"], self._pack_changed), "adventure pack")
            return
        if closest(ev, "[data-save]"):
            spawn(self._save(), "save preset")
        elif closest(ev, "[data-delete]"):
            spawn(self._delete(), "delete preset")

    async def _save(self) -> None:
        panel = self.modal.panel
        fields = {"name": str(panel.querySelector("#pr-name").value).strip(),
                  "character_id": str(panel.querySelector("#pr-char").value),
                  "persona_id": str(panel.querySelector("#pr-persona").value),
                  "description": str(panel.querySelector("#pr-desc").value).strip(),
                  "scenario_note": str(panel.querySelector("#pr-note").value).strip(),
                  "opening": [{"kind": str(row.querySelector("[data-open-kind]").value),
                               "text": str(row.querySelector("[data-open-text]").value).strip()}
                              for row in panel.querySelectorAll('[data-rep="opening"]')
                              if str(row.querySelector("[data-open-text]").value).strip()],
                  "style": str(panel.querySelector("#pr-style").value),
                  "scene_beats": read_beats(panel),
                  "people": read_people(panel),
                  "lore": [e for e in read_lore(panel, self.lore) if e["content"].strip()] + self.secrets.value()}
        if panel.querySelector("#pr-world"):
            fields.update({"world_id": str(panel.querySelector("#pr-world").value),
                           "start_location": str(panel.querySelector("#pr-start-loc").value).strip(),
                           "start_date": str(panel.querySelector("#pr-start-date").value).strip(),
                           "cast": [attr(b, "data-pcast") for b in panel.querySelectorAll("[data-pcast]") if b.checked],
                           "members": [attr(b, "data-pmember") for b in panel.querySelectorAll("[data-pmember]")
                                       if b.checked]})
        if panel.querySelector("#pr-leave"):
            fields.update({"starts_on": str(panel.querySelector("#pr-starts-on").value).strip(),
                           "rules": str(panel.querySelector("#pr-rules").value).strip(),
                           "narrator_guidance": str(panel.querySelector("#pr-guide").value).strip(),
                           **read_style(panel, "pr"),
                           "leaves_out": self._left_out(), "timeline": self.timeline.value()})
        if panel.querySelector("#pr-st-need"):
            fields.update({"story": {k: str(panel.querySelector(f"#pr-st-{k}").value).strip()
                                     for k in ("question", "want", "need")}})
        for el in panel.querySelectorAll("[data-key]"):
            fields[attr(el, "data-key")] = float(el.value)
        r = await People().save_preset(self.p.get("id", ""), fields)
        if failed(r, "save the preset"):
            return
        self.modal.close()
        toast(f"{fields['name']} saved.", "success")
        await self.view.load()

    async def _delete(self) -> None:
        if not await message.confirm(f"Delete the preset {self.p.get('name')}? Chats started from it are not affected.",
                                     title="Delete preset", ok_text="Delete", danger=True):
            return
        r = await People().delete_preset(self.p["id"])
        if failed(r, "delete the preset"):
            return
        self.modal.close()
        await self.view.load()
