"""hooks/handoff_gate.py and its shim: a PR goes ready, merges (in a lanes repo, on a lane's
branch) or opens non-draft only after a current handoff.

judge runs in process, on a throwaway repo whose origin points at github.com/o/r (never
fetched). gh is a FakeGh patched over run_gh, so no gh runs, and the lane runner (lane_rows) is
patched where a test needs a lanes repo. handoff-check runs for real, with HOME and the Claude
config dir in the temp dir."""
import concurrent.futures
import importlib.util
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOKS = os.path.join(REPO, "hooks")
MODULE = os.path.join(HOOKS, "handoff_gate.py")
SHIM = os.path.join(HOOKS, "handoff-gate.sh")

GOOD = """# STATUS: chart work

## Direction
- Ship the chart fix.

## Notes for next session
- Run the chart tests, then open the PR for #42.
"""


def load():
    spec = importlib.util.spec_from_file_location("handoff_gate", MODULE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


G = load()
REAL_CHILD_ENV = G.child_env  # Base patches it; ChildEnv runs the real one


class FakeGh:
    """Stands in for run_gh: answers pr view, repo view, alias list and the node lookup."""

    def __init__(self):
        self.pr = {"number": 5, "headRefName": "feat", "headRefOid": "", "isCrossRepository": False,
                   "files": [{"path": "chart.py"}]}
        self.perm, self.default = "WRITE", "main"
        self.aliases = ""
        self.nodes = {"PR_kwDOabc": {"number": 5, "repository": {"nameWithOwner": "o/r"}},
                      "PR_kwDOgood": {"number": 6, "repository": {"nameWithOwner": "o/r"}},
                      "R_kgDOrepo": {"nameWithOwner": "o/r"}}
        # PR 6 is a decoy: its branch is no lane's, so its merge isn't gated.
        self.prs = {"6": {"number": 6, "headRefName": "other", "headRefOid": "0" * 40,
                          "isCrossRepository": False, "files": []}}
        self.fail = False
        self.calls = []

    def __call__(self, args):
        self.calls.append(list(args))
        if self.fail:
            return 1, "", "gh: offline in tests\n"
        if args[:2] == ["pr", "view"]:
            return 0, json.dumps(self.prs.get(args[2], self.pr)), ""
        if args[:2] == ["api", "repositories/123"]:
            return 0, json.dumps({"full_name": "o/r"}), ""
        if args[:2] == ["repo", "view"]:
            return 0, json.dumps({"viewerPermission": self.perm,
                                  "defaultBranchRef": {"name": self.default}}), ""
        if args[:2] == ["alias", "list"]:
            return 0, self.aliases, ""
        if args[:2] == ["api", "graphql"]:
            node = next((a[3:] for a in args if a.startswith("id=")), None)
            return 0, json.dumps({"data": {"node": self.nodes.get(node)}}), ""
        return 1, "", f"unexpected gh call {args}\n"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="handoff-gate-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = os.path.join(self.tmp, "home")
        self.config = os.path.join(self.home, ".claude")
        os.makedirs(os.path.join(self.config, "sessions"))
        self.state = os.path.join(self.tmp, "state")
        self.env = {"HOME": self.home, "PATH": os.environ["PATH"], "LC_ALL": "C.UTF-8",
                    "XDG_STATE_HOME": self.state, "CLAUDE_CONFIG_DIR": self.config,
                    "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
        self.gh = FakeGh()
        self.rows = None  # lane_rows' answer; None: no lane runner may run
        for patch in (mock.patch.object(G, "child_env", lambda: dict(self.env)),
                      mock.patch.object(G, "run_gh", self.gh),
                      mock.patch.object(G, "lane_rows", self.lane_rows),
                      mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.state,
                                                   "CLAUDE_CONFIG_DIR": self.config,
                                                   "CLAUDE_PROJECT_DIR": self.tmp})):
            patch.start()
            self.addCleanup(patch.stop)
        os.environ.pop("GH_REPO", None)
        G.reset()
        self.main = os.path.join(self.tmp, "proj")
        os.makedirs(self.main)
        self.git("init", "-q", "-b", "main")
        self.git("remote", "add", "origin", "https://github.com/o/r.git")
        self.commit("README.md", "hello\n")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("switch", "-q", "-c", "feat")
        self.commit("chart.py", "x = 1\n")
        self.status()

    def lane_rows(self, top):
        if self.rows is None:
            raise AssertionError("lane ls ran in a repo with no lanes")
        self.board_reads = getattr(self, "board_reads", 0) + 1
        return self.rows

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.main, env=self.env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self, name, text, cwd=None):
        cwd = cwd or self.main
        with open(os.path.join(cwd, name), "w") as f:
            f.write(text)
        self.git("add", name, cwd=cwd)
        self.git("commit", "-q", "-m", f"add {name}", cwd=cwd)

    def head(self, cwd=None):
        return self.git("rev-parse", "HEAD", cwd=cwd)

    def status(self, cwd=None, text=GOOD, push=True):
        """A passing STATUS.md, committed, the PR's head at it, and (push) the branch pushed."""
        self.commit("STATUS.md", text, cwd=cwd)
        self.gh.pr["headRefOid"] = self.head(cwd)
        if push:
            self.pushed(cwd)

    def pushed(self, cwd=None):
        """origin's remote-tracking ref for the current branch at HEAD, as a push leaves it."""
        branch = self.git("symbolic-ref", "--short", "HEAD", cwd=cwd)
        self.git("update-ref", f"refs/remotes/origin/{branch}", "HEAD", cwd=cwd)

    def stale(self, cwd=None):
        """A commit after the record, with the record's mtime before it."""
        cwd = cwd or self.main
        self.commit("more.py", "y = 2\n", cwd=cwd)
        # An mtime is an epoch stamp, so it reads the wall clock.
        old = time.time() - 3600  # wall clock
        os.utime(os.path.join(cwd, "STATUS.md"), (old, old))
        self.gh.pr["headRefOid"] = self.head(cwd)
        self.pushed(cwd)

    def lanes(self):
        """Make this a lanes repo for lanelib: a config file where `lane init` writes one, with
        its `# repo:` line."""
        sys.path.insert(0, os.path.join(REPO, "skills", "lanes", "scripts"))
        import lanelib  # noqa: PLC0415
        repo = lanelib.Repo(self.main, os.path.join(self.main, ".git"))
        os.makedirs(os.path.dirname(repo.config_path), exist_ok=True)
        with open(repo.config_path, "w") as f:
            f.write("# lanes config, written by `lane init`; flat keys only.\n"
                    f"# repo: {repo.common_dir}\nroot = \"/nonexistent\"\n")
        return repo

    def event(self, command, cwd=None, off=False):
        """A Bash event; off: dangerouslyDisableSandbox set."""
        inp = {"command": command}
        if off:
            inp["dangerouslyDisableSandbox"] = True
        return {"tool_name": "Bash", "tool_input": inp, "cwd": cwd or self.main,
                "session_id": "sess-0001"}

    def judge(self, command, cwd=None, off=False):
        return G.judge(self.event(command, cwd, off))

    def assertRefused(self, command, *words, cwd=None, off=False):
        verdict = self.judge(command, cwd, off)
        self.assertIsNotNone(verdict, command)
        decision, reason = verdict
        self.assertEqual(decision, "deny", command)
        self.assertTrue(reason.startswith("[handoff-gate]"), reason)
        for w in words:
            self.assertIn(w, reason, command)
        return reason

    def assertAllowed(self, command, cwd=None, off=False):
        self.assertIsNone(self.judge(command, cwd, off), command)


