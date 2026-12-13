"""Ctrl+Z in tmux/claude.conf: a Claude pane gets a message instead of the key, so a stray press
can't suspend the session; every other pane gets C-z as before (a shell's job control, an
editor). A Claude pane is one whose #{pane_current_command} is `claude` or a bare version like
2.1.303 (a versioned path's basename on Linux, the executable's name on macOS).

These run a real tmux server with claude.conf sourced and a client attached through a pty, and
press keys with `send-keys -K` on that client, so the key goes through the key tables as a typed
key does (a plain send-keys skips them). tmux names a Linux pane by its foreground process's
argv[0] and a macOS pane by the executable's own name, so each pane runs a copy of a small
reader saved under the name the case needs, which reads the same on both. The reader is a cat
built here with cc, not a copy of /bin/cat: macOS won't run an Apple system binary copied off the
system volume. Without cc (or, on a Mac, without the Command Line Tools) the reader cases skip;
a cc that fails fails them. tmux can't start inside the Bash sandbox, where these skip too: run
them sandbox-off once per change, on Linux and on the Mac
(`python3 -m unittest tests.setup.test_ctrlz_off`)."""
import fcntl
import os
import pty
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONF = os.path.join(REPO, "tmux", "claude.conf")
CHEATSHEET = os.path.join(REPO, "tmux", "cheatsheet.txt")
SECTION = "# --- Ctrl+Z: off in Claude panes"
MESSAGE = "Ctrl+Z is off in Claude panes"

# Raw mode, as Claude Code reads keys, so C-z arrives as the byte 0x1a, not as SIGTSTP; the
# reader copies what it reads to OUT. Every case presses `x` last, as the end marker. An absolute
# path, since tmux 3.7c names a Linux pane `claude` for /a/b/claude but `./claude` for ./claude.
READER = "stty raw -echo && exec {path} > {out}"


# The reader: cat's loop, built per run with cc (see the module docstring for why not /bin/cat).
READER_C = r"""#include <unistd.h>
int main(void) {
    char buf[4096];
    ssize_t n;
    while ((n = read(0, buf, sizeof buf)) > 0)
        if (write(1, buf, (size_t)n) != n)
            return 1;
    return n < 0;
}
"""


def build_reader(folder):
    """Compile READER_C into folder; (path, None), or (None, why) when there is no compiler:
    no cc, or the macOS cc stub without the Command Line Tools. A compiler that fails raises."""
    cc = shutil.which("cc")
    if not cc:
        return None, "no cc to build the reader"
    if (sys.platform == "darwin" and os.path.realpath(cc) == "/usr/bin/cc"
            and subprocess.run(["xcode-select", "-p"], capture_output=True).returncode):
        return None, "cc is the stub: install the Command Line Tools to build the reader"
    src, exe = os.path.join(folder, "reader.c"), os.path.join(folder, "reader")
    with open(src, "w") as f:
        f.write(READER_C)
    p = subprocess.run([cc, "-o", exe, src], capture_output=True, text=True, timeout=60)
    if p.returncode:
        raise RuntimeError("cc failed to build the reader: %s" % p.stderr.strip()[:500])
    return exe, None


def without_section(text):
    """claude.conf with the Ctrl+Z section (its header up to the next blank line) cut out."""
    start = text.index(SECTION)
    end = text.find("\n\n", start)
    return text[:start] + (text[end + 2:] if end != -1 else "")


