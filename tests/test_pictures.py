"""A portrait's small and full forms (whimsy_web/pictures.py).

    .venv/bin/python -m pytest -q tests/test_pictures.py
"""
from __future__ import annotations

import io

import pytest
from PIL import Image, PngImagePlugin

from whimsy_web.pictures import SMALL, small, without_notes


def _png(size=(832, 1216), mode="RGB", colour=(120, 60, 30), **kw) -> bytes:
    out = io.BytesIO()
    Image.new(mode, size, colour).save(out, "PNG", **kw)
    return out.getvalue()


@pytest.mark.parametrize("size", [(832, 1216), (3000, 400), (100, 4000)])
def test_the_small_one_fits_and_keeps_its_shape(size):
    body, kind = small(_png(size))
    im = Image.open(io.BytesIO(body))
    assert kind == "image/webp" and im.format == "WEBP"
    assert im.width <= SMALL[0] and im.height <= SMALL[1]
    assert abs(im.width / im.height - size[0] / size[1]) / (size[0] / size[1]) < 0.05


def test_a_little_picture_is_not_enlarged():
    assert Image.open(io.BytesIO(small(_png((64, 80)))[0])).size == (64, 80)


def test_see_through_stays_see_through():
    clear = small(_png(mode="RGBA", colour=(0, 0, 0, 0)))[0]
    assert Image.open(io.BytesIO(clear)).convert("RGBA").getpixel((5, 5))[3] == 0


def test_what_cannot_be_read_is_sent_as_it_is():
    assert small(b"not a picture") == (b"not a picture", "image/png")
    broken = _png()[:200]
    assert small(broken)[0] is broken


def test_a_download_has_the_same_pixels_and_no_hidden_character():
    notes = PngImagePlugin.PngInfo()
    notes.add_text("chara", "the whole character")
    notes.add_itxt("prompt", "what drew it")
    stored = _png(pnginfo=notes)
    assert b"the whole character" in stored
    out = without_notes(stored)
    assert b"the whole character" not in out and b"what drew it" not in out
    a, b = Image.open(io.BytesIO(stored)), Image.open(io.BytesIO(out))
    assert not b.text and a.size == b.size and a.tobytes() == b.tobytes()
    assert without_notes(out) == out


def test_anything_but_a_whole_png_is_left_alone():
    for raw in (b"", b"GIF89a", _png()[:-20]):
        assert without_notes(raw) == raw
