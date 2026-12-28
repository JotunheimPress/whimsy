"""Lets the browser keep the pictures `/pmedia` serves.

pytincture marks every signed-in response `no-store` after the route has answered, whatever the route
asked for, so every screen downloaded every portrait again (about 1 MB each). A route that may be kept
says so with `keep(request, etag)`; this middleware, outside pytincture's, puts that answer's headers back.

`no-cache` means keep it but ask before each use: the server checks who is asking every time, so a picture
one player's browser kept is never shown to the next player who signs in there. `Vary: Cookie` goes with it:
the session cookie is signed anew on every answer, so it would match nothing, and the asking covers it.
"""
from __future__ import annotations

from starlette.datastructures import MutableHeaders

KEEP = "private, no-cache"
_SLOT = "whimsy.image_cache"


def keep(request, etag: str) -> dict:
    """The headers for a picture the browser may keep, and the note that puts them back."""
    slot = getattr(request, "scope", {}).get(_SLOT)
    if slot is not None:                         # absent in a test of the routes alone
        slot["etag"] = etag
    return {"ETag": etag, "Cache-Control": KEEP}


class ImageCache:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope.get("path", "").startswith("/pmedia/"):
            await self.app(scope, receive, send)
            return
        slot: dict = {}                          # one dict, shared by any copy of the scope made inside

        async def out(message):
            if message["type"] == "http.response.start" and slot and message["status"] in (200, 304):
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = KEEP
                headers["ETag"] = slot["etag"]
                del headers["Pragma"]
                del headers["Vary"]
            await send(message)

        await self.app(dict(scope, **{_SLOT: slot}), receive, out)
