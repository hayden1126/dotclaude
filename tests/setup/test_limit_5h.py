"""statusline/limit-5h.py: the 5-hour limit part of the status line, printed only when Claude
Code's payload carries rate_limits.five_hour (stdlib only).

The widget runs as ccstatusline runs it: a subprocess with the statusline JSON on stdin.
ccstatusline shows `[Exit: N]` for a widget that fails, so every input here has to exit 0."""
import json
import os
import subprocess
import sys
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WIDGET = os.path.join(REPO, "statusline", "limit-5h.py")
WEEK = {"used_percentage": 52, "resets_at": 1797454800}
BLUE, GREY, END = "\x1b[38;5;111m", "\x1b[38;5;59m", "\x1b[39m"


def part(percent, timer=None):
    # The space is inside the color code: ccstatusline trims a widget's bare leading space, and a
    # shipped layout puts the part right after another chip.
    return f"{BLUE} 5h: {percent}{END}" + (f" {GREY}{timer}{END}" if timer else "") + "\n"


class Limit5h(unittest.TestCase):
    def run_widget(self, payload):
        """The widget's stdout for a payload: bytes as they are, anything else as JSON."""
        stdin = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        p = subprocess.run([sys.executable, "-I", WIDGET], input=stdin, capture_output=True,
                           timeout=30)
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        return p.stdout.decode()

    def five(self, window):
        return self.run_widget({"rate_limits": {"five_hour": window, "seven_day": WEEK}})

    def test_a_reported_limit_shows_its_percent_and_elapsed_time(self):
        # Each reset is 30 s off a minute edge, so a slow start doesn't change the minute.
        now = time.time()  # wall clock
        for used, left, want in (
                (42, 3.5 * 3600 - 30, part("42.0%", "1h30m")),
                (7.25, 5 * 3600 - 30, part("7.2%", "0m")),
                (0, 4 * 3600 - 30, part("0.0%", "1h")),
                (100, 600 - 30, part("100.0%", "4h50m"))):
            with self.subTest(used=used, left=left):
                self.assertEqual(
                    self.five({"used_percentage": used, "resets_at": now + left}), want)

    def test_values_past_the_window_are_clamped(self):
        now = time.time()  # wall clock
        for used, resets, want in ((140, now - 900, part("100.0%", "5h")),
                                   (-3, now + 9 * 3600, part("0.0%", "0m"))):
            with self.subTest(used=used):
                self.assertEqual(self.five({"used_percentage": used, "resets_at": resets}), want)

    def test_no_reported_limit_prints_nothing(self):
        for payload in ({"rate_limits": {"seven_day": WEEK}}, {"rate_limits": {}},
                        {"rate_limits": None}, {"session_id": "x"}, {}):
            with self.subTest(payload=payload):
                self.assertEqual(self.run_widget(payload), "")

    def test_a_bad_reset_time_drops_only_the_timer(self):
        for window in ({}, {"resets_at": None}, {"resets_at": "soon"}, {"resets_at": True},
                       {"resets_at": float("nan")}, {"resets_at": float("inf")},
                       {"resets_at": 10 ** 400}, {"resets_at": [1]}):
            with self.subTest(window=window):
                self.assertEqual(self.five({"used_percentage": 42, **window}), part("42.0%"))

    def test_a_bad_percent_prints_nothing(self):
        for used in (None, "42", True, float("nan"), float("-inf"), 10 ** 400, [42], {"a": 1}):
            with self.subTest(used=used):
                self.assertEqual(self.five({"used_percentage": used, "resets_at": 1797454800}), "")
        for window in (None, "x", 5, [], {}):
            with self.subTest(window=window):
                self.assertEqual(self.five(window), "")

    def test_a_malformed_payload_prints_nothing(self):
        # "[" * 100000: RecursionError in json, not ValueError. b"\xff": not UTF-8.
        for raw in (b"", b"{", b"null", b"[]", b'"x"', b"7", b"\xff\xfe", b"[" * 100000,
                    b'{"rate_limits": []}', b'{"rate_limits": "x"}',
                    b'{"rate_limits": {"five_hour": {"used_percentage": ' + b"9" * 5000 + b"}}}"):
            with self.subTest(raw=raw[:40]):
                self.assertEqual(self.run_widget(raw), "")


if __name__ == "__main__":
    unittest.main()
