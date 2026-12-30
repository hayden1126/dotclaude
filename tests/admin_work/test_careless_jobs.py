"""Mistakes a session could make in the part it fills in: admin-kit has to notice each one."""
import shutil
import unittest

from kit_common import FAKES, Workdir, kit, with_steps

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


    def test_a_careless_proof_through_one_command_for_everything(self):
        # The question goes in on stdin, so the command alone doesn't say which old answer is meant.
        fakes = self.dir / "fakes"
        shutil.copytree(FAKES, fakes)
        (fakes / "deployer").rename(fakes / "real-deployer")
        (fakes / "api").write_text('#!/usr/bin/env python3\nimport os, subprocess, sys\n'
                                   'what = sys.stdin.read()\n'
                                   'if what == "account": sys.exit(print("work.example"))\n'
                                   f'sys.exit(subprocess.call([{str(fakes / "real-deployer")!r}, what]))\n')
        (fakes / "api").chmod(0o755)
        (fakes / "deployer").symlink_to("real-deployer")
        account = ('job.run(["safebox", "account"])', 'job.run(["api"], stdin="account")')
        ask = 'job.run(["deployer", "send-test"]).strip() == "sent with " + NEW'
        good = 'job.run(["api"], stdin="send-test").strip() == "sent with " + NEW'
        bad = 'job.run(["api"], stdin="send-test").startswith("sent with mail-")'
        # A careful proof after it must not get the careless one's wrong answer, and hide it.
        then = ', lambda: job.run(["api"], stdin="which-key").strip() == NEW'
        for proof, problems in ((good, 0), (bad, 1), (good + then, 0), (bad + then, 1)):
            with self.subTest(proof):
                results = kit.try_script(self.job(account, (ask, proof)), fakes, only="prove")
                self.assertTrue(results[0][1].phases("retire"), results[0][1].output)
                self.assertEqual(sum("no proof" in str(found) for _, _, found in results), problems)

    def test_a_careless_proof_that_needs_a_sign_in(self):
        # The old answer is asked of fresh fakes, where nobody has signed in yet.
        fakes = self.dir / "fakes"
        shutil.copytree(FAKES, fakes)
        tool = fakes / "keyshop"
        tool.write_text(tool.read_text().replace('elif command == "delete":', (
            'elif command == "active":\n'
            '    print("mail-2026" if (state / "key-mail-2026").exists() else "mail-2025")\n'
            'elif command == "delete":')))
        in_folder = tool.read_text().replace(
            'os.environ["ADMIN_FAKE_OPEN"], "keyshop-login"',
            'os.environ["KEYSHOP_HOME"], "keyshop-login"')
        ask = 'job.run(["deployer", "send-test"]).strip() == "sent with " + NEW'
        good, bad = ('job.run(["keyshop", "active"]).strip() == NEW',
                     'job.run(["keyshop", "active"]).startswith("mail-")')
        login = ('    job.at_end("sign out of keyshop"',
                 '    os.environ["KEYSHOP_HOME"] = job.folder()\n    job.at_end("sign out of keyshop"')
        for where, changes in (("its usual place", ()), ("a folder of the job's", (login,))):
            for proof, problems in ((good, 0), (bad, 1)):
                with self.subTest(proof, where=where):
                    results = kit.try_script(self.job((ask, proof), *changes), fakes, only="prove")
                    self.assertTrue(results[0][1].phases("retire"), results[0][1].output)
                    self.assertEqual(sum("no proof" in str(found) for _, _, found in results),
                                     problems)
            tool.write_text(in_folder)

    def test_a_loop_whose_steps_all_get_the_last_item_is_noticed(self):
        path = self.dir / "job.py"
        path.write_text(with_steps(LOOP))
        found = kit.try_script(path, FAKES)[0][2]
        self.assertIn("two steps made the same calls: Save mail-a / Save mail-b", found[0])
        path.write_text(with_steps(LOOP.replace('"Save " + name', '"Save a login"')))
        self.assertIn("two steps have the same name", kit.try_script(path, FAKES)[0][2])


if __name__ == "__main__":
    unittest.main()
