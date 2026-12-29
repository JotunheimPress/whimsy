"""The character profile modal (Ember's): cover, avatar, actions, then who they are.

Actions, in Ember's order with Whimsy's extras:
- **Continue** — the latest chat, when it has gone past the greeting.
- **Start chat** — a new chat with the greeting chosen in the Greeting section (‹ 1/3 ›),
  as the active persona, in narrative_engine.
- **Scenario…** — Whimsy's preset wizard: persona and preset. A scenario chat has the preset's own
  relationship, a fresh start for that chat only (narrative_engine has no "keep the relationship" mode, D-32).
- **Copy as persona** — someone to play, made from this card (services/adopt.py), opened in the persona editor.
- **Edit** (the Studio, Phase 4) · **Export** (V2/V3 PNG) · **Delete** (confirmed).

The relationship strip shows where this character stands with the active persona.
"""
from __future__ import annotations

import js

from wapyt import ContextMenu, ContextMenuConfig, MenuItem, message

from bff.library import Library
from bff.people import People
from ui.common import (Modal, ago, character_deleted, attr, avatar_html, closest, esc, failed, full_size, picture_name,
                       portrait_url, spawn, toast)
from ui.play_as import start_as
from ui.hub_share import ShareDialog, share_button

AXES = [("affection", "Affection"), ("trust", "Trust"), ("attraction", "Attraction"), ("tension", "Tension")]


def _paras(text: str) -> str:
    """Card prose as paragraphs; *asterisk* actions in serif italic, like chat narration."""
    import re

    out = []
    for block in [b.strip() for b in (text or "").split("\n\n") if b.strip()]:
        html = esc(block).replace("\n", "<br>")
        html = re.sub(r"\*([^*\n]+)\*", r'<em class="pt-act">\1</em>', html)
        out.append(f"<p>{html}</p>")
    return "".join(out)


def _bar(value: float) -> str:
    """An axis value (-100..100) as a centred bar: right of centre positive."""
    v = max(-100.0, min(100.0, float(value or 0)))
    left = 50 if v >= 0 else 50 + v / 2
    width = abs(v) / 2
    return (f'<span class="pt-axis-bar"><span class="pt-axis-fill{" neg" if v < 0 else ""}" '
            f'style="left:{left}%;width:{width}%"></span></span>')


