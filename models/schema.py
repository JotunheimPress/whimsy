"""Whimsy's data model: what the page and its mappings to narrative_engine work with.

Character cards follow the Character Card V2/V3 spec (the SillyTavern / Chub
ecosystem) so cards can be imported/exported losslessly. See services/card_io.py
for the PNG-embedded (tEXt `chara` / `ccv3`) import + export.
"""
from __future__ import annotations

from pydantic import BaseModel, Field, field_validator, model_validator
from typing import List, Optional, Dict, Any
import uuid
from datetime import datetime


def _uid() -> str:
    return str(uuid.uuid4())


def _now() -> str:
    return datetime.now().isoformat()


# How one opening message of a scenario is spoken and who sees it.
OPENING_KINDS = ("narrator", "char", "note_user", "note_ai")


class OpeningMessage(BaseModel):
    """One message of a scenario's opening scene (RelationshipPreset.opening).

    narrator  - a narration, as if Narrate wrote it
    char      - {{char}} speaks (replaces the card's greeting)
    note_user - a note only you see: shown in the chat, never sent to the model
    note_ai   - setup only the AI sees: kept as a pinned fact, never summarised away
    """
    kind: str = "narrator"
    text: str = ""

    @field_validator("kind")
    @classmethod
    def _known_kind(cls, v: str) -> str:
        if v not in OPENING_KINDS:
            raise ValueError(f"must be one of {', '.join(OPENING_KINDS)}")
        return v


class ScenarioStory(BaseModel):
    """What a scenario's story is about, for the storyteller (STORY_CIRCLE_PLAN.md). `need` is for the author alone."""
    want: str = Field("", max_length=300)
    need: str = Field("", max_length=300)
    question: str = Field("", max_length=300)


class RelationshipPreset(BaseModel):
    """A reusable scenario seed: context + starting relationship metrics for a new chat."""
    id: str = Field(default_factory=_uid)
    name: str = "New preset"
    description: str = ""
    character_id: str = ""               # optional pairing (suggested character)
    persona_id: str = ""                 # optional pairing (suggested persona)
    # context
    power_dynamic: float = 0.0           # -100 ({{user}} holds power) .. +100 (character does)
    social_acceptance: float = 50.0      # 0 taboo/stigmatized .. 100 accepted
    # starting relationship metrics (the character's genuine starting feelings)
    affection: float = 0.0
    trust: float = 0.0
    attraction: float = 0.0
    tension: float = 0.0
    emotional_intimacy: float = 0.0
    physical_willingness: float = 0.0
    scenario_note: str = ""              # optional opening/context line
    # The opening scene: used instead of scenario_note when it has any messages.
    opening: List[OpeningMessage] = []
    # World notes for chats started from this scenario, scanned beside the card's own
    # lorebook (same entry model and editor), so one character can live in several worlds.
    lore: List["LorebookEntry"] = []
    # The style its chats start in, "" = the card's default (see prompt_builder.card_writing).
    style: str = ""
    # Its own scene buttons, shown after the built-in and the card's ones in its chats:
    # [{label, direction, target, fill}] (whimsy_web.present.clean_beats).
    scene_beats: List[Dict[str, Any]] = []
    # Its own people (#28's [{name, relation, about}]), joined to the character's in its
    # chats; on a name both have, the scenario's version wins.
    people: List[Dict[str, Any]] = []
    # RPG campaigns (RPG_PLAN.md phase 3). A scenario may belong to a world and say where a
    # campaign starts. All optional: a plain scenario chat ignores them.
    world_id: str = ""                   # World.id
    start_date: str = ""                 # in-world date, free text ("1995-10-14", "late autumn")
    starts_on: str = ""                  # its day, ISO, in a world with dates; "" is the day the world starts
    timeline: List[Dict[str, Any]] = []  # this story's own events, beside the world's
    rules: str = ""                      # this story's own, after the world's
    narrator_guidance: str = ""
    writing_style: str = ""              # as a World's; this story's own comes before it
    writing_style_off: bool = False
    leaves_out: List[str] = []           # ids of the world's cast, lore and events this story does without
    start_location: str = ""
    cast: List[str] = []                 # card ids of the NPCs present at the start
    # Card ids of everyone in this storyline (#90): the cast at the start and anyone else
    # who belongs to it. Always holds `cast` (see _members_hold_cast), so files written
    # before it existed load with members = cast.
    members: List[str] = []
    initial_state: Dict[str, Any] = {}   # WorldState fields to start from (validated at campaign start)
    story: ScenarioStory = Field(default_factory=ScenarioStory)
    seed_id: str = ""                    # the id it had in an imported seed pack
    created_at: str = Field(default_factory=_now)
    updated_at: str = Field(default_factory=_now)

    @model_validator(mode="after")
    def _members_hold_cast(self):
        self.cast = list(dict.fromkeys(c for c in self.cast if c))
        self.members = list(dict.fromkeys([c for c in self.members if c] + self.cast))
        return self


