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


def _load(path: str):
    """The image at ``path``, flattened onto white (a JPEG has no
    transparency: a Mac window screenshot's soft shadow is blended, not left
    black), or None if it can't be read."""
    if not os.path.isfile(path):
        return None
    with wx.LogNull():  # a file wx can't read says nothing on screen
        image = wx.Image(path)
    if not image.IsOk():
        return None
    if image.HasAlpha():
        white = wx.Image(image.GetWidth(), image.GetHeight())
        white.SetRGB(wx.Rect(0, 0, image.GetWidth(), image.GetHeight()), 255, 255, 255)
        white.Paste(image, 0, 0, wx.IMAGE_ALPHA_BLEND_COMPOSE)
        image = white
    return image


class Shrinker:
    """Smaller copies for one message: each image is read once, however many
    sizes are tried, and scaled from what was read."""

    def __init__(self):
        self._images = {}

    def __call__(self, path: str, scale: float):
        """JPEG bytes of the image at ``path``, scaled by ``scale`` (1.0: its
        own size), or None if it can't be read."""
        if path not in self._images:
            self._images[path] = _load(path)
        image = self._images[path]
        if image is None:
            return None
        if scale < 1.0:
            width = max(1, int(image.GetWidth() * scale))
            height = max(1, int(image.GetHeight() * scale))
            image = image.Scale(width, height, wx.IMAGE_QUALITY_HIGH)
        else:
            image = image.Copy()
        image.SetOption(wx.IMAGE_OPTION_QUALITY, QUALITY)
        out = io.BytesIO()
        with wx.LogNull():
            if not image.SaveFile(out, wx.BITMAP_TYPE_JPEG):
                return None
        return out.getvalue()


def shrink_image(path: str, scale: float):
    """One smaller copy, for a single image (see Shrinker)."""
    return Shrinker()(path, scale)