class ProfileModal:
    def __init__(self, app, card_id: str, on_close=None) -> None:
        self.app = app
        self.card_id = card_id
        self.data: dict = {}
        self.greeting = 0
        self.export_menu = None
        self._on_close = on_close
        self.modal = Modal('<div class="pt-prof-loading"><span class="pt-spin"></span></div>',
                           cls="pt-prof", on_close=self._closed)
        self.modal.listeners.on(self.modal.panel, "click", self._on_click)
        spawn(self.load(), "profile")

    def close(self) -> None:
        self.modal.close()

    def _closed(self) -> None:
        """Runs once however the modal closes (button, Esc, backdrop, navigation)."""
        if self.export_menu is not None:
            self.export_menu.destroy()
            self.export_menu = None
        if self._on_close:
            self._on_close()

    async def load(self) -> None:
        r = await Library().profile(self.card_id)
        if not self.modal.open:
            return
        if failed(r, "open the profile"):
            self.close()
            return
        self.data = r
        self.render()

    # --- render ----------------------------------------------------------------
    def render(self) -> None:
        d = self.data
        c, chats = d["card"], d["chats"]
        url = portrait_url(c["id"], c.get("updated_at", "")) if c.get("has_portrait") else ""
        cover = (f'<img class="pt-prof-bg" src="{esc(url)}" alt=""><img class="pt-prof-coverimg" src="{esc(url)}" alt="">'
                 if url else '<div class="pt-prof-bg letter"></div>')
        stats = [f'<span><i class="mdi mdi-forum-outline"></i><b>{chats["count"]}</b> your chats</span>']
        if chats.get("latest_at"):
            stats.append(f'<span>last {esc(ago(chats["latest_at"]))}</span>')
        if d.get("relationship"):
            stats.append(f'<span class="pt-tag">{esc(d["relationship"].get("stage") or "")} '
                         f'with {esc(d["persona"]["name"])}</span>')
        if c.get("creator"):
            stats.append(f'<span>by <b>{esc(c["creator"])}</b></span>')

        can_continue = bool(chats.get("resume_id"))
        actions = []
        if can_continue:
            actions.append('<button class="pt-btn primary" data-act="continue">'
                           '<i class="mdi mdi-play"></i>Continue</button>')
        actions.append(f'<button class="pt-btn{"" if can_continue else " primary"}" data-act="start">'
                       '<i class="mdi mdi-message-plus-outline"></i>Start chat</button>')
        if start_as(self.app.shell or {}, self.card_id):
            actions.append('<button class="pt-btn" data-act="play-as"><i class="mdi mdi-sword-cross"></i>'
                           f'Play as {esc(c["name"])}</button>')
        if d.get("presets"):
            actions.append('<button class="pt-btn" data-act="scenario"><i class="mdi mdi-tune-variant"></i>One-off scene…</button>')
        actions += [
            f'<a class="pt-btn" href="#/create/{esc(c["id"])}"><i class="mdi mdi-pencil-outline"></i>Edit</a>',
            '<button class="pt-btn" data-act="persona" title="Make a persona you can play from this character. '
            'The character stays as they are"><i class="mdi mdi-content-copy"></i>Copy as persona</button>',
            '<button class="pt-btn" data-act="export"><i class="mdi mdi-export-variant"></i>Export</button>',
            share_button(self.app),
        ]
        actions += [
            '<button class="pt-btn danger" data-act="delete"><i class="mdi mdi-delete-outline"></i>Delete</button>',
            '<button class="pt-btn ghost" data-close="1">Close</button>',
        ]
        tags = "".join(f'<span class="pt-pill static">{esc(t)}</span>' for t in c.get("tags") or [])
        sections = []
        if d.get("relationship"):
            sections.append(self._relationship_html())
        for title, key in (("About", "description"), ("Personality", "personality"), ("Situation", "scenario")):
            if (c.get(key) or "").strip():
                sections.append(f'<section class="pt-prof-sec"><h3>{title}</h3>'
                                f'<div class="pt-prose clamp" data-clamp="1">{_paras(c[key])}</div></section>')
        sections.append(self._membership_html())
        sections.append(self._greeting_html())
        if c.get("starters"):
            chips = "".join(f'<span class="pt-chip">{esc(s)}</span>' for s in c["starters"])
            sections.append(f'<section class="pt-prof-sec"><h3>Try saying</h3><div class="pt-chips">{chips}</div></section>')
        self.modal.set_html(
            f'<div class="pt-prof-cover">{cover}</div>'
            '<button class="pt-ibtn pt-prof-x" data-close="1" title="Close"><i class="mdi mdi-close"></i></button>'
            '<div class="pt-prof-body">'
            '<div class="pt-prof-head">'
            + avatar_html(c["name"], url, 76, "pt-prof-ava")
            + f'<div><h2>{esc(c["name"])}</h2><p>{esc(c.get("tagline") or "")}</p></div></div>'
            f'<div class="pt-prof-stats">{"".join(stats)}</div>'
            f'<div class="pt-prof-actions">{"".join(actions)}</div>'
            + (f'<div class="pt-prof-tags">{tags}</div>' if tags else "")
            + "".join(sections)
            + '</div>')

    def _relationship_html(self) -> str:
        r = self.data["relationship"]
        rows = "".join(
            f'<div class="pt-axis"><span>{label}</span>{_bar(r.get(key, 0))}'
            f'<b>{round(float(r.get(key) or 0))}</b></div>' for key, label in AXES)
        extra = []
        if r.get("emotional_level"):
            extra.append(f'Emotionally <b>{esc(r["emotional_level"])}</b>')
        if r.get("physical_tier_label"):
            extra.append(f'Comfort <b>{esc(r["physical_tier_label"])}</b>')
        return (f'<section class="pt-prof-sec"><h3>With {esc((self.data.get("persona") or {}).get("name") or "you")} · '
                f'<span class="pt-acc">{esc(r.get("stage") or "")}</span>'
                '<button class="pt-btn small ghost" data-act="start-rel" title="Where this relationship starts">'
                '<i class="mdi mdi-tune-vertical"></i>Where you start…</button></h3>'
                f'<div class="pt-axes">{rows}</div>'
                + (f'<p class="pt-dim">{" · ".join(extra)}</p>' if extra else "")
                + '</section>')

    def _membership_html(self) -> str:
        """The worlds and scenarios this cast member belongs to (#90), from the shell."""
        shell = self.app.shell or {}
        me = next((c for c in shell.get("characters") or [] if c["id"] == self.card_id), {})
        mine_w, mine_s = set(me.get("worlds") or []), set(me.get("scenarios") or [])
        chips = []
        for w in shell.get("worlds") or []:
            if w["id"] not in mine_w:
                continue
            scen = [sc["name"] for sc in w.get("scenarios") or [] if sc["id"] in mine_s]
            chips.append(f'<span class="pt-chip"><i class="mdi mdi-earth"></i> {esc(w["name"])}'
                         + (f' · {esc(", ".join(scen))}' if scen else "") + '</span>')
        body = (f'<div class="pt-chips">{"".join(chips)}</div>' if chips
                else '<p class="pt-dim">Not in any era yet.</p>')
        edit = ('<button class="pt-btn small" data-act="membership"><i class="mdi mdi-pencil-outline"></i>'
                'Change…</button>' if shell.get("worlds") else
                '<p class="pt-dim">Make a world on Worlds to place them in it.</p>')
        return (f'<section class="pt-prof-sec" id="pf-member"><h3>Eras and campaigns</h3>{body}{edit}'
                '</section>')

    def _greeting_html(self) -> str:
        greetings = [g for g in self.data["card"]["greetings"]]
        if not any((g or "").strip() for g in greetings):
            return ""
        i = max(0, min(self.greeting, len(greetings) - 1))
        nav = ""
        if len(greetings) > 1:
            nav = (f'<span class="pt-swipe"><button class="pt-ibtn sm" data-greet="-1" title="Previous greeting">'
                   f'<i class="mdi mdi-chevron-left"></i></button><span>{i + 1}/{len(greetings)}</span>'
                   '<button class="pt-ibtn sm" data-greet="1" title="Next greeting"><i class="mdi mdi-chevron-right"></i></button></span>')
        text = greetings[i] or "(empty — a generic opener is used)"
        return (f'<section class="pt-prof-sec"><h3>Greeting {nav}</h3>'
                f'<div class="pt-greet">{_paras(text)}</div>'
                + ('<p class="pt-dim">Start chat opens with this one.</p>' if len(greetings) > 1 else "")
                + '</section>')

    # --- events ----------------------------------------------------------------
    def _on_click(self, ev) -> None:
        clamp = closest(ev, "[data-clamp]")
        if clamp:
            clamp.classList.toggle("clamp")
        greet = closest(ev, "[data-greet]")
        if greet:
            n = len(self.data["card"]["greetings"])
            self.greeting = (self.greeting + int(attr(greet, "data-greet"))) % n
            sec = greet.closest(".pt-prof-sec")
            sec.outerHTML = self._greeting_html()
            return
        act = closest(ev, "[data-act]")
        if not act:
            return
        which = attr(act, "data-act")
        if which == "continue":
            self.app.go(f"chat/{self.data['chats']['resume_id']}")
        elif which == "start":
            spawn(self._start(), "start chat")
        elif which == "play-as":
            self.app.go(start_as(self.app.shell or {}, self.card_id))
        elif which == "scenario":
            ScenarioDialog(self.app, self.data, self.greeting)
        elif which == "persona":
            spawn(self._copy_as_persona(act), "copy as persona")
        elif which == "export":
            self._export_menu(act)
        elif which == "share":
            spawn(ShareDialog(self.app, "character", self.card_id).open(), "share to the hub")
        elif which == "start-rel" and self.data.get("persona"):
            from ui.memory import StartModal

            StartModal(self.card_id, self.data["persona"]["id"], on_saved=lambda: spawn(self.load(), "profile"))
        elif which == "membership":
            MembershipDialog(self.app, self.card_id, self.data["card"]["name"], self._membership_saved)
        elif which == "delete":
            spawn(self._delete(), "delete character")

    async def _start(self, **extra) -> None:
        r = await Library().start_chat(self.card_id, self.greeting, **extra)
        if failed(r, "start a chat"):
            return
        await self.app.refresh()
        self.app.go(f"chat/{r['session_id']}")

    async def _copy_as_persona(self, button) -> None:
        button.disabled = True                       # a second click would make a second one
        try:
            name = self.data["card"]["name"]
            r = await People().copy_as_persona(self.card_id)
            if not failed(r, "copy them") and r.get("exists"):
                if not await message.confirm(f"You already have a persona made from {name}. Make another copy? The one you "
                                             "have stays as it is.", title="Copy as persona", ok_text="Make another"):
                    return
                r = await People().copy_as_persona(self.card_id, True)
                failed(r, "copy them")
            if not r.get("ok"):
                return
        finally:
            button.disabled = False
        cut = r.get("shortened") or []
        toast(f"{name} is now a persona too." + (f" Shortened to fit: {', '.join(cut).lower()}." if cut else ""),
              "success", 9000 if cut else 4000)
        await self.app.refresh()
        self.app.go(f"personas/{r['id']}")

    def _export_menu(self, button) -> None:
        if self.export_menu is None:
            self.export_menu = ContextMenu(ContextMenuConfig(items=[
                MenuItem(id="2", label="PNG card · V2 (SillyTavern, most tools)", icon="mdi-file-image-outline"),
                MenuItem(id="3", label="PNG card · V3", icon="mdi-file-image-outline"),
                *([MenuItem(id="portrait", label="Portrait only · full size", icon="mdi-image-outline")]
                  if self.data["card"].get("has_portrait") else []),
            ]))
            self.export_menu.on_select(lambda p: self._download((p or {}).get("id") or "2"))
        rect = button.getBoundingClientRect()
        self.export_menu.show_at(rect.left, rect.bottom + 6)

    def _download(self, version: str) -> None:
        a = js.document.createElement("a")
        a.href = f"/pmedia/card/{js.encodeURIComponent(self.card_id)}/export.png?version={version}"
        a.download = ""
        if version == "portrait":
            a.href = full_size(portrait_url(self.card_id))
            a.download = picture_name(self.data["card"]["name"])
        js.document.body.appendChild(a)
        a.click()
        a.remove()

    async def _delete(self) -> None:
        name = self.data["card"]["name"]
        n = int((self.data.get("chats") or {}).get("count") or 0)
        chats = (f"{'both' if n == 2 else 'all'} {n} chats with them" if n > 1
                 else "your chat with them" if n == 1 else "their chats (there are none)")
        if not await message.confirm(
                f"Delete {name}? This also deletes {chats}, and their relationships and "
                "memories. It can't be undone.", title="Delete cast member", ok_text="Delete",
                danger=True):
            return
        r = await Library().delete_card(self.card_id)
        if failed(r, f"delete {name}"):
            return
        toast(character_deleted(name, r.get("chats") or 0), "success")
        self.close()
        await self.app.refresh()


    def _membership_saved(self) -> None:
        sec = self.modal.panel.querySelector("#pf-member")
        if sec:
            sec.outerHTML = self._membership_html()


