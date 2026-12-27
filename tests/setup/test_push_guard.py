"""hooks/push_guard.py and its shim: the standing OK to push the lead branch, or a shared lane's
own branch, holds only for the plain pushes the guard checks; every other push from those places
asks, and a private denylist hit in a public repo's pushed range is refused.

Every denylist word here is invented (WORD); the state dir and the index are patched in process,
and GitHub's answer on public or private is a patched function, so no test reads a real list or
calls gh."""
import contextlib
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOKS = os.path.join(REPO, "hooks")
MODULE = os.path.join(HOOKS, "push_guard.py")
SHIM = os.path.join(HOOKS, "push-guard.sh")
LANELIB = os.path.join(REPO, "skills", "lanes", "scripts", "lanelib.py")
WORD = "Zorblaxine"  # an invented entry

GIT_ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
GIT_ENV.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_NAME="t",
               GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@example.invalid")


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


P = load(MODULE, "push_guard")
REAL_GITHUB_PRIVATE = getattr(P, "github_private", None)


def made_up_time():
    """For a test that takes made-up seconds off the event's time (P._END). On a Mac only those
    count: under a throwaway home Apple's git takes about 65 ms a call in the sandbox, and the real
    calls alone would use the time up."""
    if sys.platform != "darwin":
        return contextlib.nullcontext()
    now = time.monotonic()
    return mock.patch.object(P, "time", types.SimpleNamespace(monotonic=lambda: now))


def git(*args, cwd):
    p = subprocess.run(["git", *args], cwd=cwd, env=GIT_ENV, capture_output=True, text=True)
    if p.returncode:
        raise AssertionError(f"git {' '.join(args)}: {p.stderr}")
    return p.stdout.strip()


class Base(unittest.TestCase):
    """A main checkout (`main`) cloned from a bare origin, the lanes config opting it in, a lane
    feat on branch lane/feat (shared), a lane feat-x on branch feat/x (not shared), and the lead
    branch chore/lead holding one STATUS.md commit that names it."""

    lane_ids = ("feat", "feat-x")

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="push-guard-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.state = os.path.join(self.tmp, "state")
        self.index = os.path.join(self.tmp, "gh-denylists")
        self.protected = os.path.join(self.tmp, "protected-branches")
        origin = os.path.join(self.tmp, "origin.git")
        git("init", "-q", "--bare", "-b", "main", origin, cwd=self.tmp)
        self.main = os.path.join(self.tmp, "repo")
        git("init", "-q", "-b", "main", self.main, cwd=self.tmp)
        self.write("README.md", "hello\n")
        self.write("STATUS.md", "# Status\n")
        self.commit("first")
        git("remote", "add", "origin", origin, cwd=self.main)
        git("push", "-q", "origin", "main", cwd=self.main)
        git("fetch", "-q", "origin", cwd=self.main)
        git("remote", "set-head", "origin", "main", cwd=self.main)
        self.common = os.path.realpath(os.path.join(self.main, ".git"))
        self.lanes = {}
        for lane_id, branch in zip(self.lane_ids, ("lane/feat", "feat/x")):
            self.add_lane(lane_id, branch)
        git("switch", "-q", "-c", "chore/lead", cwd=self.main)
        self.write("STATUS.md", "# Status\n\nLead branch: `chore/lead` (the lead's notes)\n")
        self.commit("STATUS: lead notes")
        self.opt_in(True)
        G = P.publish_check()
        self.private = False
        for patch in (mock.patch.object(P, "STATE", self.state),
                      mock.patch.object(P, "github_private", lambda *a: self.private),
                      mock.patch.object(P.excluded_guard(), "PROTECTED_LIST", self.protected),
                      mock.patch.object(G, "INDEX", self.index)):
            patch.start()
            self.addCleanup(patch.stop)
        G._LISTS.clear()
        self.addCleanup(G._LISTS.clear)
        # the guard's config read sees system and global config, as the push does: keep the
        # runner's own out (a global push.followTags or pushInsteadOf would fail every case)
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(self.home)
        for patch in (mock.patch.dict(os.environ, {"HOME": self.home, "XDG_CONFIG_HOME":
                                                   os.path.join(self.home, ".config")}),
                      mock.patch.object(P, "SYSTEM_CONFIG", False)):
            patch.start()
            self.addCleanup(patch.stop)

    # --- fixture helpers ---

    def write(self, name, text, cwd=None):
        path = os.path.join(cwd or self.main, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def commit(self, message, cwd=None):
        git("add", "-A", cwd=cwd or self.main)
        git("commit", "-q", "-m", message, cwd=cwd or self.main)
        return git("rev-parse", "HEAD", cwd=cwd or self.main)

    def commit_as(self, author="t@example.invalid", committer="t@example.invalid", cwd=None):
        env = dict(GIT_ENV, GIT_AUTHOR_EMAIL=author, GIT_COMMITTER_EMAIL=committer)
        subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "work"],
                       cwd=cwd or self.lane, env=env, check=True)
        return git("rev-parse", "HEAD", cwd=cwd or self.lane)

    def add_lane(self, lane_id, branch):
        path = os.path.join(self.tmp, "repo-lanes", lane_id)
        git("worktree", "add", "-q", "-b", branch, path, "main", cwd=self.main)
        rec = os.path.join(self.common, "lanes", lane_id)
        os.makedirs(rec, exist_ok=True)
        with open(os.path.join(rec, "lane.json"), "w", encoding="utf-8") as f:
            json.dump({"id": lane_id, "path": os.path.realpath(path), "branch": branch}, f)
        self.lanes[lane_id] = os.path.realpath(path)

    def config_path(self):
        key = hashlib.sha256(self.common.encode()).hexdigest()[:12]
        return os.path.join(self.state, "lanes", f"repo-{key}.toml")

    def opt_in(self, on):
        os.makedirs(os.path.join(self.state, "lanes"), exist_ok=True)
        with open(self.config_path(), "w", encoding="utf-8") as f:
            f.write("# lanes config, written by `lane init`; flat keys only.\n"
                    f'root = "{self.tmp}/repo-lanes"\n'
                    + (f"push-ok = {'true' if on else 'false'}\n" if on is not None else ""))

    def flag_private_fix(self, lane_id):
        d = self.config_path().removesuffix(".toml") + ".private-fix"
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, lane_id + ".json"), "w", encoding="utf-8") as f:
            json.dump({"id": lane_id}, f)

    def lists(self, *entries):
        lst = os.path.join(self.tmp, "list")
        with open(lst, "w", encoding="utf-8") as f:
            f.write("# a list\n" + "".join(e + "\n" for e in entries))
        with open(self.index, "w", encoding="utf-8") as f:
            f.write(lst + "\n")

    def scan_only(self):
        """Leaves out the prompt every push to a repo that isn't private gets, so "none" says
        that the scan found nothing."""
        patch = mock.patch.object(P, "goes_public", lambda *a: "")
        patch.start()
        self.addCleanup(patch.stop)

    def verdict(self, command, cwd=None):
        return P.classify({"tool_name": "Bash", "tool_input": {"command": command},
                           "cwd": cwd or self.lanes["feat"]})

    def assertKind(self, kind, command, cwd=None):
        got, reason = self.verdict(command, cwd)
        self.assertEqual(got, kind, f"{command!r} from {cwd}: {reason}")
        return reason


class LanePushes(Base):
    def test_own_branch_in_its_plain_spellings_passes(self):
        for c in ("git push origin lane/feat", "git push origin lane/feat:lane/feat",
                  "git push origin lane/feat:refs/heads/lane/feat"):
            self.assertKind("pass", c)

    def test_every_other_spelling_asks(self):
        lane = self.lanes["feat"]
        git("tag", "v1", cwd=lane)
        for c in ("git push origin main", "git push origin master",
                  "git push origin HEAD:refs/heads/main", "git push origin HEAD",
                  "git push origin lane/feat:refs/heads/main", "git push origin lane/feat:main",
                  "git push origin refs/heads/lane/feat:refs/heads/other",
                  "git push origin lane/feat:other", "git push origin feat/x",
                  "git push origin +lane/feat", "git push --force origin lane/feat",
                  "git push origin lane/feat --force",
                  "git push origin lane/feat:refs/heads/lane/feat "
                  "--force-with-lease=refs/heads/lane/feat:abcdef1",
                  "git push --all origin", "git push --mirror origin", "git push --tags origin",
                  "git push origin lane/feat --tags", "git push origin v1",
                  "git push origin refs/tags/v1", "git push origin lane/feat:refs/tags/lane/feat",
                  "git push origin :lane/feat", "git push origin --delete lane/feat",
                  "git push -u origin lane/feat", "git push origin lane/feat -u",
                  "git push --dry-run origin lane/feat", "git -C . push origin lane/feat",
                  "git -c push.default=matching push origin lane/feat",
                  "git push upstream lane/feat", "git push origin lane/feat feat/x",
                  "git push --repo=origin lane/feat", "git push origin", "git push",
                  "cd . && git push origin lane/feat", "git push origin lane/feat; true",
                  "git push origin lane/feat > out.txt", "FOO=1 git push origin lane/feat",
                  "echo $(git push origin lane/feat)", "git push origin 'lane/feat'",
                  "git push origin feat/p?", "git push origin @"):
            self.assertKind("ask", c)

    def test_a_flagged_lane_asks_even_when_it_isnt_shared(self):
        # `lane new <id> --private-fix` names the branch <id> by default: the flag still asks
        # for each push, as CLAUDE.md promises, shared lane or not
        self.add_lane("fix", "fix")
        self.flag_private_fix("fix")
        for c in ("git push origin fix", "git push origin lane/fix"):
            reason = self.assertKind("ask", c, cwd=self.lanes["fix"])
            self.assertIn("fixes a private finding", reason)
        self.flag_private_fix("feat-x")
        self.assertKind("ask", "git push origin feat/x", cwd=self.lanes["feat-x"])

    def test_a_flagged_lane_asks_from_a_checkout_inside_it(self):
        # `lane next` builds <lane>/.lane-next/tree, a checkout whose top isn't the lane's: it
        # belongs to the lane, so the flag asks there too; no standing OK comes from it
        self.add_lane("fix", "lane/fix")
        inner = os.path.join(self.lanes["fix"], ".lane-next", "tree")
        git("worktree", "add", "-q", "-b", "next/fix", inner, "main", cwd=self.main)
        self.assertKind("none", "git push origin next/fix", cwd=inner)
        self.flag_private_fix("fix")
        for c in ("git push origin next/fix", "git push origin lane/fix"):
            self.assertIn("fixes a private finding", self.assertKind("ask", c, cwd=inner))

    def flagged_fix_with_work(self):
        """Lane fix on lane/fix with one commit origin lacks, flagged; a worktree no lane owns,
        on branch side at the same commit."""
        self.add_lane("fix", "lane/fix")
        self.write("fix.md", "work\n", cwd=self.lanes["fix"])
        self.commit("fix work", cwd=self.lanes["fix"])
        stray = os.path.join(self.tmp, "stray")
        git("worktree", "add", "-q", "-b", "side", stray, "lane/fix", cwd=self.main)
        return stray

    def test_every_push_asks_from_anywhere_while_a_flag_stands(self):
        # while any lane is flagged, every push from the repo asks, whatever it sends
        stray = self.flagged_fix_with_work()
        git("branch", "copy", "lane/fix", cwd=self.main)
        cases = ((self.lanes["feat-x"], "git push origin lane/fix"),
                 (stray, "git push origin heads/lane/fix"), (stray, "git push origin side"),
                 (stray, "git push origin HEAD"), (self.lanes["feat-x"], "git push origin copy"),
                 (self.lanes["feat"], "git push origin copy"), (self.main, "git push origin copy"))
        for cwd, c in cases:
            # unflagged: silent outside the standing-OK places, asks inside them
            self.assertKind("ask" if cwd in (self.lanes["feat"], self.main) else "none", c,
                            cwd=cwd)
        self.flag_private_fix("fix")
        for cwd, c in cases:
            self.assertIn("fixes a private finding", self.assertKind("ask", c, cwd=cwd), (cwd, c))
        for cwd, c in ((self.lanes["feat-x"], "git push origin feat/x"),
                       (self.main, "git push origin chore/lead"),
                       (self.lanes["feat"], "git push origin lane/feat")):
            self.assertIn("fixes a private finding", self.assertKind("ask", c, cwd=cwd), (cwd, c))
        # `lane done` removes the flag: the standing OKs and silence come back
        os.remove(P.private_fix_path(self.common, "fix"))
        self.assertKind("pass", "git push origin lane/feat", cwd=self.lanes["feat"])
        self.assertKind("none", "git push origin feat/x", cwd=self.lanes["feat-x"])
        self.private = True
        self.assertKind("pass", "git push origin chore/lead", cwd=self.main)

    def test_a_flagged_lanes_work_asks_after_a_rename_or_a_switch(self):
        # a renamed or switched flagged lane: every push still asks (no work lookups)
        self.flagged_fix_with_work()
        lane = self.lanes["fix"]
        self.flag_private_fix("fix")
        git("branch", "-m", "lane/fix", "wip", cwd=lane)
        self.assertIn("fixes a private finding", self.assertKind("ask", "git push origin wip",
                                                 cwd=self.lanes["feat-x"]))
        git("switch", "-q", "-c", "other", cwd=lane)
        self.write("more.md", "more\n", cwd=lane)
        self.commit("more", cwd=lane)
        git("branch", "-D", "-q", "wip", cwd=lane)
        self.assertIn("fixes a private finding", self.assertKind("ask", "git push origin other",
                                                 cwd=self.lanes["feat-x"]))

    def test_a_branch_named_like_a_pseudo_ref_is_judged_by_what_push_sends(self):
        # push sends refs/heads/ORIG_HEAD; rev-parse alone reads the ORIG_HEAD pseudo-ref
        stray = self.flagged_fix_with_work()
        git("branch", "ORIG_HEAD", "lane/fix", cwd=stray)
        git("update-ref", "--no-deref", "ORIG_HEAD", "main", cwd=stray)
        self.flag_private_fix("fix")
        self.assertIn("fixes a private finding",
                      self.assertKind("ask", "git push origin ORIG_HEAD", cwd=stray))

    def test_even_published_commits_ask_while_a_flag_stands(self):
        # no commit lookups: a push that sends nothing new asks too
        stray = self.flagged_fix_with_work()
        git("push", "-q", "origin", "lane/fix", cwd=self.main)
        git("fetch", "-q", "origin", cwd=self.main)
        self.flag_private_fix("fix")
        self.assertIn("fixes a private finding",
                      self.assertKind("ask", "git push origin side", cwd=stray))

    def test_a_push_from_inside_a_git_dir_asks_while_a_flag_stands(self):
        # git pushes from the git dir too, where --show-toplevel fails: the flag still asks
        for cwd in (os.path.join(self.main, ".git"),
                    os.path.join(self.common, "worktrees", "feat-x")):
            self.assertKind("none", "git push origin feat/x", cwd=cwd)
        self.flag_private_fix("fix")
        for cwd in (os.path.join(self.main, ".git"),
                    os.path.join(self.common, "worktrees", "feat-x")):
            self.assertIn("fixes a private finding",
                          self.assertKind("ask", "git push origin feat/x", cwd=cwd))

    def test_every_flag_dir_entry_named_like_a_flag_counts(self):
        d = self.config_path().removesuffix(".toml") + ".private-fix"
        os.makedirs(d)
        with open(os.path.join(d, "notes.txt"), "w") as f:
            f.write("x")
        self.assertKind("none", "git push origin feat/x", cwd=self.lanes["feat-x"])
        for make in (lambda p: open(p, "w").close(), os.mkdir,
                     lambda p: os.symlink("/nonexistent", p)):
            for name in (".json", "x.json"):
                path = os.path.join(d, name)
                make(path)
                self.assertIn("fixes a private finding",
                              self.assertKind("ask", "git push origin feat/x",
                                              cwd=self.lanes["feat-x"]))
                (os.rmdir if os.path.isdir(path) and not os.path.islink(path)
                 else os.remove)(path)

    def test_a_flag_without_a_readable_lane_asks_for_every_push(self):
        self.flag_private_fix("ghost")  # a flag whose lane record is gone still counts
        reason = self.assertKind("ask", "git push origin feat/x", cwd=self.lanes["feat-x"])
        self.assertIn("ghost", reason)

    def test_an_unresolvable_source_asks_while_a_lane_is_flagged(self):
        self.flagged_fix_with_work()
        self.flag_private_fix("fix")
        self.assertKind("ask", "git push origin nosuch", cwd=self.lanes["feat-x"])

    def test_a_push_the_parser_refuses_asks_while_any_lane_is_flagged(self):
        # a refused parse asks while any lane carries the flag, from every checkout
        self.add_lane("fix", "lane/fix")
        stray = os.path.join(self.tmp, "stray")
        git("worktree", "add", "-q", "--detach", stray, "lane/fix", cwd=self.main)
        refused = ("git push origin lane/fix:refs/heads/lane/fix "
                   "--force-with-lease=refs/heads/lane/fix:abcdef1",
                   "git push origin refs/heads/lane/fix", "git push origin lane/fix feat/x",
                   "git push origin  lane/fix")
        for c in refused:
            for cwd in (self.lanes["feat-x"], stray):
                self.assertKind("none", c, cwd=cwd)
        self.flag_private_fix("fix")
        for c in refused:
            for cwd in (self.lanes["feat-x"], stray, self.lanes["feat"], self.main):
                self.assertKind("ask", c, cwd=cwd)

    def test_a_flagged_lane_that_isnt_shared_asks_for_every_push_form(self):
        self.add_lane("fix", "fix")
        lane = self.lanes["fix"]
        cases = (("git push --force origin fix", None), ("git push origin main", None),
                 ("bash -c 'git push origin fix'", True))
        for c, off in cases:  # a parse refusal, a non-plain push, sandbox-off push text
            event = {"tool_name": "Bash", "tool_input": {"command": c}, "cwd": lane}
            if off:
                event["tool_input"]["dangerouslyDisableSandbox"] = True
            self.assertEqual(P.classify(event)[0], "none", c)
        self.flag_private_fix("fix")
        for c, off in cases:
            event = {"tool_name": "Bash", "tool_input": {"command": c}, "cwd": lane}
            if off:
                event["tool_input"]["dangerouslyDisableSandbox"] = True
            got, reason = P.classify(event)
            self.assertEqual(got, "ask", c)
            self.assertIn("fixes a private finding", reason, c)

    def test_an_unreadable_flag_dir_asks_for_a_lane_that_isnt_shared(self):
        self.add_lane("fix", "fix")
        d = self.config_path().removesuffix(".toml") + ".private-fix"
        with open(d, "w") as f:
            f.write("x")
        self.assertIn("private-fix flags can't be listed",
                      self.assertKind("ask", "git push origin fix", cwd=self.lanes["fix"]))

    def test_a_flagged_lane_asks_even_for_its_own_branch(self):
        self.flag_private_fix("feat")
        reason = self.assertKind("ask", "git push origin lane/feat")
        self.assertIn("fixes a private finding", reason)

    def test_an_unreadable_flag_dir_asks(self):
        d = self.config_path().removesuffix(".toml") + ".private-fix"
        with open(d, "w") as f:  # a file where the dir should be: can't tell, so ask
            f.write("x")
        self.assertKind("ask", "git push origin lane/feat")

    def test_any_lane_on_its_own_lane_branch_counts(self):
        self.add_lane("other", "lane/other")
        self.assertKind("pass", "git push origin lane/other", cwd=self.lanes["other"])

    def test_a_machine_prefix_alone_counts_for_nothing(self):
        # the mac-/pc- id prefix was the rule before lane/<id> branches (Hayden, 2026-12-05)
        self.add_lane("pc-old", "feat/pc")
        self.assertKind("none", "git push origin feat/pc", cwd=self.lanes["pc-old"])

    def test_a_lane_branch_of_another_id_is_no_shared_lane(self):
        self.add_lane("mine", "lane/theirs")
        self.assertKind("none", "git push origin lane/theirs", cwd=self.lanes["mine"])

    def test_a_listed_protected_branch_asks(self):
        with open(self.protected, "w") as f:
            f.write("lane/feat\n")
        self.assertKind("ask", "git push origin lane/feat")

    def test_an_unreadable_protected_list_asks(self):
        os.makedirs(self.protected)
        self.assertKind("ask", "git push origin lane/feat")

    def test_the_remote_default_branch_asks(self):
        lane = self.lanes["feat"]
        head = os.path.join(self.common, "refs", "remotes", "origin", "HEAD")
        with open(head, "w") as f:
            f.write("ref: refs/remotes/origin/lane/feat\n")
        self.assertKind("ask", "git push origin lane/feat", cwd=lane)
        os.remove(head)  # unreadable: can't tell it from the default, so ask
        self.assertKind("ask", "git push origin lane/feat", cwd=lane)

    def test_a_subdir_of_the_lane_counts(self):
        sub = os.path.join(self.lanes["feat"], "sub")
        os.makedirs(sub)
        self.assertKind("pass", "git push origin lane/feat", cwd=sub)

    def test_a_lane_switched_to_another_branch_asks_for_both(self):
        # the standing OK is for lane/<id> only: another branch, even a lane/ one, asks
        lane = self.lanes["feat"]
        for other in ("lane/feat2", "feat/side"):
            git("switch", "-q", "-c", other, cwd=lane)
            self.assertKind("ask", f"git push origin {other}", cwd=lane)
            self.assertKind("ask", "git push origin lane/feat", cwd=lane)

    def test_a_detached_lane_asks(self):
        lane = self.lanes["feat"]
        git("switch", "-q", "--detach", cwd=lane)
        self.assertKind("ask", "git push origin lane/feat", cwd=lane)

    def test_an_unregistered_worktree_is_no_lane(self):
        path = os.path.join(self.tmp, "repo-lanes", "stray")
        git("worktree", "add", "-q", "-b", "feat/stray", path, "main", cwd=self.main)
        self.assertKind("none", "git push origin feat/stray", cwd=path)

    def test_a_record_naming_another_path_is_no_lane(self):
        rec = os.path.join(self.common, "lanes", "feat", "lane.json")
        with open(rec, "w") as f:
            json.dump({"id": "feat", "path": self.main, "branch": "lane/feat"}, f)
        self.assertKind("none", "git push origin lane/feat")


