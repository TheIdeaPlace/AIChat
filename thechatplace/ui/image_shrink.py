"""A smaller copy of an image, for a Muse Code message that would be too
large with the images as they are (#701): re-saved as a JPEG in memory, at
its own size or scaled down. The original file is never touched, and nothing
is written to disk. Safe on a worker thread: wx.Image isn't a window."""
from __future__ import annotations

import io
import os

import wx

#: A JPEG's quality: text in a screenshot stays readable.
QUALITY = 85
#: How many decoded pixels a Shrinker keeps at once: seven 4K screenshots.
MAX_PIXELS = 64_000_000
#: The image kinds a smaller copy may be made of (a GIF may move).
_STILL = ("image/png", "image/jpeg", "image/webp")


def can_shrink(kind: str) -> bool:
    """Whether this wx can read ``kind`` to re-save it smaller: no WebP
    handler is built into wxPython 4.3 on Windows (#701)."""
    return kind in _STILL and bool(wx.Image.FindHandlerMime(kind))


def _flatten(image):
    """``image`` on white: a JPEG has no transparency, so what's transparent
    (a Mac window screenshot's soft shadow, or a PNG's mask colour) is
    blended onto white, not left black or that colour."""
    if image.HasMask():
        image = image.Copy()
        image.InitAlpha()  # the mask becomes transparency
    if not image.HasAlpha():
        return image
    white = wx.Image(image.GetWidth(), image.GetHeight())
    white.SetRGB(wx.Rect(0, 0, image.GetWidth(), image.GetHeight()), 255, 255, 255)
    white.Paste(image, 0, 0, wx.IMAGE_ALPHA_BLEND_COMPOSE)
    if white.HasAlpha():
        white.ClearAlpha()  # opaque now: blended onto white
    return white


def _load(path: str):
    """The image at ``path``, flattened onto white, or None if it can't be
    read."""
    if not os.path.isfile(path):
        return None
    with wx.LogNull():  # a file wx can't read says nothing on screen
        image = wx.Image(path)
    if not image.IsOk():
        return None
    return _flatten(image)


class Shrinker:
    """Smaller copies for one message. It keeps decoded images up to
    ``max_pixels`` (the least recently used go first), so within that each
    image is decoded once however many sizes are tried, and twenty 4K
    screenshots never sit in memory together (#701)."""

    can_shrink = staticmethod(can_shrink)

    def __init__(self, max_pixels: int = MAX_PIXELS):
        from collections import OrderedDict
        self._images = OrderedDict()  # path -> its decoded image (or None)
        self._max_pixels = max_pixels

    def forget(self, path: str) -> None:
        self._images.pop(path, None)

    def _pixels(self) -> int:
        return sum(i.GetWidth() * i.GetHeight() for i in self._images.values() if i is not None)

    def __call__(self, path: str, scale: float):
        """JPEG bytes of the image at ``path``, scaled by ``scale`` (1.0: its
        own size), or None if it can't be read."""
        if path in self._images:
            self._images.move_to_end(path)
        else:
            self._images[path] = _load(path)
            while len(self._images) > 1 and self._pixels() > self._max_pixels:
                self._images.popitem(last=False)
        image = self._images[path]
        if image is None:
            return None
        if scale < 1.0:
            width = max(1, int(image.GetWidth() * scale))
            height = max(1, int(image.GetHeight() * scale))
            image = image.Scale(width, height, wx.IMAGE_QUALITY_HIGH)
        image.SetOption(wx.IMAGE_OPTION_QUALITY, QUALITY)  # saving changes nothing else
        out = io.BytesIO()
        with wx.LogNull():
            if not image.SaveFile(out, wx.BITMAP_TYPE_JPEG):
                return None
        return out.getvalue()


def shrink_image(path: str, scale: float):
    """One smaller copy, for a single image (see Shrinker)."""
    return Shrinker()(path, scale)