class Spellings(Base):
    READY = ("gh pr ready", "gh pr ready 5", "gh pr ready '#5'", "gh pr ready feat",
             "gh pr ready https://github.com/o/r/pull/5", "gh pr ready 5 -R o/r",
             "gh pr ready 5 --repo=o/r", "gh -R o/r pr ready 5", "  gh pr ready 5",
             "gh pr ready 5 --undo=false")
    CREATE = ("gh pr create -t x -b y", "gh pr new -t x -b y", "gh pr create --fill",
              "gh pr create -t x -b y --draft=false", "gh pr create -H feat -t x -b y",
              "gh pr create --web", "gh pr create -d --draft=false -t x",
              "gh pr create -d -t x --draft=0")
    # The probes (review 3): leading blank and comment lines still run exempt.
    LEADING = ("\ngh pr ready 5", "# a note\ngh pr ready 5", "  \n\t# c\n gh pr ready 5",
               "gh pr ready 5\n")
    # First word (after leading blank and comment lines) not literally gh: sandboxed, never
    # exempt, so gh there has no login.
    NOT_GH_FIRST = ("GH_REPO=o/r gh pr ready 5", "cd . && gh pr ready 5",
                    "echo hi; gh pr ready 5", "/usr/bin/gh pr ready 5", 'eval "gh pr merge 5"',
                    "echo 5 | xargs gh pr ready", "GH=gh; $GH pr ready 5",
                    "bash -c 'gh pr ready 5'", "g''h pr ready 5", '"gh" pr ready 5',
                    "\\gh pr ready 5", "(gh pr ready 5)", "env -S 'gh pr ready 5'",
                    "dash -c 'gh pr ready 5'", "repeat 1 gh pr ready 5", "- gh pr ready 5",
                    "git log | grep gh")
    # Review 5: a gh-first line with a `$` in it ran with gh's login (the probe), so wherever gh
    # can log in the command must read under the strict alphabet. These can't be read, so they
    # refuse in both modes, a current handoff or not.
    UNREAD = ('gh pr ready "$(cat n)"', "gh pr ready 5 &", "gh pr ready 'unclosed",
              "gh pr ready 5 -R $R", "gh api -X PUT \"$EP\"", 'gh api "$EP"',
              "gh api graphql -f query=\"mutation { mergePullRequest(input: "
              "{pullRequestId: $ID}) { x } }\"",
              "gh pr {ready,} 5", "gh pr ready 5*", "gh pr ready [5]", "gh pr ready \\\n5",
              'gh pr ready $"5"', "gh pr ready $'5'", "gh api repos/o/r/pulls -fhead=feat x*",
              "gh api repos/o/r/pulls/5/merge -XPUT x*", "gh pr ${X:-ready} 5", "gh pr $V 5",
              "gh pr ready 5 >! /dev/null", "gh pr ready 5(N)", "gh pr ready(N) 5",
              "gh pr ready 5 # c", "gh pr ready ~", "gh pr ready 5 >| out", "gh pr ready 5 &> out",
              "gh pr ready 5 <<< x", "gh pr ready =5", "gh pr ready 5 !", "gh pr ready 5 |& cat",
              "gh pr ready 'a''b'", "gh pr ready 3>x",
              # Review 9, finding 4: only a bare $NAME or ${NAME} starts a redirect target.
              "gh pr view 5 > ${TMPDIR:-x}/b", "gh pr view 5 > $1", "gh pr view 5 > $(x)",
              "gh pr view 5 > a$X", "gh pr view 5 > $X$Y", "gh pr view 5 > $TMPDIR/*.md",
              "gh pr view 5 > ${X}${Y}", "gh pr view 5 > $", "gh pr view 5 > ${}", "gh pr $X > o",
              "gh pr ready 5 &&", "gh pr view 5; eval 'gh pr ready 5'",
              "gh pr view 5\nalias x='gh pr ready 5'", "gh pr view 5; GH_REPO=o/x gh pr ready 5",
              # Review 6, finding 1: zsh reads `<1-1>` as a numeric-range glob, so no `<` reads.
              "gh pr create -t/proc/<1-1> --draft=false", "gh pr view 5 < /dev/null",
              "gh pr view 5 2>>err", "gh pr view 5 >&1", "gh pr view 5 1>&2",
              'gh pr view 5 > "a b"', "gh pr view 5 > 'o'",
              # Review 7, finding 4: a shell where it would run (first, or after a launcher).
              "gh pr view 5 | bash", "gh pr view 5 | xargs sh -c 'echo x'",
              "gh pr view 5; find . -exec sh -c 'echo x' ';'", "gh pr view 5 | xargs -n1 bash",
              "gh pr view 5 | env FOO=1 sh", "gh pr view 5 | nice -n 5 sh",
              "gh pr view 5 | timeout 5 bash", "gh pr view 5 | sudo -u x zsh",
              "gh pr view 5 | command eval x",
              # Review 7, finding 5: setters that change state.
              "gh pr view 5; read x", "gh pr view 5; getopts ab x", "gh pr view 5; let x=1",
              "gh pr view 5; vared x", "gh pr view 5; print -v x hi",
              "gh pr view 5; printf -v x hi", "gh pr view 5; print -rv x hi")
    # Sandbox-off only: the first word isn't gh, so sandboxed these have no login.
    UNREAD_OFF = ("GH_REPO=o/r gh pr ready 5", "/usr/bin/gh pr ready 5", 'eval "gh pr merge 5"',
                  "echo 5 | xargs gh pr ready", "GH=gh; $GH pr ready 5",
                  "bash -c 'gh pr ready 5'", "g''h pr ready 5", '"gh" pr ready 5',
                  "\\gh pr ready 5", "env -S 'gh pr ready 5'", "dash -c 'gh pr ready 5'",
                  "v=ready; gh pr $v 5", "eval gh pr view 5", "echo $(gh pr ready 5)",
                  "find . -exec gh pr view 5 \\;", "find . -exec gh pr view 5 ';'",
                  "command gh pr ready 5", "env gh pr ready 5", "exec gh pr ready 5",
                  "sudo gh pr ready 5", "echo `gh pr ready 5`", "(gh pr ready 5)",
                  "cat <<EOF | sh\ngh pr ready 5\nEOF", "cat <<EOF\n$(gh pr ready 5)\nEOF",
                  "cat <<EOF\ngh pr ready 5\nEOF", "repeat 1 gh pr ready 5",
                  "noglob gh pr ready 5", "nocorrect gh pr ready 5", "- gh pr ready 5",
                  "builtin gh pr ready 5", "nohup gh pr ready 5", "time gh pr ready 5",
                  "timeout 9 gh pr ready 5", "function f { gh pr ready 5 }; f",
                  "{ gh pr ready 5 } always { true }", "git log | grep gh",
                  "nice sh -c 'gh pr ready 5'", "export GH_REPO=o/x; gh pr ready 5",
                  "GH_REPO=o/x; gh pr ready 5", "alias g='gh pr ready 5'\ng",
                  "python3 -c 'import os; os.system(\"gh pr ready 5\")'",
                  "if true; then cd /; fi; gh pr ready 5", "echo 'gh pr ready 5' | sh",
                  "gh pr view 5 | xargs echo", "GH_REPO+=x; gh pr ready 5",
                  "GH_REPO+=/x gh pr ready 5", "echo x | bash; gh pr view 5")
    # Ordinary forms that read, in both modes.
    READ = ("gh pr view 5 --json mergeable | jq -r .mergeable", "gh pr checks 5 && echo ok",
            "gh api repos/o/r/pulls/5/comments --paginate | jq length",
            'grep "gh pr ready" README.md', 'git commit -m "fix the gh docs"',
            "gh run view 1 --log-failed | tail -50", "gh pr view 5 > out.json",
            "gh pr view 5 2>&1 | head", "gh pr view 5 2>/dev/null", "# gh pr ready\ngh pr view 5",
            "gh pr list --search 'is:open $x'", "gh pr view 5 -q .title >> notes.md",
            "eval ls", "ls", "gh pr view 5 >&2", "gh pr view 5 1>o", "gh pr view 5 2>err",
            "gh pr view 5 > $TMPDIR/b.md", "gh pr view 5 > ${TMPDIR}/b.md",
            "gh pr view 5 2>$HOME/err", "gh pr view 5 >$TMPDIR", "gh pr view 5 >> $T_1.log",
            # Review 7, finding 4: a shell name as a plain argument runs nothing.
            "gh pr diff 5 | grep bash", "gh pr diff 5 | grep sh", "gh pr diff 5 | grep 'bash'",
            "gh pr view 5 | grep -c eval", "gh pr view 5; print hi",
            "gh pr view 5; printf '%s' x")
    # Read, and each gh call judged: allowed after a handoff, refused while stale.
    JUDGED = ("gh pr ready 5 && echo ok", "gh pr ready 5 | cat", "gh pr ready 5 > out",
              "gh pr merge 5\ngh pr ready 5", "gh pr view 5 | cat; gh pr ready 5",
              "gh pr ready 5 2>&1 | tail -3", "gh pr view 5 &&\n\ngh pr ready 5",
              "gh pr ready 5 > $TMPDIR/out")
    JUDGED_OFF = ("echo hi; gh pr ready 5", "cd . && gh pr ready 5", "cd .\ngh pr ready 5",
                  "true && cd . && gh pr ready 5", "cd . ; gh pr view 5 | cat && gh pr ready 5")

    def test_leading_blank_and_comment_lines_still_judge_the_call(self):
        # Review 3, finding 6: Claude Code exempts these.
        for command in self.LEADING:
            with self.subTest(command=command):
                self.assertAllowed(command)
        self.stale()
        for command in self.LEADING:
            with self.subTest(command=command):
                self.assertRefused(command, "older than HEAD")

    def test_sandboxed_a_first_word_other_than_gh_passes(self):
        self.stale()
        for command in self.NOT_GH_FIRST:
            with self.subTest(command=command):
                self.assertAllowed(command)

    def test_a_command_that_cant_be_read_refuses_where_gh_can_log_in(self):
        # Review 5: one strict reading rule for both modes.
        for command in self.UNREAD:
            with self.subTest(command=command):
                self.assertRefused(command, "can't read this command", "spell values out")
                self.assertRefused(command, "can't read this command", off=True)
        for command in self.UNREAD_OFF:
            with self.subTest(command=command):
                self.assertRefused(command, "can't read this command", off=True)

    def test_ordinary_forms_read_in_both_modes(self):
        for command in self.READ + (f"cd {self.main} && gh pr checks 5",):
            with self.subTest(command=command):
                self.assertAllowed(command)
                self.assertAllowed(command, off=True)

    def test_each_gh_call_read_is_judged(self):
        for command in self.JUDGED:
            with self.subTest(command=command):
                self.assertAllowed(command)
                self.assertAllowed(command, off=True)
        for command in self.JUDGED_OFF:
            with self.subTest(command=command):
                self.assertAllowed(command, off=True)
        self.stale()
        for command in self.JUDGED:
            with self.subTest(command=command):
                self.assertRefused(command, "older than HEAD")
                self.assertRefused(command, "older than HEAD", off=True)
        for command in self.JUDGED_OFF:
            with self.subTest(command=command):
                self.assertRefused(command, "older than HEAD", off=True)

    def test_a_cd_before_a_judged_call_is_followed(self):
        other = os.path.join(self.tmp, "other")
        os.makedirs(other)
        self.assertRefused(f"cd {other} && gh pr ready 5", "outside a git checkout", off=True)
        self.assertRefused(f"cd {other}\ngh pr ready 5", "outside a git checkout", off=True)

    def test_a_cd_that_may_not_set_gh_cwd_refuses_a_gated_call(self):
        # Review 5, finding 5: zsh runs a cd in a pipeline in a subshell; a cd after `||` or
        # `&&`, or followed by `||`, may not run before gh does.
        other = os.path.join(self.tmp, "other")
        os.makedirs(other)
        for command in (f"cd {other} | gh pr ready 5", f"cd {other} || gh pr ready 5",
                        f"false && cd {other}; gh pr ready 5", f"true || cd {other}; gh pr ready 5",
                        f"echo x | cd {other}; gh pr ready 5", "cd - && gh pr ready 5",
                        "cd && gh pr ready 5", "cd a b && gh pr ready 5", "cd -P . && gh pr ready 5"):
            with self.subTest(command=command):
                self.assertRefused(command, "a cd before the gh call can't be followed", off=True)
        self.assertAllowed(f"cd {other} | gh pr view 5", off=True)

    def test_a_backslash_newline_never_hides_gh(self):
        # Review 8, finding 2: zsh joins `g\<newline>h` into gh.
        for command in ("g\\\nh pr ready 5", "echo x; g\\\nh pr ready 5", "gh pr \\\nready 5"):
            with self.subTest(command=command):
                self.assertRefused(command, "can't read this command", off=True)
        self.assertEqual(G.flat("g\\\nh"), "gh")

    def test_hidden_bytes_cant_be_read(self):
        # Review 4, finding 1: shlex splits on NBSP and \r, zsh doesn't.
        self.stale()
        for sep in (" ", "\r", "\x0b"):
            for command in (f"gh pr create -t x{sep}--draft", f"gh pr merge 5{sep}--disable-auto",
                            f"gh pr ready 5{sep}--undo"):
                with self.subTest(command=command):
                    self.assertRefused(command, "can't read this command")
                    self.assertRefused(command, "can't read this command", off=True)

    # The strict alphabet, spelled out here so that loosening the gate's fails this test.
    WORD = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_./:,@%+=-"

    def test_the_alphabet_table(self):
        # Review 6, finding 5: every printable ASCII character outside the word alphabet and the
        # read operators refuses unquoted; inside double quotes `\`, `$` and backtick refuse.
        ops = " |;>'\""
        for c in map(chr, range(0x21, 0x7f)):
            command = f"gh pr view 5 x{c}y"
            with self.subTest(c=c):
                if c in self.WORD:
                    self.assertAllowed(command)
                    self.assertAllowed(command, off=True)
                elif c not in ops:
                    self.assertRefused(command, "can't read this command")
                    self.assertRefused(command, "can't read this command", off=True)
        for c in "\\$`":
            with self.subTest(c=c):
                self.assertRefused(f'gh pr view 5 "x{c}y"', "can't read this command")
        for command in ("gh pr view 5 <1", "gh pr view 5 x<1-1>", "gh pr view 5 ?",
                        "gh pr view 5 ^x", "gh pr view 5 x^y", "gh pr view 5 x?"):
            with self.subTest(command=command):
                self.assertRefused(command, "can't read this command")

    def test_unquoted_braces_say_to_quote_the_word(self):
        # Review 6, finding 7.
        reason = self.assertRefused("gh api repos/{owner}/{repo}/pulls", "can't read")
        self.assertIn("'repos/{owner}/{repo}/pulls'", reason)
        self.assertAllowed("gh api 'repos/{owner}/{repo}/pulls'")
        self.assertNotIn("brace", self.assertRefused("gh pr view $X", "can't read"))

    def test_the_refusal_names_two_waits_the_gate_reads(self):
        waits = [re.sub(r"<\w+>", "5", c) for c in re.findall(r"`(gh [^`]*)`", G.WAIT)]
        self.assertEqual(waits, ["gh pr checks 5 --watch", "gh run watch 5 --exit-status"])
        self.stale()
        for wait in waits:
            with self.subTest(wait=wait):
                self.assertAllowed(wait)
                self.assertAllowed(wait, off=True)
                self.assertRefused(f"{wait}; echo $?", G.WAIT)
                self.assertRefused(f"until {wait}; do sleep 30; done", G.WAIT, off=True)
        reason = self.assertRefused("gh api repos/{owner}/{repo}/pulls", "can't read")
        self.assertLess(reason.index(G.BRACES), reason.index(G.WAIT))

    def test_non_ascii_counts_only_outside_quotes(self):
        # A quoted title stays one word, as zsh reads it, so the --draft in it is no flag.
        self.stale()
        self.assertRefused('gh pr create -t "café x --draft" -b b', "older than HEAD")
        self.assertRefused("gh pr view 5 -q '.title\r' && gh pr ready 5", "older than HEAD")
        self.assertRefused("gh pr create -t café -b b", "can't read this command")

    def test_sandbox_off_judges_a_plain_call_as_usual(self):
        self.assertAllowed("gh pr ready 5", off=True)
        self.stale()
        self.assertRefused("gh pr ready 5", "older than HEAD", off=True)

    def test_a_command_over_the_size_cap_refuses(self):
        # Review 3, finding 1.
        command = "gh pr view 5 -q '" + "a" * (70 << 10) + "'"
        self.assertRefused(command, "too long")
        self.assertRefused(command, "too long", off=True)
        # Review 4, finding 5: a long sandboxed command whose first word isn't gh can't log in.
        self.assertAllowed("echo gh " + "a" * (70 << 10))

    def test_an_extension_refuses_sandbox_off(self):
        # Review 3, finding 8: an extension runs with gh's login. Sandboxed, gh <ext> is no
        # excluded command, so it never runs exempt.
        self.assertRefused("gh myext 5", "extension", off=True)
        self.assertAllowed("gh myext 5")
        self.assertAllowed("gh run list", off=True)
    def test_extension_exec_refuses_sandbox_off(self):
        # Review 9, finding 2: `gh extension exec <ext>` runs an extension with the login.
        for command in ("gh extension exec myext 5", "gh ext exec myext", "gh extensions exec x",
                        "gh extension --help exec x"):
            with self.subTest(command=command):
                self.assertRefused(command, "extension", off=True)
                self.assertAllowed(command)
        self.assertAllowed("gh extension list", off=True)

    def test_config_writes_that_run_commands_refuse_sandbox_off(self):
        # Review 9, finding 3: a later exempt --web read could run what these keys name.
        for key in ("browser", "pager", "editor", "prompt", "http_unix_socket"):
            for command in (f"gh config set {key} x", f"gh config set -h github.com {key} x",
                            f"gh config set --host=github.com {key} x"):
                with self.subTest(command=command):
                    self.assertRefused(command, "gh config", off=True)
                    self.assertAllowed(command)  # sandboxed: no exempt pattern, config unwritable
        self.assertRefused("gh config set", "gh config", off=True)  # no key to read
        self.assertRefused("gh config set --frob x y", "gh config", off=True)
        # Round-9 delta review: a flag before the subcommand hides it (cobra strips it).
        for command in ("gh config --host github.com set browser x", "gh config -h x set pager y"):
            with self.subTest(command=command):
                self.assertRefused(command, "gh config", off=True)
                self.assertAllowed(command)
        for command in ("gh config set git_protocol ssh", "gh config get pager",
                        "gh config list"):
            with self.subTest(command=command):
                self.assertAllowed(command, off=True)

    def test_ready_and_create_refuse_while_stale(self):
        self.stale()
        for command in self.READY + self.CREATE:
            with self.subTest(command=command):
                self.assertRefused(command, "older than HEAD",
                                   "Run the handoff skill, then rerun the same command")

    def test_ready_and_create_pass_after_a_handoff(self):
        for command in self.READY + self.CREATE:
            with self.subTest(command=command):
                self.assertAllowed(command)

    def test_flag_order_is_kept(self):
        # Review 2, finding 2: pflag's last spelling wins.
        self.stale()
        for command in ("gh pr create --draft=false -d -t x", "gh pr create -d=false -d -t x",
                        "gh pr ready 5 --undo=false --undo"):
            with self.subTest(command=command):
                self.assertAllowed(command)

    def test_undo_draft_disable_auto_and_help_pass(self):
        self.stale()
        for command in ("gh pr ready 5 --undo", "gh pr ready --undo", "gh pr create -d -t x",
                        "gh pr create --draft -t x -b y", "gh pr create -dt x -b y",
                        "gh pr new --draft", "gh pr create --dry-run -t x -b y",
                        "gh pr ready --help", "gh pr merge 5 --disable-auto",
                        "gh pr view 5", "gh pr list", "gh run list", "gh api user",
                        "gh api graphql -f query='{viewer{login}}'", "echo gh pr ready",
                        "ls"):
            with self.subTest(command=command):
                self.assertAllowed(command)

    def test_merge_is_not_gated_outside_a_lane(self):
        self.stale()
        for command in ("gh pr merge 5 --squash", "gh pr merge --auto 5",
                        "gh api -X PUT repos/o/r/pulls/5/merge"):
            with self.subTest(command=command):
                self.assertAllowed(command)

    def test_an_unknown_flag_on_a_gated_form_refuses(self):
        self.assertRefused("gh pr ready 5 --frobnicate", "--frobnicate")

    def test_gh_repo_from_the_hooks_environment(self):
        # A bare gh call inherits the session's GH_REPO.
        with mock.patch.dict(os.environ, {"GH_REPO": "other/repo"}):
            self.assertRefused("gh pr ready 5", "run it from a checkout of other/repo")

    def test_the_exception_fallback_reads_the_flat_text(self):
        # Review 2, finding 10.
        with mock.patch.object(G, "strict_calls", side_effect=RuntimeError("boom")):
            self.assertRefused("g''h pr ready 5", "RuntimeError", off=True)


