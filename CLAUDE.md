# Whimsy V2 — Project Context

The product is **Whimsy V2** (the user's name for it, 2026-12-10; the original Whimsy is El-Iguana/companion, archived), the
JotunheimPress/whimsy repo: **a frontend over narrative_engine** (WHIMSY_SERVICES_PLAN.md). **The AI Ecosystem's brand
name appears nowhere in this repo** (user, 2026-12-10), except in `models/schema.py`, which reads it as the card settings
key of cards made before then. The page is at `/whimsy/`, the server-side package is `whimsy_web`, the page's entry is
`appcode/whimsy.py`, the settings are `WHIMSY_*`.

**MythWarden's single-player table**: a self-hosted **RPG campaign and character-card roleplay app**. The page is **pytincture + wapyt** (Python in the
browser, `appcode/`), laid out after Emberfolk; plan and decision log in `PYTINCTURE_PLAN.md`. Whimsy keeps no game of
its own.

**The screens and the code use different names** (CLEAR_START_PLAN.md D-1, D-2; user, 2026-12-28). Text a person reads, and
what the AI reads in Create, uses the first column; code, addresses, BFF methods and narrative_engine keep the second.
`tests/test_words.py` fails on "scenario", and on "setting" for a place, in a screen's text. "World" on screen is not `world` in the
code. "Settings" is only the app's own.

| on screen | in code | |
|---|---|---|
| World | world, `kind: "setting"` | the fiction: what holds in every era; not played in |
| Era | world | one time in a World; with no `builds_on` it is a World of its own |
| campaign | scenario, preset with a world | a story in an era |
| playthrough | campaign, `#/campaign/…` | one time it is played; said only where a campaign has several |
| one-off scene | chat with a preset (`scenario`) | a chat that doesn't change the relationship |

The services:

| service | what it is to Whimsy |
|---|---|
| **narrative_engine** (`NARRATIVE_ENGINE_URL`) | the store and the storyteller: cards (templates), personas (player characters), worlds, scenarios, chats, campaigns, memory, chat settings, imports and exports. One project per player |
| **jp-auth** (bifrost, `JP_AUTH_URL`) | accounts, sign-in, projects |
| **npc_maker** (`NPC_MAKER_URL`, with `WHIMSY_NPC_MAKER=on`) | characters and portraits for a moved project |
| **KoboldCPP** (`KOBOLD_URL`) | only **Create with AI** and the **card converter** (D-6); narrative_engine has its own connection to it |

