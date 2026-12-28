"""The menu and the tabs under it, as plain data (CLEAR_START_PLAN.md S-2): five parts, then Settings and Guide.
Every address from before still opens its screen; this says which part of the menu it belongs to."""
from __future__ import annotations

HOME = "play"
MENU = [("play", "Play", "mdi-play-circle-outline"), ("worlds", "Worlds", "mdi-earth"),
        ("people", "People", "mdi-account-group-outline"), ("chats", "Chats", "mdi-forum-outline"),
        ("hub", "Hub", "mdi-bookshelf")]
FOOT = [("settings", "Settings", "mdi-cog-outline"), ("help", "Guide", "mdi-book-open-variant-outline")]

# The pages of a part, as the tabs at the top of each of them: (address, label).
TABS = {
    "worlds": [("worlds", "Worlds"), ("campaigns", "Campaigns"), ("packs", "Import")],
    "people": [("discover", "Cast"), ("personas", "Personas"), ("portrait-style", "Portrait style")],
    "chats": [("chats", "Chats"), ("relationships", "Starting relationships")],
}
NPC_MAKER = {"portrait-style"}            # shown only on a project on npc_maker (PORTRAIT_PARITY_PLAN.md D-2)
# Addresses that are no tab, and the part they light up.
PART_OF = {"character": "people", "create": "people", "campaign": "play", "new-story": "play", "chat": "chats", "presets": "worlds"}


def part(route: str) -> str:
    """The menu entry an address lights up, "" for none (Create with AI makes all kinds)."""
    if route in PART_OF:
        return PART_OF[route]
    if any(route == r for r, _, _ in MENU + FOOT):
        return route
    return next((p for p, tabs in TABS.items() if any(route == r for r, _ in tabs)), "")


def tabs(route: str, npc_maker: bool) -> list:
    """The tabs shown on a page, `[(address, label, on)]`; none on a page that isn't one of them."""
    row = next((t for t in TABS.values() if any(route == r for r, _ in t)), [])
    return [(r, label, r == route) for r, label in row if npc_maker or r not in NPC_MAKER or r == route]


def href(entry: str) -> str:
    """Where a menu entry goes: the first of its pages."""
    return "#/" + (TABS[entry][0][0] if entry in TABS else entry)
