"""Mistakes a session could make in the part it fills in: admin-kit has to notice each one."""
import shutil
import unittest

from kit_common import FAKES, Workdir, kit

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
]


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


if __name__ == "__main__":
    unittest.main()