**The in-repo engine is gone (S-12, 2026-12-15).** The prompt building, memory, relationship, mood, guard, extraction,
campaign store and cast code, their handlers, models, tests and `eval/` went; narrative_engine was ported from them
(narrative_engine PRs #10–#16) and owns that behaviour now. Their design notes stay as history: `RPG_PLAN.md`, `MEMORY.md`,
`MEMORY_PLAN.md`, `MEMORY_CORE_PLAN.md`, `RELATIONSHIP.md`, `RELATIONSHIP_PLAN.md`, `PROMPT_BUDGET.md`,
`PROMPT_CACHE_PLAN.md`, `SCENE_SYNC_PLAN.md`, `ADVENTURE_PACK_PLAN.md`, and this file before S-12 in git.

**Text roleplay only (since 2026-11-07).** Voice, the VRM avatar, the desktop shell and assistant mode are in
El-Iguana/companion-assistant. **No expression sprites (since 2026-11-16):** a card saved with sprites keeps the one it
showed as its portrait (`CharacterCard._sprite_portrait`) and drops the sprite fields when it is next written.

## Running

```bash
./run-podman.sh              # build (first run) + start: http://127.0.0.1:7861/
./run-podman.sh --rebuild    # REBUILD after ANY code/static change (baked into the image)
WHIMSY_NPC_MAKER=on ./run-podman.sh --rebuild   # with npc_maker for characters and portraits
# logs: podman logs -f whimsy ; stop: podman stop whimsy
```

**`http://<host>:<port>/`, any device on the LAN, plain HTTP.** Whimsy is a local product for whoever installs it;
security against the LAN is not a goal. pytincture's `allow_development_auth_origin` mode signs users in over HTTP on
whatever address the browser used, but answers 403 to non-loopback clients, so `service.LanAsLoopback` (outermost)
presents every client as 127.0.0.1. `localhost` is redirected to `127.0.0.1` (`service.LocalhostRedirect`) so this
computer keeps one sign-in. The session cookie key is `data/auth/pytincture.key`.

The container runs **`service.py`**: the pytincture app, `/pmedia` (`whimsy_web/media.py`) and `/api/health`. `main` holds
the signed-in context (`Ctx`) and Create with AI's handlers; `main.app`'s routes are not served, the Create BFF calls the
handlers directly.

```bash
# host-side dev against a THROWAWAY data dir — never the real data/:
uv venv --python 3.13 .venv && uv pip install --python .venv/bin/python -r requirements.txt pip pytest \
    ~/Development/Pytinc/wa_pytincture_widgetset   # or git+https://github.com/WAwesome-AI/wa_pytincture_widgetset.git@<WAPYT_REF>
uv pip install --python .venv/bin/python -e ../muninn       # kobold.py uses muninn.text.strip_reasoning
PYTHON=$PWD/.venv/bin/python ~/Development/Pytinc/wa_pytincture_widgetset/scripts/dev_wheel.sh appcode
WHIMSY_DATA_DIR=/tmp/whimsy-dev scripts/web-dev.sh start   # :7871 (WHIMSY_DEV_PORT), pidfile; stop|restart|log
WHIMSY_URL=http://127.0.0.1:7871 WHIMSY_USER=… WHIMSY_PASS=… \
  CHROME=~/.cache/ms-playwright/chromium-1243/chrome-linux64/chrome \
  uv run --with playwright python tests/smoke_web.py      # every screen, fails on any console error
.venv/bin/python -m pytest -q                              # the suite (~30 s)
```

| var | default | what |
|---|---|---|
| `WHIMSY_PORT` | 7861 | listen port **and** the port in the address bar — publish it on the same number |
| `WHIMSY_BIND` | 127.0.0.1 | listen address; the image sets 0.0.0.0 |
| `WHIMSY_DATA_DIR` | `./data` | another data dir (dev/test); read by `main.py` |
| `JP_AUTH_URL` | `http://jp-auth:8080` | accounts |
| `NARRATIVE_ENGINE_URL` | `http://narrative_engine:7860` | the game |
| `NPC_MAKER_URL` · `WHIMSY_NPC_MAKER` | `http://npc_maker:7865` · `off` | characters and portraits from npc_maker |
| `KOBOLD_URL` | `http://koboldcpp:5001` | Create with AI and the card converter |

Health: `GET /api/health` (public, `{"ok": true}`) — what `stack status` and the compose healthchecks probe.
**`data/` is a mounted volume; code is baked in — rebuild after edits.** `podman exec` needs `-i` to receive a stdin heredoc.

### Installing elsewhere: compose

**INSTALL.md** is the user guide: Windows/macOS/Linux, Docker or Podman. `run-podman.sh` is the workstation path.

| file | what |
|---|---|
| `compose.yaml` | container `whimsy`, `127.0.0.1:${WHIMSY_PORT:-7861}`, named volume `whimsy-data`, backends at `host.docker.internal` |
| `compose.koboldcpp.yaml` | KoboldCPP container (`backends/koboldcpp/`, official CUDA binary) + `KOBOLD_URL=http://koboldcpp:5001` |
| `compose.gpu.docker.yaml` / `compose.gpu.podman.yaml` | its GPU: `deploy…devices` vs CDI `nvidia.com/gpu=all` + `label=disable` |
| `compose.ai-stack.yaml` | join external `ai-net`, backends by name |
| `compose.host-network.yaml` | standalone (not an override): Linux, backends on 127.0.0.1; uvicorn binds 127.0.0.1 itself |

`manage.py`: `backends` (is KoboldCPP answering?) and `probe HOST PORT` (can this container reach it?). Accounts are
jp-auth's (D-7) and libraries and packs move through the page (narrative_engine's files), so it has nothing else.

Traps, all measured:

- **Podman ignores Docker's GPU form.** `deploy.resources.reservations.devices` gives the container no GPU and no error,
  so there are two GPU files.
