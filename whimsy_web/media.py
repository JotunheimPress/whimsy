"""Plain routes beside the BFF: card and persona portraits, card import and export, the
whole library out and in (``/pmedia/library/…``, narrative_engine's project file), adventure and seed packs
in, adventure packs out, and the guide.

Why not BFF: the BFF is JSON (8 MiB requests), and an image belongs in an ``<img src>``
the browser can cache; uploads are multipart files. These routes read the signed-in user from
pytincture's session (``request.session["user"]``, the claims ``whimsy_web.auth``
returned at login) and resolve them to that user's library, so a URL only ever serves
the caller's own files — the same isolation the old routes get from Whimsy's cookie.

Caching: the browser keeps a portrait and asks before each use (``whimsy_web/image_cache.py``); a strong
ETag from the card's or persona's ``updated_at`` answers 304 while it is unchanged.

Two forms (``whimsy_web/pictures.py``): ``.webp`` is the small picture every screen shows, ``.png`` the full one,
for downloading.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import re
from typing import Literal

import hmac

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import Response

from whimsy_web.image_cache import keep
from whimsy_web.pictures import small, without_notes

router = APIRouter(prefix="/pmedia")

_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


async def _ctx(request: Request):
    from whimsy_web.auth import ctx_for

    session = getattr(request, "session", None) or {}
    user = session.get("user")
    cur = await ctx_for(user if isinstance(user, dict) else None)
    if cur is None:
        raise HTTPException(status_code=401, detail="not signed in")
    return cur


async def _picture(request: Request, data_b64: str | None, version: str, form: str) -> Response:
    """A stored portrait as `form`: "webp", the small one the screens show, or "png", the full one to download."""
    if not data_b64:
        raise HTTPException(status_code=404, detail="no image")
    etag = f'"{hashlib.sha256(version.encode()).hexdigest()[:16]}-{form}"'
    headers = keep(request, etag)
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    try:
        raw = base64.b64decode(data_b64.split(",", 1)[-1])
    except ValueError:
        raise HTTPException(status_code=404, detail="unreadable image")
    body, kind = (await asyncio.to_thread(small, raw)) if form == "webp" else (without_notes(raw), "image/png")
    return Response(content=body, media_type=kind, headers=headers)


async def _card(cur, card_id: str):
    """A card from narrative_engine (services/cards.py), or the HTTP error the page should get."""
    from services import cards
    from services.cards import NoProject
    from services.ne_client import Refused, ServiceDown

    try:
        card = await cards.get(cur, card_id)
    except ServiceDown:
        raise HTTPException(status_code=503, detail="the story engine isn't answering")
    except NoProject as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except Refused as exc:
        raise HTTPException(status_code=400, detail=exc.detail or "refused")
    if card is None:
        raise HTTPException(status_code=404, detail="no such card")
    return card


@router.get("/card/{card_id}.{form}")
async def card_portrait(card_id: str, form: Literal["webp", "png"], request: Request):
    if not _ID.match(card_id):
        raise HTTPException(status_code=404, detail="no such card")
    card = await _card(await _ctx(request), card_id)
    return await _picture(request, card.image, f"{card.id}:{card.updated_at}", form)


@router.get("/portrait-candidates/{candidate_id}")
async def portrait_candidate(candidate_id: str, request: Request, size: str = ""):
    """A picture npc_maker drew, waiting to be chosen (NPC_MAKER_PLAN.md S-5, D-7): fetched with the player's
    token, since the browser holds none. Only the caller's project's candidates exist for them (npc_maker 404s
    any other), and only a whole PNG, JPEG or WebP is passed on. `?size=small` is the one the panel shows."""
    from services import npc_client
    from services.cards import NoProject

    if not _ID.match(candidate_id):
        raise HTTPException(status_code=404, detail="no such picture")
    try:
        data, kind = await npc_client.for_player(await _ctx(request)).candidate_image(candidate_id)
    except npc_client.NpcDown:
        raise HTTPException(status_code=503, detail="portraits can't be drawn right now")
    except NoProject as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except npc_client.NpcRefused as exc:
        raise HTTPException(status_code=404 if exc.status in (403, 404) else 400, detail="no such picture")
    headers = {**keep(request, f'"{candidate_id}{"-small" if size == "small" else ""}"'), "X-Content-Type-Options": "nosniff"}   # never redrawn
    if request.headers.get("if-none-match") == headers["ETag"]:
        return Response(status_code=304, headers=headers)
    if size == "small":
        shrunk, as_kind = await asyncio.to_thread(small, data)
        data, kind = (data, kind) if shrunk is data else (shrunk, as_kind)
    return Response(content=data, media_type=kind, headers=headers)


@router.get("/persona/{persona_id}.{form}")
async def persona_portrait(persona_id: str, form: Literal["webp", "png"], request: Request):
    """The player character's portrait, from narrative_engine (S-5)."""
    from services import catalog
    from services.cards import NoProject
    from services.ne_client import Refused, ServiceDown

    if not _ID.match(persona_id):
        raise HTTPException(status_code=404, detail="no such persona")
    try:
        d = await catalog.raw(await _ctx(request), "player", persona_id)
    except ServiceDown:
        raise HTTPException(status_code=503, detail="the story engine isn't answering")
    except NoProject as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except Refused as exc:
        raise HTTPException(status_code=400, detail=exc.detail or "refused")
    if d is None:
        raise HTTPException(status_code=404, detail="no such persona")
    return await _picture(request, d.get("image"), f"{d['id']}:{d.get('updated_at')}", form)