class Server:
    """A tmux server on a temp socket, claude.conf (or the text given) sourced, holding one
    session whose first window idles. Skips the test where tmux can't start."""

    def __init__(self, test, conf_text=None):
        self.test = test
        self.tmp = tempfile.mkdtemp()
        test.addCleanup(shutil.rmtree, self.tmp)
        tmux = shutil.which("tmux")
        if not tmux:
            test.skipTest("tmux not installed")
        self.server = [tmux, "-S", os.path.join(self.tmp, "sock"), "-f", "/dev/null"]
        home = os.path.join(self.tmp, "home")
        os.makedirs(home)
        env = {k: v for k, v in os.environ.items() if not k.startswith("TMUX")}
        self.env = {**env, "HOME": home, "PATH": os.path.dirname(tmux) + os.pathsep + "/usr/bin:/bin",
                    "XDG_STATE_HOME": os.path.join(self.tmp, "state"),
                    "TERM": "xterm-256color", "SHELL": "/bin/sh"}
        try:
            start = self.run("new-session", "-d", "-s", "t", "-x", "100", "-y", "20",
                             "sleep 600", timeout=10)
        except (OSError, subprocess.TimeoutExpired) as e:
            test.skipTest("tmux can't start here: %s" % e)
        if start.returncode:
            test.skipTest("tmux can't start here: %s" % start.stderr.strip()[:80])
        test.addCleanup(subprocess.run, self.server + ["kill-server"], capture_output=True)
        conf = CONF
        if conf_text is not None:
            conf = os.path.join(self.tmp, "claude.conf")
            with open(conf, "w") as f:
                f.write(conf_text)
        p = self.run("source-file", conf)
        test.assertEqual(p.returncode, 0, p.stderr)
        self.run("set", "-g", "remain-on-exit", "on")

    def run(self, *args, timeout=10):
        return subprocess.run(self.server + list(args), capture_output=True, text=True,
                              env=self.env, timeout=timeout)

    def ask(self, fmt, target=None):
        args = ["display-message", "-p"] + (["-t", target] if target else []) + [fmt]
        return self.run(*args).stdout.strip()

    def keys(self):
        """list-keys, every table, with this server's temp dir (in the expanded $HOME paths)
        named the same for every server."""
        return self.run("list-keys").stdout.replace(self.tmp, "<tmp>").splitlines()


