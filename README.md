# Whimsy V2

**MythWarden's single-player table**: a self-hosted, fully-local **RPG campaign app**, with one-on-one
chat scenes on the side:

- **RPG campaigns** (the main way to play): a game-master narrator runs a persistent story in a
  world, voicing every character in it, while you play one character of your own. A side
  character can become the scene's **core AI**, played from their own point of view while the
  narrator runs the rest. The story keeps track of who knows what, and you can save, go back
  and branch.
- **Chat scenes**: one-to-one with a character card, with a relationship that grows and
  long-term memory. A separate workflow, for when you just want to talk.

A [pytincture](https://github.com/pytincture/pytincture) page (Python in the browser) on a small server, laid out after Emberfolk: a home that goes on with your last story, a guided first story, worlds and
their eras, character profiles, a centred chat, and a Studio for cards. Whimsy V2 is a frontend: accounts are jp-auth's, and characters,
campaigns, chats and memory live in narrative_engine, which writes the story ([Architecture](#architecture)). All inference runs
on your own machines: no cloud.

Built around the **Character Card V2/V3** spec (SillyTavern / Chub compatible), so cards import and
export losslessly. SillyTavern World Info files import and export too.

**📖 The [Whimsy wiki](https://github.com/JotunheimPress/whimsy/wiki)** is the user guide: getting
started, characters, chatting, RPG campaigns, worlds and lore, imports, and administration.

Text only: there is no voice, 3D avatar, desktop mode or assistant mode here. Those moved to
**[companion-assistant](https://github.com/El-Iguana/companion-assistant)** on 2026-11-07.

## Features

### RPG campaigns

- **A guided start**: a new player can play the town that comes with Whimsy, or set up a story in five steps (world, era,
  cast, you, the beginning), each explained with examples, with the AI to suggest or write any of it
- **Play one of the cast**: be someone new, or Corwin where the books start; there is then one of them in the story

- **Worlds and eras**: a world (Amber, say) and the times in it, each with rules, narrator guidance, a cast of library cards, and a **lorebook where every fact
  says who may know it**: everyone, the family, only those listed, the narrator alone, or hidden
  until found. Secrets pass only when a turn shows someone telling them, never because a fact was
  retrieved.
- **A persistent story** per campaign and persona: the narrator voices each NPC in its
  own named bubble, never writes for your character, and makes up new faces as the story needs
  them
- **Cast circles**: Core (you, and the scene's core AI), Side characters, Associates and people Met
  in passing, each here, nearby or away; promote, demote, pin, link a card, archive, merge two
  entries that are one person. Directed relationship notes between any two characters, and
  per-character memory of only what they witnessed
- **A core AI for the scene**: promote a side character and the AI plays them from their own
  prompt (only what they know, only what they saw) while the narrator runs the rest; Send goes
  to them as in a chat. One at a time, for one scene
- **The helper bar**: Narrate, "<name> responds", Write for me, scene buttons, suggested next
  moves, reply length, Guard my character, and Another take / Rewrite with your note
- **Checked state**: after each turn the model proposes what changed (time, place, who arrived,
  who learned what, feelings) and code checks each proposal before it is kept; refusals are logged
- **Saves**: every turn is a save point; go back without deleting anything, or branch a new
  playthrough from any point. A debug view shows the prompt by layer, the lore retrieved and every
  accepted or refused change
- **Adventure packs**: share a campaign as one file anyone can import: its story, world and
  cast, with your persona if you choose. Nothing in it names your account
- **A hub**: worlds and their eras, characters and portrait styles others shared; you pick which
  characters come along, and get copies of your own.
- **Imports and exports**: whole worlds as seed packs, SillyTavern World
  Info in and out, and a versioned `whimsy_cast` story export. An original example world is in
  [`examples/worlds/lantern_harbor/`](examples/worlds/lantern_harbor/)
- **Personas as player characters**: age, traits, abilities, narrator-only secrets, and what (if
  anything) the AI may write for you, with **Guard my character** to remove what it shouldn't

Measured live on a 24B model: 12-turn playthroughs with no errors, every state proposal readable,
60–90 s a turn, with the in-repo engine narrative_engine was ported from ([`RPG_PLAN.md`](RPG_PLAN.md)).

### Chat scenes

- **Streaming chat** with swipes (alternate replies) and rolling long-term memory
- **Character Card V2/V3** import/export (PNG + JSON), full in-app card editor with lorebook
- **Personas** — your `{{user}}` card, injected into the prompt
- **Mood** — each reply's feeling moves a running mood shown in the chat header
- **Relationship system** — multi-axis (affection / trust / attraction / tension), stages,
  intimacy/consent with agency-preserving behavior, milestones, stage-gated lorebook, presets for one-off scenes
- **Narrator, Continue and Write for me** — a game-master narrator that can voice side characters,
  her next beat without a new message, and a draft of your reply; a typed note steers each one
- **Story style** — per chat, she writes novel-style passages that carry the world and its
  people, instead of one short reply; **scene buttons** (Time skip, Raise the stakes, a card's own)
  give the narrator a one-click direction
- **Multi-user** — jp-auth accounts, which an admin adds, changes and deletes in Settings → **People**; each account has its own **private**
  project of characters, personas, worlds, campaigns and playthroughs
- **Story memory** — a rolling summary, long-term memory per character and persona, semantic recall
- Custom system prompts

## Installing

**[INSTALL.md](INSTALL.md)** covers Windows, macOS and Linux with Docker or Podman: the container
engine, KoboldCPP (natively, in a container next to Whimsy, or through ai-stack), the services, first sign-in, backups, and troubleshooting. In short:

```sh
cp .env.example .env          # time zone, port, backend and service addresses
docker compose -f compose.yaml -f compose.ai-stack.yaml up -d   # or podman compose  →  http://127.0.0.1:7861
```

- **Whimsy V2 needs four services**: jp-auth (accounts), narrative_engine (the game), npc_maker (characters
  and portraits) and KoboldCPP (the model). `compose.ai-stack.yaml` joins
  the `ai-net` network where they run; elsewhere set their addresses in `.env`.
- **KoboldCPP**: by default Whimsy looks for it on this computer. `compose.koboldcpp.yaml` runs KoboldCPP in a container
  beside it (NVIDIA; with `compose.gpu.docker.yaml` or `compose.gpu.podman.yaml`).
- Whimsy itself needs **no GPU** and runs no model: narrative_engine writes the story, and Create with AI
  and the card converter ask KoboldCPP directly.
- What players make lives in narrative_engine (and npc_maker); Whimsy's own `whimsy-data` volume
  (compose) or `data/` folder (`run-podman.sh`) holds sign-in sessions and Create with AI's interviews. Accounts are made and
  reset in jp-auth and npc_maker, not here.

With [`ai-stack`](https://github.com/JotunheimPress/ai-stack) on the Linux workstation, `stack up`
then `stack whimsy` starts it. It runs `run-podman.sh`, which joins the `ai-net`
network when it exists (backends by name), falls back to host networking, keeps data in `data/`,
and derives `TZ` from the host:

```bash
./run-podman.sh              # build + run on :7861
./run-podman.sh --rebuild    # rebuild after code/static changes
./run-podman.sh --port 8861  # publish on a different host port
WHIMSY_NPC_MAKER=on ./run-podman.sh   # move projects to npc_maker (characters and portraits)
```

Open **`http://127.0.0.1:7861/`** (`localhost` redirects there). `run-podman.sh` publishes on every
address, so other devices on your home network can sign in over plain HTTP; compose publishes on
`127.0.0.1` only unless you change it ([INSTALL.md, section 8](INSTALL.md#8-reaching-whimsy-from-other-devices)).
Don't publish Whimsy to the internet.

The [wiki](https://github.com/JotunheimPress/whimsy/wiki) covers using and running Whimsy; the in-app **Guide**
(Settings → Guide) documents custom system prompts and curation.

## Architecture

Runs as a Podman container on the shared `ai-net` network.

| Component | Role |
|-----------|------|
| this app (`127.0.0.1:7861`) | the pytincture page and its BFFs, Create with AI |
| KoboldCPP (`koboldcpp:5001`) | LLM text generation: narrative_engine's, and Create with AI's |
| jp-auth (`jp-auth:8080`, `JP_AUTH_URL`) | accounts and sign-in |
| narrative_engine (`narrative_engine:7860`, `NARRATIVE_ENGINE_URL`) | the library, playthroughs and chats |
| npc_maker (`npc_maker:7865`, `NPC_MAKER_URL`) | characters and portraits, with `WHIMSY_NPC_MAKER=on` |

**Characters from npc_maker** (`NPC_MAKER_PLAN.md`). With `WHIMSY_NPC_MAKER=on` (off by default), each player's
project moves its characters to npc_maker after their next sign-in, keeping every id, so campaigns and chats are
untouched. Then the Studio has npc_maker's Looks and portrait panel, People gets a **Portrait style** tab,
and Create with AI makes characters with npc_maker's interview. Whimsy sends the player's own sign-in with every call;
the browser never holds it.

What players make lives in narrative_engine's database (and npc_maker's, for a moved project's characters
and portraits); accounts and projects are jp-auth's. Back those up. Whimsy's own `data/` (git-ignored, a bind
mount) keeps sign-in sessions, each account's remembered project, and Create with AI's interviews
(`data/u/<user>/creators/`). An older `data/u/<user>/` library from before narrative_engine is no longer read. Code is baked into the image, so rebuild after editing it. See
[`CLAUDE.md`](CLAUDE.md) for the full internals.

## Note

Local, private, and uncensored by design (it runs an uncensored local model). All characters are
adult. Intended for personal, self-hosted use.

## License

MIT. See [LICENSE](LICENSE).
