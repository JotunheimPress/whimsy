"""The Hub (jp-parent docs/spec-content-hub.md S-7): Worlds, eras, characters and portrait styles others shared, to add to
your own project, at #/hub or #/hub/<era|character|style>.

* **Worlds**: an era opens to three questions: which World, which characters, then what will be added
  (narrative_engine's dry run). Afterwards it can be played, as an adventure pack is.
* **Characters**: one at a time; where an era of yours keeps secrets for them, adding them to it is offered.
* **Portrait styles**: npc_maker's. A style is never made the default, and an era only names the ones it suggests (D-2).

Every text of an item is someone else's: always escaped, never markup.
"""
from __future__ import annotations

from bff.hub import HubPage
from ui.common import Listeners, Modal, attr, closest, esc, failed, spawn, toast
from ui.hub_text import KIND, byline, holds, listed, many, plan, update_note, waits, without_world

TABS = (("era", "Worlds"), ("character", "Characters"), ("style", "Portrait styles"))
TAKEN = (("keep", "Keep mine"), ("beside", "Add beside mine"), ("replace", "Replace mine"))


def ref(i: dict) -> dict:
    return {"id": i["id"], "version": i["version"], "source": i["source"]}


def taken_select(key: str, chosen: str) -> str:
    opts = "".join(f'<option value="{v}"{" selected" if v == chosen else ""}>{label}</option>' for v, label in TAKEN)
    return f'<select data-taken="{esc(key)}" aria-label="What to do with yours">{opts}</select>'


