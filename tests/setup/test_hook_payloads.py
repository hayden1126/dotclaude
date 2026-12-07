"""session-title.sh and session-summary.sh: the event arrives on stdin at any size, injected
content (task notices, agent messages, skill bodies) is never taken for the user, and only a clean
Haiku label reaches the tab (stdlib only)."""
import ast
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOKS = os.path.join(REPO, "hooks")
BIG = "x" * 200_000  # over MAX_ARG_STRLEN (128 KiB), which a payload passed as argv can't pass


def human(text):
    return {"type": "user", "origin": {"kind": "human"},
            "message": {"role": "user", "content": text}}


def assistant(text):
    return {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}


def bulk(size):
    """Claude Code's own transcript entries, at least size bytes: request snapshots and the
    skill listing, which carry no dialogue."""
    return [{"type": "api-request-blob", "message": {"role": "user", "content": "x" * 50_000}}
            for _ in range(size // 50_000 + 1)]


def hook(name, payload, env=None):
    p = subprocess.run(["bash", os.path.join(HOOKS, name)], input=json.dumps(payload),
                       capture_output=True, text=True, timeout=20, env=env)
    assert p.returncode == 0, p.stderr
    return p.stdout


class Workspace(unittest.TestCase):
    """A repo named proj (its own .git, so a stray /tmp/.git can't name it), and a transcript
    under <cfg>/projects/<slug>/."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cwd = os.path.join(self.tmp.name, "proj")
        os.makedirs(os.path.join(self.tmp.name, "cfg", "projects", "slug"))
        os.makedirs(os.path.join(self.cwd, ".git"))
        self.transcript = os.path.join(self.tmp.name, "cfg", "projects", "slug", "sid.jsonl")
        open(self.transcript, "w").close()
        # an attended session's env: run from a background session (ATTENDED=0, CLAUDE_JOB_DIR),
        # excluded-check.sh stays silent and the payload tests failed
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("CLAUDE_PROJECT_DIR", "CLAUDE_JOB_DIR")}
        self.env.update(HOME=self.tmp.name, CLAUDE_CODE_SESSION_ATTENDED="1")


class SessionTitle(Workspace):
    def title(self, **payload):
        out = hook("session-title.sh", {"cwd": self.cwd, "transcript_path": self.transcript,
                                        **payload}, env=self.env)
        return json.loads(out)["hookSpecificOutput"]["sessionTitle"] if out else None

    def test_a_prompt_seeds_the_title(self):
        self.assertEqual(self.title(prompt="fix the parser\nmore"), "proj · fix the parser")

    def worktree(self, *parts):
        """A linked worktree at parts under the temp dir: a .git file, as git writes one."""
        path = os.path.join(self.tmp.name, *parts)
        os.makedirs(os.path.join(path, "sub"))
        with open(os.path.join(path, ".git"), "w") as f:
            f.write("gitdir: " + os.path.join(self.cwd, ".git", "worktrees", parts[-1]) + "\n")
        return path

    def test_the_launch_dir_names_the_repo_after_a_bash_cd(self):
        # A Bash cd moves the payload cwd (and $PWD) but not CLAUDE_PROJECT_DIR: the lead that
        # cd'd into an agent worktree keeps its own repo in the title.
        agent = self.worktree("proj", ".claude", "worktrees", "agent-a1")
        self.env["CLAUDE_PROJECT_DIR"] = self.cwd
        self.assertEqual(self.title(prompt="fix it", cwd=os.path.join(agent, "sub")),
                         "proj · fix it")

    def test_a_lane_shows_its_worktree_name(self):
        # Launched in its worktree, even with its cwd moved into the main checkout.
        lane = self.worktree("proj-lanes", "lane-x")
        self.env["CLAUDE_PROJECT_DIR"] = lane
        self.assertEqual(self.title(prompt="fix it", cwd=self.cwd),
                         "lane-x · fix it")

    def test_with_no_usable_launch_dir_the_cwd_names_the_repo(self):
        agent = self.worktree("proj", ".claude", "worktrees", "agent-a1")
        for project in (None, "", os.path.join(self.tmp.name, "gone")):
            with self.subTest(project=project):
                self.env.pop("CLAUDE_PROJECT_DIR", None)
                if project is not None:
                    self.env["CLAUDE_PROJECT_DIR"] = project
                self.assertEqual(self.title(prompt="fix it", cwd=agent), "agent-a1 · fix it")

    def test_a_long_summary_is_clipped_to_the_title_budget(self):
        title = self.title(prompt="word " * 40)
        self.assertEqual(len(title), 64)
        self.assertTrue(title.startswith("proj · word") and title.endswith("\u2026"), title)

    def test_injected_content_leaves_the_title_alone(self):
        # No output at all: falling through to a bare "proj" would overwrite the title the
        # user's own prompt set.
        for prompt in ("<task-notification><status>killed</status></task-notification>",
                       '<agent-message from="a1">[Subagent hand-back] done</agent-message>',
                       "[SYSTEM NOTIFICATION - NOT USER INPUT] a background task ended"):
            with self.subTest(prompt=prompt):
                self.assertIsNone(self.title(prompt=prompt))

    def test_a_subagent_or_teammate_prompt_never_retitles(self):
        self.assertIsNone(self.title(prompt="fix the parser", agent_id="a1"))

    def test_a_huge_prompt_still_titles(self):
        self.assertEqual(self.title(prompt="fix the parser " + BIG)[:22], "proj · fix the parser ")

    def cache(self, name, text):
        d = os.path.join(self.tmp.name, "cfg", "session-summaries")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name), "w") as f:
            f.write(text + "\n")

    def test_the_haiku_label_beats_the_prompt(self):
        self.cache("sid.title.txt", "Parser fix")
        self.assertEqual(self.title(prompt="something else"), "proj · Parser fix")

    def test_a_retired_summary_never_titles(self):
        # The long summaries are retired; one an older hook cached is not a label.
        self.cache("sid.txt", "Fixing the parser; tests green")
        self.assertEqual(self.title(prompt=""), "proj")


class SessionSummary(Workspace):
    """Runs the hook's own script up to the dialogue it would send to Haiku, never the call."""

    def dialogue(self, entries, tail_max=None, **payload):
        # Non-ASCII stays raw, as Claude Code's JSON.stringify leaves it.
        with open(self.transcript, "w", encoding="utf-8") as f:
            f.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in entries)
        src = open(os.path.join(HOOKS, "session-summary.sh")).read()
        src = src.split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
        if tail_max is not None:
            src, n = re.subn(r"^TAIL_MAX\s*=.*$", f"TAIL_MAX = {tail_max}", src, flags=re.M)
            self.assertEqual(n, 1, "no TAIL_MAX line to retune")
        mark = re.search(r"^dialogue = (recent_dialogue\(.*\))$", src, re.M)
        self.assertIsNotNone(mark, "the hook no longer builds its dialogue in one line")
        src = src[:mark.start()] + f"print({mark.group(1)})\n"
        # The hook passes its own directory, where it imports haiku.py from.
        p = subprocess.run(["python3", "-c", src, HOOKS], capture_output=True, text=True,
                           timeout=20,
                           input=json.dumps({"session_id": "sid",
                                             "transcript_path": self.transcript, **payload}))
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout.strip()

    def test_only_the_users_own_words_count_as_the_user(self):
        def user(content, **extra):
            return {"type": "user", "message": {"role": "user", "content": content}, **extra}
        entries = [
            user("fix the parser", origin={"kind": "human"}),
            user("<task-notification><status>completed</status></task-notification>",
                 origin={"kind": "task-notification"}),
            user('<agent-message from="a1">report</agent-message>', origin={"kind": "peer"},
                 isMeta=True),
            user([{"type": "text", "text": "Base directory for this skill: x"}], isMeta=True),
            user("[SYSTEM NOTIFICATION - NOT USER INPUT] a task ended"),
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "Fixed."}]}},
            user("an older prompt with no origin"),
            # A typed prompt is the user's even when it quotes a marker: origin.kind decides.
            user("why did <task-notification> say killed?", origin={"kind": "human"}),
            user("these args are not user input", origin={"kind": "human"}),
            # isMeta always drops: a skill body is never the user's words, whatever its origin.
            user("Base directory for this skill: y", origin={"kind": "human"}, isMeta=True),
        ]
        self.assertEqual(self.dialogue(entries).splitlines(),
                         ["User: fix the parser", "Assistant: Fixed.",
                          "User: an older prompt with no origin",
                          "User: why did <task-notification> say killed?",
                          "User: these args are not user input"])

    def test_a_huge_event_is_still_read(self):
        self.assertEqual(self.dialogue([human("fix the parser")], last_assistant_message=BIG),
                         "User: fix the parser\nAssistant: " + "x" * 400)

    def test_a_prompt_behind_claude_codes_own_entries_is_found(self):
        # At a session's first Stop the prompt sits behind the skill listing and the request
        # snapshots, past the first read: 239 KB back in a live claude -p run (2026-10-20).
        self.assertEqual(self.dialogue([human("fix the parser")] + bulk(300_000)),
                         "User: fix the parser")

    def test_the_read_back_stops_at_its_cap(self):
        self.assertEqual(self.dialogue([human("fix the parser")] + bulk(3_000_000)), "")

    def test_the_cap_holds_off_a_power_of_two(self):
        # Retuned to 3 MB, the read grows to 2 MB and then 3 MB, never 4.
        for size, want in ((2_500_000, "User: fix the parser"), (3_400_000, "")):
            with self.subTest(size=size):
                self.assertEqual(self.dialogue([human("fix the parser")] + bulk(size),
                                               tail_max=3 << 20), want)

    def test_a_cap_under_the_first_read_holds(self):
        for size, want in ((10_000, "User: fix the parser"), (70_000, "")):
            with self.subTest(size=size):
                self.assertEqual(self.dialogue([human("fix the parser")] + bulk(size),
                                               tail_max=64 << 10), want)

    def test_a_line_separator_inside_a_message_keeps_it_whole(self):
        # Claude Code leaves U+2028 raw, and str.splitlines() splits there: the pieces lost the
        # message, and a piece that parsed as a bare number crashed the script.
        sep = chr(0x2028)
        for prompt, want in ((f"fix{sep}the parser", "User: fix the parser"),
                             (f"fix{sep}1{sep}the parser", "User: fix 1 the parser")):
            with self.subTest(prompt=prompt):
                self.assertEqual(self.dialogue([human(prompt)]), want)

    def test_the_stop_events_reply_ends_the_dialogue(self):
        # At Stop the transcript may not hold the turn's reply yet; the event carries it.
        self.assertEqual(self.dialogue([human("fix the parser")],
                                       last_assistant_message="Fixed the\nparser."),
                         "User: fix the parser\nAssistant: Fixed the parser.")

    def test_a_reply_the_transcript_already_holds_is_not_doubled(self):
        entries = [human("fix the parser"), assistant("Fixed the parser.")]
        self.assertEqual(self.dialogue(entries, last_assistant_message="Fixed the\nparser."),
                         "User: fix the parser\nAssistant: Fixed the parser.")

    def test_the_reply_counts_toward_the_recent_messages(self):
        entries = [human(f"step {i}") for i in range(12)]
        self.assertEqual(self.dialogue(entries, last_assistant_message="Done.").splitlines(),
                         [f"User: step {i}" for i in range(3, 12)] + ["Assistant: Done."])

    def test_a_reply_that_isnt_text_is_left_out(self):
        for reply in (None, 42, ["Fixed."], {"text": "Fixed."}, "  "):
            with self.subTest(reply=reply):
                self.assertEqual(self.dialogue([human("fix the parser")],
                                               last_assistant_message=reply),
                                 "User: fix the parser")

    def test_the_detached_job_gets_the_whole_event_on_stdin(self):
        # A python3 shim records its first argument and how many bytes reached its stdin, so
        # this covers the shell wiring (the detached generate) that the tests above skip.
        shim_dir = os.path.join(self.tmp.name, "shim")
        os.makedirs(shim_dir)
        out = os.path.join(self.tmp.name, "shim.out")
        with open(os.path.join(shim_dir, "python3"), "w") as f:
            f.write('#!/bin/bash\n{ printf "%s\\n" "$1"; wc -c; } > "$SHIM_OUT.tmp"\n'
                    'mv "$SHIM_OUT.tmp" "$SHIM_OUT"\n')
        os.chmod(os.path.join(shim_dir, "python3"), 0o755)
        event = {"session_id": "sid", "transcript_path": self.transcript,
                 "last_assistant_message": BIG}
        env = {**self.env, "PATH": shim_dir + os.pathsep + os.environ["PATH"], "SHIM_OUT": out}
        self.assertEqual(hook("session-summary.sh", event, env=env), "")
        deadline = time.monotonic() + 10
        while not os.path.exists(out) and time.monotonic() < deadline:
            time.sleep(0.05)
        with open(out) as f:
            self.assertEqual(f.read().split(), ["-I", str(len(json.dumps(event).encode()))])


