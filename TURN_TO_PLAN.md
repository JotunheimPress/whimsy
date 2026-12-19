# A "To:" picker for a campaign turn

Status: approved 2026-12-18 (owner)

Beside the action box, the player picks who their turn is to: Auto, Everyone, or one character in
the scene. The choice stays until they change it, so a back-and-forth with one character needs no
name on every turn. narrative_engine does the writing; its side is `TURN_TO_PLAN.md` in
JotunheimPress/narrative_engine (the turn's `to` field).

## Today
- `appcode/ui/campaign.py`: `render` (`:137`) draws the bar `#cg-rpbar` (Narrate, "<core AI>
  responds", Write for me, length, Suggestions, Guard) and the scene buttons row `#cg-beats`.
  `_send` (`:364`) sends the action; `_retake` (`:399`) and `_beat` (`:407`) send notes.
  `_sync_rpbar` (`:244`) redraws the bar after each load.
- `appcode/bff/campaigns.py:244` `turn(campaign_id, text, direction, mode, retake)` posts the turn.
- Suggestions are kept per campaign in the browser (`SUGGEST_KEY`, `:40`).
- Who answers is worked out by narrative_engine from names in the action; the page can't say.
- Must not change: Narrate, the core AI's button, Write for me and the scene buttons send what
  they send today.

## Decisions
- **D-1: A select, first in the bar: "To: Auto", "Everyone", then each character in the scene.**
  Listed: cast members who are present, active and not the player. Auto is narrative_engine's own
  rule (a name in the action). (owner: the picker, with everyone as an option; Claude: the layout)
- **D-2: The choice stays until changed, per campaign, in the browser** (as Suggestions is). It
  goes back to Auto when the picked character is no longer in the scene, after a New scene, and when
  narrative_engine refuses the pick. (owner: it stays; Claude: where it is kept and the resets)
- **D-3: Only Send and Another take carry it.** Narrate, the core AI's button and the scene
  buttons are already directions to a named writer. Another take sends the picker's value unless
  it is Auto, so "Everyone" then Another take is the way from one character back to the table.
  (Claude)
- **D-4: The scene buttons sit with it.** The Narrate button moves to the start of the scene
  buttons row, which is labelled "Narrator:". Who answers you is in the first row; what the narrator
  should do is in the second. No new kinds of direction in this plan. (Claude)
- **D-5: The box says who answers.** Placeholder: "What do you say or do? Hermione answers." for a
  picked character, "…Everyone may answer." for Everyone, today's text for Auto. (Claude)
- **D-6: A refused pick loses nothing.** The typed action goes back in the box, the picker goes to
  Auto, and the refusal is shown as a toast. (Claude)

## Open questions
None.

## Steps
### [x] S-1: The turn carries who it is to
- Done 2026-12-18: `pytest -q` → 473 passed, 1 skipped, with `test_a_turn_says_who_it_is_to`.
- Files: `appcode/bff/campaigns.py`, `tests/ne_campaigns.py` (the fake accepts and records `to`),
  `tests/test_campaigns_ne.py`.
- Interfaces: `Campaigns.turn(campaign_id, text, direction="", mode="", retake=False, to="")`;
  body key `"to"`, left out of the body when empty.
- Check: `.venv/bin/python -m pytest -q tests/test_campaigns_ne.py` passes with a test that `to`
  reaches narrative_engine for a send and a retake, is absent when empty, and that a 400 comes back
  as the stream's error with its text.
- Needs: nothing.
- Ticket: #76

### [x] S-2: The picker
- Done 2026-12-19: `pytest -q` → 473 passed. In a browser on the live page with a scratch campaign: the list (Auto, Everyone, the two characters; only the first two while nobody is in the scene), the hint text, the pick over a reload, back to Auto when the picked character left, Narrate in the scene buttons row, no overflow at 400 px, no console errors. `tests/smoke_web.py` as a whole was not run.
- Files: `appcode/ui/campaign.py`, `appcode/static/whimsy.css`, `CLAUDE.md`.
- Interfaces: `TO_KEY = "whimsy.campaign.to."` + campaign id; `#cg-to`; `_to()` returns `""`,
  `"all"` or a member id that is still in the scene.
- Values: labels "Auto", "Everyone", then display names. Title: "Who your next turns are to. Auto:
  whoever you name. It stays until you change it." Row label: "Narrator:".
- Check: `.venv/bin/python -m pytest -q` passes; `uv run --with playwright python
  tests/smoke_web.py` passes with new steps: the picker lists the scene's characters; a pick
  survives a reload; a send posts `to`; Narrate and a scene button don't; a pick whose character
  is taken out of the scene shows Auto; a refused send restores the text.
- Needs: S-1.
- Ticket: #77

### [ ] S-3: Live on the workstation (changes a running service: ask first)
- 2026-12-19, not ticked: rebuilt from `fa20b61` (rollback image `rollback-pre-turn-to`). On a scratch campaign a picked character answered alone, also when the action named the other; Everyone then Another take gave both. Owed: the owner tries it on their own campaign.
- What: rebuild Whimsy on 7861, after tagging `localhost/whimsy:rollback-pre-turn-to`.
  narrative_engine's S-3 goes first; an older narrative_engine ignores `to`, so the order can't
  break a turn.
- Undo: tag the rollback image as `latest` and restart.
- Check: on a scratch campaign, a turn to a picked character that doesn't name them is answered by
  them alone; Everyone gives the table; the owner tries it on their own campaign.
- Needs: S-1, S-2, both PRs merged.
- Ticket: #78

## Likely failures
1. The picked character fades or leaves between turns → the picker shows Auto on the next load, or
   the refusal resets it and keeps the text → S-2's smoke steps.
2. A stored pick from before a rollback or a branch names someone gone → read as Auto → S-2
   (`_to()`).
3. The player walks off with a character picked → narrative_engine has the narrator write it; the
   pick stays → S-3's manual check.
4. A campaign with a core AI → the picker still lists them and the others; "<core AI> responds"
   is unchanged → S-2.
5. A narrow screen → the select wraps with the bar, as the length select does → S-2's smoke run on
   the mobile size.

## Not doing
- Picking several characters.
- New kinds of narrative direction, or editing the scene buttons here (a scenario already defines
  its own).
- Showing in the story which turns the narrator took over.

## Decided while building
- **D-7: The browser steps make no model call.** `tests/smoke_web.py` checks the picker's list, the
  placeholder, the pick over a reload, the reset when the character leaves and Narrate's new place.
  That a send posts `to`, that Narrate doesn't, and a refusal's text are checked in
  `tests/test_campaigns_ne.py` and at S-3 by hand: the smoke test's campaign steps have never sent a
  turn, and it runs against a live page. (Claude)
- **S-2 is built but not ticked:** the suite passes (473); the browser steps need a running page with
  this code, which is S-3's rebuild.
- **D-8: From the code review.** (Claude)
  - Another take carries the pick only when the last turn was your own action. A Narrate, scene-button
    or core-AI turn keeps its writer (this narrows D-3).
  - A refused Another take doesn't reset the pick: narrative_engine judges it on the scene before that
    turn, where someone who has just arrived wasn't present yet.
  - The pick is kept on the view and only saved to the browser, so it works where storage is refused.
  - Only characters with a card are listed: narrative_engine can't write the others alone.
- **D-9: The browser step brings the cast into the scene first.** A campaign from the wizard starts with nobody present, so the picker lists only Auto and Everyone until then. (Claude)