class Api(Base):
    def setUp(self):
        super().setUp()
        self.lanes()
        self.rows = [{"id": "chart", "branch": "feat", "registered_branch": "feat",
                      "path": self.main, "handoff_why": "a commit is newer than the record: "
                                                        "write it again"}]

    def write(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, "w") as f:
            f.write(text)
        return path

    # Review 8, finding 1: gh runs a command given --help=false, so every flag that turns a
    # gated call off counts by its last value (pflag's ParseBool), never by its presence.
    SKIPS = {"gh pr ready 5": ("--undo", "--help"),
             "gh pr merge 5": ("--disable-auto", "--help"),
             "gh pr create -t x -b y": ("--draft", "-d", "--dry-run", "--help")}

    def test_a_skip_flag_counts_by_its_value(self):
        for form, flags in self.SKIPS.items():
            for flag in flags:
                with self.subTest(form=form, flag=flag):
                    for off in ("false", "0", "F", "junk", ""):
                        self.assertRefused(f"{form} {flag}={off}", "handoff?")
                    for on in (f"{flag}=true", f"{flag}=1", flag, f"{flag}=false {flag}"):
                        self.assertAllowed(f"{form} {on}")
                    self.assertRefused(f"{form} {flag} {flag}=false", "handoff?")
        # An unknown flag refuses unless help is on.
        self.assertRefused("gh pr ready 5 --frob --help=false", "--frob")
        self.assertAllowed("gh pr ready 5 --frob --help")

    def test_a_branch_merge_head_names_the_branch(self):
        # Review 8, finding 3: refs/heads/<b> is <b>; a SHA or another ref names no branch.
        self.assertRefused("gh api repos/o/r/merges -f base=main -f head=refs/heads/feat",
                           "handoff?")
        for head in ("0123abc", "0123abc0123abc0123abc0123abc0123abc0123", "refs/tags/v1",
                     "refs/remotes/origin/feat"):
            with self.subTest(head=head):
                self.assertRefused(f"gh api repos/o/r/merges -f base=main -f head={head}",
                                   "name the branch")
        merge = ("mutation { mergeBranch(input: {repositoryId: \"R_kgDOrepo\", base: \"main\", "
                 "head: %s}) { mergeCommit { oid } } }")
        by_ref, by_sha = merge % '"refs/heads/feat"', merge % '"deadbeef12"'
        self.assertRefused(f"gh api graphql -f query='{by_ref}'", "handoff?")
        self.assertRefused(f"gh api graphql -f query='{by_sha}'", "name the branch")
        self.rows[0]["handoff_why"] = None
        self.assertAllowed("gh api repos/o/r/merges -f base=main -f head=refs/heads/feat")
        self.assertRefused("gh api repos/o/r/merges -f base=main -f head=0123abc",
                           "name the branch")

    def test_a_duplicate_field_key_refuses(self):
        # Review 9, finding 1: gh 2.89.0 refuses a key set twice across -f and -F, in either
        # order; the gate refuses it too rather than pick a winner.
        self.rows[0]["handoff_why"] = None
        for command in ("gh api repos/o/r/merges -f base=main -F head=feat -f head=other",
                        "gh api repos/o/r/merges -f base=main -f head=other -F head=feat",
                        "gh api repos/o/r/pulls -f head=feat -f draft=true -F draft=false",
                        "gh api repos/o/r/pulls -f head=feat -F draft=false -f draft=true",
                        "gh api graphql -f query='mutation { x }' -F query=@q.graphql"):
            with self.subTest(command=command):
                self.assertRefused(command, "twice")
        self.assertAllowed("gh api repos/o/r/merges -f base=main -f head=feat")
        self.assertAllowed("gh api repos/o/r/issues/5/labels -f 'labels[]=a' -f 'labels[]=b'")
        self.assertAllowed("gh api -X GET repos/o/r/pulls -f per_page=1 -f per_page=2")

    def test_dot_segments_in_a_non_get_path_refuse(self):
        # Review 8, finding 4.
        for endpoint in ("repos/o/r/pulls/./5/merge", "repos/o/r/x/../pulls/5/merge",
                         "repos/o/r/pulls/%2E/5/merge", "repos/o/r/pulls/5/merge%2e",
                         "repos/o/r/%2e%2e/r/pulls/5/merge"):
            with self.subTest(endpoint=endpoint):
                self.assertRefused(f"gh api -X PUT {endpoint}", "dot segment")
        self.assertAllowed("gh api repos/o/r/./pulls")  # GET

    def test_a_variable_declaration_is_no_argument(self):
        # Review 8, finding 5: `$pullRequestId: ID!` declares; only the input's use counts.
        q = ("mutation($pullRequestId: ID!) { mergePullRequest(input: "
             "{pullRequestId: $pullRequestId}) { x } }")
        self.assertAllowed(f"gh api graphql -f query='{q}' -f pullRequestId=PR_kwDOgood")
        self.assertRefused(f"gh api graphql -f query='{q}' -f pullRequestId=PR_kwDOabc",
                           "handoff?")
        b = ("mutation($head: String!) { mergeBranch(input: {repositoryId: \"R_kgDOrepo\", "
             "base: \"main\", head: $head}) { mergeCommit { oid } } }")
        self.assertRefused(f"gh api graphql -f query='{b}' -f head=feat", "handoff?")
        self.rows[0]["handoff_why"] = None
        self.assertAllowed(f"gh api graphql -f query='{b}' -f head=feat")

    def test_graphql_mutations_refuse(self):
        q = self.write("q.graphql", 'mutation { markPullRequestReadyForReview(input: '
                                    '{pullRequestId: "PR_kwDOabc"}) { clientMutationId } }')
        # The mutation's name spelled with a JSON escape for its m: only a decode finds it.
        escaped = chr(92) + "u006d" + "ergePullRequest"
        body = self.write("body.json", json.dumps(
            {"query": "mutation { MERGE(input: {pullRequestId: $id}) { x } }",
             "variables": {"id": "PR_kwDOabc"}}).replace("MERGE", escaped))
        for command in (
                "gh api graphql -f query='mutation { markPullRequestReadyForReview(input: "
                "{pullRequestId: \"PR_kwDOabc\"}) { clientMutationId } }'",
                f"gh api graphql -F query=@{q}",
                f"gh api graphql --input {body}",
                "gh api graphql -f query='mutation($id: ID!) { enablePullRequestAutoMerge("
                "input: {pullRequestId: $id}) { clientMutationId } }' -f id=PR_kwDOabc",
                "gh api graphql -f query='mutation { enqueuePullRequest(input: "
                "{pullRequestId: \"PR_kwDOabc\"}) { clientMutationId } }'"):
            with self.subTest(command=command):
                self.assertRefused(command, "handoff? a commit is newer than the record")

    def test_a_graphql_create_always_refuses(self):
        # Review 1, finding 4: `draft: true` could sit in a title. gh pr create --draft instead.
        for extra in ("", ", draft: true", ", title: \"draft: true\""):
            with self.subTest(extra=extra):
                self.assertRefused("gh api graphql -f query='mutation { createPullRequest(input: "
                                   "{repositoryId: \"R_1\", baseRefName: \"main\", headRefName: "
                                   f"\"feat\", title: \"x\"{extra}}}) {{ pullRequest {{ number }} }} }}'",
                                   "gh pr create --draft")

    def test_graphql_endpoint_spellings(self):
        # Review 1, finding 2.
        q = ("-f query='mutation { mergePullRequest(input: {pullRequestId: \"PR_kwDOabc\"}) "
             "{ x } }'")
        for endpoint in ("'graphql?'", "'https://api.github.com/graphql?x=1'", "GraphQL",
                         "'/GRAPHQL#f'", "api/v3/graphql", "gr%61phql", "graphql.json",
                         "'graphql;x'"):
            with self.subTest(endpoint=endpoint):
                self.assertRefused(f"gh api {endpoint} {q}", "handoff?")
        self.assertRefused(f"gh api -X POST some/endpoint {q}", "mutation")

    def test_a_decoy_id_never_stands_in_for_an_unread_one(self):
        # Review 1, finding 3: PR_kwDOgood is a PR whose merge passes; the mutation's own PR
        # comes from somewhere this gate can't read, or from a variable bound to nothing.
        merge = "mutation { mergePullRequest(input: {pullRequestId: %s}) { x } }"
        by_shell, by_var, literal = merge % "$ID", merge % "$id", merge % '"PR_kwDOgood"'
        self.assertRefused(f'gh api graphql -f query="{by_shell}" -f d=PR_kwDOgood',
                           "can't read this command", off=True)
        for command in (
                f"gh api graphql -f query='{by_var}' -F id=@- -f d=PR_kwDOgood",
                f"gh api graphql -f query='{by_var}' -f d=PR_kwDOgood",
                f"gh api graphql -f query='{by_var}' --input - -f id=PR_kwDOgood"):
            with self.subTest(command=command):
                self.assertRefused(command)
        self.assertAllowed(f"gh api graphql -f query='{by_var}' -f id=PR_kwDOgood")
        self.assertAllowed(f"gh api graphql -f query='{literal}'")
        both = ("mutation { a: mergePullRequest(input: {pullRequestId: \"PR_kwDOgood\"}) { x } "
                "b: mergePullRequest(input: {pullRequestId: \"PR_kwDOabc\"}) { x } }")
        self.assertRefused(f"gh api graphql -f query='{both}'", "handoff?")

    def test_rest_draft_and_head_come_from_their_own_fields(self):
        # Review 1, finding 4.
        for command in ("gh api repos/o/r/pulls -f title='draft=true' -f head=feat",
                        "gh api repos/o/r/pulls -f draft=false -f head=feat",
                        "gh api repos/o/r/pulls -f body='head=feat' -f head=feat"):
            with self.subTest(command=command):
                self.assertRefused(command, "handoff?")
        body = os.path.join(self.tmp, "pr.json")
        with open(body, "w") as f:
            json.dump({"title": "x", "head": "feat", "draft": True}, f)
        self.assertAllowed(f"gh api repos/o/r/pulls --input {body}")
        with open(body, "w") as f:
            json.dump({"title": "draft=true", "head": "feat"}, f)
        self.assertRefused(f"gh api repos/o/r/pulls --input {body}", "handoff?")
        # Review 2, finding 3: with --input, -f/-F fields go to the query string.
        self.assertRefused(f"gh api repos/o/r/pulls --input {body} -F draft=true", "handoff?")
        with open(body, "w") as f:
            json.dump({"title": "x"}, f)
        self.assertRefused(f"gh api repos/o/r/pulls --input {body} -f head=feat", "no head")

    def test_branch_merges(self):
        # Review 2, finding 8: mergeBranch and REST merges take the head branch literally.
        self.assertRefused("gh api repos/o/r/merges -f base=main -f head=feat", "handoff?")
        self.assertRefused("gh api -X POST repos/o/r/merges -f base=main", "no head")
        merge = ("mutation { mergeBranch(input: {repositoryId: \"R_kgDOrepo\", base: \"main\", "
                 "head: %s}) { mergeCommit { oid } } }")
        literal, unbound = merge % '"feat"', merge % "$h"
        self.assertRefused(f"gh api graphql -f query='{literal}'", "handoff?")
        self.assertRefused(f"gh api graphql -f query='{unbound}'", "head")
        self.rows[0]["handoff_why"] = None
        self.assertAllowed("gh api repos/o/r/merges -f base=main -f head=feat")
        self.assertAllowed(f"gh api graphql -f query='{literal}'")

    def test_lane_rows_are_read_once_per_call(self):
        # Review 2, finding 9.
        self.rows[0]["handoff_why"] = None
        both = ("mutation { a: mergePullRequest(input: {pullRequestId: \"PR_kwDOgood\"}) { x } "
                "b: mergePullRequest(input: {pullRequestId: \"PR_kwDOabc\"}) { x } }")
        self.board_reads = 0
        self.assertAllowed(f"gh api graphql -f query='{both}'")
        self.assertEqual(self.board_reads, 1)

    def test_rest_endpoint_spellings(self):
        # Review 1, finding 7.
        for command in ("gh api -X PUT repos/o/r/PULLS/5/merge",
                        "gh api -X PUT repos/o/r/%70ulls/5/merge",
                        "gh api -X PUT repositories/123/pulls/5/merge",
                        "gh api -X POST repos/o/r/pulls/5/merge-x",
                        "gh api -X PATCH repos/o/r/pulls -f head=feat"):
            with self.subTest(command=command):
                self.assertRefused(command, "handoff?")

    def test_a_method_override_header_leaves_the_method_unread(self):
        # gh_publish_check's api_method (#211): -X GET with a method-override header may write.
        for command in ("gh api -X GET -H 'X-HTTP-Method-Override: PUT' repos/o/r/pulls/5/merge",
                        "gh api --header 'x-http-method-override: PUT' repos/o/r/pulls/5/merge"):
            with self.subTest(command=command):
                self.assertRefused(command, "method can't be read")
        self.assertAllowed("gh api -H 'X-HTTP-Method-Override: PUT' repos/o/r/issues/5")

    def test_get_in_any_case_reads(self):
        # Review 10, finding 1: a lowercase get is a read or an invalid method, never a write.
        for command in ("gh api -X get repos/o/r/pulls", "gh api --method Get repos/o/r/merges"):
            with self.subTest(command=command):
                self.assertAllowed(command)
        self.assertRefused("gh api -X put repos/o/r/pulls/5/merge", "handoff?")

    def test_a_path_both_graphql_and_a_rest_pr_call_refuses(self):
        # Review 10, finding 2: graphql_path's wider match must not divert a REST merge path.
        for command in ("gh api -X PUT repos/o/r/pulls/5/merge/graphql.json",
                        "gh api -X PUT repos/o/r/pulls/5/merge/graphql",
                        "gh api -X POST repos/o/r/merges/graphql"):
            with self.subTest(command=command):
                self.assertRefused(command, "both")

    def test_odd_placeholders_refuse(self):
        # Lane gh-merge-ask's review: gh fills {branch} and :branch itself.
        for command in ("gh api -X PUT 'repos/o/r/pulls/{branch}/merge'",
                        "gh api -X PUT repos/o/r/pulls/:branch/merge",
                        "gh api -X PUT 'repos/{owner}/{repo}/pulls/{x}/merge'"):
            with self.subTest(command=command):
                self.assertRefused(command, "placeholder")
        self.assertAllowed("gh api 'repos/o/r/pulls/{branch}'")  # GET
        # Unquoted, a brace can't be read: refused unread.
        self.assertRefused("gh api -X PUT repos/o/r/pulls/{branch}/merge", "can't read")

    def test_a_leading_flag_never_hides_the_verb(self):
        # gh hands a flag before its command word on to the command.
        for command in ("gh -X PUT api repos/o/r/pulls/5/merge", "gh --squash pr merge 5"):
            with self.subTest(command=command):
                self.assertRefused(command)

    def test_lane_merge_from_another_clone(self):
        # Review 1, finding 1: lanes-ness by the PR's repo, not the cwd's common dir.
        clone = os.path.join(self.tmp, "clone2")
        self.git("clone", "-q", self.main, clone, cwd=self.tmp)
        self.git("remote", "set-url", "origin", "https://github.com/o/r.git", cwd=clone)
        self.assertRefused("gh pr merge 5", "handoff? a commit is newer", cwd=clone)

    def test_a_lanes_config_with_no_repo_line_refuses(self):
        path = self.lanes().config_path
        with open(path, "w") as f:
            f.write('root = "/nonexistent"\n')
        self.assertRefused("gh pr merge 5", "can't tell")

    def test_left_out_lane_records_refuse(self):
        # Review 1, finding 5: a record `lane ls` leaves out may be this PR's lane.
        self.rows[0]["handoff_why"] = None
        bad = os.path.join(self.main, ".git", "lanes", "bad")
        os.makedirs(bad)
        with open(os.path.join(bad, "lane.json"), "w") as f:
            f.write("{")
        for command in ("gh pr merge 5", "gh pr ready 5", "gh pr create -t x -b y"):
            with self.subTest(command=command):
                self.assertRefused(command, "lanes/bad")

    def test_lanes_are_found_with_the_hooks_own_git_env_ignored(self):
        # Review 1, finding 9.
        with mock.patch.dict(os.environ, {"GIT_DIR": "/nonexistent"}):
            self.assertRefused("gh pr merge 5", "handoff?")

    def test_a_graphql_mutation_with_no_literal_id_refuses(self):
        self.assertRefused("gh api graphql -f query='mutation($id: ID!) { "
                           "mergePullRequest(input: {pullRequestId: $id}) { x } }' -f other=x",
                           "gh pr merge")

    def test_rest_merge_and_create(self):
        for command in ("gh api -X PUT repos/o/r/pulls/5/merge",
                        "gh api --method put '/repos/{owner}/{repo}/pulls/5/merge'",
                        "gh api -XPUT https://api.github.com/repos/o/r/pulls/5/merge",
                        "gh api repos/o/r/pulls -f title=x -f head=feat -f base=main"):
            with self.subTest(command=command):
                self.assertRefused(command, "handoff?")
        for command in ("gh api repos/o/r/pulls/5/merge",
                        "gh api repos/o/r/pulls -f title=x -f head=feat -F draft=true",
                        "gh api repos/o/r/pulls"):
            with self.subTest(command=command):
                self.assertAllowed(command)

    def test_lane_merge_refuses_while_handoff_why_is_lit_and_passes_when_clear(self):
        for command in ("gh pr merge 5", "gh pr merge --auto --squash 5", "gh pr ready 5"):
            with self.subTest(command=command):
                self.assertRefused(command, "Lane chart", "handoff? a commit is newer",
                                   "Run the handoff skill, then rerun the same command")
        self.rows[0]["handoff_why"] = None
        self.assertAllowed("gh pr merge 5")
        self.rows[0]["branch"] = self.rows[0]["registered_branch"] = "other"
        self.stale()
        self.assertAllowed("gh pr merge 5")  # no lane's branch: merge isn't gated
        self.assertRefused("gh pr ready 5", "older than HEAD")  # the plain rule