class HubView:
    def __init__(self, app, arg: str = "") -> None:
        self.app = app
        self.root = None
        self.tab = arg if arg in dict(TABS) else "era"
        self.hub: dict | None = None
        self.data: dict = {}               # what the new-playthrough wizard picks from (Campaigns.overview)
        self.wizard = None
        self.modal: Modal | None = None
        self.busy = False
        self.listeners = Listeners()

    def mount(self, root) -> None:
        self.root = root
        root.innerHTML = '<div class="pt-chat-loading"><span class="pt-spin"></span></div>'
        self.listeners.on(root, "click", self._on_click)
        spawn(self.load(), "hub")

    def unmount(self) -> None:
        self.listeners.clear()
        for m in (self.modal, self.wizard and self.wizard.modal):
            if m is not None:
                m.close()
        self.root = None

    def on_query(self, _q: str) -> None:
        if self.hub is not None:
            self.render()

    async def load(self) -> None:
        r = await HubPage().list()
        if self.root is None:
            return
        if not r.get("ok"):
            if r.get("signed_out"):
                failed(r, "open the hub")
            elif self.hub is None:
                self.root.innerHTML = (f'<div class="pt-page"><h1 class="pt-h1">Hub</h1><div class="pt-empty">'
                                       f'{esc(r.get("error") or "The hub could not be opened.")}<br><br>'
                                       '<button class="pt-btn" data-act="reload">Try again</button></div></div>')
            else:
                failed(r, "look in the hub again")
            return
        self.hub = r
        self.render()

    async def wizard_data(self) -> bool:
        from bff.campaigns import Campaigns
        r = await Campaigns().overview()
        if self.root is None or failed(r, "open the new playthrough"):
            return False
        self.data = r
        return True

    # --- render ----------------------------------------------------------------------
    def _count(self, tab: str) -> int:
        return sum(i["kind"] == tab or tab == "era" and i["kind"] == "setting" for i in self.hub["items"])

    def render(self) -> None:
        h = self.hub
        tabs = "".join(f'<button class="pt-btn{" primary" if k == self.tab else " ghost"}" data-tab="{k}" '
                       f'aria-pressed="{"true" if k == self.tab else "false"}">{label} ({self._count(k)})</button>'
                       for k, label in TABS if k != "style" or h["styles"])
        problems = "".join(f'<p class="pt-hub-problem">{esc(p["source"])}: {esc(p["detail"])}</p>' for p in h["problems"])
        if self.tab == "style" and h["styles_error"]:
            problems += f'<p class="pt-hub-problem">{esc(h["styles_error"])}</p>'
        groups = [(name, items) for name, items in listed(h["items"], self.tab, self.app.query or "") if items]
        body = "".join((f'<h3 class="pt-sub">{esc(name) or "On their own"}</h3>' if self.tab == "era" else "")
                       + f'<div class="pt-chatlist">{"".join(self._item(i) for i in items)}</div>' for name, items in groups)
        if not body:
            body = f'<div class="pt-empty">{"Nothing matches." if self._count(self.tab) else "Nothing here yet."}</div>'
        lead = {"era": "Worlds and their eras. Adding one gives you a copy of your own, with the characters you pick.",
                "character": "People to add to your cast, with or without the era they come from.",
                "style": "Ways to draw portraits. A style you add changes nothing until you choose it in Portrait style."}
        self.root.innerHTML = (
            '<div class="pt-page pt-hub"><div class="pt-kicker">shared</div><h1 class="pt-h1">Hub</h1>'
            f'<p class="pt-lead">{lead[self.tab]}</p><div class="pt-form-actions pt-left">{tabs}</div>'
            f'{problems}{self._updates()}{body}</div>')

    def _updates(self) -> str:
        rows = []
        for u in self.hub["updates"]:
            if self.tab != {"setting": "era"}.get(u["kind"], u["kind"]):
                continue
            act = ("" if u["edited"] and u["kind"] == "setting" else
                   '<button class="pt-btn small" data-act="beside">Add beside mine</button>' if u["edited"] else
                   '<button class="pt-btn small" data-act="update">Update</button>')
            said = " ".join(x for x in (f'You have version {u["have"]}; version {u["newest"]} is out.',
                                        f'New in it: {u["notes"]}' if u.get("notes") else "", update_note(u)) if x)
            rows.append(f'<div class="pt-crow" data-update="{esc(u["id"])}"><span class="pt-crow-txt"><span class="pt-crow-name">'
                        f'{esc(u["name"])}</span><span class="pt-crow-sub">{esc(said)}</span></span>'
                        f'<span class="pt-row-btns">{act}</span></div>')
        return f'<h3 class="pt-sub">Newer versions</h3><div class="pt-chatlist">{"".join(rows)}</div>' if rows else ""

    def _item(self, i: dict) -> str:
        have = i.get("have")
        label = "Add"
        if have:
            newer = have["version"] and have["version"] < i["version"]
            label = "" if i["kind"] == "setting" else "Add the new version" if newer and i["kind"] == "style" else "Add again"
        note = f'<span class="pt-crow-sub">You have it as {esc(have["name"])}.</span>' if have else ""
        about = f'<span class="pt-hub-about">{esc(i["about"])}</span>' if i.get("about") else ""
        tag = f' <span class="pt-tag">{KIND[i["kind"]]}</span>' if self.tab == "era" else ""
        button = (f'<span class="pt-row-btns"><button class="pt-btn small{"" if have else " primary"}" data-act="add">'
                  f'{label}</button></span>' if label else "")
        return (f'<div class="pt-crow" data-item="{esc(i["id"])}" data-kind="{i["kind"]}" data-source="{esc(i["source"])}">'
                f'<span class="pt-crow-txt"><span class="pt-crow-name">{esc(i["name"])}{tag}</span>{about}'
                f'<span class="pt-crow-sub">{esc(byline(i))}</span>{note}</span>{button}</div>')

    # --- events ------------------------------------------------------------------------
    def _on_click(self, ev) -> None:
        tab = closest(ev, "[data-tab]")
        if tab and self.hub is not None:
            self.tab = attr(tab, "data-tab")
            self.render()
            return
        act = closest(ev, "[data-act]")
        if not act or self.busy:
            return
        what = attr(act, "data-act")
        if what == "reload":
            spawn(self.load(), "hub")
        elif what == "add":
            row = closest(ev, "[data-item]")
            i = next((i for i in self.hub["items"] if (i["kind"], i["id"], i["source"]) == (
                attr(row, "data-kind"), attr(row, "data-item"), attr(row, "data-source"))), None)
            if i is not None:
                self._start(i)
        else:
            u = next((u for u in self.hub["updates"] if u["id"] == attr(closest(ev, "[data-update]"), "data-update")), None)
            if u is None:
                return
            if what == "update":
                spawn(self.run(self._update(u)), "update from the hub")
            else:
                i = next((i for i in self.hub["items"] if (i["kind"], i["id"], i["source"]) == (
                    u["kind"], u["hub_id"], u["source"])), None)
                if i is not None:
                    self._start(i, "beside")

    def _start(self, i: dict, taken: str = "") -> None:
        if i["kind"] == "era":
            spawn(self.run(EraDialog(self, i).open()), "open the era")
        elif i["kind"] == "character":
            spawn(self.run(CharacterDialog(self, i, taken).open()), "open the character")
        elif i["kind"] == "setting":
            spawn(self.run(self._add_world(i)), "add the World")
        else:
            spawn(self.run(self._add_style(i)), "add the portrait style")

    async def run(self, step) -> None:
        self.busy = True                   # one request at a time: a double click adds once
        try:
            await step
        finally:
            self.busy = False

    async def done(self) -> None:
        """After anything was added: the rail's names, and what the page says you have."""
        spawn(self.app.refresh(), "shell")
        if self.root is not None:
            await self.load()

    async def _add_world(self, i: dict) -> None:
        r = await HubPage().add(None, {"use": "suggested", **ref(i)}, [], False)
        if not failed(r, "add the World"):
            toast(f'{r["setting"]["name"]} added. Its eras can be added too.', "success")
            await self.done()

    async def _add_style(self, i: dict) -> None:
        have = i.get("have")
        r = await HubPage().add_style(ref(i), bool(have and have["version"] >= i["version"]))
        if failed(r, "add the portrait style"):
            return
        toast(f'{r["added"]["added_as"]} added. Choose it in Portrait style to use it.', "success", 6000)
        for note in r["notes"]:
            toast(note[:1].upper() + note[1:] + ".", "warning", 9000)
        await self.done()

    async def _update(self, u: dict) -> None:
        r = await HubPage().update(u["kind"], u["id"])
        if not failed(r, f'update {u["name"]}'):
            toast(f'{r["name"]} is version {r["version"]} now.', "success")
            await self.done()

    def dialog(self, html: str, on_click, on_change=None) -> Modal:
        if self.modal is not None:
            self.modal.close()
        self.modal = Modal(f'<div class="pt-form pt-pad pt-hub-dialog">{html}</div>', on_close=self._closed)
        self.modal.listeners.on(self.modal.panel, "click", on_click)
        if on_change:
            self.modal.listeners.on(self.modal.panel, "change", on_change)
        return self.modal

    def _closed(self) -> None:
        self.modal = None


