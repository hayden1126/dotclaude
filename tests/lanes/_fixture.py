"""A throwaway lanes repo for tests: a bare origin, a clone as the main checkout, `lane init`.

No network: origin is a local bare repo, and a fake `gh` that fails sits first on PATH, so PR
state is the degraded `?` and `done` falls back to git; it answers `new`'s used-name check with
no PR. A fake `claude` sits there too, for
`lane open`, and TMUX is unset (a test that opens a window sets it and stubs tmux). HOME,
XDG_STATE_HOME, TMUX_TMPDIR and the Claude session variables point into the temp dir, so nothing
reads or writes the real machine's state.

On macOS (DARWIN) the harness runs against real processes, read through lanelib, which asks
procmac there: spawn waits for a child's environment through lanelib, make_socket binds a real
AF_UNIX socket where Linux uses mknod (macOS refuses mknod a non-root user), and test_cli's FAKE
writes procStart as Claude Code writes it there, a UTC ctime string. A test whose point needs
Linux alone (a process renaming its comm, /proc/locks, a file name that isn't UTF-8) skips
there with its reason. Each such branch reads DARWIN when it runs, so a test can flip it.

A stand-in process that lane must read (its environment, its argv) is sleeper()'s, or
tagged_sleep()'s in a shell: `sleep` on Linux, and on macOS python, since the kernel there
hides the environment of Apple's own binaries (/bin/sleep, /bin/sh) from their own user, and
procmac the argv with it, so lane reads every key unset for them (lanelib.env_hidden). Python's comm there is
`Python`, not `sleep`.
"""
import contextlib
import errno
import glob
import itertools
import json
import os
import shlex
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LANE = os.path.join(REPO, "skills", "lanes", "scripts", "lane")
HANDOFF_CHECK = os.path.join(REPO, "skills", "handoff", "scripts", "handoff-check")
HOOKS = os.path.join(REPO, "hooks")
sys.path.insert(0, os.path.join(REPO, "skills", "lanes", "scripts"))
import lanelib  # noqa: E402  (on sys.path from the line above)

DARWIN = sys.platform == "darwin"
PROCMAC = os.path.join(REPO, "skills", "lanes", "scripts", "procmac.py")
NO_UTF8_NAMES = "APFS (macOS) refuses a file name that isn't UTF-8"
NO_COMM = ("macOS has no /proc/self/comm: a process can't rename its comm, so no fake reads "
           "as a tmux server")


# Claude Code's macOS sandbox has local binding off and refuses the sysctl procmac reads the boot
# session from. A case that needs either skips there, by these probes, and runs outside it.
def _binds(family, addr):
    try:
        with socket.socket(family, socket.SOCK_STREAM) as s:
            s.bind(addr)
    except PermissionError:  # the sandbox's EPERM; any other error is the case's to fail on
        return False
    except OSError:
        return True
    finally:
        if family == socket.AF_UNIX and os.path.lexists(addr):
            os.unlink(addr)
    return True


def _unix_binds():
    if not DARWIN:
        return True  # make_socket uses mknod there
    d = tempfile.mkdtemp(dir="/tmp" if len(os.fsencode(tempfile.gettempdir())) > 64 else None)
    try:
        return _binds(socket.AF_UNIX, os.path.join(d, "s"))
    finally:
        shutil.rmtree(d, True)


def sandbox_refused(e):
    """Whether e is, or was raised from, the sandbox's EPERM on a sysctl. Any other error is
    procmac's own: a case that needs the read then runs and fails rather than skipping."""
    while e is not None:
        if isinstance(e, OSError) and e.errno == errno.EPERM:
            return True
        e = e.__cause__ or e.__context__
    return False


def _procmac_reads():
    if not DARWIN:
        return True
    try:  # the read the sandbox refuses (self_check passes there without it)
        lanelib.boot_id()
    except lanelib.CantTell as e:
        return not sandbox_refused(e)
    return True


UNIX_BIND = _unix_binds()
TCP_BIND = not DARWIN or _binds(socket.AF_INET, ("127.0.0.1", 0))
PROCMAC_READS = _procmac_reads()
NO_UNIX_BIND = "this sandbox refuses binding a Unix socket (macOS); runs outside it"
NO_TCP_BIND = "this sandbox refuses binding 127.0.0.1 (macOS); runs outside it"
NO_PROCMAC = ("lane can't read this Mac's processes here: the sandbox refuses the sysctl "
              "kern.bootsessionuuid (EPERM); runs outside it")
SANDBOX_SYSCTL = "sysctl kern.bootsessionuuid"


