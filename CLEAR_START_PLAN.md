# A clearer start

Status: approved 2026-12-28 (owner)

Whimsy opens on playing, not on the Cast. Someone new is told what Whimsy is, can play a ready-made story at once, or is
walked through making their own: the world, the era, its cast, who they are, and how it begins. Every step says
what it is for, shows an example, and has the AI there to help. Someone coming back finds their story and a Continue button.

Asked for by the owner on 2026-12-28. Mockup (private to the owner): "Whimsy: a clearer start". The part that lets a
player be one of the cast is narrative_engine's: `PLAY_AS_CAST_PLAN.md` there.

## Today

- The home is the Cast (`appcode/ui/discover.py`). A new account sees "Your cast is empty" and one button, to a blank card
  editor (`#/create`). "Start a playthrough" sends them to an empty Worlds page with "Make a world first"
  (`appcode/ui/campaigns.py`, `_on_click`).
- The rail has nine tiles (`TILES`, `appcode/whimsy.py`). "Settings" is preferences, beside "setting", a place.
  Campaigns are edited under "Presets" (`appcode/ui/people.py`), worlds from a button on Campaigns.
- `services/creator.py` already asks one question at a time with suggestions, "You decide", documents and saved
  progress. Its kinds (`services/creator_kinds.py`) make one thing each: a character, a persona, a world, a campaign.
  None makes a World with eras, and none leads to the next.
- `examples/worlds/lantern_harbor/` is a whole story (3 cast, a persona, a campaign), but isn't in the image and nothing
  offers it.
- narrative_engine puts both the player and the world's whole cast in a playthrough (`campaign/cast.py`, `build`), so a
  persona made from Corwin's card meets another Corwin.
- Must not change: addresses that work today, files people have exported, BFF method names, what is stored.

## Decisions

- **D-1: On screen, the fiction is a "World" and a time in it is an "Era".** World: the Wizarding World, Amber. Era: year four at
  Hogwarts, or Amber after the Patternfall War, in the Merlin saga. This replaces "setting" and "world" in WORLD_ERAS_PLAN.md D-1.
  "Settings" means only the app's own settings, as today. (user)

  | on screen | in code | |
  |---|---|---|
  | World | world with `kind: "setting"` | what holds in every era; not played in |
  | Era | world | one time in a World |

  The code keeps its names (WORLD_ERAS_PLAN.md D-2). Cost: "world" on screen is not `world` in the code, so the table goes in
  `CLAUDE.md` and `screen_words` (`services/ne_client.py`) puts narrative_engine's messages in the screen's words. (Claude)
- **D-2: "Playthrough" shows only for a campaign played more than once.** Otherwise a campaign has Play or Continue. This
  replaces the part of WORLD_ERAS_PLAN.md D-1 that named playthroughs everywhere. (user)
- **D-3: The home is about campaigns and chats. No character cards on it.** (user)
- **D-4: The guided setup goes world, era, cast, you, beginning.** (user)
- **D-5: A player can be someone new (a woman, a man, another way), one of the cast, or a persona they have.** (user)
- **D-6: The guided setup has AI help on every step, and explains each step with an example.** (user)
- **D-7: The help is three buttons on each step, and nothing depends on it.** "Suggest ideas" gives three to pick from;
  "Write it for me" fills the step's empty fields; "Add a document" reads notes and fills from them. Every field can be
  typed instead, so the setup works with the model off. The AI never replaces what the player typed. (Claude)
- **D-8: The examples are fixed text, not written by the AI.** They show at once, are always right, and work with the
  model off. Each step shows two: an idea of your own (Lantern Harbor, which the player can also play) and a story you
  know (Amber). The same two run through all five steps, so each builds on the last. (Claude)
- **D-9: The explanations are open the first time and folded after.** Once an account has a campaign, they are behind
  "What is this?". (Claude)
- **D-10: The setup is one interview of a new kind, `story`,** in `services/creator.py`. It gets saving, coming back,
  documents and suggestions from there. Cost: that code asks one question at a time, so a step with several fields needs
  a new call. The other kinds stay as they are. (Claude)
