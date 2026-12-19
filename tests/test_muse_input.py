"""Attachments for a Muse chat started here, shaped as installed Muse Code
1.4.20 takes them: an image as an `image` part (base64Data, mediaType), and
any other file as `@"path"` in the text, which Muse reads with its file tool
(natively, inside and outside the chat's folder). Synthetic files only."""
import base64
import os
import struct
import zlib

import pytest

from test_muse_execution import NATIVE_ID, Execution, owned, record  # noqa: F401 - fixture

from thechatplace.providers.muse_connection import MuseHistoryError
from thechatplace.providers.muse_input import MuseInput, build_input


def png(path, size=4):
    raw = b"".join(b"\x00" + b"\xdc\x14\x14" * size for _ in range(size))
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    return path


def test_an_image_is_sent_as_an_image_part_and_named_in_the_text(tmp_path):
    picture = png(tmp_path / "synthetic.png")
    message = build_input("What is this?", [str(picture)])
    assert isinstance(message, MuseInput) and isinstance(message, str)
    assert str(message) == "What is this?\n\nAttached image: synthetic.png"
    (image,) = message.images
    assert image == {"type": "image", "mediaType": "image/png", "clientRef": {"name": "synthetic.png"},
                     "base64Data": base64.b64encode(picture.read_bytes()).decode("ascii")}


def test_another_file_is_mentioned_for_muse_to_read(tmp_path):
    note = tmp_path / "note.txt"
    note.write_text("synthetic", encoding="utf-8")
    message = build_input("Read this.", [str(note)])
    assert message.images == ()
    assert str(message) == f'Read this.\n\nAttached: @"{note.resolve()}"'


def test_an_image_only_message_still_has_text(tmp_path):
    message = build_input("", [str(png(tmp_path / "only.png"))])
    assert str(message) == "Attached image: only.png"


def test_a_file_named_like_an_image_but_not_one_is_mentioned(tmp_path):
    fake = tmp_path / "fake.png"
    fake.write_text("not an image", encoding="utf-8")
    message = build_input("x", [str(fake)])
    assert message.images == () and "@" in str(message)


def test_an_image_too_big_to_send_inline_is_mentioned(tmp_path, monkeypatch):
    """Too big for a Muse Code message even alone, with nothing to make it
    smaller: Muse reads it with its file tool instead."""
    from thechatplace.providers import muse_input
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + 10)
    message = build_input("x", [str(png(tmp_path / "big.png"))])
    assert message.images == () and "big.png" in str(message)


def test_a_missing_file_or_too_many_are_refused(tmp_path):
    with pytest.raises(OSError):
        build_input("x", [str(tmp_path / "gone.txt")])
    note = tmp_path / "n.txt"
    note.write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="at most 20"):
        build_input("x", [str(note)] * 21)


def test_send_carries_the_images_after_the_text(owned, tmp_path):
    own = record(owned)
    owned.send(own, build_input("What is this?", [str(png(tmp_path / "s.png"))]))
    parts = [p for m, p in owned.execution.messages if m == "turn/start"][-1]["input"]
    assert parts[0] == {"type": "text", "text": "What is this?\n\nAttached image: s.png"}
    assert parts[1]["type"] == "image" and parts[1]["mediaType"] == "image/png"


def test_a_skill_message_keeps_its_attachments(owned, tmp_path):
    own = record(owned)
    owned.send(own, build_input("/synthetic-plan Plan it.", [str(png(tmp_path / "s.png"))]))
    parts = [p for m, p in owned.execution.messages if m == "turn/start"][-1]["input"]
    assert parts[0] == {"type": "skill", "selector": "synthetic-plan", "source": "bundled",
                        "arguments": "Plan it.\n\nAttached image: s.png"}
    assert parts[1]["type"] == "image"




def test_attachments_are_a_capability_of_chats_started_here_only(owned):
    from thechatplace.providers.muse import MuseProvider, session_from_muse
    provider = MuseProvider(connection=object(), execution=owned.execution)
    assert provider.capabilities(record(owned).to_info()).attachments is True
    assert provider.capabilities(session_from_muse({"sessionId": "external-1", "name": "x"})).attachments is False


# -- several screenshots at once (#701): Muse Code takes about 10 MiB in one message ------

def test_several_images_go_together_as_image_parts(tmp_path):
    paths = [str(png(tmp_path / f"shot {n}.png")) for n in range(3)]
    message = build_input("What do these show?", paths)
    assert len(message.images) == 3
    assert str(message).count("Attached image: shot") == 3