- **From a bridge network, `host.*.internal` does not reach 127.0.0.1-only host services** (connection refused; an
  all-interfaces port is reachable). Hence `compose.host-network.yaml` and `manage.py probe`.
- Podman drops the Containerfile `HEALTHCHECK` without `--format docker`, so compose carries its own.
- `llm-models/` is mounted `:z`; only ever point it at a dedicated folder.
- **amd64 is pinned in `run-podman.sh`, never in the Containerfile.** Compose installs build for their own machine —
  Apple Silicon included — so the Containerfile must stay unpinned.
- The image installs muninn only for `kobold.py`'s `muninn.text.strip_reasoning`; the baked embedding model went at S-13.

## File structure

```
main.py                 # Ctx (the signed-in player: user, data root, creators folder, project, session) and
                        #   Create with AI's handlers (/api/creators…, not served) + the KoboldCPP client
service.py              # the server: pytincture app + /pmedia + /api/health; localhost -> 127.0.0.1
run.py                  # dev launcher (service:app, autoreload)
manage.py               # backends, probe
models/schema.py        # Pydantic models: CharacterCard (V2/V3), LorebookEntry, Persona, RelationshipPreset (a
                        #   scenario), World, User, OpeningMessage, and Create with AI's Interview models
services/
  ne_client.py          # narrative_engine client: NE(project, token); Refused, ServiceDown; health()
  cards.py · card_template.py   # cards as narrative_engine templates (S-4, D-20)
  catalog.py            # personas, worlds and scenarios as narrative_engine keeps them (S-5, D-23); clean_world
  chat_view.py · campaign_view.py   # narrative_engine's chats and campaigns in the page's shapes (S-6, S-7)
  card_io.py            # V2/V3 PNG (tEXt chara/ccv3) + JSON import/export
  card_convert.py       # any character file -> a card, by the model (#26)
  card_fields.py        # a card's and a persona's own fields, cleaned: People, scene buttons, writing, macros, caps
  npc.py                # a card's RPG fields in extensions.whimsy (speech style, goals, secret ids, agency, groups)
  persona_io.py         # persona import/export and the clean-up every saved persona goes through
  creator.py · creator_kinds.py   # Create with AI: the interview and its kinds (S-9 saves into narrative_engine)
  creator_story.py · ready_made.py · adopt.py   # the guided first story · Lantern Harbor, ready to play · playing one of the cast, Copy as persona
  names.py              # name matching and a model's JSON, for Create with AI
  kobold.py             # KoboldCPP client (Create with AI, the card converter)
  jp_auth.py · web_sessions.py   # jp-auth client; sessions and each account's project
  npc_client.py · npc_creator.py · npc_looks.py · npc_move.py   # npc_maker (NPC_MAKER_PLAN.md)
  atomic.py             # write_text (temp file + fsync + os.replace)
appcode/                # pytincture modules_path: whimsy.py (the page), ui/ (screens), bff/ (BFF classes),
                        #   static/whimsy.css (served at /pstatic), wapyt-99.99.99-*.whl (git-ignored)
whimsy_web/             # server-side plain modules (never shipped to the browser): auth (login hook, ctx_for) ·
                        #   login_page · sign_in_failover · signup · media (/pmedia) · image_cache (portraits the browser
                        #   may keep) · pictures (small WebP for the screens, full PNG to download) · present (shared formatting) ·
                        #   assets/help.html
tests/                  # conftest.py: FakeNE (narrative_engine's routes, in memory; ne_campaigns, ne_chats, ne_files),
                        #   the fake jp-auth (fake_auth.py), and `cur`, a signed-in player; ne_helpers.put/ne_world/ne_chat
                        #   put items into the fake. smoke_web.py: Playwright, every screen (WRITES: scratch accounts only)
data/auth/              # pytincture.key · sessions/<sha256>.json (0600) · projects/<account>.json
data/u/<uid>/creators/  # Create with AI's interviews
```

## Auth and players

**Sign-in is jp-auth's (S-3).** Whimsy keeps no accounts of its own.
- **Session:** pytincture's signed cookie carries only `{"session": <id>}`. The jp-auth tokens stay server-side:
  `services/web_sessions.py` keeps each session in `data/auth/sessions/<sha256 of id>.json` (0600) with the refresh
  token; access tokens live in memory (`whimsy_web/auth.py`). **The browser never holds a jp-auth token; never log or
  return a password or refresh token.**