class OutOfScope(Base):
    def test_a_lane_not_on_a_lane_branch_is_left_to_todays_rules(self):
        for c in ("git push origin feat/x", "git push origin main"):
            self.assertKind("none", c, cwd=self.lanes["feat-x"])

    def test_a_repo_not_opted_in_is_left_alone(self):
        for on in (False, None):
            self.opt_in(on)
            self.assertKind("none", "git push origin lane/feat")
            self.assertKind("none", "git push origin main", cwd=self.main)

    def test_a_flag_asks_in_a_repo_not_opted_in(self):
        # the flag means every push from the repo asks, opt-in or not (Hayden's pick,
        # 2026-12-06, review round 20): a flag only an opted-in repo honours is a silent no-op
        self.add_lane("fix", "fix")
        self.flag_private_fix("fix")
        for on in (False, None):
            self.opt_in(on)
            for cwd in (self.main, self.lanes["fix"], self.lanes["feat"]):
                for c in ("git push origin fix", "git push origin lane/feat"):
                    self.assertIn("fixes a private finding", self.assertKind("ask", c, cwd=cwd))
            got = P.classify({"tool_name": "Bash", "cwd": self.main,
                              "tool_input": {"command": 'bash -c "git push origin x"',
                                             "dangerouslyDisableSandbox": True}})
            self.assertEqual(got[0], "ask")
            self.assertIn("fixes a private finding", got[1])
        os.remove(P.private_fix_path(self.common, "fix"))
        self.assertKind("none", "git push origin fix", cwd=self.lanes["fix"])

    def test_a_flag_asks_from_every_checkout_of_a_repo_not_opted_in(self):
        # a git dir, a lane's admin dir and `lane next`'s nested tree: none with a flag-free
        # repo, a private ask once a lane is flagged (review round 21)
        self.opt_in(None)
        self.add_lane("fix", "lane/fix")
        inner = os.path.join(self.lanes["fix"], ".lane-next", "tree")
        git("worktree", "add", "-q", "-b", "next/fix", inner, "main", cwd=self.main)
        dirs = (os.path.join(self.main, ".git"), os.path.join(self.common, "worktrees", "feat-x"),
                inner)
        off = {"command": 'bash -c "git push origin x"', "dangerouslyDisableSandbox": True}
        for cwd in dirs:
            self.assertKind("none", "git push origin feat/x", cwd=cwd)
            self.assertEqual(P.classify({"tool_name": "Bash", "cwd": cwd,
                                         "tool_input": off})[0], "none")
        self.flag_private_fix("fix")
        for cwd in dirs:
            self.assertIn("fixes a private finding",
                          self.assertKind("ask", "git push origin feat/x", cwd=cwd))

    def test_a_state_dir_missing_on_disk_leaves_a_repo_not_opted_in_alone(self):
        # a fresh machine: a known passwd home with no state dir under it yet reads as no
        # opt-in and no flag (review round 22)
        self.opt_in(None)
        with mock.patch.object(P, "STATE", os.path.join(self.tmp, "nosuch")):
            self.assertKind("none", "git push origin feat/x", cwd=self.lanes["feat-x"])

    def test_an_unknown_state_dir_asks_in_any_repo(self):
        # no passwd home: the lane CLI (by $XDG_STATE_HOME or ~) may still have written a flag
        # the guard can't list, so every push asks, opted in or not (review round 21)
        for on in (None, False, True):
            self.opt_in(on)
            with mock.patch.object(P, "STATE", None), \
                    mock.patch.object(P.publish_check(), "passwd_home", lambda: None):
                reason = self.assertKind("ask", "git push origin feat/x",
                                         cwd=self.lanes["feat-x"])
            self.assertIn("state dir is unknown", reason)

    def test_a_config_that_isnt_flat_true_is_off(self):
        with open(self.config_path(), "w") as f:
            f.write('push-ok = "true"\n')
        self.assertKind("none", "git push origin lane/feat")

    def test_outside_a_repo_and_other_commands_get_nothing(self):
        self.assertKind("none", "git push origin lane/feat", cwd=self.tmp)
        for c in ("git status", "ls", "git commit -m push", "lane ls"):
            self.assertKind("none", c)

    def test_judge_gives_no_output_for_a_pass(self):
        self.assertIsNone(P.judge({"tool_name": "Bash", "cwd": self.lanes["feat"],
                                   "tool_input": {"command": "git push origin lane/feat"}}))
        out = P.judge({"tool_name": "Bash", "cwd": self.lanes["feat"],
                       "tool_input": {"command": "git push origin main"}})
        self.assertEqual(out[0], "ask")
        self.assertIsNone(P.judge({"tool_name": "Edit", "tool_input": {}}))


class LeadPushes(Base):
    """The lead branch's standing OK, which holds only in a private repo."""

    def setUp(self):
        super().setUp()
        self.private = True

    def test_a_repo_not_known_to_be_private_asks(self):
        git("remote", "set-url", "origin", "https://github.com/o/r.git", cwd=self.main)
        for self.private in (False, None):
            reason = self.assertKind("ask", "git push origin chore/lead", cwd=self.main)
            self.assertIn("only in a private repo", reason)
            self.assertIn("1 commit of the lead branch chore/lead", reason)

    def test_the_lead_branch_with_status_and_plan_only_passes(self):
        self.assertKind("pass", "git push origin chore/lead", cwd=self.main)
        self.write("PLAN.md", "# Plan\n")
        self.commit("PLAN")
        self.assertKind("pass", "git push origin chore/lead:refs/heads/chore/lead",
                        cwd=self.main)

    def test_a_third_file_asks_and_names_it(self):
        self.write("hooks/x.py", "x = 1\n")
        self.commit("code on the lead branch")
        reason = self.assertKind("ask", "git push origin chore/lead", cwd=self.main)
        self.assertIn("hooks/x.py", reason)

    def test_a_file_committed_then_deleted_asks(self):
        """A swept commit (`commit -a`) undone later still publishes the file."""
        self.write("swept.txt", "x\n")
        self.commit("swept")
        os.remove(os.path.join(self.main, "swept.txt"))
        self.commit("unsweep")
        reason = self.assertKind("ask", "git push origin chore/lead", cwd=self.main)
        self.assertIn("swept.txt", reason)

    def test_commits_already_on_origin_are_not_rechecked(self):
        """A swept commit pushed once with Hayden's ok is public: later lead pushes pass."""
        self.write("swept.txt", "x\n")
        self.commit("swept")
        os.remove(os.path.join(self.main, "swept.txt"))
        self.commit("unsweep")
        git("push", "-q", "origin", "chore/lead", cwd=self.main)
        git("fetch", "-q", "origin", cwd=self.main)
        self.write("STATUS.md", "Lead branch: `chore/lead`\n\nmore notes\n")
        self.commit("STATUS")
        self.assertKind("pass", "git push origin chore/lead", cwd=self.main)

    def test_a_merge_adding_a_file_a_later_merge_drops_asks(self):
        """Only the per-commit --cc read of the first merge sees a file it adds: the net diff
        lacks it, and the merge that drops it matches a parent there, so lists nothing."""
        git("branch", "side", "chore/lead", cwd=self.main)
        git("switch", "-q", "side", cwd=self.main)
        self.write("STATUS.md", "Lead branch: `chore/lead`\n\nside notes\n")
        self.commit("STATUS on side")
        git("switch", "-q", "main", cwd=self.main)
        self.write("code.py", "y = 2\n")
        self.commit("main moves")
        git("push", "-q", "origin", "main", cwd=self.main)
        git("fetch", "-q", "origin", cwd=self.main)
        git("switch", "-q", "chore/lead", cwd=self.main)
        git("merge", "-q", "--no-commit", "origin/main", cwd=self.main)
        self.write("evil.txt", "x\n")
        git("add", "evil.txt", cwd=self.main)
        git("commit", "-q", "--no-edit", cwd=self.main)
        git("merge", "-q", "--no-commit", "side", cwd=self.main)
        git("rm", "-q", "evil.txt", cwd=self.main)
        git("commit", "-q", "--no-edit", cwd=self.main)
        self.assertEqual(len(git("log", "-1", "--format=%P", cwd=self.main).split()), 2)
        reason = self.assertKind("ask", "git push origin chore/lead", cwd=self.main)
        self.assertIn("evil.txt", reason)

    def test_a_merge_of_a_fresh_origin_main_passes(self):
        git("switch", "-q", "main", cwd=self.main)
        self.write("code.py", "y = 2\n")
        self.commit("main moves")
        git("push", "-q", "origin", "main", cwd=self.main)
        git("fetch", "-q", "origin", cwd=self.main)
        git("switch", "-q", "chore/lead", cwd=self.main)
        git("merge", "-q", "--no-edit", "origin/main", cwd=self.main)
        self.assertKind("pass", "git push origin chore/lead", cwd=self.main)

    def test_a_merge_resolution_outside_the_docs_asks(self):
        git("switch", "-q", "main", cwd=self.main)
        self.write("code.py", "y = 2\n")
        self.commit("main moves")
        git("push", "-q", "origin", "main", cwd=self.main)
        git("fetch", "-q", "origin", cwd=self.main)
        git("switch", "-q", "chore/lead", cwd=self.main)
        git("merge", "-q", "--no-commit", "origin/main", cwd=self.main)
        self.write("code.py", "y = 3\n")  # an evil merge: the merge changes code itself
        git("add", "code.py", cwd=self.main)
        git("commit", "-q", "--no-edit", cwd=self.main)
        self.assertKind("ask", "git push origin chore/lead", cwd=self.main)

    def test_a_merge_from_main_that_origin_main_lacks_asks(self):
        git("switch", "-q", "main", cwd=self.main)
        self.write("code.py", "y = 2\n")
        self.commit("main moves, unfetched")
        git("switch", "-q", "chore/lead", cwd=self.main)
        git("merge", "-q", "--no-edit", "main", cwd=self.main)
        self.assertKind("ask", "git push origin chore/lead", cwd=self.main)

    def test_any_other_branch_from_the_main_checkout_asks(self):
        git("branch", "feat/y", "main", cwd=self.main)
        for c in ("git push origin feat/y", "git push origin main",
                  "git push origin chore/lead:refs/heads/main",
                  "git push origin chore/lead:other"):
            self.assertKind("ask", c, cwd=self.main)

    def test_a_branch_whose_status_names_another_lead_branch_asks(self):
        git("switch", "-q", "-c", "chore/fake", "main", cwd=self.main)
        self.write("STATUS.md", "Lead branch: `chore/lead`\n")
        self.commit("STATUS")
        self.assertKind("ask", "git push origin chore/fake", cwd=self.main)

    def test_status_without_the_line_asks(self):
        self.write("STATUS.md", "# Status, no line\n")
        self.commit("STATUS")
        self.assertKind("ask", "git push origin chore/lead", cwd=self.main)


