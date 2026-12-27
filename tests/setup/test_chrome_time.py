"""bin/chrome-time: timed Chrome runs, A/B, from traces (stdlib only).

`read` is tested on synthetic traces built here: the real ones (lane lowend's sitting) hold
Sapphire's URLs and code names, and the repo is public; their parity run is in the lane's
artifacts. `ab`'s driving is tested on a fake CDP object that records each call and answers as
Chrome does, with chrome-bg's real module for its signal waits; nothing launches Chrome."""
import contextlib
import gzip
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import _host

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLI = os.path.join(REPO, "bin", "chrome-time")


def load():
    loader = importlib.machinery.SourceFileLoader("chrome_time", CLI)
    spec = importlib.util.spec_from_loader("chrome_time", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


ct = load()
PID, TID = 10, 20


# The waits poll for stop signals with chrome-bg's signal.sigtimedwait, which macOS's Python lacks;
# only `ab` waits, and it drives Windows Chrome from WSL2.
WSL_ONLY = unittest.skipIf(_host.DARWIN, "chrome-time ab is WSL2 only; macOS's Python has no "
                                         "signal.sigtimedwait, which its waits use")


# ---- a synthetic trace ----------------------------------------------------------------------

def task(ts, dur, pid=PID, tid=TID):
    return {"name": "RunTask", "ph": "X", "pid": pid, "tid": tid, "ts": ts, "dur": dur}


def child(name, ts, dur, pid=PID, tid=TID):
    return {"name": name, "ph": "X", "pid": pid, "tid": tid, "ts": ts, "dur": dur}


def dispatch(kind, ts, dur, pid=PID, tid=TID):
    return {"name": "EventDispatch", "ph": "X", "pid": pid, "tid": tid, "ts": ts, "dur": dur,
            "args": {"data": {"type": kind}}}


def frame(ts, state="STATE_PRESENTED_ALL", pid=PID):
    return {"name": "PipelineReporter", "ph": "b", "pid": pid, "tid": 99, "ts": ts,
            "id2": {"local": "0x1"}, "args": {"frame_reporter": {"state": state}}}


T0 = 1_000_000  # the press, in us


def dive():
    """A press at T0 inside an 800 ms task; rAF tasks at +850 (two rAFs in it), +900 and +1000;
    a 70 ms task at +2000 in the window and a 90 ms one at +900 exactly (outside it); a short
    click before it all; full frames at +5 and +820 and a compositor-only one at +400 between
(a stall from +400 to +820); the trace ends at +5001."""
    ms = 1000
    return [
        task(T0 - 600 * ms, 20 * ms), dispatch("click", T0 - 590 * ms, 1 * ms),
        task(T0 - 10 * ms, 800 * ms), dispatch("click", T0, 700 * ms),
        child("FireAnimationFrame", T0 + 100 * ms, 5 * ms),  # inside the press's own task
        child("UpdateLayoutTree", T0 + 300 * ms, 40 * ms), child("Layout", T0 + 350 * ms, 10 * ms),
        task(T0 + 850 * ms, 30 * ms), child("FireAnimationFrame", T0 + 851 * ms, 2 * ms),
        child("FireAnimationFrame", T0 + 860 * ms, 2 * ms),
        task(T0 + 900 * ms, 90 * ms), child("FireAnimationFrame", T0 + 901 * ms, 3 * ms),
        task(T0 + 1000 * ms, 20 * ms), child("FireAnimationFrame", T0 + 1001 * ms, 3 * ms),
        task(T0 + 2000 * ms, 70 * ms), child("Paint", T0 + 2010 * ms, 6 * ms),
        task(T0 + 2100 * ms, 60 * ms, tid=TID + 1),  # another thread: never this input's
        frame(T0 + 5 * ms), frame(T0 + 400 * ms, "STATE_PRESENTED_PARTIAL"),
        frame(T0 + 820 * ms), frame(T0 + 500 * ms, "STATE_PRESENTED_PARTIAL", pid=PID + 1),
        task(T0 + 5000 * ms, 1 * ms, tid=TID + 1),  # the trace runs past --until
    ]


class Measure(unittest.TestCase):
    def test_the_dive(self):
        m = ct.measure(dive())
        self.assertEqual(m["input"], 800)       # the task holding the longest click
        self.assertEqual(m["dispatch"], 700)
        self.assertEqual((m["inputs"], m["picked"]), (2, 2))
        # The rAF inside the press's task is not a frame after it; two rAFs in one task are one.
        self.assertEqual(m["frame_ends"], [880, 990, 1020])
        self.assertEqual(m["frame2"], 990)
        # The window opens strictly after 900 ms: the 90 ms task at +900 is outside it.
        self.assertEqual((m["window"], m["window_at"]), (70, 2000))
        # The compositor-only frame at +400 opens a stall that the full frame at +820 ends; the
        # other process's compositor-only frame is not this page's.
        self.assertEqual(m["gap"], 420)
        self.assertEqual(m["gaps"], [{"at": 400, "ms": 420}])
        self.assertEqual((m["end"], m["short"]), (5001, False))
        longs = {t["at"]: t for t in m["long_tasks"]}
        self.assertEqual(sorted(longs), [-10, 900, 2000])
        self.assertEqual((longs[-10]["style"], longs[-10]["layout"], longs[-10]["raf"]), (40, 10, 5))
        self.assertEqual(longs[2000]["paint"], 6)

    def test_the_options(self):
        m = ct.measure(dive(), {"pick": "first", "window": [0, 100], "frame": 3})
        self.assertEqual(m["input"], 20)  # the first click's task
        # From the click at -590: the 800 ms task (it runs a rAF too), +850, then +900's end.
        self.assertEqual(m["frame3"], 1580)
        self.assertIsNone(m["window"])  # nothing starts within 100 ms after it
        self.assertEqual(ct.measure(dive(), {"pick": "last"})["input"], 800)
        self.assertEqual([t["at"] for t in ct.measure(dive(), {"long": 85})["long_tasks"]],
                         [-10, 900])

    def test_stalls_are_runs_of_frames_without_the_main_thread(self):
        stuck = [task(0, 4_000_000), dispatch("click", 0, 3_990_000)]
        partial = [frame(5000 + k * 100_000, "STATE_PRESENTED_PARTIAL") for k in range(40)]
        # A run from +5 to the full frame at +3950.
        self.assertEqual(ct.measure(stuck + partial + [frame(3_950_000)])["gap"], 3945)
        # No full frame before --until: the run ends at its last frame (+3905).
        self.assertEqual(ct.measure(stuck + partial)["gap"], 3900)
        self.assertEqual(ct.measure(stuck + partial, {"until": 1000})["gap"], 900)
        # Idle between two full frames is no stall, nor is the idle tail after the last one.
        idle = [task(0, 20_000), dispatch("click", 0, 10_000), frame(5000), frame(3_000_000)]
        self.assertEqual(ct.measure(idle)["gap"], 0)
        # A frame nothing wanted ends a run: +100 to +200.
        ended = idle + [frame(100_000, "STATE_DROPPED"), frame(200_000, "STATE_PRESENTED_PARTIAL"),
                        frame(300_000, "STATE_NO_UPDATE_DESIRED")]
        self.assertEqual(ct.measure(ended)["gap"], 100)

    def test_no_frames_no_gap(self):
        bare = [task(0, 20_000), dispatch("click", 0, 10_000), task(5_000_000, 1)]
        self.assertIsNone(ct.measure(bare)["gap"])
        self.assertIsNone(ct.measure(bare + [frame(5000, pid=PID + 1)])["gap"])  # not this page

    def test_the_other_key_name_and_odd_states(self):
        other = dict(frame(100_000, "STATE_PRESENTED_PARTIAL"))
        other["args"] = {"chrome_frame_reporter": other["args"]["frame_reporter"]}
        base = [task(0, 20_000), dispatch("click", 0, 10_000), frame(300_000)]
        self.assertEqual(ct.measure(base + [other])["gap"], 200)
        odd = [dict(frame(5000), args={"frame_reporter": {}}),
               dict(frame(5000), args={"frame_reporter": {"state": 7}}), frame(5000, "STATE_DROPPED")]
        self.assertEqual(ct.measure(base + odd)["gap"], 295)  # the odd ones are skipped

    def test_a_cut_task_says_so(self):
        self.assertFalse(ct.measure(dive())["cut"])
        ended = dive() + [task(T0 + 3950 * 1000, 1000 * 1000)]  # ends +4950, 51 ms before the end
        self.assertFalse(ct.measure(ended)["cut"])
        self.assertTrue(ct.measure(dive() + [task(T0 + 3950 * 1000, 1002 * 1000)])["cut"])
        open_task = {"name": "RunTask", "ph": "B", "pid": PID, "tid": TID, "ts": T0 + 3000 * 1000}
        self.assertTrue(ct.measure(dive() + [open_task])["cut"])
        closed = [open_task, dict(open_task, ph="E", ts=T0 + 3100 * 1000)]
        self.assertFalse(ct.measure(dive() + closed)["cut"])
        # DevTools saves hold instant RunTask markers (ph I, no dur): no task, so never cut.
        marker = {"name": "RunTask", "ph": "I", "s": "t", "pid": PID, "tid": TID,
                  "ts": T0 + 3000 * 1000}
        self.assertFalse(ct.measure(dive() + [marker])["cut"])
        # The task running when tracing stopped, begun after the read: not this read's.
        stopped = dict(open_task, ts=T0 + 4900 * 1000)
        self.assertFalse(ct.measure(dive() + [stopped])["cut"])
        late = dive() + [task(T0 + 4600 * 1000, 401 * 1000)]  # starts after the read: not ours
        self.assertFalse(ct.measure(late)["cut"])

    def test_the_drop_mark_is_where_the_read_stops(self):
        drop = {"name": "chrome-time:drop", "ph": "R", "pid": PID, "tid": TID,
                "ts": T0 + 4000 * 1000}
        m = ct.measure(dive() + [drop])  # the trace runs on to +5001, but at 1x from +4000
        self.assertEqual((m["end"], m["short"]), (4000, True))
        late = dict(drop, ts=T0 + 4600 * 1000)
        self.assertFalse(ct.measure(dive() + [late])["short"])
        # The mark runs only once the main thread is free, so a task ending 20 ms before it
        # ran to completion, and the mark's own task is no cut.
        before = [late, task(T0 + 4400 * 1000, 180 * 1000)]  # ends at +4580
        self.assertFalse(ct.measure(dive() + before)["cut"])
        # The +1000 task holds a mark at +1010, inside a read that ends at +1001: it is the
        # mark's own task, which the CUT_MS rule would flag.
        own = ct.measure(dive() + [dict(drop, ts=T0 + 1010 * 1000)],
                         {"until": 1001, "window": [900, 1001]})
        self.assertEqual((own["short"], own["cut"]), (False, False))
        # A task begun and never ended still is, mark or not.
        begun = {"name": "RunTask", "ph": "B", "pid": PID, "tid": TID, "ts": T0 + 4400 * 1000}
        self.assertTrue(ct.measure(dive() + [late, begun])["cut"])
        # With no mark (a DevTools save) a task ending within CUT_MS of the end is still cut.
        self.assertTrue(ct.measure(dive() + [task(T0 + 4400 * 1000, 580 * 1000)])["cut"])
        self.assertEqual((ct.measure(dive() + [late])["marked"], ct.measure(dive())["marked"]),
                         (True, False))
        # A mark on another thread is not the input's: no mark at all.
        other = dict(late, tid=TID + 1)
        self.assertEqual((ct.measure(dive() + [other])["marked"],
                          ct.measure(dive() + [other])["end"]), (False, 5001))

    def test_no_frame_after_the_drop(self):
        # A frame after the throttle drops to 1x is no 6x frame end.
        drop = {"name": "chrome-time:drop", "ph": "R", "pid": PID, "tid": TID,
                "ts": T0 + 895 * 1000}  # between the +850 and +900 rAF tasks
        m = ct.measure(dive() + [drop])
        self.assertEqual(m["frame_ends"], [880])
        self.assertIsNone(m["frame2"])
        self.assertEqual(ct.measure(dive() + [dict(drop, ts=T0 + 4600 * 1000)])["frame2"], 990)

    def test_a_short_trace_says_so(self):
        m = ct.measure([task(0, 20_000), dispatch("click", 0, 10_000), task(3_000_000, 1)])
        self.assertEqual((m["end"], m["short"]), (3000.001, True))
        self.assertFalse(ct.measure(dive(), {"until": 1000, "window": [0, 4000]})["short"])

    def test_no_input_no_number(self):
        with self.assertRaisesRegex(ct.Fail, "no keydown EventDispatch"):
            ct.measure(dive(), {"input": "keydown"})
        orphan = [dispatch("click", T0, 5000), task(T0 + 10, 10)]
        with self.assertRaisesRegex(ct.Fail, "no main-thread task holds the click"):
            ct.measure(orphan)

    def test_malformed_events_are_skipped(self):
        events = dive() + [None, "x", {"name": "RunTask", "ts": "1", "dur": 5},
                           {"name": "EventDispatch", "args": {"data": {"type": "click"}}, "ts": 1,
                            "dur": True}]
        self.assertEqual(ct.measure(events)["input"], 800)


class LoadTrace(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)

    def path(self, name, data):
        p = os.path.join(self.dir, name)
        with open(p, "wb") as f:
            f.write(data)
        return p

    def test_gzip_under_a_json_name_and_both_shapes(self):
        doc = {"traceEvents": dive(), "metadata": {"cpuThrottling": 6}}
        ev, meta = ct.load_trace(self.path("a.json", gzip.compress(json.dumps(doc).encode())))
        self.assertEqual((len(ev), meta), (len(dive()), {"cpuThrottling": 6}))
        ev, meta = ct.load_trace(self.path("b.json", json.dumps(dive()).encode()))
        self.assertEqual((len(ev), meta), (len(dive()), {}))

    def test_not_a_trace(self):
        bad = gzip.compress(b"[]" * 100)
        bad = bad[:10] + b"\xff" + bad[11:]  # a corrupt deflate body: zlib.error
        for name, data in [("c", b"{"), ("d", b'{"x": 1}'), ("e", b"\x1f\x8bnot gzip"),
                           ("f", bad)]:
            with self.assertRaises(ct.Fail):
                ct.load_trace(self.path(name, data))
        with self.assertRaises(ct.Fail):
            ct.load_trace(os.path.join(self.dir, "missing"))

    def run_cli(self, *args):
        return subprocess.run([sys.executable, CLI, *args], capture_output=True, text=True,
                              timeout=60)

    def test_cli_read(self):
        good = self.path("a1.json", json.dumps({"traceEvents": dive(),
                                                "metadata": {"cpuThrottling": 6}}).encode())
        r = self.run_cli("read", good)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("== a1.json: CPU 6x, 2 click input(s), picked #2", r.stdout)
        bare = self.path("c1.json", json.dumps(dive()).encode())
        self.assertIn("== c1.json: CPU ?x", self.run_cli("read", bare).stdout)  # unknown
        self.assertIn("input task 800 | animation-frame tasks end +880, +990, +1020", r.stdout)
        self.assertIn("frame gap +400 ms: 420 ms", r.stdout)
        bad = self.path("b1.json", json.dumps([task(1, 2)]).encode())
        r = self.run_cli("read", "--json", good, bad)
        self.assertEqual(r.returncode, 1)
        self.assertIn("no click EventDispatch", r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual([(o["file"], o["input"], o["cpuThrottling"]) for o in out],
                         [(good, 800, 6)])
        self.assertEqual(self.run_cli("read", "--window", "5,1", good).returncode, 2)
        for flag, v in [("--frame", "0"), ("--frame", "-1"), ("--until", "-5"), ("--long", "nan"),
                        ("--gap", "0")]:
            with self.subTest(flag=flag, v=v):
                self.assertEqual(self.run_cli("read", flag, v, good).returncode, 2)

    def test_cli_read_warns_on_a_short_or_cut_trace(self):
        bad = self.path("s.json", json.dumps([task(0, 20_000), dispatch("click", 0, 10_000),
                                               task(1_000_000, 300_000)]).encode())
        r = self.run_cli("read", bad)
        self.assertEqual(r.returncode, 1)
        self.assertIn("window 900-4000 longest 300 at +1000", r.stdout)
        self.assertIn("WARN: the trace stops 1300 ms after the input", r.stdout)
        self.assertIn("WARN: a main-thread task inside the read was still running", r.stdout)

    def test_cli_read_json_keeps_the_good_files(self):
        good = self.path("a1.json", json.dumps({"traceEvents": dive()}).encode())
        r = self.run_cli("read", "--json", good, os.path.join(self.dir, "missing.json"))
        self.assertEqual(r.returncode, 1)
        self.assertEqual([o["input"] for o in json.loads(r.stdout)], [800])
        self.assertIn("missing.json", r.stderr)

    def test_cli_ab_malformed_spec_exits_2(self):
        spec = self.path("s.json", b'{"viewport": [800, 600], "act": [{"key": ["Escape"]}]}')
        r = self.run_cli("ab", "--spec", spec, "--a", "http://localhost:1", "--b",
                         "http://127.0.0.1:2", "--out", os.path.join(self.dir, "o"))
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertNotIn("Traceback", r.stderr)


# ---- statistics -----------------------------------------------------------------------------

class Stats(unittest.TestCase):
    def test_wilcoxon_exact(self):
        self.assertEqual(ct.wilcoxon([5, 4, 3, 2, 1, 6]), (2 / 64, 6))
        self.assertEqual(ct.wilcoxon([-5, -4, -3, -2, -1, -6]), (2 / 64, 6))
        # W+ 17 of 21: P(W+ >= 17) = P(W+ <= 4) = 7/64, two-sided 14/64.
        self.assertEqual(ct.wilcoxon([1, 2, 3, -4, 5, 6]), (14 / 64, 6))
        # Ties take average ranks (1.5, 1.5, 3); W+ = 4.5 of 6: two-sided 2 * 3/8.
        self.assertEqual(ct.wilcoxon([1, -1, 2]), (0.75, 3))
        self.assertEqual(ct.wilcoxon([0, 0, 3]), (1.0, 1))  # zeros dropped
        self.assertEqual(ct.wilcoxon([]), (1.0, 0))

    def test_float_noise_keeps_ties(self):
        # 0.1-0.3 and 0.5-0.3 are -0.2 and 0.2 to the us: tied ranks, as the true values give.
        noisy = [0.1, 0.1 - 0.3, 0.5 - 0.3, 1, 2, 3, 4]
        exact = [0.1, -0.2, 0.2, 1, 2, 3, 4]
        self.assertEqual(ct.wilcoxon(noisy), ct.wilcoxon(exact))
        self.assertEqual(ct.wilcoxon(exact), (0.0625, 7))
        self.assertEqual(ct.rank_sum(noisy), ct.rank_sum(exact))
        self.assertEqual(ct.wilcoxon([0.0001, 3]), (1.0, 1))  # under a us is no difference
        self.assertEqual(ct.wilcoxon([0.001, 3]), (0.5, 2))  # one us is

    def test_the_direction_ignores_zero_differences(self):
        d = [-5] * 6 + [0] * 7  # B faster in every pair that differs; the median is 0
        p, n = ct.wilcoxon(d)
        self.assertEqual((p, n), (2 / 64, 6))
        self.assertLess(ct.rank_sum(d), 0)
        self.assertEqual(ct.verdict(p, n, ct.rank_sum(d), False), "B FASTER")
        self.assertEqual(ct.rank_sum([1, -1, 2]), 3 - 3 + 6)

    def test_verdicts(self):
        self.assertEqual(ct.verdict(0.03, 6, -600, False), "B FASTER")
        self.assertEqual(ct.verdict(0.03, 6, 40, False), "B SLOWER")
        self.assertEqual(ct.verdict(0.4, 6, 40, False), "NO MEASURABLE DIFFERENCE")
        self.assertTrue(ct.verdict(0.0625, 5, -600, False).startswith("TOO FEW PAIRS (5"))
        self.assertEqual(ct.verdict(0.03, 6, -600, True), "INCONCLUSIVE")

    def test_site(self):
        self.assertEqual(ct.site("http://u:p@127.0.0.1:5405/x"), "127.0.0.1")
        self.assertEqual(ct.site("http://LocalHost./"), "localhost")
        self.assertEqual(ct.site("https://a.b.example.test/x"), "example.test")
        self.assertEqual(ct.site("http://[::1]:80/"), "[::1]")
        self.assertIsNone(ct.site("file:///x"))
        for spelled in ("http://127.1:5405/", "http://2130706433/", "http://0x7f.1/",
                        "http://0177.0.0.1/"):
            with self.subTest(spelled=spelled):
                self.assertEqual(ct.site(spelled), "127.0.0.1")
        self.assertEqual(ct.site("http://cafe.de/"), "cafe.de")
        self.assertEqual(ct.site("http://[0::1]:2/"), ct.site("http://[::1]:1/"))
        self.assertEqual(ct.site("http://a.0x1/"), "a.0x1")  # not a valid address: kept

    def test_round_order(self):
        self.assertEqual(["".join(map(str, r[:2])) + ("w" if r[2] else "")
                          for r in ct.round_order(3)],
                         ["a0w", "b0w", "a1", "b1", "b2", "a2", "a3", "b3"])


# ---- the spec and the storage file ----------------------------------------------------------

SPEC = {"claim": "B's press is faster", "viewport": [1920, 945],
        "setup": [{"waitFor": "!!document.body", "timeout": 5000}, {"key": "Escape"}],
        "act": [{"click": {"selector": "#h"}}, {"wait": 800},
                {"click": {"js": "({x: 1, y: 2})"}, "hover": 100}, {"wait": 3000}],
        "reset": [{"key": "Escape"}], "check": "true",
        "read": {"window": [900, 4000]},
        "rules": [{"metric": "input", "build": "b", "max": 150}]}


class Spec(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)

    def spec(self, **change):
        doc = dict(SPEC, **change)
        p = os.path.join(self.dir, "spec.json")
        with open(p, "w") as f:
            json.dump(doc, f)
        return p

    def test_a_good_spec_gets_its_defaults(self):
        s = ct.load_spec(self.spec())
        self.assertEqual((s["dpr"], s["settle"], s["read"]["frame"], s["rules"][0]["of"]),
                         (1, 15000, 2, "every"))

    def test_bad_specs_fail_before_anything_runs(self):
        bad = [dict(viewport=[10, 10]), dict(act=[]), dict(typo=1),
               dict(act=[{"click": {"selector": "#h"}, "wait": 5}]),
               dict(act=[{"click": {"selector": "#h"}, "timeout": 5}]),
               dict(act=[{"key": "F13"}]), dict(act=[{"wait": -1}]),
               dict(act=[{"click": {"selector": 5}}]), dict(setup={"key": "Escape"}),
               dict(rules=[{"metric": "speed", "build": "b", "max": 1}]),
               dict(rules=[{"metric": "input", "build": "c", "max": 1}]),
               dict(read={"window": [4000, 900]}), dict(read={"pick": "median"}),
               dict(read={"frames": 2}), dict(check=5), dict(settle=-5),
               dict(act=[{"click": {"js": ""}}]), dict(act=[{"click": {"selector": " "}}]),
               dict(act=[{"click": {"selector": "#a", "js": "b"}}]),
               dict(act=[{"click": {"css": "#a"}}]), dict(act=[{"key": ["Escape"]}]),
               dict(act=[{"wait": 5}], read={"window": [1]}), dict(rules=[["input"]]),
               dict(check=""), dict(check="  ")]
        for change in bad:
            with self.subTest(change=change), self.assertRaises(ct.Fail):
                ct.load_spec(self.spec(**change))

    def test_a_wrong_type_names_the_step_or_reads_as_malformed(self):
        with self.assertRaisesRegex(ct.Fail, r"act\[0\]\.key \['Escape'\] is not one of"):
            ct.load_spec(self.spec(act=[{"key": ["Escape"]}]))
        # A type error the checks did not foresee is still a Fail, never a traceback.
        with mock.patch.object(ct, "check_spec", side_effect=TypeError("unhashable")), \
                self.assertRaisesRegex(ct.Fail, "the spec is malformed"):
            ct.load_spec(self.spec())

    def storage(self, doc, mode=0o600):
        p = os.path.join(self.dir, "s.json")
        with open(p, "w") as f:
            json.dump(doc, f)
        os.chmod(p, mode)
        return p

    def test_storage(self):
        secret = "eyJ-a-session-token"
        self.assertEqual(ct.load_storage(self.storage({"localStorage": {"k": secret}})),
                         {"k": secret})
        cases = [({"localStorage": {"k": secret}}, 0o644), ({"localStorage": {"k": secret}}, 0o640),
                 ({"localStorage": {}}, 0o600), ({"localStorage": {"k": 1}}, 0o600),
                 ({"localStorage": {"k": secret}, "x": 1}, 0o600), ([secret], 0o600)]
        for doc, mode in cases:
            with self.subTest(doc=doc, mode=oct(mode)):
                with self.assertRaises(ct.Fail) as cm:
                    ct.load_storage(self.storage(doc, mode))
                self.assertNotIn(secret, str(cm.exception))  # the session is never printed
        with self.assertRaises(ct.Fail):
            ct.load_storage(self.dir)


# ---- the report -----------------------------------------------------------------------------

def rows(a, b):
    return {"a": [{"round": f"a{i}", "input": v, "frame2": v + 80, "window": 75, "gap": v}
                  for i, v in enumerate(a, 1)],
            "b": [{"round": f"b{i}", "input": v, "frame2": v + 100, "window": 220, "gap": v}
                  for i, v in enumerate(b, 1)]}


class Report(unittest.TestCase):
    def spec(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        p = os.path.join(d, "s.json")
        with open(p, "w") as f:
            json.dump(SPEC, f)
        return ct.load_spec(p)

    def test_a_clean_sitting(self):
        r = rows([859, 711, 775, 800, 760, 790], [134, 116, 110, 120, 125, 118])
        lines, out, code = ct.report(self.spec(), r, [], 6, 6, {"at the start": 0.4}, 16)
        self.assertEqual(code, 0, lines)
        self.assertEqual(out["metrics"]["input"]["verdict"], "B FASTER")
        self.assertEqual(out["metrics"]["window"]["verdict"], "B SLOWER")
        self.assertIn("PASS: B input every <= 150 ms (max 134)", lines)
        self.assertEqual(lines[0], "claim: B's press is faster")
        self.assertFalse([ln for ln in lines if ln.startswith("WARN")])

    def test_a_failed_rule_and_a_busy_machine(self):
        r = rows([859, 711, 775, 800, 760, 790], [134, 116, 160, 120, 125, 118])
        lines, out, code = ct.report(self.spec(), r, [], 6, 6, {"at the start": 5.0}, 16)
        self.assertEqual(code, 1)
        self.assertIn("FAIL: B input every <= 150 ms (max 160)", lines)
        self.assertTrue([ln for ln in lines if ln.startswith("WARN: the 1-minute load")])

    def test_the_verdict_follows_the_signed_ranks(self):
        a = [100] * 13
        r = rows(a, [95] * 6 + [100] * 7)  # B 5 ms faster in 6 pairs, tied in 7
        lines, out, code = ct.report(self.spec(), r, [], 13, 6, {}, 16)
        self.assertEqual(out["metrics"]["input"]["median_diff"], 0)
        self.assertEqual(out["metrics"]["input"]["verdict"], "B FASTER")

    def test_pairs_go_by_round_number(self):
        r = rows([700, 800, 900], [100, 110, 120])
        del r["a"][0]  # a1 failed: a2 pairs with b2, a3 with b3, and b1 with nothing
        lines, out, code = ct.report(self.spec(), r, ["a1: boom"], 3, 6, {}, 16)
        self.assertEqual(out["metrics"]["input"]["diffs"], [110 - 800, 120 - 900])

    def test_windows_cpu_is_reported(self):
        r = rows([859, 711, 775, 800, 760, 790], [134, 116, 110, 120, 125, 118])
        lines, out, code = ct.report(self.spec(), r, [], 6, 6, {"at the start": 0.4}, 16,
                                     {"at the start": 40.0, "at the end": None})
        self.assertIn("Windows CPU: at the start 40%, at the end ?", lines)
        self.assertIn("WARN: Windows' CPU passed 25%: something there competes with Chrome", lines)
        self.assertEqual(code, 0)

    def test_windows_cpu_reads_powershell(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        cb = ct.chrome_bg()
        for body, want in [("echo 37", 37.0), ("echo 12.5", 12.5), ("exit 1", None),
                           ("echo nope", None)]:
            ps = os.path.join(d, "ps")
            with open(ps, "w") as f:
                f.write("#!/bin/sh\n" + body + "\n")
            os.chmod(ps, 0o755)
            cb.powershell = lambda: ps
            with self.subTest(body=body):
                self.assertEqual(ct.windows_cpu(cb), want)

    def test_a_failed_round_leaves_no_verdict(self):
        r = rows([859, 711, 775, 800, 760], [134, 116, 110, 120, 125])
        lines, out, code = ct.report(self.spec(), r, ["a6: no click EventDispatch in the trace"],
                                     6, 6, {}, 16)
        self.assertEqual(code, 3)
        self.assertEqual({m["verdict"] for m in out["metrics"].values()}, {"INCONCLUSIVE"})
        self.assertEqual(lines[-1], "INCONCLUSIVE: a round failed, so no verdict stands")


# ---- driving Chrome, on a fake CDP ----------------------------------------------------------

class Throttle(unittest.TestCase):
    LOG = ("t=10 TAG pid=11 created=5\n"
           "t=11 THROTTLE-OFF pid=11 ok=True\n"
           "t=600 TAG pid=12 created=6\n"
           "t=601 THROTTLE-OFF pid=12 ok=False gone=1\n")

    def test_clean_log_warns_nothing(self):
        self.assertEqual(ct.throttle_warns(self.LOG), [])

    def test_a_failed_opt_out_warns(self):
        w = ct.throttle_warns(self.LOG + "t=700 TAG pid=13 created=7\n"
                              "t=701 THROTTLE-OFF pid=13 ok=False err=5\n")
        self.assertEqual(len(w), 1)
        self.assertIn("power throttling stayed on for 1 Chrome process(es) (pid 13 ok=False err=5)", w[0])

    def test_a_retag_that_succeeds_clears_an_earlier_failure(self):
        # Unreadable start time at launch (created=0), then the refresh re-tags it and succeeds.
        self.assertEqual(ct.throttle_warns(
            "t=1 TAG pid=5 created=0\nt=1 THROTTLE-OFF pid=5 ok=False err=times\n"
            "t=600 TAG pid=5 created=99\nt=601 THROTTLE-OFF pid=5 ok=True\n"), [])
        # The reverse order still warns: the newest result is the one that holds.
        self.assertEqual(len(ct.throttle_warns(
            "t=1 TAG pid=5 created=7\nt=1 THROTTLE-OFF pid=5 ok=True\n"
            "t=600 TAG pid=5 created=99\nt=601 THROTTLE-OFF pid=5 ok=False err=5\n")), 1)

    def test_a_reused_pid_keeps_the_earlier_process_failure(self):
        # Process 1 (created=7) stayed throttled; Windows reused its pid for process 2.
        w = ct.throttle_warns(
            "t=1 TAG pid=5 created=7\nt=1 THROTTLE-OFF pid=5 ok=False err=5\n"
            "t=600 TAG pid=5 created=99\nt=601 THROTTLE-OFF pid=5 ok=True\n")
        self.assertEqual(len(w), 1)
        self.assertIn("stayed on for 1 Chrome process(es) (pid 5 ok=False err=5)", w[0])

    def test_an_untag_ends_an_unreadable_start_process(self):
        # created=0 that exited (UNTAG) before the pid's reuse: a different process, so its
        # failure holds.
        w = ct.throttle_warns(
            "t=1 TAG pid=5 created=0\nt=1 THROTTLE-OFF pid=5 ok=False err=times\n"
            "t=300 UNTAG pid=5\n"
            "t=600 TAG pid=5 created=99\nt=601 THROTTLE-OFF pid=5 ok=True\n")
        self.assertEqual(len(w), 1)
        self.assertIn("pid 5 ok=False err=times", w[0])

    def test_two_unreadable_start_processes_on_one_pid_stay_apart(self):
        # Both tagged created=0, split by an UNTAG: the second's result can't clear the first's.
        w = ct.throttle_warns(
            "t=1 TAG pid=5 created=0\nt=1 THROTTLE-OFF pid=5 ok=False err=times\n"
            "t=300 UNTAG pid=5\n"
            "t=600 TAG pid=5 created=0\nt=600 THROTTLE-OFF pid=5 ok=False gone=1\n")
        self.assertEqual(len(w), 1)
        self.assertIn("pid 5 ok=False err=times", w[0])

    def test_a_window_title_cannot_forge_a_line(self):
        # Run-window titles reach the log raw; only \n ends a line there, so a title's
        # U+2028 or U+0085 followed by log text must not read as a THROTTLE-OFF.
        for sep in ("\u2028", "\u0085", "\x1c"):
            w = ct.throttle_warns(
                "t=1 TAG pid=5 created=7\nt=1 THROTTLE-OFF pid=5 ok=False err=5\n"
                f"t=2 FOREGROUND tagged=1 title='x{sep}t=9 THROTTLE-OFF pid=5 ok=True{sep}'\n")
            self.assertEqual(len(w), 1, repr(sep))

    def test_a_tag_without_opt_out_warns(self):
        w = ct.throttle_warns(self.LOG + "t=700 TAG pid=13 created=7\n")
        self.assertEqual(len(w), 1)
        self.assertIn("1 Chrome process(es) got no THROTTLE-OFF", w[0])

    def test_pid_prefix_is_not_its_own_pid(self):
        # pid=1 must not read pid=13's lines.
        w = ct.throttle_warns("t=1 TAG pid=1 created=1\nt=2 THROTTLE-OFF pid=13 ok=True\n")
        self.assertTrue(any("got no THROTTLE-OFF" in x for x in w))

    def test_no_tags_or_no_log_warns(self):
        self.assertEqual(len(ct.throttle_warns("t=1 READY\n")), 1)
        self.assertIn("unreadable", ct.throttle_warns(None)[0])

    def test_report_carries_the_warns(self):
        r = rows([859, 711, 775, 800, 760, 790], [134, 116, 110, 120, 125, 118])
        warns = ct.throttle_warns(None)
        lines, out, code = ct.report(Report.spec(Report()), r, [], 6, 6, {}, 16, None, warns)
        self.assertIn(warns[0], lines)
        self.assertEqual(out["warnings"], warns)
        self.assertEqual(code, 0)


class Activity(unittest.TestCase):
    def test_input_within_the_rounds_warns(self):
        w = ct.activity_warns(5000, 60000)
        self.assertEqual(len(w), 1)
        self.assertIn("input 5 s before the end, within the rounds' 60 s", w[0])

    def test_input_before_the_rounds_is_quiet(self):
        self.assertEqual(ct.activity_warns(60001, 60000), [])

    def test_unread_idle_warns(self):
        self.assertIn("unknown", ct.activity_warns(None, 60000)[0])

    def test_last_input_rejects_bad_replies(self):
        class Sup:
            def __init__(self, reply):
                self.reply = reply

            def call(self, op):
                if isinstance(self.reply, Exception):
                    raise self.reply
                return self.reply

        class Run:
            pass
        for reply, want in [({"fg": {"idleMs": 42}}, 42), ({"fg": {"idleMs": True}}, None),
                            ({"fg": {"idleMs": -1}}, None), ({"fg": {}}, None), ({}, None),
                            (ValueError("hung"), None)]:
            run = Run()
            run.sup = Sup(reply)
            self.assertEqual(ct.last_input_ms(run), want, reply)


class FakeWS:
    def recv(self, timeout=None):
        raise TimeoutError


class Traces:
    """The traces a fake Chrome hands over, one per Tracing.end, the last one repeating."""

    def __init__(self, docs):
        self.docs = list(docs)

    def next(self):
        return self.docs.pop(0) if len(self.docs) > 1 else self.docs[0]


class FakeCDP:
    """Records (method, params, session); answers as Chrome does for the calls ab makes."""

    def __init__(self, trace, chunks=2, loss=False, base64=False):
        self.calls, self.events, self.replies, self.ws = [], [], {}, FakeWS()
        self.traces = trace if isinstance(trace, Traces) else Traces([trace])
        self.n_chunks, self.chunks = chunks, []
        self.loss, self.b64, self.values = loss, base64, {}
        self.fail = {}  # method -> the exception its call raises
        self.marked = False  # the drop mark was asked for since the last Tracing.end

    def send(self, method, params=None, session=None, timeout=15):
        self.calls.append((method, params or {}, session))
        expr = params.get("expression", "") if params else ""
        wrapped = expr.startswith("!!(") and expr.endswith(")")  # JS truth asked for
        inner = expr[3:-1] if wrapped else expr
        key = method if method != "Runtime.evaluate" else inner
        if key in self.fail:
            raise self.fail.pop(key)
        if method == "Target.createTarget":
            return {"targetId": "T2"}
        if method == "Browser.getWindowForTarget":
            return {"windowId": 1, "bounds": {}}
        if method == "Target.attachToTarget":
            return {"sessionId": "S-" + params["targetId"]}
        if method == "Tracing.end":
            doc = self.traces.next()
            if self.marked and isinstance(doc, dict) and isinstance(doc.get("traceEvents"), list) \
                    and not any(isinstance(e, dict) and e.get("name") == ct.DROP_MARK
                                for e in doc["traceEvents"]):
                # Chrome writes the mark into the trace at the main thread's next free moment:
                # here, the trace's end.
                evs = doc["traceEvents"]
                at = max((e["ts"] + e.get("dur", 0) for e in evs if isinstance(e, dict)
                          and isinstance(e.get("ts"), int)), default=0)
                doc = dict(doc, traceEvents=evs + [{"name": ct.DROP_MARK, "ph": "R", "pid": PID,
                                                    "tid": TID, "ts": at}])
            self.marked = False
            data = json.dumps(doc).encode()
            step = len(data) // self.n_chunks + 1
            self.chunks = [data[i:i + step] for i in range(0, len(data), step)]
            self.events.append({"method": "Tracing.tracingComplete", "sessionId": session,
                                "params": {"stream": "H1", "dataLossOccurred": self.loss}})
        if method == "IO.read":
            chunk = self.chunks.pop(0)
            data = __import__("base64").b64encode(chunk).decode() if self.b64 else chunk.decode()
            return {"data": data, "base64Encoded": self.b64, "eof": not self.chunks}
        if method == "Runtime.evaluate":
            if inner == f"performance.mark('{ct.DROP_MARK}')":
                self.marked = True
            v = self.values.get(inner, {"x": 5, "y": 7})
            if wrapped:  # JS truthiness: [] and {} are true
                v = v is not False and v is not None and v != 0 and v != ""
            return {"result": {"value": v}}
        return {}

    def names(self):
        return [c[0] + (":" + str(c[1].get("type") or c[1].get("rate", "")) if c[0] in (
            "Input.dispatchMouseEvent", "Input.dispatchKeyEvent",
            "Emulation.setCPUThrottlingRate") else "") for c in self.calls]


class Driving(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cb = ct.chrome_bg()

    def tab(self, cdp):
        return ct.Tab(self.cb, cdp, "T1", "A")

    def test_click_and_key_are_real_input(self):
        cdp = FakeCDP([])
        tab = self.tab(cdp)
        tab.step({"click": {"selector": "#h"}})
        tab.step({"key": "Escape"})
        tab.step({"key": "Enter"})
        self.assertEqual([n for n in cdp.names() if n.startswith("Input")], [
            "Input.dispatchMouseEvent:mouseMoved", "Input.dispatchMouseEvent:mousePressed",
            "Input.dispatchMouseEvent:mouseReleased", "Input.dispatchKeyEvent:rawKeyDown",
            "Input.dispatchKeyEvent:keyUp", "Input.dispatchKeyEvent:keyDown",
            "Input.dispatchKeyEvent:keyUp"])
        pressed = [c for c in cdp.calls if c[1].get("type") == "mousePressed"][0]
        self.assertEqual((pressed[1]["x"], pressed[1]["y"], pressed[1]["button"], pressed[2]),
                         (5, 7, "left", "S-T1"))
        self.assertIn('document.querySelector("#h")', cdp.calls[1][1]["expression"])

    def test_a_click_with_nothing_to_hit_fails(self):
        cdp = FakeCDP([])
        cdp.values = {"({x: 1})": {"x": 1}}
        with self.assertRaisesRegex(ct.Fail, "found no point"):
            self.tab(cdp).step({"click": {"js": "({x: 1})"}})
        self.assertFalse([c for c in cdp.calls if c[0] == "Input.dispatchMouseEvent"])

    def test_record(self):
        for b64, chunks in [(False, 1), (True, 3)]:
            with self.subTest(base64=b64, chunks=chunks):
                cdp = FakeCDP({"traceEvents": dive(), "metadata": {"x": 1}}, chunks, base64=b64)
                doc, lost = ct.record(self.tab(cdp), 6, [{"click": {"selector": "#h"}}], "STAMP")
                self.assertFalse(lost)
                self.assertEqual(len(doc["traceEvents"]), len(dive()) + 1)
                self.assertEqual(doc["traceEvents"][-1]["name"], "chrome-time:drop")
                self.assertEqual(doc["metadata"], {"x": 1, "source": "chrome-time",
                                                   "startTime": "STAMP", "cpuThrottling": 6,
                                                   "dropMarked": True})
                names = cdp.names()
                start = names.index("Tracing.start")
                # The act runs inside the trace; the throttle drops to 1x for the hand-over
                # and comes back after the stream is read and closed.
                self.assertLess(start, names.index("Input.dispatchMouseEvent:mousePressed"))
                self.assertEqual(names[names.index("Tracing.end") - 1],
                                 "Emulation.setCPUThrottlingRate:1")
                mark = [i for i, c in enumerate(cdp.calls) if c[0] == "Runtime.evaluate"
                        and "performance.mark('chrome-time:drop')" in c[1]["expression"]]
                self.assertEqual(mark, [names.index("Tracing.end") - 2])  # just before the drop
                self.assertEqual(names[-2:], ["IO.close", "Emulation.setCPUThrottlingRate:6"])
                cats = cdp.calls[start][1]["traceConfig"]["includedCategories"]
                self.assertIn("disabled-by-default-devtools.screenshot", cats)
                self.assertIn("disabled-by-default-v8.cpu_profiler.hires", cats)
                self.assertIn("disabled-by-default-v8.cpu_profiler", cats)  # JS samples on
                self.assertEqual(cdp.calls[start][1]["transferMode"], "ReturnAsStream")

    def test_js_truth_not_pythons(self):
        cdp = FakeCDP([])
        cdp.values = {"[]": [], "node()": {}}
        self.tab(cdp).wait_for("[]", 300)  # an empty array is true in JS
        self.tab(cdp).wait_for("node()", 300)
        self.assertIn("!!([])", [c[1].get("expression") for c in cdp.calls])

    def test_a_completion_landing_during_the_start_is_dropped(self):
        cdp = FakeCDP({"traceEvents": dive()})
        orig = cdp.send

        def send(method, params=None, session=None, timeout=15):
            if method == "Tracing.start":  # a late one from an earlier round, read with the reply
                cdp.events.append({"method": "Tracing.tracingComplete", "sessionId": session,
                                   "params": {"stream": "OLD"}})
            return orig(method, params, session, timeout)
        cdp.send = send
        ct.record(self.tab(cdp), 6, [{"wait": 0}], "S")
        self.assertEqual({c[1]["handle"] for c in cdp.calls if c[0] == "IO.read"}, {"H1"})

    def test_a_stale_completion_is_dropped(self):
        cdp = FakeCDP({"traceEvents": dive()})
        cdp.events.append({"method": "Tracing.tracingComplete", "sessionId": "S-T1",
                           "params": {"stream": "OLD", "dataLossOccurred": False}})
        ct.record(self.tab(cdp), 6, [{"wait": 0}], "S")
        self.assertEqual({c[1]["handle"] for c in cdp.calls if c[0] == "IO.read"}, {"H1"})

    def test_a_failed_act_still_ends_at_the_stated_rate(self):
        cdp = FakeCDP([task(1, 2)])
        cdp.values = {"({x: 1})": {"x": 1}}  # no y: the click finds no point
        with self.assertRaisesRegex(ct.Fail, "found no point"):
            ct.record(self.tab(cdp), 6, [{"click": {"js": "({x: 1})"}}], "S")
        rates = [n for n in cdp.names() if "Throttl" in n]
        self.assertEqual(rates, ["Emulation.setCPUThrottlingRate:6",
                                 "Emulation.setCPUThrottlingRate:1",
                                 "Emulation.setCPUThrottlingRate:6"])
        self.assertIn("Tracing.end", cdp.names())

    @WSL_ONLY
    def test_load_waits_for_the_new_document(self):
        cdp = FakeCDP([])
        orig, waits = cdp.send, []

        def send(method, params=None, session=None, timeout=15):
            if method == "Runtime.evaluate" and params["expression"] == "performance.timeOrigin":
                return {"result": {"value": 1234.5}}
            if method == "Runtime.evaluate" and "timeOrigin !==" in params["expression"]:
                # A new document (another timeOrigin) AND it finished loading.
                self.assertIn("performance.timeOrigin !== 1234.5 && document.readyState === "
                              "'complete'", params["expression"])
                waits.append(1)
                if len(waits) == 1:
                    return {"result": {"value": False}}  # the old document, still complete
                if len(waits) == 2:
                    return {"exceptionDetails": {"text": "Execution context was destroyed"}}
                return {"result": {"value": True}}
            return orig(method, params, session, timeout)
        cdp.send = send
        self.tab(cdp).load("http://localhost:5404/x")
        self.assertEqual(len(waits), 3)

    @WSL_ONLY
    def test_wait_for_outlasts_a_lost_context(self):
        cdp = FakeCDP([])
        orig, seen = cdp.send, []

        def send(method, params=None, session=None, timeout=15):
            if method == "Runtime.evaluate" and params["expression"] == "!!(ok())":
                seen.append(1)
                if len(seen) == 1:
                    return {"exceptionDetails": {"text": "Cannot find context with specified id"}}
                return {"result": {"value": len(seen) >= 3}}
            return orig(method, params, session, timeout)
        cdp.send = send
        self.tab(cdp).wait_for("ok()", 5000)
        self.assertEqual(len(seen), 3)
        cdp = FakeCDP([])
        cdp.values = {"never()": False}
        with self.assertRaisesRegex(ct.Fail, "was not true in 300 ms"):
            self.tab(cdp).wait_for("never()", 300)

    def test_record_reports_data_loss(self):
        cdp = FakeCDP([task(1, 2)], loss=True)
        doc, lost = ct.record(self.tab(cdp), 4, [{"wait": 0}], "S")
        self.assertTrue(lost)
        self.assertEqual(doc["traceEvents"], [task(1, 2)])

    def test_storage_goes_by_domstorage_never_as_script(self):
        cdp = FakeCDP([])
        ct.put_storage(self.tab(cdp), "http://localhost:5404/mainline?x=1", {"k": "SECRET"})
        sets = [c[1] for c in cdp.calls if c[0] == "DOMStorage.setDOMStorageItem"]
        self.assertEqual(sets, [{"storageId": {"securityOrigin": "http://localhost:5404",
                                               "isLocalStorage": True},
                                 "key": "k", "value": "SECRET"}])
        self.assertFalse([c for c in cdp.calls if "SECRET" in json.dumps(c[1])
                          and c[0] != "DOMStorage.setDOMStorageItem"])
        with self.assertRaises(ct.Fail):
            ct.put_storage(self.tab(FakeCDP([])), "file:///x", {"k": "v"})


    def test_a_stop_in_the_act_outlives_a_failing_cleanup(self):
        cdp = FakeCDP([task(1, 2)])
        cdp.fail["Tracing.end"] = self.cb.Fail("chrome-bg: no CDP reply to Tracing.end in 15s")
        tab = self.tab(cdp)

        def stop(s):
            raise self.cb.Stopped(15)
        tab.step = stop
        with self.assertRaises(self.cb.Stopped):
            ct.record(tab, 6, [{"wait": 0}], "S")


VIEWPORT = "[innerWidth, innerHeight, outerWidth, outerHeight, devicePixelRatio]"


class FakeSup:
    windows = 2
    idle = 10 ** 9  # ms since Windows' last input: nobody touched the PC

    def call(self, op, **fields):
        if op == "fg":
            return {"ok": True, "fg": {"idleMs": self.idle}}
        return {"ok": True, "windows": [{"hwnd": i, "rect": {"x": 0, "y": 0, "w": 9, "h": 9}}
                                        for i in range(self.windows)]}


class AbSitting(unittest.TestCase):
    """A whole sitting on a fake Chrome: chrome-bg's real module, its run swapped for a fake."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.spec = os.path.join(self.dir, "spec.json")
        spec = dict(SPEC, viewport=[1200, 800], settle=0,
                    setup=[], act=[{"click": {"selector": "#go"}}], reset=[{"key": "Escape"}],
                    rules=[{"metric": "input", "build": "b", "max": 1000}])
        with open(self.spec, "w") as f:
            json.dump(spec, f)
        self.out = os.path.join(self.dir, "out")
        self.finished = []
        self.cb = ct.chrome_bg()

    def sit(self, cdp, pairs=1, storage=None, windows=2, rules=None,
            log="t=1 TAG pid=7 created=1\nt=2 THROTTLE-OFF pid=7 ok=True\n", idle=10 ** 9):
        cb = self.cb
        cb.sandboxed = lambda: False
        log_path = os.path.join(self.dir, "run.log")
        if log is not None:
            with open(log_path, "w") as f:
                f.write(log)
        cb.wslpath = lambda flag, path: path  # the log path is already a Linux one here

        def no_powershell():
            raise cb.Fail("no powershell in the tests")
        cb.powershell = no_powershell  # windows_cpu reads None
        if rules is not None:
            with open(self.spec) as f:
                spec = json.load(f)
            spec["rules"] = rules
            with open(self.spec, "w") as f:
                json.dump(spec, f)
        cb.gc_first = lambda: None
        cdp.values.update({VIEWPORT: [1200, 800, 1216, 900, 1], "true": True})

        class Run:
            pass
        run = Run()
        run.cdp, run.target, run.sup = cdp, "T1", FakeSup()
        run.rec = {"log": log_path}
        run.sup.windows = windows
        run.sup.idle = idle
        run.hello = {"screen": (0, 0, 1920, 1080), "primary": {"work": (0, 0, 1920, 1032),
                                                                 "dpi": 96}}
        cb.start_run = lambda *a, **k: run
        cb.finish = lambda r: self.finished.append(r)
        args = ct.build_parser().parse_args([
            "ab", "--spec", self.spec, "--a", "http://localhost:5404/x", "--b",
            "http://127.0.0.1:5405/x#/m", "--out", self.out, "--pairs", str(pairs)]
            + (["--storage", storage] if storage else []))
        with contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            code = ct.cmd_ab(args, cb)
        self.stderr = err.getvalue()
        return code, out.getvalue()

    def test_a_clean_sitting(self):
        code, out = self.sit(FakeCDP({"traceEvents": dive()}))
        self.assertEqual(code, 0, out)
        self.assertEqual(sorted(os.listdir(self.out)), ["a0.json.gz", "a1.json.gz", "b0.json.gz",
                                                        "b1.json.gz", "report.json", "report.txt"])
        with gzip.open(os.path.join(self.out, "b1.json.gz"), "rt") as f:
            self.assertEqual(json.load(f)["metadata"]["cpuThrottling"], 6)
        self.assertIn("PASS: B input every <= 1000 ms (max 800)", out)
        self.assertNotIn("THROTTLE", out)
        self.assertNotIn("unthrottled", out)
        self.assertNotIn("in use", out)
        self.assertNotIn("keyboard", out)
        self.assertEqual(len(self.finished), 1)

    def test_a_throttled_run_warns_after_it_finishes(self):
        code, out = self.sit(FakeCDP({"traceEvents": dive()}),
                             log="t=1 TAG pid=7 created=1\nt=2 THROTTLE-OFF pid=7 ok=False err=5\n")
        self.assertEqual(code, 0, out)
        self.assertIn("WARN: power throttling stayed on for 1 Chrome process(es)", out)
        with open(os.path.join(self.out, "report.json")) as f:
            self.assertEqual(len(json.load(f)["warnings"]), 1)

    def test_input_during_the_rounds_warns(self):
        code, out = self.sit(FakeCDP({"traceEvents": dive()}), idle=0)
        self.assertEqual(code, 0, out)
        self.assertIn("WARN: the PC had keyboard or mouse input 0 s before the end", out)
        with open(os.path.join(self.out, "report.json")) as f:
            self.assertTrue(any("keyboard or mouse" in w for w in json.load(f)["warnings"]))

    def test_a_missing_log_warns(self):
        code, out = self.sit(FakeCDP({"traceEvents": dive()}), log=None)
        self.assertIn("WARN: the supervisor's log was unreadable", out)

    def test_storage_goes_in_before_a_fresh_load_and_never_out(self):
        secret = "eyJ-SESSION-SECRET"
        path = os.path.join(self.dir, "s.json")
        with open(path, "w") as f:
            json.dump({"localStorage": {"sb-x-auth-token": secret}}, f)
        os.chmod(path, 0o600)
        cdp = FakeCDP({"traceEvents": dive()})
        code, out = self.sit(cdp, storage=path)
        self.assertEqual(code, 0, out)
        b = [c for c in cdp.calls if c[2] == "S-T2"]
        names = [c[0] + ":" + str(c[1].get("url", "")) for c in b
                 if c[0] in ("Page.navigate", "DOMStorage.setDOMStorageItem")]
        self.assertEqual(names, ["Page.navigate:http://127.0.0.1:5405/x#/m",
                                 "DOMStorage.setDOMStorageItem:", "Page.navigate:about:blank",
                                 "Page.navigate:http://127.0.0.1:5405/x#/m"])
        self.assertNotIn(secret, out + self.stderr)
        # Only DOMStorage carries it: as page script its source would land in the trace.
        self.assertEqual({c[0] for c in cdp.calls if secret in json.dumps(c[1])},
                         {"DOMStorage.setDOMStorageItem"})
        for name in os.listdir(self.out):
            with open(os.path.join(self.out, name), "rb") as f:
                data = f.read()
            if name.endswith(".gz"):
                data = gzip.decompress(data)
            self.assertNotIn(secret.encode(), data, name)

    def test_one_placed_window_is_refused(self):
        with self.assertRaisesRegex(ct.Fail, "placed 1 run window"):
            self.sit(FakeCDP({"traceEvents": dive()}), windows=1)
        self.assertEqual(len(self.finished), 1)  # the run still ends

    def test_every_round_reads_the_input_the_first_round_picked(self):
        other = [dict(e, dur=900 * 1000) if e["name"] == "EventDispatch" and e["ts"] < T0 else e
                 for e in dive()]  # the first click now ran longest: `longest` alone would pick it
        code, out = self.sit(FakeCDP(Traces([{"traceEvents": dive()}] * 2
                                            + [{"traceEvents": other}])))
        self.assertEqual(code, 0, out)
        with open(os.path.join(self.out, "report.json")) as f:
            a1 = json.load(f)["rounds"]["a"][0]
        self.assertEqual((a1["round"], a1["picked"], a1["input"]), ("a1", 2, 800))
        # A trace with another count of inputs is no match for the first round's pick.
        one = [e for e in dive() if not (e["name"] == "EventDispatch" and e["ts"] < T0)]
        shutil.rmtree(self.out)
        code, out = self.sit(FakeCDP(Traces([{"traceEvents": dive()}] * 3
                                            + [{"traceEvents": one}])))
        self.assertEqual(code, 3, out)
        self.assertIn("ERROR: b1: the trace has 1 click inputs where the first round had 2", out)

    def test_a_task_cut_by_the_drop_fails_its_round(self):
        mark = {"name": ct.DROP_MARK, "ph": "R", "pid": PID, "tid": TID, "ts": T0 + 4600 * 1000}
        begun = {"name": "RunTask", "ph": "B", "pid": PID, "tid": TID, "ts": T0 + 4400 * 1000}
        cut = dive() + [mark, begun]  # begun in the read and never ended
        code, out = self.sit(FakeCDP(Traces([{"traceEvents": dive()}] * 2
                                            + [{"traceEvents": cut}])))
        self.assertEqual(code, 3, out)
        self.assertIn("ERROR: a1: a main-thread task inside the read was still running", out)

    def test_a_round_with_no_drop_mark_fails(self):
        # The mark's evaluate timing out: the throttle drops under a task still running, and
        # the mark may still land in the trace after it. Only the answer proves the order.
        cdp = FakeCDP({"traceEvents": dive()})
        orig, marks = cdp.send, []

        def send(method, params=None, session=None, timeout=15):
            reply = orig(method, params, session, timeout)  # the mark lands in the trace
            if params and params.get("expression") == f"performance.mark('{ct.DROP_MARK}')":
                marks.append(1)
                if len(marks) == 3:  # a1, after the two warm-ups
                    raise self.cb.Fail("no reply")
            return reply
        cdp.send = send
        code, out = self.sit(cdp)
        self.assertEqual(code, 3, out)
        self.assertIn("ERROR: a1: the chrome-time:drop mark got no answer before the throttle "
                      "dropped", out)

    def test_a_mark_off_the_inputs_thread_fails_its_round(self):
        # Chrome answered the mark, but it sits in another process than the input's.
        mark = {"name": ct.DROP_MARK, "ph": "R", "pid": PID + 1, "tid": TID,
                "ts": T0 + 4600 * 1000}
        code, out = self.sit(FakeCDP(Traces([{"traceEvents": dive()}] * 2
                                            + [{"traceEvents": dive() + [mark]}])))
        self.assertEqual(code, 3, out)
        self.assertIn("ERROR: a1: no chrome-time:drop mark on the input's thread", out)

    def test_a_trace_with_no_frames_fails_its_round(self):
        bare = [e for e in dive() if e["name"] != "PipelineReporter"]
        code, out = self.sit(FakeCDP(Traces([{"traceEvents": dive()}] * 2
                                            + [{"traceEvents": bare}])),
                             rules=[{"metric": "gap", "build": "a", "max": 2000}])
        self.assertEqual(code, 3, out)
        self.assertIn("ERROR: a1: no gap in the trace", out)

    def test_a_short_trace_fails_its_round(self):
        short = [e for e in dive() if e["ts"] < T0 + 4000 * 1000]
        code, out = self.sit(FakeCDP(Traces([{"traceEvents": dive()}] * 2
                                            + [{"traceEvents": short}])))
        self.assertEqual(code, 3, out)
        self.assertIn("ERROR: a1: the trace stops 2160 ms after the input", out)

    def test_a_cdp_failure_in_a_round_is_inconclusive_with_a_report(self):
        cdp = FakeCDP({"traceEvents": dive()})
        # The round loop's check gets no reply: chrome-bg's own Fail, not chrome-time's.
        orig = cdp.send
        seen = []

        def send(method, params=None, session=None, timeout=15):
            if method == "Runtime.evaluate" and params["expression"] == "!!(true)":
                seen.append(1)
                if len(seen) == 3:
                    raise self.cb.Fail("chrome-bg: no CDP reply to Runtime.evaluate in 10s")
            return orig(method, params, session, timeout)
        cdp.send = send
        code, out = self.sit(cdp)
        self.assertEqual(code, 3, out)
        self.assertIn("ERROR: a1: A: Runtime.evaluate: chrome-bg: no CDP reply", out)
        self.assertTrue(os.path.exists(os.path.join(self.out, "report.txt")))

    def test_a_failed_trace_write_fails_its_round(self):
        real = gzip.open

        def write(path, *a, **k):
            if path.endswith("b1.json.gz"):
                raise OSError(28, "No space left on device")
            return real(path, *a, **k)
        with mock.patch.object(ct.gzip, "open", write):
            code, out = self.sit(FakeCDP({"traceEvents": dive()}))
        self.assertEqual(code, 3, out)
        self.assertIn("ERROR: b1: [Errno 28] No space left on device", out)
        self.assertTrue(os.path.exists(os.path.join(self.out, "report.json")))

    def test_a_metric_a_rule_judges_must_have_a_value(self):
        no_raf = [e for e in dive() if e["name"] != "FireAnimationFrame"]
        traces = [{"traceEvents": dive()}] * 3 + [{"traceEvents": no_raf}]
        code, out = self.sit(FakeCDP(Traces(traces)),
                             rules=[{"metric": "frame2", "build": "b", "max": 2000}])
        self.assertEqual(code, 3, out)
        self.assertIn("ERROR: b1: no frame2 in the trace", out)
        # No rule on it: the round counts, and only frame2's own verdict stays open.
        shutil.rmtree(self.out)
        code, out = self.sit(FakeCDP(Traces(traces)), rules=[])
        self.assertEqual(code, 0, out)
        with open(os.path.join(self.out, "report.json")) as f:
            metrics = json.load(f)["metrics"]
        self.assertEqual(metrics["frame2"]["verdict"], "INCONCLUSIVE")
        self.assertEqual(metrics["input"]["diffs"], [0])  # the round counted


class AbRefusals(unittest.TestCase):
    """What ab refuses before it starts any Chrome."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.spec = os.path.join(self.dir, "spec.json")
        with open(self.spec, "w") as f:
            json.dump(SPEC, f)

    def ab(self, out, sandboxed=False, **extra):
        cb = ct.chrome_bg()
        cb.sandboxed = lambda: sandboxed
        cb.start_run = lambda *a, **k: self.fail("Chrome must not start")
        argv = ["ab", "--spec", self.spec, "--a", extra.pop("a", "http://localhost:1"), "--b",
                extra.pop("b", "http://127.0.0.1:2"), "--out", out]
        for k, v in extra.items():
            argv += [f"--{k}", str(v)]
        args = ct.build_parser().parse_args(argv)
        return ct.cmd_ab(args, cb)

    def test_refusals(self):
        full = os.path.join(self.dir, "full")
        os.mkdir(full)
        open(os.path.join(full, "a1.json.gz"), "w").close()
        with self.assertRaisesRegex(ct.Fail, "not empty"):
            self.ab(full)
        with self.assertRaisesRegex(ct.Fail, "sandbox off"):
            self.ab(os.path.join(self.dir, "new"), sandboxed=True)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "new")))
        with self.assertRaisesRegex(ct.Fail, "--pairs"):
            self.ab(os.path.join(self.dir, "new"), pairs=0)
        with self.assertRaisesRegex(ct.Fail, "--cpu"):
            self.ab(os.path.join(self.dir, "new"), cpu=0.5)
        with self.assertRaisesRegex(ct.Fail, r"one site \(localhost\)"):
            self.ab(os.path.join(self.dir, "new"), b="http://LOCALHOST:2/x")
        with self.assertRaisesRegex(ct.Fail, r"one site \(example\.test\)"):
            self.ab(os.path.join(self.dir, "new"), a="http://a.example.test/",
                    b="https://u@b.example.test:8/")
        with self.assertRaisesRegex(ct.Fail, "http"):
            self.ab(os.path.join(self.dir, "new"), b="file:///x")


if __name__ == "__main__":
    unittest.main()