# ---------------------------------------------------------------------------
# The signed-in account (main.Ctx.user; accounts are jp-auth's)
# ---------------------------------------------------------------------------
class User(BaseModel):
    """The signed-in jp-auth account as Whimsy holds it (whimsy_web.auth)."""
    id: str = Field(default_factory=_uid)
    username: str = ""
    role: str = "user"                   # "admin" | "user", from jp-auth's is_admin
    created_at: str = Field(default_factory=_now)


# ---------------------------------------------------------------------------
# Character Card V2/V3
# ---------------------------------------------------------------------------
# Who may see a lore entry by default (RPG_PLAN.md D5), least to most hidden.
LORE_VISIBILITY = ("public", "family", "restricted", "narrator", "undiscovered")


class LorebookEntry(BaseModel):
    """A character_book / world-info entry. Injected when a key matches recent chat."""
    keys: List[str] = []                 # trigger words
    content: str = ""                    # text injected into the prompt
    enabled: bool = True
    insertion_order: int = 100
    case_sensitive: bool = False
    name: str = ""
    priority: int = 10
    selective: bool = False              # requires a secondary key too
    secondary_keys: List[str] = []
    constant: bool = False               # always injected, no key needed
    position: str = "before_char"        # before_char | after_char
    min_stage: str = ""                  # gate: only injected at/above this relationship stage ("" = always)
    comment: str = ""
    # RPG campaigns (RPG_PLAN.md phase 3, D5). Not part of the V2 spec: card_io keeps them in
    # the entry's extensions.whimsy on export. `visibility` is the default; who may know an
    # entry is decided by CharacterKnowledge records, never by this label alone.
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    tags: List[str] = []
    visibility: str = "public"           # public | family | restricted | narrator | undiscovered
    access: List[str] = []               # card ids that know it from the start
    # A shared secret (SHARED_SECRETS_PLAN.md): `content` is the truth, `cover` what those who know it say instead,
    # `keys` the words that give it away. Always restricted, so a reader that doesn't know `guarded` hides it too.
    guarded: bool = False
    cover: str = ""
    # Phase 7: what another app wrote on the entry that Whimsy doesn't use, kept so it goes
    # back out on export: the source's own `extensions`, plus its unmapped top-level keys
    # under "_card" (a V2/V3 character_book) or "_st" (a SillyTavern World Info file).
    extensions: Dict[str, Any] = {}

    @field_validator("visibility", mode="before")
    @classmethod
    def _known_visibility(cls, v: Any) -> str:
        # An unknown label must not widen access: it reads as narrator-only.
        v = str(v or "public").strip().lower()
        return v if v in LORE_VISIBILITY else "narrator"

    @model_validator(mode="after")
    def _guarded_is_restricted(self) -> "LorebookEntry":
        if self.guarded:
            self.visibility = "restricted"
        return self


class CharacterBook(BaseModel):
    name: str = ""
    description: str = ""
    scan_depth: int = 4                  # how many recent messages to scan for keys
    token_budget: int = 512
    recursive_scanning: bool = False
    entries: List[LorebookEntry] = []
    extensions: Dict[str, Any] = {}


