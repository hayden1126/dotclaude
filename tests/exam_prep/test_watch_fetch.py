"""skills/exam-prep/scripts/watch_fetch.py: the watch list's fetch (08-practice, W40).

Each test runs the script in a temp hub with a fake `yt-dlp` first on PATH, which logs every call
(its mode, the video id, whether its stdin is /dev/null) and answers by video id. Pinned: the
info, captions and storyboard are one call each, every child's stdin /dev/null (W36); a caption
fetch answered with HTTP 429 is retried and then succeeds, and one always answered so is logged
after four tries; the storyboard's MHTML is cut by each part's Content-Length, its header names
in lower case and its parts WebP and JPEG, byte-exact, and a part cut short fails (W39); a
failing id lands in fetch-log.md and the run exits 1; a rerun skips fetched ids and fetches only
what failed; a re-fetch that succeeds takes its line out; `--fresh` empties the log; a gaps file's
ids are fetched into the topic's folder; an id not of YouTube's form never reaches yt-dlp; no
candidate file is bad usage."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(REPO, "skills", "exam-prep", "scripts", "watch_fetch.py")

GOOD = "vidAAAAAAA1"      # captions 429 once, then fine; storyboard lower-case headers, WebP + JPEG
GONE = "vidBBBBBBB2"      # info fails, until FAKE_FIX is set
PLAIN = "vidCCCCCCC3"     # all fine, headers as yt-dlp writes them
LIMITED = "vidDDDDDDD4"   # captions always 429
SHORT = "vidEEEEEEE5"     # storyboard part cut short, until FAKE_FIX is set

PAYLOAD = b"\x00\r\n\r\ncontent-length: 3\r\n\r\nabc\n\x01" * 4
WEBP = b"RIFF" + (4 + len(PAYLOAD)).to_bytes(4, "little") + b"WEBP" + PAYLOAD
JPEG = b"\xff\xd8\xff\xe0" + PAYLOAD + b"\xff\xd9"

FAKE = r'''#!{python}
import os, sys
state = os.environ["FAKE_YTDLP"]
args = sys.argv[1:]
vid = args[-1].rsplit("=", 1)[1]
mode = "info" if "-J" in args else "captions" if "--write-auto-subs" in args else "storyboard"
null = os.stat(os.devnull)
st = os.fstat(0)
stdin = "devnull" if (st.st_dev, st.st_ino) == (null.st_dev, null.st_ino) else "other"
with open(os.path.join(state, "calls.log"), "a") as f:
    f.write(f"{{mode}} {{vid}} stdin={{stdin}}\n")
count = os.path.join(state, f"{{mode}}-{{vid}}")
n = int(open(count).read()) + 1 if os.path.exists(count) else 1
open(count, "w").write(str(n))
out = args[args.index("-o") + 1] if "-o" in args else None
if mode == "info":
    if vid == "{gone}" and not os.environ.get("FAKE_FIX"):
        sys.stderr.write("ERROR: [youtube] {gone}: Video unavailable\n")
        sys.exit(1)
    print('{{"id": "%s", "chapters": [{{"title": "Intro", "start_time": 0}}]}}' % vid)
elif mode == "captions":
    if vid == "{limited}" or (vid == "{good}" and n == 1):
        sys.stderr.write("ERROR: Unable to download video subtitles for 'en': HTTP Error 429: "
                         "Too Many Requests\n")
        sys.exit(1)
    open(out.replace("%(ext)s", "en.vtt"), "w").write("WEBVTT\n\n00:00.000 --> 00:01.000\nhi\n")
else:
    webp, jpeg = bytes.fromhex("{webp}"), bytes.fromhex("{jpeg}")
    if vid == "{good}":
        parts = [b"content-type: text/html; charset=utf-8\r\ncontent-length: 13\r\n\r\n<html></html>",
                 b"content-type: image/webp\r\ncontent-length: %d\r\ncontent-location: x\r\n\r\n" % len(webp) + webp,
                 b"content-type: image/jpeg\r\ncontent-length: %d\r\n\r\n" % len(jpeg) + jpeg]
    else:
        size = len(jpeg) + (5 if vid == "{short}" and not os.environ.get("FAKE_FIX") else 0)
        parts = [b"Content-Type: text/html; charset=utf-8\r\nContent-Length: 13\r\n\r\n<html></html>",
                 b"Content-Type: image/jpeg\r\nContent-Length: %d\r\nX-Yt-Dlp-Duration: 10.0\r\n\r\n" % size + jpeg]
    body = b"MIME-Version: 1.0\r\nContent-Type: multipart/related; boundary=\"B\"\r\n\r\n"
    body += b"".join(b"--B\r\n" + p + b"\r\n" for p in parts) + b"--B--\r\n"
    target = out.replace("%(ext)s", "mhtml")
    if os.path.exists(target) and "--force-overwrites" not in args:  # as yt-dlp does by default
        print(f"[download] {{target}} has already been downloaded")
        sys.exit(0)
    open(target, "wb").write(body)
'''


class WatchFetch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.join(tmp.name, "hub")
        self.state = os.path.join(tmp.name, "state")
        bindir = os.path.join(tmp.name, "bin")
        for d in (self.state, bindir, os.path.join(self.root, "_build", "watch")):
            os.makedirs(d)
        fake = os.path.join(bindir, "yt-dlp")
        with open(fake, "w") as f:
            f.write(FAKE.format(python=sys.executable, good=GOOD, gone=GONE, limited=LIMITED,
                                short=SHORT, webp=WEBP.hex(), jpeg=JPEG.hex()))
        os.chmod(fake, 0o755)
        self.env = dict(os.environ, PATH=bindir + os.pathsep + os.environ.get("PATH", ""),
                        FAKE_YTDLP=self.state)

    def cand(self, name, *ids):
        data = {"topic": "graphs", "ideas": [{"idea": "BFS", "notes": ["sec-2-bfs"], "searched": ["q"],
                                              "candidates": [{"title": f"t {i}", "channel": "c",
                                                              "video_id": i, "kind": "video"}
                                                             for i in ids]}], "gaps": []}
        with open(os.path.join(self.root, "_build", "watch", name), "w", encoding="utf-8") as f:
            json.dump(data, f)

    def run_fetch(self, *args, **env):
        return subprocess.run([sys.executable, "-I", SCRIPT, "--root", self.root, "--pause", "0",
                               *args], capture_output=True, text=True,
                              env=dict(self.env, **env), stdin=subprocess.PIPE)

    def calls(self):
        path = os.path.join(self.state, "calls.log")
        if not os.path.exists(path):
            return []
        with open(path) as f:
            lines = f.read().splitlines()
        os.remove(path)
        return lines

    def log(self):
        with open(os.path.join(self.root, "_build", "watch", "fetch-log.md"), encoding="utf-8") as f:
            return f.read()

    def video(self, name):
        with open(os.path.join(self.root, "_build", "videos", "graphs", name), "rb") as f:
            return f.read()

    def test_a_fetch_its_log_and_a_rerun(self):
        self.cand("cand-graphs.json", GOOD, GONE)
        self.cand("cand-graphs-gaps.json", PLAIN, GOOD)
        r = self.run_fetch()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        calls = self.calls()
        # One call each for info, captions and storyboard, the 429 retried once; stdin /dev/null.
        self.assertEqual([c.rsplit(" ", 1)[0] for c in calls],
                         [f"info {GOOD}", f"captions {GOOD}", f"captions {GOOD}",
                          f"storyboard {GOOD}", f"info {GONE}", f"info {PLAIN}",
                          f"captions {PLAIN}", f"storyboard {PLAIN}"])
        self.assertTrue(all(c.endswith("stdin=devnull") for c in calls), calls)
        self.assertIn(f"graphs {GOOD}: info, captions (en), storyboard (2 frames)", r.stdout)
        self.assertIn(f"graphs {GONE}: info failed", r.stdout)
        self.assertTrue(r.stdout.rstrip().endswith(
            "FETCHED: 2 ids, 1 not fetched (see _build/watch/fetch-log.md)"), r.stdout)
        # The storyboard's parts, byte-exact, lower-case headers and WebP among them.
        self.assertEqual(self.video(f"{GOOD}.sb-001.webp"), WEBP)
        self.assertEqual(self.video(f"{GOOD}.sb-002.jpg"), JPEG)
        self.assertEqual(self.video(f"{PLAIN}.sb-001.jpg"), JPEG)
        self.assertFalse(os.path.exists(os.path.join(self.root, "_build", "videos", "graphs",
                                                     f"{GOOD}.sb.mhtml")))
        self.assertEqual(json.loads(self.video(f"{GOOD}.info.json"))["chapters"][0]["title"], "Intro")
        self.assertTrue(self.video(f"{GOOD}.en.vtt").startswith(b"WEBVTT"))
        self.assertEqual(self.log(), f"- {GONE} (graphs): info: ERROR: [youtube] {GONE}: "
                                     "Video unavailable\n")
        # A rerun skips the fetched ids and tries the failed one again; its line is not doubled.
        r = self.run_fetch()
        self.assertEqual(r.returncode, 1)
        self.assertEqual([c.rsplit(" ", 1)[0] for c in self.calls()], [f"info {GONE}"])
        self.assertIn(f"graphs {GOOD}: skipped: already fetched", r.stdout)
        self.assertEqual(self.log().count(GONE), 2)
        # A re-fetch that succeeds takes its line out; a line of an id not fetched stays.
        with open(os.path.join(self.root, "_build", "watch", "fetch-log.md"), "a") as f:
            f.write("- vidZZZZZZZ9 (trees): info: gone\n")
        r = self.run_fetch(FAKE_FIX="1")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(self.log(), "- vidZZZZZZZ9 (trees): info: gone\n")
        self.assertTrue(r.stdout.rstrip().endswith("FETCHED: 3 ids, 0 not fetched"), r.stdout)
        self.assertEqual([c.split()[0] for c in self.calls()], ["info", "captions", "storyboard"])
        # --fresh empties the log first.
        r = self.run_fetch("--fresh")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.log(), "")
        self.assertEqual(self.calls(), [])

    def test_a_429_every_time_and_a_short_storyboard_part_are_logged(self):
        self.cand("cand-graphs.json", LIMITED, SHORT)
        r = self.run_fetch()
        self.assertEqual(r.returncode, 1)
        self.assertEqual([c.split()[0] for c in self.calls()].count("captions"), 4 + 1)
        log = self.log()
        self.assertIn(f"- {LIMITED} (graphs): captions: HTTP 429 after 4 tries: ERROR: Unable to "
                      "download video subtitles for 'en': HTTP Error 429", log)
        # A Content-Length 5 bytes past the image: the part ends in other bytes, not FF D9.
        self.assertIn(f"- {SHORT} (graphs): storyboard: part 1 (image/jpeg) is no whole JPEG or "
                      "WebP", log)
        # The captions that did come stay; the rerun fetches only the failed parts.
        r = self.run_fetch()
        modes = [c.rsplit(" ", 1)[0] for c in self.calls()]
        self.assertEqual(modes, [f"captions {LIMITED}"] * 4 + [f"storyboard {SHORT}"])

    def test_a_rerun_recovers_a_storyboard_that_failed_to_parse(self):
        # yt-dlp skips an output file already on disk, so a bad storyboard left behind would be
        # parsed again on every rerun: the failed file goes, and the call forces an overwrite.
        self.cand("cand-graphs.json", SHORT)
        folder = os.path.join(self.root, "_build", "videos", "graphs")
        r = self.run_fetch()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("storyboard: part 1 (image/jpeg) is no whole JPEG", self.log())
        self.assertFalse(os.path.exists(os.path.join(folder, f"{SHORT}.sb.mhtml")))
        r = self.run_fetch(FAKE_FIX="1")
        self.assertEqual(r.returncode, 0, r.stdout + self.log())
        self.assertEqual(self.video(f"{SHORT}.sb-001.jpg"), JPEG)
        self.assertEqual(self.log(), "")
        # A storyboard file a killed run left behind is replaced, never parsed.
        os.remove(os.path.join(folder, f"{SHORT}.sb-001.jpg"))
        with open(os.path.join(folder, f"{SHORT}.sb.mhtml"), "wb") as f:
            f.write(b"stale")
        r = self.run_fetch(FAKE_FIX="1")
        self.assertEqual(r.returncode, 0, r.stdout + self.log())
        self.assertEqual(self.video(f"{SHORT}.sb-001.jpg"), JPEG)

    def test_an_id_not_of_youtube_s_form_never_reaches_yt_dlp(self):
        self.cand("cand-graphs.json", "--exec=x")
        r = self.run_fetch()
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.calls(), [])
        self.assertIn("- --exec=x (graphs): id: not a YouTube id", self.log())

    def test_an_id_with_a_trailing_newline_never_reaches_yt_dlp(self):
        # The whole id must match: `$` alone lets a newline after the eleventh character through.
        self.cand("cand-graphs.json", GOOD + "\n")
        r = self.run_fetch()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(self.calls(), [])
        self.assertIn("id: not a YouTube id", self.log())

    def test_an_invalid_id_is_logged_escaped_and_a_rerun_replaces_its_line(self):
        # A raw newline would split the log line and the stdout line, and a rerun's key (holding
        # the newline) would never match the split line, so the lines would pile up.
        self.cand("cand-graphs.json", GOOD + "\n", "a\x1bb")
        for _ in range(2):
            r = self.run_fetch()
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        log = self.log().splitlines()
        self.assertEqual(log, [f"- {GOOD}\\n (graphs): id: not a YouTube id (11 of A-Z a-z 0-9 _ -)",
                               "- a\\x1bb (graphs): id: not a YouTube id (11 of A-Z a-z 0-9 _ -)"])
        self.assertIn(f"graphs {GOOD}\\n: not fetched\n", r.stdout)
        self.assertIn("graphs a\\x1bb: not fetched\n", r.stdout)
        self.assertNotIn("\x1b", r.stdout)

    def test_a_candidate_with_no_video_id_is_logged_counted_and_exits_1(self):
        # The judge rejects a candidate as `not fetched` only when the log marks it, so one with
        # no id must be in the log and counted, never just named on stdout with exit 0.
        self.cand("cand-graphs.json", PLAIN)
        path = os.path.join(self.root, "_build", "watch", "cand-graphs.json")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        data["ideas"][0]["candidates"] += [{"title": "x", "video_id": None},
                                           {"title": "y\nz", "video_id": ""}]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        for _ in range(2):  # a rerun replaces the lines, never piles them up
            r = self.run_fetch()
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertEqual(self.log().splitlines(),
                             ["- (no id) (graphs): id: no video_id: x",
                              "- (no id) (graphs): id: no video_id: y\\nz"])
            self.assertIn("FETCHED: 1 ids, 2 not fetched", r.stdout)
        self.assertEqual({c.split()[1] for c in self.calls()}, {PLAIN})

    def test_a_video_id_that_isnt_a_string_is_the_shape_error(self):
        for bad in (12345678901, ["x"], {"id": GOOD}):
            with self.subTest(bad=bad):
                self.cand("cand-graphs.json", bad)
                r = self.run_fetch()
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn("not the search part's shape", r.stderr)
                self.assertNotIn("Traceback", r.stderr)
                self.assertEqual(self.calls(), [])

    def test_a_topic_is_fetched_alone_and_bad_usage_exits_2(self):
        self.cand("cand-graphs.json", PLAIN)
        self.cand("cand-trees.json", GOOD)
        r = self.run_fetch("graphs")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual({c.split()[1] for c in self.calls()}, {PLAIN})
        r = self.run_fetch("heaps")
        self.assertEqual(r.returncode, 2)
        self.assertIn("no _build/watch/cand-<topic>.json for: heaps", r.stderr)
        os.remove(os.path.join(self.root, "_build", "watch", "cand-graphs.json"))
        os.remove(os.path.join(self.root, "_build", "watch", "cand-trees.json"))
        r = self.run_fetch()
        self.assertEqual(r.returncode, 2)
        self.assertIn("no _build/watch/cand-*.json", r.stderr)
        with open(os.path.join(self.root, "_build", "watch", "cand-x.json"), "w") as f:
            f.write("[1]")
        r = self.run_fetch()
        self.assertEqual(r.returncode, 2)
        self.assertIn("not the search part's shape", r.stderr)


if __name__ == "__main__":
    unittest.main()
