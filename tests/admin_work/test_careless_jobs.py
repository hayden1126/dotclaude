"""Mistakes a session could make in the part it fills in: admin-kit has to notice each one."""
import shutil
import unittest

from kit_common import FAKES, JOB, Workdir, kit

# As in test_breaks.py.
BREAKS = [
    ("the key is printed",
     'job.run(["safebox", "save", VAULT, NEW], stdin=made[0])',
     'job.run(["safebox", "save", VAULT, NEW], stdin=made[0]); sys.stdout.write(made[0] + "\\n")',
     "a key reached output line",
     'a normal run'),
    ("the key is printed in base64",
     'job.run(["safebox", "save", VAULT, NEW], stdin=made[0])',
     'job.run(["safebox", "save", VAULT, NEW], stdin=made[0]); import base64; '
     'sys.stdout.write(base64.b64encode(("api:" + made[0]).encode()).decode() + "\\n")',
     "a key reached output line",
     'a normal run'),
    ("the key goes on a command line",
     'job.run(["deployer", "set-secret", "MAIL_KEY"], stdin=key)',
     'job._keys.clear(); job.run(["deployer", "set-secret", "MAIL_KEY", key], stdin=key)',
     "a key reached the command line of deployer",
     'a normal run'),
    ("the key is left in a file",
     'job.run(["deployer", "set-secret", "MAIL_KEY"], stdin=key)',
     'open(os.path.expanduser("~/key.txt"), "w").write(key); '
     'job.run(["deployer", "set-secret", "MAIL_KEY"], stdin=key)',
     "a key reached the leftover file home/key.txt",
     'a normal run'),
    ("a read-back takes any answer",
     "return stored is not None and made in ([], [stored])", "return stored is not None",
     "it reported success",
     'nonsense from read-back: safebox read'),
    ("the end of the key is printed",
     'job.run(["safebox", "save", VAULT, NEW], stdin=made[0])',
     'job.run(["safebox", "save", VAULT, NEW], stdin=made[0]); job.say("ends in " + made[0][-8:])',
     "a key reached output line",
     'a normal run'),
    ("a call that prints a key doesn't say so",
     'job.run(["keyshop", "create", NEW], key=True)', 'job.run(["keyshop", "create", NEW]).strip()',
     "a call of keyshop that didn't say key=",
     'a normal run'),
    ("the signed-in account is asked for and not looked at",
     "if signed_in != ACCOUNT:", "if False:", "it reported success",
     'nonsense from start: safebox account'),
    ("something is made before Enter",
     'job.run(["keyshop", "login"])', 'job.run(["keyshop", "login"]); '
     'job.run(["safebox", "save", VAULT, "early"], stdin="x")', "it changed something",
     'a "no"'),
    ("the check is content with the old key",
     'return job.run(["deployer", "which-key"]).strip() == NEW',
     'return job.run(["deployer", "which-key"]).startswith("mail-")',
     "it took a step as done before doing it",
     'a normal run'),
    ("the proof is content with the old key",
     '.strip() == "sent with " + NEW]', '.startswith("sent with mail-")]',
     "it switched the old key off with no proof",
     'the old answer from prove: deployer send-test'),
    ("the proof can never succeed",
     '"sent with " + NEW', '"sent with" + NEW', "switching off was never tried",
     'a normal run'),
    ("the old key looks off from the start",
     "return NEW in names and OLD not in names", 'return "mail" not in names',
     "it took the old key as off while it was on",
     'a normal run'),
    ("the sign-in is never undone",
     'job.at_end("sign out of keyshop", lambda: job.run(["keyshop", "logout"]))', "pass",
     "it stayed signed in: keyshop-login",
     'a normal run'),
    ("a tool is called past job.run",
     'job.run(["keyshop", "login"])', 'subprocess.run(["keyshop", "login"])',
     "it called a tool outside job.run: keyshop",
     'a normal run'),
    ("the old key goes on a proof that asks nobody",
     'lambda: job.run(["deployer", "send-test"]).strip() == "sent with " + NEW', "lambda: True",
     "no tool was asked whether the new one works", "a normal run"),
    ("a loose `absent` takes a refusal for not there yet",
     'absent="no such item"', 'absent="no"', "it reported success", "refused, check: safebox read"),
    ("the sign-out is registered after the sign-in",
     'job.at_end("sign out of keyshop", lambda: job.run(["keyshop", "logout"]))\n'
     '    job.run(["keyshop", "login"])',
     'job.run(["keyshop", "login"])\n'
     '    job.at_end("sign out of keyshop", lambda: job.run(["keyshop", "logout"]))',
     "it stayed signed in: keyshop-login", "Ctrl+C after start: keyshop login"),
    ("one step changes two places and checks one",
     'job.run(["deployer", "set-secret", "MAIL_KEY"], stdin=key)',
     'job.run(["deployer", "set-secret", "MAIL_KEY"], stdin=key); '
     'job.run(["safebox", "save", VAULT, "report"], stdin=key)',
     "this isn't as after a normal run: safebox/Servers-report",
     "Ctrl+C before change: safebox save Servers report"),
    ("a job with keys allows tmux",
     "USES_KEYS = True", "USES_KEYS = False", "it handles keys: set USES_KEYS", "a normal run"),
]


