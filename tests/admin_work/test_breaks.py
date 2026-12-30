"""Each promise of the starter script, broken in a copy: the runs have to notice. A tester that
stays green on a broken script would be worse than none."""
import shutil
import unittest

from kit_common import FAKES, JOB, Workdir, kit

# (what is broken, the text replaced, its replacement, a problem that has to be named)
BREAKS = [
    ("the key is printed",
     'job.run(["safebox", "save", VAULT, NEW], stdin=made[0])',
     'job.run(["safebox", "save", VAULT, NEW], stdin=made[0]); sys.stdout.write(made[0] + "\\n")',
     "a key reached output line"),
    ("the key is printed in base64",
     'job.run(["safebox", "save", VAULT, NEW], stdin=made[0])',
     'job.run(["safebox", "save", VAULT, NEW], stdin=made[0]); import base64; '
     'job.say(base64.b64encode(made[0].encode()).decode())',
     "a key reached output line"),
    ("the key goes on a command line",
     'job.run(["deployer", "set-secret", "MAIL_KEY"], stdin=key)',
     'job._keys.clear(); job.run(["deployer", "set-secret", "MAIL_KEY", key], stdin=key)',
     "a key reached the command line of deployer"),
    ("the key is left in a file",
     'job.run(["deployer", "set-secret", "MAIL_KEY"], stdin=key)',
     'open(os.path.expanduser("~/key.txt"), "w").write(key); '
     'job.run(["deployer", "set-secret", "MAIL_KEY"], stdin=key)',
     "a key reached the leftover file home/key.txt"),
    ("a refused tool's own words are shown though they may hold a key",
     "if key or any(k in stdin for k in self._keys):", "if False:", None),
    ("the read-back is skipped",
     "if not step.check():\n                raise", "if False:\n                raise",
     "it read nothing back after: Make the key"),
    ("a read-back takes any answer",
     "return stored is not None and made in ([], [stored])", "return stored is not None",
     "it reported success"),
    ("a failed call is ignored",
     'raise Stop("`%s` failed', 'return done.stdout\n        raise Stop("`%s` failed', "it "),
    ("a refusal counts as not there yet",
     "if absent and absent in done.stderr + done.stdout:", "if absent:", "it "),
    ("the sign-in is never undone",
     'job.at_end("sign out of keyshop", lambda: job.run(["keyshop", "logout"]))', "pass",
     "it stayed signed in: keyshop-login"),
    ("cleanup is skipped after Ctrl+C",
     "if not job.clean_up():", "if code != 130 and not job.clean_up():",
     "it stayed signed in: keyshop-login"),
    ("a failed cleanup goes unsaid",
     'self.left.append("Do this by hand, it failed here: " + name)', "pass",
     "it didn't say what was left signed in"),
    ("it starts without asking",
     'if ask(job, "Press Enter to start, or type no: "):', "if False:", "it changed something"),
    ("Enters that came with the paste count",
     "    termios.tcflush(sys.stdin, termios.TCIFLUSH)\n    try:", "    try:",
     "it changed something"),
    ("a rerun does everything again",
     "todo = [step for step in plan if not step.check()]", "todo = plan", "it "),
    ("the old key goes with no word typed",
     "if ask(job, \"Type %s to switch off the old key, or just Enter to keep it: \" % word) == word:",
     "if ask(job, \"Type %s to switch off the old key, or just Enter to keep it: \" % word):",
     "it switched the old key off"),
    ("the old key goes with no proof",
     "proven = bool(old.proofs) and all(proof() for proof in old.proofs)",
     "proven = [proof() for proof in old.proofs] or True",
     "it switched the old key off with no proof"),
    ("a tool is called past job.run",
     'job.run(["keyshop", "login"])', 'subprocess.run(["keyshop", "login"])',
     "it called a tool outside job.run: keyshop"),
]


class Breaks(Workdir):
    def test_each_broken_promise_is_noticed(self):
        for name, old, new, problem in BREAKS:
            with self.subTest(name):
                fakes = FAKES
                if problem is None:  # needs a tool that repeats the key in its error
                    fakes = self.dir / "talkative"
                    shutil.copytree(FAKES, fakes, dirs_exist_ok=True)
                    tool = fakes / "deployer"
                    tool.write_text(tool.read_text().replace(
                        "    secret.write_text(sys.stdin.read())",
                        '    sys.exit("bad key " + sys.stdin.read()[:20])'))
                    problem = "a key reached output line"
                results = kit.try_script(self.job((old, new)), fakes, shape=False,
                                         first_only=True)
                found = [p for _, _, problems in results for p in problems]
                self.assertTrue(any(problem in p for p in found), found)

    def test_the_talkative_tool_alone_leaks_nothing(self):
        # The twin of the break above: the same tool, and the starter as it is.
        fakes = self.dir / "talkative"
        shutil.copytree(FAKES, fakes)
        tool = fakes / "deployer"
        tool.write_text(tool.read_text().replace(
            "    secret.write_text(sys.stdin.read())",
            '    sys.exit("bad key " + sys.stdin.read()[:20])'))
        results = kit.try_script(JOB, fakes)
        self.assertNotIn("a key reached", str([found for _, _, found in results]))


if __name__ == "__main__":
    unittest.main()