- **D-11: Nothing is made until "Start playing".** Leaving halfway keeps the draft and no half-made world. (Claude)
- **D-12: What the AI wrote is tagged "AI", and "AI, not checked" when the World is a known work,** with the words npc_maker
  uses (`appcode/ui/basis.py`). Its facts about known works are often wrong (npc_maker CHARACTER_BASIS_PLAN.md S-5). (Claude)
- **D-13: An era that belongs to no World shows as a World with one era,** both under its own name. Every world made before now
  may be one. Nothing stored changes until the player adds a second era: then Whimsy makes the World, asks what to call the
  first era, and puts both under it. What was written stays with the first era. (Claude)

## Open questions

None.

## Steps

### [x] S-1: The screens say World and Era, and playthrough only where there are several
- Files: `appcode/ui/*.py`, `appcode/whimsy.py`, messages in `appcode/bff/*.py`, `services/creator_kinds.py`,
  `services/ne_client.py` (`screen_words`), `whimsy_web/assets/help.html`, `README.md`, the names table in `CLAUDE.md`,
  `tests/test_words.py`.
- Values: "This is a setting" → "This is a World"; "New world" → "New era"; "New world in this setting" → "New era in this World";
  "Builds on" → "World"; "Start a playthrough" → "Play"; with one playthrough, "Continue" and "Play it again from the start";
  with several, they are listed under the campaign as playthroughs. "Settings" stays.
- `screen_words` changes "setting" to "world" and "world" to "era" in one pass, so a word isn't changed twice (its
  `_SCREEN` table), and only in lower case, as now: a title someone gave is theirs.
- Check: the suite passes. `test_words` fails on "setting" for a place in a screen's text or the guide, and covers "a setting isn't
  played in: pick one of its worlds" → "a world isn't played in: pick one of its eras". Each remaining "world" is read once by hand,
  since a test can't tell which of the two it means.
- Needs: nothing
- Ticket: #20
- Done 2026-12-28: `pytest` → 544 passed, 1 skipped, 1 failed before this too (test_the_routes_match_narrative_engines_spec: the narrative_engine folder next to this one is on another branch); each "world" left on a screen read by hand; Campaigns, Worlds, the editor and the wizard looked at in Chromium at 1280 and 390 px, no page errors

### [x] S-2: Whimsy opens on playing, with a four-part menu
- Files: `appcode/ui/play.py` (new), `appcode/ui/play_rows.py` (new: what shows, with no browser imports), `appcode/whimsy.py`,
  `appcode/bff/shell.py`, `appcode/static/whimsy.css`, `tests/test_play.py` (new).
- Interfaces: `#/play` is the home, and an empty address goes there. `play_rows.home(shell) -> "loading" | "error" | "first" |
  "back"`; "first" is no campaigns, no playthroughs and no chats. A cast or persona alone is still "first".
- Values: the menu is Play, Worlds, People, Chats, then Settings and Guide. Adventure packs move to Worlds → Import;
  Personas and Portrait style to People; Presets splits into an era's campaigns (Worlds) and starting relationships (Chats);
  Create becomes a "New" button on the page it belongs to. Old addresses open the same screens as today.
  First: "Play a story as one of the people in it." / "You pick a world and who you are. You write what your character does,
  and Whimsy tells what happens and speaks for everyone else." with "Play a ready-made story", "Build a world", "Just talk
  to someone", and a link to import a file.
  Back: the latest campaign with who you play, where you are and Continue; the other campaigns; up to five recent chats.
- Until S-3 and S-8, "Play a ready-made story" is left out and "Build a world" opens today's world interview.
- Check: `test_play` covers the four states; in Chromium at 1280 and 390 px every old address still opens and no home shows a card.
- Needs: S-1
- Ticket: #21
- Done 2026-12-28: tests/test_play.py → 7 passed (the four states, the menu, every address); whole suite → 550 passed, 1 skipped, 1 failed (test_the_routes_match_narrative_engines_spec, which fails without this too: the sibling checkout is on another branch); Chromium at 1280 and 390 px: every old address opens, no page errors, no cards on the home page; with the server unreachable it says so and Try again works.

