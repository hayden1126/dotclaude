"""hooks/session-title.sh in a lanes repo: a lane's title starts with `<project>/<lane id>`, the
recorded lead's with `<project>/lead`, the key `lane addr` hands out for a session on another
device; every other session, and any failure on the way, keeps today's `<dir> · ...`."""
import json
import os
import shutil
import subprocess
import sys
import unittest

TESTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(TESTS, "lanes"))
from _fixture import HOOKS, LanesRepo  # noqa: E402

URL = "https://github.com/o/dotclaude.git"


class TitleKey(LanesRepo):
    def setUp(self):
        super().setUp()
        self.new_lane("lane-x")
        cfg = os.path.join(self.tmp, "cfg", "projects", "slug")
        os.makedirs(cfg)
        self.transcript = os.path.join(cfg, "sid-1.jsonl")
        open(self.transcript, "w").close()

    def new_lane(self, lane_id):
        """`lane new` fetches origin, so it runs with the local bare origin; then origin's URL
        becomes a GitHub one, which names the project dotclaude."""
        self.git("remote", "set-url", "origin", self.origin)
        self.lane("new", lane_id)
        self.git("remote", "set-url", "origin", URL)

    def title(self, at, script=None, prompt="fix it", timeout=20):
        env = dict(self.env, CLAUDE_PROJECT_DIR=at)
        p = subprocess.run(["bash", script or os.path.join(HOOKS, "session-title.sh")],
                           input=json.dumps({"cwd": at, "transcript_path": self.transcript,
                                             "prompt": prompt}),
                           capture_output=True, text=True, env=env, timeout=timeout)
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        return json.loads(p.stdout)["hookSpecificOutput"]["sessionTitle"] if p.stdout else None

    def set_lead(self, sid):
        self.write(self.lead_path, json.dumps({"pid": os.getpid(), "procStart": 1,
                                               "sessionId": sid, "tmux": None,
                                               "at": "2026-12-08T00:00:00+00:00"}))

    def test_a_lane_title_starts_with_its_key(self):
        lane = self.lane_path("lane-x")
        self.assertEqual(self.title(lane), "dotclaude/lane-x · fix it")
        # From a subdirectory of the worktree too: the hook walks up to its .git file.
        os.makedirs(os.path.join(lane, "sub"))
        self.assertEqual(self.title(os.path.join(lane, "sub")), "dotclaude/lane-x · fix it")

    def test_the_recorded_lead_title_starts_with_project_lead(self):
        self.set_lead("sid-1")
        self.assertEqual(self.title(self.main), "dotclaude/lead · fix it")

    def device(self, body):
        """Write this machine's config (the state dir's lanes-machine.toml), as `lane init`
        would, or a broken one."""
        state = os.path.join(self.env["XDG_STATE_HOME"], "dotclaude")
        os.makedirs(state, exist_ok=True)
        self.write(os.path.join(state, "lanes-machine.toml"), body)

    def test_the_recorded_lead_key_carries_this_devices_name(self):
        # Two devices' recorded leads would both title "<project>/lead": the device tells them
        # apart, so the send rule `lane addr lead` gives picks one row.
        self.set_lead("sid-1")
        self.device('device = "pc"\ncoord-repo = "file:///x/coord.git"\n')
        self.assertEqual(self.title(self.main), "dotclaude/lead@pc · fix it")
        self.assertEqual(self.title(self.lane_path("lane-x")), "dotclaude/lane-x · fix it")
        self.device('coord-repo = "file:///x/coord.git"\n')  # no device: no coordination
        self.assertEqual(self.title(self.main), "dotclaude/lead · fix it")
        self.device('device = "pc"\n')  # no coordination repo: as coord_config, none
        self.assertEqual(self.title(self.main), "dotclaude/lead · fix it")

    def test_a_broken_machine_config_keeps_todays_title(self):
        self.set_lead("sid-1")
        for body in ('device = "PC 1"\ncoord-repo = "file:///x"\n', "device = [unclosed\n",
                     "x" * (1 << 17)):
            with self.subTest(body[:20]):
                self.device(body)
                self.assertEqual(self.title(self.main), "proj · fix it")
        self.assertEqual(self.title(self.lane_path("lane-x")), "dotclaude/lane-x · fix it")

    def test_another_main_session_keeps_its_dir_name(self):
        self.assertEqual(self.title(self.main), "proj · fix it")  # no lead record
        self.set_lead("sid-2")
        self.assertEqual(self.title(self.main), "proj · fix it")
        self.write(self.lead_path, "{not json")
        self.assertEqual(self.title(self.main), "proj · fix it")

    def test_a_main_session_that_isnt_the_lead_runs_no_git(self):
        # The hook runs on every prompt: project_name's git call waits until a lane or the
        # recorded lead is found. A git on PATH that leaves a mark shows whether it ran.
        bin_dir = os.path.join(self.tmp, "spy-bin")
        os.makedirs(bin_dir)
        mark = os.path.join(self.tmp, "git-ran")
        spy = os.path.join(bin_dir, "git")
        self.write(spy, f'#!/bin/sh\ntouch "{mark}"\nexec "{shutil.which("git")}" "$@"\n')
        os.chmod(spy, 0o755)
        self.env["PATH"] = bin_dir + os.pathsep + self.env.get("PATH", os.environ["PATH"])
        self.set_lead("sid-2")
        self.assertEqual(self.title(self.main), "proj · fix it")
        self.assertFalse(os.path.exists(mark))
        self.set_lead("sid-1")  # the spy works: the recorded lead's title makes the one call
        self.assertEqual(self.title(self.main), "dotclaude/lead · fix it")
        self.assertTrue(os.path.exists(mark))

    def test_no_base_remote_keeps_todays_title(self):
        self.set_lead("sid-1")
        self.git("remote", "remove", "origin")
        self.assertEqual(self.title(self.lane_path("lane-x")), "lane-x · fix it")
        self.assertEqual(self.title(self.main), "proj · fix it")

    def test_a_fifo_for_the_git_file_or_commondir_never_hangs_the_hook(self):
        # Both are sandbox-writable: an open() of a FIFO waits for a writer, which would hold
        # every prompt to the hook's timeout. Read as lanelib.read_head reads, they are no file.
        lane = self.lane_path("lane-x")
        gitfile = os.path.join(lane, ".git")
        with open(gitfile) as f:
            gitdir = f.read().split("gitdir:", 1)[1].strip()
        commondir = os.path.join(gitdir, "commondir")
        for path in (commondir, gitfile):
            with self.subTest(path):
                os.unlink(path)
                os.mkfifo(path)
                self.assertEqual(self.title(lane, timeout=3), "lane-x · fix it")

    def test_an_unregistered_worktree_keeps_todays_title(self):
        other = os.path.join(self.tmp, "proj-other")
        self.git("worktree", "add", "-q", "-b", "other", other)
        self.assertEqual(self.title(other), "proj-other · fix it")

    def test_a_broken_lanes_config_keeps_todays_title(self):
        self.set_lead("sid-1")
        (cfg,) = self.config_files()
        self.write(cfg, "base = [unclosed\n")
        self.assertEqual(self.title(self.lane_path("lane-x")), "lane-x · fix it")
        self.assertEqual(self.title(self.main), "proj · fix it")

    def test_without_lanelib_the_hook_keeps_todays_title(self):
        hooks = os.path.join(self.tmp, "bare", "hooks")
        os.makedirs(hooks)
        script = os.path.join(hooks, "session-title.sh")
        shutil.copy(os.path.join(HOOKS, "session-title.sh"), script)
        self.set_lead("sid-1")
        self.assertEqual(self.title(self.lane_path("lane-x"), script), "lane-x · fix it")
        self.assertEqual(self.title(self.main, script), "proj · fix it")

    def test_a_long_key_is_never_clipped_and_keeps_its_separator(self):
        # `lane addr` tells the sender to match a name starting "<key> · ": a clipped key, or
        # one with no separator after it, would never match.
        lane_id = "a" * 60
        self.new_lane(lane_id)
        title = self.title(self.lane_path(lane_id))
        self.assertTrue(title.startswith(f"dotclaude/{lane_id} · fix"), title)

    def test_dedup_skips_an_unchanged_keyed_title(self):
        with open(self.transcript, "w") as f:
            f.write(json.dumps({"type": "custom-title",
                                "customTitle": "dotclaude/lane-x · fix it"}) + "\n")
        self.assertIsNone(self.title(self.lane_path("lane-x")))


if __name__ == "__main__":
    unittest.main()
