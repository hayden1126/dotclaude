"""hooks/gh_publish_check.py and its shim: gh calls that publish text are checked for the files
they read, for private denylist entries, and for GraphQL mutations.

Every denylist word here is invented (WORD, OTHER); the index path is patched in process, and
the shim runs against a copy of the module whose index points into the test's temp dir, so no
test reads a real list."""
import concurrent.futures
import importlib.util
import json
import os
import pwd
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
MODULE = os.path.join(HOOKS, "gh_publish_check.py")
SHIM = os.path.join(HOOKS, "gh-publish-check.sh")
WORD, OTHER = "Zorblaxine", "quuxwerple"  # invented entries


def load():
    spec = importlib.util.spec_from_file_location("gh_publish_check", MODULE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


G = load()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="gh-publish-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.config = os.path.join(self.tmp, "claude")
        os.makedirs(self.config)
        self.proj = os.path.join(self.tmp, "proj")
        os.makedirs(self.proj)
        self.index = os.path.join(self.tmp, "gh-denylists")
        self.policy = os.path.join(self.tmp, "policy.toml")
        # The real temp root holds this test's own dir ($TMPDIR in the sandbox), so a stand-in.
        self.tmp_root = os.path.join(self.tmp, "tmproot")
        os.makedirs(self.tmp_root)
        for patch in (mock.patch.object(G, "INDEX", self.index),
                      mock.patch.object(G, "POLICY", self.policy),
                      mock.patch.object(G, "MANAGED_SETTINGS", os.path.join(self.tmp, "managed.json")),
                      mock.patch.object(G, "TMP_ROOT", self.tmp_root),
                      mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.config,
                                                   "CLAUDE_PROJECT_DIR": self.proj})):
            patch.start()
            self.addCleanup(patch.stop)
        G._LISTS.clear()
        G._DENIED.clear()
        self.addCleanup(G._LISTS.clear)
        self.addCleanup(G._DENIED.clear)

    def write(self, rel, text):
        path = os.path.join(self.tmp, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def lists(self, *paths):
        self.write("gh-denylists", "# lists\n\n" + "".join(f"{p}\n" for p in paths))

    def active(self):
        """An index naming one list: WORD on line 2, OTHER on line 4."""
        path = self.write("lists/a.txt", f"# entries\n{WORD}\n\n  {OTHER}  \n")
        self.lists(path)
        return path

    def judge(self, command, cwd=None):
        G._LISTS.clear()
        G._DENIED.clear()
        return G.judge({"tool_name": "Bash", "tool_input": {"command": command},
                        "cwd": cwd or self.proj})

    def denied(self, command, cwd=None):
        got = self.judge(command, cwd)
        self.assertIsNotNone(got, command)
        self.assertEqual(got[0], "deny", got)
        self.assertNotIn(WORD.casefold(), got[1].casefold())
        self.assertNotIn(OTHER.casefold(), got[1].casefold())
        return got[1]


class Denylist(Base):
    def setUp(self):
        super().setUp()
        self.list = self.active()

    def test_inline_and_equals_forms_name_the_field_line_and_entry(self):
        cases = {f"gh pr create -t 'about {WORD}' -b ok": "`--title`, line 1",
                 f"gh pr create --title=ok --body='one\ntwo {WORD.upper()}'": "`--body`, line 2",
                 f"gh pr create -bx{WORD}": "`--body`, line 1",
                 f"gh pr create -b={WORD}": "`--body`, line 1",
                 f"gh pr merge 5 --subject {OTHER}": "`--subject`, line 1",
                 f"gh pr close 5 -c {OTHER}": "`--comment`, line 1",
                 f"gh issue comment 5 -b {WORD}": "`--body`, line 1",
                 f"gh issue create -T {WORD}": "`--template`, line 1",
                 f"gh pr comment {WORD} -b ok": "argument 1, line 1"}
        for command, where in cases.items():
            with self.subTest(command=command):
                reason = self.denied(command)
                self.assertIn(where, reason)
                self.assertIn(f"its line {4 if OTHER in command else 2}", reason)
                self.assertNotIn(self.list, reason)  # a list is named by its index line only

    def test_the_new_alias_and_a_repo_flag_first(self):
        for command in (f"gh pr new -t {WORD}", f"gh -R o/r pr create -t {WORD}",
                        f"gh --repo=o/r issue new -b {WORD}", f"gh pr --repo o/r edit 3 -t {WORD}",
                        f"GH_DEBUG=1 time -p gh pr review 4 -b {WORD}"):
            with self.subTest(command=command):
                self.denied(command)

    def test_matching_ignores_case(self):
        self.assertIn("`--title`", self.denied(f"gh pr create -t {WORD.swapcase()}"))

    def test_a_pinned_merge_s_sha_is_never_scanned_but_all_else_is(self):
        # A short hex-only entry is a substring of some shas, by chance; GitHub shows the pin
        # nowhere. `decade` is an invented entry.
        self.lists(self.write("lists/hex.txt", "decade\n"))
        sha = "0123decade4567890123456789abcdef01234567"
        self.assertEqual(len(sha), 40)
        for value in (sha, "decade1", sha.upper()):
            for flag in (f"--match-head-commit {value}", f"--match-head-commit={value}"):
                with self.subTest(flag=flag):
                    self.assertIsNone(self.judge(f"gh pr merge 5 --merge {flag}"))
        for command, where in {
                "gh pr merge 5 --match-head-commit decade": "`--match-head-commit`",
                f"gh pr merge 5 --match-head-commit {sha}0": "`--match-head-commit`",
                "gh pr merge 5 --match-head-commit xdecade1": "`--match-head-commit`",
                f"gh pr merge 5 --match-head-commit {sha} --subject {sha}": "`--subject`",
                f"gh pr merge 5 --match-head-commit {sha} --body 'at {sha}'": "`--body`",
                f"gh pr merge {sha} --match-head-commit {sha}": "argument 1",
                f"gh pr comment 5 -b {sha}": "`--body`"}.items():
            with self.subTest(command=command):
                self.assertIn(f"{where}, line 1", self.denied(command))

    def test_non_publishing_forms_give_no_output(self):
        for command in (f"gh pr view {WORD}", "gh run list", f"gh pr ready {WORD}",
                        f"gh repo view {WORD}", f"echo gh pr create -t {WORD}",
                        f"grep 'gh pr create -t {WORD}' notes"):
            with self.subTest(command=command):
                self.assertIsNone(self.judge(command))

    def test_clean_text_passes(self):
        self.assertIsNone(self.judge("gh pr create -t 'a fine title' -b 'a fine body' -d"))

    def test_a_body_file_after_cd_and_in_bundles(self):
        os.makedirs(os.path.join(self.proj, "sub"))
        self.write("proj/sub/b.md", f"hello\n\nthere {WORD}\n")
        for command in ("cd sub && gh pr create -dF b.md", "cd sub; gh pr create -dFb.md",
                        "cd sub && gh pr create -dF=b.md", "(cd sub && gh pr edit 3 --body-file b.md)",
                        "gh pr create --body-file sub/b.md", "gh pr comment 4 -F ./sub/b.md"):
            with self.subTest(command=command):
                reason = self.denied(command)
                self.assertIn("`--body-file`", reason)
                self.assertIn("line 3", reason)
        self.assertIn("can't be read", self.denied("(cd sub) && gh pr create -dF b.md"))

    def test_a_pr_template_file_and_a_recover_file_are_read(self):
        self.write("proj/t.md", f"{WORD}\n")
        self.assertIn("`--template` (t.md), line 1", self.denied("gh pr create -T t.md"))
        self.assertIn("`--recover`", self.denied("gh issue create --recover t.md"))

    def test_the_reopen_comment_is_scanned(self):
        self.assertIn("`--comment`, line 1", self.denied(f"gh pr reopen 5 -c {WORD}"))
        self.assertIn("`--comment`, line 1", self.denied(f"gh issue reopen 5 --comment={OTHER}"))
        self.assertIsNone(self.judge("gh issue reopen 5 -c fine"))

    def test_an_expansion_denies_while_a_list_is_active(self):
        for command in ('gh pr create -t x --body "$BODY"', "gh pr create -t $'a\\tb'",
                        'gh pr comment "$PR" -b ok', "gh pr create -t $((1 + 2))"):
            with self.subTest(command=command):
                self.assertIn("built by an expansion", self.denied(command))

    def test_the_word_never_shows_through_a_path_or_a_key(self):
        self.write(f"proj/{WORD}-notes.md", f"{WORD}\n")
        reason = self.denied(f"gh pr create -F {WORD}-notes.md")
        self.assertIn("a name that holds a denylist entry", reason)
        reason = self.denied(f"gh api repos/o/r/issues -f {OTHER}=fine -f body={WORD}")
        self.assertIn("field `body`", reason)
        named = self.write(f"{WORD}/list.txt", f"{WORD}\n")
        self.lists(named)
        reason = self.denied(f"gh pr create -t {WORD}")
        self.assertIn(f"the list on line 3 of {self.index}, its line 1", reason)

    def test_api_fields_files_and_endpoint(self):
        self.write("proj/f.json", '{"x": "%s"}\n' % WORD)
        self.assertIn("field `title`", self.denied(f"gh api repos/o/r/issues -f title={WORD}"))
        self.assertIn("`--field body` (f.json), line 1",
                      self.denied("gh api repos/o/r/issues -F body=@f.json"))
        self.assertIn("`--input` (f.json)", self.denied("gh api repos/o/r/issues --input f.json"))
        self.assertIn("the endpoint", self.denied(f"gh api repos/o/{WORD}/issues"))
        self.assertIsNone(self.judge("gh api repos/{owner}/{repo}/pulls --jq '.[] | $x'"))
        self.assertIsNone(self.judge("gh api $ENDPOINT"))

    def test_launchers_and_unread_scripts_are_left_to_the_sandbox(self):
        # They always run sandboxed, with no gh credential (probe 2), so no deny here.
        for command in ('git ls-files | xargs grep -n "gh api"',
                        "find . -exec grep -l 'gh pr create' {} +",
                        "xargs gh pr create -t x < f", 'bash -c "gh pr create -t $T"',
                        "eval gh issue create -b hi", "watch gh pr checks 5",
                        "bash <<'EOF'\ngh pr create -t x\nEOF"):
            with self.subTest(command=command):
                self.assertIsNone(self.judge(command))
        self.assertIn("`--title`", self.denied(f"bash -c 'gh pr create -t {WORD}'"))
        self.assertIn("`--title`", self.denied(f"URL=$(gh pr create -t {WORD})"))


class Files(Base):
    """The file checks run with no index too."""

    def test_no_index_is_inert_for_text(self):
        self.assertIsNone(self.judge(f"gh pr create -t {WORD} -b \"$BODY\""))

    def test_a_sandbox_read_deny_refuses_the_file(self):
        secret = self.write("secret/key.txt", "x\n")
        self.write("claude/settings.json", json.dumps(
            {"sandbox": {"filesystem": {"denyRead": [os.path.dirname(secret)]}}}))
        os.symlink(secret, os.path.join(self.proj, "link.md"))
        for command in (f"gh pr create -F {secret}", "gh pr create -F link.md",
                        f"gh api graphql -F query=@{secret}"):
            with self.subTest(command=command):
                self.assertIn("lies under the sandbox read deny", self.denied(command))

    def test_a_sandbox_read_deny_pattern_refuses_the_files_it_matches(self):
        copy = self.write("proj/.conf.json.bak", "x\n")
        self.write("proj/b.md", "ok\n")
        self.write("claude/settings.json", json.dumps(
            {"sandbox": {"filesystem": {"denyRead": [f"{self.proj}/.conf.json?*",
                                                     f"{self.proj}/private/**", f"{self.proj}/d/*"]}}}))
        for path in (copy, self.write("proj/private/.n.md", "x\n"), self.write("proj/d/.n.md", "x\n")):
            with self.subTest(path=path):
                self.assertIn("lies under the sandbox read deny", self.denied(f"gh pr create -F {path}"))
        self.assertIsNone(self.judge("gh pr create -F b.md"))

    def test_policy_read_denied_counts_and_tilde_is_the_passwd_home(self):
        home = pwd.getpwuid(os.getuid()).pw_dir
        with open(self.policy, "w") as f:
            f.write(f'[protect]\nread_denied = ["{self.tmp}/vault", "~/no-such-dir-x"]\n')
        self.write("vault/a.md", "x\n")
        self.assertIn("read deny", self.denied(f"gh pr create -F {self.tmp}/vault/a.md"))
        self.assertIn(os.path.join(home, "no-such-dir-x"), G.read_denied())

    def test_only_the_project_and_the_temp_root_may_hold_a_read_file(self):
        self.write("proj/b.md", "ok\n")
        self.write("tmproot/s/b.md", "ok\n")
        outside = self.write("home/notes/b.md", "ok\n")  # a HOME-like dir outside both
        os.symlink(outside, os.path.join(self.proj, "link.md"))
        self.assertIsNone(self.judge("gh pr create -F b.md"))
        self.assertIsNone(self.judge(f"gh pr create -F {self.tmp_root}/s/b.md"))
        self.assertIsNone(self.judge(f"gh api repos/o/r/issues --input {self.tmp_root}/s/b.md"))
        for command in (f"gh pr create -F {outside}", "gh pr create -F link.md",
                        f"gh api repos/o/r/issues -F body=@{outside}",
                        f"cd {self.tmp}/home/notes && gh pr comment 3 -F b.md"):
            with self.subTest(command=command):
                reason = self.denied(command)
                self.assertIn("lies outside the project and the session's temp dir", reason)
                self.assertIn("copy the body into the project or $TMPDIR", reason)
        self.write(f"home/{WORD}/b.md", "ok\n")
        self.active()  # the path is masked in the reason, as any other
        self.assertIn("a name that holds a denylist entry",
                      self.denied(f"gh pr create -F {self.tmp}/home/{WORD}/b.md"))

    def test_without_a_project_dir_only_the_temp_root_passes(self):
        self.write("proj/b.md", "ok\n")
        self.write("tmproot/b.md", "ok\n")
        for value in (None, "", "/", "proj"):
            env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
            if value is not None:
                env["CLAUDE_PROJECT_DIR"] = value
            with self.subTest(project=value), mock.patch.dict(os.environ, env, clear=True):
                self.assertIn("lies outside", self.denied("gh pr create -F b.md"))
                self.assertIsNone(self.judge(f"gh pr create -F {self.tmp_root}/b.md"))
        home = pwd.getpwuid(os.getuid()).pw_dir
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": home}):
            self.assertEqual(G.write_roots(), [os.path.realpath(self.tmp_root)])

    def test_the_default_temp_root_is_tmp_claude_uid(self):
        root = f"/tmp/claude-{os.getuid()}"
        self.assertEqual(load().TMP_ROOT, root)  # a fresh load: G's is patched
        with mock.patch.object(G, "TMP_ROOT", root), \
                mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.proj}):
            self.assertEqual(G.write_roots(), [self.proj, os.path.realpath(root)])
        if not os.access(root, os.W_OK):
            return
        d = tempfile.mkdtemp(dir=root)
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        with open(os.path.join(d, "x.md"), "w") as f:
            f.write("ok\n")
        with mock.patch.object(G, "TMP_ROOT", root):
            self.assertIsNone(self.judge(f"gh pr create -F {d}/x.md"))

    def test_settings_that_wont_parse_deny(self):
        self.write("proj/b.md", "ok\n")
        self.write("claude/settings.local.json", "{nope")
        self.assertIn("read denies can't be checked", self.denied("gh pr create -F b.md"))

    def test_a_fifo_a_directory_a_missing_file_and_an_oversized_one(self):
        fifo = os.path.join(self.proj, "pipe")
        os.mkfifo(fifo)
        os.makedirs(os.path.join(self.proj, "dir"))
        self.write("proj/big.md", "x" * 64)
        for command in ("gh pr create -F pipe", "gh pr create -F dir", "gh pr create -F gone.md"):
            with self.subTest(command=command):
                self.assertIn("can't be read", self.denied(command))
        with mock.patch.object(G, "FILE_MAX", 16):
            self.assertIn("is over 16 bytes", self.denied("gh pr create -F big.md"))

    def test_stdin_always_denies(self):
        # A redirect or heredoc runs gh sandboxed, with no credential (probe 2).
        for command in ("gh pr create -F -", "cat b | gh pr create -F -",
                        "gh pr create -F - < b.md", "gh pr comment 3 --body-file - <<'EOF'\nok\nEOF",
                        "gh issue comment 3 -F - <<< 'ok'", "gh api repos/o/r/issues --input -",
                        "gh api graphql -F query=@- <<'EOF'\nmutation { x }\nEOF",
                        "gh pr comment 3 -eF-"):
            with self.subTest(command=command):
                reason = self.denied(command)
                self.assertIn("gh can't read a body from stdin here", reason)
                self.assertIn("pass its literal path", reason)

    def test_a_substitution_in_the_call_always_denies(self):
        for command in ("gh pr create -t x --body \"$(cat <<'EOF'\nfine\nEOF\n)\"",
                        "gh pr create -t \"$(date)\"", "gh pr comment `cat n` -b ok",
                        "gh api graphql -f query=\"$(cat q.graphql)\""):
            with self.subTest(command=command):
                self.assertIn("runs gh inside the sandbox", self.denied(command))
        self.assertIsNone(self.judge("echo \"$(date)\" && gh pr create -t fine"))

    def test_project_settings_add_read_denies(self):
        secret = self.write("proj/private/a.md", "x\n")
        self.write("proj/open/b.md", "x\n")
        self.write("proj/.claude/settings.json", json.dumps(
            {"sandbox": {"filesystem": {"denyRead": ["private"]}}}))
        self.write("proj/.claude/settings.local.json", json.dumps(
            {"sandbox": {"filesystem": {"denyRead": [f"{self.tmp_root}/x", "~/no-such-dir-y"]}}}))
        self.write("tmproot/x/c.md", "x\n")
        self.assertIn("read deny", self.denied(f"gh pr create -F {secret}"))
        self.assertIn("read deny", self.denied("cd private && gh pr create -F a.md"))
        self.assertIn("read deny", self.denied(f"gh pr create -F {self.tmp_root}/x/c.md"))
        self.assertIsNone(self.judge("gh pr create -F open/b.md"))
        home = pwd.getpwuid(os.getuid()).pw_dir
        self.assertIn(os.path.join(home, "no-such-dir-y"), G.read_denied())
        self.write("proj/.claude/settings.local.json", "[not an object")
        self.assertIn("read denies can't be checked", self.denied("gh pr create -F open/b.md"))

    def test_a_projects_read_deny_rules_refuse_the_file(self):
        for rel in ("private/x.md", "deep/private/x.md", "a/.env", "notes/x.secret.md", "open/b.md",
                    "notes/deep/x.secret.md", "my notes/x.md"):
            self.write("proj/" + rel, "x\n")
        home = pwd.getpwuid(os.getuid()).pw_dir
        for rule, hit, miss in (
                ("./private/**", "private/x.md", "open/b.md"),
                ("private/**", "private/x.md", "open/b.md"),
                ("/private/**", "private/x.md", "deep/private/x.md"),
                ("private", "deep/private/x.md", "open/b.md"),
                (f"/{self.proj}/private/**", "private/x.md", "open/b.md"),
                (f"/{self.proj}/private", "private/x.md", "open/b.md"),
                (".env", "a/.env", "open/b.md"), ("**/.env", "a/.env", "open/b.md"),
                ("notes/*.secret.md", "notes/x.secret.md", "notes/deep/x.secret.md"),
                ("*.secret.md", "notes/x.secret.md", "open/b.md"),
                ("**/private/**", "deep/private/x.md", "open/b.md"),
                ("./my\\ notes/**", "my notes/x.md", "open/b.md"),
                ("**", "open/b.md", None)):
            for name in ("settings.json", "settings.local.json"):
                with self.subTest(rule=rule, name=name):
                    path = self.write(f"proj/.claude/{name}", json.dumps(
                        {"permissions": {"deny": [f"Read({rule})", "Bash(rm *)", 5]}}))
                    self.assertIn("read deny", self.denied(f"gh pr comment 5 -F '{hit}'"))
                    if miss:
                        self.assertIsNone(self.judge(f"gh pr comment 5 -F {miss}"))
                    os.unlink(path)
        self.write("proj/.claude/settings.json", json.dumps(
            {"permissions": {"deny": ["Read(~/no-such-dir-y/**)", "Edit(open/**)"],
                             "allow": ["Read(open/**)"]}}))
        self.assertTrue(G.rule_covers("~/no-such-dir-y/**", os.path.join(home, "no-such-dir-y/a"),
                                      self.proj))
        self.assertIsNone(self.judge("gh pr comment 5 -F open/b.md"))
        os.symlink(os.path.join(self.proj, "private"), os.path.join(self.proj, "l"))
        self.write("proj/.claude/settings.json", json.dumps(
            {"permissions": {"deny": ["Read(./private/**)"]}}))
        self.assertIn("read deny", self.denied("gh pr comment 5 -F l/x.md"))

    def test_a_bare_read_deny_refuses_every_file(self):
        self.write("proj/open/b.md", "x\n")
        self.write("proj/.claude/settings.json", json.dumps({"permissions": {"deny": ["Read"]}}))
        body = self.write("tmproot/b.md", "x\n")
        for path in ("open/b.md", body):
            with self.subTest(path=path):
                self.assertIn("read deny", self.denied(f"gh pr comment 5 -F {path}"))

    def test_settings_of_the_wrong_shape_refuse(self):
        self.write("proj/open/b.md", "x\n")
        for bad in ({"sandbox": []}, {"sandbox": "on"}, {"sandbox": {"filesystem": []}},
                    {"sandbox": {"filesystem": {"denyRead": "private"}}}, {"permissions": []},
                    {"permissions": {"deny": "Read(x)"}}):
            with self.subTest(bad=bad):
                self.write("proj/.claude/settings.json", json.dumps(bad))
                self.assertIn("settings.json", self.denied("gh pr comment 5 -F open/b.md"))
        for fine in ({}, {"sandbox": None}, {"sandbox": {"filesystem": None}},
                     {"permissions": {"deny": None}}):
            with self.subTest(fine=fine):
                self.write("proj/.claude/settings.json", json.dumps(fine))
                self.assertIsNone(self.judge("gh pr comment 5 -F open/b.md"))

    def test_unreadable_paths_deny(self):
        cases = {'gh pr create -F "$TMPDIR/b.md"': "path built by an expansion",
                 "gh pr create -F ~other/b.md": "another user's home",
                 "cd $X && gh pr create -F b.md": "a cd before it can't be followed"}
        for command, why in cases.items():
            with self.subTest(command=command):
                self.assertIn(why, self.denied(command))

    def test_an_unparsable_command_naming_gh_denies(self):
        self.assertIn("can't be parsed", self.denied("gh pr create -t 'open"))
        self.assertIsNone(self.judge("echo 'open"))


