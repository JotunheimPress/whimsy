# Portraits as in npc_maker

Status: approved 2026-12-14 (D-5 changed by the owner's choice of card key, the same day)

Owner, 2026-12-14: Whimsy's portraits "should have the same portrait controls. it should work exactly the same as
npc_maker. there should be a portrait style screen as well, so there can be different styles." Today Whimsy's
Studio has only *Generate portrait* (×1–4) and a picker (NPC_MAKER_PLAN.md S-5). This plan gives a project on
npc_maker the Looks fields, npc_maker's whole portrait panel and its Portrait style screen, in Whimsy's screens,
over npc_maker's API (NPC_MAKER_PLAN.md Q-2: "Whimsy screens, npc_maker API"). The routes npc_maker lacks are
added by JotunheimPress/npc_maker's `PORTRAIT_API_PLAN.md`.

## Today

- Whimsy (`appcode/ui/studio.py`, `appcode/bff/studio.py`): on a moved project, *Generate portrait* with a count,
  a candidate grid of the job's pictures, *Use this one*, *Draw again* (`draw_portraits`, `portrait_job`,
  `use_portrait`; D-22 draws for the npc id). Pictures through `/pmedia/portrait-candidates/{id}`.
  `services/npc_client.py` calls npc_maker with the player's project token.
- npc_maker's page (same stack, pytincture + wapyt):
  - Studio **Looks** (`appcode/ui/studio.py` `LOOKS`): age, hair, eyes, build, face, clothing, setting, kept in
    `extensions.pantheon.look` until npc_maker's PORTRAIT_API_PLAN S-8 moves them to `extensions.whimsy.look`; *Show the portrait prompt* (editable; the edit is kept with the pictures, not the
    NPC) and the negative; *Generate portraits* with a count, status, *Cancel*; the NPC's kept candidates listed
    when it opens (family · seed), approve or discard.
  - **Portrait style** (`appcode/ui/portraits.py`, rail tile `#/portrait-style`): presets, the built-in and the
    project's styles, default marked; an editor of every template field (`openapi/portrait_template.v1.schema.json`)
    with the model family filling its shipped settings; Edit, Copy, Delete, Make default (owner, editor; others
    read); Export one or all, Import; **Make a style with AI** (description, what to look for, pasted text, up to
    3 documents); **Try it** on a chosen NPC with the unsaved style.
- Whimsy's card model and narrative_engine read `extensions.pantheon` as Whimsy's settings key from before
  2026-12-10, fold it into `extensions.whimsy` and drop it on write; narrative_engine keeps `whimsy`'s settings
  (`convert.card_settings`) and writes them back to npc_maker.
- Must not change: local projects (no npc_maker), sign-in and tokens, adventure packs, campaigns and chats.

## Decisions

- **D-1: Port npc_maker's screen code**, not a rewrite: `ui/portraits.py` and the Studio's portrait parts are the
  same stack, so Whimsy gets the same controls, wording and behaviour, with its BFF calling npc_maker's API instead
  of npc_maker's `main`. Kept in step by hand: a later change there is ported here. (Claude)
- **D-2: Only on a project on npc_maker with the switch on** (`npc_move.on_npc_maker`), as *Generate portrait*
  today: Looks, the portrait panel and the Portrait style tile. A local project keeps upload only. (Claude)
- **D-3: The preset library's admin screen stays in npc_maker.** Presets are listed on Whimsy's Portrait style
  screen and can be copied or made the default, as in npc_maker's project screen; admins change them in
  npc_maker, as they make invites and accounts there. (Claude)
- **D-4: The current picker is replaced** by npc_maker's panel (its candidates persist; discard is per picture).
  D-22's npc id and the wait until narrative_engine shows the new portrait (D-6) stay. (Claude)
- **D-5: Looks are edited in Whimsy's Studio and saved through narrative_engine**, in `extensions.whimsy.look`,
  like every other field; nothing writes npc_maker's card directly. One key for all three apps: npc_maker moves its
  card settings to `whimsy` (its PORTRAIT_API_PLAN D-7, S-8), since Whimsy and narrative_engine drop `pantheon`.
  (owner, 2026-12-14; was `extensions.pantheon.look`)

## Open questions

None.

## Steps

### [x] S-1: npc_client covers npc_maker's portrait and style routes
- Files: `services/npc_client.py`, `tests/test_npc_client.py`
- Interfaces: `profiles()`, `templates()`, `template(id)`, `save_template(id|None, doc, revision|None)`,
  `delete_template(id)`, `set_default(id)`, `import_templates(text)`, `prompt(npc_id, template_id, card, look)`,
  `portrait_job(npc_id, count, prompt, template_id, request_id)`, `cancel(job_id)`, `candidates(npc_id)` (all
  fields), `discard(candidate_id)`, `sample(npc_id, draft, request_id)`, `style_job(description, look_for, name,
  sources, passages, request_id)`; `job(id)` returns `ahead`, `title`, `result`. Slow ones (style job with
  documents, import) on `SLOW_TIMEOUT`.