_OLD_SETTINGS_KEY = "pantheon"     # read only, to move older cards' settings (CharacterCard._settings_key)


class CharacterCard(BaseModel):
    """Character Card V2/V3 `data` object, plus local storage fields.

    Unknown keys are ignored (pydantic's default), so cards saved by the app before
    voice, the 3D avatar and assistant mode moved to companion-assistant (tts_voice,
    vrm, chat_mode, wake_word, …), or before expression sprites were removed
    (expressions, expr_*, portrait_source), still load; they lose those keys on the
    next save."""
    # --- local storage (not part of the card spec) ---
    id: str = Field(default_factory=_uid)
    image: Optional[str] = None          # base64 PNG portrait (the card art)
    appearance: str = ""                 # how they look, in a line or two
    power_dynamic: float = 0.0           # -100 ({{user}} holds power) .. +100 (character holds power); |value| = caution
    social_acceptance: float = 50.0      # 0 taboo/stigmatized .. 100 fully accepted (default context)
    created_at: str = Field(default_factory=_now)
    updated_at: str = Field(default_factory=_now)

    # --- Character Card V2 spec fields ---
    name: str = "Companion"
    description: str = ""                 # persistent character definition
    personality: str = ""                # short personality summary
    scenario: str = ""                   # current situation / setting
    first_mes: str = ""                  # opening greeting
    mes_example: str = ""                 # example dialogue (<START> blocks)
    creator_notes: str = ""
    system_prompt: str = ""              # overrides default system prompt if set
    # Pronouns used when the app writes ABOUT the character — the relationship
    # descriptor and boundary note. "she/her" | "he/him" | "they/them", or a custom
    # "subject/object/possessive". Blank keeps she/her, which is what every card
    # written before this field existed was silently getting.
    pronouns: str = ""
    post_history_instructions: str = ""  # injected after chat history (jailbreak/UJB)
    alternate_greetings: List[str] = []
    tags: List[str] = []
    creator: str = ""
    character_version: str = ""
    character_book: Optional[CharacterBook] = None
    extensions: Dict[str, Any] = {}

    # --- V3 additions ---
    nickname: str = ""
    group_only_greetings: List[str] = []

    @model_validator(mode="before")
    @classmethod
    def _settings_key(cls, data: Any) -> Any:
        """Cards made before 2026-12-10 keep Whimsy's own settings (reply length, people, scene
        buttons, starters, import source) under the app's earlier extension key. They move into
        `extensions.whimsy`, beside the RPG fields (services/npc.py); a field already there wins."""
        if not isinstance(data, dict) or not isinstance(data.get("extensions"), dict):
            return data
        ext = dict(data["extensions"])
        if _OLD_SETTINGS_KEY not in ext:
            return data
        old = ext.pop(_OLD_SETTINGS_KEY)
        if isinstance(old, dict):
            mine = ext.get("whimsy") if isinstance(ext.get("whimsy"), dict) else {}
            ext["whimsy"] = {**old, **mine}
        return {**data, "extensions": ext}

    @model_validator(mode="before")
    @classmethod
    def _sprite_portrait(cls, data: Any) -> Any:
        """Expression sprites are gone (2026-11-16). A card whose picture was a sprite
        keeps it: the sprite it showed becomes its portrait, then the sprites
        (`expressions`, `expr_*`, `portrait_source`, `portrait_sprite`) are dropped
        like any unknown key, on the next save.

        The sprite it showed: the one picked as its profile picture
        (`portrait_source: "sprite"`, which hid any upload), else, with no upload,
        the neutral one, else any."""
        if not isinstance(data, dict):
            return data
        sprites = data.get("expressions")
        if not isinstance(sprites, dict) or not sprites:
            return data
        picked = sprites.get(data.get("portrait_sprite") or "neutral") or sprites.get("neutral")
        if data.get("portrait_source") == "sprite" and picked:
            return {**data, "image": picked}
        if not data.get("image"):
            return {**data, "image": picked or next(iter(sprites.values()), None)}
        return data