@router.get("/card/{card_id}/export.png")
async def card_export(card_id: str, request: Request, version: int = 2):
    """The character as a V2/V3 PNG card (download), rebuilt from its template (D-10)."""
    from services import card_io

    if not _ID.match(card_id) or version not in (2, 3):
        raise HTTPException(status_code=404, detail="no such card")
    card = await _card(await _ctx(request), card_id)
    fname = (card.name or "card").replace(" ", "_") + ".png"
    return Response(content=card_io.export_card_png(card, version=version), media_type="image/png",
                    headers={"Content-Disposition": f'attachment; filename="{fname}"'})


# --- uploads (Studio, Phase 4) -------------------------------------------------------
def _require_csrf(request: Request) -> None:
    """These POSTs never pass through pytincture's BFF handler, which is what checks
    CSRF there; mirror it. The page sends the token from its CSRF cookie."""
    session = getattr(request, "session", None) or {}
    expected = str(session.get("csrf_token") or "")
    supplied = request.headers.get("x-csrf-token", "")
    if not expected or not supplied or not hmac.compare_digest(expected, supplied):
        raise HTTPException(status_code=403, detail="CSRF validation failed")


@router.post("/import")
async def import_card(request: Request, file: UploadFile = File(...)):
    """A V2/V3 PNG or JSON card -> a new character. Any other text file answers
    ``{"convert": true}``: the Studio then converts it with the model and opens a draft."""
    from services import card_io, cards
    from whimsy_web.present import ne_failure

    cur = await _ctx(request)
    _require_csrf(request)
    raw = await file.read()
    try:
        card = card_io.import_card_bytes(raw, file.filename or "")
    except card_io.NeedsConversion:             # not a standard card: Studio.convert
        return {"ok": False, "convert": True}
    except Exception as exc:  # noqa: BLE001 - any unreadable file
        raise HTTPException(status_code=400, detail=f"could not parse card: {exc}")
    try:
        saved = await cards.create(cur, card)
    except Exception as exc:  # noqa: BLE001
        if (failed := ne_failure(exc)) is None:
            raise
        return failed
    return {"ok": True, "id": saved.id, "name": saved.name}


# --- files in and out through narrative_engine (S-8) -------------------------------------
# The library file is narrative_engine's project file; adventure packs and seed packs are its imports. Uploads
# come up in parts: pytincture caps every request body at 16 MiB (one limit for the whole app, signed in or
# not), and raising it would raise it for every route. The page sends ≤ 8 MiB parts in order to a dot-file in
# the caller's own folder, then asks for the import, which hands the whole file to narrative_engine.
_UPLOAD = re.compile(r"^[0-9a-f]{16}$")
PART_MAX = 8 * 1024 * 1024
UPLOAD_STALE = 24 * 3600
# The most each upload may be: narrative_engine's own limits for packs; a project file is read into memory
# here before it is sent, so it stops well short of narrative_engine's 1 GiB.
UPLOAD_MAX = {"library": 512 * 1024 ** 2, "adventure": 64 * 1024 ** 2, "seedpack": 64 * 1024 ** 2}
# narrative_engine's project file kinds, as the page names them.
KIND_WORDS = {"templates": ("character", "characters"), "players": ("persona", "personas"),
              "worlds": ("world", "worlds"), "scenarios": ("scenario", "scenarios"),
              "chat_settings": ("settings", "settings"),
              "pairings": ("starting relationship", "starting relationships")}


