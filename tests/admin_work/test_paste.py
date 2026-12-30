"""The pasted block in real interactive shells."""
import contextlib
import os
import pty
import select
import shutil
import time
import unittest

from kit_common import Workdir, kit


class Paste(Workdir):
    """The block typed into a real interactive shell, as a person pastes it."""
    SCRIPT = ('import sys\nassert 1 != 2\nprint("ran: !! !x $HOME `id` \\\\n it\'s", '
              'sys.stdin.isatty())\nprint("got", input("Na" + "me? "))\n')

    def paste(self, shell, block, bracketed, then=b"Ann\n"):
        pid, fd = pty.fork()
        if pid == 0:
            os.environ.update(PS1="READY> ", HOME=str(self.dir))
            os.execvp(shell[0], shell)
        out = b""

        def read(until, seconds=20):
            nonlocal out
            end = time.monotonic() + seconds
            while time.monotonic() < end and until not in out:
                if select.select([fd], [], [], 0.1)[0]:
                    try:
                        out += os.read(fd, 65536)
                    except OSError:
                        return
        try:
            read(b"READY> ")
            data = block.encode()
            if bracketed:
                data = b"\x1b[200~" + data.rstrip(b"\n") + b"\x1b[201~\r"
            # Read while writing, as a terminal does: zsh stops taking input until its echo is read.
            os.set_blocking(fd, False)
            end = time.monotonic() + 20
            while data and time.monotonic() < end:
                ready, free, _ = select.select([fd], [fd], [], 0.1)
                if ready:
                    out += os.read(fd, 65536)
                if free:
                    with contextlib.suppress(BlockingIOError):
                        data = data[os.write(fd, data[:1024]):]
            os.set_blocking(fd, True)
            read(b"Name? " if then else b"Paste it again.\r\n")
            os.write(fd, then)
            read(b"got Ann\r" if then else b"Paste it again.\r\n")
        finally:
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, 9)
            os.waitpid(pid, 0)
            os.close(fd)
        return out.decode(errors="replace").replace("\r", "")

    def shells(self):
        for shell in (["bash", "--norc", "-i"], ["zsh", "-f", "-i"]):
            if not shutil.which(shell[0]):
                continue
            for bracketed in (False, True):
                with self.subTest(shell=shell[0], bracketed=bracketed):
                    yield shell, bracketed

    def test_it_runs_whole_and_can_still_ask(self):
        block = kit.paste_block(self.SCRIPT, "it's a note")
        for shell, bracketed in self.shells():
            out = self.paste(shell, block, bracketed)
            self.assertIn("ran: !! !x $HOME `id` \\n it's True", out)
            self.assertIn("got Ann", out)
            self.assertNotIn("not found", out)

    def test_a_paste_of_a_real_jobs_size_arrives_whole(self):
        padding = "".join(f"# line {n} {'x' * 60}\n" for n in range(150))
        block = kit.paste_block(padding + self.SCRIPT, "note")
        self.assertGreater(len(block), 10_000)
        for shell, bracketed in self.shells():
            self.assertIn("got Ann", self.paste(shell, block, bracketed))

    def test_a_changed_paste_runs_nothing(self):
        block = kit.paste_block(self.SCRIPT, "note").replace("assert 1 != 2", "assert 1 != 3")
        for shell, bracketed in self.shells():
            out = self.paste(shell, block, bracketed, then=b"")
            self.assertIn("Nothing ran. Paste it again.\n", out)
            self.assertNotIn("it's True", out)


if __name__ == "__main__":
    unittest.main()
