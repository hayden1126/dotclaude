#!/usr/bin/python3 -I
"""Keep one marked block at the end of a text file: setup-tmux.sh's in ~/.tmux.conf, setup.sh's
in ~/.zprofile on macOS.

Usage: marked-block.py PATH START END TS, with the block's lines (no markers) on stdin.

The block is START, the lines, END. Any earlier copy between the markers is dropped, the rest of
the file is kept, and the block goes at the end, so its settings come last and win. An unchanged
file is left alone. Otherwise the old text is backed up to PATH.pre-dotclaude-TS and the new file
lands with one rename, so a reader starting mid-run never sees a missing or half-written file.

A symlinked PATH is written through: the temp goes beside the real file and replaces it, and the
link stays. The rename needs the real file's directory writable and makes a new inode, so the mode
carries over but hard links, the owner, ACLs and xattrs don't; a link to a writable file in a
read-only directory fails the run.
"""
# macOS: /usr/bin/python3 is Apple's 3.9, too old for this script, so re-run it under Homebrew's
# python. The same block heads every script with this shebang (tests/setup/test_python_preamble.py).
import sys
if sys.platform == "darwin" and sys.version_info < (3, 12):
    import os
    if "dotclaude-reexec" not in sys._xoptions:
        for _py in ("/opt/homebrew/bin/python3", "/usr/local/bin/python3"):
            if os.access(_py, os.X_OK):
                os.execv(_py, [_py, "-I", "-X", "dotclaude-reexec", *sys.argv])
    sys.exit(f"{sys.argv[0]}: needs python3 3.12 or newer (brew install python)")

import os
import re
import stat
import tempfile


def main(argv: list[str]) -> int:
    if len(argv) != 5:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    path, start, end, ts = argv[1:]
    body = sys.stdin.read()
    block = "\n".join([start, *body.splitlines(), end]) + "\n"
    old = open(path).read() if os.path.exists(path) else ""
    rest = re.sub(re.escape(start) + r".*?" + re.escape(end) + r"\n?", "", old, flags=re.S)
    new = (rest.rstrip("\n") + "\n\n" if rest.strip() else "") + block
    if new == old:
        print(f"==> {path} already up to date")
        return 0
    if old:
        with open(f"{path}.pre-dotclaude-{ts}", "w") as f:
            f.write(old)
        print(f"==> backed up {path} to {path}.pre-dotclaude-{ts}")
    real = os.path.realpath(path)
    if os.path.exists(real):
        mode = stat.S_IMODE(os.stat(real).st_mode)
    else:  # what a plain open() would have made
        umask = os.umask(0)
        os.umask(umask)
        mode = 0o666 & ~umask
    fd, tmp = tempfile.mkstemp(prefix=f".{os.path.basename(real)}.dotclaude-",
                               dir=os.path.dirname(real))
    try:
        with os.fdopen(fd, "w") as f:
            f.write(new)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, real)
    except BaseException:  # a Ctrl-C too: no temp is left behind
        os.unlink(tmp)
        raise
    print(f"==> wrote the dotclaude block in {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