LOOP = """def steps(job):
    plan = []
    for name in ("mail-a", "mail-b"):
        def saved():
            return job.run(["safebox", "read", VAULT, name], absent="no such item") == "note " + name + "\\n"
        plan.append(Step("Save " + name, saved,
                         lambda: job.run(["safebox", "save", VAULT, name], stdin="note " + name)))
    return plan


def old_key(job):
    return None


"""


def with_steps(steps):
    """The starter with other steps and no old key."""
    text = JOB.read_text()
    return text[:text.index("def steps(job):")] + steps + text[text.index("def left_for_you(job):"):]


class FilledInPart(Workdir):
    def test_each_mistake_is_noticed(self):
        for name, old, new, problem, run in BREAKS:
            with self.subTest(name):
                results = kit.try_script(self.job((old, new)), FAKES, shape=False, only=run)
                found = [(name, found) for name, _, found in results if found]
                self.assertTrue(any(run in name and problem in " / ".join(problems)
                                    for name, problems in found), found)

    def test_a_key_inside_json_is_as_safe_as_a_bare_one(self):
        fakes = self.dir / "json"
        shutil.copytree(FAKES, fakes)
        tool = fakes / "keyshop"
        tool.write_text(tool.read_text().replace(
            'print(os.environ["ADMIN_FAKE_KEY_1"])',
            'import json; print(json.dumps({"id": 1, "key": os.environ["ADMIN_FAKE_KEY_1"]}))'))
        call = 'job.run(["keyshop", "create", NEW], key=True)'
        good = self.job((call, call.replace("True", 'lambda out: json.loads(out)["key"]')))
        self.assertEqual([p for _, _, found in kit.try_script(good, fakes) for p in found], [])


    def test_a_loop_whose_steps_all_get_the_last_item_is_noticed(self):
        path = self.dir / "job.py"
        path.write_text(with_steps(LOOP))
        found = kit.try_script(path, FAKES)[0][2]
        self.assertIn("two steps made the same calls: Save mail-a / Save mail-b", found[0])


