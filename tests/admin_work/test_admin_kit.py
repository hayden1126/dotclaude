"""admin-kit and the starter script, on invented tools. No real tool, key or network."""
import ast
import base64
import hashlib
import json
import os
import pty
import runpy
import select
import subprocess
import sys
import time
import unittest
from unittest import mock

from kit_common import FAKES, JOB, Workdir, kit
from test_careless_jobs import BREAKS

START, END = b"\x1b[200~", b"\x1b[201~"  # how a terminal marks a paste, when asked to


class Starter(Workdir):
    def test_it_holds_in_every_run(self):
        results = kit.try_script(JOB, FAKES)
        self.assertEqual([(name, found) for name, _, found in results if found], [])
        names = " / ".join(name for name, _, _ in results)
        for kind in ('a normal run', 'a second run', 'a "no"', "Enters that came", "at the question",
                     "wrong word", "Ctrl+C before change", "Ctrl+C after change",
                     "Ctrl+C after start", "Ctrl+C after retire", "refused, check",
                     "refused, change", "refused, prove", "refused, retire", "refused, cleanup",
                     "nonsense from start", "nonsense from read-back",
                     "nonsense from prove", "the old answer from read-back", "the old answer from prove"):
            self.assertIn(kind, names)

    def test_a_key_pasted_by_hand_stays_hidden(self):
        ask = ('made.append(job.run(["keyshop", "create", NEW], key=True))',
               'made.append(job.ask_key("the new key"))')
        app = ('proofs=[lambda: job.run(["deployer", "send-test"]).strip() == "sent with " + NEW]',
               "proofs=[]")
        # The invented app only knows the key keyshop hands out, so take its check out too.
        use = ('return job.run(["deployer", "which-key"]).strip() == NEW',
               'return bool(made) or None is not job.run(["safebox", "read", VAULT, NEW], key=True, '
               'absent="no such item")')
        results = kit.try_script(self.job(ask, app, use), FAKES, shape=False)
        normal = results[0][1]
        self.assertIn("Paste the new key (hidden)", normal.output)
        self.assertEqual(normal.leaks, [])
        self.assertTrue(normal.done, normal.output)
        self.assertIn("isn't proven to work, so the old one stays on", normal.output)
        self.assertRegex(normal.output, r"The old key may still work\. By \d{4}-\d\d-\d\d: delete")
        self.assertEqual(normal.phases("retire"), [])

        shown = ("hidden[3] &= ~(termios.ECHO | termios.ICANON)", "pass")
        results = kit.try_script(self.job(ask, app, use, shown), FAKES, shape=False)
        self.assertIn("a key reached output line", str(results[0][2]))

    def template(self):
        return runpy.run_path(str(JOB))

    def in_terminal(self, code, typed, wait=b"then Enter: ", pause=0.1):
        """Run code beside the template's names in a terminal of its own, and paste into it."""
        runner = self.dir / "runner.py"
        runner.write_text(f"import runpy\nglobals().update(runpy.run_path({str(JOB)!r}))\n{code}\n")
        pid, fd = pty.fork()
        if pid == 0:
            os.execv(sys.executable, [sys.executable, "-B", str(runner)])
        out, sent = b"", False
        while select.select([fd], [], [], 15)[0]:
            try:
                data = os.read(fd, 65536)
            except OSError:
                break
            if not data:
                break
            out += data
            if not sent and wait in out:
                sent = True
                for part in typed:
                    os.write(fd, part)
                    time.sleep(pause)
        os.close(fd)
        os.waitpid(pid, 0)
        return out.decode()

    def test_a_key_of_several_lines_or_a_very_long_one_arrives_whole_and_unseen(self):
        for lines in ([START, b"-----BEGIN KEY-----\n", b"secondsecretline\n",
                       b"-----END KEY-----\n", END + b"\n"],
                      [b"x" * 3000, b"y" * 3000 + b"\n"]):
            with self.subTest(len(lines)):
                # Several lines keep their last newline.
                key = b"".join(lines).replace(START, b"").replace(END + b"\n", b"")
                digest = hashlib.sha256(key if len(key.splitlines()) > 1 else key.strip()).hexdigest()
                out = self.in_terminal('import hashlib; print(hashlib.sha256('
                                       'Job().ask_key("it").encode()).hexdigest())', lines)
                self.assertIn(digest, out)
                self.assertNotIn("secondsecret", out)
                self.assertNotIn("xxxx", out)

    def test_a_paste_that_stalls_is_never_shown_or_cut_short(self):
        # The code goes on for a while after the prompt, so a line that comes late would show.
        code = ('import hashlib, time\n'
                'try: print("KEPT", hashlib.sha256(Job().ask_key("it").encode()).hexdigest())\n'
                'except Stop as stop: print(stop)\n'
                'time.sleep(2)')
        key = b"first-line-of-it\nsecondsecretline\n"
        kept = "KEPT " + hashlib.sha256(key).hexdigest()
        for name, typed, says in (
                ("after a line", [START + key[:17], key[17:] + END + b"\n"], kept),
                ("before the last mark", [START + key, END + b"\n"], kept),
                ("in a terminal without marks", [b"line one\nline two\n", key[17:]],
                 "can't show where several lines end")):
            with self.subTest(name):
                out = self.in_terminal(code, typed, pause=1.5)
                self.assertIn(says, out)
                self.assertNotIn("secondsecret", out)
                self.assertNotIn("201~", out)

    def test_an_empty_enter_does_not_end_the_hidden_prompt(self):
        out = self.in_terminal('import time; print("KEPT", Job().ask_key("it") == "rightright"); '
                               'time.sleep(2)', [b"\n", b"rightright\n"], pause=1.5)
        self.assertIn("KEPT True", out)
        self.assertNotIn("rightright", out)

    def test_ctrl_z_does_not_suspend_the_hidden_prompt(self):
        # Only a job with a parent in its own session can be suspended, as one started by a shell.
        out = self.in_terminal(
            "signal.signal(signal.SIGTTOU, signal.SIG_IGN)\n"
            "child = os.fork()\n"
            "if not child:\n"
            "    os.setpgid(0, 0); os.tcsetpgrp(0, os.getpid())\n"
            "    print('KEPT', Job().ask_key('it') == 'rightright',\n"
            "          signal.getsignal(signal.SIGTSTP) == signal.SIG_DFL, flush=True); os._exit(0)\n"
            "if os.WIFSTOPPED(os.waitpid(child, os.WUNTRACED)[1]):\n"
            "    print('SUSPENDED'); os.kill(child, signal.SIGKILL)", [b"\x1a", b"rightright\n"])
        self.assertNotIn("SUSPENDED", out)
        self.assertIn("KEPT True True", out)

    def test_the_terminal_marks_pastes_only_while_a_key_is_asked_for(self):
        out = self.in_terminal('Job().ask_key("it"); print("next")', [b"rightright\n"])
        self.assertIn("\x1b[?2004hPaste it", out)
        self.assertIn("\x1b[?2004l", out.partition("then Enter: ")[2].partition("next")[0])

    def test_a_key_press_or_a_second_paste_beside_the_key_is_refused(self):
        paste = START + b"rightright" + END
        for typed in (b"wrongwrong\x15rightright\n", b"rightrighx\x7ft\n", b"rightright\x04\n",
                      paste + paste + b"\n", b"y" + paste + b"\n", paste + b"y\n"):
            with self.subTest(typed):
                out = self.in_terminal('try: print("KEPT", Job().ask_key("it"))\n'
                                       'except Stop as stop: print(stop)', [typed])
                self.assertIn("a key press or a second paste beside the key", out)
                self.assertNotIn("KEPT", out)
        out = self.in_terminal('print(Job().ask_key("it") == "rightright")',
                               [paste + b"\n"])
        self.assertIn("True", out)

    ECHO = "print('echo', bool(termios.tcgetattr(0)[3] & termios.ECHO))"

    def test_the_echo_is_back_after_a_hidden_prompt_and_after_a_stopped_sign_in(self):
        out = self.in_terminal(f'Job().ask_key("it")\n{self.ECHO}', [b"rightright\n"])
        self.assertIn("echo True", out)
        self.tool("import termios; t = termios.tcgetattr(0); t[3] &= ~termios.ECHO; "
                  "termios.tcsetattr(0, 0, t); print('no echo now', flush=True); time.sleep(20)")
        out = self.in_terminal('def stop(*_): raise Interrupted\nsignal.signal(signal.SIGINT, stop)\n'
                               f'try: Job().sign_in(["tool"])\nexcept Interrupted: {self.ECHO}',
                               [b"\x03"], wait=b"no echo now")
        self.assertIn("echo True", out)

    def test_the_temporary_folder_is_private_named_and_removed(self):
        job = self.template()["Job"]()
        path = job.folder()
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o700)
        self.assertIn(path, job._endings[0][0])
        self.assertTrue(job.clean_up())
        self.assertFalse(os.path.exists(path))

    def test_every_form_of_a_key_is_hidden_and_kept_off_command_lines(self):
        names = self.template()
        key = "k3y/With+odd=chars-0123456789"
        for before in ("", "a", "ab", "api:"):
            job = names["Job"]()
            job.remember_key(key)
            coded = base64.b64encode((before + key + ":x").encode()).decode()
            self.assertIn("[key]", job.hide(coded))
            with self.assertRaisesRegex(names["Stop"], "command line"):
                job.run(["curl", "-H", "Authorization: Basic " + coded])
        self.assertEqual(job.hide(json.dumps({"k": key})), '{"k": "[key]"}')

    def tool(self, body):
        """A Job whose PATH holds one tool, `tool`."""
        path = self.dir / "tool"
        path.write_text(f"#!{sys.executable}\nimport os, sys, time\n{body}\n")
        path.chmod(0o755)
        patcher = mock.patch.dict(os.environ, PATH=str(self.dir))
        patcher.start()
        self.addCleanup(patcher.stop)
        return self.template()

    def test_a_key_across_the_cut_of_a_long_error_is_hidden(self):
        key = "abcdefghijklmnopqrstuvwxyz0123456789"
        names = self.tool(f"sys.exit('KEY={key}' + 'x' * 280)")
        job = names["Job"]()
        job.remember_key(key)
        with self.assertRaises(names["Stop"]) as caught:
            job.run(["tool"])
        self.assertNotIn("456789", str(caught.exception))

    def test_a_wait_ends_when_it_is_true_and_gives_up_in_time(self):
        job = self.template()["Job"]()
        with mock.patch("time.sleep") as sleep:
            self.assertTrue(job.wait_for(iter([False, False, True]).__next__))
            self.assertEqual([c.args for c in sleep.call_args_list], [(5,), (5,)])
            sleep.reset_mock()
            tries = []
            self.assertFalse(job.wait_for(lambda: tries.append(1), 12))
            self.assertEqual([c.args for c in sleep.call_args_list], [(5,), (5,), (2,)])
            self.assertEqual(len(tries), 4)  # the last one after the last pause
            sleep.reset_mock()
            job.phase = "check"  # before the change: once, or the plan would come minutes late
            self.assertFalse(job.wait_for(lambda: False))
            self.assertEqual(sleep.call_count, 0)

    def test_a_tool_that_never_answers_is_given_up_on(self):
        names = self.tool("time.sleep(60)")
        with self.assertRaisesRegex(names["Stop"], "gave no answer in 1 seconds"):
            names["Job"]().run(["tool"], seconds=1)

    def test_a_sign_in_shows_its_link_while_it_waits(self):
        self.tool("print('open this link', flush=True); print('got', input())")
        out = self.in_terminal('Job().sign_in(["tool"])', [b"code\n"], wait=b"open this link")
        self.assertIn("got code", out)

    def test_an_error_nobody_caught_shows_only_its_kind(self):
        text = JOB.read_text().replace("    code = 1\n    try:\n", "    int('sekret-value')\n", 1)
        text = text[:text.index("        try:\n            code = work(job)")] + "main()\n"
        path = self.dir / "crash.py"
        path.write_text(text)
        done = subprocess.run([sys.executable, str(path)], capture_output=True, text=True, timeout=30)
        self.assertIn("Did not finish: ValueError.", done.stdout)
        self.assertNotIn("sekret", done.stdout + done.stderr)

    def test_the_line_of_an_error_is_the_scripts_own(self):
        names = self.template()
        try:
            names["json"].loads("no")
        except ValueError as error:
            self.assertEqual(names["reason"](error), "JSONDecodeError at line 0.")

    def test_a_script_that_only_lists_can_be_tried(self):
        text = JOB.read_text()
        head = text.index("def steps(job):")
        tail = text.index("def left_for_you(job):")
        path = self.dir / "list.py"
        path.write_text(text[:head] + "def steps(job):\n    return []\n\n\n"
                        "def old_key(job):\n    return None\n\n\n" + text[tail:])
        for lists in ("", '    job.say(job.run(["safebox", "account"], answer=False))\n'):
            path.write_text(path.read_text().replace("def steps(job):\n", "def steps(job):\n" + lists))
            self.assertEqual([p for _, _, found in kit.try_script(path, FAKES) for p in found], [])

    def test_it_refuses_a_claude_session_tmux_and_a_pipe(self):
        def said(env):
            base = {"PATH": "/usr/bin:/bin", "HOME": str(self.dir)}
            return subprocess.run([sys.executable, "-I", str(JOB)], env={**base, **env}, text=True,
                                  stdin=subprocess.DEVNULL, capture_output=True, timeout=30)

        for env, words in (({"CLAUDECODE": "1"}, "not through Claude"),
                           ({"TMUX": "/tmp/x,1,0"}, "outside tmux"), ({}, "Run this in a terminal")):
            with self.subTest(words):
                done = said(env)
                self.assertIn(words, done.stdout)
                self.assertEqual(done.returncode, 1)

    def test_it_runs_on_python_3_9_with_the_standard_library(self):
        tree = ast.parse(JOB.read_text(), feature_version=(3, 9))
        names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        self.assertLessEqual({n.partition(".")[0] for n in names}, set(sys.stdlib_module_names))


