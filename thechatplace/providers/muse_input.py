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

# Sizes worded as the rest of the app words them (Properties, Attach, #701).
from ..properties import describe_size
from ..attachments import MAX_ATTACHMENTS, encoded_length, media_type, sniffed_type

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
#: meant to show (a GIF may move), if the window can read it: its shrinker's
#: ``can_shrink(kind)`` says (this wx reads no WebP, #701).
SHRINKABLE = ("image/png", "image/jpeg", "image/webp")


def _can(kind, can_shrink) -> bool:
    return kind in SHRINKABLE and (can_shrink is None or bool(can_shrink(kind)))


class MuseInputRefused(ValueError):
    """A message the builder won't make (too many files, too large, gone,
    stopped), in the app's own words to be said. Any other ValueError is
    Python's or wx's, logged and said generally (#701)."""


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


def _text_size(text: str) -> int:
    """``text`` as the request carries it: JSON, its non-ASCII escaped."""
    return len(json.dumps(text))


def _budget(text: str) -> int:
    return MUSE_INPUT_LIMIT - MESSAGE_ROOM - _text_size(text)


def _image_kind(path: str):
    return sniffed_type(path) if media_type(path) else None


def _inline(kind, size, budget, shrinking, can_shrink=None) -> bool:
    """Whether an image goes in the message itself (else for Muse to read):
    one that fits alone, or one that can be made smaller."""
    return bool(kind) and (size <= budget or (shrinking and _can(kind, can_shrink)))


def _over(paths, text, can_shrink=None, known=None):
    """(the images that would go in the message, together, the budget, and
    whether any of them can be made smaller). ``known``: each path's kind
    and size, kept by the caller so a file is opened once (#701); used only
    while its time and size are as they were, as a screenshot can be saved
    over."""
    budget, total, shrinkable = _budget(text), 0, False
    known = {} if known is None else known
    for supplied in paths:
        try:
            stat = os.stat(supplied)
            seen = known.get(supplied)
            if seen is not None and seen[:2] == (stat.st_mtime_ns, stat.st_size):
                kind, size = seen[2:]
            else:
                kind, size = _image_kind(str(supplied)), encoded_length(stat.st_size)
                known[supplied] = (stat.st_mtime_ns, stat.st_size, kind, size)
        except OSError:
            continue
        if _inline(kind, size, budget, True, can_shrink):
            total += size
            shrinkable = shrinkable or _can(kind, can_shrink)
    return total, budget, shrinkable


def will_shrink(paths, text: str = "", can_shrink=None, known=None) -> bool:
    """Whether sending ``paths`` with ``text`` makes images smaller: over the
    limit, with one that can be (#701). ``known``: as for _over."""
    total, budget, shrinkable = _over(paths, text, can_shrink, known)
    return total > budget and shrinkable


def too_large_note(paths, text: str = "", can_shrink=None, known=None) -> str:
    """Said when the images that would go in a Muse Code message (not those
    too large that go for Muse to read), with ``text``, are over its limit,
    so you know before you send; "" when they fit."""
    total, budget, shrinkable = _over(paths, text, can_shrink, known)
    if total <= budget:
        return ""
    then = ("so the largest will be sent smaller if they can be." if shrinkable else
            "so some will go for Muse Code to open itself instead.")
    return (f" Together the images are {describe_size(total)}, more than the "
            f"{describe_size(MUSE_INPUT_LIMIT)} Muse Code takes in one message, {then}")


