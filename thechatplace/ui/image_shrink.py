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
    """Smaller copies for one message. It keeps one decoded image at a time:
    tried at several sizes in a row, an image is read once; twenty 4K
    screenshots never sit in memory together (#701)."""

    def __init__(self):
        self._images = {}  # at most one: path -> its decoded image

    def forget(self, path: str) -> None:
        self._images.pop(path, None)

    def __call__(self, path: str, scale: float):
        """JPEG bytes of the image at ``path``, scaled by ``scale`` (1.0: its
        own size), or None if it can't be read."""
        if path not in self._images:
            self._images.clear()
            self._images[path] = _load(path)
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