class LeadHistory(Base):
    """The lead branch's commits that origin/main lacks never reach a repo that isn't private by
    another branch: a lane that merged the lead branch, where it should have carried STATUS.md."""

    URL = "https://github.com/o/r.git"
    HELD = "commits of the lead branch chore/lead"

    def setUp(self):
        super().setUp()
        self.write("STATUS.md", "# Status\n\nLead branch: `chore/lead`\n\nmore\n")
        self.lead = self.commit("STATUS: more")  # the lead branch is now 2 past origin/main
        git("remote", "set-url", "origin", self.URL, cwd=self.main)
        self.shared, self.plain = self.lanes["feat"], self.lanes["feat-x"]
        for lane in (self.shared, self.plain):
            self.write("work.py", "x = 1\n", cwd=lane)
            self.commit("work", cwd=lane)

    def merge_lead(self, *lanes):
        for lane in lanes or (self.shared, self.plain):
            git("merge", "-q", "--no-edit", "chore/lead", cwd=lane)

    def off(self, command, cwd):
        return P.classify({"tool_name": "Bash", "cwd": cwd, "tool_input": {
            "command": command, "dangerouslyDisableSandbox": True}})

    def assertAsksWhy(self, *whys):
        """A lane's push asks, for each of whys; a private repo's is as before."""
        reason = self.assertKind("ask", "git push origin lane/feat", cwd=self.shared)
        for why in whys:
            self.assertIn(why, reason)
        self.private = True
        self.assertKind("pass", "git push origin lane/feat", cwd=self.shared)
        self.private = False

    def test_a_lane_that_merged_the_lead_branch_is_refused(self):
        self.merge_lead()
        for on in (True, False, None):  # opted in or not
            self.opt_in(on)
            for command, cwd in (("git push origin lane/feat", self.shared),
                                 ("git push origin feat/x", self.plain),
                                 ("git push -u origin feat/x", self.plain),
                                 ("git push", self.plain),
                                 ("git push origin feat/x:y", self.plain),
                                 (f"git -C {self.plain} push origin feat/x", self.tmp),
                                 ("git push origin feat/x", self.main)):
                with self.subTest(command=command, on=on):
                    reason = self.assertKind("deny", command, cwd=cwd)
                    self.assertIn("2 " + self.HELD, reason)
                    self.assertIn("cherry-pick", reason)
                    self.assertIn("Lifecycle step 6", reason)

    def test_the_refusal_says_whether_github_answered(self):
        self.merge_lead(self.plain)
        self.assertIn("o/r, which is public",
                      self.assertKind("deny", "git push origin feat/x", cwd=self.plain))
        self.private = None
        self.assertIn("isn't known to be private",
                      self.assertKind("deny", "git push origin feat/x", cwd=self.plain))

    def test_one_lead_commit_is_enough(self):
        git("merge", "-q", "--no-edit", "chore/lead~1", cwd=self.shared)
        self.assertIn("1 commit of the lead branch",
                      self.assertKind("deny", "git push origin lane/feat", cwd=self.shared))

    def test_a_branch_record_on_origin_doesnt_excuse_them(self):
        """What another branch on origin holds is only on record here, so it never counts."""
        self.merge_lead(self.shared)
        git("update-ref", "refs/remotes/origin/old", self.lead, cwd=self.main)
        self.assertKind("deny", "git push origin lane/feat", cwd=self.shared)

    def test_a_carry_passes(self):
        text = git("show", "chore/lead:STATUS.md", cwd=self.main)
        for lane in (self.shared, self.plain):
            self.write("STATUS.md", text + "\n", cwd=lane)
            self.commit("STATUS: the lead's notes", cwd=lane)
        self.assertKind("pass", "git push origin lane/feat", cwd=self.shared)
        self.assertNotIn("lead branch",
                         self.assertKind("ask", "git push origin feat/x", cwd=self.plain))

    def test_lead_commits_origin_main_has_pass(self):
        """Once the lead's commits are on origin/main, a lane that merges it may push them."""
        git("update-ref", "refs/remotes/origin/main", self.lead, cwd=self.main)
        git("merge", "-q", "--no-edit", "origin/main", cwd=self.shared)
        self.assertKind("pass", "git push origin lane/feat", cwd=self.shared)

    def test_the_base_is_the_lanes_configs_when_it_names_one(self):
        self.merge_lead(self.shared)
        git("update-ref", "refs/remotes/origin/dev", self.lead, cwd=self.main)
        with open(self.config_path(), "a", encoding="utf-8") as f:
            f.write('base = "origin/dev"\n')
        self.assertKind("pass", "git push origin lane/feat", cwd=self.shared)

    def test_the_lead_branch_under_another_name_or_among_others_is_refused(self):
        for command in ("git push origin chore/lead:other", "git push origin HEAD:other",
                        "git push origin chore/lead feat/x", "git push --all origin",
                        "git push --mirror origin", "git push origin chore/lead~1:chore/lead"):
            with self.subTest(command=command):
                self.assertKind("deny", command, cwd=self.main)

    def test_the_lead_branch_itself_asks_with_the_count(self):
        for on in (True, None):
            self.opt_in(on)
            for command in ("git push origin chore/lead", "git push", "git push origin HEAD",
                            "git push origin chore/lead:refs/heads/chore/lead"):
                with self.subTest(command=command, on=on):
                    self.assertIn("2 " + self.HELD,
                                  self.assertKind("ask", command, cwd=self.main))

    def test_a_private_repo_a_folder_here_and_a_delete_are_unchanged(self):
        self.merge_lead()
        self.private = True
        self.assertKind("pass", "git push origin lane/feat", cwd=self.shared)
        self.assertKind("none", "git push origin feat/x", cwd=self.plain)
        self.private = False
        self.assertNotIn("lead branch",
                         self.assertKind("ask", "git push origin :feat/x", cwd=self.plain))
        git("remote", "set-url", "origin", os.path.join(self.tmp, "origin.git"), cwd=self.main)
        self.assertKind("none", "git push origin feat/x", cwd=self.plain)

    def test_one_public_push_url_among_several_is_enough(self):
        self.merge_lead(self.plain)
        git("remote", "set-url", "--push", "origin", os.path.join(self.tmp, "o.git"),
            cwd=self.main)
        self.assertKind("none", "git push origin feat/x", cwd=self.plain)
        git("remote", "set-url", "--push", "--add", "origin", self.URL, cwd=self.main)
        self.assertKind("deny", "git push origin feat/x", cwd=self.plain)

    def test_a_repo_with_no_lead_branch_is_unchanged(self):
        self.merge_lead(self.shared)
        self.write("STATUS.md", "# Status\n\nThe Lead branch: is named elsewhere.\n")
        self.assertKind("pass", "git push origin lane/feat", cwd=self.shared)
        os.remove(os.path.join(self.main, "STATUS.md"))
        self.assertKind("pass", "git push origin lane/feat", cwd=self.shared)

    def test_a_prompt_says_when_no_lead_branch_was_named_to_check(self):
        # A push that asks anyway says the check didn't run; one that passes still passes (above).
        self.merge_lead()
        named = "names no lead branch"
        for text in ("# Status\n", None):
            with self.subTest(text=text):
                if text is None:
                    os.remove(os.path.join(self.main, "STATUS.md"))
                else:
                    self.write("STATUS.md", text)
                reason = self.assertKind("ask", "git push origin feat/x", cwd=self.plain)
                self.assertIn("not checked for the lead branch's unpushed commits", reason)
                self.assertIn(named, reason)
                self.private = True
                self.assertKind("none", "git push origin feat/x", cwd=self.plain)
                self.private = False
        os.remove(self.config_path())  # no lanes: there is no lead branch to miss
        self.assertNotIn(named, self.assertKind("ask", "git push origin feat/x", cwd=self.plain))

    def test_a_lead_branch_that_isnt_here_asks(self):
        self.write("STATUS.md", "Lead branch: `chore/gone`\n")
        self.assertAsksWhy("chore/gone", "no such branch")
        self.assertNotIn("not checked",  # a delete sends no commit
                         self.assertKind("ask", "git push origin :feat/x", cwd=self.plain))

    def test_a_lead_line_that_cant_be_read_asks(self):
        for line in ("Lead branch: chore/lead", "Lead branch: `a..b`", "Lead branch: `chore/lead~1`",
                     "Lead branch:"):
            with self.subTest(line=line):
                self.write("STATUS.md", line + "\n")
                self.assertAsksWhy("names no branch in backquotes")

    def test_a_status_that_cant_be_read_asks(self):
        path = os.path.join(self.main, "STATUS.md")
        os.remove(path)
        os.mkdir(path)
        self.assertAsksWhy("STATUS.md can't be read")

    def test_a_long_status_is_read(self):
        self.merge_lead(self.shared)
        self.write("STATUS.md", "Lead branch: `chore/lead`\n" + "x" * (110 << 10))
        self.assertKind("deny", "git push origin lane/feat", cwd=self.shared)

    def test_a_missing_base_or_a_git_failure_asks(self):
        with open(self.config_path(), "a", encoding="utf-8") as f:
            f.write('base = "origin/gone"\n')
        self.assertAsksWhy("origin/gone")

    def test_a_hung_github_never_turns_the_refusal_into_a_prompt(self):
        """One call may use up BUDGET: what git had to say was read before it."""
        self.merge_lead()
        self.lists(WORD)
        self.write("notes.md", f"the {WORD} client\n", cwd=self.plain)
        self.commit("more", cwd=self.plain)

        def hangs(url):
            P._END[0] = 0
        with mock.patch.object(P, "github_private", hangs):
            for command, cwd in (("git push origin feat/x", self.plain),
                                 ("git push origin lane/feat", self.shared)):  # rule asks first
                with self.subTest(command=command):
                    self.assertIn("isn't known to be private",
                                  self.assertKind("deny", command, cwd=cwd))

    def test_the_lead_branch_with_a_followed_tag_still_asks(self):
        git("tag", "-a", "-m", "v1", "v1", "origin/main", cwd=self.main)
        self.assertIn("2 " + self.HELD, self.assertKind(
            "ask", "git push --follow-tags origin chore/lead", cwd=self.main))
        self.assertKind("deny", "git push --follow-tags origin chore/lead:other", cwd=self.main)

    def test_the_rebuild_steps_name_the_configs_base(self):
        self.merge_lead(self.shared)
        git("update-ref", "refs/remotes/origin/dev", "origin/main", cwd=self.main)
        with open(self.config_path(), "a", encoding="utf-8") as f:
            f.write('base = "origin/dev"\n')
        reason = self.assertKind("deny", "git push origin lane/feat", cwd=self.shared)
        self.assertIn("--not chore/lead origin/dev`", reason)
        self.assertNotIn("origin/main", reason)

    def test_an_unreadable_push_asks_only_where_it_can_reach_github(self):
        self.merge_lead(self.plain)
        chain = "git status && git push origin feat/x"
        self.assertKind("none", chain, cwd=self.plain)
        kind, reason = self.off(chain, self.plain)
        self.assertEqual(kind, "ask")
        self.assertIn("2 " + self.HELD, reason)
        self.assertIn("2 " + self.HELD,
                      self.assertKind("ask", "git push origin 'feat/x'", cwd=self.plain))
        self.private = True
        self.assertEqual(self.off(chain, self.plain)[0], "none")


class Denylist(Base):
    def setUp(self):
        super().setUp()
        self.lists(WORD)
        self.lane = self.lanes["feat"]

    def lane_commit(self, name, text, message="work"):
        self.write(name, text, cwd=self.lane)
        return self.commit(message, cwd=self.lane)

    def test_a_hit_in_the_diff_is_refused_without_the_word(self):
        self.lane_commit("notes.md", f"line one\nthe {WORD.lower()} client\n")
        reason = self.assertKind("deny", "git push origin lane/feat", cwd=self.lane)
        self.assertNotIn(WORD.casefold(), reason.casefold())
        self.assertNotIn(os.path.join(self.tmp, "list"), reason)
        self.assertIn("line 1 of", reason)

    def test_a_hit_in_a_commit_message_is_refused(self):
        self.lane_commit("notes.md", "plain\n", message=f"fix for {WORD}")
        self.assertKind("deny", "git push origin lane/feat", cwd=self.lane)

    def test_a_hit_in_a_file_name_is_refused(self):
        self.lane_commit(f"{WORD}.md", "plain\n")
        self.assertKind("deny", "git push origin lane/feat", cwd=self.lane)

    def test_a_hit_in_the_branch_name_is_refused(self):
        self.add_lane(WORD, f"lane/{WORD}")
        self.assertKind("deny", f"git push origin lane/{WORD}", cwd=self.lanes[WORD])

    def test_a_hit_on_a_removed_line_passes(self):
        git("switch", "-q", "main", cwd=self.main)
        self.write("old.md", f"{WORD}\n")
        self.commit("old on main")
        git("push", "-q", "origin", "main", cwd=self.main)
        git("fetch", "-q", "origin", cwd=self.main)
        git("merge", "-q", "--ff-only", "origin/main", cwd=self.lane)
        os.remove(os.path.join(self.lane, "old.md"))
        self.commit("drop it", cwd=self.lane)
        self.assertKind("pass", "git push origin lane/feat", cwd=self.lane)

    def test_commits_already_on_a_remote_branch_are_not_rescanned(self):
        self.lane_commit("notes.md", f"{WORD}\n")
        git("push", "-q", "origin", "lane/feat", cwd=self.lane)
        git("fetch", "-q", "origin", cwd=self.main)
        self.lane_commit("more.md", "plain\n")
        self.assertKind("pass", "git push origin lane/feat", cwd=self.lane)

    def test_a_private_repo_is_not_scanned(self):
        self.lane_commit("notes.md", f"{WORD}\n")
        self.private = True
        self.assertKind("pass", "git push origin lane/feat", cwd=self.lane)

    def test_no_index_turns_the_scan_off(self):
        os.remove(self.index)
        self.lane_commit("notes.md", f"{WORD}\n")
        self.assertKind("pass", "git push origin lane/feat", cwd=self.lane)

    def test_an_unreadable_list_is_refused(self):
        with open(self.index, "w") as f:
            f.write(os.path.join(self.tmp, "missing-list") + "\n")
        self.lane_commit("notes.md", "plain\n")
        self.assertKind("deny", "git push origin lane/feat", cwd=self.lane)

    def test_a_merge_resolution_is_scanned(self):
        git("switch", "-q", "main", cwd=self.main)
        self.write("both.md", "main side\n")
        self.commit("main side")
        git("push", "-q", "origin", "main", cwd=self.main)
        git("fetch", "-q", "origin", cwd=self.main)
        self.lane_commit("both.md", "lane side\n")
        p = subprocess.run(["git", "merge", "-q", "origin/main"], cwd=self.lane, env=GIT_ENV,
                           capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0)  # the conflict
        self.write("both.md", f"resolved with {WORD}\n", cwd=self.lane)
        git("add", "both.md", cwd=self.lane)
        git("commit", "-q", "--no-edit", cwd=self.lane)
        self.assertKind("deny", "git push origin lane/feat", cwd=self.lane)

    def test_the_lead_branch_is_scanned_too(self):
        self.write("STATUS.md", f"Lead branch: `chore/lead`\n\n{WORD}\n")
        self.commit("STATUS")
        self.assertKind("deny", "git push origin chore/lead", cwd=self.main)

    def fake_gh(self, script):
        path = os.path.join(self.tmp, "fake-gh-" + hashlib.sha256(script.encode()).hexdigest()[:8])
        with open(path, "w") as f:
            f.write("#!/bin/sh\n" + script + "\n")
        os.chmod(path, 0o755)
        return path

    def test_a_gh_failure_counts_as_public(self):
        """The real github_private runs gh for a github.com URL: an error, a missing gh and a
        'false' all scan; only 'true' skips the scan."""
        self.lane_commit("notes.md", f"{WORD}\n")
        git("remote", "set-url", "origin", "https://github.com/o/n.git", cwd=self.main)
        for gh, kind in ((self.fake_gh("exit 1"), "deny"), (os.path.join(self.tmp, "no-gh"), "deny"),
                         (self.fake_gh("echo false"), "deny"), (self.fake_gh("echo true"), "pass")):
            with mock.patch.object(P, "github_private", REAL_GITHUB_PRIVATE), \
                    mock.patch.object(P, "GH", gh):
                self.assertKind(kind, "git push origin lane/feat", cwd=self.lane)

    def test_github_private_says_public_only_when_github_does(self):
        url = "https://github.com/o/n.git"
        for gh, says in ((self.fake_gh("echo true"), True), (self.fake_gh("echo false"), False),
                         (self.fake_gh("echo false; exit 1"), None), (self.fake_gh("echo"), None),
                         (os.path.join(self.tmp, "no-gh"), None)):
            with self.subTest(gh=gh), mock.patch.object(P, "GH", gh):
                self.assertIs(REAL_GITHUB_PRIVATE(url), says)
        with mock.patch.object(P, "GH", self.fake_gh("echo false")):
            self.assertIsNone(REAL_GITHUB_PRIVATE("https://example.org/o/n.git"))

    def test_a_binary_file_holding_the_split_byte_is_scanned_whole(self):
        path = os.path.join(self.lane, "blob.bin")
        with open(path, "wb") as f:
            f.write(b"\x00\x01head\n\x01" + b"a" * 40 + b"\n" + WORD.encode() + b"\n")
        self.commit("a binary file", cwd=self.lane)
        reason = self.assertKind("deny", "git push origin lane/feat", cwd=self.lane)
        self.assertNotIn("a" * 12, reason)  # the label is the commit's sha, never file bytes
        self.assertRegex(reason, r"commit [0-9a-f]{12}'s patch")

    def test_a_message_holding_the_split_byte_is_scanned_whole(self):
        self.lane_commit("notes.md", "plain\n", message=f"first line\n\x01MIDMARK\x01 then {WORD}")
        reason = self.assertKind("deny", "git push origin lane/feat", cwd=self.lane)
        self.assertNotIn("MIDMARK", reason)

    def test_a_hit_in_an_author_or_committer_is_refused(self):
        self.write("a.md", "plain\n", cwd=self.lane)
        git("add", "-A", cwd=self.lane)
        git("commit", "-q", "-m", "x", "--author", f"{WORD} <a@b.invalid>", cwd=self.lane)
        self.assertKind("deny", "git push origin lane/feat", cwd=self.lane)
        git("commit", "-q", "--amend", "--reset-author", "--no-edit", cwd=self.lane)
        self.assertKind("pass", "git push origin lane/feat", cwd=self.lane)
        env = dict(GIT_ENV, GIT_COMMITTER_EMAIL=f"{WORD.lower()}@example.invalid")
        subprocess.run(["git", "commit", "-q", "--amend", "--no-edit"], cwd=self.lane, env=env,
                       check=True)
        self.assertKind("deny", "git push origin lane/feat", cwd=self.lane)

    def test_a_utf16_file_is_scanned(self):
        for enc in ("utf-16-le", "utf-16-be", "utf-16"):
            with open(os.path.join(self.lane, f"{enc}.txt"), "wb") as f:
                f.write(f"plain\nthe {WORD} file\n".encode(enc))
            self.commit(enc, cwd=self.lane)
            self.assertKind("deny", "git push origin lane/feat", cwd=self.lane)
            git("reset", "-q", "--hard", "HEAD~1", cwd=self.lane)

    def test_a_commit_already_on_a_second_remote_is_still_scanned(self):
        """Only origin's refs bound the range: a private second remote's commits go public
        with this push."""
        priv = os.path.join(self.tmp, "priv.git")
        git("init", "-q", "--bare", "-b", "main", priv, cwd=self.tmp)
        git("remote", "add", "priv", priv, cwd=self.main)
        git("switch", "-q", "-c", "secret", "main", cwd=self.main)
        self.write("secret.md", f"{WORD}\n")
        self.commit("secret work")
        git("push", "-q", "priv", "secret", cwd=self.main)
        git("fetch", "-q", "priv", cwd=self.main)
        git("switch", "-q", "chore/lead", cwd=self.main)
        git("merge", "-q", "--no-edit", "priv/secret", cwd=self.lane)
        self.assertKind("deny", "git push origin lane/feat", cwd=self.lane)

    def test_an_octopus_merge_adding_text_is_scanned(self):
        for b in ("o1", "o2"):
            git("switch", "-q", "-c", b, "lane/feat", cwd=self.lane)
            self.lane_commit(f"{b}.md", "plain\n")
        git("switch", "-q", "lane/feat", cwd=self.lane)
        self.lane_commit("base.md", "plain\n")
        git("merge", "-q", "--no-edit", "o1", "o2", cwd=self.lane)
        self.write("base.md", f"plain\n{WORD}\n", cwd=self.lane)
        git("add", "base.md", cwd=self.lane)
        git("commit", "-q", "--amend", "--no-edit", cwd=self.lane)
        self.assertEqual(len(git("log", "-1", "--format=%P", cwd=self.lane).split()), 3)
        self.assertKind("deny", "git push origin lane/feat", cwd=self.lane)

    def test_the_scan_runs_no_merge_driver(self):
        """A merge driver the repo's config names never runs from the hook (it runs outside
        the sandbox; sandboxed git can write .git/config)."""
        marker = os.path.join(self.tmp, "driver-ran")
        git("config", "merge.evil.driver", f"touch {marker}; false", cwd=self.main)
        self.write(".gitattributes", "*.md merge=evil\n", cwd=self.lane)
        self.lane_commit("both.md", "lane side\n")
        git("switch", "-q", "-c", "side", "main", cwd=self.lane)
        self.write(".gitattributes", "*.md merge=evil\n", cwd=self.lane)
        self.lane_commit("both.md", "side side\n")
        git("switch", "-q", "lane/feat", cwd=self.lane)
        p = subprocess.run(["git", "merge", "-q", "side"], cwd=self.lane, env=GIT_ENV,
                           capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0)
        if os.path.exists(marker):
            os.remove(marker)  # the test's own merge ran it; the hook must not
        self.write("both.md", "resolved\n", cwd=self.lane)
        git("add", "both.md", cwd=self.lane)
        git("commit", "-q", "--no-edit", cwd=self.lane)
        self.verdict("git push origin lane/feat", cwd=self.lane)
        self.assertFalse(os.path.exists(marker))


