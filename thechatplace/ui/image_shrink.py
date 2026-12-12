"""A smaller copy of an image, for a Muse Code message that would be too
large with the images as they are (#701): re-saved as a JPEG in memory, at
its own size or scaled down. The original file is never touched, and nothing
is written to disk."""
from __future__ import annotations

import io
import os

import wx

#: A JPEG's quality: text in a screenshot stays readable.
QUALITY = 85


def shrink_image(path: str, scale: float):
    """JPEG bytes of the image at ``path``, scaled by ``scale`` (1.0: its
    own size), or None if it can't be read."""
    if not os.path.isfile(path):
        return None
    with wx.LogNull():  # a file wx can't read says nothing on screen
        image = wx.Image(path)
        if not image.IsOk():
            return None
        if scale < 1.0:
            width = max(1, int(image.GetWidth() * scale))
            height = max(1, int(image.GetHeight() * scale))
            image = image.Scale(width, height, wx.IMAGE_QUALITY_HIGH)
        if image.HasAlpha():
            # A JPEG has no transparency: what's transparent (a Mac window
            # screenshot's shadow) goes on white, not the black under it.
            red, green, blue = image.FindFirstUnusedColour()[-3:]
            if image.ConvertAlphaToMask(red, green, blue, 128):
                image.Replace(red, green, blue, 255, 255, 255)
                image.SetMask(False)
            else:
                image.ClearAlpha()
        image.SetOption(wx.IMAGE_OPTION_QUALITY, QUALITY)
        out = io.BytesIO()
        if not image.SaveFile(out, wx.BITMAP_TYPE_JPEG):
            return None
    return out.getvalue()