class Attach(Base):
    """--attach uploads a file, so it gets the checks a --body-file does, read as `path#alt`."""

    def setUp(self):
        super().setUp()
        self.secret = self.write("secret/shot.png", "x\n")
        self.write("claude/settings.json", json.dumps(
            {"sandbox": {"filesystem": {"denyRead": [os.path.dirname(self.secret)]}}}))
        self.write("proj/shot.png", "png\n")

    def test_a_hidden_file_is_refused_in_every_form(self):
        for form in ("pr create -t t -b b", "pr edit 3", "pr comment 3 -b b",
                     "issue create -t t -b b", "issue edit 3", "issue comment 3 -b b"):
            for attach in (f"--attach {self.secret}", f"--attach '{self.secret}#alt text'",
                           f"--attach={self.secret}#alt"):
                command = f"gh {form} {attach}"
                with self.subTest(command=command):
                    reason = self.denied(command)
                    self.assertIn("`--attach`", reason)
                    self.assertIn("lies under the sandbox read deny", reason)

    def test_a_clean_file_passes(self):
        for command in ("gh pr comment 3 --attach shot.png",
                        "gh pr comment 3 --attach './shot.png#The login error state'",
                        f"gh issue create -t t -b b --attach={self.proj}/shot.png#alt"):
            with self.subTest(command=command):
                self.assertIsNone(self.judge(command))

    def test_the_alt_text_is_checked_as_posted_text(self):
        self.active()
        reason = self.denied(f"gh pr comment 3 --attach 'shot.png#{WORD}'")
        self.assertIn("`--attach` alt text", reason)
        self.assertIn("`--attach` alt text", self.denied('gh pr comment 3 --attach "shot.png#$X"'))
        self.assertIsNone(self.judge("gh pr comment 3 --attach 'shot.png#fine'"))

    def test_every_attach_is_checked(self):
        reason = self.denied(f"gh pr comment 3 --attach shot.png --attach {self.secret}#x")
        self.assertIn("lies under the sandbox read deny", reason)

    def test_a_value_with_two_hashes_is_refused(self):
        self.write("proj/a#b.png", "png\n")
        self.assertIn("more than one #", self.denied("gh pr comment 3 --attach 'a#b.png#alt'"))

    def test_a_file_over_the_cap_is_refused(self):
        with open(os.path.join(self.proj, "big.png"), "wb") as f:
            f.write(b"\0" * (G.ATTACH_MAX + 1))
        self.assertIn("is over", self.denied("gh pr comment 3 --attach big.png"))


