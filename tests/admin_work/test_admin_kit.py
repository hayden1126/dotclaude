"""admin-kit and the starter script, on invented tools. No real tool, key or network."""
import ast
import subprocess
import sys
import unittest

from kit_common import FAKES, JOB, Workdir, kit
from test_breaks import BREAKS


class Starter(Workdir):
    def test_it_holds_in_every_run(self):
        results = kit.try_script(JOB, FAKES)
        self.assertEqual([(name, found) for name, _, found in results if found], [])
        names = " / ".join(name for name, _, _ in results)
        for kind in ('a normal run', 'a second run', 'a "no"', "Enters that came", "at the question",
                     "wrong word", "Ctrl+C during change", "Ctrl+C during retire", "refused, check",
                     "refused, change", "refused, prove", "refused, retire", "refused, cleanup",
                     "wrong answer, read-back", "wrong answer, prove"):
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
        self.assertRegex(normal.output, r"The old key still works\. By \d{4}-\d\d-\d\d: delete")
        self.assertEqual(normal.phases("retire"), [])

        shown = ("self.remember_key(getpass.getpass(", "self.remember_key(input(")
        results = kit.try_script(self.job(ask, app, use, shown), FAKES, shape=False)
        self.assertIn("a key reached output line", str(results[0][2]))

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
        self.assertLessEqual(names, set(sys.stdlib_module_names))


class Kit(Workdir):
    def test_a_changed_fixed_part_is_refused(self):
        path = self.job(("if not step.check():", "if False:"))
        done = self.kit("try", path, "--fakes", FAKES)
        self.assertEqual(done.returncode, 2)
        self.assertIn("fixed part differs", done.stderr)

    def test_going_round_job_run_is_refused(self):
        for bypass in ('subprocess.run(["keyshop", "login"])', 'os.system("keyshop login")',
                       'print("x")'):
            with self.subTest(bypass):
                done = self.kit("paste", self.job(('job.run(["keyshop", "login"])', bypass)),
                                "--untested", "a reason")
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertIn("use job.run and job.say", done.stderr)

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
        for name, old, new, problem in BREAKS[:2]:
            with self.subTest(name):
                results = kit.try_script(self.job((old, new)), FAKES, shape=False,
                                         first_only=True)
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

    def test_try_needs_fakes(self):
        self.assertEqual(self.kit("try", JOB).returncode, 2)
        self.assertEqual(self.kit("try", JOB, "--untested", "x").returncode, 2)

    def test_what_a_paste_can_change_is_refused(self):
        for bad in ("x = 1\t# tab", "# caf\u00e9", "ADMIN_JOB_END"):
            with self.subTest(bad), self.assertRaises(kit.Refused):
                kit.paste_block(f"a = 1\n{bad}\nb = 2\n", "note")


if __name__ == "__main__":
    unittest.main()
