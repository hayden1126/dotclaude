#!/usr/bin/env python3
"""Replace the mail key.

A starter for one admin job, run by a person in their own terminal. Fill in the part above the
"Fixed part" line, and leave the rest as it is. The example uses three invented tools: keyshop
makes keys, safebox is a password manager, deployer runs the app. Plain Python 3.9, since a Mac may
have no newer one.
"""

TITLE = "Replace the mail key"
USES_KEYS = True  # then it refuses to run inside tmux, where other programs share the terminal

# Every value filled in. Nothing for the person to look up.
ACCOUNT = "work.example"
VAULT = "Servers"
OLD = "mail-2025"
NEW = "mail-2026"


def checks(job):
    """What must be true before anything changes. Raise Stop to refuse."""
    signed_in = job.run(["safebox", "account"]).strip()
    if signed_in != ACCOUNT:
        raise Stop("safebox is signed in to a different account. Switch it to %s." % ACCOUNT)
    # Say how to undo a sign-in before making it, so Ctrl+C in between still signs out.
    job.at_end("sign out of keyshop", lambda: job.run(["keyshop", "logout"]))
    job.run(["keyshop", "login"])


def steps(job):
    """The changes, in order. Save a new key before anything uses it.

    A check compares with what was set. "It answered something" is no read-back."""
    made = []

    def saved():
        stored = job.run(["safebox", "read", VAULT, NEW], key=True, absent="no such item")
        return stored is not None and made in ([], [stored])

    def make_and_save():
        made.append(job.run(["keyshop", "create", NEW], key=True))
        job.run(["safebox", "save", VAULT, NEW], stdin=made[0])

    def in_use():
        return job.run(["deployer", "which-key"]).strip() == NEW

    def put_in_app():
        key = job.run(["safebox", "read", VAULT, NEW], key=True)
        job.run(["deployer", "set-secret", "MAIL_KEY"], stdin=key)

    return [
        Step("Make the key %s and save it in the vault %s" % (NEW, VAULT), saved, make_and_save,
             undo="If keyshop lists %s, delete it there, then run this again." % NEW),
        Step("Give the app the new key", in_use, put_in_app,
             undo="The app may have either key. Both still work. Run this again."),
    ]


def old_key(job):
    """The key this replaces, or None. `proofs` test the new one everywhere it is used. With no
    proof the old key stays on."""

    def is_off():
        names = job.run(["keyshop", "list"]).split()
        return NEW in names and OLD not in names

    return OldKey(
        name=OLD,
        proofs=[lambda: job.run(["deployer", "send-test"]).strip() == "sent with " + NEW],
        is_off=is_off,
        switch_off=lambda: job.run(["keyshop", "delete", OLD]),
        by_hand="delete %s at keyshop.example/keys" % OLD,
    )


def left_for_you(job):
    """What only the person can do afterwards, one line each."""
    return []


# ---- Fixed part: the same in every job. `admin-kit` refuses a changed copy. ----
import base64
import collections
import datetime
import json
import os
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import termios
import time
import urllib.parse

DAYS_TO_KEEP_OLD = 14


class Stop(Exception):
    """A reason to stop that is safe to show: it never holds a key."""


class Interrupted(BaseException):
    """Ctrl+C, a closed window or a kill."""


# One change. `check` answers whether it is in place: asked before, so a rerun skips it, and again
# after `do`, as the read-back. `undo` is what to do about a stop halfway.
Step = collections.namedtuple("Step", "name check do undo", defaults=["Nothing to undo."])
OldKey = collections.namedtuple("OldKey", "name proofs is_off switch_off by_hand")


