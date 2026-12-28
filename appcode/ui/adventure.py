"""Adventure packs, through narrative_engine (WHIMSY_SERVICES_PLAN.md D-11, ADVENTURE_PACKS_PLAN.md): the pack
dialog that makes a scenario with a world into a pack, changes it, exports it or unmarks it; the pack import (on
the Campaigns and Adventure packs screens); and the seed pack import.

A pack holds the scenario's world, the scenario and everyone in them, and the scenario's persona if the pack says
so (their secrets only when ticked). Importing shows what is inside before anything is added, and ends in a
campaign (D-38): started as the pack's persona, or through the wizard, which can make one.
"""
from __future__ import annotations

import json

import js
from wapyt import message

from ui.common import Modal, by_id, closest, csrf_token, esc, failed, post, spawn, toast, upload_parts

BASE = "/pmedia/adventure"


def _n(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


class PackDialog:
    """A scenario made into an adventure pack, or about to be (ADVENTURE_PACKS_PLAN.md D-2, D-3): its name, a line
    or two about it, and whether its persona and their secrets go with it. Once it is a pack, Export downloads it
    as saved and Unmark makes it a plain scenario again. `on_change` runs after a save or an unmark."""

    def __init__(self, offer: dict, on_change=None) -> None:
        self.offer, self.on_change, self.busy = offer, on_change, False
        sc, p, pack = offer["scenario"], offer.get("persona"), offer.get("pack") or {}
        gone = bool(pack.get("persona")) and not p
        self.modal = Modal(
            '<div class="pt-form pt-pad"><h2>Adventure pack</h2>'
            f'<p class="pt-dim">{esc(sc["name"])}, in {esc(offer["world"])}</p>'
            '<p>Share this campaign and its world as a pack anyone can import and play from the start. Each export '
            'is made from the campaign as it is then.</p>'
            f'<label>Name<input type="text" id="pk-name" maxlength="80" value="{esc(pack.get("name") or sc["name"])}"></label>'
            '<label>About it<textarea id="pk-about" rows="2" maxlength="600" '
            f'placeholder="Optional: a line or two about the adventure">{esc(pack.get("about") or "")}</textarea></label>'
            + ('<h3 class="pt-sub">Persona</h3>'
               f'<label class="pt-check plain"><input type="checkbox" id="pk-persona"{" checked" if pack.get("persona", True) else ""}>'
               f'Include the campaign\'s persona, {esc(p["name"])}</label>'
               '<p class="pt-dim" id="pk-persona-note" hidden>Without it, whoever imports the pack names who they '
               'play before their playthrough starts.</p>'
               + (f'<label class="pt-check plain"><input type="checkbox" id="pk-secrets"{" checked" if pack.get("persona_secrets") else ""}>'
                  f'and their {_n(int(p["secrets"]), "secret")}</label>' if p["secrets"] else "") if p else
               ('<p class="pt-dim">Its persona was deleted: save to share it without one, or pick another '
                'persona for the campaign first.</p>' if gone else ""))
            + '<p class="pt-dim">Anyone with the file can read the world\'s secrets. Your account, settings, chats and '
            'playthroughs are never in it.</p>'
            '<div class="pt-form-actions"><span class="pt-dim" id="pk-status"></span>'
            '<button class="pt-btn danger ghost" data-unmark="1" hidden>Unmark</button><span class="pt-flex"></span>'
            '<button class="pt-btn ghost" data-close="1">Cancel</button>'
            '<button class="pt-btn" data-export="1" hidden><i class="mdi mdi-download"></i>Export</button>'
            '<button class="pt-btn primary" data-save="1">Save</button></div></div>')
        self.modal.listeners.on(self.modal.panel, "click", self._on_click)
        self.modal.listeners.on(self.modal.panel, "change", lambda _e: self._update())
        self._update()

    def _q(self, sel: str):
        return self.modal.panel.querySelector(sel)

    def _checked(self, sel: str) -> bool:
        el = self._q(sel)
        return bool(el and el.checked)

    def _update(self) -> None:
        sec = self._q("#pk-secrets")
        if sec:
            sec.disabled = not self._checked("#pk-persona")
        note = self._q("#pk-persona-note")
        if note:
            note.hidden = self._checked("#pk-persona")
        made = bool(self.offer.get("pack"))
        self._q("[data-unmark]").hidden = not made
        self._q("[data-export]").hidden = not made

    def _on_click(self, ev) -> None:
        if self.busy:
            return
        if closest(ev, "[data-save]"):
            spawn(self._run(self._save), "save the adventure pack")
        elif closest(ev, "[data-export]"):
            spawn(self._run(self._export), "export the adventure pack")
        elif closest(ev, "[data-unmark]"):
            spawn(self._run(self._unmark), "unmark the adventure pack")

    async def _run(self, step) -> None:
        self.busy = True
        try:
            await step()
        finally:
            self.busy = False

    async def _save(self) -> bool:
        from bff.packs import Packs
        r = await Packs().save(self.offer["scenario"]["id"], str(self._q("#pk-name").value),
                               str(self._q("#pk-about").value), self._checked("#pk-persona"),
                               self._checked("#pk-secrets"))
        if r.get("field") == "name":
            self._q("#pk-name").focus()
        if failed(r, "save the adventure pack"):
            return False
        first = not self.offer.get("pack")
        self.offer["pack"] = r["pack"]
        self._update()
        toast(f'{r["pack"]["name"]} is an adventure pack.' if first else "Adventure pack saved.", "success")
        if self.on_change:
            spawn(self.on_change(), "refresh")
        return True

    async def _export(self) -> None:
        if not await self._save():                     # what is downloaded is what the dialog shows
            return
        self._q("#pk-status").textContent = "Making it…"
        error = await _download(f"{BASE}/export", {"scenario_id": self.offer["scenario"]["id"]})
        if self.modal.open:
            self._q("#pk-status").textContent = ""
        if error:
            toast(f"Could not make the pack: {error}", "error", 8000)
            return
        toast("Adventure pack saved to your downloads.", "success")
        self.modal.close()

    async def _unmark(self) -> None:
        from bff.packs import Packs
        name = (self.offer.get("pack") or {}).get("name") or self.offer["scenario"]["name"]
        if not await message.confirm(f"{name} stops being an adventure pack. The campaign stays as it is, and "
                                     "packs already shared keep working.", title="Unmark the pack", ok_text="Unmark"):
            return
        r = await Packs().unmark(self.offer["scenario"]["id"])
        if failed(r, "unmark the adventure pack"):
            return
        toast(f"{name} is no longer an adventure pack.", "success")
        self.modal.close()
        if self.on_change:
            await self.on_change()


async def open_pack_dialog(scenario_id: str, on_change=None) -> None:
    """The pack dialog for a scenario (Presets, Adventure packs)."""
    from bff.packs import Packs
    r = await Packs().offer(scenario_id)
    if not failed(r, "open the adventure pack"):
        PackDialog(r, on_change)


async def _download(url: str, body: dict) -> str:
    """POST, then save the answer as a file. Returns an error, or ''."""
    opts = js.Object.new()
    opts.method = "POST"
    opts.credentials = "same-origin"
    opts.body = json.dumps(body)
    headers = js.Object.new()
    setattr(headers, "X-CSRF-Token", csrf_token())
    opts.headers = headers
    try:
        resp = await js.fetch(url, opts)
        if not resp.ok:
            try:
                return str(json.loads(str(await resp.text())).get("detail") or f"HTTP {resp.status}")
            except ValueError:
                return f"HTTP {resp.status}"
        name = str(resp.headers.get("content-disposition") or "").partition('filename="')[2].partition('"')[0]
        href = js.URL.createObjectURL(await resp.blob())
    except Exception as exc:  # noqa: BLE001 - offline, or the server went away
        return str(exc)
    a = js.document.createElement("a")
    a.href, a.download = href, name or "adventure.whimsy-adventure.zip"
    a.click()
    js.setTimeout(js.URL.revokeObjectURL.bind(js.URL, href), 60_000)
    return ""


async def import_adventure(view, inp) -> None:
    """The Campaigns screen's import: upload, show what is inside, add it, then start playing."""
    if not inp.files.length or getattr(view, "_importing", False):
        return
    file, status, label = inp.files.item(0), by_id("cp-adv-status"), by_id("cp-adv")
    inp.value = ""
    view._importing = True
    label.classList.add("disabled")
    inp.disabled = True
    try:
        upload = await upload_parts(f"{BASE}/import", file, status)
        if not upload:
            return
        status.textContent = "Reading it…"
        r = await post(f"{BASE}/import/{upload}/check")
        if r.get("_error"):
            toast(r["_error"], "error", 10000)
            return
        d = r["pack"]
        shown = [c for c in d["characters"] if c][:20]
        more = len(d["characters"]) - len(shown)
        text = (f'World: {d["world"]}' + (f'\nCampaign: {d["scenario"]}' if d["scenario"] else "")
                + f'\n{_n(len(d["characters"]), "character")}: {", ".join(shown)}' + (f" and {more} more" if more else "")
                + f'\n{_n(int(d["lore"]), "world note")}'
                + (f'\nYou play: {d["persona"]}' if d["persona"] else "\nNo persona in it: you choose who you play next.")
                + "\n\nIt is added as new items; nothing you have is changed."
                + ("\n\nYou have imported this pack before: this adds a second copy." if d["seen_before"] else ""))
        status.textContent = ""
        if not await message.confirm(text, title=d["name"], ok_text="Add to my library"):
            await post(f"{BASE}/import/{upload}/discard")
            return
        status.textContent = "Adding it…"
        r = await post(f"{BASE}/import/{upload}/finish")
        if r.get("_error"):
            toast(r["_error"], "error", 10000)
            return
        rep = r["report"]
        if rep.get("player_id"):
            status.textContent = "Starting it…"
        await play_pack(view, rep["world_id"], rep.get("scenario_id") or "", rep.get("player_id") or "", rep["name"],
                        added=True)
    finally:
        view._importing = False
        if view.root is not None:
            label.classList.remove("disabled")
            inp.disabled = False
            status.textContent = ""


async def play_pack(view, world_id: str, scenario_id: str, player_id: str, name: str, added: bool = False) -> None:
    """A pack ends in a campaign (D-38; ADVENTURE_PACKS_PLAN.md D-5): with its persona it starts at once and opens;
    without one the wizard opens on its world and scenario, where a persona can be made. `view` is the screen
    (Campaigns or Adventure packs): `wizard_data`, when it has one, loads what the wizard picks from."""
    from bff.campaigns import Campaigns
    if player_id:
        started = await Campaigns().create(world_id, player_id, scenario_id or "")
        if started.get("ok"):
            toast(f"{name} added. Your playthrough has begun." if added else f"{name}: your playthrough has begun.", "success")
            spawn(view.app.refresh(), "shell")
            view.app.go(f'campaign/{started["id"]}')
            return
        toast(f'{name}{" added, but" if added else ":"} the playthrough didn\'t start: '
              f'{started.get("error") or "unknown error"}', "error", 10000)
    elif added:
        toast(f"{name} added.", "success")
    await view.app.refresh()
    if view.root is None:                                   # they went elsewhere meanwhile
        return
    await view.load()
    prep = getattr(view, "wizard_data", None)
    if view.root is None or (prep is not None and not await prep()):
        return
    from ui.campaigns import Wizard
    view.wizard = Wizard(view, world_id, scenario_id or "")


async def import_seed_pack(view, inp) -> None:
    """The Campaigns screen's seed pack import (the RPG brief's folder layout, zipped): upload, add, report."""
    if not inp.files.length or getattr(view, "_importing", False):
        return
    file, status, label = inp.files.item(0), by_id("cp-adv-status"), by_id("cp-seed")
    inp.value = ""
    view._importing = True
    label.classList.add("disabled")
    inp.disabled = True
    try:
        upload = await upload_parts("/pmedia/seedpack/import", file, status)
        if not upload:
            return
        status.textContent = "Adding it…"
        r = await post(f"/pmedia/seedpack/import/{upload}/finish")
        if r.get("_error"):
            toast(r["_error"], "error", 10000)
            return
        rep = r["report"]
        lines = [f'{_n(len(rep.get(k) or []), "item")} {w}' for k, w in
                 (("created", "added"), ("updated", "updated"), ("kept", "already here, kept as they are"))
                 if rep.get(k)]
        warn = (rep.get("warnings") or [])[:6]
        await message.alert("\n".join(lines or ["Nothing new to add."])
                            + ("\n\nNotes:\n" + "\n".join(f"• {w}" for w in warn) if warn else ""),
                            title=rep.get("world") or "Seed pack")
        await view.app.refresh()
        if view.root is not None:
            await view.load()
    finally:
        view._importing = False
        if view.root is not None:
            label.classList.remove("disabled")
            inp.disabled = False
            status.textContent = ""
