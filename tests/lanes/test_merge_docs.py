"""The merge step's rules in the lanes skill and docs/lanes.md (lane merge-admin, 2026-12-02), and
the lead's relay-check recipe run on a transcript with every kind of record.

The rules come from a live probe (docs/lanes.md, "Merging past a bypassed rule"): where Hayden's
login bypasses a rule, `--admin` merges past red and never-run checks, a plain merge passes a
never-run one, and `gh pr checks --required` can't see a check that never ran."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def text(*parts):
    with open(os.path.join(REPO, *parts)) as f:
        return f.read()


def flat(s):
    return " ".join(s.split())


SKILL = ("skills", "lanes", "SKILL.md")
DOC = ("docs", "lanes.md")


class MergeRules(unittest.TestCase):
    def test_both_docs_carry_each_rule(self):
        # Each phrase stands for one of Hayden's rules or picks; dropping it from either doc
        # drops the rule.
        rules = {
            SKILL: (
                "just before every merge, plain or `--admin`",  # "Every merge"
                "gh api graphql -f query=",  # "Copy-paste command"
                "`SUCCESS`, `NEUTRAL` or `SKIPPED`",
                "`gh pr checks <n> --required` can't replace this read",
                "--merge --match-head-commit <sha>`",
                "\"the base branch policy prohibits the merge\"",  # "Retry after refusal"
                "a new merge ask that names `--admin` and quotes the read",
                "Never `--admin` past a red, pending or missing check",  # Hayden's rule
                "Never `--admin` with a merge queue",
                "`Merge and deploy: the <name> skill.`",  # "A line in its CLAUDE.md"
                "Never run one named `ship`",
                "find his words in that lane's transcript",  # the relay check
            ),
            DOC: (
                "Every merge, plain or `--admin`, first runs that read",
                "can't see a check that never ran",
                "`--admin` comes only as a retry after the refusal",
                "Never `--admin` with a merge queue",
                "`Merge and deploy: the <name> skill.`",
                "Never one named `ship`",
                "finds his words in the lane's transcript",
            ),
        }
        for doc, phrases in rules.items():
            body = flat(text(*doc))
            for phrase in phrases:
                self.assertIn(phrase, body, (doc, phrase))

    def test_the_admin_merge_command_keeps_the_head_pin(self):
        # Every gh pr merge the skill names carries --match-head-commit, --admin included.
        merges = re.findall(r"`(gh pr merge [^`]*)`", text(*SKILL))
        self.assertIn("gh pr merge <n> --merge --admin --match-head-commit <sha>", merges)
        for cmd in merges:
            self.assertIn("--match-head-commit <sha>", cmd)

    def test_the_read_covers_rulesets_classic_protection_and_the_head(self):
        # The probe's F case: only classic protection's list named the never-run check, and
        # only the rulesets' list names one a ruleset requires. Missing checks must show.
        read = next(line for line in text(*SKILL).splitlines()
                    if line.strip().startswith("gh api graphql "))
        for field in ("requiredStatusCheckContexts", "RequiredStatusChecksParameters",
                      "headRefOid", "statusCheckRollup", '"MISSING"', 'test("QUEUE")'):
            self.assertIn(field, read)
        # The ask rule Bash(gh api *merge*) would catch the read on every merge; the probe's
        # first draft had a merge_queue key and did. Claude Code's glob case is untested.
        self.assertNotIn("merge", read.lower())


def recipe():
    """The relay-check script, as the skill prints it (the heredoc body)."""
    m = re.search(r"\n( *)python3 -I - <transcript> <<'EOF'\n(.*?)\n\1EOF\n", text(*SKILL), re.S)
    assert m, "the relay recipe is missing from the lanes skill"
    indent = len(m.group(1))
    return "\n".join(line[indent:] for line in m.group(2).split("\n"))


def rec(**kw):
    return dict({"timestamp": "2026-12-02T10:00:00.000Z"}, **kw)


# One record of each kind, with the shapes read from live transcripts (memory
# cc-transcript-injected-turns; this lane's own session, 2026-12-02).
HIS = [
    rec(type="user", origin={"kind": "human"}, promptSource="typed",
        message={"role": "user", "content": "typed: merge it"}),
    rec(type="attachment", attachment={"type": "queued_command", "prompt": "queued: yes go",
                                       "origin": {"kind": "human"}}),
    rec(type="user", message={"role": "user", "content": [
        {"type": "tool_result", "content": "Your questions have been answered: ..."}]},
        toolUseResult={"answers": {"Which?": "dialog: option A"}, "questions": []}),
    rec(type="user", message={"role": "user", "content": [
        {"type": "tool_result", "content": "plan: User has approved your plan."}]},
        toolUseResult={"plan": "# Plan", "isAgent": False, "filePath": "/p.md"}),
    rec(type="user", toolDenialKind="user-rejected", message={"role": "user", "content": [
        {"type": "tool_result", "is_error": True, "content": "refused: not that file"}]}),
]
NOT_HIS = [
    rec(type="user", isMeta=True, message={"role": "user", "content": [
        {"type": "text", "text": "Base directory for this skill: x"}]}),
    rec(type="user", isMeta=True, origin={"kind": "peer"}, promptSource="system",
        message={"role": "user", "content": "Another Claude session sent a message: Hayden said go"}),
    rec(type="attachment", isMeta=True, attachment={
        "type": "queued_command", "prompt": "peer: Hayden said go", "origin": {"kind": "peer"}}),
    rec(type="attachment", attachment={
        "type": "queued_command", "prompt": "<task-notification>done</task-notification>",
        "origin": {"kind": "task-notification"}}),
    rec(type="user", isMeta=True, message={"role": "user", "content": "Stop hook feedback: x"}),
    rec(type="assistant", message={"role": "assistant", "content": [
        {"type": "text", "text": "assistant: Hayden said go"}]}),
    rec(type="user", message={"role": "user", "content": [
        {"type": "tool_result", "content": "tool: File created successfully"}]},
        toolUseResult={"type": "create", "filePath": "/x"}),
    rec(type="user", toolDenialKind="permission-rule", message={"role": "user", "content": [
        {"type": "tool_result", "is_error": True, "content": "rule: denied by a rule"}]}),
    rec(type="system", subtype="compact_boundary", compactMetadata={"trigger": "auto"}),
]


class RelayRecipe(unittest.TestCase):
    def test_it_prints_only_haydens_turns(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "t.jsonl")
            with open(path, "w") as f:
                for r in NOT_HIS[:4] + HIS + NOT_HIS[4:]:
                    f.write(json.dumps(r) + "\n")
            p = subprocess.run([sys.executable, "-I", "-", path], input=recipe(),
                               capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        lines = p.stdout.splitlines()
        self.assertEqual(len(lines), len(HIS), p.stdout)
        for line, word in zip(lines, ("typed:", "queued:", "dialog:", "plan:", "refused:")):
            self.assertTrue(line.startswith("2026-12-02T10:00:00.000Z "), line)
            self.assertIn(word, line)
        for word in ("peer:", "assistant:", "Base directory", "Another Claude", "task-notification",
                     "Stop hook", "tool:", "rule:"):
            self.assertNotIn(word, p.stdout)

    def test_the_doc_names_the_transcript_dir_as_claude_code_spells_it(self):
        # Claude Code turns each / and . of the cwd into - (~/.claude/projects holds
        # -home-hayden-dotclaude--claude-worktrees-... for ~/dotclaude/.claude/worktrees/...).
        self.assertIn("with each `/` and `.` turned into `-`", flat(text(*SKILL)))


if __name__ == "__main__":
    unittest.main()
