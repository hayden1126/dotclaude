#!/usr/bin/env python3
"""Replace the mail key.

A starter for one admin job, run by a person in their own terminal. Fill in the part above the
"Fixed part" line, and leave the rest as it is. The example uses three invented tools: keyshop
makes keys, safebox is a password manager, deployer runs the app.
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
import datetime
import getpass
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import termios

DAYS_TO_KEEP_OLD = 14


class Stop(Exception):
    """A reason to stop that is safe to show: it never holds a key."""


class Interrupted(BaseException):
    """Ctrl+C, a closed window or a kill."""


class Step:
    """One change. `check` answers whether it is in place: asked before, so a rerun skips it, and
    again after `do`, as the read-back."""

    def __init__(self, name, check, do, undo="Nothing to undo."):
        self.name, self.check, self.do, self.undo = name, check, do, undo


class OldKey:
    def __init__(self, name, proofs, is_off, switch_off, by_hand):
        self.name, self.proofs, self.is_off = name, proofs, is_off
        self.switch_off, self.by_hand = switch_off, by_hand


class Job:
    def __init__(self):
        self.phase, self.step = "check", ""
        self.stopping = False
        self.changed = 0
        self.left = []
        self._keys = []
        self._endings = []

    def say(self, text=""):
        for key in self._keys:
            text = text.replace(key, "[key]")
        print(text, flush=True)

    def remember_key(self, value):
        """Every key goes through here, so nothing can print it or put it on a command line."""
        value = value.strip()
        if len(value) < 8:
            raise Stop("A key came back empty or too short.")
        self._keys.append(value)
        return value

    def ask_key(self, what):
        """A key that can only be made on a website: the person pastes it once, unseen."""
        termios.tcflush(sys.stdin, termios.TCIFLUSH)
        return self.remember_key(getpass.getpass("Paste %s (hidden), then Enter: " % what))

    def run(self, argv, stdin="", key=False, absent=None, env=None):
        """Run a tool and return what it printed. `key`: that is a key. `absent`: words in its
        error that mean "not there yet", and then the answer is None. Any other failure stops
        the job. Keys go in on stdin."""
        tool = argv[0]
        if any(k in part for k in self._keys for part in argv):
            raise Stop("A key was about to go on %s's command line." % tool)
        path = shutil.which(tool) if os.sep not in tool else None
        if not path:
            raise Stop("%s isn't installed, or isn't on PATH." % tool)
        done = subprocess.run([path] + argv[1:], input=stdin, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, universal_newlines=True,
                              env=dict(os.environ, **dict(env or {}, ADMIN_JOB_PHASE=self.phase,
                                                          ADMIN_JOB_STEP=self.step)))
        if done.returncode == 0:
            return self.remember_key(done.stdout) if key else done.stdout
        if absent and absent in done.stderr + done.stdout:
            return None
        why = done.stderr.strip()[-300:]
        if key or any(k in stdin for k in self._keys):
            why = "(its message is hidden, since it may hold a key)"
        raise Stop("`%s` failed with code %s: %s" % (" ".join(argv[:2]), done.returncode, why))

    def at_end(self, name, do):
        """Runs however the job ends. Register it before the thing it undoes."""
        self._endings.append((name, do))

    def folder(self):
        """A private temporary folder, removed at the end."""
        made = []
        self.at_end("remove the temporary folder", lambda: [shutil.rmtree(p) for p in made])
        made.append(tempfile.mkdtemp(prefix="admin-job-"))
        return made[0]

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
    line = error.__traceback__
    while line.tb_next:
        line = line.tb_next
    return "%s at line %d." % (type(error).__name__, line.tb_lineno)


def ask(job, question):
    # Enters that came with the paste must not count as an answer.
    termios.tcflush(sys.stdin, termios.TCIFLUSH)
    try:
        return input(question).strip()
    except EOFError:
        return "no"


def replace_old(job, old):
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
                raise Stop("%s still seems to be on. To finish: %s." % (old.name, old.by_hand))
            job.changed += 1
            job.say("  off: %s" % old.name)
            return
    else:
        job.say("The new key isn't proven to work, so the old one stays on.")
    until = datetime.date.today() + datetime.timedelta(days=DAYS_TO_KEEP_OLD)
    job.left.append("The old key still works. By %s: %s." % (until.isoformat(), old.by_hand))


def work(job):
    if os.environ.get("CLAUDECODE"):
        raise Stop("Run this in your own terminal, not through Claude.")
    if USES_KEYS and os.environ.get("TMUX"):
        raise Stop("Run this in a terminal window outside tmux.")
    if not sys.stdin.isatty():
        raise Stop("Run this in a terminal, so that it can ask you.")
    job.say(TITLE)
    checks(job)
    plan = steps(job)
    todo = [step for step in plan if not step.check()]
    old = old_key(job)
    if old and old.is_off():
        old = None
    for step in plan:
        job.say("  %s %s" % ("will do:" if step in todo else "already done:", step.name))
    if old:
        job.say("  will ask again before: switching off %s" % old.name)
    if todo:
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
    job.left.extend(left_for_you(job))
    job.say("Done: %d changed, %d already done." % (job.changed, len(plan) - len(todo)))
    return 0


def main():
    job = Job()

    def interrupt(signum, frame):
        if not job.stopping:
            job.stopping = True
            raise Interrupted()

    for signum in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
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
        for signum in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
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
