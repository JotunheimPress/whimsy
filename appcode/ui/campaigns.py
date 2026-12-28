"""Campaigns — every campaign with its playthroughs, and the wizard that starts one (RPG_PLAN.md phase 6).

On screen a scenario is a "campaign" and a campaign is a "playthrough" (WORLD_ERAS_PLAN.md D-1); the code keeps
narrative_engine's names (D-2). A playthrough is a world, an optional scenario in it, and a persona. The wizard asks in that
order; scenarios are filtered to the world picked. Two-tap × deletes, as on Chats.
"""
from __future__ import annotations

import js

from bff.campaigns import Campaigns
from ui.common import Listeners, Modal, ago, attr, closest, esc, failed, spawn, toast


class CampaignsView:
    def __init__(self, app, arg: str = "") -> None:
        self.app = app
        self.arg = arg                    # "start/<scenario_id>/<persona_id>": open the wizard filled in (S-4)
        self.root = None
        self.data: dict = {}
        self.sure = ""
        self.listeners = Listeners()
        self.wizard = None

    def mount(self, root) -> None:
        self.root = root
        root.innerHTML = ('<div class="pt-page"><div class="pt-kicker">role-playing campaigns</div>'
                          '<h1 class="pt-h1">Your <em>campaigns</em></h1>'
                          '<p class="pt-lead" id="cp-lead">Loading…</p>'
                          '<div class="pt-form-actions pt-left pt-wrap">'
                          '<button class="pt-btn primary" data-new="1"><i class="mdi mdi-play"></i>Start a playthrough</button>'
                          '<a class="pt-btn" href="#/presets/new"><i class="mdi mdi-plus"></i>New campaign</a>'
                          '<button class="pt-btn" data-ai-new="1" title="The AI asks how your story begins, one question '
                          'at a time, and can read your notes"><i class="mdi mdi-creation"></i>New campaign with AI</button>'
                          '<label class="pt-btn" id="cp-adv"><i class="mdi mdi-package-variant"></i>Import an adventure pack…'
                          '<input type="file" id="cp-adv-file" accept=".zip,application/zip" hidden></label>'
                          '<label class="pt-btn" id="cp-seed" title="A world, its cast and campaigns in the seed pack '
                          'layout, as a .zip"><i class="mdi mdi-folder-zip-outline"></i>Import a seed pack…'
                          '<input type="file" id="cp-seed-file" accept=".zip,application/zip" hidden></label>'
                          '<label class="pt-btn" id="cp-cast" title="A playthrough exported from Whimsy (its cast, facts '
                          'and story) as a new playthrough"><i class="mdi mdi-file-import-outline"></i>Import a playthrough file…'
                          '<input type="file" id="cp-cast-file" accept=".json,application/json" hidden></label>'
                          '<a class="pt-btn ghost" href="#/worlds"><i class="mdi mdi-earth"></i>Worlds</a>'
                          '<span class="pt-dim" id="cp-adv-status"></span></div>'
                          '<div class="pt-chatlist" id="cp-list"></div></div>')
        self.listeners.on(root, "click", self._on_click)
        self.listeners.on(root, "change", self._on_change)
        spawn(self.load(), "campaigns")

    def unmount(self) -> None:
        self.listeners.clear()
        if self.wizard is not None:
            self.wizard.modal.close()
        self.root = None

    def on_query(self, _q: str) -> None:
        self.render()

    def _on_change(self, ev) -> None:
        which = str(getattr(ev.target, "id", ""))
        if which == "cp-adv-file":
            from ui.adventure import import_adventure
            spawn(import_adventure(self, ev.target), "import an adventure pack")
        elif which == "cp-seed-file":
            from ui.adventure import import_seed_pack
            spawn(import_seed_pack(self, ev.target), "import a seed pack")
        elif which == "cp-cast-file" and ev.target.files.length:
            import js
            from pyodide.ffi import create_once_callable

            inp, reader = ev.target, js.FileReader.new()

            def loaded(*_):
                spawn(self._import_campaign(str(reader.result)), "import a playthrough file")
            reader.addEventListener("load", create_once_callable(loaded))
            reader.readAsText(inp.files.item(0))
            inp.value = ""

    async def _import_campaign(self, text: str) -> None:
        r = await Campaigns().import_campaign(text)
        if failed(r, "import that file"):
            return
        toast("Playthrough imported.", "success")
        for w in (r.get("warnings") or [])[:4]:
            toast(w, "info", 6000)
        await self.app.refresh()
        if self.root is not None and r.get("id"):
            self.app.go(f'campaign/{r["id"]}')

    async def load(self) -> None:
        r = await Campaigns().overview()
        if self.root is None or failed(r, "list your playthroughs"):
            return
        self.data = r
        self.render()
        from ui.campaign_row import start_choice
        start, self.arg = start_choice(self.arg, r), ""
        if start is not None and self.wizard is None:
            self.wizard = Wizard(self, *start)

    def render(self) -> None:
        if self.root is None:
            return
        camps = self.data.get("campaigns") or []
        q = (self.app.query or "").strip().lower()
        from ui.campaign_row import groups
        lead = self.root.querySelector("#cp-lead")
        if not self.data.get("worlds"):
            lead.innerHTML = ('A campaign is played in a world. <a href="#/worlds">Make a world</a> first, '
                              'or import an adventure pack or a seed pack.')
        else:
            n, m = len(self.data.get("scenarios") or []), len(camps)
            lead.textContent = (f"{n} campaign{'s' if n != 1 else ''}, {m} playthrough{'s' if m != 1 else ''}. "
                                "A campaign is a story; a playthrough is one time you play it.")
        self.root.querySelector("#cp-list").innerHTML = "".join(self._group(g) for g in groups(self.data, q)) or (
            '<div class="pt-empty"><div class="pt-empty-ico"><i class="mdi mdi-sword-cross"></i></div>'
            + ("Nothing matches." if q else "No campaigns yet.") + '</div>')

    def _group(self, g: dict) -> str:
        """A campaign and its playthroughs."""
        from ui.campaign_row import subtitle
        start = (f'<button class="pt-btn small" data-play="{esc(g["id"])}"><i class="mdi mdi-play"></i>'
                 'Start a playthrough</button>' if g["id"] else "")
        name = f'<a href="#/presets/{esc(g["id"])}" title="Edit this campaign">{esc(g["name"])}</a>' if g["id"] else esc(g["name"])
        rows = []
        for c in g["plays"]:
            sure = self.sure == c["id"]
            badge = '<span class="pt-tag">branch</span>' if c.get("branched") else ""
            rows.append(
                f'<a class="pt-crow" href="#/campaign/{esc(c["id"])}">'
                '<span class="pt-ava pt-ava-ico" style="width:44px;height:44px"><i class="mdi mdi-sword-cross"></i></span>'
                f'<span class="pt-crow-txt"><span class="pt-crow-name">{esc(c["name"])} {badge}</span>'
                f'<span class="pt-crow-sub">{esc(subtitle({**c, "scenario": "", "world": "" if g["id"] else c.get("world")}))}</span></span>'
                f'<span class="pt-crow-meta">{esc(ago(c.get("updated_at", "")))}<br>{c["turns"]} turn{"s" if c["turns"] != 1 else ""}</span>'
                f'<button class="pt-citem-x{" sure" if sure else ""}" data-del="{esc(c["id"])}" '
                f'title="Delete this playthrough">{"Sure?" if sure else "×"}</button></a>')
        return (f'<section class="pt-camp-group"><div class="pt-section-h"><h2>{name}</h2>'
                f'<span>{esc(g["world"])}</span>{start}</div>'
                + ("".join(rows) or '<div class="pt-empty-side">Not played yet.</div>') + '</section>')

    def _on_click(self, ev) -> None:
        if closest(ev, "[data-ai-new]"):
            ev.preventDefault()
            worlds = self.data.get("worlds") or []
            if not worlds:
                toast("Make a world first: New world with AI is on the Worlds page.", "info")
                self.app.go("worlds")
                return
            if len(worlds) == 1:
                from ui.creator import start_ai
                spawn(start_ai(self.app, "campaign", worlds[0]["id"]), "new campaign with AI")
                return
            WorldPick(self)
            return
        if closest(ev, "[data-new]"):
            ev.preventDefault()
            if not self.data.get("worlds"):
                toast("Make a world first.", "info")
                self.app.go("worlds")
                return
            self.wizard = Wizard(self)                     # no persona yet: the wizard makes one (D-38)
            return
        play = closest(ev, "[data-play]")
        if play:
            ev.preventDefault()
            sid = attr(play, "data-play")
            world = next((s["world_id"] for s in self.data.get("scenarios") or [] if s["id"] == sid), "")
            self.wizard = Wizard(self, world, sid)
            return
        d = closest(ev, "[data-del]")
        if not d:
            return
        ev.preventDefault()
        ev.stopPropagation()
        cid = attr(d, "data-del")
        if self.sure != cid:
            self.sure = cid
            self.render()
            return
        self.sure = ""
        spawn(self._delete(cid), "delete playthrough")

    async def _delete(self, cid: str) -> None:
        r = await Campaigns().delete(cid)
        if failed(r, "delete the playthrough"):
            return
        toast("Playthrough deleted.", "success")
        await self.load()
        spawn(self.app.refresh(), "shell")                 # the rail's campaigns