class SessionLabel(Workspace):
    """The hook's whole script on a fake haiku.py, which records the request and answers
    FAKE_REPLY: what reaches the cache for each reply."""

    FAKE = '''import json, os
class HaikuError(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason
def config_dir(transcript):
    return os.path.dirname(os.path.dirname(os.path.dirname(transcript)))
def ask(system, user, **kw):
    with open(os.environ["FAKE_LOG"], "w") as f:
        json.dump({"system": system, "user": user}, f)
    if os.environ["FAKE_REPLY"] == "<error>":
        raise HaikuError("http-500")
    return os.environ["FAKE_REPLY"]
'''

    def setUp(self):
        super().setUp()
        self.fake = os.path.join(self.tmp.name, "fake")
        os.makedirs(self.fake)
        with open(os.path.join(self.fake, "haiku.py"), "w") as f:
            f.write(self.FAKE)
        with open(self.transcript, "w") as f:
            f.write(json.dumps({"type": "user", "origin": {"kind": "human"},
                                "message": {"role": "user", "content": "fix the parser"}}) + "\n")
        self.out = os.path.join(self.tmp.name, "cfg", "session-summaries")
        self.log = os.path.join(self.tmp.name, "request.json")

    def path(self, name):
        return os.path.join(self.out, name)

    def run_hook(self, reply):
        src = open(os.path.join(HOOKS, "session-summary.sh")).read()
        src = src.split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
        p = subprocess.run(["python3", "-I", "-c", src, self.fake], capture_output=True,
                           text=True, timeout=20,
                           env={**self.env, "FAKE_REPLY": reply, "FAKE_LOG": self.log},
                           input=json.dumps({"session_id": "sid",
                                             "transcript_path": self.transcript}))
        self.assertEqual(p.returncode, 0, p.stderr)

    def cached(self, name):
        try:
            with open(self.path(name), encoding="utf-8") as f:
                return f.read()
        except FileNotFoundError:
            return None

    def seed(self, name, text):
        os.makedirs(os.path.dirname(self.path(name)), exist_ok=True)
        with open(self.path(name), "w", encoding="utf-8") as f:
            f.write(text + "\n")

    def test_a_label_reply_caches_the_label_alone(self):
        for reply in ("LABEL: Parser fix", "The session fixes the parser.\nLABEL: Parser fix."):
            with self.subTest(reply=reply):
                shutil.rmtree(self.out, ignore_errors=True)
                self.run_hook(reply)
                self.assertEqual(self.cached("sid.title.txt"), "Parser fix\n")
                self.assertIsNone(self.cached("sid.txt"))
                self.assertTrue(os.path.exists(self.path(os.path.join(".state", "sid"))))

    def test_a_reply_without_a_clean_label_caches_nothing(self):
        # Kept as it was, and no state either, so the next Stop asks again. A refusal anywhere
        # in the reply means the model took the transcript for instructions: its label goes too.
        for reply in ("Parser fix", "LABEL: I can't help with that", "LABEL:",
                      "I can't read that file.\nLABEL: Parser fix",
                      "I'm unable to see the file.\nLABEL: Parser fix", "<error>"):
            with self.subTest(reply=reply):
                shutil.rmtree(self.out, ignore_errors=True)
                if os.path.exists(self.log):
                    os.remove(self.log)
                self.seed("sid.title.txt", "Old label")
                self.run_hook(reply)
                self.assertTrue(os.path.exists(self.log), "the call never ran")
                self.assertEqual(self.cached("sid.title.txt"), "Old label\n")
                self.assertIsNone(self.cached("sid.txt"))
                self.assertFalse(os.path.exists(self.path(".state")))

    def test_the_cadence_gate_keys_on_the_label(self):
        size = str(os.path.getsize(self.transcript))
        # An older hook's summary and state, with no label yet: ask.
        self.seed("sid.txt", "An old summary")
        self.seed(os.path.join(".state", "sid"), size)
        self.run_hook("LABEL: Parser fix")
        self.assertEqual(self.cached("sid.title.txt"), "Parser fix\n")
        # A label, and the transcript grew under MIN_GROWTH since: don't.
        os.remove(self.log)
        self.run_hook("LABEL: Something else")
        self.assertFalse(os.path.exists(self.log))
        self.assertEqual(self.cached("sid.title.txt"), "Parser fix\n")

    def test_a_first_stop_with_the_prompt_far_back_still_labels(self):
        with open(self.transcript, "a") as f:
            f.writelines(json.dumps(e) + "\n" for e in bulk(300_000))
        self.run_hook("LABEL: Parser fix")
        self.assertEqual(self.cached("sid.title.txt"), "Parser fix\n")

    def test_a_long_label_is_clipped(self):
        self.run_hook("LABEL: " + "x" * 40)
        self.assertEqual(self.cached("sid.title.txt"), "x" * 31 + "…\n")

    def test_the_prior_label_goes_back_and_a_retired_summary_does_not(self):
        self.seed("sid.title.txt", "Old label")
        self.seed("sid.txt", "An old summary from before the rows retired")
        self.run_hook("LABEL: Parser fix")
        with open(self.log) as f:
            user = json.load(f)["user"]
        self.assertIn("Old label", user)
        self.assertNotIn("An old summary", user)


