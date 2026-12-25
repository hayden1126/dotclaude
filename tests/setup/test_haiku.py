"""hooks/haiku.py (the Haiku call the Stop hooks share) and hooks/wants_input.py (the tab glyph's
"does this reply want Hayden?"). urlopen is mocked: nothing here reaches the network, and HOME
points at an empty dir so the real credentials file is never read (stdlib only)."""
import importlib.util
import http.client
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOKS = os.path.join(REPO, "hooks")


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HOOKS, name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


wants_input = load("wants_input")   # imports haiku from HOOKS; share that module
haiku = sys.modules["haiku"]


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def reply(text, stop_reason="end_turn"):
    return Response(json.dumps({"content": [{"type": "text", "text": text}],
                                "stop_reason": stop_reason}).encode())


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = os.path.join(self.tmp.name, "home")
        self.cfg = os.path.join(self.tmp.name, "cfg")
        os.makedirs(os.path.join(self.cfg, "projects", "slug"))
        os.makedirs(self.home)
        env = mock.patch.dict(os.environ, {"HOME": self.home}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CLAUDE_CONFIG_DIR", None)
        self.transcript = os.path.join(self.cfg, "projects", "slug", "sid.jsonl")

    def token(self, value="sk-ant-oat01-test", where=None):
        with open(os.path.join(where or self.cfg, ".credentials.json"), "w") as f:
            json.dump({"claudeAiOauth": {"accessToken": value}}, f)

    def urlopen(self, *results):
        """Patch urlopen to return or raise each result in turn; the requests land in calls."""
        self.calls = []
        results = list(results)

        def fake(req, timeout=None):
            self.calls.append((req, timeout))
            r = results.pop(0)
            if isinstance(r, BaseException):
                raise r
            return r
        p = mock.patch.object(haiku.urllib.request, "urlopen", side_effect=fake)
        p.start()
        self.addCleanup(p.stop)


class Haiku(Base):
    def test_the_config_dir_comes_from_the_transcripts_path(self):
        self.assertEqual(haiku.config_dir(self.transcript), self.cfg)
        self.assertEqual(haiku.config_dir("/elsewhere/x.jsonl"),
                         os.path.join(self.home, ".claude"))
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "/c"}):
            self.assertEqual(haiku.config_dir(None), "/c")

    def test_the_token_comes_from_the_config_dir_then_home(self):
        self.assertEqual(haiku.oauth_token(self.cfg), "")
        os.makedirs(os.path.join(self.home, ".claude"))
        self.token("home-token", os.path.join(self.home, ".claude"))
        self.assertEqual(haiku.oauth_token(self.cfg), "home-token")
        self.token("cfg-token")
        self.assertEqual(haiku.oauth_token(self.cfg), "cfg-token")
        with open(os.path.join(self.cfg, ".credentials.json"), "w") as f:
            f.write("{not json")
        self.assertEqual(haiku.oauth_token(self.cfg), "home-token")

    def test_a_file_or_reply_too_deep_for_json_is_a_bad_one(self):
        deep = "[" * 100000   # RecursionError in json, not ValueError
        os.makedirs(os.path.join(self.home, ".claude"))
        self.token("home-token", os.path.join(self.home, ".claude"))
        with open(os.path.join(self.cfg, ".credentials.json"), "w") as f:
            f.write(deep)
        self.assertEqual(haiku.oauth_token(self.cfg), "home-token")
        self.urlopen(Response(deep.encode()))
        with self.assertRaises(haiku.HaikuError) as e:
            haiku.ask("s", "u", model="m", max_tokens=1, timeout=1, cfg=self.cfg)
        self.assertEqual(e.exception.reason, "bad-response")

    def test_a_call_sends_the_token_and_the_fields(self):
        self.token()
        self.urlopen(reply("hello"))
        self.assertEqual(haiku.ask("sys", "usr", model="m", max_tokens=9, timeout=3,
                                   cfg=self.cfg, temperature=0), "hello")
        ((req, timeout),) = self.calls
        self.assertEqual(timeout, 3)
        self.assertEqual(req.full_url, haiku.API_URL)
        self.assertEqual(req.get_header("Authorization"), "Bearer sk-ant-oat01-test")
        self.assertEqual(req.get_header("Anthropic-beta"), "oauth-2025-04-20")
        self.assertEqual(json.loads(req.data), {
            "model": "m", "max_tokens": 9, "system": "sys", "temperature": 0,
            "messages": [{"role": "user", "content": "usr"}]})

    def test_every_failure_is_a_haiku_error_with_a_reason(self):
        self.token()
        cases = [
            (urllib.error.HTTPError(haiku.API_URL, 429, "", {}, io.BytesIO(b"")), "http-429"),
            (urllib.error.URLError(socket.timeout("timed out")), "timeout"),
            (socket.timeout("timed out"), "timeout"),
            (urllib.error.URLError(ConnectionRefusedError()), "network"),
            (ConnectionResetError(), "network"),
            (http.client.IncompleteRead(b"{"), "network"),   # the body cut short
            (http.client.RemoteDisconnected("closed"), "network"),
            (Response(b"{not json"), "bad-response"),
            (Response(b'{"content": "x"}'), "bad-response"),
            (reply("", stop_reason="refusal"), "refusal"),
        ]
        for result, reason in cases:
            with self.subTest(reason=reason, result=type(result).__name__):
                self.urlopen(result)
                with self.assertRaises(haiku.HaikuError) as e:
                    haiku.ask("s", "u", model="m", max_tokens=1, timeout=1, cfg=self.cfg)
                self.assertEqual(e.exception.reason, reason)

    def test_no_token_means_no_request(self):
        self.urlopen()
        with self.assertRaises(haiku.HaikuError) as e:
            haiku.ask("s", "u", model="m", max_tokens=1, timeout=1, cfg=self.cfg)
        self.assertEqual(e.exception.reason, "no-token")
        self.assertEqual(self.calls, [])


