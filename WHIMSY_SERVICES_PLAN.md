# Whimsy on the services

Status: approved 2026-12-10; changed 2026-12-15 by the owner (D-43: S-11 dropped)

Whimsy becomes MythWarden's single-player table (#1): the same page and look, but narrative_engine keeps
every world, scenario, player character, character, campaign and chat, and plays every turn. Whimsy keeps
no game data. Players sign in through jp-auth and each gets a project of their own. At cutover the live
install moves from El-Iguana/companion to this repo, as a fresh start: what players made comes over, the
play history stays in companion. The character library moves on to npc_maker in a later plan.

Tracker: #10. Planning issues: #1 (decisions), #2 (map: `docs/SERVICES_MAP.md`), #3 (engine catch-up, done in
narrative_engine), #4 (library), #5 (sign-in), #6 (rewire), #7 (data), #8 (remove the engine), #9 (cutover).

## Today

- **This repo is companion at `77cb735`.** The page is a pytincture app: browser code in `appcode/ui/`,
  BFF classes in `appcode/bff/` (account, campaigns, chat, creator, library, memory, people, shell, studio).
  Each BFF method imports `main` and calls its handler in-process (`main.campaign_turn`, `main.get_campaign`
  …); `main.py`'s own route table is no longer served (`docs/SERVICES_MAP.md`). Data is files under
  `data/u/<user id>/`; accounts are local (`whimsy_web/auth.py`, cookie sessions, an admin).