def stand_in_python():
    """The interpreter a stand-in runs. On macOS, Homebrew's (framework) python is a launcher
    that re-execs as Python.app's binary, a moment after its environment already reads: a
    signal or a read in that moment met the launcher (a SIGSTOP was lost there, and the stand-in
    ran on). So there the stand-in runs that binary itself. Elsewhere, and where it isn't found,
    sys.executable."""
    if DARWIN:
        app = os.path.join(sys.prefix, "Resources", "Python.app", "Contents", "MacOS", "Python")
        if os.access(app, os.X_OK):
            return app
    return sys.executable


def sleeper(secs):
    """argv of a stand-in that sleeps secs and whose environment and argv lane reads: `sleep`
    on Linux; on macOS this python, since the kernel there hides the environment of Apple's own
    binaries (/bin/sleep among them) from their own user."""
    if DARWIN:
        return [stand_in_python(), "-c", f"import time; time.sleep({secs})"]
    return ["sleep", str(secs)]


def tagged_sleep(secs, tag):
    """Shell text for a stand-in that sleeps secs with `sleep <secs>; : <tag>` in its argv, for
    a test that finds it by argv: on Linux that text itself, the sh running it the stand-in; on
    macOS an exec of sleeper() with that text as its last argument, since the sh's own argv and
    environment can't be read there (sleeper)."""
    text = f"sleep {secs}; : {tag}"
    return "exec " + shlex.join([*sleeper(secs), text]) if DARWIN else text


def end_started(tag, sessions=()):
    """SIGKILL what a test started that its own cleanups left running: each process whose argv
    holds tag (the test's temp dir, unique to it), and each member of sessions, (session id,
    start) of a leader the test started, that started no earlier than it. Neither needs the
    process's environment, which macOS may hide (sleeper). Each is killed only while its pid
    still names the process scanned (its start), and never this process or its own session.
    Known limit: a pid reused between that check and the kill is hit."""
    me, own = os.getpid(), os.getsid(0)
    for p in lanelib.scan().values():
        if p.pid == me or p.state in lanelib.EXITED:
            continue
        try:
            sid = os.getsid(p.pid)
        except OSError:
            continue
        if not (tag in " ".join(p.argv)
                or sid != own and any(sid == s and p.start >= start for s, start in sessions)):
            continue
        if lanelib.proc_start(p.pid) == p.start:
            with contextlib.suppress(OSError):
                os.kill(p.pid, signal.SIGKILL)


def make_socket(path):
    """A socket file at path, as a session's messagingSocketPath (nothing listens on it). On
    Linux mknod, which the Bash sandbox allows where socket() is refused. macOS refuses mknod a
    non-root user, so there a real AF_UNIX socket is bound in a short fresh dir (bind takes at
    most 104 bytes of path, and a test's temp dir there runs longer), closed, and renamed into
    place: a rename keeps a socket file a socket."""
    if not DARWIN:
        os.mknod(path, stat.S_IFSOCK | 0o600)
        return
    if not UNIX_BIND:
        raise unittest.SkipTest(NO_UNIX_BIND)
    base = tempfile.gettempdir()
    short = tempfile.mkdtemp(dir=base if len(os.fsencode(base)) <= 64 else "/tmp")
    try:
        bound = os.path.join(short, "s")
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.bind(bound)
        os.chmod(bound, 0o600)
        os.rename(bound, path)
    finally:
        shutil.rmtree(short, True)


def fifo_readers(case, path):
    """A FIFO at path (its dir made), watched until the test ends: each time a reader opens it,
    the time goes in the list returned, and the writer closes at once, so the reader sees an
    empty file and never hangs. An empty list at the end: nothing opened it."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    os.mkfifo(path)
    stop, opened = threading.Event(), []

    def watch():
        while not stop.is_set():
            try:
                fd = os.open(path, os.O_WRONLY | os.O_NONBLOCK)
            except OSError:  # ENXIO: no reader yet; ENOENT: gone
                time.sleep(0.005)
                continue
            opened.append(time.monotonic())
            os.close(fd)
            time.sleep(0.05)  # let that reader see EOF and close before the next open

    t = threading.Thread(target=watch, daemon=True)
    t.start()
    case.addCleanup(t.join)
    case.addCleanup(stop.set)
    return opened


def environ_ready(pid):
    """Whether pid's environment reads yet: /proc/<pid>/environ holds a byte (Linux), or
    lanelib's macOS read (procmac's KERN_PROCARGS2) gives a non-empty one."""
    if DARWIN:
        got = lanelib._mac_read("procargs", pid)
        return bool(got and got[1])
    return bool(lanelib.read_head(f"/proc/{pid}/environ", 1))


def holds_open(pid, path):
    """Whether pid holds path open: one of its /proc fd links names it (Linux), or lanelib's
    macOS read of its open files (procmac.open_paths) lists it. False when they can't be read."""
    if DARWIN:
        return path in (lanelib._mac_read("open_paths", pid) or [])
    fds = os.path.join("/proc", str(pid), "fd")
    try:
        return any(os.readlink(os.path.join(fds, f)) == path for f in os.listdir(fds))
    except OSError:
        return False


