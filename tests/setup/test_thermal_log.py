"""bin/thermal-log: the reader (status, tail, around) and the WSL half's sampler, on a temp dir
standing in for C:\\ProgramData\\dotclaude-thermal-log and fake /proc and lane state dirs. The
Windows half (thermal-log-win/*.ps1) is read statically in test_thermal_log_ps1.py. Row
fixtures are synthetic, in the sampler's format: real rows name the machine's parts, and the
repo is public."""
import contextlib
import datetime
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLI = os.path.join(REPO, "bin", "thermal-log")
UTC = datetime.timezone.utc


def load():
    loader = importlib.machinery.SourceFileLoader("thermal_log", CLI)
    spec = importlib.util.spec_from_loader("thermal_log", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


tl = load()


def at(s):
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))


def win(t, **kw):
    row = {"v": 1, "t": t, "src": "win", "kind": "sample",
           "cpu": {"pkg_c": 71.5, "core_max_c": 80, "clock_max_mhz": 4700, "load_pct": 55},
           "gpu": {"temp_c": 60, "power_w": 210.4, "sm_mhz": 1950, "mem_mhz": 10501,
                   "throttle": "0x0000000000000000", "util_pct": 97},
           "board": {"v12": 12.07, "v5": 5.02, "v33": 3.31, "vcore": 1.21,
                     "fans_rpm": {"Fan #1": 900, "Fan #2": 1200}}}
    row.update(kw)
    return row