### [x] S-3: Lantern Harbor can be played with one button
- Files: `Containerfile` (copies `examples/worlds/lantern_harbor`), `services/ready_made.py` (new), `appcode/bff/campaigns.py`,
  `appcode/ui/play.py`, `tests/test_ready_made.py` (new).
- Interfaces: `Campaigns.play_ready_made() -> {"ok", "id"}`: imports the pack with `import_seed_pack`, then starts Arrival as Wren
  Hale. If a playthrough of it exists, it opens the latest.
- Check: with the fake narrative_engine, a new account gets 1 World with 1 era, 3 cast, 1 persona and 1 campaign, and a second press
  adds none. The built image has the pack.
- Needs: S-2
- Ticket: #22
- Done 2026-12-28: tests/test_ready_made.py → 4 passed (1 era, 3 cast, Wren, Arrival and one story; a second press adds none; the pack is safe to import again by its seed ids); whole suite → 554 passed, 1 skipped and the known routes test; a test image was built and has the pack; pressed twice quickly in Chromium it starts one story and opens it. Not tried on the real narrative_engine (S-9).

### [x] S-4: Worlds shows how it fits together, and People holds cast and personas
- Files: `appcode/ui/worlds.py`, `appcode/ui/world_rows.py`, `appcode/ui/discover.py`, `appcode/ui/people.py`,
  `appcode/bff/campaigns.py`, their tests.
- Values: each World lists its eras by date; each era shows its cast by name and its campaigns with Play or Continue, "New
  campaign in this era" and "Add someone". An era without a World shows as D-13 says. People has the tabs Cast and Personas.
- Check: `by_setting`'s tests, plus an era with no cast, one with no campaign, a World with no era, and adding a second era to a World that was only an era;
  browser at both widths.
- Needs: S-2
- Ticket: #23
- Done 2026-12-28: tests/test_eras.py → 17 passed (a world alone, an era with no cast or campaign, a World with no era, a second era for a world that was only an era, and that one failing); whole suite → 558 passed, 1 skipped and the known routes test; Chromium at 1280 and 390 px: no overflow, no page errors, a second era added to Lantern Harbor by hand. People's tabs came with S-2.

### [x] S-5: You can play as one of the cast
- Files: `services/adopt.py` (new), `services/catalog.py` (`PLAYER_FIELDS`), `models/schema.py` (`Persona.template_id`),
  `appcode/bff/people.py`, `appcode/ui/campaigns.py` (the wizard), `appcode/ui/profile.py`, `tests/test_adopt.py` (new).
- Interfaces: narrative_engine's `PlayerCharacter.template_id` (its S-1). `adopt.persona_from_card(card) -> Persona`: name, pronouns,
  appearance, personality, portrait, and the description as background. `People.adopt(card_id) -> {"ok", "id"}` returns the
  persona already made from that card, if there is one.
- Values: the wizard's "You play" lists the era's cast under "Someone from the cast". "While you play Corwin, his card stays
  out of the story, so there is only one of him", with the name filled in and no pronoun guessed when the card has none. The
  background can be edited before starting, under "Keep only what they know when this era starts." The card is never changed.
- An older narrative_engine drops the field, and the saved persona comes back without `template_id`: that persona is deleted
  and the page says "The story engine needs an update before you can play one of the cast." Two Corwins never start.
- Check: the fake narrative_engine gets `template_id`; adopting twice makes one persona; an older engine
  gets the message and keeps no persona.
