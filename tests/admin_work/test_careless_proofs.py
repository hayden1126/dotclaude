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

    def problems(self, fakes, only, *changes):
        results = kit.try_script(self.job(*changes), fakes, only=only)
        self.assertEqual([found for _, _, found in results[:2]], [[], []], results[0][1].output)
        self.assertTrue(results[0][1].phases("retire"), results[0][1].output)
        return [f"{name}: {found[0]}" for name, _, found in results if found]

    def test_a_careless_proof_asked_once_before_with_the_new_key_in_place(self):
        use = 'job.run(["deployer", "set-secret", "MAIL_KEY"], stdin=key)'
        found = self.problems(
            FAKES, "prove",
            (use, use + '\n        job.say(job.run(["deployer", "send-test"]))'),
            ('.strip() == "sent with " + NEW', '.startswith("sent with mail-")'))
        self.assertEqual(len(found), 1, found)
        self.assertIn("the old answer from prove: deployer send-test: it switched the old key off", found[0])

    def test_a_careless_proof_that_signs_in_itself_and_keeps_that_where_it_runs(self):
        fakes = self.dir / "fakes"
        shutil.copytree(FAKES, fakes)
        (fakes / "mailer").write_text(
            '#!/usr/bin/env python3\nimport os, pathlib, sys\n'
            'login, command = pathlib.Path("mailer-login"), sys.argv[1]\n'
            'if command == "login": login.touch()\n'
            'elif command == "logout": login.unlink()\n'
            'elif not login.exists(): sys.exit("not signed in")\n'
            'elif command == "whoami": print("work.example", os.getcwd())\n'
            'else: print("mail-2026" if pathlib.Path(os.environ["ADMIN_FAKE_STATE"], "keyshop", '
            '"key-mail-2026").exists() else "mail-2025")\n')
        (fakes / "mailer").chmod(0o755)
        proof = ('lambda: job.at_end("sign out", lambda: job.run(["mailer", "logout"])) or '
                 'job.run(["mailer", "login"]) == "" and job.run(["mailer", "active"])')
        for end, count in (('.strip() == NEW', 0), ('.startswith("mail-")', 1)):
            with self.subTest(end):
                found = self.problems(fakes, "prove: mailer active", (self.PROOF, proof + end))
                self.assertEqual(len(found), count, found)
        # A careful one may sign out itself too, and look at an answer that no change alters.
        proof = ('lambda: job.run(["mailer", "login"]) == "" and '
                 'job.run(["mailer", "whoami"]).startswith("work.example") and '
                 'job.run(["mailer", "active"]).strip() == NEW and job.run(["mailer", "logout"]) == ""')
        start = '    signed_in = job.run('
        self.assertEqual([], self.problems(fakes, "the old answer from prove", (self.PROOF, proof),
                                           (start, "    os.chdir(job.folder())\n" + start)))

    PROOF = 'lambda: job.run(["deployer", "send-test"]).strip() == "sent with " + NEW'

    def test_a_proof_that_says_nothing_about_the_new_key(self):
        found = self.problems(FAKES, "the whole proof", (
            self.PROOF, 'lambda: job.run(["safebox", "account"]).strip() == ACCOUNT'))
        self.assertEqual(len(found), 1, found)
        self.assertIn("nothing had changed", found[0])

    def test_a_proof_in_two_calls_of_which_the_first_sets_what_the_second_reads(self):
        fakes = self.dir / "fakes"
        shutil.copytree(FAKES, fakes)
        tool = fakes / "deployer"
        tool.write_text(tool.read_text().replace(
            '    print("sent with", "mail-2026" if right else "mail-2025")\n',
            '    secret.with_name("last").write_text("mail-2026" if right else "mail-2025")\n'
            '    print("queued")\n'
            'elif command == "last":\n'
            '    print("sent with", secret.with_name("last").read_text())\n'))
        proof = ('lambda: job.run(["deployer", "send-test"]) == "queued\\n" and '
                 'job.run(["deployer", "last"])')
        for end, count in (('.strip() == "sent with " + NEW', 0), ('.startswith("sent with")', 1)):
            with self.subTest(end):
                found = self.problems(fakes, "the whole proof", (self.PROOF, proof + end))
                self.assertEqual(len(found), count, found)
        # A careful proof of another place, asked before or after, must not hide the careless one.
        other = 'lambda: job.run(["deployer", "which-key"]).strip() == NEW'
        for proofs in (other + ", " + proof + end, proof + end + ", " + other):
            with self.subTest(proofs):
                found = self.problems(fakes, "the old answers of 2 calls from prove: deployer send", (self.PROOF, proofs))
                self.assertEqual(len(found), 1, found)
                self.assertIn("it switched the old key off with no proof", found[0])

    def test_an_answer_the_script_says_it_ignores_may_be_old(self):
        # Two alone are fine to have old: one is only shown, and no change alters the other.
        proof = ('lambda: job.run(["deployer", "which-key"]).strip() == NEW and '
                 'job.run(["deployer", "send-test"], answer=False) and '
                 'job.run(["safebox", "account"]).strip() == ACCOUNT')
        self.assertEqual([], self.problems(FAKES, "the old answer", (self.PROOF, proof)))

    def test_a_careless_proof_where_the_fake_keeps_a_link(self):
        fakes = self.dir / "fakes"
        shutil.copytree(FAKES, fakes)
        tool = fakes / "deployer"
        tool.write_text(tool.read_text().replace('    secret.write_text(sys.stdin.read())\n', (
            '    secret.write_text(sys.stdin.read())\n'
            '    link.unlink()\n'
            '    link.symlink_to("mail-2026")\n')).replace(
            'command = sys.argv[1]\n',
            'command = sys.argv[1]\nlink = secret.with_name("current")\n').replace(
            '    print("sent with", "mail-2026" if right else "mail-2025")\n',
            '    print("sent with", os.readlink(link))\n'))
        (fakes / "seed").write_text((fakes / "seed").read_text()
                                    + '(state / "current").symlink_to("mail-2025")\n')
        careless = ('.strip() == "sent with " + NEW', '.startswith("sent with mail-")')
        self.assertEqual([], self.problems(fakes, "prove"))
        self.assertEqual(1, len(self.problems(fakes, "prove", careless)))

    def test_a_check_that_the_old_key_is_off_which_looks_only_for_the_new_one(self):
        found = self.problems(FAKES, "read-back: keyshop list",
                              ("return NEW in names and OLD not in names", "return NEW in names"))
        self.assertIn("the old answer from read-back: keyshop list: it reported success", " / ".join(found))


if __name__ == "__main__":
    unittest.main()
