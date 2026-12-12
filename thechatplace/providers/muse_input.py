"""A message with attachments for a Muse Code chat started here.

Shaped as installed Muse Code 1.4.20 takes them (checked natively): an image
goes as an ``image`` input part (``base64Data``, ``mediaType``), which the
model sees; any other file goes as ``@"path"`` in the text, which Muse reads
with its file tool, inside the chat's folder or outside it. Bad base64 is
refused by Muse (-32602) before any turn starts.

One message takes at most MUSE_INPUT_LIMIT, its images counted as sent
(base64) and its text as the request carries it: seven full-screen
screenshots are over it. Images too large together are made smaller to fit,
the largest first and only as many as need it, by ``shrink`` (the window's,
as it takes a toolkit to re-save an image). One that can't be made smaller
(a GIF, whose copy would be its first frame only, or one the toolkit can't
read) goes as ``@"path"`` for Muse to read instead, as a file too large to
send ever did. Without ``shrink``, or when even that doesn't fit, the
message is refused in plain words before anything is sent (#701).

The text stays a string (as CodexInput's does), so the window's send path,
announcements and failed-send recovery keep working.
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path

from ..attachments import encoded_length, media_type, sniffed_type

#: As many attachments as one message takes, as for Codex.
MAX_ATTACHMENTS = 20
#: The most Muse Code takes in one message: measured on installed 1.4.28
#: (2026-12-12), a message over 10 MiB of images as sent (base64) was refused
#: with inputTooLarge (limitBytes 10485760), from one image or several; two
#: images of 9.6 MiB in all were taken.
MUSE_INPUT_LIMIT = 10 * 1024 * 1024
#: Kept for the request around the message.
MESSAGE_ROOM = 64 * 1024
#: The sizes tried when images must be made smaller: re-saved as they are
#: (a JPEG copy of a screenshot is a fraction of its PNG), then scaled down.
SHRINK_SCALES = (1.0, 0.75, 0.5, 0.35)
#: What can be re-saved smaller as a still image without losing anything you
#: meant to show (a GIF may move).
SHRINKABLE = ("image/png", "image/jpeg", "image/webp")


class MuseInput(str):
    """The message text, carrying its image parts, what you typed and
    attached (so a refused send gives them back as they were), and how many
    images were sent smaller."""

    def __new__(cls, text, images=(), *, typed=None, attached=(), shrunk=0):
        value = super().__new__(cls, text)
        value._images = tuple(dict(image) for image in images)
        value.typed = text if typed is None else typed
        value.attached = tuple(attached)
        value.shrunk = shrunk
        return value

    @property
    def images(self) -> tuple:
        return tuple(dict(image) for image in self._images)


def _client_ref(name: str):
    # Muse takes 1 to 256 bytes of UTF-8 for an image's own name.
    return {"name": name} if 0 < len(name.encode("utf-8")) <= 256 else None


def _megabytes(size: int) -> str:
    return f"{size / (1024 * 1024):.1f} MB"


def _text_size(text: str) -> int:
    """``text`` as the request carries it: JSON, its non-ASCII escaped."""
    return len(json.dumps(text))


def _budget(text: str) -> int:
    return MUSE_INPUT_LIMIT - MESSAGE_ROOM - _text_size(text)


def _image_kind(path: str):
    return sniffed_type(path) if media_type(path) else None


def encoded_size(paths) -> int:
    """The images among ``paths`` as they'd be sent (base64), together: what
    Muse Code's limit counts. Files that aren't images, or are gone, count
    nothing."""
    total = 0
    for supplied in paths:
        try:
            if _image_kind(str(supplied)):
                total += encoded_length(os.path.getsize(supplied))
        except OSError:
            continue
    return total


def too_large_note(paths, text: str = "") -> str:
    """Said when images attached to a Muse Code message, with ``text``, are
    over its limit, so you know before you send; "" when they fit."""
    total = encoded_size(paths)
    if total <= _budget(text):
        return ""
    return (f" Together the images are {_megabytes(total)}, more than the "
            f"{_megabytes(MUSE_INPUT_LIMIT)} Muse Code takes in one message, so the largest "
            "will be sent smaller if they can be.")


def build_input(text: str, paths=(), *, shrink=None) -> MuseInput:
    """``text`` with ``paths`` attached. Raises OSError for a file that's
    gone, ValueError for too many, a path that isn't a file, or images too
    large for one message. ``shrink(path, scale)`` gives a smaller JPEG copy
    of an image (bytes, or None if it can't)."""
    if not isinstance(text, str) or len(paths) > MAX_ATTACHMENTS:
        raise ValueError(f"Choose at most {MAX_ATTACHMENTS} attachments.")
    budget = _budget(text)
    images, others = [], []  # (path, part); paths for Muse to read
    for supplied in paths:
        path = Path(supplied).resolve(strict=True)
        if not path.is_file():
            raise ValueError("An attachment is not a file.")
        kind = _image_kind(str(path))
        size = encoded_length(os.path.getsize(path))
        if kind and (size <= budget or (shrink is not None and kind in SHRINKABLE)):
            image = {"type": "image", "mediaType": kind,
                     "base64Data": base64.b64encode(path.read_bytes()).decode("ascii")}
            ref = _client_ref(path.name)
            if ref:
                image["clientRef"] = ref
            images.append((path, image))
        else:
            # Not an image, or one too large even alone that can't be made
            # smaller: Muse reads it with its file tool.
            others.append(path)
    shrunk, read_instead = _fit(images, budget, shrink)
    kept = [(path, image) for path, image in images if path not in read_instead]
    lines = [text.strip()] if text.strip() else []
    lines += ["Attached image: " + path.name for path, _image in kept]
    mentions = [f'@"{path}"' for path in others + read_instead]
    if mentions:
        lines.append("Attached: " + " ".join(mentions))
    return MuseInput("\n\n".join(lines), [image for _path, image in kept],
                     typed=text, attached=paths, shrunk=shrunk)


def _fit(images, budget, shrink):
    """Make ``images`` fit ``budget`` together, the largest first and only as
    many as need it: (how many were made smaller, the paths of those that
    go for Muse to read instead). Raises ValueError if they can't fit."""
    total = sum(len(image["base64Data"]) for _path, image in images)
    if total <= budget:
        return 0, []
    if shrink is None:
        raise ValueError(f"These images are {_megabytes(total)} together, more than the "
                         f"{_megabytes(MUSE_INPUT_LIMIT)} Muse Code takes in one message. "
                         "Send some of them in another message.")
    size = lambda index: len(images[index][1]["base64Data"])  # noqa: E731
    smaller, stuck = set(), set()
    for index, (_path, image) in enumerate(images):
        if image["mediaType"] not in SHRINKABLE:
            stuck.add(index)
    for scale in SHRINK_SCALES:
        for index in sorted(range(len(images)), key=lambda i: -size(i)):
            if total <= budget:
                return len(smaller), []
            if index in stuck:
                continue
            path, image = images[index]
            copy = shrink(str(path), scale)
            if not copy:
                stuck.add(index)  # the toolkit can't read it (now)
                continue
            data = base64.b64encode(copy).decode("ascii")
            if len(data) >= len(image["base64Data"]):
                continue
            total -= len(image["base64Data"]) - len(data)
            image.update(mediaType="image/jpeg", base64Data=data)
            # Named as the JPEG it now is; the text names it as you attached it.
            image["clientRef"] = _client_ref(Path(path).stem + ".jpg") or image.get("clientRef")
            if image["clientRef"] is None:
                image.pop("clientRef")
            smaller.add(index)
    # Still too large: what couldn't be made smaller enough, largest first,
    # goes for Muse to read instead: a GIF, one the toolkit can't read, or
    # one whose copies were never small enough (a well-compressed JPEG).
    read_instead, read = [], set()
    for index in sorted(range(len(images)), key=lambda i: (i not in stuck, -size(i))):
        if total <= budget:
            break
        total -= size(index)
        read_instead.append(images[index][0])
        read.add(index)
    if total <= budget:
        return len(smaller - read), read_instead
    raise ValueError(f"These images are too large for one Muse Code message, even made smaller "
                     f"({_megabytes(total)}; it takes {_megabytes(MUSE_INPUT_LIMIT)}). "
                     "Send some of them in another message.")