class CtrlZ(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        """Build the reader once. A cc that fails is kept for reader_pane to fail on, so the
        cases that don't need the reader (job control) still run, and a sandboxed run still
        skips in setUp before it."""
        folder = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, folder)
        cls.reader_error = None
        try:
            cls.reader, cls.no_reader = build_reader(folder)
        except (OSError, subprocess.TimeoutExpired, RuntimeError) as e:
            cls.reader, cls.no_reader, cls.reader_error = None, None, str(e)

    def setUp(self):
        self.tmux = Server(self)
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 20, 100, 0, 0))
        client = subprocess.Popen(self.tmux.server + ["attach", "-t", "t"], stdin=slave,
                                  stdout=slave, stderr=slave, env=self.tmux.env,
                                  start_new_session=True)
        os.close(slave)
        self.addCleanup(os.close, master)
        self.addCleanup(client.wait, 10)
        self.addCleanup(client.terminate)
        threading.Thread(target=self.drain, args=(master,), daemon=True).start()
        end = time.monotonic() + 10
        self.client = ""
        while not self.client and time.monotonic() < end:
            self.client = self.tmux.run("list-clients", "-F", "#{client_name}").stdout.strip()
            time.sleep(0.05)
        self.assertTrue(self.client, "the client never attached")

    @staticmethod
    def drain(fd):
        """Read the client's screen so its pty never fills."""
        try:
            while os.read(fd, 65536):
                pass
        except OSError:
            pass

    def window(self, command):
        """A new current window running command; its pane id."""
        p = self.tmux.run("new-window", "-P", "-F", "#{pane_id}", command)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout.strip()

    def reader_pane(self, name):
        """A pane whose foreground process is the reader, copied (not linked: macOS names a
        pane by the file that runs) to a file called name, reading in raw mode; (pane, out)."""
        if self.reader_error:
            self.fail(self.reader_error)
        if self.no_reader:
            self.skipTest(self.no_reader)
        folder = os.path.join(self.tmux.tmp, "bin-" + name)
        os.mkdir(folder)
        shutil.copy(self.reader, os.path.join(folder, name))
        out = os.path.join(self.tmux.tmp, "out-" + name)
        pane = self.window(READER.format(path=shlex.quote(os.path.join(folder, name)),
                                         out=shlex.quote(out)))
        self.wait(lambda: self.tmux.ask("#{pane_current_command}", pane) == name,
                  "the reader never started")
        return pane, out

    def wait(self, check, why, timeout=10):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if check():
                return
            time.sleep(0.05)
        self.fail(why)

    def press(self, *keys):
        for key in keys:
            p = self.tmux.run("send-keys", "-K", "-c", self.client, key)
            self.assertEqual(p.returncode, 0, p.stderr)

    def received(self, out):
        """What the reader got, up to and including the end marker."""
        def done():
            try:
                with open(out, "rb") as f:
                    return b"x" in f.read()
            except OSError:
                return False
        self.wait(done, "the reader never got its end marker")
        with open(out, "rb") as f:
            return f.read()

    @staticmethod
    def ps(field, pid):
        """One ps field of pid (ps, not /proc, so the case runs on macOS too)."""
        return subprocess.run(["ps", "-o", field + "=", "-p", str(pid)], capture_output=True,
                              text=True).stdout.strip()

    def messages(self):
        """How many times the message showed: show-messages logs each as `<time> <client>
        message: <text>`, beside the keys and commands that ran (the bind's own text among
        them)."""
        return sum(line.endswith(" message: " + MESSAGE)
                   for line in self.tmux.run("show-messages").stdout.splitlines())

    def test_a_claude_pane_gets_a_message_not_the_key(self):
        for name in ("claude", "2.1.303"):
            with self.subTest(name=name):
                pane, out = self.reader_pane(name)
                shown = self.messages()
                self.press("C-z", "x")
                self.assertEqual(self.received(out), b"x")
                self.assertEqual(self.messages(), shown + 1)

    def test_every_other_pane_gets_the_key(self):
        # `reader` stands in for vim; the rest are near misses of the two Claude names.
        for name in ("reader", "claudex", "2.1", "2.1.303a"):
            with self.subTest(name=name):
                pane, out = self.reader_pane(name)
                self.press("C-z", "x")
                self.assertEqual(self.received(out), b"\x1ax")
        self.assertEqual(self.messages(), 0)

    def test_a_shells_job_control_still_suspends_its_job(self):
        pane = self.window("bash --norc --noprofile -i")
        self.wait(lambda: self.tmux.ask("#{pane_current_command}", pane) == "bash",
                  "bash never started")
        self.tmux.run("send-keys", "-t", pane, "sleep 60", "Enter")
        self.wait(lambda: self.tmux.ask("#{pane_current_command}", pane) == "sleep",
                  "sleep never ran")
        job = self.ps("tpgid", self.tmux.ask("#{pane_pid}", pane))   # the tty's foreground group
        self.press("C-z")

        def stopped():
            return self.ps("stat", job).startswith("T")
        self.wait(stopped, "C-z didn't stop the shell's job")
        self.wait(lambda: self.tmux.ask("#{pane_current_command}", pane) == "bash",
                  "the shell never took the terminal back")

    def test_copy_mode_is_as_without_the_binding(self):
        """In copy mode the mode's table goes first; C-z isn't in it, so tmux falls through to
        the root table (show-messages logs the binding running). A Claude pane gets the
        message and nothing else, staying in copy mode; any other pane ends as it would with no
        C-z binding at all (tmux 3.7c: still in copy mode, the pane's program gets nothing)."""
        def press_in_copy_mode(name):
            pane, out = self.reader_pane(name)
            self.tmux.run("copy-mode", "-t", pane)
            shown = self.messages()
            self.press("C-z")
            if name == "claude":   # the message is the sign the binding ran
                self.wait(lambda: self.messages() == shown + 1, "no message in copy mode")
            else:                  # nothing to wait on: the pane's program gets nothing
                time.sleep(0.3)
            in_mode = self.tmux.ask("#{pane_in_mode}", pane)
            self.tmux.run("send-keys", "-t", pane, "-X", "cancel")
            self.wait(lambda: self.tmux.ask("#{pane_in_mode}", pane) == "0", "copy mode stuck")
            self.press("x")
            return in_mode, self.received(out), self.messages() - shown

        self.assertEqual(press_in_copy_mode("claude"), ("1", b"x", 1))
        bound = press_in_copy_mode("reader")
        self.tmux.run("unbind", "-n", "C-z")
        self.assertEqual(press_in_copy_mode("reader2"), bound)


class Bindings(unittest.TestCase):

    def test_the_cheatsheet_names_ctrl_z(self):
        with open(CHEATSHEET) as f:
            self.assertRegex(f.read(), r"\n    C-z +off in a Claude pane")

    def test_the_section_adds_one_root_binding_and_changes_no_other(self):
        """list-keys over every table, claude.conf against claude.conf without the section: the
        root and copy-mode bindings claude.conf already had are all still there, unchanged."""
        with open(CONF) as f:
            text = f.read()
        cut = without_section(text)
        self.assertNotIn("C-z", cut)
        self.assertNotIn("bind -n C-z", cut)
        full = Server(self).keys()
        before = Server(self, cut).keys()
        added = sorted(set(full) - set(before))
        self.assertEqual(sorted(set(before) - set(full)), [])
        self.assertEqual(len(added), 1, added)
        self.assertEqual(added[0].split()[1:4], ["-T", "root", "C-z"])


if __name__ == "__main__":
    unittest.main()