NEW = "new"                                            # the "You play" choice that makes a persona here


class Wizard:
    """World → scenario → persona → name. "You play" can be a new persona, made with the campaign, so a player
    with none (the first time, or just after importing an adventure pack) is never sent away (D-38)."""

    def __init__(self, view: CampaignsView, world_id: str = "", scenario_id: str = "", persona_id: str = "") -> None:
        self.view = view
        d = view.data
        worlds = "".join(f'<option value="{esc(w["id"])}">{esc(w["name"])} '
                         f'({w["cast"]} characters, {w["lore"]} notes)</option>' for w in d["worlds"])
        default = next((p["id"] for p in d["personas"] if p.get("default")),
                       d["personas"][0]["id"] if d["personas"] else NEW)
        personas = "".join(f'<option value="{esc(p["id"])}"{" selected" if p["id"] == default else ""}>'
                           f'{esc(p["name"])}</option>' for p in d["personas"])
        personas += f'<option value="{NEW}"{" selected" if default == NEW else ""}>New persona…</option>'
        self.modal = Modal(
            '<div class="pt-form pt-pad"><h2>Start a playthrough</h2>'
            f'<label>World<select id="cw-world">{worlds}</select></label>'
            '<label>Campaign<select id="cw-scen"></select></label>'
            '<p class="pt-dim" id="cw-scen-desc"></p>'
            f'<label>You play<select id="cw-persona">{personas}</select></label>'
            '<div id="cw-new" class="pt-form" hidden>'
            '<p class="pt-dim" id="cw-new-note">Who you are in this story. You can add more on Personas later.</p>'
            '<label>Name<input type="text" id="cw-new-name" maxlength="120" placeholder="Your character\'s name"></label>'
            '<label>Pronouns<input type="text" id="cw-new-pronouns" maxlength="60" placeholder="she/her, he/him, they/them…"></label>'
            '<label>Who they are<textarea id="cw-new-desc" rows="3" maxlength="4000" '
            'placeholder="A line or two: who they are and why they\'re here."></textarea></label></div>'
            '<label>Name this playthrough<input type="text" id="cw-name" maxlength="120" placeholder="Leave empty for “World: Campaign”"></label>'
            + ('' if not d.get("storyteller") else
            '<label>What does your character want? (optional)<input type="text" id="cw-want" maxlength="300" '
            'placeholder="To find my brother, to be left alone…"></label>'
            '<label class="pt-check plain"><input type="checkbox" id="cw-story" checked>Let a storyteller shape this playthrough</label>'
            '<p class="pt-dim">It gives the story a direction around your character, and never says where it is going.</p>')
            +
            '<div class="pt-form-actions"><button class="pt-btn ghost" data-close="1">Cancel</button>'
            '<button class="pt-btn primary" data-start="1"><i class="mdi mdi-play"></i>Start</button></div></div>')
        p = self.modal.panel
        self.modal.listeners.on(p, "click", self._on_click)
        self.modal.listeners.on(p.querySelector("#cw-world"), "change", lambda _e: self._scenarios())
        self.modal.listeners.on(p.querySelector("#cw-scen"), "change", lambda _e: self._describe())
        self.modal.listeners.on(p.querySelector("#cw-persona"), "change", lambda _e: self._persona())
        if world_id:                                       # a world just imported (ui/adventure.py)
            p.querySelector("#cw-world").value = world_id
        self._scenarios()
        if scenario_id:
            p.querySelector("#cw-scen").value = scenario_id
            self._describe()
        if persona_id:                                     # the Scenario tab's "Start another campaign" (S-4)
            p.querySelector("#cw-persona").value = persona_id
        self._persona()

    def _scenarios(self) -> None:
        p = self.modal.panel
        world = str(p.querySelector("#cw-world").value)
        items = [s for s in self.view.data["scenarios"] if s["world_id"] == world]
        p.querySelector("#cw-scen").innerHTML = '<option value="">No campaign: start in the world</option>' + "".join(
            f'<option value="{esc(s["id"])}">{esc(s["name"])}</option>' for s in items)
        if items:
            p.querySelector("#cw-scen").value = items[0]["id"]
        self._describe()

    def _describe(self) -> None:
        p = self.modal.panel
        sid = str(p.querySelector("#cw-scen").value)
        s = next((x for x in self.view.data["scenarios"] if x["id"] == sid), None)
        p.querySelector("#cw-scen-desc").textContent = (s or {}).get("description") or ""
        sel = p.querySelector("#cw-persona")
        if s and s.get("persona_id") and any(o["id"] == s["persona_id"] for o in self.view.data["personas"]):
            sel.value = s["persona_id"]                    # not one that was deleted: that would empty the choice
        self._persona()

    def _persona(self) -> None:
        p = self.modal.panel
        new = str(p.querySelector("#cw-persona").value) == NEW
        p.querySelector("#cw-new").hidden = not new
        if new and not self.view.data["personas"]:
            p.querySelector("#cw-new-note").textContent = ("You have no persona yet: who you are in this story. "
                                                          "You can add more on Personas later.")

    def _on_click(self, ev) -> None:
        if closest(ev, "[data-start]") and not getattr(self, "busy", False):
            spawn(self._start(), "start playthrough")

    async def _start(self) -> None:
        self.busy = True                                   # a second click would make a second persona
        btn = self.modal.panel.querySelector("[data-start]")
        btn.disabled = True
        try:
            await self._start_once()
        finally:
            self.busy = False
            btn.disabled = False

    def _keep(self, made: dict) -> None:
        """A persona made by a start that then failed: listed and chosen, so the next Start doesn't make another."""
        p = self.modal.panel
        self.view.data["personas"].append({"id": made["id"], "name": made["name"], "default": False})
        sel = p.querySelector("#cw-persona")
        opt = js.document.createElement("option")
        opt.value, opt.textContent = made["id"], made["name"]
        sel.insertBefore(opt, sel.querySelector(f'option[value="{NEW}"]'))
        sel.value = made["id"]
        self._persona()

    async def _start_once(self) -> None:
        p = self.modal.panel
        persona = str(p.querySelector("#cw-persona").value)
        new = None
        if persona == NEW:
            persona, new = "", {"name": str(p.querySelector("#cw-new-name").value).strip(),
                                "pronouns": str(p.querySelector("#cw-new-pronouns").value).strip(),
                                "description": str(p.querySelector("#cw-new-desc").value).strip()}
        told = p.querySelector("#cw-story")                    # only there when narrative_engine has a storyteller
        r = await Campaigns().create(str(p.querySelector("#cw-world").value), persona,
                                     str(p.querySelector("#cw-scen").value), str(p.querySelector("#cw-name").value).strip(),
                                     new, bool(told and told.checked),
                                     str(p.querySelector("#cw-want").value).strip() if told else "")
        if r.get("field") == "name":
            p.querySelector("#cw-new-name").focus()
        if r.get("persona"):
            self._keep(r["persona"])
        if failed(r, "start the playthrough"):
            return
        if r.get("story_off"):
            toast("Started without the storyteller. You can turn it on in the playthrough's Story tab.", "info", 6000)
        self.modal.close()
        self.view.wizard = None
        spawn(self.view.app.refresh(), "shell")            # the rail's campaigns
        self.view.app.go(f"campaign/{r['id']}")


class WorldPick:
    """Which world a campaign made with AI happens in (#65)."""

    def __init__(self, view: CampaignsView) -> None:
        self.view = view
        opts = "".join(f'<option value="{esc(w["id"])}">{esc(w["name"])}</option>' for w in view.data.get("worlds") or [])
        self.modal = Modal('<div class="pt-form pt-pad"><h2>New campaign with AI</h2>'
                           '<p class="pt-dim">The AI knows the world\'s cast and lore, and asks how your story '
                           'begins in it.</p>'
                           f'<label>The world<select id="wp-world">{opts}</select></label>'
                           '<div class="pt-form-actions"><button class="pt-btn ghost" data-close="1">Cancel</button>'
                           '<button class="pt-btn primary" data-go="1"><i class="mdi mdi-creation"></i>Start</button></div></div>')
        self.modal.listeners.on(self.modal.panel, "click", self._on_click)

    def _on_click(self, ev) -> None:
        if closest(ev, "[data-go]"):
            from ui.creator import start_ai
            world_id = str(self.modal.panel.querySelector("#wp-world").value)
            self.modal.close()
            spawn(start_ai(self.view.app, "campaign", world_id), "new campaign with AI")

