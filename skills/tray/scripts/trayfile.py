"""The file an item points at: whether the Tray may read it, its text, and the command that copies
one too long for the clipboard.

An item can name any path, and a sandboxed session chooses it, while the Tray reads outside the
sandbox. So only a regular file inside the item's own checkout or the main one is read. Any other
is shown as a path."""
import fcntl
import os
import re
import shlex
import stat
import sys
from typing import NamedTuple

READ_MAX = 200_000  # bytes; a longer file is shown as a path
HOST = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.@-]{0,254}")


class NotShown(Exception):
    """Why a file's text isn't shown, in words for him."""


class TooLong(NotShown):
    """It could be read, but there is too much of it."""


class File(NamedTuple):
    text: str
    stamp: tuple  # changes when the file does


class Seen(NamedTuple):
    """An item's file as the Tray draws it."""
    label: str
    file: File | None
    why: str = ""  # it isn't shown

    @property
    def text(self) -> str:
        return self.file.text if self.file else ""


def path_of(fd: int) -> str:
    """Where an open file really is, whatever its path went through."""
    if sys.platform == "darwin":
        return os.fsdecode(fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(1024)).rstrip(b"\0"))
    return os.readlink(f"/proc/self/fd/{fd}")


def is_inside(path: str, folders: list[str]) -> bool:
    return any(path.startswith(os.path.realpath(folder).rstrip("/") + "/") for folder in folders)


def read(path: str, folders: list[str]) -> File:
    """The file's text. Raises NotShown."""
    outside = NotShown("outside this lane's folder and the main checkout, so only its path is here")
    if not is_inside(os.path.realpath(path), folders):
        raise outside
    try:  # O_NONBLOCK: opening a FIFO would wait for a writer
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY | os.O_CLOEXEC)
    except FileNotFoundError:
        raise NotShown("no longer there") from None
    except OSError as e:
        raise NotShown(f"can't be read ({e.strerror})") from None
    try:
        # Again, on what was opened: a folder on the way could have become a link meanwhile.
        if not is_inside(path_of(fd), folders):
            raise outside
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise NotShown("not a file")
        with open(fd, "rb", closefd=False) as f:
            data = f.read(READ_MAX + 1)
    finally:
        os.close(fd)
    if len(data) > READ_MAX:
        raise TooLong("too long to show here")
    try:
        text = data.decode()
    except UnicodeDecodeError:
        raise NotShown("not text") from None
    if not all(c.isprintable() or c in "\n\t" for c in text.replace("\r\n", "\n")):
        raise NotShown("holds characters that don't show, so open it instead")
    return File(text, (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns))


def label(path: str, folders: list[str]) -> str:
    """A path as he reads it: from its checkout, or from his home."""
    for folder in folders:
        if path.startswith(folder.rstrip("/") + "/"):
            return path[len(folder.rstrip("/")) + 1:]
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path.startswith(home + "/") else path


def look(path: str, folders: list[str]) -> Seen:
    try:
        return Seen(label(path, folders), read(path, folders))
    except NotShown as e:
        return Seen(label(path, folders), None, str(e))


def copy_command(path: str, host: str | None) -> str | None:
    """What copies the whole file when pasted into a local terminal of the Mac he sits at. The path
    goes through two shells, his and the one ssh starts, so it is quoted for both. None: no host is
    set, or the path can't be typed."""
    if not host or not HOST.fullmatch(host) or not path.startswith("/") or not path.isprintable():
        return None
    return f"ssh {host} cat {shlex.quote(shlex.quote(path))} | pbcopy"
