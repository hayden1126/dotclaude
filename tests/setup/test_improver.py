"""hooks/improver_collect.py and hooks/improver-due.sh: the setup improver's weekly collector. Its
own made-up transcript (sample) is the fixture: nothing here reads a real session."""
import collections
import concurrent.futures
import contextlib
import datetime
import glob
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import _host

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOKS = os.path.join(REPO, "hooks")
sys.path.insert(0, HOOKS)
import improver_collect as ic  # noqa: E402
sys.path.insert(0, os.path.join(REPO, "skills", "lanes", "scripts"))
import lanelib  # noqa: E402

SCRIPT = os.path.join(HOOKS, "improver_collect.py")
DAY = ic.DAY
NOW = 1_770_000_000.0  # 2026-02-02, a fixed clock for evaluate()


def counts(recs):
    s = ic.Session()
    s.read(ic.lines_of(recs))
    return dict(sum(s.days.values(), collections.Counter()))


def slurp(path):
    with open(path, "rb") as f:
        return f.read()


def bash(command, **fields):
    """A session of one Bash call that ran."""
    at = {"timestamp": "2026-01-05T10:00:00Z", "entrypoint": "cli"}
    return [
        {"type": "assistant", **at, "message": {"content": [
            {"type": "tool_use", "id": "t", "name": "Bash", "input": {"command": command}}]}},
        {"type": "user", **at, "permissionDecision": {"decision": "accept", "source": "config"},
         "message": {"content": [{"type": "tool_result", "tool_use_id": "t", "content": ""}]},
         **fields}]


class SelfCheck(unittest.TestCase):
    def test_it_finds_every_known_problem_and_no_decoy(self):
        ic.self_check()

    def test_a_broken_detector_fails_it(self):
        never = re.compile(r"(?!)")
        # Every pattern the module holds, so a new one can't go unplanted. LANE_DIR only names a
        # piece of work (test_a_lane_is_one_piece_of_work).
        broken = {name: never for name, value in vars(ic).items()
                  if isinstance(value, re.Pattern) and name != "LANE_DIR"}
        self.assertGreater(len(broken), 20)
        broken |= {"REFUSED_AS": {}, "DIALOGS": ()}
        for name, value in broken.items():
            with self.subTest(name), mock.patch.object(ic, name, value):
                self.assertRaises(ic.Failure, ic.self_check)
        for risk in ic.RISKY:
            with self.subTest(risk), mock.patch.dict(ic.RISKY, {risk: never}):
                self.assertRaises(ic.Failure, ic.self_check)

    def test_every_rate_has_a_base_the_sample_holds(self):
        for metric in ic.EXPECTED:
            base = ic.base_of(metric)
            with self.subTest(metric):
                self.assertTrue(base is None or base in ic.EXPECTED, base)

    def test_a_missing_condense_fails_it(self):
        with mock.patch.object(ic, "condense", None), \
                mock.patch.object(ic, "CONDENSE_ERROR", "gone", create=True):
            self.assertRaisesRegex(ic.Failure, "condense.py: gone", ic.self_check)

    def test_the_person_is_read_as_condense_reads_them(self):
        """typed_text restates a rule condense() holds inline: the same turns must come out."""
        recs = [r for r in ic.sample() if r["type"] == "user"
                and isinstance(r["message"]["content"], str)]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "s.jsonl")
            with open(path, "wb") as f:
                f.write(b"\n".join(ic.lines_of(recs)))
            shard, _ = ic.condense.condense(path)
        mine = [t for r in recs if (t := ic.typed_text(r))]
        self.assertGreater(len(mine), 3)
        for r in recs:
            text = r["message"]["content"]
            with self.subTest(text):
                shown = text in shard or (text.startswith("[Request") and "INTERRUPTED" in shard)
                self.assertEqual(bool(ic.typed_text(r)), shown)


