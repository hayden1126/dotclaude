"""skills/lanes/scripts/lanelib.py: the shared lint, the sandbox detection and session liveness,
in-process."""
import contextlib
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import _fixture  # noqa: F401  (puts lanelib on sys.path)
import lanelib

UNREAD = {"junk": "{", "deep": "[" * 100000}  # RecursionError in json


class ProseOnly(unittest.TestCase):
    def phrases(self, text):
        return lanelib.relative_phrases(lanelib.prose_only(text))

    def test_comments_inline_code_and_fences_are_dropped(self):
        text = ("<!-- another session -->\nsee `this session`\n```\nmy lane\n```\n"
                "~~~python\nthe other lane\n~~~\nprose: another session\n")
        self.assertEqual(self.phrases(text), ["another session"])

    def test_a_closer_needs_the_same_char_at_least_as_long_and_nothing_after(self):
        # Three backticks don't close a four-backtick fence, a closer with text after it is not
        # a closer, and a tilde line doesn't close a backtick fence.
        for inner in ("```\nmy lane\n", "```` not a closer\nmy lane\n", "~~~~\nmy lane\n"):
            with self.subTest(inner=inner):
                text = "````\n" + inner + "````\nafter: this session\n"
                self.assertEqual(self.phrases(text), ["this session"])
        self.assertEqual(self.phrases("```\nx\n`````  \nthis session\n"), ["this session"])

    def test_a_backtick_in_the_info_string_makes_no_fence(self):
        # CommonMark: ```x``` is inline code, not a fence.
        self.assertEqual(lanelib.fenced(["```x```", "this session", "```"]), [False, False, True])

    def test_a_tab_indented_fence_under_a_list_item_quotes(self):
        # A fence there in CommonMark: linting its example would deny quoted text.
        self.assertEqual(self.phrases("- Run:\n\t```sh\n\techo this session\n\t```\n"), [])

    def test_an_unclosed_fence_runs_to_the_end(self):
        self.assertEqual(self.phrases("this session\n```\nmy lane\n"), ["this session"])


class UnclosedComment(unittest.TestCase):
    """lanelib.comment_flaw and the scan it shares with section(): a flaw the check misses is
    comment text the tools read as the record's."""

    def flaw(self, text):
        line, what = lanelib.comment_flaw(text)
        self.assertEqual(what, lanelib.UNCLOSED)
        return line

    def test_closed_comments_pass(self):
        for text in ("## Next\n<!-- one line -->\n- Step.\n",
                     "## Next\n<!-- a comment\nover lines, quoting `Keep open: <why>` -->\n",
                     "## State\n<!-- a --> x <!-- b -->\n## Next\n<!---->\n- Step.\n",
                     "", None):
            self.assertIsNone(lanelib.comment_flaw(text), text)

    def test_an_unclosed_opener_gives_its_line(self):
        self.assertEqual(self.flaw("# LANE: x\n\n## Next\n- Step.\n<!-- note\n"), 5)
        # A form feed is no line break to an editor, though splitlines() makes it one.
        self.assertEqual(self.flaw("## Next\n\x0c\n<!-- x\n"), 3)
        # The first unclosed one, after a closed one on the same line.
        self.assertEqual(self.flaw("## A\nok\n<!-- a --> <!-- b\n"), 3)

    def test_a_comment_closed_only_in_a_later_section_is_unclosed(self):
        # section() reads each section alone, so the opener's own section keeps it open.
        text = "## State\n<!-- note\n## Next\n- Step. -->\n"
        self.assertEqual(self.flaw(text), 2)

    def test_an_opener_in_code_is_quoted_not_opened(self):
        for text in ("## Backlog\n- An unclosed `<!--` hides `Keep open:`.\n",
                     "## Backlog\n```\n<!-- an example\n```\n",
                     "## Backlog\nquoted `-->`, and `<!--` too\n"):
            self.assertIsNone(lanelib.comment_flaw(text), text)
        # Inside a comment, backticks quote nothing: its first `-->` ends it.
        self.assertIsNone(lanelib.comment_flaw("## Next\n<!-- start with `Keep open: <why>` -->\n"))

    def test_short_comments_close_themselves(self):
        # `<!-->` and `<!--->` are whole comments (CommonMark 0.31, HTML): read as openers, they
        # ran to a later `-->` and hid the flag between.
        for opener in ("<!-->", "<!--->"):
            text = f"## Next\n- Use {opener} here\nKeep open: PR 2\n- and <!-- x -->\n"
            self.assertIsNone(lanelib.comment_flaw(text), opener)
            self.assertEqual(lanelib.kept_open(lanelib.next_block(text)), "Keep open: PR 2")

    def test_a_comment_starting_its_line_leaves_the_flag_at_the_start(self):
        # The blank after `-->` once indented the flag into a wrap of the step before it.
        for comment in ("<!-- docs -->", "<!-- docs\nfollow -->", "  <!-- docs -->"):
            text = f"## Next\n- Ship PR 1.\n{comment} Keep open: PR 2\n"
            self.assertEqual(lanelib.kept_open(lanelib.next_block(text)), "Keep open: PR 2",
                             comment)
        # Mid-line, after text, it stays a mention, as it always was.
        text = "## Next\n- Ship. <!-- docs --> Keep open: PR 2\n"
        self.assertIsNone(lanelib.kept_open(lanelib.next_block(text)))

    def test_quoted_markers_never_hide_keep_open(self):
        # The raw strip ran from a quoted `<!--` to a quoted `-->`, the flag between them gone.
        text = ("## Next\n<!-- template -->\n- Document the `<!--` rule.\nKeep open: docs PR "
                "follows\n- Then fix the `-->` parsing.\n")
        self.assertIsNone(lanelib.comment_flaw(text))
        self.assertEqual(lanelib.kept_open(lanelib.next_block(text)), "Keep open: docs PR follows")
        # A double-backtick span quotes too: read as an empty span and a marker, it didn't.
        text = "## Next\n- Doc the ``<!--`` rule\nKeep open: docs PR\n- And ``-->``\n"
        self.assertIsNone(lanelib.comment_flaw(text))
        self.assertEqual(lanelib.kept_open(lanelib.next_block(text)), "Keep open: docs PR")

    def test_a_fence_never_closed_in_its_section_is_plain_text(self):
        # A mistyped closer (here ```bash) once left every later line looking like code, so the
        # unclosed comment in Next passed while section() leaked it. A fence ends at its section.
        text = ("## State\n```\ncode\n```bash\n## Next\n<!-- start with Keep open: PR 2.\n"
                "- Write the docs test.\n")
        self.assertEqual(self.flaw(text), 6)
        self.assertEqual(self.flaw("## Backlog\n~~~html\n<!--\n"), 3)
        # Its lines read as text in the section too, a closed comment in them stripped.
        self.assertEqual(lanelib.section("## Next\n```\n<!-- x -->- Step.\n", "Next"),
                         "```\n- Step.")

    def test_a_stray_closer_is_a_flaw(self):
        # A comment that quoted `-->` ended there: its tail became the first Next item, where
        # /pass reads the approval marker.
        text = "## Next\n<!-- never `-->` here -->\n- Step.\n"
        self.assertEqual(lanelib.comment_flaw(text), (2, lanelib.STRAY))
        self.assertEqual(lanelib.first_item(lanelib.next_block(text)), "` here -->")
        self.assertEqual(lanelib.comment_flaw("## A\nx --> y\n## B\n<!-- z\n"), (2, lanelib.STRAY))
        self.assertEqual(lanelib.comment_flaw("## A\n<!-- z\nx --> y -->\n"), (3, lanelib.STRAY))

    def test_the_template_splice_that_hid_keep_open(self):
        # An edit at the template comment's own mention of the flag dropped its `-->`: the
        # comment's text became the first step, and kept_open found no line starting with it.
        text = ("# LANE: x\n\n## Next\n"
                "<!-- The exact next concrete step and what to verify. handoff-check fails while "
                "this is empty.\nWhile more PRs will follow this one, start with Keep open: PR 2 "
                "follows for the docs.\n- Write the docs test.\n")
        self.assertIsNone(lanelib.kept_open(lanelib.next_block(text)))
        self.assertEqual(self.flaw(text), 4)


class Sandbox(unittest.TestCase):
    def proc(self, argv0, comm="x"):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        os.makedirs(os.path.join(root, "1"))
        with open(os.path.join(root, "1", "cmdline"), "wb") as f:
            f.write(argv0.encode() + b"\0-c\0rest\0")
        with open(os.path.join(root, "1", "comm"), "w") as f:
            f.write(comm + "\n")
        return root

    def test_pid_one_names_the_sandbox(self):
        self.assertTrue(lanelib.sandboxed(self.proc("apply-seccomp", comm="3")))
        self.assertTrue(lanelib.sandboxed(self.proc("/usr/bin/bwrap")))
        self.assertTrue(lanelib.sandboxed(self.proc("/sbin/init", comm="bwrap")))
        self.assertFalse(lanelib.sandboxed(self.proc("/sbin/init", comm="systemd")))

    def test_a_stale_claude_pid_no_longer_hides_pids(self):
        outside = self.proc("/sbin/init", comm="systemd")
        with mock.patch.dict(os.environ, {"CLAUDE_PID": "999999999"}):
            for var in ("SANDBOX_RUNTIME", "_LANE_TEST_SANDBOXED"):  # the suite may be sandboxed
                os.environ.pop(var, None)
            self.assertTrue(lanelib.pids_visible(outside))

    def test_sandbox_runtime_says_sandboxed(self):
        # Set only inside the sandbox; delegation_common.pids_visible reads it the same way.
        with mock.patch.dict(os.environ, {"SANDBOX_RUNTIME": "1"}):
            os.environ.pop("_LANE_TEST_SANDBOXED", None)
            self.assertFalse(lanelib.pids_visible(self.proc("/sbin/init", comm="systemd")))

    def test_there_is_no_public_override(self):
        with mock.patch.dict(os.environ, {"LANE_SANDBOXED": "0"}):
            os.environ.pop("_LANE_TEST_SANDBOXED", None)
            self.assertFalse(lanelib.pids_visible(self.proc("apply-seccomp")))


