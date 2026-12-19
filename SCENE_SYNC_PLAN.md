# Scene and time shifts that stick

> **History.** The in-repo code this describes was removed in WHIMSY_SERVICES_PLAN.md S-12 (2026-12-15);
> narrative_engine, ported from it, does this now. Kept as the record of what was decided and measured.

Status: approved 2026-12-03

A campaign's place and time should follow the story whenever the player's character moves it: by saying so
("I get dressed and head to the Great Hall for breakfast"), by agreeing to a plan someone made ("Let's meet at
the Great Hall for dinner" → "Later, when they meet…"), or with the Time skip and Change of scene buttons. Today
that rests on one model call after the turn. On 2026-12-03 KoboldCPP had a 12B model loaded, the call answered
"nothing changed" on every turn after a time skip and a walk to breakfast, and The First Legacy stayed in
"Gryffindor Boys' Dormitory, Late Evening". The narrator, reading that state, drifted back to moonlight and beds
in the middle of breakfast. Nothing told the player.

This makes those shifts an expected part of a turn, worked out in code where possible, and shows a warning when
the story and the scene disagree.

## Today
- `services/scene_limits.py`:
  - `turn_limits(state, player_input, direction)` (line ~44) gives `may_move`: a move verb in the player's text
    (`_MOVES`), or the Time skip / Change of scene button (`SCENE_BEATS` in `services/prompt_builder.py:360`).
    There is no notion of a time shift, or of agreeing to a plan.
  - `prompt_line` (line ~108) tells the narrator "The scene stays in X" when `may_move` is False.
  - `strip_headings` removes a "# Place" line when it isn't.
  - `place_allowed` gates a proposed place.
- `main.py`:
  - `campaign_turn` (line ~2460) streams the narration.
  - `_extract_turn` (line ~2640) runs `services/extraction.propose`: one KoboldCPP call with
    `campaign_state.build_prompt` (`services/campaign_state.py:~60`), 300 tokens, which may give `time` and
    `place`.
  - `campaign_state.apply` (line ~287) moves the scene (`cast.change_scene`) or sets the time, or rejects them.
  - An empty answer (`{}`) is accepted silently.
- The page:
  - the side panel shows the last turn's accepted and rejected changes (`appcode/ui/campaign.py:~697`);
  - "Start a new scene" (line ~919) sets place, time and who is present by hand.
- Seen in the record: on Cydonia 24B (2026-12-01) the call gave "time is now Morning (the next day)". On
  Rocinante-X 12B (2026-12-03, events 1030–1059) it gave nothing every time.
- Tests: `tests/test_scene_limits.py`, `tests/test_turn_extraction_after.py`,
  `tests/test_campaign_state_memory.py`.
- Must not change:
  - the 2026-11-18 rule that the narrator can't move the scene by itself (a common-room talk moved to a
    classroom);
  - the newcomer limits;
  - canon (world, cards, lore).

## Decisions
- **D-1: shifts are persona-driven.** The place and time change when the player's character drives it: their
  own words, their agreeing to a plan someone in the scene made, or a button. The narration alone doesn't move
  either. (user)
