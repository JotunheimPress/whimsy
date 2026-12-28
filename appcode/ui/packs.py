"""Adventure packs (ADVENTURE_PACKS_PLAN.md): the packs you made and the ones you imported, on one page.

* **Made by you**: scenarios made into packs (in Presets → Create adventure pack). Export downloads one as its pack
  says; Edit opens the pack dialog; Unmark makes it a plain scenario again.
* **Imported**: each import of a pack. Play starts a campaign as the pack's persona, or opens the wizard on its
  world and scenario (D-5). Delete shows what goes and what is kept (narrative_engine's dry run), asks once, then
  deletes (D-6).

Importing is here too, as on Campaigns.
"""
from __future__ import annotations

from wapyt import message

from bff.packs import Packs
from ui.common import Listeners, ago, attr, closest, esc, failed, spawn, toast
from ui.pack_text import delete_text, imported_again

class PacksView:
    def __init__(self, app, arg: str = "") -> None:
        self.app = app
        self.root = None
        self.packs: dict = {}
        self.data: dict = {}            # what the new-campaign wizard picks from (Campaigns.overview)
        self.listeners = Listeners()
        self.wizard = None
        self.busy = False

    def mount(self, root) -> None:
        self.root = root
        root.innerHTML = ('<div class="pt-page"><div class="pt-kicker">share and play</div>'
                          '<h1 class="pt-h1">Import and <em>share</em></h1>'
                          '<p class="pt-lead">An adventure pack is a campaign and its world in one file, ready for anyone to import and play from the '
                          'start.</p>'
                          '<div class="pt-form-actions pt-left">'
                          '<label class="pt-btn primary" id="cp-adv"><i class="mdi mdi-package-variant"></i>'
                          'Import an adventure pack…'
                          '<input type="file" id="cp-adv-file" accept=".zip,application/zip" hidden></label>'
                          '<span class="pt-dim" id="cp-adv-status"></span></div>'
                          '<p class="pt-dim">Another kind of file? A world or an era: <a href="#/worlds">Worlds</a>. '
                          'A seed pack or a saved story: <a href="#/campaigns">Campaigns</a>. '
                          'A character card: <a href="#/create">New cast member</a>. '
                          'A persona: <a href="#/personas">Personas</a>.</p>'
                          '<div id="pk-body"><div class="pt-chat-loading"><span class="pt-spin"></span></div></div></div>')
        self.listeners.on(root, "click", self._on_click)
        self.listeners.on(root, "change", self._on_change)
        spawn(self.load(), "adventure packs")

    def unmount(self) -> None:
        self.listeners.clear()
        if self.wizard is not None:
            self.wizard.modal.close()
        self.root = None

    async def load(self) -> None:
        r = await Packs().list()
        if self.root is None:
            return
        if not r.get("ok"):
            body = self.root.querySelector("#pk-body")
            if r.get("signed_out"):
                failed(r, "list your adventure packs")
            elif body:
                body.innerHTML = f'<div class="pt-empty">{esc(r.get("error") or "Could not list your packs.")}</div>'
            return
        self.packs = r
        self.render()

    async def wizard_data(self) -> bool:
        """What the wizard picks from, loaded when Play needs it (ui/adventure.play_pack)."""
        from bff.campaigns import Campaigns
        r = await Campaigns().overview()
        if self.root is None or failed(r, "open the new story"):
            return False
        self.data = r
        return True

    def render(self) -> None:
        body = self.root.querySelector("#pk-body") if self.root is not None else None
        if body is None:
            return
        made = []
        for m in self.packs.get("made") or []:
            pk = m["pack"]
            who = ("its persona was deleted" if m.get("persona_gone") else
                   f'with {m["persona_name"]}' if pk.get("persona") else "no persona")
            made.append(
                f'<div class="pt-crow" data-scenario="{esc(m["scenario_id"])}">'
                '<span class="pt-preset-ico"><i class="mdi mdi-package-variant-closed"></i></span>'
                f'<span class="pt-crow-txt"><span class="pt-crow-name">{esc(pk["name"])}</span>'
                f'<span class="pt-crow-sub">{esc(m["world"])} · {esc(who)}'
                + (f' · {esc(pk["about"])}' if pk.get("about") else "") + '</span></span>'
                '<span class="pt-row-btns">'
                '<button class="pt-btn small" data-export="1"><i class="mdi mdi-download"></i>Export</button>'
                '<button class="pt-btn small ghost" data-edit="1">Edit</button>'
                '<button class="pt-btn small ghost" data-unmark="1">Unmark</button></span></div>')
        rows = self.packs.get("imported") or []
        again_ids = imported_again(rows)
        imported = []
        for row in rows:
            again = row["import_id"] in again_ids
            imported.append((
                f'<div class="pt-crow" data-import="{esc(row["import_id"])}">'
                '<span class="pt-preset-ico"><i class="mdi mdi-package-variant"></i></span>'
                f'<span class="pt-crow-txt"><span class="pt-crow-name">{esc(row["name"])}'
                + (' <span class="pt-tag">imported again</span>' if again else "") + '</span>'
                f'<span class="pt-crow-sub">{esc(row["world"])} · imported {esc(ago(row["imported_at"]))}'
                + (f' · {esc(row["about"])}' if row.get("about") else "") + '</span></span>'
                '<span class="pt-row-btns">'
                '<button class="pt-btn small primary" data-play="1"><i class="mdi mdi-play"></i>Play</button>'
                '<button class="pt-btn small ghost danger" data-delete="1">Delete</button></span></div>'))
        body.innerHTML = (
            '<h3 class="pt-sub">Made by you</h3>'
            + (f'<div class="pt-chatlist">{"".join(made)}</div>' if made else
               '<div class="pt-empty">You haven\'t made a pack yet. Open a campaign on the Campaigns page and choose Create '
               'adventure pack.</div>')
            + '<h3 class="pt-sub">Imported</h3>'
            + (f'<div class="pt-chatlist">{"".join(imported)}</div>' if imported else
               '<div class="pt-empty">Nothing imported yet.</div>'))

    def _on_change(self, ev) -> None:
        if str(getattr(ev.target, "id", "")) == "cp-adv-file":
            from ui.adventure import import_adventure
            spawn(import_adventure(self, ev.target), "import an adventure pack")

    def _on_click(self, ev) -> None:
        if self.busy:
            return
        row = closest(ev, "[data-scenario]")
        if row:
            sid = attr(row, "data-scenario")
            if closest(ev, "[data-export]"):
                spawn(self._run(self._export(sid)), "export the adventure pack")
            elif closest(ev, "[data-edit]"):
                from ui.adventure import open_pack_dialog
                spawn(self._run(open_pack_dialog(sid, self.load)), "adventure pack")
            elif closest(ev, "[data-unmark]"):
                spawn(self._run(self._unmark(sid)), "unmark the adventure pack")
            return
        row = closest(ev, "[data-import]")
        if row:
            iid = attr(row, "data-import")
            if closest(ev, "[data-play]"):
                spawn(self._run(self._play(iid)), "play the adventure pack")
            elif closest(ev, "[data-delete]"):
                spawn(self._run(self._delete(iid)), "delete the adventure pack")

    async def _run(self, step) -> None:
        self.busy = True                # one request at a time: a double click starts or deletes once
        try:
            await step
        finally:
            self.busy = False

    def _made(self, sid: str) -> dict:
        return next((m for m in self.packs.get("made") or [] if m["scenario_id"] == sid), {})

    def _imported(self, iid: str) -> dict:
        return next((r for r in self.packs.get("imported") or [] if r["import_id"] == iid), {})

    async def _export(self, sid: str) -> None:
        from ui.adventure import BASE, _download
        error = await _download(f"{BASE}/export", {"scenario_id": sid})
        if error:
            toast(f"Could not make the pack: {error}", "error", 8000)
        else:
            toast("Adventure pack saved to your downloads.", "success")

    async def _unmark(self, sid: str) -> None:
        name = (self._made(sid).get("pack") or {}).get("name") or "This pack"
        if not await message.confirm(f"{name} stops being an adventure pack. The campaign stays as it is, and packs "
                                     "already shared keep working.", title="Unmark the pack", ok_text="Unmark"):
            return
        if failed(await Packs().unmark(sid), "unmark the adventure pack"):
            return
        toast(f"{name} is no longer an adventure pack.", "success")
        await self.load()

    async def _play(self, iid: str) -> None:
        from ui.adventure import play_pack
        row = self._imported(iid)
        if row:
            await play_pack(self, row["world_id"], row.get("scenario_id") or "", row.get("player_id") or "", row["name"])

    async def _delete(self, iid: str) -> None:
        name = self._imported(iid).get("name") or "this pack"
        d = await Packs().check_delete(iid)
        if failed(d, "check what deleting the pack removes"):
            return
        if not await message.confirm(delete_text(d), title=f"Delete {name}", ok_text="Delete", danger=True):
            return
        r = await Packs().delete(iid)
        if failed(r, "delete the adventure pack"):
            return
        if r["done"]:
            toast(f"{name} deleted.", "success")
        else:
            what = ", ".join(f'{f["kind"]} ({f["error"]})' for f in r["failed"][:3])
            toast(f"Some of it couldn't be deleted: {what}. Delete again to finish.", "error", 12000)
        spawn(self.app.refresh(), "shell")              # the rail's campaigns
        await self.load()
