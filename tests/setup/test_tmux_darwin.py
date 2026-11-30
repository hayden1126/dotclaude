"""The tmux scripts' macOS (Darwin) paths, run on Linux with fakes (stdlib only).

The bash scripts take macOS's branch on OSTYPE=darwin*, with `ps` and `stat` stubs on PATH that
answer as macOS's do (BSD stat rejects -c). Their embedded Python takes it under a `python3` stub
that sets sys.platform to "darwin" and then runs the script's code as `python3 -I -c` would. Each
script runs from a copy in a temporary repo layout, so the procmac it finds through its own path
(../skills/lanes/scripts) is a fake that answers from the JSON file $FAKE_PROCMAC and raises its
Unavailable for each read named in that file's "unavailable"; its procstart_matches is the real
one's. tmux-tab-bar is loaded as a module with DARWIN flipped and _procmac replaced. Fake pids
sit above Linux's pid_max, so no read can reach a real /proc entry by accident.

No bash 3.2 is installed here, so the bash < 4 refusal runs under dash, which has no
BASH_VERSINFO at all: that checks the refusal's syntax and its exit, not a real 3.2."""
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

import test_claude_saved as saved_tests
import test_tmux_claude_status as status_tests

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LANES = os.path.join(REPO, "skills", "lanes", "scripts")
REAL_PROCMAC = os.path.join(LANES, "procmac.py")

PANE = 5_000_100     # a pane's first process; every fake pid is above pid_max (4194304)
FG = 5_000_200       # the pane tty's foreground job
CLIENT = 5_000_300   # a `claude attach` client
START_US = 1_796_000_000_123_456

FAKE_PROCMAC = r'''"""A stand-in for skills/lanes/scripts/procmac.py: answers from $FAKE_PROCMAC."""
import importlib.util
import json
import os

_spec = importlib.util.spec_from_file_location("real_procmac", os.environ["REAL_PROCMAC"])
_real = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_real)
procstart_matches = _real.procstart_matches
ctime_start = _real.ctime_start


class Unavailable(OSError):
    pass


def _table(read):
    with open(os.environ["FAKE_PROCMAC"]) as f:
        table = json.load(f)
    if read in table.get("unavailable", []):
        raise Unavailable(5, "fake procmac: " + read)
    return table


def _read(read, pid):
    got = _table(read).get(read, {}).get(str(pid))
    return None if got is None else tuple(got)


def pids():
    return sorted(int(p) for p in _table("pids").get("pids", []))


def bsdinfo(pid):
    return _read("bsdinfo", pid)


def terminal(pid):
    return _read("terminal", pid)


def procargs(pid):
    return _read("procargs", pid)
'''

# python3 as the scripts run it (`python3 -I -c CODE ARGS...`), with sys.platform "darwin".
PYTHON_STUB = """#!/bin/sh
[ "$1" = -I ] && [ "$2" = -c ] || exec %(py)s "$@"
code=$3
shift 3
exec %(py)s -I -c 'import sys
sys.platform = "darwin"
code = sys.argv.pop(1)
exec(compile(code, "<string>", "exec"), {"__name__": "__main__"})' "$code" "$@"
""" % {"py": sys.executable}

# macOS's ps: logs its argv, prints $PS_TABLE, or fails with PS_FAIL set.
PS_STUB = """#!/bin/sh
printf 'ps %s\\n' "$*" >> "$STUB_LOG"
[ -n "${PS_FAIL:-}" ] && exit 1
printf '%s\\n' "$PS_TABLE"
"""

# BSD stat: -c is no option there; -f %m prints the mtime. The answer comes from the host's
# own stat in its own spelling (GNU's -c %Y on Linux, BSD's -f %m on a real Mac).
STAT_STUB = """#!/bin/sh
printf 'stat %%s\\n' "$*" >> "$STUB_LOG"
[ "$1" = -f ] && [ "$2" = %%m ] || exit 1
exec /usr/bin/stat %s "$3"
""" % ("-f %m" if sys.platform == "darwin" else "-c %Y")

GATE = "needs bash 5 or newer: brew install bash"