class Aliases(Base):
    def test_aliases_expand(self):
        self.gh.aliases = ("co: pr checkout\nrdy: pr ready\ngo: '!gh pr ready \"$1\"'\n"
                           "mk: pr create --fill\nship: '!gh pr ready \"$1\" && echo ok'\n"
                           "ev: '!eval gh pr merge $1'\nlog: '!git log | head'\n"
                           "r5: '!gh pr ready 5'\nok5: '!gh pr view 5 | cat && gh pr ready 5'\n")
        self.stale()
        # Sandbox-off only: `gh <alias>` is no excluded command, so sandboxed it has no login.
        # A $-free alias has its arguments appended, as gh does.
        for command in ("gh rdy 5", "gh r5", "gh mk", "gh ok5"):
            with self.subTest(command=command):
                self.assertRefused(command, "older than HEAD", off=True)
                self.assertAllowed(command)
        self.assertAllowed("gh rdy 5 --undo", off=True)
        # Review 2, finding 6: a `!` alias runs a shell with gh's login; review 7: a `$` in it
        # refuses before it is read.
        for command in ("gh ship 5", "gh ev 5", "gh go 5"):
            with self.subTest(command=command):
                self.assertRefused(command, "placeholder", off=True)
        self.assertAllowed("gh co 5", off=True)
        self.assertAllowed("gh log", off=True)
        self.assertRefused("gh nosuchalias 5", "extension", off=True)

    def test_an_alias_with_a_placeholder_or_a_leading_flag_refuses(self):
        # Review 7, findings 1 and 3: how gh hands extra arguments to an alias with a $N, and
        # what it does with a flag before the alias name, aren't modelled.
        self.gh.aliases = ("rd: pr ready $1\nrdy: pr ready\nall: '!\"$@\"'\n")
        for command in ("gh rd 5", "gh rd '$3' --help '5 --undo' --undo=false", "gh all x"):
            with self.subTest(command=command):
                self.assertRefused(command, "placeholder", off=True)
                self.assertAllowed(command)  # sandboxed, an alias has no login
        for command in ("gh -R o/x rdy 5", "gh --repo=o/x rdy 5", "gh -R o/r rdy --undo"):
            with self.subTest(command=command):
                self.assertRefused(command, "before the alias name", off=True)
        self.assertAllowed("gh rdy --undo", off=True)

    def test_an_alias_reads_under_the_strict_rule(self):
        # Review 6, finding 2: gh splits an alias with google/shlex, which drops a `#` comment
        # and keeps `|` in a word; the gate refuses what it can't read the same way.
        self.gh.aliases = ("mc: 'pr create -t x #c --draft'\npp: 'pr view 5 | cat'\n"
                           "rv: pr view\nok: pr create -t x --draft\n")
        for command in ("gh mc", "gh pp"):
            with self.subTest(command=command):
                self.assertRefused(command, "can't be read", off=True)
        self.assertAllowed("gh ok", off=True)
        self.assertAllowed("gh rv 5", off=True)

    def test_an_alias_list_failure_fails_closed(self):
        self.gh.fail = True
        self.assertRefused("gh rdy 5", "gh", off=True)
        self.assertAllowed("gh pr view 5", off=True)  # a builtin needs no alias list