- Needs: narrative_engine PLAY_AS_CAST_PLAN.md S-1
- Ticket: #24
- Done 2026-12-28: tests/test_adopt.py → 7 passed (the stand-in engine gets template_id, adopting twice makes one persona, the card is unchanged, an older engine gets the message and keeps none); whole suite → 565 passed, 1 skipped and the known routes test; in Chromium: Corwin's profile → Play as Corwin → the wizard with what he knows → a story as Corwin, one persona after a double click. Not run against the real narrative_engine (PR #61; S-9).

### [x] S-6: A story can be drafted, with AI help on each step
- Files: `services/creator_story.py` (new: the kind `story`), `services/creator.py`, `main.py`, `appcode/bff/creator.py`,
  `models/schema.py`, `tests/test_creator_story.py` (new).
- Interfaces: `Aspect.step` (`world | era | cast | you | beginning`, "" for the other kinds). `Creator.suggest(iid, step) -> {"ideas":
  [{"label", "set": {key: value}}]}` (three, nothing saved); `Creator.fill(iid, step)` streams like `answer` and fills only the
  step's open fields; `Creator.edit` as now. Prompts carry the settled steps before this one, and only this step's fields.
- Values, the fields by step (* needed):
  - world: `world_name`* (120), `world_about`* (800), `world_rules` (list, 8 × 300), `known_work` (yes/no)
  - era: `era_name`* (120), `era_about`* (800)
  - cast: `cast` (list, 10 × 300, "Name - role - what they're like"); may be empty
  - you: `you_kind`* (new, cast, mine), `you_name`, `you_pronouns`, `you_role`, `you_about` (1200), `you_id`
  - beginning: `campaign_name`, `start_place`, `opening`* (1200), `present` (list, from the cast), `want` (300)
- For "cast", `fill` drafts `you_about` as what that person knows when the era starts, and says nothing that comes later.
- Check: with a stand-in model: ideas save nothing, a fill never touches a typed field, an unreadable answer leaves the
  fields open with "The AI's answer couldn't be read. Try again, or type it.", and no prompt holds a later step's fields.
