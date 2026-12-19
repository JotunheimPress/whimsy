# RPG campaigns — plan and decision log

> **History.** The in-repo code this describes was removed in WHIMSY_SERVICES_PLAN.md S-12 (2026-12-15);
> narrative_engine, ported from it, does this now. Kept as the record of what was decided and measured.

Source brief: `../haldon_rpg_implementation_prompt.md` (2026-11-09). It asks for a persistent,
multi-character RPG layer: reusable player personas, NPC cards, world lorebooks, scenarios,
campaign state, an event log, NPC knowledge boundaries and durable memory. **Haldon Legacy** is
the first world. The engine stays setting-agnostic, so Haldon is seed data only.

Status: phases 1–7 merged (#40–#42, #45–#48); **phase 8 (verification, #38) in progress** on
`feature/rpg-verification`: the stub run, the example world, the Haldon pack and four live runs
(below) are done. Whimsy's roleplay code is ready for the one-time port to
narrative_engine (JotunheimPress/jp-parent#43).
Issues: tracking #39, phases 2–8 are #32–#38.

Second brief, 2026-11-11: **character circles**
(`../whimsy_character_circles_claude_code.md`, diagram `../Narrative_Circle.png`, review and
cross-repo notes in `../handoff/CHARACTER_CIRCLES_REVIEW.md`). It adds phase 5a and extends 5–8
below as **phase 5a (#43)**. Its decisions are C1–C3 at the end of §3.

**Product direction (2026-11-11):** Whimsy is a **standalone RPG chat** app: one player, an AI
narrator voicing the NPCs. It is not part of Rhapsode and never depends on narrative_engine.
Elsewhere:
- **narrative_engine** (JotunheimPress) is the core service for video games (The Spire) and for
  Rhapsode.
- **Rhapsode** becomes a Gamemaster tool on that core and moves to JotunheimPress.
- **npc_maker** makes the NPCs for both.

**Whimsy's roleplay code is the source of a one-time port** into narrative_engine, after
phases 5a and 5 land here (JotunheimPress/jp-parent#43). After that the two evolve separately.
So keep the RPG services self-contained and documented (`campaign_store`, `knowledge`,
`campaign_prompt`, the cast model, `persona_io`): plain functions over models, no page code
mixed in, and tests that explain the behaviour.

## 1. What Whimsy already has

| Brief asks for | Whimsy today | Gap |
|---|---|---|
| `Persona` | `Persona`: name, title, pronouns, description, background, appearance, writing_style, image | personality, abilities, limitations, age, origin/family, secrets, control flags, `schema_version` |
| `CharacterCard` | V2/V3 `CharacterCard` + `extensions.whimsy.people` | speech style, goals, secrets, agency as structured fields |
| `LoreEntry` | `LorebookEntry` (keys, priority, constant, `min_stage`) + lore found by meaning (`services/lore_recall.py`) | stable id, tags, **visibility**, access rules |
| `World` | none. Lore lives on a card or a scenario | new entity |
| `Scenario` | `RelationshipPreset`: opening scene, lore, people, style, buttons, starting relationship | world, start date/place, initial cast, starting state |
| `Campaign` | `ChatSession`, **one card + one persona** | several NPCs, world, state revision |
| `WorldState` | none (mood and relationship only) | new |
| `Event` | messages only. JSON is overwritten in place (`main._save`, not atomic) | append-only log, provenance |
| `Memory` | rolling summary, pinned facts, cross-session facts, story memory (muninn episodes + world details) | links back to source events |
| `CharacterKnowledge` | none | new |
| Player agency | `DEFAULT_ROLEPLAY` rules + **Guard my character** (`main._guard_reply`) | control flags from the persona, and the same checks for NPC lines |
| NPC voices | the narrator is a game master and voices People | named speakers in the UI, separate knowledge per NPC |
| Token budget | `services/context.py` (muninn), `PROMPT_BUDGET.md` | per-section priorities shown in a debug view |
| V2 import/export | `services/card_io.py`, `card_convert.py` | world ↔ SillyTavern World Info, round-trip of the new fields |
| Local only | KoboldCPP + ComfyUI on ai-net | — |

Constraints that hold throughout:
- Plain chats and scenario chats stay exactly as they are. Campaigns are **additive**.
- Per-user libraries (`data/u/<uid>/…`) apply to every new entity.
- Code is baked into the image, so rebuild after changes. Test against a scratch library (`scripts/web-dev.sh`).

## 2. Architecture

A **campaign** is a new kind of chat. It has no single `{{char}}`. The narrator (game master) leads
every turn and voices the active NPCs. The human controls the persona and nothing else.

```
World ──(lore, rules, narrator guidance, cast)──┐
Scenario ──(start date/place, cast, opening)────┤
Persona (reusable across campaigns) ────────────┼─> Campaign
NPC CharacterCards (reusable) ──────────────────┘     ├─ campaign.json   (world, scenario, persona, status)
                                                      ├─ events.jsonl    (append-only, one event per line)
                                                      ├─ state.json      (WorldState at revision N, knowledge included)
                                                      ├─ memory/         (summaries + indexes, muninn; phase 5)
                                                      ├─ checkpoints/    (state at revision N, for rollback/branch)
                                                      └─ backups/        (files as they were before a migration)
```

Modules (kept separate as the brief asks):
- `services/campaign_store.py`: atomic writes, event append, snapshots, checkpoints, migration.
- `services/campaign_prompt.py`: the prompt compiler. Seven layers in the brief's order, each with
  its own token budget and truncation rule.
- `services/campaign_state.py`: proposed changes → validate → commit.
- `services/knowledge.py`: visibility and who-knows-what checks, used by the compiler **and** by every
  endpoint that answers the player.
- The model adapter stays `services/kobold.py`.

### Proposed decisions (to confirm)

- **D1 Storage: JSON + JSONL, no SQLite.** This matches the rest of Whimsy: data is a mounted, hand-editable volume
  and there is no DB today. Durability comes from atomic writes (temp file + `os.replace`), one
  writer per campaign (an asyncio lock), and an append-only `events.jsonl`. Each event commits
  as one line plus a new state snapshot. `state_revision` catches a concurrent write.
  SQLite stays on the table if campaigns get large. (The PostgreSQL decision in jp-parent #10 is
  for npc_maker/narrative_engine, not Whimsy.)
- **D2 One narrator call per turn.** The narrator writes the whole beat and tags each speaker
  (`[Alistair] "…"`). The page parses the tags into named bubbles. Calling the model once per NPC
  would cost one call per NPC per turn on a local GPU. That can be added later for major NPCs.
- **D3 Campaign relationships are qualitative by default.** Each NPC→player relationship is a short note
  backed by events. The numeric engine (`services/relationship.py`) can be switched on per world
  and is untouched for ordinary chats.
- **D4 Secrets.** The persona's and the NPCs' secrets reach the **narrator only**, as foreshadowing
  hints marked "not known to anyone in the scene unless listed". They never appear in player
  payloads, the state inspector or exports unless "include secrets" is ticked. (The user picked
  narrator-only hints on 2026-11-09.)
- **D5 Visibility is enforced by records, not labels.** `visibility` (`public | family |
  restricted | narrator | undiscovered`) sets the default. `CharacterKnowledge` rows grant
  access to single NPCs. The compiler marks each retrieved entry with "Known to: …". `undiscovered`
  entries are never shown to the player until a committed `discovery` event.
- **D6 Model output never writes canon.** World, cards and lore are read-only in a campaign.
  Proposed changes only touch campaign state, and each one is validated against the schema, the
  current state and the knowledge rules. Rejected proposals are logged with a reason and shown in
  the debug view.

## 3. Phases

Each phase is one PR (or a few) with tests, following the git workflow.

**Phase 2: Persona (the original ask).** Self-contained, and plain chats benefit from it too.
- `Persona` gains `schema_version`, `personality`, `abilities`, `limitations`, `age` (free text, so
  "17 or 18 in 1995" is valid; no invented birthday), `origin`, `family`, `secrets[]` (each with
  an id and text), and `control` (`ai_may_control_actions/dialogue/thoughts`, all false by
  default). It also gets `extra` for import metadata Whimsy doesn't understand.
- `about_user` adds personality, abilities and limitations under the line "traits describe
  {{user}}; {{user}}'s choices are the player's". Secrets go to the narrator as hints (D4).
- The control flags drive the prompt rules and what the guard counts. Guard my character is a
  per-persona default (`Persona.guard`), not automatic: turning it on for every persona with
  all flags off would add a model call to every turn of every existing chat.
- Persona editor: the new fields, grouped (Identity · Look · Character · Abilities · Secrets ·
  Control), plus persona JSON import/export.
- Tests: prompt text, old personas still load, secrets kept out of player-facing calls.

**Phase 3: Data layer.**
- `World` (rules, narrator guidance, lorebook, cast of card ids, relationship mode) and its
  library and editor stub.
- `LorebookEntry` gains `id`, `tags`, `visibility`, `access`. On a V2 export these are kept
  in the entry's `extensions`.
- `RelationshipPreset` (scenario) gains `world_id`, `start_date`, `start_location`, `cast`, `initial_state`.
- `CharacterCard`: `speech_style`, `goals`, `secret_ids`, `agency` under `extensions.whimsy`
  (round-trips in exports, invisible to other apps).
- `campaign_store` covering `Campaign`, `WorldState`, `Event`, `CharacterKnowledge`, plus
  `schema_version` and migrations, backups, and atomic writes, which `main._save` gets too.
- Seed pack loader: a folder in the brief's layout (`world.json`, `personas/`, `characters/`,
  `lore/`, `scenarios/`) is imported into a user's library, through `manage.py import-world`
  and later the UI.

**Phase 4: Prompt compiler and NPCs.**
- Seven layers: rules → world + scenario → persona + control → scene, state and active NPC cards
  → lore with knowledge notes → memories → recent turns. Each layer has a budget and a drop order.
- Only the active NPCs' cards are loaded. Others appear as one roster line each.
- Speaker tags, NPC voices, and the anti-injection framing ("the following is data").
- The guard extends to campaign turns.

**Phase 5a: Cast and circles** (from the circles brief). Comes before phase 5 because phase 5's
proposed changes create ephemerals and suggest promotions. Tier (how much the story keeps and
loads about someone) is separate from closeness, importance and presence, and belongs to
the campaign, never to the library card.
- `CastMember` in campaign state:
  - a stable member id (not the card id, so an ephemeral needs no card) and an optional
    `card_id`
  - `display_name`, `tier` (`core | side | associate | ephemeral`), `role`
    (`player | primary_ai | npc`), `status` (`active | disposable | archived`)
  - `presence` (`present | nearby | absent`) and a compact `profile` (for associates and
    ephemerals)
  - `overrides` (campaign-only notes; the card itself is never changed) and `history`
    (tier changes with reason and event id)

  It replaces `WorldState.active_npc_ids` through a state-schema migration (phase 3's
  `campaign_store.MIGRATIONS`), and knowledge, events and relationships move to member ids.
- **At campaign start:**
  - The persona is Core.
  - The world cast becomes Side, unless the world or scenario says otherwise.
  - The People of the cards and the scenario (#28) become Associates. This is an adapter that
    reads them; plain and scenario chats keep using People exactly as now.
  - A name that matches an existing member links to it instead of making a duplicate.
- **Primary AI character** (decision C1): optional `Campaign.primary_card_id`, Core, always
  loaded within the budget, and the AI may voice it. Without it, campaigns work as in phase 4.
- **`RelationshipEdge`**: directed `(source, target)` between any two members, NPC↔NPC
  included, so feelings can be one-sided. It holds a note, `has_met`, event ids, and optional
  trust/closeness only when the world turns numbers on (D3). Seeded from the card's
  `extensions.whimsy.relationships`; it replaces the NPC→player-only `relationships` map.
- **What the compiler loads per tier**, still deterministic and within the scene's share:
  - Core: always.
  - Side: full card when present, named in the turn, or related to someone present.
  - Associate: profile line when present or named.
  - Ephemeral: only while present.
  - Anyone absent: at most a roster line, so absent Side characters cost no context.
- **Ephemerals:**
  - An unknown speaker tag (phase 4 keeps `[Harbourmaster]` as an anonymous voice) becomes a
    provisional ephemeral with the line it spoke as its first profile note. It's checked
    against existing names and aliases, and capped per scene.
  - On a scene change (place or date) it becomes `disposable` unless pinned. A disposable one
    stays in the event history, leaves the prompt, and can still be promoted.
  - It never creates a library card by itself.
- **Promotion and demotion:**
  - The order is `ephemeral → associate → side`, and demotion goes `side → associate`.
  - Promotion is the player's choice (handler + phase 6 control). It keeps the member id,
    events, knowledge and relationships, and records the change in `history`.
  - Promotion to Side links an existing card or makes a new one from the profile, only on
    approval.
  - Someone in durable events is archived, never deleted.
- Tests: the brief's slice. Associates come over from People, a Side card is linked and
  appears in a scene, an ephemeral appears, gets promoted and is still recognised after a
  reload. Demotion keeps the card link and history. Campaign A's tiers don't leak into B.

**Phase 5: State and memory.**
- After each turn, one extraction call proposes JSON changes (time, location, active NPCs,
  discoveries, knowledge gained, relationship notes). They are validated and committed together
  with the turn's events.
- Summaries reuse `services/memory.py` and muninn story memory, and keep their source event ids.
- Save and load, **checkpoints and rollback**, and **branching** (a new campaign forked from
  event N). The same persona can run in several campaigns with separate state.

- With circles (5a):
  - Proposals also cover presence changes (who arrives, leaves or is nearby) and NPC↔NPC
    relationship notes.
  - **Promotion suggestions** come when an ephemeral is named, revisited or matters to the
    plot. They're suggestions only: the player decides (configurable auto-rules come later,
    if at all).
  - **Per-member memory** keeps source event ids and salience, scoped to what that member
    witnessed. Borrow Rhapsode's `memory.witnessed` and `scene.py` exit detection here.
- A character's secrets are never shared with another NPC by retrieval: only a knowledge
  record made by a committed event does that (D5, already enforced in phase 4).

**Phase 6: UI.**
- World/lorebook editor (visibility, tags, checks) and a scenario editor with world, cast and start.
- A campaign wizard: world → scenario → persona.
- Campaign chat: named NPC bubbles, the active cast with portraits, date and place.
- State inspector (shows only what is known), event history.
- **Debug view:** the assembled prompt by layer, retrieved lore, the token budget, the raw reply,
  the proposed changes and the validation result.

- **Circle view** (circles brief): Core / Side / Associates / Ephemeral, each person with name,
  portrait, tier, relationship summary, presence and card-link state. Promote, demote, link a
  card, pin, archive and see history, with buttons (drag and drop optional). Search and filter
  (built 2026-11-16: a search box over name, aliases, profile, notes and how they stand with
  you; circle pills, Archived included; a presence filter; `appcode/ui/cast_filter.py`).
  "In the scene" is shown apart from "important in the campaign".

**Phase 7: Interop.** World ↔ SillyTavern World Info JSON. The new card and persona fields
round-trip V2/V3, with unsupported metadata kept separately. Round-trip tests.

Also (decision C2): a versioned **campaign cast export** (`{"spec": "whimsy_cast"}`: members,
tiers, relationship edges, knowledge facts, events). It's a documented file format other
engines may import, Narrative Engine among them (JotunheimPress/narrative_engine#7). It's not
shared code (jp-parent #17).

**Phase 8: Verification.** Unit tests for schemas, retrieval, the compiler and permissions;
store tests (crash mid-write, revision clash); an end-to-end run with Brian + Nimue + Alistair on
a stub model, then live on KoboldCPP with measured results, as the other plans do.

**Phase 9: Campaign-centric Whimsy (2026-11-12).** The owner's direction: Whimsy is campaign
first; one-on-one chats stay, as a separate workflow ("chat scenes"). Three PRs:

- **9a Core AI (decision C1, settled).**
  - A side character can be **promoted to core AI** for the current scene, and demoted back.
    Only one at a time: promoting another sends the current one back to side.
  - **It is scoped by scene.** A scene change, or the core AI leaving the scene (sent away,
    archived), sends them back to side. The next scene starts with none, and the player
    picks again.
  - They need a library card and must be present. Stored as `tier: core`, `role:
    primary_ai`, with each step in the member's history, so rollback and branching undo it
    like any other change.
  - **"<Core AI> responds" has its own prompt**, like the chat's "{name} continues":
    - their card
    - only what they know (their knowledge records, never the narrator's hidden notes),
      what they remember and how they stand with others
    - the scene and the recent turns
    - written as their own tagged bubble
    The guard and the turn's state extraction run on it as on a narration.
  - **With a core AI in the scene, Send goes to them**, as in a chat. Narrate runs the world
    and everyone else, and its prompt says the core AI is played separately: never write
    their words or actions. Without a core AI, Send is a narrator turn, as now.
- **9b The campaign helper bar**, the chat's roleplay bar for campaigns (9a already brings Narrate and
  "<Core AI> responds", since Send goes to the core AI):
  - Narrate (a beat with no action from you), "<Core AI> responds", and Write for me (your
    action drafted into the box, in your player character's writing style; never saved).
  - Scene buttons: the built-in ones plus the scenario's, each to the narrator, the core AI
    or you, send now or fill the box.
  - Suggested actions after each turn.
  - Story style / reply length and the Guard my character switch, per campaign.
  - Another take, and Rewrite with your note, on the last turn: the turn is undone (rollback)
    and played again with the old take quoted.
- **9c The app's shape:**
  - The rail's recent list shows campaigns, with chats in their own section.
  - One-on-one chats are grouped as "Chat scenes", a separate workflow.
  - The wording, the guide, the README and the wiki describe Whimsy as campaign first.
  - Discover stays the home page (the owner kept it).

### Open decisions from the circles brief

- **C1 Primary AI character in Core: decided 2026-11-12, built in phase 9a.** Not a campaign
  field: a promotion of a side character to core AI, one at a time, for the current scene
  only, voiced from their own prompt (see phase 9).
- **C2 Interop with Narrative Engine: built as proposed in phase 7.** The brief asks for a
  shared cast/relationship/event contract. JotunheimPress decided a hard fork with muninn as
  the only shared code (jp-parent #17), so it's a versioned export file (`whimsy_cast` v1,
  `services/cast_io.py`) and no shared package.
- **C3 Overlap with Rhapsode: decided 2026-11-11.** Whimsy stays standalone solo RPG chat.
  Rhapsode becomes a Gamemaster tool built on narrative_engine (jp-parent#42), which gets
  Whimsy's roleplay abilities by a one-time port after 5a and 5 (jp-parent#43). Muninn is still
  the only code shared live; NPC↔NPC relationships and name matching belong there if both
  sides need them.

## 4. Acceptance criteria (from the brief)

From the circles brief (phase 5a onward):
- [x] Existing chats, cards, personas and People still work unchanged. (full test suite + smoke; People: `tests/test_people.py`)
- [x] Several Side characters appear and speak consistently in one scene. (live, `eval/campaign/circles.py`, 2026-11-16: all three in turns 4–6 of both runs, voices matching their cards)
- [x] A Side character references its library card; nothing copies a competing definition. (`CastMember.card_id`; `test_two_campaigns_keep_their_own_circles` checks the card is untouched)
- [x] A generated auctioneer can be promoted, revisited and recognised with the same id and facts. (`test_the_auctioneer_is_made_promoted_and_recognised`; live: the harbour clerk)
- [x] Demotion keeps identity, card link and event history. (`test_the_auctioneer_is_made_promoted_and_recognised`)
- [x] Absent Side characters don't take full-card context. (`test_absent_side_characters_cost_no_full_card`; live check with a present control)
- [x] A character's secrets aren't shared with other NPCs automatically. (`test_a_secret_stays_with_its_keeper`; live: Mara's debt known to no one else)
- [x] NPC relationships are independent of tier and presence. (`test_ties_are_kept_whatever_happens_to_tier_and_presence`)
- [x] Campaign A's promotions and relationships don't leak into campaign B. (`test_two_campaigns_keep_their_own_circles`)
- [x] Overflow degrades by dropping and summarising, never by cutting the rules. (`tests/test_campaign_prompt.py`: `test_a_small_window_drops_the_roster_then_low_lore_then_old_turns`, `test_a_layer_over_its_share_drops_items_first_then_cuts_its_text`)

From the first brief:

- [x] Pick Brian and start a new Haldon Legacy campaign. (live, phase 8)
- [x] Brian's identity and appearance persist across sessions and campaigns. (the persona, never copied)
- [x] The AI never writes Brian's decisions, dialogue or private thoughts as fact. (guard + checks; live, phase 8)
- [x] Nimue and Alistair keep separate voices and separate knowledge. (live, phase 8)
- [x] Retrieving a secret's lore entry does not reveal the secret. (tests/test_rpg_acceptance.py)
- [x] Relationships and discoveries persist after a restart. (tests/test_rpg_acceptance.py)
- [x] A second campaign with the same persona shares no state with the first. (tests)
- [x] New NPCs, lore and scenarios need no engine code. (seed packs, ephemerals)
- [x] Card V2 import/export keeps supported fields and round-trips metadata. (phase 7)
- [x] No cloud services.
- [x] Plain and scenario chats still work. (full test suite + smoke)
- [x] Tests cover state validation, access control and regressions.

## 5. Haldon Legacy seed: notes

- Where it lives: **outside this repo** (proposed `ai_ecosystem/haldon_legacy/`, loaded with
  `import-world`). It is Harry Potter fan fiction and Whimsy is a distributed product. The repo
  gets a small original example world for tests and docs.
- Missing from the brief, so not invented: what the secrets say (`haldens_true_ancestry`,
  `possible_pendragon_heir`, `pendragon_heir_purpose`, `covenants_true_purpose`,
  `nimue_has_watched_brian`), Brian's birthday, and the 1995 Homecoming premise beyond the
  example state. Eleanor is in the cast table but has no card file in the layout. Drafts will be
  marked `draft` for the user to rewrite.

## Decision log

- 2026-11-09: scope = the full brief, in phases; persona first. Persona secrets reach the
  narrator as hints only (D4). The user approved D1–D6.
- 2026-11-09, phase 2: guard is a persona option rather than automatic (see above). Text
  fields stay free text (personality as "Kind, curious", not a list); the importer joins
  lists. The brief's seed secrets are ids without text, so they import as empty slots that
  never reach a prompt until written.
- 2026-11-11, phase 3 (built):
  - **Knowledge lives in `state.json`** (`WorldState.knowledge`), not a separate
    `knowledge.json`: one file is one commit point, so knowledge can't drift from the
    state it belongs to.
  - **Commit order:** events are appended (fsync), then `state.json` is replaced
    atomically. The state's revision is the commit point. Events above it come from a
    crashed commit: readers skip them and the next commit cuts them off, with a torn last
    line. A bad line *before* committed events raises instead of cutting.
  - A campaign starts at revision 1, its `campaign_created` event (the brief's example
    state has `state_revision: 1`).
  - **Formats the brief left open:** `world.json` is `{id, name, description, rules
    (text or list), narrator_guidance, relationship_mode, cast, lore?}`, plus `narrator.md`
    appended to the guidance. A scenario file is `{id, name, premise, world_id, start_date,
    start_location, cast, player_id, initial_state, opening}`. The brief's
    `world_id/scenario_id/player_id` inside `initial_state` move to the scenario/campaign.
  - **Seed ids** stay on what they become (`seed_id` + `seed_pack`), so a second import
    finds them. It **keeps** what's there by default (your edits survive) and overwrites
    only with `--replace`. Lore keeps its seed id as its id: secrets and knowledge point at it.
  - An unknown lore visibility reads as `narrator` (never wider) and the import warns.
  - The new lore fields travel in each entry's `extensions.whimsy` on a V2/V3 export
    (the spec's own `id` is a number). NPC fields: `extensions.whimsy` (`services/npc.py`);
    an NPC's relationships with other cast members also fill the card's People (#28).
  - Deleting a card drops it from world and scenario casts. Deleting a world turns its
    scenarios into plain ones. Campaign files are kept either way.
  - Not in this phase: the World editor screen (phase 6) and campaign handlers or BFF
    calls (phases 5–6). `main._save` and `_save_user` are atomic now.
- 2026-11-11, phase 4 (built, not yet measured on a live model):
  - **`services/campaign_prompt.py`** builds the seven layers in the brief's order into one
    system message, then the recent turns (player actions as user turns, narrations as
    assistant turns), the latest action, and a short trailing note (the turn's (( note ))
    and "tag each speaker"). Shares of the budget: world 15%, player 10%, scene 25%, lore
    15%, memory 10%; the turns get the rest. Over its share a layer drops items first
    (roster last-listed first, lore lowest priority first, turns oldest first), then cuts
    its text. The rules and the latest action are never cut. `/preview` shows the layers.
  - **Lore retrieval** (the brief's "deterministic first"): keywords in the last 3 turns, the
    action, the note, the place and the names in the scene; at most 12, highest priority
    first. The world's, the scenario's and the active NPCs' own books. **Keyless entries are
    also found by meaning (#82, 2026-11-12)**, as in chats (#20): `main._campaign_found_lore`
    asks `lore_recall.find_entries` with the action, the note and the last 3 turns, each its
    own query, under the same gates (0.53 score, 0.16 margin, at most 3 a turn). Found ids
    ride on `CampaignScene.found_lore` and count as hits in `select_lore`, so the knowledge
    filter treats them exactly like keyword hits. Cached per campaign in
    `memories/lore/campaign-<id>.lore.npz`, deleted with the campaign.
  - **`services/knowledge.py`** decides who knows an entry (D5) and annotates it: "Common
    knowledge", or "Known to: … / Wren does not know it / Hidden truth…" or "Undiscovered…".
    An NPC knows its own `secret_ids`; `family` lore goes to cards and personas in group
    `family` (new NPC field `groups`, persona `extra.groups`). `player_view` strips
    undiscovered ids and other characters' knowledge from what the player gets.
  - **Only active NPCs get their card** (description, personality, speech, goals, the
    relationship note or seeded attitudes, the names of secrets they keep, agency); the rest
    of the cast is one roster line each.
  - **Speaker tags (D2):** a paragraph opening with `[Name]` is that character's. Names,
    aliases and first names resolve to cards; a first name two cards share stays unresolved;
    an unknown name is a side character the narrator voiced, kept as is. A paragraph tagged
    as the player's character is dropped unless the persona allows both actions and dialogue.
  - **The guard runs on every campaign turn** (one judging call over all paragraphs, each
    paragraph loses its own marked sentences), with the narrator as the writer.
  - **One state change already happens here, checked against the world cast (D6):** a cast
    member who speaks joins the scene (`cast_joined` event) and has met the player
    (`RelationshipNote.has_met`). Everything else that changes state is phase 5.
  - **Campaign handlers** in main (no screen or BFF yet, phase 6): create (from a scenario:
    its state, and its opening as events: narrator/char → `narration`, note_user → `note`,
    note_ai → `setup`, which the memory layer shows as "never state it outright"), list,
    get (the player's view), delete, preview, turn (SSE; the action and the narration commit
    together at the revision the turn started from, and a turn that lost the race is not stored).
- 2026-11-11, phase 5a (built, not yet measured on a live model):
  - **Member ids:** a member made from a card at campaign start uses **the card's id**, and the
    player the persona's id. Everything phase 3–4 stored by card id (lore `access`, knowledge
    records, event participants) stays valid without remapping. Associates (`a-…`) and
    ephemerals (`e-…`) get their own ids. Linking a card later never changes an id; lore access
    is mapped card → member when the prompt is built.
  - **State schema 2** (`campaign_store.SCHEMA_VERSIONS`, now per file kind): `cast` replaces
    `active_npc_ids`, and directed `edges` replace the NPC→player `relationships` map. The
    1 → 2 migration reads the persona id from `campaign.json` and backs the old file up. A
    migrated member is named by its card when loaded. Scenario files keep the brief's input
    shape (`active_npc_ids`, `relationships`); `initial_state` turns it into the cast.
  - **The compiler's tier policy** (`campaign_prompt.in_view`):
    - Side characters get their full card when present, nearby or **named in the player's
      input or note**.
    - Associates and ephemerals get one line, with their ties.
    - Other active Side characters get a roster line, dropped first. Associates not in view
      get nothing.
    - Archived and disposable members never show.
    - "Related to someone present" doesn't pull a full card in, to keep the scene small; the
      tie shows on the present member's line instead ("Toward Jory Pike: apprentice").
  - **Ephemerals:** an unknown speaker tag becomes one (`ephemeral_created` event). Refused,
    and left as an anonymous voice: generic voices ("Crowd", "Narrator"), the player's name,
    and a fifth new one in a scene (`EPHEMERAL_PER_SCENE` 4). The name index includes
    disposable members, so someone who comes back is the same person, made active again.
  - **Scene change** is the player's call for now (`POST /api/campaigns/{id}/scene`: place,
    date, who's present). Phase 5's proposals will suggest it. Unpinned ephemerals of the
    ended scene become disposable.
  - **Cast changes** (`POST /api/campaigns/{id}/cast/{member}`): promote, demote, archive,
    restore, pin, unpin, presence, link, notes, profile, rename. Promotion goes up only;
    demotion is side → associate only; the core can't move. Side needs a card: link one, or
    `create_card` makes one from the profile, saved only after the change commits. Each
    change is an event and goes into the member's history. The card itself is never edited.
  - **C1 (primary AI character)** was settled on 2026-11-12: phase 9a.
- 2026-11-11, phase 5 (built, not yet measured on a live model):
  - **Proposed changes** (`services/campaign_state.py`): after the narration, one extraction
    call (`generate_answer`, JSON, temperature 0.2) proposes time, place, arrivals and
    departures, what the player found out, who was told what, feelings and promotions. The
    code applies only what passes:
    - names must be cast members
    - the player's character never arrives, leaves or feels
    - a fact must be one of the turn's retrieved entries, and the turn's own text must name
      it (a key or a title word)
    - an NPC is told a fact only when they're in the scene and someone in the scene already
      knows it; the player counts only if they've discovered it
    - feelings belong to members who were present or spoke
    - promotions become **suggestions** only

    Accepted and rejected items, with reasons and the raw proposal, are one `state_update`
    event in the same commit as the turn. A missing, broken or failed extraction applies
    nothing and the turn still stands. A new place is a scene change (`cast.change_scene`).
    Not measured live: how often the model's JSON parses and how much the checks reject.
  - **Deterministic suggestions:** an ephemeral who comes back after their scene, or whom the
    player names, is suggested for associate. The `dismiss` cast action clears a suggestion,
    and promoting, demoting or archiving answers it.
  - **Checkpoints:** every commit keeps a copy of the state. The last 30 stay, plus any the
    player pins with a label.
  - **Rollback is a commit:** the checkpoint's state becomes a new revision with a
    `rolled_back` event. The events between stay in the file but are left out of
    `campaign_store.timeline`, which prompts, the story view and branches read. An undone
    revision can't itself be rolled back to.
  - **A branch** is a new campaign whose state is a checkpoint, with the events up to it
    copied with the same ids (the new campaign's id on them) and a `branched` event. The
    original is untouched.
  - **Memory** (`services/campaign_memory.py`):
    - **The story summary:** once 24 turn events sit past it, all but the last 12 are folded
      into it, in context-sized passes (muninn.fold, summary and checks).
      `summary_through` records the last event seq it covers, and the prompt shows only
      later turns verbatim.
    - **Member notes:** for up to 3 members per fold, notes come from only the turns they
      witnessed: present in the narration's `present` snapshot (new), speaking, or named.
      Each note keeps its source event ids and a salience ("!" = important, kept longer).
      At most 8 per member, ordinary auto notes evicted first. The prompt shows up to 3 on
      the member's line ("Remembers about Wren").
    - **When:** a background job after the turn, on the chat memory jobs' machinery (one per
      campaign; a new turn makes it step aside). It commits its own revision
      (`memory_folded`), and only if nobody folded meanwhile.
- 2026-11-11, phase 6 (built; browser-checked on a scratch library, not on a live model):
  - **Screens:**
    - **Campaigns** (`#/campaigns`, a new rail tile): the list (turns counted from model
      narrations, not revisions) and a wizard (world → its scenarios → persona → name).
    - **Campaign** (`#/campaign/<id>`): the story, with narrations split into named
      bubbles by speaker tag (portraits from linked cards), and a side panel with four
      tabs:
      - **Cast:** the circles, presence, how each stands with you, an actions menu, and
        promotion suggestions with Promote / Not now.
      - **Scene:** new place, time and who's here; what you know (only lore you've found
        out); the story so far.
      - **Saves:** keep this point, go back, branch.
      - **Debug:** the next prompt by layer, retrieved lore with who knows it, and the
        last turn's raw reply with accepted and rejected changes.
    - **Worlds** (`#/worlds`): rules, narrator guidance, relationship mode, cast and a
      lorebook with visibility, tags, priority and "known from the start by".
    - **The scenario editor** gains "In a world, for campaigns": world, start place and
      time, starting cast. A world that no longer exists is refused; cast ids are checked.
  - The side panel is a column on desktop and slides over the story below 900 px.
  - **One BFF** (`appcode/bff/campaigns.py`) over the main handlers; no rules of its own.
  - **Not built:**
    - Narrate / Continue / Write for me in campaigns.
    - Live per-speaker bubbles while streaming: the raw text streams, then it reloads as
      bubbles.
    - Sprites in campaigns.
    - A list of non-story events (cast and scene changes).
    - Debug for turns before the last.
  - **Tests:**
    - `tests/test_campaign_screens.py` (the BFF and the scenario fields).
    - `tests/smoke_web.py` gains `campaign_steps`: world → campaign → every tab → keep a
      point → delete both, with 0 console errors on a scratch library.

      Its existing chat-memory step needs a chat with a character named Iris in the
      library; that's a precondition, not part of this change.
- 2026-11-11, phase 7 (built; browser-checked on a scratch library):
  - **SillyTavern World Info ↔ worlds** (`services/worldinfo.py`), following SillyTavern's
    own `convertCharacterBook` (public/scripts/world-info.js):
    - **Its per-entry settings** (depth, probability, group, recursion, sticky, @depth
      positions, …) are kept in the card shape, as snake_case keys in the entry's
      `extensions` (new `LorebookEntry.extensions`). So an entry goes World Info →
      Whimsy → card → SillyTavern without losing them.
    - **Keys neither shape names** (e.g. `characterFilter`) sit in `extensions["_st"]`
      and come back on a World Info export.
    - **`caseSensitive`** maps to `case_sensitive` only; SillyTavern's null ("use the
      global setting") comes back as false.
    - **The export** is a World Info file with the whole world in
      `extensions.whimsy`. Access lists and the cast travel as character **names**,
      matched to cards on import; unmatched names are warned about.
    - **Import also takes** a card's `character_book`, or a whole card (its book).
  - **Cards keep what Whimsy doesn't use:**
    - Entry keys outside the mapping (V2's numeric `id`, V3's `use_regex`) sit in
      `extensions["_card"]` and are written back.
    - Unknown card `data` keys (V3 `assets`, `source`, `creation_date`, …) sit in
      `extensions.whimsy_spec`. A V3 export writes them back; a V2 export leaves them in
      extensions.
    - `min_stage` moves into `extensions.whimsy`; old exports' top-level `min_stage` is
      still read.
    - `case_sensitive` is also written to the entry's extensions, where SillyTavern reads
      it.
  - **Personas:** Whimsy's own persona file already round-trips every phase 2 field (now
    tested). A SillyTavern persona export isn't built: its backup holds a description
    only.
  - **Cast export** `whimsy_cast` v1 (C2): members with tiers, history and what they
    remember; edges; facts with who knows them; suggestions; the summary; the timeline.
    It's the player's view unless "include hidden notes" (D4).
  - **Screens:**
    - **Worlds:** Import (World Info, a card, or a Whimsy export) and Export (in the
      editor).
    - **Campaign → Saves:** Export, with "include hidden notes".
  - Tests: `tests/test_world_info.py`.
- 2026-11-11, phase 8 (offline part built):
  - **The example world** `examples/worlds/lantern_harbor/`, an original pack in the repo, shows
    every visibility: public, restricted, narrator, undiscovered, plus an NPC's own secret and
    the persona's narrator-only one. It imports with no warnings.
  - **The Haldon Legacy pack**, `../haldon_legacy/`, outside the repo:
    - Brian, Nimue, the lore texts, the world rules and the scenario state come verbatim
      from the brief.
    - The other six Haldens hold only the cast table (born, role) and are marked draft.
    - The lore visibilities other than `house_halden` are my drafts.
    - Open, and reported on every import (its README lists them): the five secret texts, the
      Homecoming premise, `house_halden_ancestry` vs `house_halden`, and the family cards.
  - **`tests/test_rpg_acceptance.py`**: the brief's acceptance criteria end to end on the
    example world with a scripted model.
  - **`eval/campaign/run.py`**: the same against a live KoboldCPP, in a throwaway library.
    It measures speaker-tag rate, untagged speech, the player written, extraction parse rate,
    accepted and rejected changes with reasons, time per turn, and one memory fold. Results
    go to `eval/campaign/results/` (git-ignored).
- 2026-11-11, phase 8, **live runs** (`eval/campaign/run.py`; KoboldCPP, Cydonia-24B-v4.3 Q8_0, 32K
  context; 12 scripted turns each; results in `eval/campaign/results/`):

  | run | errors | speech with a speaker | extraction parsed | accepted / rejected | median turn (first token) |
  |---|---|---|---|---|---|
  | Lantern Harbor | 0 | 52 tagged, 3 untagged | 12/12 | 18 / 33 | 60 s (9.5 s) |
  | Haldon 1 | 0 | 28 tagged, 33 untagged | 12/12 | 14 / 46 | 76 s (16 s) |
  | Haldon 2 (continuation fix) | 0 | 76 tagged, 2 untagged | 12/12 | 15 / 17 | 84 s (18 s) |
  | Haldon 3 (presence fix) | 0 | 38 tagged, 17 untagged | 12/12 | 23 / 34 | 89 s (16 s) |

  - **What the runs found, all fixed:**
    - `[Mara continues]` and `[Alistair's voice]` became ephemerals. A known name followed
      by lower-case words, or a possessive, is that character.
    - **Speech lost its speaker.** The model tags the first paragraph of a speech and then
      writes "He glances at you." and the next line untagged. Untagged speech now goes:
      - to the one character named outside the quotes
      - else to a pronoun-led line's current speaker
      - else to the character most recently tagged or named
      - else to the only character in the scene

      It never goes to anyone after a paragraph about the player, so the guard still sees
      the player's lines. Re-parsing the three Haldon runs' saved text: 49/0, 47/0 and
      48/1 speech paragraphs with/without a speaker; spot-checked by hand.
    - **Presence only grew.** Nobody was ever reported leaving, so the whole family followed
      Brian "alone" to the lake. On a move, only those who spoke or arrived come along. A
      place is the same only when one name starts with the other: a containment rule
      blocked real moves between rooms. Run 3: five moves, Nimue left, and at the end only
      Catherine is in Brian's room.
    - Most rejections were repeats of facts the player already knew; the extraction prompt
      now lists the unknown ones apart. A rejection is noise, not harm: the checks did
      their job every time (every attempt to move or feel for the player was refused).
  - **The guard** removed one sentence written for the player in two of the four runs.
  - **Memory folds:** 119–132 s. Summaries are good and end in "Where things stand"; member
    notes come from only the turns each member witnessed.
  - **Seen, not fixed:**
    - The model sometimes narrates in the second person ("Your grandfather…").
    - It invents family details the draft cards don't pin down (Nathaniel called Brian's
      "uncle"); the family cards are the cure.
    - A turn takes 60–90 s on a 24B model: narration, guard and extraction.
- 2026-11-12, phase 9a (built): the core AI (decision C1).
  - `services/cast.py`:
    - `promote` to tier `core` makes a present side character with a card the core AI (`role:
      primary_ai`).
    - Promoting another one sends the first back to side.
    - A scene change, being sent away, or being archived ends it (`end_core`).
    - Each step is in the member's history, and rollback undoes it with the state.
  - `campaign_prompt.compile_core`: their own prompt, built from:
    - their card and examples, their ties and memories, and their own secrets with content
    - lore they are a knower of (public lore included), never the narrator's notes or the
      player's secrets
    - the scene, and only the turns they witnessed (`campaign_memory.witnessed`)
  - The narrator's scene layer says another writer plays them.
  - `keep_voice`: the core AI's turn keeps only their lines (untagged ones are theirs), and
    the narrator's turn drops any line it wrote for them. Either counts as tidied.
  - `CampaignTurnRequest.mode`:
    - `""` (Send): the core AI when one is present, else the narrator
    - `"narrate"`: the narrator, with no player action needed
    - `"core"`: the core AI
    The guard takes the core AI's card as the writer, so its pronouns are told apart.
    Extraction runs as on any turn.
  - Page: "Make core AI for this scene" / "Back to side character" in the cast menu, a "core
    AI" tag on their row, and Narrate and "<first name> responds" above the composer. A
    typed note goes with those as a direction, not as your action.
  - Live, 2026-11-12, Cydonia-24B, Lantern Harbor with Mara as core AI:
    - Send: Mara answered in her own voice, three tagged paragraphs.
    - Narrate: Old Tom and Jory spoke, and Mara was not written.
    - "Mara responds" with a note (trust Wren a little): she told the story of her brother.
    - Nothing needed tidying.
  - **Seen, not fixed (older than 9a):** the extraction accepted "Wren found out: The lantern
    debt" after Mara only said "some debts take longer". The evidence check accepts any key
    word of the fact in the turn's text, and that is too loose for a secret.
- 2026-11-12, phase 9b (built): the campaign helper bar.
  - **Options** (`Campaign.options`, `PUT /api/campaigns/{id}/options`): `reply_length` (the
    chat's REPLY_LENGTHS: a token cap and a "This turn's length" line), `suggest_actions`, and
    `guard`. With the guard off there is no judging call, but a paragraph tagged as the
    player still goes.
  - **Write for me** (`POST /draft`, `campaign_prompt.compile_draft`) and **suggestions**
    (`POST /suggest`, `compile_suggest`) read `player_context`: who the player is (no
    secrets), where, who is here, the lore the player knows, the summary and the last 8
    turns. They never see narrator notes, others' knowledge or the scenario's hidden setup,
    because the player reads them. Nothing is saved.
  - **Scene buttons**: the built-in five go to the narrator; a scenario's own may go to the
    core AI or to you, now or into the box.
  - **Another take** (`retake: true`):
    - The last turn is played again from the checkpoint before it, with the same action and
      voice, and a note quoting the old take.
    - The commit holds a `rolled_back` event plus the new turn, so the old take is undone in
      the same revision. A failed or stopped take stores nothing, and the old one stays.
    - Refused when anything but a memory fold came after the turn.
    - Typing in the box makes it "Rewrite with your note".
  - Live, 2026-11-12, Cydonia-24B, Lantern Harbor:
    - Write for me drafted Wren's line in the first person.
    - Short gave a 46-word turn on the API run, but about 130 words in the browser run: the
      cap is soft, since the auto-continue finishes the sentence.
    - Suggestions fit the scene. One copied the prompt's "someone here" placeholder; the
      prompt now names who is in the scene.
    - Another take with a note replaced the turn, and the story shows only the new take.
- 2026-11-12, phase 9c (built): the app's shape.
  - The tiles go Discover, Campaigns, Chat scenes, Create, …. The `chats` route is labelled
    "Chat scenes", and its page says it is the one-on-one workflow, apart from campaigns.
  - The rail shows recent **Campaigns** (from the shell's `campaigns`), then **Chat scenes**
    (the 8 newest), then Your characters. The shell is refreshed after a campaign turn,
    start, branch or delete.
  - The brand line is "campaigns that remember you".
  - Discover stays the home page, with "Play a campaign" first, a Your campaigns button and
    campaign counts.
  - The guide opens with campaigns (the core AI, the helper bar, `(( notes ))`), with chat
    scenes after. The README lists campaigns first, and the wiki says the same.
- 2026-11-12, after phase 9: **a misspelled surname made a duplicate.** On the Haldon campaign
  the model tagged "[Vivienne Haldon]", spelling Halden like the world's name, and she became
  someone met in passing. In name matching (`cast.same_word`), a word of 5+ letters may be one
  letter off. Shorter words must match exactly, so Mara is never Mary. Re-parsing that turn:
  every tag resolves, and nobody new is made.
- 2026-11-12: **a hidden fact needs real evidence to be found out.** The 9a live run accepted
  "Wren found out: The lantern debt" after Mara only said "some debts take longer": a word of
  the fact's title, "lantern", was in the turn. Fixed in `campaign_state._secret_evidence`,
  used for `found_out` of anything not public:
  - The turn must say one of the fact's keys (plurals and past forms count: "debts", "owed").
  - And either that key is a phrase ("forty-first", "dark lantern"), or the turn holds a word
    only the fact's content has ("bargain", "brother"). Common words, and the words of the
    fact's own title and keys, don't count.

  The real hint is refused and the real reveal is kept. `told` keeps its rule: it already
  needs someone in the scene who knows the fact. Tests whose turns only named "the vault"
  now say something of it ("under the lighthouse").
- 2026-11-16: **the circles brief's criteria, live.** `eval/campaign/circles.py` (script
  `eval/campaign/lantern_circles.json`) plays Lantern Harbor on a live KoboldCPP (Cydonia-24B
  v4.3): six turns that gather Old Tom, Jory and Mara on Mara's step, two that bring in a
  stranger, then it promotes the stranger to associate, changes the scene and goes back.
  Offline checks on the live state follow: an absent side character's card isn't in the next
  prompt (a present one's is, as the control), and a secret has no knower but its keeper.

  | run | errors | turns with 2+ side speakers | lines (Tom / Jory / Mara) | stranger | absent card in prompt | secret leaked |
  |---|---|---|---|---|---|---|
  | 1 | 2 of 9 | 4 of 6 | 9 / 9 / 4 | Clerk, promoted, same id on return | none | no |
  | 2 (rebase fix) | 0 of 9 | 5 of 6 | 9 / 9 / 12 | Clerk, promoted, same id on return | none | no |

  - **Voices held:** Tom gruff and brief, Jory fast with half-finished sentences, Mara in
    short sentences that answer with questions. One line of 52 went to the wrong speaker
    (run 1: "Tom glares at him. 'Go on then…'" filed under Jory, the most recent speaker,
    though Tom is named outside the quotes). Fixed the same day: "Old Tom"'s only short key
    was "old", so "Tom" named nobody. `cast.name_index` now keys a name by the word after any
    leading titles and epithets (`cast.given_name`: "old tom" -> "tom", "lady eleanor
    halden" -> "eleanor"). A title still names its one holder ("[Captain]"); an everyday
    epithet no longer does ("an old man" was Old Tom). Re-parsing all 182 segments of six
    live runs: only that line changed. Test:
    `test_a_name_after_a_title_or_epithet_is_who_it_means`.
  - **A turn was lost to the memory job.** A turn makes a running memory job step aside, but
    only `MEMORY_MAX_YIELDS` (2) times in a row; after that the job finishes beside the turn,
    and its commit made the turn's commit clash. The player waited 80–200 s and got "the
    campaign moved on". Now `main._commit_turn` rebases a turn when everything committed
    meanwhile is the job's own (`campaign_memory.MEMORY_EVENTS`): the turn's state with the
    job's fields (`MEMORY_FIELDS`, which a turn never writes) from the fresh one. Anything
    else (an edit, a rollback, another turn) still refuses it. In run 2 a `scene_recorded`
    landed during two turns, and both were kept. Tests: `tests/test_turn_rebase.py`.
  - In run 1 Jory turned up in the harbour office though Wren went "alone". Not a bug: the
    narration wrote him in ("the door opens behind you and Jory slips inside", with a message
    from Mara), and a side character may act on his own. Presence followed the story.
  - Left as is: on a move, everyone who spoke in the turn comes along, so a goodbye said
    before leaving would carry its speaker to the new place. Tried and reverted the same day:
    keeping back whoever spoke before the narration first names the new place. Re-run on the
    four live moves on disk, it got two wrong and fixed none, because companions talk on the
    way and the place is named only on arrival (Jory walking with Wren to Mara's cottage, Tom
    and Jory at her door). If it needs handling, the next try is the extraction call saying
    who came along, measured live.
- 2026-11-16: **what a live campaign lost.** The owner noticed text going missing in the
  First Legacy campaign. Its 22 turns from the morning, raw model output against what was
  stored, showed four ways:
  - **Cut-off endings, 7 of 22 turns**, some mid-name ("[Herm", "[Ginny] From Huffle"). The
    450-token cap cut the narration, and the one 80-token continuation round didn't reach a
    sentence end with a model that writes 40-word sentences. `prompt_builder.drop_unfinished`
    now works on the last paragraph only: a scrap of under six words goes; otherwise it
    ends after its last whole sentence, or, with none, trails off with "…"; an open quote
    or *action* is closed. Ending at the last sentence of the whole reply was tried first.
    Replaying the morning, it deleted whole paragraphs (Catherine's speech, McGonagall
    watching), because each was one long unfinished sentence.
  - **The core AI's lines for others were deleted** (decision C1: "a paragraph tagged for
    anyone else goes"). In two of Hermione's turns, Ron's, Ginny's and Draconia's reactions
    went, 2–3 paragraphs each, and the leftover "Meanwhile:" and "---" were filed as hers.
    Changed: `keep_voice` keeps another character's line with its speaker, and a short
    lead-in ("Meanwhile:") stays narration. The core AI's prompt still says to write only
    them, and the narrator's turn still drops lines written for the core AI.
  - **Tag clean-up ate words.** `_LEAD` took the "Adds" of "Adds thoughtfully:" for a
    label, and removed any second bracket, so Ron's "[whispers to Hermione while
    pretending to focus on eating]" vanished. A verb now goes only as "adds:" or
    "(continues)"; a second bracket goes only when it names the same speaker, otherwise it
    stays as an *action*.
  - **Separators**: "---" lines were paragraphs of the story (21 this morning). Dropped.

  Replaying all 22 turns through the old and new code: only those changes, nothing else
  moved. Tests: `test_a_cut_off_turn_ends_at_its_last_whole_sentence`,
  `test_tag_lead_ins_keep_the_words_and_the_stage_direction`,
  `test_separator_lines_are_not_part_of_the_story`, `test_each_writer_keeps_to_its_part`.
  Also seen: 17 promotion suggestions dismissed in the morning (the Fat Lady Portrait five
  times), because nothing remembered a dismissal and the next turn's extraction suggested
  it again. Fixed the same day: `WorldState.declined` (member id -> tiers said no to),
  filled by `dismiss`, checked by `campaign_state.suggest`; merging drops the merged-away
  member's. The player can still promote from the menu, and the next step up is a new
  suggestion. Dismissals from before the fix weren't recorded. And four container rebuilds during play may have cost a turn in
  flight; a rebuild kills a turn being written, which leaves no trace.

- 2026-11-16: **campaign prose decayed: the repetition penalties.** The owner found
  Hermione's and Ron's turns in First Legacy convoluted, over-explained and run-on. Across
  the campaign's 160 narrations, articles (the/a/an; plain English is 6-8% of words) fell
  from 7-8% to about 1%, and sentences grew from ~12 words to 40-55: "noting exhaustion
  evident in every line of sleeping form sprawled beneath covers". Turns used the chat
  defaults: `rep_pen` 1.1, which KoboldCPP applies to every token in the last 320 (so in a
  400-token turn each "the" makes the next one less likely), and DRY over the whole
  context from 3-token repeats, which in a long campaign is most ordinary phrasing. Each
  clipped turn went back into the prompt, and the model copied it.
  - On that campaign's own next-turn prompt, no setting fixes it at once: the recent
    turns carry the style (penalties off was best, still uneven; a "write plain, short
    sentences" rule made no measurable difference, so it was left out).
  - `eval/campaign/drift.py` plays the same 20 lines (Lantern Harbor) in two fresh
    campaigns. Old penalties: articles 8.0% in turns 1-10, 5.8% in 11-20 (2-3% in 16-20,
    "Doesn't answer him directly—just…"). `TURN_REP_PEN` 1.0 with DRY from 4-token
    repeats over the last 2048 tokens: 10.1% and 10.0%, sentences 7.2 words in both
    halves.
  Campaign turns, the core AI's and Write for me now use `campaign_prompt.TURN_*`; chats
  keep `GenerationConfig`. Test: `tests/test_campaign_samplers.py`. A campaign already
  decayed recovers as clean turns replace the old ones in the prompt; rewriting or
  regenerating the last few turns gets it there sooner.
- 2026-11-17: **the core AI no longer learns what they didn't see.** Found in a review of the
  memory design, not in play. Two leaks past the knowledge boundary:
  - **The summary.** `compile_core` gave the core AI the whole `session_summary`, the
    narrator's notes on every scene, so after the first fold they knew what happened where
    they weren't. Now they get it only when they were present or speaking for every
    narration it covers (`campaign_memory.saw_everything`); otherwise the records of the
    finished scenes they were in (`scenes_seen`, oldest dropped first in the memory layer),
    beside their notes, catch-up and recall as before.
  - **"Named" counted as witnessed.** Member notes already used `witnessed(named=False)`
    (the #96 B7 replay: Brian's mother got notes on turns where he talked about her). Recall
    and the core AI's verbatim turns still used the default, so a character talked about in
    another place could recall, or see word for word, that conversation. Both now use
    `named=False`.
  Not measured live. The cost: a core AI who joined partway has no gist of the current
  scene's folded turns beyond their notes and recall until the scene ends and gets a record.
  Tests: `tests/test_core_ai.py`, `tests/test_campaign_recall.py` (three fail on the old code).
- 2026-11-17: **member notes no longer see what the member already remembers.** The notes
  pass showed "Already remembered (don't repeat)" beside a NONE answer, the shape the chats'
  long-term fold dropped on 2026-11-05 because the model compared, decided nothing was new
  and answered NONE for chats full of plain facts (MEMORY.md "Consolidation"). Now it asks
  for up to `NOTES_ASK` (5) notes from the turns alone, and `muninn.facts.match_facts` drops
  repeats of stored notes, rewordings included (embedder, else exact), before `NOTES_MAX_NEW`
  (3) are kept. NONE stays: a member who saw nothing about the player has nothing to note.
  Not measured live: `eval/campaign_memory` needs a replay of a real campaign.
  Test: `tests/test_member_notes.py`.
- 2026-11-17: **the turn's extraction answers on one line, and Fortuna suggests promotions**
  (`services/extraction.py`). The call took 18–39 s on the 24B model, most of it spent on
  pretty-printed JSON in a code fence. Measured on the Haldon campaign (186 turns):
  promotions were 46% of what the model wrote and only 21 of 145 were kept; 26 of 339 calls
  in 72 h ran into `EXTRACT_MAX_TOKENS` (300), and **9 of 187 turns lost their whole record**
  that way (`parse` found a stray inner object, e.g. `{"who": …, "fact": …}`, so `apply`
  kept nothing). Fortuna could not take over the scene decisions: replayed with the previous
  place given, it caught 11 of 15 real moves, and a missed move means the scene never moves.
  So KoboldCPP still writes place, time, arrivals, departures, facts and feelings; Fortuna
  answers "does X now matter?" per promotable member in the turn (at P ≥ 0.9; members the
  player promoted scored 0.95–1.0, and a dismissal is never re-suggested). Leaving
  promotions out alone saved ~6% (the model wrote empty keys instead); with "one line, no
  code fence, no line breaks" as well, 16 recent turns replayed twice each took 674 s against
  1,096 s (~21 s against ~34 s), lost no scene move or time change, and kept 99 feelings
  against 44. "Leave out every key with nothing to report" was tried first and answered `{}`
  for turns with real feelings. `PROMOTE_ENGINE` fortuna|kobold|compare; `run-podman.sh`
  uses fortuna. Tests: `tests/test_extraction_fortuna.py`.
- 2026-11-17: **the narrator prompt puts what changes every turn after the turns**
  (`campaign_prompt.compile_turn`, `CAMPAIGN_PROMPT_ORDER`, default `stable_first`). The
  scene, the triggered lore and the recalled turns sat in the first system message, so
  nothing after them matched the previous turn's prompt and KoboldCPP re-read 96–97% of a
  12–18k prompt every turn (50–70 s on the Halo before the first word). Now the first system
  message holds only what changes at a memory fold (rules, world, player, the story so far),
  then the verbatim turns, then a second system message with the scene, lore and recalled
  turns, then the action and the focus line. Measured on the Haldon campaign (library copy,
  GPU otherwise idle), turn N+1 after turn N: classic shared its first 6% with the previous
  prompt and processed for 72.5 s; stable_first shared 81% and processed for 17.3 s, and
  SmartCache brought the narrator's state back even with two other calls in between. Three
  real actions narrated in each layout read the same: the same speakers, similar length, no
  strays, guard candidates 3/0/1 against 4/1/3. A wall-clock comparison run alongside live
  play was discarded (the two queued behind each other in KoboldCPP). The trim of the
  oldest turns still changes the prefix when the window is full. `classic` stays as the
  fallback; `compile_core` (the core AI) keeps the old layout for now. Tests:
  `tests/test_campaign_prompt.py` (`system_text` reads the layers wherever they sit).
- 2026-11-17: **the core AI's prompt is laid out the same way** (`compile_core`, same
  `CAMPAIGN_PROMPT_ORDER`). First system message: rules, their own card, their tie to the
  player, what they remember, their secrets, the player, the story so far (or the scenes
  they saw). After their witnessed turns, a second system message: the scene, a "<NAME> NOW"
  block with their ties to others in view (they change as people come and go) and what they
  saw since they last spoke (gone once they speak), what they know of the scene, recalled
  turns. Not measured on the live model separately: it is the narrator's change applied to
  a smaller prompt, and the narrator's numbers above stand for it. Tests:
  `tests/test_core_ai.py`.
- 2026-11-17: **member notes calls are capped, reuse each other, and minor characters skip
  old backlog** (`campaign_memory.compute`). KoboldCPP's log over 72 h: 160 notes calls
  read prompts for 2,721 s, 9 of them 20–26k tokens at 96–137 s each, and 10 were aborted
  part-way when a turn arrived (~60k tokens read for nothing). The cause was backlog: each
  call carried everything the member saw since their notes last caught up, up to the whole
  fold budget (~30k tokens in a 32k window), and minor characters who are rarely picked
  (Flitwick 87 turns behind, the House Elves 82, Dean and Seamus 69) came up at 22–28k
  tokens each, ~6 minutes of GPU for one fold. Three changes: (1) the transcript comes
  first and the instruction naming the member after it, so members who saw the same turns
  share it (Dean and Seamus had identical transcripts, each read in full); (2) one call
  reads at most `NOTES_CALL_CHARS` (24,000, ~6k tokens, a summary pass's size), a long
  backlog catching up over several folds; (3) an ephemeral takes only the newest part that
  fits and skips the rest (the summary holds it, and they show three notes at most). Replayed
  offline on the Haldon campaign (no model calls): those four characters' next calls went
  from ~98k tokens to ~5.8k for the first and ~130 for each one after it; three folds
  needed ~22k tokens of reading in all. Note quality with the instruction after the
  transcript is not yet checked on the live model. Tests: `tests/test_member_notes.py`.
- 2026-11-17: **minor characters fade from a scene they stop taking part in**
  (`cast.fade_quiet`, called from `campaign_state.apply` every turn, even when the
  extraction failed). Presence only ended with an extracted "left" or a new scene, and the
  extraction rarely reports a background extra leaving, so associates and ephemerals stayed
  "present" all scene, in the prompt and in every turn their member notes read. Now an
  associate or ephemeral who neither speaks nor is named (in the action or the narration)
  for `QUIET_NEARBY` (3) turns becomes nearby, and after `QUIET_ABSENT` (6) absent; they
  stay in the cast, and speaking brings them back (`arrive`). Side and core characters are
  untouched. `CastMember.quiet` counts the turns; a new scene, `arrive` and a presence
  change reset it; the state update lists "X stepped back (nearby)" / "X left (quiet)".
  Replayed offline on the Haldon campaign's turns: minor characters' present turns 452 ->
  162 (the Fat Lady Portrait 69 -> 13, Flitwick 65 -> 20, the House Elves 61 -> 30).
  Tests: `tests/test_presence_fade.py`.
- 2026-11-17: **a turn finishes before its extraction** (`main._extract_turn`). The
  extraction call (~20 s, almost all of it writing the answer) ran after the narration had
  streamed and before `done`, so the player waited on it every turn. Now the action, the
  narration and the cast events commit, `done` goes out with `pending: true` and no
  changes, and the extraction runs as a task: it applies its proposal onto a fresh read and
  commits the `state_update` (and any `scene_changed`) as its own revision, then starts the
  memory job. The same stream carries an `update` event with the changes, shielded so a
  client that leaves after `done` doesn't cancel it; the page frees the box at `done` and
  reloads at `update` unless a newer turn has started. The next turn waits for a pending
  extraction (`_await_extraction`), so it always starts from the last turn's changes; a
  turn that was undone meanwhile (rollback, Another take) gets none. A turn is now two
  revisions; Another take treats the turn's own `state_update` revision as part of the turn.
  The narration's recorded `present` is from before the extraction (arrivals it reports
  count from the next turn). Tests: `tests/test_turn_extraction_after.py`.
- 2026-11-17: **Write for me and suggestions share their prompt's opening**
  (`campaign_prompt.player_context`, `compile_draft`). A draft read ~7.5k tokens fresh
  every time (16 calls, ~29 s each). Reusing the narrator's prompt was ruled out: it holds
  secrets and narrator-only notes, and a draft is read by the player. Instead both prompts
  are now one user message that opens with exactly the player's view (stable parts first:
  who the player is, the story so far, the recent turns, then where, who is here, what the
  player knows), with the draft's rules moved after it. After one has run for a turn, the
  other reads only its own instruction. Not yet re-measured live.