def host_bash():
    """The host's bash 5 or newer, the first on the real PATH: the scripts refuse an older one,
    and a real Mac's /bin/bash is 3.2 (Homebrew's sits in /opt/homebrew/bin)."""
    for d in os.environ.get("PATH", "").split(os.pathsep):
        path = os.path.join(d, "bash")
        if d and os.access(path, os.X_OK):
            p = subprocess.run([path, "-c", 'echo "${BASH_VERSINFO[0]}"'], capture_output=True,
                               text=True, timeout=10)
            if p.stdout.strip().isdigit() and int(p.stdout) >= 5:
                return path
    return None


def host_timeout():
    """The host's timeout, else Homebrew's gtimeout (macOS), on the real PATH: /usr/bin:/bin has
    none on a Mac, and the scripts' bounded calls run only through one."""
    return shutil.which("timeout") or shutil.which("gtimeout")


HOST_BASH, HOST_TIMEOUT = host_bash(), host_timeout()


def write_exe(path, text):
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, 0o755)


def ctime(start_us):
    spec = importlib.util.spec_from_file_location("procmac_for_darwin_tests", REAL_PROCMAC)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.ctime_start(start_us)


class Mac:
    """The temporary repo layout, the stubs and the fake procmac's table, for one test."""

    def mac_setup(self, script):
        # Resolved: a Mac's temp dir sits under /var, a link to /private/var.
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        repo = os.path.join(self.tmp, "repo")
        lanes = os.path.join(repo, "skills", "lanes", "scripts")
        os.makedirs(lanes)
        os.makedirs(os.path.join(repo, "tmux"))
        self.script = os.path.join(repo, "tmux", script)
        shutil.copy(os.path.join(REPO, "tmux", script), self.script)
        with open(os.path.join(lanes, "procmac.py"), "w") as f:
            f.write(FAKE_PROCMAC)
        os.symlink(os.path.join(LANES, "lanelib.py"), os.path.join(lanes, "lanelib.py"))
        self.stubs = os.path.join(self.tmp, "bin")
        os.makedirs(self.stubs)
        write_exe(os.path.join(self.stubs, "python3"), PYTHON_STUB)
        write_exe(os.path.join(self.stubs, "ps"), PS_STUB)
        write_exe(os.path.join(self.stubs, "stat"), STAT_STUB)
        # PATH is the stubs then /usr/bin:/bin, which on a real Mac hold bash 3.2 and no
        # timeout: the stubs dir links the host's bash 5 (`bash SCRIPT` and the stubs'
        # `#!/usr/bin/env bash` both find it) and its timeout or gtimeout, as `timeout`.
        if HOST_BASH is None or HOST_TIMEOUT is None:
            self.skipTest("needs bash 5 or newer and timeout (or gtimeout) on PATH")
        os.symlink(HOST_BASH, os.path.join(self.stubs, "bash"))
        os.symlink(HOST_TIMEOUT, os.path.join(self.stubs, "timeout"))
        self.table_path = os.path.join(self.tmp, "procmac.json")
        self.table = {"pids": [], "bsdinfo": {}, "terminal": {}, "procargs": {},
                      "unavailable": []}
        self.log = os.path.join(self.tmp, "calls.log")
        return {"PATH": self.stubs + os.pathsep + "/usr/bin:/bin", "OSTYPE": "darwin23",
                "FAKE_PROCMAC": self.table_path, "REAL_PROCMAC": REAL_PROCMAC,
                "STUB_LOG": self.log}

    def save_table(self):
        with open(self.table_path, "w") as f:
            json.dump(self.table, f)

    def proc(self, pid, comm="zsh", ppid=1, start=START_US, state="S"):
        self.table["bsdinfo"][str(pid)] = [comm, state, ppid, start]
        if pid not in self.table["pids"]:
            self.table["pids"].append(pid)


# ---- tmux-claude-status ------------------------------------------------------------------