class SessionState(unittest.TestCase):
    """A session file's process by its pid and procStart: present while it exists (stopped or
    not), running only while it isn't stopped (Ctrl+Z), gone once exited or its pid reused."""

    def child(self):
        """A running `sleep` and its session file's fields, killed at cleanup (SIGKILL ends a
        stopped process too)."""
        p = subprocess.Popen(["sleep", "60"])
        self.addCleanup(lambda: (p.kill(), p.wait()))
        return p.pid, {"pid": p.pid, "procStart": str(lanelib.proc_start(p.pid))}

    def wait_state(self, pid, stopped):
        deadline = time.monotonic() + 10
        while ((lanelib.proc_stat(pid) or ("", ""))[1] in lanelib.STOPPED) != stopped:
            if time.monotonic() > deadline:
                self.fail(f"{pid} never {'stopped' if stopped else 'continued'}")
            time.sleep(0.01)

    def facts(self, session):
        return lanelib.session_running(session), lanelib.session_stopped(session)

    def test_a_stopped_session_is_present_but_not_running_until_continued(self):
        pid, s = self.child()
        self.assertNotIn(lanelib.session_state(s), (None, *lanelib.STOPPED))
        self.assertEqual(self.facts(s), (True, False))
        os.kill(pid, signal.SIGSTOP)
        self.wait_state(pid, True)
        self.assertIn(lanelib.session_state(s), lanelib.STOPPED)
        self.assertEqual(self.facts(s), (False, True))
        os.kill(pid, signal.SIGCONT)
        self.wait_state(pid, False)
        self.assertEqual(self.facts(s), (True, False))

    def test_a_reused_pid_an_exited_one_or_no_proc_start_is_gone(self):
        pid, s = self.child()
        os.kill(pid, signal.SIGSTOP)  # stopped or not, a pid that names another process is gone
        self.wait_state(pid, True)
        done = subprocess.Popen(["true"])
        done.wait()
        cases = {"pid reused": dict(s, procStart=str(int(s["procStart"]) + 1)),
                 "no procStart": {"pid": pid}, "procStart None": dict(s, procStart=None),
                 "exited": {"pid": done.pid, "procStart": "1"}, "pid a bool": dict(s, pid=True)}
        for why, gone in cases.items():
            with self.subTest(why):
                self.assertIsNone(lanelib.session_state(gone))
                self.assertEqual(self.facts(gone), (False, False))

    def test_live_sessions_hold_a_stopped_session_and_drop_a_reused_pid(self):
        cfg = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, cfg)
        os.makedirs(os.path.join(cfg, "sessions"))
        running, a = self.child()
        stopped, b = self.child()
        _, c = self.child()
        os.kill(stopped, signal.SIGSTOP)
        self.wait_state(stopped, True)
        for s in (a, b, dict(c, procStart=str(int(c["procStart"]) + 1))):
            with open(os.path.join(cfg, "sessions", f"{s['pid']}.json"), "w") as f:
                json.dump(s, f)
        with mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=cfg, _LANE_TEST_SANDBOXED="0"):
            self.assertEqual(sorted(s["pid"] for s in lanelib.live_sessions()),
                             sorted([running, stopped]))


class Walk(unittest.TestCase):
    def test_links_are_never_followed(self):
        root = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        rec = os.path.join(root, "lane", ".lane")
        outside = os.path.join(root, "outside")
        os.makedirs(os.path.join(rec, "artifacts"))
        os.makedirs(outside)
        with open(os.path.join(outside, "key"), "w") as f:
            f.write("secret")
        os.symlink("../..", os.path.join(rec, "artifacts", "src"))
        os.symlink(outside, os.path.join(rec, "artifacts", "out"))
        os.symlink(os.path.join(outside, "key"), os.path.join(rec, "key"))
        walked = {rel: kind for _, rel, kind in lanelib.walk_record(rec)}
        self.assertEqual(walked, {"artifacts": "dir", "artifacts/out": "link",
                                  "artifacts/src": "link", "key": "link"})
        fd = os.open(rec, os.O_RDONLY)
        self.addCleanup(os.close, fd)
        before = lanelib.record_digest(fd)
        os.utime(os.path.join(outside, "key"), (1, 1))
        self.assertEqual(lanelib.record_digest(fd), before)  # a target's change is not ours


class FdCase(unittest.TestCase):
    """A scratch root, files written under it and dirs opened by fd."""

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)

    def write(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)

    def opened(self, path):
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, fd)
        return fd


class ByFd(FdCase):
    """open_dir and copy_record: sandbox-off walks through dirs a lane's sandbox can write, so a
    name may be a link by the time it is used."""

    def test_open_dir_refuses_a_link_anywhere_below_root(self):
        os.makedirs(os.path.join(self.root, "a", "real"))
        os.symlink(os.path.join(self.root, "a"), os.path.join(self.root, "link"))
        os.close(lanelib.open_dir(self.root, "a/real"))
        for rel in ("link/real", "a/../link", "link"):
            with self.subTest(rel=rel), self.assertRaises(OSError):
                os.close(lanelib.open_dir(self.root, rel))
        fd = lanelib.open_dir(self.root, "a/new/deeper", create=True)
        os.close(fd)
        self.assertTrue(os.path.isdir(os.path.join(self.root, "a", "new", "deeper")))
        with self.assertRaises(OSError):  # O_NOFOLLOW never stops `..`: refused by name
            os.close(lanelib.open_dir(self.root, "a/../.."))

    def test_create_at_retries_the_enoent_a_lost_create_race_gives_on_macos(self):
        # macOS's openat(O_CREAT) gives the loser of a race to make the name ENOENT; by the
        # retry the name exists. An ENOENT that lasts (the dir gone) still raises.
        dfd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, dfd)
        real, calls = os.open, []

        def lost_once(name, flags, mode=0o777, *, dir_fd=None):
            calls.append(flags)
            if len(calls) == 1:
                raise FileNotFoundError(2, "No such file or directory", name)
            return real(name, flags, mode, dir_fd=dir_fd)
        with mock.patch.object(lanelib.os, "open", lost_once):
            os.close(lanelib.create_at(".m", os.O_RDWR | os.O_NOFOLLOW, 0o644, dfd))
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(f & os.O_CREAT and not f & os.O_EXCL for f in calls))
        self.assertTrue(os.path.isfile(os.path.join(self.root, ".m")))
        gone = os.path.join(self.root, "gone")
        os.mkdir(gone)
        gfd = os.open(gone, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, gfd)
        os.rmdir(gone)
        with self.assertRaises(FileNotFoundError):
            lanelib.create_at(".m", os.O_RDWR, 0o644, gfd)

    @unittest.skipIf(os.geteuid() == 0, "root reads an execute-only dir")
    def test_open_dir_passes_an_execute_only_dir_on_the_way(self):
        os.makedirs(os.path.join(self.root, "x", "lane"))
        os.chmod(os.path.join(self.root, "x"), 0o111)
        self.addCleanup(os.chmod, os.path.join(self.root, "x"), 0o755)
        os.close(lanelib.open_dir(self.root, "x/lane"))

    def test_copy_record_copies_links_as_links_and_files_with_their_mode(self):
        src = os.path.join(self.root, "rec")
        self.write(os.path.join(src, "STATUS.md"), "# LANE\n")
        os.chmod(os.path.join(src, "STATUS.md"), 0o640)
        self.write(os.path.join(src, "artifacts", "a.png"), "png")
        os.symlink("../..", os.path.join(src, "artifacts", "up"))
        os.mkfifo(os.path.join(src, "fifo"))
        dest = os.path.join(self.root, "dest")
        os.mkdir(dest)
        lanelib.copy_record(self.opened(src), self.opened(dest))
        self.assertEqual(sorted(os.listdir(dest)), ["STATUS.md", "artifacts"])  # no FIFO
        self.assertEqual(os.stat(os.path.join(dest, "STATUS.md")).st_mode & 0o777, 0o640)
        self.assertEqual(os.readlink(os.path.join(dest, "artifacts", "up")), "../..")
        with open(os.path.join(dest, "artifacts", "a.png")) as f:
            self.assertEqual(f.read(), "png")

    def test_copy_record_never_reads_through_a_file_swapped_for_a_link(self):
        # The lane swaps a record file for a link to a read-denied file between the scan and
        # the copy: by path, its content landed in the mirror, which the sandbox can read.
        src = os.path.join(self.root, "rec")
        secret = os.path.join(self.root, "key")
        self.write(secret, "secret")
        self.write(os.path.join(src, "plain"), "x")
        os.makedirs(os.path.join(src, "sub"))
        os.symlink(secret, os.path.join(src, "STATUS.md"))
        os.symlink(self.root, os.path.join(src, "dir"))
        real = os.stat

        def stat(name, *args, **kw):  # the stat sees each before its swap: a file, a dir
            st = real(name, *args, **kw)
            if name == "STATUS.md":
                return real(os.path.join(src, "plain"))
            if name == "dir":
                return real(os.path.join(src, "sub"))
            return st

        dest = os.path.join(self.root, "dest")
        os.mkdir(dest)
        with mock.patch.object(lanelib.os, "stat", side_effect=stat):
            lanelib.copy_record(self.opened(src), self.opened(dest))
        self.assertEqual(os.readlink(os.path.join(dest, "STATUS.md")), secret)
        self.assertEqual(os.readlink(os.path.join(dest, "dir")), self.root)

    def test_copy_record_writes_under_the_dest_it_opened_even_once_its_path_is_a_link(self):
        src = os.path.join(self.root, "rec")
        self.write(os.path.join(src, "STATUS.md"), "# LANE\n")
        self.write(os.path.join(src, "artifacts", "a.png"), "png")
        dest = os.path.join(self.root, "dest")
        os.mkdir(dest)
        dest_fd = self.opened(dest)
        elsewhere = os.path.join(self.root, "elsewhere")
        os.mkdir(elsewhere)
        os.rename(dest, dest + ".old")
        os.symlink(elsewhere, dest)
        lanelib.copy_record(self.opened(src), dest_fd)
        self.assertEqual(os.listdir(elsewhere), [])
        self.assertEqual(sorted(os.listdir(dest + ".old")), ["STATUS.md", "artifacts"])

    def test_copy_record_never_writes_through_a_link_planted_in_dest(self):
        src = os.path.join(self.root, "rec")
        self.write(os.path.join(src, "STATUS.md"), "# LANE\n")
        dest = os.path.join(self.root, "dest")
        os.mkdir(dest)
        target = os.path.join(self.root, "target")
        self.write(target, "keep")
        os.symlink(target, os.path.join(dest, "STATUS.md"))
        with self.assertRaises(FileExistsError):
            lanelib.copy_record(self.opened(src), self.opened(dest))
        with open(target) as f:
            self.assertEqual(f.read(), "keep")