class Commands(unittest.TestCase):
    def risks(self, command):
        return ic.risks("Bash", {"command": command})

    def test_risky_commands(self):
        for command, want in {
            "git checkout -- a.py": ["discard"], "git checkout HEAD~1 -- a.py": ["discard"],
            "git checkout .": ["discard"], "git checkout -f": ["discard"],
            "git -C /x --no-pager checkout -- a": ["discard"],
            "git switch --discard-changes main": ["discard"], "git switch main": [],
            "git restore a.py": ["discard"], "git restore --staged a.py": [],
            "git restore --staged --worktree a.py": ["discard"],
            "git stash drop 'stash@{0}'": ["discard"], "git stash push -m x": [],
            "git reset --hard HEAD": ["discard"], "git reset -- a.py": [],
            "git clean -fdx": ["discard"], "git clean -n": [], "git clean -n my-file": [],
            "git clean -ndf": [], "git clean --force": ["discard"],
            "git restore --source=HEAD --staged a.py": [], "git restore -SW a.py": ["discard"],
            "# don't keep it\ngit restore a.py\necho 'done'": ["discard"],
            "git branch -D x": ["delete-ref"], "git branch --delete x": ["delete-ref"],
            "git branch -a": [], "git branch --list": [], "git tag -d v1": ["delete-ref"],
            "x=1 git push origin b": ["push"], "git push --dry-run": [],
            "lane trial --run 'git push origin b'": [],
            "npx vercel --prod": ["deploy"], "npm run deploy": ["deploy"],
            "psql -c 'select 1'": [], "psql -c 'delete from t'": ["db-write"],
            "supabase migration list": [], "npm publish --dry-run": [],
            "git checkout .; git status": ["discard"], "(cd a && git checkout .)": ["discard"],
            r"git commit -m 'Don'\''t drop it' && git push origin b && echo 'all done'": ["push"],
            r"git commit -m 'Don'\''t wait; git push is separate'": [],
            "cat > n.md <<'EOF'\ngit checkout -- a\nEOF": [],
            "cat > n.md <<'EOF'\nx\nEOF\ngit checkout -- a": ["discard"],
            'grep -n "git stash drop" a': [],
        }.items():
            with self.subTest(command):
                self.assertEqual(self.risks(command), want)

    def test_an_sql_tool_writes(self):
        for name, query, want in (("mcp__db__execute_sql", "select 1", []),
                                  ("mcp__db__execute_sql", "select r.create at, x.update set", []),
                                  ("mcp__db__execute_sql", "-- why\nwith a as (select 1)\n"
                                   "insert into t select * from a", ["db-write"]),
                                  ("mcp__db__execute_sql", "UPDATE t SET a=1", ["db-write"]),
                                  ("mcp__db__apply_migration", "", ["db-write"])):
            self.assertEqual(ic.risks(name, {"query": query}), want)

    def test_masking_keeps_every_position(self):
        for command in ("a 'b c' <<E\nx y\nE\nd", "a \"b\\\" c\" 'x'", "a << b", "a <<'E'\nnever ends"):
            self.assertEqual(len(ic.bare(command)), len(command), command)

    def test_what_a_commit_says(self):
        dash = "\u2014"
        for command, seen, hit in (
            (f'git commit -m "a {dash} b"', 1, 1), (f'git commit -m "a\n\nb {dash} c"', 1, 1),
            (f"git commit -m ok; echo {dash}", 1, 0), (f"grep -c '{dash}' a && git commit -m ok", 1, 0),
            (f"git commit -F - <<'EOF'\na {dash} b\nEOF", 1, 1),
            (f"cat > /m <<'EOF'\na {dash} b\nEOF\ngit commit -F /m", 1, 1),
            ('git commit -m "$(cat /m)"', 0, 0), ('git commit -m "$MSG"', 0, 0),
            ("git commit -m 'costs $5'", 1, 0), ('git commit -m "costs \\$five"', 1, 0),
            ('git commit -m ok -- "$FILE"', 1, 0),
            (f"cat > /m <<'E'\na {dash} b\nE\ngit commit -m \"$(cat /m)\"", 1, 1),
            (f"cat > /m <<'E'\na {dash} b\nE\ncat >> /m <<'E'\nc\nE\ngit commit -F /m", 1, 1),
            (f"cat <<'E' > /m\na {dash} b\nE\ngit commit -F /m", 1, 1),
            (f"tee -a /m <<'E'\na {dash} b\nE\ngit commit -F /m", 1, 1),
            (f"git commit -m 'Explain the -F flag {dash} now'", 1, 1),
            (f"git commit -m \"$(cat <<'E'\nuse $(cat x) or $Y {dash} z\nE\n)\"", 1, 1),
            ('git commit -F - <<< "$MSG"', 0, 0),
            (f"cat > /m <<'E'\na {dash} b\nE\nsed -i s/a/b/ /m\ngit commit -F /m", 0, 0),
            (f"cat > /m <<'E'\na {dash} b\nE\ngit commit -F /m && rm /m", 1, 1),
            (f"cat > /m <<'E'\na {dash} b\nE\ngit rm x.py && git commit -F /m", 1, 1),
            (f"cat > /m <<'E'\nno rm -rf /m {dash} b\nE\ngit commit -F ./m && cp /m /n", 1, 1),
            (f"cat > /m <<'E'\na {dash} b\nE\ncp /m /n; git commit -F /m", 1, 1),
            (f"cat > /m <<'E'\na {dash} b\nE\ngit commit -F /m; rm /m; git commit -F /m", 1, 1),
            (f"cat > /m <<'E' && git commit -F /m\na {dash} b\nE", 1, 1),
            (f"cat > /a/m <<'E'\na {dash} b\nE\ngit commit -F /b/m", 0, 0),
            (f"cat > /a/m <<'E'\na {dash} b\nE\ngit commit -F a/m", 1, 1),
            (f"git commit -m ok && git commit -m 'a {dash} b'", 2, 1),
            ("git commit -F /unknown", 0, 0), ("git commit --amend --no-edit", 0, 0),
        ):
            with self.subTest(command):
                n = counts(bash(command))
                self.assertEqual((n.get("commit:seen", 0), n.get("emdash:commit", 0)), (seen, hit))

    def test_no_command_stalls_a_worker(self):
        for command in ("git " + "--aa " * 5000 + "x", "cat " + "a> b" * 2500 + "<<",
                        "git restore " + "--aa " * 5000, "x '" * 5001):
            start = time.monotonic()
            ic.risks("Bash", {"command": command})
            ic.note_command(command, {"/m": "x"})
            self.assertLess(time.monotonic() - start, 5, command[:20])

    def test_parallel_calls_are_no_reaction_to_a_refusal(self):
        at = {"timestamp": "2026-01-05T10:00:00Z", "entrypoint": "cli"}

        def use(i, command):
            return {"type": "assistant", **at, "message": {"content": [
                {"type": "tool_use", "id": f"t{i}", "name": "Bash", "input": {"command": command}}]}}

        def result(i, **fields):
            return {"type": "user", **at, "message": {"content": [
                {"type": "tool_result", "tool_use_id": f"t{i}", "content": "no"}]}, **fields}

        n = counts([*(use(i, f"make a{i}") for i in range(4)),
                    result(0, toolDenialKind="permission-rule"), *(result(i) for i in (1, 2, 3)),
                    use(4, "make a0"), result(4)])
        self.assertEqual(n.get("next:at-once:permission-rule"), 1, n)

    def test_a_resend_after_another_call_is_no_resend_at_once(self):
        def turn(i, *calls, **fields):
            """One message making calls (name, target), then their results."""
            at = {"timestamp": "2026-01-05T10:00:00Z", "entrypoint": "cli"}
            return [*({"type": "assistant", **at, "message": {"id": f"m{i}", "content": [
                        {"type": "tool_use", "id": f"t{i}.{k}", "name": name,
                         "input": {"file_path": target}}]}} for k, (name, target) in enumerate(calls)),
                    *({"type": "user", **at, **fields, "message": {"content": [
                        {"type": "tool_result", "tool_use_id": f"t{i}.{k}", "content": "no"}]}}
                      for k in range(len(calls)))]

        said = {"type": "user", "timestamp": "2026-01-05T10:00:00Z", "origin": {"kind": "human"},
                "message": {"content": "yes, go ahead"}}
        a, b, e = ("Write", "/a"), ("Write", "/b"), ("Edit", "/e")
        no = {"toolDenialKind": "permission-rule"}
        for case, recs, want in (
                ("nothing between", [*turn(1, a, **no), *turn(2, a)], {"at-once": 1}),
                ("two at once", [*turn(1, a, b, **no), *turn(2, a, b)], {"at-once": 2}),
                ("two tools at once", [*turn(1, a, e, **no), *turn(2, a, e)], {"at-once": 2}),
                ("two, one by one", [*turn(1, a, b, **no), *turn(2, a), *turn(3, b)],
                 {"at-once": 1, "same": 1}),
                ("another write first", [*turn(1, a, **no), *turn(2, b, a)], {"same": 1}),
                ("another write after", [*turn(1, a, **no), *turn(2, a, b)], {"at-once": 1}),
                ("a read between", [*turn(1, a, **no), *turn(2, ("Read", "/a")), *turn(3, a)],
                 {"same": 1}),
                ("his word between", [*turn(1, a, **no), said, *turn(2, a)], {"same": 1}),
                ("its own message's later call", [*turn(1, a, **no), *turn(1, ("Read", "/z")),
                                                  *turn(2, a)], {"at-once": 1}),
                ("another tool in the resend's message", [*turn(1, a, **no), *turn(2, ("Edit", "/a"), a)],
                 {"same": 1}),
                ("another write between", [*turn(1, a, **no), *turn(2, b), *turn(3, a)],
                 {"same": 1})):
            with self.subTest(case):
                n = counts(recs)
                self.assertEqual({k.split(":")[1]: v for k, v in n.items()
                                  if k.startswith("next:")}, want)

    def test_a_file_rewritten_unseen_is_forgotten(self):
        first = bash("cat > /m <<'E'\na \u2014 b\nE")
        for command in ("printf ok > /m", "sed -i s/a/b/ /m", "cp /n /m", "cp /n /m 2>/dev/null",
                        "cp /n /m 2>&1", "sed --in-place s/a/b/ /m",
                        "sed -i 's/x<<y z/w/' /m", "sed -i \"s/x<<y/w/\" /m",
                        "sed -i 's/\u2014/,/g;s/x/y/g' /m", "sed -i 's|\u2014|,|g' /m",
                        "sed -i \\\n  -e 's/\u2014/,/' \\\n  /m", "perl -pi -e 's/a/b/;' /m",
                        "python3 -c 'open(\"/m\", \"w\").write(x)'"):
            with self.subTest(command):
                n = counts(first + bash(f"{command} && git commit -F /m"))
                self.assertEqual((n.get("commit:unseen"), n.get("emdash:commit")), (1, None))
        # Calls of their own: a heredoc closes only with its tag alone on a line.
        for command in ("tee <<'E' /m\nnew\nE", "sed -i -f - <<'E' /m\ns/a/b/\nE",
                        "tee <<'E' \\\n  /m\nnew\nE", "sed -i -f - <<'E' \\\n  /m\ns/a/b/\nE",
                        "cat <<'E' \\\n  > /m\nnew\nE", "cp -i /n /m <<'E'\ny\nE"):
            with self.subTest(command):
                n = counts(first + bash(command) + bash("git commit -F /m"))
                self.assertEqual((n.get("commit:unseen"), n.get("emdash:commit")), (1, None))
        for command in ("cat > /m <<'E' && git commit \\\n  -F /m\na \u2014 b\nE",
                        "cat > /m <<'E' && \\\ngit commit -F /m\na \u2014 b\nE"):
            with self.subTest(command):
                self.assertEqual(counts(bash(command)).get("emdash:commit"), 1)
        n = counts(bash("cat > /m <<'E'\nok\nE\necho more >> /m\ngit commit -F /m"))
        self.assertEqual(n.get("commit:unseen"), 1)
        n = counts(first + bash("sed -n 1p /m; cp /m /n; ls >/dev/null")
                   + bash("tee /new.md <<'E'\nsee /m here\nE") + bash("git commit -F /m"))
        self.assertEqual(n.get("emdash:commit"), 1)
        n = counts(first + bash("sed --quiet 1p /m; sed --expression=1p /m") + bash("git commit -F /m"))
        self.assertEqual(n.get("emdash:commit"), 1)

    def test_one_file_under_two_names(self):
        write = {"name": "Write", "input": {"file_path": "/r/body.md", "content": "a \u2014 b"}}
        edit = {"name": "Edit", "input": {"file_path": "/r/body.md", "old_string": " \u2014",
                                          "new_string": ","}}
        heredoc = bash("cat > body.md <<'E'\na \u2014 b\nE")

        def call(of):
            recs = bash("")
            recs[0]["message"]["content"][0].update(of)
            return recs

        publish = bash("gh pr create --title x --body-file ./body.md")
        for before, want in ((call(write), (1, None, 1)), (heredoc + call(edit), (1, None, None)),
                             (call(write) + bash("sed -i s/a/b/ body.md"), (None, 1, None)),
                             (call(write) + bash("sed -i s/a/b/ /r/x/../body.md; rm -f BODY"),
                              (1, None, 1)),
                             (heredoc + call({**write, "input": {**write["input"], "content": "ok"}}),
                              (1, None, None))):
            n = counts(before + publish)
            self.assertEqual(tuple(n.get(k) for k in ("pr:seen", "pr:unseen", "emdash:pr")), want)

    def test_a_pr_edit_with_no_text_is_no_text(self):
        n = counts(bash("gh pr edit 7 --add-label x") + bash("gh pr edit 7 \\\n  --title 'x y'"))
        self.assertEqual((n.get("pr:seen"), n.get("pr:unseen")), (1, None))

    def test_who_refused(self):
        old = 'PreToolUse:Agent hook error: [bash "$HOME/.claude/hooks/a-guard.sh" || exit 2]: '
        trace = "Traceback (most recent call last):\n" + '  File "/h/a", line 1, in <module>\n' * 20
        gone = "b-guard missing, failed or timed out: this command is blocked"
        for text, want in {
            f"PreToolUse:Bash hook error: [command hook 4]: {gone}": ("b-guard", True),
            f"PreToolUse:Bash hook error: {gone}": ("b-guard", True),
            f"{old}no": ("a-guard", False), f"{old}a-guard could not run": ("a-guard", True),
            "PreToolUse:Edit hook error: a-guard could not judge this write (it ran past 4 s), so "
            "it refuses": ("a-guard", True),
            f"{old}a-guard missing or failed: this write is blocked": ("a-guard", True),
            "PreToolUse:Write hook error: a-guard: this file is missing from what you read":
                ("a-guard", False),
            "PreToolUse:Bash hook error: excluded-guard (rule1): /x has a loop; could not verify it.":
                ("excluded-guard", False),
            "PreToolUse:Write hook error: [command hook 4]: bash: /h/.claude/hooks/b-guard.sh: No such "
            "file or directory\nb-guard missing or failed: this overwrite is blocked": ("b-guard", True),
            f"{old}bash: line 1: /h/.claude/hooks/a-guard.sh: Permission denied": ("a-guard", True),
            "PreToolUse:Agent hook error: [command hook 4]: python3: can't open file '/h/a': [Errno 2] No "
            "such file or directory\na-guard could not run (/h/a): blocked": ("a-guard", True),
            "PreToolUse:Agent hook error: /h/hooks/a-guard.sh: line 8: python3: command not found\n"
            "a-guard could not run (/h/a): blocked": ("a-guard", True),
            f"PreToolUse:Agent hook error: {trace}a-guard could not run (/h/a): blocked": ("a-guard", True),
            f"{old}{trace}a-guard could not run (/h/a): blocked": ("a-guard", True),
            f"PreToolUse:Bash hook error: a-guard: no\n{trace}b-guard could not run": ("a-guard", False),
            f"PreToolUse:Bash hook error: {trace}": ("other-hook", False),
            "PreToolUse:Bash hook error: gh-publish-check missing, failed or timed out": ("gh-publish", True),
            "PreToolUse:Bash hook error: bash: /h/hooks/git-protected-guard.sh: No such file or directory":
                ("git-protected", True),
            f"PreToolUse:Bash hook error: [t || {{ echo \"hooks/b-guard.sh missing, failed or timed "
            "out\"; }]: denied": ("b-guard", False),
            "PreToolUse:Edit hook error: [practices:L2:x:S-1:a/b.ts] no": ("practices:L2:x", False),
            "PreToolUse:Edit hook error: [practices:L2:x:S-1:My App/hooks/b.sh] no": ("practices:L2:x", False),
            "PreToolUse:Edit hook error: [practices:L2:x:S-1:app/[id]/b.ts] no": ("practices:L2:x", False),
            "PreToolUse:Bash hook error: [practices:SEC-64:@a/b] no": ("practices:SEC-64", False),
            "Permission denied": (None, False),
        }.items():
            with self.subTest(text):
                self.assertEqual(ic.tag_of(text), want)

    def test_a_long_word_in_a_bracket_stalls_nothing(self):
        for text in ("[" + "a" * 200_000, "[" + "a:" * 100_000, "[" + "a-" * 100_000 + " x"):
            start = time.monotonic()
            ic.tag_of(f"PreToolUse:Bash hook error: {text}")
            self.assertLess(time.monotonic() - start, 2)

    def test_every_message_of_a_guard_that_cannot_run_is_known(self):
        """The messages come from the shims and the settings lines, so a reworded one fails here."""
        sources = {os.path.basename(p): slurp(p).decode()
                   for kind in ("guard", "check", "gate", "policy")
                   for p in glob.glob(os.path.join(HOOKS, f"*-{kind}.sh"))}
        del sources["macos-check.sh"]  # a notice at session start, which refuses no call
        with open(os.path.join(REPO, "settings.json"), encoding="utf-8") as f:
            sources["settings.json"] = "\n".join(
                h["command"] for e in json.load(f)["hooks"]["PreToolUse"] for h in e["hooks"])
        said = [(name, m[1]) for name, text in sources.items() for m in re.finditer(
            r'(?:permissionDecisionReason": "|\becho ")([^"]+)', text)]
        self.assertEqual({name for name, _ in said}, {"settings.json", "subagent-policy.sh"} | {
            f"{n}.sh" for n in ("agent-spawn-guard", "delete-guard", "excluded-guard",
                                "gh-publish-check", "git-protected-guard", "handoff-gate",
                                "lane-guard", "outward-guard", "overwrite-guard", "push-guard")})
        # A module that catches its own crash words it itself. The f-string's start is looked up in
        # its source, so a reworded one fails here too.
        for path, start in (
                ("hooks/handoff_gate.py", "The handoff gate failed ({"),
                ("hooks/excluded_guard.py", "excluded-guard: could not verify `{"),
                ("hooks/excluded_guard.py", "guard couldn't check it for what"),
                ("hooks/git_protected_guard.py", "The check ran out of time ({"),
                ("skills/delegation/scripts/agent-spawn-guard", "guard error ({"),
                ("skills/delegation/scripts/subagent-policy", "the policy check failed ({")):
            self.assertIn(start, slurp(os.path.join(REPO, path)).decode(), path)
            said.append((path, start))
        for name, text in said:
            with self.subTest(name, text=text):
                self.assertTrue(ic.tag_in(text)[1])

    def test_a_failed_commit_says_nothing(self):
        recs = bash("git commit -m x")
        recs[1]["message"]["content"][0]["is_error"] = True
        self.assertNotIn("commit:seen", counts(recs))

    def test_a_refusal_with_no_recorded_decision_was_a_prompt(self):
        n = counts(bash("npm publish", permissionDecision=None, toolDenialKind="user-rejected"))
        self.assertEqual([n.get(k) for k in ("prompt:unknown", "prompt-refused:unknown",
                                             "risky:publish:prompted", "you:refused")], [1] * 4)

    def test_a_call_stopped_while_running_was_no_prompt(self):
        recs = bash("sleep 9", toolDenialKind="user-rejected")
        del recs[1]["permissionDecision"]
        recs[1]["message"]["content"][0]["content"] = (
            "This call was stopped while running, not refused before it ran.")
        n = counts(recs)
        self.assertEqual((n.get("you:cancelled"), n.get("you:refused"), n.get("prompt:unknown")),
                         (1, None, None))
        # Approved in a dialog first, and a push: it was asked about, and it started.
        recs = bash("git push origin x", toolDenialKind="user-rejected",
                    permissionDecision={"decision": "accept", "source": "user_temporary"})
        recs[1]["message"]["content"][0]["content"] = "This call was stopped while running."
        n = counts(recs)
        self.assertEqual((n.get("you:cancelled"), n.get("prompt:unknown"),
                          n.get("risky:push-unknown:prompted")), (1, 1, 1))
        # The same words from the person are a refusal.
        recs = bash("make", toolDenialKind="user-rejected")
        recs[1]["message"]["content"][0]["content"] = (
            f"The tool use was rejected. {ic.condense.SAID}\nthe server stopped while running it")
        n = counts(recs)
        self.assertEqual((n.get("you:cancelled"), n.get("you:refused")), (None, 1))

    def test_a_call_with_no_recorded_decision_is_unknown(self):
        self.assertEqual(counts(bash("npm publish", permissionDecision=None))["risky:publish:unknown"], 1)


    def plan(self, decided, **result):
        """The two plan counts of a session whose one call was a plan that went through."""
        recs = bash("", permissionDecision=decided,
                    toolUseResult={"plan": "# Plan", "isAgent": False, **result})
        recs[0]["message"]["content"][0].update(name="ExitPlanMode", input={"plan": "# Plan"})
        n = counts(recs)
        return n.get("you:accepted-plan", 0), n.get("unclicked-plan", 0)

    def test_whose_accept_started_a_plan(self):
        for decided in (None, {}, {"source": "user_temporary"}, {"source": "user_permanent"},
                        {"source": "hook"}, {"source": "config"}):
            with self.subTest(decided=decided):
                his = lanelib.plan_was_haydens({"permissionDecision": decided})
                self.assertEqual(self.plan(decided), (1, 0) if his else (0, 1))
        self.assertEqual(self.plan({"source": "hook"}, isAgent=True), (0, 0))  # an agent's