class DarwinStatus(Mac, unittest.TestCase):
    def setUp(self):
        env = self.mac_setup("tmux-claude-status")
        local_bin = os.path.join(self.tmp, "home", ".local", "bin")
        os.makedirs(local_bin)
        for path in [os.path.join(self.stubs, n) for n in ("tmux", "pgrep")] + [
                os.path.join(local_bin, n) for n in ("claude", "delegation-ledger")]:
            write_exe(path, status_tests.STUB)
        self.run_dir = os.path.join(self.tmp, "run")
        os.mkdir(self.run_dir)
        self.state = os.path.join(self.tmp, "state")
        self.tabs = os.path.join(self.state, "dotclaude", "tabs")
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("CLAUDE", "TMUX"))}
        self.env.update(env, HOME=os.path.join(self.tmp, "home"), XDG_STATE_HOME=self.state,
                        TMUX_CLAUDE_STATUS_DIR=self.run_dir, STUB_HOSTS="", PS_TABLE="")
        self.panes = []      # (pane, window, shell, command, star)
        self.windows = {}    # window -> @claude_state

    def pane(self, pane, window, shell, command="2.1.303", state="", star=0):
        self.panes.append((pane, window, shell, command, star))
        self.windows.setdefault(window, state)

    def run_status(self, agents=(), ps=(), keep_stamp=False, **env):
        self.env["STUB_PANES"] = "\n".join(f"{p} {w} {s} {c} {star} 0 /code/x"
                                           for p, w, s, c, star in self.panes)
        self.env["STUB_WINDOWS"] = "\n".join(f"{status_tests.SERVER} {w} {s}"
                                             for w, s in self.windows.items())
        self.env["STUB_AGENTS"] = json.dumps(list(agents))
        self.env["PS_TABLE"] = "\n".join(ps)
        self.save_table()
        stamp = os.path.join(self.run_dir, f".tmux-claude-status.{os.getuid()}.stamp")
        if os.path.exists(stamp) and not keep_stamp:
            os.remove(stamp)
        if os.path.exists(self.log):
            os.remove(self.log)
        p = subprocess.run(["bash", self.script], capture_output=True, text=True, timeout=15,
                           env={**self.env, **env})
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout, "1▶")   # the delegation token is still the only output
        return p

    def calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as f:
            return f.read().splitlines()

    def writes(self):
        return [c for c in self.calls() if c.startswith("tmux set-option")]

    def test_one_ps_tells_which_version_named_panes_run_claude(self):
        self.pane("%1", "@1", PANE)          # argv[0] `claude`: its PATH link started it
        self.pane("%2", "@2", PANE + 1)      # its versioned path, under a home with a space
        self.pane("%3", "@3", PANE + 2, state="busy", star=1)   # a tool with a version name
        self.pane("%4", "@4", PANE + 3, state="wait")           # no terminal: tpgid 0
        self.run_status(ps=[f"{PANE} {FG} -zsh", f"{FG} {FG} claude",
                            f"{PANE + 1} {FG + 1} -zsh",
                            f"{FG + 1} {FG + 1} /Users/A B/.local/share/claude/versions/2.1.303",
                            f"{PANE + 2} {FG + 2} -zsh", f"{FG + 2} {FG + 2} /usr/local/bin/tool",
                            f"{PANE + 3} 0 -zsh"])
        self.assertEqual([c for c in self.calls() if c.startswith("ps ")],
                         ["ps -ww -A -o pid=,tpgid=,comm="])          # one per pass
        writes = self.writes()
        for window in ("@1", "@2"):
            self.assertIn(f"tmux set-option -w -t {window} @claude_state idle", writes)
        for window in ("@3", "@4"):
            self.assertIn(f"tmux set-option -uw -t {window} @claude_turn ; set-option -uw -t "
                          f"{window} @claude_wait_by ; set-option -uw -t {window} @claude_state",
                          writes)
        self.assertIn("tmux set-option -pu -t %3 @claude_star", writes)

    def test_a_pass_with_only_claude_names_runs_no_ps(self):
        self.pane("%1", "@1", PANE, command="claude", state="idle")
        self.run_status(ps=[f"{PANE} {FG} -zsh"])
        self.assertFalse([c for c in self.calls() if c.startswith("ps ")])

    def test_a_failed_ps_clears_nothing(self):
        self.pane("%3", "@3", PANE, state="busy", star=1)
        for env in ({"PS_FAIL": "1"}, {}):          # a failed ps, then one that lists nothing
            with self.subTest(env=env):
                self.run_status(ps=[], **env)
                self.assertEqual(self.writes(), [])
                self.assertTrue([c for c in self.calls() if c.startswith("ps ")])

    def test_the_rate_limit_reads_bsd_stat(self):
        self.pane("%1", "@1", PANE, command="claude", state="idle")
        self.run_status()
        self.run_status(keep_stamp=True)            # under 3 s later: the cache, nothing else
        calls = self.calls()
        stamp = os.path.join(self.run_dir, f".tmux-claude-status.{os.getuid()}.stamp")
        self.assertIn(f"stat -f %m {stamp}", calls)
        self.assertFalse([c for c in calls if c.startswith("tmux ")])

    def test_a_session_finds_its_pane_up_procmacs_parents(self):
        self.pane("%1", "@1", PANE)
        self.proc(CLIENT, comm="2.1.303", ppid=FG)
        self.proc(FG, comm="zsh", ppid=PANE)
        self.run_status(agents=[{"pid": CLIENT, "kind": "interactive", "status": "busy",
                                 "sessionId": "s1"}],
                        ps=[f"{PANE} {FG} -zsh", f"{FG} {FG} claude"])
        self.assertIn("tmux set-option -w -t @1 @claude_state busy", self.writes())

    def test_procmac_unavailable_leaves_the_map_and_glyphs(self):
        self.pane("%1", "@1", PANE)
        os.makedirs(os.path.dirname(self.tabs))
        old = f"server {status_tests.SERVER}\nsess1234 %9 @9\n"
        with open(self.tabs, "w") as f:
            f.write(old)
        self.table["unavailable"] = ["bsdinfo"]
        self.run_status(agents=[{"pid": CLIENT, "kind": "interactive", "status": "busy",
                                 "sessionId": "s1"}],
                        ps=[f"{PANE} {FG} -zsh", f"{FG} {FG} claude"])
        self.assertEqual([w for w in self.writes() if "@claude_state" in w], [])
        with open(self.tabs) as f:
            self.assertEqual(f.read(), old)
        self.assertTrue(os.path.exists(os.path.join(
            self.run_dir, f".tmux-claude-status.{os.getuid()}.fail")))   # backs off, as bad JSON