class MembershipDialog:
    """Which worlds and scenarios a cast member belongs to (#90). Each world lists its
    scenarios; ticking a scenario ticks its world, and unticking a world unticks them.
    Saved into the worlds' and scenarios' own cast lists, so their editors agree."""

    def __init__(self, app, card_id: str, name: str, on_saved=None) -> None:
        self.app, self.card_id, self.name, self.on_saved = app, card_id, name, on_saved
        self.modal = Modal('<div class="pt-prof-loading"><span class="pt-spin"></span></div>', cls="pt-narrow")
        self.modal.listeners.on(self.modal.panel, "click", self._on_click)
        self.modal.listeners.on(self.modal.panel, "change", self._on_change)
        spawn(self.load(), "membership")

    async def load(self) -> None:
        r = await Library().membership(self.card_id)
        if not self.modal.open:
            return
        if failed(r, "load the eras"):
            self.modal.close()
            return
        mine_w, mine_s = set(r.get("worlds") or []), set(r.get("scenarios") or [])
        rows = []
        for w in r.get("choices") or []:
            scen = "".join(
                f'<label class="pt-check"><input type="checkbox" data-scen="{esc(sc["id"])}" '
                f'data-of="{esc(w["id"])}"{" checked" if sc["id"] in mine_s else ""}>{esc(sc["name"])}'
                + (' <small class="pt-dim">at the start</small>' if sc.get("at_start") else "") + '</label>'
                for sc in w.get("scenarios") or [])
            rows.append(
                '<div class="pt-member-world">'
                f'<label class="pt-check"><input type="checkbox" data-world="{esc(w["id"])}"'
                f'{" checked" if w["id"] in mine_w else ""}><i class="mdi mdi-earth"></i> {esc(w["name"])}</label>'
                + (f'<div class="pt-member-scen">{scen}</div>' if scen else "") + '</div>')
        self.modal.set_html(
            '<div class="pt-form">'
            f'<h2>Eras and campaigns <span class="pt-dim">{esc(self.name)}</span></h2>'
            '<p class="pt-dim">An era\'s cast starts as side characters when it is played. A campaign '
            'is a storyline in its era: being part of one places them in that era too.</p>'
            + ("".join(rows) or '<p class="pt-dim">No eras yet.</p>')
            + '<div class="pt-form-actions"><button class="pt-btn ghost" data-close="1">Cancel</button>'
            '<button class="pt-btn primary" data-save="1">Save</button></div></div>')

    def _on_change(self, ev) -> None:
        t = ev.target
        panel = self.modal.panel
        if attr(t, "data-scen") and t.checked:
            box = panel.querySelector(f'[data-world="{attr(t, "data-of")}"]')
            if box:
                box.checked = True
        elif attr(t, "data-world") and not t.checked:
            for b in panel.querySelectorAll(f'[data-of="{attr(t, "data-world")}"]'):
                b.checked = False

    def _on_click(self, ev) -> None:
        if closest(ev, "[data-save]"):
            spawn(self._save(), "save membership")

    async def _save(self) -> None:
        panel = self.modal.panel
        worlds = [attr(b, "data-world") for b in panel.querySelectorAll("[data-world]") if b.checked]
        scenarios = [attr(b, "data-scen") for b in panel.querySelectorAll("[data-scen]") if b.checked]
        r = await Library().set_membership(self.card_id, worlds, scenarios)
        if failed(r, "save the eras"):
            return
        self.modal.close()
        toast(f"{self.name}'s eras saved.", "success")
        await self.app.refresh()
        if self.on_saved:
            self.on_saved()