- Check: `pytest tests/test_npc_client.py` against a stand-in; each route, refusals and npc_maker down.
- Needs: npc_maker PORTRAIT_API_PLAN S-1..S-6 merged (the stand-in follows its spec)
- Ticket: #50
- Done 2026-12-14: `pytest tests/test_npc_client.py` → 57 passed (each new route and body, the pickers outside the project, the style file sent as it is, every path in npc_maker's spec on `feature/portrait-api-parity`).

### [x] S-2: Looks in the Studio
- Files: `appcode/ui/studio.py`, `appcode/bff/studio.py`, `services/card_template.py` if needed, tests
- Values: npc_maker's seven fields, labels and placeholders; "Clothing and setting left empty come from the
  project's portrait style. The description, lore and secrets never go into a portrait."
- Check: a test saves Looks through the fake narrative_engine and reads them back from `whimsy.look`; an older
  card's `pantheon.look` reads; hidden on a local project; the narrative_engine round trip is npc_maker's S-8 check,
  and live in S-6.
- Needs: nothing
- Ticket: #51
- Done 2026-12-14: `tests/test_studio_looks.py` → 6 passed (saved through the fake narrative_engine and read back from `whimsy.look`, emptied looks go, an old page's save keeps them, a new card has them, an older `pantheon.look` reads, hidden on a local project or with the switch off, rules equal to npc_maker's); whole suite 1242 passed, 1 skipped; 3 mutations caught.

### [x] S-3: npc_maker's portrait panel in the Studio
- Files: `appcode/ui/studio.py`, `appcode/bff/studio.py`, `whimsy_web/media.py` if needed, `appcode/static/whimsy.css`,
  `tests/test_studio_portraits.py`
- Interfaces: BFF `Studio.portrait_prompt(card_id, fields, look)`, `draw_portraits(card_id, count, prompt,
  request_id)`, `portrait_job`, `cancel_portraits(job_id)`, `candidates(card_id)`, `use_portrait`,
  `discard_portrait(candidate_id)`; all through D-22's npc id.
- Values: npc_maker's wording ("Show the portrait prompt", "Generate portraits", "Pictures", status, "N ahead",
  "Cancel", the edit-kept tooltip); candidate tooltip "family · seed N".
- Check: tests for each BFF method; in the browser (S-6) the panel matches npc_maker's.
- Needs: S-1
- Ticket: #52
- Done 2026-12-14: `tests/test_studio_portraits.py` → 31 passed (each BFF method on a stand-in npc_maker: the prompt of the form as it stands and never the description, a queued second drawing with its edit and request id and how many are ahead, a full queue, cancel, candidates by the npc id with family, seed and draft, discard, down; an unsaved character asks nothing); whole suite 1250 passed, 1 skipped; 3 mutations caught. The page's panel is checked in the browser in S-6.

### [x] S-4: The Portrait style screen
- Files: `appcode/ui/portraits.py` (new, ported), `appcode/bff/portraits.py` (new), `appcode/whimsy.py` (tile and
  route), CSS, `tests/test_portrait_styles.py`
- Interfaces: route `#/portrait-style` and `#/portrait-style/<id>`; tile "Portrait style" (`mdi-palette-outline`)
  only under D-2.
- Values: npc_maker's lists (Look, Lighting, Detail, Palette), camera (Lens, Aperture, Framing, Pose), families
  (SDXL, Z-Image, FLUX.2), letterings, file format (`npc_maker.portrait_styles` v1, or one style), 1 MiB import cap.
- Check: tests for the BFF (list, save with revision clash, copy, delete, default, import, export shape equal to
  npc_maker's); a reader sees no edit buttons.
- Needs: S-1
- Ticket: #53
- Done 2026-12-14: `tests/test_portrait_styles.py` (the S-4 part) → list in npc_maker's page shape with the pickers, the owner may write and a reader may not (from the token's role), only on a project on npc_maker, the tile likewise, down; save new and at a revision, a clash, a refused field named, delete, default; import a bundle or one style, a bad or over-1 MB file changes nothing; the screen's lists, families, letterings, document limits and file format equal npc_maker's; whole suite 1268 passed, 1 skipped; 4 mutations caught. The screen is checked in the browser in S-6.

### [x] S-5: Make a style with AI and Try it
- Files: `appcode/ui/portraits.py`, `appcode/bff/portraits.py`, tests
- Values: npc_maker's form and limits (3 documents, a pasted passage counting as one; documents refused over
  12 MiB together, PORTRAIT_API_PLAN D-3); a job's draft opens in the editor unsaved; Try it on a chosen character.
