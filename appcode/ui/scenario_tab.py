"""A campaign's Scenario tab (ui/campaign.py; CAMPAIGN_SCENARIO_PLAN.md S-2): the scenario it started from.

Plain Python with no browser imports, so the tests can run it (tests/test_scenario_tab.py). `r` is
`Campaigns.scenario`'s answer; `campaign` the campaign as `Campaigns.open` gives it (persona_id, scenario_id,
branched_from). The opening lines' labels are the scenario editor's (ui/people.py imports them from here).
"""
from __future__ import annotations

import html

OPENING_KINDS = [("narrator", "Narrator"), ("char", "The character speaks"),
                 ("note_user", "Note: only you see it"), ("note_ai", "Setup: only the AI sees it")]
KIND_LABEL = dict(OPENING_KINDS)


def esc(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def _names(label: str, names: list) -> str:
    return f'<p><b>{esc(label)}:</b> {esc(", ".join(names))}</p>' if names else ""


def start_url(scenario_id: str, persona_id: str) -> str:
    return f"#/campaigns/start/{scenario_id}/{persona_id}"


def tab_html(r: dict, campaign: dict) -> str:
    if not isinstance(r, dict) or not r:
        return '<div class="pt-chat-loading"><span class="pt-spin"></span></div>'
    if not r.get("ok"):
        return f'<p class="pt-dim">{esc(r.get("error") or "Could not read the campaign.")}</p>'
    s, current = r.get("scenario"), r.get("current") or {}
    if not campaign.get("scenario_id"):
        return '<p class="pt-dim">This playthrough started in the world, with no campaign.</p>'
    out = []
    if campaign.get("branched_from"):
        out.append('<p class="pt-dim">This playthrough is a branch: this is the campaign its original started from.</p>')
    if r.get("deleted"):
        out.append('<p class="pt-scen-note">This playthrough\'s campaign has been deleted. '
                   + ("This is what it started from.</p>" if s else "Nothing of it was kept.</p>"))
    elif not r.get("kept"):
        out.append('<p class="pt-scen-note">This playthrough started before Whimsy kept a copy of its campaign. '
                   'This is the campaign as it is now.</p>')
    elif r.get("changed"):
        out.append('<p class="pt-scen-note">This campaign has changed since this playthrough started. '
                   f'<a href="#/presets/{esc(current.get("id", ""))}">Open the current campaign</a></p>')
    if not s:
        return "".join(out)
    where = ", ".join(x for x in (s.get("start_location"), s.get("start_date")) if x)
    out.append(f'<h3 class="pt-sub">{esc(s.get("name") or "Campaign")}</h3>')
    if s.get("premise"):
        out.append(f'<p>{esc(s["premise"])}</p>')
    if where:
        out.append(f'<p class="pt-dim">Starts at {esc(where)}</p>')
    out.append(_names("In the opening scene", s.get("at_start") or []))
    out.append(_names("In this storyline", s.get("storyline") or []))
    people = [p for p in s.get("people") or [] if p.get("name")]
    if people:
        out.append("<p><b>People:</b> " + esc("; ".join(
            p["name"] + (f' ({p["relation"]})' if p.get("relation") else "") for p in people)) + "</p>")
    lines = s.get("opening") or []
    if lines:
        out.append('<h3 class="pt-sub">Opening</h3>')
        out += [f'<div class="pt-open-line"><span class="pt-tag">{esc(KIND_LABEL.get(o.get("kind"), "Narrator"))}'
                f'</span> {esc(o.get("text", ""))}</div>' for o in lines]
    lore, hidden = s.get("lore") or [], int(s.get("lore_hidden") or 0)
    if lore or hidden:
        out.append('<h3 class="pt-sub">World notes for this campaign</h3>')
        out += [f'<p><b>{esc(e.get("name", ""))}</b>'
                + (f' <span class="pt-tag">{esc(e["visibility"])}</span>' if e.get("visibility", "public") != "public"
                   else "") + f'<br>{esc(e.get("content", ""))}</p>' for e in lore]
        if hidden:
            out.append(f'<p class="pt-dim">+ {hidden} hidden</p>')
    setup = int(s.get("setup_hidden") or 0)
    if not r.get("secrets_included") and (setup or hidden):
        n = " and ".join(x for x in ((f"{setup} setup line{'s' if setup != 1 else ''}" if setup else ""),
                                     (f"{hidden} world note{'s' if hidden != 1 else ''}" if hidden else "")) if x)
        out.append(f'<p class="pt-dim">AI-only: {n} hidden.</p>'
                   '<button class="pt-btn small" data-scen-secrets="1"><i class="mdi mdi-eye-outline"></i>'
                   'Show the AI-only setup</button>')
    sid = current.get("id") or ""
    if sid and campaign.get("persona_id"):
        out.append(f'<div class="pt-form-actions pt-left"><a class="pt-btn pt-scen-start" href="{esc(start_url(sid, campaign["persona_id"]))}" '
                   'title="The same campaign and character, in a new playthrough">'
                   '<i class="mdi mdi-plus"></i>Start another playthrough</a></div>')
    return "".join(x for x in out if x)
