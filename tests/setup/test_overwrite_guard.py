"""hooks/overwrite-guard.sh: the PreToolUse(Write) guard against blind overwrites (stdlib only).

A Write over an existing, non-empty file is denied unless this session's transcript shows a
successful Read, Write or Edit of it (read-proof), and denied when it would cut a file of 1 KB or
more to under a fifth (shrink). The transcripts here are synthetic, in the shapes real ones use:
a tool_use in an assistant message, its tool_result in the next user entry (is_error on a deny),
a subagent's transcript at <session>/subagents/agent-<id>.jsonl. Incident 1 of
docs/blind-overwrite-brief.md is the first case."""
import json
import os
import resource
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

import _down
import _host

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOK = os.path.join(REPO, "hooks", "overwrite-guard.sh")
SID = "4c9dfc5e-45ab-47c6-8a18-8c674f3ff52b"


def old_bash():
    """A bash older than 5 on this host (a Mac's /bin/bash is 3.2), else None: the shim cuts
    less there."""
    for path in ("/bin/bash", shutil.which("bash")):
        if path and os.access(path, os.X_OK):
            p = subprocess.run([path, "-c", 'echo "${BASH_VERSINFO[0]}"'], capture_output=True,
                               text=True, timeout=10)
            if p.stdout.strip().isdigit() and int(p.stdout) < 5:
                return path
    return None


def use(tid, name, **inp):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": tid, "name": name, "input": inp}]}}


def result(tid, error=False, content=None):
    block = {"tool_use_id": tid, "type": "tool_result", "content": "ok"}
    if error:
        block.update(is_error=True, content="PreToolUse:Write hook error: denied")
    if content is not None:
        block["content"] = content
    return {"type": "user", "message": {"role": "user", "content": [block]}}


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.state = os.path.join(self.tmp, "state")
        self.proj = os.path.join(self.tmp, "projects", "-home-hayden-code-karaoke")
        os.makedirs(os.path.join(self.proj, "memory"))
        self.file = os.path.join(self.proj, "memory", "karaoke-personal-product.md")
        self.write(self.file, "x" * 6284)
        self.transcript = os.path.join(self.proj, SID + ".jsonl")
        self.entries([])

    def write(self, path, text):
        with open(path, "w") as f:
            f.write(text)

    def entries(self, rows, path=None):
        path = path or self.transcript
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # A memory index attachment names the file without its content: no proof.
        head = {"type": "attachment", "attachment": {"type": "instructions", "files": [
            {"path": os.path.join(self.proj, "memory", "MEMORY.md"),
             "content": "- [Karaoke](karaoke-personal-product.md)"}]}}
        # Raw UTF-8, as Claude Code writes them: a non-ASCII name is not \u-escaped.
        with open(path, "w", encoding="utf-8") as f:
            for r in [head] + rows:
                f.write(json.dumps(r, separators=(",", ":"), ensure_ascii=False) + "\n")

    def fire(self, content="PLACEHOLDER", path=None, **extra):
        event = {"session_id": SID, "transcript_path": self.transcript, "cwd": self.tmp,
                 "hook_event_name": "PreToolUse", "tool_name": "Write",
                 "tool_input": {"file_path": path or self.file, "content": content}, **extra}
        env = dict(os.environ, XDG_STATE_HOME=self.state, **getattr(self, "fire_env", {}))
        p = subprocess.run(["bash", HOOK], input=json.dumps(event), capture_output=True,
                           text=True, env=env, timeout=10)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else None

    def log(self):
        try:
            with open(os.path.join(self.state, "dotclaude", "overwrite-guard.log")) as f:
                return f.read()
        except FileNotFoundError:
            return ""

    def assertDenied(self, out, rule):
        self.assertIsNotNone(out, "expected a deny")
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn(f"deny {rule}", self.log())