class ScenarioDialog:
    """Whimsy's scenario wizard, in Ember's modal: persona and preset."""

    def __init__(self, app, profile: dict, greeting: int) -> None:
        self.app = app
        self.profile = profile
        self.greeting = greeting
        card = profile["card"]
        presets = profile.get("presets") or []
        suggested = next((p for p in presets if p.get("character_id") == card["id"]), presets[0] if presets else None)
        active = (profile.get("persona") or {}).get("id") or ""
        # No persona in use: nothing is picked for you; starting asks for one.
        persona_opts = ('' if active else '<option value="" selected>Choose a persona…</option>') + "".join(
            f'<option value="{esc(p["id"])}"{" selected" if p["id"] == active else ""}>'
            f'{esc(p["name"])}{" · " + esc(p["title"]) if p.get("title") else ""}</option>'
            for p in profile.get("personas") or [])
        preset_opts = "".join(
            f'<option value="{esc(p["id"])}"{" selected" if suggested and p["id"] == suggested["id"] else ""}>'
            f'{esc(p["name"])}</option>' for p in presets)
        self.modal = Modal(
            '<div class="pt-form">'
            f'<h2>New one-off scene <span class="pt-dim">with {esc(card["name"])}</span></h2>'
            '<label>Persona<select id="sc-persona">' + persona_opts + '</select></label>'
            '<label>Preset<select id="sc-preset">' + preset_opts + '</select></label>'
            '<p class="pt-dim" id="sc-note"></p>'
            '<p class="pt-dim">The preset\'s relationship is a fresh start for this chat only; your lasting '
            'relationship isn\'t changed by it.</p>'
            '<div class="pt-form-actions"><button class="pt-btn ghost" data-close="1">Cancel</button>'
            '<button class="pt-btn primary" data-go="1"><i class="mdi mdi-play"></i>Start the scene</button></div>'
            '</div>', cls="pt-narrow")
        self.modal.listeners.on(self.modal.panel, "click", self._on_click)
        self.modal.listeners.on(self.modal.panel.querySelector("#sc-preset"), "change", lambda _e: self._note())
        self._note()

    def _note(self) -> None:
        pid = str(self.modal.panel.querySelector("#sc-preset").value)
        preset = next((p for p in self.profile.get("presets") or [] if p["id"] == pid), None)
        note = self.modal.panel.querySelector("#sc-note")
        note.textContent = f"Opens with: {preset['note']}" if preset and preset.get("note") else ""
        # A preset may suggest a persona, as on the classic page.
        if preset and preset.get("persona_id"):
            sel = self.modal.panel.querySelector("#sc-persona")
            if any(p["id"] == preset["persona_id"] for p in self.profile.get("personas") or []):
                sel.value = preset["persona_id"]

    def _on_click(self, ev) -> None:
        if closest(ev, "[data-go]"):
            spawn(self._go(), "start a one-off scene")

    async def _go(self) -> None:
        panel = self.modal.panel
        r = await Library().start_chat(self.profile["card"]["id"], self.greeting,
                                       str(panel.querySelector("#sc-persona").value),
                                       str(panel.querySelector("#sc-preset").value))
        if isinstance(r, dict) and r.get("no_persona"):
            self.modal.close()               # failed() opens Personas
        if failed(r, "start the scene"):
            return
        self.modal.close()
        await self.app.refresh()
        self.app.go(f"chat/{r['session_id']}")