class SyncRecord(FdCase):
    """sync_record: the Stop hook's mirror, updated in place. The copies are counted, not timed: a
    whole copy on every change is what ran big records into the hook's 5 s limit."""

    def setUp(self):
        super().setUp()
        self.src = os.path.join(self.root, "rec")
        self.dest = os.path.join(self.root, "dest")
        self.temps = os.path.join(self.root, "temps")
        os.mkdir(self.dest)
        os.mkdir(self.temps)
        self.write(os.path.join(self.src, "STATUS.md"), "# LANE\n")

    def sync(self, deadline=float("inf")):
        """(finished, skipped, files copied)"""
        with mock.patch.object(lanelib, "copy_fd", side_effect=lanelib.copy_fd) as copies:
            finished, skipped = self.sync_fds(deadline)
        self.assertEqual(os.listdir(self.temps), [])
        return finished, skipped, copies.call_count

    def tree(self, root):
        """{relative path: 'dir', a link's target, or (bytes, mode, mtime)}"""
        out = {}
        for path, rel, kind in lanelib.walk_record(root):
            if kind == "file":
                st = os.stat(path)
                with open(path, "rb") as f:
                    out[rel] = f.read(), st.st_mode, st.st_mtime_ns
            else:
                out[rel] = os.readlink(path) if kind == "link" else "dir"
        return out

    def artifacts(self, n):
        for i in range(n):
            self.write(os.path.join(self.src, "artifacts", f"d{i % 7}", f"f{i}"), f"artifact {i}")

    def test_one_changed_file_is_one_copy(self):
        self.artifacts(200)
        self.assertEqual(self.sync(), (True, [], 201))
        self.assertEqual(self.sync(), (True, [], 0))
        self.write(os.path.join(self.src, "STATUS.md"), "# LANE\n- more\n")
        self.assertEqual(self.sync(), (True, [], 1))
        self.assertEqual(self.tree(self.dest), self.tree(self.src))

    def test_size_mtime_and_mode_each_tell_a_change(self):
        path = os.path.join(self.src, "a")
        self.write(path, "one")
        self.sync()
        st = os.stat(path)
        self.write(path, "longer")
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertEqual(self.sync()[2], 1)
        self.write(path, "LONGER")
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns - 1))  # older counts too: a cp -p
        self.assertEqual(self.sync()[2], 1)
        os.chmod(path, 0o600)
        self.assertEqual(self.sync()[2], 1)
        self.assertEqual(self.tree(self.dest), self.tree(self.src))

    def finish(self, each=lambda: None):
        """Syncs past their deadline until one finishes; each runs before every one."""
        for _ in range(50):
            each()
            finished, skipped, _ = self.sync(0)
            if finished:
                return skipped
        self.fail("no progress")

    def test_a_sync_past_its_deadline_copies_the_record_and_one_entry(self):
        self.artifacts(5)
        self.assertEqual(self.sync(0), (False, [], 2))
        self.assertIn("STATUS.md", self.tree(self.dest))
        self.finish()
        self.assertEqual(self.tree(self.dest), self.tree(self.src))

    def test_a_record_that_changes_every_turn_never_starves_the_artifacts(self):
        self.artifacts(5)
        turns = iter(range(99))
        self.finish(lambda: self.write(os.path.join(self.src, "STATUS.md"),
                                       "# LANE\n" + "x" * next(turns)))
        self.assertEqual(self.tree(self.dest), self.tree(self.src))

    @unittest.skipIf(os.geteuid() == 0, "root reads a chmod 0 file")
    def test_an_entry_that_always_fails_never_starves_the_rest(self):
        self.artifacts(5)
        locked = os.path.join(self.src, "AAA")
        self.write(locked, "x")
        os.chmod(locked, 0)
        self.assertEqual(len(self.finish()), 1)
        self.assertEqual(len(os.listdir(os.path.join(self.dest, "artifacts"))), 5)

    def test_a_file_that_does_not_fit_on_the_disk_never_blocks_a_smaller_one(self):
        self.artifacts(5)
        for name in ("big", "bigger", "z/big"):
            self.write(os.path.join(self.src, name), "x" * (100 + len(name)))
        real, tried = lanelib.copy_fd, []

        def copy(src, out):
            size = os.fstat(src).st_size
            if size >= 100:
                tried.append(size)
                raise OSError(28, "No space left on device")
            real(src, out)
        with mock.patch.object(lanelib, "copy_fd", side_effect=copy):
            finished, skipped = self.sync_fds()
        self.assertTrue(finished)
        self.assertEqual([s.partition(":")[0] for s in skipped], ["big", "bigger", "z/big"])
        self.assertEqual(tried, [103])  # each try fills the disk: none as big is tried again
        self.assertEqual(len(os.listdir(os.path.join(self.dest, "artifacts"))), 5)

    def test_a_killed_copy_leaves_nothing_in_the_mirror(self):
        # `lane done` archives the mirror once the worktree is gone: half a file is no record.
        self.write(os.path.join(self.src, "big"), "x" * 100)
        os.unlink(os.path.join(self.src, "STATUS.md"))

        def killed(src, out):
            os.write(out, b"part")
            os._exit(9)
        pid = os.fork()
        if not pid:
            try:
                lanelib.copy_fd = killed
                self.sync_fds()
            finally:
                os._exit(1)
        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), 9)
        self.assertEqual(os.listdir(self.dest), [])
        self.assertEqual(len(os.listdir(self.temps)), 1)

    def test_the_record_goes_ahead_of_other_files_and_of_a_spent_deadline(self):
        self.write(os.path.join(self.dest, "AAA-gone"), "x")
        for name in ("AAB", "AAC"):
            self.write(os.path.join(self.src, name), "x")
        self.assertFalse(self.sync(0)[0])
        self.assertEqual(list(self.tree(self.dest)), ["STATUS.md"])

    def sync_fds(self, deadline=float("inf")):
        return lanelib.sync_record(self.opened(self.src), self.opened(self.dest),
                                   self.opened(self.temps), deadline)

    def test_the_digest_never_enters_a_dir_swapped_for_a_link(self):
        victim = os.path.join(self.root, "victim")
        os.mkdir(victim)
        sub = os.path.join(self.src, "sub")
        real = os.scandir

        def digest():
            os.mkdir(sub)

            def scandir(d):  # the first listing is the record's own; sub is a dir in it
                entries = real(d)
                if os.path.isdir(sub) and not os.path.islink(sub):
                    found = list(entries)
                    [e.stat(follow_symlinks=False) for e in found]
                    os.rmdir(sub)
                    os.symlink(victim, sub)
                    return contextlib.nullcontext(found)
                return entries
            with mock.patch.object(lanelib.os, "scandir", side_effect=scandir):
                out = lanelib.record_digest(self.opened(self.src))
            os.unlink(sub)
            return out
        before = digest()
        self.write(os.path.join(victim, "key"), "secret")
        self.assertEqual(digest(), before)

    def test_removals_come_before_copies(self):
        # Where names ignore case (macOS), a.md renamed A.md is one entry in the mirror: removing
        # a.md after A.md was copied over it would leave neither.
        self.write(os.path.join(self.src, "a.md"), "x")
        self.sync()
        os.rename(os.path.join(self.src, "a.md"), os.path.join(self.src, "A.md"))
        order = []
        with mock.patch.object(lanelib, "remove_at", side_effect=lambda d, n: order.append(n)), \
                mock.patch.object(lanelib, "_replace", side_effect=lambda s, d, t, n: order.append(n)):
            self.sync()
        self.assertEqual(order, ["a.md", "A.md"])

    def test_a_dir_nested_too_deep_costs_only_itself(self):
        fd = os.open(self.src, os.O_RDONLY)
        for _ in range(sys.getrecursionlimit() // 2):
            os.mkdir("a", dir_fd=fd)
            nxt = os.open("a", os.O_RDONLY, dir_fd=fd)
            os.close(fd)
            fd = nxt
        os.close(fd)
        self.write(os.path.join(self.src, "z", "x"), "x")
        finished, skipped = self.sync_fds()
        self.assertEqual((finished, len(skipped)), (True, 1))
        self.assertTrue(os.path.isfile(os.path.join(self.dest, "z", "x")))
        lanelib.record_digest(self.opened(self.src))

    def test_the_record_is_current_even_when_the_artifacts_never_fit(self):
        self.artifacts(5)
        self.sync(0)
        self.write(os.path.join(self.src, "STATUS.md"), "# LANE\n- newer\n")
        self.assertFalse(self.sync(0)[0])
        with open(os.path.join(self.dest, "STATUS.md")) as f:
            self.assertIn("newer", f.read())

    def test_deletions_and_changed_types_carry_over(self):
        for name in ("gone", "file-dir", "file-link", "dir-file/x", "dir-link/x", "gone-dir/x"):
            self.write(os.path.join(self.src, name), name)
        for name in ("link-file", "link-dir", "link-link"):
            os.symlink("STATUS.md", os.path.join(self.src, name))
        self.sync()
        self.assertEqual(self.tree(self.dest), self.tree(self.src))
        for name in ("gone", "file-dir", "file-link", "link-file", "link-dir", "link-link"):
            os.unlink(os.path.join(self.src, name))
        for name in ("dir-file", "dir-link", "gone-dir"):
            shutil.rmtree(os.path.join(self.src, name))
        for name in ("file-dir/y", "link-dir/y", "dir-file", "link-file"):
            self.write(os.path.join(self.src, name), "new")
        for name in ("file-link", "dir-link", "link-link"):
            os.symlink("elsewhere", os.path.join(self.src, name))
        self.write(os.path.join(self.dest, ".tmp-1-2"), "not the source's")
        self.assertEqual(self.sync()[:2], (True, []))
        self.assertEqual(self.tree(self.dest), self.tree(self.src))

    def test_a_failed_copy_leaves_the_last_one_and_no_temp(self):
        self.sync()
        self.write(os.path.join(self.src, "STATUS.md"), "# LANE\n- more\n")
        with mock.patch.object(lanelib, "copy_fd", side_effect=OSError(5, "Input/output error")):
            finished, skipped = self.sync_fds()
        self.assertTrue(finished)
        self.assertEqual(len(skipped), 1)
        self.assertIn("STATUS.md", skipped[0])
        self.assertEqual({k: v[0] for k, v in self.tree(self.dest).items()},
                         {"STATUS.md": b"# LANE\n"})

    @unittest.skipIf(os.geteuid() == 0, "root reads a chmod 0 file")
    def test_an_unreadable_entry_is_skipped_and_named(self):
        self.write(os.path.join(self.src, "a", "locked"), "x")
        self.write(os.path.join(self.src, "b", "x"), "x")
        self.write(os.path.join(self.src, "z", "after"), "x")
        for name in ("a/locked", "b"):
            path = os.path.join(self.src, name)
            os.chmod(path, 0)
            self.addCleanup(os.chmod, path, 0o755)
        finished, skipped, _ = self.sync()
        self.assertTrue(finished)
        self.assertEqual([s.partition(":")[0] for s in skipped], ["a/locked", "b"])
        self.assertTrue(os.path.isfile(os.path.join(self.dest, "z", "after")))

    def test_a_dir_that_cant_be_listed_loses_nothing(self):
        self.write(os.path.join(self.src, "a", "kept"), "x")
        self.sync()
        real = os.scandir
        blocked = os.stat(os.path.join(self.src, "a")).st_ino

        def scandir(d):
            if isinstance(d, int) and os.fstat(d).st_ino == blocked:
                raise OSError(5, "Input/output error")
            return real(d)
        with mock.patch.object(lanelib.os, "scandir", side_effect=scandir):
            finished, skipped, _ = self.sync()
        self.assertEqual(len(skipped), 1)
        self.assertTrue(os.path.isfile(os.path.join(self.dest, "a", "kept")))

    def test_links_planted_in_the_mirror_are_replaced_never_followed(self):
        victim = os.path.join(self.root, "victim")
        self.write(os.path.join(victim, "STATUS.md"), "keep")
        self.write(os.path.join(victim, "x"), "keep")
        self.write(os.path.join(self.src, "artifacts", "x"), "ours")
        os.symlink(os.path.join(victim, "STATUS.md"), os.path.join(self.dest, "STATUS.md"))
        os.symlink(victim, os.path.join(self.dest, "artifacts"))
        os.symlink(victim, os.path.join(self.dest, "extra"))
        before = self.tree(victim)
        self.assertEqual(self.sync()[:2], (True, []))
        self.assertEqual(self.tree(victim), before)
        self.assertEqual(self.tree(self.dest), self.tree(self.src))

    def test_a_dir_swapped_for_a_link_after_the_listing_is_never_entered(self):
        # Either side: the source's link would be read through, the mirror's written through.
        victim = os.path.join(self.root, "victim")
        self.write(os.path.join(victim, "key"), "secret")
        self.write(os.path.join(self.src, "artifacts", "x"), "ours")
        for side in ("src", "dest"):
            with self.subTest(side=side):
                shutil.rmtree(self.dest)
                os.mkdir(self.dest)
                self.sync()
                self.write(os.path.join(self.src, "STATUS.md"), f"changed for {side}")
                sub = os.path.join(getattr(self, side), "artifacts")
                real = lanelib.copy_fd

                def swap(*args):  # STATUS.md's copy: both roots are listed, no subdir opened yet
                    real(*args)
                    os.rename(sub, sub + ".aside")
                    os.symlink(victim, sub)
                before = self.tree(victim)
                with mock.patch.object(lanelib, "copy_fd", side_effect=swap):
                    finished, skipped = self.sync_fds()
                self.assertEqual([s.partition(":")[0] for s in skipped], ["artifacts"])
                self.assertEqual(self.tree(victim), before)
                self.assertNotIn(b"secret", [v[0] for v in self.tree(self.dest).values()])
                os.unlink(sub)
                os.rename(sub + ".aside", sub)


class LeadRelink(_fixture.LiveSessions):
    """lanelib.lead_relink in process, for a child standing in for the hook (its pid): which
    proof, if any, says the session running it continues the recorded lead. This test runner
    plays that session's claude where one must be above the child."""

    OLD, NEW = "s-old", "s-new"

    def setUp(self):
        super().setUp()
        self.repo = lanelib.Repo(self.main, self.common)
        patch = mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=os.path.join(self.home, ".claude"))
        patch.start()
        self.addCleanup(patch.stop)

    def relink(self, sid, pane="new"):
        return lanelib.lead_relink(self.repo, sid, pid=self.child(self.main, pane=pane))

    def marker(self, pane="%3", **fields):
        """A pass-last marker for pane, written as pass-respawn's write_last writes it, of the
        recorded session passing there on this test's server, unless fields say otherwise."""
        sock, server, _ = self.server.rsplit(",", 2)
        tab = {"socket": sock, "server_start": 0, "server_pid": int(server), "pane": pane}
        self.write(os.path.join(lanelib.state_dir(), "pass-last", pane[1:] + ".json"),
                   json.dumps({"tab": tab, "from_session": self.OLD, "written_at": 0, **fields}))

    def test_no_record_proves_nothing(self):
        self.assertIsNone(self.relink(self.OLD))

    def test_a_running_lead_is_kept_but_for_a_clear_in_it(self):
        self.write_lead(self.child(self.main), sid=self.OLD)
        self.assertIsNone(self.relink(self.OLD))  # the fast path
        self.assertIsNone(self.relink(self.NEW))  # a side chat: the lead isn't above it
        # This runner plays the lead, the nearest session above every child; its file holds the
        # id the /clear gave it.
        self.write_lead(os.getpid(), sid=self.OLD)
        self.session(self.main, pid=os.getpid(), sock=None, sessionId=self.NEW)
        self.assertEqual(self.relink(self.NEW), "clear")
        self.assertIsNone(self.relink(self.OLD))
        # A claude the lead runs, before its own session file is written (the lead is then the
        # nearest session above its hook), carries an id the lead's file doesn't: no clear.
        self.assertIsNone(self.relink("s-child"))
        # Nor before the lead's own file has taken the new id: the next Stop sees it.
        self.session(self.main, pid=os.getpid(), sock=None, sessionId=self.OLD)
        self.assertIsNone(self.relink(self.NEW))

    def test_a_resume_needs_the_lead_gone_or_stopped(self):
        # This runner plays the resumed session, the nearest above every child, holding the id.
        self.session(self.main, pid=os.getpid(), sock=None, sessionId=self.OLD)
        self.write_lead(self.child(self.main, done=True), start=1, sid=self.OLD)
        self.assertEqual(self.relink(self.OLD), "resume")
        self.assertIsNone(self.relink(self.NEW))
        # The nearest session must hold the id itself: a claude a side chat runs, before its
        # own file exists, proves nothing for the side chat.
        self.session(self.main, pid=os.getpid(), sock=None, sessionId=self.NEW)
        self.assertIsNone(self.relink(self.OLD))
        self.session(self.main, pid=os.getpid(), sock=None, sessionId=self.OLD)
        stopped = self.child(self.main)
        self.stop(stopped)
        self.write_lead(stopped, sid=self.OLD)
        self.assertEqual(self.relink(self.OLD), "resume")
        self.assertIsNone(self.relink(self.NEW))

    def test_an_unread_session_file_in_main_never_heals(self):
        # It may be a second continuation (lanelib.lead_unknown), so neither heals. One whose
        # process runs outside main can't be, so the resume still heals.
        self.session(self.main, pid=os.getpid(), sock=None, sessionId=self.OLD)
        self.write_lead(self.child(self.main, done=True), start=1, sid=self.OLD)
        for why, junk in UNREAD.items():
            with self.subTest(why):
                path = os.path.join(self.home, ".claude", "sessions",
                                    f"{self.child(self.main)}.json")
                self.write(path, junk)
                self.assertIsNone(self.relink(self.OLD))
                os.rename(path, os.path.join(os.path.dirname(path),
                                             f"{self.child(self.tmp)}.json"))
                self.assertEqual(self.relink(self.OLD), "resume")

    def test_a_pass_needs_a_fresh_marker_of_the_lead_leaving_this_pane(self):
        # The claude above the child: the successor, with its own new id.
        self.session(self.main, pid=os.getpid(), sock=None, sessionId=self.NEW)
        started = lanelib.proc_epoch(lanelib.proc_start(os.getpid()))
        self.write_lead(self.child(self.main, done=True), start=1, sid=self.OLD,
                        tmux=self.tmux_of("%3"))
        sock, server, _ = self.server.rsplit(",", 2)
        for at in (started - 10, started - 119, started + 1):
            with self.subTest(written_at=at - started):
                self.marker(written_at=at)
                self.assertEqual(self.relink(self.NEW, pane="%3"), "pass")
        cases = {
            "written too early": dict(written_at=started - 200),
            "written after the start": dict(written_at=started + 5),
            "another session's pass": dict(written_at=started, from_session="s-other"),
            "a tab on another socket": dict(written_at=started, tab=dict(
                socket=sock + "x", server_start=0, server_pid=int(server), pane="%3")),
            "a tab on another server": dict(written_at=started, tab=dict(
                socket=sock, server_start=0, server_pid=int(server) + 1, pane="%3")),
            "a tab of another pane": dict(written_at=started, tab=dict(
                socket=sock, server_start=0, server_pid=int(server), pane="%4")),
        }
        for why, fields in cases.items():
            with self.subTest(why):
                self.marker(**fields)
                self.assertIsNone(self.relink(self.NEW, pane="%3"))
        self.marker(written_at=started)
        self.assertIsNone(self.relink(self.NEW, pane="%4"))  # this session in another pane
        self.assertIsNone(self.relink(self.NEW, pane=None))  # or outside tmux
        os.remove(os.path.join(self.home, ".claude", "sessions", f"{os.getpid()}.json"))
        self.assertIsNone(self.relink(self.NEW, pane="%3"))  # no claude above it
        self.session(self.main, pid=os.getpid(), sock=None)
        self.assertIsNone(self.relink(self.NEW, pane="%3"))  # one holding another id
        self.session(self.main, pid=os.getpid(), sock=None, sessionId=self.NEW)
        self.assertEqual(self.relink(self.NEW, pane="%3"), "pass")
        self.write_lead(self.child(self.main, done=True), start=1, sid=self.OLD)  # no tmux
        self.assertIsNone(self.relink(self.NEW, pane="%3"))

    def test_only_a_well_formed_marker_counts(self):
        rec = {"sessionId": self.OLD, "tmux": tuple(self.tmux_of("%3"))}
        path = os.path.join(lanelib.state_dir(), "pass-last", "3.json")
        self.marker(written_at=1.5)
        self.assertEqual(lanelib.pass_marker(rec), 1.5)
        good = self.read(path)
        bad = {"not JSON": "{", "a list": "[]", "nested past json's reach": "[" * 100000,
               "too long": good[:-1] + " " * lanelib.PASS_LAST_MAX + "}"}
        for why, fields in {"no tab": dict(tab=None), "a server pid string": dict(tab=dict(
                                json.loads(good)["tab"], server_pid=str(self.tmux_of("%3")[1]))),
                            "a written_at bool": dict(written_at=True),
                            "a written_at string": dict(written_at="1.5"),
                            "a written_at NaN": dict(written_at=float("nan")),
                            "a from_session list": dict(from_session=[self.OLD])}.items():
            bad[why] = json.dumps({**json.loads(good), **fields})
        for why, text in bad.items():
            with self.subTest(why):
                self.write(path, text)
                self.assertIsNone(lanelib.pass_marker(rec))
        elsewhere = os.path.join(self.tmp, "elsewhere.json")
        self.write(elsewhere, good)
        os.remove(path)
        os.symlink(elsewhere, path)
        self.assertIsNone(lanelib.pass_marker(rec))  # never through a link
        os.remove(path)
        os.mkfifo(path)
        self.assertIsNone(lanelib.pass_marker(rec))  # nor waiting on a FIFO

    def test_ticks_become_epoch_seconds_by_the_boot_time(self):
        pid = self.child(self.main)
        epoch = lanelib.proc_epoch(lanelib.proc_start(pid))
        self.assertLess(abs(epoch - time.time()), 2)  # wall clock
        fake = os.path.join(self.tmp, "proc")
        self.write(os.path.join(fake, "stat"), "cpu  1 2 3\nintr 5 6\nbtime 1700000000\n")
        hz = os.sysconf("SC_CLK_TCK")
        self.assertEqual(lanelib.proc_epoch(250 * hz, fake), 1700000250)
        self.write(os.path.join(fake, "stat"), "cpu  1 2 3\nbtime x\n")
        self.assertIsNone(lanelib.proc_epoch(1, fake))

    def test_the_ancestry_walk_is_bounded(self):
        pid = self.child(self.main)
        me = (os.getpid(), lanelib.proc_start(os.getpid()))
        self.assertEqual(lanelib.ancestry(pid)[0], me)
        self.assertIn((os.getppid(), lanelib.proc_start(os.getppid())), lanelib.ancestry(pid))
        self.assertEqual(lanelib.ancestry(pid, limit=1), [me])