- **narrative_engine** (`JotunheimPress/narrative_engine`, container `narrative_engine`, `:7866` on the host,
  `narrative_engine:7860` on `ai-net`) serves `/api/v1/projects/{project_id}/…`: templates, players, worlds,
  scenarios, campaigns (turns as SSE, core AI, assist, recap, checkpoints, rollback, branch, preview,
  memory), chats and pairings (WHIMSY_CHAT_PLAN.md, live since 2026-12-10), imports (template, players,
  seed pack, World Info, whimsy-cast, adventure, project) and the project file (a clean start, its D-30). It
  checks no tokens (jp-parent#14) and has no health route.
- **MythWarden** is the model to follow: `catalog.py` calls narrative_engine with `httpx` from a plain module
  (pytincture re-runs BFF modules on every call), all its data in one project (`MYTHWARDEN_PROJECT`), NPCs as
  narrative_engine templates until narrative_engine#30. Its sign-in is still development accounts
  (`auth.py`); `jp_auth.py` is copied from npc_maker for later.
- **jp-auth** (bifrost) signs in accounts and owns projects; npc_maker's `services/jp_auth.py` is the client
  (`sign_in`, `refresh`, `me`, `projects`, `create_project`, `verify`). Its container on this machine has been
  stopped since 2026-12-08 (exit 135).
- **Gaps** are listed in `docs/SERVICES_MAP.md` ("Gap list"); this plan takes the ones its decisions need.

Must not touch: the live companion install (`companion` container, `../companion/data`) until S-13;
MythWarden's project and behaviour.

## Decisions

- **D-1: Whimsy is a frontend over narrative_engine; npc_maker comes later.** Its library lives as
  narrative_engine templates (as MythWarden's NPCs), and Studio, Discover, profiles, card import and export and
  portraits work on those. npc_maker (the library, Create with AI, portraits) is a later plan, after
  narrative_engine reads templates from npc_maker (narrative_engine#30). (owner, 2026-12-10; #1, #4) That plan is
  `NPC_MAKER_PLAN.md` (2026-12-14).
- **D-2: Keep Whimsy's look and flow.** The page stays; the BFF is rewired. No GM screens, no drafts. (owner)
- **D-3: Sign-in through jp-auth, a project per player.** On a player's first sign-in Whimsy creates their
  project in jp-auth (`create_project`, named `Whimsy: <account name>`) and uses its id as the
  narrative_engine project id; the project's chat settings get `intimacy` on. The page's session holds
  jp-auth's tokens, refreshed by the BFF; they never reach the browser's script. (owner: jp-auth; Claude:
  the naming and flow)
- **D-4: Runs as container and image `whimsy` on port 7861,** taking over companion's port at cutover;
  `companion:latest` stays as the way back until the first week of play is fine. Stays in El-Iguana. (owner)
- **D-5: Cutover is a fresh start** (its move dropped by D-43: nothing comes from companion). Cards, personas, worlds, lorebooks and scenarios (presets) move into each
  player's project; campaigns, chats, memories and relationships stay in companion, which is kept readable as
  the archive. (owner) So continue-mode adventure packs and `whimsy_library` history aren't needed.
- **D-6: Create with AI keeps all four kinds** (character, player character, world, campaign start) (owner).
  Until the npc_maker plan it stays in Whimsy's own code, with its own model calls, and saves what it makes
  through narrative_engine (`/imports/template`, `/imports/players`, `/imports/seed-pack`, `/scenarios`,
  `/campaigns`). "Import any character file" (the model rewrites a file as a card) stays with it. So Whimsy
  keeps one KoboldCPP client and its ComfyUI calls (portraits) until then. (Claude, from D-1 and the owner's
  "keep all four")
- **D-7: Dropped:** admin "copy to another user", the disable-thinking switch, Fortuna's compare modes,
  `manage.py`'s account and password commands (jp-auth owns accounts). (owner)
- **D-8: narrative_engine's own auth waits for jp-parent#14.** Whimsy checks the player's jp-auth session and
  calls only that player's project; narrative_engine still trusts its callers, as it does for MythWarden
  today. Cost: anyone who can reach narrative_engine's port can read any project, as today. (Claude)
- **D-9: The BFF hands the page today's shapes.** Each BFF method maps narrative_engine's answer to what
  `appcode/ui/` reads now, so the browser code changes only where a feature does. (Claude)
- **D-10: The service gaps this needs are built in narrative_engine, in a plan of its own there**
  (`WHIMSY_FRONTEND_PLAN.md`), one issue per gap; this plan's S-1 tracks it. Gaps solved in Whimsy instead:
  persona export (the BFF builds `whimsy_persona` from the record), card export (the BFF rebuilds the card from
  `extra.card`, as narrative_engine's `adventure.py` does), deleting a world that has scenarios (the page asks
  to delete them first), the theme (browser storage), chat scene buttons (the page builds them from the card
  and scenario, as today). (Claude)
- **D-11: Adventure packs:** import as narrative_engine does (`/imports/adventure`, fresh start); export from a
  scenario (`GET …/scenarios/{id}/adventure`). Export from a campaign, the cast choice and the "names you"
  warning go, until asked for. (Claude; cost: a smaller export dialog than #135's)

## Open questions

- **Q-1:** jp-auth's container is stopped. Starting it (and finding why it stopped) is a change to a running
  service: asked when S-3 is reached. (owner)

## Steps

### [x] S-1: narrative_engine serves what Whimsy needs
- Where: JotunheimPress/narrative_engine, its `WHIMSY_FRONTEND_PLAN.md` (D-10).
- Values: the gaps, each a step there:
  - `GET /api/v1/health`: up, the store, and the model backend (name, context window, reachable).
  - a per-project `context_limit` (0 = the backend's; 4096–131072), in `chat-settings`, read by chats and
    campaigns.
  - Write for me in campaigns streamed (`POST …/campaigns/{id}/draft`, SSE `text` then `done`, as the chat's).
  - deleting a player character takes its chats and pairings (as a template's do).
  - `chat-settings.default_player_id`: the player a new chat uses when none is given (Whimsy's "Use").
  - `GET …/chats` rows carry the last message's text, and take `?template_id=`.
  - the export route's description says "a clean start" (its D-30; it still says "with their history").
- Check: that plan's checks; every route in its `openapi/v1.json`.
- Needs: nothing.
- Ticket: #11
- Done 2026-12-10: narrative_engine's WHIMSY_FRONTEND_PLAN.md S-1 to S-8, merged in JotunheimPress/narrative_engine#109 (dfd5423) and #110; every suite passed on files and Postgres, 54 mutants caught; the running service rebuilt from it, `GET /api/v1/health` → 200, MythWarden `play.mjs all` PASS, 86 ok.

### [x] S-2: Clients for narrative_engine and jp-auth
- Files: `services/ne_client.py`, `services/jp_auth.py` (npc_maker's, copied whole), `tests/test_ne_client.py`.
- Interfaces: `NE(project_id)` with one method per route the BFF uses; `stream(path, body)` yields
  `(event, data)` from SSE, keeping narrative_engine's names (`text`, `retry`, `update`, `done`, `error`);
  errors as `ServiceDown` (unreachable, 503) and `Refused(status, problem)` (its problem+json). A plain
  module, so a client outlives a BFF call (as MythWarden's `catalog.py`).
- Values: `NARRATIVE_ENGINE_URL` (default `http://narrative_engine:7860`), `JP_AUTH_URL` (default
  `http://jp-auth:8080`); timeouts 5 s, none on a stream after its first byte.
- Check: `pytest tests/test_ne_client.py` against `httpx.MockTransport`: a stream split mid-event, a 503, a
  problem answer, a `retry` event.
- Needs: nothing.
- Ticket: #12
- Done 2026-12-10: `.venv/bin/python -m pytest -q tests/test_ne_client.py` → 26 passed (the routes checked against narrative_engine's `openapi/v1.json` at dfd5423); 21 mutants of `services/ne_client.py` caught; whole suite 968 passed, 1 skipped.

### [x] S-3: Players sign in through jp-auth and get a project
- Files: `whimsy_web/auth.py` (sign-in, session, refresh), `appcode/bff/account.py`, `appcode/bff/shell.py`
  (health).
- Values: D-3. The local accounts, invites and admin screens go, with Settings → Users and Copy to user. jp-auth has no
  pages, so Whimsy keeps a sign-up page by invite code (npc_maker's, copied); admins make invites in npc_maker
  (user, 2026-12-10). The top bar's
  health shows jp-auth, narrative_engine and its model (S-1's health route). A service down: the page says
  which, and nothing typed is lost.
- Check: tests with a fake jp-auth (sign-in, refresh, first sign-in makes the project once, a second doesn't);
  then by hand against the real jp-auth (Q-1).
- Needs: S-2. **Changes a running service when jp-auth is started: ask (Q-1).**
- Ticket: #13
- Done 2026-12-10: `pytest tests` → 997 passed, 1 skipped (`tests/test_web_sign_in.py` 30, mutation-checked);
  by hand against the real jp-auth in a test container (`whimsy-test`, :7881, scratch data): the first sign-in
  made one "Whimsy: <name>" project with intimacy on in narrative_engine, the second reused it (no create
  call), at `/whimsy/`. jp-auth had been stopped since 2026-12-08: it shut down cleanly with the desktop
  session's logout (exit 135 recorded by podman); started again, its monitor is outside any desktop session.

### [x] S-4: The library on narrative_engine templates
- Files: `appcode/bff/library.py`, `appcode/bff/studio.py`, `appcode/bff/people.py`.
- Values: D-1, D-9, D-10. Discover and profiles from `GET …/templates`; Studio saves with `PUT …/templates/{id}`;
  card import through `/imports/template`; card export rebuilt from `extra.card`; portraits generated as today
  (ComfyUI) and stored in the template's `image`. Deleting a card is `DELETE …/templates/{id}` (its chats and
  pairings go with it, narrative_engine's `drop_template`).
- Check: the library tests rewritten on a fake `NE`; by hand: import a V2 card, edit it in Studio, export it,
  and diff against the file imported (only fields Whimsy changes differ).
- Needs: S-2, S-3.
- Ticket: #14
- Done 2026-12-10: `pytest tests` → 1015 passed, 1 skipped (`test_library_ne.py` 12, `test_card_template.py` 6
  against narrative_engine's convert/adventure); 24 mutants caught. By hand, in whimsy-test against the live
  narrative_engine ("Whimsy: admin" project): a SillyTavern-style V2 PNG imported, personality edited as the
  Studio saves, exported as V2, diffed: the edit, plus what Whimsy's own export always adds (lore
  `extensions.whimsy` id/visibility, an empty book description; the same with Whimsy alone). Other apps'
  extensions, lore extensions and book settings came back unchanged. Test template deleted.

### [x] S-5: Personas, worlds, lorebooks and scenarios on narrative_engine
- Files: `appcode/bff/people.py`, `appcode/bff/campaigns.py` (worlds), `appcode/ui/worlds.py`, the presets
  views.
- Values: personas are `players` (the "Use" mark is `default_player_id`, S-1); presets are `scenarios` with
  `extra.preset` (narrative_engine's parity D-28); lorebooks are a world's or a card's `lore`, with knowledge
  visibility as narrative_engine keeps it. Persona export built in the BFF (D-10). Deleting a world with
  scenarios asks to delete them first.
- Check: tests on a fake `NE`; by hand: make a persona, a world with lore, a preset, and start a chat and a
  campaign from them (S-6, S-7).
- Needs: S-1, S-2, S-3.
- Ticket: #15
- Done 2026-12-11: `pytest tests` → 1032 passed, 1 skipped (`test_people_ne.py` 15, bodies checked against
  narrative_engine's own models); 24 mutants, 23 caught, the 24th a line that changed nothing (removed). By hand,
  in whimsy-test against the live narrative_engine ("Whimsy: admin"), through the BFFs: a persona (secrets,
  control), a world with lore (`min_stage` kept in the entry's extensions) and a preset (sliders in
  `extra.preset`, her/me/narrator beats stored as core/player/narrator, people, opening, lore) saved, read
  back equal, listed; the card's membership showed both; persona edited; Use set `default_player_id`;
  the world's delete refused while its scenario stood; World Info export; all deleted and the default restored
  (28/28). Starting a chat and a campaign from them waits for S-6 and S-7 (D-21).

### [x] S-6: Campaigns play on narrative_engine
- Files: `appcode/bff/campaigns.py`, `appcode/bff/memory.py`, `appcode/ui/campaign.py`, `appcode/ui/campaigns.py`.
- Values: turns stream from `POST …/campaigns/{id}/turn` (`text` events; `retry` restarts the shown reply;
  `update` after `done` carries the changes, with `changes_after`); "<name> responds" is `mode: "core"`;
  Narrate `mode: "narrate"`; Another take and Rewrite as narrative_engine's; Write for me streams (S-1);
  suggestions and recap from `…/assist` and `…/recap`; checked state and the change log from the campaign's
  events; saves from `…/checkpoints`, `…/rollback`, `…/branch`; the debug view from `…/preview`; cast circles
  from `…/cast`; memory views and rebuild from `…/memory`, `…/summaries`.
- Check: the campaign tests on a fake `NE`; then (GPU: ask) a 5-turn scripted play of the example world through
  the BFF against the live narrative_engine, with the first word, the core AI, a rollback and a branch working.
- Needs: S-1, S-2, S-3, S-5.
- Ticket: #16
- Done 2026-12-11: `pytest tests` → 1051 passed, 1 skipped (`test_campaigns_ne.py` 19; 31 + 4 mutants caught).
  Live, `whimsy-test` against narrative_engine and `koboldcpp-local`, the example world imported into
  "Whimsy: admin": 36/36 checks. Campaign made from the wizard's lists and on the rail; 5 turns (the first
  word, Old Tom made core AI and answering, "Tom responds", Narrate with a direction, a plain turn), 9–25 s
  each, every one with its `update`; suggestions, debug, export; rollback to a checkpoint (6 turns back to 2)
  and a branch from it; then the campaigns and everything the import made deleted. The first run found
  suggestions cut off by the client's 5 s timeout (D-29).

### [x] S-7: Chats play on narrative_engine
- Files: `appcode/bff/chat.py`, `appcode/ui/chat.py`, `appcode/ui/chats.py`.
- Values: `…/chats` (create from a card or a preset, turn, narrate, draft, suggest, takes, Continue, edit,
  delete, truncate, options), `…/pairings/{template}/{player}` (relationship, context, memory editor, and the
  new **default relationship**, narrative_engine's D-30), `…/chat-settings`; the chat list from S-1's rows.
- Check: the chat tests on a fake `NE`; then (GPU: ask) 5 turns of one chat through the BFF, the relationship
  strip moving and the memory editor saving.
- Needs: S-1, S-2, S-3, S-4, S-5.
- Ticket: #17
- Done 2026-12-11: `pytest tests` → 1092 passed, 1 skipped (`test_chats_ne.py` 25; 40 mutants caught). Live,
  `whimsy-test` (76526b4) against narrative_engine and `koboldcpp-local`, the example world imported into
  "Whimsy: admin": 41/41 checks. "Where you start…" set affection 40, trust 30 before the first chat and the
  chat opened there; 5 turns with Mara (two messages, Narrate, Continue with a note, a promise), 8–15 s each,
  plus Another take and a swipe back; the strip moved (affection 40 → 46.75, trust 30 → 35.5, Friend, with
  its milestone toast); suggestions with the option on; the memory editor saved a pin and a fact that came back
  as the user's; context set and cleared; the start kept but not applied after a chat; a scenario chat with
  its own relationship and no long-term memory; the rail, the cast card, the chat list, the profile, the sweep
  and clear; then everything deleted, the chat settings unchanged. The first run's two failures were the
  check's own (suggestions asked before switching the option on; the profile's persona in use isn't Wren).

### [x] S-8: Imports and exports through narrative_engine
- Files: `appcode/bff/library.py` (imports), the import and export dialogs.
- Values: seed packs, World Info, `whimsy_cast`, adventure packs (D-11) and character cards go to the matching
  `/imports/…` route; World Info and adventure export from narrative_engine's routes; the library file becomes
  narrative_engine's project file (`GET …/export`, `POST …/imports/project`): a clean start.
- Check: by hand, each example in `examples/` imported into a new project, and the project file from it
  imported into a second one: same worlds, scenarios, characters and personas.
- Needs: S-4, S-5.
- Ticket: #18
- Done 2026-12-11: `pytest tests` → 1097 passed, 1 skipped (`test_files_ne.py` 17; 28 mutants caught). Live,
  `whimsy-test` (9607dc0) against narrative_engine through `/pmedia` and the Campaigns BFF, two new projects:
  17/17 checks. `examples/worlds/lantern_harbor` (the only example) as a seed pack into A (3 characters, 1 persona,
  1 world, 1 scenario); A's library file (5.5 KB) into B: same names in every kind, same descriptions, "Added 3
  characters, 1 persona, 1 world, 1 scenario.", a second import "Nothing new to add."; Arrival as an adventure pack
  with Wren into B (dry run described it, the import made a new world and scenario); a broken pack 400 "Can't
  import it"; World Info A → B (5 notes, no warnings); no uploads left on disk; both projects emptied after.

### [x] S-9: Create with AI saves into narrative_engine
- Files: `appcode/bff/creator.py`, `services/creator*.py` (kept), `main.py`'s creator handlers (kept until the
  npc_maker plan).
- Values: D-6. The interview is unchanged; Import writes through narrative_engine: a character to
  `/imports/template`, a player character to `/imports/players`, a world to `/imports/seed-pack`, a campaign
  start to `/scenarios` and then `/campaigns`. A world interview reads its world from narrative_engine.
- Check: (GPU: ask) one interview of each kind in fast mode, imported, then opened in its view.
- Needs: S-4, S-5.
- Ticket: #19
- Done 2026-12-14: live, rebuilt from this branch with WHIMSY_NPC_MAKER=on, on KoboldCPP and the scratch account:
  a world, a character from that world, a player character and a campaign start, each in fast mode, imported
  into narrative_engine and read back there (42 checks pass; a second Import answers the same), then each opened in
  its view in a browser (6 of 6, no console errors). `pytest` → 1275 passed, 1 skipped.

### [x] S-10: Settings, and what was dropped
- Files: the settings view and BFF, `manage.py`, `services/fortuna.py`.
- Values: the context limit is narrative_engine's (S-1) per project; backend settings and model status come
  from its health; the drops of D-7 are removed with their tests; the theme moves to browser storage.
- Check: the settings tests; `grep -rn disable_thinking appcode services main.py` finds nothing.
- Needs: S-1, S-3.
- Ticket: #20
- Done 2026-12-15: `grep -rn disable_thinking appcode services main.py` finds nothing; `pytest` → 1276 passed,
  1 skipped (`tests/test_settings_ne.py` 8 passed); 8 mutants of the Settings BFF caught. D-41, D-42. Live, rebuilt
  from this branch, scratch account, in a browser: the model line, a window of 20000 set elsewhere shown and kept
  through a Save, summarize-after 200 kept, one change saved (narrative_engine's settings show only it changed),
  the theme kept by the browser across a reload; no console errors.

### [-] S-11: Each player's library moves into their project (dropped, D-43)
- Files: `manage.py move-to-services` (new).
- Values: D-5. For one companion user: cards → templates, personas → players (the one marked "Use" becomes
  `default_player_id`), worlds with their lorebooks → seed packs into `/imports/seed-pack`, presets →
  scenarios. Campaigns, chats, memories and relationships stay. Reads `../companion/data` read-only; writes only
  through narrative_engine; `--dry-run` reports counts and writes nothing; a second run skips what is there.
- Check: on a copy of `../companion/data`, into a throwaway project: counts match, a card, a persona and a world
  open and start a chat. Then the real move, per user, **asked first** (it writes to the live database).
- Needs: S-3 to S-8.
- Ticket: #21 (closed, not planned)
- Dropped 2026-12-15 (owner, D-43): nothing moves from companion.

### [x] S-12: The in-repo engine is removed
- Files: `services/campaign_*`, `cast*.py`, `memory.py`, `campaign_memory.py`, `campaign_recall.py`,
  `lore_recall.py`, `guard.py`, `extraction.py`, `knowledge.py`, `npc.py`, `scene_*`, `prompt_builder.py`,
  `context.py`, `world_io.py`, `adventure_io.py`, their `main.py` handlers, models and tests; `data/` layout.
- Values: D-6 keeps the Create with AI and card-convert code and one KoboldCPP client for them, and ComfyUI.
- Check: `pytest` passes; `grep -rln "KOBOLD" --include=*.py .` lists only the creator's files; README and
  CLAUDE.md describe Whimsy as a frontend over narrative_engine.
- Needs: S-4 to S-10.
- Ticket: #22
- Done 2026-12-15: `pytest -q` → 453 passed, 1 skipped; `grep -rln KOBOLD --include=*.py .` → `main.py` (Create
  with AI), `manage.py` (`backends`, its check) and `appcode/ui/settings.py` (a hint naming `KOBOLDCPP_CONTEXT`, not a call);
  README and CLAUDE.md describe a frontend over narrative_engine. D-44 to D-47.

### [x] S-13: Cutover (running services: ask)
- Files: README, CLAUDE.md, `Containerfile`, compose files, `run-podman.sh`, `frontend.json`; ai-stack's entry.
- Values: D-4. Rebrand ("Whimsy, MythWarden's single-player table"); `whimsy` on 7861 on `ai-net`, needing
  narrative_engine, Postgres and jp-auth; companion stopped, its image kept; the wiki copied and updated;
  jp-parent#43's revision posted (#1); companion's open engine issues moved to narrative_engine (#9).
- Check: a player signs in, finds their project's library, plays a campaign turn and a chat turn; MythWarden's
  `checks/play.mjs all` still passes. To undo: stop `whimsy`, start `companion` from `companion:latest`.
- Needs: S-12. **Changes running services: ask.**
- Ticket: #23
- Cut over 2026-12-15 (owner's yes): rollback image `localhost/whimsy:pre-s13`; new image 335 MB (491 before: the
  embedding model and onnxruntime, tokenizers, numpy went, D-46); `companion` stopped (its image kept) and its
  `frontend.json` moved aside to `frontend.json.retired-s13` in its checkout, so ai-stack lists only `whimsy` on 7861
  (`stack frontend remove` would delete companion's folder and image); `whimsy` on 7861 with `WHIMSY_NPC_MAKER=on`.
  Checked on the scratch account: sign-in, a library made and found, a campaign turn (11 s) and a chat turn (7 s)
  streamed and stored; the page on 7861 with no console errors; MythWarden `checks/play.mjs all` PASS. Wiki updated.
  Undo: `podman stop whimsy`, `podman start companion`, `git checkout frontend.json` in companion's checkout, and
  `run-podman.sh --port 7870` for this one. Then, with the owner's yes: jp-parent#43's revision posted and copied
  into `docs/stack-architecture.md` (jp-parent#105, `440e814`; #43 closed); companion unarchived, its six open
  issues closed with where each lives in narrative_engine (#80/#81, #31, #64, the built #163 and #164, and the new
  narrative_engine#130 for #154; GitHub can't transfer across owners), and archived again.
  Also left behind on the 7870 origin (browser storage is per port): unsaved Studio drafts, the theme and each
  campaign's Suggestions choice from the trial; `run-podman.sh --port 7870` once shows a draft again (D-37's cost).

### [ ] S-14: Archive companion
- Values: after the first week of play is fine (D-4): El-Iguana/companion archived with a README pointer here;
  references in companion-assistant, jp-parent, narrative_engine and npc_maker updated.
- Check: the archive banner on GitHub; `grep -rn "El-Iguana/companion"` in those repos finds only history.
- Needs: S-13, and the owner's word that the week went well.
- Ticket: #24

## Likely failures

1. **A turn's stream changes shape through the BFF** (narrative_engine's `text`/`retry`/`update` against
   Whimsy's `token`/`done`) → the BFF maps them, and `retry` clears the shown reply → S-2's tests and S-6's
   live play.
2. **pytincture re-runs BFF modules per call**, so a client or token made there is lost → clients live in plain
   modules (S-2), and a test calls a BFF method twice and sees one client → S-2.
3. **jp-auth or narrative_engine is down mid-play** → the page names the service, keeps the typed text, and a
   turn not finished stores nothing (narrative_engine's own rule) → S-3's tests with each one stopped.
4. **Portraits in lists are base64 in every record** (templates and players carry `image`) → lists ask only for
   what they show, or the page loads images per item; measured on a full project → S-4.
5. ~~The move meets a card or world narrative_engine refuses~~: no move since S-11 was dropped (D-43).

## Not doing

- npc_maker (library, Create with AI, portraits): a later plan, after narrative_engine#30 (D-1).
- Moving play history (campaigns, chats, memories): narrative_engine#99, not needed for D-5.
- narrative_engine's token checks (jp-parent#14, D-8).
- Sharing MythWarden's views (D-2); Fortuna in campaigns (narrative_engine's parity D-7).
- The dropped features of D-7.

## Decided while building

- **D-12: the client has every narrative_engine route but the GM's drafts**, not only those the map names:
  one method per `operationId`, same name, so the BFF steps never wait on the client, and a test checks the
  table against narrative_engine's spec whenever the sibling checkout is there. Cost if wrong: a few unused
  methods. (Claude)
- **D-13: a stream that ends or breaks before `done` or `error` raises `ServiceDown`.** narrative_engine
  always ends a stream with one of them, so anything else is a cut connection; the BFF says "try again",
  as for a 503. (Claude)
- **D-14: bifrost goes into the image at S-3, not S-2.** `services/jp_auth.py` needs the `bifrost` package
  (not on PyPI), and nothing imports it until sign-in is wired; the dev venv takes the checkout
  (`uv pip install -e "../bifrost[fastapi]"`). S-3 adds npc_maker's Containerfile stage (pinned
  `BIFROST_REF`) and the build context. Cost if wrong: none until S-3. (Claude)
- **D-15: a player's project is the one Whimsy remembers for them, else the oldest project they own named
  "Whimsy: <name>", else a new one.** A project they are only a member of is never taken: another owner
  could delete it. The remembered id is checked against jp-auth's list at sign-in, so a deleted project
  is made again. A new project gets `intimacy` on in its chat settings (Whimsy's chats are adult
  roleplay); if narrative_engine is down then, the next sign-in sets it. Cost if wrong: a second project
  for someone who renamed theirs. (Claude)
- **D-16: an account that can't create projects still signs in, without a project,** and Whimsy tries
  again at most every 30 s; the page says once to ask an admin (npc_maker → Settings → Accounts). Refusing
  the sign-in would hide why. Cost if wrong: screens that need a project answer empty until then. (Claude)
- **D-17: the local account records stay for `manage.py`** (`_save_user` and the lookups), unused by
  sign-in; S-10 decides what becomes of `manage.py`'s account commands and `rebuild_memory`. (Claude)
- **D-18: the AI Ecosystem's brand name goes from this repo** (user, 2026-12-10). The page is at `/whimsy/`;
  `whimsy_web`, `appcode/whimsy.py`, `whimsy.css`, `WHIMSY_*` settings, the `whimsy-data` volume, the cookie
  and every document. A card's Whimsy settings (reply length, people, scene buttons, starters, import
  source) move into `extensions.whimsy`, beside the RPG fields (`npc.app`, `npc.RPG_FIELDS`); older cards
  are moved when read (`CharacterCard._settings_key`, the one place the old key is written), and
  narrative_engine reads and writes the same key (its own PR). The `pt-` class prefix and the `/pmedia` and
  `/pstatic` routes don't spell the name and stay. Cost if wrong: browsers lose drafts and are signed out
  once (new storage and cookie names).
- **D-19: a session file nothing has written for 24 h is ended, here and at jp-auth,** at startup and after
  each sign-in (`auth.sweep`). No cookie outlives pytincture's absolute age (24 h, its default; a test pins
  it), and a session in use rewrites its file at every token refresh, so such a file can only be left
  behind, still holding a live refresh token. Cost if wrong: none for live sessions while the access token
  lasts less than 16 h. (Claude)

- **D-20: a card file is read here (`card_io`) and stored with `POST …/templates`, not sent to
  `/imports/template`.** That route takes card JSON only (no PNG) and has no dry run, while Whimsy already
  reads V2/V3 PNG and JSON and hands any other file to Create with AI's conversion (409 → `convert`).
  `services/card_template.py` maps a card to a template as narrative_engine's `convert.template_from_card`
  does and back as `adventure.template_out` does; `tests/test_card_template.py` compares the two against
  the sibling checkout when it is there. Whimsy's `pronouns`, `appearance`, `power_dynamic` and
  `social_acceptance` go in `extra.card.unmapped`, where narrative_engine's own import puts keys it doesn't
  map. Cost if wrong: narrative_engine's mapping changes and the two drift; the agreement test fails when
  that happens. (Claude)
- **D-21: until S-6 and S-7, chats, memory and campaigns still read cards from Whimsy's own files.** S-4
  moves the library screens (Cast, profile, Studio, pickers, card import/export, portraits) to templates;
  `main`'s chat, memory and campaign handlers keep `cur.cards`. A card made
  after S-4 can't be chatted with or put in a campaign until those steps. Deleting a card removes the
  template and still runs `main.delete_card` for what is local. The tests copy their local cards into
  the fake narrative_engine (`tests/ne_helpers.mirror_cards`) meanwhile. Cost if wrong: none once S-7
  lands; nobody plays the build between S-4 and S-7. **S-5 widens it the same way:** personas, worlds and
  presets are read and saved in narrative_engine by every screen, while `main`'s chat and campaign handlers
  (starting a chat or a campaign, a chat's persona) still read the local files until S-6 and S-7. Deleting a
  persona or a preset also runs `main`'s delete for what is local. (Claude)
- **D-22: when narrative_engine is down or the account has no project, a screen says so instead of
  failing** (`present.ne_failure`: `service_down` / `no_project`, wording in `present.SERVICE_DOWN` and
  `NO_PROJECT`). The shell still loads with an empty cast and `cast_error`, which the Cast screen shows;
  the card routes answer 503 (down) and 409 (no project). Cost if wrong: wording only. (Claude)
- **D-23: personas, worlds and presets map as narrative_engine's adventure packs map them**
  (`services/catalog.py`): a preset's sliders, `character_id`, `style` and `scenario_note` in the scenario's
  `extra.preset` (its `PRESET_ONLY`), `persona_id` as `player_id`, a lore entry's `min_stage` in its extensions,
  "Use" as `chat-settings.default_player_id`. Every save starts from the stored record, so what Whimsy doesn't
  show (a scenario's `premise`, a player's `groups`, other apps' `extra`) survives. A scene button's target
  `her`/`me` is narrative_engine's `core`/`player`, mapped both ways here; narrative_engine's own pack
  import turns them into `narrator` (a gap on its side, not this plan's). The membership rules of #90
  (joining a scenario joins its world, leaving a world leaves its scenarios) moved from `main` to
  `catalog.set_membership`, `leave_scenarios` and `join_world`. `tests/test_people_ne.py` validates the
  bodies with narrative_engine's own models when the checkout is beside this one. Cost if wrong: a field
  added on either side is dropped until it is added to the field lists; that test catches it on
  narrative_engine's side. (Claude)
- **D-24: World Info import and export stay Whimsy's code until S-8,** reading and writing the world in
  narrative_engine (`services/worldinfo.py` over `catalog`), as card import does (D-20). S-8 decides whether
  they move to narrative_engine's routes. Cost if wrong: none; S-8 replaces them. (Claude)
- **D-25: narrative_engine's campaign answers reach the page with Whimsy's names** (`services/campaign_view.py`):
  a campaign's and a cast member's `player_id` is `persona_id`, a member's `template_id` is `card_id`, both ways
  (the cast menu sends `template_id` and `create_template`), and a scene button's `core`/`player` is `her`/`me`
  (D-23). Everything else is the same shape, as narrative_engine's campaign code is a port of Whimsy's;
  `tests/test_campaigns_ne.py` checks the models still differ by only these names when the checkout is beside
  this one. A turn asks for `changes_after`, so the client reads on past `done` to the `update`
  (`ne_client.stream(after_done=…)`); an end or break after `done` is not a failure, as the turn is stored. A
  `retry` clears the reply shown, in a turn and in Write for me. Cost if wrong: a field renamed on either side
  shows empty until mapped; the agreement test catches it on narrative_engine's side. (Claude)
- **D-26: "Suggestions after each turn" is kept in the browser, per campaign** (`localStorage`,
  `whimsy.campaign.suggest.<id>`). narrative_engine's campaign options have reply length and the guard only (its
  parity D-25 left this to the page); Whimsy keeps no game data. Cost if wrong: the choice doesn't follow the
  player to another browser. (Claude)
- **D-27: the adventure pack dialog stays on Whimsy's own code until S-8,** so on a campaign played in
  narrative_engine "Share as an adventure pack" finds no campaign; S-8 replaces it with export from a scenario
  (D-11). Imports of packs still make local campaigns until then. Cost if wrong: none; nobody plays the build
  between steps (D-21). (Claude)
- **D-28: what a campaign screen shows around the story comes from narrative_engine's other routes:** the
  secrets the player has found out from the cast export's `facts` (the player's view; not `public`, or
  discovered), checkpoints from `…/checkpoints`, the debug view from `…/preview` and `…/debug`. The campaign list
  and the rail read each campaign's view for its place and last lines: one call per campaign listed (the rail
  at most 6). Cost if wrong: a slow list with many campaigns; a list route carrying place and date would fix
  it in narrative_engine. (Claude)
- **D-29: calls that run the model before they answer wait 300 s, not 5 s** (`ne_client.MODEL_OPS`: assist,
  recap, GM narration, memory rebuild, chat suggest, chat sweep). With 5 s, suggestions after a turn failed
  as "the story engine isn't answering" (live S-6 check). Streams are unchanged. Cost if wrong: a dead
  narrative_engine on one of these calls takes up to 5 minutes to report. (Claude)
- **D-30: narrative_engine's chats reach the page with Whimsy's names** (`services/chat_view.py`): `template_id`
  → `character_id`, `player_id` → `persona_id`, `scenario_id` → `preset_id`, and the four options from
  `options` onto the chat; a pairing view is the relationship summary the page reads, without its memory. Chat
  streams go through the same relay and pings as campaign turns (`campaign_view.relay`, `pinged`), and the page
  now clears a reply that narrative_engine restarts (`retry`). Cost if wrong: a renamed field upstream shows as
  a blank in the page; `test_the_names_mapped_are_narrative_engines` reads narrative_engine's models. (Claude)
- **D-31: "where a relationship starts" (narrative_engine's pairing default) is edited from the character's
  profile, "Where you start…",** for the persona in use, not from a chat: narrative_engine applies it at once
  only while the pairing has no chat (a scenario chat doesn't count) and remembers nothing, which Whimsy works
  out with the same rule from the chat list and the pairing, to say which happened. Cost if wrong: one more
  place to look for it; a chat menu entry could be added. (Claude)
- **D-32: the scenario wizard's "keep the relationship" mode is dropped** (owner, 2026-12-11): narrative_engine
  has only scenario chats with their own relationship. Picking a scenario always starts one; a plain chat keeps
  the lasting relationship.
- **D-33: the memory window checks both summaries before it writes anything,** with narrative_engine's own rule
  (`summary_moved`), so a conflict still saves nothing; narrative_engine merges the edit and checks each again
  as it writes. Deleting a card or a persona counts its chats from narrative_engine's list before the delete
  (narrative_engine drops them) and no longer calls `main`'s local cleanup. Memory and recall settings
  (`…/chat-settings`) stay with the Settings screen in S-10. (Claude)
- **D-34: character cards and personas keep Whimsy's own readers** and save through the mapping that matches
  narrative_engine's (S-4's D-20, S-5): a PNG card's chunks, the model conversion of any other file, the
  portrait made small and the persona formats are work narrative_engine's `/imports/template` and
  `/imports/players` don't do. Seed packs, adventure packs, World Info, campaign files and the library file go
  to its routes as they are. Cost if wrong: two readers of the same formats to keep in step;
  `tests/test_card_template.py` checks the mapping against narrative_engine's own. (Claude)
- **D-35: the library file is narrative_engine's project file** (`GET …/export`, `POST …/imports/project`): a
  clean start with characters, personas, worlds, scenarios, settings and where each relationship starts;
  campaigns, chats and memories stay. Uploads still come in ≤ 8 MiB parts (pytincture's 16 MiB body cap) and
  are sent whole: at most 512 MiB for a library (it is held in memory here, so well under narrative_engine's
  1 GiB) and 64 MiB for a pack (narrative_engine's). File calls wait `FILE_TIMEOUT` (120 s), not 5 s. Cost if
  wrong: a library over 512 MiB (portraits) can't come in through the page. (Claude)
- **D-36: "Share as an adventure pack" stays in a campaign's Saves tab and shares its scenario** (D-11), with
  the scenario's own persona if it names one (narrative_engine exports only that one); a campaign not started
  from a scenario has nothing to share. Campaigns also gets **Import a seed pack…** (a zip; what it made
  before is kept, never replaced) and **Import a campaign file…** (`whimsy_cast`, a new campaign). Replaces
  D-27. Cost if wrong: a scenario can't be shared without a campaign of it; a button in the scenario editor
  would add that. (Claude)
- **D-37: Whimsy V2 runs beside the original for trying it before the cutover** (the owner, 2026-12-11: "available
  from the dashboard to try inside my lan"): container `whimsy`, image `localhost/whimsy:latest`, port 7870 on all
  interfaces, its own `data/`; `frontend.json` names it (repo `whimsy`, brand "Whimsy V2") instead of the copy
  of companion's, and `run-podman.sh` no longer replaces `companion`. S-13 still moves it to 7861 and stops
  companion. Cost if wrong: players' sessions on 7870 end when the port changes (their library is narrative_engine's).
- **D-38: importing an adventure pack ends in a campaign, never on another screen** (owner, 2026-12-13: "an
  adventure pack should be a fully working process for a user", after a pack shared without its persona left
  the world and cast imported but no way to play them). With the pack's persona, the import starts the campaign
  as them and opens it. Without one, the new-campaign wizard opens on the pack's world and scenario, and "You
  play" can be **New persona…** (name, pronouns, a line or two), made by `Campaigns.create(…, new_persona)` in
  the same step. With no persona in use, the one a campaign starts as becomes it, so the page names who you are. The wizard no longer sends a player with no persona
  to Personas. Sharing ticks "Include the scenario's persona" by default and says what unticking means. Cost if
  wrong: a pack shared by someone who doesn't notice the box carries their persona (and its secrets, also
  ticked); the dialog names the persona beside the box. (Claude)
- **D-39: Create with AI's imports follow D-34** (S-9): a character saves as a template and a player character as
  a player through Whimsy's mapping (`cards.create`, `catalog.save_persona`), not `/imports/template` and
  `/imports/players`, as every other card and persona does; a world goes to `/imports/seed-pack` as a zip, and the
  review's check is that route's dry run (so its warnings are narrative_engine's); a campaign start saves its
  scenario (`catalog.put`), joins its members to the world, starts the campaign, marks the player character in use
  if none is (as `Campaigns.create`), and promotes the core AI by its member's `template_id`. A campaign that
  doesn't start leaves the scenario in Presets and the error says so. The review no longer checks a scenario's
  starting state with the local `campaign_store` (S-12 removes it); narrative_engine refuses a bad one at Import.
  The interviews themselves stay in `data/u/<uid>/creators/` (D-6). Cost if wrong: a world's review warns only
  what narrative_engine's importer warns. (Claude)
- **D-40: companion was archived on GitHub ahead of S-13/S-14** (owner, 2026-12-14: "archive the old whimsy"), and
  this repo moved to JotunheimPress/whimsy the same day (a transfer; issue numbers kept). The live companion
  container is untouched; S-13 still stops it. Left of S-14: the archived repo is read-only, so its README pointer
  needs an unarchive first (owner's call), and references in the other repos (most already updated by
  narrative_engine#129 and npc_maker#24). (owner)
- **D-41: Settings still opens when its settings can't be read.** With no project yet or narrative_engine down, the
  account part (password change) shows, with the reason in place of the story settings and no Save. Otherwise a
  player waiting for a project couldn't change their password. A bound narrative_engine refuses is named as
  "field: why", as the local check did. The context sizes offered stay Whimsy's list (narrative_engine takes any
  value in 4096–131072). (Claude)
- **D-42: what the drops leave behind.** An old `*_ENGINE=compare` runs `fortuna` (as any unknown value did);
  `run-podman.sh` now defaults all four to `fortuna`. Old `disable_thinking` and `ui_theme` keys in a settings file
  are ignored on load. The theme already lived in the browser's storage; the server copy and `Shell.set_theme`
  went, so each browser keeps its own colour. (Claude)
- **D-43: S-11 is dropped: nothing moves from companion.** (owner, 2026-12-15: "companion is no longer being
  developed. Whimsy v2 is the only relevant system", then "No, drop S-11".) Each player's Whimsy V2 project holds
  only what they make there; companion's data stays where it is, untouched. This replaces D-5's "cards, personas,
  worlds, lorebooks and scenarios move into each player's project". S-13 now needs only S-12. Cost if wrong: a
  player who wants their old characters imports them by hand (card files, World Info and seed packs still import).
- **D-44: what S-12 keeps that its Files line named.** `services/npc.py` stays: it is a card's RPG fields in
  `extensions.whimsy`, which the Studio, the card reader and Create with AI write and narrative_engine reads from the
  template. The parts of `prompt_builder.py` the frontend still needs (People, scene buttons, writing defaults,
  macros, caps) moved to `services/card_fields.py`, and Create with AI's name matching and JSON reading (from
  `cast.py` and `campaign_state.py`) to `services/names.py`, unchanged; `main._clean_world` moved to
  `catalog.clean_world`. Cost if wrong: none at run time; a later tidy can fold them elsewhere.
- **D-45: `main.py` is the signed-in context and Create with AI.** `Ctx` keeps `user`, `root`, `creators`, `project`,
  `session`; the library folders under `data/u/<uid>/` are no longer read (S-13's fresh start, D-43, never needs
  them). `manage.py` keeps `backends` and `probe`: libraries and packs move through the page. Cost if wrong: an old
  local library can't be exported from this repo; companion still can.
- **D-46: the image's embedding model and muninn stay until S-13.** Nothing in Whimsy embeds since S-12, but taking
  the model out changes the image build, which S-13 rebuilds anyway; muninn stays while `services/kobold.py` uses
  `muninn.text.strip_reasoning`. The Fortuna address and the `*_ENGINE` switches went now (nothing reads them; D-42's
  "compare runs fortuna" no longer applies). Cost if wrong: an image ~34 MB larger than needed until S-13.
- **D-47: the engine's docs stay, marked as history.** `MEMORY.md`, `RELATIONSHIP.md`, `PROMPT_BUDGET.md` and the
  engine plans keep what was decided and measured, which narrative_engine's port relied on; each opens with a note
  that the code is gone. `eval/` and `scripts/prompt_reuse.py` measured the removed code and went with it. Cost if
  wrong: readers skip a note and read stale design; the notes are one line at the top.
- **D-48: an admin manages accounts in Whimsy itself: add, list, rename, set a password, disable, delete.** (owner,
  2026-12-26: "this is way too complicated. If I am admin, I should be able to CRUD user accounts"; replaces D-15's
  account admin in npc_maker.) Adding takes a name and a first password, with no invite code, and the account can play at once.
  Deleting is jp-auth's: the account and the projects only it is in go, and it refuses for the only owner of a
  shared project. narrative_engine has no project delete, so their characters and games stay stored there with nobody
  able to open them. Cost if wrong: that data takes up space until narrative_engine can delete a project. (Claude)