STORE_RULES = {"permissions": {"deny": ["Edit(~/.local/state/dotclaude/verified/**)"]},
               "sandbox": {"filesystem": {"denyWrite": ["~/.local/state/dotclaude/verified"]}}}


class LanesRepo(unittest.TestCase):
    """self.main is the main checkout of a lanes repo whose lanes live under self.root."""

    init_lanes = True
    # True puts the state dir where a real one lives, $HOME/.local/state/dotclaude: `lane
    # sync-main` and `lane new` (its verified store, LR7) refuse any other (their settings rules
    # are spelled for that path).
    state_in_home = True

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "home")
        fake_bin = os.path.join(self.tmp, "bin")
        os.makedirs(os.path.join(self.home, ".claude", "sessions"))
        os.makedirs(fake_bin)
        # The two rules that keep lanes out of the verified stores (setup.sh installs both),
        # without which `lane new`, `lane adopt` and `lane sync-main` refuse.
        with open(os.path.join(self.home, ".claude", "settings.json"), "w") as f:
            json.dump(STORE_RULES, f)
        with open(os.path.join(fake_bin, "gh"), "w") as f:
            # `new`'s check (`pr list --head <b> --state all`) gets FAKE_GH_NEW, `[]` when unset
            # (no PR used the name) and a failure when `fail`. A branch's merged PRs
            # (`--head <b> --state merged`) get FAKE_GH_MERGED the same way, when it is set.
            # FAKE_GH_OUT, when set, is printed as the reply to any other call (a test's canned
            # JSON). FAKE_GH_LOG, when set, gets each call's args, one line per call.
            f.write('#!/bin/sh\n'
                    'if [ -n "$FAKE_GH_LOG" ]; then echo "$*" >> "$FAKE_GH_LOG"; fi\n'
                    'case " $* " in *" --head "*" --state all "*)\n'
                    '  if [ "$FAKE_GH_NEW" = fail ]; then echo "gh: offline in tests" >&2; exit 1; fi\n'
                    '  printf "%s" "${FAKE_GH_NEW:-[]}"; exit 0;;\n'
                    '*" --head "*" --state merged "*)\n'
                    '  if [ "$FAKE_GH_MERGED" = fail ]; then echo "gh: offline in tests" >&2; exit 1; fi\n'
                    '  if [ -n "$FAKE_GH_MERGED" ]; then printf "%s" "$FAKE_GH_MERGED"; exit 0; fi;;\n'
                    'esac\n'
                    'if [ -n "$FAKE_GH_OUT" ]; then printf "%s" "$FAKE_GH_OUT"; exit 0; fi\n'
                    "echo 'gh: offline in tests' >&2\nexit 1\n")
        os.chmod(os.path.join(fake_bin, "gh"), 0o755)
        with open(os.path.join(fake_bin, "claude"), "w") as f:
            f.write("#!/bin/sh\nexit 0\n")
        os.chmod(os.path.join(fake_bin, "claude"), 0o755)
        self.fake_bin = fake_bin
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("CLAUDE", "GIT_DIR", "GIT_WORK_TREE", "SANDBOX_RUNTIME",
                                             "TMUX"))}
        state = (os.path.join(self.home, ".local", "state") if self.state_in_home
                 else os.path.join(self.tmp, "state"))
        self.env.update(HOME=self.home, XDG_STATE_HOME=state,
                        TMUX_TMPDIR=self.tmp,  # a tmux a test starts never finds the real server
                        PATH=fake_bin + os.pathsep + os.environ["PATH"],
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com",
                        GIT_CONFIG_NOSYSTEM="1",
                        # The excluded-command guard `new` and `done` load reads managed
                        # settings from here, never the machine's /etc/claude-code.
                        EXCLUDED_GUARD_MANAGED_DIR=os.path.join(self.tmp, "managed"),
                        # The suite may itself run in the Bash sandbox, whose pid 1 the CLI
                        # would read as sandboxed; its processes share one namespace, so `done`'s
                        # process check still sees them. A test hook, not a user setting.
                        _LANE_TEST_SANDBOXED="0")
        # In-process calls (a loaded `lane` script, lanelib) find the config by this too.
        env_patch = mock.patch.dict(os.environ, XDG_STATE_HOME=self.env["XDG_STATE_HOME"])
        env_patch.start()
        self.addCleanup(env_patch.stop)
        # Drop the lock holds the suite inherits: under a real `lane trial --run "pytest
        # tests/lanes"`, LANE_LOCKS_HELD names that trial's holds (machine ones keyed by the real
        # HOME's lock dir), which a test's own runs would count as theirs. The patch restores them.
        for var in ("LANE_LOCKS_HELD", "LANE_LOCKS_SHARED"):
            self.env.pop(var, None)
            os.environ.pop(var, None)
        self.origin = os.path.join(self.tmp, "origin.git")
        self.main = os.path.join(self.tmp, "proj")
        self.root = os.path.join(self.tmp, "proj-lanes")
        self.git("init", "-q", "--bare", "-b", "main", self.origin, cwd=self.tmp)
        self.git("clone", "-q", self.origin, self.main, cwd=self.tmp)
        self.git("symbolic-ref", "HEAD", "refs/heads/main")
        self.commit("README.md", "hello\n")
        self.git("push", "-q", "origin", "main")
        self.common = os.path.join(self.main, ".git")
        if self.init_lanes:
            self.lane("init", "--root", self.root, "--ports", "5191-5199", "--cap", "8")

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.main, env=self.env, check=True,
                              capture_output=True, text=True).stdout

    def commit(self, name, text, cwd=None, msg=None):
        cwd = cwd or self.main
        with open(os.path.join(cwd, name), "w") as f:
            f.write(text)
        self.git("add", name, cwd=cwd)
        self.git("commit", "-q", "-m", msg or f"add {name}", cwd=cwd)

    def run_lane(self, *args, cwd=None):
        p = subprocess.run([sys.executable, LANE, *args], cwd=cwd or self.main, env=self.env,
                           capture_output=True, text=True, timeout=60)
        if not PROCMAC_READS and SANDBOX_SYSCTL in p.stdout + p.stderr:
            self.skipTest(NO_PROCMAC)
        return p

    def _callTestMethod(self, method):
        # A case that reads processes in-process meets the same sysctl refusal as CantTell.
        # So does one that runs lane by its own Popen and asserts on what it said.
        try:
            super()._callTestMethod(method)
        except (lanelib.CantTell, AssertionError) as e:
            if PROCMAC_READS or SANDBOX_SYSCTL not in str(e):
                raise
            raise unittest.SkipTest(NO_PROCMAC) from e

    def lane(self, *args, cwd=None):
        p = self.run_lane(*args, cwd=cwd)
        self.assertEqual(p.returncode, 0, f"lane {' '.join(args)}: {p.stdout}{p.stderr}")
        return p.stdout

    def lane_path(self, lane_id):
        return os.path.join(self.root, lane_id)

    def record(self, lane_id):
        return os.path.join(self.lane_path(lane_id), ".lane", "STATUS.md")

    def lane_json(self, lane_id):
        with open(os.path.join(self.common, "lanes", lane_id, "lane.json")) as f:
            return json.load(f)

    def config_files(self):
        """The lanes configs `lane init` wrote: they live in the state dir, out of the repo,
        beside the lead records (<repo>-<hash>.lead.json), which this leaves out."""
        d = os.path.join(self.env["XDG_STATE_HOME"], "dotclaude", "lanes")
        return sorted(glob.glob(os.path.join(d, "*.toml")))

    @property
    def lead_path(self):
        """This repo's lead record (lanelib.Repo.lead_path)."""
        return lanelib.Repo(self.main, self.common).lead_path

    def lead(self):
        """The lead record as written, or None."""
        return json.loads(self.read(self.lead_path)) if os.path.exists(self.lead_path) else None

    def hook(self, script, payload):
        p = subprocess.run(["bash", os.path.join(HOOKS, script)], input=json.dumps(payload),
                           capture_output=True, text=True, env=self.env, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else None

    def stop(self, pid):
        """Stop pid as Ctrl+Z does (SIGSTOP) and wait until /proc says so. Cleanup continues it
        while its pid still names it, ahead of the cleanup that ends it."""
        start = lanelib.proc_start(pid)
        os.kill(pid, signal.SIGSTOP)
        self.addCleanup(lambda: lanelib.proc_start(pid) == start
                        and os.kill(pid, signal.SIGCONT))
        self.wait_stopped(pid, True)

    def cont(self, pid):
        """Continue a stopped pid (SIGCONT, as `fg` sends) and wait until it runs."""
        os.kill(pid, signal.SIGCONT)
        self.wait_stopped(pid, False)

    def wait_stopped(self, pid, stopped):
        deadline = time.monotonic() + 10
        while ((lanelib.proc_stat(pid) or ("", ""))[1] in lanelib.STOPPED) != stopped:
            if time.monotonic() > deadline:
                self.fail(f"{pid} never {'stopped' if stopped else 'continued'}: its stat reads "
                          f"{lanelib.proc_stat(pid)!r}")
            time.sleep(0.01)

    def write(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)

    def read(self, path):
        with open(path) as f:
            return f.read()


class LiveSessions(LanesRepo):
    """Live sessions for `lane addr` and the board's main-checkout footer. A live session is a
    session file whose pid runs with the procStart the file records (a child sleeper, started
    in the session's launch dir) and whose messagingSocketPath is a socket on disk
    (make_socket). Each child runs with this
    test's own TMUX and TMUX_PANE, never the runner's (lanelib.proc_tmux reads them from its
    environment): TMUX names a stand-in server, another sleeper, and each child gets a pane of
    its own unless told one."""

    def setUp(self):
        super().setUp()
        self.socks = os.path.join(self.tmp, "socks")
        os.makedirs(self.socks)
        self.panes = itertools.count(1)
        self.server = self.tmux_server()

    def spawn(self, argv, cwd=None, env=None, wait=False):
        """A child, killed at cleanup: exited and reaped (wait), or running with its environment
        in place. Popen returns once a vfork child execs, a moment before the kernel has set up
        the new image's environment, and /proc/<pid>/environ reads empty until then."""
        p = subprocess.Popen(argv, cwd=cwd, env=env if env is not None else self.env)
        self.addCleanup(lambda: p.poll() is None and (p.kill(), p.wait()))
        if wait:
            p.wait()
            return p.pid
        deadline = time.monotonic() + 10
        while not environ_ready(p.pid) and time.monotonic() < deadline:
            time.sleep(0.005)
        return p.pid

    def tmux_server(self, name="default"):
        """A stand-in tmux server (a running child) and the TMUX value naming it."""
        pid = self.spawn(sleeper(60), cwd=self.tmp)
        return f"{os.path.join(self.tmp, 'tmux-sock', name)},{pid},0"

    def child(self, cwd=None, done=False, pane="new", server=None):
        """A process in cwd: running (sleeper), or exited and reaped (done). pane "new" gives
        it a pane of its own on server (this test's by default), a "%N" string that pane, None
        no tmux at all."""
        env = dict(self.env)
        if pane is not None:
            env.update(TMUX=server or self.server,
                       TMUX_PANE=f"%{next(self.panes)}" if pane == "new" else pane)
        return self.spawn(sleeper(60) if not done else ["true"], cwd=cwd, env=env, wait=done)

    def session(self, at, pid=None, start=None, skew=0, sock="socket", path=None, pane="new",
                server=None, **extra):
        """A session file for pid (by default a fresh child running in at, the launch dir, on
        pane and server) whose cwd field is at unless extra overrides it. sock: "socket" makes
        one at path (by default under self.socks), "file" a regular file there, None leaves it
        missing. skew shifts the recorded procStart off the real one: the pid, reused."""
        os.makedirs(at, exist_ok=True)
        pid = pid or self.child(at, pane=pane, server=server)
        if start is None:
            start = (lanelib.proc_start(pid) or 1) + skew
        path = path or os.path.join(self.socks, f"{pid}.sock")
        if sock == "socket":
            make_socket(path)
        elif sock == "file":
            self.write(path, "")
        self.write(os.path.join(self.home, ".claude", "sessions", f"{pid}.json"),
                   json.dumps({"pid": pid, "procStart": str(start), "sessionId": f"s-{pid}",
                               "kind": "interactive", "cwd": at, "tmux": f"proj:@{pid}.%{pid}",
                               "status": "idle", "messagingSocketPath": path, **extra}))
        return "uds:" + path

    def write_lead(self, pid, start=None, sid=None, tmux=None, **extra):
        """A lead record naming pid (with its real start unless given) and tmux, as the CLI
        writes one."""
        rec = {"pid": pid, "procStart": lanelib.proc_start(pid) if start is None else start,
               "sessionId": sid or f"s-{pid}", "tmux": tmux, "at": "2026-10-14T21:05:00+00:00",
               **extra}
        self.write(self.lead_path, json.dumps(rec))

    def tmux_of(self, pane, server=None):
        """The record's tmux list for pane on server (this test's by default)."""
        sock, pid, _ = (server or self.server).rsplit(",", 2)
        return [sock, int(pid), lanelib.proc_start(int(pid)), pane]