def wsl(t, **kw):
    row = {"v": 1, "t": t, "src": "wsl", "kind": "sample", "load1": 3.5, "load5": 2.0,
           "load15": 1.0, "mem_avail_mb": 9000, "swap_used_mb": 100, "locks": {
               "machine": {"suite": {"held_by": "vulcan main since x: gates", "shared": [],
                                     "queue": []}},
               "repos": {"/home/u/dotclaude": {"install": {"held_by": "thermal-log since y: ./setup.sh",
                                                           "shared": [], "queue": []}}}}}
    row.update(kw)
    return row


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.data = os.path.join(self.tmp, "data")
        os.makedirs(os.path.join(self.data, "wsl"))
        self.proc = os.path.join(self.tmp, "proc")
        os.makedirs(os.path.join(self.proc, "sys", "kernel", "random"))
        self.state = os.path.join(self.tmp, "state")
        for name, value in (("DATA", self.data), ("PROC", self.proc), ("STATE", self.state),
                            ("LANE", os.path.join(self.tmp, "lane"))):
            p = mock.patch.object(tl, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.clock = at("2026-12-06T19:06:00Z")
        p = mock.patch.object(tl, "now", lambda: self.clock)
        p.start()
        self.addCleanup(p.stop)
        # C: free space: plenty, from a fake, and never a real toast from a test.
        self.free = 500.0
        self.toasts = []
        self.toast_error = None
        for name, value in (("DISK_MIN_FILE", os.path.join(self.tmp, "disk-free-min-gb")),
                            ("disk_free_gb", lambda: self.free), ("toast", self.fake_toast),
                            ("RETRY", {"at": None, "error": None})):
            p = mock.patch.object(tl, name, value)
            p.start()
            self.addCleanup(p.stop)

    def fake_toast(self, message):
        if self.toast_error:
            raise tl.Refusal(self.toast_error)
        self.toasts.append(message)

    def put(self, src, day, rows, tail=""):
        d = self.data if src == "win" else os.path.join(self.data, "wsl")
        with open(os.path.join(d, f"{src}-{day}.jsonl"), "a") as f:
            for r in rows:
                f.write((json.dumps(r) if isinstance(r, dict) else r) + "\n")
            f.write(tail)

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = tl.main(list(argv))
        return rc, out.getvalue(), err.getvalue()


class Times(unittest.TestCase):
    def test_utc_forms(self):
        want = at("2026-12-06T19:05:50Z")
        for s in ("2026-12-06T19:05:50Z", "2026-12-06 19:05:50", "2026-12-06T14:05:50-05:00",
                  "2026-12-06T19:05:50.000+00:00"):
            self.assertEqual(tl.parse_time(s), want, s)

    def test_garbage_refused(self):
        with self.assertRaises(tl.Refusal):
            tl.parse_time("yesterday")

    def test_stamp_is_utc_millis_z(self):
        t = datetime.datetime(2026, 12, 6, 14, 5, 50, 123456,
                              tzinfo=datetime.timezone(datetime.timedelta(hours=-5)))
        self.assertEqual(tl.stamp(t), "2026-12-06T19:05:50.123Z")


class Reader(Base):
    def test_rows_merge_by_time_across_halves_and_midnight(self):
        self.put("win", "20261206", [win("2026-12-06T23:59:45Z")])
        self.put("win", "20261207", [win("2026-12-07T00:00:00Z"), win("2026-12-07T00:00:15Z")])
        self.put("wsl", "20261206", [wsl("2026-12-06T23:59:50Z")])
        self.put("wsl", "20261207", [wsl("2026-12-07T00:00:05Z")])
        rows = tl.rows_between(at("2026-12-06T23:59:40Z"), at("2026-12-07T00:00:10Z"))
        self.assertEqual([(r["src"], r["t"]) for r in rows], [
            ("win", "2026-12-06T23:59:45Z"), ("wsl", "2026-12-06T23:59:50Z"),
            ("win", "2026-12-07T00:00:00Z"), ("wsl", "2026-12-07T00:00:05Z")])

    def test_partial_and_bad_lines_skipped(self):
        self.put("win", "20261206", [win("2026-12-06T19:00:00Z"), "not json", "[1, 2]",
                                     '{"t": "never"}', '{"src": "win"}'],
                 tail='{"v":1,"t":"2026-12-06T19:00:15Z","src":"win"')
        rows = tl.read_rows(os.path.join(self.data, "win-20261206.jsonl"))
        self.assertEqual([r["t"] for r in rows], ["2026-12-06T19:00:00Z"])

    def test_other_files_ignored(self):
        self.put("win", "20261206", [win("2026-12-06T19:00:00Z")])
        for name in ("win-2026120.jsonl", "notes.txt", "wsl-20261206.jsonl"):
            with open(os.path.join(self.data, name), "w") as f:
                f.write(json.dumps(wsl("2026-12-06T19:00:01Z")) + "\n")
        self.assertEqual([os.path.basename(p) for p in tl.day_files()], ["win-20261206.jsonl"])

    def test_newer_format_and_missing_keys_print_dashes(self):
        r = {"v": 2, "t": "2026-12-06T19:00:00Z", "src": "win", "kind": "sample",
             "cpu": {"pkg_c": None}, "new_thing": {"x": 1}}
        r["_t"] = tl.parse_time(r["t"])
        line = tl.fmt_row(r)
        self.assertIn("cpu - max -", line)
        self.assertIn("thr -", line)
        self.assertNotIn("fans", line)

    def test_win_row_format(self):
        r = win("2026-12-06T19:00:00Z")
        r["_t"] = tl.parse_time(r["t"])
        self.assertEqual(
            tl.fmt_row(r),
            "2026-12-06T19:00:00Z win cpu 72C max 80C 4700MHz 55% | gpu 60C 210W 1950MHz "
            "thr 0x0000000000000000 | v12 12.07 v5 5.02 v33 3.31 vcore 1.21 fans 900/1200")

    def test_wsl_row_names_lock_holders(self):
        r = wsl("2026-12-06T19:00:00Z")
        r["_t"] = tl.parse_time(r["t"])
        self.assertEqual(tl.fmt_row(r), "2026-12-06T19:00:00Z wsl load 3.50 mem 9000M swap 100M"
                         " | machine/suite=vulcan main, dotclaude/install=thermal-log")

    def test_tail(self):
        self.put("win", "20261206", [win(f"2026-12-06T19:0{i}:00Z") for i in range(5)])
        self.put("wsl", "20261206", [wsl(f"2026-12-06T19:0{i}:05Z") for i in range(5)])
        rc, out, _ = self.run_cli("tail", "-n", "3")
        self.assertEqual(rc, 0)
        self.assertEqual([line[:23] for line in out.splitlines()],
                         ["2026-12-06T19:03:05Z ws", "2026-12-06T19:04:00Z wi",
                          "2026-12-06T19:04:05Z ws"])

    def test_tail_empty_refuses(self):
        rc, _, err = self.run_cli("tail")
        self.assertEqual(rc, 1)
        self.assertIn("no rows", err)

    def test_around_marks_the_time(self):
        self.put("win", "20261207", [win("2026-12-07T00:04:00Z"), win("2026-12-07T00:05:45Z"),
                                     win("2026-12-07T00:06:00Z"), win("2026-12-07T00:20:00Z")])
        rc, out, _ = self.run_cli("around", "2026-12-07T00:05:50Z", "--before", "2")
        self.assertEqual(rc, 0, out)
        lines = out.splitlines()
        self.assertEqual([l[:20] for l in lines], [
            "2026-12-07T00:04:00Z", "2026-12-07T00:05:45Z", "---- 2026-12-07T00:0",
            "2026-12-07T00:06:00Z"])

    def test_around_last_41_uses_the_newest_start_row(self):
        self.put("win", "20261207", [
            win("2026-12-07T00:05:30Z"), win("2026-12-07T00:05:45Z"),
            {"v": 1, "t": "2026-12-07T00:06:10Z", "src": "win", "kind": "start",
             "os_start": "2026-12-07T00:05:54Z", "lhm_error": None,
             "prev_41": {"time": "2026-12-07T00:05:56Z", "BugcheckCode": 0}}])
        rc, out, _ = self.run_cli("around", "--last-41", "--before", "1", "--after", "0")
        self.assertEqual(rc, 0, out)
        self.assertTrue(out.startswith("Kernel-Power 41 at 2026-12-07T00:05:56Z, bugcheck 0\n"))
        self.assertIn("2026-12-07T00:05:45Z win cpu", out)
        self.assertTrue(out.rstrip().endswith("---- 2026-12-07T00:05:56Z ----"))

    def test_around_last_41_with_no_41(self):
        self.put("win", "20261207", [{"v": 1, "t": "2026-12-07T00:06:10Z", "src": "win",
                                      "kind": "start", "prev_41": None}])
        rc, _, err = self.run_cli("around", "--last-41")
        self.assertEqual(rc, 1)
        self.assertIn("names no Kernel-Power 41", err)

    def test_start_rows_format(self):
        r = {"v": 1, "t": "2026-12-07T00:06:10Z", "src": "win", "kind": "start",
             "os_start": "2026-12-07T00:05:54.000Z", "lhm_error": "FileLoadException: x",
             "prev_41": {"time": "2026-12-07T00:05:56.574Z", "BugcheckCode": "0"}}
        r["_t"] = tl.parse_time(r["t"])
        self.assertEqual(tl.fmt_row(r), "2026-12-07T00:06:10Z win START os booted "
                         "2026-12-07T00:05:54.000Z; newest Kernel-Power 41 at "
                         "2026-12-07T00:05:56.574Z, bugcheck 0; LHM failed: FileLoadException: x")
        r = {"v": 1, "t": "2026-12-07T00:06:10Z", "src": "wsl", "kind": "start",
             "boot_id": "ab-cd", "uptime_s": 12.4}
        r["_t"] = tl.parse_time(r["t"])
        self.assertEqual(tl.fmt_row(r), "2026-12-07T00:06:10Z wsl START boot ab-cd, up 12 s")

    def test_around_needs_one_of_time_or_last_41(self):
        rc, _, err = self.run_cli("around")
        self.assertEqual(rc, 1)
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            tl.main(["around", "2026-12-07T00:00:00Z", "--last-41"])

    def test_status_fresh(self):
        self.put("win", "20261206", [win("2026-12-06T19:05:50Z", cpu={"pkg_c": 70, "load_pct": None})])
        self.put("wsl", "20261206", [wsl("2026-12-06T19:05:55Z")])
        rc, out, _ = self.run_cli("status")
        self.assertEqual(rc, 0, out)
        self.assertIn("win: newest row 10 s old", out)
        self.assertIn("wsl: newest row 5 s old", out)
        self.assertIn("sensors with no reading: cpu.load_pct", out)

    def test_status_stale_or_missing_half_exits_1(self):
        self.put("win", "20261206", [win("2026-12-06T19:05:00Z")])
        rc, out, _ = self.run_cli("status")
        self.assertEqual(rc, 1)
        self.assertIn("STALE", out)
        self.assertIn("wsl: no rows", out)

    def test_status_finds_yesterday(self):
        self.clock = at("2026-12-07T00:00:10Z")
        self.put("win", "20261206", [win("2026-12-06T23:59:55Z")])
        self.put("wsl", "20261206", [wsl("2026-12-06T23:59:58Z")])
        rc, out, _ = self.run_cli("status")
        self.assertEqual(rc, 0, out)

    def test_status_not_installed(self):
        shutil.rmtree(self.data)
        rc, _, err = self.run_cli("status")
        self.assertEqual(rc, 1)
        self.assertIn("not installed", err)


class Sampler(Base):
    def setUp(self):
        super().setUp()
        self.proc_file("loadavg", "3.50 2.00 1.00 2/900 12345\n")
        self.proc_file("meminfo", "MemTotal:       24000000 kB\nMemAvailable:    9216000 kB\n"
                                  "SwapTotal:       6291456 kB\nSwapFree:        6189056 kB\n")
        self.proc_file("uptime", "1234.56 9999.00\n")
        self.proc_file("sys/kernel/random/boot_id", "abcd-ef\n")
        self.lanes = os.path.join(self.state, "dotclaude", "lanes")
        os.makedirs(self.lanes)
        self.repo_a = os.path.join(self.tmp, "a")
        self.repo_b = os.path.join(self.tmp, "b")
        os.makedirs(self.repo_a)
        os.makedirs(self.repo_b)
        self.config("a-1.toml", self.repo_a, 'locks = "install,suite"\n')
        self.config("b-2.toml", self.repo_b, 'locks = "quiet"\n')
        self.config("c-3.toml", os.path.join(self.tmp, "gone"), 'locks = "x"\n')
        self.config("d-4.toml", self.repo_a + "-nolocks", "")
        with open(os.path.join(self.lanes, "e-5.toml"), "w") as f:
            f.write("locks = [\n")
        self.fake_lane('{"machine": {"suite": {"held_by": "vulcan main since t: g", "shared": [],'
                       ' "queue": []}, "quiet": {"held_by": null, "shared": [], "queue": []}},'
                       ' "repos": {}, "errors": {}}')

    def proc_file(self, name, text):
        with open(os.path.join(self.proc, name), "w") as f:
            f.write(text)

    def config(self, name, main, body):
        with open(os.path.join(self.lanes, name), "w") as f:
            f.write("# lanes config, written by `lane init`; flat keys only.\n"
                    f"# repo: {main}/.git\n{body}")

    def fake_lane(self, stdout, rc=0, sleep=0):
        path = os.path.join(self.tmp, "lane")
        args = os.path.join(self.tmp, "lane-args")
        with open(path, "w") as f:
            f.write(f"#!{sys.executable}\nimport json, sys, time\n"
                    f"open({args!r}, 'w').write(json.dumps(sys.argv[1:]))\n"
                    f"time.sleep({sleep})\nsys.stdout.write({stdout!r})\nsys.exit({rc})\n")
        os.chmod(path, 0o755)
        self.args_file = args

    def rows(self):
        with open(os.path.join(self.data, "wsl", "wsl-20261206.jsonl")) as f:
            return [json.loads(l) for l in f]

    def test_system_row(self):
        self.assertEqual(tl.system_row(), {"load1": 3.5, "load5": 2.0, "load15": 1.0,
                                           "mem_avail_mb": 9000, "swap_used_mb": 100})

    def test_system_row_survives_missing_proc(self):
        os.unlink(os.path.join(self.proc, "meminfo"))
        self.proc_file("loadavg", "")
        self.assertEqual(tl.system_row(), {"load1": None, "load5": None, "load15": None,
                                           "mem_avail_mb": None, "swap_used_mb": None})

    def test_lane_repos_reads_configs_with_locks_whose_repo_exists(self):
        self.assertEqual(tl.lane_repos(), [self.repo_a, self.repo_b])

    def test_lock_row_passes_repos_and_keeps_only_busy_locks(self):
        row = tl.lock_row()
        with open(self.args_file) as f:
            passed = json.load(f)
        self.assertEqual(passed,
                         ["locks", "--json", "--repo", self.repo_a, "--repo", self.repo_b])
        self.assertEqual(row, {"locks": {"machine": {"suite": {
            "held_by": "vulcan main since t: g", "shared": [], "queue": []}}, "repos": {}}})

    def test_lock_row_keeps_json_from_a_partial_failure(self):
        self.fake_lane('{"machine": {}, "repos": {}, "errors": {"/x": "gone"}}', rc=1)
        self.assertEqual(tl.lock_row(), {"locks": {"machine": {}, "repos": {},
                                                   "errors": {"/x": "gone"}}})

    def test_lock_row_records_failures(self):
        self.fake_lane("Traceback", rc=1)
        self.assertEqual(tl.lock_row(), {"locks": None, "locks_error": "exit 1: Traceback"})
        os.unlink(os.path.join(self.tmp, "lane"))
        self.assertRegex(tl.lock_row()["locks_error"], r"^FileNotFoundError")
        self.fake_lane("{}", sleep=5)
        with mock.patch.object(tl, "LANE_WAIT", 0.5):
            self.assertRegex(tl.lock_row()["locks_error"], r"^TimeoutExpired")

    def test_sample_once_writes_a_start_and_a_sample_row_fsynced(self):
        with mock.patch.object(tl.os, "fsync", wraps=os.fsync) as fsync:
            rc, out, err = self.run_cli("sample", "--once")
        self.assertEqual(rc, 0, err)
        self.assertEqual(fsync.call_count, 2)
        start, sample = self.rows()
        self.assertEqual(start, {"v": 1, "t": "2026-12-06T19:06:00.000Z", "src": "wsl",
                                 "kind": "start", "boot_id": "abcd-ef", "uptime_s": 1234.56})
        self.assertEqual(sample["kind"], "sample")
        self.assertEqual(sample["load1"], 3.5)
        self.assertIn("suite", sample["locks"]["machine"])
        rc, out, _ = self.run_cli("tail", "-n", "1")
        self.assertIn("wsl load 3.50 mem 9000M swap 100M | machine/suite=vulcan main", out)

    def test_sample_refuses_before_the_install(self):
        shutil.rmtree(os.path.join(self.data, "wsl"))
        rc, _, err = self.run_cli("sample", "--once")
        self.assertEqual(rc, 1)
        self.assertIn("elevated install step", err)

    def test_append_never_follows_a_link(self):
        target = os.path.join(self.tmp, "elsewhere")
        os.symlink(target, os.path.join(self.data, "wsl", "wsl-20261206.jsonl"))
        with self.assertRaises(OSError):
            tl.append({"v": 1}, self.clock)
        self.assertFalse(os.path.exists(target))

    def test_prune_keeps_60_days_and_other_files(self):
        d = os.path.join(self.data, "wsl")
        for name in ("wsl-20261006.jsonl", "wsl-20261007.jsonl", "wsl-20261206.jsonl",
                     "win-20200101.jsonl", "wsl-2020.jsonl", "keep.txt"):
            open(os.path.join(d, name), "w").close()
        tl.prune(self.clock)
        self.assertEqual(sorted(os.listdir(d)), ["keep.txt", "win-20200101.jsonl",
                                                 "wsl-2020.jsonl", "wsl-20261007.jsonl",
                                                 "wsl-20261206.jsonl"])

    def test_loop_keeps_the_grid_and_skips_a_stall(self):
        mono = iter([100.0, 101.0, 140.0])  # due 100; after row 1 at 101; after row 2 a stall
        sleeps = []

        def sleep(s):
            sleeps.append(s)
            if len(sleeps) == 2:
                raise KeyboardInterrupt

        with mock.patch.object(tl, "monotonic", lambda: next(mono)), \
                mock.patch.object(tl, "sleep", sleep), \
                self.assertRaises(KeyboardInterrupt):
            tl.main(["sample"])
        self.assertEqual(sleeps, [14.0, 0])
        self.assertEqual(len(self.rows()), 3)


class Disk(Base):
    """C: free space: the win row's `disk`, and the WSL half's toast when it falls under the
    warning line (DISK_MIN_FILE, default 50 GB): once at the crossing, once more per further
    10 GB, re-armed 5 GB over the line."""

    def set_min(self, text):
        with open(tl.DISK_MIN_FILE, "w") as f:
            f.write(text)

    def alert_state(self):
        with open(os.path.join(self.state, "dotclaude", "disk-alert.json")) as f:
            return json.load(f)

    def wsl_rows(self):
        with open(os.path.join(self.data, "wsl", "wsl-20261206.jsonl")) as f:
            return [json.loads(l) for l in f]

    def test_warning_line(self):
        self.assertEqual(tl.disk_min_gb(), 50)  # no file
        for text, want in (("70\n", 70), (" 70 ", 70), ("999999", 999999), ("abc", 50),
                           ("0", 50), ("-5", 50), ("1.5", 50), ("", 50), ("9999999", 50),
                           ("7 0", 50), ("\u0667\u0660", 50), ("70\nabc", 70), ("\n70", 50),
                           ("70\r\n", 70), (" \t70 \r\n", 70), ("70\n# \u00e9", 70),
                           ("7\x000\n", 70), ("\x00" * 64 + "70", 70)):
            self.set_min(text)
            self.assertEqual(tl.disk_min_gb(), want, repr(text))
        os.remove(tl.DISK_MIN_FILE)
        os.mkdir(tl.DISK_MIN_FILE)  # unreadable: the default, never off
        self.assertEqual(tl.disk_min_gb(), 50)
        os.rmdir(tl.DISK_MIN_FILE)
        os.mkfifo(tl.DISK_MIN_FILE)  # a FIFO: no hang, the default
        self.assertEqual(tl.disk_min_gb(), 50)

    def test_levels(self):
        for free, want in ((60, None), (50, None), (49.9, 0), (40.1, 0), (40, 1), (30, 2),
                           (0.5, 4), (0, 5)):
            self.assertEqual(tl.alert_level(free, 50), want, free)

    def test_over_the_line_nothing(self):
        self.free = 60.0
        self.assertEqual(tl.disk_alert(), {})
        self.assertEqual(self.toasts, [])
        self.assertFalse(os.path.exists(os.path.join(self.state, "dotclaude", "disk-alert.json")))

    def test_one_toast_across_ticks(self):
        self.free = 45.04
        first = tl.disk_alert()
        self.assertEqual(first, {"disk_alert": {"free_gb": 45.04, "min_gb": 50, "level": 0}})
        for _ in range(9):
            self.assertEqual(tl.disk_alert(), {})
        self.assertEqual(len(self.toasts), 1)
        self.assertIn("C: has 45.0 GB free, under the 50 GB warning line", self.toasts[0])
        self.assertEqual(self.alert_state(), {"level": 0, "line": 50})  # a restart stays quiet

    def test_each_further_10_gb_then_rearm(self):
        steps = [(45, True), (41, False), (39, True), (42, False), (39, False), (51, False),
                 (44, False), (29.5, True), (54.9, False), (49, False), (55, False), (49, True)]
        for free, toasts in steps:
            self.free = float(free)
            n = len(self.toasts)
            tl.disk_alert()
            self.assertEqual(len(self.toasts) - n, int(toasts), free)

    def test_a_changed_line_starts_afresh(self):
        # The saved level counts steps from the line it was toasted under. Lowered from 100 to
        # 50, a level saved at 95 GB must not hide the new line's crossing...
        self.set_min("100")
        self.free = 95.0
        tl.disk_alert()
        self.set_min("50")
        self.free = 52.0  # over 50 but under 50 + 5: no re-arm
        self.assertEqual(tl.disk_alert(), {})
        self.free = 45.0
        self.assertEqual(tl.disk_alert()["disk_alert"], {"free_gb": 45.0, "min_gb": 50, "level": 0})
        # ...nor, saved at level 5 under 100, every step of the new line down to a full disk.
        self.set_min("100")
        tl.disk_alert()
        self.assertEqual(self.alert_state(), {"level": 5, "line": 100})
        self.set_min("50")
        n = len(self.toasts)
        for free in (40.0, 30.0, 20.0, 10.0):
            self.free = free
            tl.disk_alert()
        self.assertEqual(len(self.toasts) - n, 4)

    def test_a_line_changed_and_changed_back_starts_afresh(self):
        # The docs' try-it, twice: a high line, back to the default, the high line again.
        self.free = 200.0
        self.set_min("1000")
        tl.disk_alert()
        os.remove(tl.DISK_MIN_FILE)
        self.assertEqual(tl.disk_alert(), {})
        self.assertEqual(self.alert_state(), {"level": None, "line": 50})
        self.set_min("1000")
        tl.disk_alert()
        self.assertEqual(len(self.toasts), 2)

    def test_a_line_change_clears_the_old_level_even_when_the_toast_fails(self):
        self.free = 200.0
        self.set_min("1000")
        tl.disk_alert()
        self.toast_error = "toast: powershell exit 1: boom"
        self.set_min("500")
        tl.disk_alert()  # fails, but the 1000 line's level is gone
        self.assertEqual(self.alert_state(), {"level": None, "line": 500})
        self.toast_error = None
        tl.RETRY.update(at=None, error=None)
        self.set_min("1000")
        tl.disk_alert()
        self.assertEqual(len(self.toasts), 2)

    def test_a_climb_over_the_line_ends_a_pending_retry(self):
        self.free = 45.0
        with mock.patch.object(tl, "monotonic", lambda: 1000.0):
            self.toast_error = "toast: powershell exit 1: boom"
            tl.disk_alert()
            self.toast_error = None
            self.free = 51.0
            self.assertEqual(tl.disk_alert(), {})
            self.free = 45.0
            self.assertIn("disk_alert", tl.disk_alert())  # no wait for the old retry time

    def test_the_line_from_the_file(self):
        self.set_min("100")
        self.free = 79.3
        self.assertEqual(tl.disk_alert()["disk_alert"]["min_gb"], 100)
        self.assertIn("under the 100 GB warning line", self.toasts[0])

    def test_a_failed_toast_is_recorded_and_retried_a_minute_on(self):
        # A toast can block for half a minute when interop hangs, and it runs on the row path:
        # after a failure the next try waits TOAST_RETRY s, and each row repeats the error.
        self.free = 45.0
        mono = [1000.0]
        tries = []

        def failing(message):
            tries.append(mono[0])
            raise tl.Refusal("toast: powershell exit 1: boom")
        err = {"disk_alert_error": "toast: powershell exit 1: boom"}
        with mock.patch.object(tl, "monotonic", lambda: mono[0]), \
                mock.patch.object(tl, "toast", failing):
            self.assertEqual(tl.disk_alert(), err)
            for t in (1015.0, 1030.0, 1059.9):
                mono[0] = t
                self.assertEqual(tl.disk_alert(), err)
            mono[0] = 1060.0
            self.assertEqual(tl.disk_alert(), err)
        self.assertEqual(tries, [1000.0, 1060.0])
        self.assertFalse(os.path.exists(os.path.join(self.state, "dotclaude", "disk-alert.json")))
        with mock.patch.object(tl, "monotonic", lambda: 1120.0):
            self.assertIn("disk_alert", tl.disk_alert())
            self.assertEqual(tl.RETRY, {"at": None, "error": None})
        self.assertEqual(len(self.toasts), 1)

    def test_unreadable_free_space_is_recorded(self):
        def fail():
            raise FileNotFoundError(2, "No such file or directory")
        with mock.patch.object(tl, "disk_free_gb", fail):
            self.assertEqual(tl.disk_alert(),
                             {"disk_alert_error": "statvfs /mnt/c: No such file or directory"})
        self.assertEqual(self.toasts, [])

    def test_a_malformed_state_alerts_again(self):
        os.makedirs(os.path.join(self.state, "dotclaude"))
        for bad in ("{", "[]", '{"level": "x"}', '{"level": true}', '{"level": -1}',
                    '{"level": 0}', '{"level": 0, "line": "50"}', '{"level": 0, "line": 70}',
                    "[" * 5000):
            with open(os.path.join(self.state, "dotclaude", "disk-alert.json"), "w") as f:
                f.write(bad)
            self.free = 45.0
            n = len(self.toasts)
            tl.disk_alert()
            self.assertEqual(len(self.toasts), n + 1, bad)

    def test_a_fifo_state_neither_hangs_nor_silences(self):
        os.makedirs(os.path.join(self.state, "dotclaude"))
        os.mkfifo(os.path.join(self.state, "dotclaude", "disk-alert.json"))
        self.free = 45.0
        out = tl.disk_alert()  # read as no state: it toasts, then os.replace puts a file there
        self.assertIn("disk_alert", out)
        self.assertEqual(self.alert_state(), {"level": 0, "line": 50})
        self.assertEqual(len(self.toasts), 1)

    def test_free_space_uses_statvfs_of_c(self):
        # f_bsize, f_frsize, f_blocks, f_bfree, f_bavail, ...: 2**20 free 4 KiB blocks = 4 GiB
        st = os.statvfs_result((4096, 4096, 0, 0, 1 << 20, 0, 0, 0, 0, 255))
        real = load().disk_free_gb  # the unpatched function, from a fresh copy of the module
        with mock.patch("os.statvfs", lambda p: st if p == "/mnt/c" else None):
            self.assertEqual(real(), 4.0)

    def test_sample_rows_carry_the_alert_once(self):
        self.free = 45.0
        rc, _, err = self.run_cli("sample", "--once")
        self.assertEqual(rc, 0, err)
        start, sample = self.wsl_rows()
        self.assertEqual(start["disk_alert"], {"free_gb": 45.0, "min_gb": 50, "level": 0})
        self.assertNotIn("disk_alert", sample)
        rc, out, _ = self.run_cli("tail", "-n", "2")
        self.assertIn("wsl START", out)
        self.assertIn("C: toast at 45.0G free", out)

    def test_the_alert_comes_before_a_failing_append(self):
        # C: full: the row can't be written and the unit restarts every 15 s. The toast must
        # still go out, once.
        self.free = 0.2

        def full(row, t):
            raise OSError(28, "No space left on device")
        with mock.patch.object(tl, "append", full):
            for _ in range(3):
                rc, _, err = self.run_cli("sample", "--once")
                self.assertEqual(rc, 1)
                self.assertIn("No space left", err)
        self.assertEqual(len(self.toasts), 1)

    def test_win_row_and_status_show_c_free(self):
        raw = win("2026-12-06T19:05:50Z", disk={"c_free_gb": 42.13, "c_total_gb": 930.0})
        r = dict(raw, _t=tl.parse_time(raw["t"]))
        self.assertTrue(tl.fmt_row(r).endswith("fans 900/1200 | C: 42.1G free"), tl.fmt_row(r))
        self.put("win", "20261206", [raw])
        self.put("wsl", "20261206", [wsl("2026-12-06T19:05:55Z")])
        _, out, _ = self.run_cli("status")
        self.assertIn("C: 42.1 GB free of 930 GB (warns under 50 GB)", out)

    def test_status_shows_a_failing_alert(self):
        self.put("win", "20261206", [win("2026-12-06T19:05:50Z")])
        self.put("wsl", "20261206", [wsl("2026-12-06T19:05:55Z",
                                         disk_alert_error="toast: powershell exit 1: x")])
        rc, out, _ = self.run_cli("status")
        self.assertEqual(rc, 1)
        self.assertIn("C: low-disk alert failing: toast: powershell exit 1: x", out)

    def test_old_rows_without_disk_print_nothing_for_it(self):
        r = win("2026-12-06T19:00:00Z")
        r["_t"] = tl.parse_time(r["t"])
        self.assertNotIn("C:", tl.fmt_row(r))
        r = win("2026-12-06T19:00:00Z", disk=None)
        r["_t"] = tl.parse_time(r["t"])
        self.assertNotIn("C:", tl.fmt_row(r))


RUN_WIN = tl.run_win  # the real ones, before any test patches them
RUN_WSL_TO_WIN = tl.wsl_to_win


class Toast(unittest.TestCase):
    """The real toast(): notify-toast.ps1 from the checkout, by System32's powershell.exe."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.calls = []
        for name, value in (("STATE", self.tmp),
                            ("wsl_to_win", lambda p: "\\\\wsl.localhost\\U" + p.replace("/", "\\")),
                            ("run_win", self.fake_run)):
            p = mock.patch.object(tl, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.rc = 0

    def fake_run(self, argv, timeout=30, hint=tl.SETUP_HINT):
        self.calls.append((argv, timeout))
        return subprocess.CompletedProcess(argv, self.rc, "", "bad thing\n")

    def test_argv(self):
        tl.toast("C: has 1.0 GB free")
        ((argv, timeout),) = self.calls
        self.assertEqual(argv[:6], [tl.POWERSHELL, "-NoProfile", "-NonInteractive",
                                    "-ExecutionPolicy", "Bypass", "-File"])
        self.assertTrue(argv[0].startswith("/mnt/c/Windows/System32/"))
        self.assertTrue(argv[6].endswith("\\notify-toast.ps1"))
        self.assertEqual(argv[7:], ["-Message", "C: has 1.0 GB free"])
        self.assertEqual(tl.TOAST_PS1, os.path.join(REPO, "notify-toast.ps1"))
        self.assertEqual(timeout, 20)  # with wslpath's and the mute check's 5 s: under 30 s

    def test_helper_timeouts(self):
        seen = []

        def run(argv, **kw):
            seen.append((os.path.basename(argv[0]) if argv[0] != sys.executable else "python",
                         kw.get("timeout")))
            return subprocess.CompletedProcess(argv, 0, "x\n" if "wslpath" in argv[0] else "1 1 -\n", "")
        self.mute({"sound": {"since": 1, "until": None}})
        with mock.patch.object(tl.subprocess, "run", run):
            RUN_WSL_TO_WIN("/x")
            tl.sound_muted()
        self.assertEqual(seen, [("wslpath", 5), ("python", 5)])

    def test_failure_refuses(self):
        self.rc = 1
        with self.assertRaisesRegex(tl.Refusal, "powershell exit 1: bad thing"):
            tl.toast("x")

    def test_a_missing_powershell_names_no_setup_step(self):
        # The unit runs the toast; "run setup outside the sandbox" would point the wrong way.
        with mock.patch.object(tl, "run_win", RUN_WIN), \
                mock.patch.object(tl, "POWERSHELL", os.path.join(self.tmp, "nope.exe")):
            with self.assertRaises(tl.Refusal) as e:
                tl.toast("x")
        self.assertIn("nope.exe", str(e.exception))
        self.assertNotIn("setup", str(e.exception))

    def mute(self, flag):
        os.makedirs(os.path.join(self.tmp, "dotclaude"), exist_ok=True)
        with open(os.path.join(self.tmp, "dotclaude", "mute.json"), "w") as f:
            json.dump(flag, f)

    def test_sound_mute_makes_it_silent_toast_mute_does_not_skip_it(self):
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.tmp}):
            tl.toast("a")
            self.mute({"sound": {"since": 1, "until": None}})
            tl.toast("b")
            self.mute({"toast": {"since": 1, "until": None}})
            tl.toast("c")
        self.assertEqual([c[0][-1] for c in self.calls], ["a", "-Silent", "c"])


class Executable(unittest.TestCase):
    def test_runs_isolated_and_is_executable(self):
        with open(CLI) as f:
            self.assertEqual(f.readline(), "#!/usr/bin/python3 -I\n")
        self.assertTrue(os.stat(CLI).st_mode & stat.S_IXUSR)


if __name__ == "__main__":
    unittest.main()


# ---- setup's half: stage and verify-install, on fakes for every Windows program -----------------

import base64
import hashlib
import subprocess
import zipfile

USER = "S-1-5-21-1-2-3-1001"
OTHER = "S-1-5-21-1-2-3-1002"
ADMINS, SYSTEM = "S-1-5-32-544", "S-1-5-18"


def sha(b):
    return hashlib.sha256(b).hexdigest()


class Setup(Base):
    """WIN_SRC is a temp copy with synthetic DLL pins (the real pins name the real release's
    bytes); ROOT stands in for C:\\Program Files\\dotclaude-thermal-log."""

    def setUp(self):
        super().setUp()
        self.src = os.path.join(self.tmp, "src")
        os.makedirs(self.src)
        self.dlls = {"LibreHardwareMonitorLib.dll": b"lib bytes", "HidSharp.dll": b"hid bytes"}
        pins = "# synthetic\n" + "".join(f"{sha(b)}  {n}\n" for n, b in self.dlls.items())
        self.files = {"install.ps1": b"# install\n", "sampler.ps1": b"# sampler\n",
                      "lhm-pins.txt": pins.encode()}
        for n, b in self.files.items():
            with open(os.path.join(self.src, n), "wb") as f:
                f.write(b)
        self.zip = os.path.join(self.tmp, "lhm.zip")
        with zipfile.ZipFile(self.zip, "w") as z:
            for n, b in self.dlls.items():
                z.writestr(n, b)
            z.writestr("OxyPlot.dll", b"ui")
        with open(self.zip, "rb") as f:
            zsha = sha(f.read())
        self.temp = os.path.join(self.tmp, "c", "Users", "u", "Temp")
        os.makedirs(self.temp)
        self.root = os.path.join(self.tmp, "root")
        self.pawnio = True
        for name, value in (("WIN_SRC", self.src), ("LHM_ZIP_SHA256", zsha), ("ROOT", self.root),
                            ("win_temp", lambda: "C:\\Users\\u\\Temp"),
                            ("wsl_of", lambda p: os.path.join(self.temp, p.split("\\")[-1])),
                            ("user_sid", lambda: USER),
                            ("pawnio_installed", lambda: self.pawnio),
                            ("nvidia_smi_present", lambda: True)):
            p = mock.patch.object(tl, name, value)
            p.start()
            self.addCleanup(p.stop)

    # stage

    def test_stage_writes_hashed_bytes_and_the_command_pins_them(self):
        rc, out, err = self.run_cli("stage", "--lhm-zip", self.zip)
        self.assertEqual(rc, 0, err)
        stage, b64, cmd = out.split("\n", 2)
        self.assertRegex(os.path.basename(stage), r"^dotclaude-thermal-log-stage-[0-9a-f]{12}$")
        self.assertEqual(sorted(os.listdir(stage)), ["install.ps1", "lhm-pins.txt", "lib",
                                                     "sampler.ps1"])
        self.assertEqual(sorted(os.listdir(os.path.join(stage, "lib"))), sorted(self.dlls))
        for n, b in self.files.items():
            with open(os.path.join(stage, n), "rb") as f:
                self.assertEqual(f.read(), b)
        self.assertEqual(base64.b64decode(b64).decode("utf-16-le"), cmd.rstrip("\n"))
        for n in self.files:
            self.assertIn(sha(self.files[n]), cmd)
        self.assertIn(f"-UserSid '{USER}'", cmd)
        self.assertIn("$s = 'C:\\Users\\u\\Temp\\dotclaude-thermal-log-stage-", cmd)
        self.assertIn("[scriptblock]::Create([Text.Encoding]::UTF8.GetString($b))", cmd)
        self.assertTrue(cmd.startswith(
            "$env:PSModulePath = 'C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\Modules'; "))

    def test_stage_refuses_another_zip(self):
        with mock.patch.object(tl, "LHM_ZIP_SHA256", "0" * 64):
            rc, _, err = self.run_cli("stage", "--lhm-zip", self.zip)
        self.assertEqual(rc, 1)
        self.assertIn("is not LibreHardwareMonitor v0.9.6", err)
        self.assertEqual(os.listdir(self.temp), [])

    def test_stage_refuses_without_pawnio(self):
        self.pawnio = False
        rc, _, err = self.run_cli("stage", "--lhm-zip", self.zip)
        self.assertEqual(rc, 1)
        self.assertIn("PawnIO driver is not installed", err)

    def test_stage_refuses_a_dll_that_drifts_from_its_pin(self):
        pins = f"{'0' * 64}  LibreHardwareMonitorLib.dll\n"
        with open(os.path.join(self.src, "lhm-pins.txt"), "w") as f:
            f.write(pins)
        rc, _, err = self.run_cli("stage", "--lhm-zip", self.zip)
        self.assertEqual(rc, 1)
        self.assertIn("doesn't match lhm-pins.txt", err)

    def test_stage_missing_zip(self):
        rc, _, err = self.run_cli("stage", "--lhm-zip", os.path.join(self.tmp, "none.zip"))
        self.assertEqual(rc, 1)
        self.assertIn("No such file", err)

    def test_elevated_command_refuses_a_quote(self):
        with self.assertRaises(tl.Refusal):
            tl.elevated_command("C:\\it's", "a", "b", "c", USER)

    def test_pins_parse(self):
        with self.assertRaises(tl.Refusal):
            tl.read_pins("abc  x.dll\n")
        with self.assertRaises(tl.Refusal):
            tl.read_pins(f"{'a' * 64}  Other.dll\n")
        self.assertEqual(tl.read_pins(f"# c\n\n{'a' * 64}  LibreHardwareMonitorLib.dll\n"),
                         {"LibreHardwareMonitorLib.dll": "a" * 64})

    def test_real_pins_file_parses_and_names_the_library(self):
        with mock.patch.object(tl, "WIN_SRC", os.path.join(REPO, "thermal-log-win")):
            pins = tl.read_pins(tl.source("lhm-pins.txt").decode("ascii"))
        self.assertEqual(pins["LibreHardwareMonitorLib.dll"],
                         "6ebc194316536ba61af5be24508ad9fcbb2ecc685e716c12e787c79530f66bf0")
        self.assertNotIn("OxyPlot.dll", pins)

    # verify-install: code

    def install_root(self):
        os.makedirs(os.path.join(self.root, "lib"))
        with open(os.path.join(self.root, "sampler.ps1"), "wb") as f:
            f.write(self.files["sampler.ps1"])
        for n, b in self.dlls.items():
            with open(os.path.join(self.root, "lib", n), "wb") as f:
                f.write(b)

    def test_code_matches(self):
        self.install_root()
        self.assertEqual(tl.code_problems(), [])

    def test_code_drift_extra_and_missing(self):
        self.install_root()
        with open(os.path.join(self.root, "sampler.ps1"), "ab") as f:
            f.write(b"evil\n")
        os.unlink(os.path.join(self.root, "lib", "HidSharp.dll"))
        open(os.path.join(self.root, "lib", "extra.dll"), "w").close()
        problems = tl.code_problems()
        self.assertEqual(len(problems), 3, problems)
        self.assertRegex(problems[0], r"^lib/HidSharp.dll: ")
        self.assertRegex(problems[1], r"^sampler.ps1: differs from the checkout's")
        self.assertEqual(problems[2], "lib/extra.dll: not ours")

    def test_code_missing_root(self):
        self.assertEqual(tl.code_problems(), [f"{tl.WIN_ROOT}: missing"])

    # verify-install: ACLs

    def entry(self, path, owner=ADMINS, reparse=False, aces=None):
        return {"path": path, "missing": False, "dir": True, "reparse": reparse, "owner": owner,
                "aces": aces if aces is not None else [
                    {"sid": SYSTEM, "rights": 0x1F01FF, "allow": True},
                    {"sid": ADMINS, "rights": 0x1F01FF, "allow": True},
                    {"sid": "S-1-5-32-545", "rights": 0x1200A9, "allow": True}]}

    def test_acls_clean(self):
        wsl_dir = self.entry(tl.WIN_DATA + "\\wsl")
        wsl_dir["aces"].append({"sid": USER, "rights": 0x1301BF, "allow": True})
        self.assertEqual(tl.acl_problems([self.entry(tl.WIN_ROOT), self.entry(tl.WIN_DATA),
                                          wsl_dir], USER), [])

    def test_acls_flag_writers_owners_links_and_missing(self):
        user_write = {"sid": USER, "rights": 0x1301BF, "allow": True}
        deny = {"sid": OTHER, "rights": 0x1F01FF, "allow": False}
        root = self.entry(tl.WIN_ROOT)
        root["aces"] += [user_write, deny]
        wsl_other = self.entry(tl.WIN_DATA + "\\wsl")
        wsl_other["aces"].append({"sid": OTHER, "rights": 0x2, "allow": True})
        problems = tl.acl_problems([
            root, self.entry(tl.WIN_DATA, owner=USER), self.entry(tl.WIN_ROOT + "\\lib", reparse=True),
            wsl_other, {"path": tl.WIN_ROOT + "\\sampler.ps1", "missing": True}], USER)
        self.assertEqual(problems, [
            f"{tl.WIN_ROOT}: {USER} may write it (rights 0x1301bf)",
            f"{tl.WIN_DATA}: owner {USER} is not an administrator",
            f"{tl.WIN_ROOT}\\lib: a link or junction",
            f"{tl.WIN_DATA}\\wsl: {OTHER} may write it (rights 0x2)",
            f"{tl.WIN_ROOT}\\sampler.ps1: missing"])

    def test_read_only_rights_pass(self):
        e = self.entry(tl.WIN_ROOT)
        e["aces"].append({"sid": OTHER, "rights": 0x1200A9, "allow": True})  # read and execute
        self.assertEqual(tl.acl_problems([e], USER), [])

    def test_acl_script_names_the_real_paths(self):
        script = tl.ACL_SCRIPT.replace("ROOT", tl.WIN_ROOT).replace("DATA", tl.WIN_DATA)
        self.assertIn("@('C:\\Program Files\\dotclaude-thermal-log', "
                      "'C:\\ProgramData\\dotclaude-thermal-log', "
                      "'C:\\ProgramData\\dotclaude-thermal-log\\wsl')", script)

    # verify-install: the task

    TASK_XML = ('<?xml version="1.0" encoding="UTF-16"?>\n'
                '<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">'
                '<Principals><Principal id="Author"><UserId>{uid}</UserId></Principal></Principals>'
                '<Actions Context="Author"><Exec><Command>{cmd}</Command>'
                '<Arguments>{args}</Arguments></Exec></Actions></Task>')
    GOOD_ARGS = ('-NoProfile -NonInteractive -ExecutionPolicy Bypass -File '
                 '"C:\\Program Files\\dotclaude-thermal-log\\sampler.ps1"')

    def task(self, rc=0, out="", err=""):
        return mock.patch.object(tl, "run_win",
                                 lambda argv, timeout=30: subprocess.CompletedProcess(argv, rc, out, err))

    def test_task_good(self):
        xml = self.TASK_XML.format(uid=SYSTEM, cmd=tl.WIN_POWERSHELL, args=self.GOOD_ARGS)
        with self.task(out="\ufeff" + xml):
            self.assertEqual(tl.task_problems(), [])

    def test_task_wrong_action_or_principal(self):
        xml = self.TASK_XML.format(uid=USER, cmd="C:\\Users\\u\\evil.exe", args="")
        with self.task(out=xml):
            problems = tl.task_problems()
        self.assertEqual(len(problems), 2, problems)
        self.assertIn("not the installed sampler", problems[0])
        self.assertIn("not run as SYSTEM", problems[1])

    def test_task_query_failure_in_any_language_is_no_problem(self):
        for err in ("ERROR: Access is denied.\n", "FEHLER: Zugriff verweigert\n", ""):
            with self.task(rc=1, err=err), contextlib.redirect_stderr(io.StringIO()) as e:
                self.assertEqual(tl.task_problems(), [])
            self.assertIn("the fresh row stands in", e.getvalue())

    # verify-install: the whole check

    def test_verify_install_waits_for_a_fresh_row(self):
        self.install_root()
        clean = [self.entry(tl.WIN_ROOT), self.entry(tl.WIN_DATA), self.entry(tl.WIN_DATA + "\\wsl")]
        mono = iter([0.0, 1.0, 6.0])
        slept = []

        def sleep(s):
            slept.append(s)
            self.put("win", "20261206", [win("2026-12-06T19:05:55Z")])

        with mock.patch.object(tl, "ps_json", lambda script: clean), \
                mock.patch.object(tl, "task_problems", lambda: []), \
                mock.patch.object(tl, "monotonic", lambda: next(mono)), \
                mock.patch.object(tl, "sleep", sleep):
            rc, out, err = self.run_cli("verify-install", "--wait", "30")
        self.assertEqual(rc, 0, err)
        self.assertEqual(slept, [5])
        self.assertIn("verified:", out)

    def test_verify_install_retries_a_failed_windows_call(self):
        self.install_root()
        self.put("win", "20261206", [win("2026-12-06T19:05:55Z")])
        clean = [self.entry(tl.WIN_ROOT), self.entry(tl.WIN_DATA), self.entry(tl.WIN_DATA + "\\wsl")]
        calls = []

        def ps_json(script):
            calls.append(1)
            if len(calls) == 1:
                raise tl.Refusal("powershell exit 1: UtilAcceptVsock: accept4 failed 110")
            return clean

        mono = iter([0.0, 1.0, 6.0])
        with mock.patch.object(tl, "ps_json", ps_json), \
                mock.patch.object(tl, "task_problems", lambda: []), \
                mock.patch.object(tl, "monotonic", lambda: next(mono)), \
                mock.patch.object(tl, "sleep", lambda s: None):
            rc, out, err = self.run_cli("verify-install", "--wait", "30")
        self.assertEqual(rc, 0, err)
        self.assertEqual(len(calls), 2)

    def test_verify_install_reports_every_problem(self):
        self.install_root()
        bad = [self.entry(tl.WIN_ROOT, owner=USER)]
        with mock.patch.object(tl, "ps_json", lambda script: bad), \
                mock.patch.object(tl, "task_problems", lambda: ["task x: not run as SYSTEM"]):
            rc, out, err = self.run_cli("verify-install")
        self.assertEqual(rc, 1)
        self.assertIn("is not an administrator", err)
        self.assertIn("not run as SYSTEM", err)
        self.assertNotIn("verified", out)


def _proc_version():
    try:
        with open("/proc/version") as f:
            return f.read().lower()
    except OSError:
        return ""


class SetupScript(unittest.TestCase):
    SCRIPT = os.path.join(REPO, "setup-thermal-log.sh")

    def run_setup(self, *args, home=None):
        env = {"PATH": "/usr/bin:/bin", "HOME": home or tempfile.mkdtemp()}
        if home is None:
            self.addCleanup(shutil.rmtree, env["HOME"], True)
        return subprocess.run(["bash", self.SCRIPT, *args], capture_output=True, text=True,
                              env=env, timeout=30)

    def test_usage(self):
        for args in ((), ("--bogus",), ("--lhm-zip",)):
            p = self.run_setup(*args)
            self.assertEqual(p.returncode, 2, args)
            self.assertIn("usage: ./setup-thermal-log.sh --lhm-zip PATH", p.stderr)

    def test_windows_only_needs_the_zip(self):
        for args in (("--windows-only",), ("--windows-only", "--verify")):
            p = self.run_setup(*args)
            self.assertEqual(p.returncode, 2, args)

    @unittest.skipUnless(os.path.exists("/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe")
                         and "microsoft" in _proc_version(), "WSL only")
    def test_windows_only_skips_the_link_check(self):
        # No ~/.local/bin/thermal-log at all: the full install refuses on it; --windows-only gets
        # past it to the zip check.
        home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, home, True)
        p = self.run_setup("--lhm-zip", "/nonexistent.zip", home=home)
        self.assertIn("must link to", p.stderr)
        def run_from(git_is_dir):
            d = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, d, True)
            if git_is_dir:
                os.makedirs(os.path.join(d, ".git"))
            else:  # a worktree's .git is a file naming its git dir
                with open(os.path.join(d, ".git"), "w") as f:
                    f.write("gitdir: /somewhere/.git/worktrees/x\n")
            os.makedirs(os.path.join(d, "bin"))
            shutil.copy(self.SCRIPT, d)
            return subprocess.run(["bash", os.path.join(d, "setup-thermal-log.sh"),
                                   "--windows-only", "--lhm-zip", "/nonexistent.zip"],
                                  capture_output=True, text=True,
                                  env={"PATH": "/usr/bin:/bin", "HOME": home}, timeout=30)

        p = run_from(git_is_dir=False)  # a worktree: refused before anything else
        self.assertEqual(p.returncode, 1)
        self.assertIn("runs only from a plain git clone", p.stderr)
        self.assertNotIn("must link to", p.stderr)
        p = run_from(git_is_dir=True)  # a plain clone: past that check to the zip check
        self.assertEqual(p.returncode, 1)
        self.assertIn("no file at /nonexistent.zip", p.stderr)

    @unittest.skipUnless(os.path.exists("/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe")
                         and "microsoft" in _proc_version(), "WSL only")
    def test_refuses_unless_the_link_leads_to_this_checkout(self):
        home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, home, True)
        os.makedirs(os.path.join(home, ".local", "bin"))
        p = self.run_setup("--verify", home=home)
        self.assertEqual(p.returncode, 1)
        self.assertIn("must link to", p.stderr)
        os.symlink("/usr/bin/true", os.path.join(home, ".local", "bin", "thermal-log"))
        p = self.run_setup("--verify", home=home)
        self.assertIn("must link to", p.stderr)