def forms(key):
    """How a key can look in other text: as it is, one line of it, in JSON, in an address, and in
    base64 at each of the three places it can start."""
    found = {key, json.dumps(key)[1:-1], urllib.parse.quote(key, safe="")}
    found.update(line for line in key.split() if len(line) >= 16)
    raw = key.encode()
    for before in range(3):
        code = base64.b64encode(bytes(before) + raw).decode()
        code = code[(before * 8 + 5) // 6:(before + len(raw)) * 8 // 6]
        found.update((code, code.replace("+", "-").replace("/", "_")))
    return sorted(found, key=len, reverse=True)


class Job:
    def __init__(self):
        self.phase, self.step = "start", ""
        self.stopping = False
        self.changed = 0
        self.left = []
        self._keys = []
        self._endings = []

    def hide(self, text):
        for form in self._keys:
            text = text.replace(form, "[key]")
        return text

    def say(self, text=""):
        print(self.hide(text), flush=True)

    def remember_key(self, value):
        """Every key goes through here, so nothing can print it or put it on a command line."""
        # A key of several lines ends in a newline: OpenSSH, for one, refuses it without.
        value = value.strip() + "\n" if "\n" in value.strip() else value.strip("\r\n")
        if len(value.strip()) < 8:
            raise Stop("A key came back empty, or with under 8 characters: too short to keep out of "
                       "what this prints. Move that one by hand, and take it out of this script.")
        self._keys = sorted(set(self._keys + forms(value.strip())), key=len, reverse=True)
        return value

    def ask_key(self, what):
        """A key that can only be made on a website: the person pastes it once, unseen. It may have
        several lines or a very long one, so this reads until Enter and then a second of
        nothing, with the terminal's echo and line limit off. A slow connection can pause for
        longer inside a paste, so the terminal is asked to mark both ends of it (2004h), and the
        second mark is waited for. A terminal that can't do that is fine for a key of one line, and
        several lines are refused there. Two gaps stay open in such a terminal. After a pause right
        behind the first line, that line is taken as the whole key and the rest shows. After 10
        seconds of nothing further on, the key is refused and the rest shows."""
        fd, got, start, end = sys.stdin.fileno(), b"", b"\x1b[200~", b"\x1b[201~"
        usual, hidden = termios.tcgetattr(fd), termios.tcgetattr(fd)
        hidden[3] &= ~(termios.ECHO | termios.ICANON)
        # No Ctrl+Z here: after `fg`, the shell's own settings would show the paste.
        suspend = signal.signal(signal.SIGTSTP, signal.SIG_IGN)
        try:
            termios.tcsetattr(fd, termios.TCSAFLUSH, hidden)
            print("\x1b[?2004hPaste %s (hidden), then Enter: " % what, end="", flush=True)
            # An Enter with nothing before it is no answer.
            while (not got.strip() or not got.endswith(b"\n") or got.count(start) > got.count(end)
                   or select.select([fd], [], [], 1 if start in got or
                                    b"\n" not in got.strip() else 10)[0]):
                more = os.read(fd, 4096)
                if not more:
                    raise Stop("The terminal closed.")
                got += more
        finally:
            termios.tcsetattr(fd, termios.TCSAFLUSH, usual)
            signal.signal(signal.SIGTSTP, suspend)
            print("\x1b[?2004l", flush=True)
        got = got.strip(b"\r\n")
        marked = got.startswith(start) and got.endswith(end)
        # A mark left inside, which begins with Escape, means more than one clean paste.
        text = (got[6:-6] if marked else got).decode()
        if "\n" in text and not marked or any(
                c < " " and c not in "\n\r\t" or c == "\x7f" for c in text):
            raise Stop("There was a key press or a second paste beside the key, or this terminal "
                       "can't show where several lines end. Try again, or in another terminal.")
        return self.remember_key(text)

    def _tool(self, argv, env, key=False, answer=True):
        if any(form in part for form in self._keys for part in argv):
            raise Stop("A key was about to go on %s's command line." % argv[0])
        path = shutil.which(argv[0]) if os.sep not in argv[0] else None
        if not path:
            raise Stop("%s isn't installed, or isn't on PATH." % argv[0])
        extra = dict(env or {}, ADMIN_JOB_PHASE=self.phase, ADMIN_JOB_STEP=self.step,
                     ADMIN_JOB_KEY="1" if key else "", ADMIN_JOB_ANSWER="1" if answer else "")
        return [path] + argv[1:], dict(os.environ, **extra)

    def sign_in(self, argv, env=None):
        """Run a sign-in that talks to the person: it shows a link or a code and waits. What it
        prints goes straight to the screen, so never use this for a tool that prints a key."""
        command, env = self._tool(argv, env, answer=False)
        usual = termios.tcgetattr(sys.stdin)
        try:
            code = subprocess.run(command, env=env).returncode
        finally:  # a tool stopped at its own hidden prompt leaves the echo off
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, usual)
        if code:
            raise Stop("`%s` failed." % " ".join(argv[:2]))

    def run(self, argv, stdin="", key=False, absent=None, env=None, seconds=120,
            answer=True):
        """Run a tool and return what it printed. `key=True`: that is a key. When the key is only a
        part of it, `key` is the function that takes it out: key=lambda out: json.loads(out)["key"].
        `absent`: words in its error that mean "not there yet", and then the answer is None. Any
        other failure stops the job. Keys go in on stdin, or in `env` for a tool that takes its
        login no other way. `answer=False`: nothing here depends on what it printed, only on it
        having worked, or the person is the one who reads it."""
        command, full_env = self._tool(argv, env, key, answer)
        name = " ".join(argv[:2])
        if self.phase == "cleanup":
            seconds = min(seconds, 20)  # Ctrl+C is off by then
        try:
            done = subprocess.run(command, input=stdin, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, universal_newlines=True, env=full_env,
                                  timeout=seconds)
        except subprocess.TimeoutExpired:
            raise Stop("`%s` gave no answer in %d seconds." % (name, seconds))
        if done.returncode == 0:
            if not key:
                return done.stdout
            return self.remember_key(key(done.stdout) if callable(key) else done.stdout)
        if absent and absent in done.stderr + done.stdout:
            return None
        why = self.hide(done.stderr.strip())[-300:]
        if key or stdin or env:
            why = "(its message is hidden, since it may hold a key)"
        raise Stop("`%s` failed with code %s: %s" % (name, done.returncode, why))

    def wait_for(self, check, seconds=120):
        """Ask until `check` answers True, for a change that takes a while to be seen. Before the
        change there is nothing to wait for, so then it asks once, as it does under admin-kit."""
        if self.phase == "check" or os.environ.get("ADMIN_JOB_NO_WAIT"):
            seconds = 0
        while not check():
            if seconds <= 0:
                return False
            time.sleep(min(5, seconds))
            seconds -= 5
        return True

    def at_end(self, name, do):
        """Runs however the job ends. Register it before the thing it undoes."""
        self._endings.append((name, do))

    def folder(self):
        """A private temporary folder, removed at the end."""
        path = tempfile.mktemp(prefix="admin-job-")
        self.at_end("remove the folder " + path, lambda: os.path.isdir(path) and shutil.rmtree(path))
        os.mkdir(path, 0o700)  # fails if anyone made it in between
        return path

    def clean_up(self):
        self.phase = "cleanup"
        clean = True
        while self._endings:
            name, do = self._endings.pop()
            try:
                do()
            except Exception:
                clean = False
                self.left.append("Do this by hand, it failed here: " + name)
        return clean