class PlainRules(Base):
    def test_a_missing_status_file_names_the_template(self):
        self.git("rm", "-q", "STATUS.md")
        self.git("commit", "-q", "-m", "drop")
        self.gh.pr["headRefOid"] = self.head()
        self.assertRefused("gh pr ready 5",
                           f"cp ~/.claude/templates/STATUS.md {self.main}/STATUS.md")

    def test_an_untracked_excluded_status_file_passes(self):
        self.git("rm", "-q", "--cached", "STATUS.md")
        self.git("commit", "-q", "-m", "untrack")
        with open(os.path.join(self.main, ".git", "info", "exclude"), "a") as f:
            f.write("STATUS.md\n")
        with open(os.path.join(self.main, "STATUS.md"), "w") as f:
            f.write(GOOD)
        self.gh.pr["headRefOid"] = self.head()
        self.assertAllowed("gh pr ready 5")

    def test_a_head_that_is_not_the_prs_refuses(self):
        self.gh.pr["headRefOid"] = "0" * 40
        self.assertRefused("gh pr ready 5", "push or pull first")
        self.assertAllowed("gh pr create -t x -b y")  # no PR head yet

    def test_uncommitted_status_edits_refuse(self):
        # Review 1, finding 8: handoff-check passes (the record names itself as a leftover), but
        # the PR carries the committed file.
        path = os.path.join(self.main, "STATUS.md")
        with open(path, "a") as f:
            f.write("- STATUS.md is being edited.\n")
        self.assertRefused("gh pr ready 5", "commit STATUS.md, then push")
        self.git("add", "STATUS.md")
        self.assertRefused("gh pr ready 5", "commit STATUS.md, then push")
        self.assertRefused("gh pr create -t x -b y", "commit STATUS.md, then push")

    def test_a_crlf_checkout_of_an_unchanged_status_passes(self):
        # Review 3, finding 7: eol=crlf checks the LF blob out with CRLF; nothing changed.
        with open(os.path.join(self.main, ".gitattributes"), "w") as f:
            f.write("STATUS.md text eol=crlf\n")
        self.git("add", ".gitattributes")
        self.git("commit", "-q", "-m", "crlf")
        os.remove(os.path.join(self.main, "STATUS.md"))
        self.git("checkout", "--", "STATUS.md")
        with open(os.path.join(self.main, "STATUS.md"), "rb") as f:
            self.assertIn(b"\r\n", f.read())
        self.gh.pr["headRefOid"] = self.head()
        self.assertAllowed("gh pr ready 5")
        with open(os.path.join(self.main, "STATUS.md"), "ab") as f:
            f.write(b"- STATUS.md is being edited.\r\n")
        self.assertRefused("gh pr ready 5", "commit STATUS.md, then push")

    def test_a_fifo_status_is_refused(self):
        # LR8: a STATUS.md that is no regular file is refused (as none; the line-end compare
        # checks its type again, for one swapped in after that).
        with open(os.path.join(self.main, ".gitattributes"), "w") as f:
            f.write("STATUS.md text eol=crlf\n")
        self.git("add", ".gitattributes")
        self.git("commit", "-q", "-m", "crlf")
        os.remove(os.path.join(self.main, "STATUS.md"))
        os.mkfifo(os.path.join(self.main, "STATUS.md"))
        self.gh.pr["headRefOid"] = self.head()
        self.assertRefused("gh pr ready 5", "has no STATUS.md")
        blob = self.git("rev-parse", "HEAD:STATUS.md").strip()
        with self.assertRaisesRegex(G.Refuse, "can't be compared with HEAD's"):
            G.same_but_line_ends(self.main, blob)

    def test_status_edits_hidden_from_git_status_refuse(self):
        # Review 2, finding 7: assume-unchanged and skip-worktree hide an edit from diff.
        path = os.path.join(self.main, "STATUS.md")
        for flag in ("--assume-unchanged", "--skip-worktree"):
            with self.subTest(flag=flag):
                self.git("update-index", flag, "STATUS.md")
                with open(path, "w") as f:
                    f.write(GOOD + "- STATUS.md is being edited.\n")
                self.assertRefused("gh pr ready 5", "commit STATUS.md, then push")
                self.git("update-index", flag.replace("--", "--no-"), "STATUS.md")
                self.git("checkout", "--", "STATUS.md")

    def test_no_git_the_gate_runs_starts_the_repos_fsmonitor_or_diff_driver(self):
        # Review 2, finding 1: the gate runs sandbox-off, and the repo's config is the session's.
        marker = os.path.join(self.tmp, "fired")
        hook = os.path.join(self.tmp, "fsmon.sh")
        with open(hook, "w") as f:
            f.write(f"#!/bin/sh\ntouch {marker}\n")
        os.chmod(hook, 0o755)
        self.git("config", "core.fsmonitor", hook)
        self.git("config", "diff.external", hook)
        self.gh.perm = "READ"  # the fork rule runs its diff too
        with open(os.path.join(self.main, "STATUS.md"), "a") as f:
            f.write("- STATUS.md is being edited.\n")
        self.assertRefused("gh pr ready 5", "commit STATUS.md")
        self.git("-c", "core.fsmonitor=false", "checkout", "--", "STATUS.md")
        self.assertRefused("gh pr create -t x -b y", "info/exclude")
        self.assertFalse(os.path.exists(marker))

    def test_create_needs_the_pushed_tip(self):
        # Review 4, finding 4: the PR gh opens is the pushed branch's, not the checkout's.
        self.status(text=GOOD + "- Push the branch.\n", push=False)
        self.assertRefused("gh pr create -t x -b y", "push first")
        self.pushed()
        self.assertAllowed("gh pr create -t x -b y")
        self.git("update-ref", "-d", "refs/remotes/origin/feat")
        self.assertRefused("gh pr create -t x -b y", "push first")
        self.assertAllowed("gh pr create -d -t x -b y")  # a draft needs no handoff

    def test_create_finds_the_push_on_any_remote_of_the_head_repo(self):
        # Review 5, finding 7: a fork checkout pushed to its fork remote with no
        # branch.<b>.remote; gh finds the pushed branch on any remote.
        self.git("remote", "add", "mine", "https://github.com/me/r.git")
        self.git("update-ref", "-d", "refs/remotes/origin/feat")
        self.assertRefused("gh pr create -t x -b y", "push first")
        self.git("update-ref", "refs/remotes/mine/feat", "HEAD")
        self.assertAllowed("gh pr create -t x -b y")
        self.assertAllowed("gh pr create -H me:feat -t x -b y")
        self.assertRefused("gh pr create -H you:feat -t x -b y", "push first")
        self.git("update-ref", "refs/remotes/mine/feat", "HEAD~1")
        self.assertRefused("gh pr create -t x -b y", "push first")
        # A configured remote names the head repo: a push elsewhere isn't the PR's.
        self.git("update-ref", "refs/remotes/mine/feat", "HEAD")
        self.git("config", "branch.feat.remote", "origin")
        self.assertRefused("gh pr create -t x -b y", "push first")
        self.git("remote", "add", "same", "https://github.com/o/r.git")
        self.git("update-ref", "refs/remotes/same/feat", "HEAD")
        self.assertAllowed("gh pr create -t x -b y")

    def test_create_looks_where_git_pushes(self):
        # Review 6, finding 6: a triangular setup pushes to pushRemote or remote.pushDefault,
        # not to the remote the branch pulls from.
        self.git("remote", "add", "mine", "https://github.com/me/r.git")
        self.git("config", "branch.feat.remote", "origin")  # origin/feat is at the tip
        self.git("update-ref", "refs/remotes/mine/feat", "HEAD~1")
        self.assertAllowed("gh pr create -t x -b y")
        for key in ("remote.pushDefault", "branch.feat.pushRemote"):
            with self.subTest(key=key):
                self.git("config", key, "mine")
                self.assertRefused("gh pr create -t x -b y", "push first", "refs/remotes/mine/feat")
                self.git("update-ref", "refs/remotes/mine/feat", "HEAD")
                self.assertAllowed("gh pr create -t x -b y")
                self.git("update-ref", "refs/remotes/mine/feat", "HEAD~1")
                self.git("config", "--unset", key)
        # pushRemote wins over remote.pushDefault.
        self.git("config", "remote.pushDefault", "origin")
        self.git("config", "branch.feat.pushRemote", "mine")
        self.assertRefused("gh pr create -t x -b y", "push first")

    def test_any_remote_name_and_url_host_are_read(self):
        # Review 8, finding 6: gh reads every remote, and an ssh host alias still names o/r.
        self.git("remote", "rename", "origin", "work")
        self.assertAllowed("gh pr ready 5")
        self.assertAllowed("gh pr create -t x -b y")
        for url in ("git@github-work:o/r.git", "ssh://git@github-work:22/o/r",
                    "https://ghe.example.com/o/r.git"):
            with self.subTest(url=url):
                self.git("remote", "set-url", "work", url)
                G.reset()
                self.assertAllowed("gh pr ready 5 -R o/r")
        self.stale()
        self.assertRefused("gh pr ready 5", "older than HEAD")
        self.git("remote", "set-url", "work", "/srv/git/o/r")  # a local path names no repo
        G.reset()
        self.assertRefused("gh pr ready 5 -R o/r", "run it from a checkout of o/r")

    def test_a_branch_no_worktree_holds_refuses(self):
        self.gh.pr["headRefName"] = "elsewhere"
        self.assertRefused("gh pr ready 5", "No worktree", "elsewhere", "git switch elsewhere")

    def test_the_check_runs_in_the_worktree_that_holds_the_branch(self):
        wt = os.path.join(self.tmp, "wt")
        self.git("switch", "-q", "main")
        self.git("worktree", "add", "-q", wt, "feat")
        self.gh.pr["headRefOid"] = self.head(wt)
        self.assertAllowed("gh pr ready 5")
        self.stale(cwd=wt)
        self.assertRefused("gh pr ready 5", "older than HEAD", wt)

    def test_an_unreachable_repo_refuses(self):
        for command in ("gh pr ready 5 -R other/repo",
                        "gh pr ready https://github.com/other/repo/pull/5",
                        "gh pr create -R other/repo -t x"):
            with self.subTest(command=command):
                self.assertRefused(command, "run it from a checkout of other/repo")

    def test_outside_a_checkout_refuses(self):
        self.assertRefused("gh pr ready 5 -R o/r", "run it from a checkout of o/r",
                           cwd=self.home)

    def test_a_gh_failure_fails_closed(self):
        self.gh.fail = True
        self.assertRefused("gh pr ready 5", "gh")

    def test_an_exception_fails_closed(self):
        with mock.patch.object(G, "toplevel", side_effect=RuntimeError("boom")):
            self.assertRefused("gh pr ready 5", "RuntimeError")