class Picks(unittest.TestCase):
    """The model and effort `lane init` and `lane open` accept, and what pass-respawn carries."""

    def test_a_model_is_an_alias_or_a_claude_full_name_with_a_1m_where_one_exists(self):
        for name in ("opus", "sonnet", "haiku", "fable", "opusplan", "default", "sonnet[1m]",
                     "fable[1m]", "claude-sonnet-5-5", "claude-haiku-4-5-20251001",
                     "claude-opus-5-5[1m]"):
            with self.subTest(name=name):
                self.assertIsNone(lanelib.model_problem(name))

    def test_a_typo_a_flag_or_shell_syntax_is_no_model(self):
        # default[1m] fails at its first request, and /model says haiku and opusplan have no 1M
        # form (probed 2026-10-15).
        for name in ("sonet", "Opus", "-x", "--dangerously-skip-permissions", "opus;x", "opus x",
                     "claude-", "claude-opus-", "claude-Opus-5", "opus[2m]", "default[1m]",
                     "haiku[1m]", "opusplan[1m]", "", None, 5):
            with self.subTest(name=name):
                self.assertIn("is not a model", lanelib.model_problem(name))

    def test_a_model_could_run_as_an_id_of_its_own_family_only(self):
        for name, ran in (("sonnet", "claude-sonnet-5-5"), ("sonnet[1m]", "claude-sonnet-5-5"),
                          ("opusplan", "claude-sonnet-5-5"), ("opusplan", "claude-opus-5-5"),
                          ("default", "claude-haiku-5-5"), ("claude-opus-5-5", "claude-opus-5-5"),
                          ("claude-opus-5-5[1m]", "claude-opus-5-5"),
                          ("claude-haiku-4-5", "claude-haiku-4-5-20251001"),  # a dated id
                          ("claude-sonnet-4-5[1m]", "claude-sonnet-4-5-20250929"),
                          ("claude-sonnet-4@20250514", "claude-opus-5-5")):  # can't be judged
            with self.subTest(name=name, ran=ran):
                self.assertTrue(lanelib.could_run(name, ran))
        for name, ran in (("sonnet", "claude-opus-5-5"), ("opusplan", "claude-haiku-5-5"),
                          ("claude-opus-5-5", "claude-opus-4-8"), ("haiku", "claude-sonnet-5-5"),
                          ("claude-opus-5", "claude-opus-5-5"),  # a prefix is no date
                          ("claude-opus-4.5", "claude-opus-4-5")):  # a '.' is no wildcard
            with self.subTest(name=name, ran=ran):
                self.assertFalse(lanelib.could_run(name, ran))

    def test_an_effort_is_one_of_the_five_levels(self):
        for level in lanelib.EFFORTS:
            self.assertIsNone(lanelib.effort_problem(level))
        for level in ("extreme", "High", "ultracode", "", None):
            with self.subTest(level=level):
                self.assertIn("low, medium, high, xhigh, max", lanelib.effort_problem(level))

    def test_a_carried_model_needs_only_a_safe_shape(self):
        # A value the old claude already launched with: no typo check, only nothing that reads
        # as a flag or carries shell or control characters.
        for name in ("opus", "us.anthropic.claude-sonnet-5-5-v1:0", "claude-opus-5-5[1m]",
                     "my/model", "claude-sonnet-4@20250514"):
            with self.subTest(name=name):
                self.assertTrue(lanelib.safe_model(name))
        for name in ("-x", "", "a b", "a;b", "a\nb", "x" * 101, None):
            with self.subTest(name=name):
                self.assertFalse(lanelib.safe_model(name))

    def test_a_pick_flag_takes_a_safe_model_or_one_of_the_five_efforts(self):
        for flag, value in (("--model", "opus"), ("--model", "claude-opus-5-5[1m]"),
                            ("--effort", "low"), ("--effort", "max")):
            with self.subTest(flag=flag, value=value):
                self.assertTrue(lanelib.pick_ok(flag, value))
        for flag, value in (("--model", "-x"), ("--model", "a b"), ("--model", None),
                            ("--effort", "extreme"), ("--effort", "High"), ("--effort", 3),
                            ("--name", "opus")):
            with self.subTest(flag=flag, value=value):
                self.assertFalse(lanelib.pick_ok(flag, value))

    def test_a_stored_pick_keeps_each_field_only_in_its_shape(self):
        # An entry written before the fields existed has neither, and a bad field costs only its
        # own flag.
        for entry, pick in (({"model": "sonnet", "effort": "low"},
                             {"--model": "sonnet", "--effort": "low"}),
                            ({"effort": "high"}, {"--effort": "high"}),
                            ({}, {}),
                            ({"session_id": "x", "cwd": "/x"}, {}),
                            ({"model": "a b", "effort": "high"}, {"--effort": "high"}),
                            ({"model": 5, "effort": "extreme"}, {}),
                            ({"model": ["opus"], "effort": None}, {})):
            with self.subTest(entry=entry):
                self.assertEqual(lanelib.stored_pick(entry), pick)