class UnknownFlags(Base):
    """A flag the tables don't list may take a value gh reads as a file: it refuses."""

    def test_an_unknown_long_flag_is_refused_naming_it(self):
        for command in ("gh pr comment 3 -b b --upload x.png", "gh issue create -t t --frob",
                        "gh pr create --frob=1 -t t -b b", "gh api repos/o/r --frob"):
            with self.subTest(command=command):
                reason = self.denied(command)
                self.assertIn("`--frob`" if "frob" in command else "`--upload`", reason)
                self.assertIn("doesn't know", reason)

    def test_an_unknown_short_flag_is_refused_naming_it(self):
        for command in ("gh pr comment 3 -b b -Z x.png", "gh pr create -dZ -t t -b b"):
            with self.subTest(command=command):
                self.assertIn("`-Z`", self.denied(command))

    def test_known_booleans_pass(self):
        for command in ("gh pr create -d -t t -b b --dry-run", "gh pr create -dw -t t -b b",
                        "gh pr comment 3 -b b --edit-last --yes", "gh pr merge 3 -sd --auto",
                        "gh api repos/o/r --paginate -i", "gh pr create --draft=true -t t -b b"):
            with self.subTest(command=command):
                self.assertIsNone(self.judge(command))


class Index(Base):
    def test_a_missing_list_denies_every_publishing_call(self):
        gone = os.path.join(self.tmp, "lists", "gone.txt")
        self.lists(gone)
        reason = self.denied("gh pr create -t fine -d")
        self.assertIn(f"the list on line 3 of {self.index} is missing", reason)
        self.assertNotIn(gone, reason)
        self.assertIsNone(self.judge("gh pr view 3"))

    def test_a_failing_list_is_named_by_its_index_line_never_its_path(self):
        first = self.write("lists/a.txt", f"{WORD}\n")
        gone = os.path.join(self.tmp, WORD, "gone.txt")  # its path holds the other list's entry
        self.lists(first, gone)
        reason = self.denied("gh pr create -t fine")
        self.assertIn(f"the list on line 4 of {self.index} is missing", reason)
        self.assertNotIn(gone, reason)
        os.makedirs(gone)
        self.assertIn(f"the list on line 4 of {self.index} can't be read",
                      self.denied("gh pr create -t fine"))

    def test_an_index_that_cant_be_read_or_decoded_denies(self):
        os.makedirs(self.index)
        self.assertIn("can't be read", self.denied("gh issue comment 3 -b fine"))
        os.rmdir(self.index)
        with open(self.index, "wb") as f:
            f.write(b"\xff\xfe\n")
        self.assertIn("isn't UTF-8", self.denied("gh issue comment 3 -b fine"))

    def test_a_relative_list_path_denies(self):
        self.lists("lists/a.txt")
        self.assertIn("isn't an absolute path", self.denied("gh pr create -t fine"))

    def test_home_or_xdg_never_moves_the_index(self):
        want = os.path.join(pwd.getpwuid(os.getuid()).pw_dir, ".config", "dotclaude",
                            "gh-denylists")
        with mock.patch.object(G, "INDEX", None), mock.patch.dict(
                os.environ, {"HOME": self.tmp, "XDG_CONFIG_HOME": self.tmp}):
            self.assertEqual(G.index_path(), want)

    def test_tilde_in_the_index_is_the_passwd_home(self):
        with mock.patch.object(G, "passwd_home", lambda: self.tmp):
            self.write("lists/b.txt", f"{WORD}\n")
            self.lists("~/lists/b.txt")
            reason = self.denied(f"gh pr create -t {WORD}")
            self.assertRegex(reason, r"the list on line \d+ of .*, its line 1")
            self.assertNotIn("lists/b.txt", reason)


