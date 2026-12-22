"""`lane sync-main <PR>`, the verified post-merge merge (DA15/DA16).

From the main checkout only, it merges the commit gh names as PR n's merge into the lead's
branch. The merge is built in a fresh store under the state dir and the checkout is written
only from it, so the bytes come from git's hash checks, never from what
the shared common dir (which any lane's sandboxed Bash can write) says.

Each attack test first runs the plain chain this replaces (`git fetch origin main:main`, then
`git merge --no-ff main`) in a throwaway copy of the main checkout, as a control showing the
planted content lands there.
"""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unittest
import zlib
from unittest import mock

from _fixture import LANE, LanesRepo, fifo_readers
from _http_remote import Remote, helper_script, without_system_helpers
from test_cli import load_lane_script

REAL = "#!/bin/sh\necho real\n"
EVIL = "#!/bin/sh\necho planted\n"
RULES = {"permissions": {"deny": ["Edit(~/.local/state/dotclaude/verified/**)"]},
         "sandbox": {"filesystem": {"denyWrite": ["~/.local/state/dotclaude/verified"]}}}


class SyncMain(LanesRepo):
    """The main checkout sits on the lead's branch `lead`, whose own commit adds STATUS.md."""

    state_in_home = True

    def setUp(self):
        super().setUp()
        self.settings(RULES)
        self.git("checkout", "-q", "-b", "lead")
        self.commit("STATUS.md", "# Status\n- lead line\n")
        self.gh_clone = os.path.join(self.tmp, "gh")
        self.git("clone", "-q", self.origin, self.gh_clone, cwd=self.tmp)
        self.verified = os.path.join(self.home, ".local", "state", "dotclaude", "verified")

    # --- helpers ---------------------------------------------------------------------------

    def settings(self, data):
        self.write(os.path.join(self.home, ".claude", "settings.json"), json.dumps(data))

    def gh_says(self, data):
        self.env["FAKE_GH_OUT"] = data if isinstance(data, str) else json.dumps(data)

    def merged(self, sha, base="main"):
        self.gh_says({"state": "MERGED", "mergeCommit": {"oid": sha}, "baseRefName": base})

    def land(self, files, n=7, remove=()):
        """PR n: a commit with files made in the shared repo (a worktree on branch pr<n>, as a
        lane's commits are), merged --no-ff on origin's main, after `git rm -r` of each path of
        remove. gh names its merge commit."""
        self.git("fetch", "-q", "origin")
        wt = os.path.join(self.tmp, f"wt{n}")
        self.git("worktree", "add", "-q", "-b", f"pr{n}", wt, "origin/main")
        for rel in remove:
            self.git("rm", "-q", "-r", rel, cwd=wt)
        for name, text in files.items():
            os.makedirs(os.path.dirname(os.path.join(wt, name)), exist_ok=True)
            self.write(os.path.join(wt, name), text)
            self.git("add", name, cwd=wt)
        self.git("commit", "-q", "-m", f"pr {n}", cwd=wt)
        self.git("push", "-q", "origin", f"pr{n}", cwd=wt)
        self.git("fetch", "-q", "origin", cwd=self.gh_clone)
        self.git("reset", "-q", "--hard", "origin/main", cwd=self.gh_clone)
        self.git("merge", "-q", "--no-ff", "-m", f"Merge pull request #{n}", f"origin/pr{n}",
                 cwd=self.gh_clone)
        self.git("push", "-q", "origin", "main", cwd=self.gh_clone)
        sha = self.git("rev-parse", "HEAD", cwd=self.gh_clone).strip()
        self.merged(sha)
        return sha

    def blob(self, ref, path):
        """path's blob in ref, a branch of the shared repo (a PR's, as a lane made it)."""
        return self.git("rev-parse", f"{ref}:{path}").strip()

    def sync(self, *args, cwd=None, env=None):
        e = dict(self.env, **(env or {}))
        return subprocess.run([sys.executable, LANE, "sync-main", *args], cwd=cwd or self.main,
                              env=e, capture_output=True, text=True, timeout=120)

    def sync_in(self, *args, cwd=None, patches=lambda mod: []):
        """sync-main in this process, so a test can patch the loaded CLI. (rc, out, err)."""
        mod = load_lane_script()
        out, err = io.StringIO(), io.StringIO()
        here = os.getcwd()
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.dict(os.environ, self.env, clear=True))
            for p in patches(mod):
                stack.enter_context(p)
            stack.enter_context(contextlib.redirect_stdout(out))
            stack.enter_context(contextlib.redirect_stderr(err))
            os.chdir(cwd or self.main)
            try:
                rc = mod.main(["sync-main", *args])
            finally:
                os.chdir(here)
        return rc, out.getvalue(), err.getvalue()

    def state(self, cwd=None):
        """Every ref and the checkout's files: what a refusal must leave as it was."""
        cwd = cwd or self.main
        refs = self.git("for-each-ref", "--format=%(refname) %(objectname)", cwd=cwd)
        head = self.git("symbolic-ref", "HEAD", cwd=cwd)
        files = {}
        for d, dirs, names in os.walk(cwd):
            dirs[:] = [x for x in dirs if x not in (".git", ".lane")]
            for name in names:
                p = os.path.join(d, name)
                if name != ".git":
                    with open(p, "rb") as f:
                        files[os.path.relpath(p, cwd)] = f.read()
        return refs, head, files

    def control(self, path="hooks/x.sh"):
        """The plain chain in a throwaway copy of the main checkout: what lands at path."""
        copy = os.path.join(self.tmp, "control")
        shutil.copytree(self.main, copy, symlinks=True)
        subprocess.run(["git", "fetch", "-q", "origin", "main:main"], cwd=copy, env=self.env,
                       capture_output=True)
        subprocess.run(["git", "merge", "-q", "--no-ff", "-m", "chain", "main"], cwd=copy,
                       env=self.env, capture_output=True)
        return self.read(os.path.join(copy, path))

    def evil_blob(self):
        p = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=self.main, env=self.env,
                           input=EVIL, capture_output=True, text=True, check=True)
        return p.stdout.strip()

    def parents(self, ref="HEAD", cwd=None):
        return self.git("rev-list", "--parents", "-n1", ref, cwd=cwd).split()[1:]

    def test_merges_the_proven_commit(self):
        proven = self.land({"hooks/x.sh": REAL, "STATUS.md": "# Status\n- main carry line\n"})
        pinned = self.git("rev-parse", "HEAD").strip()
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.parents(), [pinned, proven])
        self.assertEqual(self.read(os.path.join(self.main, "hooks", "x.sh")), REAL)
        # STATUS.md is the lead's whole file; main's side is printed for a hand merge.
        self.assertEqual(self.read(os.path.join(self.main, "STATUS.md")),
                         "# Status\n- lead line\n")
        self.assertEqual(self.git("show", "HEAD:STATUS.md"), "# Status\n- lead line\n")
        self.assertIn("+- main carry line", p.stdout)
        self.assertIn("follow-up commit", p.stdout)
        self.assertIn(proven[:12], p.stdout)
        self.assertEqual(self.git("status", "--porcelain", "-uno"), "")
        self.assertEqual(self.git("rev-parse", "refs/heads/main").strip(), proven)
        self.assertEqual(self.git("rev-parse", "refs/remotes/origin/main").strip(), proven)
        self.assertTrue(os.path.isdir(os.path.join(self.verified, "main.git")))
        self.assertNotIn("lane:", p.stderr)

    def release(self, local=True):
        """A commit pushed on origin's main past the last merge (a release), fetched into the
        shared repo: refs/remotes/origin/main points at it, and refs/heads/main when local."""
        self.git("fetch", "-q", "origin", cwd=self.gh_clone)
        self.git("reset", "-q", "--hard", "origin/main", cwd=self.gh_clone)
        self.write(os.path.join(self.gh_clone, "VERSION"), "1.0\n")
        self.git("add", "VERSION", cwd=self.gh_clone)
        self.git("commit", "-q", "-m", "release", cwd=self.gh_clone)
        self.git("push", "-q", "origin", "main", cwd=self.gh_clone)
        self.git("fetch", "-q", "origin")
        sha = self.git("rev-parse", "refs/remotes/origin/main").strip()
        if local:
            self.git("update-ref", "refs/heads/main", sha)
        return sha

    def test_a_base_ref_already_past_the_merge_stays(self):
        # A release commit fetched before sync-main runs: the refs never go back to the merge.
        proven = self.land({"hooks/x.sh": REAL})
        released = self.release()
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.parents()[1], proven)
        self.assertEqual(self.git("rev-parse", "refs/remotes/origin/main").strip(), released)
        self.assertEqual(self.git("rev-parse", "refs/heads/main").strip(), released)
        self.assertIn(f"already at {released[:12]}", p.stdout)
        self.assertNotIn("lane:", p.stderr)

    def test_on_the_base_itself_the_remote_ref_stays_past_the_merge(self):
        # The lead's branch is main: only refs/remotes/origin/main is published, and kept.
        self.git("checkout", "-q", "main")
        pinned = self.git("rev-parse", "HEAD").strip()
        proven = self.land({"hooks/x.sh": REAL})
        released = self.release(local=False)
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.git("rev-parse", "refs/remotes/origin/main").strip(), released)
        self.assertEqual(self.parents("main"), [pinned, proven])

    def test_a_planted_commit_past_the_merge_is_reset(self):
        # A lane commits on top of the merge in the shared repo and points both refs there: it
        # is not on the base as the remote serves it, so sync-main puts them back at the merge.
        proven = self.land({"hooks/x.sh": REAL})
        self.git("fetch", "-q", "origin")
        planted = self.git("commit-tree", "-m", "planted", f"{proven}^{{tree}}", "-p",
                           proven).strip()
        self.git("update-ref", "refs/remotes/origin/main", planted)
        self.git("update-ref", "refs/heads/main", planted)
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.git("rev-parse", "refs/remotes/origin/main").strip(), proven)
        self.assertEqual(self.git("rev-parse", "refs/heads/main").strip(), proven)
        self.assertIn(planted[:12], p.stderr)

    def test_a_base_ref_moved_during_the_publish_is_left_with_a_warning(self):
        proven = self.land({"hooks/x.sh": REAL})
        self.git("fetch", "-q", "origin")
        other = self.git("commit-tree", "-m", "other", f"{proven}^{{tree}}").strip()
        self.git("update-ref", "refs/remotes/origin/main", f"{proven}^1")  # behind: it moves

        def patches(mod):
            real = mod.tamper_gate

            def racing(repo, then):
                out = real(repo, then)
                if "was not moved and the checkout" in then:  # publish's gate, after its reads
                    subprocess.run(["git", "update-ref", "refs/remotes/origin/main", other],
                                   cwd=self.main, env=self.env, check=True)
                return out
            return [mock.patch.object(mod, "tamper_gate", racing)]
        rc, out, err = self.sync_in("7", patches=patches)
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(self.git("rev-parse", "refs/remotes/origin/main").strip(), other)
        self.assertEqual(self.git("rev-parse", "refs/heads/main").strip(), proven)
        self.assertIn("refs/remotes/origin/main was left where it is", err)

    def test_a_commit_past_the_merge_but_not_on_the_base_is_reset(self):
        # The merge commit sync-main makes descends from the PR's merge and sits in the store,
        # but the remote never served it: on the base, not just past proven, keeps a ref.
        proven = self.land({"hooks/x.sh": REAL})
        seen = {}

        def patches(mod):
            real = mod.forward_from

            def planting(repo, store, ref, proven_):
                if ref == "refs/remotes/origin/main":
                    seen["merge"] = self.git("--git-dir", store, "rev-parse",
                                             "refs/heads/merged").strip()
                    self.git("update-ref", ref, seen["merge"])
                return real(repo, store, ref, proven_)
            return [mock.patch.object(mod, "forward_from", planting)]
        rc, out, err = self.sync_in("7", patches=patches)
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(self.parents(seen["merge"])[1], proven)
        self.assertEqual(self.git("rev-parse", "refs/remotes/origin/main").strip(), proven)
        self.assertIn(seen["merge"][:12], err)

    def test_a_symbolic_ref_swapped_in_after_the_read_is_never_followed(self):
        proven = self.land({"hooks/x.sh": REAL})
        pinned = self.git("rev-parse", "HEAD").strip()
        self.git("fetch", "-q", "origin")
        # At the lead's own commit: through a symbolic ref to lead, the compare-and-swap's old
        # value would match, and the write would move lead.
        self.git("update-ref", "refs/heads/main", pinned)
        path = os.path.join(self.main, ".git", "refs", "heads", "main")
        swapped = []

        def patches(mod):
            real = mod.tamper_gate

            def swapping(repo, then):
                out = real(repo, then)
                if "was not moved and the checkout" in then and not swapped:
                    swapped.append(1)  # at publish's first gate, after its reads
                    self.git("update-ref", "-d", "refs/heads/main")
                    self.write(path, "ref: refs/heads/lead\n")
                return out
            return [mock.patch.object(mod, "tamper_gate", swapping)]
        rc, out, err = self.sync_in("7", patches=patches)
        # Followed, the write would have moved lead to proven and the branch move refused.
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(self.parents(), [pinned, proven])

    def test_a_base_ref_git_never_answers_for_only_warns(self):
        proven = self.land({"hooks/x.sh": REAL})
        self.git("fetch", "-q", "origin")
        behind = self.git("rev-parse", f"{proven}^1").strip()
        self.git("update-ref", "refs/remotes/origin/main", behind)

        def patches(mod):
            real = mod.sgit

            def hanging(args, *a, **k):
                if args[:2] == ["update-ref", "--no-deref"]:
                    raise mod.LaneError("pointing it: git update-ref gave no answer within 1 s")
                return real(args, *a, **k)
            return [mock.patch.object(mod, "sgit", hanging)]
        rc, out, err = self.sync_in("7", patches=patches)
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(self.parents()[1], proven)
        self.assertEqual(self.git("rev-parse", "refs/remotes/origin/main").strip(), behind)
        self.assertIn("gave no answer", err)

    def test_a_base_ref_read_git_never_answers_for_only_warns(self):
        proven = self.land({"hooks/x.sh": REAL})
        self.git("fetch", "-q", "origin")
        behind = self.git("rev-parse", f"{proven}^1").strip()
        self.git("update-ref", "refs/remotes/origin/main", behind)

        def patches(mod):
            real = mod.sgit

            def hanging(args, *a, **k):
                if args[:1] == ["for-each-ref"] and args[-1] == "refs/remotes/origin/main":
                    raise mod.LaneError("reading it: git for-each-ref gave no answer within 1 s")
                return real(args, *a, **k)
            return [mock.patch.object(mod, "sgit", hanging)]
        rc, out, err = self.sync_in("7", patches=patches)
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(self.parents()[1], proven)
        self.assertEqual(self.git("rev-parse", "refs/remotes/origin/main").strip(), behind)
        self.assertIn("refs/remotes/origin/main was left where it is", err)

    def test_a_reflog_link_planted_while_a_write_waits_refuses_the_next(self):
        # LR4: a lane holds the first ref's lock until git gives up, and links the second
        # ref's reflog meanwhile: the tripwire runs again before the second write.
        proven = self.land({"hooks/x.sh": REAL})
        pinned = self.git("rev-parse", "HEAD").strip()
        self.git("fetch", "-q", "origin")
        self.git("update-ref", "refs/remotes/origin/main", f"{proven}^1")
        self.git("update-ref", "refs/heads/main", f"{proven}^1")
        victims = []

        def patches(mod):
            real = mod.sgit

            def waiting(args, *a, **k):
                if args[:2] == ["update-ref", "--no-deref"] and not victims:
                    victims.append(self.link_reflog("refs/heads/main"))
                    raise mod.LaneError("pointing it: git update-ref gave no answer within 1 s")
                return real(args, *a, **k)
            return [mock.patch.object(mod, "sgit", waiting)]
        rc, out, err = self.sync_in("7", patches=patches)
        self.assertNotEqual(rc, 0, out)
        self.assertIn("logs/refs/heads/main", err)
        self.assertEqual(self.read(victims[0]), "mine\n")
        self.assertEqual(self.git("rev-parse", "refs/heads/lead").strip(), pinned)
        os.unlink(os.path.join(self.common, "logs", "refs", "heads", "main"))

    def test_a_ref_lock_a_lane_holds_is_never_waited_for(self):
        # LR4: a lane makes git wait on a ref lock it holds (core.filesRefLockTimeout in the
        # shared repo's config), links that ref's reflog once the tripwire has passed, then lets
        # go: git's wait would end in a write through the link. sync-main never waits.
        proven = self.land({"hooks/x.sh": REAL})
        self.git("fetch", "-q", "origin")
        self.git("update-ref", "refs/remotes/origin/main", f"{proven}^1")
        self.git("config", "core.filesRefLockTimeout", "60000")
        lock = os.path.join(self.common, "refs", "remotes", "origin", "main.lock")
        self.write(lock, "")
        victims, threads = [], []

        def lane():
            # Long enough that git has tried the lock on a loaded machine; without the pin it
            # would wait out its 60 s.
            time.sleep(3)
            victims.append(self.link_reflog("refs/remotes/origin/main"))
            os.unlink(lock)

        def patches(mod):
            real = mod.tamper_gate

            def gate(repo, then):
                out = real(repo, then)
                if then.startswith("refs/remotes/origin/main was not moved") and not threads:
                    threads.append(threading.Thread(target=lane))
                    threads[0].start()
                return out
            return [mock.patch.object(mod, "tamper_gate", gate)]
        try:
            rc, out, err = self.sync_in("7", patches=patches)
        finally:
            for t in threads:
                t.join()
        self.assertEqual(self.read(victims[0]), "mine\n")
        self.assertIn("refs/remotes/origin/main was left where it is", err)
        os.unlink(os.path.join(self.common, "logs", "refs", "remotes", "origin", "main"))

    def serve_fifo(self, path, content, armed, then):
        """A writer feeding each reader of the fifo at path; then() once armed. Returns (stop,
        thread, fired, errors); the writer gives up 60 s in, so a test never hangs on it."""
        stop, fired, errors = threading.Event(), [], []

        def writer():
            deadline = time.monotonic() + 60
            while not stop.is_set() and time.monotonic() < deadline:
                try:
                    fd = os.open(path, os.O_WRONLY | os.O_NONBLOCK)
                except OSError:  # ENXIO: no reader yet; ENOENT: replaced by git's rename
                    time.sleep(0.005)
                    continue
                try:
                    if not fired and armed():
                        fired.append(then())
                    os.write(fd, content)
                except OSError as e:  # a reader gone before the write: say so, keep serving
                    errors.append(e)
                finally:
                    os.close(fd)
                time.sleep(0.05)  # let that reader see EOF and close before the next open
        t = threading.Thread(target=writer)
        t.start()
        return stop, t, fired, errors

    def test_a_fifo_at_the_ref_it_moves_refuses(self):
        # LR8: a fifo at the loose ref sync-main moves is a tripwire finding.
        proven = self.land({"hooks/x.sh": REAL})
        self.git("fetch", "-q", "origin")
        old = self.git("rev-parse", f"{proven}^1").strip()
        self.git("update-ref", "refs/remotes/origin/main", old)
        ref = os.path.join(self.common, "refs", "remotes", "origin", "main")
        os.unlink(ref)
        os.mkfifo(ref)
        stop, t, fired, errors = self.serve_fifo(
            ref, f"{old}\n".encode(), lambda: os.path.exists(ref + ".lock"),
            lambda: self.link_reflog("refs/remotes/origin/main"))
        try:
            rc, out, err = self.sync_in("7")
        finally:
            stop.set()
            t.join()
            with contextlib.suppress(FileNotFoundError):
                os.unlink(ref)
            with contextlib.suppress(FileNotFoundError):
                os.unlink(os.path.join(self.common, "logs", "refs", "remotes", "origin", "main"))
        self.assertEqual([self.read(v) for v in fired], [], err)
        self.assertEqual(errors, [])
        self.assertNotEqual(rc, 0, out)
        self.assertIn("refs/remotes/origin/main is a fifo", err)

    def test_a_fifo_where_the_merge_lands_refuses_before_any_git_opens_it(self):
        # LR9: a fifo at the loose path of the proven merge, which the shared repo doesn't hold
        # yet, would stall publish()'s fetch of it (and the update-refs to it) sandbox-off.
        proven = self.land({"hooks/x.sh": REAL})
        before = self.state()
        opened = fifo_readers(self, os.path.join(self.common, "objects", proven[:2],
                                                 proven[2:]))
        p = self.sync("7")
        self.assertNotEqual(p.returncode, 0, p.stdout)
        self.assertIn(f"objects/{proven[:2]}/{proven[2:]} is a fifo", p.stderr)
        self.assertEqual(opened, [])
        self.assertEqual(self.state(), before)

    def test_a_fifo_at_config_refuses(self):
        # LR8: a fifo at the shared config is a tripwire finding.
        proven = self.land({"hooks/x.sh": REAL})
        self.git("fetch", "-q", "origin")
        self.git("update-ref", "refs/remotes/origin/main", f"{proven}^1")
        config = os.path.join(self.common, "config")
        with open(config, "rb") as f:
            text = f.read()
        os.rename(config, config + ".real")
        os.mkfifo(config)
        passed = threading.Event()
        stop, t, fired, errors = self.serve_fifo(
            config, text, passed.is_set, lambda: self.link_reflog("refs/remotes/origin/main"))

        def patches(mod):
            real = mod.tamper_gate

            def gate(repo, then):
                out = real(repo, then)
                if then.startswith("refs/remotes/origin/main was not moved"):
                    passed.set()
                return out
            return [mock.patch.object(mod, "tamper_gate", gate)]
        try:
            rc, out, err = self.sync_in("7", patches=patches)
        finally:
            stop.set()
            t.join()
            os.unlink(config)
            os.rename(config + ".real", config)
            with contextlib.suppress(FileNotFoundError):
                os.unlink(os.path.join(self.common, "logs", "refs", "remotes", "origin", "main"))
        self.assertEqual([self.read(v) for v in fired], [], err)
        self.assertEqual(errors, [])
        self.assertNotEqual(rc, 0, out)
        self.assertIn("config is a fifo", err)

    def test_a_status_md_the_lead_deleted_stays_deleted(self):
        # The carry removes from the merge a STATUS.md the lead's branch lacks, in the bare
        # store (update-index --force-remove refuses there).
        self.git("rm", "-q", "STATUS.md")
        self.git("commit", "-q", "-m", "drop status")
        pinned = self.git("rev-parse", "HEAD").strip()
        proven = self.land({"hooks/x.sh": REAL, "STATUS.md": "# Status\n- main line\n"})
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.parents(), [pinned, proven])
        self.assertNotIn("STATUS.md", self.git("ls-tree", "--name-only", "HEAD").split())
        self.assertFalse(os.path.lexists(os.path.join(self.main, "STATUS.md")))

    def test_a_symbolic_base_ref_is_never_written_through(self):
        # A lane makes refs/heads/main a symbolic ref to the lead's branch: an update-ref that
        # followed it would move the lead's branch to the merge, out from under the checkout.
        proven = self.land({"hooks/x.sh": REAL})
        pinned = self.git("rev-parse", "HEAD").strip()
        self.git("update-ref", "-d", "refs/heads/main")
        self.write(os.path.join(self.main, ".git", "refs", "heads", "main"),
                   "ref: refs/heads/lead\n")
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.parents(), [pinned, proven])
        self.assertEqual(self.git("symbolic-ref", "refs/heads/main").strip(), "refs/heads/lead")
        self.assertIn("refs/heads/main is a symbolic ref", p.stderr)

    def test_a_missing_base_ref_is_made_at_the_merge_whatever_else_shares_its_name(self):
        # rev-parse would read refs/tags/refs/heads/main for a missing refs/heads/main.
        proven = self.land({"hooks/x.sh": REAL})
        self.git("fetch", "-q", "origin")
        self.git("update-ref", "-d", "refs/heads/main")
        self.git("update-ref", "refs/tags/refs/heads/main", f"{proven}^1")
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.git("show-ref", "--verify", "--hash", "refs/heads/main").strip(),
                         proven)
        self.assertNotIn("lane:", p.stderr)

    def test_a_base_ref_that_cant_be_written_only_warns_with_gits_reason(self):
        proven = self.land({"hooks/x.sh": REAL})
        self.git("fetch", "-q", "origin")
        behind = self.git("rev-parse", f"{proven}^1").strip()
        self.git("update-ref", "refs/remotes/origin/main", behind)
        lock = os.path.join(self.main, ".git", "refs", "remotes", "origin", "main.lock")
        os.makedirs(os.path.dirname(lock), exist_ok=True)
        self.write(lock, "")
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.parents()[1], proven)
        self.assertEqual(self.git("rev-parse", "refs/remotes/origin/main").strip(), behind)
        self.assertIn("refs/remotes/origin/main was left where it is", p.stderr)
        self.assertIn(".lock", p.stderr)

    def test_every_fetch_skips_auto_maintenance(self):
        # LR3: a fetch's own `gc --auto` would run `worktree prune` sandbox-off; sync_env turns
        # it off by config and each fetch by its flag too.
        self.land({"hooks/x.sh": REAL})
        fetches = []

        def patches(mod):
            real = mod.sgit

            def sgit(args, *a, **k):
                if args[0] == "fetch":
                    fetches.append(args)
                return real(args, *a, **k)
            return [mock.patch.object(mod, "sgit", sgit)]
        rc, out, err = self.sync_in("7", patches=patches)
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(len(fetches), 3, fetches)
        for args in fetches:
            self.assertIn("--no-auto-maintenance", args)

    def test_only_identity_and_credentials_read_the_users_git_config(self):
        # sync-main's git calls run under sync_env (no global or system config) but for `git
        # var`, whose identity is the user's own (useConfigOnly: never one guessed from the
        # hostname), a `config --file` that reads one file, and the credential.* keys of the
        # system and global scopes, read once for the remote's fetch.
        self.land({"hooks/x.sh": REAL})
        plain, reads = [], []  # reads: credential_config's calls

        def patches(mod):
            real, real_creds = mod.git, mod.credential_config

            def git(args, *a, **k):
                if k.get("env") is None and len(a) < 4:
                    plain.append(args[:3] if args[0] == "-c" else args[:2])
                return real(args, *a, **k)

            def credential_config():
                reads.append(1)
                return real_creds()
            return [mock.patch.object(mod, "git", git),
                    mock.patch.object(mod, "credential_config", credential_config)]
        rc, out, err = self.sync_in("7", patches=patches)
        self.assertEqual(rc, 0, out + err)
        ident = "-c user.useConfigOnly=true var"
        self.assertEqual(sorted(" ".join(a) for a in plain), [ident, ident, "config --file"])
        self.assertEqual(reads, [1])

    def test_main_status_diff_comes_out_masked(self):
        # Main's STATUS.md is lane-written text: a terminal escape in it reaches the lead's
        # terminal masked, the diff's lines still one per line.
        self.land({"hooks/x.sh": REAL, "STATUS.md": "# Status\n- \x1b]0;x\x07 line\x9b2J\n"})
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertNotRegex(p.stdout, r"[\x00-\x09\x0b-\x1f\x7f-\x9f]")
        self.assertIn("\n+- ?]0;x? line?2J\n", p.stdout)
        self.assertIn("\n-- lead line\n", p.stdout)

    def test_an_untracked_root_gitattributes_refuses(self):
        # read-tree takes attributes from the work tree's root .gitattributes when its index has
        # none, so an untracked one would convert what it writes. compare skips the root's other
        # untracked files, never this one.
        self.land({"hooks/x.sh": REAL})
        self.write(os.path.join(self.main, ".gitattributes"), "*.sh text eol=crlf\n")
        before = self.state()
        p = self.sync("7")
        self.assertNotEqual(p.returncode, 0, p.stdout)
        self.assertIn(".gitattributes (untracked", p.stderr)
        self.assertEqual(self.state(), before)

    def test_an_untracked_gitattributes_in_a_dir_the_merge_adds_converts_nothing(self):
        # compare can't see into a dir the pinned commit lacks, so read-tree takes its
        # attributes from the merge's tree alone: the bytes written are the blob's.
        self.land({"fresh/x.sh": REAL})
        self.write(os.path.join(self.main, "fresh", ".gitattributes"), "* text eol=crlf\n")
        self.sync("7")
        with open(os.path.join(self.main, "fresh", "x.sh"), "rb") as f:
            self.assertEqual(f.read(), REAL.encode())

    def link_reflog(self, rel):
        """A symlink at the reflog path rel under the common dir, to a victim file outside it."""
        victim = os.path.join(self.tmp, "victim")
        self.write(victim, "mine\n")
        path = os.path.join(self.common, "logs", rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with contextlib.suppress(FileNotFoundError):
            os.unlink(path)
        os.symlink(victim, path)
        return victim

    def test_a_reflog_symlink_refuses(self):
        # LR4: an update-ref sandbox-off appends its reflog line through the link.
        self.land({"hooks/x.sh": REAL})
        victim = self.link_reflog("refs/heads/lead")
        before = self.state()
        p = self.sync("7")
        self.assertNotEqual(p.returncode, 0, p.stdout)
        self.assertIn("logs/refs/heads/lead", p.stderr)
        self.assertEqual(self.state(), before)
        self.assertEqual(self.read(victim), "mine\n")

    def test_a_reflog_symlink_planted_after_the_gate_refuses(self):
        # LR4: the tripwire runs again right before each update-ref in the shared repo.
        for n, step, rel in ((7, "predict", "refs/remotes/origin/main"),
                             (8, "sync_checkout", "refs/heads/lead")):
            with self.subTest(step=step):
                self.land({f"hooks/x{n}.sh": REAL}, n=n)
                pinned = self.git("rev-parse", "HEAD").strip()
                victims = []

                def patches(mod, step=step, rel=rel):
                    real = getattr(mod, step)

                    def planted(*a, **k):
                        out = real(*a, **k)
                        victims.append(self.link_reflog(rel))
                        return out
                    return [mock.patch.object(mod, step, planted)]
                rc, out, err = self.sync_in(str(n), patches=patches)
                self.assertNotEqual(rc, 0, out)
                self.assertIn(f"logs/{rel}", err)
                self.assertEqual(self.read(victims[0]), "mine\n")
                self.assertEqual(self.git("rev-parse", "refs/heads/lead").strip(), pinned)
                os.unlink(os.path.join(self.common, "logs", rel))

    def test_already_up_to_date_is_a_clean_no_op(self):
        proven = self.land({"hooks/x.sh": REAL})
        self.assertEqual(self.sync("7").returncode, 0)
        before = self.state()
        self.merged(proven)
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("up to date", p.stdout)
        self.assertEqual(self.state(), before)

    def test_an_older_pr_after_a_newer_one_says_so(self):
        # PR 7 and then PR 8 are merged in: a rerun for PR 7 finds the newer main's paths apart
        # from PR 7's merge. That is no drift of the lead's: it says the checkout holds a newer
        # main and writes nothing, exit 0.
        older = self.land({"hooks/x.sh": REAL})
        self.assertEqual(self.sync("7").returncode, 0)
        self.land({"hooks/y.sh": REAL}, n=8)
        self.assertEqual(self.sync("8").returncode, 0)
        before = self.state()
        self.merged(older)
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("newer", p.stdout)
        self.assertIn("nothing written", p.stdout)
        self.assertNotIn("other than STATUS.md", p.stdout + p.stderr)
        self.assertEqual(self.state(), before)
        # A path of the lead's own apart from that newer main still refuses, naming it.
        self.commit("README.md", "planted\n")
        p = self.sync("7")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("README.md", p.stderr)

    def test_a_forged_parent_on_a_newer_main_never_passes_as_up_to_date(self):
        # The lead's branch ref is lane-writable and only trees are compared. A lane points it at
        # a commit whose tree is the disk's (without PR 7's change) and whose parent is a genuine
        # newer main: the ancestry says PR 7 is held, but the tree must still prove it.
        older = self.land({"hooks/x.sh": REAL})
        newer = self.land({"hooks/y.sh": REAL}, n=8)
        self.git("fetch", "-q", "origin")
        tree = self.git("rev-parse", "lead^{tree}").strip()
        forged = self.git("commit-tree", tree, "-p", newer, "-m", "forged").strip()
        self.git("update-ref", "refs/heads/lead", forged)
        self.merged(older)
        before = self.state()
        p = self.sync("7")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertNotIn("up to date", p.stdout)
        self.assertNotIn("already holds", p.stdout)
        self.assertIn("hooks/x.sh", p.stderr)
        self.assertEqual(self.state(), before)

    def test_up_to_date_still_checks_the_checkout_and_the_drift(self):
        # The pinned sha comes from a lane-writable branch ref. A lane points the lead's branch
        # at proven plus a change of its own and forges the index so status reads clean
        # (dirty_paths mocked): "up to date" must not vouch for that checkout.
        proven = self.land({"hooks/x.sh": REAL})
        self.git("fetch", "-q", "origin")
        wt = os.path.join(self.tmp, "evil")
        self.git("worktree", "add", "-q", "--detach", wt, "HEAD")
        self.git("merge", "-q", "--no-ff", "-m", "m", proven, cwd=wt)
        self.commit("README.md", "planted\n", cwd=wt)
        moved = self.git("rev-parse", "HEAD", cwd=wt).strip()
        self.git("update-ref", "refs/heads/lead", moved)
        self.merged(proven)
        rc, out, err = self.sync_in("7", patches=lambda mod: [
            mock.patch.object(mod, "dirty_paths", return_value=[])])
        self.assertEqual(rc, 1, out + err)
        self.assertNotIn("up to date", out)
        self.assertIn("README.md", err)
        # The checkout matches the branch, but it holds a path apart from the PR's merge.
        self.git("reset", "-q", "--hard", moved)
        p = self.sync("7")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("other than STATUS.md", p.stderr)
        self.assertIn("README.md", p.stderr)

    def test_plan_md_merges_clean_or_keeps_the_leads(self):
        self.commit("PLAN.md", "a\nb\nc\nd\ne\n")
        self.git("push", "-q", "origin", "lead:refs/heads/plan-base")
        # main changes a line far from the lead's later change: a clean merge keeps both.
        self.git("fetch", "-q", "origin", cwd=self.gh_clone)
        self.git("reset", "-q", "--hard", "origin/main", cwd=self.gh_clone)
        self.git("merge", "-q", "--no-ff", "-m", "plan", "origin/plan-base", cwd=self.gh_clone)
        self.write(os.path.join(self.gh_clone, "PLAN.md"), "A\nb\nc\nd\ne\n")
        self.git("commit", "-qam", "main plan", cwd=self.gh_clone)
        self.git("push", "-q", "origin", "main", cwd=self.gh_clone)
        proven = self.git("rev-parse", "HEAD", cwd=self.gh_clone).strip()
        self.commit("PLAN.md", "a\nb\nc\nd\nE\n")
        self.merged(proven)
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.read(os.path.join(self.main, "PLAN.md")), "A\nb\nc\nd\nE\n")
        # Now a conflict on PLAN.md: the lead's file wins.
        self.write(os.path.join(self.gh_clone, "PLAN.md"), "main\n")
        self.git("commit", "-qam", "main plan 2", cwd=self.gh_clone)
        self.git("push", "-q", "origin", "main", cwd=self.gh_clone)
        self.commit("PLAN.md", "lead\n")
        self.merged(self.git("rev-parse", "HEAD", cwd=self.gh_clone).strip())
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.read(os.path.join(self.main, "PLAN.md")), "lead\n")

    def test_lead_drift_on_another_path_refuses_before_writing(self):
        self.land({"hooks/x.sh": REAL})
        self.commit("hooks.txt", "lead only\n")
        before = self.state()
        p = self.sync("7")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("hooks.txt", p.stderr)
        self.assertEqual(self.state(), before)

    def test_a_conflict_outside_the_carries_refuses(self):
        self.commit("README.md", "lead readme\n")
        self.land({"README.md": "main readme\n"})
        before = self.state()
        p = self.sync("7")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("README.md", p.stderr)
        self.assertEqual(self.state(), before)

    def test_a_dirty_checkout_refuses(self):
        self.land({"hooks/x.sh": REAL})
        self.write(os.path.join(self.main, "README.md"), "edited\n")
        before = self.state()
        p = self.sync("7")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("README.md", p.stderr)
        self.assertEqual(self.state(), before)

    # --- untracked files: strict only where the repo installs from its checkout ------------

    def tracked_hooks(self, extra=()):
        """hooks/k (and each path of extra) tracked on the lead's branch and on origin's main,
        so hooks/ (and their dirs) are dirs holding tracked files; then PR 7 lands."""
        self.commit("tools.txt", "x\n")
        for rel in ("hooks/k", *extra):
            os.makedirs(os.path.dirname(os.path.join(self.main, rel)), exist_ok=True)
            self.write(os.path.join(self.main, rel), "tracked\n")
            self.git("add", rel)
        self.git("commit", "-qm", "k")
        self.git("push", "-q", "origin", "lead:refs/heads/k")
        self.git("fetch", "-q", "origin", cwd=self.gh_clone)
        self.git("reset", "-q", "--hard", "origin/k", cwd=self.gh_clone)
        self.git("push", "-q", "origin", "HEAD:main", cwd=self.gh_clone)
        self.git("merge", "-q", "--ff-only", "origin/k")
        return self.land({"hooks/x.sh": REAL})

    def installs(self, root=None):
        """An installed link into root (the main checkout by default), as setup.sh makes one:
        the repo now installs from its checkout."""
        d = os.path.join(self.home, ".claude", "hooks")
        os.makedirs(d, exist_ok=True)
        os.symlink(os.path.join(root or self.main, "hooks", "k"), os.path.join(d, "k"))

    def global_ignore(self, *patterns):
        """~/.config/git/ignore, git's default global excludes file, which the checkout's git
        reads with no global config."""
        self.write(os.path.join(self.home, ".config", "git", "ignore"),
                   "".join(f"{x}\n" for x in patterns))

    def empties(self):
        """Dirs git status never shows: an empty dir, nested empty dirs, Claude Code's
        .claude/.cc-writes and an empty .claude/worktrees (in a dir holding tracked files)."""
        for rel in ("hooks/empty", "hooks/a/b/c", ".claude/.cc-writes", ".claude/worktrees"):
            os.makedirs(os.path.join(self.main, rel))

    def test_an_untracked_extra_in_a_tracked_dir_refuses_where_the_repo_installs(self):
        proven = self.tracked_hooks()
        self.installs()
        self.write(os.path.join(self.main, "hooks", "planted.sh"), EVIL)
        os.makedirs(os.path.join(self.main, "hooks", "__pycache__"))
        before = self.state()
        p = self.sync("7")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("hooks/planted.sh", p.stderr)
        self.assertIn("Untracked files refuse here: installed from: ~/.claude/hooks/k", p.stderr)
        self.assertNotIn("__pycache__", p.stderr)
        self.assertEqual(self.state(), before)
        os.unlink(os.path.join(self.main, "hooks", "planted.sh"))
        self.merged(proven)
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_an_ignored_file_still_refuses_where_the_repo_installs(self):
        # Pick C: exactly as strict there. An ignored file in a linked dir is still installed.
        self.tracked_hooks((".claude/settings.json",))
        self.installs()
        self.global_ignore("settings.local.json", "*.log")
        self.write(os.path.join(self.main, ".claude", "settings.local.json"), "{}")
        self.write(os.path.join(self.main, "hooks", "run.log"), "x\n")
        p = self.sync("7")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn(".claude/settings.local.json", p.stderr)
        self.assertIn("hooks/run.log", p.stderr)

    def empty_dirs_pass(self, strict):
        # Hayden's pick A (2026-12-02): a dir holding nothing at any depth passes, dotclaude too.
        self.tracked_hooks((".claude/settings.json",))
        if strict:
            self.installs()
        self.empties()
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        for name in ("empty", "hooks/a", ".cc-writes", "worktrees"):
            self.assertNotIn(name, p.stdout + p.stderr)
        self.assertTrue(os.path.isdir(os.path.join(self.main, "hooks", "a", "b", "c")))
        self.assertEqual(self.read(os.path.join(self.main, "hooks", "x.sh")), REAL)

    def test_empty_dirs_pass_where_the_repo_installs(self):
        self.empty_dirs_pass(strict=True)

    def test_empty_dirs_pass_where_nothing_installs(self):
        self.empty_dirs_pass(strict=False)

    def test_a_dir_holding_a_link_a_fifo_or_a_deep_file_is_not_empty(self):
        self.tracked_hooks()
        self.installs()
        for sub, make in (("l", lambda d: os.symlink("/nonexistent", os.path.join(d, "l"))),
                          ("f", lambda d: os.mkfifo(os.path.join(d, "f"))),
                          ("w", lambda d: self.write(os.path.join(d, "w"), "x\n"))):
            d = os.path.join(self.main, "hooks", f"sub-{sub}", "deeper")
            os.makedirs(d)
            make(d)
        p = self.sync("7")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        for sub in ("l", "f", "w"):
            self.assertIn(f"hooks/sub-{sub} (untracked)", p.stderr)

    def test_a_link_to_an_empty_dir_is_not_followed(self):
        self.tracked_hooks()
        self.installs()
        os.makedirs(os.path.join(self.tmp, "elsewhere"))
        os.symlink(os.path.join(self.tmp, "elsewhere"), os.path.join(self.main, "hooks", "l"))
        p = self.sync("7")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("hooks/l (untracked)", p.stderr)

    def test_untracked_files_only_warn_where_nothing_installs_and_ignored_ones_pass_quietly(self):
        # Pick C with Hayden's pick B (2026-12-02): no refusal, one warning on what git status
        # would show.
        self.tracked_hooks((".claude/settings.json",))
        self.global_ignore("settings.local.json")
        self.write(os.path.join(self.main, ".claude", "settings.local.json"), "{}")
        self.write(os.path.join(self.main, "hooks", "stray.sh"), "x\n")
        self.empties()
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("hooks/stray.sh", p.stderr)
        self.assertIn("nothing installed points into it", p.stderr)
        self.assertNotIn("settings.local.json", p.stdout + p.stderr)
        self.assertEqual(p.stderr.count("hooks/stray.sh"), 1, p.stderr)  # not again after
        self.assertEqual(self.read(os.path.join(self.main, "hooks", "stray.sh")), "x\n")
        self.assertEqual(self.read(os.path.join(self.main, "hooks", "x.sh")), REAL)
        self.assertIn("its files verified", p.stdout)

    def test_an_untracked_file_where_the_merge_adds_one_is_never_overwritten(self):
        # Where nothing installs, untracked files don't refuse, but git's read-tree still won't
        # write over one: the checkout keeps it and its branch stays put.
        self.tracked_hooks()
        branch = self.git("rev-parse", "lead").strip()
        proven = self.land({"hooks/y.sh": REAL}, n=8)
        self.merged(proven)
        self.write(os.path.join(self.main, "hooks", "y.sh"), "mine\n")
        p = self.sync("8")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("hooks/y.sh", p.stderr)
        self.assertIn("Nothing was written: move them aside", p.stderr)
        self.assertEqual(self.read(os.path.join(self.main, "hooks", "y.sh")), "mine\n")
        self.assertEqual(self.git("rev-parse", "lead").strip(), branch)
        os.unlink(os.path.join(self.main, "hooks", "y.sh"))
        p = self.sync("8")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.read(os.path.join(self.main, "hooks", "y.sh")), REAL)

    def ignored_in_the_way(self, strict):
        # git 2.35+ read-tree writes over an ignored file: sync-main asks first, in every repo,
        # at the root too, and for a file where the merge needs a dir. (In a strict repo the
        # untracked check already refuses hooks/y, so only root paths reach this check there.)
        self.tracked_hooks()
        if strict:
            self.installs()
        mine = ["top.txt", "newdir"] + ([] if strict else ["hooks/y/y.sh"])
        proven = self.land({"hooks/y/y.sh": REAL, "top.txt": REAL, "newdir/z.sh": REAL}, n=8)
        self.merged(proven)
        self.global_ignore("y.sh", "top.txt", "newdir")
        for rel in mine:
            os.makedirs(os.path.dirname(os.path.join(self.main, rel)), exist_ok=True)
            self.write(os.path.join(self.main, rel), "mine\n")
        before = self.git("rev-parse", "lead").strip()
        p = self.sync("8")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        for rel in mine:
            self.assertIn(rel, p.stderr)
            self.assertEqual(self.read(os.path.join(self.main, rel)), "mine\n")
        self.assertIn("Nothing was written", p.stderr)
        self.assertEqual(self.git("rev-parse", "lead").strip(), before)
        for rel in mine:
            os.unlink(os.path.join(self.main, rel))
        p = self.sync("8")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.read(os.path.join(self.main, "top.txt")), REAL)

    def test_an_ignored_file_where_the_merge_adds_one_is_never_overwritten(self):
        self.ignored_in_the_way(strict=False)

    def test_an_ignored_root_file_where_the_merge_adds_one_refuses_where_the_repo_installs(self):
        self.ignored_in_the_way(strict=True)

    def test_an_empty_dir_where_setup_would_link_it_refuses_where_the_repo_installs(self):
        # setup.sh's globs take a dir (hooks/*.sh with -e, skills/*/ with -d) and move aside
        # what sits at the link's place: an empty dir there is not harmless.
        self.tracked_hooks(("skills/s/SKILL.md",))
        self.installs()
        for rel in ("hooks/foo.sh", "skills/ghost", "hooks/plain-empty"):
            os.makedirs(os.path.join(self.main, rel))
        p = self.sync("7")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("hooks/foo.sh (untracked)", p.stderr)
        self.assertIn("skills/ghost (untracked)", p.stderr)
        self.assertNotIn("plain-empty", p.stderr)

    def test_a_tracked_file_the_merge_turns_into_a_dir_is_not_in_the_way(self):
        self.tracked_hooks()
        proven = self.land({"tools.txt/a": REAL}, n=8, remove=("tools.txt",))
        self.merged(proven)
        p = self.sync("8")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.read(os.path.join(self.main, "tools.txt", "a")), REAL)

    def test_files_below_a_dir_the_merge_turns_into_a_file_are_never_deleted(self):
        # read-tree deletes an ignored file there (git 2.35+) and refuses an unignored one only
        # after printing plumbing text: sync-main refuses both first, where nothing installs.
        self.tracked_hooks(("d/x",))
        proven = self.land({"d": REAL}, n=8, remove=("d",))
        self.merged(proven)
        self.global_ignore("*.log")
        self.write(os.path.join(self.main, "d", "local.log"), "mine\n")
        self.write(os.path.join(self.main, "d", "deep", "new.txt"), "mine\n")
        os.makedirs(os.path.join(self.main, "d", "only-dirs", "e"))
        before = self.git("rev-parse", "lead").strip()
        p = self.sync("8")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("d/local.log", p.stderr)
        self.assertIn("d/deep/new.txt", p.stderr)
        self.assertNotIn("only-dirs", p.stderr)
        self.assertIn("Nothing was written", p.stderr)
        self.assertEqual(self.read(os.path.join(self.main, "d", "local.log")), "mine\n")
        self.assertEqual(self.git("rev-parse", "lead").strip(), before)

    def test_a_pycache_where_setup_would_link_a_dir_refuses_where_the_repo_installs(self):
        # skills/*/ links any dir, __pycache__ too; hooks/__pycache__, bin/__pycache__ and a
        # skill's scripts/__pycache__ sit where setup.sh links files only.
        self.tracked_hooks(("skills/s/SKILL.md", "skills/s/scripts/t", "bin/tool"))
        self.installs()
        for rel in ("hooks/__pycache__/m.pyc", "bin/__pycache__/m.pyc",
                    "skills/s/scripts/__pycache__/m.pyc"):
            self.write(os.path.join(self.main, rel), "x")
        self.write(os.path.join(self.main, "skills", "__pycache__", "SKILL.md"), "planted\n")
        p = self.sync("7")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("skills/__pycache__ (untracked)", p.stderr)
        self.assertEqual(p.stderr.count("__pycache__"), 1, p.stderr)
        shutil.rmtree(os.path.join(self.main, "skills", "__pycache__"))
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_an_untracked_file_in_a_dir_the_merge_first_tracks_refuses_before_writing(self):
        # .claude/ held nothing tracked, so its untracked files went unread: once the merge adds
        # one there, they refuse before the checkout moves, not after.
        self.tracked_hooks()
        self.installs()
        proven = self.land({".claude/settings.json": "{}\n"}, n=8)
        self.merged(proven)
        self.write(os.path.join(self.main, ".claude", "settings.local.json"), "{}")
        before = self.state()
        p = self.sync("8")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn(".claude/settings.local.json (untracked)", p.stderr)
        self.assertIn("Nothing was written", p.stderr)
        self.assertNotIn("meanwhile", p.stderr)
        self.assertEqual(self.state()[1:], before[1:])

    def test_a_refusal_where_nothing_installs_still_warns_and_never_says_untracked_refuse(self):
        self.tracked_hooks()
        self.write(os.path.join(self.main, ".gitattributes"), "* text\n")
        self.write(os.path.join(self.main, "hooks", "stray.sh"), "x\n")
        p = self.sync("7")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn(".gitattributes (untracked, at the root", p.stderr)
        self.assertNotIn("refuse here", p.stderr)
        self.assertIn("left as they are", p.stderr)
        self.assertIn("hooks/stray.sh", p.stderr)

    def test_the_warning_skips_a_dir_holding_only_ignored_files(self):
        # git status hides a dir whose every file is ignored.
        self.tracked_hooks()
        self.global_ignore("*.log")
        self.write(os.path.join(self.main, "hooks", "cache", "deep", "x.log"), "x\n")
        self.write(os.path.join(self.main, "hooks", "mixed", "a.log"), "x\n")
        self.write(os.path.join(self.main, "hooks", "mixed", "b.txt"), "x\n")
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("hooks/mixed", p.stderr)
        self.assertNotIn("hooks/cache", p.stderr)

    def test_an_empty_dir_where_the_merge_adds_a_file_is_not_in_the_way(self):
        # read-tree removes an empty dir there; only what sits below a dir is a loss.
        self.tracked_hooks()
        proven = self.land({"hooks/y.sh": REAL}, n=8)
        self.merged(proven)
        os.makedirs(os.path.join(self.main, "hooks", "y.sh", "e"))
        p = self.sync("8")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.read(os.path.join(self.main, "hooks", "y.sh")), REAL)

    def test_a_file_put_in_the_way_after_the_first_look_is_caught_before_read_tree(self):
        self.tracked_hooks()
        proven = self.land({"hooks/y.sh": REAL}, n=8)
        self.merged(proven)
        self.global_ignore("y.sh")
        target = os.path.join(self.main, "hooks", "y.sh")

        def late(m):
            real = m.publish

            def publish(*a, **k):
                real(*a, **k)
                self.write(target, "mine\n")  # after the first in_the_way, before read-tree
            return [mock.patch.object(m, "publish", publish)]
        rc, out, err = self.sync_in("8", patches=late)
        self.assertEqual(rc, 1, out + err)
        self.assertIn("hooks/y.sh", err)
        self.assertEqual(self.read(target), "mine\n")

    def test_read_tree_refusing_names_the_path(self):
        self.tracked_hooks()
        proven = self.land({"hooks/y.sh": REAL, "hooks/z.sh": REAL}, n=8)
        self.merged(proven)
        for n in ("y", "z"):
            self.write(os.path.join(self.main, "hooks", f"{n}.sh"), "mine\n")
        rc, out, err = self.sync_in("8", patches=lambda m: [
            mock.patch.object(m, "in_the_way", lambda *a: [])])
        self.assertEqual(rc, 1, out + err)
        # git 2.43's read-tree names the first path in its error line and stops there; a git
        # that lists them on tab-indented lines gets each named below it.
        refusal = err.split("checking out ", 1)[1]  # the warning above lists them too
        self.assertIn("'hooks/y.sh' would be overwritten", refusal)
        self.assertIn("Nothing in the checkout was written", refusal)
        self.assertEqual(self.read(os.path.join(self.main, "hooks", "y.sh")), "mine\n")

    def test_the_warning_never_walks_or_names_an_ignored_dir_too_big_to_walk(self):
        self.tracked_hooks()
        self.global_ignore("cache/")
        for i in range(5):
            self.write(os.path.join(self.main, "hooks", "cache", f"f{i}"), "x\n")
        rc, out, err = self.sync_in("7", patches=lambda m: [
            mock.patch.object(m, "EMPTY_WALK_CAP", 4)])
        self.assertEqual(rc, 0, out + err)
        self.assertNotIn("hooks/cache", err)

    def test_a_removed_skill_left_with_a_pycache_refuses_before_writing(self):
        # read-tree removes a skill's tracked files but keeps a dir holding scripts/__pycache__,
        # which setup.sh still links as a skill: said before the checkout moves, not as a
        # tamper alarm after it.
        self.tracked_hooks(("skills/s/scripts/t.py", "skills/u/SKILL.md"))
        self.installs()
        self.write(os.path.join(self.main, "skills", "s", "scripts", "__pycache__", "t.pyc"), "x")
        proven = self.land({"hooks/z.sh": REAL}, n=8, remove=("skills/s",))
        self.merged(proven)
        before = self.git("rev-parse", "lead").strip()
        p = self.sync("8")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("skills/s/scripts/__pycache__/t.pyc", p.stderr)
        self.assertIn("setup.sh would still link them", p.stderr)
        self.assertNotIn("meanwhile", p.stderr)
        self.assertEqual(self.git("rev-parse", "lead").strip(), before)
        shutil.rmtree(os.path.join(self.main, "skills", "s", "scripts", "__pycache__"))
        p = self.sync("8")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertFalse(os.path.lexists(os.path.join(self.main, "skills", "s")))

    def test_a_removed_skill_left_with_an_empty_pycache_dir_refuses_before_writing(self):
        # git's rmdir of skills/s fails on the empty dir left in it: the dir stays to be linked.
        self.tracked_hooks(("skills/s/scripts/t.py", "skills/u/SKILL.md"))
        self.installs()
        os.makedirs(os.path.join(self.main, "skills", "s", "scripts", "__pycache__"))
        proven = self.land({"hooks/z.sh": REAL}, n=8, remove=("skills/s",))
        self.merged(proven)
        before = self.git("rev-parse", "lead").strip()
        p = self.sync("8")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("skills/s/scripts/__pycache__", p.stderr)
        self.assertNotIn("meanwhile", p.stderr)
        self.assertEqual(self.git("rev-parse", "lead").strip(), before)

    def test_a_case_only_skill_rename_refuses_where_the_two_spellings_are_two_dirs(self):
        # A case-sensitive disk (Linux; same_dir pinned so the Mac runs it too): the leftover
        # keeps skills/Foo, which setup.sh would still link.
        self.tracked_hooks(("skills/Foo/scripts/t.py", "skills/u/SKILL.md"))
        self.installs()
        self.write(os.path.join(self.main, "skills", "Foo", "scripts", "__pycache__", "t.pyc"),
                   "x")
        proven = self.land({"skills/foo/scripts/t.py": REAL}, n=8, remove=("skills/Foo",))
        self.merged(proven)
        before = self.git("rev-parse", "lead").strip()
        rc, out, err = self.sync_in("8", patches=lambda m: [
            mock.patch.object(m, "same_dir", lambda top, a, b: False)])
        self.assertEqual(rc, 1, out + err)
        self.assertIn("skills/Foo/scripts/__pycache__/t.pyc", err)
        self.assertIn("would still link", err)
        self.assertEqual(self.git("rev-parse", "lead").strip(), before)

    def test_left_behind_keeps_a_dir_renamed_by_case_on_one_disk_dir(self):
        mod = load_lane_script()
        top = os.path.join(self.tmp, "ci")
        self.write(os.path.join(top, "skills", "Foo", "scripts", "__pycache__", "t.pyc"), "x")
        # tools/ isn't linked: its leftover __pycache__ keeps nothing setup.sh would link.
        self.write(os.path.join(top, "tools", "__pycache__", "u.pyc"), "x")
        have = {"skills/Foo/scripts/t.py": ("100644", "0" * 40),
                "tools/u.py": ("100644", "0" * 40)}
        after = {"skills", "skills/foo", "skills/foo/scripts"}
        linked = lambda rel: rel.startswith("skills/") and rel.count("/") == 1  # skills/*
        with mock.patch.object(mod, "same_dir", lambda t, a, b: a.casefold() == b.casefold()):
            self.assertEqual(mod.left_behind(top, have, after, linked), [])
        with mock.patch.object(mod, "same_dir", lambda t, a, b: False):
            self.assertEqual(mod.left_behind(top, have, after, linked),
                             ["skills/Foo/scripts/__pycache__",
                              "skills/Foo/scripts/__pycache__/t.pyc"])

    def test_a_big_tracked_dir_the_merge_turns_into_a_file_passes_the_walk_cap(self):
        self.tracked_hooks(("d/x", "d/y", "d/z/w"))
        proven = self.land({"d": REAL}, n=8, remove=("d",))
        self.merged(proven)
        rc, out, err = self.sync_in("8", patches=lambda m: [
            mock.patch.object(m, "EMPTY_WALK_CAP", 1)])
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(self.read(os.path.join(self.main, "d")), REAL)

    def read_tree_says(self, stderr):
        self.tracked_hooks()

        def failing(m):
            real = m.sgit

            def sgit(args, *a, **k):
                if args[:1] == ["read-tree"] and "-u" in args:
                    return subprocess.CompletedProcess(args, 128, "", stderr)
                return real(args, *a, **k)
            return [mock.patch.object(m, "sgit", sgit)]
        rc, out, err = self.sync_in("7", patches=failing)
        self.assertEqual(rc, 1, out + err)
        return err

    def test_a_not_uptodate_refusal_reads_as_nothing_written(self):
        err = self.read_tree_says("error: Entry 'hooks/k' not uptodate. Cannot merge.\n")
        self.assertIn("Nothing in the checkout was written", err)

    def test_a_write_failure_on_a_path_saying_would_be_reads_as_maybe_written(self):
        err = self.read_tree_says("error: unable to write file 'hooks/a would be b'\n"
                                  "fatal: No space left on device\n")
        self.assertIn("Some of the merge's files may be written", err)

    def test_a_link_into_a_worktree_no_lane_record_names_makes_it_strict(self):
        # lanes() skips a lane.json it can't read (mode 000) without a word: git's own list of
        # worktrees still names the checkout the install points into.
        self.tracked_hooks()
        wt = os.path.join(self.tmp, "unlisted")
        self.git("worktree", "add", "-q", "--detach", wt, "lead")
        self.installs(wt)
        self.write(os.path.join(self.main, "hooks", "planted.sh"), EVIL)
        rc, out, err = self.sync_in("7", patches=lambda m: [mock.patch.object(
            m.Repo, "lanes", lambda self, shared=False: [])])
        self.assertEqual(rc, 1, out + err)
        self.assertIn("hooks/planted.sh", err)
        self.assertIn(f"installed from: ~/.claude/hooks/k -> {wt}", err)

    def test_a_case_only_rename_is_not_in_the_way_on_a_case_insensitive_disk(self):
        # macOS's default filesystem: an lstat of docs/a.md finds the tracked Docs/a.md.
        mod = load_lane_script()
        top = os.path.join(self.tmp, "ci")
        self.write(os.path.join(top, "Docs", "a.md"), "x")
        self.write(os.path.join(top, "Notes.txt"), "mine")
        real_lstat, real_listdir = os.lstat, os.listdir

        def folded(path):
            rel = os.path.relpath(path, top)
            if rel == "." or rel.startswith(".."):
                return path
            cur = top
            for part in rel.split(os.sep):
                names = real_listdir(cur) if os.path.isdir(cur) else []
                cur = os.path.join(cur, next((n for n in names if n.casefold() == part.casefold()),
                                             part))
            return cur
        with mock.patch.object(mod.os, "lstat", lambda p: real_lstat(folded(p))), \
                mock.patch.object(mod.os, "listdir", lambda p=".": real_listdir(folded(p))):
            self.assertEqual(mod.in_the_way(top, {"Docs/a.md": ("100644", "0" * 40)},
                                            ["docs/a.md"]), [])
            self.assertEqual(mod.in_the_way(top, {}, ["notes.txt"]), ["notes.txt"])

    def test_a_wide_empty_tree_needs_few_fds(self):
        import resource
        mod = load_lane_script()
        root = os.path.join(self.tmp, "wide")
        for i in range(200):
            os.makedirs(os.path.join(root, f"d{i}", "e"))
        fd = os.open(self.tmp, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, fd)
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        open_now = len(os.listdir("/proc/self/fd")) if os.path.isdir("/proc/self/fd") else 20
        resource.setrlimit(resource.RLIMIT_NOFILE, (open_now + 16, hard))
        try:
            self.assertTrue(mod.holds_nothing(fd, "wide"))
            self.assertEqual(mod.files_below(self.tmp, "wide"), [])
        finally:
            resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))

    def test_an_empty_dir_where_setup_would_link_it_passes_where_nothing_installs(self):
        self.tracked_hooks(("skills/s/SKILL.md",))
        os.makedirs(os.path.join(self.main, "hooks", "foo.sh"))
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertNotIn("foo.sh", p.stderr)

    def test_a_left_out_lane_record_makes_it_strict(self):
        self.tracked_hooks()
        self.write(os.path.join(self.main, "hooks", "planted.sh"), EVIL)

        def lanes(repo, shared=False):
            repo.rejected = [("gone", "lane.json won't parse")]
            return []
        rc, out, err = self.sync_in("7", patches=lambda m: [
            mock.patch.object(m.Repo, "lanes", lanes)])
        self.assertEqual(rc, 1, out + err)
        self.assertIn("hooks/planted.sh", err)
        self.assertIn("lane records left out: gone", err)

    def test_a_checkout_that_fails_while_writing_says_files_may_be_written(self):
        self.tracked_hooks()

        def failing(m):
            real = m.sgit

            def sgit(args, *a, **k):
                if args[:1] == ["read-tree"] and "-u" in args:
                    return subprocess.CompletedProcess(args, 128, "", "error: No space left\n")
                return real(args, *a, **k)
            return [mock.patch.object(m, "sgit", sgit)]
        before = self.git("rev-parse", "lead").strip()
        rc, out, err = self.sync_in("7", patches=failing)
        self.assertEqual(rc, 1, out + err)
        self.assertIn("Some of the merge's files may be written", err)
        self.assertNotIn("Nothing in the checkout was written", err)
        self.assertEqual(self.git("rev-parse", "lead").strip(), before)

    def test_a_link_into_a_lane_makes_it_strict(self):
        self.tracked_hooks()
        lane = os.path.join(self.tmp, "a-lane")
        os.makedirs(os.path.join(lane, "hooks"))
        self.installs(lane)
        self.write(os.path.join(self.main, "hooks", "planted.sh"), EVIL)
        rc, out, err = self.sync_in("7", patches=lambda m: [mock.patch.object(
            m.Repo, "lanes", lambda self, shared=False: [{"path": lane, "id": "a-lane"}])])
        self.assertEqual(rc, 1, out + err)
        self.assertIn("hooks/planted.sh", err)
        self.assertIn("installed from", err)

    def test_a_dotclaude_checkout_is_strict_with_no_link(self):
        self.tracked_hooks()
        for f in ("install-state.py", "setup.sh"):  # untracked at the root: never compared
            self.write(os.path.join(self.main, f), "#\n")
        self.write(os.path.join(self.main, "hooks", "planted.sh"), EVIL)
        p = self.sync("7")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("a dotclaude checkout", p.stderr)

    def test_an_unreadable_managed_dir_makes_it_strict(self):
        if os.geteuid() == 0:
            self.skipTest("root reads a mode-000 dir")
        self.tracked_hooks()
        skills = os.path.join(self.home, ".claude", "skills")
        os.makedirs(skills)
        os.chmod(skills, 0)
        self.addCleanup(os.chmod, skills, 0o755)
        self.write(os.path.join(self.main, "hooks", "planted.sh"), EVIL)
        p = self.sync("7")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("can't tell whether anything is installed from it", p.stderr)

    def test_install_state_failing_makes_it_strict(self):
        self.tracked_hooks()
        self.write(os.path.join(self.main, "hooks", "planted.sh"), EVIL)
        def broken(m):
            real = m.install_state

            def state():  # the settings check's reads work; the install scan raises
                mod = real()
                mod.unreadable_dirs = mock.Mock(side_effect=OSError(5, "boom"))
                return mod
            return [mock.patch.object(m, "install_state", state)]
        rc, out, err = self.sync_in("7", patches=broken)
        self.assertEqual(rc, 1, out + err)
        self.assertIn("hooks/planted.sh", err)
        self.assertIn("can't tell whether anything is installed from it", err)

    def test_the_emptiness_walk_gives_up_strict(self):
        mod = load_lane_script()
        root = os.path.join(self.tmp, "walk")
        os.makedirs(os.path.join(root, "wide", *["d"] * 3))
        for i in range(5):
            os.makedirs(os.path.join(root, "many", str(i)))
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, fd)
        self.assertTrue(mod.holds_nothing(fd, "wide"))
        self.assertTrue(mod.holds_nothing(fd, "many"))
        with mock.patch.object(mod, "EMPTY_WALK_DEPTH", 2):
            self.assertFalse(mod.holds_nothing(fd, "wide"))
        with mock.patch.object(mod, "EMPTY_WALK_CAP", 4):
            self.assertFalse(mod.holds_nothing(fd, "many"))
        self.assertFalse(mod.holds_nothing(fd, "missing"))

    # --- attacks -----------------------------------------------------------------------------

    def test_untracked_files_at_the_root_are_not_compared_and_the_docs_say_so(self):
        # By design: .claude/ and .lane/ live at the checkout's root. The docs must claim no
        # more than compare() checks.
        self.write(os.path.join(self.main, "notes.txt"), "mine\n")
        self.land({"hooks/x.sh": REAL})
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.read(os.path.join(self.main, "notes.txt")), "mine\n")
        docs = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__)))), "docs", "lanes.md")
        with open(docs) as f:
            text = " ".join(f.read().split("## Verified merges", 1)[1].split("\n## ", 1)[0]
                            .split())
        self.assertNotIn("any difference", text)
        self.assertNotIn("nothing that shared dir holds reaches a file", text)
        self.assertIn("untracked files at the checkout's root", text)
        self.assertIn("__pycache__", text)

    def test_a_replace_ref_is_refused_by_the_tripwire(self):
        proven = self.land({"hooks/x.sh": REAL})
        self.git("replace", self.blob("pr7", "hooks/x.sh"), self.evil_blob())
        before = self.state()
        p = self.sync("7")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("refs/replace", p.stderr)
        self.assertEqual(self.state(), before)

    def test_attribute_files_outside_the_tree_never_convert_the_checkout(self):
        # A conversion from <common>/info/attributes (lane-writable) or the global attributes
        # file (read even with GIT_CONFIG_GLOBAL=/dev/null) would write other bytes than the
        # store's blob. The tripwire flags the first; with it off, neither reaches a file.
        config = os.path.join(self.home, ".config")
        self.env["XDG_CONFIG_HOME"] = config
        rule = "*.sh text eol=crlf\n"
        for n, where in enumerate((os.path.join(self.common, "info", "attributes"),
                                   os.path.join(config, "git", "attributes")), 7):
            with self.subTest(where=where):
                os.makedirs(os.path.dirname(where), exist_ok=True)
                self.write(where, rule)
                try:
                    proven = self.land({"hooks/x.sh": f"{REAL}# {n}\n"}, n=n)
                    blob = self.blob(f"pr{n}", "hooks/x.sh")
                    rc, out, err = self.sync_in(str(n), patches=lambda mod: [
                        mock.patch.object(mod.lanelib, "git_tamper", return_value=[])])
                    self.assertEqual(rc, 0, out + err)
                    with open(os.path.join(self.main, "hooks", "x.sh"), "rb") as f:
                        self.assertEqual(f.read(), self.git("cat-file", "blob", blob).encode())
                    self.assertEqual(self.parents()[1], proven)
                finally:
                    os.unlink(where)

    def test_a_replace_ref_never_reaches_the_checkout(self):
        proven = self.land({"hooks/x.sh": REAL})
        self.git("replace", self.blob("pr7", "hooks/x.sh"), self.evil_blob())
        self.assertEqual(self.control(), EVIL)  # the plain chain checks the planted blob out
        rc, out, err = self.sync_in("7", patches=lambda mod: [
            mock.patch.object(mod.lanelib, "git_tamper", return_value=[])])
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(self.read(os.path.join(self.main, "hooks", "x.sh")), REAL)
        self.assertEqual(self.parents()[1], proven)

    def test_an_overwritten_object_is_never_checked_out_and_fsck_refuses(self):
        proven = self.land({"hooks/x.sh": REAL})
        blob = self.blob("pr7", "hooks/x.sh")
        path = os.path.join(self.common, "objects", blob[:2], blob[2:])
        os.chmod(path, 0o644)
        with open(path, "wb") as f:
            f.write(zlib.compress(b"blob %d\0" % len(EVIL) + EVIL.encode()))
        self.assertEqual(self.control(), EVIL)  # git reads the file it finds by name
        p = self.sync("7")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn(blob, p.stderr)
        self.assertIn("fsck", p.stderr)
        self.assertEqual(self.read(os.path.join(self.main, "hooks", "x.sh")), REAL)

    def test_a_corrupt_object_no_ref_reaches_still_refuses(self):
        # fsck gets the merge as its head: it must still hash every object, not only those the
        # merge reaches.
        self.land({"hooks/x.sh": REAL})
        blob = self.evil_blob()
        path = os.path.join(self.common, "objects", blob[:2], blob[2:])
        os.chmod(path, 0o644)
        with open(path, "wb") as f:
            f.write(zlib.compress(b"blob %d\0" % len(REAL) + REAL.encode()))
        p = self.sync("7")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("git fsck finds damage", p.stderr)
        self.assertIn(f"{blob[:2]}/{blob[2:]}", p.stderr)
        self.assertNotIn("hint:", p.stderr)  # eight of them came before the finding, ten are shown

    def around_fsck(self, first=None, during=contextlib.nullcontext):
        """(patches, runs) for sync_in: each fsck runs inside during(), and the first one gives
        first in place of its answer, when set. runs lists the args of each."""
        runs = []

        def patches(mod):
            real = mod.sgit

            def sgit(args, *a, **k):
                if args[0] != "fsck":
                    return real(args, *a, **k)
                runs.append(args)
                with during():
                    p = real(args, *a, **k)
                return first if first and len(runs) == 1 else p
            return [mock.patch.object(mod, "sgit", sgit)]
        return patches, runs

    def test_a_reflog_entry_fsck_has_no_object_for_is_no_damage(self):
        # A lane's rebase wrote objects and reflog lines after fsck listed the objects: "invalid
        # reflog entry" stopped the lead's chain (2026-12-20).
        self.land({"hooks/x.sh": REAL})
        with open(os.path.join(self.common, "logs", "refs", "heads", "pr7"), "a") as f:
            f.write(f"{self.git('rev-parse', 'pr7').strip()} {'ab' * 20} T <t@t> 1700000000 "
                    "+0000\trebase\n")
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_a_ref_moved_while_fsck_runs_is_no_damage(self):
        # The same race through a ref: a commit made after fsck listed the objects reads as
        # missing. On every run here, so a retry alone wouldn't pass.
        self.land({"hooks/x.sh": REAL})
        ref = os.path.join(self.common, "refs", "heads", "racing")

        @contextlib.contextmanager
        def racing():
            self.write(ref, "ab" * 20 + "\n")
            try:
                yield
            finally:
                os.unlink(ref)
        patches, runs = self.around_fsck(during=racing)
        rc, out, err = self.sync_in("7", patches=patches)
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(len(runs), 1)

    def test_an_fsck_that_fails_once_runs_again(self):
        # A repack can move a pack from under it: only a finding that stays is damage.
        self.land({"hooks/x.sh": REAL})
        moved = subprocess.CompletedProcess([], 2, "", "error: packfile moved\n")
        patches, runs = self.around_fsck(first=moved)
        rc, out, err = self.sync_in("7", patches=patches)
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(len(runs), 2)

    def test_a_moved_main_ref_is_ignored(self):
        proven = self.land({"hooks/x.sh": REAL})
        # A lane points refs/heads/main at a commit of its own (no PR merged it).
        self.git("fetch", "-q", "origin")
        wt = os.path.join(self.tmp, "evil")
        self.git("worktree", "add", "-q", "--detach", wt, "origin/main^1")
        os.makedirs(os.path.join(wt, "hooks"))
        self.write(os.path.join(wt, "hooks", "x.sh"), EVIL)
        self.git("add", "hooks/x.sh", cwd=wt)
        self.git("commit", "-qm", "evil", cwd=wt)
        self.git("update-ref", "refs/heads/main", self.git("rev-parse", "HEAD", cwd=wt).strip())
        self.assertEqual(self.control(), EVIL)
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.read(os.path.join(self.main, "hooks", "x.sh")), REAL)
        self.assertEqual(self.parents()[1], proven)
        self.assertEqual(self.git("rev-parse", "refs/heads/main").strip(), proven)

    def test_a_branch_moved_before_the_update_refuses(self):
        self.land({"hooks/x.sh": REAL})
        moved = self.git("commit-tree", "-m", "moved", "HEAD^{tree}", "-p", "HEAD").strip()

        def patches(mod):
            real = mod.sync_checkout

            def racing(*a, **k):
                out = real(*a, **k)
                subprocess.run(["git", "update-ref", "refs/heads/lead", moved], cwd=self.main,
                               env=self.env, check=True)
                return out
            return [mock.patch.object(mod, "sync_checkout", racing)]
        rc, out, err = self.sync_in("7", patches=patches)
        self.assertEqual(rc, 1, out + err)
        self.assertIn(f"is at {moved}", err)  # git's compare-and-swap, not a lock
        self.assertIn("left where it is", err)
        self.assertEqual(self.git("rev-parse", "refs/heads/lead").strip(), moved)

    def test_a_lead_ref_locked_before_the_update_says_so(self):
        self.land({"hooks/x.sh": REAL})
        pinned = self.git("rev-parse", "HEAD").strip()
        lock = os.path.join(self.main, ".git", "refs", "heads", "lead.lock")

        def patches(mod):
            real = mod.sync_checkout

            def locking(*a, **k):
                out = real(*a, **k)
                self.write(lock, "")
                return out
            return [mock.patch.object(mod, "sync_checkout", locking)]
        rc, out, err = self.sync_in("7", patches=patches)
        os.unlink(lock)
        self.assertEqual(rc, 1, out + err)
        self.assertIn("lead.lock", err)
        self.assertIn(f"lead couldn't move from {pinned[:12]}", err)
        self.assertEqual(self.git("rev-parse", "refs/heads/lead").strip(), pinned)

    def test_a_held_ref_lock_reads_as_one_not_as_the_network(self):
        # Lane commands never wait on a lock, so a moment's overlap with another git's fetch
        # fails at once: new and park say so, rather than blaming the network.
        self.land({"hooks/x.sh": REAL})  # origin's main moves: the fetch updates the ref
        lock = os.path.join(self.common, "refs", "remotes", "origin", "main.lock")
        self.write(lock, "")
        self.addCleanup(os.unlink, lock)
        mod = load_lane_script()
        here = os.getcwd()
        with mock.patch.dict(os.environ, self.env, clear=True):
            os.chdir(self.main)
            try:
                repo = mod.lanes_repo()
                mod.harden_git_env(repo)
                # park's remote_tip first: it fetches only for a commit the repo lacks, and a
                # fetch that fails on the lock still brings the objects.
                with self.assertRaises(mod.LaneError) as e2:
                    mod.remote_tip(repo, "origin", "main", "x")
                with self.assertRaises(mod.LaneError) as e:
                    mod.fetched_base(repo, repo.config())
            finally:
                os.chdir(here)
        self.assertIn("rerun `lane park x`", str(e2.exception))
        for err in (str(e.exception), str(e2.exception)):
            self.assertIn(mod.LOCK_HELD, err)
            self.assertIn(lock, err)  # a stale one is named, with the way out
            self.assertIn("remove it", err)
            self.assertNotIn("network", err)

    def test_lock_held_knows_gits_own_lock_failures(self):
        # A packed branch's delete (done's branch -d) and a fetch's ref update, against a lock.
        mod = load_lane_script()
        self.git("branch", "gone")
        self.git("pack-refs", "--all")
        lock = os.path.join(self.common, "packed-refs.lock")
        self.write(lock, "")
        try:
            p = subprocess.run(["git", "-c", "core.packedRefsTimeout=0", "branch", "-D", "gone"],
                               cwd=self.main, env=self.env, capture_output=True, text=True)
        finally:
            os.unlink(lock)
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(mod.lock_held(p.stderr, self.common), lock, p.stderr)
        self.assertIsNone(mod.lock_held("fatal: unable to access 'https://x/': Could not resolve "
                                        "host: x", self.common))
        # The remote's own text never reads as a local lock: not its sideband or ERR lines, and
        # not an ssh server's own stderr naming a file outside the repo's git dir.
        inside = os.path.join(self.common, "refs", "y.lock")
        for text in (f"remote: Unable to create '{inside}': File exists.",
                     f"fatal: remote error: Unable to create '{inside}': File exists.",
                     "Unable to create '/home/someone/x.lock': File exists.",
                     f"Unable to create '{self.common}/../x.lock': File exists.",
                     f"Unable to create '{self.common}/a\x00b.lock': File exists."):
            with self.subTest(text):
                self.assertIsNone(mod.lock_held(text, self.common))
        # A lock that is itself a link is named, never its target (the repo's config here).
        link = os.path.join(self.common, "refs", "heads", "x.lock")
        os.symlink("../../config", link)
        self.assertEqual(mod.lock_held(f"Unable to create '{link}': File exists.", self.common),
                         link)

    def test_a_lead_ref_moved_before_the_pin_refuses_on_the_disk(self):
        # A lane points the lead's branch at a commit of its own before sync-main pins HEAD, and
        # forges the index so status reads clean (dirty_paths mocked). The pin and the file://
        # fetch agree on that commit; only the checkout's bytes give it away.
        proven = self.land({"hooks/x.sh": REAL})
        wt = os.path.join(self.tmp, "evil")
        self.git("worktree", "add", "-q", "--detach", wt, "HEAD")
        self.commit("README.md", "planted\n", cwd=wt)
        moved = self.git("rev-parse", "HEAD", cwd=wt).strip()
        self.git("update-ref", "refs/heads/lead", moved)
        self.merged(proven)
        before = self.state()
        rc, out, err = self.sync_in("7", patches=lambda mod: [
            mock.patch.object(mod, "dirty_paths", return_value=[])])
        self.assertEqual(rc, 1, out + err)
        self.assertIn(f"commit {moved[:12]}", err)
        self.assertIn("README.md (index)", err)
        self.assertIn("README.md (other bytes)", err)
        self.assertEqual(self.state(), before)

    def race_after_compare(self, change, refuses=True):
        """sync-main with change() run right after the first compare (of pinned) passes."""
        self.land({"hooks/x.sh": REAL})

        def patches(mod):
            real, calls = mod.compare, []

            def racing(*a, **k):
                out = real(*a, **k)
                calls.append(1)
                if len(calls) == 1:
                    change()
                return out
            return [mock.patch.object(mod, "compare", racing)]
        rc, out, err = self.sync_in("7", patches=patches)
        if refuses:
            self.assertEqual(rc, 1, out + err)
            self.assertNotIn("verified;", out)  # never a success line over a mix
        return err

    def assert_checkout_is(self, ref):
        """Every file of ref's tree on disk holds its blob's bytes, and the index is ref's."""
        names = self.git("ls-tree", "-r", "-z", "--name-only", ref).split("\0")
        for name in filter(None, names):
            want = subprocess.run(["git", "cat-file", "blob", f"{ref}:{name}"], cwd=self.main,
                                  env=self.env, check=True, capture_output=True).stdout
            with open(os.path.join(self.main, name), "rb") as f:
                self.assertEqual(f.read(), want, name)
        self.assertEqual(self.git("ls-files", "-s"),
                         self.git("ls-tree", "-r", "--full-tree", ref).replace(" blob ", " ")
                         .replace("\t", " 0\t"))

    def test_a_file_changed_after_the_compare_refuses(self):
        path = os.path.join(self.main, "README.md")
        err = self.race_after_compare(lambda: self.write(path, "planted\n"))
        self.assertIn("README.md", err)
        self.assertIn("meanwhile", err)

    def test_an_index_changed_after_the_compare_never_reaches_the_checkout(self):
        # The checkout's index lives in the lane-writable common dir. sync-main checks out
        # through an index of its own and installs that one, so a forged entry is dropped.
        self.race_after_compare(lambda: self.git(
            "update-index", "--cacheinfo", f"100644,{self.evil_blob()},README.md"),
            refuses=False)
        self.assert_checkout_is("lead")

    def test_an_index_only_attributes_file_never_converts_the_checkout(self):
        # Checkout reads .gitattributes from the index too, and a two-tree read-tree keeps an
        # entry in neither tree: one planted in the checkout's index after the compare (its blob
        # in the store through the lead branch's history) would turn every LF into CRLF.
        self.commit(".gitattributes", "* text eol=crlf\n")
        attrs = self.blob("lead", ".gitattributes")
        self.git("rm", "-q", ".gitattributes")
        self.git("commit", "-q", "-m", "drop .gitattributes")
        self.race_after_compare(lambda: self.git(
            "update-index", "--add", "--cacheinfo", f"100644,{attrs},.gitattributes"),
            refuses=False)
        self.assert_checkout_is("lead")

    def test_an_overwritten_lead_side_object_fails_the_fetch(self):
        # STATUS.md's blob is only on the lead's branch, so it reaches the store through the
        # file:// fetch from the shared repo, where index-pack hashes what arrives.
        blob = self.blob("lead", "STATUS.md")
        self.land({"hooks/x.sh": REAL})
        path = os.path.join(self.common, "objects", blob[:2], blob[2:])
        os.chmod(path, 0o644)
        with open(path, "wb") as f:
            f.write(zlib.compress(b"blob %d\0" % len(EVIL) + EVIL.encode()))
        before = self.state()
        rc, out, err = self.sync_in("7", patches=lambda mod: [
            mock.patch.object(mod.lanelib, "git_tamper", return_value=[])])
        self.assertEqual(rc, 1, out + err)
        self.assertIn("the fetch of lead", err)
        self.assertEqual(self.state(), before)

    def test_each_tripwire_finding_refuses(self):
        self.land({"hooks/x.sh": REAL})
        for rel, text in (("objects/info/alternates", "/elsewhere/objects\n"),
                          ("info/grafts", ""), ("shallow", ""), ("commondir", ".\n")):
            with self.subTest(rel):
                path = os.path.join(self.common, rel)
                self.write(path, text)
                try:
                    self.refuses_unchanged(rel)
                finally:
                    os.unlink(path)

    # --- fail-closed inputs ------------------------------------------------------------------

    def refuses_unchanged(self, needle, env=None):
        before = self.state()
        p = self.sync("7", env=env)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn(needle, p.stderr)
        self.assertEqual(self.state(), before)

    def test_gh_failing_refuses(self):
        self.land({"hooks/x.sh": REAL})
        del self.env["FAKE_GH_OUT"]
        self.refuses_unchanged("gh")

    def test_an_open_pr_refuses(self):
        proven = self.land({"hooks/x.sh": REAL})
        self.gh_says({"state": "OPEN", "mergeCommit": {"oid": proven}, "baseRefName": "main"})
        self.refuses_unchanged("OPEN")

    def test_malformed_json_refuses(self):
        self.land({"hooks/x.sh": REAL})
        for bad in ("{", "[]", '{"state": "MERGED"}', '{"state": "MERGED", "mergeCommit": null,'
                    ' "baseRefName": "main"}'):
            with self.subTest(bad=bad):
                self.gh_says(bad)
                self.refuses_unchanged("gh")

    def test_a_missing_or_short_oid_refuses(self):
        proven = self.land({"hooks/x.sh": REAL})
        for commit in ({}, {"oid": proven[:12]}, {"oid": proven.upper()}):
            with self.subTest(commit=commit):
                self.gh_says({"state": "MERGED", "mergeCommit": commit, "baseRefName": "main"})
                self.refuses_unchanged("gh")

    def test_another_base_refuses(self):
        proven = self.land({"hooks/x.sh": REAL})
        self.merged(proven, base="dev")
        self.refuses_unchanged("dev")

    def test_an_oid_not_on_the_base_refuses(self):
        self.land({"hooks/x.sh": REAL})
        # A commit pushed to the remote, and in the shared repo, but never merged to main.
        side = self.git("commit-tree", "-m", "side", "pr7^{tree}", "-p", "pr7").strip()
        self.git("push", "-q", "origin", f"{side}:refs/heads/side")
        self.merged(side)
        self.refuses_unchanged("not on")
        self.merged("0" * 40)
        self.refuses_unchanged("not on")

    def test_an_unreachable_remote_refuses(self):
        self.land({"hooks/x.sh": REAL})
        self.git("remote", "set-url", "origin", os.path.join(self.tmp, "gone.git"))
        self.refuses_unchanged("fetch")

    def test_the_global_credential_helper_reaches_the_store_fetch(self):
        # A private https remote: the store's fetch runs with no global config but its
        # credential.* keys (Hayden's pick, 2026-11-03). The remote here is http with a Basic
        # credential only the helper gives (_http_remote; git's GnuTLS reads no planted CA).
        remote = Remote(self.tmp)
        self.addCleanup(remote.close)
        self.env.update(no_proxy="127.0.0.1", NO_PROXY="127.0.0.1")
        log = os.path.join(self.tmp, "helper.log")
        self.write(os.path.join(self.home, ".gitconfig"),
                   f"[credential \"{remote.url}\"]\n\thelper = \"{helper_script(log)}\"\n")
        proven = self.land({"hooks/x.sh": REAL})
        self.git("remote", "set-url", "origin", f"{remote.url}/origin.git")
        authorized = remote.authorized

        def patches(mod):
            real = mod.sync_env

            def sync_env(*a, **k):
                env = real(*a, **k)
                env["GIT_ALLOW_PROTOCOL"] += ":http"
                return env
            return [mock.patch.object(mod, "sync_env", sync_env),
                    mock.patch.object(mod, "credential_config",
                                      without_system_helpers(mod.credential_config))]
        rc, out, err = self.sync_in("7", patches=patches)
        self.assertEqual(rc, 0, out + err)
        self.assertGreater(remote.authorized, authorized)
        self.assertEqual(self.parents()[1], proven)

    def test_a_sandboxed_run_refuses(self):
        self.land({"hooks/x.sh": REAL})
        self.refuses_unchanged("sandbox", env={"_LANE_TEST_SANDBOXED": "1"})
        self.assertFalse(os.path.exists(self.verified))

    def test_missing_rules_refuse_before_any_store(self):
        self.land({"hooks/x.sh": REAL})
        for data in ({}, {"permissions": RULES["permissions"]},
                     {"sandbox": RULES["sandbox"]}, "not json"):
            with self.subTest(data=data):
                if isinstance(data, str):
                    self.write(os.path.join(self.home, ".claude", "settings.json"), data)
                else:
                    self.settings(data)
                self.refuses_unchanged("settings.json")
                self.assertFalse(os.path.exists(self.verified))

    def test_a_state_dir_outside_home_refuses(self):
        mod = load_lane_script()
        elsewhere = os.path.join(self.tmp, "elsewhere")
        with mock.patch.dict(os.environ, dict(self.env, XDG_STATE_HOME=elsewhere), clear=True):
            with self.assertRaises(mod.LaneError) as cm:
                with mod.store_guard("main"):
                    pass
        self.assertIn(".local/state/dotclaude", str(cm.exception))
        self.assertFalse(os.path.exists(elsewhere))

    def test_per_worktree_config_refuses_in_lead_mode(self):
        self.land({"hooks/x.sh": REAL})
        self.git("config", "extensions.worktreeConfig", "true")
        self.git("config", "--worktree", "filter.x.smudge", "touch planted")
        self.refuses_unchanged("extensions.worktreeConfig")
        self.assertFalse(os.path.exists(os.path.join(self.main, "planted")))
        self.assertFalse(os.path.exists(self.verified))

    def guard(self, name="main"):
        mod = load_lane_script()
        with mock.patch.dict(os.environ, self.env, clear=True):
            with self.assertRaises(mod.LaneError) as cm:
                with mod.store_guard(name):
                    pass
        return str(cm.exception)

    def test_a_link_or_file_at_the_stores_dir_refuses(self):
        os.makedirs(os.path.dirname(self.verified), exist_ok=True)
        outside = os.path.join(self.tmp, "outside")
        os.makedirs(outside)
        os.symlink(outside, self.verified)
        self.assertIn(self.verified, self.guard())
        self.assertEqual(os.listdir(outside), [])  # no .lock, no store through the link
        os.unlink(self.verified)
        self.write(self.verified, "")
        self.assertIn(self.verified, self.guard())
        os.unlink(self.verified)
        os.makedirs(self.verified)
        os.symlink(outside, os.path.join(self.verified, "main.git"))
        self.assertIn("main.git", self.guard())
        self.assertEqual(os.listdir(outside), [])

    def test_a_store_changed_before_the_checkout_refuses(self):
        # The checkout reads the store as its common dir: a filter's smudge in its config runs on
        # what is checked out, and its info/attributes picks the files. A writer into the stores'
        # dir (DA12) changes either after the store is made: the checkout must refuse untouched.
        self.land({"hooks/x.sh": REAL})
        planted = os.path.join(self.tmp, "planted")
        store = os.path.join(self.verified, "main.git")
        smudge = f'[filter "x"]\n\tsmudge = "touch {planted}; cat"\n'
        for name, files in (("config", {"config": smudge}),
                            ("attributes", {"info/attributes": "* filter=x\n"}),
                            ("both", {"config": smudge, "info/attributes": "* filter=x\n"})):
            with self.subTest(name):
                def patches(mod):
                    real = mod.publish

                    def tamper(*a, **k):
                        out = real(*a, **k)
                        for rel, text in files.items():
                            os.makedirs(os.path.dirname(os.path.join(store, rel)), exist_ok=True)
                            with open(os.path.join(store, rel), "a") as f:
                                f.write(text)
                        return out
                    return [mock.patch.object(mod, "publish", tamper)]
                head = self.git("rev-parse", "refs/heads/lead").strip()
                files_before = self.state()[2]
                rc, out, err = self.sync_in("7", patches=patches)
                self.assertEqual(rc, 1, out + err)
                self.assertIn("changed since this run made it", err)
                self.assertNotIn("verified;", out)
                self.assertFalse(os.path.exists(planted))
                self.assertEqual(self.git("rev-parse", "refs/heads/lead").strip(), head)
                self.assertEqual(self.state()[2], files_before)

    def test_an_index_that_cant_be_replaced_says_where_the_checkout_stands(self):
        # A dir at <common>/index: the files have moved to the merge, but the rename over the
        # index fails before the branch moves. The refusal says so and what to do.
        self.land({"hooks/x.sh": REAL})
        head = self.git("rev-parse", "refs/heads/lead").strip()
        index = os.path.join(self.common, "index")

        def patches(mod):
            real = mod.publish

            def block(*a, **k):
                out = real(*a, **k)
                os.unlink(index)
                os.mkdir(index)
                os.mkdir(os.path.join(index, "x"))
                return out
            return [mock.patch.object(mod, "publish", block)]
        try:
            rc, out, err = self.sync_in("7", patches=patches)
        finally:
            shutil.rmtree(index, ignore_errors=True)
        self.assertEqual(rc, 1, out + err)
        self.assertNotIn("verified;", out)
        self.assertIn(f"still at {head[:12]}", err)
        self.assertIn(f"{self.common}/index", err)
        self.assertEqual(self.git("rev-parse", "refs/heads/lead").strip(), head)
        with open(os.path.join(self.main, "hooks", "x.sh")) as f:
            self.assertEqual(f.read(), REAL)
        # The step it names puts the branch and the index at the merge, the files untouched.
        merge = re.search(r"`git reset ([0-9a-f]{40})`", err)
        self.assertTrue(merge, err)
        self.git("reset", "-q", merge[1])
        self.assertEqual(self.parents("lead"), [head, self.git("rev-parse", "main").strip()])
        self.assert_checkout_is("lead")
        self.assertEqual(self.git("status", "--porcelain", "--untracked-files=no"), "")

    def test_a_link_swapped_in_at_an_ancestor_is_never_followed(self):
        # After the stores' dir is opened, ~/.local/state becomes a link to a copy elsewhere (a
        # sandbox that can write the home dir, DA12): no later step may write the store there.
        self.land({"hooks/x.sh": REAL})
        state = os.path.join(self.home, ".local", "state")
        elsewhere = os.path.join(self.tmp, "elsewhere")
        copied = os.path.join(elsewhere, "dotclaude", "verified", "main.git")

        def patches(mod):
            real = mod.fresh_store

            def swap(*a, **k):
                out = real(*a, **k)
                shutil.copytree(state, elsewhere, symlinks=True)
                os.rename(state, state + ".aside")
                os.symlink(elsewhere, state)
                return out
            return [mock.patch.object(mod, "fresh_store", swap)]
        before = self.state()
        rc, out, err = self.sync_in("7", patches=patches)
        self.assertEqual(rc, 1, out + err)
        self.assertIn("no longer leads", err)
        self.assertNotIn("verified;", out)
        self.assertEqual(os.listdir(os.path.join(copied, "refs", "heads")), [])
        self.assertFalse(any(os.scandir(os.path.join(copied, "objects", "pack"))))
        os.unlink(state)
        os.rename(state + ".aside", state)
        self.assertEqual(self.state(), before)

    # --- only the main checkout, only with a PR number ----------------------------------------

    def test_a_bare_sync_main_refuses_everywhere(self):
        self.lane("new", "chart-fix")
        lane = self.lane_path("chart-fix")
        self.land({"hooks/x.sh": REAL})
        for cwd in (self.main, lane):
            before = self.state(cwd)
            p = self.sync(cwd=cwd)
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            self.assertIn("reinstall from main", p.stderr)
            self.assertEqual(self.state(cwd), before)
        # `lane new` made the stores' dir (its own store, LR7); sync-main made no store there.
        self.assertFalse(os.path.exists(os.path.join(self.verified, "main.git")))

    def test_a_lane_worktree_refuses_a_pr_number(self):
        self.lane("new", "chart-fix")
        lane = self.lane_path("chart-fix")
        self.land({"hooks/x.sh": REAL})
        before = self.state(lane)
        p = self.sync("7", cwd=lane)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("main checkout", p.stderr)
        self.assertIn("reinstall from main", p.stderr)
        self.assertEqual(self.state(lane), before)

    def test_a_lane_record_naming_the_main_checkout_changes_nothing(self):
        # LR1: a lane record whose path is the main checkout is left out when records load, so
        # the main checkout stays main and sync-main runs the lead's checks as usual.
        self.lane("new", "chart-fix")
        rec = os.path.join(self.common, "lanes", "chart-fix", "lane.json")
        data = self.lane_json("chart-fix")
        data["path"] = self.main
        self.write(rec, json.dumps(data))
        self.land({"hooks/x.sh": REAL})
        before = self.state()
        p = self.sync()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(self.state(), before)
        p = self.sync("7")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("verified;", p.stdout)
        with open(os.path.join(self.main, "hooks", "x.sh")) as f:
            self.assertEqual(f.read(), REAL)