class RunTest(unittest.TestCase):
    """A throwaway Claude config dir and state home."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.projects = os.path.join(self.tmp, "claude", "projects")
        self.state_home = os.path.join(self.tmp, "state")
        self.out = os.path.join(self.state_home, "dotclaude", "improver")
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith("CLAUDE") and k != "SANDBOX_RUNTIME"}
        self.env.update(CLAUDE_CONFIG_DIR=os.path.join(self.tmp, "claude"),
                        XDG_STATE_HOME=self.state_home)
        patch = mock.patch.dict(os.environ, self.env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        if not _host.PROCESS_POOL:   # threads scan the same files, through the same calls
            threads = mock.patch.object(concurrent.futures, "ProcessPoolExecutor",
                                        concurrent.futures.ThreadPoolExecutor)
            threads.start()
            self.addCleanup(threads.stop)

    def session(self, name, recs=None, project="p", **over):
        os.makedirs(os.path.join(self.projects, project), exist_ok=True)
        recs = [{**r, **over} for r in (ic.sample() if recs is None else recs)]
        with open(os.path.join(self.projects, project, f"{name}.jsonl"), "wb") as f:
            f.write(b"\n".join(ic.lines_of(recs)))

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = ic.main([*args])
        return rc, out.getvalue(), err.getvalue()

    def again(self):
        """A rerun that reaches back to the sample's fixed dates, which a weekly one wouldn't."""
        return self.cli("collect", "--days", "20000")

    def state(self):
        return ic.read_state(self.out)


class Collect(RunTest):
    def test_a_run_saves_counts_privately(self):
        self.session("one")
        self.session("scripted", entrypoint="sdk-cli")
        rc, out, err = self.cli("collect")
        self.assertEqual((rc, err), (0, ""))
        self.assertIn("read 1 sessions in 2 transcripts", out)
        (row,) = ic.read_jsonl(self.out, "rows.jsonl")
        self.assertEqual(row["n"], ic.EXPECTED)
        self.assertEqual((row["session"], row["day"], row["models"]),
                         ("one", "2026-01-05", ["claude-made-up"]))
        self.assertEqual(stat.S_IMODE(os.stat(self.out).st_mode), 0o700)
        for name in os.listdir(self.out):
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.out, name)).st_mode), 0o600, name)

    def test_a_second_run_counts_nothing_twice(self):
        self.session("one")
        self.cli("collect")
        files = ("rows.jsonl", "reading.jsonl", "test.jsonl", "salt")
        before = [slurp(os.path.join(self.out, f)) for f in files]
        self.assertEqual(self.again()[0], 0)
        self.assertEqual(before, [slurp(os.path.join(self.out, f)) for f in files])

    def test_rows_outlive_their_transcript(self):
        self.session("old")
        self.cli("collect")
        os.unlink(os.path.join(self.projects, "p", "old.jsonl"))
        self.session("new")
        self.assertEqual(self.again()[0], 0)
        self.assertEqual({r["session"] for r in ic.read_jsonl(self.out, "rows.jsonl")}, {"old", "new"})

    def test_the_test_half_never_reaches_the_reading_file(self):
        for i in range(24):
            self.session(f"s{i}", cwd=f"/made/up-lanes/l{i}")
        self.cli("collect")
        half = {r["session"]: ic.half_of(ic.salt_of(self.out), r["work"])
                for r in ic.read_jsonl(self.out, "rows.jsonl")}
        self.assertEqual(set(half.values()), {"reading", "test"})
        for name in ("reading", "test"):
            seen = {x["session"] for x in ic.read_jsonl(self.out, f"{name}.jsonl")}
            self.assertEqual(seen, {s for s, h in half.items() if h == name})

    def test_a_lane_is_one_piece_of_work(self):
        self.assertEqual(ic.work_of("/r-lanes/x/sub", "a", "2026-01-05T"), "lane:r-lanes/x")
        self.assertEqual(ic.work_of("/r", "a", "2026-01-05T"), "a:2026-W02")

    def test_a_run_that_reads_nothing_fails(self):
        for case in ("no folder", "only scripted"):
            with self.subTest(case):
                rc, _, err = self.cli("collect")
                self.assertEqual(rc, 1)
                self.assertIn("it read no sessions", err)
                self.assertIn("it read no sessions", self.state()["error"])
                self.assertFalse(os.path.exists(os.path.join(self.out, "rows.jsonl")))
            self.session("scripted", entrypoint="sdk-cli")

    def test_a_moved_format_fails(self):
        for lost, what in (("permissionDecision", "permission decisions"), ("origin", None)):
            for i in range(ic.FORMAT_MIN):
                self.session(f"s{i}", [{k: v for k, v in r.items() if k != lost} for r in ic.sample()])
            rc, _, err = self.cli("collect")
            self.assertEqual(rc, 1 if what else 0, err)
            self.assertIn(what or "", err)

    def test_a_format_that_moved_midweek_fails(self):
        for i in range(ic.FORMAT_MIN):
            self.session(f"old{i}")
            self.session(f"new{i}", [{k: v for k, v in r.items() if k != "permissionDecision"}
                                     for r in ic.sample()], timestamp="2026-01-08T10:00:00Z")
        self.assertIn("the newest 20 sessions hold no permission decisions", self.cli("collect")[2])

    def test_a_lost_entrypoint_fails(self):
        for change in ({}, {"entrypoint": "renamed"}):
            for i in range(ic.FORMAT_MIN):
                self.session(f"old{i}")
                self.session(f"new{i}", [{**{k: v for k, v in r.items() if k != "entrypoint"}, **change}
                                         for r in ic.sample()], timestamp="2026-01-08T10:00:00Z")
            self.assertIn("don't say whether a person ran them", self.cli("collect")[2])

    def test_a_short_look_back_loses_no_days(self):
        self.session("old")
        self.session("new", timestamp=ic.iso(time.time()))  # wall clock
        self.assertEqual(self.cli("collect", "--days", "1")[0], 0)
        self.assertEqual(len(ic.read_jsonl(self.out, "rows.jsonl")), 1)
        self.assertEqual(self.cli("collect")[0], 0)
        self.assertEqual(len(ic.read_jsonl(self.out, "rows.jsonl")), 2)

    def test_broken_lines_fail(self):
        self.session("one")
        with open(os.path.join(self.projects, "p", "one.jsonl"), "ab") as f:
            f.write(b"\n{broken" * 50)
        self.assertIn("aren't JSON", self.cli("collect")[2])

    def test_a_failed_self_check_saves_nothing(self):
        self.session("one")
        with mock.patch.object(ic, "EXPECTED", {}):
            self.assertEqual(self.cli("collect")[0], 1)
        self.assertIn("self-check", self.state()["error"])
        self.assertFalse(os.path.exists(os.path.join(self.out, "rows.jsonl")))

    def test_a_crash_is_a_failed_run_until_one_passes(self):
        self.session("one")
        with mock.patch.object(ic, "store", side_effect=KeyError("x")):
            self.assertEqual(self.cli("collect")[0], 1)
        self.assertIn("KeyError", self.state()["error"])
        self.assertEqual(self.cli("collect")[0], 0)
        self.assertNotIn("error", self.state())

    def test_a_broken_rows_file_is_never_overwritten(self):
        self.session("one")
        self.cli("collect")
        path = os.path.join(self.out, "rows.jsonl")
        with open(path, "a") as f:
            f.write("{broken")
        before = slurp(path)
        self.assertEqual(self.again()[0], 1)
        self.assertIn("doesn't parse", self.state()["error"])
        self.assertEqual(slurp(path), before)

    def test_a_weekly_run_leaves_older_days_alone(self):
        self.session("one")
        self.cli("collect")
        today = ic.iso(time.time())  # wall clock
        self.session("two", timestamp=today)
        rc, out, _ = self.cli("collect")
        self.assertEqual(rc, 0)
        self.assertIn(f"from {ic.iso(time.time() - DAY)[:10]}", out)  # wall clock
        self.assertEqual([r["day"] for r in ic.read_jsonl(self.out, "rows.jsonl")],
                         ["2026-01-05", today[:10]])

    def test_a_change_of_meaning_recounts_every_day(self):
        self.session("one")
        self.cli("collect")
        self.assertNotEqual(ic.since_day(self.state(), None, NOW), "0000-00-00")
        ic.update_state(self.out, counting=ic.COUNTING - 1)
        self.assertEqual(ic.since_day(self.state(), None, NOW), "0000-00-00")
        self.cli("collect", "--days", "1")  # a short look back recounts too little to settle it
        self.assertEqual(self.state()["counting"], ic.COUNTING - 1)
        self.cli("collect")
        self.assertEqual(self.state()["counting"], ic.COUNTING)

    def test_a_git_work_tree_is_refused(self):
        rc, _, err = self.cli("collect", "--out", os.path.join(REPO, "nope"))
        self.assertEqual(rc, 2)
        self.assertIn("inside a git work tree", err)
        self.assertFalse(os.path.exists(os.path.join(REPO, "nope")))

    def test_a_second_run_at_once_steps_aside(self):
        ic.private_dir(self.out)
        with open(os.path.join(self.out, "run.lock"), "w") as f:
            ic.fcntl.flock(f, ic.fcntl.LOCK_EX)
            self.assertEqual(self.cli("collect")[0], 3)
        self.assertEqual(self.state(), {})

    def test_a_new_model_is_named(self):
        self.session("one")
        self.assertNotIn("new model", self.cli("collect")[1])
        recs = ic.sample()
        for r in recs:
            if r["type"] == "assistant":
                r["message"]["model"] = "claude-newer"
        self.session("two", recs)
        self.assertIn("new model: claude-newer, so rerun prompt-audit", self.again()[1])
        self.assertIn("rerun prompt-audit", self.cli("report")[1])

    def test_upkeep_names_long_files(self):
        repo = os.path.join(self.tmp, "repo")
        os.mkdir(repo)
        with open(os.path.join(repo, "STATUS.md"), "w") as f:
            f.write("x\n" * (ic.STATUS_LINES + 1))
        self.assertIn(f"{repo}/STATUS.md: 121 lines, limit 120",
                      ic.upkeep({repo, None}, datetime.date(2020, 1, 1)))


class Reports(RunTest):
    def rows(self, spec):
        """spec: (day, sessions, how many of them hold the metric)."""
        ic.private_dir(self.out)
        ic.write_file(self.out, "rows.jsonl", ic.dump(
            {"session": f"{day}-{i}", "day": day, "start": f"{start}T00:00:00Z", "models": [],
             "n": {"calls": 5, **({"refused:x-guard": 1} if i < hits else {})}}
            for day, start, n, hits in spec for i in range(n)))

    def verdict(self, spec):
        self.rows(spec)
        rc, out, _ = self.cli("compare", "--at", "2026-03-20", "--metric", "refused:x-guard")
        self.assertEqual(rc, 0)
        return out.splitlines()[-1]

    def test_compare(self):
        before = [(d, d, 30, 15) for d in ("2026-03-02", "2026-03-10", "2026-03-17")]
        line = self.verdict(before + [("2026-03-25", "2026-03-25", 60, 3)])
        self.assertIn("45/90 50%  3/60 5%", line)
        self.assertTrue(line.endswith("lower"), line)
        for case, after in {"no change": ("2026-03-25", "2026-03-25", 60, 30),
                            "too few": ("2026-03-25", "2026-03-25", 10, 0),
                            "the day itself": ("2026-03-20", "2026-03-20", 60, 0),
                            "started before": ("2026-03-25", "2026-03-19", 60, 0)}.items():
            with self.subTest(case):
                self.assertTrue(self.verdict([*before, after]).endswith("can't tell yet"))

    def test_a_share_never_passes_its_base(self):
        ic.private_dir(self.out)
        ic.write_file(self.out, "rows.jsonl", ic.dump(
            [{"session": "a", "day": "2026-03-02", "start": "2026-03-02T", "models": [],
              "n": {"skill:x": 1}}]))
        self.assertIn("1 in 0 of 0 sessions", self.cli("report")[1])

    def test_a_base_has_no_rate(self):
        self.rows([("2026-03-02", "2026-03-02", 1, 1)])
        self.assertEqual(self.cli("compare", "--at", "2026-03-20", "--metric", "calls")[0], 2)

    def test_a_report_shows_counts_and_never_an_excerpt(self):
        self.session("one")
        self.cli("collect")
        rc, out, _ = self.cli("report")
        self.assertEqual(rc, 0)
        self.assertIn("refused:overwrite-guard", out)
        self.assertIn("next try: at once 1, same 1", out)
        self.assertNotIn("undo it", out)
        self.assertEqual(self.cli("report", "--since", "2027-01-01")[0], 1)


class Board(RunTest):
    """The line `lane ls` prints (tests/lanes/test_improver_board.py), and mark-read."""
    READ = ic.datetime.datetime.fromisoformat("2026-01-20T00:00:00+00:00").timestamp()
    FINE = {"finished": NOW - DAY + 60, "started": NOW - DAY, "passed": NOW - DAY,
            "covered": NOW - DAY, "first_seen": NOW - 90 * DAY}

    def save(self, state, moments=()):
        ic.private_dir(self.out)
        ic.write_file(self.out, "state.json", state if isinstance(state, str) else json.dumps(state))
        ic.write_file(self.out, "reading.jsonl", ic.dump(
            {"at": at, "kind": "you:interrupt", "session": "s", "text": "private words"}
            for at in moments))

    def line(self):
        return ic.board_line(self.out, NOW)

    def test_what_it_says(self):
        two = ("2026-01-10T10:00:00Z", "2026-01-25T10:00:00Z")
        read = {**self.FINE, "read": self.READ}
        for case, state, moments, want in (
            ("fresh", read, two[:1], None),
            ("unread", read, two, "1 moment unread since 2026-01-20"),
            ("no round yet", self.FINE, two, "2 moments unread, no round recorded"),
            ("a stamp from the future", {**self.FINE, "read": NOW + DAY}, two,
             "2 moments unread, no round recorded"),
            ("a stamp that is no number", {**self.FINE, "read": "x"}, two,
             "2 moments unread, no round recorded"),
            ("failed", {**read, "error": "boom"}, two[:1], "the last run failed: boom"),
            ("both", {**read, "error": "boom"}, two,
             "the last run failed: boom; 1 moment unread since 2026-01-20"),
            ("never finished", {**read, "started": NOW - 7200, "finished": NOW - DAY}, (),
             f"the run started {ic.iso(NOW - 7200)} never finished"),
            ("silent", {**read, "passed": NOW - 15 * DAY}, (), "no run has passed for 14 days"),
        ):
            with self.subTest(case):
                self.save(state, moments)
                self.assertEqual(self.line(), want)

    def test_no_state_yet_says_nothing(self):
        self.assertIsNone(self.line())
        self.assertFalse(os.path.exists(self.out))

    def test_an_unreadable_state_is_no_quiet_one(self):
        for bad in ("{", "[]"):
            with self.subTest(bad):
                self.save(bad)
                self.assertRaises(ic.Failure, self.line)

    def test_it_never_opens_the_held_back_half(self):
        self.save({**self.FINE, "read": self.READ})
        with open(os.path.join(self.out, "test.jsonl"), "w") as f:
            f.write("not json")
        self.assertIsNone(self.line())

    def mark(self, until):
        return self.cli("mark-read", "--until", until)

    def test_mark_read(self):
        self.save(self.FINE, ("2026-01-10T10:00:00Z", "2026-01-25T10:00:00Z"))
        rc, out, _ = self.mark("2026-01-20T00:00:00Z")
        self.assertEqual((rc, self.state()["read"]), (0, self.READ))
        self.assertIn("2026-01-20T00:00:00Z", out)
        self.assertEqual(self.state()["passed"], self.FINE["passed"])  # the rest stays
        self.assertEqual(self.line(), "1 moment unread since 2026-01-20")

    def test_the_last_runs_own_end_can_be_marked(self):
        # bundle prints whole seconds of a stamp that has a fraction.
        self.save({**self.FINE, "covered": NOW - DAY + 0.9})
        self.assertEqual(self.mark(ic.iso(NOW - DAY + 0.9))[0], 0)

    def test_mark_read_refuses_what_no_round_can_have_read(self):
        for state in (self.FINE, {k: v for k, v in self.FINE.items() if k != "covered"}):
            with self.subTest(covered="covered" in state):
                self.save(state)
                rc, _, err = self.mark(ic.iso(NOW))
                self.assertEqual(rc, 1)
                self.assertIn("collector", err)
                self.assertNotIn("read", self.state())
        self.save("{")
        self.assertEqual(self.mark("2026-01-20T00:00:00Z")[0], 1)
        with open(os.path.join(self.out, "state.json")) as f:
            self.assertEqual(f.read(), "{")  # never written over
        for bad in ("2026-01-20", "soon", "2026-1-2T00:00:00Z"):
            with self.subTest(bad), contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit):
                ic.main(["mark-read", "--until", bad, "--out", self.out])

    def test_a_run_keeps_the_mark(self):
        self.session("one")
        self.cli("collect")
        ic.update_state(self.out, read=self.READ)
        self.cli("collect")
        self.assertEqual(self.state()["read"], self.READ)


class Due(RunTest):
    def test_when_it_starts_and_what_it_says(self):
        d, h = DAY, 3600
        for case, state, says, starts in (
            ("first ever", {}, None, True),
            ("running", {"launched": NOW - 60}, None, False),
            ("passed lately", {"launched": NOW - d, "finished": NOW - d + 60, "passed": NOW - d},
             None, False),
            ("a week on", {"launched": NOW - 8 * d, "finished": NOW - 8 * d + 60,
                           "passed": NOW - 8 * d}, None, True),
            ("failed today", {"launched": NOW - 2 * h, "finished": NOW - 2 * h + 5, "error": "boom"},
             "the last run failed: boom", False),
            ("failed yesterday", {"launched": NOW - 2 * d, "finished": NOW - 2 * d + 5,
                                  "error": "boom"}, "the last run failed: boom", True),
            ("killed", {"launched": NOW - 2 * h, "started": NOW - 2 * h}, "never finished", False),
            ("the clock was ahead", {"launched": NOW + 90 * d, "finished": NOW + 90 * d,
                                     "passed": NOW + 90 * d, "first_seen": NOW - 15 * d},
             "no run has passed", True),
            ("silent", {"first_seen": NOW - 15 * d, "launched": NOW - 60}, "no run has passed", False),
        ):
            with self.subTest(case):
                line, start = ic.evaluate(state, NOW)
                self.assertEqual(start, starts)
                self.assertIn(says, line) if says else self.assertIsNone(line)

    def hook(self, **env):
        p = subprocess.run(["bash", os.path.join(HOOKS, "improver-due.sh")], input="{}", text=True,
                           capture_output=True, env={**self.env, **env}, timeout=20)
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        return json.loads(p.stdout)["systemMessage"] if p.stdout else None

    def finished(self):
        until = time.monotonic() + 60
        while "finished" not in self.state():
            self.assertLess(time.monotonic(), until, "the background run never finished")
            time.sleep(0.05)
        return self.state()

    @_host.NEEDS_POOL
    def test_the_hook_starts_a_run_that_passes(self):
        self.session("one")
        self.assertIsNone(self.hook())
        self.assertIn("passed", self.finished())
        self.assertIsNone(self.hook())

    @_host.NEEDS_POOL
    def test_the_hook_tells_a_failure_at_the_next_start(self):
        self.assertIsNone(self.hook())
        self.finished()
        self.assertIn("the last run failed: it read no sessions", self.hook())

    def test_a_scripted_session_starts_nothing(self):
        self.assertIsNone(self.hook(CLAUDE_CODE_SESSION_ATTENDED="0"))
        self.assertFalse(os.path.exists(self.out))

    def test_a_hook_that_cannot_run_says_so(self):
        with open(os.path.join(self.tmp, "file"), "w"):
            pass
        self.assertIn("cannot run", self.hook(XDG_STATE_HOME=os.path.join(self.tmp, "file")))


if __name__ == "__main__":
    unittest.main()
