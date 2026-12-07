"""hooks/push_guard.py and its shim: the standing OK to push the lead branch, or a shared lane's
own branch, holds only for the plain pushes the guard checks; every other push from those places
asks, and a private denylist hit in a public repo's pushed range is refused.

Every denylist word here is invented (WORD); the state dir and the index are patched in process,
and GitHub's answer on public or private is a patched function, so no test reads a real list or
calls gh."""
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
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
REAL_REPO_PRIVATE = P.repo_private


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
                      mock.patch.object(P, "repo_private", lambda *a: self.private),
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
        self.assertKind("pass", "git push origin chore/lead", cwd=self.main)
        self.assertKind("pass", "git push origin lane/feat", cwd=self.lanes["feat"])
        self.assertKind("none", "git push origin feat/x", cwd=self.lanes["feat-x"])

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
        """The real repo_private runs gh for a github.com URL: an error, a missing gh and a
        'false' all scan; only 'true' skips the scan."""
        self.lane_commit("notes.md", f"{WORD}\n")
        git("remote", "set-url", "origin", "https://github.com/o/n.git", cwd=self.main)
        for gh, kind in ((self.fake_gh("exit 1"), "deny"), (os.path.join(self.tmp, "no-gh"), "deny"),
                         (self.fake_gh("echo false"), "deny"), (self.fake_gh("echo true"), "pass")):
            with mock.patch.object(P, "repo_private", REAL_REPO_PRIVATE), \
                    mock.patch.object(P, "GH", gh):
                self.assertKind(kind, "git push origin lane/feat", cwd=self.lane)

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
        os.rmdir(rec)
        self.assertKind("none", "git push origin feat/x")  # no record: no lane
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
        import time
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
        # stays well inside the settings line's 15-second timeout.
        import socket
        import time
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
            self.assertLess(elapsed, 5, len(command))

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
        import time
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
        import time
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