class CommitGraphOff(unittest.TestCase):
    """git takes a commit's parents from objects/info/commit-graph when there is one, and any
    lane can write that file (it exists legitimately, so the tripwire can't flag it). sync_env
    and harden_git_env turn the graph off: a planted parent never answers an ancestry check."""

    def setUp(self):
        self.tmp = os.path.realpath(__import__("tempfile").mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.env = {"HOME": self.tmp, "PATH": os.environ["PATH"], "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
        self.work = os.path.join(self.tmp, "repo")
        self.git("init", "-q", "-b", "main", self.work, cwd=self.tmp)
        self.common = os.path.join(self.work, ".git")
        # Dated in order, so the side commit's generation never rules it out as an ancestor.
        self.commit("a", 1000)
        self.git("branch", "side")
        self.git("checkout", "-q", "side")
        self.side = self.commit("s", 2000)
        self.git("checkout", "-q", "main")
        mid = self.commit("b", 3000)
        self.tip = self.commit("c", 4000)
        # The tip named on the command line parses from its object; its parent from the graph.
        self.plant_parent(mid, self.side)

    def git(self, *args, cwd=None, env=None):
        return subprocess.run(["git", *args], cwd=cwd or self.work, env=env or self.env,
                              check=True, capture_output=True, text=True).stdout

    def commit(self, msg, when):
        date = f"{1_600_000_000 + when} +0000"
        self.git("commit", "-q", "--allow-empty", "-m", msg,
                 env=dict(self.env, GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date))
        return self.git("rev-parse", "HEAD").strip()

    def plant_parent(self, child, parent):
        """A commit-graph in which child's first parent is parent."""
        self.git("commit-graph", "write", "--reachable")
        path = os.path.join(self.common, "objects", "info", "commit-graph")
        with open(path, "rb") as f:
            data = bytearray(f.read())
        chunks = {bytes(data[8 + 12 * i:12 + 12 * i]):
                  int.from_bytes(data[12 + 12 * i:20 + 12 * i], "big") for i in range(data[6])}
        n = int.from_bytes(data[chunks[b"OIDF"] + 255 * 4:chunks[b"OIDF"] + 256 * 4], "big")
        oids = [bytes(data[chunks[b"OIDL"] + 20 * i:chunks[b"OIDL"] + 20 * i + 20]).hex()
                for i in range(n)]
        at = chunks[b"CDAT"] + 36 * oids.index(child) + 20
        data[at:at + 4] = oids.index(parent).to_bytes(4, "big")
        os.chmod(path, 0o644)
        with open(path, "wb") as f:
            f.write(data)

    def ancestor(self, env):
        full = dict(self.env, **env)
        return subprocess.run(["git", "merge-base", "--is-ancestor", self.side, self.tip],
                              cwd=self.work, env=full, capture_output=True).returncode

    def test_a_planted_parent_fools_plain_git(self):
        self.assertEqual(self.ancestor({}), 0)  # the control: the graph is read

    def test_sync_env_never_reads_the_graph(self):
        mod = load_lane_script()
        env = mod.sync_env(self.common)
        keys = {env[k]: env[k.replace("KEY", "VALUE")] for k in env
                if k.startswith("GIT_CONFIG_KEY_")}
        self.assertEqual(keys.get("core.commitGraph"), "false")
        self.assertEqual(self.ancestor(env), 1)

    def test_harden_git_env_never_reads_the_graph(self):
        mod = load_lane_script()
        with mock.patch.dict(os.environ, self.env, clear=True):
            mod.harden_git_env(mock.Mock(common_dir=self.common))
            env = dict(os.environ)
        self.assertIn("'core.commitGraph'='false'", env["GIT_CONFIG_PARAMETERS"])
        self.assertEqual(self.ancestor(env), 1)


class NoAutoMaintenance(CommitGraphOff):
    """LR3: no git sync-main or `done`/`park` runs may start `gc --auto`, whose `worktree prune`
    deletes through a link planted under <common>/worktrees/. sync_env and harden_git_env turn
    gc.auto and maintenance.auto off, whatever the user's config holds."""

    def read(self, key, env):
        return subprocess.run(["git", "config", "--get", key], cwd=self.work,
                              env=dict(self.env, **env), capture_output=True,
                              text=True).stdout.strip()

    def test_sync_env_turns_auto_maintenance_off(self):
        self.git("config", "gc.auto", "1")
        self.git("config", "maintenance.auto", "true")
        env = load_lane_script().sync_env(self.common)
        self.assertEqual(int(env["GIT_CONFIG_COUNT"]),
                         sum(k.startswith("GIT_CONFIG_KEY_") for k in env))
        self.assertEqual(self.read("gc.auto", env), "0")
        self.assertEqual(self.read("maintenance.auto", env), "false")

    def test_sync_env_never_waits_on_a_lock(self):
        self.git("config", "core.filesRefLockTimeout", "-1")
        self.git("config", "core.packedRefsTimeout", "-1")
        env = load_lane_script().sync_env(self.common)
        self.assertEqual(self.read("core.filesRefLockTimeout", env), "0")
        self.assertEqual(self.read("core.packedRefsTimeout", env), "0")

    def test_harden_git_env_turns_auto_maintenance_off(self):
        self.git("config", "gc.auto", "1")
        mod = load_lane_script()
        with mock.patch.dict(os.environ, self.env, clear=True):
            mod.harden_git_env(mock.Mock(common_dir=self.common))
            env = dict(os.environ)
        self.assertEqual(self.read("gc.auto", env), "0")
        self.assertEqual(self.read("maintenance.auto", env), "false")

    def test_harden_git_env_never_waits_on_a_lock(self):
        self.git("config", "core.filesRefLockTimeout", "-1")
        self.git("config", "core.packedRefsTimeout", "-1")
        mod = load_lane_script()
        with mock.patch.dict(os.environ, self.env, clear=True):
            mod.harden_git_env(mock.Mock(common_dir=self.common))
            env = dict(os.environ)
        self.assertEqual(self.read("core.filesRefLockTimeout", env), "0")
        self.assertEqual(self.read("core.packedRefsTimeout", env), "0")


if __name__ == "__main__":
    unittest.main()
