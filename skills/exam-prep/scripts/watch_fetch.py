#!/usr/bin/python3 -I
"""Fetch the watch list's candidates (08-practice, "Watch list" step 2.2, W40), from the hub root.

  watch_fetch.py [--root DIR] [--fresh] [--pause SECONDS] [<topic>...]

For each candidate video id in `_build/watch/cand-<topic>.json` and `cand-<topic>-gaps.json` (the
search part's files: ideas[].candidates[].video_id), every topic's files when no topic is named,
it writes into `_build/videos/<topic>/`, named by video id:
- `<id>.info.json`: the video's metadata, its chapters among them (`yt-dlp -J`);
- `<id>.<lang>.vtt`: its English captions, auto or manual, in the languages
  `en,en-orig,en-US,en-GB` (W37);
- `<id>.sb-001.jpg` (or `.webp`) on: its storyboard frames, cut from the storyboard's MHTML file.
One `yt-dlp` call each for the info, the captions and the storyboard, each child's stdin
`/dev/null` (W36: a child must never read the caller's input). Caption fetches are rate-limited
(W37): one at a time, PAUSE seconds apart (default 3), and one answered with HTTP 429 is retried
three times, after 10, 20 and 40 times PAUSE seconds. The storyboard (`-f sb0/sb1/sb2/sb3`) is cut
part by part, each part's bytes counted by its Content-Length header, the header names matched in
any case; each part must be a whole JPEG (FF D8 to FF D9) or WebP (its RIFF size matching), or the
storyboard fails (W39: a parser that drops a byte corrupts every frame). The MHTML file is
deleted once its frames are written, and when it fails; one already on disk is deleted before the
call, which passes --force-overwrites (yt-dlp by default skips an output file that exists, so a bad
storyboard left behind would be parsed again on every rerun). The defaults' timings are unmeasured.

A part already on disk is not fetched again: an id with its info, a caption file and a frame is
skipped whole, so a rerun fetches only what failed. A video id not of YouTube's form (11 of A-Z
a-z 0-9 _ -, the whole id, a trailing newline included) is never passed to yt-dlp, and the log
and stdout write it with its control characters, backslashes and non-ASCII escaped (`\\n`), so
it stays on one line and a rerun replaces its line. A candidate with no video_id (or a null or
empty one) is never fetched: it is logged and counted as not fetched, `- (no id) (<topic>): id:
no video_id: <title>`, its title escaped the same way; a video_id that isn't a string is the
cand file's shape error (exit 2).

The fetch log, `_build/watch/fetch-log.md`, holds one line per candidate it couldn't fetch,
`- <id> (<topic>): <part>: <why>[; <part>: <why>]`, which the judge reads (a candidate in it is
rejected as `not fetched`). Each run replaces the lines of the ids it fetches, and the `(no id)`
lines of each topic it reads: a re-fetch that succeeds takes its line out, and the lines of ids
and topics it didn't touch stay. `--fresh` empties the log
first (08-practice passes it on a build's first wave), so no earlier run's line reaches the judge;
without it the log is kept.

Output (stdout): one line per candidate, `<topic> <id>: <what was fetched or skipped>`, then
`FETCHED: N ids, M not fetched` (and the log's path when M > 0). Exit 0 when every candidate is
on disk, 1 when any isn't (each in the log, and the build goes on), 2 on bad usage (no candidate
file, a file that isn't UTF-8 JSON of the search part's shape, no `yt-dlp` on PATH). Stdlib only,
with `yt-dlp` run as a subprocess.
"""
# macOS: /usr/bin/python3 is Apple's 3.9, too old for this script, so re-run it under Homebrew's
# python. The same block heads every script with this shebang (tests/setup/test_python_preamble.py).
import sys
if sys.platform == "darwin" and sys.version_info < (3, 12):
    import os
    if "dotclaude-reexec" not in sys._xoptions:
        for _py in ("/opt/homebrew/bin/python3", "/usr/local/bin/python3"):
            if os.access(_py, os.X_OK):
                os.execv(_py, [_py, "-I", "-X", "dotclaude-reexec", *sys.argv])
    sys.exit(f"{sys.argv[0]}: needs python3 3.12 or newer (brew install python)")

import argparse
import contextlib
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time

WATCH = os.path.join("_build", "watch")
VIDEOS = os.path.join("_build", "videos")
LOG = os.path.join(WATCH, "fetch-log.md")
CAND = re.compile(r"^cand-(.+?)(-gaps)?\.json$")
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")  # fullmatch: `$` would pass a trailing newline
LANGS = "en,en-orig,en-US,en-GB"
STORYBOARD = "sb0/sb1/sb2/sb3"
BACKOFF = (10, 20, 40)  # times --pause, before each retry of a caption fetch answered with 429
TOO_MANY = re.compile(r"\b429\b|Too Many Requests", re.I)
TIMEOUT = 600
# One part's header lines (`Name: value`), ended by a blank line.
HEADERS = re.compile(rb"((?:[A-Za-z][A-Za-z0-9-]*:[^\r\n]*\r?\n)+)\r?\n")


class Usage(Exception):
    pass