class Fork(Base):
    def setUp(self):
        super().setUp()
        self.gh.perm = "READ"

    def test_a_fork_pr_that_changes_status_refuses(self):
        self.gh.pr["files"] = [{"path": "chart.py"}, {"path": "STATUS.md"}]
        self.assertRefused("gh pr ready 5", "info/exclude", "STATUS.md")
        self.gh.pr["files"] = [{"path": "chart.py"}]
        self.assertAllowed("gh pr ready 5")

    def test_a_fork_create_reads_the_local_diff(self):
        self.assertRefused("gh pr create -t x -b y", "info/exclude")  # STATUS.md is committed
        self.git("rm", "-q", "--cached", "STATUS.md")
        self.git("commit", "-q", "-m", "untrack")
        with open(os.path.join(self.main, ".git", "info", "exclude"), "a") as f:
            f.write("STATUS.md\n")
        with open(os.path.join(self.main, "STATUS.md"), "w") as f:
            f.write(GOOD)
        # STATUS.md went in and out again: the diff from main holds no change to it.
        self.pushed()
        self.assertAllowed("gh pr create -t x -b y")

    def test_a_fork_missing_file_names_the_exclude_line(self):
        self.git("rm", "-q", "STATUS.md")
        self.git("commit", "-q", "-m", "drop")
        self.gh.pr["headRefOid"] = self.head()
        self.assertRefused("gh pr ready 5", "cp ~/.claude/templates/STATUS.md", "info/exclude")