class DeviceAddress(Base):
    """A commit whose author or committer address is one git makes up from a hostname (HN1) is
    refused from every checkout of any repo, whatever the word lists hold, when the repo isn't
    private."""

    OTHER = "git push origin feat/x"  # from feat-x, a lane the guard has no other rule for

    def setUp(self):
        super().setUp()
        self.scan_only()
        self.lane = self.lanes["feat-x"]
        patch = mock.patch.object(P.socket, "gethostname", lambda: "Zorb-Book.example.net")
        patch.start()
        self.addCleanup(patch.stop)

    def second_remote(self, name):
        path = os.path.join(self.tmp, name + ".git")
        git("init", "-q", "--bare", "-b", "main", path, cwd=self.tmp)
        git("remote", "add", name, path, cwd=self.main)

    def test_which_addresses_count(self):
        for addr in ("me@Some-Mac.local", "me@box.localdomain", "me@box", "me@box.(none)",
                     "me@box.lan", "me@box.home", "me@box.home.arpa", "me@box.internal",
                     "me@box.intranet", "me@box.private", "me@box.corp", "me@box.tail1.ts.net",
                     "me@box.local.", "ME@BOX.LOCAL", "me@zorb-book", "me@zorb-book.campus.edu"):
            self.assertTrue(P.device_address(addr), addr)
        for addr in ("me@gmail.com", "1+me@users.noreply.github.com", "noreply@github.com",
                     "me@example.invalid", "me@local.example.com", "me@homelan.org",
                     "zorb-book@example.com", "", "no-at-sign"):
            self.assertFalse(P.device_address(addr), addr)

    def test_your_set_address_may_start_with_the_devices_name(self):
        """A device named like your own domain: refusing that address has no fix to offer."""
        own = "me@zorb-book.example.org"
        self.assertTrue(P.device_address(own))
        self.assertFalse(P.device_address("Me@Zorb-Book.example.org", own))
        self.assertTrue(P.device_address("you@zorb-book.example.org", own))
        self.assertTrue(P.device_address("me@box.local", "me@box.local"))  # never one of these
        git("config", "user.email", own, cwd=self.main)
        self.commit_as(author=own, committer=own)
        self.assertKind("none", self.OTHER, cwd=self.lane)

    def test_an_author_or_a_committer_is_refused_without_the_address(self):
        for field in ("author", "committer"):
            with self.subTest(field=field):
                sha = self.commit_as(**{field: "me@quux-box.local"})
                reason = self.assertKind("deny", self.OTHER, cwd=self.lane)
                self.assertIn(f"{sha[:12]}'s {field}", reason)
                self.assertNotIn("quux", reason)
                self.assertIn("user.email", reason)
                git("reset", "-q", "--soft", "HEAD~1", cwd=self.lane)
        self.assertKind("none", self.OTHER, cwd=self.lane)

    def test_an_odd_address_is_never_printed(self):
        sha = self.commit_as(author="x@y\u2028quux-box.local", committer="me@quux-box.local")
        reason = self.assertKind("deny", self.OTHER, cwd=self.lane)
        self.assertNotIn("quux", reason)
        self.assertIn(f"commit {sha[:12]}'s author", reason)

    def test_a_repo_not_opted_in_is_held_to_it_too(self):
        self.opt_in(False)
        self.commit_as(author="me@quux-box.local")
        self.assertKind("deny", self.OTHER, cwd=self.lane)

    def test_a_standing_push_and_one_that_prompts_are_refused(self):
        self.commit_as(author="me@quux-box.local", cwd=self.lanes["feat"])
        self.assertKind("deny", "git push origin lane/feat")
        self.flag_private_fix("feat")
        self.assertKind("deny", "git push origin lane/feat")

    def test_every_spelling_of_the_branch_is_read(self):
        self.commit_as(author="me@quux-box.local")
        for c in (self.OTHER, "git push", "git push origin", "git push origin HEAD",
                  "git push -u origin feat/x", "git push origin feat/x:other",
                  "git push origin +feat/x", "git push origin main feat/x",
                  "git push  origin   feat/x", "git push origin feat/x~0:refs/heads/feat/x",
                  "git push origin feat/x^0:other", "git push origin HEAD@{0}:other",
                  "git push origin :/work:refs/heads/other",  # git splits at the last colon
                  "git push origin HEAD^{/work}:other",
                  "git push --all origin", "git push --mirror origin"):
            self.assertKind("deny", c, cwd=self.lane)
        for c in (f"git -C {self.lane} push origin feat/x", self.OTHER):
            self.assertKind("deny", c, cwd=self.main)
        self.assertKind("deny", f"git -C {self.lane} push origin feat/x", cwd=self.tmp)

    def test_a_tag_is_read_and_a_delete_or_another_branch_sends_nothing(self):
        git("switch", "-q", "-c", "bad", cwd=self.lane)
        self.commit_as(author="me@quux-box.local")
        git("tag", "v1", cwd=self.lane)
        git("switch", "-q", "feat/x", cwd=self.lane)
        for c in ("git push origin v1", "git push --tags origin", "git push origin tag v1"):
            self.assertKind("deny", c, cwd=self.lane)
        for c in (self.OTHER, "git push origin --delete bad", "git push origin :bad",
                  "git push origin no-such-branch"):
            self.assertKind("none", c, cwd=self.lane)

    def test_a_push_that_cant_be_read_asks_and_is_never_refused(self):
        """Every spelling, in the sandbox too: which ones Claude Code runs outside it, with the
        GitHub login, is its own reading, and a guess at it here was wrong three times."""
        unread = (f"cd {self.main} && git push origin main", "git status && git push origin feat/x",
                  "echo x | git push origin feat/x", "git -c a.b=c push origin feat/x",
                  "# push it\ngit push origin feat/x", "\ngit push origin feat/x",
                  'git push origin "feat/x"', "git push origin feat/x # now",
                  "R=origin; git push $R feat/x")
        for c in unread:
            self.assertKind("none", c, cwd=self.lane)  # HEAD holds nothing to say
        sha = self.commit_as(author="me@quux-box.local")
        for c in unread:
            with self.subTest(command=c):
                reason = self.assertKind("ask", c, cwd=self.lane)
                self.assertIn(f"{sha[:12]}'s author", reason)
                self.assertIn("HEAD", reason)
        self.commit_as(author="me@quux-box.local", cwd=self.lanes["feat"])
        reason = self.assertKind("ask", "git status && git push origin lane/feat")
        self.assertIn("HEAD", reason)

    UNREAD = ("git status && git push fork feat/x", "git fetch fork && git push",
              "git status && git push --repo=fork", "R=fork; git push $R feat/x")

    def github(self, **said):
        """GitHub's answer by remote name: True private, False public, None it can't say."""
        return mock.patch.object(P, "github_private", lambda url: said[
            os.path.basename(url).removesuffix(".git")])

    def test_a_push_that_cant_be_read_is_judged_by_every_remote_set(self):
        """The text isn't searched for a remote's name: it may name one for another reason, or
        hide the one it pushes to."""
        self.second_remote("fork")
        sha = self.commit_as(author="me@quux-box.local")
        for origin, fork, kind in ((True, True, "none"), (True, False, "ask"),
                                   (False, True, "ask"), (True, None, "ask"), (None, True, "ask")):
            for c in self.UNREAD:
                with self.subTest(command=c, origin=origin, fork=fork), \
                        self.github(origin=origin, fork=fork):
                    reason = self.assertKind(kind, c, cwd=self.lane)
                    self.assertEqual(sha[:12] in reason, kind == "ask")

    def test_only_what_github_calls_public_is_out_already(self):
        """A remote GitHub can't speak for may be private: what only it holds still counts."""
        self.second_remote("fork")
        self.commit_as(author="me@quux-box.local")
        git("push", "-q", "origin", "feat/x", cwd=self.lane)
        git("fetch", "-q", "origin", cwd=self.main)
        for origin, fork, kind in ((None, False, "ask"), (None, None, "ask"), (True, False, "ask"),
                                   (False, False, "none"), (False, None, "none"),
                                   (None, True, "none")):
            for c in self.UNREAD:
                with self.subTest(command=c, origin=origin, fork=fork), \
                        self.github(origin=origin, fork=fork):
                    self.assertKind(kind, c, cwd=self.lane)

    def test_a_remote_that_pushes_elsewhere_holds_nothing_for_sure(self):
        """Its tracking refs say what its fetch URL has."""
        sha = self.commit_as(author="me@quux-box.local")
        git("push", "-q", "origin", "feat/x", cwd=self.lane)
        git("fetch", "-q", "origin", cwd=self.main)
        pushes = (self.OTHER, "git status && git push")
        with self.github(origin=True, fork=False):
            for c in pushes:
                self.assertKind("none", c, cwd=self.lane)
            git("remote", "set-url", "--push", "origin", self.tmp + "/fork.git", cwd=self.main)
            for c in pushes:
                self.assertIn(sha[:12], self.assertKind("ask", c, cwd=self.lane))

    def test_a_fork_pushed_to_from_a_public_upstream_is_judged_on_what_is_new(self):
        self.commit_as(author="someone@their-box.local")
        git("push", "-q", "origin", "feat/x", cwd=self.lane)
        git("fetch", "-q", "origin", cwd=self.main)
        git("remote", "set-url", "--push", "origin", self.tmp + "/fork.git", cwd=self.main)
        self.commit_as()
        for origin, kind in ((False, "none"), (None, "ask"), (True, "ask")):
            for c in (self.OTHER, "git status && git push"):
                with self.subTest(origin=origin, command=c), self.github(origin=origin, fork=False):
                    self.assertKind(kind, c, cwd=self.lane)

    def test_which_urls_are_one_place(self):
        """GitHub's alone: elsewhere a login, a port or a path prefix may name another repo."""
        one = ("https://github.com/Me/r", "https://me@github.com/me/r.git",
               "git@github.com:me/r.git", "ssh://git@github.com:22/me/r")
        self.assertEqual(len({P.place_of(u) for u in one}), 1)
        others = (one[0], "https://github.com/me/other", "prof@cs.example.edu:hw.git",
                  "me@cs.example.edu:hw.git", "http://localhost:3000/me/r",
                  "http://localhost:3001/me/r", "/srv/me/r.git")
        self.assertEqual(len({P.place_of(u) for u in others}), len(others))

    def test_every_url_that_writes_the_refs_has_to_be_public(self):
        self.commit_as(author="someone@their-box.local")
        git("push", "-q", "origin", "feat/x", cwd=self.lane)
        git("fetch", "-q", "origin", cwd=self.main)
        git("remote", "set-url", "--add", "origin", self.tmp + "/mirror.git", cwd=self.main)
        self.commit_as()
        for origin, mirror, kind in ((False, False, "none"), (False, None, "ask"),
                                     (False, True, "ask"), (None, False, "ask")):
            for c in (self.OTHER, "git status && git push"):
                with self.subTest(origin=origin, mirror=mirror, command=c), \
                        self.github(origin=origin, mirror=mirror):
                    self.assertKind(kind, c, cwd=self.lane)

    def test_what_only_a_private_push_url_holds_is_not_public(self):
        """A push writes the tracking refs too, wherever it went."""
        self.second_remote("pub")
        git("init", "-q", "--bare", self.tmp + "/mine.git", cwd=self.tmp)
        git("remote", "set-url", "--push", "origin", self.tmp + "/mine.git", cwd=self.main)
        sha = self.commit_as(author="me@quux-box.local")
        git("push", "-q", "origin", "feat/x", cwd=self.lane)
        self.assertEqual(git("rev-parse", "refs/remotes/origin/feat/x", cwd=self.lane).strip(), sha)
        with self.github(origin=False, mine=True, pub=False):
            self.assertIn(sha[:12], self.assertKind(
                "ask", "git status && git push pub feat/x", cwd=self.lane))
        git("remote", "set-url", "--push", "--add", "origin", self.tmp + "/origin.git",
            cwd=self.main)
        with self.github(origin=False, mine=True, pub=True):
            self.assertIn(sha[:12], self.assertKind("ask", self.OTHER, cwd=self.lane))

    def test_a_remote_with_an_empty_fetch_url(self):
        git("push", "-q", "origin", "feat/x", cwd=self.lane)
        git("fetch", "-q", "origin", cwd=self.main)
        git("remote", "set-url", "--push", "origin", self.tmp + "/fork.git", cwd=self.main)
        git("config", "remote.origin.url", "", cwd=self.main)
        sha = self.commit_as(author="me@quux-box.local")
        # git 2.54 names the remote itself where the fetch URL is empty
        with self.github(origin=None, fork=None):
            self.assertIn(sha[:12], self.assertKind("ask", "git status && git push",
                                                    cwd=self.lane))

    def test_a_history_too_long_to_read_is_still_narrowed(self):
        git("push", "-q", "origin", "feat/x", cwd=self.lane)
        git("fetch", "-q", "origin", cwd=self.main)
        git("remote", "set-url", "--push", "origin", self.tmp + "/fork.git", cwd=self.main)
        real = P.git

        def slow(cwd, *a, **k):
            if a[0] == "log" and a[-2:] == ("--not", "--"):  # everything, nothing left out
                raise P.GitFail("git log: TimeoutExpired")
            return real(cwd, *a, **k)
        for author, read, unread in ((None, "none", "none"), ("me@quux-box.local", "deny", "ask")):
            self.commit_as(**({"author": author} if author else {}))
            for fork, kinds in ((False, (read, unread)), (None, ("ask", "ask")),
                                (True, ("none", "none"))):
                for c, kind in zip((self.OTHER, "git status && git push"), kinds):
                    with self.subTest(author=author, fork=fork, command=c), \
                            self.github(origin=False, fork=fork), mock.patch.object(P, "git", slow):
                        self.assertKind(kind, c, cwd=self.lane)

    def test_a_fork_setup_asks_github_only_after_a_finding(self):
        git("push", "-q", "origin", "feat/x", cwd=self.lane)
        git("fetch", "-q", "origin", cwd=self.main)
        git("remote", "set-url", "--push", "origin", self.tmp + "/fork.git", cwd=self.main)
        self.commit_as()
        with mock.patch.object(P, "github_private", side_effect=AssertionError("asked")):
            for c in (self.OTHER, "git status && git push", "git push origin --delete feat/x"):
                self.assertKind("none", c, cwd=self.lane)

    def test_a_hung_github_never_turns_a_refusal_into_a_prompt(self):
        git("push", "-q", "origin", "feat/x", cwd=self.lane)
        git("fetch", "-q", "origin", cwd=self.main)
        git("remote", "set-url", "--push", "origin", self.tmp + "/fork.git", cwd=self.main)
        self.commit_as(author="me@quux-box.local")

        def hangs(url):
            if url.endswith("origin.git"):  # the fetch URL, which only excuses others' commits
                P._END[0] = 0
        with mock.patch.object(P, "github_private", hangs):
            self.assertKind("deny", self.OTHER, cwd=self.lane)

    def test_a_slow_history_is_read_once_for_its_authors(self):
        """What is left of BUDGET is for the word lists, GitHub and the narrowed range."""
        git("push", "-q", "origin", "feat/x", cwd=self.lane)
        git("fetch", "-q", "origin", cwd=self.main)
        git("remote", "set-url", "--push", "origin", self.tmp + "/fork.git", cwd=self.main)
        real, seconds = P.git, [2.5]

        def slow(cwd, *a, **k):
            if a[0] == "log" and a[-2:] == ("--not", "--"):  # everything, nothing left out
                took = 5 if "-p" in a else seconds[0]
                late = took > P.left(P.GIT_WAIT) or took == P.GIT_WAIT
                P._END[0] -= min(took, P.left(P.GIT_WAIT))
                if late:
                    raise P.GitFail("git log: TimeoutExpired")
            return real(cwd, *a, **k)

        def hangs(url):
            P._END[0] -= P.left(P.GH_WAIT)
        self.lists(WORD)
        self.commit_as()
        with mock.patch.object(P, "git", slow), made_up_time():
            with self.github(origin=False, fork=False):
                for c in (self.OTHER, "git status && git push"):
                    with self.subTest(command=c):
                        self.assertKind("none", c, cwd=self.lane)
            self.commit_as(author="me@quux-box.local")
            seconds[0] = 3.5
            with mock.patch.object(P, "github_private", hangs):
                self.assertKind("deny", self.OTHER, cwd=self.lane)

    def test_a_list_that_cant_be_read_brings_no_public_commit_back(self):
        self.second_remote("fork")
        sha = self.commit_as(author="them@quux-box.local")
        git("push", "-q", "origin", "feat/x", cwd=self.lane)
        git("fetch", "-q", "origin", cwd=self.main)
        with open(self.index, "w") as f:
            f.write(os.path.join(self.tmp, "missing-list") + "\n")
        with self.github(origin=False, fork=False):
            reason = self.assertKind("ask", "git status && git push", cwd=self.lane)
        self.assertIn("not scanned", reason)
        self.assertNotIn(sha[:12], reason)

    def test_two_spellings_of_one_github_repo_are_one(self):
        """Fetch over https, push over ssh: a common setup."""
        sha = self.commit_as(author="me@quux-box.local")
        git("push", "-q", "origin", "feat/x", cwd=self.lane)
        git("fetch", "-q", "origin", cwd=self.main)
        git("remote", "set-url", "origin", "https://github.com/Me/repo", cwd=self.main)
        git("remote", "set-url", "--push", "origin", "git@github.com:me/repo.git", cwd=self.main)
        with self.github(repo=None, other=False), \
                mock.patch.object(P, "live_tips", return_value=(None, [sha])) as asked:
            self.assertKind("none", self.OTHER, cwd=self.lane)
            self.assertEqual(asked.call_count, 1)
            git("remote", "set-url", "--push", "origin", "git@github.com:me/other.git",
                cwd=self.main)
            self.assertKind("ask", self.OTHER, cwd=self.lane)

    def test_a_finding_outlives_the_budget(self):
        """GitHub hangs after the finding: the prompt still names the commit."""
        self.second_remote("fork")
        sha = self.commit_as(author="me@quux-box.local")

        def hangs(url):
            P._END[0] = 0
        with mock.patch.object(P, "github_private", hangs):
            self.assertIn(f"{sha[:12]}'s author",
                          self.assertKind("ask", "git status && git push", cwd=self.lane))

    def test_text_that_only_names_a_push_is_left_alone(self):
        """No git runs for it, so it costs nothing and never prompts, whatever HEAD holds."""
        self.commit_as(author="me@quux-box.local")
        text = ("echo 'run git push later'", "git stash push -m x", "grep -rn 'git push' docs",
                "git commit -m 'fix git push docs'", "cat > f <<'E'\ngit push origin x\nE",
                'bash -c "git push origin feat/x"')
        with mock.patch.object(P, "git", side_effect=AssertionError("git ran")):
            for c in text:
                self.assertKind("none", c, cwd=self.lane)
        kind, _ = P.classify({"tool_name": "Bash", "cwd": self.lane, "tool_input": {
            "command": text[-1], "dangerouslyDisableSandbox": True}})
        self.assertEqual(kind, "ask")  # there it has the login

    def test_a_default_remote_that_is_a_url_counts(self):
        sha = self.commit_as(author="me@quux-box.local")
        git("remote", "remove", "origin", cwd=self.main)
        self.assertKind("none", "git status && git push", cwd=self.lane)
        git("config", "branch.feat/x.remote", self.tmp + "/fork.git", cwd=self.main)
        self.assertIn(sha[:12], self.assertKind("ask", "git status && git push", cwd=self.lane))

    def test_nothing_unpushed_asks_github_nothing(self):
        git("push", "-q", "origin", "feat/x", cwd=self.lane)
        git("fetch", "-q", "origin", cwd=self.main)
        self.lists("zorblaxine")
        with mock.patch.object(P, "github_private", side_effect=AssertionError("asked")):
            self.assertKind("none", "git status && git push", cwd=self.lane)
            self.commit_as()  # and for a push it can't read, not before something is found
            self.assertKind("none", "git status && git push", cwd=self.lane)

    def test_one_remote_is_asked_about_once(self):
        self.commit_as(author="me@quux-box.local")
        self.lists("zorblaxine")
        with mock.patch.object(P, "github_private", return_value=False) as asked:
            for c in (self.OTHER.replace("feat/x", "feat/x:y"), "git status && git push"):
                asked.reset_mock()
                self.assertIn(self.verdict(c, self.lane)[0], ("ask", "deny"))
                self.assertEqual(asked.call_count, 1, c)

    def test_a_repo_with_no_commit_yet_gets_nothing(self):
        new = os.path.join(self.tmp, "new")
        git("init", "-q", "-b", "main", new, cwd=self.tmp)
        git("remote", "add", "origin", self.tmp + "/origin.git", cwd=new)
        self.assertKind("none", "git commit -m first && git push origin main", cwd=new)

    def test_a_push_where_no_remote_is_set_gets_nothing(self):
        alone = os.path.join(self.tmp, "alone")
        git("init", "-q", "-b", "main", alone, cwd=self.tmp)
        self.commit_as(author="me@quux-box.local", cwd=alone)
        self.assertKind("none", "git status && git push", cwd=alone)

    def test_a_private_repo_may_carry_one(self):
        self.commit_as(author="me@quux-box.local")
        self.private = True
        self.assertKind("none", self.OTHER, cwd=self.lane)

    def test_a_commit_origin_holds_already_is_left_alone(self):
        self.commit_as(author="me@quux-box.local")
        git("push", "-q", "origin", "feat/x", cwd=self.lane)
        git("fetch", "-q", "origin", cwd=self.main)
        self.commit_as()
        self.assertKind("none", self.OTHER, cwd=self.lane)

    def test_a_commit_another_remote_holds_prompts(self):
        """Someone else's commit, fetched from upstream and pushed on to a fork: not this
        device's to fix, so the push asks."""
        self.second_remote("upstream")
        self.commit_as(author="someone@their-box.local")
        git("push", "-q", "upstream", "feat/x", cwd=self.lane)
        git("fetch", "-q", "upstream", cwd=self.main)
        reason = self.assertKind("ask", self.OTHER, cwd=self.lane)
        self.assertIn("a remote has it", reason)

    def test_a_remote_never_fetched_holds_nothing_for_sure(self):
        """What another remote holds may be private there, so it still counts as sent."""
        self.commit_as(author="someone@their-box.local")
        git("push", "-q", "origin", "feat/x", cwd=self.lane)
        git("fetch", "-q", "origin", cwd=self.main)
        self.second_remote("fork")
        for remote in ("fork", f"{self.tmp}/fork.git"):
            with self.subTest(remote=remote):
                reason = self.assertKind("ask", f"git push {remote} feat/x", cwd=self.lane)
                self.assertIn("a remote has it", reason)
        self.commit_as(author="me@quux-box.local")
        self.assertKind("deny", "git push fork feat/x", cwd=self.lane)
        self.assertKind("deny", f"git push {self.tmp}/fork.git feat/x", cwd=self.lane)

    def test_a_matching_push_sends_the_branches_both_sides_have(self):
        git("push", "-q", "origin", "feat/x", cwd=self.lane)
        git("fetch", "-q", "origin", cwd=self.main)
        git("switch", "-q", "-c", "only-here", cwd=self.lane)
        self.commit_as(author="me@quux-box.local")
        git("switch", "-q", "feat/x", cwd=self.lane)
        self.assertKind("none", "git push origin :", cwd=self.lane)
        self.commit_as(author="me@quux-box.local")
        self.assertKind("deny", "git push origin :", cwd=self.lane)

    def test_a_matching_push_to_a_remote_never_fetched_asks(self):
        """Which branches it has can't be told, so this is a guess."""
        self.second_remote("fork")
        self.commit_as(author="me@quux-box.local")
        self.assertKind("ask", "git push fork :", cwd=self.lane)

    def test_a_negative_refspec_never_hides_a_commit(self):
        """`^x` leaves the ref x out of a pattern's, not its commits out of the others'."""
        self.commit_as(author="me@quux-box.local")
        self.assertKind("ask", "git push origin feat/x ^feat/x", cwd=self.lane)

    def test_mirror_sends_more_than_branches_and_tags(self):
        git("switch", "-q", "--detach", cwd=self.lane)
        sha = self.commit_as(author="me@quux-box.local")
        git("switch", "-q", "feat/x", cwd=self.lane)
        git("update-ref", "refs/stash", sha, cwd=self.main)  # git's mirror leaves this one out
        self.assertKind("none", "git push --all origin", cwd=self.lane)
        self.assertKind("ask", "git push --mirror origin")  # a shared lane's: the rule's own ask
        self.assertKind("none", "git push --mirror origin", cwd=self.lane)
        git("update-ref", "refs/notes/x", sha, cwd=self.main)
        self.assertKind("none", "git push --all origin", cwd=self.lane)
        self.assertKind("deny", "git push --mirror origin", cwd=self.lane)

    def test_an_unnamed_remote_is_the_one_git_picks(self):
        self.second_remote("fork")
        self.commit_as(author="me@quux-box.local")
        git("push", "-q", "fork", "feat/x", cwd=self.lane)
        git("fetch", "-q", "fork", cwd=self.main)
        git("config", "branch.feat/x.remote", "fork", cwd=self.main)
        self.assertKind("none", "git push", cwd=self.lane)  # fork holds it already

    def test_a_positional_remote_wins_over_repo(self):
        self.second_remote("fork")
        self.commit_as(author="me@quux-box.local")
        git("push", "-q", "fork", "feat/x", cwd=self.lane)
        git("fetch", "-q", "fork", cwd=self.main)
        for c in ("git push --repo=fork", "git push --repo=origin fork feat/x",
                  "git push --repo=origin --repo=fork"):
            self.assertKind("none", c, cwd=self.lane)
        for c in ("git push --repo=origin", "git push --repo=fork origin feat/x"):
            self.assertIn("a remote has it", self.assertKind("ask", c, cwd=self.lane))

    def test_unreadable_word_lists_change_nothing(self):
        with open(self.index, "w") as f:
            f.write(os.path.join(self.tmp, "missing-list") + "\n")
        self.commit_as(author="me@quux-box.local")
        self.assertKind("deny", self.OTHER, cwd=self.lane)


