"""Ready-made places for a relationship to start: the list at the top of "Where you start…" (ui/memory.py).
Picking one only fills in the six sliders; nothing else is stored, so any of them can be changed after.

The numbers are chosen for narrative_engine's stages and its steps of physical comfort (chat/relationship.py).
Emotional closeness stays within trust + 20, as the engine keeps it."""
from __future__ import annotations

AXES = ("affection", "trust", "attraction", "tension", "emotional_intimacy", "physical_willingness")
ROMANCE = "Romance"

# (group, [(id, label, what it is, one number per axis in AXES' order)])
GROUPS = [
    ("Family", [
        ("family-close", "Close family", "They love you and trust you without a second thought.", (85, 85, 0, 5, 70, 10)),
        ("family-distant", "Distant family", "Fond of you, but you don't really know each other.", (40, 35, 0, 15, 20, 10)),
        ("family-estranged", "Estranged family", "Old hurt stands between you, and some love under it.", (35, 15, 0, 65, 15, 0)),
    ]),
    ("Friends", [
        ("stranger", "Strangers", "You have never met.", (0, 0, 0, 0, 0, 0)),
        ("acquaintance", "Acquaintances", "You know each other's names and get along.", (20, 20, 0, 0, 5, 0)),
        ("friend", "Friends", "Warm and easy with each other.", (55, 50, 0, 0, 35, 10)),
        ("friend-best", "Best friends", "Years together and few secrets.", (85, 80, 0, 0, 75, 10)),
    ]),
    ("Rivals and enemies", [
        ("rival-friendly", "Friendly rivals", "They like you, and want to beat you.", (45, 40, 0, 30, 20, 0)),
        ("rival", "Bitter rivals", "They know you well, and it rankles.", (15, 15, 0, 60, 5, 0)),
        ("antagonist", "Antagonist", "They stand in your way and don't trust you.", (5, 5, 0, 75, 0, 0)),
        ("enemy", "Sworn enemy", "No warmth, no trust, open hostility.", (0, 0, 0, 100, 0, 0)),
    ]),
    (ROMANCE, [
        ("crush", "Secret crush", "Drawn to you, and hasn't said so.", (45, 40, 50, 10, 25, 10)),
        ("flirting", "Flirting", "You both feel it; nothing has happened yet.", (50, 45, 60, 5, 35, 15)),
        ("dating", "Newly dating", "Together, and still finding out about each other.", (65, 55, 70, 5, 50, 30)),
        ("couple", "Committed couple", "In love, and sure of it.", (80, 75, 80, 5, 75, 80)),
        ("married", "Married for years", "You know each other by heart.", (90, 95, 75, 5, 90, 85)),
        ("exes", "Former lovers", "It ended badly, and it isn't quite over.", (40, 25, 50, 60, 30, 0)),
    ]),
]


def groups(romance: bool = True) -> list:
    """What is offered; `romance` off leaves that group out."""
    return [g for g in GROUPS if romance or g[0] != ROMANCE]


def values(preset_id: str) -> dict:
    """The six numbers of a preset, {} for an unknown one."""
    return next((dict(zip(AXES, nums)) for _, ps in GROUPS for pid, _, _, nums in ps if pid == preset_id), {})


def hint(preset_id: str) -> str:
    return next((text for _, ps in GROUPS for pid, _, text, _ in ps if pid == preset_id), "")


def matching(current: dict, romance: bool = True) -> str:
    """The offered preset these numbers are, "" for one's own."""
    now = tuple(float(current.get(k) or 0) for k in AXES)
    return next((pid for _, ps in groups(romance) for pid, _, _, nums in ps if nums == now), "")
