"""Timelines (WORLD_ERAS_PLAN.md S-4): the editor for an era's or a story's events, and a playthrough's Timeline tab.

Plain Python with no browser imports, so the tests can run it (tests/test_timeline.py); `TimelineEditor` is given
the element it lives in.
"""
from __future__ import annotations

import html
from datetime import date

AFTER = [("public", "Everyone"), ("family", "Family"), ("restricted", "Only those who knew before"),
         ("narrator", "Narrator only"), ("undiscovered", "Hidden until found")]


def esc(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def day_name(on) -> str:
    """"Tuesday 4 October 1994", or "" when it isn't a day."""
    try:
        d = date.fromisoformat(str(on or ""))
    except ValueError:
        return ""
    return f"{d:%A} {d.day} {d:%B} {d.year}"


# --- the editor ---------------------------------------------------------------------------------------------
def row_html(e: dict, i: int) -> str:
    """One event in the list, closed. Only the open one has a form, so 200 of them stay quick."""
    days = " to ".join(x for x in (e.get("on"), e.get("until")) if x)
    return (f'<button type="button" class="pt-ev" data-ev-open="{i}"><span class="pt-ev-day">{esc(days) or "No day yet"}</span>'
            f'<span class="pt-ev-name">{esc(e.get("name") or "Untitled")}</span></button>')


def _ticks(flag: str, rows: list, ticked) -> str:
    return "".join(f'<label class="pt-check plain"><input type="checkbox" {flag}="{esc(i)}"'
                   f'{" checked" if i in ticked else ""}>{esc(name)}</label>' for i, name in rows)


def form_html(e: dict, i: int, people: list, others: list) -> str:
    """The open event. `people`: who can know of it, `others`: the events it can depend on, dated by its own day."""
    after = e.get("after") or "public"
    opts = "".join(f'<option value="{v}"{" selected" if v == after else ""}>{t}</option>' for v, t in AFTER)
    needs = set(e.get("depends_on") or [])
    before = [(o["id"], f'{o.get("name") or "Untitled"} ({o.get("on")})') for o in others
              if o.get("id") and o["id"] != e.get("id") and (o["id"] in needs or not e.get("on") or (o.get("on") or "") <= e["on"])]
    who = set(e.get("access") or [])
    return (f'<div class="pt-rep-row pt-form" data-ev-form="{i}">'
            f'<div class="pt-lore-top"><input type="text" data-ev="name" maxlength="120" value="{esc(e.get("name"))}" placeholder="What it is called">'
            '<button type="button" class="pt-btn small" data-ev-done="1">Done</button>'
            '<button type="button" class="pt-mbtn" data-ev-rm="1" title="Remove event"><i class="mdi mdi-close"></i></button></div>'
            '<div class="pt-row2">'
            f'<label>Day<input type="text" data-ev="on" maxlength="10" value="{esc(e.get("on"))}" placeholder="1912-04-14"></label>'
            f'<label>Last day, if longer<input type="text" data-ev="until" maxlength="10" value="{esc(e.get("until"))}" placeholder="1912-04-15"></label></div>'
            f'<label>What happens<textarea rows="3" data-ev="what" maxlength="600">{esc(e.get("what"))}</textarea></label>'
            f'<label>Who knows afterwards<select data-ev="after">{opts}</select></label>'
            + (f'<details class="pt-access"><summary>Who knows beforehand ({len(who)})</summary>'
               f'<div class="pt-checks">{_ticks("data-ev-who", people, who)}</div></details>' if people else "")
            + (f'<details class="pt-access"><summary>Only happens if these do ({len(needs)})</summary>'
               f'<div class="pt-checks">{_ticks("data-ev-needs", before, needs)}</div></details>' if before else "")
            + '</div>')


def by_day(events: list) -> list:
    """In order of their day; one without a day yet comes last."""
    return sorted(events, key=lambda e: (not e.get("on"), e.get("on") or "", e.get("until") or ""))


class TimelineEditor:
    """The events in `root`. `people` is [(id, name)]; `others()` gives events from elsewhere one can depend on."""

    def __init__(self, root, events: list, people: list, others=None) -> None:
        self.root, self.people, self.others = root, people, others or (lambda: [])
        self.events = by_day([dict(e) for e in events or []])
        self.open = -1
        self.render()

    def render(self) -> None:
        self.root.innerHTML = ('<div class="pt-evs">' + "".join(
            form_html(e, i, self.people, [*self.others(), *self.events]) if i == self.open else row_html(e, i)
            for i, e in enumerate(self.events)) + '</div>'
            '<button type="button" class="pt-btn small" data-ev-add="1"><i class="mdi mdi-plus"></i>Add an event</button>')

    def commit(self) -> None:
        """What the open form says, into its event."""
        form = self.root.querySelector("[data-ev-form]")
        if not form or not 0 <= self.open < len(self.events):
            return
        e = self.events[self.open]
        for k in ("name", "on", "until", "what", "after"):
            e[k] = str(form.querySelector(f'[data-ev="{k}"]').value).strip()
        for flag, k in (("data-ev-who", "access"), ("data-ev-needs", "depends_on")):
            boxes = list(form.querySelectorAll(f"[{flag}]"))
            shown = {str(b.getAttribute(flag)) for b in boxes}
            e[k] = [x for x in e.get(k) or [] if x not in shown] + [str(b.getAttribute(flag)) for b in boxes if b.checked]

    def value(self) -> list:
        """The events as they are to be saved; one left empty isn't."""
        self.commit()
        return by_day([e for e in self.events if any(e.get(k) for k in ("name", "on", "what"))])

    def click(self, target) -> bool:
        """Handle a click inside; False when it was for something else."""
        def on(flag):
            return target.closest(f"[{flag}]")
        if on("data-ev-add"):
            self.commit()
            self.events.append({"access": [], "depends_on": [], "after": "public"})
            self.open = len(self.events) - 1
        elif on("data-ev-rm"):
            del self.events[self.open]
            self.open = -1
        elif on("data-ev-done"):
            self.commit()
            self.events, self.open = by_day(self.events), -1
        elif on("data-ev-open"):
            self.commit()
            self.open = int(str(on("data-ev-open").getAttribute("data-ev-open")))
        else:
            return False
        self.render()
        if self.open >= 0:
            self.root.querySelector('[data-ev="name"]').focus()
        return True


# --- a playthrough's tab ------------------------------------------------------------------------------------
STATUS = {"changed": "went differently", "prevented": "didn't happen"}


def tab_html(r: dict) -> str:
    """`Campaigns.timeline`'s answer. It holds nothing the character doesn't know of, so nothing here can hint at it."""
    if not r:
        return '<div class="pt-chat-loading"><span class="pt-spin"></span></div>'
    if not r.get("ok"):
        return f'<p class="pt-dim">{esc(r.get("error") or "Could not read the timeline.")}</p>'
    out = [f'<p><b>Today is {esc(day_name(r.get("on")) or r.get("on"))}.</b></p>']
    if r.get("coming"):
        out.append('<h3 class="pt-sub">What you know is coming</h3>')
        out += [f'<div class="pt-ev-told"><b>{esc(e.get("name") or "Untitled")}</b> <small>{esc(_days(e))}</small>'
                f'<p>{esc(e.get("text"))}</p></div>' for e in r["coming"]]
    out.append('<h3 class="pt-sub">What has happened</h3>')
    if not r.get("events"):
        out.append('<p class="pt-dim">Nothing you know of yet.</p>')
    for e in reversed(r.get("events") or []):
        tag = f' <span class="pt-tag">{STATUS[e["status"]]}</span>' if e.get("status") in STATUS else ""
        eid = esc(e.get("id"))
        acts = "".join(f'<button class="pt-btn small" data-ev-mark="{status}" data-ev-id="{eid}">{label}</button>'
                       for status, label in (("changed", "It went differently…"), ("prevented", "It didn't happen"),
                                             ("", "As it was written"))
                       if (status and status != e.get("status")) or status == "changed"
                       or (not status and e.get("status") in STATUS))
        out.append(f'<div class="pt-ev-told"><b>{esc(e.get("name") or "Untitled")}</b>{tag} <small>{esc(_days(e))}</small>'
                   f'<p>{esc(e.get("text"))}</p><div class="pt-ev-acts">{acts}</div></div>')
    return "".join(out)


def _days(e: dict) -> str:
    first, last = day_name(e.get("on")), day_name(e.get("until"))
    return f"{first} to {last}" if last and last != first else first
