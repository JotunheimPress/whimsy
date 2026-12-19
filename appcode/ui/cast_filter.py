"""Search and filter for a campaign's character circles (the Cast tab, ui/campaign.py).

Plain Python with no browser imports, so the tests can run it (tests/test_cast_filter.py).

A member matches the search when every word of it appears in their name, aliases, compact
profile, campaign notes, or how they stand with you (the edge's relation and note).
Filters narrow by **tier** (a circle, or "archived" for everyone no longer active) and by
**presence** (in the scene, nearby, away). Presence is kept apart from tier, as the circles
brief asks: "in the scene" is not "important in the campaign".
"""
from __future__ import annotations

TIER_FILTERS = [("", "All"), ("core", "Core"), ("side", "Side"), ("associate", "Associates"),
                ("ephemeral", "In passing"), ("archived", "Archived")]
PRESENCE_FILTERS = [("", "Anywhere"), ("present", "In the scene"), ("nearby", "Nearby"), ("absent", "Away")]


def words(query: str) -> list:
    return [w for w in str(query or "").lower().split() if w]


def haystack(member: dict, edge: dict | None) -> str:
    """Everything a search looks through, lower-cased."""
    edge = edge or {}
    parts = [member.get("display_name") or "", *(member.get("aliases") or []),
             member.get("profile") or "", member.get("notes") or "",
             edge.get("relation") or "", edge.get("note") or ""]
    return " ".join(str(p) for p in parts).lower()


def matches(member: dict, edge: dict | None, query: str = "", tier: str = "",
            presence: str = "") -> bool:
    active = member.get("status", "active") == "active"
    if tier == "archived":
        if active:
            return False
    elif tier and (member.get("tier") != tier or not active):
        return False
    if presence and member.get("presence") != presence:
        return False
    text = haystack(member, edge)
    return all(w in text for w in words(query))


def is_filtered(query: str = "", tier: str = "", presence: str = "") -> bool:
    return bool(words(query) or tier or presence)


def select(cast: dict, edges: dict, player: str, query: str = "", tier: str = "",
           presence: str = "") -> list:
    """The members to show, each judged with their edge toward the player."""
    return [m for m in cast.values()
            if matches(m, edges.get((m.get("id"), player)), query, tier, presence)]