class EraDialog:
    """Which World, which characters, then what will be added."""

    def __init__(self, view: HubView, item: dict) -> None:
        self.view, self.item = view, item
        self.d: dict = {}
        self.step = "world"
        self.world = "none"                # "suggested", "none", or the id of one of your own Worlds
        self.picked: dict = {}             # hub id -> ticked
        self.taken: dict = {}              # hub id -> keep | beside | replace
        self.modal: Modal | None = None
        self.added: dict = {}

    async def open(self) -> None:
        r = await HubPage().era(ref(self.item))
        if self.view.root is None or failed(r, f'open {self.item["name"]}'):
            return
        self.d = r
        s = r["suggested"]
        self.world = "suggested" if s and (s["in_hub"] or s["have"]) else "none"
        self.picked = {p["id"]: p["in_hub"] for p in r["people"]}
        self.taken = {p["id"]: "keep" for p in r["people"]}
        self.modal = self.view.dialog(self._world(), self._on_click, self._on_change)

    def _show(self, step: str, html: str) -> None:
        self.step = step
        if self.modal is not None and self.modal.open:
            self.modal.set_html(f'<div class="pt-form pt-pad pt-hub-dialog">{html}</div>')

    def _head(self, n: int, title: str) -> str:
        return f'<p class="pt-kicker">{esc(self.d["era"]["name"])} · {n} of 3</p><h2>{title}</h2>'

    @staticmethod
    def _foot(back: str, go: str, label: str) -> str:
        left = (f'<button class="pt-btn ghost" data-step="{back}">Back</button>' if back else
                '<button class="pt-btn ghost" data-close="1">Cancel</button>')
        return f'<div class="pt-form-actions">{left}<button class="pt-btn primary" data-step="{go}">{label}</button></div>'

    # 1
    def _world(self) -> str:
        e, s = self.d["era"], self.d["suggested"]
        rows = []

        def choice(value: str, title: str, note: str) -> str:
            return (f'<label class="pt-check plain pt-hub-pick"><input type="radio" name="hub-world" value="{esc(value)}"'
                    f'{" checked" if value == self.world else ""}><span><b>{esc(title)}</b>'
                    + (f'<small>{esc(note)}</small>' if note else "") + '</span></label>')
        if s and (s["in_hub"] or s["have"]):
            rows.append(choice("suggested", s["name"], f'You have it already, as {s["have"]["name"]}.' if s["have"] else
                               "It was written for this one." + (f' It adds {holds(s["counts"])}.' if holds(s["counts"]) else "")))
        rows += [choice(w["id"], w["name"], "Yours") for w in self.d["mine"] if not (s and s["have"] and s["have"]["id"] == w["id"])]
        rows.append(choice("none", "No World", without_world(s) if s else "The era stands alone, as its author wrote it."))
        gone = ("" if not s or s["in_hub"] or s["have"] else
                f'<p class="pt-hub-problem">It was written for {esc(s["name"])}, which isn\'t in the hub.</p>')
        inside = holds(e["counts"] or {})
        styles = "".join(f'<li><a href="#/hub/style" data-close="1">{esc(x["name"] or x["id"])}</a>'
                         + (f' {esc(x["why"])}' if x.get("why") else "") + '</li>' for x in self.d["styles"])
        return (self._head(1, "Which World is it in?")
                + (f'<p>{esc(e["about"])}</p>' if e.get("about") else "")
                + (f'<p class="pt-dim">This era holds {esc(inside)}.</p>' if inside else "")
                + '<p class="pt-dim">A World holds what is true in every era.</p>' + gone + "".join(rows)
                + (f'<p class="pt-dim">Portrait styles suggested with it, to add on their own:</p><ul class="pt-hub-styles">{styles}</ul>'
                   if styles and self.view.hub["styles"] else "")
                + '<div id="hub-rules"><button class="pt-btn small ghost" data-step="rules">Read what it tells the '
                'narrator (may give things away)</button></div>'
                + self._foot("", "people", "Next"))

    # 2
    def _people(self) -> str:
        rows = []
        for p in self.d["people"]:
            notes = [p["about"]] if p["about"] else []
            if not p["in_cast"]:
                notes.append("Known in this era, but not in its cast.")
            if p["secrets"]:
                notes.append(f'{many(p["secrets"], "secret")} of this era {"is" if p["secrets"] == 1 else "are"} theirs.')
            if not p["in_hub"]:
                notes.append("Not in the hub, so they can't be added now.")
            here = p["here"]
            rows.append(
                f'<div class="pt-hub-person"><label class="pt-check plain pt-hub-pick"><input type="checkbox" '
                f'data-person="{esc(p["id"])}"{" checked" if self.picked[p["id"]] else ""}{"" if p["in_hub"] else " disabled"}>'
                f'<span><b>{esc(p["name"])}</b><small>{esc(" ".join(notes))}</small></span></label>'
                + (f'<div class="pt-hub-taken"><small>You have {esc(here["name"])} already.</small>'
                   f'{taken_select(p["id"], self.taken[p["id"]])}</div>' if here else "") + '</div>')
        body = ('<div class="pt-form-actions pt-left"><button class="pt-btn small ghost" data-all="1">All</button>'
                '<button class="pt-btn small ghost" data-all="">None</button></div>' + "".join(rows) if rows else
                '<p class="pt-dim">This era comes with no characters. You can add your own to it later.</p>')
        return (self._head(2, "Who comes with it?")
                + ('<p class="pt-dim">Anyone you leave out can be added later, from Characters.</p>' if rows else "") + body
                + self._foot("world", "check", "Next"))

    def _picks(self) -> tuple:
        s = self.d["suggested"]
        setting = ({"use": "none"} if self.world == "none" else
                   {"use": "suggested", "id": s["id"], "version": s["version"], "source": s["source"]}
                   if self.world == "suggested" else {"use": "mine", "world_id": self.world})
        people = [{**ref(p), "name_taken": self.taken[p["id"]] if p["here"] else "keep"} for p in self.d["people"]
                  if self.picked[p["id"]]]
        return ref(self.d["era"]), setting, people

    # 3
    async def _check(self) -> None:
        r = await HubPage().add(*self._picks(), True)
        if failed(r, "check what will be added"):
            return
        lines = "".join(f"<li>{esc(x)}</li>" for x in plan(r))
        wait = waits(r["waiting"])
        self._show("check", self._head(3, "This will be added") + f'<ul>{lines}</ul>'
                   + (f'<p class="pt-dim">{esc(wait)}</p>' if wait else "")
                   + '<p class="pt-dim">Your portrait style stays as it is.</p>' + self._foot("people", "add", "Add it"))

    async def _add(self) -> None:
        r = await HubPage().add(*self._picks(), False)
        if failed(r, "add the era"):
            return
        self.added = r["era"]
        lines = "".join(f"<li>{esc(x)}</li>" for x in plan(r))
        self._show("done", f'<h2>{esc(r["era"]["name"])} is yours</h2><ul>{lines}</ul>'
                   '<div class="pt-form-actions"><button class="pt-btn ghost" data-close="1">Done</button>'
                   '<button class="pt-btn primary" data-step="play"><i class="mdi mdi-play"></i>Play</button></div>')
        await self.view.done()

    async def _rules(self) -> None:
        r = await HubPage().rules("era", ref(self.d["era"]))
        if failed(r, "read it") or self.modal is None or self.step != "world":
            return
        parts = [f"<p>{esc(r[k])}</p>" for k in ("description", "rules", "guidance") if r[k]]
        if r["style"]:
            parts.append(f'<p class="pt-dim">Its writing style, not used until you turn it on in the editor:</p><p>{esc(r["style"])}</p>')
        self.modal.panel.querySelector("#hub-rules").innerHTML = (
            f'<div class="pt-hub-rules">{"".join(parts) or "<p>Nothing special.</p>"}</div>')

    async def _play(self) -> None:
        from ui.adventure import play_pack
        self.modal.close()
        await play_pack(self.view, self.added["world_id"], "", "", self.added["name"])

    def _on_change(self, ev) -> None:
        el = ev.target
        if attr(el, "name") == "hub-world":
            self.world = str(el.value)
        elif attr(el, "data-person"):
            self.picked[attr(el, "data-person")] = bool(el.checked)
        elif attr(el, "data-taken"):
            self.taken[attr(el, "data-taken")] = str(el.value)

    def _on_click(self, ev) -> None:
        if self.view.busy:
            return
        every = closest(ev, "[data-all]")
        if every:
            self.picked = {p["id"]: p["in_hub"] and bool(attr(every, "data-all")) for p in self.d["people"]}
            self._show("people", self._people())
            return
        b = closest(ev, "[data-step]")
        if not b:
            return
        step = attr(b, "data-step")
        if step == "world":
            self._show("world", self._world())
        elif step == "people":
            self._show("people", self._people())
        else:
            act = {"check": self._check, "add": self._add, "rules": self._rules, "play": self._play}[step]
            spawn(self.view.run(act()), "add the era")