class WantsInput(Base):
    def event(self, message):
        return {"session_id": "sid", "transcript_path": self.transcript,
                "last_assistant_message": message}

    def test_the_answer_is_read_from_its_first_word(self):
        self.token()
        for text, want in (("YES", ("yes", "haiku")), ("no.", ("no", "haiku")),
                           ("Yes\n\nThe message asks", ("yes", "haiku")),
                           ("**NO**", ("no", "haiku")),
                           ("Maybe", ("error", "bad-answer")), ("", ("error", "bad-answer"))):
            with self.subTest(text=text):
                self.urlopen(reply(text))
                self.assertEqual(wants_input.classify(self.event("Shall I push?")), want)

    def test_the_request_is_the_replay_tested_one(self):
        # The replay of 227 real replies ran the shipped prompt on Haiku 4.5 at temperature 0
        # with the reply's last 2,000 characters; Haiku 5.5 answers 429 to this token.
        self.token()
        self.urlopen(reply("NO"))
        wants_input.classify(self.event("x" * 2500 + "Add this line to settings.json."))
        body = json.loads(self.calls[0][0].data)
        self.assertEqual((body["model"], body["temperature"], body["max_tokens"]),
                         ("claude-haiku-4-5", 0, 16))
        self.assertNotIn("thinking", body)
        self.assertEqual(body["system"], wants_input.SYSTEM)
        content = body["messages"][0]["content"]
        self.assertTrue(content.startswith("<message>\n" + chr(0x2026)), content[:20])
        self.assertTrue(content.endswith("Add this line to settings.json.\n</message>"))
        self.assertEqual(len(content), len("<message>\n\n</message>") + 1 + 2000)

    def test_the_prompt_and_its_source_are_ascii(self):
        self.assertTrue(wants_input.SYSTEM.isascii())
        with open(os.path.join(HOOKS, "wants_input.py"), "rb") as f:
            self.assertTrue(f.read().isascii())

    def test_an_empty_reply_is_no_without_a_call(self):
        self.urlopen()
        for message in ("", "   \n", None, 7):
            self.assertEqual(wants_input.classify(self.event(message)), ("no", "empty"))
        self.assertEqual(wants_input.classify(None), ("no", "empty"))
        self.assertEqual(self.calls, [])

    # The wait lines are read in code first (the brief: the false green of 2026-11-30, replies
    # ending "Waiting on the lead: ..."). Each case here decides with no request.
    def no_call(self, message):
        self.urlopen()
        got = wants_input.classify(self.event(message))
        self.assertEqual(self.calls, [], message)
        return got

    def test_a_waiting_on_you_list_is_yes_without_haiku(self):
        for message in (
                "Done.\n\n**Waiting on you:**\n- Approve the push in this window.",
                "Done.\n\nWaiting on you:\n- Approve the push.",
                "Done.\n\nWaiting on Hayden: the merge approval.",
                "Done.\n\n**Waiting on you:** pick A or B.",
                "Done.\n\nWaiting on you: T7",  # by its number on the Tray (docs/tray.md)
                "Done.\n\n**Waiting on you:** T7, T9",
                "## Push\n**Waiting on you:** approve the push.\n\nWaiting on the lead: the go."
                "\n\n**Waiting on you:**\n- Approve the push.",
                "Restored.\n\n**Waiting on you:**\n```\n! git restore x\n```",
                # A fence left open quotes nothing: a stray opener can't hide the list.
                "Run:\n```\nmake\n\n**Waiting on you:**\n- approve",
                # A fence whose info string reads as a wait line (review round 1).
                "```Waiting on you\nexample\n```\n\n**Waiting on you:**\n- approve\n\n"
                "```\ncode\n```"):
            with self.subTest(message=message):
                self.assertEqual(self.no_call(message), ("yes", "wait-you"))

    def test_only_someone_elses_wait_is_no_without_haiku(self):
        for message in (
                "Queued.\n\nWaiting on the lead: the go-ahead for X.",
                "Queued.\n\nWaiting on the lead: the go for X, then for Y.\n",
                "Waiting on lane api-docs: its merge of #12.",
                "Waiting on the lead:\n- the go for X\n- the go for Y\n",
                "Waiting on the lead: A.\nWaiting on lane x: B.",
                "Once the numbers are in, I'll bring you the choice.\n\n"
                "Waiting on the lead: the exact GO text.",
                "Queued.\r\n\r\nWaiting on the lead: the go.\r\n",
                "Waiting on the lead:\r\n- the go for X\r\n",
                "**Waiting on the lead:**\r\n\r\n- the go\r\n",
                "Waiting on the lead (1307): the reinstall after #182.",
                "Waiting on the hardening lane: its suite run.",
                "Checked `a?b`.\n```\nfoo?\n```\nWaiting on the lead: the go.",
                "**Waiting on the lead:** the merge slot for #658."):
            with self.subTest(message=message):
                self.assertEqual(self.no_call(message), ("no", "wait-other"))

    def test_a_quoted_or_code_hayden_head_does_not_count(self):
        for wrapped in ("> Waiting on you: approve.",
                        "```\nWaiting on you: approve.\n```",
                        "~~~\n**Waiting on you:**\n- approve\n~~~",
                        "`Waiting on you:` is the line lanes end with.",
                        "``Waiting on you:`` is the line lanes end with."):
            with self.subTest(wrapped=wrapped):
                self.assertEqual(
                    self.no_call("Example:\n" + wrapped + "\n\nWaiting on the lead: the go."),
                    ("no", "wait-other"))
                self.token()
                self.urlopen(reply("YES"))
                self.assertEqual(wants_input.classify(self.event("Example:\n" + wrapped)),
                                 ("yes", "haiku"))
                self.assertEqual(len(self.calls), 1)

    def test_an_unsure_wait_goes_to_haiku(self):
        self.token()
        for message in (
                "Shall I push?",
                "Waiting for your OK: the push.",
                "Waiting on your call: A or B.",
                "Waiting on the lead and you: the order.",
                "Waiting on the lead: the go.\n\nShall I push meanwhile?",
                "Waiting on the lead: the go.\n\n```\ncmd\n```",
                "Waiting on the lead for the go.",
                "Waiting on you\n",
                "Waiting for Hayden's go: the push.",
                # A who naming no party (review round 1): approval, a decision, nobody, the user.
                "Committed.\n\nWaiting for approval: push glyph-wait to origin.",
                "Waiting on a decision: A (rewrite) or B (patch).",
                "Waiting on: your OK to push.",
                "Waiting on the user: the merge.",
                # An ask after the wait line or in its what.
                "Waiting on the lead: the merge slot.\n\n- Can you approve X meanwhile?",
                "Waiting on the lead:\n- the go for X\n- your OK on Y",
                "Waiting on the lead: the slot.\n\n- deploy the fix meanwhile",
                "Waiting on the lead: the go, then I bring you the push question.",
                "Waiting on the lead: is the slot free?",
                # A wait line a fence FENCE misses (indented under a list item) may hold.
                "1. Add to CLAUDE.md:\n\n    ```\n    **Waiting on you:**\n    - approve\n"
                "    ```\n\nWaiting on the lead: the go.",
                # Review round 2: an ask word beside a party noun, a bulleted wait line, a
                # bullet after a wait line that has its what.
                "Committed.\n\nWaiting for approval to run the tests: pytest tests/setup",
                "Waiting on merge approval: PR #193 is ready.",
                "Waiting on a decision about the rebase: A or B.",
                "Status:\n- Waiting on the lead: the merge slot.\n- Approve the push to origin.",
                "Waiting on the lead: the slot.\n- Approve the push to origin.",
                "## Waiting on the lead: the slot.",
                "Waiting on the Sapphire lead and the WSL restart: the next session.",
                # Review round 3: an ask under or between earlier wait lines; an activity noun
                # for a step only Hayden does.
                "Waiting on the lead:\n- the merge slot\n- whether you want the rebase first?"
                "\n\nWaiting on job b87: the trial.",
                "Waiting on the lead: the go.\n\nShall I push meanwhile?\n\n"
                "Waiting on lane x: its rebase.",
                "Waiting on the lead: the go.\n\nPush it once it lands.\n\n"
                "Waiting on lane x: its rebase.",
                "Waiting on the lead:\n- the go\n\n- reload tmux",
                "Handoff written.\n\nWaiting on a new session: start it with /pass here.",
                "Waiting on the manual tests: reload tmux with prefix+r and check the glyph.",
                # Review round 4: wider parties (activities, processes, reviewers) are
                # Haiku's, and so is a what of more than one sentence.
                "Done.\n\nWaiting on the manual test run: reload tmux and check the glyph.",
                "Waiting on the deploy workflow: approve the production environment.",
                "Waiting on the lead: the go. Meanwhile approve the push in this window.",
                "Pushed.\n\nWaiting on the reviewer: round 2.",
                "Running.\n\n**Waiting on the run:** the suite, about 14 minutes.",
                "Waiting for CI: run 4.",
                "Waiting on job b87: the trial over 11 test dirs.",
                "Waiting on the S1 Explore agent: its report.",
                "Waiting on `lane trial` (buvwe0csh): the run.",
                # Review round 5: a what opening with a word naming Hayden; prose after a
                # code-span wait head; a "nothing" item with more words.
                "Waiting on the lead: your OK to push.",
                "Waiting on lane x: Hayden to approve the push.",
                "Waiting on the lead: the merge slot.\n\n`Waiting on you` lists now paint "
                "green: reload tmux with prefix+r and check a lane tab.",
                "Done.\n\n**Waiting on you:** nothing right now.",
                # Review round 6: a question before the wait line; a lane command as the who.
                "Should I also drop the old flag?\n\nWaiting on the lead: the merge slot for #12.",
                "Waiting on `lane trial`: the run, then reload tmux and check the glyph.",
                "Waiting on lane trial: the run.",
                # Review round 7: a parenthesis that isn't an id; a lane command.
                "Waiting on the lead (run `./setup.sh` here first): the merge.",
                "Waiting on the lead (then reload tmux and check the glyph): the merge.",
                "Waiting on lane serve: the dev server on its port.",
                # Review round 2 (branch fix/wait-glyph): fences that don't pair up soundly
                # may hide a question before the lead's line.
                "Fixed:\n```\nx = 1\n\nShall I push?\n\nWaiting on the lead: the merge slot.",
                # Review round 3: a fence opened as a wait line is blanked in the read, which
                # must not shift which later lines count as code.
                "```Waiting on x\ncode\n```\nShall I push?\n```\nmore\n```\n\n"
                "Waiting on the lead: the go.",
                "Done.\n\n**Waiting on you:** nothing.",
                "Done.\n\nWaiting on you:\n- None"):
            with self.subTest(message=message):
                self.urlopen(reply("NO"))
                self.assertEqual(wants_input.classify(self.event(message)), ("no", "haiku"))
                self.assertEqual(len(self.calls), 1)

    def test_a_lead_wait_code_leaves_alone_reaches_the_prompt_that_names_the_sessions(self):
        # The live false greens of 2026-12-01: a lead's what of two sentences, and a reviewer
        # and the lead on one line with no colon. The code read stays narrow (review rounds
        # 1-7), so Haiku decides, with a prompt that says the lead and lanes are AI sessions.
        self.token()
        for message in (
                "Tests green.\n\nWaiting on the lead: \"GO probe-x\", after lane alpha's timed "
                "run ends. CI on 1a2b3c4d is running too.",
                "Fixes committed.\n\nWaiting on the reviewer (04606f21, cc45d66f) and the lead "
                "(the exact lock command lines)."):
            with self.subTest(message=message):
                self.urlopen(reply("NO"))
                self.assertEqual(wants_input.classify(self.event(message)), ("no", "haiku"))
                system = json.loads(self.calls[0][0].data)["system"]
                self.assertIn("are other AI sessions working beside this one, not the user",
                              system)

    def test_the_user_name_is_one_constant_for_the_prompt_and_the_code(self):
        # Without the name Haiku read "Waiting for Hayden's go" as another party's wait
        # (replay, 2026-12-01); an adapted setup changes USER_NAME alone in this file.
        name = wants_input.USER_NAME
        self.assertIn("The user is %s." % name, wants_input.SYSTEM)
        for text in (name, name.upper(), name + "'s go", "_" + name + "_"):
            self.assertTrue(wants_input.HAYDEN_WORD.search(text), text)
        self.assertFalse(wants_input.HAYDEN_WORD.search(name + "s"))
        with open(os.path.join(HOOKS, "wants_input.py")) as f:
            self.assertEqual(f.read().count('"%s"' % name), 1)

    def test_a_prompt_passed_in_replaces_the_shipped_one(self):
        # replay_ring passes the old prompt per call; swapping the module's SYSTEM raced
        # across its threads (review round 2).
        self.token()
        self.urlopen(reply("NO"))
        wants_input.classify(self.event("Shall I push?"), "OLD")
        self.assertEqual(json.loads(self.calls[0][0].data)["system"], "OLD")

    def test_a_failed_read_in_code_still_asks_haiku(self):
        self.token()
        self.urlopen(reply("YES"))
        with mock.patch.object(wants_input, "code_verdict", side_effect=RuntimeError):
            got = wants_input.classify(self.event("Waiting on the lead: the go."))
        self.assertEqual(got, ("yes", "haiku"))
        self.assertEqual(len(self.calls), 1)

    def test_a_failed_import_of_the_parser_still_asks_haiku(self):
        self.token()
        self.urlopen(reply("NO"))
        with mock.patch.dict(sys.modules, {"stop_check": None}):  # import raises ImportError
            got = wants_input.classify(self.event("Waiting on the lead: the go."))
        self.assertEqual(got, ("no", "haiku"))
        self.assertEqual(len(self.calls), 1)

    def test_the_script_decides_a_wait_list_with_no_token(self):
        # Run as installed too: a symlink in another dir (~/.claude/hooks), where the parser's
        # imports must still resolve beside the real file.
        link = os.path.join(self.tmp.name, "wants_input.py")
        os.symlink(os.path.join(HOOKS, "wants_input.py"), link)
        env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
        for script in (os.path.join(HOOKS, "wants_input.py"), link):
            for message, want in (("Waiting on the lead: the go.", ["no", "wait-other"]),
                                  ("**Waiting on you:**\n- push", ["yes", "wait-you"])):
                p = subprocess.run([sys.executable, "-I", script],
                                   input=json.dumps(self.event(message)), capture_output=True,
                                   text=True, timeout=20, env=env, cwd=self.tmp.name)
                self.assertEqual(p.stdout.split()[:2], want, p.stderr)

    def test_a_failed_call_is_an_error_with_its_reason(self):
        self.assertEqual(wants_input.classify(self.event("Shall I push?")),
                         ("error", "no-token"))

    def test_the_script_prints_one_line_of_three_fields(self):
        # No token under this HOME, so the call fails fast with no request.
        env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
        p = subprocess.run([sys.executable, "-I", os.path.join(HOOKS, "wants_input.py")],
                           input=json.dumps(self.event("Shall I push?")), capture_output=True,
                           text=True, timeout=20, env=env)
        self.assertEqual(p.returncode, 0, p.stderr)
        verdict, reason, ms = p.stdout.split()
        self.assertEqual((verdict, reason), ("error", "no-token"))
        self.assertTrue(ms.isdigit())
        p = subprocess.run([sys.executable, "-I", os.path.join(HOOKS, "wants_input.py")],
                           input="{garbage", capture_output=True, text=True, timeout=20, env=env)
        self.assertEqual(p.stdout.split()[:2], ["no", "empty"])


if __name__ == "__main__":
    unittest.main()