def command(name, args=""):
    """A slash command's user entry, as Claude Code 2.1.301 writes /model and /effort."""
    return {"type": "user", "isSidechain": False, "message": {"role": "user", "content": (
        f"<command-name>{name}</command-name>\n            <command-message>{name[1:]}"
        f"</command-message>\n            <command-args>{args}</command-args>")}}


def reply(model, effort="medium"):
    """A main-chain assistant entry and what it ran with."""
    return {"type": "assistant", "isSidechain": False, "effort": effort,
            "message": {"model": model, "role": "assistant",
                        "content": [{"type": "text", "text": "ok"}]}}


class CarriedPick(unittest.TestCase):
    """carried_pick in-process: tests/pass covers the plain pass through pass-respawn's CLI; this
    covers a /model no reply followed, which a pass and a resume (tab restore, the shelf's Open)
    carry alike, and a session launched with no --model, which ANTHROPIC_MODEL pins."""

    LAUNCHED = {"--model": "sonnet", "--effort": "low"}

    def transcript(self, *entries):
        fd, path = tempfile.mkstemp(suffix=".jsonl")
        self.addCleanup(os.remove, path)
        with os.fdopen(fd, "w") as f:
            f.writelines(json.dumps(e) + "\n" for e in entries)
        return path

    def test_a_model_argument_no_reply_followed_carries(self):
        # The server died, or the pass came, between the /model and its first reply. The fresh
        # claude would take the pin, not the pick, so the argument carries; the effort the
        # /model moved has no entry to say what, so it drops to the saved default.
        for after in ([], [reply("<synthetic>", None)]):
            with self.subTest(after=after):
                path = self.transcript(reply("claude-sonnet-5-5", "low"),
                                       command("/model", "opus[1m]"), *after)
                self.assertEqual(lanelib.carried_pick(self.LAUNCHED, path),
                                 ["--model", "opus[1m]"])
                self.assertEqual(lanelib.carried_pick({}, path), ["--model", "opus[1m]"])

    def test_a_menu_pick_or_a_bad_argument_with_no_reply_drops_the_model(self):
        for args in ("", "sonet", "-x"):
            with self.subTest(args=args):
                path = self.transcript(reply("claude-sonnet-5-5", "low"), command("/model", args))
                self.assertEqual(lanelib.carried_pick(self.LAUNCHED, path), [])
                self.assertEqual(lanelib.carried_pick({}, path), [])

    def test_a_model_pick_carries_with_no_launch_flag(self):
        # Launched bare, the fresh claude would take the pin: the /model carries as it would
        # over a launch --model.
        for args, ran, model in (("sonnet", "claude-sonnet-5-5", "sonnet"),
                                 ("", "claude-haiku-5-5", "claude-haiku-5-5"),
                                 ("sonnet", "claude-opus-5-5", "claude-opus-5-5")):
            with self.subTest(args=args, ran=ran):
                path = self.transcript(reply("claude-opus-5-5", "high"), command("/model", args),
                                       reply(ran, "high"))
                self.assertEqual(lanelib.carried_pick({}, path), ["--model", model])
                self.assertEqual(lanelib.carried_pick({"--effort": "low"}, path),
                                 ["--model", model, "--effort", "high"])

    def test_a_model_default_argument_carries_with_no_launch_flag(self):
        # --model default is the account's default, not the pin (probed 2026-10-23 on 2.1.309):
        # what the /model picked, so it carries like any other argument.
        path = self.transcript(command("/model", "default"), reply("claude-opus-5-5", "high"))
        self.assertEqual(lanelib.carried_pick({}, path), ["--model", "default"])

    def test_with_no_launch_model_the_replies_before_a_command_go_unparsed(self):
        path = self.transcript(*[reply("claude-opus-5-5", "high")] * 5, command("/model", "sonnet"),
                               reply("claude-sonnet-5-5", "low"))
        with mock.patch.object(lanelib, "ran", wraps=lanelib.ran) as ran:
            self.assertEqual(lanelib.carried_pick({"--effort": "low"}, path),
                             ["--model", "sonnet", "--effort", "low"])
        self.assertEqual(ran.call_count, 1)
        with mock.patch.object(lanelib, "ran", wraps=lanelib.ran) as ran:
            lanelib.carried_pick(self.LAUNCHED, path)
        self.assertEqual(ran.call_count, 6)

    def test_with_no_launch_flag_no_model_command_carries_nothing(self):
        # What ran says nothing without a launch value to hold it against (a /model before a
        # /clear reverts to the pin), and an /effort carries only over a launch --effort: the
        # saved default it wrote applies.
        path = self.transcript(reply("claude-sonnet-5-5", "low"), command("/effort", "max"),
                               reply("claude-sonnet-5-5", "max"))
        self.assertEqual(lanelib.carried_pick({}, path), [])

    def test_no_transcript_carries_the_launch_flags(self):
        # A tab with no input yet: nothing to read, so what it launched with.
        for path in (None, "/nonexistent/x.jsonl"):
            with self.subTest(path=path):
                self.assertEqual(lanelib.carried_pick(self.LAUNCHED, path),
                                 ["--model", "sonnet", "--effort", "low"])
        self.assertEqual(lanelib.carried_pick({}, None), [])