def reason(error):
    """What to show for an error. A Stop is safe. Any other message can hold a key, so only its
    kind and line show."""
    if isinstance(error, Stop):
        return str(error)
    line, at = error.__traceback__, 0
    while line:
        if line.tb_frame.f_code.co_filename == reason.__code__.co_filename:
            at = line.tb_lineno
        line = line.tb_next
    return "%s at line %d." % (type(error).__name__, at)


def ask(job, question):
    # Enters that came with the paste must not count as an answer.
    termios.tcflush(sys.stdin, termios.TCIFLUSH)
    try:
        return input(question).strip()
    except EOFError:
        return "no"


def replace_old(job, old):
    # Said however this ends, and taken back only once the old key is off.
    until = datetime.date.today() + datetime.timedelta(days=DAYS_TO_KEEP_OLD)
    still_on = "The old key may still work. By %s: %s." % (until.isoformat(), old.by_hand)
    job.left.append(still_on)
    job.phase = "prove"
    try:
        proven = bool(old.proofs) and all(proof() for proof in old.proofs)
    except Exception as error:
        job.say("  %s" % reason(error))
        proven = False
    if proven:
        job.say("The new key works everywhere this script knows of.")
        word = "remove-" + old.name
        if ask(job, "Type %s to switch off the old key, or just Enter to keep it: " % word) == word:
            job.phase, job.step = "retire", old.name
            old.switch_off()
            job.phase = "read-back"
            if not old.is_off():
                raise Stop("%s still seems to be on." % old.name)
            job.left.remove(still_on)
            job.changed += 1
            job.say("  off: %s" % old.name)
    else:
        job.say("The new key isn't proven to work, so the old one stays on.")


