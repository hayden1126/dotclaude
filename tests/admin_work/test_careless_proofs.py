"""Proofs of the new key that the old key passes too: admin-kit has to notice, however the tool is
asked. Switching the old key off rests on them."""
import shutil
import unittest

from kit_common import FAKES, Workdir, kit


class Proofs(Workdir):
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
        # The old answer has to come from fakes that are signed in, or it is only a refusal.
        fakes = self.dir / "fakes"
        shutil.copytree(FAKES, fakes)
        tool = fakes / "keyshop"
        tool.write_text(tool.read_text().replace('elif command == "delete":', (
            'elif command == "active":\n'
            '    print("mail-2026" if (state / "key-mail-2026").exists() else "mail-2025")\n'
            'elif command == "delete":')))
        in_folder = tool.read_text().replace(
            'os.environ["ADMIN_FAKE_OPEN"], "keyshop-login"',
            'os.environ["KEYSHOP_HOME"], "keyshop-login"').replace(
            'else "mail-2025")', 'else "mail-2025", os.environ["KEYSHOP_HOME"])')
        ask = 'job.run(["deployer", "send-test"]).strip() == "sent with " + NEW'
        # In a folder the fake tells its path too, which a proof doesn't compare.
        good, bad = ('job.run(["keyshop", "active"]).split()[0] == NEW',
                     'job.run(["keyshop", "active"]).startswith("mail-")')
        lines = [line for line in self.job().read_text().splitlines(True)
                 if 'job.run(["keyshop", "log' in line]
        begin, made = "".join(lines), "    made = []\n"
        for where, tool_text, changes in (
                ("its usual place", tool.read_text(), ()),
                ("a folder of the job's", in_folder,
                 ((begin, '    os.environ["KEYSHOP_HOME"] = job.folder()\n' + begin),)),
                ("signed in where the steps are", tool.read_text(),
                 ((begin, ""), (made, begin + made)))):
            tool.write_text(tool_text)
            for proof, problems in ((good, 0), (bad, 1)):
                with self.subTest(proof, where=where):
                    results = kit.try_script(self.job((ask, proof), *changes), fakes, only="prove")
                    self.assertTrue(results[0][1].phases("retire"), results[0][1].output)
                    self.assertEqual(sum("no proof" in str(found) for _, _, found in results),
                                     problems)


if __name__ == "__main__":
    unittest.main()