class GraphQL(Base):
    def test_a_read_gives_no_output(self):
        self.assertIsNone(self.judge("gh api graphql -f query='query { viewer { login } }'"))
        self.assertIsNone(self.judge("gh api graphql -f query='{ x }' -F n=5 --jq .data"))

    def test_mutations_ask(self):
        self.write("proj/m.graphql", "mutation { addStar(input: {}) { x } }\n")
        for command in ("gh api graphql -f query='mutation { addStar { x } }'",
                        "gh api graphql -f query=\"mut\"'ation { x }'",
                        "gh api graphql -f query=$'\\x6dutation { x }'",
                        "gh api graphql -F query=@m.graphql",
                        "gh api /graphql --input m.graphql",
                        'gh api graphql -f query="$Q"',
                        "gh api $EP -f query='mutation { x }'"):
            with self.subTest(command=command):
                got = self.judge(command)
                self.assertEqual(got and got[0], "ask", got)

    def test_mutation_is_case_sensitive_and_a_word(self):
        self.assertIsNone(self.judge("gh api graphql -f query='{ Mutation mutations }'"))

    def test_a_deny_wins_over_an_ask(self):
        self.active()
        got = self.judge(f"gh api graphql -f query='mutation {{ {WORD} }}'")
        self.assertEqual(got[0], "deny")