# ---- claude-saved ------------------------------------------------------------------------


class DarwinSaved(Mac, unittest.TestCase):
    def setUp(self):
        env = self.mac_setup("claude-saved")
        write_exe(os.path.join(self.stubs, "tmux"), saved_tests.STUB)
        write_exe(os.path.join(self.stubs, "claude"), saved_tests.CLAUDE_STUB)
        self.home = os.path.join(self.tmp, "home")
        self.sessions = os.path.join(self.home, ".claude", "sessions")
        os.makedirs(self.sessions)
        self.state = os.path.join(self.tmp, "state", "dotclaude")
        self.store = os.path.join(self.state, "saved")
        self.reg = os.path.join(self.state, "open-sessions")
        os.makedirs(self.reg)
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("CLAUDE", "TMUX"))}
        self.env.update(env, HOME=self.home, XDG_STATE_HOME=os.path.join(self.tmp, "state"),
                        STUB_START=str(saved_tests.START), STUB_PID=str(saved_tests.PID),
                        STUB_SOCKET=saved_tests.SOCKET, STUB_TITLE="[repo1] chat",
                        STUB_CLIENT=saved_tests.CLIENT, STUB_CLIENT_PANE="%4",
                        STUB_HEIGHT="50", STUB_WIDTH="200", STUB_STATE="idle",
                        STUB_COMMAND="2.1.303", STUB_PANE_PID=str(PANE))
        # This test's own pid stands in for the claude in pane %4 (alive() signals it).
        self.claude = os.getpid()
        self.proc(self.claude, comm="2.1.303", ppid=PANE)
        self.n = 0

    def sid(self, n):
        return saved_tests.sid(n)

    def cwd(self, n):
        path = os.path.join(self.tmp, "code", f"repo{n}")
        os.makedirs(path, exist_ok=True)
        return path

    def transcript(self, n):
        path = os.path.join(self.home, ".claude", "projects", f"-code-repo{n}",
                            f"{self.sid(n)}.jsonl")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("{}\n")
        return path

    def session(self, n, kind="interactive", proc_start=None, **extra):
        """Claude's own sessions file for session n: interactive in pane %4, or bg."""
        self.n += 1
        e = {"pid": self.claude, "sessionId": self.sid(n), "cwd": self.cwd(n), "kind": kind,
             "status": "idle", "updatedAt": self.n, **extra}
        if kind == "interactive":
            e["tmux"] = "main:@1.%4"
        if proc_start is not None:
            e["procStart"] = proc_start
        with open(os.path.join(self.sessions, f"{self.n}.json"), "w") as f:
            json.dump(e, f)

    def registered(self, n, pane="%4", attach=False):
        e = {"session_id": self.sid(n), "cwd": self.cwd(n), "transcript_path": "",
             "pane": pane, "window_index": 1, "socket": saved_tests.SOCKET,
             "server_start": saved_tests.START, "server_pid": saved_tests.PID,
             "ts": time.time()}  # wall clock
        if attach:
            e |= {"attach": True, "job_id": self.sid(n)[:8]}
        with open(os.path.join(self.reg, self.sid(n) + ".json"), "w") as f:
            json.dump(e, f)

    def run_saved(self, *args, stdin=""):
        self.save_table()
        if os.path.exists(self.log):
            os.remove(self.log)
        p = subprocess.run(["bash", self.script, *args], input=stdin, capture_output=True,
                           text=True, timeout=20, env=self.env)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p

    def calls(self, *prefix):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as f:
            argvs = [line.split("\x1f") for line in f.read().splitlines()]
        return [a for a in argvs if a[:len(prefix)] == list(prefix)]

    def messages(self):
        return [a[-1] for a in self.calls("tmux", "display-message")]

    def starred(self):
        path = os.path.join(self.store, self.sid(1) + ".json")
        if not os.path.exists(path):
            return None
        with open(path) as f:
            return json.load(f)["starred"]

    def test_star_finds_the_chat_through_procmac(self):
        self.transcript(1)
        self.session(1, proc_start=ctime(START_US))
        self.run_saved("star", "%4")
        self.assertTrue(self.starred())
        self.assertIn(["tmux", "set", "-p", "-t", "%4", "@claude_star", "1"], self.calls("tmux"))

    def test_a_procstart_of_another_process_is_not_the_chat(self):
        self.transcript(1)
        self.session(1, proc_start=ctime(START_US + 5_000_000))   # a reused pid
        self.run_saved("star", "%4")
        self.assertIsNone(self.starred())
        self.assertIn("claude-saved: no Claude session found in this tab", self.messages())

    def test_a_session_outside_the_pane_is_not_its_chat(self):
        self.transcript(1)
        self.proc(self.claude, comm="2.1.303", ppid=PANE + 7)
        self.session(1, proc_start=ctime(START_US))
        self.run_saved("star", "%4")
        self.assertIsNone(self.starred())

    def test_star_changes_nothing_when_procmac_cannot_tell(self):
        self.transcript(1)
        self.session(1, proc_start=ctime(START_US))
        self.table["unavailable"] = ["bsdinfo"]
        self.run_saved("star", "%4")
        self.assertIsNone(self.starred())
        self.assertEqual(self.calls("tmux", "set"), [])

    def test_a_version_named_pane_runs_claude_by_its_foreground_argv0(self):
        self.transcript(1)
        self.registered(1)
        self.table["terminal"][str(PANE)] = [16_777_216, PANE, FG]
        for argv0, runs in (("claude", True), ("/Users/u/.local/share/claude/versions/2.1.303",
                                               True), ("/usr/local/bin/tool", False)):
            with self.subTest(argv0=argv0):
                self.table["procargs"][str(FG)] = [[argv0], {}]
                shutil.rmtree(self.store, ignore_errors=True)
                self.run_saved("star", "%4")
                self.assertEqual(self.starred(), True if runs else None)

    def test_open_refuses_when_procmac_cannot_tell(self):
        self.session(1, proc_start=ctime(START_US))
        os.makedirs(self.store)
        with open(os.path.join(self.store, self.sid(1) + ".json"), "w") as f:
            json.dump({"session_id": self.sid(1), "cwd": self.cwd(1), "title": "chat",
                       "transcript_path": self.transcript(1), "starred": False,
                       "shelved": True, "saved_at": time.time() - 60,  # wall clock
                       "tab": None}, f)
        self.env["STUB_PANES"] = f"$1 @1 %4 {PANE} 2.1.303\\n"
        self.run_saved("open", self.sid(1))
        self.assertIn(["tmux", "select-pane", "-t", "%4"], self.calls("tmux"))   # control
        self.table["unavailable"] = ["bsdinfo"]
        self.run_saved("open", self.sid(1))
        self.assertIn("claude-saved: can't read the running processes; nothing opened",
                      self.messages())
        self.assertEqual(self.calls("tmux", "new-window"), [])
        self.assertEqual(self.calls("tmux", "select-pane"), [])

    def track(self):
        self.env["STUB_PANES"] = (f"{saved_tests.START} {saved_tests.PID} %7 {PANE} 3 "
                                  f"{saved_tests.SOCKET}\\n")
        self.run_saved("track")

    def test_track_records_an_attach_client_found_through_procmac(self):
        t = self.transcript(1)
        self.session(1, kind="bg", jobId=self.sid(1)[:8])
        self.proc(CLIENT, comm="2.1.303", ppid=PANE)
        self.table["procargs"][str(CLIENT)] = [
            ["/Users/u/.local/share/claude/versions/2.1.303", "attach", self.sid(1)[:8]], {}]
        self.track()
        with open(os.path.join(self.reg, self.sid(1) + ".json")) as f:
            e = json.load(f)
        self.assertEqual((e["pane"], e["attach"], e["transcript_path"]), ("%7", True, t))

    def test_track_sweeps_nothing_when_procmac_cannot_tell(self):
        self.transcript(1)
        self.session(2, kind="bg", jobId=self.sid(2)[:8])   # a bg session, so clients() runs
        path = os.path.join(self.reg, self.sid(1) + ".json")
        for unavailable, kept in ((["pids"], True), (["procargs"], True), ([], False)):
            with self.subTest(unavailable=unavailable):
                self.registered(1, pane="%7", attach=True)   # no client shows it any more
                self.table["unavailable"] = unavailable
                self.table["pids"] = [CLIENT]
                self.track()
                self.assertEqual(os.path.exists(path), kept)


