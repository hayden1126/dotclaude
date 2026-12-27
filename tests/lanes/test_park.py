"""skills/lanes/scripts/lane park: a finished lane's sessions end and its cap slot frees, its
worktree, branch, record and claims kept; `lane open` unparks it, at most one lane over the cap."""
import argparse
import datetime
import fcntl
import glob
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import time
import unittest
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from unittest import mock

import test_cli  # by module: a class imported by name would have its tests collected here too
import _fixture
from _fixture import LANE

import lanelib  # on sys.path through _fixture


def stamp(at):
    """A transcript timestamp at seconds from now. Each row also keeps its `_at`, so after_pass
    stamps it again once the record is written: a row is built before ready() runs, which can
    take seconds on a loaded machine (review round 5)."""
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() + at))  # wall clock


def turn(text, kind="human", at=5):
    """A transcript's input record (lanelib.turn_kind), after the record's write by default."""
    when = stamp(at)
    return {"type": "user", "origin": {"kind": kind}, "timestamp": when, "_at": at,
            "message": {"role": "user", "content": text}}


def approved(plan="# Plan: merge main, then trial", at=5):
    """Hayden's approval of a plan (ExitPlanMode's result), after the record's write."""
    when = stamp(at)
    return {"type": "user", "timestamp": when, "_at": at,
            "toolUseResult": {"plan": plan, "filePath": "/p"},
            "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "toolu_1", "content": "approved"}]}}


def plan_start(at=5):
    """A plan a hook started: approved's row, but for who decided."""
    return dict(approved(at=at), permissionDecision={"decision": "accept", "source": "hook",
                                                     "reasonType": "hook",
                                                     "reasonCode": "unknown"})


def said(text, at=5):
    """A transcript's reply record (lanelib.reply_text), after the record's write by default."""
    when = stamp(at)
    return {"type": "assistant", "timestamp": when, "_at": at,
            "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}}


class ParkBase(test_cli.Fakes):
    """Fakes' lane chart-fix, with gh answering `[]` (no PR) so the board's handoff? can clear."""

    def setUp(self):
        super().setUp()
        self.env["FAKE_GH_OUT"] = "[]"

    def ready(self, push=True):
        """A lane park passes: a commit (pushed to origin by default), then the record's handoff
        written after it."""
        self.commit("chart.txt", "axis\n", cwd=self.path)
        if push:
            self.git("push", "-q", "origin", "chart-fix", cwd=self.path)
        self.hand_off()

    def after_pass(self, *rows, sid="sess-after-pass", **extra):
        """The record handed off, then a live session started after it (a /pass's respawn), its
        transcript holding rows. Its session file's start is now: after the record's write."""
        self.ready()
        (claude,) = self.claude(sid)
        if extra:
            self.session_file(claude, sid, **extra)
        path = os.path.join(self.home, ".claude", "projects", "-proj-lanes-chart-fix",
                            f"{sid}.jsonl")
        rows = [dict({k: v for k, v in r.items() if k != "_at"}, timestamp=stamp(r["_at"]))
                for r in rows]  # stamped from now: the record was just written
        self.write(path, "".join(json.dumps(r) + "\n" for r in rows))
        return claude

    def flag_glob(self, lane_id="chart-fix"):
        """The glob of a lane's parked flag (Repo.parked_path) in the temp state dir."""
        return os.path.join(self.env["XDG_STATE_HOME"], "dotclaude", "lanes", "*.parked", f"{lane_id}.json")

    def proof(self):
        return os.path.join(self.env["XDG_STATE_HOME"], "dotclaude", "lanes", "*.closing", "chart-fix.json")

    def flag(self, lane_id="chart-fix", **over):
        """Write a lane's parked flag as `lane park` does; over replaces its fields."""
        rec = self.lane_json(lane_id)
        cfg = os.path.splitext(self.config_files()[0])[0]
        self.write(os.path.join(cfg + ".parked", f"{lane_id}.json"), json.dumps(dict(
            {"lane": lane_id, "created": rec.get("created"), "path": rec["path"],
             "parked": "2026-10-29T10:00:00+00:00"}, **over)))

    def row(self, lane_id="chart-fix"):
        return {r["id"]: r for r in json.loads(self.lane("ls", "--json"))}[lane_id]

    def assertParked(self, out):
        self.assertIn("lane chart-fix parked: worktree, branch, record and claims kept; "
                      "`lane open chart-fix` unparks it", out)
        (flag,) = glob.glob(self.flag_glob())
        rec = json.loads(self.read(flag))
        self.assertEqual((rec["lane"], rec["created"], rec["path"]),
                         ("chart-fix", self.lane_json("chart-fix")["created"], self.path))
        self.assertIsNotNone(lanelib.parse_iso(rec["parked"]))
        self.assertEqual(glob.glob(self.proof()), [])  # a completed park deletes its proof
        self.assertTrue(os.path.isdir(self.path))
        self.assertEqual(self.lane_json("chart-fix")["state"], "active")

    def assertRefusedUntouched(self, p, *pids):
        """A refusal before any signal: exit 1, each pid running, nothing signalled, no flag and
        no proof written, the lane as it was."""
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        for pid in pids:
            self.assertTrue(self.alive(pid), pid)
        self.assertEqual(self.signals(), [])
        self.assertNotIn("ended", p.stdout)
        self.assertEqual(glob.glob(self.flag_glob()), [])
        self.assertEqual(glob.glob(self.proof()), [])
        self.assertTrue(os.path.isdir(self.path))


class Park(ParkBase):
    def test_park_ends_the_session_and_keeps_everything_else(self):
        self.ready()
        self.lane("claim", "42", cwd=self.path)
        self.write(self.record("chart-fix"), self.read(self.record("chart-fix")).replace(
            "## Next\n", "## Next\n- #42 is done.\n"))
        (claude,) = self.claude()
        out = self.lane("park", "chart-fix")
        self.assertIn(f"ended {claude} {self.comms[claude]} (lane session {self.SID})", out)
        self.assertEqual(self.signals(), [(claude, "SIGTERM")])
        self.assertParked(out)
        self.assertEqual(self.lane_json("chart-fix")["claims"], ["#42"])
        self.assertIn("chart-fix", self.git("branch", "--list", "chart-fix"))
        # The board: parked, never orphan, and the slot it gave up.
        row = self.row()
        self.assertIn("parked", row["flags"])
        self.assertNotIn("orphan", row["flags"])
        self.assertIsNotNone(lanelib.parse_iso(row["parked"]))
        self.assertIn("cap: 0 of 8 slots held (1 parked)", self.lane("ls"))
        # Parked with no session: nothing to do.
        p = self.run_lane("park", "chart-fix")
        self.assertEqual(p.returncode, 1)
        self.assertIn("lane chart-fix is already parked", p.stderr)

    def test_park_ends_a_pane_shell_by_sighup(self):
        self.ready()
        pids = self.start(self.fake(self.tmp, comm="tmux: server", children=[
            self.fake(self.path, ignore=["SIGTERM"], children=[self.fake(self.path)])]))
        server, shell, claude = pids
        self.session_file(claude)
        out = self.lane("park", "chart-fix")
        self.assertEqual(self.signals(), [(claude, "SIGTERM"), (shell, "SIGHUP")])
        self.assertTrue(self.alive(server))
        self.assertParked(out)

    def test_park_stops_a_background_job_and_ends_its_parked_host(self):
        self.ready()
        log = self.fake_claude_stop()
        host = self.parked_host()
        pty, job = self.bg_job()
        out = self.lane("park", "chart-fix")
        self.assertEqual(self.read(log), f"stop {self.BG_JOB}\n")
        self.assertIn((host, "SIGTERM"), self.signals())
        for pid in (host, pty, job):
            self.assertTrue(self.gone(pid), pid)
        self.assertParked(out)

    def test_park_refuses_a_busy_background_job(self):
        self.ready()
        log = self.fake_claude_stop()
        host = self.parked_host(status="idle")
        pty, job = self.bg_job(status="busy")
        p = self.run_lane("park", "chart-fix")
        self.assertIn(f"lane chart-fix's background session {self.BG_SID} is busy", p.stderr)
        self.assertRefusedUntouched(p, host, pty, job)
        self.assertFalse(os.path.exists(log))

    def test_a_lane_with_nothing_running_parks(self):
        self.ready()
        self.assertParked(self.lane("park", "chart-fix"))

    def test_an_open_pr_at_head_counts_as_pushed(self):
        self.ready(push=False)
        head = self.git("rev-parse", "HEAD", cwd=self.path).strip()
        self.env["FAKE_GH_OUT"] = json.dumps([{"number": 9, "state": "OPEN",
                                               "headRefName": "chart-fix", "headRefOid": head}])
        self.assertParked(self.lane("park", "chart-fix"))

    def test_a_park_refused_after_its_signals_keeps_the_proof_and_a_rerun_parks(self):
        # A process that starts in the lane mid-park (an `open`, a job the session leaves) shows
        # up in the final look: the park refuses, and the lane stays unparked.
        self.ready()
        stray = os.path.join(self.tmp, "stray.pid")
        (claude,) = self.claude(on_term=[["sh", "-c", f"cd {shlex.quote(self.path)} && "
                                                      f"(sleep 30 >/dev/null 2>&1 & echo $! > {stray})"], ""])
        p = self.run_lane("park", "chart-fix")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn(f"ended {claude}", p.stdout, p.stderr)
        self.assertIn("rerun `lane park chart-fix`", p.stderr)
        self.assertNotIn("lane done", p.stderr)
        self.assertEqual(glob.glob(self.flag_glob()), [])
        self.assertEqual(len(glob.glob(self.proof())), 1)
        self.assertEqual(self.lane_json("chart-fix")["state"], "active")  # never closing
        pid = int(self.read(stray))
        os.kill(pid, signal.SIGKILL)
        deadline = time.monotonic() + 5
        while ((st := lanelib.proc_stat(pid)) and st[1] not in lanelib.EXITED
               and time.monotonic() < deadline):
            time.sleep(0.05)
        self.assertParked(self.lane("park", "chart-fix"))

    def test_done_removes_the_parked_flag(self):
        self.flag()
        self.lane("done", "chart-fix", "--abandon")
        self.assertEqual(glob.glob(self.flag_glob()), [])


    def test_done_removes_the_private_fix_flag(self):
        cfg = os.path.splitext(self.config_files()[0])[0]
        flag = os.path.join(cfg + ".private-fix", "chart-fix.json")
        self.write(flag, json.dumps({"id": "chart-fix"}))
        self.lane("done", "chart-fix", "--abandon")
        self.assertFalse(os.path.exists(flag))

class ParkedBoard(ParkBase):
    def test_a_parked_lane_still_shows_main_touched(self):
        # No session reads a message to a parked lane, so the board is what the lead reads.
        self.commit("chart.txt", "axis\n", cwd=self.path)
        self.flag()
        self.commit("chart.txt", "main\n")
        self.git("push", "-q", "origin", "main")
        flags = self.row()["flags"]
        self.assertIn("parked", flags)
        self.assertIn("main-touched", flags)
        # It waits for its turn (Hayden's pick), so the line says so.
        self.assertIn("main: changed chart.txt, which lane chart-fix changes too: merge "
                      "origin/main at its turn", self.lane("ls").splitlines())


class ParkRefusals(ParkBase):
    """Each refusal comes before any signal: nothing is signalled and no flag is written."""

    def test_a_dirty_tree(self):
        self.ready()
        (claude,) = self.claude()
        self.write(os.path.join(self.path, "notes.txt"), "draft\n")
        p = self.run_lane("park", "chart-fix")
        self.assertIn("uncommitted or untracked files (notes.txt)", p.stderr)
        self.assertIn("rerun `lane park chart-fix`", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_no_remote_branch(self):
        self.ready(push=False)
        (claude,) = self.claude()
        p = self.run_lane("park", "chart-fix")
        self.assertIn("is not on origin/chart-fix", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_a_remote_branch_behind_head(self):
        self.ready()
        self.commit("more.txt", "x\n", cwd=self.path)
        self.hand_off()
        (claude,) = self.claude()
        p = self.run_lane("park", "chart-fix")
        self.assertIn("is not on origin/chart-fix", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_an_open_pr_behind_head(self):
        self.ready(push=False)
        old = self.git("rev-parse", "HEAD", cwd=self.path).strip()
        self.commit("more.txt", "x\n", cwd=self.path)
        self.hand_off()
        self.env["FAKE_GH_OUT"] = json.dumps([{"number": 9, "state": "OPEN",
                                               "headRefName": "chart-fix", "headRefOid": old}])
        (claude,) = self.claude()
        p = self.run_lane("park", "chart-fix")
        self.assertIn(f"open PR #9 is at {old[:12]}, which differs from its HEAD", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_a_failing_handoff_check(self):
        self.commit("chart.txt", "axis\n", cwd=self.path)
        self.git("push", "-q", "origin", "chart-fix", cwd=self.path)
        (claude,) = self.claude()  # the seeded record's Next is still empty
        p = self.run_lane("park", "chart-fix")
        self.assertIn("lane chart-fix's handoff is incomplete, so nothing was signalled", p.stderr)
        self.assertIn("## Next", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_a_lane_parks_right_after_a_pass(self):
        # A /pass carried the handoff: the new session's only input is its launch prompt.
        launch = lanelib.resume_text(".lane/STATUS.md", True, False)
        self.after_pass(turn(launch), said("Plan: merge main, then run the trial."))
        self.assertParked(self.lane("park", "chart-fix"))

    def test_a_lane_just_opened_parks(self):
        self.after_pass(turn(lanelib.open_prompt(self.lane_json("chart-fix"))))
        self.assertParked(self.lane("park", "chart-fix"))

    def test_launch_prompts_are_what_open_and_pass_send(self):
        # park matches them exactly, so each sender's own output must be in the set.
        prompts = lanelib.launch_prompts(self.lane_json("chart-fix"))
        self.assertIn(shlex.split(self.lane("open", "chart-fix", "--print").strip())[-1], prompts)
        loader = SourceFileLoader("pass_respawn", os.path.join(
            _fixture.REPO, "skills", "pass", "scripts", "pass-respawn"))
        respawn = module_from_spec(spec_from_loader("pass_respawn", loader))
        loader.exec_module(respawn)
        for approved in (False, True):
            self.assertIn(respawn.resume_prompt(".lane/STATUS.md", True, approved, False), prompts)

    def test_a_new_session_with_no_input_yet_parks(self):
        self.after_pass()  # Claude Code writes no transcript before the first input
        self.assertParked(self.lane("park", "chart-fix"))

    def more_input_refuses(self, extra):
        # Review round 2, finding 1: Hayden or the lead spoke to it, and the record is older.
        launch = lanelib.resume_text(".lane/STATUS.md", True, True)
        claude = self.after_pass(turn(launch), said("Merging main."), extra)
        p = self.run_lane("park", "chart-fix")
        self.assertIn("session sess-after-pass began at", p.stderr)
        self.assertIn("took 2 inputs since: it may hold work the record lacks", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_a_new_session_hayden_spoke_to_refuses(self):
        self.more_input_refuses(turn("drop the second chart too"))

    def test_a_new_session_the_lead_messaged_refuses(self):
        self.more_input_refuses(turn("lead: rebase first", "peer"))

    def test_a_new_session_from_another_prompt_refuses(self):
        claude = self.after_pass(turn("look at the flaky chart test"))
        p = self.run_lane("park", "chart-fix")
        self.assertIn("started from a prompt that isn't its lane's launch prompt", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_a_new_session_waiting_on_hayden_refuses(self):
        launch = lanelib.resume_text(".lane/STATUS.md", True, False)
        claude = self.after_pass(turn(launch), said("**Waiting on you:**\n- pick the axis"))
        p = self.run_lane("park", "chart-fix")
        self.assertIn("replied with a Waiting on you line", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_a_new_session_whose_plan_hayden_approved_refuses(self):
        # Review round 3, finding 1: both launches start in plan mode; the approval is input.
        launch = lanelib.resume_text(".lane/STATUS.md", True, False)
        claude = self.after_pass(turn(launch), said("Plan ready."), approved(), said("Done."))
        p = self.run_lane("park", "chart-fix")
        self.assertIn("took 2 inputs since: it may hold work the record lacks", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_a_new_session_whose_plan_a_hook_started_refuses(self):
        # Nobody clicked, yet the work has begun: the record may lack it all the same.
        launch = lanelib.resume_text(".lane/STATUS.md", True, False)
        claude = self.after_pass(turn(launch), said("Plan ready."), plan_start(), said("Done."))
        p = self.run_lane("park", "chart-fix")
        self.assertIn("took 2 inputs since: it may hold work the record lacks", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_a_cleared_session_counts_as_new(self):
        # Review round 3, finding 4: /clear keeps the process, so the session file's start, but
        # begins a new transcript under a new id: its inputs all come after the record.
        past = int((time.time() - 3600) * 1000)  # wall clock
        claude = self.after_pass(turn("redo the axis"), sid="sess-cleared", startedAt=past)
        p = self.run_lane("park", "chart-fix")
        self.assertIn("session sess-cleared began at", p.stderr)
        self.assertIn("started from a prompt that isn't its lane's launch prompt", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_a_session_file_with_no_readable_id_refuses(self):
        # Review round 3, finding 3: its transcript can't be found, so it can't read as empty.
        claude = self.after_pass(sessionId="not a sid!")
        p = self.run_lane("park", "chart-fix")
        self.assertIn("names no readable session id", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_an_input_during_the_gates_refuses(self):
        # Review round 3, finding 2: gh answers after the first look at the sessions; an input
        # arriving meanwhile is caught by the second look, just before the signals.
        launch = lanelib.resume_text(".lane/STATUS.md", True, False)
        claude = self.after_pass(turn(launch))
        log = os.path.join(self.home, ".claude", "projects", "-proj-lanes-chart-fix",
                           "sess-after-pass.jsonl")
        wrap = os.path.join(self.tmp, "gh-wrap")
        os.makedirs(wrap)
        with open(os.path.join(wrap, "gh"), "w") as f:
            f.write("#!/bin/sh\n"
                    f"printf '%s\\n' {shlex.quote(json.dumps(turn('one more thing', at=60)))} >> "
                    f"{shlex.quote(log)}\n"
                    f'exec "{self.fake_bin}/gh" "$@"\n')
        os.chmod(os.path.join(wrap, "gh"), 0o755)
        self.env["PATH"] = wrap + os.pathsep + self.env["PATH"]
        p = self.run_lane("park", "chart-fix")
        self.assertIn("took 2 inputs since", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_the_writers_session_parks_whatever_its_inputs(self):
        # Started before the record's write: the session that wrote it, judged as before, its
        # inputs after the write included (Hayden's pick: only later sessions are checked).
        past = int((time.time() - 3600) * 1000)  # wall clock
        self.after_pass(turn("build the axis", at=-60), said("Built.", at=-50),
                        turn("now hand off", at=-40), turn("thanks"),
                        sid="sess-writer", startedAt=past)
        self.assertParked(self.lane("park", "chart-fix"))

    def test_a_resumed_session_with_no_input_since_parks(self):
        # Review round 4, finding 1: claude --resume (claude-restore after a reboot) starts a
        # new process after the record but keeps the transcript, whose inputs all came before.
        self.after_pass(turn("build the axis", at=-60), said("Built.", at=-50),
                        turn("now hand off", at=-40), sid="sess-resumed")
        self.assertParked(self.lane("park", "chart-fix"))

    def test_a_resumed_session_with_input_since_refuses(self):
        claude = self.after_pass(turn("build the axis", at=-60), said("Built.", at=-50),
                                 turn("one more axis"), sid="sess-resumed")
        p = self.run_lane("park", "chart-fix")
        self.assertIn("took 1 input since: it may hold work the record lacks", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_a_keep_open_lane_parks(self):
        # handoff-check --gate, not --closing: a lane with more PRs to come may still park.
        self.ready()
        self.write(self.record("chart-fix"), self.read(self.record("chart-fix")).replace(
            "## Next\n", "## Next\nKeep open: PR 2 follows.\n"))
        self.assertParked(self.lane("park", "chart-fix"))

    def test_handoff_lit(self):
        self.ready()
        (claude,) = self.claude()
        # A merge after the record's last write: the lane never saw it.
        later = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=10)
        self.env["FAKE_GH_OUT"] = json.dumps([{"number": 7, "state": "MERGED",
                                               "headRefName": "chart-fix",
                                               "mergedAt": later.isoformat(timespec="seconds")}])
        p = self.run_lane("park", "chart-fix")
        self.assertIn("handoff?", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_gh_unavailable(self):
        self.ready()
        (claude,) = self.claude()
        del self.env["FAKE_GH_OUT"]
        p = self.run_lane("park", "chart-fix")
        self.assertIn("gh can't answer (no network or credential), so lane chart-fix's handoff? "
                      "can't clear", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def hold(self, name, who="chart-fix"):
        """Hold lock name as `lane lock` does, its holder line naming who."""
        path = os.path.join(self.common, "lanes", lanelib.LOCKS, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        os.pwrite(fd, f"{who} since 2026-10-29T10:00:00+00:00: make test\n".encode(), 0)

    def test_a_lock_held_by_the_lane(self):
        self.lane("init", "--locks", "gate")
        self.ready()
        (claude,) = self.claude()
        for name in ("suite", "gate"):
            with self.subTest(name):
                self.hold(name)
                p = self.run_lane("park", "chart-fix")
                self.assertIn(f"holds the {name} lock", p.stderr)
                self.assertRefusedUntouched(p, claude)

    def test_a_lock_held_by_another_lane_is_no_bar(self):
        self.ready()
        self.hold("suite", who="other")
        self.assertParked(self.lane("park", "chart-fix"))

    def test_the_install_hold(self):
        self.ready()
        (claude,) = self.claude()
        hooks = os.path.join(self.home, ".claude", "hooks")
        os.makedirs(hooks)
        os.symlink(os.path.join(self.path, "hooks", "lane-identity.sh"),
                   os.path.join(hooks, "lane-identity.sh"))
        p = self.run_lane("park", "chart-fix")
        self.assertIn("lane chart-fix holds the install", p.stderr)
        self.assertIn("then reruns `lane park chart-fix`", p.stderr)
        self.assertNotIn("removing it would break them", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_a_busy_session(self):
        self.ready()
        (claude,) = self.start(self.fake(self.path))
        self.session_file(claude, status="busy")
        p = self.run_lane("park", "chart-fix")
        self.assertIn("is busy", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_a_foreign_process_in_the_lane(self):
        self.ready()
        (claude,) = self.claude()
        (stray,) = self.start(self.fake(self.path))
        p = self.run_lane("park", "chart-fix")
        self.assertIn("nothing proves these processes", p.stderr)
        self.assertIn("rerun `lane park chart-fix`", p.stderr)
        self.assertRefusedUntouched(p, claude, stray)

    def test_run_from_a_lane(self):
        self.ready()
        (claude,) = self.claude()
        p = self.run_lane("park", "chart-fix", cwd=self.path)
        self.assertIn("only the lead (the main checkout) parks lanes", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_stale_closing_or_setup_failed(self):
        self.ready()
        rec = self.lane_json("chart-fix")
        data = os.path.join(self.common, "lanes", "chart-fix", "lane.json")
        for state, said in (("closing", "is closing"), ("setup-failed", "is setup-failed")):
            with self.subTest(state):
                self.write(data, json.dumps(dict(rec, state=state)))
                p = self.run_lane("park", "chart-fix")
                self.assertIn(said, p.stderr)
                self.assertRefusedUntouched(p)
        self.write(data, json.dumps(rec))
        shutil.rmtree(self.path)
        p = self.run_lane("park", "chart-fix")
        self.assertEqual(p.returncode, 1)
        self.assertIn("is stale", p.stderr)
        self.assertEqual(glob.glob(self.flag_glob()), [])


class Cap(ParkBase):
    """Who holds a cap slot: a live lane, unless parked with no session in it."""

    def tmux(self, fail=False):
        tmux = os.path.join(self.fake_bin, "tmux")
        self.write(tmux, "#!/bin/sh\necho 'no server' >&2; exit 1\n" if fail else
                   "#!/bin/sh\necho 'proj:3 (chart-fix)'\n")
        os.chmod(tmux, 0o755)
        self.env["TMUX"] = "/tmp/fake-tmux,1,0"

    def test_new_skips_a_parked_lane(self):
        self.lane("init", "--cap", "1")
        self.assertIn("cap", self.run_lane("new", "other").stderr)
        self.flag()
        self.lane("new", "other")

    def test_a_parked_lane_with_a_live_session_holds_its_slot(self):
        self.lane("init", "--cap", "1")
        self.flag()
        self.claude()  # started by hand: `cd <lane> && claude`
        self.assertIn("cap", self.run_lane("new", "other").stderr)

    def test_a_mismatched_or_garbled_flag_counts_as_not_parked(self):
        self.lane("init", "--cap", "1")
        for case in ({"created": "2020-01-01T00:00:00+00:00"}, {"lane": "other"},
                     {"path": self.main}, None):
            with self.subTest(case):
                if case is None:
                    (flag,) = glob.glob(self.flag_glob())
                    self.write(flag, "{")
                else:
                    self.flag(**case)
                self.assertIn("cap", self.run_lane("new", "other").stderr)
                self.assertNotIn("parked", self.row()["flags"])

    def test_open_unparks_one_over_the_cap_and_refuses_a_second(self):
        self.lane("init", "--cap", "1")
        self.flag()
        self.lane("new", "beta")
        self.flag("beta")
        self.lane("new", "gamma")  # gamma holds the one slot
        self.tmux()
        out = self.lane("open", "chart-fix")
        self.assertIn("lane chart-fix is over the cap of 1 by one: to merge main and its PR", out)
        self.assertEqual(glob.glob(self.flag_glob()), [])
        self.assertIn("cap: 2 of 1 slots held (1 parked), 1 over", self.lane("ls"))
        p = self.run_lane("open", "beta")
        self.assertEqual(p.returncode, 1)
        self.assertIn("over the cap", p.stderr)
        self.assertEqual(len(glob.glob(self.flag_glob("beta"))), 1)

    def test_open_keeps_the_flag_when_tmux_fails(self):
        self.flag()
        self.tmux(fail=True)
        p = self.run_lane("open", "chart-fix")
        self.assertEqual(p.returncode, 1)
        self.assertEqual(len(glob.glob(self.flag_glob())), 1)

    def test_open_print_refuses_a_parked_lane(self):
        self.flag()
        p = self.run_lane("open", "chart-fix", "--print")
        self.assertEqual(p.returncode, 1)
        self.assertIn("is parked", p.stderr)
        self.assertEqual(len(glob.glob(self.flag_glob())), 1)


class Round1(ParkBase):
    """Review round 1: what the gates' first answers can't settle by the time of the signals."""

    def park_in_process(self, lane_mod):
        """cmd_park in this process, from the main checkout, with the fixture's environment."""
        cwd = os.getcwd()
        os.chdir(self.main)
        try:
            with mock.patch.dict(os.environ, self.env, clear=True):
                lane_mod.cmd_park(argparse.Namespace(id="chart-fix"))
        finally:
            os.chdir(cwd)

    def flips_to(self, pid, status):
        """A stand-in handoff-check that passes and sets pid's session file status, as a
        session that took a turn while the gates ran."""
        fake = os.path.join(self.tmp, f"handoff-{status}.py")
        sess = os.path.join(self.home, ".claude", "sessions", f"{pid}.json")
        self.write(fake, "import json\n"
                         f"p = {sess!r}\n"
                         "d = json.load(open(p))\n"
                         f"d['status'] = {status!r}\n"
                         "json.dump(d, open(p, 'w'))\n")
        return fake

    @unittest.skipUnless(_fixture.PROCMAC_READS, _fixture.NO_PROCMAC)
    def test_a_session_that_goes_busy_or_waiting_during_the_gates_refuses(self):
        self.ready()
        lane_mod = test_cli.load_lane_script()
        (claude,) = self.claude()
        for status, said in (("busy", "is busy"), ("waiting", "is waiting")):
            with self.subTest(status):
                with mock.patch.object(lane_mod, "HANDOFF_CHECK", self.flips_to(claude, status)):
                    with self.assertRaisesRegex(lane_mod.LaneError, said):
                        self.park_in_process(lane_mod)
                self.assertTrue(self.alive(claude))
                self.assertEqual(self.signals(), [])
                self.assertEqual(glob.glob(self.flag_glob()), [])
                self.assertEqual(glob.glob(self.proof()), [])
                self.session_file(claude)  # idle again for the next case

    def test_a_refused_park_with_nothing_to_end_keeps_the_restore_entries(self):
        self.ready()
        lane_mod = test_cli.load_lane_script()
        entry = self.open_session_entry("sess-lane-0007", self.path)
        with mock.patch.object(lane_mod, "end_lane",
                               side_effect=lane_mod.LaneError("started during the park")):
            with self.assertRaisesRegex(lane_mod.LaneError, "started during the park"):
                self.park_in_process(lane_mod)
        self.assertTrue(os.path.exists(entry))

    def test_a_planted_remote_tracking_ref_is_no_push(self):
        self.ready(push=False)
        self.git("update-ref", "refs/remotes/origin/chart-fix",
                 self.git("rev-parse", "HEAD", cwd=self.path).strip())
        (claude,) = self.claude()
        p = self.run_lane("park", "chart-fix")
        self.assertIn("is not on origin/chart-fix", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_an_unreachable_remote_refuses(self):
        self.ready()
        (claude,) = self.claude()
        self.git("remote", "set-url", "origin", os.path.join(self.tmp, "gone.git"))
        p = self.run_lane("park", "chart-fix")
        self.assertIn("can't ask origin", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_a_detached_head_refuses(self):
        self.ready()
        self.git("checkout", "-q", "--detach", cwd=self.path)
        (claude,) = self.claude()
        p = self.run_lane("park", "chart-fix")
        self.assertIn("detached HEAD", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_worktree_config_refuses_in_parks_words(self):
        self.ready()
        (claude,) = self.claude()
        self.git("config", "extensions.worktreeConfig", "true")
        p = self.run_lane("park", "chart-fix")
        self.assertIn("`park` won't run git there sandbox-off", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_park_under_a_lanes_session_from_the_main_checkout_refuses(self):
        self.ready()
        pid, go, out = self.act_under(self.fake(self.path), ["park", "chart-fix"])
        self.session_file(pid, "sess-lane-0005")
        res = self.await_done(go, out)
        self.assertEqual(res["rc"], 1, res["err"])
        self.assertIn("only the lead (the main checkout) parks lanes", res["err"])
        self.assertIn("This `lane park` runs under session sess-lane-0005", res["err"])
        self.assertTrue(self.alive(pid))
        self.assertEqual(self.signals(), [])
        self.assertEqual(glob.glob(self.flag_glob()), [])


class Round1Cap(ParkBase):
    """Review round 1's cap cases."""

    tmux = Cap.tmux

    def test_open_under_the_cap_unparks_with_no_over_line(self):
        self.flag()
        self.tmux()
        out = self.lane("open", "chart-fix")
        self.assertNotIn("over the cap", out)
        self.assertEqual(glob.glob(self.flag_glob()), [])

    def test_new_counts_a_parked_lane_while_liveness_is_unknown(self):
        self.lane("init", "--cap", "1")
        self.flag()
        self.write(os.path.join(self.home, ".claude", "sessions", f"{os.getpid()}.json"), "{")
        self.assertIn("cap", self.run_lane("new", "other").stderr)

    def test_a_parked_lane_with_only_a_stopped_session_holds_its_slot(self):
        self.lane("init", "--cap", "1")
        self.flag()
        (claude,) = self.claude()
        self.stop(claude)
        self.assertIn("cap", self.run_lane("new", "other").stderr)

    def test_the_cap_line_names_how_far_over(self):
        self.lane("init", "--cap", "1")
        self.flag()
        self.lane("new", "beta")
        self.flag("beta")
        self.lane("new", "gamma")
        self.claude()  # sessions started by hand in both parked lanes
        (other,) = self.start(self.fake(self.lane_path("beta")))
        self.session_file(other, "sess-lane-0002", cwd=self.lane_path("beta"))
        self.assertIn("cap: 3 of 1 slots held (2 parked), 2 over", self.lane("ls"))

    def test_a_second_open_waiting_on_the_lock_sees_the_first_lane_holding_its_slot(self):
        # Two opens of parked lanes at the cap: the second waits on the lanes lock the first
        # holds from its cap check to its flag's removal, then counts it and refuses.
        self.lane("init", "--cap", "1")
        self.flag()
        self.lane("new", "beta")
        self.flag("beta")
        self.lane("new", "gamma")  # gamma holds the one slot
        self.tmux()
        repo = lanelib.resolve(self.main)
        lock_file = os.path.join(self.common, "lanes", ".lock")
        with lanelib.lock(repo):
            second = subprocess.Popen([sys.executable, LANE, "open", "beta"], cwd=self.main,
                                      env=self.env, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, text=True)
            self.addCleanup(lambda: second.poll() is None and (second.kill(), second.wait()))
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline and second.poll() is None:
                if _fixture.holds_open(second.pid, lock_file):
                    break
                time.sleep(0.02)
            time.sleep(0.2)  # from its open to its flock
            # The first open finishing under the lock: its window opened, its flag removed.
            (flag,) = glob.glob(self.flag_glob())
            os.remove(flag)
        out, err = second.communicate(timeout=60)
        self.assertEqual(second.returncode, 1, out + err)
        self.assertIn("over the cap", err)
        self.assertEqual(len(glob.glob(self.flag_glob("beta"))), 1)


class Round2(ParkBase):
    """Review round 2."""

    tmux = Cap.tmux

    def waiting_on_the_lock(self, *argv):
        """A `lane <argv>` started while this test holds the lanes lock, returned once it holds
        the lock file open (blocked on it, or about to be)."""
        lock_file = os.path.join(self.common, "lanes", ".lock")
        proc = subprocess.Popen([sys.executable, LANE, *argv], cwd=self.main, env=self.env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: proc.poll() is None and (proc.kill(), proc.wait()))
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and proc.poll() is None:
            if _fixture.holds_open(proc.pid, lock_file):
                break
            time.sleep(0.02)
        time.sleep(0.2)  # from its open to its flock
        return proc

    def test_a_second_open_of_the_same_lane_refuses_once_the_first_unparked_it(self):
        # tmux new-window returns before the new claude writes its session file, so the second
        # open finds no session: the flag, gone under the lock, is what tells it.
        self.flag()
        self.tmux()
        with lanelib.lock(lanelib.resolve(self.main)):
            second = self.waiting_on_the_lock("open", "chart-fix")
            (flag,) = glob.glob(self.flag_glob())
            os.remove(flag)  # the first open, done under the lock: window opened, flag removed
        out, err = second.communicate(timeout=60)
        self.assertEqual(second.returncode, 1, out + err)
        self.assertIn("lane chart-fix was unparked meanwhile: `lane open chart-fix --focus`", err)
        self.assertNotIn("opened", out)

    def test_a_replace_ref_never_makes_an_unpushed_head_look_pushed(self):
        self.ready()
        pushed = self.git("rev-parse", "HEAD", cwd=self.path).strip()
        self.commit("more.txt", "x\n", cwd=self.path)
        self.hand_off()
        head = self.git("rev-parse", "HEAD", cwd=self.path).strip()
        tree = self.git("rev-parse", "HEAD^{tree}", cwd=self.path).strip()
        child = self.git("commit-tree", tree, "-p", head, "-m", "stand-in").strip()
        # refs/replace is shared, and a lane's sandbox can write it: the pushed commit, read
        # through it, is a child of the unpushed HEAD.
        self.git("replace", pushed, child)
        (claude,) = self.claude()
        p = self.run_lane("park", "chart-fix")
        # The tripwire at park's start refuses first now (LR4); the push check behind it reads
        # no replace ref either.
        self.assertRegex(p.stderr, r"is not on origin/chart-fix|refs/replace/\w+ exists")
        self.assertRefusedUntouched(p, claude)

    def fork_pr(self, oid):
        self.env["FAKE_GH_OUT"] = json.dumps([{"number": 9, "state": "OPEN",
                                               "headRefName": "chart-fix", "headRefOid": oid}])

    def test_an_open_pr_ahead_of_head_counts_as_pushed(self):
        # A fork's PR whose head is a local descendant of HEAD holds all of HEAD's work.
        self.ready(push=False)
        head = self.git("rev-parse", "HEAD", cwd=self.path).strip()
        tree = self.git("rev-parse", "HEAD^{tree}", cwd=self.path).strip()
        ahead = self.git("commit-tree", tree, "-p", head, "-m", "a fixup on the fork").strip()
        self.fork_pr(ahead)
        self.assertParked(self.lane("park", "chart-fix"))

    def test_an_open_pr_at_an_unknown_or_unrelated_commit_differs(self):
        self.ready(push=False)
        base = self.git("rev-parse", "origin/main").strip()
        tree = self.git("rev-parse", "HEAD^{tree}", cwd=self.path).strip()
        other = self.git("commit-tree", tree, "-p", base, "-m", "elsewhere").strip()
        (claude,) = self.claude()
        for oid in (other, "f" * 40):
            with self.subTest(oid):
                self.fork_pr(oid)
                p = self.run_lane("park", "chart-fix")
                self.assertIn(f"open PR #9 is at {oid[:12]}, which differs from its HEAD",
                              p.stderr)
                self.assertRefusedUntouched(p, claude)

    def test_parking_a_parked_lane_with_a_hand_started_session_ends_it(self):
        self.ready()
        self.flag()
        (claude,) = self.claude()  # `cd <lane> && claude`
        out = self.lane("park", "chart-fix")
        self.assertEqual(self.signals(), [(claude, "SIGTERM")])
        self.assertParked(out)
        (flag,) = glob.glob(self.flag_glob())
        self.assertNotEqual(json.loads(self.read(flag))["parked"], "2026-10-29T10:00:00+00:00")

    def test_open_of_a_lane_that_isnt_parked_has_no_cap_check(self):
        self.lane("new", "beta")
        self.lane("init", "--cap", "1")  # two lanes hold a slot, past the cap
        self.tmux()
        out = self.lane("open", "chart-fix")
        self.assertIn("opened chart-fix", out)
        self.assertNotIn("over the cap", out)

    def test_a_failed_fetch_of_the_remotes_commit_refuses(self):
        # ls-remote answers with a commit this repo lacks, and the fetch that would bring it
        # fails.
        self.ready()
        clone = os.path.join(self.tmp, "elsewhere")
        self.git("clone", "-q", "-b", "chart-fix", self.origin, clone, cwd=self.tmp)
        self.commit("far.txt", "x\n", cwd=clone)
        self.git("push", "-q", "origin", "chart-fix", cwd=clone)
        self.git("config", "remote.origin.fetch", "+refs/heads/nosuch:refs/remotes/origin/nosuch")
        (claude,) = self.claude()
        p = self.run_lane("park", "chart-fix")
        self.assertIn("can't fetch origin", p.stderr)
        self.assertRefusedUntouched(p, claude)


class Round3(ParkBase):
    """Review round 3."""

    def test_open_of_a_parked_lane_outside_tmux_refuses_without_the_cd_hint(self):
        self.flag()
        p = self.run_lane("open", "chart-fix")  # TMUX is unset in the fixture
        self.assertEqual(p.returncode, 1)
        self.assertIn("lane chart-fix is parked", p.stderr)
        self.assertIn("from inside tmux", p.stderr)
        self.assertNotIn("&& claude", p.stderr)
        self.assertEqual(len(glob.glob(self.flag_glob())), 1)

    def test_the_cap_line_counts_a_twin_record_as_new_does(self):
        self.lane("init", "--cap", "1")
        rec = dict(self.lane_json("chart-fix"), id="twin")
        self.write(os.path.join(self.common, "lanes", "twin", "lane.json"), json.dumps(rec))
        self.assertIn("cap", self.run_lane("new", "other").stderr)  # new counts both
        self.assertIn("cap: 2 of 1 slots held (0 parked), 1 over", self.lane("ls"))

    def test_a_head_already_in_the_base_counts_as_pushed(self):
        # A Keep-open lane whose PR merged, its head branch deleted, with nothing new since.
        self.commit("chart.txt", "axis\n", cwd=self.path)
        self.git("push", "-q", "origin", "chart-fix:main", cwd=self.path)
        self.hand_off()
        self.assertEqual(self.git("ls-remote", "origin", "refs/heads/chart-fix"), "")
        self.assertParked(self.lane("park", "chart-fix"))

    def test_reread_names_the_park(self):
        lane_mod = test_cli.load_lane_script()
        repo = lanelib.resolve(self.main)
        lane = self.lane_json("chart-fix")
        with self.assertRaisesRegex(lane_mod.LaneError,
                                    r"path or branch changed during the park: refusing"):
            lane_mod.reread(repo, lane, self.main, "park")
        with self.assertRaisesRegex(lane_mod.LaneError,
                                    r"lane nosuch was closed meanwhile \(a `lane done`\?\), so "
                                    "it is not parked"):
            lane_mod.reread(repo, dict(lane, id="nosuch"), self.path, "park")
        # done's words, unchanged
        with self.assertRaisesRegex(lane_mod.LaneError,
                                    r"lane nosuch was closed meanwhile \(a second `lane done`\?\)$"):
            lane_mod.reread(repo, dict(lane, id="nosuch"), self.path)

    def test_a_graft_never_makes_an_unpushed_head_look_pushed(self):
        self.ready()
        pushed = self.git("rev-parse", "HEAD", cwd=self.path).strip()
        self.commit("more.txt", "x\n", cwd=self.path)
        self.hand_off()
        head = self.git("rev-parse", "HEAD", cwd=self.path).strip()
        # <common>/info/grafts is sandbox-writable: through it, the pushed commit's parent is
        # the unpushed HEAD.
        self.write(os.path.join(self.common, "info", "grafts"), f"{pushed} {head}\n")
        (claude,) = self.claude()
        p = self.run_lane("park", "chart-fix")
        # The tripwire at park's start refuses first now (LR4); the push check behind it reads
        # no grafts either.
        self.assertRegex(p.stderr, r"is not on origin/chart-fix|info/grafts exists")
        self.assertRefusedUntouched(p, claude)


class SelfPark(ParkBase):
    """`lane park --self`: the lane's own session parks the lane it runs in, ending every other
    process of the lane first and its own session last, after the flag (and the ledger publish,
    tests/lanes/test_coord.py)."""

    def then(self, argv=("park", "--self"), cwd=None):
        """A fake's `then` that runs `lane <argv>` from cwd (the lane by default) through sh,
        writing its rc, stdout and stderr to files: the fake's own SIGTERM ends it before its
        `then` could write them. The `then` and its go file."""
        self.rc, self.out, self.err = (os.path.join(self.tmp, f"self.{x}")
                                       for x in ("rc", "out", "err"))
        script = (f"{shlex.quote(sys.executable)} {shlex.quote(LANE)} \"$@\" > "
                  f"{shlex.quote(self.out)} 2> {shlex.quote(self.err)}; echo $? > "
                  f"{shlex.quote(self.rc)}")
        go = os.path.join(self.tmp, "go-self")
        return {"argv": ["sh", "-c", script, "sh", *argv], "cwd": cwd or self.path, "go": go,
                "out": os.path.join(self.tmp, "then.json")}, go

    def under(self, argv=("park", "--self"), cwd=None, session_cwd=None, status="busy",
              where=None, **cfg):
        """A fake lane session (in where, the lane by default; its session file's status busy:
        it runs this) whose `then` runs `lane <argv>` (self.then). Its pid and the go file."""
        conf = self.fake(where or self.path, **cfg)
        conf["then"], go = self.then(argv, cwd)
        pid, *_ = self.start(conf)
        self.session_file(pid, cwd=session_cwd, status=status)
        return pid, go

    def go(self, go):
        """Let the run start; (rc, stdout, stderr) once it wrote its rc."""
        self.write(go, "")
        deadline = time.monotonic() + 60
        while not os.path.exists(self.rc) and time.monotonic() < deadline:
            time.sleep(0.05)
        time.sleep(0.05)  # the rc line, written whole
        return int(self.read(self.rc).strip()), self.read(self.out), self.read(self.err)

    def test_it_parks_ending_the_other_session_first_and_its_own_last(self):
        self.ready()
        (other,) = self.claude(sid="sess-lane-0002")
        seen = os.path.join(self.tmp, "seen")
        # At its SIGTERM, the calling session finds the flag written.
        own, go = self.under(on_term=[["sh", "-c", f"cat {self.flag_glob()} > {seen}"], ""])
        rc, out, err = self.go(go)
        self.assertEqual(rc, 0, out + err)
        self.assertParked(out)
        self.assertIn(f"ending this session ({self.SID}) now", out)
        self.assertTrue(self.gone(own))
        self.assertFalse(self.alive(other))
        self.assertEqual(self.signals(), [(other, "SIGTERM"), (own, "SIGTERM")])
        self.assertIn('"lane": "chart-fix"', self.read(seen))
        self.assertIn("parked", self.row()["flags"])

    def own_input(self, text="lead: park yourself", kind="peer"):
        """The calling session's transcript: an input after the record (it runs the park)."""
        self.write(os.path.join(self.home, ".claude", "projects", "-proj-lanes-chart-fix",
                                f"{self.SID}.jsonl"), json.dumps(turn(text, kind)) + "\n")

    def test_another_session_with_only_its_launch_prompt_parks_and_its_own_is_left_out(self):
        # launch_gate weighs the lane's other sessions; the calling session came after the
        # record and took input, and is left out (it is the lane, running the park).
        other = self.after_pass(turn(lanelib.resume_text(".lane/STATUS.md", True, False)))
        self.own_input()
        own, go = self.under()
        rc, out, err = self.go(go)
        self.assertEqual(rc, 0, out + err)
        self.assertParked(out)
        self.assertEqual(self.signals(), [(other, "SIGTERM"), (own, "SIGTERM")])

    def test_another_session_hayden_spoke_to_refuses_naming_the_self_rerun(self):
        other = self.after_pass(turn(lanelib.resume_text(".lane/STATUS.md", True, False)),
                                turn("drop the second chart too"))
        own, go = self.under()
        rc, out, err = self.go(go)
        self.assertEqual(rc, 1, out + err)
        self.assertIn("session sess-after-pass began at", err)
        self.assertIn("took 2 inputs since: it may hold work the record lacks", err)
        self.assertIn("Have that session hand its work off into the record, then rerun "
                      "`lane park --self`", err)
        self.assertEqual(self.signals(), [])
        self.assertTrue(self.alive(other))
        self.assertTrue(self.alive(own))
        self.assertEqual(glob.glob(self.flag_glob()), [])

    def test_another_sessions_input_during_the_gates_refuses(self):
        # The second look, on the survey's sessions less the calling one, after gh answered.
        other = self.after_pass(turn(lanelib.resume_text(".lane/STATUS.md", True, False)))
        log = os.path.join(self.home, ".claude", "projects", "-proj-lanes-chart-fix",
                           "sess-after-pass.jsonl")
        wrap = os.path.join(self.tmp, "gh-wrap")
        os.makedirs(wrap)
        with open(os.path.join(wrap, "gh"), "w") as f:
            f.write("#!/bin/sh\n"
                    f"printf '%s\\n' {shlex.quote(json.dumps(turn('one more thing', at=60)))} >> "
                    f"{shlex.quote(log)}\n"
                    f'exec "{self.fake_bin}/gh" "$@"\n')
        os.chmod(os.path.join(wrap, "gh"), 0o755)
        self.env["PATH"] = wrap + os.pathsep + self.env["PATH"]  # the fake's, so the run's
        own, go = self.under()
        rc, out, err = self.go(go)
        self.assertEqual(rc, 1, out + err)
        self.assertIn("took 2 inputs since", err)
        self.assertIn("rerun `lane park --self`", err)
        self.assertEqual(self.signals(), [])
        self.assertTrue(self.alive(other))

    def test_its_pane_shell_stays_with_its_proof_for_a_later_done(self):
        self.ready()
        claude_cfg = self.fake(self.path)
        claude_cfg["then"], go = self.then()
        server, shell, claude = self.start(self.fake(self.tmp, comm="tmux: server", children=[
            self.fake(self.path, ignore=["SIGTERM"], children=[claude_cfg])]))
        self.session_file(claude, status="busy")
        rc, out, err = self.go(go)
        self.assertEqual(rc, 0, out + err)
        self.assertIn("lane chart-fix parked", out)
        self.assertIn("its pane shell stays open", out)
        self.assertTrue(self.gone(claude))
        self.assertEqual(self.signals(), [(claude, "SIGTERM")])
        self.assertTrue(self.alive(shell))
        # Unlike a plain park, the proof is kept: a later `done` proves the shell by it.
        (proof,) = glob.glob(self.proof())
        self.assertEqual([x["pid"] for x in json.loads(self.read(proof))["shells"]], [shell])
        self.lane("done", "chart-fix", "--abandon")
        self.assertTrue(self.gone(shell))
        self.assertTrue(self.alive(server))

    def test_its_pane_shell_stays_in_the_proof_round_2_rewrites(self):
        # Another session makes end_lane run round 2, whose proof must keep the spared shell.
        self.ready()
        (other,) = self.claude(sid="sess-lane-0002")
        claude_cfg = self.fake(self.path)
        claude_cfg["then"], go = self.then()
        server, shell, claude = self.start(self.fake(self.tmp, comm="tmux: server", children=[
            self.fake(self.path, ignore=["SIGTERM"], children=[claude_cfg])]))
        self.session_file(claude, status="busy")
        rc, out, err = self.go(go)
        self.assertEqual(rc, 0, out + err)
        self.assertTrue(self.gone(claude))
        self.assertFalse(self.alive(other))
        self.assertTrue(self.alive(shell))
        (proof,) = glob.glob(self.proof())
        self.assertEqual([x["pid"] for x in json.loads(self.read(proof))["shells"]], [shell])
        self.lane("done", "chart-fix", "--abandon")
        self.assertTrue(self.gone(shell))
        self.assertTrue(self.alive(server))

    def test_refused_under_another_session_of_the_lane(self):
        # Started from an idle lane session's Bash: round 1's SIGTERM to that session would end
        # the caller before the flag, so nothing is signalled.
        self.ready()
        inner = self.fake(self.path)
        inner["then"], go = self.then()
        outer, own = self.start(self.fake(self.path, children=[inner]))
        self.session_file(outer, "sess-lane-0002", status="idle")
        self.session_file(own, status="busy")
        rc, out, err = self.go(go)
        self.assertEqual(rc, 1, out + err)
        self.assertIn(f"the session that runs this ({self.SID}) runs under these processes of "
                      "lane chart-fix", err)
        self.assertIn(f"{outer} ", err)
        self.assertIn("Run `lane park --self` from the outermost session of the lane", err)
        self.assertTrue(self.alive(outer) and self.alive(own))
        self.assertEqual(self.signals(), [])
        self.assertEqual(glob.glob(self.flag_glob()), [])
        self.assertEqual(glob.glob(self.proof()), [])

    def test_the_own_id_is_accepted_and_another_refused(self):
        self.ready()
        own, go = self.under(argv=("park", "--self", "other-lane"))
        rc, out, err = self.go(go)
        self.assertEqual(rc, 1, out + err)
        self.assertIn("this is lane chart-fix, and `lane park --self` parks only the lane it "
                      "runs in, never lane other-lane", err)
        self.assertTrue(self.alive(own))
        self.assertEqual(self.signals(), [])
        self.assertEqual(glob.glob(self.flag_glob()), [])
        os.remove(self.rc)
        os.remove(go)
        self.session_file(own, status="idle")  # its turn ended: the second park ends it first
        own2, go = self.under(argv=("park", "--self", "chart-fix"))
        rc, out, err = self.go(go)
        self.assertEqual(rc, 0, out + err)
        self.assertParked(out)
        self.assertEqual(self.signals(), [(own, "SIGTERM"), (own2, "SIGTERM")])

    def test_refused_from_main(self):
        self.ready()
        p = self.run_lane("park", "--self")
        self.assertIn("`lane park --self` parks the lane it runs in, and this is the main "
                      "checkout", p.stderr)
        self.assertRefusedUntouched(p)

    def test_refused_from_another_lane(self):
        self.ready()
        self.lane("new", "other")
        p = self.run_lane("park", "--self", "chart-fix", cwd=self.lane_path("other"))
        self.assertIn("this is lane other, and `lane park --self` parks only the lane it runs "
                      "in, never lane chart-fix", p.stderr)
        self.assertRefusedUntouched(p)

    def test_refused_with_no_session_above(self):
        self.ready()
        (claude,) = self.claude()
        p = self.run_lane("park", "--self", cwd=self.path)
        self.assertIn("no Claude session runs this command", p.stderr)
        self.assertRefusedUntouched(p, claude)

    def test_refused_under_another_lanes_session(self):
        # Another lane's session that cds into this lane can't park it.
        self.ready()
        self.lane("new", "other")
        other = self.lane_path("other")
        pid, go = self.under(where=other, session_cwd=other)
        rc, out, err = self.go(go)
        self.assertEqual(rc, 1, out + err)
        self.assertIn(f"launched in {other}, not in lane chart-fix", err)
        self.assertTrue(self.alive(pid))
        self.assertEqual(self.signals(), [])
        self.assertEqual(glob.glob(self.flag_glob()), [])

    def test_refused_when_nothing_proves_its_session_the_lanes(self):
        # A background session (the daemon's) is no lane session survey can prove.
        self.ready()
        pid, go = self.under()
        self.session_file(pid, status="busy", kind="bg")
        rc, out, err = self.go(go)
        self.assertEqual(rc, 1, out + err)
        self.assertIn(f"nothing proves the session that runs this ({self.SID}) lane chart-fix's "
                      "own", err)
        self.assertTrue(self.alive(pid))
        self.assertEqual(self.signals(), [])
        self.assertEqual(glob.glob(self.flag_glob()), [])

    def test_a_background_job_of_the_lane_is_told_the_lead_parks_it(self):
        # After ← the lead's message reaches the job, not the host: it can't end itself, since
        # only its supervisor ends it, and this command with it (lane lane-bg's review).
        self.ready()
        log = self.fake_claude_stop()
        pid, go = self.under()
        self.session_file(pid, status="busy", kind="bg", jobId=self.SID[:8])
        rc, out, err = self.go(go)
        self.assertEqual(rc, 1, out + err)
        self.assertIn(f"the session that runs this ({self.SID}) is lane chart-fix's background "
                      f"job {self.SID[:8]}", err)
        self.assertIn("the lead parks it with `lane park chart-fix`", err)
        self.assertTrue(self.alive(pid))
        self.assertEqual(self.signals(), [])
        self.assertFalse(os.path.exists(log))

    def test_another_busy_session_still_refuses(self):
        # Only the caller's own session is left out of the busy gate.
        self.ready()
        (other,) = self.claude(sid="sess-lane-0002")
        self.session_file(other, "sess-lane-0002", status="busy")
        own, go = self.under()
        rc, out, err = self.go(go)
        self.assertEqual(rc, 1, out + err)
        self.assertIn("session sess-lane-0002 is busy", err)
        self.assertIn("rerun `lane park --self`", err)
        self.assertTrue(self.alive(own) and self.alive(other))
        self.assertEqual(self.signals(), [])
        self.assertEqual(glob.glob(self.flag_glob()), [])

    def test_a_dirty_tree_refuses_naming_the_self_rerun(self):
        self.ready()
        self.write(os.path.join(self.path, "notes.txt"), "draft\n")
        own, go = self.under()
        rc, out, err = self.go(go)
        self.assertEqual(rc, 1, out + err)
        self.assertIn("rerun `lane park --self`", err)
        self.assertTrue(self.alive(own))
        self.assertEqual(self.signals(), [])