- Check: tests with the stand-in (draft arrives, retry sends passages back, Try it's candidate shows); browser in S-6.
- Needs: S-4
- Ticket: #54
- Done 2026-12-14: `tests/test_portrait_styles.py` (the S-5 part) → the form sent as npc_maker's (documents, a pasted passage as a source), the draft arrives in the job's `result`, a retry sends the passages back and no documents, the empty description and a fourth document refused before npc_maker is asked, Try it by the character's npc id with its candidate and note, a gone character, cancel, a lost job. S-4 and S-5 share one screen file and are committed together (D-11). The browser check is S-6.

### [x] S-6: Live (running services and the GPU: ask)
- Changes: the running `whimsy` container rebuilt after npc_maker's S-7 (undo: tag `:pre-portrait-parity` first).
- Check, on a scratch project and side by side with npc_maker's page: Looks save and reach the prompt; Show the
  prompt, edit it, Generate (GPU), Cancel, candidates kept after a reload, Approve, Discard; Portrait style:
  make a style, copy a preset, make it the default, export and import, Make a style with AI (KoboldCPP), Try it
  (GPU); a drawing uses the new default; no console errors; adventure pack export still works.
- Needs: S-1..S-5, merged; npc_maker PORTRAIT_API_PLAN S-7
- Ticket: #55
- Done 2026-12-14: npc_maker rebuilt from `3103f37` and Whimsy from `b0c55b3` with `WHIMSY_NPC_MAKER=on` (rollbacks `npc_maker:pre-portrait-api`, `whimsy:pre-portrait-parity`). On a scratch account's new project, Whimsy's own code in the live container: 40 checks passed. These covered Looks through narrative_engine into npc_maker's `extensions.whimsy.look`; the prompt of an unsaved edit; a drawing of 2 (21 s), approve, discard; a queued second drawing cancelled; the whole style screen's calls; a style written with AI (27 s); and Try it (12 s). The one first-run failure was the check's: cancel answers the job as it is, and polled, it ends `cancelled`. Headless browser: 16 checks passed, no console errors. These covered the tile; Looks' seven fields; the old picker gone; kept candidates and the Approved mark after opening and after a reload; Show the portrait prompt; Generate with status and Cancel; a new candidate; Approve; and the style screen's list, Copy and Make a style with AI's form. Every candidate picture loads, with its family · seed tooltip. The scratch project was deleted and the account re-locked.

## Likely failures

1. A Whimsy save drops npc_maker's Looks → they live in `whimsy`, which every app keeps (D-5) → S-2's check and
   npc_maker's S-8 round trip.
2. A style job with documents is slower than pytincture's 30 s BFF limit → starting it returns at once with the job
   id and the page polls, as drawing does (S-5 check: start returns under 30 s with 3 large documents).
3. A tester (read-only) opens Portrait style → read-only view, no edit buttons (S-4 check).
4. npc_maker changes its screen later → Whimsy's port goes stale; D-1 says it's ported by hand.

## Not doing

- The preset library's admin screen (D-3).
- Portrait controls on a local project (D-2).
- Changes to how npc_maker draws or writes styles.

## Decided while building
- **D-8: Who may change styles comes from the session's project token** (Claude, 2026-12-14). npc_maker's page asks
  its own access check; Whimsy reads the role in the token it already sends (`NpcMaker.role`), for the page only:
  owner and editor get the edit buttons. npc_maker still checks every call. A player owns their project (D-15, D-16
  of WHIMSY_SERVICES_PLAN), so this matters only if one is ever shared. Cost if wrong: buttons a refusal answers.
- **D-9: Whimsy's router asks before leaving an unsaved style, as npc_maker's does** (Claude, 2026-12-14): the
  screen's `unsaved()` and the same question ("You have an unsaved portrait style. Leave it?"), and the browser's
  own on closing the tab. Without it an AI-written draft was lost on any click in the rail. Cost if wrong: one
  question.
- **D-10: A job is followed on the screen that started it** (Claude, 2026-12-14). Whimsy has no Tasks panel, so a
  style or sample job left by leaving the page isn't reopened there; its sample stays with the character's
  candidates in the Studio, and a style job's draft is lost (the leave question warns first). Cost if wrong: a
  Tasks panel later.
- **D-11: S-4 and S-5 in one commit** (Claude, 2026-12-14): one ported screen file holds both; splitting it would
  have meant porting the file twice. Each step has its own tick and Done line.
- **D-7: The old picker's wording goes with it** (Claude, 2026-12-14): *Approve* and "That's the portrait now." replace *Use this one* (NPC_MAKER_PLAN.md D-11), as npc_maker's panel says; D-4 replaces the picker. Approving still waits until narrative_engine shows the picture (NPC_MAKER_PLAN.md D-6). Cost if wrong: a word.

- **D-6: Built against npc_maker's branch, not its merged master.** S-1 says "Needs: … merged"; the tests use a
  stand-in and the spec check reads the sibling checkout, which is on `feature/portrait-api-parity`
  (JotunheimPress/npc_maker). Both PRs merge together, npc_maker's first, before S-6. Cost if wrong: an npc_maker
  review that changes a route means changing this client too.