class Local(Base):
    def test_local_denies_runs_no_gh(self):
        self.stale()
        self.gh.fail = True
        for command in ("gh pr ready", "gh pr ready feat", "gh pr create -t x -b y"):
            with self.subTest(command=command):
                reason = G.local_denies(self.event(command))
                self.assertIn("older than HEAD", reason or "")
        for command in ("gh pr ready 5", "gh pr merge", "gh api -X PUT repos/o/r/pulls/5/merge",
                        "gh rdy 5", "gh pr ready --undo", "ls"):
            with self.subTest(command=command):
                self.assertIsNone(G.local_denies(self.event(command)))
        self.assertEqual(self.gh.calls, [])

    def test_local_denies_passes_a_current_handoff(self):
        self.assertIsNone(G.local_denies(self.event("gh pr ready")))

    def test_local_denies_follows_the_plain_call_model(self):
        self.stale()
        self.assertIsNone(G.local_denies(self.event("cd . && gh pr ready")))
        self.assertIn("older than HEAD",
                      G.local_denies(self.event("cd . && gh pr ready", off=True)) or "")
        self.assertIn("can't read this command",
                      G.local_denies(self.event("eval gh pr ready", off=True)) or "")
        self.assertIn("can't read this command",
                      G.local_denies(self.event("gh pr ready $X")) or "")
        self.assertIn("older than HEAD", G.local_denies(self.event("gh pr ready | cat")) or "")
        self.assertIn("older than HEAD", G.local_denies(self.event("# c\ngh pr ready")) or "")
        self.assertIn("too long", G.local_denies(self.event("gh pr ready " + "x" * (70 << 10)))
                      or "")