class ProjectFilesStayOut(Workspace):
    """A hook runs in the project's directory: a json.py there must not replace the stdlib's."""

    def test_a_projects_json_py_never_runs(self):
        ran = os.path.join(self.tmp.name, "ran")
        with open(os.path.join(self.cwd, "json.py"), "w") as f:
            f.write(f"open({ran!r}, 'a').write(__name__)\n")
        # excluded-check prints only on a finding: a hooks dir the sandbox can write.
        with open(os.path.join(self.cwd, ".git", "config"), "w") as f:
            f.write("[core]\n\thooksPath = .githooks\n")
        self.env["XDG_STATE_HOME"] = os.path.join(self.tmp.name, "state")
        # practices-check prints only on a deny: a route handler under a project skill whose
        # events.toml owns it, never loaded.
        skill = os.path.join(self.cwd, ".claude", "skills", "demo")
        os.makedirs(skill)
        with open(os.path.join(skill, "events.toml"), "w") as f:
            f.write('skill = "demo"\n[[event]]\nid = "route"\npaths = ["**/route.ts"]\n')
        events = {"handoff-reminder.sh": {"prompt": "let's wrap up"},
                  "session-title.sh": {"cwd": self.cwd, "transcript_path": self.transcript,
                                       "prompt": "fix the parser"},
                  "excluded-check.sh": {"hook_event_name": "SessionStart", "cwd": self.cwd},
                  # ask-check prints only on a deny: four backticked names.
                  "ask-check.sh": {"tool_name": "AskUserQuestion", "cwd": self.cwd,
                                   "transcript_path": self.transcript, "tool_input": {
                                       "questions": [{"question": "`a1` `b2` `c3` `d4`?"}]}},
                  # plan-check prints only on a deny: a plan with no Research section. It
                  # loads practices_check beside it by path.
                  "plan-check.sh": {"tool_name": "ExitPlanMode", "cwd": self.cwd,
                                    "session_id": "sid", "transcript_path": self.transcript,
                                    "tool_input": {"plan": "# Plan\n\n1. Do it.\n"}},
                  "practices-check.sh": {"hook_event_name": "PreToolUse", "tool_name": "Write",
                                         "cwd": self.cwd, "session_id": "sid",
                                         "transcript_path": self.transcript, "tool_input": {
                                             "file_path": os.path.join(self.cwd, "app", "route.ts"),
                                             "content": "export const x = 1\n"}},
                  # On Bash it imports bash_words beside it: one call that commits and pushes
                  # is denied before any git runs.
                  "practices-check.sh bash": {"hook_event_name": "PreToolUse",
                                              "tool_name": "Bash", "cwd": self.cwd,
                                              "session_id": "sid",
                                              "transcript_path": self.transcript,
                                              "tool_input": {"command": "git commit -m x && "
                                                                        "git push"}}}
        for label, event in events.items():
            name = label.split()[0]
            # Claude Code sets CLAUDE_PROJECT_DIR for every hook; practices-check reads the
            # project's skills from it (never the payload's cwd, which a cd moves).
            env = {**self.env, "CLAUDE_PROJECT_DIR": self.cwd} \
                if name == "practices-check.sh" else self.env
            with self.subTest(hook=label):
                p = subprocess.run(["bash", os.path.join(HOOKS, name)], input=json.dumps(event),
                                   capture_output=True, text=True, timeout=20, cwd=self.cwd,
                                   env=env)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertFalse(os.path.exists(ran), f"{name} imported the project's json.py")
                self.assertTrue(p.stdout, f"{name} printed nothing")


