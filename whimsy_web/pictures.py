"""A portrait's two forms: the small one every screen shows, and the full one a player downloads."""
from __future__ import annotations

import io
import struct

# Twice the widest a portrait is shown sharp (a cast card, about 250 px). Average 45 KB, from 1.1 MB (25 cards).
SMALL = (512, 768)
_PNG = b"\x89PNG\r\n\x1a\n"
_NOTES = (b"tEXt", b"zTXt", b"iTXt", b"eXIf")


def small(raw: bytes) -> tuple[bytes, str]:
    """(bytes, media type): a WebP within SMALL, never enlarged; the picture as stored if it can't be read."""
    from PIL import Image, ImageOps

    try:
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw)))
        im = im.convert("RGBA" if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info else "RGB")
        im.thumbnail(SMALL, Image.LANCZOS)
        out = io.BytesIO()
        im.save(out, "WEBP", quality=82)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return raw, "image/png"
    return out.getvalue(), "image/webp"


def without_notes(raw: bytes) -> bytes:
    """A PNG with the same pixels but none of the text kept inside it: an imported card's picture still holds
    the whole character, secrets included, and a drawn one its prompt. Anything but a whole PNG is unchanged."""
    if not raw.startswith(_PNG):
        return raw
    out, at = [_PNG], len(_PNG)
    while at + 12 <= len(raw):
        size, kind = struct.unpack(">I4s", raw[at:at + 8])
        end = at + 12 + size
        if end > len(raw):
            return raw
        if kind not in _NOTES:
            out.append(raw[at:end])
        if kind == b"IEND":
            return b"".join(out)
        at = end
    return raw