class StaleRecord(Base):
    """git keeps the tracking ref of a branch the remote has deleted or rewritten. So what only
    such refs say a GitHub repo holds is scanned as well, and on a hit GitHub is asked (Hayden's
    pick, 2026-12-15)."""

    OTHER = "git push origin feat/x"
    UNREAD = "git status && git push"

    def setUp(self):
        super().setUp()
        self.scan_only()
        self.lists(WORD)
        self.lane = self.lanes["feat-x"]

    def pushed(self, text, branch="feat/x", remote="origin"):
        """A commit of text that the remote's tracking ref says it holds; the remote is then
        GitHub's."""
        lane = self.lanes["feat"] if branch == "lane/feat" else self.lane
        self.write("notes.md", text, cwd=lane)
        sha = self.commit("work", cwd=lane)
        git("update-ref", f"refs/remotes/{remote}/{branch}", sha, cwd=self.main)
        git("remote", "set-url", remote, f"https://github.com/o/{remote}.git", cwd=self.main)
        return sha

    def live(self, name=None, **tips):
        """GitHub's answer: the main branch's name, its tip as main, and the tip of each branch
        asked for, feat/x as feat_x."""
        self.asked = []

        def answer(url, names):
            self.asked.append((url, names))
            return name, [tips[n] for n in ("main", *(n.replace("/", "_") for n in names))
                          if n in tips]
        return mock.patch.object(P, "live_tips", answer)

    def test_a_hit_only_a_branch_record_excuses_asks_unless_github_has_it(self):
        sha = self.pushed(f"the {WORD} client\n")
        main = git("rev-parse", "main", cwd=self.main)
        self.write("more.md", "plain\n", cwd=self.lane)
        ahead = self.commit("more", cwd=self.lane)
        for tips, kind in (({}, "ask"), ({"feat_x": sha}, "none"), ({"feat_x": main}, "ask"),
                           ({"feat_x": ahead}, "none"), ({"feat_x": "1" * 40}, "ask")):
            for c in (self.OTHER, self.UNREAD):
                with self.subTest(tips=tips, command=c), self.live(**tips):
                    reason = self.assertKind(kind, c, cwd=self.lane)
                    self.assertEqual(self.asked, [("https://github.com/o/origin.git", ["feat/x"])])
                    if kind == "ask":
                        self.assertIn(f"commit {sha[:12]}'s patch", reason)
                        self.assertIn("GitHub doesn't confirm", reason)
                        self.assertNotIn(WORD.casefold(), reason.casefold())

    def test_github_is_asked_for_its_branches_only_on_a_hit(self):
        self.pushed("plain\n")
        self.write("more.md", "plain\n", cwd=self.lane)
        self.commit("more", cwd=self.lane)
        with self.live():
            for c in (self.OTHER, self.UNREAD):
                self.assertKind("none", c, cwd=self.lane)
            self.assertEqual(self.asked, [])
        sha = self.pushed(f"the {WORD} client\n")
        git("update-ref", "refs/remotes/origin/main", sha, cwd=self.main)
        with self.live():  # the main branch's record is trusted
            for c in (self.OTHER, self.UNREAD):
                self.assertKind("none", c, cwd=self.lane)
            self.assertEqual(self.asked, [])

    def test_a_ref_something_else_keeps_there_is_no_branch_of_the_remotes(self):
        """git svn's refs, or those of a remote named origin/mine."""
        sha = self.pushed(f"the {WORD} client\n", branch="mine/feat/x")
        with self.live(feat_x=sha):
            self.assertKind("ask", self.OTHER, cwd=self.lane)
        self.assertEqual([names for _, names in self.asked], [["mine/feat/x"]])

    def test_an_unread_push_counts_what_another_public_remotes_main_holds(self):
        """A fork's old record, of commits that upstream's main has had since."""
        sha = self.commit_as(author="them@their-box.local")
        git("update-ref", "refs/remotes/origin/main", sha, cwd=self.main)
        git("remote", "add", "fork", "https://github.com/o/fork.git", cwd=self.main)
        git("update-ref", "refs/remotes/fork/main", "main", cwd=self.main)
        git("update-ref", "refs/remotes/fork/old", sha, cwd=self.main)
        with self.live():
            self.assertKind("none", self.UNREAD, cwd=self.lane)

    def test_a_repos_live_main_counts_though_never_fetched(self):
        """A fork only ever pushed to has no main on record here."""
        sha = self.commit_as(author="them@their-box.local")
        git("remote", "add", "fork", "https://github.com/o/fork.git", cwd=self.main)
        git("update-ref", "refs/remotes/fork/old", sha, cwd=self.main)
        for tips, kind in (({"main": sha}, "none"), ({}, "ask")):
            with self.subTest(tips=tips), self.live(**tips):
                self.assertKind(kind, "git push fork feat/x", cwd=self.lane)

    def test_the_newest_of_many_branches_are_asked_about(self):
        self.pushed(f"the {WORD} client\n")
        for i in range(3):
            git("update-ref", f"refs/remotes/origin/a{i}", "HEAD", cwd=self.lane)
        env = dict(GIT_ENV, GIT_COMMITTER_DATE="2099-01-01T00:00:00Z")
        subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "new"], cwd=self.lane,
                       env=env, check=True)
        git("update-ref", "refs/remotes/origin/z", "HEAD", cwd=self.lane)
        with self.live():
            self.assertIn("git fetch", self.assertKind("ask", self.OTHER, cwd=self.lane))
        self.assertEqual([names[0] for _, names in self.asked], ["z"])
        self.assertEqual(sorted(self.asked[0][1]), ["a0", "a1", "a2", "feat/x", "z"])

    def test_a_new_hit_stays_when_the_rest_cant_be_scanned(self):
        self.pushed("plain\n" * 2000)
        self.write("more.md", f"{WORD}\n", cwd=self.lane)
        new = self.commit("more", cwd=self.lane)
        with self.live(), mock.patch.object(P, "TEXT_MAX", 5000):
            reason = self.assertKind("ask", self.OTHER, cwd=self.lane)
        self.assertIn(new[:12], reason)
        self.assertIn("too big", reason)

    def test_a_default_branch_the_remote_dropped_is_not_trusted(self):
        """A fetch leaves origin/HEAD on the old default: only what every main has counts."""
        self.write("STATUS.md", "no lead branch: its check reads origin/main alone\n")
        sha = self.pushed(f"the {WORD} client\n", branch="master")
        git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/master",
            cwd=self.main)
        main = git("rev-parse", "main", cwd=self.main)
        for tips, kind in (({"main": main}, "ask"), ({"main": sha}, "none")):
            for c in (self.OTHER, self.UNREAD):
                with self.subTest(tips=tips, command=c), self.live(**tips):
                    self.assertKind(kind, c, cwd=self.lane)
        tree = git("rev-parse", "main^{tree}", cwd=self.main)  # a history scrubbed from its root
        git("update-ref", "refs/remotes/origin/main",
            git("commit-tree", "-m", "anew", tree, cwd=self.main), cwd=self.main)
        with self.live():
            self.assertIn(sha[:12], self.assertKind("ask", self.OTHER, cwd=self.lane))

    def test_github_is_asked_once_for_each_repo(self):
        """Each call may take half a second, and BUDGET is one for all."""
        for n in "abcd":
            git("remote", "add", n, f"https://github.com/o/{n}.git", cwd=self.main)
            git("update-ref", f"refs/remotes/{n}/main", "main", cwd=self.main)
        sha = self.pushed(f"the {WORD} client\n", branch="topic", remote="a")
        git("remote", "set-url", "origin", "https://github.com/o/origin.git", cwd=self.main)
        calls = []

        def gh(*args):
            calls.append(args)
            P._END[0] -= .5
            if args[0] != "graphql":
                return b"false"
            tip = {"target": {"oid": sha}} if 'name:"a"' in args[2] else None
            return json.dumps({"data": {"repository": {"main": None, "r0": tip}}}).encode()
        with mock.patch.object(P, "github_private", REAL_GITHUB_PRIVATE), \
                mock.patch.object(P, "gh_api", gh), made_up_time():
            for _ in range(2):  # the answers are one event's
                calls.clear()
                self.assertKind("none", self.UNREAD, cwd=self.lane)
                self.assertEqual(len(calls), len(set(calls)))
                self.assertEqual(len(calls), 10)

    def test_a_hung_github_doesnt_hide_the_hit(self):
        sha = self.pushed(f"the {WORD} client\n")

        def hangs(*args):
            P._END[0] -= P.left(P.GH_WAIT)
        with mock.patch.object(P, "github_private", REAL_GITHUB_PRIVATE), \
                mock.patch.object(P, "gh_api", hangs), made_up_time():
            for c in (self.OTHER, self.UNREAD):
                with self.subTest(command=c):
                    self.assertIn(sha[:12], self.assertKind("ask", c, cwd=self.lane))

    def old_master(self, *remotes):
        """A main on record that holds a colleague's device address, beside a master from before
        it; HEAD is one commit on."""
        old = git("rev-parse", "main", cwd=self.main)
        sha = self.commit_as(author="them@their-box.local")
        for r in remotes:
            if r != "origin":
                git("remote", "add", r, self.tmp, cwd=self.main)
            git("remote", "set-url", r, f"https://github.com/o/{r}.git", cwd=self.main)
            git("update-ref", f"refs/remotes/{r}/main", sha, cwd=self.main)
            git("update-ref", f"refs/remotes/{r}/master", old, cwd=self.main)
        self.commit_as()
        return sha

    def test_an_old_master_on_record_doesnt_use_up_the_budget(self):
        """A range is scanned for the word lists once an event, however many remotes ask, one that
        is too big to scan too."""
        self.write("notes.md", "plain\n" * 2000, cwd=self.lane)
        self.commit("big", cwd=self.lane)
        sha = self.old_master("origin", "up")
        real, scans = P.git, []

        def slow(cwd, *a, **k):
            if a[0] == "log" and "-p" in a and sha not in a \
                    and not any(x.startswith(("--remotes", "refs/")) for x in a):
                scans.append(a)
                late = P.left(P.GIT_WAIT) < 3.5
                P._END[0] -= min(3.5, P.left(P.GIT_WAIT))
                if late:
                    raise P.GitFail("git log: TimeoutExpired")
            return real(cwd, *a, **k)

        def gh(*args):
            P._END[0] -= .5
            return b"false" if args[0] != "graphql" else json.dumps({"data": {"repository": {
                "main": {"name": "main", "target": {"oid": sha}}}}}).encode()
        with mock.patch.object(P, "github_private", REAL_GITHUB_PRIVATE), \
                mock.patch.object(P, "gh_api", gh), mock.patch.object(P, "git", slow), \
                made_up_time():
            for size in (P.TEXT_MAX, P.TEXT_MAX, 5000):  # the next event scans anew
                scans.clear()
                with self.subTest(size=size), mock.patch.object(P, "TEXT_MAX", size):
                    self.assertKind("none", self.UNREAD, cwd=self.lane)
                    self.assertEqual(len(scans), 1)

    def test_a_read_that_fails_is_not_tried_again(self):
        self.old_master("origin", "up")
        for word in ("-p", "--format=%H%x00%ae%x00%ce"):
            real, reads = P.git, []

            def fails(cwd, *a, **k):
                if a[0] == "log" and word in a and not any(x.startswith("--remotes") for x in a):
                    reads.append(a[a.index("--not"):])
                    raise P.GitFail("git log: TimeoutExpired")
                return real(cwd, *a, **k)
            with self.subTest(word=word), self.live(), mock.patch.object(P, "git", fails):
                self.assertIn("not scanned", self.assertKind("ask", self.UNREAD, cwd=self.lane))
                self.assertEqual(len(reads), len(set(map(frozenset, reads))))

    def test_the_record_of_the_branch_github_calls_main_is_trusted(self):
        """Even when the branch has moved since the last fetch, beside an old master."""
        self.old_master("origin")
        for name, kind in (("main", "none"), ("master", "ask"), ("gone", "ask"), (None, "ask")):
            for c in (self.OTHER, self.UNREAD):
                with self.subTest(name=name, command=c), self.live(name=name, main="1" * 40):
                    self.assertKind(kind, c, cwd=self.lane)

    def test_a_timeout_never_brings_the_old_record_back(self):
        os.remove(self.index)
        sha = self.commit_as(author="me@quux-box.local")
        git("update-ref", "refs/remotes/origin/feat/x", sha, cwd=self.main)
        git("remote", "set-head", "origin", "--delete", cwd=self.main)
        git("update-ref", "-d", "refs/remotes/origin/main", cwd=self.main)
        git("remote", "set-url", "origin", "https://github.com/o/origin.git", cwd=self.main)

        def hangs(url):
            P._END[0] = 0
        with mock.patch.object(P, "github_private", hangs):
            for c in (self.OTHER, self.UNREAD):
                with self.subTest(command=c):
                    self.assertIn(sha[:12], self.assertKind("ask", c, cwd=self.lane))

    def test_a_private_repo_is_not_asked_about(self):
        self.pushed(f"the {WORD} client\n")
        self.private = True
        with self.live():
            for c in (self.OTHER, self.UNREAD):
                self.assertKind("none", c, cwd=self.lane)
        self.assertEqual(self.asked, [])

    def test_a_standing_push_asks_too(self):
        sha = self.pushed(f"the {WORD} client\n", branch="lane/feat")
        for tips, kind in (({}, "ask"), ({"lane_feat": sha}, "pass")):
            with self.live(**tips):
                self.assertKind(kind, "git push origin lane/feat")

    def test_a_device_address_is_looked_for_without_lists(self):
        os.remove(self.index)
        sha = self.commit_as(author="me@quux-box.local")
        git("update-ref", "refs/remotes/origin/feat/x", sha, cwd=self.main)
        git("remote", "set-url", "origin", "https://github.com/o/origin.git", cwd=self.main)
        for tips, kind in (({}, "ask"), ({"feat_x": sha}, "none")):
            for c in (self.OTHER, self.UNREAD):
                with self.subTest(tips=tips, command=c), self.live(**tips):
                    self.assertEqual(sha[:12] in self.assertKind(kind, c, cwd=self.lane),
                                     kind == "ask")
        self.private = True
        with self.live():
            for c in (self.OTHER, self.UNREAD):
                self.assertKind("none", c, cwd=self.lane)
        self.assertEqual(self.asked, [])

    def test_a_new_hit_shows_with_the_one_a_record_excused(self):
        old = self.pushed(f"the {WORD} client\n")
        self.write("more.md", f"{WORD}\n", cwd=self.lane)
        new = self.commit("more", cwd=self.lane)
        for tips, shown in (({}, True), ({"feat_x": old}, False)):
            for c in (self.OTHER, self.UNREAD):
                with self.subTest(tips=tips, command=c), self.live(**tips):
                    reason = self.assertKind("ask", c, cwd=self.lane)
                    self.assertIn(new[:12], reason)
                    self.assertEqual(old[:12] in reason, shown)
                    self.assertEqual("GitHub doesn't confirm" in reason, shown)

    def test_another_public_remotes_record_is_checked_the_same_way(self):
        git("remote", "add", "up", self.tmp + "/up.git", cwd=self.main)
        git("update-ref", "refs/remotes/up/main", "main", cwd=self.main)
        sha = self.pushed(f"the {WORD} client\n", remote="up")
        for tips, kind in (({}, "ask"), ({"feat_x": sha}, "none")):
            with self.subTest(tips=tips), self.live(**tips):
                self.assertKind(kind, self.UNREAD, cwd=self.lane)

    def test_a_remote_with_no_main_record_is_scanned_whole(self):
        self.write("STATUS.md", "no lead branch: its check reads origin/main alone\n")
        sha = self.pushed(f"the {WORD} client\n")
        git("remote", "set-head", "origin", "--delete", cwd=self.main)
        git("update-ref", "-d", "refs/remotes/origin/main", cwd=self.main)
        for tips, kind in (({}, "ask"), ({"feat_x": sha}, "none")):
            with self.subTest(tips=tips), self.live(**tips):
                self.assertKind(kind, self.OTHER, cwd=self.lane)

    def test_a_record_too_big_to_scan_is_asked_about(self):
        sha = self.pushed("plain\n" * 2000)
        self.write("more.md", "plain\n", cwd=self.lane)
        self.commit("more", cwd=self.lane)
        for tips, kind in (({}, "ask"), ({"feat_x": sha}, "none")):
            with self.subTest(tips=tips), self.live(**tips), \
                    mock.patch.object(P, "TEXT_MAX", 5000):
                reason = self.assertKind(kind, self.OTHER, cwd=self.lane)
                self.assertEqual("too big" in reason, kind == "ask")

    def test_a_record_that_cant_be_read_in_time_says_so(self):
        self.pushed("plain\n")
        real = P.device_commits

        def slow(s, bound):
            if not [b for b in bound if b.startswith("--remotes")]:
                raise P.GitFail("git log: TimeoutExpired")
            return real(s, bound)
        with self.live(), mock.patch.object(P, "device_commits", slow):
            for c in (self.OTHER, self.UNREAD):
                self.assertIn("not scanned", self.assertKind("ask", c, cwd=self.lane))
            self.write("more.md", f"{WORD}\n", cwd=self.lane)
            new = self.commit("more", cwd=self.lane)
            for c in (self.OTHER, self.UNREAD):
                reason = self.assertKind("ask", c, cwd=self.lane)
                self.assertIn("not scanned", reason)
                self.assertIn(new[:12], reason)  # what was found before stands

    def test_a_private_repos_record_that_cant_be_read_is_no_matter(self):
        self.pushed("plain\n")
        os.remove(self.index)
        self.private, real = True, P.device_commits

        def slow(s, bound):
            if not [b for b in bound if b.startswith("--remotes")]:
                raise P.GitFail("git log: TimeoutExpired")
            return real(s, bound)
        with self.live(), mock.patch.object(P, "device_commits", slow):
            self.assertKind("none", self.OTHER, cwd=self.lane)

    def fake_gh(self, script):
        path = os.path.join(self.tmp, "fake-gh")
        with open(path, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\n" + script + "\n")
        os.chmod(path, 0o755)
        return mock.patch.object(P, "GH", path)

    def test_live_tips_reads_githubs_answer(self):
        url, a, b, none = "https://github.com/o/n.git", "a" * 40, "b" * 40, (None, [])
        both = {"data": {"repository": {"main": {"name": "dev", "target": {"oid": b}},
                                        "r0": {"target": {"oid": a}}, "r1": None}}}
        for script, says in ((f"echo '{json.dumps(both)}'", ("dev", [b, a])),
                             (f"echo '{json.dumps(both)}'; exit 1", none), ("exit 1", none),
                             ("echo nonsense", none), ("echo '[]'", none),
                             ("""echo '{"data": {"repository": null}}'""", none),
                             ("""echo '{"data": {"repository": {"main": null, "r0": {"target": null}}}}'""",
                              none),
                             ("""echo '{"data": {"repository": {"main": null, "r0": {"target": {"oid": "--all"}}}}}'""",
                              none)):
            P._SAID.clear()
            P._END[0] = None   # not what an earlier test left of its event's time
            with self.subTest(script=script), self.fake_gh(script):
                self.assertEqual(P.live_tips(url, ["x", "y"]), says)
        log = os.path.join(self.tmp, "argv")
        odd = 'a"b){x}\u00e9'
        with self.fake_gh(f'printf "%s\\n" "$@" > {log}; echo null'):
            self.assertEqual(P.live_tips(url, [odd]), none)
            with open(log, encoding="utf-8") as f:
                argv = f.read().split("\n")
            self.assertEqual(argv[:3], ["api", "graphql", "-f"])
            self.assertIn(json.dumps("refs/heads/" + odd), argv[3])
            os.remove(log)
            self.assertEqual(P.live_tips("https://example.org/o/n.git", ["x"]), none)
            self.assertFalse(os.path.exists(log))
            P.live_tips(url, [f"b{i}" for i in range(P.LIVE_MAX + 1)])
            with open(log, encoding="utf-8") as f:
                asked = f.read()
            self.assertIn("main:defaultBranchRef{name target{oid}}", asked)
            self.assertIn(f'/b{P.LIVE_MAX - 1}"', asked)
            self.assertNotIn(f'/b{P.LIVE_MAX}"', asked)


class PublicPush(Base):
    """A push with no standing OK asks when it goes to a repo GitHub doesn't call private."""

    URL = "https://github.com/o/r.git"

    def setUp(self):
        super().setUp()
        self.lane = self.lanes["feat-x"]
        self.write("x", "1\n", cwd=self.lane)
        self.commit("work", cwd=self.lane)
        git("remote", "set-url", "origin", self.URL, cwd=self.main)

    def test_it_names_the_repo_the_branch_and_the_commits(self):
        for on in (True, False, None):  # opted in or not
            self.opt_in(on)
            reason = self.assertKind("ask", "git push origin feat/x", cwd=self.lane)
            for part in ("feat/x", "1 new commit,", "o/r", "is public"):
                self.assertIn(part, reason)

    def test_other_spellings_and_places_ask(self):
        for command, cwd in ((f"git -C {self.lane} push origin feat/x", self.tmp),
                             ("git push -u origin feat/x", self.lane), ("git push", self.lane),
                             ("git push origin --tags feat/x", self.lane)):
            with self.subTest(command=command):
                self.assertKind("ask", command, cwd=cwd)

    def test_a_private_repo_gets_no_output(self):
        self.private = True
        self.assertKind("none", "git push origin feat/x", cwd=self.lane)

    def test_no_answer_from_github_and_another_host_ask(self):
        self.private = None
        self.assertIn("isn't known to be private",
                      self.assertKind("ask", "git push origin feat/x", cwd=self.lane))
        git("remote", "set-url", "origin", "git@example.org:o/r.git", cwd=self.main)
        self.assertIn("the remote origin",
                      self.assertKind("ask", "git push origin feat/x", cwd=self.lane))

    def test_a_folder_on_this_machine_gets_no_output(self):
        for url in (os.path.join(self.tmp, "origin.git"), "../../origin.git",
                    f"file://{self.tmp}/origin.git"):
            git("remote", "set-url", "origin", url, cwd=self.main)
            self.assertKind("none", "git push origin feat/x", cwd=self.lane)

    def test_one_public_push_url_among_several_asks(self):
        git("remote", "set-url", "--push", "origin", os.path.join(self.tmp, "o.git"),
            cwd=self.main)
        self.assertKind("none", "git push origin feat/x", cwd=self.lane)
        git("remote", "set-url", "--push", "--add", "origin", self.URL, cwd=self.main)
        self.assertKind("ask", "git push origin feat/x", cwd=self.lane)

    def test_a_shared_lanes_standing_ok_holds_and_the_leads_needs_a_private_repo(self):
        self.assertKind("pass", "git push origin lane/feat")
        self.assertKind("ask", "git push origin chore/lead", cwd=self.main)
        self.private = True
        self.assertKind("pass", "git push origin lane/feat")
        self.assertKind("pass", "git push origin chore/lead", cwd=self.main)

    def test_a_delete_asks_in_each_spelling(self):
        for command in ("git push origin :feat/x", "git push origin --delete feat/x"):
            self.assertIn("deletes feat/x from o/r",
                          self.assertKind("ask", command, cwd=self.lane))
        self.private = True
        self.assertKind("none", "git push origin :feat/x", cwd=self.lane)

    def test_an_unreadable_push_asks_only_with_the_sandbox_off(self):
        command = "git add x && git push origin feat/x"
        self.assertKind("none", command, cwd=self.lane)  # no GitHub login in there
        for private, kind in ((False, "ask"), (True, "none")):
            self.private = private
            got = P.classify({"tool_name": "Bash", "cwd": self.lane, "tool_input": {
                "command": command, "dangerouslyDisableSandbox": True}})
            self.assertEqual(got[0], kind, got[1])

    def test_a_lone_push_in_any_spelling_asks_inside_the_sandbox_too(self):
        # an excluded entry matches these, so they run outside the sandbox, with the login
        for command in ('git push origin "feat/x"', "git push origin feat/x # now",
                        "git push origin feat/x 2>&1", "git push  origin feat/x"):
            for private, kind in ((False, "ask"), (True, "none")):
                with self.subTest(command=command, private=private):
                    self.private = private
                    self.assertKind(kind, command, cwd=self.lane)
        self.private = False
        for command in ("git stash push", "echo git push origin feat/x"):
            self.assertKind("none", command, cwd=self.lane)

    def test_a_sandbox_off_push_the_reader_can_t_open_asks(self):
        def off(command):
            return P.classify({"tool_name": "Bash", "cwd": self.lane, "tool_input": {
                "command": command, "dangerouslyDisableSandbox": True}})[0]
        here = ('bash -c "git push origin $b"', "bash <<'EOF'\ngit push origin feat/x\nEOF",
                "echo origin | xargs git push", "echo 'git push origin feat/x' | bash",
                "eval 'git push origin feat/x'", "bash <<< 'git push origin feat/x'")
        away = ('bash -c "cd $HOME/x && git push origin feat/x"',)
        for command in here + away:
            with self.subTest(command=command):
                self.private = False
                self.assertEqual(off(command), "ask")
                self.private = True
                self.assertEqual(off(command), "ask" if command in away else "none")
        self.private = False
        for command in ("python3 t.py 'git push'", "cat > f <<'EOF'\ngit push\nEOF",
                        "gh pr create --body 'then git push'", "git commit -m 'git push'"):
            with self.subTest(command=command):
                self.assertEqual(off(command), "none")

    def off(self, command, cwd=None):
        return P.classify({"tool_name": "Bash", "cwd": cwd or self.lane, "tool_input": {
            "command": command, "dangerouslyDisableSandbox": True}})

    def test_a_push_by_another_way_is_seen_with_the_sandbox_off(self):
        for command in ("git subtree push --prefix=x origin feat/x",
                        "git subtree push -P x origin feat/x", "git subtree --prefix x push origin b",
                        f"git -C {self.lane} subtree push --prefix=x origin feat/x",
                        "setsid git push origin feat/x", "f() { git push origin b; }; f",
                        "case x in x) git push origin b;; esac", "coproc git push origin b", "flock /tmp/l git push origin feat/x",
                        "flock /tmp/l git subtree push --prefix=x origin b",
                        f"cd /; setsid -w git -C {self.lane} push"):
            for private, kind in ((False, "ask"), (True, "none")):
                with self.subTest(command=command, private=private):
                    self.private = private
                    got = self.off(command)
                    self.assertEqual(got[0], kind, got[1])
        self.private = False
        for command in ("setsid bash -c 'git push origin feat/x'",
                        "flock /tmp/l -c 'git push origin feat/x'",
                        "flock /tmp/l bash -c 'git push origin feat/x'",
                        "docker run x sh -c 'git push origin b'",
                        "bash -c \"git push origin 'b\"",  # a script that can't be parsed
                        "git submodule foreach git push origin main",
                        "git submodule foreach 'git push origin main'",
                        "git lfs push --all origin", "git lfs push origin b"):
            self.assertEqual(self.off(command)[0], "ask", command)
        self.private = True
        for command in ("ssh mac 'cd repo && git push'", "ssh mac git push origin b"):
            self.assertEqual(self.off(command)[0], "ask", command)  # another machine's repo
        self.assertEqual(self.off("setsid bash -c 'git push origin b'")[0], "none")
        self.assertEqual(self.off("git lfs push origin b")[0], "none")
        self.private = False
        for command in ("git submodule update && echo push", "git lfs pull origin push",
                        "ssh mac 'git log'; echo git push",
                        "git subtree pull --prefix=x origin push", "echo git push origin",
                        "grep -rn git push docs", "git subtree split --prefix=push"):
            self.assertEqual(self.off(command)[0], "none", command)

    def test_only_the_remote_a_push_names_is_judged(self):
        git("remote", "set-url", "origin", os.path.join(self.tmp, "origin.git"), cwd=self.main)
        git("remote", "add", "pub", self.URL, cwd=self.main)
        self.assertKind("none", "git push origin feat/x 2>&1", cwd=self.lane)
        self.assertKind("ask", "git push pub feat/x 2>&1", cwd=self.lane)
        self.assertEqual(self.off("git push origin feat/x | tail -3")[0], "none")
        self.assertEqual(self.off("git push pub feat/x | tail -3")[0], "ask")
        self.assertEqual(self.off("git push origin a && git push pub b")[0], "ask")
        self.assertKind("none", "git push 2>&1", cwd=self.lane)  # goes to origin
        self.assertEqual(self.off('bash -c "git push $b"')[0], "ask")  # to any of them
        git("remote", "remove", "pub", cwd=self.main)
        self.assertEqual(self.off(f"git push --newoption {self.URL} b")[0], "ask")
        self.assertEqual(self.off("git push --newoption origin b")[0], "none")
        git("remote", "add", "pub", self.URL, cwd=self.main)
        git("config", "remote.pushDefault", "pub", cwd=self.main)
        self.assertKind("ask", "git push 2>&1", cwd=self.lane)
        self.assertEqual(self.off('bash -c "git push origin $b"')[0], "ask")  # words not read

    def test_a_repository_the_shell_expands_asks(self):
        self.private = True
        for command in ('git push "$URL" main', "git push $(cat url) main", "git push `cat u`",
                        "git push --repo=$R"):
            got = self.off(command)
            self.assertEqual(got[0], "ask", command)
            self.assertIn("isn't known", got[1])
        self.assertKind("ask", 'git push "$URL" main', cwd=self.lane)  # one push alone
        self.assertKind("none", 'git push origin "$b"', cwd=self.lane)

    def test_a_refspec_isn_t_read_as_a_url(self):
        self.private = True
        for command in ("git push origin fix:refs/heads/fix 2>&1 | tail -3",
                        "git push origin feat/x:refs/heads/feat/x | cat"):
            self.assertEqual(P.classify({"tool_name": "Bash", "cwd": self.lane, "tool_input": {
                "command": command, "dangerouslyDisableSandbox": True}})[0], "none")

    def test_a_sandbox_off_push_is_followed_to_where_it_runs(self):
        def off(command, cwd):
            return P.classify({"tool_name": "Bash", "cwd": cwd, "tool_input": {
                "command": command, "dangerouslyDisableSandbox": True}})
        quiet = os.path.join(self.tmp, "quiet")  # a repo whose one remote is a local folder
        git("init", "-q", quiet, cwd=self.tmp)
        git("remote", "add", "origin", os.path.join(self.tmp, "origin.git"), cwd=quiet)
        for cwd in (self.tmp, quiet):  # outside a repo, and inside another one
            for command in (f"cd {self.lane} && git push origin feat/x",
                            f"git -C {self.lane} push origin feat/x 2>&1 | tail -3",
                            f"bash -c 'cd {self.lane} && git push'",
                            'cd "$d" && git push origin feat/x'):
                with self.subTest(command=command, cwd=cwd):
                    self.assertEqual(off(command, cwd)[0], "ask")
        for feed in ("bash <<'EOF'\ngit push origin feat/x\nEOF", "bash <<< 'git push'",
                     "cat <<'EOF' | sh\ngit push\nEOF"):
            self.assertEqual(off(f"cd {self.lane} && {feed}", quiet)[0], "ask", feed)
            self.assertEqual(off(f"cd {quiet} && {feed}", self.lane)[0], "none", feed)
        self.assertEqual(off(f"git push {self.URL} x | cat", quiet)[0], "ask")
        self.assertEqual(off("git push origin x | cat", quiet)[0], "none")
        self.assertEqual(off("python3 t.py 'git push'", quiet)[0], "none")
        self.private = True
        self.assertEqual(off(f"cd {self.lane} && git push origin feat/x", self.tmp)[0], "none")


class Warned(Base):
    """A push that prompts anyway says in its prompt what the word lists found; one the guard
    has no other rule for prompts on a hit, and only then (Hayden's pick, 2026-12-15)."""

    OTHER = "git push origin feat/x"

    def setUp(self):
        super().setUp()
        self.lists(WORD)
        self.lane = self.lanes["feat-x"]

    def lane_commit(self, text, cwd=None):
        self.write("notes.md", text, cwd=cwd or self.lane)
        return self.commit("work", cwd=cwd or self.lane)

    def assertWarns(self, sha, command, cwd=None):
        reason = self.assertKind("ask", command, cwd=cwd)
        self.assertIn(f"commit {sha[:12]}'s patch", reason)
        self.assertNotIn(WORD.casefold(), reason.casefold())
        return reason

    def test_a_silent_push_prompts_on_a_hit_and_only_then(self):
        self.lane_commit("plain\n")
        self.assertKind("none", self.OTHER, cwd=self.lane)
        sha = self.lane_commit(f"the {WORD} client\n")
        self.assertWarns(sha, self.OTHER, cwd=self.lane)
        self.opt_in(False)
        self.assertWarns(sha, self.OTHER, cwd=self.lane)
        self.assertWarns(sha, f"git -C {self.lane} push origin feat/x", cwd=self.tmp)

    def test_a_flagged_repos_prompt_carries_the_hit(self):
        self.flag_private_fix("feat-x")
        self.lane_commit("plain\n")
        reason = self.assertKind("ask", self.OTHER, cwd=self.lane)
        self.assertNotIn("Warning", reason)
        sha = self.lane_commit(f"the {WORD} client\n")
        reason = self.assertWarns(sha, self.OTHER, cwd=self.lane)
        self.assertIn("private finding", reason)  # the flag's own reason stays
        self.assertIn("Warning", reason)

    def test_a_shared_lanes_other_push_carries_the_hit(self):
        sha = self.lane_commit(f"the {WORD} client\n", cwd=self.lanes["feat"])
        self.assertWarns(sha, "git push -u origin lane/feat")
        reason = self.assertWarns(sha, "git status && git push origin lane/feat")
        self.assertIn("HEAD", reason)  # it can't be read, so HEAD was scanned

    def test_a_hidden_push_with_the_sandbox_off_carries_the_hit(self):
        sha = self.lane_commit(f"the {WORD} client\n", cwd=self.lanes["feat"])
        kind, reason = P.classify({
            "tool_name": "Bash", "cwd": self.lanes["feat"],
            "tool_input": {"command": 'bash -c "git push origin lane/feat"',
                           "dangerouslyDisableSandbox": True}})
        self.assertEqual(kind, "ask")
        self.assertIn(f"commit {sha[:12]}'s patch", reason)

    def test_a_private_repo_is_not_scanned(self):
        self.private = True
        self.lane_commit(f"the {WORD} client\n")
        self.assertKind("none", self.OTHER, cwd=self.lane)

    def test_a_scan_that_cant_run_says_so(self):
        self.lane_commit("plain\n")
        with mock.patch.object(P, "TEXT_MAX", 10):
            self.assertIn("not scanned", self.assertKind("ask", self.OTHER, cwd=self.lane))
        P.publish_check()._LISTS.clear()
        with open(self.index, "w") as f:
            f.write(os.path.join(self.tmp, "missing-list") + "\n")
        self.assertIn("not scanned", self.assertKind("ask", self.OTHER, cwd=self.lane))
        self.flag_private_fix("feat")
        reason = self.assertKind("ask", self.OTHER, cwd=self.lane)
        self.assertIn("private finding", reason)
        self.assertIn("not scanned", reason)

    def test_a_commit_only_another_remote_holds_is_scanned(self):
        sha = self.lane_commit(f"the {WORD} client\n")
        for name in ("priv", "fork"):
            path = os.path.join(self.tmp, name + ".git")
            git("init", "-q", "--bare", "-b", "main", path, cwd=self.tmp)
            git("remote", "add", name, path, cwd=self.main)
        git("push", "-q", "priv", "feat/x", cwd=self.lane)
        git("fetch", "-q", "priv", cwd=self.main)
        self.assertWarns(sha, "git push fork feat/x", cwd=self.lane)  # fork: never fetched

    def test_a_hit_in_a_pushed_name_asks(self):
        bad = f"fix/{WORD.lower()}-x"
        git("switch", "-q", "-c", bad, cwd=self.lane)
        git("tag", f"v-{WORD.lower()}", cwd=self.lane)
        for c in ("git push", "git status && git push", "git push origin HEAD",
                  f"git push origin {bad}",
                  f"git push origin feat/x:{bad}", f"git push origin HEAD:refs/heads/{bad}",
                  "git push --all origin", "git push --tags origin", "git push --mirror origin",
                  f"git push origin v-{WORD.lower()}", f"git push origin tag v-{WORD.lower()}"):
            with self.subTest(command=c):
                reason = self.assertKind("ask", c, cwd=self.lane)
                self.assertIn("name", reason)
                self.assertNotIn(WORD.casefold(), reason.casefold())
        for c in (self.OTHER, f"git push origin {bad}:feat/x", f"git push origin :{bad}",
                  f"git push origin --delete {bad}"):
            with self.subTest(command=c):
                self.assertKind("none", c, cwd=self.lane)

    def test_a_hit_in_a_followed_tags_name_asks(self):
        tag = f"v-{WORD.lower()}"
        self.lane_commit("plain\n")
        git("tag", tag, cwd=self.lane)  # lightweight: git never follows one
        self.assertKind("none", "git push --follow-tags origin feat/x", cwd=self.lane)
        git("tag", "-f", "-a", "-m", "x", tag, cwd=self.lane)
        self.assertKind("none", self.OTHER, cwd=self.lane)
        for c in ("git push --follow-tags origin feat/x", "git push --all --follow-tags origin"):
            self.assertIn("name", self.assertKind("ask", c, cwd=self.lane))
        self.assertKind("none", "git push --follow-tags origin main", cwd=self.lane)  # not on main
        git("config", "push.followTags", "yes", cwd=self.main)
        self.assertIn("name", self.assertKind("ask", self.OTHER, cwd=self.lane))
        self.assertKind("none", "git push --no-follow-tags origin feat/x", cwd=self.lane)

    def test_a_repo_git_wont_read_says_so(self):
        """Exit 128, as for a repo another user owns, is no sign that nothing is sent."""
        self.lane_commit("plain\n")
        real = P.git

        def dubious(cwd, *args, ok=(0,), **kw):
            if args[0] == "rev-parse" and "--verify" in args and 128 not in ok:
                raise P.GitFail("git rev-parse exited 128: fatal: detected dubious ownership",
                                128, "fatal: detected dubious ownership")
            return b"" if args[0] == "rev-parse" and "--verify" in args else \
                real(cwd, *args, ok=ok, **kw)
        with mock.patch.object(P, "git", dubious):
            self.assertIn("not scanned", self.assertKind("ask", self.OTHER, cwd=self.lane))

    def test_many_addresses_never_push_a_hit_out_of_the_prompt(self):
        path = os.path.join(self.tmp, "upstream.git")
        git("init", "-q", "--bare", "-b", "main", path, cwd=self.tmp)
        git("remote", "add", "upstream", path, cwd=self.main)
        env = dict(GIT_ENV, GIT_AUTHOR_EMAIL="them@their-box.local")
        for _ in range(P.SHOWN + 2):
            subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "work"], cwd=self.lane,
                           env=env, check=True)
        git("push", "-q", "upstream", "feat/x", cwd=self.lane)
        git("fetch", "-q", "upstream", cwd=self.main)
        sha = self.lane_commit(f"the {WORD} client\n")
        reason = self.assertWarns(sha, self.OTHER, cwd=self.lane)
        self.assertIn("and 2 more", reason)

    def test_a_timeout_past_the_first_checks_asks(self):
        self.lane_commit("plain\n")
        late = mock.Mock(side_effect=P.GitFail("git log: TimeoutExpired"))
        with mock.patch.object(P, "device_commits", late):
            self.assertIn("not scanned", self.assertKind("ask", self.OTHER, cwd=self.lane))

    def test_past_the_shared_deadline_it_asks(self):
        self.lane_commit("plain\n")
        with mock.patch.object(P, "BUDGET", 0):
            self.assertKind("ask", self.OTHER, cwd=self.lane)

    def test_the_budget_fits_the_settings_timeout(self):
        with open(os.path.join(REPO, "settings.json")) as f:
            line = next(h["command"] for m in json.load(f)["hooks"]["PreToolUse"]
                        for h in m["hooks"] if "push-guard.sh" in h["command"])
        limit = int(line.split('"$t" ')[1].split()[0])
        self.assertLessEqual(P.BUDGET + 2, limit)

    def test_your_own_address_counts_in_text_but_not_as_the_identity(self):
        self.lists("me@example.org")
        git("config", "user.email", "Me@example.org", cwd=self.main)
        env = dict(GIT_ENV, GIT_AUTHOR_EMAIL="me@example.org",
                   GIT_COMMITTER_EMAIL="me@example.org")

        def commit(cwd, message):
            subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", message], cwd=cwd,
                           env=env, check=True)
        shared = self.lanes["feat"]
        commit(self.lane, "work")
        commit(shared, "work")
        self.assertKind("none", self.OTHER, cwd=self.lane)
        self.assertKind("pass", "git push origin lane/feat")  # a standing push too
        commit(self.lane, "ask me@example.org")
        self.assertIn("message", self.assertKind("ask", self.OTHER, cwd=self.lane))
        commit(shared, "ask me@example.org")
        self.assertKind("deny", "git push origin lane/feat")
        git("reset", "-q", "--soft", "HEAD~1", cwd=shared)
        git("config", "user.email", "other@example.org", cwd=self.main)
        self.assertKind("deny", "git push origin lane/feat")  # not the address git uses now


