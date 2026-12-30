"""Jobs that differ from the starter and are right: admin-kit has to pass them."""
import shutil
import unittest

from kit_common import FAKES, JOB, Workdir, kit, with_steps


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

    def test_a_loop_whose_items_differ_only_on_stdin_or_in_env(self):
        save = '["safebox", "save", VAULT, name], stdin="note " + name'
        by_env = '["safebox", "save", VAULT], env={"ITEM": name}'
        fakes = self.fakes(("safebox", "item = state /", """if command == "save" and len(rest) == 1:
    given = sys.stdin.read()
    name = os.environ.get("ITEM") or given.split()[1]
    (state / f"{rest[0]}-{name}").write_text("note " + name)
    sys.exit()
item = state /"""))
        path = self.dir / "job.py"
        for how in ('["safebox", "save", VAULT], stdin="note " + name', by_env):
            with self.subTest(how):
                self.assertEqual(self.ITEMS.count(save), 1)
                path.write_text(with_steps(self.ITEMS.replace("COUNT", "2").replace(save, how)))
                self.assertHolds(path, fakes, "change")

    def test_a_call_for_the_last_lines_with_an_old_key_that_stays(self):
        self.assertHolds(self.job(
            ('proofs=[lambda: job.run(["deployer", "send-test"]).strip() == "sent with " + NEW]',
             "proofs=[]"),
            ("    return []\n", '    return job.run(["keyshop", "list"], answer=False).split()\n')),
            FAKES, "after")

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
