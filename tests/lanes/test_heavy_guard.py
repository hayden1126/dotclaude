"""The heavy-run guard: skills/lanes/scripts/heavyguard.py, run through its guard/ links as a lane
session's Bash runs it (first on PATH, LANE_GUARD naming the lanes config), plus `lane init`'s
heavy flags and the lane-identity hook line that puts the guard on PATH.

Each wrapped call here has a fake real program behind the guard dir on PATH, which prints
`REAL <name> <args>`, so a pass shows as that line and a refusal as its absence plus exit 126.
A lock is held by naming the test process (an ancestor of every run) in LANE_LOCKS_HELD, as
`lane lock` names itself; one test holds it through a real `lane lock`.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from _fixture import LanesRepo, REPO, lanelib

SCRIPTS = os.path.join(REPO, "skills", "lanes", "scripts")
GUARD_DIR = os.path.join(SCRIPTS, "guard")
sys.path.insert(0, SCRIPTS)
import heavyguard  # noqa: E402

KEY = "0123456789ab"
REAL_NAMES = ("node", "npm", "npx", "tsc", "systemd-run")
# The runs here pin PATH to the fake programs then /usr/bin:/bin, which on a Mac hold no
# timeout (Homebrew's coreutils sits in /opt/homebrew/bin) and no setsid. The host's timeout,
# else its gtimeout, found on the real PATH now, is linked as `timeout` into the fakes' dir.
HOST_TIMEOUT = shutil.which("timeout") or shutil.which("gtimeout")
SETSID = shutil.which("setsid", path=os.pathsep.join(["/usr/bin", "/bin"]))


def link_timeout(d):
    if HOST_TIMEOUT:
        os.symlink(HOST_TIMEOUT, os.path.join(d, "timeout"))


def held_entry(lock, key=KEY, pid=None):
    pid = os.getpid() if pid is None else pid
    return f"{key}/{lock}@{pid}:{lanelib.proc_start(pid) or 0}"


class Wrapped(unittest.TestCase):
    """A temp dir with a config, the fake real programs and an env whose PATH starts with the
    guard dir."""

    config = ('locks = "quiet,gate"\n'
              'heavy-quiet = "npm test|npm run build|node --test|tsc|playwright test"\n'
              'heavy-gate = "npx playwright test"\n'
              'short-run = 30\n')

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.real = os.path.join(self.tmp, "real")
        os.makedirs(self.real)
        for name in REAL_NAMES:
            self.script(os.path.join(self.real, name),
                        f'#!/bin/sh\necho "REAL {name} $*"\n')
        link_timeout(self.real)
        self.cfg = os.path.join(self.tmp, f"proj-{KEY}.toml")
        with open(self.cfg, "w") as f:
            f.write(self.config)
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("LANE_", "CLAUDE"))}
        self.env.update(PATH=os.pathsep.join([GUARD_DIR, self.real, "/usr/bin", "/bin"]),
                        LANE_GUARD=self.cfg)

    def script(self, path, body):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(body)
        os.chmod(path, 0o755)
        return path

    def run_sh(self, cmd, held=None, env=None, cwd=None):
        e = dict(self.env, **(env or {}))
        if held is not None:
            e["LANE_LOCKS_HELD"] = held
        return subprocess.run(["/bin/sh", "-c", cmd], cwd=cwd or self.tmp, env=e,
                              capture_output=True, text=True, timeout=30)

    def assertRefused(self, p, lock="quiet"):
        self.assertEqual(p.returncode, heavyguard.REFUSED, p.stdout + p.stderr)
        self.assertNotIn("REAL", p.stdout)
        self.assertIn(f"lane lock {lock} --", p.stderr)
        self.assertIn("accident stop", p.stderr)

    def assertRan(self, p, line):
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn(line, p.stdout)


class Refusals(Wrapped):
    def test_an_unlocked_heavy_run_is_refused_with_its_locked_form(self):
        p = self.run_sh("node --test")
        self.assertRefused(p)
        self.assertIn("lane lock quiet -- node --test", p.stderr)

    def test_a_light_run_passes_through(self):
        self.assertRan(self.run_sh("node -e 1"), "REAL node -e 1")
        self.assertRan(self.run_sh("npm install"), "REAL npm install")

    def test_a_locked_heavy_run_passes(self):
        self.assertRan(self.run_sh("npm test", held=held_entry("quiet")), "REAL npm test")
        self.assertRan(self.run_sh("npx playwright test", held=held_entry("gate")),
                       "REAL npx playwright test")

    def test_the_wrong_lock_or_repo_or_a_non_ancestor_holder_is_no_hold(self):
        self.assertRefused(self.run_sh("npm test", held=held_entry("gate")))
        self.assertRefused(self.run_sh("npm test", held=held_entry("quiet", key="ffffffffffff")))
        # A holder that is no ancestor: a `&` job outliving its `lane lock` inherits the name
        child = subprocess.Popen(["sleep", "30"])
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        self.assertRefused(self.run_sh("npm test", held=held_entry("quiet", pid=child.pid)))
        self.assertRefused(self.run_sh("npm test", held=f"{KEY}/quiet@notapid:1"))

    def test_shells_env_setsid_and_scripts_are_caught(self):
        script = self.script(os.path.join(self.tmp, "ci.sh"), "#!/bin/sh\nnpm run build\n")
        for cmd in ("bash -c 'npm test'", "env FOO=1 npm test", "setsid -w npm test", script):
            with self.subTest(cmd=cmd):
                if cmd.startswith("setsid") and not SETSID:
                    self.skipTest("no setsid in /usr/bin or /bin (macOS has none)")
                self.assertRefused(self.run_sh(cmd))

    def test_pattern_words_match_in_order_past_options(self):
        self.assertRefused(self.run_sh("npm --silent test"))
        self.assertRefused(self.run_sh("node --test-concurrency=1 --test"))
        self.assertRan(self.run_sh("npm install test-utils"), "REAL npm install test-utils")
        self.assertRan(self.run_sh("npm run build:watch"), "REAL npm run build:watch")

    def test_node_running_a_bin_script_is_named_by_the_script(self):
        # npm scripts put node_modules/.bin ahead of the guard dir; a shebang there runs
        # `env node <the .bin path>`, which the node wrapper names by that path's basename.
        bin_dir = os.path.join(self.tmp, "node_modules", ".bin")
        tsc = self.script(os.path.join(bin_dir, "tsc"), "console.log('tsc')\n")
        self.assertRefused(self.run_sh(f"node --max-old-space-size=4096 {tsc} -p ."))
        self.assertRefused(self.run_sh(f"node -r ./hook.js {tsc}"))
        pw = self.script(os.path.join(bin_dir, "playwright"), "#!/usr/bin/env node\n")
        self.assertRefused(self.run_sh(f"PATH={bin_dir}:$PATH; playwright test"))
        self.assertRan(self.run_sh(f"PATH={bin_dir}:$PATH; playwright --version"),
                       f"REAL node {pw} --version")

    def test_node_takes_the_first_existing_file_as_its_script(self):
        # node takes a value as the next word for options the guard doesn't list
        # (`--disable-warning X`, `--test-concurrency 1`): that value is no file, so the script
        # is still found, and a light script whose args name a pattern stays light.
        tsc = self.script(os.path.join(self.tmp, "node_modules", ".bin", "tsc"), "")
        self.assertRefused(self.run_sh(f"node --disable-warning ExperimentalWarning {tsc} -p ."))
        self.assertRefused(self.run_sh("node --test-concurrency 1 --test"))
        light = self.script(os.path.join(self.tmp, "light.js"), "")
        self.assertRan(self.run_sh(f"node {light} tsc"), f"REAL node {light} tsc")

    def test_a_named_file_under_a_short_timeout_passes(self):
        self.script(os.path.join(self.tmp, "a.test.js"), "")
        self.assertRan(self.run_sh("timeout 30 node --test a.test.js"),
                       "REAL node --test a.test.js")
        self.assertRan(self.run_sh("timeout -k 5 20s node --test a.test.js"),
                       "REAL node --test a.test.js")
        self.assertRefused(self.run_sh("timeout 300 node --test a.test.js"))
        self.assertRefused(self.run_sh("timeout 1m node --test a.test.js"))
        self.assertRefused(self.run_sh("timeout 30 node --test"))  # no file named
        self.assertRefused(self.run_sh("timeout 30 node --test missing.test.js"))
        self.assertRefused(self.run_sh("node --test a.test.js"))  # no timeout


class OutsideTheRepo(Wrapped):
    def setUp(self):
        super().setUp()
        self.main = os.path.join(self.tmp, "proj")
        os.makedirs(os.path.join(self.main, "sub"))
        with open(self.cfg, "w") as f:
            f.write(f"# lanes config, written by `lane init`; flat keys only.\n"
                    f"# repo: {self.main}/.git\nroot = \"{self.tmp}/proj-lanes\"\n"
                    + self.config)

    def test_a_run_outside_the_repo_gets_the_from_the_lane_form(self):
        p = self.run_sh("npm test")  # the temp dir: neither the main checkout nor the root
        self.assertRefused(p)
        self.assertIn(f"Run it from the lane as: lane lock quiet -- sh -c 'cd {self.tmp} && npm "
                      "test'", p.stderr)
        inside = self.run_sh("npm test", cwd=os.path.join(self.main, "sub"))
        self.assertIn("Run it as: lane lock quiet -- npm test", inside.stderr)


class Signals(Wrapped):
    def test_the_real_program_starts_with_sigpipe_at_its_default(self):
        # Python ignores SIGPIPE and SIGXFSZ, and an ignored signal survives exec.
        if os.path.isdir("/proc/self"):
            self.script(os.path.join(self.real, "node"),
                        "#!/bin/sh\ngrep ^SigIgn /proc/$$/status\n")
            line = self.run_sh("node -e 1").stdout.split()
            mask = int(line[1], 16)
            self.assertFalse(mask & (1 << 12), line)  # SIGPIPE is signal 13
            self.assertFalse(mask & (1 << 24), line)  # SIGXFSZ is signal 25
            return
        # No /proc (macOS): perl's %SIG reads a signal inherited as ignored as IGNORE.
        perl = shutil.which("perl", path=os.pathsep.join(["/usr/bin", "/bin"]))
        if not perl:
            self.skipTest("no /proc and no perl to read the signal dispositions")
        self.script(os.path.join(self.real, "node"),
                    f"#!/bin/sh\nexec {perl} -e "
                    "'print join(q( ), map { $SIG{$_} // q(DEFAULT) } qw(PIPE XFSZ))'\n")
        got = self.run_sh("node -e 1").stdout.split()
        self.assertEqual(got, ["DEFAULT", "DEFAULT"])


class NoAllowance(Wrapped):
    config = 'locks = "quiet"\nheavy-quiet = "node --test"\n'

    def test_without_short_run_a_timeout_is_no_pass(self):
        self.script(os.path.join(self.tmp, "a.test.js"), "")
        p = self.run_sh("timeout 5 node --test a.test.js")
        self.assertRefused(p)
        self.assertNotIn("timeout", p.stderr)  # no allowance to offer


class SystemdRun(Wrapped):
    def test_the_service_form_is_checked_after_its_options(self):
        p = self.run_sh("systemd-run --user -p MemoryMax=2G --unit=suite --collect --wait "
                        "--working-directory /tmp node --test")
        self.assertRefused(p)
        self.assertRefused(self.run_sh("systemd-run --user -E A=1 env B=2 nice -n 5 npm test"))
        self.assertRefused(self.run_sh("systemd-run --user -- setsid timeout 600 npm test"))

    def test_locked_or_light_service_runs_reach_the_real_systemd_run(self):
        self.assertRan(self.run_sh("systemd-run --user --wait node --test",
                                   held=held_entry("quiet")),
                       "REAL systemd-run --user --wait node --test")
        self.assertRan(self.run_sh("systemd-run --user sleep 1"),
                       "REAL systemd-run --user sleep 1")

    def test_a_short_named_run_under_systemd_run_passes(self):
        self.script(os.path.join(self.tmp, "a.test.js"), "")
        self.assertRan(self.run_sh("systemd-run --user --scope timeout 30 node --test a.test.js"),
                       "REAL systemd-run")

    @unittest.skipUnless(shutil.which("systemd-run", path="/usr/bin:/bin"), "no systemd-run")
    def test_a_scoped_run_keeps_path_so_the_node_wrapper_catches_it(self):
        # The lead measured it (2026-11-23): --scope keeps the caller's environment and PATH.
        real_sr = shutil.which("systemd-run", path="/usr/bin:/bin")
        probe = subprocess.run([real_sr, "--user", "--scope", "--quiet", "true"],
                               capture_output=True, text=True, timeout=30)
        if probe.returncode != 0:
            self.skipTest(f"no user manager to start a scope: {probe.stderr.strip()[:200]}")
        os.remove(os.path.join(self.real, "systemd-run"))  # the real one, behind the guard
        self.assertRefused(self.run_sh("systemd-run --user --scope --quiet node --test"))
        self.assertRan(self.run_sh("systemd-run --user --scope --quiet node --test",
                                   held=held_entry("quiet")), "REAL node --test")


class Chaining(Wrapped):
    def test_npx_reaches_the_shim_before_the_real_npx(self):
        shim_dir = os.path.join(self.tmp, "shim")
        self.script(os.path.join(shim_dir, "npx"),
                    f'#!/bin/sh\necho SHIM\nexec {self.real}/npx "$@"\n')
        env = {"PATH": os.pathsep.join([GUARD_DIR, shim_dir, self.real, "/usr/bin", "/bin"])}
        p = self.run_sh("npx cowsay hi", env=env)
        self.assertRan(p, "REAL npx cowsay hi")
        self.assertIn("SHIM", p.stdout)
        self.assertRefused(self.run_sh("npx playwright test", env=env), lock="gate")

    def test_npx_chains_through_the_real_dotclaude_shim(self):
        # The shim searches PATH from the start: it must skip the guard ahead of it, as the
        # guard skips copies of itself, or the two exec each other forever.
        env = {"PATH": os.pathsep.join([GUARD_DIR, os.path.join(REPO, "bin"), self.real,
                                        "/usr/bin", "/bin"])}
        self.assertRan(self.run_sh("timeout 20 npx cowsay hi", env=env), "REAL npx cowsay hi")
        p = self.run_sh("timeout 20 npx playwright test", env=env)
        self.assertRefused(p, lock="gate")
        self.assertRan(self.run_sh("timeout 20 npx playwright test", env=env,
                                   held=held_entry("gate")), "REAL npx playwright test")

    def test_a_second_guard_dir_on_path_is_skipped(self):
        # A copy from another checkout (an install hold's) must not exec this one forever.
        other = os.path.join(self.tmp, "other-guard")
        shutil.copytree(GUARD_DIR, other, symlinks=False)
        env = {"PATH": os.pathsep.join([GUARD_DIR, other, self.real, "/usr/bin", "/bin"])}
        self.assertRan(self.run_sh("node -e 1", env=env), "REAL node -e 1")

    def test_no_real_program_exits_127(self):
        p = self.run_sh("npx cowsay", env={"PATH": GUARD_DIR})
        self.assertEqual(p.returncode, 127, p.stderr)
        self.assertIn("no npx on PATH", p.stderr)


class ConfigStates(Wrapped):
    def test_no_config_passes(self):
        self.assertRan(self.run_sh("npm test", env={"LANE_GUARD": self.cfg + ".gone"}),
                       "REAL npm test")
        env = dict(self.env)
        del env["LANE_GUARD"]
        p = subprocess.run(["sh", "-c", "npm test"], cwd=self.tmp, env=env,
                           capture_output=True, text=True, timeout=30)
        self.assertRan(p, "REAL npm test")

    def test_a_malformed_config_refuses_every_guarded_run(self):
        with open(self.cfg, "w") as f:
            f.write('heavy-quiet = "npm test\n')
        p = self.run_sh("npm install")
        self.assertEqual(p.returncode, heavyguard.REFUSED, p.stderr)
        self.assertIn(self.cfg, p.stderr)
        self.assertNotIn("REAL", p.stdout)


class Parsing(unittest.TestCase):
    def test_patterns(self):
        self.assertEqual(heavyguard.parse_patterns("npm test| tsc |node  --test"),
                         [["npm", "test"], ["tsc"], ["node", "--test"]])
        for bad in ("", "npm test||tsc", "./bin/tsc", "npm\ttest\x01", "-x test"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                heavyguard.parse_patterns(bad)

    def test_timeout_seconds(self):
        f = heavyguard.timeout_seconds
        self.assertEqual(f(["timeout", "30", "node"]), 30)
        self.assertEqual(f(["timeout", "-s", "KILL", "--kill-after=3", "1.5m", "x"]), 90)
        self.assertEqual(f(["timeout", "--foreground", "2h", "x"]), 7200)
        self.assertIsNone(f(["timeout", "--help"]))
        self.assertIsNone(f(["sleep", "30"]))

    def test_systemd_run_command(self):
        f = heavyguard.systemd_command
        self.assertEqual(f(["systemd-run", "--user", "-p", "X=1", "-u", "n", "--scope", "node",
                            "--test"]), ["node", "--test"])
        self.assertEqual(f(["systemd-run", "--property=X", "--", "-weird"]), ["-weird"])
        self.assertEqual(f(["systemd-run", "--user"]), [])


class InitFlags(LanesRepo):
    def test_heavy_and_short_run_are_validated_and_written(self):
        self.lane("init", "--locks", "quiet,gate", "--heavy", "quiet:npm test|tsc",
                  "--heavy", "gate:npx playwright test", "--short-run", "30")
        cfg = lanelib.resolve(self.main).config()
        self.assertEqual((cfg["heavy-quiet"], cfg["heavy-gate"], cfg["short-run"]),
                         ("npm test|tsc", "npx playwright test", 30))
        self.lane("init", "--heavy", "gate:")
        cfg = lanelib.resolve(self.main).config()
        self.assertNotIn("heavy-gate", cfg)
        self.assertIn("heavy-quiet", cfg)
        for args in (["--heavy", "nolock:npm test"], ["--heavy", "quiet:./x"],
                     ["--heavy", "quiet"], ["--short-run", "-1"], ["--locks", "gate"]):
            with self.subTest(args=args):
                p = self.run_lane("init", *args)
                self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.lane("init", "--heavy", "", "--short-run", "0")
        cfg = lanelib.resolve(self.main).config()
        self.assertFalse([k for k in cfg if k.startswith("heavy-")])
        self.assertNotIn("short-run", cfg)

    def test_the_board_names_the_guard(self):
        self.assertNotIn("guard:", self.lane("ls"))
        self.lane("init", "--locks", "quiet", "--heavy", "quiet:npm test|tsc", "--short-run", "30")
        self.assertIn("guard: heavy runs need lock quiet for npm test, tsc; named-file runs under "
                      "timeout 30 pass", self.lane("ls"))

    def test_init_warns_of_a_heavy_lock_trials_don_t_take(self):
        p = self.run_lane("init", "--locks", "quiet,suite2", "--heavy", "quiet:npm test")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("heavy runs need lock quiet, which `lane trial` doesn't take", p.stderr)
        p = self.run_lane("init", "--trial-locks", "quiet")
        self.assertNotIn("doesn't take", p.stderr)

    def test_a_real_lane_lock_satisfies_the_guard(self):
        self.lane("init", "--locks", "quiet", "--heavy", "quiet:node --test")
        real = os.path.join(self.tmp, "real")
        os.makedirs(real)
        with open(os.path.join(real, "node"), "w") as f:
            f.write('#!/bin/sh\necho "REAL node $*"\n')
        os.chmod(os.path.join(real, "node"), 0o755)
        link_timeout(real)
        env = dict(self.env, LANE_GUARD=lanelib.resolve(self.main).config_path,
                   PATH=os.pathsep.join([GUARD_DIR, real, self.fake_bin, "/usr/bin", "/bin"]))
        lane_cli = os.path.join(SCRIPTS, "lane")
        locked = subprocess.run([sys.executable, lane_cli, "lock", "quiet", "--", "node", "--test"],
                                cwd=self.main, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(locked.returncode, 0, locked.stderr)
        self.assertIn("REAL node --test", locked.stdout)
        bare = subprocess.run(["node", "--test"], cwd=self.main, env=env,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(bare.returncode, heavyguard.REFUSED, bare.stderr)


class HookLine(LanesRepo):
    def setUp(self):
        super().setUp()
        self.lane("new", "chart-fix")
        self.env_file = os.path.join(self.tmp, "claude-env.sh")
        self.env["CLAUDE_ENV_FILE"] = self.env_file

    def start(self, cwd):
        self.hook("lane-identity.sh", {"session_id": "sess-0001", "cwd": cwd,
                                       "source": "startup", "hook_event_name": "SessionStart"})
        try:
            with open(self.env_file) as f:
                return f.read()
        except FileNotFoundError:
            return ""

    def test_only_a_lane_session_of_an_opted_in_repo_gets_the_guard(self):
        self.assertEqual(self.start(self.lane_path("chart-fix")), "")  # not opted in
        self.lane("init", "--locks", "quiet", "--heavy", "quiet:npm test")
        self.assertEqual(self.start(self.main), "")  # the main checkout never
        line = self.start(self.lane_path("chart-fix"))
        cfg = lanelib.resolve(self.main).config_path
        self.assertIn("export PATH=", line)
        self.assertIn(GUARD_DIR, line)
        self.assertIn(f"LANE_GUARD={cfg}", line)
        # Sourced, it puts the guard dir first and names the config.
        out = subprocess.run(["bash", "-c", f'. {self.env_file}; echo "$PATH|$LANE_GUARD"'],
                             env=self.env, capture_output=True, text=True).stdout.strip()
        self.assertTrue(out.startswith(GUARD_DIR + os.pathsep), out)
        self.assertTrue(out.endswith("|" + cfg), out)

    def test_it_ends_another_hook_s_unterminated_line_first(self):
        self.lane("init", "--locks", "quiet", "--heavy", "quiet:npm test")
        with open(self.env_file, "w") as f:
            f.write("export OTHER=1")
        text = self.start(self.lane_path("chart-fix"))
        self.assertTrue(text.startswith("export OTHER=1\nexport PATH="), text)

    def test_a_non_ascii_last_character_is_no_obstacle(self):
        self.lane("init", "--locks", "quiet", "--heavy", "quiet:npm test")
        with open(self.env_file, "w", encoding="utf-8") as f:
            f.write("export OTHER=caf\u00e9")
        text = self.start(self.lane_path("chart-fix"))
        self.assertTrue(text.startswith("export OTHER=caf\u00e9\nexport PATH="), text)


if __name__ == "__main__":
    unittest.main()
