"""`lane locks`: who holds and who waits for each machine lock and each lock of the named lanes
repos, read without taking any. bin/thermal-log's WSL sampler calls `lane locks --json --repo
<main> ...` every 15 s and logs the answer, so the JSON shape is a contract: machine locks
once, each repo's locks keyed by its main checkout, a repo it can't read under `errors` with
the rest still printed and exit 1. Runs reuse test_machine_locks' fixture: two repos under one
HOME, machine locks quiet (shared, cap 2) and suite."""
import json
import os

import test_machine_locks

EMPTY = {"held_by": None, "shared": [], "queue": []}


class Locks(test_machine_locks.MachineLocks):
    """The fixture's setUp and helpers; its own test_ methods are blanked below, since a
    subclass would rerun them."""
    def locks(self, *args, cwd=None):
        p = self.run_lane("locks", *args, cwd=cwd)
        return p

    def json_of(self, p):
        try:
            return json.loads(p.stdout)
        except ValueError:
            self.fail(f"not JSON: {p.stdout!r} {p.stderr!r}")

    def test_idle_json_names_every_lock_with_no_holder(self):
        p = self.locks("--json")
        self.assertEqual(p.returncode, 0, p.stderr)
        out = self.json_of(p)
        self.assertEqual(out["machine"], {"quiet": EMPTY, "suite": EMPTY})
        self.assertEqual(list(out["repos"]), [os.path.realpath(self.main)])
        self.assertEqual(out["repos"][os.path.realpath(self.main)],
                         {n: EMPTY for n in ("gate", "quiet", "suite", "plain")})
        self.assertEqual(out["errors"], {})

    def test_holders_shared_holders_and_queue_show(self):
        # Repo a's `suite` takes machine quiet shared and machine suite exclusive.
        h = self.start("H", "suite", until=["H"])
        self.started("H")
        # A second `suite` run in repo b waits on machine suite behind H.
        w = self.start("W", "suite", repo=self.other)
        self.queue_len(1, "suite")
        p = self.locks("--json", "--repo", self.main, "--repo", self.other)
        self.assertEqual(p.returncode, 0, p.stderr)
        out = self.json_of(p)
        m = out["machine"]
        self.assertRegex(m["suite"]["held_by"], r"^proj main since \S+: .*LQ_TAG=H")
        self.assertEqual(len(m["quiet"]["shared"]), 1)
        self.assertRegex(m["quiet"]["shared"][0], r"LQ_TAG=H")
        self.assertEqual([q["mode"] for q in m["suite"]["queue"]], ["ex"])
        self.assertRegex(m["suite"]["queue"][0]["line"], r"LQ_TAG=W")
        a = out["repos"][os.path.realpath(self.main)]
        self.assertRegex(a["suite"]["held_by"], r"LQ_TAG=H")
        b = out["repos"][os.path.realpath(self.other)]
        self.assertRegex(b["suite"]["held_by"], r"LQ_TAG=W")  # its repo lock, waiting on machine
        self.release("H")
        self.finish(h, w)

    def test_text_form_matches_the_board_lines(self):
        h = self.start("H", "suite", until=["H"])
        self.started("H")
        p = self.locks()
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertRegex(p.stdout, r"(?m)^machine: suite held by proj main since \S+: .*LQ_TAG=H")
        self.assertRegex(p.stdout, r"(?m)^locks: suite held by main since \S+: .*LQ_TAG=H")
        self.release("H")
        self.finish(h)

    def test_unreadable_repo_goes_under_errors_and_exits_1(self):
        missing = os.path.join(self.tmp, "nowhere")
        p = self.locks("--json", "--repo", self.main, "--repo", missing)
        self.assertEqual(p.returncode, 1, p.stderr)
        out = self.json_of(p)
        self.assertIn(os.path.realpath(self.main), out["repos"])
        self.assertIn(missing, out["errors"])
        self.assertIn("no such directory", out["errors"][missing])
        self.assertEqual(set(out["machine"]), {"quiet", "suite"})

    def test_repo_named_twice_is_listed_once(self):
        p = self.locks("--json", "--repo", self.main, "--repo", self.main + "/")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(list(self.json_of(p)["repos"]), [os.path.realpath(self.main)])

    def test_empty_repo_flag_refused(self):
        p = self.locks("--json", "--repo", "")
        self.assertEqual(p.returncode, 1)
        self.assertIn("", self.json_of(p)["errors"])

    def test_bad_machine_config_is_an_error_not_a_crash(self):
        self.write(self.machine_config, "locks = [\n")
        p = self.locks("--json")
        self.assertEqual(p.returncode, 1, p.stderr)
        out = self.json_of(p)
        self.assertEqual(out["machine"], {})
        self.assertIn("machine", out["errors"])
        self.assertIn(os.path.realpath(self.main), out["repos"])

    def test_bad_repo_config_is_an_error_not_a_crash(self):
        self.write(self.config_of(self.other), "locks = [\n")
        p = self.locks("--json", "--repo", self.main, "--repo", self.other)
        self.assertEqual(p.returncode, 1, p.stderr)
        out = self.json_of(p)
        self.assertIn(os.path.realpath(self.main), out["repos"])
        self.assertIn(os.path.realpath(self.other), out["errors"])
        self.assertEqual(set(out["machine"]), {"quiet", "suite"})

    def test_text_form_names_the_cap_as_the_board_does(self):
        h = self.start("H", "suite", until=["H"])  # machine quiet shared (cap 2)
        self.started("H")
        p = self.locks()
        self.assertRegex(p.stdout, r"(?m)^machine: quiet shared by proj main since .*\(cap 2\)$")
        self.release("H")
        self.finish(h)

    def test_outside_a_lanes_repo_with_no_repo_flag_prints_machine_only(self):
        p = self.locks("--json", cwd=self.tmp)
        self.assertEqual(p.returncode, 0, p.stderr)
        out = self.json_of(p)
        self.assertEqual(out["repos"], {})
        self.assertEqual(set(out["machine"]), {"quiet", "suite"})


for _name in dir(test_machine_locks.MachineLocks):
    if _name.startswith("test_") and _name not in vars(Locks):
        setattr(Locks, _name, None)