# ---- tmux-tab-bar ------------------------------------------------------------------------


def load_tab_bar():
    path = os.path.join(REPO, "tmux", "tmux-tab-bar")
    loader = importlib.machinery.SourceFileLoader("tmux_tab_bar_darwin", path)
    spec = importlib.util.spec_from_loader("tmux_tab_bar_darwin", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


tb = load_tab_bar()


class FakeUnavailable(OSError):
    pass


class DarwinTabBar(unittest.TestCase):
    def mac(self, info=None, raises=False):
        def bsdinfo(pid):
            self.asked.append(pid)
            if raises:
                raise FakeUnavailable(5, "fake")
            return info
        self.asked = []
        pm = types.SimpleNamespace(bsdinfo=bsdinfo, Unavailable=FakeUnavailable)
        patches = [mock.patch.object(tb, "DARWIN", True),
                   mock.patch.object(tb, "_procmac", lambda: pm)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_the_server_start_is_procmacs_start_in_microseconds(self):
        self.mac(("tmux", "S", 1, START_US))
        self.assertEqual(tb.proc_start(42), START_US)
        self.assertEqual(tb.this_server("/s,42,0"), ("/s", 42, START_US))
        self.assertEqual(self.asked, [42, 42])

    def test_no_start_when_procmac_cannot_tell_or_the_server_is_gone(self):
        for kwargs in ({"raises": True}, {"info": None}):
            with self.subTest(**kwargs):
                self.mac(**kwargs)
                self.assertIsNone(tb.proc_start(42))
                self.assertIsNone(tb.this_server("/s,42,0"))

    def test_no_start_when_procmac_wont_import(self):
        with mock.patch.object(tb, "DARWIN", True), \
                mock.patch.object(tb, "_procmac", lambda: None):
            self.assertIsNone(tb.this_server("/s,42,0"))

    def test_a_pid_libproc_cant_take_asks_nothing(self):
        self.mac(("tmux", "S", 1, START_US))
        for pid in (0, 2 ** 31):
            self.assertIsNone(tb.proc_start(pid))
        self.assertEqual(self.asked, [])

    def test_a_fake_proc_tree_still_reads_its_stat(self):
        self.mac(("tmux", "S", 1, START_US))
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "42"))
            rest = ["S"] + [str(i) for i in range(4, 22)] + ["987654", "0", "0"]
            with open(os.path.join(tmp, "42", "stat"), "w") as f:
                f.write("42 (a) " + " ".join(rest) + "\n")
            self.assertEqual(tb.proc_start(42, tmp), 987654)
        self.assertEqual(self.asked, [])

    def test_procmac_is_found_from_the_scripts_real_path(self):
        with mock.patch.object(tb, "_PROCMAC", None), mock.patch.object(sys, "path",
                                                                       list(sys.path)), \
                mock.patch.dict(sys.modules):
            sys.modules.pop("procmac", None)
            pm = tb._procmac()
        self.assertEqual(os.path.realpath(pm.__file__), os.path.realpath(REAL_PROCMAC))