class UnreadSessions(unittest.TestCase):
    """A session file that exists but doesn't read as a JSON object (junk, or nested past
    json's reach) may hide a live session: liveness turns unknown and the sessions above a
    command can't be told, unless its name rules it out."""

    def setUp(self):
        self.cfg = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.cfg)
        self.dir = os.path.join(self.cfg, "sessions")
        os.makedirs(self.dir)
        patch = mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=self.cfg, _LANE_TEST_SANDBOXED="0")
        patch.start()
        self.addCleanup(patch.stop)

    def child(self, done=False):
        p = subprocess.Popen(["true"] if done else ["sleep", "60"])
        self.addCleanup(lambda: p.poll() is None and (p.kill(), p.wait()))
        if done:
            p.wait()
        return p.pid

    def put(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, "w") as f:
            f.write(text)
        return path

    def test_liveness_is_unknown_beside_an_unread_file_of_a_present_pid(self):
        pid = self.child()
        self.put(f"{pid}.json", json.dumps({"pid": pid, "procStart": str(lanelib.proc_start(pid))}))
        self.assertEqual([s["pid"] for s in lanelib.live_sessions()], [pid])
        for why, junk in UNREAD.items():
            for name in (f"{self.child()}.json", "not-a-pid.json"):
                with self.subTest(why, name=name):
                    path = self.put(name, junk)
                    self.assertIsNone(lanelib.live_sessions())
                    os.unlink(path)
            with self.subTest(why, name="a dead pid's"):  # it can't hide a live session
                path = self.put(f"{self.child(done=True)}.json", junk)
                self.assertEqual([s["pid"] for s in lanelib.live_sessions()], [pid])
                os.unlink(path)

    def test_a_torn_file_is_read_again_once(self):
        pid = self.child()
        good = json.dumps({"pid": pid, "procStart": str(lanelib.proc_start(pid))})
        path = self.put(f"{pid}.json", "{")
        with mock.patch.object(lanelib.time, "sleep", lambda _: self.put(f"{pid}.json", good)):
            self.assertEqual([s["pid"] for s in lanelib.live_sessions()], [pid])
        self.assertEqual(lanelib.session_scan().unread, [])
        self.put(f"{pid}.json", "{")
        self.assertEqual(lanelib.session_scan().unread, [path])

    def test_a_dead_pids_file_is_ruled_out_without_a_second_read(self):
        # Its process is gone, so it hides no live session: no wait for a torn rewrite.
        # Sandboxed, every pid looks gone, so there it stays unread.
        for why, junk in UNREAD.items():
            with self.subTest(why):
                path = self.put(f"{self.child(done=True)}.json", junk)
                with mock.patch.object(lanelib.time, "sleep") as sleep:
                    self.assertEqual(lanelib.session_scan().unread, [])
                self.assertNotIn(mock.call(lanelib.REREAD_WAIT), sleep.call_args_list)
                with mock.patch.dict(os.environ, _LANE_TEST_SANDBOXED="1"):
                    self.assertEqual(lanelib.session_scan().unread, [path])
                os.unlink(path)

    def test_the_sessions_above_refuse_an_unread_ancestor_file(self):
        hook = self.child()  # this runner is its parent, so an ancestor
        self.assertEqual(lanelib.sessions_above(hook), [])
        for why, junk in UNREAD.items():
            for name in (f"{os.getpid()}.json", "not-a-pid.json"):
                with self.subTest(why, name=name):
                    path = self.put(name, junk)
                    with self.assertRaisesRegex(lanelib.Untrusted, "can't be read"):
                        lanelib.sessions_above(hook)
                    os.unlink(path)
            for done in (True, False):  # a pid outside the chain, dead or running: ruled out
                with self.subTest(why, name="no ancestor's", done=done):
                    path = self.put(f"{self.child(done)}.json", junk)
                    self.assertEqual(lanelib.sessions_above(hook), [])
                    os.unlink(path)

    def test_a_transcript_line_holding_cwd_that_wont_parse_ends_the_scan(self):
        # A skipped line never lets a later cwd prove where the session started.
        later = json.dumps({"type": "user", "cwd": "/later"}) + "\n"
        path = os.path.join(self.cfg, "t.jsonl")
        for why, line in {"junk": '{"cwd": "/first"', "deep": '{"cwd": ' + "[" * 100000}.items():
            with self.subTest(why):
                with open(path, "w") as f:
                    f.write(line + "\n" + later)
                self.assertIsNone(lanelib.transcript_cwd(path))
        with open(path, "w") as f:  # a junk line with no cwd in it can't hide one
            f.write('{"type": "summ\n' + later)
        self.assertEqual(lanelib.transcript_cwd(path), "/later")