class Merges(Base):
    """The merge ask lives here, not in a settings rule (Hayden, 2026-12-02): a gh api call that
    merges or queues a merge asks, and a read that names merge passes."""

    MUTATIONS = ("mergePullRequest(input: {pullRequestId: \"x\"}) { clientMutationId }",
                 "enablePullRequestAutoMerge(input: {pullRequestId: \"x\"}) { clientMutationId }",
                 "enqueuePullRequest(input: {pullRequestId: \"x\"}) { clientMutationId }",
                 "mergeBranch(input: {repositoryId: \"x\", base: \"main\", head: \"f\"}) { "
                 "clientMutationId }")

    def asks(self, command, cwd=None):
        got = self.judge(command, cwd)
        self.assertEqual(got and got[0], "ask", (command, got))
        return got[1]

    def test_rest_merges_ask_in_every_method_spelling(self):
        self.write("proj/b.json", '{"merge_method": "merge"}\n')
        for command in ("gh api -X PUT repos/o/r/pulls/5/merge",
                        "gh api -XPUT repos/o/r/pulls/5/merge",
                        "gh api -X=PUT repos/o/r/pulls/5/merge",
                        "gh api --method PUT repos/o/r/pulls/5/merge",
                        "gh api --method=put repos/o/r/pulls/5/merge",
                        "gh api --method PATCH repos/o/r/pulls/5/merge",
                        "gh api -X GET -X PUT repos/o/r/pulls/5/merge",  # the last one wins
                        "gh api repos/o/r/pulls/5/merge -f merge_method=squash",
                        "gh api repos/o/r/pulls/5/merge -F merge_method=squash",
                        "gh api repos/o/r/pulls/5/merge --field merge_method=squash",
                        "gh api repos/o/r/pulls/5/merge --raw-field merge_method=squash",
                        "gh api repos/o/r/pulls/5/merge --input b.json",
                        "gh api -X $M repos/o/r/pulls/5/merge",
                        "gh api -H 'X-HTTP-Method-Override: PUT' repos/o/r/pulls/5/merge",
                        "cd sub && gh api -X PUT repos/o/r/pulls/5/merge",
                        "bash -c 'gh api -X PUT repos/o/r/pulls/5/merge'"):
            with self.subTest(command=command):
                self.asks(command)

    def test_rest_merges_ask_in_every_path_spelling(self):
        for path in ("repos/o/r/pulls/5/merge", "/repos/o/r/pulls/5/merge",
                     "https://api.github.com/repos/o/r/pulls/5/merge",
                     "https://ghe.example/api/v3/repos/o/r/pulls/5/merge",
                     "api/v3/repos/o/r/pulls/5/merge",
                     "repos/{owner}/{repo}/pulls/5/merge", "repos/o/r/pulls/5/merge?x=1",
                     "repos/o/r/pulls/5/merge/", "repos/o/r/pulls/5/merge#x",
                     "repos/o/r/pulls/5/%6Derge", "REPOS/o/r/PULLS/5/MERGE",
                     "repos//o/r/pulls/5/merge", "repos/o/r/pulls/5/x/../merge",
                     "repos/o/r/merges", "repos/o/r/merge-upstream", "merges", "$EP"):
            with self.subTest(path=path):
                self.asks(f"gh api -X PUT '{path}'" if "$" not in path
                          else f"gh api -X PUT {path}")
        self.assertIn("merge", self.asks("gh api -X PUT repos/o/r/pulls/5/merge"))

    def test_an_unreadable_endpoint_with_fields_asks(self):
        for command in ("gh api $EP -f base=main -f head=f",
                        "gh api \"$EP\" --input b.json", "gh api ${EP} -X POST"):
            with self.subTest(command=command):
                self.write("proj/b.json", '{"base": "main"}\n')
                self.asks(command)

    def test_graphql_merge_mutations_ask_in_every_spelling(self):
        esc = "\\" + "u006d"  # a JSON escape for m, built here so no tool rewrites it
        for n, m in enumerate(self.MUTATIONS):
            doc = f"mutation {{ {m} }}"
            self.write(f"proj/q{n}.graphql", doc + "\n")
            self.write(f"proj/i{n}.json", json.dumps({"query": doc}) + "\n")
            self.write(f"proj/e{n}.json",
                       json.dumps({"query": doc}).replace('"mutation', '"' + esc + "utation")
                       + "\n")
            for command in (f"gh api graphql -f query='{doc}'",
                            f"gh api graphql -F query=@q{n}.graphql",
                            f"gh api graphql --input i{n}.json",
                            f"gh api graphql --input e{n}.json",
                            f"gh api graphql/ -f query='{doc}'",
                            f"gh api 'graphql?x=1' -f query='{doc}'",
                            f"gh api https://api.github.com/graphql/ --input e{n}.json",
                            f"gh api api/graphql -f query='{doc}'"):
                with self.subTest(command=command):
                    reason = self.asks(command)
                    self.assertIn("merge", reason)

    def test_graphql_in_the_url_or_a_suffixed_endpoint_asks(self):
        # Review round 1: a query in the endpoint's own query string, and an endpoint such as
        # graphql.json, got no ask. Whether GitHub accepts either is unprobed; fail closed.
        m = self.MUTATIONS[0]
        for command in (f"gh api -X POST 'graphql?query=mutation{{{m}}}'",
                        "gh api -X POST 'graphql?query=%6Dutation%7BmergePullRequest(input:"
                        "%7B%7D)%7Bx%7D%7D'",
                        f"gh api -X POST 'graphql?query=mutation+{{{m}}}'",
                        # Review round 3: a GET (no -X, no field) with literal braces read as a
                        # blind endpoint, whose own text went unscanned.
                        f"gh api 'graphql?query=mutation{{{m}}}'",
                        f"gh api graphql.json -f query='mutation {{ {m} }}'",
                        f"gh api 'graphql;x' -f query='mutation {{ {m} }}'"):
            with self.subTest(command=command):
                self.assertIn("merge", self.asks(command))

    def test_a_flag_before_the_command_word_is_refused(self):
        # Review round 2: cobra hands a flag before `api` on to the api command (gh 2.89.0,
        # probed 2026-12-05: `gh -X POST api rate_limit` reached the auth step, and `gh -Z api
        # rate_limit` read api as -Z's value), which this parser can't place.
        for command in ("gh -XPUT api repos/o/r/pulls/5/merge",
                        "gh -X PUT api repos/o/r/pulls/5/merge",
                        "gh -fquery='mutation { mergePullRequest { x } }' api graphql",
                        "gh --method PUT api repos/o/r/pulls/5/merge",
                        "gh -b x pr comment 5", "gh -R o/r -X PUT api repos/o/r/pulls/5/merge"):
            with self.subTest(command=command):
                self.assertIn("before", self.denied(command))
        for command in ("gh -R o/r api repos/o/r/pulls/5", "gh --repo=o/r pr view 5",
                        "gh --version", "gh -R o/r issue comment 5 --body x"):
            with self.subTest(command=command):
                self.assertIsNone(self.judge(command))

    def test_placeholders_and_braces_gh_or_bash_fill_ask(self):
        # Review round 2: gh fills {branch} (which may hold slashes), {owner} and {repo} after
        # this check reads the path, and a brace sequence like {m..m} reads as a literal word.
        for endpoint in ("repos/{owner}/{repo}/pulls/5/{branch}", "repos/{branch}/merge",
                         "repos/:owner/:repo/pulls/5/:branch", "repos/o/r/pulls/5/{repo}",
                         "repos/o/r/pulls/5/{m..m}erge", "repos/o/r/pulls/5/{merge,x}"):
            with self.subTest(endpoint=endpoint):
                self.asks(f"gh api -X PUT '{endpoint}'")
        self.asks("gh api -X POST '{branch}' -f query='mutation { x }'")
        # The owner and repo slots hold a placeholder in every ordinary call: no ask on a read,
        # and a read whose URL only names a mutation is no GraphQL call (review round 4).
        # Review round 5: GraphQL is told from the path's shape, never a substring of the URL.
        for read in ("repos/{owner}/{repo}/contents/docs/mutation.md?ref={branch}",
                     "repos/{owner}/{repo}/contents/graphql/mutation.md?ref={branch}",
                     "repos/{owner}/{repo}/contents/mutation.md?ref=graphql-{branch}"):
            with self.subTest(read=read):
                self.assertIsNone(self.judge(f"gh api '{read}'"))
        # Accepted limit (review rounds 4 to 6): a GET whose {branch} fill gh may turn into
        # graphql gets no ask. It needs a crafted branch name and GitHub running a GET mutation,
        # which the GraphQL-over-HTTP spec forbids; any other method asks as a blind endpoint.
        m = "mutation{mergePullRequest(input:{pullRequestId:\"x\"}){clientMutationId}}"
        for endpoint in ("{branch}", "https://{branch}", "repos/acme/mutation-testing/branches/"
                         "{branch}"):
            with self.subTest(endpoint=endpoint):
                self.assertIsNone(self.judge(f"gh api '{endpoint}?query={m}'"))
                self.asks(f"gh api -X POST '{endpoint}?query={m}'")
        self.assertIsNone(self.judge("gh api 'repos/{owner}/{repo}/pulls/5/merge'"))
        self.assertIsNone(self.judge("gh api -X POST 'repos/{owner}/{repo}/issues' -f title=t"))

    def test_naming_a_merge_mutation_stays_linear(self):
        # Review round 3: MERGE_FIELD's leading \w* backtracked quadratically on a long word
        # run (a base64 blob in createCommitOnBranch), past the shim's 4 s kill.
        for blob in ("A" * 200000, "merge" * 40000, "enqueue" * 30000):
            with self.subTest(blob=blob[:10]):
                self.write("proj/big.json", json.dumps({"query": f"mutation {{ x(c: \"{blob}\") }}"}))
                t = time.monotonic()
                got = self.judge("gh api graphql --input big.json")
                self.assertLess(time.monotonic() - t, 1.0)
                self.assertEqual(got and got[0], "ask", got)

    def test_deeply_nested_input_json_never_raises(self):
        # Review round 1: json_strings recursed outside the try, so a deep --input raised
        # RecursionError out of judge (the shim then denies every gh call).
        for n in (1000, 5000, 50000):
            with self.subTest(depth=n):
                self.write("proj/d.json", "[" * n + "]" * n)
                self.assertIsNone(self.judge("gh api graphql --input d.json"))

    def test_reads_that_name_merge_pass(self):
        with open(os.path.join(REPO, "skills", "lanes", "SKILL.md")) as f:
            read = next(line.strip() for line in f if line.strip().startswith("gh api graphql "))
        read = (read.replace("<owner>", "merge-o").replace("<repo>", "merge-x")
                .replace("<n>", "5").replace("<sha>", "0123abcd" * 5))
        for command in (read,
                        "gh api graphql -f query='{ repository(owner: \"o\", name: \"r\") { "
                        "mergeQueue { entries(first: 5) { nodes { position } } } } }'",
                        "gh api graphql -f query='{ x { mergeStateStatus mergedAt } }' "
                        "--jq .data",
                        "gh api repos/o/r/pulls/5/merge",
                        "gh api -X GET repos/o/r/pulls/5/merge",
                        "gh api -X GET repos/o/r/pulls/5/merge -f x=1",
                        "gh api repos/o/r/issues/5/timeline --paginate --jq "
                        "'.[] | select(.event == \"removed_from_merge_queue\")'",
                        "gh api repos/o/r/pulls/5 --jq .merged_at",
                        "gh api repos/merge/merge-tools/issues -f title=t -f body=b",
                        "gh api repos/o/r/issues/5/comments -f body='merge it'"):
            with self.subTest(command=command):
                self.assertIsNone(self.judge(command))

    def test_an_unreadable_merge_file_denies(self):
        for command in ("gh api graphql --input missing.json",
                        "gh api graphql -F query=@missing.graphql",
                        "gh api repos/o/r/pulls/5/merge --input missing.json",
                        "gh api graphql --input /etc/hostname",
                        "gh api -X PUT repos/o/r/pulls/5/merge --bogus"):
            with self.subTest(command=command):
                self.denied(command)