class Guard(Fixture):
    def test_the_incident_is_denied_by_read_proof(self):
        out = self.fire()
        self.assertDenied(out, "read-proof")
        self.assertIn("has not read it", out["permissionDecisionReason"])
        self.assertIn("6284 bytes", out["permissionDecisionReason"])

    def test_a_new_file_or_an_empty_one_is_allowed(self):
        self.assertIsNone(self.fire(path=os.path.join(self.proj, "memory", "new.md")))
        empty = os.path.join(self.proj, "empty.md")
        self.write(empty, "")
        self.assertIsNone(self.fire(path=empty))

    def test_a_read_then_a_full_write_is_allowed(self):
        self.entries([use("toolu_1", "Read", file_path=self.file), result("toolu_1")])
        self.assertIsNone(self.fire("y" * 6000))

    def test_a_read_then_a_stub_is_denied_by_shrink(self):
        self.entries([use("toolu_1", "Read", file_path=self.file), result("toolu_1")])
        out = self.fire()
        self.assertDenied(out, "shrink")
        self.assertIn("from 6284 to 11 bytes", out["permissionDecisionReason"])

    def test_shrink_spares_small_files_and_moderate_cuts(self):
        self.entries([use("toolu_1", "Read", file_path=self.file), result("toolu_1")])
        self.assertIsNone(self.fire("y" * 1300))   # just over a fifth of 6284
        small = os.path.join(self.proj, "small.md")
        self.write(small, "z" * 1000)
        self.entries([use("toolu_2", "Read", file_path=small), result("toolu_2")])
        self.assertIsNone(self.fire("hi", path=small))

    def test_an_earlier_write_or_edit_is_proof(self):
        for name in ("Write", "Edit", "MultiEdit"):
            with self.subTest(tool=name):
                self.entries([use("toolu_1", name, file_path=self.file), result("toolu_1")])
                self.assertIsNone(self.fire("y" * 6000))

    def bash(self, command, cwd=None, error=False):
        call = use("toolu_1", "Bash", command=command)
        call["cwd"] = cwd or self.proj  # each transcript entry carries the cwd it ran in
        self.entries([call, result("toolu_1", error)])
        return self.fire("y" * 6000)

    def test_a_bash_command_naming_the_files_path_is_proof(self):
        name = os.path.basename(self.file)
        for command in (f"cat memory/{name}", f"cat ./memory/{name}", f"head -50 '{self.file}'",
                        f"python3 - <<'EOF'\np='memory/{name}'\nEOF"):
            with self.subTest(command=command):
                self.assertIsNone(self.bash(command))
        self.assertIsNone(self.bash(f"cat {name}", cwd=os.path.join(self.proj, "memory")))

    def test_a_bash_command_naming_the_path_another_way_is_proof(self):
        name = os.path.basename(self.file)
        sub = os.path.join(self.proj, "spikes")
        self.assertIsNone(self.bash(f"cat ../memory/{name}", cwd=sub))
        self.fire_env = {"HOME": self.tmp}
        self.assertIsNone(self.bash(f"cat ~/projects/-home-hayden-code-karaoke/memory/{name}"))
        spaced = os.path.join(self.proj, "my notes.md")
        self.write(spaced, "z" * 2000)
        call = use("toolu_1", "Bash", command="cat my\\ notes.md")
        call["cwd"] = self.proj
        self.entries([call, result("toolu_1")])
        self.assertIsNone(self.fire("y" * 2000, path=spaced))

    def test_a_bash_command_naming_another_file_is_no_proof(self):
        name = os.path.basename(self.file)
        for command, cwd in (("cat memory/MEMORY.md", None),
                             (f"cat {name}", None),                        # not in this cwd
                             (f"cat other/memory/{name}", None),
                             (f"cat memory/{name}.bak", None),
                             (f"cat memory/{name}~", None),               # an editor backup
                             (f"cat memory/{name}\\ copy", None),         # a longer name
                             (f"cat old\\ {name}", os.path.join(self.proj, "memory")),
                             (f"cat memory/{name}", os.path.join(self.tmp, "elsewhere"))):
            with self.subTest(command=command, cwd=cwd):
                self.assertDenied(self.bash(command, cwd), "read-proof")
        self.assertDenied(self.bash(f"cat {self.file}", error=True), "read-proof")

    def test_dotdot_resolves_from_the_real_cwd(self):
        # cwd is a link into another tree: the shell's ../ is the real parent, not the link's.
        elsewhere = os.path.join(self.tmp, "data", "r", "d")
        os.makedirs(elsewhere)
        link = os.path.join(self.proj, "memory", "sub")
        os.symlink(elsewhere, link)
        name = os.path.basename(self.file)
        self.assertDenied(self.bash(f"cat ../{name}", cwd=link), "read-proof")

    def test_a_denied_or_failed_call_is_no_proof(self):
        self.entries([use("toolu_1", "Write", file_path=self.file, content="PLACEHOLDER"),
                      result("toolu_1", error=True)])
        self.assertDenied(self.fire("y" * 6000), "read-proof")

    def test_a_call_with_no_result_yet_is_no_proof(self):
        # A Read in the same parallel batch as the Write has no result when the Write is judged.
        self.entries([use("toolu_1", "Read", file_path=self.file)])
        self.assertDenied(self.fire("y" * 6000), "read-proof")

    def test_another_file_with_the_same_name_is_no_proof(self):
        other = os.path.join(self.tmp, "terrarium", "karaoke-personal-product.md")
        os.makedirs(os.path.dirname(other))
        self.write(other, "other")
        self.entries([use("toolu_1", "Read", file_path=other), result("toolu_1")])
        self.assertDenied(self.fire("y" * 6000), "read-proof")

    def test_a_relative_or_symlinked_path_matches(self):
        link = os.path.join(self.tmp, "mem")
        os.symlink(os.path.join(self.proj, "memory"), link)
        self.entries([use("toolu_1", "Read", file_path=os.path.relpath(self.file, self.tmp)),
                      result("toolu_1")])
        self.assertIsNone(self.fire("y" * 6000, path=os.path.join(link, os.path.basename(self.file))))

    def test_a_symlink_with_another_name_matches(self):
        # Read through the link, Write through the link: the line names the link, not the target.
        link = os.path.join(self.tmp, "notes.md")
        os.symlink(self.file, link)
        self.entries([use("toolu_1", "Read", file_path=link), result("toolu_1")])
        self.assertIsNone(self.fire("y" * 6000, path=link))
        call = use("toolu_1", "Bash", command="cat notes.md")
        call["cwd"] = self.tmp
        self.entries([call, result("toolu_1")])
        self.assertIsNone(self.fire("y" * 6000, path=link))

    def test_a_read_through_a_link_with_another_name_proves_the_target(self):
        link = os.path.join(self.tmp, "alias.md")
        os.symlink(self.file, link)
        self.entries([use("toolu_1", "Read", file_path=link), result("toolu_1")])
        self.assertIsNone(self.fire("y" * 6000))
        # The fallback still pairs results: a failed Read through the link is no proof.
        self.entries([use("toolu_1", "Read", file_path=link), result("toolu_1", error=True)])
        self.assertDenied(self.fire("y" * 6000), "read-proof")

    def test_notebook_edit_and_an_instructions_file_are_proof(self):
        self.entries([use("toolu_1", "NotebookEdit", notebook_path=self.file), result("toolu_1")])
        self.assertIsNone(self.fire("y" * 6000))
        self.entries([{"type": "attachment", "attachment": {"type": "instructions", "files": [
            {"path": self.file, "content": "x"}]}}])
        self.assertIsNone(self.fire("y" * 6000))

    def test_a_malformed_entry_skips_only_itself(self):
        name = os.path.basename(self.file)
        bad = [{"type": "attachment", "attachment": {"type": "instructions", "files": 7,
                                                     "note": name}},
               {"type": "user", "message": f"a string message naming {name}"},
               dict(use("toolu_0", "Bash", command=f"cat memory/{name}"), cwd=5)]
        self.entries(bad + [use("toolu_1", "Read", file_path=self.file), result("toolu_1")])
        self.assertIsNone(self.fire("y" * 6000))
        self.entries(bad)
        self.assertDenied(self.fire("y" * 6000), "read-proof")
        self.assertNotIn("no-transcript", self.log())

    def test_a_non_ascii_name_matches(self):
        cafe = os.path.join(self.proj, "café — notes.md")
        self.write(cafe, "z" * 2000)
        self.assertDenied(self.fire("y" * 2000, path=cafe), "read-proof")
        self.entries([use("toolu_1", "Read", file_path=cafe), result("toolu_1")])
        self.assertIsNone(self.fire("y" * 2000, path=cafe))

    def test_an_at_mention_is_proof(self):
        self.entries([{"type": "attachment", "attachment": {
            "type": "file", "filename": self.file, "displayPath": "x", "content": {}}}])
        self.assertIsNone(self.fire("y" * 6000))

    def test_a_subagent_is_judged_by_its_own_transcript(self):
        agent_transcript = os.path.join(self.proj, SID, "subagents", "agent-a1b2c3.jsonl")
        # The parent read it; the subagent did not.
        self.entries([use("toolu_1", "Read", file_path=self.file), result("toolu_1")])
        self.entries([], path=agent_transcript)
        self.assertDenied(self.fire("y" * 6000, agent_id="a1b2c3"), "read-proof")
        self.entries([use("toolu_9", "Read", file_path=self.file), result("toolu_9")],
                     path=agent_transcript)
        self.assertIsNone(self.fire("y" * 6000, agent_id="a1b2c3"))

    def test_no_transcript_skips_read_proof_but_keeps_shrink(self):
        os.remove(self.transcript)
        self.assertIsNone(self.fire("y" * 6000))
        self.assertIn("no-transcript", self.log())
        self.assertDenied(self.fire(), "shrink")

    def test_garbage_lines_are_skipped(self):
        with open(self.transcript, "a") as f:
            f.write('{"broken karaoke-personal-product.md\n')
        self.assertDenied(self.fire("y" * 6000), "read-proof")

    def test_a_line_too_deep_for_json_skips_only_itself(self):
        name = os.path.basename(self.file)
        deep = "[" * 100000 + " " + name + "\n"   # RecursionError in json, not ValueError
        self.entries([])
        with open(self.transcript, "a") as f:   # ahead of the proof, so the scan meets it first
            f.write(deep)
            for r in (use("toolu_1", "Read", file_path=self.file), result("toolu_1")):
                f.write(json.dumps(r) + "\n")
        self.assertIsNone(self.fire("y" * 6000))
        self.assertDenied(self.fire("y"), "shrink")   # the guard ran on: it didn't fail open
        self.entries([])
        with open(self.transcript, "a") as f:
            f.write(deep)
        self.assertDenied(self.fire("y" * 6000), "read-proof")
        self.assertNotIn("error", self.log())

    def test_a_guard_that_cannot_run_denies_overwrites_only(self):
        empty, new = os.path.join(self.tmp, "empty"), os.path.join(self.tmp, "new")
        self.write(empty, "")
        spaced = os.path.join(self.tmp, "a b \u00e9.md")
        self.write(spaced, "x")
        odd = os.path.join(self.tmp, 'new"q')

        def write(path, content="x"):
            return {"tool_name": "Write", "cwd": self.tmp,
                    "tool_input": {"content": content, "file_path": path}}

        def bash(command):
            return {"tool_name": "Bash", "cwd": self.tmp, "tool_input": {
                "command": command, "description": "a -> b"}}
        fake = f'"file_path": "{new}", "tool_name": "Bash" > tee'  # text inside the content
        cases = {
            "existing": (write(self.file), True), "quoted text": (write(self.file, fake), True),
            "spaced": (write(spaced), True), "undecoded": (write(odd), True),
            "new": (write(new), False), "new, quoted text": (write(new, fake), False),
            "empty": (write(empty), False), "device": (write("/dev/null"), False),
            "edit": ({"tool_name": "Edit", "tool_input": {"file_path": self.file}}, False),
            "no path": ({"tool_name": "Write", "tool_input": {}}, False)}
        for c in ("echo x > f", "echo x >f", "a >| f", "a &> f", "a >&1.log", "ls | tee f",
                  "ls\ntee f", "a >> b; c > d", "a 2>&1 > f", ">&2 >&2 " * 9000 + "> f",
                  "a >&2026-12-21", "a >&12-", "a 2>&1-2; b", "a >&--", "a >&2|tee f",
                  "a 2>&1|tee f", "a >&-|tee f"):
            cases["bash " + c[-20:]] = (bash(c), True)
        for c in ("ls", "a >> f", "a 2>&1", "a >&2; b", "a > /dev/null 2>&1", "echo committee",
                  "a >&2\nb", "wc <> f", ">&2 " * 20000, "a >&12", "a >&-", "a 2>&-; b"):
            cases["bash pass " + c[:20]] = (bash(c), False)
        env = dict(os.environ, XDG_STATE_HOME=self.state)
        results = _down.run(self.tmp, "overwrite-guard.sh",
                            {n: e for n, (e, _) in cases.items()}, env)
        _down.check(self, results, {n: d for n, (_, d) in cases.items()})
        self.assertIn("deny cannot-run Write it ran past 4 s", self.log())
        for key, (_, _, secs) in results.items():
            self.assertLess(secs, 5, key)  # the hook's own timeout, which allows

    def test_garbage_names_no_call_so_it_passes(self):
        p = subprocess.run(["bash", HOOK], input="not json", capture_output=True, text=True,
                           env=dict(os.environ, XDG_STATE_HOME=self.state), timeout=10)
        self.assertEqual((p.returncode, p.stdout), (0, ""))
        self.assertIn("error", self.log())
        blocked = os.path.join(self.tmp, "blocked")
        self.write(blocked, "")  # a file where the state dir should be
        p = subprocess.run(["bash", HOOK], input="not json", capture_output=True, text=True,
                           env=dict(os.environ, XDG_STATE_HOME=blocked), timeout=10)
        self.assertEqual((p.returncode, p.stdout), (0, ""))

    def test_other_tools_pass(self):
        event = {"session_id": SID, "transcript_path": self.transcript, "cwd": self.tmp,
                 "tool_name": "Edit", "tool_input": {"file_path": self.file}}
        p = subprocess.run(["bash", HOOK], input=json.dumps(event), capture_output=True,
                           text=True, env=dict(os.environ, XDG_STATE_HOME=self.state))
        self.assertEqual(p.stdout, "")


