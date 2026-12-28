"""What moving a playthrough would do, in words (WORLD_ERAS_PLAN.md S-5). No browser imports: tests/test_move.py."""
from __future__ import annotations

from ui.timeline import day_name, esc


def _names(names: list) -> str:
    return f'<ul>{"".join(f"<li>{esc(n)}</li>" for n in names)}</ul>'


def report_html(r: dict, today: str = "") -> str:
    """A dry run's answer. `today` is the playthrough's day now."""
    if not r.get("ok"):
        return f'<p class="pt-note-warn"><span>{esc(r.get("error") or "Could not look at that world.")}</span></p>'
    out, on = [], r.get("on") or ""
    if on:
        out.append(f'<p>{"It stays" if on == today else "It will be"} <b>{esc(day_name(on) or on)}</b>.</p>')
    cast, lore = r.get("cast_missing") or [], r.get("lore_missing") or []
    if cast:
        out.append(f'<p><b>{"One person isn" if len(cast) == 1 else f"{len(cast)} people aren"}\'t part of that world.</b> '
                   f'They stay in your story as they are.</p>{_names(cast)}')
    if lore:
        one = len(lore) == 1
        out.append(f'<p><b>{"One thing" if one else f"{len(lore)} things"} someone here knows {"isn" if one else "aren"}\'t '
                   f'in that world.</b> The narrator won\'t have {"it" if one else "them"} there.</p>'
                   '<details class="pt-access"><summary>Show which (this may give secrets away)</summary>'
                   f'{_names(lore)}</details>')
    if not cast and not lore:
        out.append('<p>Everyone in your story and everything they know is there too.</p>')
    return "".join(out)


def places(data: dict, now: dict) -> list:
    """Where it can go: `[(world, [campaign or None])]`, None being the world without a campaign. Where it is already
    isn't offered. `now`: the playthrough, with `world_id` and `scenario_id`."""
    out = []
    for w in data.get("worlds") or []:
        stories = [None, *(s for s in data.get("scenarios") or [] if s.get("world_id") == w["id"])]
        if w["id"] == now.get("world_id"):
            stories = [s for s in stories if (s["id"] if s else "") != (now.get("scenario_id") or "")]
        if stories:
            out.append((w, stories))
    return out