- **D-2: an agreed plan is a move.** When the last narration has someone propose a place and/or time ("meet at
  the Great Hall for dinner") and the player goes along with it ("Later, when they meet…", "See you there"),
  the turn moves to that place and time. (user)
- **D-3: a mismatch is shown, never silent.** When the story and the scene disagree, the page says so, with a
  way to fix it. (user, 2026-12-03)
- **D-4: a shift the narration makes on its own is not applied, but shown** ("The narration moved to the
  Great Hall; the scene is still the dormitory"). There's an Accept button that applies it, and Another take
  stays available. This follows D-1 and D-3. Cost if wrong: one click per narrator-made shift. (Claude)
- **D-5: three sources, in order, so no single model call decides alone.**
  1. A heading the narrator is asked to write when a shift is expected: `# <place> — <time>`, parsed in code.
  2. A short where-and-when call, when the heading is missing.
  3. The existing extraction call.
  The first that gives a place or time wins. (Claude)
- **D-6: the warning never blocks or undoes a turn.** It is stored with the turn's `state_update` and shown
  until fixed, accepted, dismissed or replaced by the next turn. (Claude)
- **D-7: the where-and-when call runs only on turns with a signal (D-1, D-2) or a narrated shift with no
  heading.** Cost: one small call (≤ 80 tokens) on those turns, about 10 s on Cydonia; other turns cost
  nothing new. (Claude)

## Open questions
(none)

## Steps
### [x] S-1: A turn knows when the player expects a shift
- Files: `services/scene_limits.py`, `tests/test_scene_limits.py`
- Interfaces: `TurnLimits` gains `expects_time: bool`, `expects_move: bool` (today's `may_move`, kept as an
  alias) and `agrees: bool`. `turn_limits(state, player_input, direction, last_narration="")` takes the
  previous narration.
- Values:
  - `expects_time`: the Time skip button, or the player's text matches
    `\b(later|the next (morning|day|evening|night)|next (morning|day)|tomorrow|that (morning|afternoon|evening|night)|
    after (breakfast|lunch|dinner|supper|class(es)?)|at (breakfast|lunch|dinner|supper|dawn|dusk|noon|midnight)|
    hours? later|(go|went|going) to (bed|sleep)|fall(s)? asleep|wake(s)? up|when (we|they) meet)\b`.
  - `expects_move`: today's `may_move`, plus the Change of scene button.
  - `agrees`: the last narration names a place or a time (a capitalised place of two words or more, or a word
    from the time list above), **and** the player's text matches
    `\b(later|see you (there|then)|i'?ll be there|sounds good|it'?s a date|deal|agreed|when (we|they) meet)\b`.
    Then `expects_move` and `expects_time` are both True.
- Check: `.venv/bin/python -m pytest -q tests/test_scene_limits.py` passes, with cases taken from the record:
  - "I did.. thanks. *I get dressed and head to the Great Hall for breakfast*" → move and time;
  - the Time skip direction → time;
  - "Let's meet at the Great Hall for dinner" followed by "Later, when they meet…" → agrees, move and time;
  - "I remember the Great Hall at dinner last year" → none;
  - "Gentlemen... get thee to your hearts" → none.
- Needs: nothing
- Ticket: El-Iguana/companion#140
- Done 2026-12-03: `.venv/bin/python -m pytest -q tests/` → 875 passed, 1 skipped; `tests/test_scene_limits.py`
  has the ten cases (the Great Hall breakfast line, Time skip, Change of scene, the dinner plan agreed two ways,
  going to bed, and four that aren't a shift) and the plan's place reaching `place_allowed`. `main._campaign_scene`
  passes the last narration on the timeline. D-8.

### [x] S-2: The narrator writes the new place and time when a shift is expected
- Files: `services/scene_limits.py` (`prompt_line`, `strip_headings`, new `parse_heading`), `main.py`
  (`campaign_turn`), `tests/test_scene_limits.py`, `tests/test_roleplay_scene.py`
- Interfaces: `parse_heading(segments) -> (place, time)` (each "" if absent), from the first
  `# <place> — <time>` line, with `—`, `–` or `-` between them. The turn keeps it as `scene.narrated_shift`.
- Values:
  - Expected shift, the line added to `prompt_line`: "This turn moves on{ in time}{ to a new place}. Begin with
    one heading line: '# <place> — <time of day>', using the place and time the story has now reached."
  - No shift expected: today's "The scene stays in X…", plus "Time doesn't jump ahead in this turn."
  - The heading is removed from the stored narration either way (a heading isn't prose), but its values are
    kept.
- Check: the whole suite passes, with tests that:
  - an expected shift's prompt carries the heading line;
  - "# Great Hall — Morning", "# Gryffindor Boys' Common Room - The Next Morning" and
    "# The Great Hall" are parsed;
  - a heading on a turn with no shift expected is still stripped, and recorded as a narrated shift (for S-4).
- Needs: S-1
- Ticket: El-Iguana/companion#141
- Done 2026-12-03: `.venv/bin/python -m pytest -q tests/` → 883 passed, 1 skipped. New tests in
  `tests/test_scene_limits.py`: six heading forms (dash kinds, comma, place only, time only, none); an expected
  shift's prompt asks for the heading and a still turn says "Time doesn't jump ahead in this turn."; an unasked
  heading is stripped and its place and time kept. The old heading test now expects the heading stripped on a
  move too. D-9.

### [x] S-3: An expected shift is applied, from the heading, a short call, or the extraction
- Files: `services/extraction.py` (new `where_when`), `services/campaign_state.py` (`apply`), `main.py`
  (`_extract_turn`), `tests/test_turn_extraction_after.py`, new `tests/test_scene_sync.py`
- Interfaces:
  - `extraction.where_when(kobold, state, persona, turn_lines, last_narration) -> {"place": str, "time": str}`,
    a call of at most 80 tokens at temperature 0.1. It is asked "Where is the scene now, and what time is it?"
    with the place and time before the turn, and answers `{}` values "" when unchanged. None on failure.
  - `apply(..., shift={"place","time","source"})` merges it before the proposal's own `time`/`place`, in D-5's
    order.
  - The state update's payload gains `shift: {"place", "time", "source": "heading"|"call"|"extraction"}`.
- Values: with `agrees`, `place_allowed` accepts the plan's place. Who comes along is as today: those who
  spoke or arrived, plus, for an agreed plan, whoever made the plan.
- Check: `.venv/bin/python -m pytest -q tests/` passes, with stubbed-model tests that:
  - the extraction answers `{}` but the heading says "Great Hall — Morning" → the scene moves, with source
    "heading";
  - no heading → `where_when` is called and its answer applied, source "call";
  - both empty → nothing is applied and S-4's warning is set;
  - a turn with no signal never calls `where_when` (D-7);
  - the dinner plan → the scene is the Great Hall at dinner, with the planner along.
- Needs: S-1, S-2
- Ticket: El-Iguana/companion#142
- Done 2026-12-03: `.venv/bin/python -m pytest -q tests/` → 890 passed, 1 skipped. `tests/test_scene_sync.py`
  plays whole turns with a stubbed model: heading with `{}` extraction moves the scene (source "heading", no
  call); no heading → one where-and-when call (source "call"); all empty → nothing; "I nod." → no call; an
  invented place from the call is refused; Time skip → time from the call; the dinner plan → place and time,
  with the planner along (mutation-checked: without `plan_by` it fails). D-10, D-11.

### [x] S-4: The page warns when the story and the scene disagree
- Files: `main.py` (`_extract_turn`, a route to accept), `appcode/bff/campaigns.py`, `appcode/ui/campaign.py`,
  `tests/test_scene_sync.py`
- Interfaces:
  - the state update's payload gains `drift: {"kind": "missed"|"unasked", "place": str, "time": str}` or none;
  - `POST /api/campaigns/{id}/drift/accept` applies a drift's place/time as a new scene (as "Start a new
    scene", with the same people present);
  - the BFF `Campaigns.accept_drift(campaign_id)`.
- Values:
  - "missed": a shift was expected (S-1) and nothing could say where or when (S-3). The bar says "This turn
    should have moved the scene{ to X}{ (time)}, but it's still {place}, {time}." Buttons: "Fix the scene"
    (opens Start a new scene, prefilled) and "Dismiss".
  - "unasked": the narration shifted (a heading, or a narrated time jump matching S-1's time list) with no
    signal from the player. The bar says "The narration moved{ to X}{ to (time)}, but you didn't, so the scene
    is still {place}, {time}." Buttons: "Accept", "Another take" and "Dismiss".
  - The bar is above the input. The next turn replaces it.
- Check: the whole suite passes, with tests for both kinds and for accept. The browser smoke test reaches the
  bar with the fake KoboldCPP, with a screenshot.
- Needs: S-3
- Ticket: El-Iguana/companion#143
- Done 2026-12-03: `.venv/bin/python -m pytest -q tests/` → 898 passed, 1 skipped. New tests in
  `tests/test_scene_sync.py`: a missed move ("head to the Great Hall for breakfast", nothing moved) is shown,
  also on the turn's `update` event; an unasked heading is shown and not applied; a narrated "the next morning"
  is shown; a quiet turn has none; Accept moves the scene with everyone present; accepting only a time keeps the
  scene; Dismiss clears it and a second dismiss is refused; the next turn replaces it; a rollback takes it away.
  Browser, on a scratch library with a fake KoboldCPP (`scripts/web-dev.sh`): the bar read "The narration moved
  on to The Lighthouse, Dusk, but you didn't, so the scene is still The pier, Spring." with Accept, Another take
  and Dismiss; Accept → "The Lighthouse · Dusk · …, scene 2"; Dismiss hid it; 0 console errors. Screenshot
  `docs/shots/campaign-scene-drift.png`. D-12 to D-14.

### [ ] S-5: On this machine, a branch of The First Legacy keeps its place and time (uses the GPU: ask first)
- Does: rebuild Whimsy, then, **only with the user's OK at that moment**:
  - branch The First Legacy at revision 497 (the dormitory, late evening, before the time skip) into "Scene
    sync check". Branching leaves the original untouched; the user may prefer to make the branch themselves;
  - play: the Time skip button, then "I did.. thanks. *I get dressed and head to the Great Hall for
    breakfast*", then a turn where Hermione suggests meeting somewhere for dinner, then "Later, when they
    meet…".
- Undo: delete the branch; rebuild Whimsy from `master`.
- Check:
  - after each turn the scene's place and time are as expected: morning, then the Great Hall, then dinner at
    the agreed place;
  - each shift's source is written here;
  - no warning appears where none should.
  - With the user's OK, the same on the 12B model, to see the warning appear rather than a silent drift.
- Needs: S-1 to S-4, the user's OK
- Ticket: El-Iguana/companion#144
- 2026-12-03: Whimsy rebuilt from `feature/scene-time-sync` (health OK). The user chose to make the branch and
  play the turns themselves; waiting for what they saw.

### [x] S-6: A Narrate note is the turn's event, and turns keep their names and clean text (added 2026-12-03, user)
- Why: on EVA-Qwen2.5-14B, a Narrate note asking for a house elf named Tippy with American coffee got a turn of
  breakfast scenery with no elf. The prompt's last player line said "(Rowan waits to see what happens.)", with
  the note as an out-of-character aside before "Continue the story from Rowan's action above". The turn before
  echoed "[The player's note: …]"; the last one opened with two bracketed lines, one as the player ("my
  presence"); and the guard removed the only sentence naming Professor McGonagall, leaving "Her sharp eyes…".
- Files: `services/campaign_prompt.py` (narrator tail, `drop_echoes`, `keep_names`), `services/scene_limits.py`
  (`newcomers`), `main.py` (`_guard_segments`, the turn's cleanup), `tests/test_narrate_note.py`,
  `tests/test_guard_fortuna.py` (spy signature)
- Values:
  - Narrator, no action and a note: the player line is "(What happens next: <note>)" and the closing line
    "Write this happening now: <note> Show the people in it acting and speaking, tagging each speaker, and make
    it matter to the scene. …". With an action, the note stays the out-of-character line it was. The core AI
    is unchanged: its note steers how it answers.
  - "named X" / "called X" in the player's text or note, for someone not in the cast, lets X past the newcomer
    limit, and the narrator is told "X may join".
  - Untagged lines copying the prompt's notes go anywhere; wholly bracketed untagged lines go only before the
    turn's first line of prose.
  - A name (a titled name as written, or a cast member whose surname is in the sentence) that only removed
    sentences gave replaces the next sentence-start pronoun: "Her" → "<name>'s", "She" → "<name>".
- Check: `.venv/bin/python -m pytest -q tests/` → 904 passed, 1 skipped (done 2026-12-03); the user plays a
  note-only Narrate turn on EVA-Qwen 14B.
- Needs: nothing
- Ticket: El-Iguana/companion#145
- Changed 2026-12-03 after a real turn: the note in the player's line read as the player's request (a house elf
  bringing coffee "as a sign of appreciation" answered "Rowan's question"). Now the player line is "(<name> hasn't
  said or done anything new.)" and the closing line "Write this happening now, as written: <note> It comes from
  the world and the people in it: <name> didn't ask for it and says nothing in this turn. …". Also fixed: an
  untagged line after "Hermione Granger enters the Great Hall" went to the house elves, the only ones in the
  scene before; a narration paragraph naming one person who wasn't in the scene now makes them the likely
  speaker, even with the player named. `.venv/bin/python -m pytest -q tests/` → 905 passed, 1 skipped.
- Added 2026-12-03 (user: "we should not repeat the scene description every turn if there hasn't been a
  significant change"), after Cydonia Q4 opened six turns with "The Great Hall remains bathed in … morning light":
  - `scene_habits.narrator_habits` names the narrator's own worn opening (first three words of each turn's first
    untagged paragraph, heading removed) and phrases, in the turn's closing note: "The narration has fallen into
    habits: … Don't write these this turn."
  - `scene_limits.prompt_line`, on a turn with no expected shift after a scene's first turn: "The place hasn't
    changed: don't describe the setting, the light or the air again. Begin with what someone does or says, and
    mention the surroundings only when something in them changes or matters to what happens."
  - On the real campaign's log the note named "the great hall remains bathed in", "morning light continues to"
    and "creating an almost cathedral like atmosphere". Suite → 907 passed, 1 skipped.

### [x] S-7: How a cast member stands with the player is kept, and shown apart from the passing feeling (added 2026-12-03, user)
- Why: as core AI, Hermione's prompt said "With Rowan Halden: has met Rowan Halden; surprised and pleased but
  uncertain" above memories of a kiss and a goodnight-kiss routine. The extraction rewrites a tie's note every
  turn with the latest feeling, and `_ties` never printed `relation`, for anyone; hers toward Rowan was empty.
- Files: `services/campaign_prompt.py` (`_ties`, `_tie_bits`), `services/cast.py` (`relation` action),
  `appcode/ui/campaign.py` (cast menu), `tests/test_narrate_note.py`, `tests/test_character_circles.py`
- Values:
  - A tie reads "<has met …>; relationship: <relation>; just now: <note>", the feeling left out when it
    repeats the relation. Ties between characters in view read "Toward X: relationship: …; just now: …".
  - `POST /api/campaigns/{id}/cast/{member}` `action: "relation"`, `text` (at most 300 characters, spaces
    folded): the member's tie toward the player; setting it marks them met. Not for the player's own entry.
  - Cast menu: "How they stand with you…", prefilled, with the hint "Kept until you change it; a turn's passing
    feeling never replaces it. For example: courting; first kiss at the theatre; goodnight kisses each night."
  - Whimsy never fills it in itself (no guessing from memories).
- Check: `.venv/bin/python -m pytest -q tests/` → 910 passed, 1 skipped (done 2026-12-03): the action sets the
  relation, a turn's feeling changes only the note, the core AI's prompt reads "With Wren: has met Wren;
  relationship: old friend of the family", the player's own entry is refused. Browser, scratch library: the menu
  item saved "old friend of the family; owes Wren a favour"; 0 console errors.
- Needs: nothing
- Ticket: El-Iguana/companion#146

## Likely failures
1. The narrator ignores the heading instruction (a weak model) → `where_when` is asked → S-3's test with no
   heading; S-5 on the real model.
2. "later" in ordinary talk ("I'll tell you later") reads as a time skip → S-1 needs either a plan in the last
   narration or a time phrase; "later" alone counts only with `agrees` → S-1's negative cases.
3. A heading on a turn where the player didn't move becomes a silent move → it is recorded as "unasked" and
   never applied without Accept (D-4) → S-2 and S-4 tests.
4. `where_when` invents a place nobody named → the place must be in the player's text, the last narration or
   this narration's heading, else it's rejected as today ("the player didn't go anywhere") → S-3 test.
5. A rollback or Another take after a warning leaves a stale bar → the bar comes from the newest standing
   state update on the timeline → S-4 test with a rollback.

## Not doing
- No Fortuna classifier for "did this turn shift": the cues in S-1 cover the cases seen, and Fortuna can't
  name a place. Can be added later as another signal.
- No fix to the existing First Legacy record: the user sets the scene with Start a new scene.
- No change to the narrator's own wording beyond the heading line.

## Decided while building
- **D-12: "missed" needs a clear move: a button, a named destination ("to the Great Hall"), an agreed plan, or a
  time phrase.** A move verb alone ("I walk over to the window") expects a shift (S-1), but a scene that stays
  put after it isn't warned about. Cost if wrong: a move to an unnamed place that didn't stick goes unwarned.
- **D-13: "unasked" reads a narrated time jump from a narrower list than S-1's** ("the next morning", "hours
  later", "by morning", …), not meal words, which come up in talk. Cost if wrong: an unusual phrasing of a jump
  isn't flagged.
- **D-14: a settled warning is an event (`drift_settled`, accept or dismiss); a new scene after it settles it
  too.** Accepting a warning that names only a time sets the time and keeps the scene. The event type is not in
  the adventure pack's allow-list, so it doesn't travel. Cost if wrong: none found.
- **D-10: the where-and-when call is made in `main._expected_shift`, and only for what the heading left out**
  (a move turn without a place, a time turn without a time). A place it names must appear in the player's text,
  the last narration or this turn (`scene_limits.named_in`). Cost if wrong: a place said only in other words
  is not taken from the call; the extraction may still give it.
- **D-11: the extraction's own time is still applied on a turn with no expected shift, as before.** Only the
  heading on such a turn is held back (D-4). Gating the extraction's time too would stop small refinements
  ("Evening" → "Late evening"); S-4's warning is what shows a narrated jump. Cost if wrong: a narration-only
  time jump the extraction notices still lands silently.
- **D-9: the parsed heading rides on the turn's `TurnLimits` (`narrated_place`, `narrated_time`), not on
  `scene.narrated_shift`.** The limits already travel to `_extract_turn`, so nothing new is threaded through.
  Cost if wrong: none.
- **D-8: "when they meet" alone expects a time shift, without a place.** It is on S-1's time list; with no
  plan in the last narration there is no place to go, so only the time moves. Cost if wrong: one where-and-when
  call on such a turn.
- **D-15: a move is announced only when it's the player's character's own** (user, 2026-12-03, after "she was a
  Ravenclaw when she went" made the core AI open with "# Great Hall — Morning"). `TurnLimits.own_move` (=
  `expects_move`): a button, an agreed plan with a place, a named destination, "I/we/let's/<first name> …
  <move>", or an action that starts with the move. A move word anywhere else still sets `may_move` (the scene
  may move) but asks for no heading. Headings are read and removed from tagged paragraphs too. Cost if wrong:
  a move the player wrote in an unusual way ("Off we go") asks for no heading; the where-and-when call
  isn't made, and the drift warning still shows a narrated move.
- **D-16: a turn where the player calls someone in by name goes to the narrator, even with a core AI** (user,
  2026-12-03, "I call Tippy"). `TurnLimits.calls_in`; the core AI writes only themself, so nobody could
  arrive. Asking for the core AI's turn explicitly still gives it to them. Cost if wrong: a call meant only as
  talk ("I'll ask for Hermione later") hands one turn to the narrator.