class PinnedToGh(unittest.TestCase):
    """Each flag the installed gh's help lists for a form sits in VALUE_FLAGS or BOOL_FLAGS, as
    the kind gh gives it and with its short. The tables may list more (a newer gh's flags, which
    an older gh rejects anyway); a flag they lack is refused, so this names it."""

    def test_the_tables_hold_every_flag_of_gh_help(self):
        gh = shutil.which("gh")
        if not gh:
            self.skipTest("gh is not installed")
        cfg = tempfile.mkdtemp(prefix="gh-cfg-")
        self.addCleanup(shutil.rmtree, cfg, ignore_errors=True)
        env = dict(os.environ, GH_CONFIG_DIR=cfg, GH_NO_UPDATE_NOTIFIER="1", NO_COLOR="1")
        for form, values in G.VALUE_FLAGS.items():
            words = ["help", "api"] if form == ("api",) else ["help", *form]
            out = subprocess.run([gh, *words], capture_output=True, text=True, env=env,
                                 timeout=30).stdout
            value, boolean = {}, {}
            for sec in re.findall(r"^(?:INHERITED )?FLAGS\n(.*?)(?=^\S|\Z)", out, re.M | re.S):
                for line in sec.splitlines():
                    m = re.match(r"\s+(?:(-\w), )?(--[\w-]+) (\S+)\s{2,}", line + "  ")
                    if m and not line.split(m.group(2), 1)[1].startswith("  "):
                        value[m.group(2)] = m.group(1)
                    elif m := re.match(r"\s+(?:(-\w), )?(--[\w-]+)", line):
                        boolean[m.group(2)] = m.group(1)
            with self.subTest(form=form):
                self.assertTrue(out, "gh help printed nothing")
                self.assertTrue(value or boolean, "gh help listed no flags")
                self.assertEqual(value, {k: values.get(k, "missing") for k in value})
                self.assertEqual(boolean, {k: G.BOOL_FLAGS[form].get(k, "missing")
                                           for k in boolean})