def test_the_limit_is_muse_codes_own():
    """Measured on installed 1.4.28 (2026-12-12): Muse Code refuses a
    message over 10 MiB, its images as sent (base64), with inputTooLarge
    (limitBytes 10485760); two images of 9.6 MiB in all were taken."""
    from thechatplace.providers import muse, muse_input
    assert muse_input.MUSE_INPUT_LIMIT == 10 * 1024 * 1024
    # One size check, the connection's: send's second one was redundant.
    assert not hasattr(muse, "MAX_INPUT_BYTES")


def test_a_message_keeps_what_you_typed_and_attached(tmp_path):
    paths = [str(png(tmp_path / "a.png")), str(png(tmp_path / "b.png"))]
    message = build_input("What is this?", paths)
    assert message.typed == "What is this?"
    assert message.attached == tuple(paths)
    assert message.shrunk == 0


def _jpeg(size):
    return b"\xff\xd8\xff" + b"j" * size


def noisy_png(path, size):
    """A file Muse takes as a PNG (its signature), ``size`` bytes that don't
    compress: as large as a screenshot is, for its size."""
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + os.urandom(size))
    return path


def test_images_too_large_together_are_made_smaller_largest_first(tmp_path, monkeypatch):
    from thechatplace.providers import muse_input
    big = noisy_png(tmp_path / "big.png", 6000)
    small = png(tmp_path / "small.png", size=4)
    encoded = lambda path: len(base64.b64encode(path.read_bytes()))
    # Room for the small one and a shrunk big one, not both as they are.
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT",
                        encoded(small) + 400 + muse_input.MESSAGE_ROOM + 100)
    asked = []

    def shrink(path, scale):
        asked.append((os.path.basename(path), scale))
        return _jpeg(200)
    message = build_input("Look.", [str(big), str(small)], shrink=shrink)
    kinds = {image["clientRef"]["name"]: image["mediaType"] for image in message.images}
    assert kinds == {"big.jpg": "image/jpeg", "small.png": "image/png"}  # named as it now is
    assert message.shrunk == 1 and asked == [("big.png", 1.0)]
    assert str(message).count("Attached image:") == 2  # still named as you attached them


def test_images_that_cant_be_made_small_enough_go_for_muse_to_read(tmp_path, monkeypatch):
    """Rather than refuse the message (#701), as many as need it, largest
    first, go as @"path"."""
    from thechatplace.providers import muse_input
    paths = [str(png(tmp_path / f"s{n}.png", size=40)) for n in range(3)]
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + 10)
    message = build_input("x", paths, shrink=lambda path, scale: _jpeg(5000))
    assert message.images == () and str(message).count('@"') == 3


def test_without_a_way_to_shrink_them_images_too_large_together_are_refused(tmp_path, monkeypatch):
    from thechatplace.providers import muse_input
    paths = [str(png(tmp_path / f"s{n}.png", size=40)) for n in range(3)]
    one = len(base64.b64encode(open(paths[0], "rb").read()))
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + 2 * one)
    with pytest.raises(ValueError, match="another message"):
        build_input("x", paths)


# -- the attachment review (#701): tests written before the fixes ---------------------------

def test_an_image_that_cant_be_made_smaller_goes_for_muse_to_read(tmp_path, monkeypatch):
    """One the window can't re-save (damaged, or a kind wx can't read)
    doesn't block the message: it goes as @"path", as before (#701)."""
    from thechatplace.providers import muse_input
    big = noisy_png(tmp_path / "big.png", 6000)
    small = png(tmp_path / "small.png", size=4)
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + 1000)
    message = build_input("Look.", [str(big), str(small)], shrink=lambda path, scale: None)
    assert [i["clientRef"]["name"] for i in message.images] == ["small.png"]
    assert f'@"{big.resolve()}"' in str(message) and "Attached image: big.png" not in str(message)


def test_the_room_for_the_text_counts_it_as_the_request_carries_it(tmp_path, monkeypatch):
    """Text outside plain English goes as \\uXXXX escapes, 6 bytes a
    character: counted so, a message filled with images stays under Muse
    Code's limit (#701)."""
    from thechatplace.providers import muse_input
    image = noisy_png(tmp_path / "shot.png", 3000)
    encoded = len(base64.b64encode(image.read_bytes()))
    text = "漢" * 1000  # 3,000 bytes of UTF-8, 6,000 escaped
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + encoded + 4000)
    asked = []
    message = build_input(text, [str(image)], shrink=lambda path, scale: asked.append(scale) or _jpeg(10))
    assert asked and message.shrunk == 1