def candidates(root, topics):
    """[(topic, [video ids in order, no repeats], [titles with no id])], one per topic."""
    files = {}
    for path in sorted(glob.glob(os.path.join(root, WATCH, "cand-*.json"))):
        m = CAND.match(os.path.basename(path))
        if m:
            files.setdefault(m.group(1), []).append(path)
    if topics:
        missing = [t for t in topics if t not in files]
        if missing:
            raise Usage(f"no {WATCH}/cand-<topic>.json for: {', '.join(missing)}")
    elif not files:
        raise Usage(f"no {WATCH}/cand-*.json in {os.path.abspath(root)}")
    out = []
    for topic in topics or sorted(files):
        ids, unnamed = [], []
        for path in sorted(files[topic], key=lambda p: p.endswith("-gaps.json")):
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                for idea in data["ideas"]:
                    for c in idea.get("candidates", []):
                        vid = c.get("video_id")
                        if vid is not None and not isinstance(vid, str):
                            raise TypeError(f"video_id {vid!r} isn't a string")
                        if not vid:
                            title = c.get("title") or "(untitled)"
                            if title not in unnamed:
                                unnamed.append(title)
                        elif vid not in ids:
                            ids.append(vid)
            except (OSError, UnicodeDecodeError, ValueError) as e:
                raise Usage(f"{path}: can't read it: {e}")
            except (KeyError, TypeError, AttributeError):
                raise Usage(f"{path}: not the search part's shape (ideas[].candidates[].video_id)")
        out.append((topic, ids, unnamed))
    return out


def run(cmd):
    """(exit code, stdout, stderr) of a child whose stdin is /dev/null (W36)."""
    try:
        r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return 124, b"", f"timed out after {TIMEOUT} s".encode()
    return r.returncode, r.stdout, r.stderr


def why(err):
    """The last ERROR line of a child's stderr, or its last line."""
    lines = [l.strip() for l in err.decode("utf-8", "replace").splitlines() if l.strip()]
    errors = [l for l in lines if l.startswith("ERROR")]
    return (errors or lines or ["no message"])[-1]


def url(vid):
    return f"https://www.youtube.com/watch?v={vid}"


def captions_on_disk(folder, vid):
    return sorted(glob.glob(os.path.join(glob.escape(folder), glob.escape(vid) + ".*.vtt")))


def frames_on_disk(folder, vid):
    return sorted(glob.glob(os.path.join(glob.escape(folder), glob.escape(vid) + ".sb-*")))


def image_kind(body):
    """"jpg" or "webp" for a whole image, else None."""
    if body[:3] == b"\xff\xd8\xff" and body[-2:] == b"\xff\xd9":
        return "jpg"
    if (body[:4] == b"RIFF" and body[8:12] == b"WEBP"
            and int.from_bytes(body[4:8], "little") + 8 == len(body)):
        return "webp"
    return None


def storyboard_parts(data):
    """The image parts of an MHTML file, each cut by its Content-Length, header names in any
    case: [(bytes, "jpg" or "webp")]. Raises ValueError on a part that is no whole image."""
    parts, pos = [], 0
    while True:
        m = HEADERS.search(data, pos)
        if not m:
            return parts
        heads = {}
        for line in m.group(1).splitlines():
            name, _, value = line.partition(b":")
            heads[name.strip().lower()] = value.strip()
        size = heads.get(b"content-length")
        if size is None or not size.isdigit():
            pos = m.end()
            continue
        body = data[m.end():m.end() + int(size)]
        pos = m.end() + int(size)
        kind = heads.get(b"content-type", b"").lower()
        if not kind.startswith(b"image/") and image_kind(body) is None:
            continue  # the HTML part
        if len(body) != int(size):
            raise ValueError(f"part {len(parts) + 1} is cut short: {len(body)} of {int(size)} bytes")
        ext = image_kind(body)
        if ext is None:
            raise ValueError(f"part {len(parts) + 1} ({kind.decode('ascii', 'replace')}) is no "
                             "whole JPEG or WebP")
        parts.append((body, ext))


