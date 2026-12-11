"""Task screenshots (SPEC section 10): open safely, check the format, strip metadata."""
import os
import stat

from .spec import NAME, SHOT_NAME

DEFAULT_MAX_KB = 500
PNG = b"\x89PNG\r\n\x1a\n"
JPEG = b"\xff\xd8\xff"
PNG_KEEP = {b"IHDR", b"PLTE", b"IDAT", b"tRNS", b"gAMA", b"sRGB", b"cHRM"}  # iCCP dropped: its name is free text
EMPTY_IEND = b"\x00\x00\x00\x00IEND\xaeB`\x82"


def read(directory, agent, task_id, name, max_bytes, head_only=False):
    """The file's bytes, or None. Only the status dir itself may be reached through a symlink."""
    if not (NAME.fullmatch(agent) and NAME.fullmatch(task_id) and SHOT_NAME.fullmatch(name)):
        return None
    fds = []
    try:
        fds.append(os.open(directory, os.O_RDONLY | os.O_DIRECTORY))
        for part in (agent + ".assets", task_id):
            fds.append(os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fds[-1]))
        fds.append(os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=fds[-1]))
        info = os.fstat(fds[-1])
        if not stat.S_ISREG(info.st_mode) or info.st_size > max_bytes:
            return None
        want = len(PNG) if head_only else max_bytes + 1
        data = b""
        while len(data) < want:
            chunk = os.read(fds[-1], want - len(data))
            if not chunk:
                break
            data += chunk
    except OSError:
        return None
    finally:
        for fd in fds:
            os.close(fd)
    if len(data) > max_bytes or not data.startswith((PNG, JPEG)):
        return None
    return data


def clean(data):
    """(content type, image without metadata or trailing bytes), or None if it does not parse."""
    if data.startswith(PNG):
        out = _png(data)
        return ("image/png", out) if out else None
    if data.startswith(JPEG):
        out = _jpeg(data)
        return ("image/jpeg", out) if out else None
    return None


def _png(data):
    out, at = [PNG], len(PNG)
    while at + 12 <= len(data):
        end = at + 12 + int.from_bytes(data[at:at + 4], "big")
        kind = data[at + 4:at + 8]
        if end > len(data) or (len(out) == 1) != (kind == b"IHDR"):
            return None
        if kind in PNG_KEEP:
            out.append(data[at:end])
        if kind == b"IEND":  # written empty: data inside it or after it is dropped
            return b"".join(out) + EMPTY_IEND
        at = end
    return None


def _jpeg(data):
    out, at, size = [data[:2]], 2, len(data)
    while at + 1 < size:
        if data[at] != 0xFF:
            return None
        marker = data[at + 1]
        if marker == 0xFF:  # fill byte
            at += 1
            continue
        if marker == 0xD9:
            out.append(b"\xff\xd9")
            return b"".join(out)  # whatever follows is dropped
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:
            out.append(data[at:at + 2])
            at += 2
            continue
        length = int.from_bytes(data[at + 2:at + 4], "big")
        end = at + 2 + length
        if marker == 0xD8 or length < 2 or end > size:
            return None
        if marker == 0xE0:
            # Only the JFIF header, without the thumbnail it (or a JFXX segment) may carry.
            body = data[at + 4:end]
            if body.startswith(b"JFIF\0") and len(body) >= 14:
                out.append(b"\xff\xe0\x00\x10" + body[:12] + b"\x00\x00")
        elif not (0xE1 <= marker <= 0xEF or 0xF0 <= marker <= 0xFE):  # APPn, JPGn and COM
            out.append(data[at:end])
        at = end
        if marker == 0xDA:  # compressed data runs to the next real marker
            at = data.find(0xFF, at)  # find() keeps a 10 MB picture quick
            while 0 <= at < size - 1 and (data[at + 1] == 0 or 0xD0 <= data[at + 1] <= 0xD7):
                at = data.find(0xFF, at + 2)
            if at < 0:
                return None
            out.append(data[end:at])
    return None