def test_a_gif_is_never_made_smaller(tmp_path, monkeypatch):
    """A JPEG copy of an animated GIF would be its first frame only: too
    large, it goes for Muse to read instead (#701)."""
    from thechatplace.providers import muse_input
    gif = tmp_path / "moving.gif"
    gif.write_bytes(b"GIF89a" + os.urandom(6000))
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + 1000)
    asked = []
    message = build_input("x", [str(gif)], shrink=lambda path, scale: asked.append(path) or _jpeg(10))
    assert not asked and message.images == () and f'@"{gif.resolve()}"' in str(message)


def test_the_note_when_attaching_counts_your_text_and_doesnt_promise(tmp_path, monkeypatch):
    from thechatplace.providers import muse_input
    image = noisy_png(tmp_path / "shot.png", 3000)
    encoded = len(base64.b64encode(image.read_bytes()))
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + encoded + 100)
    assert muse_input.too_large_note([str(image)]) == ""
    note = muse_input.too_large_note([str(image)], "x" * 500)  # your text tips it over
    assert "if they can be" in note


def test_the_size_as_sent_is_worked_out_in_one_place():
    from thechatplace import attachments
    from thechatplace.providers import muse_input
    assert muse_input.encoded_length is attachments.encoded_length
    for size in range(12):
        assert attachments.encoded_length(size) == len(base64.b64encode(b"x" * size))


# -- the attachment review, second round (#701): tests written before the fixes ------------

def test_an_image_whose_copy_is_never_smaller_goes_for_muse_to_read(tmp_path, monkeypatch):
    """An already well-compressed JPEG doesn't shrink: rather than refuse the
    message, it goes as @"path" (#701)."""
    from thechatplace.providers import muse_input
    tight = tmp_path / "tight.jpg"
    tight.write_bytes(b"\xff\xd8\xff" + os.urandom(6000))
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + 1000)
    message = build_input("x", [str(tight)], shrink=lambda path, scale: _jpeg(9000))
    assert message.images == () and f'@"{tight.resolve()}"' in str(message)


def test_a_smaller_copy_is_named_as_the_jpeg_it_is(tmp_path, monkeypatch):
    from thechatplace.providers import muse_input
    big = noisy_png(tmp_path / "Screenshot (12).png", 6000)
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + 1000)
    message = build_input("x", [str(big)], shrink=lambda path, scale: _jpeg(100))
    (image,) = message.images
    assert image["mediaType"] == "image/jpeg" and image["clientRef"] == {"name": "Screenshot (12).jpg"}
    assert "Attached image: Screenshot (12).png" in str(message)  # as you attached it


def test_one_sent_for_muse_to_read_isnt_counted_as_sent_smaller(tmp_path, monkeypatch):
    """Made smaller at one size, then unreadable (moved, say): it goes for
    Muse to read, and isn't counted as an image sent smaller (#701)."""
    from thechatplace.providers import muse_input
    big = noisy_png(tmp_path / "big.png", 6000)
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + 1000)
    copies = iter([_jpeg(3000)])  # smaller, not enough; then nothing
    message = build_input("x", [str(big)], shrink=lambda path, scale: next(copies, None))
    assert message.images == () and message.shrunk == 0
    assert f'@"{big.resolve()}"' in str(message)


# -- the attachment review, third round (#701): tests written before the fixes -------------

def test_text_too_long_on_its_own_is_said_as_the_text(tmp_path, monkeypatch):
    """Not blamed on the images: a message whose text alone is over Muse
    Code's limit says so (#701)."""
    from thechatplace.providers import muse_input
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + 1000)
    with pytest.raises(ValueError) as error:
        build_input("x" * 5000, [str(png(tmp_path / "s.png"))], shrink=lambda path, scale: _jpeg(10))
    assert "text" in str(error.value) and "images are" not in str(error.value)


def test_the_note_doesnt_count_an_image_that_goes_for_muse_to_read(tmp_path, monkeypatch):
    """A GIF too large alone goes as @"path": nothing is made smaller, so
    nothing is said about it (#701)."""
    from thechatplace.providers import muse_input
    gif = tmp_path / "moving.gif"
    gif.write_bytes(b"GIF89a" + os.urandom(6000))
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + 1000)
    assert muse_input.too_large_note([str(gif)]) == ""


