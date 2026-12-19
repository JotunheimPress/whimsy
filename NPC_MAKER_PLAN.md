# Characters and portraits from npc_maker

Status: approved 2026-12-14

Whimsy's characters move into npc_maker, the shared character and portrait maker, and Whimsy's own screens use
it: the Studio can generate a portrait (npc_maker draws a few, the player picks one), and Create with AI makes
characters with npc_maker's interview. Players keep one app and the same look. This is the Whimsy half of the owner's
goal (2026-12-14) that npc_maker makes the characters for Whimsy and Mythwarden. narrative_engine's half is done
(narrative_engine#30, PR #126; its NPC_MAKER_TEMPLATES_PLAN.md).

## Today

- **Characters are narrative_engine templates** in each player's project (WHIMSY_SERVICES_PLAN.md D-1, D-3).
  Every call goes through `services/ne_client.py` `NE(project_id)`, built in one place, `services/cards._ne(cur)`
  (`whimsy_web/auth.py` builds one more for a new project's chat settings). **No call sends a token**, and none
  needed one until now.
- **narrative_engine on npc_maker** (live since 2026-12-14): a project is `local` until
  `POST /api/v1/projects/{p}/templates/move-to-npc-maker` (owner or editor token) moves its characters,
  keeping their ids. After that a character write needs `Authorization: Bearer <a jp-auth access token for the
  project>` (none → 401, a tester → 403). Reads work without one, from narrative_engine's copy, which a signed-in
  owner's read refreshes at most every 5 s. Delete archives the NPC in npc_maker. Adventure packs, card
  import/export, campaigns and chats work unchanged.
- **Sign-in** (`whimsy_web/auth.py`): jp-auth tokens are kept server-side per session. `access_token(h)`
  refreshes with `client().refresh(refresh_token)` and **no project**, so the access token carries no project
  role. `services/jp_auth.py` `refresh(refresh_token, project_id=None)` already takes one. A player owns their
  project (`Whimsy: <name>`), so a project token would be an owner's.
- **Portraits** are uploads only: the Studio's *Choose portrait* (`appcode/ui/studio.py:195`), saved in the
  template's `image` through `PUT /templates/{id}`; served by `whimsy_web/media.py` `card_portrait`. Player
  characters' portraits are the same, on players. Nothing in Whimsy draws a picture.
- **Create with AI** (`services/creator.py`, `creator_kinds.py`, `appcode/bff/creator.py`, `appcode/ui/creator.py`):
  Whimsy's own interview, four kinds (character, player character, world, campaign start), its own model calls,
  importing through narrative_engine (WHIMSY_SERVICES_PLAN.md D-6). npc_maker's `services/creator.py` comes from
  the same companion code; its `/interviews` routes make `character` (an NPC).
- **npc_maker's API** (`../npc_maker/openapi/v1.json`), each call with a project token:
  - `/interviews` and its `answer`, `next`, `generate`, `aspects/{key}`, `sources`, `import` routes;
  - `POST /npcs/{id}/portrait-jobs` `{count 1–4, prompt?, request_id?}` → a job; `GET /jobs/{id}`;
  - `GET /npcs/{id}/portrait-candidates`, `GET /portrait-candidates/{id}`, `POST …/approve` (it becomes the
    portrait), `DELETE /portrait-candidates/{id}`.

  It runs on `ai-net` as `npc_maker:7865`.

Must keep working: adventure packs (export, import, the Adventure Packs page, delete), card import and export,
library export and import, campaigns, chats, personas. Must not touch: Mythwarden (paused), the companion
install.

## Decisions

- **D-1: Whimsy's screens over npc_maker's API.** Players stay in Whimsy. npc_maker's app is for its own users.
  (owner, 2026-12-14)
- **D-2: Projects move automatically.** Once this is on, a player's project moves to npc_maker after their next
  sign-in, keeping every id, so campaigns and chats are untouched. A move that fails leaves the project as it was
  and is tried again at the next sign-in. (owner, 2026-12-14)
- **D-3: Access tokens are for the player's project.** `access_token(h)` refreshes with the session's project
  once it is known, so narrative_engine and npc_maker see an owner of that project. Before the project exists (the
  first sign-in), the token is the account's, as now. Cost if wrong: none outside this plan; `/me` and
  `/projects` take either. (Claude)
- **D-4: Every narrative_engine call carries the session's token.** `NE(project_id, token=None)`, where `token` is
  an async callable giving the current access token, called per request, so a refresh mid-session is picked up.
  `cards._ne(cur)` passes the session's. Streams too. It never reaches the browser or a log. (Claude)
- **D-5: Characters are read and written through narrative_engine, as now.** npc_maker is called directly only for
  what narrative_engine doesn't do: interviews, portrait jobs and their candidates. So there is one view of a
  project's characters, the one campaigns use. (Claude)
- **D-6: After a change made in npc_maker, Whimsy waits for narrative_engine to see it.** narrative_engine refreshes at
  most every 5 s. So after an interview's import or a portrait's approval, Whimsy reads the character again
  until the change shows, for at most `SEEN_WAIT` = 8 s, then shows it anyway with "It may take a moment to show
  everywhere." Cost if wrong: a stale screen for a few seconds. (Claude)
- **D-7: Candidate pictures are served by Whimsy** (`/media/portrait-candidates/{id}`), fetched from npc_maker
  with the session's token, since the browser holds no token. They're checked as pictures like any portrait.
  (Claude)
- **D-8: Only characters get generated portraits and npc_maker's interview.** npc_maker draws for its NPCs, and
  its interview makes only characters. Player characters keep uploads. Player-character, world and
  campaign-start interviews stay Whimsy's own (WHIMSY_SERVICES_PLAN.md D-6). (Claude, from npc_maker's API)
- **D-9: A switch, `WHIMSY_NPC_MAKER`, off by default.** Off: nothing changes (no move, no Generate portrait, the
  character interview is Whimsy's). On: the moves (D-2) and the new screens. It is turned on in S-9, once checked.
  Cost if wrong: one more setting until the old path is removed (Not doing). (Claude)
- **D-10: The move runs after sign-in, in the background,** never inside it: pytincture gives sign-in 15 s, and a
  project with many portraits takes longer. Until it finishes the project is `local`, which works as now. One
  move per project at a time. (Claude)
- **D-11: Wording.** Studio button *Generate portrait*; while drawing, "Drawing 2 portraits…" with npc_maker's
  progress; a candidate's button *Use this one*; none liked: *Draw again*. If npc_maker is down: "Portraits can't be
  drawn right now. Try again in a moment." Delete dialogs are unchanged. (Claude)

## Open questions

None.

## Steps

### [x] S-1: The session's access token is for the player's project
- Files: `whimsy_web/auth.py`, `tests/test_auth.py`
- Interfaces: `access_token(h)` unchanged in signature; refreshes with `project_id=row.project_id` when the row
  has one. At sign-in with a project found, the first access token is replaced by a project one (one more
  `/token` call). `_retry_project` does the same once it finds the project.
- Check: with the fake jp-auth, a signed-in session's token carries the project. A session made before this change
  (account token cached) gets a project token at its next refresh. A refresh failure still signs out as now. The
  refresh token is replaced each time, as now.
- Needs: nothing
- Ticket: #38
- Done 2026-12-14: pytest tests/test_web_sign_in.py → 36 passed (4 new; 3 mutations each caught); whole suite 1120 passed, 1 skipped

### [x] S-2: Every narrative_engine call carries that token
- Files: `services/ne_client.py`, `services/cards.py`, `whimsy_web/auth.py`, `tests/test_ne_client.py`,
  `tests/conftest.py`
- Interfaces: `NE(project_id, token: Optional[Callable[[], Awaitable[str]]] = None)`; `_op` and the stream add
  `Authorization: Bearer …` when `token` is given. A 401 or 403 from narrative_engine is a `Refused` as now; its
  detail ("sign in to change characters") is shown.
- Check:
  - the fake narrative_engine (conftest) records headers: every op in `ROUTES` and every stream sends the token;
  - none is sent without a session;
  - the token is in no log line (caplog) and in no BFF answer;
  - the whole suite passes.
- Needs: S-1
- Ticket: #39
- Done 2026-12-14: pytest tests/test_ne_client.py tests/test_ne_token.py → 41 passed (10 new; 4 mutations each caught); whole suite 1130 passed, 1 skipped

### [x] S-3: A client for npc_maker's interviews and portraits
- Files: `services/npc_client.py`, `tests/test_npc_client.py` (a stand-in, never a running npc_maker)
- Interfaces: `NpcMaker(project_id, token)`, async, a plain module like `ne_client`:
  - interviews: `start_interview(kind="character", title="")`, `interview(id)`, `answer(id, text, action)`,
    `next(id)`, `generate(id)`, `edit_aspect(id, key, value)`, `add_source(id, name, data)`, `import_(id)`,
    `delete_interview(id)`;
  - portraits: `portrait_job(npc_id, count, prompt=None, request_id)`, `job(id)`, `candidates(npc_id)`,
    `candidate_image(id) -> (bytes, type)`, `approve(id)`, `drop_candidate(id)`.
- Values: `NPC_MAKER_URL` (default `http://npc_maker:7865`). 5 s per call, 60 s for `generate` and `import_`.
  Errors: `NpcDown` (no answer, 5xx) and `NpcRefused(status, problem)`, like `ne_client`.
- Check: each call and error against the stand-in; the token only in the header.
- Needs: nothing
- Ticket: #40
- Done 2026-12-14: pytest tests/test_npc_client.py → 42 passed (6 mutations each caught; its routes checked against npc_maker's openapi/v1.json)

### [x] S-4: A project moves to npc_maker after sign-in
- Files: `whimsy_web/auth.py` (or `services/npc_move.py`), `services/web_sessions.py` (the project file records
  `moved_at`), `tests/test_npc_move.py`
- Interfaces: with `WHIMSY_NPC_MAKER=on`, after a sign-in or a found project: if the project file has no
  `moved_at`, a background task (D-10) asks narrative_engine `GET …/templates/source`. If it is `local`, it
  `POST`s `…/move-to-npc-maker`, then records `moved_at` when `switched`. One task per project (a lock, as
  `_project_locks`).
- Check, with fakes:
  - sign-in returns at once while the move runs;
  - a project already on npc_maker is only recorded;
  - a move that fails (or reports `failed`) records nothing, and the next sign-in tries again;
  - two sign-ins start one move;
  - switch off: nothing is asked.
- Needs: S-2
- Ticket: #41
- Done 2026-12-14: pytest tests/test_npc_move.py → 10 passed (6 mutations caught; the two-sign-ins test rewritten after one wasn't); whole suite 1182 passed, 1 skipped

### [x] S-5: The Studio generates a portrait
- Files: `appcode/bff/studio.py`, `appcode/ui/studio.py`, `whimsy_web/media.py`
  (`/media/portrait-candidates/{id}`), `tests/test_studio_portraits.py`
- Interfaces: BFF `Studio.draw_portraits(card_id, count=2)` → `{job_id}`; `portrait_job(job_id)` →
  `{state, progress, candidates: [{id, url}]}`; `use_portrait(card_id, candidate_id)`;
  `drop_portraits(card_id)`. The page polls `portrait_job` every 2 s while drawing. Each call is short: pytincture
  allows 30 s.
- Values: D-11's wording. The count defaults to 2 (npc_maker's), and the player can pick 1–4. Shown only with the
  switch on and the project moved. *Choose portrait* (upload) stays.
- Check:
  - a job's candidates show, and *Use this one* makes it the character's portrait in the Studio and on Discover
    (after D-6's wait);
  - another account's candidate id is refused (npc_maker 404 → "not found");
  - npc_maker down shows D-11's message;
  - the BFF never returns a token;
  - the media route sends only a whole picture.
- Needs: S-3, S-4
- Ticket: #42
- Done 2026-12-14: pytest tests/test_studio_portraits.py → 17 passed (7 mutations caught, one after a test was tightened); whole suite 1199 passed, 1 skipped. The page part (`appcode/ui/studio.py`) parses but is checked in a browser only at S-9

### [x] S-6: Create with AI makes characters with npc_maker's interview
- Files: `appcode/bff/creator.py`, `services/creator.py` (the character kind's calls), `tests/test_creator_npc.py`
- Interfaces: with the switch on and the project moved, an interview of kind `character` is npc_maker's. The BFF
  methods keep their names and answers (`start`, `get`, `answer`, `add_source`, `generate`, `edit`,
  `do_import`, `delete`), so `appcode/ui/creator.py` is unchanged. The interview's id is npc_maker's, prefixed
  `npc:` so the BFF knows where it lives. `do_import` waits for narrative_engine to see the NPC (D-6), then opens
  the Studio on it. Other kinds and old interviews are Whimsy's, as now.
- Check:
  - against the stand-in, a character interview runs from start to import and the character is in Discover;
  - a world interview is still Whimsy's;
  - an interview's JSON from npc_maker reads in Whimsy's page (a shape test from npc_maker's real answer,
    recorded once into `tests/fixtures/`).
- Needs: S-3, S-4
- Ticket: #43
- Done 2026-12-14: pytest tests/test_creator_npc.py → 12 passed (6 mutations caught); whole suite 1211 passed, 1 skipped. The fixture is npc_maker's own view of a new character interview, made offline from its checkout (no running service)

### [x] S-7: Everything else that touches characters works on a moved project
- Files: `tests/test_on_npc_maker.py`
- Check: with the fake narrative_engine requiring a token for character writes (401 without, as the real one):
  - Studio save and delete; card import and export; library export and import;
  - adventure pack export, import, the Adventure Packs page and deleting an import;
  - starting a campaign and a chat; personas.

  Each passes, and fails if the token is dropped.
- Needs: S-2
- Ticket: #44
- Done 2026-12-14: pytest tests/test_on_npc_maker.py → 2 passed (12 suites pass with the rule; 6 that write characters through narrative_engine break without the token); whole suite with the rule on → 1211 passed; whole suite 1213 passed, 1 skipped

### [x] S-8: Docs say how it works
- Files: `CLAUDE.md`, `README.md` (`WHIMSY_NPC_MAKER`, `NPC_MAKER_URL`), `run-podman.sh` (passes both),
  `WHIMSY_SERVICES_PLAN.md` (D-1's "later plan" points here)
- Check: `bash -n run-podman.sh`; the README names both settings.
- Needs: S-5, S-6, S-7
- Ticket: #45
- Done 2026-12-14: bash -n run-podman.sh → ok; README, CLAUDE.md and run-podman.sh name WHIMSY_NPC_MAKER and NPC_MAKER_URL; WHIMSY_SERVICES_PLAN.md D-1 points here

### [x] S-9: Live (running services and your data: ask)
- Changes:
  - the running `whimsy` container, rebuilt with `WHIMSY_NPC_MAKER=on` (undo: tag the running image
    `:pre-npc-maker` first, run it again with the switch off);
  - at your next sign-in your project moves to npc_maker (Haldon Legacy's characters included). The move keeps ids,
    and isn't undone by the rollback: a moved project stays on npc_maker, which works with either image.
- Check in the browser, signed in as you:
  - the move finishes (`templates/source` says `npc_maker`, `left` 0);
  - Discover and the Studio show every character with its portrait;
  - an edit saves;
  - *Generate portrait* draws (uses the GPU) and *Use this one* sticks;
  - Create with AI makes a character;
  - an adventure pack exports, imports and its import deletes;
  - a campaign turn and a chat turn play;
  - no console errors.
- Needs: S-8, merged
- Ticket: #46
- Done 2026-12-14: rebuilt with `WHIMSY_NPC_MAKER=on` (rollback `whimsy:pre-npc-maker`). Your project moved at
  sign-in (21 characters, `source` npc_maker, `left` 0, all 16 portraits; the other 5 had none). The browser
  check ran headless (Playwright) on a scratch account's own project, since Claude in Chrome wasn't connected:
  the move, a Studio character and an edit, Create with AI on npc_maker, a pack exported, imported and its import
  deleted, a campaign turn (20 s), a chat turn (5 s), no console errors. *Generate portrait* failed on every
  moved character: fixed by D-22 (#48, narrative_engine#128, both rebuilt; rollbacks `whimsy:pre-npc-id`,
  `narrative_engine:pre-npc-id`). Rechecked on a fresh scratch project: drawn (12 s on the GPU), *Use this one*
  seen by narrative_engine, a save after it kept it, and the picker in the browser. Scratch projects deleted.

## Likely failures

1. A session signed in before S-1 has an account token cached → its first character write after the move gets 401
   → the cached token is dropped when the project is known (S-1 check: "a session made before this change").
2. A move that takes longer than a sign-in, or a restart halfway → the project stays `local` (narrative_engine
   switches only when all moved) and the next sign-in finishes it → S-4 checks.
3. ComfyUI busy, or KoboldCPP holding the GPU, makes a portrait job slow or fail → the page keeps polling with
   npc_maker's progress, a failed job shows npc_maker's error and *Draw again* → S-5 check with a slow and a failed
   job.
4. narrative_engine hasn't refreshed yet after an import or approval → D-6's wait, then the note → S-5 and S-6
   checks with a stand-in that shows the change late.
5. npc_maker's interview JSON differs from Whimsy's in some field → the page breaks on it → S-6's recorded-shape
   test; S-9 runs a real one.

## Not doing

- Removing Whimsy's own character interview and the switch (D-9): a later change, after a few weeks on npc_maker.
- Player-character portraits from npc_maker (D-8).
- npc_maker's app for players, its portrait templates and presets screens, and its manifests.
- Mythwarden (paused). Any change to narrative_engine or npc_maker; if one is needed, it becomes an issue there.

## Decided while building

- **D-12: `ne_client` lists narrative_engine's two new routes now** (`templates_source`,
  `move_templates_to_npc_maker`, the move with the 120 s file timeout). Master's spec test was already failing on
  them since narrative_engine PR #126; S-4 uses them. Cost if wrong: none.
- **D-13: a cached token records the project it is for.** `access_token` replaces one made for no project or
  another, so a session signed in before S-1, or one whose project is found later, gets a project token at its
  next call. jp-auth gives a non-member a token with no role rather than refusing, so a gone project can't sign
  anyone out. Cost if wrong: one more `/token` call per session.
- **D-14: a token that can't be had sends no header,** never an error (`auth.token_source`): reads keep working,
  narrative_engine refuses only character writes on a moved project, and the next page call signs out a session
  jp-auth ended. `ne_client.fixed(token)` serves sign-in, which has its token before the session exists. Cost if
  wrong: a write during a jp-auth outage says "sign in to change characters" instead of "can't be reached".
- **D-15: npc_maker's model steps are streams with no limit once they start** (`next`, `answer`, `generate`,
  `add_source` always answer `text/event-stream`). They get 5 s to start, as narrative_engine's streams do,
  instead of S-3's 60 s for `generate`. `import_` and `approve` get 60 s (`SLOW_TIMEOUT`). npc_maker runs a cut
  step on and saves it, so a cut is `NpcDown(CUT)` and the interview's `working` tells the rest. The
  `interviews()` list was added for S-6's overview. Cost if wrong: a hung step waits until the page's Stop.
- **D-16: the move lives in `services/npc_move.py`,** started from `auth.authenticate` and `_retry_project`.
  `npc_move.on_npc_maker(account, project)` (switch on and the move recorded) is what S-5 and S-6 use to show the
  new screens. `keep_project` keeps `moved_at` for the same project and drops it for another. Cost if wrong: none
  outside this plan.
- **D-17: no `drop_portraits`.** npc_maker clears unchosen candidates itself after 30 days, so the picker only has
  *Use this one* and *Draw again*. A second drawing while one runs gets npc_maker's 409, which names the running
  job: the Studio picks that job up. A `lost` job (npc_maker restarted) says "The picture maker restarted. Draw
  again." Cost if wrong: candidates stay in npc_maker for up to 30 days.
- **D-18: choosing a portrait can't be undone by a save made before narrative_engine shows it.** narrative_engine
  uploads a portrait only when the saved image differs from its copy, and the Studio sends the copy unchanged.
  Checked in narrative_engine's `npc_templates.push`. Cost if wrong: an old portrait back after a quick save.
- **D-19: npc_maker's interviews are marked `npc-`, not `npc:`,** as safe anywhere in the page's address. A
  character interview started from a world stays Whimsy's: it joins the world's cast, which npc_maker's interview
  can't do. npc_maker's interview asks six more appearance aspects (build, clothing, eyes, face, hair, setting) for
  its portraits; the page shows them like any other. Its generated files aren't offered (npc_maker has no route
  for them): the Studio exports the character. An import narrative_engine hasn't shown within 8 s opens nothing
  and says "Imported: <name>." Cost if wrong: a click to Cast to find it.
- **D-20: the token rule is a switch on the fake narrative_engine** (`WHIMSY_TEST_NE_NEEDS_TOKEN=1`, with
  `WHIMSY_TEST_DROP_TOKEN=1` to prove it bites), and `test_on_npc_maker.py` runs the character suites in a
  subprocess both ways (~15 s). The whole suite passes with the rule on. The no-token run showed a test of
  S-4's that could spin forever when both moves end at once (a gather of done tasks never yields); its loop
  now waits only on unfinished tasks. That was the test, not the move code. Cost if wrong: none.
- **D-21: fixes from the branch's code review.**
  - jp-auth down while a token is due: narrative_engine calls use the cached token while it is good, and for
    10 s (`AUTH_BACKOFF_S`) none waits on another refresh. Before, each call waited on jp-auth, then went
    without a token.
  - D-18 had a gap. A save made just after choosing a portrait could still write the old one back, if
    narrative_engine refreshed between the Studio's read and its write. A save after an unseen choice now
    sends `portrait_after`: it waits for the new portrait, up to 8 s, or saves nothing and says "The new
    portrait is still on its way. Save again in a moment."
  - The move logs and survives any failure, not only narrative_engine's.
  - `SLOW_TIMEOUT` is 15 s, not 60 s: pytincture ends a plain BFF call at 30 s, and an import or approval
    is followed by up to 8 s of waiting.

  Not fixed:
  - the merged Create with AI list sorts by the two apps' timestamps as text (both naive local time, from
    the same companion code);
  - a 409 naming a job object, not an id: npc_maker sends the bare id.
- **D-22: the Studio draws for the character's npc_maker id, from narrative_engine (2026-12-14).** Found by
  S-9's live check: *Generate portrait* failed on every moved character ("That isn't there any more"). A move
  keeps narrative_engine's ids, but npc_maker gives each NPC its own, and the Studio sent the template id. Only
  characters made in npc_maker (Create with AI) have one id in both. `Studio.draw_portraits` now asks
  narrative_engine's `GET …/templates/{id}/npc` (JotunheimPress/narrative_engine#128, its D-19) through
  `cards.npc_id`, and uses the card's own id when that is null. A gone character is said so before npc_maker is
  asked. The job and candidate calls use npc_maker's own ids and need nothing. The fake narrative_engine now
  gives every character another npc id (`FakeNE.npc_ids`), as the real one does; the tests had kept the two
  equal, which is how this got through. Cost if wrong: one more narrative_engine call per drawing.