class PushConfig(Base):
    """Config the real push reads can send a plain `git push origin <b>` somewhere else, or add
    refs to it (each measured on git 2.43): those ask. Global config counts, since the push
    reads it."""

    def cfg(self, *args):
        git("config", *args, cwd=self.main)

    def test_a_push_refmap_asks(self):
        for value in ("refs/heads/lane/feat:refs/heads/main", "refs/heads/*:refs/heads/x/*"):
            self.cfg("remote.origin.push", value)
            reason = self.assertKind("ask", "git push origin lane/feat")
            self.assertIn("remote.origin.push", reason)
            self.assertKind("ask", "git push origin chore/lead", cwd=self.main)
            self.cfg("--unset-all", "remote.origin.push")
        self.assertKind("pass", "git push origin lane/feat")

    def test_push_default_upstream_to_another_branch_asks(self):
        self.cfg("branch.lane/feat.remote", "origin")
        self.cfg("branch.lane/feat.merge", "refs/heads/main")
        for mode in ("upstream", "tracking", "UpStream"):
            self.cfg("push.default", mode)
            self.assertKind("ask", "git push origin lane/feat")
        for mode in ("simple", "current", "matching", "nothing"):
            self.cfg("push.default", mode)
            self.assertKind("pass", "git push origin lane/feat")
        self.cfg("push.default", "upstream")
        self.cfg("branch.lane/feat.merge", "refs/heads/lane/feat")
        self.assertKind("pass", "git push origin lane/feat")

    def test_follow_tags_asks(self):
        for value in ("true", "yes", "1"):
            self.cfg("push.followTags", value)
            self.assertKind("ask", "git push origin lane/feat")
        self.cfg("push.followTags", "false")
        self.assertKind("pass", "git push origin lane/feat")

    def test_submodule_pushes_ask(self):
        for value in ("on-demand", "only"):
            self.cfg("push.recurseSubmodules", value)
            self.assertKind("ask", "git push origin lane/feat")
        self.cfg("push.recurseSubmodules", "check")
        self.assertKind("pass", "git push origin lane/feat")
        # whichever of the two keys comes last in config order wins (measured, git 2.43)
        self.cfg("submodule.recurse", "true")
        self.assertKind("ask", "git push origin lane/feat")
        self.cfg("--unset", "push.recurseSubmodules")
        self.assertKind("ask", "git push origin lane/feat")
        self.cfg("push.recurseSubmodules", "check")  # now after submodule.recurse
        self.assertKind("pass", "git push origin lane/feat")
        self.cfg("--unset", "push.recurseSubmodules")
        self.cfg("submodule.recurse", "false")
        self.assertKind("pass", "git push origin lane/feat")

    def test_a_push_url_other_than_the_fetch_url_asks(self):
        other = os.path.join(self.tmp, "other.git")
        self.cfg("remote.origin.pushurl", other)
        self.assertKind("ask", "git push origin lane/feat")
        self.cfg("--unset", "remote.origin.pushurl")
        with open(os.path.join(self.home, ".gitconfig"), "w") as f:
            f.write(f'[url "{other}"]\n\tpushInsteadOf = {os.path.join(self.tmp, "origin.git")}\n')
        self.assertKind("ask", "git push origin lane/feat")

    def test_a_second_url_asks(self):
        self.cfg("--add", "remote.origin.url", os.path.join(self.tmp, "other.git"))
        self.assertKind("ask", "git push origin lane/feat")

    def test_global_config_counts(self):
        with open(os.path.join(self.home, ".gitconfig"), "w") as f:
            f.write("[push]\n\tfollowTags = true\n")
        self.assertKind("ask", "git push origin lane/feat")

    def test_system_config_counts_outside_tests(self):
        """SYSTEM_CONFIG off is the tests' switch only: the hook reads system config."""
        self.assertNotIn("GIT_CONFIG_NOSYSTEM", P.git_env(real_config=True, system=True))
        self.assertEqual(P.git_env(real_config=True, system=False)["GIT_CONFIG_NOSYSTEM"], "1")

    def test_a_config_that_cant_be_read_asks(self):
        with open(os.path.join(self.home, ".gitconfig"), "w") as f:
            f.write("[push\n")
        self.assertKind("ask", "git push origin lane/feat")