class CharacterDialog:
    """One character: what to do with the one you have already (D-12), and which eras to add them to (D-11). With
    nothing to ask, they are added at once."""

    def __init__(self, view: HubView, item: dict, taken: str = "") -> None:
        self.view, self.item, self.taken = view, item, taken or "keep"
        self.modal: Modal | None = None

    async def open(self) -> None:
        # "beside": only to hear who is here already and which eras wait for them.
        r = await HubPage().add(None, None, [{**ref(self.item), "name_taken": "beside"}], True)
        if self.view.root is None or failed(r, f'open {self.item["name"]}'):
            return
        c = r["characters"][0]
        if not c["here"] and not c["wanted_by"]:
            await self._add("keep", [])
            return
        here = c["here"]
        eras = "".join(f'<label class="pt-check plain pt-hub-pick"><input type="checkbox" data-into="{esc(w["world_id"])}" checked>'
                       f'<span><b>Add to {esc(w["name"])}</b><small>{many(w["secrets"], "secret")} there '
                       f'{"is" if w["secrets"] == 1 else "are"} theirs, and connected either way.</small></span></label>'
                       for w in c["wanted_by"])
        self.modal = self.view.dialog(
            f'<h2>{esc(self.item["name"])}</h2>'
            + (f'<div class="pt-hub-taken"><span>You have {esc(here["name"])} already.</span>'
               f'{taken_select("one", self.taken)}</div><p class="pt-dim">Replacing keeps their place in your eras and '
               'playthroughs, and loses what you wrote.</p>' if here else "") + eras
            + '<div class="pt-form-actions"><button class="pt-btn ghost" data-close="1">Cancel</button>'
            '<button class="pt-btn primary" data-go="1">Go on</button></div>', self._on_click)

    def _on_click(self, ev) -> None:
        if not closest(ev, "[data-go]") or self.view.busy:
            return
        p = self.modal.panel
        sel = p.querySelector("[data-taken]")
        into = [attr(b, "data-into") for b in p.querySelectorAll("[data-into]") if b.checked]
        spawn(self.view.run(self._add(str(sel.value) if sel else "keep", into)), "add the character")

    async def _add(self, taken: str, into: list) -> None:
        r = await HubPage().add(None, None, [{**ref(self.item), "name_taken": taken, "into": into}], False)
        if failed(r, "add the character"):
            return
        c = r["characters"][0]
        how = {"added": "added", "kept": "kept as yours", "replaced": "replaced"}[c["how"]]
        toast(f'{c["name"]} {how}' + (f' and in {many(len(into), "era")}.' if into else "."), "success")
        if self.modal is not None:
            self.modal.close()
        await self.view.done()
