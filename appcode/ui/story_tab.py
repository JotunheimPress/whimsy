"""A campaign's Story tab (ui/campaign.py; STORY_CIRCLE_PLAN.md S-2): what the storyteller has told so far.

Plain Python with no browser imports, so the tests can run it (tests/test_story_tab.py). `r` is
`Campaigns.story`'s answer, `options` the campaign's. What is planned never gets this far: narrative_engine sends
only what has happened, and nothing here says how much there is to come.
"""
from __future__ import annotations

import html


def esc(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def _switch(options: dict) -> str:
    on = options.get("story") == "hidden"
    return ('<h3 class="pt-sub">The storyteller</h3>'
            '<label class="pt-check"><input type="checkbox" id="cg-story-on"' + (" checked" if on else "") + '>'
            'Let a storyteller shape this playthrough</label>'
            '<p class="pt-dim">It gives the story a direction around your character and never says where it is going. '
            'What you do is always yours.</p>'
            '<div class="pt-form"><label>What does your character want?'
            f'<input type="text" id="cg-story-want" maxlength="300" value="{esc(options.get("story_want"))}" '
            'placeholder="Leave it empty and the storyteller decides"></label></div>'
            '<p class="pt-dim">It is read when the story is first planned, soon after your next turn.</p>')


def _told(items: list) -> str:
    out, group = [], None
    for x in items:
        title = x.get("title") or ""
        if title and x.get("circle") != group:
            out.append(f'<p class="pt-dim pt-story-title">{esc(title)}</p>')
        group = x.get("circle") if title else None
        out.append(f'<button class="pt-story-line" data-turn-link="{esc(x.get("event_id"))}" title="Show this turn">'
                   f'{esc(x.get("text"))}' + (f' <small>{esc(x["on"])}</small>' if x.get("on") else "") + '</button>')
    return "".join(out)


def _circle(c: dict) -> str:
    beats = "".join(f'<li><b>{esc(b.get("name"))}</b>{" · " + esc(b["text"]) if b.get("text") else ""}</li>'
                    for b in c.get("beats") or [])
    head = c.get("title") or ("The whole story" if c.get("kind") == "main" else "A story")
    want, need = c.get("want"), c.get("need")
    return (f'<details class="pt-story-circle"><summary>{esc(head)}</summary>'
            + (f'<p><b>Wanted:</b> {esc(want)}</p>' if want else "") + (f'<p><b>Needed:</b> {esc(need)}</p>' if need else "")
            + f'<ol>{beats}</ol></details>')


def tab_html(r: dict, options: dict) -> str:
    if not isinstance(r, dict) or not r:
        return '<div class="pt-chat-loading"><span class="pt-spin"></span></div>'
    if not r.get("ok"):
        return f'<p class="pt-dim">{esc(r.get("error") or "Could not read the story.")}</p>'
    out = ['<h3 class="pt-sub">The story so far</h3>',
           _told(r.get("told") or []) or '<p class="pt-dim">Your story will gather here as you play.</p>']
    done = r.get("complete") or []
    if done:
        out += ['<h3 class="pt-sub">Told to the end</h3>', *(_circle(c) for c in done)]
    if r.get("mode") != "gm":
        out.append(_switch(options or {}))
    return "".join(out)