def test_an_image_that_goes_for_muse_to_read_is_never_read_into_memory(tmp_path, monkeypatch):
    """Only the images sent are read whole; those made smaller are let go of
    once decided (#701)."""
    import pathlib
    from thechatplace.providers import muse_input
    gif = tmp_path / "moving.gif"
    gif.write_bytes(b"GIF89a" + os.urandom(6000))
    small = png(tmp_path / "small.png", size=4)
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + 1000)
    read = []
    real = pathlib.Path.read_bytes
    monkeypatch.setattr(pathlib.Path, "read_bytes", lambda self: read.append(self.name) or real(self))
    build_input("x", [str(gif), str(small)], shrink=lambda path, scale: None)
    assert "moving.gif" not in read and "small.png" in read


def test_the_shrinker_is_told_when_it_can_let_an_image_go(tmp_path, monkeypatch):
    from thechatplace.providers import muse_input
    big = noisy_png(tmp_path / "big.png", 6000)
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + 1000)

    class Shrink:
        def __init__(self):
            self.forgotten = []

        def __call__(self, path, scale):
            return _jpeg(100)

        def forget(self, path):
            self.forgotten.append(os.path.basename(path))
    shrink = Shrink()
    build_input("x", [str(big)], shrink=shrink)
    assert shrink.forgotten == ["big.png"]


def test_a_smaller_copy_whose_new_name_wont_fit_has_none(tmp_path, monkeypatch):
    from thechatplace.providers import muse_input
    big = noisy_png(tmp_path / ("s" * 200 + ".png"), 6000)
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + 1000)
    monkeypatch.setattr(muse_input, "_client_ref",
                        lambda name: None if name.endswith(".jpg") else {"name": name})
    message = build_input("x", [str(big)], shrink=lambda path, scale: _jpeg(100))
    (image,) = message.images
    assert "clientRef" not in image  # not left with the .png name of what it was


# -- the attachment review, fourth round (#701): tests written before the fixes ------------

def test_the_largest_go_for_muse_to_read_first_not_every_gif(tmp_path, monkeypatch):
    """Still too large: the fewest move to @"path", the largest first, so a
    small GIF that fits stays in the message (#701)."""
    from thechatplace.providers import muse_input
    gif = tmp_path / "small.gif"
    gif.write_bytes(b"GIF89a" + os.urandom(200))
    big = noisy_png(tmp_path / "big.png", 6000)
    gif_size = len(base64.b64encode(gif.read_bytes()))
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + gif_size + 50)
    # The big one shrinks, but never enough; the GIF can't shrink at all.
    message = build_input("x", [str(gif), str(big)], shrink=lambda path, scale: _jpeg(1000))
    assert [i["clientRef"]["name"] for i in message.images] == ["small.gif"]
    assert f'@"{big.resolve()}"' in str(message)


def test_no_unused_size_helper_is_left():
    from thechatplace.providers import muse_input
    assert not hasattr(muse_input, "encoded_size")


# -- the attachment review, fifth round (#701): tests written before the fixes -------------

def test_an_image_the_window_cant_read_isnt_promised_smaller(tmp_path, monkeypatch):
    """A WebP this wx can't read: it goes for Muse to read, the shrinker
    isn't asked, and you aren't told it'll be made smaller (#701)."""
    from thechatplace.providers import muse_input
    webp = tmp_path / "Screenshot (1).webp"
    webp.write_bytes(b"RIFF" + b"\0\0\0\0" + b"WEBP" + os.urandom(6000))
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + 1000)
    asked = []

    class Shrink:
        def __call__(self, path, scale):
            asked.append(path)
            return _jpeg(10)

        @staticmethod
        def can_shrink(kind):
            return kind != "image/webp"
    message = build_input("x", [str(webp)], shrink=Shrink())
    assert not asked and message.images == () and f'@"{webp.resolve()}"' in str(message)
    assert muse_input.too_large_note([str(webp)], can_shrink=Shrink.can_shrink) == ""
    assert not muse_input.will_shrink([str(webp)], can_shrink=Shrink.can_shrink)


