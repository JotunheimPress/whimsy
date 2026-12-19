# Services map: where each Whimsy feature will live

For JotunheimPress/whimsy#2. Whimsy at `77cb735` (this repo, same code as companion), checked against
`narrative_engine/openapi/v1.json` (at `f2a7450`) and `npc_maker/openapi/v1.json` on 2026-12-10.

How to read it:
- **Whimsy code**: `main.py` handlers are named by their historical route (the route table is no longer
  served; the page's BFF classes in `appcode/bff/` call the handlers directly), `/pmedia/…` routes are
  `whimsy_web/media.py`, and BFF methods are written `bff/<file>.Class.method`. Pages are `appcode/ui/…`.
- **Endpoints**: every narrative_engine path below starts with `/api/v1/projects/{project_id}`, written
  `NE …`; npc_maker's likewise, written `NM …` (two NM paths are app-wide: `/api/v1/health`,
  `/api/v1/portrait-presets`). Each one was checked to exist in its spec.
- **Owner**: narrative_engine, npc_maker, whimsy (UI only: the page and its BFF, no game data), or
  dropped. Sign-in moves to jp-auth, which is in neither spec; its rows say "dropped (jp-auth)".
- A **Gap** cell is short; the gap list below spells each one out. "x-1" is the first cross-cutting gap
  (the template link), which applies to every row that names it.

## The table

### Campaigns and turns