# ---------------------------------------------------------------------------
# Persona ({{user}}) — who the human is in the conversation
# ---------------------------------------------------------------------------
class PersonaSecret(BaseModel):
    """Something true about {{user}} that the story keeps hidden. Only the narrator's
    prompt carries it, as a hint never to reveal; her prompt, suggestions and drafts don't."""
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    text: str = ""


class PersonaControl(BaseModel):
    """What the AI may write for {{user}}. All off (the default) is the rule Whimsy always
    had: {{user}}'s actions, words and thoughts are the player's alone."""
    actions: bool = False
    dialogue: bool = False
    thoughts: bool = False


class Persona(BaseModel):
    # Bump with a migration when a field changes meaning; new optional fields don't need one.
    schema_version: int = 1
    id: str = Field(default_factory=_uid)
    name: str = "User"
    title: str = ""                      # role/title, e.g. "Ship Captain"
    # How the characters and the narrator refer to you: "she/her", "he/him", "they/them" or
    # a custom set. Blank adds nothing (the prompt then names you only by name).
    pronouns: str = ""
    description: str = ""
    background: str = ""
    # One line on how you look, so every description of you matches (her prompt and the
    # narrator's "About" line). Blank adds nothing.
    appearance: str = ""
    # How you write ("first person, present tense, terse and wry"): Write for me follows it
    # instead of guessing from your earlier messages. Blank keeps the guessing.
    writing_style: str = ""
    # Who {{user}} is, beyond the description (2026-11-09, RPG_PLAN phase 2). Free text, so
    # "17, or 18 by spring" is a valid age. Traits describe {{user}}; they never decide
    # for the player (about_user says so).
    age: str = ""
    origin: str = ""
    family: str = ""
    personality: str = ""
    abilities: str = ""
    limitations: str = ""
    secrets: List[PersonaSecret] = []
    control: PersonaControl = Field(default_factory=PersonaControl)
    # Guard my character starts ticked in this persona's new chats.
    guard: bool = False
    # Fields an imported file had that Whimsy doesn't use, kept for the next export.
    extra: Dict[str, Any] = {}
    image: Optional[str] = None
    # The card they were made from, "" for none: narrative_engine keeps it out of a story they are played in
    # (services/adopt.py).
    template_id: str = ""
    is_default: bool = False


# RelationshipPreset.lore names LorebookEntry, defined after it.
RelationshipPreset.model_rebuild()


# ---------------------------------------------------------------------------
# Worlds (RPG_PLAN.md phase 3) and Create with AI's interviews
# ---------------------------------------------------------------------------
RELATIONSHIP_MODES = ("qualitative", "numeric")   # D3: notes by default, the engine per world


class World(BaseModel):
    """A setting shared by campaigns: rules, narrator guidance, a lorebook and a cast.

    Canon: a campaign reads it and never writes it (D6)."""
    schema_version: int = 1
    id: str = Field(default_factory=_uid)
    seed_id: str = ""                    # the id it had in an imported seed pack
    kind: str = "world"                  # or "setting": what holds in every era, not played in
    builds_on: str = ""                  # the setting this world is one era of (its id)
    starts: str = ""                     # its first and last day, ISO, or ""
    ends: str = ""
    timeline: List[Dict[str, Any]] = []  # an era's events, as narrative_engine's TimelineEvent
    name: str = "New world"
    description: str = ""
    rules: str = ""                      # how the world works (magic, limits, tone)
    narrator_guidance: str = ""          # how to narrate it
    writing_style: str = ""              # how the sentences read: a rule to the AI (ui/writing_style.py)
    writing_style_off: bool = False      # not used: nobody here has read and accepted it yet
    lore: List[LorebookEntry] = []
    cast: List[str] = []                 # card ids of the world's characters
    relationship_mode: str = "qualitative"
    extra: Dict[str, Any] = {}           # imported keys Whimsy doesn't use, kept for export
    created_at: str = Field(default_factory=_now)
    updated_at: str = Field(default_factory=_now)

    @field_validator("relationship_mode", mode="before")
    @classmethod
    def _known_mode(cls, v: Any) -> str:
        v = str(v or "qualitative").strip().lower()
        return v if v in RELATIONSHIP_MODES else "qualitative"


