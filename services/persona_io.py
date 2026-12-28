"""Persona import + export, and the clean-up every saved persona goes through.

Formats read:
  - Whimsy's own export: {"spec": "whimsy_persona", "spec_version": 1, "data": {...}}
  - a persona seed in the RPG brief's shape (../haldon_rpg_implementation_prompt.md):
    `appearance` as an object, `personality` as a list, `magic` {inheritance, potential,
    abilities, limitations}, `birth_year`, `secrets` as ids, `control.ai_may_control_*`
  - SillyTavern's persona backup: {"personas": {avatar: name}, "persona_descriptions":
    {avatar: {"description": ...}}}, one persona per entry
  - any plain object with a `name`
Keys Whimsy doesn't use go to `Persona.extra` and come back out on export. Ids, the
card a persona was made from and the "active" mark never travel: an import is always a new persona.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

from models.schema import Persona, PersonaControl, PersonaSecret
from services.card_fields import (APPEARANCE_CHARS, PERSONA_ABILITY_CHARS, PERSONA_SECRET_CHARS,
                                     PERSONA_SECRET_MAX, PERSONA_SHORT_CHARS, PERSONA_TRAIT_CHARS,
                                     WRITING_STYLE_CHARS)

SPEC = "whimsy_persona"
SPEC_VERSION = 1

# Field -> longest it may be. Multi-line fields keep their line breaks.
ONE_LINE = {"name": 80, "title": 120, "pronouns": 40, "appearance": APPEARANCE_CHARS,
            "writing_style": WRITING_STYLE_CHARS, "age": PERSONA_SHORT_CHARS,
            "origin": PERSONA_SHORT_CHARS, "family": PERSONA_SHORT_CHARS}
MULTI_LINE = {"description": 4000, "background": 4000, "personality": PERSONA_TRAIT_CHARS,
              "abilities": PERSONA_ABILITY_CHARS, "limitations": PERSONA_TRAIT_CHARS}
_SECRET_ID = re.compile(r"[^a-z0-9_-]+")


def _text(v: Any) -> str:
    """A string from a string, a list of strings or a {label: value} object."""
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, (list, tuple)):
        return ", ".join(t for t in (_text(x).strip() for x in v) if t)
    if isinstance(v, dict):
        return "; ".join(f"{k}: {t}" for k, t in ((k, _text(x).strip()) for k, x in v.items()) if t)
    return str(v)


def clean_secrets(items: Any) -> List[Dict[str, str]]:
    """At most PERSONA_SECRET_MAX, each {id, text}. A bare string is an id when it looks like
    one (the brief's "possible_pendragon_heir") and text otherwise. An entry with neither is
    dropped; one with an id but no text is kept, as a slot to write."""
    out, seen = [], set()
    for s in items if isinstance(items, list) else []:
        if isinstance(s, str):
            s = {"id": s} if re.fullmatch(r"[a-z0-9_-]{1,64}", s.strip()) else {"text": s}
        if not isinstance(s, dict):
            continue
        text = " ".join(str(s.get("text") or "").split())[:PERSONA_SECRET_CHARS]
        sid = _SECRET_ID.sub("_", str(s.get("id") or "").strip().lower()).strip("_")[:64]
        if not (text or sid):
            continue
        sec = PersonaSecret(text=text, **({"id": sid} if sid else {}))
        if sec.id in seen:
            continue
        seen.add(sec.id)
        out.append(sec.model_dump())
        if len(out) == PERSONA_SECRET_MAX:
            break
    return out


def clean(data: Dict[str, Any]) -> Dict[str, Any]:
    """The persona fields as they are saved: trimmed, capped, secrets tidied."""
    d = dict(data)
    for k, cap in ONE_LINE.items():
        if k in d:
            d[k] = " ".join(_text(d[k]).split())[:cap]
    for k, cap in MULTI_LINE.items():
        if k in d:
            d[k] = _text(d[k]).strip()[:cap]
    if "secrets" in d:
        d["secrets"] = clean_secrets(d["secrets"])
    if "control" in d:
        c = d["control"] if isinstance(d["control"], dict) else {}
        d["control"] = PersonaControl(**{k: bool(c.get(k)) for k in ("actions", "dialogue", "thoughts")}
                                      ).model_dump()
    return d


def export(persona: Persona, secrets: bool = True) -> Dict[str, Any]:
    data = persona.model_dump(exclude={"id", "is_default", "template_id"})
    if not secrets:
        data["secrets"] = []
    return {"spec": SPEC, "spec_version": SPEC_VERSION, "data": data}


_KNOWN = set(Persona.model_fields) - {"id", "is_default", "extra", "template_id"}


def _from_brief(d: Dict[str, Any]) -> Dict[str, Any]:
    """The brief's seed shape -> Persona fields; the rest -> extra."""
    out: Dict[str, Any] = {}
    used = set()

    def take(key: str):
        used.add(key)
        return d.get(key)

    for k in ("name", "title", "pronouns", "description", "background", "writing_style",
              "origin", "family", "personality", "limitations", "image", "guard"):
        if d.get(k) not in (None, "", [], {}):
            out[k] = take(k)
    if d.get("age") not in (None, ""):
        out["age"] = _text(take("age"))
    elif isinstance(d.get("birth_year"), (int, str)) and str(d["birth_year"]).strip():
        out["age"] = f"Born {take('birth_year')}"
    look = d.get("appearance")
    if isinstance(look, dict):
        used.add("appearance")
        look = dict(look)
        extra_look = {k: look.pop(k) for k in ("portrait",) if k in look}
        if extra_look:
            out.setdefault("extra", {})["appearance"] = extra_look
        parts = []
        for k, v in look.items():
            t = _text(v).strip().rstrip(".")
            if t and k in ("hair", "eyes") and k not in t.lower():
                # "Striking vivid blue; Nimue's Gaze" -> "Striking vivid blue eyes; Nimue's Gaze"
                head, sep, rest = t.partition(";")
                t = f"{head.rstrip()} {k}{sep}{rest}"
            if t:
                parts.append(t)
        out["appearance"] = "; ".join(parts)
    elif look:
        out["appearance"] = take("appearance")
    abilities = [_text(d.get("abilities"))] if d.get("abilities") else []
    used.add("abilities")
    magic = d.get("magic")
    if isinstance(magic, dict):
        used.add("magic")
        head = _text(magic.get("inheritance")).strip()
        pot = _text(magic.get("potential")).strip()
        if head and pot:
            head += f" ({pot.lower()} potential)"
        elif pot:
            head = f"{pot} potential"
        listed = _text(magic.get("abilities")).strip()
        abilities.append(": ".join(x for x in (head, listed) if x))
        if magic.get("limitations") and not out.get("limitations"):
            out["limitations"] = _text(magic["limitations"])
        rest = {k: v for k, v in magic.items()
                if k not in ("inheritance", "potential", "abilities", "limitations")}
        if rest:
            out.setdefault("extra", {})["magic"] = rest
    if any(a.strip() for a in abilities):
        out["abilities"] = ". ".join(a.strip().rstrip(".") for a in abilities if a.strip())
    if d.get("secrets"):
        out["secrets"] = take("secrets")
    ctl = d.get("control")
    if isinstance(ctl, dict):
        used.add("control")
        out["control"] = {k: bool(ctl.get(k, ctl.get(f"ai_may_control_{n}", False)))
                          for k, n in (("actions", "actions"), ("dialogue", "dialogue"),
                                       ("thoughts", "thoughts"))}
        rest = {k: v for k, v in ctl.items() if not k.startswith("ai_may_control_")
                and k not in ("actions", "dialogue", "thoughts")}
        if rest:
            out.setdefault("extra", {})["control"] = rest
    if isinstance(d.get("extra"), dict):
        out["extra"] = {**d["extra"], **out.get("extra", {})}
    used |= {"id", "is_default", "extra", "template_id", "schema_version", "age", "birth_year"}
    for k, v in d.items():
        if k not in used and k not in _KNOWN:
            out.setdefault("extra", {})[k] = v
    return out


def parse(obj: Any) -> List[Persona]:
    """Every persona in an imported JSON value. Raises ValueError when there is none."""
    if not isinstance(obj, dict):
        raise ValueError("not a persona file")
    if obj.get("spec") == SPEC:
        found = [obj.get("data") or {}]
    elif isinstance(obj.get("personas"), dict):              # SillyTavern backup
        descs = obj.get("persona_descriptions") or {}
        found = []
        for avatar, name in obj["personas"].items():
            desc = descs.get(avatar) or {}
            found.append({"name": name, "description": desc.get("description", ""),
                          "extra": {"sillytavern": {"avatar": avatar,
                                                    **{k: v for k, v in desc.items()
                                                       if k != "description"}}}})
    elif isinstance(obj.get("data"), dict) and obj["data"].get("name"):
        found = [obj["data"]]
    else:
        found = [obj]
    out = []
    for d in found:
        if not isinstance(d, dict) or not str(d.get("name") or "").strip():
            continue
        fields = clean(_from_brief(d))
        if not isinstance(fields.get("image"), str):
            fields.pop("image", None)
        out.append(Persona(**fields))
    if not out:
        raise ValueError("no persona with a name in that file")
    return out