class Failures(Base):
    def test_a_garbled_lane_record_asks(self):
        with open(os.path.join(self.common, "lanes", "feat", "lane.json"), "w") as f:
            f.write("{")
        self.assertKind("ask", "git push origin feat/x")
        with open(os.path.join(self.common, "lanes", "feat", "lane.json"), "w") as f:
            f.write("[]")
        self.assertKind("ask", "git push origin feat/x")

    def test_an_unreadable_lane_record_or_config_asks(self):
        rec = os.path.join(self.common, "lanes", "feat", "lane.json")
        os.remove(rec)
        os.makedirs(rec)  # a dir where the file should be
        self.assertKind("ask", "git push origin feat/x")
        os.rmdir(rec)  # its folder stands: the lane lost its record
        self.assertIn("record is missing", self.assertKind("ask", "git push origin feat/x"))
        os.rmdir(os.path.dirname(rec))
        self.assertKind("none", "git push origin feat/x")  # no folder: no lane
        os.remove(self.config_path())
        os.makedirs(self.config_path())
        self.assertKind("ask", "git push origin feat/x")
        os.rmdir(self.config_path())
        self.assertKind("none", "git push origin feat/x")  # no config: not opted in

    def test_a_git_failure_after_a_push_matched_asks(self):
        with mock.patch.object(P, "GIT_WAIT", 1e-6):
            for cwd in (self.lanes["feat"], self.main):
                self.assertKind("ask", "git push origin feat/x", cwd=cwd)

    def test_outside_a_repo_stays_quiet(self):
        self.assertKind("none", "git push origin lane/feat", cwd=self.tmp)