class BashGuard(Fixture):
    """The Bash rule: a write that truncates an existing, non-empty file (`>`, `>|`, `>!`, `&>`,
    `>& file`, `tee` without -a) this session never read is denied once."""

    NAME = "memory/karaoke-personal-product.md"

    def setUp(self):
        super().setUp()
        self.scratch = os.path.join(self.tmp, "scratch")
        os.makedirs(self.scratch)
        # The test tree sits under the sandbox's /tmp/claude-<uid>: only this root is temp here.
        self.fire_env = {"OVERWRITE_GUARD_TEMP_ROOTS": self.scratch}

    def run_bash(self, command, cwd=None, **extra):
        event = {"session_id": SID, "transcript_path": self.transcript, "cwd": cwd or self.proj,
                 "hook_event_name": "PreToolUse", "tool_name": "Bash",
                 "tool_input": {"command": command, "description": "x"}, **extra}
        env = dict(os.environ, XDG_STATE_HOME=self.state, **self.fire_env)
        # Raw UTF-8, as Claude Code sends it: bash's string cuts see multibyte text.
        p = subprocess.run(["bash", HOOK], input=json.dumps(event, ensure_ascii=False),
                           capture_output=True, text=True, env=env, timeout=10)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else None

    def denied(self, command, rule="bash-read-proof", **kw):
        before = len(self.log())
        out = self.run_bash(command, **kw)
        self.assertIsNotNone(out, "expected a deny")
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn(f"deny {rule}", self.log()[before:])  # this call's lines, not earlier ones
        return out["permissionDecisionReason"]

    def resent(self, command, reason, tid="toolu_7"):
        """The transcript after a deny of command: its tool_use and an is_error result holding
        the reason, as Claude Code records a PreToolUse deny."""
        call = dict(use(tid, "Bash", command=command), cwd=self.proj)
        return [call, result(tid, error=True, content=f"PreToolUse:Bash hook error: {reason}")]

    def test_the_incident_shape_is_denied(self):
        reason = self.denied(f"cat > {self.NAME} <<'EOF'\nPLACEHOLDER\nEOF")
        self.assertIn(self.NAME, reason)
        self.assertIn("[overwrite-guard bash ", reason)

    def test_every_truncating_spelling_is_denied(self):
        for command in (f"echo x > {self.NAME}", f"echo x >| {self.NAME}", f"echo x >! {self.NAME}",
                        f"make &> {self.NAME}", f"make 2> {self.NAME}", f"make >& {self.NAME}",
                        f"echo x | tee {self.NAME}", f"echo x | tee -p {self.NAME}",
                        f"echo x | sudo tee {self.NAME} >/dev/null",
                        f"bash -c 'echo x > {self.NAME}'",
                        f"out={self.NAME}; echo x > \"$out\"",
                        f"true && echo x > {self.NAME} || false",
                        f"cd memory && echo x > karaoke-personal-product.md",
                        f"(cd memory; echo x > karaoke-personal-product.md)",
                        f"echo x > {self.file}"):
            with self.subTest(command=command):
                self.denied(command)

    def test_a_quoted_or_escaped_name_is_denied(self):
        spaced = os.path.join(self.proj, "my notes.md")
        self.write(spaced, "z" * 20)
        for command in ('echo x > "my notes.md"', "echo x > 'my notes.md'", "echo x > my\\ notes.md"):
            with self.subTest(command=command):
                self.denied(command)

    def test_a_tilde_path_is_denied(self):
        self.fire_env["HOME"] = self.proj
        self.denied(f"echo x > ~/{self.NAME}")

    def test_two_targets_go_in_one_reason(self):
        other = os.path.join(self.proj, "other.md")
        self.write(other, "z")
        reason = self.denied(f"echo a > {self.NAME}; echo b > other.md")
        self.assertIn(self.NAME, reason)
        self.assertIn("other.md", reason)
        self.assertEqual(reason.count("[overwrite-guard bash "), 2)
        self.assertEqual(self.log().count("deny bash-read-proof"), 2)

    def test_a_resend_after_the_deny_passes(self):
        command = f"cat > {self.NAME} <<'EOF'\nnew\nEOF"
        reason = self.denied(command)
        self.entries(self.resent(command, reason))
        self.assertIsNone(self.run_bash(command))
        self.assertIn("pass bash-once", self.log())
        # Once per file: another command onto the same file passes too, another file doesn't.
        self.assertIsNone(self.run_bash(f"echo x > {self.NAME}"))
        other = os.path.join(self.proj, "other.md")
        self.write(other, "z")
        self.denied("echo x > other.md")

    def test_the_marker_counts_only_in_a_tool_result(self):
        command = f"echo x > {self.NAME}"
        reason = self.denied(command)
        said = {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "text", "text": reason}]}}
        self.entries([said])
        self.denied(command)

    def test_the_marker_counts_only_in_an_errored_bash_result(self):
        command = f"echo x > {self.NAME}"
        reason = self.denied(command)
        for rows in ([use("t1", "Bash", command="echo it"), result("t1", content=reason)],
                     [use("t1", "Read", file_path="/a/b.log"), result("t1", content=reason)],
                     [use("t1", "Read", file_path="/a/b"), result("t1", error=True, content=reason)]):
            with self.subTest(rows=rows[0]["message"]["content"][0]["name"]):
                self.entries(rows)
                self.denied(command)
        # A deny whose own call a compaction dropped still counts, so it can't repeat forever.
        self.entries([result("t1", error=True, content=reason)])
        self.assertIsNone(self.run_bash(command))

    def test_a_marker_in_a_list_content_counts(self):
        command = f"echo x > {self.NAME}"
        reason = self.denied(command)
        rows = self.resent(command, reason)
        rows[1]["message"]["content"][0]["content"] = [{"type": "text", "text": reason}]
        self.entries(rows)
        self.assertIsNone(self.run_bash(command))

    def test_a_read_first_passes(self):
        self.entries([use("toolu_1", "Read", file_path=self.file), result("toolu_1")])
        self.assertIsNone(self.run_bash(f"echo x > {self.NAME}"))
        self.entries([dict(use("toolu_1", "Bash", command=f"cat {self.NAME}"), cwd=self.proj),
                      result("toolu_1")])
        self.assertIsNone(self.run_bash(f"echo x | tee {self.NAME}"))

    def test_appends_fds_and_devices_pass(self):
        for command in (f"echo x >> {self.NAME}", f"make &>> {self.NAME}", f"echo x | tee -a {self.NAME}",
                        f"echo x | tee --append {self.NAME}", "make > /dev/null 2>&1", "echo x >&2",
                        "make 2>&1 | head", "echo x > /dev/stderr", f"cat < {self.NAME}",
                        f"wc -l <> {self.NAME}", "ls -l"):
            with self.subTest(command=command):
                self.assertIsNone(self.run_bash(command))
        self.assertNotIn("deny", self.log())

    def test_new_and_empty_targets_pass(self):
        empty = os.path.join(self.proj, "empty.md")
        self.write(empty, "")
        self.assertIsNone(self.run_bash("echo x > empty.md"))
        self.assertIsNone(self.run_bash("echo x > brand-new.md"))
        os.makedirs(os.path.join(self.proj, "sub"))
        self.assertIsNone(self.run_bash(f"cd sub && echo x > {os.path.basename(self.file)}"))

    def test_temp_targets_pass(self):
        kept = os.path.join(self.scratch, "out.txt")
        self.write(kept, "z" * 100)
        for command in (f"echo x > {kept}", "echo x > $TMPDIR/out.txt", "echo x > ${TMPDIR}/out.txt",
                        'echo x > "$TMPDIR/out.txt"', 't=$(mktemp); echo x > "$t"',
                        't="$(mktemp -d)"; echo x > $t', 'cd "$TMPDIR" && echo x > out.txt'):
            with self.subTest(command=command):
                self.assertIsNone(self.run_bash(command))

    def test_a_path_is_temp_by_where_it_leads(self):
        os.symlink(self.proj, os.path.join(self.scratch, "l"))
        os.symlink(self.file, os.path.join(self.scratch, "f.md"))
        for command in (f"echo x > {self.scratch}/l/{self.NAME}", f"echo x > {self.scratch}/f.md",
                        f"cd {self.scratch}/l && echo x > {self.NAME}",
                        # A `..` after a link goes up from where the link leads.
                        f"echo x > {self.scratch}/l/../{os.path.basename(self.proj)}/{self.NAME}"):
            with self.subTest(command=command):
                self.denied(command)
        # A temp root that is itself a link, as /tmp is on macOS, holds temp files all the same.
        root = os.path.join(self.tmp, "root")
        os.symlink(self.scratch, root)
        self.write(os.path.join(self.scratch, "out.txt"), "z" * 100)
        self.fire_env = {"OVERWRITE_GUARD_TEMP_ROOTS": root}
        self.assertIsNone(self.run_bash(f"echo x > {root}/out.txt"))

    def test_a_tmpdir_the_command_sets_is_read_as_what_it_holds(self):
        kept = os.path.join(self.scratch, "out.txt")
        self.write(kept, "z" * 100)
        for command in (f"TMPDIR={self.proj}; echo x > $TMPDIR/{self.NAME}",
                        f'TMPDIR={self.proj}; echo x > "${{TMPDIR}}/{self.NAME}"',
                        f"true && TMPDIR={self.proj}; echo x > $TMPDIR/{self.NAME}"):
            with self.subTest(command=command):
                self.denied(command)
        self.denied(f"TMPDIR={self.proj}/a; echo x > $TMPDIR/../{self.NAME}")
        self.denied(f"export TMPDIR={self.proj}; echo x > $TMPDIR/{self.NAME}", "bash-unresolved")
        for command in (f"TMPDIR={self.scratch}; echo x > $TMPDIR/out.txt",
                        "TMPDIR=$(mktemp -d); echo x > $TMPDIR/out.txt",
                        f"TMPDIR={self.proj} make > $TMPDIR/out.txt"):  # for make only
            with self.subTest(command=command):
                self.assertIsNone(self.run_bash(command))

    def test_a_path_that_climbs_out_of_tmpdir_is_not_temp(self):
        self.denied("echo x > $TMPDIR/../f.md", "bash-unresolved")
        self.denied("echo x > $TMPDIR/a/../../f.md", "bash-unresolved")
        self.assertIsNone(self.run_bash("echo x > $TMPDIR/a/../f.md"))

    def test_tmpdir_outside_the_sandbox_is_plain_tmp(self):
        # Outside it the shell's TMPDIR is the hook's own, or /tmp. self.tmp stands in for that.
        self.write(os.path.join(self.tmp, "log.txt"), "z" * 100)
        self.fire_env["TMPDIR"] = self.tmp

        def off(command, **kw):
            return {"tool_input": {"command": command, "dangerouslyDisableSandbox": True}, **kw}
        command = 'make > "$TMPDIR/log.txt"'
        self.assertIsNone(self.run_bash(command))
        self.denied(command, **off(command))
        self.assertIsNone(self.run_bash(command, **off('make > "$TMPDIR/new.txt"')))
        # Set where it may not run, it may still hold what it held before.
        maybe = "true && TMPDIR=/a/b; make > $TMPDIR/log.txt"
        self.denied(maybe, **off(maybe))
        other = 'make > "${TMPDIR:-/var/tmp}/log.txt"'
        self.assertIsNone(self.run_bash(other))
        self.denied(other, "bash-unresolved", **off(other))
        # A file this session's own sandbox-off command named is known, however it was spelled.
        for spelled in ('"$TMPDIR/log.txt"', "$TMPDIR/log.txt", "${TMPDIR}/log.txt",
                        '"$TMPDIR"/log.txt', "${TMPDIR:-/tmp}/log.txt"):
            for ran_off in (True, False):
                with self.subTest(spelled=spelled, ran_off=ran_off):
                    self.entries([dict(use("t1", "Bash", command=f"make > {spelled}",
                                           dangerouslyDisableSandbox=ran_off), cwd=self.proj),
                                  result("t1")])
                    if ran_off:
                        self.assertIsNone(self.run_bash(command, **off(command)))
                    else:  # sandboxed, $TMPDIR was another folder
                        self.denied(command, **off(command))

    def test_a_tmpdir_with_a_trailing_slash_names_the_same_file(self):  # macOS's own form
        self.write(os.path.join(self.tmp, "log.txt"), "z" * 100)
        self.fire_env["TMPDIR"] = self.tmp + "/"
        command = 'make > "$TMPDIR/log.txt"'
        inp = {"command": command, "dangerouslyDisableSandbox": True}
        self.denied(command, tool_input=inp)
        self.entries([dict(use("t1", "Bash", **inp), cwd=self.proj), result("t1")])
        self.assertIsNone(self.run_bash(command, tool_input=inp))

    def test_a_command_that_sets_tmpdir_proves_nothing_about_the_plain_one(self):
        log = os.path.join(self.tmp, "log.txt")
        self.write(log, "z" * 100)
        self.fire_env["TMPDIR"] = self.tmp
        self.entries([dict(use("t1", "Bash", command="TMPDIR=/a/b; cat $TMPDIR/log.txt",
                               dangerouslyDisableSandbox=True), cwd=self.proj), result("t1")])
        self.denied(f"echo x > {log}")

    def test_a_bash_c_script_reads_the_tmpdir_it_is_given(self):
        self.denied(f"TMPDIR={self.proj} bash -c 'echo x > $TMPDIR/{self.NAME}'")
        self.assertIsNone(self.run_bash(f"D={self.scratch}/a; echo x > $D/../f.md"))
        self.denied(f"env TMPDIR={self.proj} bash -c 'echo x > $TMPDIR/{self.NAME}'")
        self.denied(f"nice env A=1 TMPDIR={self.proj} bash -c 'echo x > $TMPDIR/{self.NAME}'")
        self.assertIsNone(self.run_bash("bash -c 'echo x > $TMPDIR/f.md'"))

    def test_an_unreadable_commands_tmpdir_write_follows_the_same_rule(self):
        guard = load_guard()
        self.assertFalse(guard.raw_writes("echo x > $TMPDIR/a", None))
        self.assertTrue(guard.raw_writes("echo x > $TMPDIR/a", None, off=True))
        self.assertTrue(guard.raw_writes("echo x > $TMPDIR/../a", None))
        self.assertTrue(guard.raw_writes("TMPDIR=/a/b; echo x > ${TMPDIR}/a", None))

    def test_pwd_loops_and_a_temp_cwd_resolve(self):
        for command in (f'S=$PWD/memory; echo x > "$S/karaoke-personal-product.md"',
                        "for f in other karaoke-personal-product; do echo x > memory/$f.md; done",
                        "echo x > $PWD/" + self.NAME):
            with self.subTest(command=command):
                self.assertIn(self.NAME, self.denied(command))
        for command in (f"cd {self.scratch} && S=$PWD/e2e && echo x > $S/out.txt",
                        f"cd {self.scratch} && for m in a b; do echo x > $m.ansi; done",
                        f"cd {self.scratch} && echo x > src/$name.js",
                        "for f in new1 new2; do echo x > $f.md; done"):
            with self.subTest(command=command):
                self.assertIsNone(self.run_bash(command))
        self.denied("for f in *.md; do echo x > $f; done", "bash-unresolved")

    def test_an_unknown_part_matching_no_file_passes(self):
        for command in ("echo x > *.md", "echo x > memory/review-$H.diff",
                        "echo x > memory/diff-$(git rev-parse --short HEAD).patch",
                        "mkdir -p out && echo x > out/run-$i.log"):
            with self.subTest(command=command):
                self.assertIsNone(self.run_bash(command))

    def test_last_word_patterns_and_process_substitutions(self):
        self.denied("mkdir -p memory && cd $_ && echo x > karaoke-personal-product.md")
        self.assertIsNone(self.run_bash(f"mkdir -p {self.scratch}/t && cd $_ && echo x > a.md"))
        self.assertIsNone(self.run_bash(
            'h=$(git rev-parse --short HEAD); log=memory/drill-$h.log; echo x > "$log"'))
        self.denied('h=$(date); log=memory/karaoke-$h.md; echo x > "$log"', "bash-unresolved")
        self.assertIsNone(self.run_bash("make | tee >(grep err) > /dev/null"))
        self.assertIsNone(self.run_bash("make > >(tee -a run.log)"))

    def test_brackets_defaults_and_unknown_dirs(self):
        route = os.path.join(self.proj, "app", "[slug]")
        os.makedirs(route)
        self.write(os.path.join(route, "page.tsx"), "z" * 10)
        self.denied("cat > 'app/[slug]/page.tsx' <<'EOF'\nx\nEOF")
        self.assertIsNone(self.run_bash("echo x > app/[slug]/layout.tsx"))
        self.assertIsNone(self.run_bash("echo x > ${TMPDIR:-/tmp}/out.txt"))
        # a default other than TMPDIR's may name its word: an unknown part (round 12)
        self.denied("out=memory; echo x > ${out:-x}/karaoke-personal-product.md", "bash-unresolved")
        self.assertIsNone(self.run_bash(
            "H=$(git rev-parse HEAD); D=memory/final-$H; mkdir -p $D; echo x > $D/test.log"))
        self.denied("echo x > memory/$(pick)/../karaoke-personal-product.md")  # `x/..` folds away
        self.assertIsNone(self.run_bash("echo x > memory/$(pick)/karaoke-personal-product.md"))
        os.makedirs(os.path.join(self.proj, "memory", "old"))
        self.write(os.path.join(self.proj, "memory", "old", "karaoke-personal-product.md"), "z")
        self.denied("echo x > memory/$(pick)/karaoke-personal-product.md", "bash-unresolved")

    def test_review_round_1_cases(self):
        os.makedirs(os.path.join(self.proj, "sub"))
        self.write(os.path.join(self.proj, "sub", "notes.md"), "z")
        self.write(os.path.join(self.proj, "notes.md"), "z")
        self.write(os.path.join(self.proj, "1.log"), "z")
        sub, top = os.path.join(self.proj, "sub", "notes.md"), os.path.join(self.proj, "notes.md")
        # Bodies in two pieces: the second one is read, from its own cwd.
        for command in ("(true); (echo y > notes.md)", "v=$(date); x=$(echo y > notes.md)"):
            with self.subTest(command=command):
                self.assertIn(top, self.denied(command))
        reason = self.denied("(echo y > notes.md); cd sub && (true)")
        self.assertNotIn(sub, reason)
        # A body nested in a subshell runs in that subshell's cwd.
        reason = self.denied("(cd sub && x=$(echo y > notes.md))")
        self.assertIn(sub, reason)
        self.assertNotIn(top + ")", reason)
        # `cd -` goes back; with no cd before it, the cwd is unknown.
        self.assertIn(top, self.denied("cd sub && cd - && echo y > notes.md"))
        self.denied("cd - && echo y > notes.md", "bash-unresolved")
        # `>&` onto a word that isn't an fd writes a file, past both prefilters.
        self.assertIn("1.log", self.denied("make >&1.log"))
        for word in ("2026-12-21", "1-2", "12-", "--"):  # digits and dashes, but no fd in zsh
            with self.subTest(word=word):
                self.write(os.path.join(self.proj, word), "old\n")
                self.assertIn(word, self.denied(f"make >&{word}"))
        for word in ("2", "12", "-"):
            with self.subTest(word=word):
                self.write(os.path.join(self.proj, word), "old\n")
                self.assertIsNone(self.run_bash(f"make >&{word}; make 2>&{word}"))
        # A shell's options before -c.
        self.assertIn(top, self.denied("bash -o pipefail -c 'echo y > notes.md'"))
        self.assertIn(top, self.denied("bash -O extglob -e -c 'echo y > notes.md'"))

    def test_the_shells_agree_on_what_an_fd_is(self):
        # What HARMLESS cuts must be an fd copy to the shell itself. zsh runs Claude's Bash calls,
        # and it takes only all digits or a single `-` for one.
        files = {"zsh": ("2026-12-21", "1-2", "12-", "2-", "--"), "bash": ("2026-12-21", "1-2")}
        for shell, words in files.items():
            if not shutil.which(shell):
                continue
            for word in words + ("2", "-"):
                with self.subTest(shell=shell, word=word):
                    d = os.path.join(self.tmp, shell, word.replace("-", "_"))
                    path = os.path.join(d, word)
                    os.makedirs(d)
                    self.write(path, "old\n")
                    norc = ["-f"] if shell == "zsh" else ["--norc"]
                    subprocess.run([shell, *norc, "-c", f"echo new >&{word}"], cwd=d,
                                   capture_output=True, timeout=10)
                    with open(path) as f:
                        self.assertEqual(f.read(), "new\n" if word in words else "old\n")

    def test_a_huge_command_passes_the_shim_fast(self):
        # bash's ${var//...} is quadratic: 5,000 `>>` in a 465 KB command took the shim 67 s,
        # and in 65 KB 2.2 s.
        # The last two stay under the shim's 16 KB limit, so its bash cuts run (0.58 s measured
        # for 5,400 `é>>` at 16,365 characters). ${#event} counts characters only in a UTF-8
        # locale, as Claude Code's hooks get here; under C it counts bytes.
        # CPU time, since a load of 40 on 12 cores took the last command from 0.56 to 2.2 s of wall
        # time but only to 0.71 s of CPU, and the least of five tries. Slow cuts are slow in each:
        # 2.2 s with the 16 KB limit raised past the second command.
        def cpu():
            used = resource.getrusage(resource.RUSAGE_CHILDREN)
            return used.ru_utime + used.ru_stime

        self.fire_env["LC_ALL"] = "C.UTF-8"
        for command in ("echo é >> f; " * 5000 + "x" * 400000, "echo é >> f; " * 5000,
                        "echo é >> f; " * 1200, "é>>" * 5200):
            for _ in range(5):
                start = cpu()
                self.assertIsNone(self.run_bash(command))
                took = cpu() - start
                if took < 1.5:
                    break
            self.assertLess(took, 1.5, len(command))

    def test_review_round_2_cases(self):
        os.makedirs(os.path.join(self.proj, "sub"))
        sub, top = os.path.join(self.proj, "sub", "notes.md"), os.path.join(self.proj, "notes.md")
        self.write(sub, "z")
        # Unpaired bodies (a $(...) inside ${...}): read after their stream, nested ones from
        # their subshell's cwd.
        self.assertIn(sub, self.denied("echo ${x:-$(true)}; (cd sub && x=$(echo y > notes.md))"))
        self.write(top, "z")
        reason = self.denied("(cd sub); echo ${x:-$(echo y > notes.md)}")
        self.assertIn(top + ")", reason)
        os.remove(top)
        # A clustered -o takes the next word.
        for command in ("bash -euo pipefail -c 'echo y > sub/notes.md'",
                        "bash -eo pipefail -c 'echo y > sub/notes.md'"):
            with self.subTest(command=command):
                self.assertIn(sub, self.denied(command))
        # pushd may fail and leave OLDPWD where it was: `cd -` after it goes somewhere unseen.
        self.denied("cd sub && pushd /x && cd - && echo y > notes.md", "bash-unresolved")
        # chdir moves in zsh but not in bash, a dir-stack entry and `cd old new` go somewhere
        # unseen: each makes the cwd unknown.
        for command in ("chdir sub && echo y > notes.md", "bash -c 'chdir sub; echo y > notes.md'",
                        "cd sub && cd -1 && echo y > notes.md", "cd +2 && echo y > notes.md",
                        "cd sub && cd sub other && echo y > notes.md",
                        "bash -c 'cd sub; chdir x; cd -; echo y > notes.md'",
                        "cd sub; popd; cd -; echo y > notes.md"):
            with self.subTest(command=command):
                self.denied(command, "bash-unresolved")
        # A backslash in the command after `>&1` is no fd copy's end.
        self.write(os.path.join(self.proj, "1.log"), "z")
        self.denied("echo x >&1\\.log")

    def test_a_cd_that_may_not_run(self):
        os.makedirs(os.path.join(self.proj, "sub"))
        top = os.path.join(self.proj, "notes.md")
        self.write(top, "z")
        # The write may run in the dir before the cd: judged there too, so the unread top-level
        # notes.md is denied by name.
        for command in ("[ -d nope ] && cd sub; echo y > notes.md",
                        "true || cd sub; echo y > notes.md",
                        "if false; then cd sub; fi; echo y > notes.md",
                        "cd sub | cat; echo y > notes.md", "false || cd sub && echo y > notes.md",
                        # round 7: each branch starts where the compound did
                        "if [ -d sub ]; then cd sub; else echo y > notes.md; fi",
                        "if cd sub; then :; else echo y > notes.md; fi",
                        "case $x in a) cd sub;; *) echo y > notes.md;; esac",
                        # round 8: || after an && cd, groups, else after the condition's cd
                        "[ -d sub ] && cd sub || echo y > notes.md",
                        "{ cd sub; make; } > notes.md 2>&1", "{ cd sub; make; } 2>&1 | tee notes.md",
                        "{ cd sub; make; } & echo y > notes.md",
                        "if [ -d sub ]; then cd sub; else make & echo y > notes.md; fi",
                        "case a in a) cd sub;& *) echo y > notes.md;; esac",
                        # a line break after && keeps the list; a background list is a subshell
                        "[ -d sub ] &&\ncd sub\necho y > notes.md",
                        "false ||\ncd sub\necho y > notes.md",
                        "cd sub && sleep 1 & echo y > notes.md"):
            with self.subTest(command=command):
                self.assertIn(top, self.denied(command))
        # Where it goes can't be told: denied once as unresolved.
        # A relative cd in a loop can stack (sub/sub/...): unknown.
        for command in ("while false; do cd sub; done; echo y > notes.md",
                        "for f in a; do if [ -d sub ]; then cd sub; fi; echo y > notes.md; done",
                        "for i in 1 2; do if true; then cd sub; fi; done; echo y > notes.md",
                        # past the straight part, `cd -` goes where OLDPWD is: unknown
                        "mkdir a; cd a; if false; then cd ../sub; else cd -; fi; echo y > notes.md",
                        "cd sub; cd ..; OLDPWD=.; cd -; echo y > notes.md",
                        "cd sub; cd ..; export OLDPWD=.; cd -; echo y > notes.md"):
            with self.subTest(command=command):
                self.denied(command, "bash-unresolved")
        # round 9: a cd outside a piece's command, a variable set after the switch or after &&,
        # a cd into a missing dir, a relative variable used after a cd.
        self.write(os.path.join(self.proj, "sub", "notes.md"), "z")
        sub = os.path.join(self.proj, "sub", "notes.md")
        for command, rule in (("f() { cd sub; }; f; echo y > notes.md", "bash-unresolved"),
                              ("function f { cd sub; }; f; echo y > notes.md", "bash-unresolved"),
                              ("case a in (a) cd sub;; esac; echo y > notes.md", "bash-unresolved"),
                              ("d=.; if [ -d sub ]; then d=sub; fi; cd $d; echo y > notes.md",
                               "bash-unresolved"),
                              ("d=sub; false && d=.; cd $d; echo y > notes.md", "bash-unresolved")):
            with self.subTest(command=command):
                self.denied(command, rule)
        self.assertIn(top, self.denied("cd nope; echo y > notes.md"))
        self.assertIn(sub, self.denied("f=notes.md; cd sub; echo y > $f"))
        self.assertIn(sub, self.denied("LOG=notes.md; cd sub && make > $LOG"))
        os.remove(sub)
        # round 10: a variable temp on some paths only, a mktemp name set otherwise too, a
        # variable set after && in a list with ||; a dir made by mkdir in the command. Each is
        # set twice: unknown (round 11).
        for command in ('[ -z "$KEEP" ] && OUT=notes.md || OUT=$TMPDIR/r.md; echo x > "$OUT"',
                        'OUT=notes.md; if [ -n "$DRY" ]; then OUT=$TMPDIR/r.md; fi; echo x > "$OUT"',
                        'OUT=notes.md; [ -z "$KEEP" ] && OUT=$(mktemp); echo x > "$OUT"',
                        "X=notes.md; [ -f cfg ] && X=other.md || true; echo x > $X"):
            with self.subTest(command=command):
                self.denied(command, "bash-unresolved")
        self.assertIsNone(self.run_bash("mkdir -p web && cd web && echo '{}' > notes.md"))
        # round 11: an assignment in a then/else/do body, a $TMPDIR value after a pipe, a mkdir
        # that may fail or not run, a for variable assigned again in a body.
        self.denied('OUT=$TMPDIR/s.md; if [ -n "$KEEP" ]; then OUT=notes.md; fi; echo x > "$OUT"',
                    "bash-unresolved")
        self.assertIsNone(self.run_bash('ls | head -3; R=$TMPDIR/r.txt; echo x > "$R"'))
        for command in ("mkdir docs/api; cd docs/api; echo x > notes.md",
                        '[ -n "$X" ] && mkdir web2; cd web2; echo x > notes.md'):
            with self.subTest(command=command):
                self.assertIn(top, self.denied(command))
        self.assertIn(top, self.denied(
            "for f in a.md b.md; do (cat $f | wc -l; f=x); done; echo x > notes.md"))
        # A new file in every dir the shell may be in: nothing to empty.
        for command in ("mkdir -p sub && cd sub; echo y > cmake.log",
                        "if [ -d sub ]; then cd sub; fi; echo y > other.md"):
            with self.subTest(command=command):
                self.assertIsNone(self.run_bash(command))
        # Sure to have run: judged in its dir alone.
        sub = os.path.join(self.proj, "sub", "notes.md")
        self.write(sub, "z")
        os.remove(top)
        for command in ("cd sub && echo y > notes.md", "cd sub || exit 1; echo y > notes.md",
                        "test -d sub && cd sub && echo y > notes.md",
                        "if true; then cd sub; echo y > notes.md; fi",
                        "if cd sub && [ -f Makefile ]; then make; else echo none > notes.md; fi"):
            with self.subTest(command=command):
                self.assertIn(sub, self.denied(command))

    def test_a_variable_set_where_it_may_not_run(self):
        # Round 12: a variable set once after && (or in a subshell, branch or loop) holds its
        # value or the one before; unset, it reads as "" inside a word.
        notes, api = os.path.join(self.proj, "notes.md"), os.path.join(self.proj, "docs", "api.md")
        index = os.path.join(self.proj, "web", "index.html")
        for path in (notes, api, index):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            self.write(path, "z")
        for command, path in (
                ('[ -n "$DOCS" ] && D=docs; cd "$D"; echo x > notes.md', notes),
                ('[ -n "$V" ] && SUB=v2; echo x > "docs/$SUB/api.md"', api),
                ('OUT=notes.md; ( [ -n "$K" ] && OUT=$TMPDIR/o.md; echo x > "$OUT" )', notes),
                ('foo=notes.md; for f in a b; do echo x > "$foo"; done', notes),
                ("cd web; false && mkdir public; cd public; echo x > index.html", index),
                # round 13: through a second variable; a temp dir that isn't there; a body's
                # mkdir that may not run
                ('[ -n "$V" ] && SUB=v2; out="docs/$SUB/api.md"; echo x > "$out"', api),
                ('cd "$TMPDIR/nope"; echo x > notes.md', notes),
                ('[ -n "$X" ] && (mkdir -p build); cd build; echo x > notes.md', notes),
                # round 14: a temp dir through a variable; a cd into a missing dir with ; after it
                ('d="$TMPDIR/nope"; cd "$d"; echo x > notes.md', notes),
                ("git clone u newdir && cd newdir; echo x > notes.md", notes),
                # round 15: `cd ""` succeeds where it is; `!` turns a failed cd into success; an
                # unpaired body (in ${...}) may run before the mkdir
                ('[ -n "$DOCS" ] && D=docs; cd "$D" && echo x > notes.md', notes),
                ("! cd build && echo x > notes.md", notes),
                ('echo "${V:-$(cd build; echo x > notes.md)}"; [ -n "$X" ] && mkdir -p build',
                 notes)):
            with self.subTest(command=command):
                self.assertIn(path, self.denied(command))
        for command in ('[ -n "$KEEP" ] && OUT=$TMPDIR/o.md; echo x > "${OUT:-notes.md}"',
                        'OUT=notes; OUT+=.md; echo x > "$OUT"',
                        'OUT=notes; export OUT+=.md; echo x > "$OUT"'):
            with self.subTest(command=command):
                self.denied(command, "bash-unresolved")
        self.fire_env["HOME"] = self.proj  # an inherited value is the one before, not unset
        self.assertIn(notes, self.denied(
            '[ -n "$CI" ] && HOME=$TMPDIR/h; echo x > "$HOME/notes.md"'))
        for command in ('f=$TMPDIR/a.json; echo 1 > "$f"; f=$TMPDIR/b.json; echo 2 > "$f"',
                        'OUT=$TMPDIR/o; export OUT; echo x > "$OUT"',
                        'for f in a b; do out=$TMPDIR/$f.json; echo x > "$out"; done',
                        '[ -n "$K" ] && OUT=$TMPDIR/o.md; echo x > "$OUT"',
                        "cd web && mkdir -p public && cd public && echo x > index.html",
                        "cd web && mkdir -vp a/b && cd a/b && echo x > index.html",
                        "cd web; mkdir a; mkdir a/b; cd a/b; echo x > index.html",
                        'cd web && mkdir -p p && echo "at $(date)" && cd p && echo x > index.html',
                        'mkdir -p "$TMPDIR/w" && cd "$TMPDIR/w" && echo x > notes.md',
                        'd=$(mktemp -d); cd "$d"; echo x > notes.md',
                        'git worktree add "$TMPDIR/wt" HEAD && cd "$TMPDIR/wt" && echo x > notes.md',
                        "git clone u newdir && cd newdir && echo x > notes.md",
                        "cd web && mkdir -p dist && (cd dist && echo x > index.html)"):
            with self.subTest(command=command):
                self.assertIsNone(self.run_bash(command))

    def test_a_temp_dir_the_hook_cannot_check(self):
        # The hook's own env has no TMPDIR (only the sandboxed shell's has): a cd into $TMPDIR
        # may fail for all it can tell, so a write after `;` is judged where it started too.
        self.write(os.path.join(self.proj, "notes.md"), "z")
        guard = load_guard()
        env = {k: v for k, v in os.environ.items() if k != "TMPDIR"}
        env["OVERWRITE_GUARD_TEMP_ROOTS"] = self.scratch

        def rules(command, env):
            return [rule for _, rule, _ in guard.judge_bash(command, self.proj, env,
                                                            lambda real, paths: False)]
        self.assertEqual(rules('cd "$TMPDIR"; echo x > notes.md', env), ["bash-read-proof"])
        self.assertEqual(rules('cd "$TMPDIR" && echo x > notes.md', env), [])
        self.assertEqual(rules('cd "$TMPDIR"; echo x > notes.md',
                               dict(env, TMPDIR=self.scratch)), [])
        # A failed cd leaves OLDPWD as it was, so `cd -` may go where the session's points.
        self.assertEqual(rules("cd missing; cd -; echo x > notes.md", env), ["bash-unresolved"])

    def test_an_unpaired_body_after_a_hidden_cd(self):
        # Round 16: a cd in a case arm or function makes the cwd unknown for a $(...) hidden in
        # ${...} too (read after its stream), not just for the stream itself.
        os.makedirs(os.path.join(self.proj, "sub"))
        self.write(os.path.join(self.proj, "sub", "notes.md"), "z")
        for command in ('case "$1" in (a) cd sub ;; esac; : ${V:-$(cat > notes.md)}',
                        "f() { cd sub; }; f; : ${V:-$(cat > notes.md)}"):
            with self.subTest(command=command):
                self.denied(command, "bash-unresolved")

    def test_a_path_that_starts_with_two_slashes_is_judged(self):
        # Two unset parts make `//f`: normpath keeps a leading `//`, whose dirname is itself, and
        # the temp-dir walk up from it once never ended (the hook would time out and allow).
        # In a child with a timeout: the old code hangs rather than fails.
        command = 'ls | head; A=$(pwd); n=x; echo x > "$A/$n/notes.md"'
        p = subprocess.run([sys.executable, "-I", "-c", (
            "import importlib.util, sys; spec = importlib.util.spec_from_file_location("
            f"'g', {os.path.join(REPO, 'hooks', 'overwrite_guard.py')!r}); "
            "g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g); "
            "assert not g.temp_path('//', {}); "
            f"g.judge_bash({command!r}, {self.proj!r}, {{}}, lambda r, p: False)")],
            capture_output=True, text=True, timeout=10)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_a_glob_check_stops_at_its_budget(self):
        # A target of unknown parts globs a tree (`/$(a)/$(b)/$(c)/f` globs from /, seconds):
        # past GLOB_MAX entries scanned it is unresolved (deny once), not a hook timeout (allow).
        for i in range(30):
            os.makedirs(os.path.join(self.proj, "tree", f"d{i}", "e"))
        guard = load_guard()
        command = "echo x > tree/$(a)/$(b)/out.txt"

        def rules():
            return [rule for _, rule, _ in guard.judge_bash(command, self.proj, self.fire_env,
                                                            lambda real, paths: False)]
        self.assertEqual(rules(), [])  # no out.txt anywhere: nothing to empty
        guard.GLOB_MAX = 20
        self.assertEqual(rules(), ["bash-unresolved"])
        # Round 18: a link loop beside the match skips that entry alone, as glob does.
        guard.GLOB_MAX = 20000
        loops = os.path.join(self.proj, "loops")
        os.makedirs(loops)
        for i in range(50):  # before d: a dir listed in creation order shows a loop first
            os.symlink(f"l{i}", os.path.join(loops, f"l{i}"))
        os.makedirs(os.path.join(loops, "d"))
        self.write(os.path.join(loops, "d", "out.txt"), "z")
        command = "echo x > loops/$(a)/out.txt"
        self.assertEqual(rules(), ["bash-unresolved"])

        class Raises:
            def is_dir(self):
                raise OSError(40, "Too many levels of symbolic links")
        self.assertFalse(guard.is_dir(Raises()))

    def test_a_long_script_word_is_judged_fast(self):
        # A 50 KB `python3 -c` script as a command's last word once went to realpath() as a
        # path, component by component, when `$_` was resolved: minutes per call.
        script = "x = 1  # a/b/c/d\n" * 3000
        guard = load_guard()
        start = time.monotonic()
        guard.judge_bash(f"python3 -c '{script}' && cd $_ && echo x > out.md", self.proj,
                         {}, lambda real, paths: True)
        self.assertLess(time.monotonic() - start, 2)

    def test_a_subshell_runs_in_the_cwd_where_it_sits(self):
        self.denied("cd memory && (echo x > karaoke-personal-product.md)")
        self.denied("cd memory && x=$(echo y > karaoke-personal-product.md)")
        self.assertIsNone(self.run_bash(f"cd {self.scratch} && (time make > {os.path.basename(self.file)})"))
        self.assertIsNone(self.run_bash(f"(echo x > new.md); cd memory && echo y >> karaoke-personal-product.md"))

    def test_the_default_temp_roots(self):
        guard = load_guard()
        for path in ("/tmp/claude-1000/s/123/scratchpad/x", "/tmp/claude/x", "/private/tmp/claude/x"):
            self.assertTrue(guard.temp_path(path, None), path)
        for path in ("/tmp/x", "/tmp/claudette/x", "/home/u/tmp/claude-1/x"):
            self.assertFalse(guard.temp_path(path, None), path)

    def test_a_heredoc_body_is_not_a_command(self):
        command = f"cat > new.md <<'EOF'\necho x > {self.NAME}\nEOF"
        self.assertIsNone(self.run_bash(command))

    def test_an_unresolved_target_denies_once_per_command(self):
        for command in ('echo x > "$out"', "echo x > $(pick)", "echo x > memory/*.md",
                        "echo x > memory/karaoke-$x.md", 'echo x > "$1"',
                        'cd "$d" && echo x > notes.md', 'pushd memory && echo x > notes.md'):
            with self.subTest(command=command):
                reason = self.denied(command, "bash-unresolved")
                self.entries(self.resent(command, reason))
                self.assertIsNone(self.run_bash(command))
                self.entries([])

    def test_an_unreadable_command_denies_once_if_it_may_write(self):
        command = f"echo 'x > {self.NAME}"   # an unclosed quote
        reason = self.denied(command, "bash-unparsed")
        self.entries(self.resent(command, reason))
        self.assertIsNone(self.run_bash(command))
        # Arithmetic is read past; an unreadable command with no file write passes.
        self.assertIsNone(self.run_bash("echo $((1 + 2)) 2>&1"))
        self.denied(f"echo $((1 + 2)) > {self.NAME}")
        self.assertIsNone(self.run_bash("echo 'unclosed 2>&1"))

    def test_no_transcript_passes_and_logs(self):
        os.remove(self.transcript)
        self.assertIsNone(self.run_bash(f"echo x > {self.NAME}"))
        self.assertIn("no-transcript", self.log())

    def test_a_subagent_is_judged_by_its_own_transcript(self):
        agent_transcript = os.path.join(self.proj, SID, "subagents", "agent-a1b2c3.jsonl")
        self.entries([use("toolu_1", "Read", file_path=self.file), result("toolu_1")])
        self.entries([], path=agent_transcript)
        self.denied(f"echo x > {self.NAME}", agent_id="a1b2c3")

    def hooks_copy(self, module=None, lexer=None, bash="bash"):
        """A copy of the shim with its module (or the real one) and, optionally, a lexer module."""
        hooks = os.path.join(self.tmp, "hooks")
        os.makedirs(hooks, exist_ok=True)
        shutil.copy(os.path.join(REPO, "hooks", "overwrite-guard.sh"), hooks)
        if module is None:
            shutil.copy(os.path.join(REPO, "hooks", "overwrite_guard.py"), hooks)
        else:
            self.write(os.path.join(hooks, "overwrite_guard.py"), module)
        if lexer is not None:
            self.write(os.path.join(hooks, "excluded_guard.py"), lexer)
        env = dict(os.environ, XDG_STATE_HOME=self.state)

        def run(command):
            event = {"session_id": SID, "transcript_path": self.transcript, "cwd": self.proj,
                     "tool_name": "Bash", "tool_input": {"command": command}}
            return subprocess.run([bash, os.path.join(hooks, "overwrite-guard.sh")],
                                  input=json.dumps(event), capture_output=True, text=True,
                                  env=env, timeout=10).stdout
        return run

    def test_the_shim_skips_python_without_a_write(self):
        ran = os.path.join(self.tmp, "ran")
        run = self.hooks_copy(module=f"open({ran!r}, 'a').write('x')\n")
        for command in ("ls -l | wc -l", "make 2>&1 | head", "make >/dev/null 2>&1",
                        "make 2> /dev/null", "echo x >> notes.md", "echo x >&2", "exec 3>&-"):
            run(command)
            self.assertFalse(os.path.exists(ran), command)
        for command in (f"echo x > {self.NAME}", "echo x | tee notes.md"):
            run(command)
            self.assertTrue(os.path.exists(ran), command)
            os.remove(ran)

    # `>>` and `>&2` only: every cut matches, and nothing is left for python. DENSER is an fd
    # copy in every 4 characters, the most matches a command can pack in.
    DENSE, DENSER = "x >>y >&2 ; ", ">&2 "

    def test_the_shim_cuts_up_to_16_kb_on_bash_5(self):
        bash = _host.host_bash()
        if not bash:
            self.skipTest("no bash 5 or newer on PATH")
        ran = os.path.join(self.tmp, "ran")
        run = self.hooks_copy(module=f"open({ran!r}, 'a').write('x')\n", bash=bash)
        for unit in (self.DENSE, self.DENSER):
            for size in (1500, 3000, 15000):
                start = time.monotonic()
                run(unit * (size // len(unit)))
                # 0.015 s measured for DENSE at 16 KB on bash 5.2 (2026-12-06).
                self.assertLess(time.monotonic() - start, 2, (unit, size))
                self.assertFalse(os.path.exists(ran), (unit, size))
        run(self.DENSE * 1500)   # past 16 KB, python judges it
        self.assertTrue(os.path.exists(ran))

    def test_the_shim_cuts_only_up_to_2_kb_on_old_bash(self):
        # bash 3.2 on a Mac: the same 16 KB dense event took the cuts 36 s (2026-12-06), so past
        # 2 KB the shim hands the event to python instead.
        bash = old_bash()
        if not bash:
            self.skipTest("no bash older than 5 here")
        ran = os.path.join(self.tmp, "ran")
        run = self.hooks_copy(module=f"open({ran!r}, 'a').write('x')\n", bash=bash)
        for unit in (self.DENSE, self.DENSER):
            start = time.monotonic()
            run(unit * (1500 // len(unit)))
            self.assertLess(time.monotonic() - start, 2, unit)
            self.assertFalse(os.path.exists(ran), unit)
        for size in (3000, 15000):
            start = time.monotonic()
            run(self.DENSE * (size // len(self.DENSE)))
            self.assertLess(time.monotonic() - start, 2, size)
            self.assertTrue(os.path.exists(ran), size)
            os.remove(ran)

    def test_python_skips_the_lexer_without_a_write(self):
        # The lexer module is broken: a command left with no > once the harmless forms are cut
        # never loads it; one with > does, is denied (fail closed) and logs the error.
        run = self.hooks_copy(lexer="raise RuntimeError('broken')\n")
        self.assertEqual(run("wc -l <> notes.md"), "")   # the shim lets <> by; python cuts it
        self.assertEqual(self.log(), "")
        self.assertIn("could not judge", run(f"echo x > {self.NAME}"))
        self.assertIn("error", self.log())

def load_guard():
    import importlib.util
    path = os.path.join(REPO, "hooks", "overwrite_guard.py")
    spec = importlib.util.spec_from_file_location("overwrite_guard", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


if __name__ == "__main__":
    unittest.main()