class Kit(Workdir):
    def test_a_changed_fixed_part_is_refused(self):
        path = self.job(("if not step.check():", "if False:"))
        done = self.kit("try", path, "--fakes", FAKES)
        self.assertEqual(done.returncode, 2)
        self.assertIn("fixed part differs", done.stderr)

    def test_going_round_job_run_is_refused(self):
        for bypass in ('subprocess.run(["keyshop", "login"])', 'os.system("keyshop login")',
                       'print("x")', 'open("key", "w")'):
            with self.subTest(bypass):
                done = self.kit("paste", self.job(('job.run(["keyshop", "login"])', bypass)),
                                "--untested", "a reason")
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertIn("use job.run and job.say", done.stderr)

    def test_what_python_3_9_cannot_read_is_refused(self):
        done = self.kit("paste", self.job(('job.run(["keyshop", "login"])',
                                           'match OLD:\n        case _: pass')), "--untested", "x")
        self.assertEqual(done.returncode, 2)
        self.assertIn("is no Python 3.9", done.stderr)

    def test_a_word_that_only_ends_like_a_refused_one_is_fine(self):
        kit.check_shape(JOB.read_text().replace("def left_for_you", "def fingerprint():\n    is_open()\n\n\ndef left_for_you"))

    def test_a_real_tool_is_out_of_reach(self):
        path = self.job(('job.run(["keyshop", "login"])', 'job.run(["ls"])'))
        done = self.kit("try", path, "--fakes", FAKES)
        self.assertEqual(done.returncode, 1)
        self.assertIn("ls isn't installed", done.stdout)

    def test_a_failing_script_gives_nothing_to_paste(self):
        path = self.job(('    job.at_end("sign out of keyshop", '
                         'lambda: job.run(["keyshop", "logout"]))\n', ""))
        done = self.kit("paste", path, "--fakes", FAKES)
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("it stayed signed in", done.stderr)

    def test_a_report_never_shows_a_made_up_key(self):
        for name, old, new, problem, run in BREAKS[:2]:
            with self.subTest(name):
                results = kit.try_script(self.job((old, new)), FAKES, shape=False, only=run)
                lines, held = kit.report(results)
                self.assertFalse(held)
                self.assertIn(problem, "\n".join(lines))
                self.assertIn("[made-up key]", "\n".join(lines))
                self.assertNotRegex("\n".join(lines), r"[\w-]{30,}")

    def test_an_untested_paste_says_so(self):
        done = self.kit("paste", JOB, "--untested", "no fake\nfor the bank")
        self.assertEqual(done.returncode, 0)
        self.assertTrue(done.stdout.startswith(
            ": 'Not tested, not even on fake tools: no fake for the bank'\n"))

    def test_the_fixed_part_leaves_room_for_the_job_under_the_copy_limit(self):
        slim = kit.slim(JOB.read_text())
        self.assertLess(len(slim) - slim.index(kit.FIXED), 9200)  # leaves about 2,400 for the job
        ast.parse(kit.slim(JOB.read_text()), feature_version=(3, 9))

    def test_try_needs_fakes(self):
        self.assertEqual(self.kit("try", JOB).returncode, 2)
        self.assertEqual(self.kit("try", JOB, "--untested", "x").returncode, 2)

    def test_what_a_paste_can_change_is_refused(self):
        for bad in ("x = 1\t# tab", "# caf\u00e9", "ADMIN_JOB_END"):
            with self.subTest(bad), self.assertRaises(kit.Refused):
                kit.paste_block(f"a = 1\n{bad}\nb = 2\n", "note")


class ReadsToTheEnd(Workdir):
    def test_what_a_script_says_just_before_it_ends_is_kept(self):
        # It ends after the kit saw nothing to read, and before the kit asks whether it has ended.
        main, side = os.openpty()
        self.addCleanup(os.close, main)

        class Script:
            left = [b"Left for you: the old key\n"]

            def poll(self):
                if self.left:
                    os.write(side, self.left.pop())
                    os.close(side)
                return 0

            def wait(self, seconds):
                return 0

        bench = kit.Bench.__new__(kit.Bench)
        bench.root = self.dir
        output, timed_out = bench.talk(Script(), main, "", True, False)
        self.assertEqual((output, timed_out), ("Left for you: the old key\n", False))


if __name__ == "__main__":
    unittest.main()