# ---- every script: the bash < 4 refusal and the timeout fallback -------------------------


SCRIPTS = {"tmux-claude-status": 0, "claude-saved": 0, "claude-restore": 1, "pass-last": 1}


class Portable(unittest.TestCase):
    def test_bash_before_4_is_refused_first(self):
        for name in SCRIPTS:
            with open(os.path.join(REPO, "tmux", name)) as f:
                code = [line for line in f.read().splitlines()[1:]
                        if line.strip() and not line.startswith("#")]
            with self.subTest(name=name):
                self.assertEqual(code[0], 'if [ "${BASH_VERSINFO:-0}" -lt 5 ]; then')
                self.assertEqual(code[1], f'  echo "{name}: {GATE}" >&2')

    @unittest.skipUnless(shutil.which("dash"), "no dash to stand in for an old shell")
    def test_the_refusal_runs_in_a_shell_without_bash_4(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = os.path.join(tmp, "log")
            stub = os.path.join(tmp, "tmux")
            write_exe(stub, "#!/bin/sh\necho tmux >> %s\n" % log)
            for name, rc in SCRIPTS.items():
                with self.subTest(name=name):
                    p = subprocess.run(["dash", os.path.join(REPO, "tmux", name)],
                                       capture_output=True, text=True, timeout=10, cwd=tmp,
                                       env={"PATH": tmp + ":/usr/bin:/bin", "HOME": tmp})
                    self.assertEqual((p.returncode, p.stdout, p.stderr),
                                     (rc, "", f"{name}: {GATE}\n"))
            self.assertFalse(os.path.exists(log))   # nothing ran past the refusal

    def test_timeout_falls_back_to_gtimeout(self):
        for name in ("tmux-claude-status", "claude-saved", "claude-restore"):
            with open(os.path.join(REPO, "tmux", name)) as f:
                text = f.read()
            with self.subTest(name=name):
                self.assertFalse(re.search(r"(^|[\s;&|(])timeout \d", text, re.M),
                                 "a bare timeout call is left")
                lines = [line for line in text.splitlines() if line.startswith("tmo=")]
                self.assertEqual(lines, [
                    "tmo=$(command -v timeout || command -v gtimeout) || tmo=timeout"])
                with tempfile.TemporaryDirectory() as tmp:
                    for tools, want in (({"gtimeout"}, "gtimeout"),
                                        ({"timeout", "gtimeout"}, "timeout"), (set(), None)):
                        d = os.path.join(tmp, "-".join(sorted(tools)) or "none")
                        os.makedirs(d)
                        for tool in tools:
                            write_exe(os.path.join(d, tool), "#!/bin/sh\n")
                        p = subprocess.run([shutil.which("bash"), "-c",
                                            lines[0] + '; printf %s "$tmo"'],
                                           capture_output=True, text=True, timeout=10,
                                           env={"PATH": d})
                        self.assertEqual(p.stdout, os.path.join(d, want) if want else "timeout")


if __name__ == "__main__":
    unittest.main()