def build_input(text: str, paths=(), *, shrink=None) -> MuseInput:
    """``text`` with ``paths`` attached. Raises OSError for a file that's
    gone, ValueError for too many, a path that isn't a file, text too long
    on its own, or images too large for one message. ``shrink(path, scale)``
    gives a smaller JPEG copy of an image (bytes, or None if it can't); its
    ``forget(path)``, if it has one, is called once the images are decided,
    before they're read and encoded; its ``stopped()``, if it has one, is asked between files, and once it's
    True (Stop, or the app closing) no more are read (ValueError, #701)."""
    stopped = getattr(shrink, "stopped", None)

    def go_on():
        if callable(stopped) and stopped():
            raise MuseInputRefused("Not sent: it was stopped while its images were readied.")
    if not isinstance(text, str) or len(paths) > MAX_ATTACHMENTS:
        raise MuseInputRefused(f"Choose at most {MAX_ATTACHMENTS} attachments.")
    budget = _budget(text)
    can_shrink = getattr(shrink, "can_shrink", None)
    if budget < 0:
        raise MuseInputRefused(f"This message's text is {describe_size(_text_size(text))}, more than the "
                         f"{describe_size(MUSE_INPUT_LIMIT)} Muse Code takes in one message. "
                         "Shorten it, or attach it as a file.")
    images, others = [], []  # each image's plan; paths for Muse to read
    for supplied in paths:
        go_on()
        path = Path(supplied).resolve(strict=True)
        if not path.is_file():
            raise MuseInputRefused("An attachment is not a file.")
        kind = _image_kind(str(path))
        size = encoded_length(os.path.getsize(path))
        if _inline(kind, size, budget, shrink is not None, can_shrink):
            # Read only if it's sent as it is: one made smaller, or read
            # instead, never is (#701).
            images.append({"path": path, "kind": kind, "size": size, "data": None,
                           "ref": _client_ref(path.name)})
        else:
            # Not an image, or one too large even alone that can't be made
            # smaller: Muse reads it with its file tool.
            others.append(path)
    try:
        shrunk, read_instead = _fit(images, budget, shrink, can_shrink)
    finally:
        forget = getattr(shrink, "forget", None)
        if callable(forget):
            for image in images:
                forget(str(image["path"]))
    # Stopped while they were being made smaller, every one may be marked
    # for Muse Code to read: refused, not built as if nothing happened.
    go_on()
    parts = []
    for image in images:
        if image["path"] in read_instead:
            continue
        go_on()
        data = image["data"] or base64.b64encode(image["path"].read_bytes()).decode("ascii")
        part = {"type": "image", "mediaType": image["kind"], "base64Data": data}
        if image["ref"]:
            part["clientRef"] = image["ref"]
        parts.append(part)
    lines = [text.strip()] if text.strip() else []
    lines += ["Attached image: " + image["path"].name for image in images
              if image["path"] not in read_instead]
    mentions = [f'@"{path}"' for path in others + read_instead]
    if mentions:
        lines.append("Attached: " + " ".join(mentions))
    return MuseInput("\n\n".join(lines), parts, typed=text, attached=paths, shrunk=shrunk)


def _fit(images, budget, shrink, can_shrink=None):
    """Plan ``images`` to fit ``budget`` together, the largest first and only
    as many as need it: (how many were made smaller, the paths of those that
    go for Muse to read instead). Raises ValueError if they can't fit."""
    total = sum(image["size"] for image in images)
    if total <= budget:
        return 0, []
    if shrink is None:
        raise MuseInputRefused(f"These images are {describe_size(total)} together, more than the "
                         f"{describe_size(MUSE_INPUT_LIMIT)} Muse Code takes in one message. "
                         "Send some of them in another message.")
    smaller, stuck = set(), {i for i, image in enumerate(images) if not _can(image["kind"], can_shrink)}

    def tried(index, scale) -> None:
        nonlocal total
        image = images[index]
        copy = shrink(str(image["path"]), scale)
        if not copy:
            stuck.add(index)  # the toolkit can't read it (now)
            return
        data = base64.b64encode(copy).decode("ascii")
        if len(data) >= image["size"]:
            return
        total -= image["size"] - len(data)
        # Named as the JPEG it now is (none if that won't fit); the text
        # names it as you attached it.
        image.update(kind="image/jpeg", size=len(data), data=data,
                     ref=_client_ref(image["path"].stem + ".jpg"))
        smaller.add(index)
    # First every image at its own size (a JPEG copy is often enough), the
    # largest first; then the largest taken down size by size before the
    # next, so each is decoded at most twice, not once per size (#701).
    for index in sorted(range(len(images)), key=lambda i: -images[i]["size"]):
        if total <= budget:
            return len(smaller), []
        if index not in stuck:
            tried(index, SHRINK_SCALES[0])
    for index in sorted(range(len(images)), key=lambda i: -images[i]["size"]):
        for scale in SHRINK_SCALES[1:]:
            if total <= budget:
                return len(smaller), []
            if index in stuck:
                break
            tried(index, scale)
    # Still too large: the largest go for Muse to read instead, as few as
    # need it (a small GIF that fits stays). The budget is at least nothing
    # (build_input), so with every one read instead it always fits.
    read_instead, read = [], set()
    for index in sorted(range(len(images)), key=lambda i: -images[i]["size"]):
        if total <= budget:
            break
        total -= images[index]["size"]
        read_instead.append(images[index]["path"])
        read.add(index)
    return len(smaller - read), read_instead