def _library(cur):
    return cur.root                                   # data/u/<uid>/: uploads in progress


def _upload_path(cur, upload: str):
    if not _UPLOAD.match(upload):
        raise HTTPException(status_code=404, detail="no such upload")
    return _library(cur) / f".upload-{upload}.zip"


def _kind(request: Request) -> str:
    return request.url.path.split("/pmedia/", 1)[1].split("/", 1)[0]


async def _ne(cur, op: str, *args, **kw):
    """One narrative_engine call, its refusals as the page's HTTP errors."""
    from services import campaign_view
    from services.cards import NoProject
    from services.ne_client import Refused, ServiceDown

    try:
        return await getattr(campaign_view.ne(cur), op)(*args, **kw)
    except ServiceDown:
        raise HTTPException(status_code=503, detail="the story engine isn't answering")
    except NoProject as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except Refused as exc:
        raise HTTPException(status_code=404 if exc.status == 404 else 400,
                            detail=f"Can't import it: {exc.detail}" if op.startswith("import")
                            else exc.detail or "refused")


def _zip(data: bytes, name: str) -> Response:
    return Response(content=data, media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


async def _uploaded(cur, upload: str) -> bytes:
    """The whole upload, removed from disk."""
    path = _upload_path(cur, upload)
    if not path.exists():
        raise HTTPException(status_code=404, detail="no such upload")
    try:
        return await asyncio.to_thread(path.read_bytes)   # up to 512 MiB: off the event loop
    finally:
        path.unlink(missing_ok=True)


def library_summary(report: dict) -> str:
    """What a project file import did, in words."""
    def counts(d: dict) -> str:
        parts = [f"{n} {KIND_WORDS.get(k, (k, k))[n != 1]}" for k, n in (d or {}).items() if n]
        return ", ".join(parts)
    added = counts(report.get("added"))
    text = f"Added {added}." if added else "Nothing new to add."
    left = int((report.get("left_out") or {}).get("campaigns") or 0)
    if left:
        text += f" {left} playthrough{'s' if left != 1 else ''} in the file {'were' if left != 1 else 'was'} left out."
    return text


@router.get("/library/export")
async def library_export(request: Request):
    """The caller's library as narrative_engine's project file: characters, personas, worlds, scenarios,
    settings and where each relationship starts. No campaigns, chats or memories (a clean start)."""
    from datetime import datetime

    cur = await _ctx(request)
    data = await _ne(cur, "export_project")
    return _zip(data, f"whimsy-library-{datetime.now():%Y%m%d-%H%M}.zip")


@router.post("/library/import/start")
@router.post("/adventure/import/start")
@router.post("/seedpack/import/start")
async def library_import_start(request: Request):
    """A new upload; also clears this user's uploads abandoned more than a day ago."""
    import secrets
    import time

    cur = await _ctx(request)
    _require_csrf(request)
    _library(cur).mkdir(parents=True, exist_ok=True)
    for old in _library(cur).glob(".upload-*.zip"):
        try:
            if time.time() - old.stat().st_mtime > UPLOAD_STALE:
                old.unlink()
        except OSError:
            pass
    upload = secrets.token_hex(8)
    _upload_path(cur, upload).touch(mode=0o600)
    return {"ok": True, "upload": upload, "part_max": PART_MAX}


@router.post("/library/import/{upload}/part")
@router.post("/adventure/import/{upload}/part")
@router.post("/seedpack/import/{upload}/part")
async def library_import_part(upload: str, request: Request, offset: int = 0):
    """The next part, at ``offset``. Parts must arrive in order; a resend of the last one is
    refused, so a gap or a repeat can't corrupt the file."""
    cur = await _ctx(request)
    _require_csrf(request)
    path = _upload_path(cur, upload)
    if not path.exists():
        raise HTTPException(status_code=404, detail="no such upload")
    body = await request.body()
    size = path.stat().st_size
    if not body or len(body) > PART_MAX:
        raise HTTPException(status_code=400, detail=f"a part must be 1 byte to {PART_MAX} bytes")
    if offset != size:
        raise HTTPException(status_code=409, detail=f"expected the part at {size}, got {offset}")
    if size + len(body) > UPLOAD_MAX[_kind(request)]:
        path.unlink(missing_ok=True)
        raise HTTPException(status_code=413, detail="too large to import")
    with open(path, "ab") as out:
        out.write(body)
    return {"ok": True, "size": size + len(body)}


@router.post("/library/import/{upload}/finish")
async def library_import_finish(upload: str, request: Request):
    """Merge the uploaded project file into the caller's project: what was added, and what was kept."""
    cur = await _ctx(request)
    _require_csrf(request)
    report = await _ne(cur, "import_project", await _uploaded(cur, upload))
    return {"ok": True, "report": report, "summary": library_summary(report)}


# --- adventure packs (D-11; ADVENTURE_PACKS_PLAN.md): a scenario made into a pack, a fresh start ---------
@router.post("/adventure/export")
async def adventure_export(request: Request):
    """A scenario made into an adventure pack, as its pack says (ADVENTURE_PACKS_PLAN.md D-4). Body: {scenario_id}."""
    import io
    import json
    import zipfile

    cur = await _ctx(request)
    _require_csrf(request)
    try:
        body = json.loads(await request.body() or b"{}")
        scenario_id = str(body.get("scenario_id") or "")
    except (ValueError, AttributeError):
        raise HTTPException(status_code=400, detail="unreadable request")
    if not _ID.match(scenario_id):
        raise HTTPException(status_code=404, detail="campaign not found")
    data = await _ne(cur, "export_adventure", scenario_id)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            name = str(json.loads(zf.read("manifest.json")).get("name") or "")
    except (KeyError, ValueError, zipfile.BadZipFile):
        name = ""
    safe = re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-")[:60] or "adventure"
    return _zip(data, f"{safe}.whimsy-adventure.zip")


@router.post("/adventure/import/{upload}/check")
async def adventure_import_check(upload: str, request: Request):
    """What the uploaded pack holds (narrative_engine's dry run). The upload stays, for ``finish``."""
    cur = await _ctx(request)
    _require_csrf(request)
    path = _upload_path(cur, upload)
    if not path.exists():
        raise HTTPException(status_code=404, detail="no such upload")
    try:
        pack = await _ne(cur, "import_adventure", await asyncio.to_thread(path.read_bytes), True)
    except HTTPException:
        path.unlink(missing_ok=True)
        raise
    return {"ok": True, "pack": pack}


@router.post("/adventure/import/{upload}/finish")
async def adventure_import_finish(upload: str, request: Request):
    """The pack as new items in the caller's project: {world_id, scenario_id, player_id, name, …}."""
    cur = await _ctx(request)
    _require_csrf(request)
    report = await _ne(cur, "import_adventure", await _uploaded(cur, upload))
    return {"ok": True, "report": report}


@router.post("/adventure/import/{upload}/discard")
async def adventure_import_discard(upload: str, request: Request):
    """The player looked inside and said no."""
    cur = await _ctx(request)
    _require_csrf(request)
    _upload_path(cur, upload).unlink(missing_ok=True)
    return {"ok": True}


# --- seed packs (the RPG brief's folder layout, zipped) --------------------------------
@router.post("/seedpack/import/{upload}/finish")
async def seedpack_import_finish(upload: str, request: Request):
    """A seed pack into the caller's project. What it made before (by seed id) is kept, never replaced."""
    cur = await _ctx(request)
    _require_csrf(request)
    report = await _ne(cur, "import_seed_pack", await _uploaded(cur, upload))
    return {"ok": True, "report": report}


@router.get("/help.html")
async def help_page(request: Request):
    """The in-app guide (whimsy_web/assets/help.html)."""
    from pathlib import Path

    await _ctx(request)
    raw = (Path(__file__).resolve().parent / "assets" / "help.html").read_text(encoding="utf-8")
    return Response(content=raw, media_type="text/html; charset=utf-8",
                    headers={"Cache-Control": "no-cache"})