class ChildEnv(unittest.TestCase):
    def test_the_hooks_own_env_never_reaches_a_child(self):
        # Review 2, finding 11: the real child_env, unpatched.
        leak = {"GIT_DIR": "/nonexistent", "GIT_CONFIG_PARAMETERS": "'core.fsmonitor=x'",
                "PYTHONPATH": "/x", "GH_TOKEN": "x", "FOO_HOOK": "1"}
        with mock.patch.dict(os.environ, leak):
            env = REAL_CHILD_ENV()
            p = G.run([sys.executable, "-I", "-c",
                       "import json, os; print(json.dumps(sorted(os.environ)))"], "/", env)
        keys = set(json.loads(p.stdout))
        if sys.platform == "darwin":
            keys.discard("__CF_USER_TEXT_ENCODING")   # macOS adds it to every process
        self.assertFalse(keys & set(leak), keys)
        self.assertLessEqual(keys, {"HOME", "PATH", "LC_ALL", "XDG_STATE_HOME",
                                    "CLAUDE_CONFIG_DIR", "LC_CTYPE"})


class PinnedToGh(unittest.TestCase):
    """The flag tables the gate reads gh pr ready, merge and create with (its own PR_VALUE and
    PR_BOOL, else gh_publish_check's) hold every flag the installed gh's help lists for them, as
    the kind gh gives it and with its short (review 9, finding 5; as test_gh_publish_check's
    PinnedToGh). `gh help` reads no network."""

    def test_the_gated_forms_tables_hold_every_flag_of_gh_help(self):
        gh = shutil.which("gh")
        if not gh:
            self.skipTest("gh is not installed")
        cfg = tempfile.mkdtemp(prefix="gh-cfg-")
        self.addCleanup(shutil.rmtree, cfg, ignore_errors=True)
        env = dict(os.environ, GH_CONFIG_DIR=cfg, GH_NO_UPDATE_NOTIFIER="1", NO_COLOR="1")
        gp = G.gh_publish()
        for kind in ("ready", "merge", "create"):
            values = G.PR_VALUE.get(kind) or gp.VALUE_FLAGS[("pr", kind)]
            bools = G.PR_BOOL.get(kind) or gp.BOOL_FLAGS[("pr", kind)]
            out = subprocess.run([gh, "help", "pr", kind], capture_output=True, text=True,
                                 env=env, timeout=30).stdout
            value, boolean = {}, {}
            for sec in re.findall(r"^(?:INHERITED )?FLAGS\n(.*?)(?=^\S|\Z)", out, re.M | re.S):
                for line in sec.splitlines():
                    m = re.match(r"\s+(?:(-\w), )?(--[\w-]+) (\S+)\s{2,}", line + "  ")
                    if m and not line.split(m.group(2), 1)[1].startswith("  "):
                        value[m.group(2)] = m.group(1)
                    elif m := re.match(r"\s+(?:(-\w), )?(--[\w-]+)", line):
                        boolean[m.group(2)] = m.group(1)
            with self.subTest(kind=kind):
                self.assertTrue(value or boolean, "gh help listed no flags")
                self.assertEqual(value, {k: values.get(k, "missing") for k in value})
                self.assertEqual(boolean, {k: bools.get(k, "missing") for k in boolean})


class Shim(unittest.TestCase):
    """The shim against a copy of the hooks dir whose module is replaced."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="handoff-shim-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.hooks = os.path.join(self.tmp, "hooks")
        os.makedirs(self.hooks)
        shutil.copy(SHIM, self.hooks)

    def run_shim(self, command):
        event = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": self.tmp}
        p = subprocess.run(["bash", os.path.join(self.hooks, "handoff-gate.sh")],
                           input=json.dumps(event), capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def test_the_shim_is_executable_and_runs_python_isolated(self):
        self.assertTrue(os.access(SHIM, os.X_OK))
        with open(SHIM) as f:
            self.assertIn('python3 -I "${src%/*}/handoff_gate.py"', f.read())

    def test_a_broken_module_fails_closed_for_gated_verbs(self):
        for source in ("def broken(:\n", "print('not json')\n", "import sys\nsys.exit(3)\n"):
            with open(os.path.join(self.hooks, "handoff_gate.py"), "w") as f:
                f.write(source)
            with self.subTest(source=source):
                for command in ("gh pr ready 5", "gh pr merge 5", "cd x && gh pr create",
                                "gh api -X PUT repos/o/r/pulls/5/merge", "gh pr new",
                                "g''h pr ready 5", '"gh" pr merge 5', "g\\\nh pr ready 5"):
                    out = json.loads(self.run_shim(command))["hookSpecificOutput"]
                    self.assertEqual(out["permissionDecision"], "deny", command)
                    self.assertIn("could not run", out["permissionDecisionReason"])
                for command in ("ls", "gh pr view 5", "gh run list", "echo ready"):
                    self.assertEqual(self.run_shim(command), "", command)

    def test_the_shim_reads_an_event_from_a_socket(self):
        # Claude Code may hand a hook its stdin as a socket, where `$(</dev/stdin)` reads nothing
        # (bash reopens /proc/self/fd/0, ENXIO) and the shim refuses every call. A stub module
        # checks that the whole event arrived: it exits 3 otherwise, and the shim fails closed.
        # 8 MB read a byte at a time would take about 6 s, past the timeout.
        with open(os.path.join(self.hooks, "handoff_gate.py"), "w") as f:
            f.write("import json, sys\nsys.exit(0 if len(json.load(sys.stdin)['pad']) == 8 << 20 "
                    "else 3)\n")
        event = json.dumps({"tool_name": "Bash", "tool_input": {"command": "gh pr ready 5"},
                            "cwd": self.tmp, "pad": "x" * (8 << 20)})
        a, b = socket.socketpair()

        def send():
            a.sendall(event.encode())
            a.shutdown(socket.SHUT_WR)

        # The pool closes last: closing b first ends a send the hook stopped reading.
        with concurrent.futures.ThreadPoolExecutor(1) as pool, a, b:
            pool.submit(send)
            p = subprocess.run(["bash", os.path.join(self.hooks, "handoff-gate.sh")], stdin=b,
                               capture_output=True, text=True, timeout=4)
        self.assertEqual((p.returncode, p.stdout), (0, ""), p.stderr)

    def test_an_empty_event_is_refused(self):
        p = subprocess.run(["bash", SHIM], input="", capture_output=True, text=True, timeout=30)
        self.assertEqual(json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_the_real_module_allows_a_call_with_no_gated_verb(self):
        shutil.copy(MODULE, self.hooks)
        for name in ("gh_publish_check.py", "bash_words.py"):
            shutil.copy(os.path.join(HOOKS, name), self.hooks)
        self.assertEqual(self.run_shim("gh pr view 5"), "")
        self.assertEqual(self.run_shim("ls"), "")


if __name__ == "__main__":
    unittest.main()