class Shim(unittest.TestCase):
    """The shim against a copy of the module whose index lies in the temp dir."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gh-shim-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.hooks = os.path.join(self.tmp, "hooks")
        os.makedirs(self.hooks)
        shutil.copy(SHIM, self.hooks)
        shutil.copy(os.path.join(HOOKS, "bash_words.py"), self.hooks)
        lst = os.path.join(self.tmp, "list.txt")
        with open(lst, "w") as f:
            f.write(f"{WORD}\n")
        self.index = os.path.join(self.tmp, "index")
        with open(self.index, "w") as f:
            f.write(f"{lst}\n")
        self.env = dict(os.environ, CLAUDE_CONFIG_DIR=self.tmp)

    def module(self, source):
        with open(os.path.join(self.hooks, "gh_publish_check.py"), "w") as f:
            f.write(source)

    def run_shim(self, command):
        event = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": self.tmp}
        p = subprocess.run(["bash", os.path.join(self.hooks, "gh-publish-check.sh")],
                           input=json.dumps(event), capture_output=True, text=True,
                           env=self.env, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def test_a_deny_end_to_end_never_holds_the_word(self):
        with open(MODULE) as f:
            source = f.read()
        self.assertEqual(source.count("\nINDEX = None"), 1)
        self.module(source.replace("\nINDEX = None", f"\nINDEX = {self.index!r}"))
        out = self.run_shim(f"gh pr create -t 'x {WORD}'")
        hso = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(hso["permissionDecision"], "deny")
        self.assertNotIn(WORD.casefold(), out.casefold())
        self.assertEqual(self.run_shim("gh pr create -t fine -d"), "")
        self.assertEqual(self.run_shim("ls"), "")

    def test_a_broken_module_fails_closed_for_gh_only(self):
        for source in ("def broken(:\n", "print('not json')\n", "import sys\nsys.exit(3)\n"):
            self.module(source)
            with self.subTest(source=source):
                out = json.loads(self.run_shim("gh pr view 5"))
                self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
                self.assertIn("could not run", out["hookSpecificOutput"]["permissionDecisionReason"])
                denied = self.run_shim("gh pr view 5")
                for command in ("GH_X=1 gh api x", "cd x && gh pr edit 5 -b y",
                                "echo a; gh issue create", "true\ngh  pr create"):
                    self.assertEqual(self.run_shim(command), denied, command)
                for command in ("ls", "echo hi", "ls -la", "gh run list", "echo gh",
                                "ghpr api", "git push origin gh-pr", "gh-pr issue"):
                    self.assertEqual(self.run_shim(command), "", command)

    def test_a_path_without_cat_still_judges_the_event(self):
        # The shim reads the event with bash's own `$(</dev/stdin)`, or /bin/cat by its absolute
        # path: a PATH holding no cat (a Mac's /usr/bin; here one dir holding only bash, python3
        # and readlink) still gets it read.
        tools = os.path.join(self.tmp, "tools")
        os.makedirs(tools)
        os.symlink(shutil.which("bash"), os.path.join(tools, "bash"))
        os.symlink(sys.executable, os.path.join(tools, "python3"))
        os.symlink(shutil.which("readlink"), os.path.join(tools, "readlink"))
        self.assertIsNone(shutil.which("cat", path=tools))
        with open(MODULE) as f:
            self.module(f.read().replace("\nINDEX = None", f"\nINDEX = {self.index!r}"))
        self.env["PATH"] = tools
        out = json.loads(self.run_shim(f"gh pr create -t 'x {WORD}'"))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.module("import sys\nsys.exit(3)\n")
        out = json.loads(self.run_shim("gh pr view 5"))
        self.assertIn("could not run", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_the_shim_reads_an_event_from_a_socket(self):
        # Claude Code may hand a hook its stdin as a socket, where `$(</dev/stdin)` reads nothing
        # (bash reopens /proc/self/fd/0, ENXIO) and the shim refuses every call. A stub module
        # checks that the whole event arrived: it exits 3 otherwise, and the shim fails closed.
        # 8 MB read a byte at a time would take about 6 s, past the timeout.
        with open(os.path.join(self.hooks, "gh_publish_check.py"), "w") as f:
            f.write("import json, sys\nsys.exit(0 if len(json.load(sys.stdin)['pad']) == 8 << 20 "
                    "else 3)\n")
        event = json.dumps({"tool_name": "Bash", "tool_input": {"command": "gh pr view 5"},
                            "cwd": self.tmp, "pad": "x" * (8 << 20)})
        a, b = socket.socketpair()

        def send():
            a.sendall(event.encode())
            a.shutdown(socket.SHUT_WR)

        # The pool closes last: closing b first ends a send the hook stopped reading.
        with concurrent.futures.ThreadPoolExecutor(1) as pool, a, b:
            pool.submit(send)
            p = subprocess.run(["bash", os.path.join(self.hooks, "gh-publish-check.sh")], stdin=b,
                               capture_output=True, text=True, env=self.env, timeout=4)
        self.assertEqual((p.returncode, p.stdout), (0, ""), p.stderr)

    def test_an_empty_event_is_refused(self):
        for raw in ("", "   \n", " \t\n" * 20000):  # the last within the hook's timeout
            with self.subTest(raw=raw[:8]):
                p = subprocess.run(["bash", SHIM], input=raw, capture_output=True, text=True,
                                   timeout=4)
                out = json.loads(p.stdout)["hookSpecificOutput"]
                self.assertEqual(out["permissionDecision"], "deny")
                self.assertIn("got no hook event", out["permissionDecisionReason"])

    def test_the_shim_is_executable(self):
        self.assertTrue(os.access(SHIM, os.X_OK))


if __name__ == "__main__":
    unittest.main()