def work(job):
    if os.environ.get("CLAUDECODE"):
        raise Stop("Run this in your own terminal, not through Claude.")
    if USES_KEYS and os.environ.get("TMUX"):
        raise Stop("Run this in a terminal window outside tmux.")
    if not sys.stdin.isatty():
        raise Stop("Run this in a terminal, so that it can ask you.")
    job.say(TITLE)
    checks(job)
    job.phase = "check"
    plan = steps(job)
    todo = [step for step in plan if not step.check()]
    old = old_key(job)
    if old and old.is_off():
        job.say("  already off: %s" % old.name)
        old = None
    for step in plan:
        job.say("  %s %s" % ("will do:" if step in todo else "already done:", step.name))
    if old:
        job.say("  will ask again before: switching off %s" % old.name)
    if todo or old:
        if ask(job, "Press Enter to start, or type no: "):
            job.say("Nothing was changed.")
            return 0
    for step in todo:
        try:
            job.phase, job.step = "change", step.name
            step.do()
            job.phase = "read-back"
            if not step.check():
                raise Stop("It reads back differently from what was set.")
        except Exception as error:
            raise Stop("%s\nStopped at: %s\nWhat to do: %s" % (reason(error), step.name, step.undo))
        except Interrupted:
            job.say("\nStopped at: %s\nWhat to do: %s" % (step.name, step.undo))
            raise
        job.changed += 1
        job.say("  done: %s" % step.name)
    if old:
        replace_old(job, old)
    job.phase = "after"
    job.left.extend(left_for_you(job))
    job.say("Done: %d changed, %d already done." % (job.changed, len(plan) - len(todo)))
    return 0


def main():
    job = Job()

    def interrupt(signum, frame):
        if not job.stopping:
            job.stopping = True
            raise Interrupted()

    # Python's own report of an error quotes its message, which can hold a key.
    sys.excepthook = lambda kind, error, trace: print("Did not finish: %s." % kind.__name__)
    stops = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT)
    for signum in stops:
        signal.signal(signum, interrupt)
    code = 1
    try:
        try:
            code = work(job)
        except Interrupted:
            job.say("\nDid not finish: you stopped it.")
            code = 130
        except Exception as error:
            job.say("Did not finish. %s" % reason(error))
        finally:
            job.stopping = True
    finally:
        # Tools started from here on ignore Ctrl+C too, so a second one can't cut this short.
        for signum in stops:
            signal.signal(signum, signal.SIG_IGN)
        if not job.clean_up():
            code = code or 1
        if job.left:
            job.say("Left for you:")
            for line in job.left:
                job.say("  - " + line)
    sys.exit(code)


if __name__ == "__main__":
    main()