| Feature | Whimsy code today | Owner | Service endpoint(s) | Gap |
|---|---|---|---|---|
| Campaign list, start wizard (world, scenario, persona, name), delete | `GET/POST /api/campaigns`, `DELETE /api/campaigns/{id}`; `bff/campaigns.Campaigns.overview/create/delete`; `ui/campaigns.py` | narrative_engine | `GET`/`POST NE /campaigns`, `DELETE NE /campaigns/{campaign_id}` | |
| Open a campaign: the player's view (story events, state, drift, scene buttons) | `GET /api/campaigns/{id}`; `Campaigns.open`; `ui/campaign.py` | narrative_engine | `GET NE /campaigns/{campaign_id}` (adds `beats`, `retake_id`) | |
| A turn, streamed (player action, narrator, Stop) | `POST /api/campaigns/{id}/turn`; `Campaigns.turn` | narrative_engine | `POST NE /campaigns/{campaign_id}/turn` with `changes_after: true` (events `text`, `retry`, `done`, `update`) | |
| Narrate / "<name> responds" (core AI) | `/turn` `mode` `narrate`/`core`; cast action promote to core; `services/campaign_prompt.compile_core` | narrative_engine | `POST NE …/turn` `mode`; `POST NE …/cast/{member_id}` | |
| Write for me (streamed into the box) | `POST /api/campaigns/{id}/draft`; `Campaigns.draft` (`@bff_stream`) | narrative_engine | `POST NE /campaigns/{campaign_id}/assist` `kind: write` | Not streamed (one JSON answer) |
| Suggestions (3 next actions) | `POST /api/campaigns/{id}/suggest`; `Campaigns.suggest` | narrative_engine | `POST NE …/assist` `kind: suggest` | |
| Suggest after every turn (option) | `Campaign.options.suggest_actions` via `PUT /api/campaigns/{id}/options` | whimsy UI only | the UI calls `…/assist` after `done` (NE parity D-25 didn't port the option) | |
| Reply length, Guard my character (campaign options) | `PUT /api/campaigns/{id}/options`; `Campaigns.set_options`; `services/guard.py` | narrative_engine | `PATCH NE /campaigns/{campaign_id}/options` | |
| Another take / Rewrite with your note | `/turn` `retake: true` + direction | narrative_engine | `POST NE …/turn` `retake: true`, `direction` | |
| Scene buttons (built-in + scenario's) | `scene_limits.SCENE_BEATS`, `Scenario.scene_beats`; sent as `direction` | narrative_engine | `beats` in `GET NE /campaigns/{campaign_id}`; sent as `…/turn` `direction` | |
| `(( … ))` notes in the box | `split_ooc` | narrative_engine | `…/turn` (NE reads a last-line note) | |
| Recap | none in Whimsy | narrative_engine (new) | `GET NE /campaigns/{campaign_id}/recap` | |
| Checked state: proposals applied, accepted/refused, the change log per turn | `services/campaign_state.py`, `services/extraction.py`; `state_update` events in `GET /api/campaigns/{id}` | narrative_engine | `GET NE /campaigns/{campaign_id}` (`events`), `update` SSE event, `GET NE …/debug` (`last_turn` accepted/rejected) | |
| Promotion suggestions, Promote / Dismiss | `WorldState.suggestions`/`declined`; cast `dismiss` | narrative_engine | `POST NE …/cast/{member_id}` (`promote`, `dismiss`) | Fortuna promotions not ported (NE D-7) |
| Drift warning: Accept / Fix / Dismiss | `POST /api/campaigns/{id}/drift/{action}`; `Campaigns.drift` | narrative_engine | `POST NE /campaigns/{campaign_id}/drift/{event_id}` (action in body) | |
| Change of scene (place, date, who's here) | `POST /api/campaigns/{id}/scene`; `Campaigns.scene` | narrative_engine | `POST NE /campaigns/{campaign_id}/scene` | |
| GM drafts, GM narration, held NPCs | none in Whimsy | narrative_engine (Mythwarden's) | `NE …/drafts…`, `POST NE …/narration` | not needed by Whimsy |

### Saves and the debug view

| Feature | Whimsy code today | Owner | Service endpoint(s) | Gap |
|---|---|---|---|---|
| Checkpoints: list, pin one with a label | `GET /api/campaigns/{id}/checkpoints`, `POST …/checkpoint`; `Campaigns.checkpoint` | narrative_engine | `GET`/`POST NE /campaigns/{campaign_id}/checkpoints` | |
| Rollback | `POST /api/campaigns/{id}/rollback`; `Campaigns.rollback` | narrative_engine | `POST NE …/rollback` | |
| Branch | `POST /api/campaigns/{id}/branch`; `Campaigns.branch` | narrative_engine | `POST NE …/branch` | |
| Debug view: next turn's prompt by layer, lore and who knows it, budget | `POST /api/campaigns/{id}/preview`; `Campaigns.debug`; Debug tab | narrative_engine | `POST NE …/preview` | |
| Debug view: last turn's raw reply, changes accepted/rejected | `Campaigns.debug` (reads events) | narrative_engine | `GET NE …/debug` (also raw state, notes, scene records, summaries) | |

### Memory and recall

| Feature | Whimsy code today | Owner | Service endpoint(s) | Gap |
|---|---|---|---|---|
| Campaign fold, summary, per-member notes, scene records, "since you last spoke" | `services/campaign_memory.py`, `main._memory_job` (background) | narrative_engine | none to call: NE's memory job runs after turns | |
| Summary history and restore | `POST /api/campaigns/{id}/summary/restore`; `Campaigns.restore_summary` | narrative_engine | `GET NE …/summaries`, `POST NE …/summaries/{index}/restore` | |
| Rebuild a campaign's memory | `manage.py rebuild-memory` | narrative_engine | `POST NE …/memory/rebuild` | |
| Turn recall (`recall.vec.db`) and lore found by meaning | `services/campaign_recall.py`, `services/lore_recall.py` | narrative_engine | inside turns (NE parity S-14, S-15) | |

### Cast circles

| Feature | Whimsy code today | Owner | Service endpoint(s) | Gap |
|---|---|---|---|---|
| Tiers, presence, promote/demote/pin/unpin, archive/restore, notes, profile, rename, merge, relation | `POST /api/campaigns/{id}/cast/{member}`; `Campaigns.cast_change`; `services/cast.py` | narrative_engine | `POST NE /campaigns/{campaign_id}/cast/{member_id}` (same 14 actions) | |
| Cast search and filters | `appcode/ui/cast_filter.py` | whimsy UI only | reads `GET NE /campaigns/{campaign_id}` | |
| "Link or make a card" from a cast member | cast `link` / `create_template` → a library card | narrative_engine + npc_maker | `POST NE …/cast/{member_id}` (`link`, `create_template`); `POST NM /npcs/from-profile` | x-1: makes an NE template, not an npc_maker NPC |
| Relationship edges (ties, relation from memories) | `WorldState.edges`, `main._fill_relations` | narrative_engine | in turns and the memory job; set by cast `relation` | |

### Worlds, lorebooks, scenarios, personas

| Feature | Whimsy code today | Owner | Service endpoint(s) | Gap |
|---|---|---|---|---|
| Worlds: list, edit (rules, narrator guidance, cast), delete | `GET/POST /api/worlds`, `GET/PUT/DELETE /api/worlds/{id}`; `Campaigns.worlds/save_world/delete_world`; `ui/worlds.py` | narrative_engine | `GET`/`POST NE /worlds`, `GET`/`PUT`/`DELETE NE /worlds/{item_id}` | Delete refuses a world with scenarios (Whimsy made them plain); cast ids are NE templates (x-1) |
| Lorebooks with knowledge visibility (world, scenario, card) | `LorebookEntry.visibility/access/min_stage`; `services/knowledge.py` | narrative_engine (world, scenario lore); npc_maker (a card's book) | `LoreEntry` in `NE /worlds`, `NE /scenarios`; card `character_book` in `NM /npcs/{npc_id}` | |
| Scenarios for campaigns (start date/place, cast, members, people, opening, scene buttons) | presets with `world_id`; `People.save_preset` | narrative_engine | `GET`/`POST NE /scenarios`, `GET`/`PUT`/`DELETE NE /scenarios/{item_id}` | |
| Chat presets (eight starting numbers, pairing, style, scenario note) | `GET/POST /api/presets`, `GET/PUT/DELETE /api/presets/{id}`; `People.presets/save_preset/delete_preset`; `ui/people.py` | narrative_engine | same `NE /scenarios` routes, preset fields in `Scenario.extra["preset"]` | Preset fields are untyped `extra` |
| Personas (player characters): list, edit, delete | `GET/POST /api/personas`, `PUT/DELETE /api/personas/{id}`; `People.personas/save_persona/delete_persona` | narrative_engine | `GET`/`POST NE /players`, `GET`/`PUT`/`DELETE NE /players/{item_id}` | Delete leaves the player's chats and pairings |
| Active persona ("Use") | `Persona.is_default`; `Shell.use_persona` | unsure | none | No place to keep it |
| Persona portrait | `/pmedia/persona/{id}.png` | narrative_engine | `PlayerCharacter.image` (base64 in the record) | No image route; lists carry the whole image (unsure) |
| Persona import | `People.import_personas`; `services/persona_io.py` | narrative_engine | `POST NE /imports/players` | |
| Persona export (secrets optional) | `People.export_persona` | narrative_engine | none (`GET NE /players/{item_id}` is the record, not a `whimsy_persona` file) | No export route |

### Imports and exports

| Feature | Whimsy code today | Owner | Service endpoint(s) | Gap |
|---|---|---|---|---|
| Seed packs | `manage.py import-world`; `services/world_io.py` | narrative_engine | `POST NE /imports/seed-pack` (`replace`, `dry_run`) | templates land in NE (x-1) |
| SillyTavern World Info out | `GET /api/worlds/{id}/export`; `Campaigns.export_world`; `services/worldinfo.py` | narrative_engine | `GET NE /worlds/{world_id}/world-info` | |
| World Info, a card's book, or a Whimsy world in | `POST /api/worlds/import`; `Campaigns.import_world` | narrative_engine | `POST NE /imports/world-info` | |
| `whimsy_cast` export (player's view unless secrets) | `GET /api/campaigns/{id}/export`; `Campaigns.export_campaign`; `services/cast_io.py` | narrative_engine | `GET NE /campaigns/{campaign_id}/export?secrets=` | |
| `whimsy_cast` import | none in Whimsy | narrative_engine (new) | `POST NE /imports/whimsy-cast` | |
| Adventure pack export (fresh or continue, who comes along, persona and secrets, names warning) | `POST /pmedia/adventure/export`; `Campaigns.adventure`; `services/adventure_io.py`; `ui/adventure.py`; `manage.py export-adventure` | narrative_engine | `GET NE /scenarios/{scenario_id}/adventure?player=&player_secrets=` | From a scenario, fresh only, no cast choice, no names warning |
| Adventure pack import (check, then finish) | `/pmedia/adventure/import/{start,part,check,finish,discard}`; `manage.py import-adventure` | narrative_engine | `POST NE /imports/adventure?dry_run=` | Fresh packs only; templates land in NE (x-1) |
| Library export | `GET /pmedia/library/export`; `manage.py export-library`; `services/library_io.py` | narrative_engine + npc_maker | `GET NE /export`; `GET NM /export?secrets=` | Two files; no history (NE D-30, backup is NE#99) |
| Library import | `/pmedia/library/import/{start,part,finish}`; `manage.py import-library` | narrative_engine + npc_maker | `POST NE /imports/project?dry_run=`; `POST NM /imports`, `PUT NM /imports/{import_id}?offset=`, `POST NM /imports/{import_id}/finish` | No import of an old `whimsy_library` zip |

### Library (cast, profiles, Studio, Create with AI, images)

| Feature | Whimsy code today | Owner | Service endpoint(s) | Gap |
|---|---|---|---|---|
| Cast home (was Discover): grid, filter by world, scenario, tag; search | `ui/discover.py`; `Shell.shell` | whimsy UI only | `GET NM /npcs?search=&tags=`; `GET NE /worlds`, `GET NE /scenarios` | x-1: world casts hold NE template ids |
| Profile: who they are, greetings, relationship strip, Continue | `bff/library.Library.profile`; `ui/profile.py` | whimsy UI only | `GET NM /npcs/{npc_id}`; `GET NE /pairings/{template_id}/{player_id}`; `GET NE /chats` | `GET NE /chats` has no filter by template |
| Profile: Worlds and scenarios membership | `Library.membership/set_membership`; `main.set_card_membership` | narrative_engine | `PUT NE /worlds/{item_id}`, `PUT NE /scenarios/{item_id}` (edit `cast`/`members`) | x-1 |
| Card list, create, read | `GET/POST /api/cards`, `GET /api/cards/{id}` | npc_maker | `GET`/`POST NM /npcs`, `GET NM /npcs/{npc_id}` | |
| Studio: edit every V2/V3 field, greetings, starters, lorebook, people, power/social, scene buttons, writing | `PUT /api/cards/{id}`; `bff/studio.Studio.load/save`; `ui/studio.py` | npc_maker | `PUT NM /npcs/{npc_id}` (whole card + `revision`) | x-1: an edit doesn't reach NE's template |
| Delete a card (and its chats, pairings, world/scenario places) | `DELETE /api/cards/{id}`; `Library.delete_card` | npc_maker + narrative_engine | `POST NM /npcs/{npc_id}/archive` (no hard delete), `POST NM …/restore`; `DELETE NE /templates/{item_id}` (drops chats, pairings, casts) | Archive only; no link to the NE delete |
| Duplicate | `Studio.duplicate` | npc_maker | `POST NM /npcs/{npc_id}/duplicate` | |
| Card V2/V3 import (PNG or JSON) | `POST /api/cards/import`, `POST /pmedia/import`; `services/card_io.py` | npc_maker | `POST NM /npcs/import` (`image/png` or JSON) | |
| Import any character file (model converts it) | `/pmedia/import` → `{"convert": true}`; `Studio.convert`; `services/card_convert.py` | npc_maker | none on v1 (npc_maker has it only in its own page, `appcode/bff/studio.py`) | No convert route |
| Card V2/V3 export | `GET /api/cards/{id}/export?version=`; `GET /pmedia/card/{id}/export.png` | npc_maker | `GET NM /npcs/{npc_id}/card?version=&secrets=` | |
| Card portrait (upload, show) | `CharacterCard.image`; `GET /pmedia/card/{id}.png` | npc_maker | `GET`/`PUT`/`DELETE NM /npcs/{npc_id}/portrait` | |
| Portrait generation (ComfyUI) | removed 2026-11-16 (no sprites, no ComfyUI) | npc_maker (new) | `NM /npcs/{npc_id}/portrait-jobs`, `…/portrait-candidates`, `NM /jobs/{job_id}`, `NM /portrait-templates…`, `/api/v1/portrait-presets` | |
| Create with AI: a character (interview, sources, You decide, generate, import) | `/api/creators…` (`GET/POST`, `{iid}`, `sources`, `next`, `answer`, `aspects/{key}`, `generate`, `import`); `bff/creator.py`; `ui/creator.py` | npc_maker | `NM /interviews`, `NM /interviews/{interview_id}` and its `sources`, `next`, `answer`, `aspects/{key}`, `generate`, `import` | Can't start from a world (context, joins its cast) |
| Create with AI: the kinds list | `GET /api/creators/kinds` | npc_maker | none on v1 (`InterviewNew.kind` defaults `character`) | One kind; no list route |
| Create with AI: a player character | kind `player_character` in `services/creator_kinds.py` | unsure | none | No service makes one |
| Create with AI: a world (ends in a seed pack) | kind `world` | unsure | none to interview; the result could go to `POST NE /imports/seed-pack` | No service makes one |
| Create with AI: a campaign start (scenario, then the campaign) | kind `campaign` (`needs_world`) | unsure | none to interview; the result could go to `POST NE /scenarios`, `POST NE /campaigns` | No service makes one |
| Create with AI: download the generated files | `GET /api/creators/{iid}/files` | npc_maker | none on v1 (`GET NM /npcs/{npc_id}/card` after import) | Minor |
| NPC from a brief, cast from a document, test chat | none in Whimsy | npc_maker (new) | `POST NM /npcs/from-brief`, `NM /cast-from-document…`, `POST NM /npcs/{npc_id}/test-chat` | |

### Chat scenes

| Feature | Whimsy code today | Owner | Service endpoint(s) | Gap |
|---|---|---|---|---|
| Chat list, delete | `GET /api/sessions`, `DELETE /api/sessions/{id}`; `Shell.all_chats/delete_chat`; `ui/chats.py` | narrative_engine | `GET NE /chats`, `DELETE NE /chats/{chat_id}` | List has no last line or persona/character names |
| Start a chat (greeting, persona, scenario mode) | `POST /api/sessions`; `Library.start_chat` | narrative_engine | `POST NE /chats` (`template_id`, `player_id`, `greeting_index`, `scenario_id`) | x-1: needs the NE template id |
| Open a chat | `GET /api/sessions/{id}`; `bff/chat.Chat.open` | narrative_engine | `GET NE /chats/{chat_id}` | |
| A reply, streamed; Continue; Another take; direction | `POST /api/chat`; `Chat.send` | narrative_engine | `POST NE /chats/{chat_id}/turn` (`text`, `regenerate`, `continue_turn`, `direction`) | |
| Swipes | `PUT /api/sessions/{id}/swipe`; `Chat.swipe` | narrative_engine | `PUT NE /chats/{chat_id}/swipe` | |
| Edit, delete, truncate (Save & resend), clear | `PUT/DELETE /api/sessions/{id}/messages/{mid}`, `POST …/truncate`, `DELETE /api/sessions/{id}/messages`; `Chat.edit/delete/truncate_after/clear` | narrative_engine | `PUT`/`DELETE NE /chats/{chat_id}/messages/{message_id}`, `POST NE …/truncate`, `DELETE NE /chats/{chat_id}/messages` | |
| Chat options: side characters, story style, suggestions, guard | `PUT /api/sessions/{id}/options`; `Chat.set_options` | narrative_engine | `PATCH NE /chats/{chat_id}/options` | |
| Narrator, Write for me, suggestions | `POST /api/narrate`, `/api/draft`, `/api/suggest`; `Chat.narrate/draft/suggest` | narrative_engine | `POST NE /chats/{chat_id}/narrate`, `…/draft`, `…/suggest` | |
| Chat scene buttons (built-in, card's, scenario's, "Someone … knows") | `Chat.open` → `beats`; `whimsy_web/present.scene_beats` | whimsy UI only | composed from `GET NM /npcs/{npc_id}` (card) and `GET NE /scenarios/{item_id}`; sent as `…/narrate` `direction` | No server list (NE chat plan leaves it open) |
| Mood, relationship growth, milestones, emotion and intimacy reads (Fortuna first) | `services/emotion.py`, `relationship.py`, `fortuna.py`; `done` fields | narrative_engine | in `…/turn` `done` | Intimacy is off unless the project turns it on |
| Relationship strip and context override (power, social) | `GET/PUT /api/relationship`; `bff/memory.Memory.context/set_context` | narrative_engine | `GET`/`PUT NE /pairings/{template_id}/{player_id}` | |
| Starting relationship per pairing (family starts close) | none in Whimsy | narrative_engine (new) | `PUT`/`DELETE NE /pairings/{template_id}/{player_id}/default` | |
| Memory editor: this chat (pinned facts, summary) | `GET/PUT /api/sessions/{id}/memory`; `Memory.open/save`; `ui/memory.py` | narrative_engine | `GET`/`PUT NE /chats/{chat_id}/memory` | |
| Memory editor: long-term (facts, moments, history) | `GET/PUT /api/memories`; `Memory.open/save` | narrative_engine | `GET NE /pairings/{template_id}/{player_id}` (read), `PUT NE …/memory` | |
| Idle sweep into long-term memory | `POST /api/sessions/{id}/sweep`; `Chat.sweep`; timers in `appcode/whimsy.py` | narrative_engine (the timer stays in the UI) | `POST NE /chats/{chat_id}/sweep` | |
| Chat recall, story memory, lore by meaning | `services/memory.py`, `lore_recall.py` | narrative_engine | inside turns (NE chat plan S-10) | |

### Accounts, admin, settings, commands, shell

| Feature | Whimsy code today | Owner | Service endpoint(s) | Gap |
|---|---|---|---|---|
| Sign-in, accounts, roles | `whimsy_web/auth.py`, `services/auth.py`, `_seed_and_migrate` | dropped (jp-auth) | none in either spec | NE checks no token |
| Change own password | `POST /api/me/password`; `Account.change_password` | dropped (jp-auth) | none | |
| Users: list, create, delete, reset password (admin) | `GET/POST /api/users`, `DELETE /api/users/{uid}`, `POST /api/users/{uid}/password`; `Account.users/create_user/delete_user/reset_password` | dropped (jp-auth) | none | Who makes each player's project: unsure |
| Copy items into another user's library (admin) | `POST /api/users/{uid}/copy`; `Account.copy_sources/copy_to_user` | unsure | `GET NM /export?ids=` + `NM /imports`; NE has only the whole-project file | No per-item copy in NE |
| Memory and recall settings | `GET/PUT /api/settings`; `Account.settings/save_settings`; `ui/settings.py` | narrative_engine | `GET`/`PATCH NE /chat-settings` | |
| Context window | `AppSettings.context_limit`; `services/context.py` | narrative_engine | none | No setting |
| Disable thinking (`/no_think`) | `AppSettings.disable_thinking` | dropped | none (NE chat plan D-18) | |
| Theme | `AppSettings.ui_theme`; `Shell.set_theme` | whimsy UI only | none | No server place to keep it (unsure) |
| Backend status in the top bar | `GET /api/status`; `Shell.status` | narrative_engine | none on NE v1 (`GET /api/v1/health` is npc_maker's) | No status route |
| Health check | `GET /api/health` (`service.py`) | whimsy UI only | (Whimsy's own) | |
| The shell: rail of recent campaigns and chats, persona menu | `Shell.shell`; `appcode/whimsy.py` | whimsy UI only | `GET NE /campaigns`, `GET NE /chats`, `GET NE /players` | |
| Guide | `GET /pmedia/help.html` | whimsy UI only | | |
| `manage.py backends`, `probe` | `manage.py` | whimsy UI only | (probe the services' URLs instead of KoboldCPP) | |
| `manage.py users`, `reset-password` | `manage.py` | dropped (jp-auth) | none | |
| `manage.py import-world`, `rebuild-memory` | `manage.py` | narrative_engine | `POST NE /imports/seed-pack`; `POST NE …/memory/rebuild` | |
| `manage.py export-/import-library`, `export-/import-adventure` | `manage.py` | narrative_engine + npc_maker | as the library and adventure rows above | as above |

## Gap list

Cross-cutting first, then by area. Each says who should own it and what's missing.

- **x-1. Template link (narrative_engine, with npc_maker).** npc_maker owns the cards, but NE campaigns,
  chats, world casts, scenario casts and pairings all point at NE's own `Template` ids, and nothing keeps
  the two in step. `ports.Catalog.templates` is still NE's own catalog ("becomes npc_maker's template API",
  jp-parent #22). Today the only bridge is copying: `POST NE /imports/template` (card JSON in, a new
  template every time, no record of which NPC it came from) and `POST NM /npcs/from-profile` (the other
  way). Missing: NE reading templates from npc_maker (or a stored `npc_id` ↔ `template_id` link with an
  update path), so that a Studio edit, a portrait, an archive or a delete reaches campaigns and chats.
  Imports that create templates (seed pack, World Info, adventure pack, project file, cast `create_template`)
  should then create NPCs in npc_maker.
- **x-2. Auth on narrative_engine (narrative_engine).** NE's v1 has no security scheme and no token check:
  any caller can read or write any project ("No auth yet", jp-parent#14). npc_maker already checks
  jp-auth Bearer tokens per project. Missing: the same check on every NE `/api/v1/projects/{project_id}`
  route. Who creates each player's project (jp-auth/bifrost) is outside both specs: unsure.
- **Write for me in campaigns isn't streamed (narrative_engine).** `POST …/assist` `kind: write` returns
  one JSON answer; Whimsy streams the draft into the box. A streamed variant (as the chat's `…/draft`) is
  missing; `direction` maps to `input`.
- **Deleting a player character (narrative_engine).** `DELETE NE /players/{item_id}` is a plain record
  delete; Whimsy deletes the persona's chats and pairings too. Missing: the same cascade as
  `delete_template` (`chats.drop_template` has no player counterpart).
- **Active persona (narrative_engine, or whimsy).** Whimsy marks one persona `is_default` ("Use"), and new
  chats use it. NE has no such field and picks a project's only player when none is given (NE chat D-11).
  Missing: somewhere to keep it (a project setting in NE, or a Whimsy-side preference).
- **Persona export (narrative_engine).** No route gives a `whimsy_persona` file with secrets optional;
  `GET /players/{item_id}` is the raw record. Missing: `GET …/players/{item_id}/export?secrets=` (or the UI
  rebuilds `persona_io.export`, including `extra` round-tripping).
- **Persona portraits (narrative_engine), unsure.** A player's portrait is base64 inside `PlayerCharacter`,
  so lists and the rail carry every image whole, and there's no image URL to put in an `<img>`.
  Unverified whether `GET /players` includes `image`; if it does, a portrait route (as npc_maker's) is missing.
- **Chat presets are untyped (narrative_engine).** The eight starting numbers, the pairing, `style` and
  `scenario_note` live only in `Scenario.extra["preset"]` (parity D-28), which `POST /chats` reads. They
  work, but they aren't in the schema or documented for clients. Missing: typed fields, or a documented
  `extra.preset` shape.
- **Deleting a world (narrative_engine), behaviour.** NE refuses to delete a world that still has
  scenarios; Whimsy turned those scenarios plain. Either the UI asks the user to delete the scenarios first,
  or NE needs a "detach scenarios" option.
- **Adventure pack export (narrative_engine).** `GET /scenarios/{scenario_id}/adventure` exports a
  scenario, fresh start only, with all its templates and an optional player. Whimsy exports from a
  campaign, in `fresh` or `continue` mode (state and timeline), lets you choose which cards and members
  come along, and lists text that names the persona or account (`adventure_io.gather`/`mentions`).
  Missing: export from a campaign, continue mode, a cast choice, and the names warning.
- **Adventure pack import (narrative_engine).** `POST /imports/adventure` refuses `continue` packs (NE D-28);
  Whimsy imports both. Missing: continue packs (campaign state and timeline).
- **Library file (narrative_engine + npc_maker).** Whimsy's one `whimsy_library` zip becomes two files
  (`GET NE /export`, `GET NM /export`), and NE's carries no history: no campaigns, chats, memories or moved
  relationships (NE D-30). Missing: the backup and restore that moves history (NE#99), and an import for
  existing `whimsy_library` zips (whimsy#7's move of current libraries; nothing reads that format).
  Also: the `GET …/export` description in `openapi/v1.json` still says "campaigns with their history",
  which D-30 reversed.
- **Copy items to another player (narrative_engine), or drop.** The admin's "copy characters, personas and
  presets into another user's library" has an npc_maker half (`GET NM /export?ids=` then `NM /imports`),
  but NE can only move a whole project. Missing: a per-item copy (players, scenarios) between projects, or
  drop the feature.
- **Card delete (npc_maker + narrative_engine).** npc_maker has no hard delete (archive and restore only,
  its D-8); Whimsy deletes a card with its chats, pairings, memories and its places in worlds and scenarios.
  `DELETE NE /templates/{item_id}` does the NE half. Missing: what an archive means for NE (hide, or drop
  chats), via x-1.
- **Convert a non-standard character file (npc_maker).** Whimsy's "Import any character file" (#26) has the
  model rewrite plain text or odd JSON as a card. npc_maker has the code (`services/card_convert.py`,
  `Studio.convert` in its own page) but no v1 route. Missing: a streamed or job-based `…/npcs/convert`
  that returns an unsaved card (and keeps `import_source`).
- **Create with AI from a world (npc_maker).** Whimsy's interview can start from a world
  (`InterviewStart.world_id`): its rules, cast and lore titles are in every prompt, and Import adds the
  character to that world's cast. `InterviewNew` has only `kind` and `title`. Missing: a context input
  (world text, or an NE world id) and a way to join the result to a world (via x-1).
- **Create with AI: other kinds (owner unsure).** Whimsy makes a player character, a world (a seed pack)
  and a campaign start (a scenario, then the campaign) with the same interview. npc_maker registers only
  `character`, and has no kinds list route; NE has no interviews. Missing: an owner and endpoints for the
  three kinds, or a decision to drop them. If npc_maker keeps the interview engine, its results would go to
  `POST NE /imports/players`, `/imports/seed-pack`, `/scenarios` and `/campaigns`.
- **Create with AI: download generated files (npc_maker), minor.** `GET /api/creators/{iid}/files` gave the
  generated import files before importing; no v1 route. After import, `GET NM /npcs/{npc_id}/card` covers
  the character case.
- **Chat list rows (narrative_engine), minor.** `GET /chats` summaries have id, title, template, player,
  scenario, `updated_at` and a message count. Whimsy's chat list and rail show the last line, and the
  profile's Continue needs the latest chat for one character. Missing: the last message's text and a
  `template_id` filter (else the UI fetches every chat).
- **Chat scene buttons (narrative_engine), optional.** Campaigns list their buttons as `beats`; chats
  don't (NE chat plan, "Open for whimsy#6"). The UI can compose them from the card and the scenario, so
  this is only needed for one source of truth.
- **Context window setting (narrative_engine).** Whimsy lets each user cap the prompt window below the
  backend's (`context_limit`, 4096…131072, 0 = Auto). NE has no such setting for chats or campaigns.
  Missing: a per-project `context_limit` (in `chat-settings`, or a project setting both engines read).
- **Backend status (narrative_engine).** Whimsy's top bar shows whether KoboldCPP is up, its model and
  context. NE's v1 has no status or health route (the old Rhapsode app has `/api/kobold/status`, outside
  v1). Missing: `GET /api/v1/health` with the model backend's state.
- **Theme and other UI preferences (whimsy), unsure.** `ui_theme` was kept per account so it followed you.
  No service has a place for UI preferences; the choice is browser storage (per device) or a jp-auth
  profile field.
- **Fortuna in campaigns (narrative_engine), by decision.** Whimsy's campaign guard and promotion
  suggestions ask Fortuna first; NE uses KoboldCPP only for campaigns (parity D-7). Not a missing endpoint,
  but a speed difference (about 1.6 s against 3.3 s for the guard, per Whimsy's notes).

## Notes

- **Whimsy has no recap.** The issue lists it, but nothing in Whimsy makes one; NE's
  `GET …/campaigns/{id}/recap` (Mythwarden's) would be new to Whimsy.
- **Nothing serves accounts.** Users, passwords and the admin screens go to jp-auth, which isn't in either
  spec. With NE open to anyone (x-2), "a project per player" is only a convention until NE checks tokens.
- **The biggest gap isn't a route, it's x-1.** Almost every NE endpoint is there, but cards live in
  npc_maker and every NE feature names NE templates. Until that link exists, Whimsy would have to copy a
  card into NE (`/imports/template`) before each chat or campaign and track the mapping itself, and edits
  would drift.
- **Things to drop:** `disable_thinking` (Qwen3-specific, NE didn't port it), Fortuna's `compare` modes and
  their diagnostics logs, the admin "copy to user" (unless per-item copy is wanted), the user and
  password parts of `manage.py`, and the old `whimsy_library` format once current libraries are moved.
- **New things Whimsy gets for free:** recap, `whimsy_cast` import, starting relationships per pairing,
  the GM debug view's raw state and notes, NPC from a brief, cast from a document, test chat, and portrait
  generation (Whimsy removed ComfyUI on 2026-11-16).
- **Intimacy is off by default in NE** (chat plan D-14). Whimsy has to `PATCH …/chat-settings
  {"intimacy": true}` when it makes a project, or chats lose the physical side of the relationship.
- **Stream event names change:** chat tokens arrive as `text`, not `token` (NE chat D-6), and campaign
  turns can send `retry` and, with `changes_after`, `update`.
- **Upload sizes, unsure.** Whimsy uploads libraries and packs in 8 MiB parts because pytincture caps a
  request at 16 MiB. npc_maker's cast import takes parts; NE's `/imports/project`, `/imports/adventure` and
  `/imports/seed-pack` take one body. Whether NE has a body cap wasn't checked.