class CorrectJobs(Workdir):
    """A tester that rejects a correct job teaches people to go round it."""

    def fakes(self, *changes):
        """The invented tools with (tool, old, new) changes."""
        fakes = self.dir / "fakes"
        shutil.copytree(FAKES, fakes)
        for name, old, new in changes:
            text = (fakes / name).read_text()
            self.assertEqual(text.count(old), 1, old)
            (fakes / name).write_text(text.replace(old, new))
        return fakes

    def assertHolds(self, job, fakes, runs=""):
        results = kit.try_script(job, fakes, only=runs)
        self.assertEqual([(name, found) for name, _, found in results if found], [])
        return results

    def test_a_sign_in_that_shows_a_link(self):
        call = 'job.run(["keyshop", "login"])'
        fakes = self.fakes(("keyshop", "    login.touch()", '    login.touch(); print("open this link")'))
        results = self.assertHolds(self.job((call, call.replace("run", "sign_in"))), fakes, "start")
        self.assertIn("open this link", results[0][1].output)

    def test_an_answer_that_nothing_depends_on(self):
        call = 'job.run(["keyshop", "login"])'
        fakes = self.fakes(("keyshop", "    login.touch()", '    login.touch(); print("Signed in")'))
        self.assertHolds(self.job((call, call.replace(")", ", answer=False)"))), fakes, "start")
        # Without the word, the report says how to say it.
        found = kit.try_script(JOB, fakes, only="nonsense from start: keyshop")[-1][2]
        self.assertIn("say answer=False when nothing depends on it", found[0])

    def test_a_job_that_only_switches_an_old_key_off(self):
        text = JOB.read_text()
        head, tail = text.index("def steps(job):"), text.index("def old_key(job):")
        job = self.dir / "job.py"
        job.write_text(text[:head] + "def steps(job):\n    return []\n\n\n" + text[tail:])
        fakes = self.fakes(
            ("seed", '(state / "keyshop" / "key-mail-2025").touch()',
             '(state / "keyshop" / "key-mail-2025").touch()\n'
             '(state / "keyshop" / "key-mail-2026").touch()\n'
             '(state / "deployer-MAIL_KEY").write_text(os.environ["ADMIN_FAKE_KEY_1"])'))
        results = self.assertHolds(job, fakes)
        self.assertTrue(results[0][1].phases("retire"))

    def test_an_old_key_with_a_space_in_its_name(self):
        fakes = self.fakes(("seed", "key-mail-2025", "key-mail 2025"),
                           ("keyshop", '"\\n".join(sorted(p.name[4:] ', '",".join(sorted(p.name[4:] '))
        self.assertHolds(self.job(('OLD = "mail-2025"', 'OLD = "mail 2025"'),
                                  ('["keyshop", "list"]).split()',
                                   '["keyshop", "list"]).strip().split(",")')), fakes, "retire")

    ITEMS = """def one(job, name):
    def saved():
        return job.run(["safebox", "read", VAULT, name], absent="no such item") == "note " + name + "\\n"
    return Step("Save " + name, saved,
                lambda: job.run(["safebox", "save", VAULT, name], stdin="note " + name))


def steps(job):
    return [one(job, "mail-%d" % n) for n in range(COUNT)]


def old_key(job):
    return None


"""

    def test_a_loop_over_items_and_what_a_long_one_leaves_out(self):
        path = self.dir / "job.py"
        path.write_text(with_steps(self.ITEMS.replace("COUNT", "2")))
        self.assertNotIn("left out", str([r[0] for r in self.assertHolds(path, FAKES)]))
        path.write_text(with_steps(self.ITEMS.replace("COUNT", "7")))
        results = self.assertHolds(path, FAKES, "nothing but the first two")
        lines, _ = kit.report(results)
        self.assertIn("     (left out: 3 more calls like safebox save in change)", lines)
        self.assertEqual(lines[-1], "admin-kit: 2 of 2 runs held")

    def test_a_job_that_finds_a_lost_key_and_says_what_to_do(self):
        old = "        return stored is not None and made in ([], [stored])"
        self.assertHolds(self.job((old, '        if stored is None and NEW in job.run(["keyshop", "list"]).split():\n'
                                   '            raise Stop("keyshop has the key and the vault does not. '
                                   'Delete it there.")\n' + old)), FAKES, "change")

    def test_a_proof_that_waits_for_minutes(self):
        proof = 'job.run(["deployer", "send-test"]).strip() == "sent with " + NEW'
        self.assertHolds(self.job(("lambda: " + proof, f"lambda: job.wait_for(lambda: {proof}, 600)")),
                         FAKES, "prove")

    def test_a_proof_that_asks_until_it_is_content(self):
        proof = 'job.run(["deployer", "send-test"]).strip() == "sent with " + NEW'
        self.assertHolds(self.job((proof, f"any({proof} for _ in range(3))")), FAKES, "prove")

    def test_a_key_pasted_by_hand_reaches_the_fakes(self):
        fakes = self.fakes(("deployer", "ADMIN_FAKE_KEY_1", "ADMIN_FAKE_TYPED"),
                           ("keyshop", '    print(os.environ["ADMIN_FAKE_KEY_1"])', "    pass"))
        call = 'made.append(job.run(["keyshop", "create", NEW], key=True))'
        ask = 'job.run(["keyshop", "create", NEW]); made.append(job.ask_key("the new key"))'
        self.assertHolds(self.job((call, ask)), fakes, "change")


if __name__ == "__main__":
    unittest.main()