class GitTamper(unittest.TestCase):
    """lanelib.git_tamper, the DA15/DA16 tripwire: each planted condition in a throwaway repo's
    common dir is a reason; a clean repo, and an empty or blank alternates file, give none.
    What can't be read counts as a finding, never as clean."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(self.unlock)
        self.env = {"HOME": self.tmp, "PATH": os.environ["PATH"], "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
        self.work = os.path.join(self.tmp, "repo")
        self.git("init", "-q", "-b", "main", self.work, cwd=self.tmp)
        self.common = os.path.join(self.work, ".git")
        self.write("a.txt", "a\n")
        self.write("b.txt", "b\n")
        self.git("add", "a.txt", "b.txt")
        self.git("commit", "-q", "-m", "two blobs")
        self.blob_a = self.git("rev-parse", "HEAD:a.txt").strip()
        self.blob_b = self.git("rev-parse", "HEAD:b.txt").strip()

    def unlock(self):
        for root, dirs, _ in os.walk(self.tmp):
            for d in dirs:
                with contextlib.suppress(OSError):
                    os.chmod(os.path.join(root, d), 0o755)

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.work, env=self.env, check=True,
                              capture_output=True, text=True).stdout

    def write(self, rel, text, root=None):
        path = os.path.join(root or self.work, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
        return path

    def found(self, *words):
        reasons = lanelib.git_tamper(self.common)
        self.assertTrue(reasons, "no finding")
        for w in words:
            self.assertTrue(any(w in r for r in reasons), (w, reasons))
        return reasons

    def test_a_clean_repo_has_no_finding(self):
        self.assertEqual(lanelib.git_tamper(self.common), [])

    def test_an_empty_or_blank_alternates_passes(self):
        for text in ("", "\n", "  \n\t\n"):
            with self.subTest(text=text):
                self.write(".git/objects/info/alternates", text)
                self.assertEqual(lanelib.git_tamper(self.common), [])

    def test_alternates_with_content_is_found(self):
        self.write(".git/objects/info/alternates", "/elsewhere/objects\n")
        self.found("objects/info/alternates")

    def test_info_attributes_with_content_is_found(self):
        # A checkout conversion (eol, working-tree-encoding) any lane can plant for every git
        # here; empty or blank passes, as for alternates.
        for text in ("", "\n", " \t\n"):
            with self.subTest(text=text):
                self.write(".git/info/attributes", text)
                self.assertEqual(lanelib.git_tamper(self.common), [])
        self.write(".git/info/attributes", "*.sh text eol=crlf\n")
        self.found("info/attributes")

    def test_a_loose_replace_ref_is_found(self):
        self.git("replace", self.blob_a, self.blob_b)
        self.found(f"refs/replace/{self.blob_a}")

    def test_a_packed_replace_ref_is_found(self):
        self.git("replace", self.blob_a, self.blob_b)
        self.git("pack-refs", "--all", "--prune")
        self.assertFalse(os.path.exists(os.path.join(self.common, "refs", "replace",
                                                     self.blob_a)))
        self.found("packed-refs")

    def test_an_empty_dir_under_replace_passes(self):
        os.makedirs(os.path.join(self.common, "refs", "replace", "sub"))
        self.assertEqual(lanelib.git_tamper(self.common), [])

    def test_grafts_and_shallow_are_found(self):
        for rel in ("info/grafts", "shallow"):
            with self.subTest(rel):
                path = self.write(f".git/{rel}", "")  # existing at all counts
                self.found(rel)
                os.unlink(path)
                self.assertEqual(lanelib.git_tamper(self.common), [])

    def test_symlinks_are_found_and_never_followed(self):
        outside = os.path.join(self.tmp, "outside")
        os.makedirs(outside)
        # A link is a finding in itself, whatever it points at: an empty dir, an empty or blank
        # file, or nothing.
        cases = {"refs/replace": outside, f"refs/replace/{self.blob_a}": "missing",
                 "packed-refs": self.write("empty", "", root=outside),
                 "objects/info/alternates": self.write("blank", "\n", root=outside),
                 "info/attributes": self.write("blank2", "\n", root=outside),
                 "info/grafts": "missing", "shallow": "missing"}
        for rel, target in cases.items():
            with self.subTest(rel):
                link = os.path.join(self.common, rel)
                os.makedirs(os.path.dirname(link), exist_ok=True)
                os.symlink(target, link)
                try:
                    self.found(rel)
                finally:
                    os.unlink(link)
                self.assertEqual(lanelib.git_tamper(self.common), [])

    def test_a_commondir_file_or_link_is_found(self):
        # A real common dir never holds one; planted in a main checkout's .git, it makes git name
        # another dir as the common dir, which every check would then read instead (DA15/DA16).
        clean = os.path.join(self.tmp, "clean.git")
        self.git("init", "-q", "--bare", clean, cwd=self.tmp)
        path = os.path.join(self.common, "commondir")
        for make in (lambda: self.write(".git/commondir", clean + "\n"),
                     lambda: self.write(".git/commondir", ""),
                     lambda: os.symlink(clean, path), lambda: os.symlink("missing", path),
                     lambda: os.mkdir(path)):
            with self.subTest(make=make):
                make()
                try:
                    self.found("commondir")
                finally:
                    if os.path.isdir(path) and not os.path.islink(path):
                        os.rmdir(path)
                    else:
                        os.unlink(path)
                self.assertEqual(lanelib.git_tamper(self.common), [])

    def test_a_symlink_under_worktrees_is_found(self):
        # LR3: an entry there is always a real dir; gc's `worktree prune` deletes through a link.
        outside = os.path.join(self.tmp, "outside")
        os.makedirs(outside)
        self.git("worktree", "add", "-q", "-b", "wt", os.path.join(self.tmp, "wt"))
        self.assertEqual(lanelib.git_tamper(self.common), [])
        link = os.path.join(self.common, "worktrees", "x")
        for target in (outside, "missing"):
            with self.subTest(target=target):
                os.symlink(target, link)
                try:
                    self.found("worktrees/x")
                finally:
                    os.unlink(link)
                self.assertEqual(lanelib.git_tamper(self.common), [])
        os.rename(os.path.join(self.common, "worktrees"), os.path.join(self.tmp, "wts"))
        os.symlink(os.path.join(self.tmp, "wts"), os.path.join(self.common, "worktrees"))
        self.found("worktrees")

    def test_a_symlink_anywhere_under_logs_is_found(self):
        # LR4: git appends a reflog line through a link planted at a reflog's path, sandbox-off.
        self.git("worktree", "add", "-q", "-b", "wt", os.path.join(self.tmp, "wt"))
        self.git("commit", "-q", "--allow-empty", "-m", "wt", cwd=os.path.join(self.tmp, "wt"))
        self.assertEqual(lanelib.git_tamper(self.common), [])
        victim = self.write("victim", "", root=self.tmp)
        for rel in ("logs/HEAD", "logs/refs/heads/main", "logs/refs/remotes/o/deep/x",
                    "logs/refs", "worktrees/wt/logs/HEAD", "worktrees/wt/logs"):
            with self.subTest(rel=rel):
                path = os.path.join(self.common, rel)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                moved = path + ".moved"
                if os.path.lexists(path):
                    os.rename(path, moved)
                os.symlink(victim, path)
                try:
                    self.found(rel)
                finally:
                    os.unlink(path)
                    if os.path.lexists(moved):
                        os.rename(moved, path)
                self.assertEqual(lanelib.git_tamper(self.common), [])

    def swap_in_link(self, rel, target):
        """A symlink to target at rel in the common dir, whatever was there moved aside;
        cleanup puts it back and checks the repo is clean again."""
        path = os.path.join(self.common, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        moved = path + ".moved"
        if os.path.lexists(path):
            os.rename(path, moved)
        os.symlink(target, path)
        try:
            self.found(rel)
        finally:
            os.unlink(path)
            if os.path.lexists(moved):
                os.rename(moved, path)
        self.assertEqual(lanelib.git_tamper(self.common), [])

    def test_a_link_at_the_top_is_found(self):
        # LR5: a fetch writes FETCH_HEAD sandbox-off, through a link planted there; a real
        # common dir holds no link at its top level.
        victim = self.write("victim", "mine\n", root=self.tmp)
        self.write(".git/FETCH_HEAD", "")
        self.write(".git/ORIG_HEAD", "")
        self.assertEqual(lanelib.git_tamper(self.common), [])
        for name in ("FETCH_HEAD", "ORIG_HEAD", "index", "HEAD", "description", "x"):
            with self.subTest(name=name):
                self.swap_in_link(name, victim)

    def test_lock_files_mounts_sockets_dirs_and_hook_links_pass(self):
        # On the host, config.lock, config.worktree and gc.log.lock sit there as empty files;
        # inside the sandbox, its /dev/null mounts over protected paths read as char devices
        # (test_a_char_device_passes). Neither is a finding, or every check would report
        # tampering forever. A socket (git's fsmonitor keeps one there on macOS) and a dir fail
        # an open at once; git only runs a hook, and the lane CLI's git none.
        for name in ("config.lock", "config.worktree", "gc.log.lock"):
            self.write(f".git/{name}", "")
        self.git("worktree", "add", "-q", "-b", "wt", os.path.join(self.tmp, "wt"))
        for rel in ("fsmonitor--daemon.ipc", "worktrees/wt/x.ipc", "info/x.ipc"):
            _fixture.make_socket(os.path.join(self.common, rel))
        os.mkdir(os.path.join(self.common, "a-dir"))
        os.symlink(os.path.join(self.tmp, "hook"), os.path.join(self.common, "hooks", "pre-push"))
        os.makedirs(os.path.join(self.common, "modules", "s", "hooks"))
        self.write(".git/modules/s/HEAD", "ref: refs/heads/main\n")
        os.symlink(os.path.join(self.tmp, "hook"),
                   os.path.join(self.common, "modules", "s", "hooks", "pre-push"))
        # An editor's lock link, which git never reads (emacs writes one beside a file it edits).
        os.symlink("user@host.1:1",
                   os.path.join(self.common, "worktrees", "wt", ".#COMMIT_EDITMSG"))
        self.assertEqual(lanelib.git_tamper(self.common), [])

    def swap_in(self, rel, make):
        """make(path) at rel in the common dir, whatever was there moved aside; cleanup puts it
        back and checks the repo is clean again."""
        path = os.path.join(self.common, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        moved = path + ".moved"
        if os.path.lexists(path):
            os.rename(path, moved)
        make(path)
        try:
            self.found(rel)
        finally:
            os.unlink(path)
            if os.path.lexists(moved):
                os.rename(moved, path)
        self.assertEqual(lanelib.git_tamper(self.common), [])

    def test_a_fifo_anywhere_but_objects_and_lanes_is_found(self):
        # LR8: git makes only regular files and dirs in its dir.
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("pack-refs", "--all")
        self.git("update-ref", "refs/heads/x", "HEAD")
        self.git("worktree", "add", "-q", "-b", "wt", os.path.join(self.tmp, "wt"))
        self.git("worktree", "lock", os.path.join(self.tmp, "wt"))
        self.assertEqual(lanelib.git_tamper(self.common), [])
        for rel in ("refs/heads/x", "refs/heads/new", "logs/refs/heads/main", "logs/HEAD",
                    "worktrees/wt/logs/HEAD", "worktrees/wt/HEAD", "worktrees/wt/gitdir",
                    "worktrees/wt/commondir", "worktrees/wt/locked", "worktrees/wt/index",
                    "HEAD", "config", "packed-refs", "index", "FETCH_HEAD", "info/exclude",
                    "hooks/pre-push", "a/b/c"):
            with self.subTest(rel=rel):
                self.swap_in(rel, os.mkfifo)

    def test_a_symlink_no_other_check_judges_is_found(self):
        # LR8: git, run sandbox-off, reads through it.
        self.git("worktree", "add", "-q", "-b", "wt", os.path.join(self.tmp, "wt"))
        outside = self.write("outside", "x\n", root=self.tmp)
        for rel in ("info/exclude", "worktrees/wt/HEAD", "worktrees/wt/gitdir",
                    "worktrees/wt/index", "a/b/c"):
            with self.subTest(rel=rel):
                self.swap_in(rel, lambda path: os.symlink(outside, path))

    def test_hooks_and_objects_pass_only_in_a_git_dir(self):
        # A dir named hooks or objects elsewhere is walked like any other.
        self.git("worktree", "add", "-q", "-b", "wt", os.path.join(self.tmp, "wt"))
        outside = self.write("outside", "x\n", root=self.tmp)
        os.makedirs(os.path.join(self.common, "modules", "s", "refs", "heads"))
        self.write(".git/modules/s/HEAD", "ref: refs/heads/main\n")
        for git_dir in ("refs/modules/x", "worktrees/wt/refs/bisect/modules/x",
                        "modules/s/refs/modules/x"):  # a HEAD planted where git keeps refs
            self.write(f".git/{git_dir}/HEAD", "x\n")
        for rel, make in (("worktrees/wt/refs/bisect/hooks/x", lambda p: os.symlink(outside, p)),
                          ("modules/s/refs/heads/objects", os.mkfifo),
                          ("modules/t/objects/x", os.mkfifo),  # t holds no HEAD
                          ("refs/modules/x/objects", os.mkfifo),
                          ("worktrees/wt/refs/bisect/modules/x/objects/a", os.mkfifo),
                          ("worktrees/wt/refs/bisect/modules/x/hooks/y",
                           lambda p: os.symlink(outside, p)),
                          ("modules/s/refs/modules/x/objects", os.mkfifo)):
            with self.subTest(rel=rel):
                self.swap_in(rel, make)

    def test_a_worktrees_submodule_git_dir_counts_as_one(self):
        # git keeps a linked worktree's submodule git dirs under worktrees/<id>/modules/.
        self.git("worktree", "add", "-q", "-b", "wt", os.path.join(self.tmp, "wt"))
        sub = os.path.join(self.common, "worktrees", "wt", "modules", "s")
        os.makedirs(os.path.join(sub, "hooks"))
        os.makedirs(os.path.join(sub, "objects", "ab"))
        self.write(os.path.join(sub, "HEAD"), "ref: refs/heads/main\n")
        os.symlink(os.path.join(self.tmp, "hook"), os.path.join(sub, "hooks", "pre-push"))
        self.write(os.path.join(sub, "objects", "ab", "cd"), "x\n")
        self.assertEqual(lanelib.git_tamper(self.common), [])

    def test_unresolved_reason_names_a_non_file_and_never_raises(self):
        self.git("worktree", "add", "-q", "-b", "wt", os.path.join(self.tmp, "wt"))
        wt = os.path.join(self.tmp, "wt")
        self.assertIsNone(lanelib.unresolved_reason(wt))
        admin = os.path.join(self.common, "worktrees", "wt")
        for name in ("commondir", "HEAD"):
            with self.subTest(name=name):
                path = os.path.join(admin, name)
                os.rename(path, path + ".moved")
                os.mkfifo(path)
                try:
                    self.assertEqual(lanelib.unresolved_reason(wt),
                                     f"{path} is not a regular file")
                finally:
                    os.unlink(path)
                    os.rename(path + ".moved", path)
        gitfile = os.path.join(wt, ".git")
        with open(gitfile, "rb") as f:
            keep = f.read()
        try:
            for text in (b"gitdir: /nowhere\0x\n", b"not a gitfile\n"):
                with self.subTest(text=text):
                    with open(gitfile, "wb") as f:
                        f.write(text)
                    self.assertIsNone(lanelib.unresolved_reason(wt))
        finally:
            with open(gitfile, "wb") as f:
                f.write(keep)

    def test_an_object_store_holds_only_files_and_dirs(self):
        # LR9: git, run sandbox-off, opens a loose object or a pack where a fetch or an
        # update-ref needs it; a fifo there stalls it, and a link reads it from elsewhere. The
        # common dir's objects/ and each submodule git dir's are walked; files and dirs pass.
        self.git("repack", "-q", "-d")
        self.write("c.txt", "c\n")
        self.git("add", "c.txt")
        self.git("commit", "-q", "-m", "loose again, beside the pack")
        self.git("worktree", "add", "-q", "-b", "wt", os.path.join(self.tmp, "wt"))
        for git_dir in ("modules/s", "modules/s/modules/t", "worktrees/wt/modules/s"):
            self.write(f".git/{git_dir}/HEAD", "ref: refs/heads/main\n")
            os.makedirs(os.path.join(self.common, git_dir, "objects", "ab"))
            self.write(f".git/{git_dir}/objects/ab/cdef", "x\n")
        self.assertEqual(lanelib.git_tamper(self.common), [])
        outside = self.write("outside", "x\n", root=self.tmp)
        makes = {"fifo": os.mkfifo, "symlink": lambda p: os.symlink(outside, p),
                 "socket": _fixture.make_socket}
        for rel in ("objects/ab/cdef", "objects/pack/pack-x.pack", "objects/info/packs",
                    "objects/x", "modules/s/objects/ab/cdef", "modules/s/modules/t/objects/ab/cd",
                    "worktrees/wt/modules/s/objects/ab/cd"):
            for kind, make in makes.items():
                with self.subTest(rel=rel, kind=kind):
                    self.swap_in(rel, make)

    def test_a_submodule_stores_alternates_must_be_blank(self):
        # A submodule git dir's objects/info/alternates sends git to another store, unwalked,
        # as the common dir's does (checked once, by _nonblank).
        self.git("worktree", "add", "-q", "-b", "wt", os.path.join(self.tmp, "wt"))
        for git_dir in ("modules/s", "worktrees/wt/modules/s"):
            self.write(f".git/{git_dir}/HEAD", "ref: refs/heads/main\n")
            self.write(f".git/{git_dir}/objects/info/alternates", "\n")
        self.write(".git/objects/info/alternates", "")
        self.assertEqual(lanelib.git_tamper(self.common), [])
        for git_dir in ("modules/s", "worktrees/wt/modules/s"):
            with self.subTest(git_dir=git_dir):
                rel = f"{git_dir}/objects/info/alternates"
                self.write(f".git/{rel}", "/elsewhere/objects\n")
                try:
                    self.found(f"{rel} is not empty")
                finally:
                    self.write(f".git/{rel}", "")
        self.write(".git/objects/info/alternates", "/elsewhere/objects\n")
        reasons = lanelib.git_tamper(self.common)
        self.assertEqual([r for r in reasons if "alternates" in r],
                         ["objects/info/alternates is not empty: git also reads objects from "
                          "the stores it names"])
        # A fifo there is one reason too, _nonblank's, never a second from the store's walk.
        os.unlink(os.path.join(self.common, "objects", "info", "alternates"))
        os.mkfifo(os.path.join(self.common, "objects", "info", "alternates"))
        reasons = lanelib.git_tamper(self.common)
        self.assertEqual(len([r for r in reasons if "alternates" in r]), 1, reasons)
        # A submodule store's fifo alternates is the store walk's fifo finding.
        os.unlink(os.path.join(self.common, "modules", "s", "objects", "info", "alternates"))
        os.mkfifo(os.path.join(self.common, "modules", "s", "objects", "info", "alternates"))
        self.found("modules/s/objects/info/alternates is a fifo")

    def test_an_object_store_finding_names_what_it_is(self):
        os.makedirs(os.path.join(self.common, "objects", "ab"), exist_ok=True)
        os.mkfifo(os.path.join(self.common, "objects", "ab", "cdef"))
        self.found("objects/ab/cdef is a fifo")

    def test_lfs_and_lanes_are_not_walked(self):
        # lfs/ is git-lfs's store (not probed: no git-lfs on the PC); lanes/ is the lane CLI's
        # own store, which git never reads.
        for rel in ("lfs/objects/ab/cd/ef", "lanes/x/y"):
            path = os.path.join(self.common, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            os.mkfifo(path)
        self.assertEqual(lanelib.git_tamper(self.common), [])

    def test_a_char_device_passes(self):
        # A sandbox mount over a missing protected path (mknod needs root: its stat is faked).
        self.git("worktree", "add", "-q", "-b", "wt", os.path.join(self.tmp, "wt"))
        real = lanelib._lstat
        dirs = {os.stat(os.path.join(self.common, d)).st_ino
                for d in ("", "info", "worktrees/wt")}

        def lstat(dir_fd, name):
            st = real(dir_fd, name)
            if st is not None and os.fstat(dir_fd).st_ino in dirs and name in (
                    "HEAD", "config", "exclude", "gitdir", "commondir"):
                return os.stat_result((stat.S_IFCHR | 0o666, *tuple(st)[1:]))
            return st
        with mock.patch.object(lanelib, "_lstat", lstat):
            self.assertEqual(lanelib.git_tamper(self.common), [])

    def test_a_path_another_check_reads_gives_one_reason(self):
        for rel in ("packed-refs", "info/attributes", "info/grafts", "shallow"):
            with self.subTest(rel=rel):
                path = os.path.join(self.common, rel)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(path)
                os.mkfifo(path)
                try:
                    reasons = lanelib.git_tamper(self.common)
                    self.assertEqual(len([r for r in reasons if r.startswith(rel)]), 1, reasons)
                finally:
                    os.unlink(path)

    def test_a_dir_removed_mid_walk_is_no_finding(self):
        os.makedirs(os.path.join(self.common, "info", "sub"))
        sub = os.path.join(self.common, "info", "sub")
        real = os.open

        def racing(name, flags, *a, dir_fd=None, **k):
            if name == "sub" and dir_fd is not None and os.path.isdir(sub):
                os.rmdir(sub)
            return real(name, flags, *a, dir_fd=dir_fd, **k)
        with mock.patch.object(lanelib.os, "open", racing):
            self.assertEqual(lanelib.git_tamper(self.common), [])

    def test_a_worktree_entry_removed_mid_check_is_no_finding(self):
        # `lane done` or a prune may remove an entry between the listing and its open.
        self.git("worktree", "add", "-q", "-b", "wt", os.path.join(self.tmp, "wt"))
        entry = os.path.join(self.common, "worktrees", "wt")
        real = os.open

        def racing(name, flags, *a, dir_fd=None, **k):
            if name == "wt" and dir_fd is not None and os.path.isdir(entry):
                shutil.rmtree(entry)
            return real(name, flags, *a, dir_fd=dir_fd, **k)
        with mock.patch.object(lanelib.os, "open", racing):
            self.assertEqual(lanelib.git_tamper(self.common), [])

    def test_a_symlink_anywhere_under_refs_is_found(self):
        # LR6: update-ref, sandbox-off, creates a ref file through a linked dir under refs/.
        outside = os.path.join(self.tmp, "outside")
        os.makedirs(outside)
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.assertEqual(lanelib.git_tamper(self.common), [])
        for rel in ("refs/remotes/origin", "refs/remotes/origin/main", "refs/heads/deep/x",
                    "refs/tags", "refs/remotes"):
            with self.subTest(rel=rel):
                self.swap_in_link(rel, outside)
        os.rename(os.path.join(self.common, "refs"), os.path.join(self.tmp, "refs"))
        os.symlink(os.path.join(self.tmp, "refs"), os.path.join(self.common, "refs"))
        self.found("refs")

    @unittest.skipIf(os.geteuid() == 0, "root reads a mode-000 dir")
    def test_an_unreadable_refs_subdir_fails_closed(self):
        path = os.path.join(self.common, "refs", "heads")
        os.chmod(path, 0)
        try:
            self.found("refs/heads")
        finally:
            os.chmod(path, 0o755)

    @unittest.skipIf(os.geteuid() == 0, "root reads a mode-000 dir")
    def test_an_unreadable_logs_dir_fails_closed(self):
        path = os.path.join(self.common, "logs", "refs")
        os.chmod(path, 0)
        try:
            self.found("logs/refs")
        finally:
            os.chmod(path, 0o755)

    def test_a_fifo_alternates_is_found_without_blocking(self):
        os.mkfifo(os.path.join(self.common, "objects", "info", "alternates"))
        self.found("objects/info/alternates")

    @unittest.skipIf(os.geteuid() == 0, "root reads a mode-000 dir")
    def test_an_unreadable_path_fails_closed(self):
        for rel in ("refs/replace", "refs", "objects/info", "info"):
            with self.subTest(rel):
                path = os.path.join(self.common, rel)
                os.makedirs(path, exist_ok=True)
                os.chmod(path, 0)
                try:
                    self.found(rel)
                finally:
                    os.chmod(path, 0o755)

    def test_a_missing_common_dir_fails_closed(self):
        self.assertEqual(len(lanelib.git_tamper(os.path.join(self.tmp, "nope"))), 1)

    def cli(self, *args):
        return subprocess.run([sys.executable, "-I", lanelib.__file__, *args], env=self.env,
                              capture_output=True, text=True, timeout=60)

    def test_the_cli_exits_by_finding(self):
        p = self.cli("git-tamper", self.common)
        self.assertEqual((p.returncode, p.stdout), (0, ""), p.stderr)
        self.write(".git/shallow", "")
        self.git("replace", self.blob_a, self.blob_b)
        p = self.cli("git-tamper", self.common)
        self.assertEqual(p.returncode, 1, p.stderr)
        lines = p.stdout.splitlines()
        self.assertEqual(len(lines), 2, lines)
        self.assertTrue(any("shallow" in x for x in lines), lines)
        self.assertTrue(any("refs/replace/" in x for x in lines), lines)

    def test_control_bytes_in_a_reason_come_out_masked(self):
        # A refs/replace name and a packed-refs line are the lane's to choose: a terminal
        # escape in either must not reach `lane ls`, handoff-check or setup.sh as one.
        evil = "\x1b]0;x\x07\x9b2J"
        self.write(f".git/refs/replace/{evil}", "")
        self.write(".git/packed-refs", f"{self.blob_a} refs/replace/{evil}\n")
        reasons = self.found("refs/replace/", "packed-refs")
        self.assertEqual(len(reasons), 2, reasons)
        p = self.cli("git-tamper", self.common)
        self.assertEqual(p.returncode, 1, p.stderr)
        for text in (*reasons, p.stdout.replace("\n", "")):
            with self.subTest(text=text):
                self.assertNotRegex(text, r"[\x00-\x1f\x7f-\x9f]")
                self.assertIn("?]0;x??2J", text)

    def test_the_cli_refuses_bad_usage(self):
        for args in ((), ("git-tamper",), ("git-tamper", self.common, "x"),
                     ("other", self.common)):
            with self.subTest(args=args):
                p = self.cli(*args)
                self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
                self.assertIn("usage", p.stderr)


class MainFirst(_fixture.LanesRepo):
    """LR1: the main checkout is "main" whatever a lane record names, and a record naming the
    main checkout, a dir holding it, or a dir inside it is left out: no lane lives there
    (worktree_problem refuses one), and sandboxed Bash can write any lane.json."""

    def setUp(self):
        super().setUp()
        self.lane("new", "chart-fix")
        self.repo = lanelib.Repo(self.main, self.common)

    def forged(self, path, lane_id="forged"):
        """chart-fix's record, renamed lane_id, naming path, as sandboxed Bash could write it."""
        rec = dict(self.lane_json("chart-fix"), id=lane_id, path=path)
        self.write(os.path.join(self.common, "lanes", lane_id, "lane.json"), json.dumps(rec))
        return rec

    def test_identity_says_main_before_matching_any_record(self):
        rec = self.forged(self.main)
        # Handed the record directly, past record_problem: the order alone must say main.
        self.assertEqual(self.repo.identity([rec]), ("main", None))
        self.assertEqual(self.repo.identity(), ("main", None))

    def test_a_record_naming_main_or_a_dir_holding_or_inside_it_is_left_out(self):
        link = os.path.join(self.tmp, "main-link")
        os.symlink(self.main, link)
        agent = os.path.join(self.main, ".claude", "worktrees", "agent-a1")
        for path in (self.main, os.path.dirname(self.main), "/", link, agent):
            with self.subTest(path=path):
                rec = self.forged(path)
                ids = [lane["id"] for lane in self.repo.lanes()]
                self.assertEqual(ids, ["chart-fix"])
                self.assertIn("forged", [i for i, _ in self.repo.rejected])
                self.assertEqual(self.repo.identity(), ("main", None))
                self.assertIsNotNone(lanelib.record_problem(rec, "forged", self.repo.main))

    def test_a_lane_beside_main_sharing_its_name_s_prefix_is_kept(self):
        # The lanes root is <tmp>/proj-lanes, beside <tmp>/proj: no prefix match may reject it.
        rec = self.lane_json("chart-fix")
        self.assertTrue(rec["path"].startswith(self.main))
        self.assertIsNone(lanelib.record_problem(rec, "chart-fix", self.repo.main))
        self.assertEqual([lane["id"] for lane in self.repo.lanes()], ["chart-fix"])
        self.assertEqual(self.repo.rejected, [])

    def test_a_nul_in_a_record_s_path_is_left_out_not_raised(self):
        rec = self.forged(self.lane_path("chart-fix") + "\0x")
        self.assertEqual([lane["id"] for lane in self.repo.lanes()], ["chart-fix"])
        self.assertIsNotNone(lanelib.record_problem(rec, "forged", self.repo.main))


if __name__ == "__main__":
    unittest.main()
