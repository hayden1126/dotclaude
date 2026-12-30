"""Each promise of the starter script, broken in a copy: the runs have to notice. A tester that
stays green on a broken script would be worse than none."""
import unittest

from kit_common import FAKES, Workdir, kit

# (what is broken, the text replaced, its replacement, a problem that has to be named, the run that
# has to name it)
BREAKS = [
    ("a refused tool's own words are shown though they may hold a key",
     "if key or stdin or env:", "if False:", "a key reached output line",
     'refused, check: safebox read'),
    ("the read-back is skipped",
     "if not step.check():\n                raise", "if False:\n                raise",
     "it read nothing back after: Make the key",
     'a normal run'),
    ("a failed call is ignored",
     'raise Stop("`%s` failed with', 'return done.stdout\n        raise Stop("`%s` failed with',
     "it went on changing things",
     'refused, start: keyshop login'),
    ("a refusal counts as not there yet",
     "if absent and absent in done.stderr + done.stdout:", "if absent:", "it reported success",
     'refused, check: safebox read'),
    ("a failed switch-off doesn't say the old key may be on",
     "            old.switch_off()\n",
     "            job.left.clear(); old.switch_off(); job.left.append(still_on)\n",
     "it didn't say the old key is on",
     'refused, retire: keyshop delete'),
    ("cleanup is skipped after Ctrl+C",
     "if not job.clean_up():", "if code != 130 and not job.clean_up():",
     "it stayed signed in: keyshop-login",
     'Ctrl+C at the question'),
    ("a failed cleanup goes unsaid",
     'self.left.append("Do this by hand, it failed here: " + name)', "pass",
     "it didn't say what was left signed in",
     'refused, cleanup: keyshop logout'),
    ("it starts without asking",
     'if ask(job, "Press Enter to start, or type no: "):', "if False:",
     "it changed something without asking first",
     'a normal run'),
    ("Enters that came with the paste count",
     "    termios.tcflush(sys.stdin, termios.TCIFLUSH)\n    try:", "    try:",
     "it changed something",
     'Enters that came with the paste'),
    ("a rerun does everything again",
     "todo = [step for step in plan if not step.check()]", "todo = plan", "it didn't finish",
     'a second run'),
    ("the old key goes with no word typed",
     "if ask(job, \"Type %s to switch off the old key, or just Enter to keep it: \" % word) == word:",
     "if ask(job, \"Type %s to switch off the old key, or just Enter to keep it: \" % word):",
     "it switched the old key off",
     'a wrong word for the old key'),
    ("the old key goes with no proof",
     "proven = bool(old.proofs) and all(proof() for proof in old.proofs)",
     "proven = [proof() for proof in old.proofs] or True",
     "it switched the old key off with no proof",
     'nonsense from prove: deployer send-test'),
]


class FixedPart(Workdir):
    def test_each_broken_promise_is_noticed(self):
        for name, old, new, problem, run in BREAKS:
            with self.subTest(name):
                results = kit.try_script(self.job((old, new)), FAKES, shape=False, only=run)
                found = [(name, found) for name, _, found in results if found]
                self.assertTrue(any(run in name and problem in " / ".join(problems)
                                    for name, problems in found), found)


if __name__ == "__main__":
    unittest.main()