- Needs: nothing
- Ticket: #25
- Done 2026-12-28: tests/test_creator_story.py → 14 passed (ideas save nothing; a fill never touches a typed field, not even one typed while the AI works; an unreadable answer leaves the fields open with the message; no prompt holds a later step's fields); whole suite → 579 passed, 1 skipped and the known routes test. The model was a stand-in; the real one is S-9.

### [x] S-7: "Start playing" makes it all, once
- Files: `services/creator_story.py`, `tests/test_creator_story.py`.
- Interfaces: the kind's `generate`, `check` and `do_import`. In order: the World (`kind: "setting"`); the era with its cast and
  campaign as a seed pack, then its `builds_on`; the persona; the playthrough. Each id is kept in `result["_made"]` as it is
  made, as `_import_campaign` does, so another try goes on from there.
- `you_kind` "cast" uses `services/adopt.py`. The one who is played is left out of `present`.
- Check: everything arrives in the fake narrative_engine; a failure put after each of the calls, then a second try, leaves one of
  each; the same on a project on npc_maker (`tests/test_on_npc_maker.py`).
- Needs: S-5, S-6
- Ticket: #26
- Done 2026-12-28: tests/test_creator_story.py → 41 passed (all six kinds of thing arrive once; each of the five calls refused, or done with its answer lost, then the draft changed and tried again: one of each, with the changes); tests/test_on_npc_maker.py with it added → 2 passed; whole suite → 606 passed, 1 skipped and the known routes test. The pack also went through narrative_engine's own importer on a throwaway store, three times over: one of each, no warnings, the era still in its World.

### [x] S-8: The guided setup, explained as you go
- Files: `appcode/ui/setup.py` (new, `#/new-story` and `#/new-story/<id>`), `appcode/ui/setup_text.py` (new: the words below, no
  browser imports), `appcode/whimsy.py`, `appcode/ui/play.py`, `appcode/static/whimsy.css`, `tests/test_setup.py` (new).
- Values: one step a screen, with the five steps along the top, "Your story so far" beside it (below it on a phone), Back,
  Next, and "Save and finish later". Next needs only the fields marked *. Each step has the question, what it is, the two
  examples, its fields, and the help buttons "Suggest ideas", "Write it for me", "Add a document".

  | step | question | what it is | an idea of your own | a story you know |
  |---|---|---|---|---|
  | world | Which world? | The fiction your story lives in, and what is always true there: how it works, what is possible. | Lantern Harbor: a foggy harbour town where lanterns hold the memories of the drowned. | The Chronicles of Amber: one true city, and endless shadow worlds its royal family can walk between. |
  | era | When does it happen? | One time in that world, with its own people and events, like year four at Hogwarts. A world can have many. | Late autumn, as the last ferries run. | Where the books start: Corwin has lost his memory, and Eric holds Amber. |
  | cast | Who is there? | The people you can meet in this era. Whimsy speaks for them. A few is plenty; you can add more later. | Mara Vell, Old Tom and Jory Pike. | Flora, Random and Eric. |
  | you | Who are you? | Your persona: the one person you speak and act for. | Someone new: Wren Hale, a cartographer come to map the bay. | Someone from the cast: Corwin, knowing only what he knows on that first day. |
  | beginning | How does it begin? | Your first campaign: where you are when the story opens, and what is happening. | You step off the last ferry into the fog, hired to map the bay. | You wake in a private hospital, and nobody will say why you are there. |

- While the AI works, the fields stay open to type in and the button says "Thinking…" with a Stop. With the model off, the help
  buttons are disabled and say "The AI isn't answering. You can type it yourself."
- Check: `test_setup` (every step has its words, needed fields hold Next back, explanations open with no campaign and fold with
  one); in Chromium at 1280 and 390 px with a fake model: all five steps by typing alone, all five by the AI alone, a
  reload halfway, and playing as one of the cast.
- Needs: S-2, S-7
- Ticket: #27
- Done 2026-12-28: tests/test_setup.py → 14 passed; whole suite → 620 passed, 1 skipped and the known routes test. Chromium with a stand-in model: at 1280 px all five steps typed with a reload halfway, and all five by the AI alone; at 390 px a bad answer, Stop, typing while the AI writes, a document, and playing Corwin; with the model off the help buttons are disabled and say why. Each ended in one started story after a double click, with no page errors.

### [x] S-9: Tried with the real model, the guide rewritten, and live
- Files: `whimsy_web/assets/help.html`, `README.md`, `CLAUDE.md`, `tests/smoke_web.py`.
- Two stories made with the real model, one invented and one from a known work, playing as one of its cast. Read what each
  step gave and write what was wrong here. Then rebuild and restart Whimsy. **This changes a running service: ask first.** Undo:
  tag the image before as `whimsy:pre-clear-start`, and run that one.
- Check: both stories open and answer a first turn, with one of the played character and not two; `smoke_web` passes.
- Needs: S-1 to S-8, and narrative_engine's part live
- Ticket: #28
- Done 2026-12-28: live from d3f1751, healthy, same settings and mounts, the engine and model reachable, the sign-in page without
  errors. The stories below were played on a scratch engine, not in a live account. The image before is `whimsy:pre-clear-start`.
- Tried 2026-12-28. Two stories, each made twice with the real model on a scratch copy of the live
  narrative_engine: an invented one with someone new, and Amber, playing Corwin. All four started and answered a first turn, with one
  of the played character. A step takes the model 20 to 90 s with two running at once. What was wrong:
  - The cast came as objects, not lines, so everyone was called `{"Name"` → read as the lines they stand for (`creator._line`).
  - `present` held whole lines or "Sera (you)", so nobody was found → only the name counts.
  - Cast lines were cut mid-word at 300 characters → 500. One idea came instead of three → the prompt shows three.
  - For an invented world it offered Undertale → it is told to make up a new one.
  - **Not fixable here: the model gets Amber wrong** (Random is king when the books start, Corwin was in a coma). The page marks it "AI,
    not checked", and the guide says to type the facts that matter or add a document.
  - The smoke test also found Play and "Write one yourself" usable before their page had loaded: Play then said to make a world
    first. They wait now.
- `smoke_web`, in parts side by side: all pass with no console errors (pages, setup, cast, chat, people and settings on the tests'
  engine; studio, campaigns and packs on the scratch narrative_engine). The Hub's part needs a hub folder and wasn't run.

## Likely failures

1. The model is off or slow → the step can be typed, and Stop works → S-8
2. "Start playing" fails halfway, or is pressed twice → another try makes nothing twice → S-7
3. The AI names someone in `present` who isn't in the cast → left out, and said on the page → S-7
4. An account that only has cast or personas from before → sees the first-time home, with People still in the menu → S-2
5. The AI writes what happens later into a cast member's knowledge → the player reads and edits it before starting → S-6, S-9

## Not doing

- Making portraits in the setup: People has that, and it would slow the first story down.
- More ready-made stories, sharing them, or copying a whole published work into Whimsy.
- Changing the campaign screen itself, or removing the separate interviews for one character, persona, era or campaign.
- Two players in one story.

## Decided while building

- **D-14: While you play, it is "this story", not "this playthrough".** The menu, the notes, the export and the wizard say story, and
  "playthrough" is left for a branch and for a campaign played more than once (D-2). An adventure pack still says "World": what it
  brings has its World's text put into it, and stands alone. (Claude)
- **D-15: The Cast page lost its welcome banner and its "Pick up where you left off" row.** Home does both now, so on People they
  only pushed the cast down. "Browse", "Surprise me" and the counts went with them. If someone misses one, it goes back on Cast. (Claude)
- **D-16: The side menu lists recent campaigns and chats everywhere but on Play,** which shows the same ones, and shows neither
  list nor the persona button while there is nothing in them. The search box is off Play for the same reason. (Claude)
- **D-17: Each part's pages are tabs at its top:** Worlds, Campaigns and Import; Cast, Personas and Portrait style; Chats and
  Starting relationships (`#/relationships`, new). `#/presets` still lists both kinds, and is in no menu. (Claude)
- **D-18: Who you play is only ever chosen by the player.** The AI isn't asked for someone new, cast or mine, nor for which of the
  cast. Until chosen it is someone new. What was written for one choice is put aside, not lost, when another is picked. (Claude)
- **D-19: What is typed while the AI works is kept.** The AI's answer goes onto the draft as it is by then, and only into fields still
  empty. The other kinds still save the draft they started from, as before. (Claude)
- **D-20: Unfinished stories aren't listed under Create with AI,** whose page can't show them. Play lists them, as "Being set
  up". (Claude)
- **D-21: The draft can be changed until the story starts, also after "Start playing" failed.** A retry updates what the last one
  made instead of making it again. Otherwise someone whose choice can't work (one of the cast, on an older engine) would be
  stuck. A persona already made for someone they no longer play is left on Personas, not deleted. (Claude)
- **D-22: "Start playing" fills nothing in.** With something missing it says what. The other kinds let the AI fill it. (Claude)
- **D-23: What is typed is saved as it is typed,** and the draft is made with the first thing that needs saving, so opening the page and
  leaving again makes nothing. (Claude)
- **D-24: Play's "New story" opens the guided setup for everyone.** Another story in a world they have is a link on its first step, to
  the wizard. "Build a world" on Worlds still starts the longer interview, which asks about places, groups and secrets too. (Claude)
- **D-25: The Hub, which reached `master` meanwhile, is a tab under Worlds,** beside Import: both bring in what someone else made. It has
  characters and portrait styles as well; if they are hard to find there, People can link to them. (Claude) Changed by D-27
- **D-26: `smoke_web` runs in named parts** (`WHIMSY_SMOKE=pages,cast`), so they can go side by side. Without it, all run. Its adventure
  pack steps were rewritten: they still expected the button that left the Saves tab earlier. (Claude)
- **D-27: The Hub has its own place in the menu,** after Chats, not a tab under Worlds. (user, 2026-12-28)