def test_beyond_the_first_try_each_image_is_made_smaller_in_turn(tmp_path, monkeypatch):
    """Every image is tried once at its own size; after that, the largest is
    taken down size by size before the next, so with the shrinker's memory
    limit each is decoded at most twice, not once per size (#701)."""
    from thechatplace.providers import muse_input
    paths = [noisy_png(tmp_path / f"s{n}.png", 6000 - n * 100) for n in range(3)]
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + 1000)
    calls = []
    sizes = {1.0: 5000, 0.75: 4000, 0.5: 3000, 0.35: 2000}

    def shrink(path, scale):
        calls.append((os.path.basename(path), scale))
        return _jpeg(sizes[scale])
    build_input("x", [str(p) for p in paths], shrink=shrink)
    first = calls[:3]
    assert first == [("s0.png", 1.0), ("s1.png", 1.0), ("s2.png", 1.0)]
    rest = [name for name, _scale in calls[3:]]
    # grouped by image: once an image's turn is over, it isn't asked again
    assert rest == sorted(rest, key=rest.index) and len(set(rest)) == len(
        [n for i, n in enumerate(rest) if i == 0 or rest[i - 1] != n])



def test_building_stops_between_images_once_told(tmp_path):
    """Stopped (Stop, or the app closing): no more files read or encoded
    (#701)."""
    from thechatplace.providers import muse_input

    class Stopped:
        can_shrink = staticmethod(lambda kind: True)

        def __call__(self, path, scale):
            return None

        def stopped(self):
            return True
    paths = [str(png(tmp_path / f"{n}.png")) for n in range(2)]
    with pytest.raises(ValueError):
        muse_input.build_input("What are these?", paths, shrink=Stopped())


def test_sizes_are_worded_as_the_rest_of_the_app_words_them():
    from thechatplace.providers import muse_input
    assert "_megabytes" not in vars(muse_input)




def test_the_builders_own_refusals_are_their_own_kind(tmp_path):
    """Only these are said in their own words; any other ValueError (Python's
    own) is logged and said generally (#701)."""
    from thechatplace.providers import muse_input
    paths = [str(png(tmp_path / f"{n}.png")) for n in range(muse_input.MAX_ATTACHMENTS + 1)]
    with pytest.raises(muse_input.MuseInputRefused):
        muse_input.build_input("What are these?", paths)


def test_a_file_changed_since_it_was_attached_is_read_again(tmp_path):
    """What attaching read is used only while the file is as it was (#701)."""
    import os
    from thechatplace.providers import muse_input
    path = png(tmp_path / "shot.png")
    known = {}
    muse_input.too_large_note([str(path)], "", None, known=known)
    png(path, size=64)
    stat = os.stat(path)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10_000_000))
    muse_input.too_large_note([str(path)], "", None, known=known)
    assert known[str(path)][-1] == muse_input.encoded_length(os.path.getsize(path))



def test_one_list_says_which_images_can_be_made_smaller(monkeypatch):
    """The note that images will go smaller, and the shrinking, agree (#701)."""
    from thechatplace.providers import muse_input
    from thechatplace.ui import image_shrink
    assert not hasattr(image_shrink, "_STILL")
    monkeypatch.setattr(muse_input, "SHRINKABLE", ())
    assert not image_shrink.can_shrink("image/png")



def test_building_refuses_once_stopped_while_images_were_made_smaller(tmp_path, monkeypatch):
    """Stopped during the shrinking, every image would go for Muse Code to
    read: refused instead, not built as if nothing had happened (#701)."""
    from thechatplace.providers import muse_input

    class StoppedPartway:
        can_shrink = staticmethod(lambda kind: True)
        calls = 0

        def __call__(self, path, scale):
            self.calls += 1
            return None

        def stopped(self):
            return self.calls > 0
    monkeypatch.setattr(muse_input, "MUSE_INPUT_LIMIT", muse_input.MESSAGE_ROOM + 40)  # none fits
    paths = [str(png(tmp_path / f"{n}.png", size=16)) for n in range(2)]
    with pytest.raises(muse_input.MuseInputRefused):
        muse_input.build_input("What are these?", paths, shrink=StoppedPartway())


def test_an_image_too_big_to_decode_goes_for_muse_code_to_read(tmp_path, monkeypatch):
    """Its size is read from its header: one past the pixel budget is never
    decoded whole (a 30,000-pixel page capture is gigabytes, #701)."""
    import struct
    import zlib
    from thechatplace.ui import image_shrink
    path = tmp_path / "page.png"
    header = struct.pack(">IIBBBBB", 30000, 30000, 8, 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", len(header)) + b"IHDR" + header
                     + struct.pack(">I", zlib.crc32(b"IHDR" + header) & 0xffffffff))
    decoded = []
    monkeypatch.setattr(image_shrink, "_load", lambda p: decoded.append(p))
    assert image_shrink.Shrinker()(str(path), 1.0) is None
    assert decoded == []