class Fetcher:
    def __init__(self, exe, pause):
        self.exe, self.pause, self.captions_run = exe, pause, False

    def info(self, folder, vid):
        code, out, err = run([self.exe, "-J", "--no-playlist", "--", url(vid)])
        if code:
            return why(err)
        try:
            json.loads(out)
        except ValueError:
            return "yt-dlp -J printed no JSON"
        with open(os.path.join(folder, vid + ".info.json"), "wb") as f:
            f.write(out)
        return None

    def captions(self, folder, vid):
        cmd = [self.exe, "--skip-download", "--no-playlist", "--write-subs", "--write-auto-subs",
               "--sub-langs", LANGS, "--sub-format", "vtt",
               "-o", os.path.join(folder, vid + ".%(ext)s"), "--", url(vid)]
        for tries, wait in enumerate((0,) + BACKOFF, 1):
            if self.captions_run or wait:
                time.sleep(self.pause * (wait or 1))
            self.captions_run = True
            code, _, err = run(cmd)
            if code == 0:
                return None if captions_on_disk(folder, vid) else f"no captions in {LANGS}"
            if not TOO_MANY.search(err.decode("utf-8", "replace")):
                return why(err)
        return f"HTTP 429 after {tries} tries: {why(err)}"

    def storyboard(self, folder, vid):
        path = os.path.join(folder, vid + ".sb.mhtml")
        drop(path)  # a file left behind would be skipped by yt-dlp and parsed again
        code, _, err = run([self.exe, "--no-playlist", "--force-overwrites", "-f", STORYBOARD, "-o",
                            os.path.join(folder, vid + ".sb.%(ext)s"), "--", url(vid)])
        err = why(err) if code else self.frames(folder, vid, path)
        drop(path)
        return err

    @staticmethod
    def frames(folder, vid, path):
        """Cut the storyboard at path into its frames: None, or why it failed."""
        try:
            with open(path, "rb") as f:
                parts = storyboard_parts(f.read())
        except OSError:
            return f"yt-dlp wrote no {vid}.sb.mhtml"
        except ValueError as e:
            return str(e)
        if not parts:
            return "the storyboard holds no image"
        for n, (body, ext) in enumerate(parts, 1):
            with open(os.path.join(folder, f"{vid}.sb-{n:03d}.{ext}"), "wb") as f:
                f.write(body)
        return None


def drop(path):
    with contextlib.suppress(FileNotFoundError):
        os.remove(path)


def fetch(fetcher, folder, vid):
    """(what was done, [(part, why) for each part that failed])."""
    done, failed = [], []
    if not os.path.isfile(os.path.join(folder, vid + ".info.json")):
        err = fetcher.info(folder, vid)
        if err:
            return "info failed", [("info", err)]
        done.append("info")
    if not captions_on_disk(folder, vid):
        err = fetcher.captions(folder, vid)
        if err:
            failed.append(("captions", err))
        else:
            langs = [p.rsplit(".", 2)[-2] for p in captions_on_disk(folder, vid)]
            done.append(f"captions ({', '.join(langs)})")
    if not frames_on_disk(folder, vid):
        err = fetcher.storyboard(folder, vid)
        if err:
            failed.append(("storyboard", err))
        else:
            done.append(f"storyboard ({len(frames_on_disk(folder, vid))} frames)")
    what = ", ".join(done) if done else "nothing new"
    return what + ("; failed: " + ", ".join(p for p, _ in failed) if failed else ""), failed


def read_log(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().splitlines()
    except FileNotFoundError:
        return []


def main(argv=None):
    ap = argparse.ArgumentParser(prog="watch_fetch.py", description="Fetch the watch list's "
                                 "candidates into _build/videos/<topic>/ (see the docstring).")
    ap.add_argument("--root", default=".", help="the hub root (default: here)")
    ap.add_argument("--fresh", action="store_true", help="empty the fetch log first")
    ap.add_argument("--pause", type=float, default=3.0,
                    help="seconds between caption fetches (default 3)")
    ap.add_argument("topics", nargs="*", help="the topics to fetch (default: every cand file's)")
    args = ap.parse_args(argv)
    if args.pause < 0:
        ap.error("--pause can't be negative")
    try:
        todo = candidates(args.root, args.topics)
        exe = shutil.which("yt-dlp")
        if not exe:
            raise Usage("no yt-dlp on PATH")
    except Usage as e:
        print(f"watch_fetch: {e}", file=sys.stderr)
        return 2
    log_path = os.path.join(args.root, LOG)
    log = [] if args.fresh else read_log(log_path)
    fetcher = Fetcher(exe, args.pause)
    fetched = missed = 0
    for topic, ids, unnamed in todo:
        folder = os.path.join(args.root, VIDEOS, topic)
        os.makedirs(folder, exist_ok=True)
        log = [l for l in log if not l.startswith(f"- (no id) ({topic}):")]
        for title in unnamed:
            shown = str(title).encode("unicode_escape").decode("ascii")
            print(f"{topic} (no id): not fetched: no video_id: {shown}", flush=True)
            missed += 1
            log.append(f"- (no id) ({topic}): id: no video_id: {shown}")
        for vid in ids:
            shown = vid.encode("unicode_escape").decode("ascii")
            key = f"- {shown} ({topic}):"
            log = [l for l in log if not l.startswith(key)]
            if not VIDEO_ID.fullmatch(vid):
                failed, what = [("id", "not a YouTube id (11 of A-Z a-z 0-9 _ -)")], "not fetched"
            elif (os.path.isfile(os.path.join(folder, vid + ".info.json"))
                  and captions_on_disk(folder, vid) and frames_on_disk(folder, vid)):
                failed, what = [], "skipped: already fetched"
            else:
                what, failed = fetch(fetcher, folder, vid)
            print(f"{topic} {shown}: {what}", flush=True)
            if failed:
                missed += 1
                log.append(key + " " + "; ".join(f"{p}: {w}" for p, w in failed))
            else:
                fetched += 1
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    with open(log_path, "w", encoding="utf-8") as f:
        f.write("".join(l + "\n" for l in log))
    print(f"FETCHED: {fetched} ids, {missed} not fetched"
          + (f" (see {LOG})" if missed else ""))
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