class Nested(Base):
    """A push the parser doesn't see as a git push (inside a one-liner, piped or fed to a
    shell, git-push) can publish only with the sandbox off: the bare form is the one call that
    runs outside with the GitHub login. So push text asks only on a sandbox-off call (Hayden's
    pick, 2026-12-05); inside the sandbox it gets no output and fails on the missing login."""

    HIDDEN = ('bash -c "git push origin lane/feat"', "sh -c 'git push origin main'",
              "zsh -c 'cd x && git push origin main'", "git-push origin main",
              "/usr/lib/git-core/git-push origin main", "$(git --exec-path)/git-push origin main",
              'eval "git push origin main"', "bash <<< 'git push origin main'",
              "echo 'git push origin main' | sh", "bash <<'EOF'\ngit push origin main\nEOF",
              "cat <<'EOF' | sh\ngit push origin main\nEOF", "env -S 'git push origin main'",
              "git rebase --exec='git push origin main' HEAD~1")
    MENTIONS = ('grep -n "git push" notes.md', "rg -S 'git push' hooks",
                "git log -S 'git push' --oneline",
                "bash -n hooks/push-guard.sh && grep -n 'git push' CLAUDE.md",
                "echo 'git push' > notes.md")
    PROSE = ("git commit -m push", "git log --grep push",
             "gh pr create --title t --body \"$(cat <<'EOF'\nRuns git status first.\n"
             "Then we push the branch.\nEOF\n)\"")

    def sandbox_off(self, command, cwd=None):
        return P.classify({"tool_name": "Bash", "cwd": cwd or self.lanes["feat"],
                           "tool_input": {"command": command,
                                          "dangerouslyDisableSandbox": True}})

    def test_inside_the_sandbox_push_text_gets_no_output(self):
        for c in self.HIDDEN + self.MENTIONS:
            self.assertKind("none", c)

    def test_sandbox_off_push_text_asks(self):
        for c in self.HIDDEN + self.MENTIONS:
            self.assertEqual(self.sandbox_off(c)[0], "ask", c)
            self.assertEqual(self.sandbox_off(c, cwd=self.main)[0], "ask", c)

    def test_sandbox_off_push_text_is_git_then_push_anywhere(self):
        """Hayden's pick (2026-12-05): the word git with the word push anywhere after it, the
        loose rule, after a stricter command-shape pattern drew findings three rounds running.
        Prose naming both asks with the sandbox off; a PR body goes by --body-file instead,
        which runs bare and leaves the body out of the command text."""
        for c in self.PROSE + (
                "bash -c 'git -C \"my dir\" push origin main'",
                "bash -c 'git -C my\\ dir push origin main'",
                "bash <<'EOF'\ngit \\\n  push origin main\nEOF",
                "git --no-pager -c a=b push origin main",
                "git --no-pager log --grep push"):
            self.assertEqual(self.sandbox_off(c)[0], "ask", c)
        for c in ("gh pr create --draft --title t --body-file body.md", "git status",
                  "git status && echo pushed",
                  "echo pushed", "gitpush x", "git pushx", "legit push"):
            self.assertEqual(self.sandbox_off(c)[0], "none", c)

    def test_push_text_is_read_in_linear_time(self):
        """A pattern with `.*` between the words rescanned the text from each git word: 64 KiB
        of them took 5 s, in the hook and in the shim's fallback."""
        for text in ("git " * 16000, "git\n" * 16000 + "pus", "push " * 12000 + "git"):
            start = time.monotonic()
            self.assertFalse(P.push_words(text))
            self.assertLess(time.monotonic() - start, 0.5)
        self.assertTrue(P.push_words("git " * 16000 + "push"))

    def test_sandbox_off_needs_an_opted_in_place_and_push_text(self):
        self.assertEqual(self.sandbox_off("ls -la")[0], "none")
        self.assertEqual(self.sandbox_off('bash -c "git push origin x"',
                                          cwd=self.lanes["feat-x"])[0], "none")
        self.opt_in(False)
        self.assertEqual(self.sandbox_off('bash -c "git push origin x"')[0], "none")

    def test_sandbox_off_plain_push_is_judged_as_usual(self):
        self.assertEqual(self.sandbox_off("git push origin lane/feat")[0], "pass")
        self.assertEqual(self.sandbox_off("git push origin main")[0], "ask")

    def test_a_parsed_push_that_isnt_plain_asks_in_the_sandbox_too(self):
        for c in ("git push -u origin lane/feat", "cd . && git push origin lane/feat",
                  "eval git push origin lane/feat"):
            self.assertKind("ask", c)


class Paths(unittest.TestCase):
    def test_config_and_flag_paths_match_lanelib(self):
        L = load(LANELIB, "lanelib")
        tmp = os.path.realpath(tempfile.mkdtemp(prefix="push-guard-paths-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        common = os.path.join(tmp, "repo", ".git")
        repo = L.Repo(os.path.join(tmp, "repo"), common)
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": os.path.join(tmp, "st")}), \
                mock.patch.object(P, "STATE", os.path.join(tmp, "st", "dotclaude")):
            self.assertEqual(P.config_path(repo.common_dir), repo.config_path)
            self.assertEqual(P.private_fix_path(repo.common_dir, "pc-a"),
                             repo.private_fix_path("pc-a"))


class GitHubRemote(unittest.TestCase):
    def test_owner_and_name_from_each_url_form(self):
        for url in ("https://github.com/o/n.git", "https://github.com/o/n",
                    "git@github.com:o/n.git", "ssh://git@github.com/o/n.git",
                    "https://x@github.com/o/n.git"):
            self.assertEqual(P.github_repo(url), ("o", "n"), url)
        for url in ("https://gitlab.com/o/n.git", "/tmp/origin.git", "file:///x",
                    "https://github.com/o", "https://github.com/o/n/x",
                    "https://github.com.evil/o/n", "https://github.com/../n"):
            self.assertIsNone(P.github_repo(url), url)


class Shim(unittest.TestCase):
    """The shim fails closed to an ask for any git push when the module can't run."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="push-guard-shim-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        shutil.copy(SHIM, os.path.join(self.tmp, "push-guard.sh"))
        with open(os.path.join(self.tmp, "push_guard.py"), "w") as f:
            f.write("raise SystemExit(3)\n")

    def run_shim(self, command, env=None):
        event = json.dumps({"tool_name": "Bash", "cwd": self.tmp,
                            "tool_input": {"command": command}})
        p = subprocess.run(["bash", os.path.join(self.tmp, "push-guard.sh")], input=event,
                           capture_output=True, text=True, env=env)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout) if p.stdout.strip() else None

    def test_a_path_without_cat_still_judges_the_event(self):
        # The shim reads the event with a builtin: a PATH holding no cat (a Mac's /usr/bin;
        # here one dir holding only bash, python3 and readlink) still hands it to the module.
        tools = os.path.join(self.tmp, "tools")
        os.makedirs(tools)
        os.symlink(shutil.which("bash"), os.path.join(tools, "bash"))
        os.symlink(sys.executable, os.path.join(tools, "python3"))
        os.symlink(shutil.which("readlink"), os.path.join(tools, "readlink"))
        self.assertIsNone(shutil.which("cat", path=tools))
        with open(os.path.join(self.tmp, "push_guard.py"), "w") as f:
            f.write("import json, sys\n"
                    "cmd = json.loads(sys.stdin.read())['tool_input']['command']\n"
                    "print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse',"
                    " 'permissionDecision': 'ask', 'permissionDecisionReason': 'saw ' + cmd}}))\n")
        out = self.run_shim("git push --force origin lane/feat", env=dict(os.environ, PATH=tools))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecisionReason"],
                         "saw git push --force origin lane/feat")

    def test_a_socket_stdin_is_read(self):
        # Opening /dev/stdin by path fails with ENXIO on a socket (Linux's /proc/self/fd/0);
        # the shim reads fd 0 itself, so a socketpair event reaches the module, and a large one
        # stays inside the settings line's 15-second timeout (2.2 s at worst on a loaded machine).
        import socket
        with open(os.path.join(self.tmp, "push_guard.py"), "w") as f:
            f.write("import json, sys\n"
                    "cmd = json.loads(sys.stdin.read())['tool_input']['command']\n"
                    "print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse',"
                    " 'permissionDecision': 'ask', 'permissionDecisionReason': cmd[-40:]}}))\n")
        for command in ("git push --force origin lane/feat", "x" * 1_000_000 + " git push"):
            event = json.dumps({"tool_name": "Bash", "cwd": self.tmp,
                                "tool_input": {"command": command}}).encode()
            a, b = socket.socketpair()
            with a, b:
                start = time.monotonic()
                p = subprocess.Popen(["bash", os.path.join(self.tmp, "push-guard.sh")],
                                     stdin=b, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True)
                a.sendall(event)
                a.shutdown(socket.SHUT_WR)
                stdout, stderr = p.communicate(timeout=15)
                elapsed = time.monotonic() - start
            self.assertEqual(p.returncode, 0, stderr)
            out = json.loads(stdout)["hookSpecificOutput"]
            self.assertEqual(out["permissionDecisionReason"], command[-40:])
            self.assertLess(elapsed, 12, len(command))

    def test_a_read_error_or_a_nul_byte_is_refused(self):
        # A failed read (here a closed fd 0) leaves read's variable unset, which set -u turned
        # into exit 1 and no output; read -d '' stops at a NUL, which hid the rest of the
        # command (JSON writes NUL as \u0000, so no real event holds one). Both deny.
        shim = os.path.join(self.tmp, "push-guard.sh")
        p = subprocess.run(["bash", "-c", 'exec bash "$0" <&-', shim], capture_output=True,
                           text=True, timeout=10, env=dict(os.environ, input="x"))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
        # under a UTF-8 locale bash's read took the byte after a lead byte (\xe2) as part of
        # the character, never as the delimiter: the shim reads bytes, in the C locale
        for nul in (b"\x00", b"\xe2\x00"):
            event = b'{"tool_input": {"command": "echo ' + nul + b'; git push origin main"}}'
            p = subprocess.run(["bash", shim], input=event, capture_output=True, timeout=10,
                               env=dict(os.environ, LANG="C.UTF-8", LC_ALL="C.UTF-8"))
            self.assertEqual(p.returncode, 0, p.stderr)
            out = json.loads(p.stdout)["hookSpecificOutput"]
            self.assertEqual(out["permissionDecision"], "deny", nul)
            self.assertIn("NUL", out["permissionDecisionReason"])

    def test_the_fallback_asks_when_grep_cannot_run(self):
        # The fallback's push match runs grep, no builtin: a PATH holding none (bash, python3
        # and readlink only) makes the match fail, which must ask on a push, not pass it.
        tools = os.path.join(self.tmp, "tools")
        os.makedirs(tools)
        for name, path in (("bash", shutil.which("bash")), ("python3", sys.executable),
                           ("readlink", shutil.which("readlink"))):
            os.symlink(path, os.path.join(tools, name))
        self.assertIsNone(shutil.which("grep", path=tools))
        out = self.run_shim("git push origin lane/feat", env=dict(os.environ, PATH=tools))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_an_empty_event_is_refused(self):
        shim = os.path.join(self.tmp, "push-guard.sh")
        for raw in ("", "   \n", " \t\n" * 20000):  # the last within the hook's timeout
            with self.subTest(raw=raw[:8]):
                p = subprocess.run(["bash", shim], input=raw, capture_output=True, text=True,
                                   timeout=4)
                out = json.loads(p.stdout)["hookSpecificOutput"]
                self.assertEqual(out["permissionDecision"], "deny")
                self.assertIn("got no hook event", out["permissionDecisionReason"])

    def test_a_broken_module_asks_on_a_push(self):
        for c in ("git push origin lane/feat", "cd x && git  push origin y",
                  "git -C . push origin y", "git-push origin y",
                  "/usr/lib/git-core/git-push origin y"):
            out = self.run_shim(c)
            self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "ask", c)

    def test_the_fallback_reads_a_long_command_fast(self):
        start = time.monotonic()
        self.assertIsNone(self.run_shim("git " * 16000 + "pushx"))  # past the *push* prefilter
        self.assertLess(time.monotonic() - start, 3)
        out = self.run_shim("git " * 16000 + "push")
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_the_fallback_reads_every_json_control_escape_as_space(self):
        """JSON writes a form feed, backspace or vertical tab as \\f, \\b or \\u000b, whose last
        letter would glue the words together; the module reads them as space."""
        for sep in ("\x0c", "\x08", "\x0b", "\x1f", "\x7f"):
            out = self.run_shim(f"git{sep}push origin main")
            self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "ask", repr(sep))
        start = time.monotonic()
        self.run_shim('\\"' * 16000 + " git push")
        self.assertLess(time.monotonic() - start, 3)

    def test_a_broken_module_leaves_the_rest_alone(self):
        for c in ("ls", "git status", "git pushx", "echo pushed"):
            self.assertIsNone(self.run_shim(c), c)

    def test_the_real_module_runs_through_the_shim(self):
        event = json.dumps({"tool_name": "Bash", "cwd": self.tmp,
                            "tool_input": {"command": "git push origin x"}})
        p = subprocess.run(["bash", SHIM], input=event, capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stdout), (0, ""), p.stderr)  # no repo: nothing


class SettingsEntry(unittest.TestCase):
    """settings.json's PreToolUse line: a prefilter on git ... push, then the shim under a
    timeout; a missing, failed or timed-out shim asks instead of blocking or passing."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="push-guard-settings-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        with open(os.path.join(REPO, "settings.json"), encoding="utf-8") as f:
            entries = json.load(f)["hooks"]["PreToolUse"]
        (self.command,) = [h["command"] for e in entries for h in e["hooks"]
                           if "push-guard.sh" in h["command"]]
        (self.entry,) = [e for e in entries
                         if any("push-guard.sh" in h["command"] for h in e["hooks"])]

    def run_line(self, command, home):
        event = json.dumps({"tool_name": "Bash", "cwd": self.tmp,
                            "tool_input": {"command": command}})
        env = dict(os.environ, HOME=home)
        p = subprocess.run(["bash", "-c", self.command], input=event, env=env,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout) if p.stdout.strip() else None

    def test_it_matches_bash_with_room_for_its_timeout(self):
        self.assertEqual(self.entry["matcher"], "Bash")
        self.assertIn('"$t" 15 bash', self.command)
        self.assertGreater(self.entry["hooks"][0]["timeout"], 15)

    def test_a_missing_shim_asks_on_a_push_only(self):
        out = self.run_line("git push origin lane/feat", self.tmp)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "ask")
        self.assertIsNone(self.run_line("git status", self.tmp))

    def test_the_installed_shim_runs(self):
        hooks = os.path.join(self.tmp, ".claude", "hooks")
        os.makedirs(hooks)
        os.symlink(SHIM, os.path.join(hooks, "push-guard.sh"))
        self.assertIsNone(self.run_line("git push origin lane/feat", self.tmp))  # no repo here

    def test_the_lane_init_opt_in_asks(self):
        with open(os.path.join(REPO, "settings.json"), encoding="utf-8") as f:
            ask = json.load(f)["permissions"]["ask"]
        self.assertIn("Bash(lane init *--push-ok*)", ask)

if __name__ == "__main__":
    unittest.main()
