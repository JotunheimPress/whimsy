# Writing down a shared secret

Status: approved 2026-12-29 (owner)

A player can write down a secret their character shares with others: the truth, who knows it, and the cover story.
The service then keeps everyone else from knowing or hinting at it. How it does that is in narrative_engine's
`SHARED_SECRETS_PLAN.md` (D-1 to D-10 there); this plan is only what the player sees.

## Today
- Lore entries are edited in `appcode/ui/worlds.py`, with "who knows it" from `VISIBILITY` and a list of characters.
  Nothing says that those who know must hide it, or what they say instead.
- `services/campaign_view.py` reads a turn's stream: `text`, `retry`, `update`, `done`, `error`. Text appears as it
  is written.

## Decisions
- **D-1: "Shared secrets" is its own short form,** on a world and on a scenario, not another setting on a lore
  entry. Fields: "The truth", "Who knows it" (characters, the player's own included), "What they say instead",
  "Words that give it away". It is saved as a lore entry with `guarded` and `cover`. (Claude)
- **D-2: Words that give it away are required, at least one,** since the service leaves out sentences by them.
  The form suggests some from the truth; the player can change them. (Claude)
- **D-3: While a guarded turn is written, the page shows "{name} is answering…"** from the `writing` event, and each
  character's part appears when it is ready. (Claude)
- **D-4: In play, "Let them in on it"** beside a secret lets the player choose who learns it (the service's `tell`).
  (Claude)

## Open questions
None.

## Steps
### [x] S-1: A shared secret can be written, changed and removed
- Files: `appcode/ui/worlds.py`, `appcode/ui/scenario_tab.py`, `services/ne_client.py`,
  `whimsy_web/assets/help.html`, tests
- Check: the test suite, with a round trip of every field; the form refuses an empty list of words, saying why; a
  secret stays out of what a player whose character doesn't know it can open; a browser run writes one and reads it back.
- Needs: narrative_engine S-1
- Ticket: #42
- Done 2026-12-30: the whole suite → 697 passed, 1 skipped; 18 deliberate breakages, all caught. In a browser on a
  scratch narrative_engine: a secret written, refused without words, read back and removed, on an era and on a campaign,
  no console errors; a save that changes nothing keeps every field; the playthrough's Campaign tab hides it.

### [x] S-2: The page shows who is answering
- Files: `services/campaign_view.py`, the campaign page, tests
- Check: tests for the `writing` event, for a stream without one (as today), and for stopping halfway; a browser run.
- Needs: narrative_engine S-4
- Ticket: #43
- Done 2026-12-30: `tests/test_secrets_in_play.py`, and the whole suite → 703 passed, 1 skipped; 13 deliberate breakages
  for S-2 and S-3, all caught, one after its test was made stricter. In a browser on a scratch narrative_engine with a scripted model: each writer
  named in turn, a stopped turn stored nothing and gave the words back, and a turn with nothing to keep names nobody.

### [x] S-3: The player can let someone in on it
- Files: the campaign page, `services/ne_client.py`, tests
- Check: after it, that character is listed as knowing; a refusal is shown in plain words.
- Needs: S-1, narrative_engine S-5
- Ticket: #44
- Done 2026-12-30: the same tests and browser run: someone let in is listed as knowing, here and in the service's own
  export; the button goes when nobody is left; a refusal is shown in the service's words.

### [ ] S-4: Live (changes a running service: ask first)
- What: tag a rollback image, then rebuild, after narrative_engine's S-7. Start it with `WHIMSY_NPC_MAKER=on`, as it runs now.
- Undo: the rollback image, started the same way.
- Check: health answers, the sign-in page loads, and the owner writes a secret and plays one turn.
- Needs: S-1 to S-3
- Ticket: #45
## Likely failures
1. The words are too common ("father") and strip harmless text → the form warns on words found in more than 5
   sentences of the world's sheets → S-1.
2. An older service doesn't know the fields → the form isn't shown → S-1.
3. A guarded turn is slow and looks stuck → "{name} is answering…" → S-2.

## Not doing
- Finding secrets in existing sheets and offering to move them.

## Decided while building
- **D-5: A secret has a name too,** beside D-1's four fields: the notes, the "leave out" list and the refusals need
  something to call it. Cost if wrong: one more box. (Claude)
- **D-6: Whether the service keeps shared secrets is read from its published schema** (`/openapi.json`), since an older
  one takes the fields and drops them without a word. When it can't tell, the form is hidden and what is stored stays. (Claude)
- **D-7: Also refused:** a secret nobody knows, one without the truth, and a word under 3 letters, which would be found in
  nearly every sentence. A word in more than 5 sentences is only warned about. (Claude)
- **D-8: On a campaign the form shows only when it is in an era.** A chat has nobody to keep a secret from. (Claude)
- **D-9: A character's words still appear as they are written,** not only when their part is ready (D-3 said the latter):
  the service sends a guarded part sentence by sentence, already checked. "{name} is answering…" stands below. (Claude)
- **D-10: Letting someone in is in the Scene tab, under "What you know",** which is where the player's secrets are, with who
  knows each and its cover story. Only secrets the player's own character knows are there. (Claude)
