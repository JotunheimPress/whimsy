"""Shared secrets (SHARED_SECRETS_PLAN.md): what some characters know and keep from everyone else, in the editors of
a world, an era and a campaign (S-1), and in play: who is answering (S-2), and letting someone in on one (S-3). Each is a lore entry with `guarded` and `cover`, kept apart from the ordinary notes.

Plain Python with no browser imports, so the tests can run it (tests/test_shared_secrets.py); `SecretsEditor` is given
the element it lives in, as ui/timeline.py's editor is.
"""
from __future__ import annotations

import html

COVER_MAX = 600
HELP = ("Something some characters know and hide from the rest. Those who don't know it aren't told, and the others give "
        "the story below instead, until you say it aloud. The AI can still let a hint slip now and then.")


def esc(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def split(entries: list) -> tuple:
    """(the ordinary notes, the shared secrets), as copies."""
    rows = [dict(e) for e in entries or []]
    return [e for e in rows if not e.get("guarded")], [e for e in rows if e.get("guarded")]


def people_of(data: dict) -> list:
    """[(id, name)] of who can know one: the characters the player plays, then the cast."""
    return [*((p["id"], f'{p["name"]} (you play them)') for p in data.get("personas") or []),
            *((c["id"], c["name"]) for c in data.get("characters") or [])]


def row_html(e: dict, i: int, people: list) -> str:
    who = set(e.get("access") or [])
    ticks = "".join(f'<label class="pt-check plain"><input type="checkbox" data-sec-who="{esc(k)}"'
                    f'{" checked" if k in who else ""}>{esc(name)}</label>' for k, name in people)
    return (f'<div class="pt-rep-row pt-form" data-rep="secret" data-idx="{i}">'
            f'<div class="pt-lore-top"><input type="text" data-sec="name" maxlength="120" value="{esc(e.get("name"))}" '
            'placeholder="A name for it, like “Where Wren came from”" aria-label="A name for it">'
            '<button type="button" class="pt-mbtn" data-sec-rm="1" title="Remove this secret"><i class="mdi mdi-close"></i></button></div>'
            f'<label>The truth<textarea rows="3" data-sec="content" placeholder="Wren is the lost heir. Only she and Tom know.">{esc(e.get("content"))}</textarea></label>'
            f'<details class="pt-access"{"" if who else " open"}><summary>Who knows it ({len(who)})</summary>'
            f'<div class="pt-checks">{ticks or "<span class=pt-dim>Make cast members in Create first.</span>"}</div></details>'
            f'<label>What they say instead<textarea rows="3" data-sec="cover" maxlength="{COVER_MAX}" '
            f'placeholder="Wren is a baker’s daughter from the hills.">{esc(e.get("cover"))}</textarea></label>'
            f'<label>Words that give it away<input type="text" data-sec="keys" value="{esc(", ".join(e.get("keys") or []))}" '
            'placeholder="heir, lost princess"></label>'
            '<p class="pt-dim pt-open-tip">Separated by commas. Any sentence with one of them is kept from everyone who '
            'doesn\'t know the secret, so pick words that are only about it.</p>'
            '<button type="button" class="pt-btn small" data-sec-suggest="1">Suggest words from the truth</button>'
            '<p class="pt-scen-note" data-sec-note="1" role="status" hidden></p></div>')


def note(common: list) -> str:
    """The warning for words that are too common, or ""."""
    if not common:
        return ""
    said = ", ".join(f'“{c["word"]}” ({c["count"]} sentences)' for c in common)
    return (f"Common here: {said}. All of those sentences would be kept from everyone who doesn't know the secret. "
            "A rarer word is better.")


def words(text) -> list:
    return list(dict.fromkeys(w for w in (" ".join(x.split()) for x in str(text or "").split(",")) if w))


class SecretsEditor:
    """The shared secrets in `root`. `people` is [(id, name)]; `ask(truth, cover, words)` awaits `Campaigns.secret_words`;
    `shown`: whether this narrative_engine can keep one. Without it nothing is drawn, and what is stored stays."""

    def __init__(self, root, entries: list, people: list, ask, shown: bool = True) -> None:
        self.root, self.people, self.ask, self.shown = root, people, ask, shown
        self.entries = [dict(e) for e in entries]
        if shown:
            root.innerHTML = (
                '<h3 class="pt-sub">Shared secrets <small>what some know and the others mustn\'t</small></h3>'
                f'<p class="pt-dim pt-open-tip">{HELP}</p><div class="pt-rep" data-sec-list="1">'
                + "".join(row_html(e, i, people) for i, e in enumerate(self.entries)) + '</div>'
                '<button type="button" class="pt-btn small" data-sec-add="1"><i class="mdi mdi-plus"></i>Add a shared secret</button>')

    def add(self, e: dict) -> None:
        self.entries.append(dict(e))
        box = self.root.querySelector("[data-sec-list]")
        if box:
            box.insertAdjacentHTML("beforeend", row_html(e, len(self.entries) - 1, self.people))
            box.lastElementChild.querySelector('[data-sec="name"]').focus()

    def value(self) -> list:
        """The secrets as they are to be saved; a row left empty isn't one. What the form doesn't show stays."""
        if not self.shown:
            return [dict(e) for e in self.entries]
        out = []
        for row in self.root.querySelectorAll('[data-rep="secret"]'):
            e = dict(self.entries[int(str(row.getAttribute("data-idx")))])
            for k in ("name", "content", "cover"):
                e[k] = self._box(row, k).strip()
            e["keys"] = words(self._box(row, "keys"))
            boxes = list(row.querySelectorAll("[data-sec-who]"))
            known = {str(b.getAttribute("data-sec-who")) for b in boxes}
            e["access"] = [x for x in e.get("access") or [] if x not in known] + [
                str(b.getAttribute("data-sec-who")) for b in boxes if b.checked]
            e.update(guarded=True, visibility="restricted")
            e.setdefault("enabled", True)
            if any(e[k] for k in ("name", "content", "cover", "keys", "access")):
                out.append(e)
        return out

    @staticmethod
    def _box(row, key: str) -> str:
        return str(row.querySelector(f'[data-sec="{key}"]').value)

    def click(self, target):
        """Handle a click inside: True, or something to await, when it was for this; else False."""
        if target.closest("[data-sec-add]"):
            self.add({})
        elif target.closest("[data-sec-rm]"):
            target.closest('[data-rep="secret"]').remove()
        elif target.closest("[data-sec-suggest]"):
            return self.check(target.closest('[data-rep="secret"]'), suggest=True)
        else:
            return False
        return True

    def change(self, target):
        """A changed box: something to await when its words are to be looked at, else None."""
        row = target.closest('[data-rep="secret"]')
        if not row:
            return None
        if target.closest("[data-sec-who]"):
            n = sum(1 for b in row.querySelectorAll("[data-sec-who]") if b.checked)
            row.querySelector("summary").textContent = f"Who knows it ({n})"
        return self.check(row) if target.closest('[data-sec="keys"]') else None

    async def check(self, row, suggest: bool = False) -> None:
        """Warn about words that are common here; with `suggest`, first add the truth's own to the box."""
        r = await self.ask(self._box(row, "content"), self._box(row, "cover"), words(self._box(row, "keys")))
        out = row.querySelector("[data-sec-note]")
        if not r.get("ok"):
            text = r.get("error") or "Could not look at the words."
        else:
            text = note(r.get("common") or [])
            if suggest:
                box = row.querySelector('[data-sec="keys"]')
                have = words(box.value)
                new = [w for w in r.get("suggested") or [] if w.lower() not in {h.lower() for h in have}]
                box.value = ", ".join([*have, *new])
                if not new:
                    text = text or "Nothing more to suggest. Write the truth first, or add your own words."
        out.textContent = text
        out.hidden = not text


# --- in play ------------------------------------------------------------------------------------------------
def answering(name: str) -> str:
    return f"{name} is answering…" if name else "The narrator is writing…"


def can_learn(k: dict, cast: dict) -> list:
    """The members still in the story who don't know it, those in the scene first."""
    known = set(k.get("known_by") or [])
    order = {"present": 0, "nearby": 1}
    return sorted((m for m in cast.values() if m["status"] == "active" and m["id"] not in known and "*" not in known),
                  key=lambda m: (order.get(m["presence"], 2), m["display_name"].lower()))


def known_html(k: dict, cast: dict) -> str:
    """One thing the player's character knows, in the Scene tab: with a shared secret, who else does and what the rest hear."""
    row = f'<b>{esc(k["name"])}</b> <span class="pt-dim">{esc(k["content"])}</span>'
    if not k.get("guarded"):
        return f"<li>{row}</li>"
    who = ", ".join(cast[i]["display_name"] for i in k.get("known_by") or [] if i in cast) or "nobody else"
    return (f'<li>{row}<br><span class="pt-tag">shared secret</span> <span class="pt-dim">Known by {esc(who)}.'
            + (f' The others are told: “{esc(k["cover"])}”' if k.get("cover") else "") + '</span>'
            + (f'<br><button type="button" class="pt-btn small" data-let-in="{esc(k["id"])}">Let someone in on it…</button>'
               if can_learn(k, cast) else "") + '</li>')


def let_in_html(k: dict, cast: dict) -> str:
    where = {"present": "here", "nearby": "nearby"}
    opts = "".join(f'<option value="{esc(m["id"])}">{esc(m["display_name"])} ({where.get(m["presence"], "away")})</option>'
                   for m in can_learn(k, cast))
    return (f'<div class="pt-form pt-pad"><h2>Let someone in on it</h2><p><b>{esc(k["name"])}</b></p><p class="pt-dim">{esc(k["content"])}</p>'
            '<p class="pt-dim">From their next reply they know the truth and may speak of it. Nothing is added to the story, so '
            'say how they learned it if it matters. Going back to an earlier point in Saves undoes it.</p>'
            f'<label>Who learns it<select id="sec-who"><option value="">Choose…</option>{opts}</select></label>'
            '<div class="pt-form-actions"><button class="pt-btn ghost" data-close="1">Cancel</button>'
            '<button class="pt-btn primary" data-tell="1">Let them in on it</button></div></div>')