def _one_of(allowed: tuple, default: str):
    def check(cls, v: Any) -> str:
        v = str(v or default).strip().lower()
        if v not in allowed:
            raise ValueError(f"must be one of {', '.join(allowed)}")
        return v
    return classmethod(check)


ASPECT_STATUSES = ("open", "yours", "ai", "source", "skipped")
INTERVIEW_STATUSES = ("asking", "offered", "generated", "imported")


class Aspect(BaseModel):
    """One thing a creator asks about. `shape`: text, a list of short items, or one of
    `choices`. Required aspects are asked first; optional ones only when the user goes deeper."""
    key: str
    label: str
    hint: str = ""                       # what to find out, for the question prompt
    required: bool = True
    shape: str = "text"
    choices: List[str] = []
    max_chars: int = 600                 # per text value, or per list item
    max_items: int = 12
    step: str = ""                       # the screen it is on, for a kind filled in step by step (creator_story)
    told: bool = True                    # False: a choice or an id the AI is never shown, nor asked for


class AspectState(BaseModel):
    """Where an aspect stands: open, answered by the user (yours), filled by the AI (ai),
    taken from the sources (source) or skipped. `value` follows the aspect's shape."""
    status: str = "open"
    value: Any = None
    note: str = ""                       # e.g. which source it came from

    _status = field_validator("status", mode="before")(_one_of(ASPECT_STATUSES, "open"))


class InterviewTurn(BaseModel):
    role: str                            # "ai" | "you"
    text: str
    options: List[str] = []              # suggested answers (an AI question)
    aspect: str = ""                     # the aspect a question is about
    at: str = Field(default_factory=_now)


class InterviewSource(BaseModel):
    """A document the user gave the AI to consider. Its text is kept beside the interview
    (creators/<id>/sources/<source id>.txt); `notes` is the digest: aspect key -> what it says."""
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:10])
    name: str
    chars: int = 0
    notes: Dict[str, List[str]] = {}
    digested: bool = False
    error: str = ""


class Interview(BaseModel):
    """One Create with AI interview (#62). Stored in data/u/<uid>/creators/<id>.json."""
    schema_version: int = 1
    id: str = Field(default_factory=_uid)
    kind: str
    title: str = ""
    status: str = "asking"
    aspects: Dict[str, AspectState] = {}
    turns: List[InterviewTurn] = []
    sources: List[InterviewSource] = []
    current: str = ""                    # the aspect the last question was about
    deeper: bool = False                 # the user chose to go through the optional aspects
    result: Dict[str, Any] = {}          # generate: files + dry-run report; import: what was made
    # Where it belongs (#63): {"world_id", "about"}. `about` (the world's rules, cast and lore
    # titles) goes into every prompt, so a character can be made to fit the world.
    context: Dict[str, Any] = {}
    # A step still running in the background ("Reading amber.txt"); "" when idle. The page
    # shows it and checks back, so a step outlives a dropped stream (2026-11-12).
    working: str = ""
    created_at: str = Field(default_factory=_now)
    updated_at: str = Field(default_factory=_now)

    _status = field_validator("status", mode="before")(_one_of(INTERVIEW_STATUSES, "asking"))


class InterviewStart(BaseModel):
    kind: str
    title: str = ""
    world_id: str = ""                   # make it for this world (its cast and lore are known)


class InterviewAnswer(BaseModel):
    """An answer to the current question. `action`: answer (the text), decide (You decide),
    skip, deeper (go through the optional aspects), or generate (stop asking)."""
    text: str = ""
    action: str = "answer"


class InterviewEdit(BaseModel):
    """A hand edit of one aspect's value from the draft panel; it becomes the user's own."""
    value: Any = None


class InterviewSourceUpload(BaseModel):
    name: str
    data_b64: str                        # the file's bytes, base64
    step: str = ""                       # fill only this step from it (a kind with steps)


class InterviewIdea(BaseModel):
    """One of the AI's ideas for a step, picked: its values are kept as the AI's."""
    values: Dict[str, Any] = {}