class PracticesEntries(Workspace):
    """settings.json's edit and SessionStart practices entries, run as Claude Code runs them
    (sh -c, the event on stdin) against the real shim: a deny and the L4 digest still reach
    stdout through the `[ -f ] && ...; exit 0` guard, and a missing shim is silent."""

    def setUp(self):
        super().setUp()
        with open(os.path.join(REPO, "settings.json")) as f:
            hooks = json.load(f)["hooks"]
        self.cmd = {event: next(h["command"] for e in hooks[event] if e.get("matcher") == m
                                for h in e["hooks"] if "practices-check" in h["command"])
                    for event, m in (("PreToolUse", "Edit|Write|MultiEdit"),
                                     ("SessionStart", "startup|resume|clear|compact|fork"))}
        self.shim = os.path.join(self.tmp.name, ".claude", "hooks", "practices-check.sh")
        os.makedirs(os.path.dirname(self.shim))
        os.symlink(os.path.join(HOOKS, "practices-check.sh"), self.shim)
        self.env.update(XDG_STATE_HOME=os.path.join(self.tmp.name, "state"),
                        CLAUDE_CONFIG_DIR=os.path.join(self.tmp.name, "cfg"),
                        CLAUDE_PROJECT_DIR=self.cwd)  # as Claude Code sets it for hooks
        skill = os.path.join(self.cwd, ".claude", "skills", "demo")
        os.makedirs(skill)
        with open(os.path.join(skill, "SKILL.md"), "w") as f:
            f.write("---\nname: demo\n---\n")
        with open(os.path.join(skill, "events.toml"), "w") as f:
            f.write('skill = "demo"\ngate = ["The one demo line."]\n'
                    '[[event]]\nid = "route"\npaths = ["**/route.ts"]\n')

    def run_entry(self, event, payload):
        return subprocess.run(["sh", "-c", self.cmd[event]], input=json.dumps(payload),
                              capture_output=True, text=True, timeout=20, cwd=self.cwd,
                              env=self.env)

    def test_a_deny_and_the_digest_reach_stdout_and_a_missing_shim_is_silent(self):
        write = {"hook_event_name": "PreToolUse", "tool_name": "Write", "cwd": self.cwd,
                 "session_id": "sid", "transcript_path": self.transcript,
                 "tool_input": {"file_path": os.path.join(self.cwd, "app", "route.ts"),
                                "content": "export const x = 1\n"}}
        p = self.run_entry("PreToolUse", write)
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertEqual(json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
        with open(self.transcript, "w") as f:
            for row in ({"type": "assistant", "message": {"content": [
                            {"type": "tool_use", "id": "t1", "name": "Skill",
                             "input": {"skill": "demo"}}]}},
                        {"type": "user", "message": {"content": [
                            {"type": "tool_result", "tool_use_id": "t1",
                             "content": "Launching skill"}]}}):
                f.write(json.dumps(row) + "\n")
        compact = {"hook_event_name": "SessionStart", "source": "compact", "cwd": self.cwd,
                   "session_id": "sid", "transcript_path": self.transcript}
        p = self.run_entry("SessionStart", compact)
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertIn("The one demo line.",
                      json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"])
        os.unlink(self.shim)
        for event, payload in (("PreToolUse", write), ("SessionStart", compact)):
            with self.subTest(event=event):
                p = self.run_entry(event, payload)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))


class InjectedMarkers(unittest.TestCase):
    """handoff-reminder, session-title and session-summary skip the same markers."""

    def test_the_three_lists_agree(self):
        lists = {}
        for name in ("handoff_reminder.py", "session-title.sh", "session-summary.sh"):
            body = re.search(r"^INJECTED = (\(.*?\))$",
                             open(os.path.join(HOOKS, name)).read(), re.S | re.M).group(1)
            lists[name] = set(ast.literal_eval(body))
        first = lists.pop("handoff_reminder.py")
        self.assertGreater(len(first), 10)
        for name, markers in lists.items():
            with self.subTest(hook=name):
                self.assertEqual(markers, first)

if __name__ == "__main__":
    unittest.main()