- **`ctx_for(claims)`** is async: it reads the session, asks jp-auth `me` at most every 30 s (signed out or refused →
  the session ends), and returns a `main.Ctx` with `project` (the player's narrative_engine project).
- **Project per player** (D-15, D-16): remembered in `data/auth/projects/<account>.json`; else the oldest they own named
  "Whimsy: <name>"; else made (needs `can_create_projects`), with intimacy turned on. No right to create: signed in
  without a project, retried every 30 s, and the page says to ask an admin.
- **Sign-up** by invite code (`whimsy_web/signup.py`); an admin adds, renames, disables and deletes accounts in Settings → People (`Account.users()` …, D-48); invite codes are made in npc_maker. Password change
  goes to jp-auth (Settings).
- Tests sign in through `tests/fake_auth.py` (bifrost's real app on an in-memory store); `tests/fake_auth_server.py`
  runs it on a port for the browser smoke test.

## What lives where in narrative_engine

- **Cards are templates** (S-4): `services/cards.py` and `services/card_template.py` (card ↔ template, D-20).
- **Personas, worlds and scenarios** (S-5): player characters, worlds and scenarios, mapped by `services/catalog.py`
  (D-23); "Use" is narrative_engine's `default_player_id`.
- **Who a campaign turn is to** (`TURN_TO_PLAN.md`): the To picker (`#cg-to` in `ui/campaign.py`: Auto,
  Everyone, each character in the scene) is kept per campaign in the browser (`TO_KEY`) and sent as the
  turn's `to` by Send and Another take only. A pick who left the scene, a New scene or a refusal puts it
  back to Auto.
- **Campaigns** (S-6): `appcode/bff/campaigns.py` calls its campaign routes and `services/campaign_view.py` maps the
  answers (`player_id`→`persona_id`, `template_id`→`card_id`, scene-button targets; D-25). A turn streams with
  `changes_after`. "Suggestions after each turn" is in the browser (D-26).
- **Chats** (S-7): `appcode/bff/chat.py`, `memory.py` and the chat parts of `library`, `shell` and `people` call its
  `…/chats` and `…/pairings` routes; `services/chat_view.py` maps the names (D-30). A scenario always makes a scenario
  chat (D-32). "Where you start…" on the profile sets the pairing's default relationship (D-31);
  its "Start as" list is `appcode/ui/start_presets.py`, without the romance group when `services/ages.py` reads either
  of the two as under 18.
- **Files** (S-8): the library file is its project file (`/pmedia/library/…`, D-35), adventure packs share a campaign's
  scenario (`/pmedia/adventure/…`, D-36), and seed packs (`/pmedia/seedpack/…`), World Info and campaign files go to its
  `/imports/…` routes. Cards and personas keep Whimsy's readers (D-34).
- **Settings** (S-10): `appcode/bff/account.py` reads and PATCHes the project's `chat-settings` (memory tuning and
  `context_limit`) and shows the model and its window from narrative_engine's health. With no project or narrative_engine
  down the account part still shows. The theme is the browser's own (`whimsy.theme` in local storage).
- **Characters from npc_maker** (`NPC_MAKER_PLAN.md`; `WHIMSY_NPC_MAKER=on`): a session's access token is for the
  player's project, and every narrative_engine call sends it (`NE(project, token)`); after sign-in
  `services/npc_move.py` moves the project's characters to npc_maker in the background (`moved_at` in the project file;
  retried at the next sign-in). On a moved project the Studio has npc_maker's Looks and portrait panel
  (PORTRAIT_PARITY_PLAN.md), the rail has **Portrait style**, and Create with AI's character interviews (ids `npc-…`,
  `services/npc_creator.py`) run on npc_maker, and only those ask what the character is based on (`appcode/ui/basis.py`;
  hidden when npc_maker's view has no `basis`). `test_on_npc_maker` reruns the character suites with the fake refusing
  writes without the token.

## Whimsy's own features

- **Create with AI** (#61–#65, S-9): `services/creator.py`, the page `appcode/ui/creator.py` at `#/create-ai`, handlers in
  `main.py`, interviews in `data/u/<uid>/creators/`. A guided interview, one question at a time about a kind's checklist
  (`Kind`: aspects + `generate` / `check` / `do_import`), with suggested answers, You decide, Skip, hand edits, source
  documents (text, Markdown, JSON, HTML, Word, PDF) read into notes per aspect. Kinds (`services/creator_kinds.py`):
  `character`, `player_character`, `world` (a seed pack whose review is narrative_engine's dry run), `campaign` (a
  scenario, then a campaign). Each reads the world, cast and personas from narrative_engine and imports there (D-39).
  Token budgets are generous (600+): the model spends some on stripped reasoning. Tests: `test_creator`,
  `test_creator_kinds`, `test_creator_npc`.
- **The Hub** (jp-parent `docs/spec-content-hub.md` S-7; `appcode/bff/hub.py`): narrative_engine adds Worlds, eras and characters
  (`…/hub/*`), npc_maker portrait styles; Whimsy reads no hub itself. An era asks which World, which characters, then
  shows the dry run. The page is told how many secrets an item has, never what they say, and a style is never made the
  default. **Sharing** (S-8, admins; `ui/hub_share.py`, `HubPage.share_*`): narrative_engine makes the file (npc_maker a
  portrait style's), npc_maker takes it with the admin's own token and checks again; only the texts that were read go out (`_read_mark`), since making a file
  uses up a version. The page already says World and Era for `setting` and `world`. Tests: `test_hub`; in a browser over real services,
  `WHIMSY_SMOKE=hub` with `tests/seed_hub.py`.
- **Writing style** (`ui/writing_style.py`; narrative_engine's `WRITING_STYLE_PLAN.md`): a box in the World, era and campaign
  editors. The AI obeys it as a rule, so one from a file or the Hub arrives off, the Worlds page says so, and only the tick
  turns it on. The box links to the wiki's Writing-Styles page. Tests: `test_writing_style`; `style_steps` in the browser.
- **Import any character file** (#26): `card_io.import_card_bytes` imports a standard card (V2/V3, a bare card dict,
  the old Pygmalion/W++ file) and raises `NeedsConversion` for anything else; the Studio sends the text to
  `Studio.convert` (`@bff_stream`: `progress` every 3 s, then `done` with an unsaved card). Code copies what has a
  clear structure word for word (greetings, examples, lists of named things as lore); the model writes the rest. The
  original file is kept in `extensions.whimsy.import_source`. Tests: `test_card_convert`.
- **A card's own fields** (`services/card_fields.py`, `services/npc.py`): People (`extensions.whimsy.people`, at most
  20), scene buttons (`scene_beats`, `{label, direction, target, fill}`), writing defaults (`writing`), RPG fields;
  narrative_engine reads them from the template. Tests: `test_people`, `test_batch3`, `test_card_settings_key`.
- **Personas** (`services/persona_io.py`): Whimsy's `whimsy_persona` file, the RPG brief's seed shape and SillyTavern's
  persona backup in; export can leave the secrets out. Tests: `test_persona_character`.

## Frontend map (appcode/)

Python in the browser (Pyodide + wapyt). **Gotchas that cost time:** BFF modules are re-executed per call (no state;
import plain modules inside methods; never import one BFF from another — shared helpers go in `whimsy_web/present.py`);
async exports are awaited directly, sync ones get `_async`; never destroy a proxy inside its own callback;
`overflow: clip`, not `hidden`, on fixed-height boxes (`focus()` scrolls `hidden` ones).

| file | what |
|---|---|
| `whimsy.py` | the shell: menu (Play, Worlds, People, Chats, Hub; recent campaigns and chats except on Play; persona menu, theme, sign out), the tabs under it, top bar (search, model status, Create), hash routing, mobile drawer |
| `ui/menu.py` | the menu and its tabs as data, and which part an address lights up |
| `ui/play.py` · `ui/play_rows.py` | **Play**, home: the last story, unfinished setups, others; for a new player, the ready-made story or the guided setup · its rows, no browser |
| `ui/setup.py` · `ui/setup_text.py` | the guided setup at `#/new-story` (CLEAR_START_PLAN.md S-8), over `services/creator_story.py` · its words, no browser |
| `ui/play_as.py` · `ui/world_rows.py` · `ui/campaign_row.py` | who can be played, one of the cast included · the Worlds page · the Campaigns page, all without a browser |
| `ui/discover.py` · `ui/profile.py` | the **Cast** page (People): filtered by world, campaign and tag · a cast member's profile (greetings, start / continue a chat, worlds and campaigns) |
| `ui/chat.py` · `ui/chats.py` | a chat (bubbles, streaming + Stop, swipes, the roleplay bar, scene buttons) · all chats |
| `ui/studio.py` | the card editor: every V2/V3 field, greetings, lorebook, People, scene buttons, portrait, import / export / convert |
| `ui/shared_secrets.py` | **Shared secrets** in the editors of a World, an era and a campaign (SHARED_SECRETS_PLAN.md): lore entries with `guarded` and `cover`, over `services/secret_words.py` (words to suggest, too common, refusals). `LorebookEntry` must keep both fields: every save sends the lore back whole. In play: the `writing` event names who is answering, and the Scene tab's Let someone in on it is `Campaigns.let_in` (the service's `tell`). No browser |
| `ui/style_pick.py` | the Style picker beside Generate portraits: its options, no browser |
| `ui/people.py` | personas + scenarios (presets) |
| `ui/campaigns.py` · `ui/campaign.py` · `ui/worlds.py` | campaign list + wizard · one campaign (story, cast circles, scene, saves) · world + lorebook editor |
| `ui/adventure.py` · `ui/packs.py` | adventure packs: share and import · the Adventure Packs page |
| `ui/hub.py` · `ui/hub_text.py` | the **Hub**: Worlds and eras, characters and portrait styles others shared, to add · its words |
| `ui/hub_share.py` | **Share to the hub…**, for admins: what it is, every text that goes out, then the hub |
| `ui/creator.py` | Create with AI |
| `ui/portraits.py` | **Portrait style** (a project on npc_maker only) |
| `ui/settings.py` | settings (narrative_engine's: model line, context window, memory), password, the guide |
| `ui/memory.py` | a chat's Memory and Relationship-context modals |
| `ui/common.py` | spawn, Listeners, Modal, toast/failed, csrf_token, avatar/portrait helpers |
| `bff/*.py` | `shell`, `library`, `chat`, `studio`, `people`, `account`, `memory`, `campaigns`, `packs`, `hub`, `creator`, `portraits` |

## Conventions & gotchas

- Rebuild after code/template/static edits (`./run-podman.sh --rebuild`); `podman exec -i` for heredocs.
- **A BFF argument that may be `None` must be annotated `X | None`.** pytincture checks every BFF argument against its
  annotation before the method runs. `tests/test_bff_signatures.py` scans every BFF method for it.
- **Streams send `{"ping": true}` after 10 s of silence** (`main._keepalive` for Create with AI, `campaign_view.pinged`
  for campaign turns): pytincture closes a BFF stream after 30 s without an item. Every client ignores unknown events.
- **A narrative_engine failure** is `ne_client.Refused` (`.status`, `.detail`, `.problem`, `.code`) or `ServiceDown`;
  `whimsy_web.present.ne_failure(exc)` turns either into the page's dict. A 422 carries `errors: [{loc, msg}]`.
- **Tests never touch a real data dir or service** (`tests/conftest.py`): a throwaway `WHIMSY_DATA_DIR` is set before
  any import, FakeNE stands in for narrative_engine, and a model call a test didn't stub raises.
- **Container TZ.** `run-podman.sh` derives `TZ` from the host (`compose.yaml` defaults it).
- CSS (`appcode/static/whimsy.css`): an element with its own `display` beats the `hidden` attribute, so each such rule
  carries a `[hidden] { display: none }` partner; accessible hidden radios use `opacity: 0`, not `display: none`.
- All characters adult.

## Roadmap / next

- **S-13: the cutover** (WHIMSY_SERVICES_PLAN.md): Whimsy V2 takes the original's port and place; a fresh start (D-5,
  D-43). Changes running services: ask first.
- **S-14** per D-40.
