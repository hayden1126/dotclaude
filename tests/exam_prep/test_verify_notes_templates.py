"""skills/exam-prep/templates/compare-notes.py and fidelity.py: the notes checkers a hub copies
into _build/verify/.

Each runs in a temp hub copied from fixtures/verify-notes (two notes files, their fragments and an
examples.out.md, all matching), as the workflows run it: `python3 -I` from the hub root. Pinned:
each self-test passes on the hub; a clean hub passes; each error the brief names, planted into
the hub's own files, fails the real run with a line naming where and what (a dropped `.rv`, and
a `.rv` on a Not-on banner, among them); braces in math or mid-heading, `x^{.5}`, are read as
text, not as an attribute block; a finished exam's sections, its notes archived a level down, are
listed and not compared; and each self-test
fails when its comparison is made a no-op (NOT CAUGHT) or its plant changes nothing (PLANT DID
NOTHING)."""
import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
TEMPLATES = os.path.join(REPO, "skills", "exam-prep", "templates")
FIXTURE = os.path.join(HERE, "fixtures", "verify-notes")
OWN_PAGE = os.path.join(HERE, "fixtures", "own-page")
FILLED = ("FILLED = {}", 'FILLED = {"value-codes": "notes/01-counting.md"}')
NOOP_COMPARE = ("def compare(notes, out_text, filled, checked=None, old=()):\n",
                "def compare(notes, out_text, filled, checked=None, old=()):\n    return []\n")
NOOP_SPLICE = ("def splice(text, line, start, end, new):\n",
               "def splice(text, line, start, end, new):\n    return text\n")
NOOP_PAIR = ("def compare_pair(md, html, name, ids):\n",
             "def compare_pair(md, html, name, ids):\n    return []\n")
NOOP_FRAG_SPLICE = ("def splice(text, start, end, new):\n",
                    "def splice(text, start, end, new):\n    return text\n")


class Hub(unittest.TestCase):
    FIXTURE = FIXTURE

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.hub = os.path.join(tmp.name, "hub")
        # Symlinks are copied as files, so a write here never reaches a fixture.
        shutil.copytree(self.FIXTURE, self.hub)
        os.makedirs(os.path.join(self.hub, "_build", "verify"), exist_ok=True)

    def install(self, template, name, *edits):
        with open(os.path.join(TEMPLATES, template), encoding="utf-8") as f:
            text = f.read()
        for old, new in edits:
            self.assertEqual(text.count(old), 1, old)
            text = text.replace(old, new)
        with open(os.path.join(self.hub, "_build", "verify", name), "w", encoding="utf-8") as f:
            f.write(text)

    def edit(self, rel, old, new):
        path = os.path.join(self.hub, rel)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(text.count(old), 1, old)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.replace(old, new))

    def run_script(self, name, *args):
        return subprocess.run(["python3", "-I", os.path.join("_build", "verify", name), *args],
                              cwd=self.hub, capture_output=True, text=True)


class CompareNotes(Hub):
    def compare(self, *args):
        self.install("compare-notes.py", "compare_notes.py", FILLED)
        return self.run_script("compare_notes.py", *args)

    def test_the_self_test_passes_and_plants_into_the_hub(self):
        r = self.compare("--self-test")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PASS  the clean sample matches its checker output", r.stdout)
        self.assertIn("PASS  hub: a changed number at examples.out.md:13 25 to 251: caught",
                      r.stdout)
        # The reorder lands in the visit order, the miss a hand-written comparison once had.
        self.assertIn("PASS  hub: a reordered sequence at examples.out.md:33 S, A to A, S: "
                      "caught", r.stdout)
        self.assertTrue(r.stdout.rstrip().endswith("SELF-TEST OK"), r.stdout)

    def test_a_clean_hub_matches(self):
        r = self.compare()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip(), "NOTES MATCH: 2 worked examples, 1 values")

    def test_a_wrong_distance_fails_and_names_where(self):
        # 3 stands nowhere in the checker's section; 1 does, in its trace.
        for wrong in "31":
            with self.subTest(wrong):
                self.edit("notes/02-paths.md", "`G`; distance 2.", f"`G`; distance {wrong}.")
                r = self.compare()
                self.assertEqual(r.returncode, 1)
                self.assertIn('notes/02-paths.md:29 §2.1 ex-2-bfs: the Result reads "visit order '
                              f'`S`, `A`, `B`, `G`; distance {wrong}.", where the checker\'s is "visit '
                              'order `S`, `A`, `B`, `G`; distance 2.": paste it', r.stdout)
                self.edit("notes/02-paths.md", f"`G`; distance {wrong}.", "`G`; distance 2.")

    def test_a_reordered_visit_order_fails(self):
        self.edit("notes/02-paths.md", "visit order `S`, `A`, `B`, `G`",
                  "visit order `S`, `B`, `A`, `G`")
        r = self.compare()
        self.assertEqual(r.returncode, 1)
        lines = r.stdout.splitlines()
        self.assertTrue(lines[:-1], r.stdout)
        self.assertTrue(all(l.startswith("notes/02-paths.md:29 §2.1 ex-2-bfs: ")
                            for l in lines[:-1]), r.stdout)

    def test_an_omitted_value_warns_and_a_wrong_conclusion_is_listed(self):
        r = self.example("Step 1: 40.\n**Result:** 65\n**Conclusion:** 66 in all.",
                         "40 + 25 = 65\n**Result:** 65")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("WARN  notes/01-t.md:3 §1.1 ex-1-t: the notes leave out 25, which", r.stdout)
        self.assertIn("CHECK notes/01-t.md:6 §1.1 ex-1-t: the notes print 66, which the checker's "
                      "section doesn't", r.stdout)

    def test_a_value_outside_the_result_is_listed_not_failed(self):
        # The notes restate a setup number mid-step; the checker prints it once.
        self.edit("notes/01-counting.md", "> Step 1: 5 terms.", "> Step 1: 5 terms, 3 to 7.")
        r = self.compare()
        self.assertEqual((r.returncode, "CHECK" in r.stdout), (0, False), r.stdout)
        self.edit("notes/01-counting.md", "> Step 1: 5 terms, 3 to 7.", "> Step 1: 5 terms, 9 pairs.")
        r = self.compare()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertRegex(r.stdout, r"CHECK notes/01-counting\.md:2\d §1\.1 ex-1-range: the notes print 9, "
                                   "which the checker's section doesn't")
        self.assertEqual(r.stdout.splitlines()[-1],
                         "NOTES MATCH: 2 worked examples, 1 values, 1 CHECK lines to settle")

    def test_where_a_name_counts(self):
        # A bare capital is prose; a trace's names are code, a fence or math.
        checker = "S, A, B\n**Result:** 7"
        for spelt, left in (("`S`, `A`, `B`", False), ("\\(S, A, B\\)", False),
                            ("trace:\n```\nS A B\n```", False), ("S, A, B. A run stops.", True)):
            with self.subTest(spelt):
                r = self.example(f"Step 1: {spelt}\n**Result:** 7", checker)
                self.assertEqual((r.returncode, "CHECK" in r.stdout), (0, False), r.stdout)
                self.assertEqual("the notes leave out S, A, B, which" in r.stdout, left, r.stdout)

    def test_a_formulas_letters_in_math_are_no_names(self):
        self.edit("notes/01-counting.md", "\\(3 + 7 = 10\\)", "\\(A + B = 3 + 7 = 10\\)")
        r = self.compare()
        self.assertEqual((r.returncode, "WARN" in r.stdout), (0, False), r.stdout)
        # In backticks it is a name, and the checker has none.
        self.edit("notes/01-counting.md", "\\(A + B = 3 + 7 = 10\\)", "`A`: \\(3 + 7 = 10\\)")
        self.assertIn("the notes print A, which the checker's section doesn't", self.compare().stdout)

    def example(self, notes, checker, *args):
        """The run over a hub whose one worked example is `notes`, against the checker's `checker`."""
        for name in os.listdir(os.path.join(self.hub, "notes")):
            os.remove(os.path.join(self.hub, "notes", name))
        with open(os.path.join(self.hub, "notes", "01-t.md"), "w", encoding="utf-8") as f:
            f.write("## 1.1 T {#sec-1-t}\n\n> **Worked example 1.1: T** {#ex-1-t}\n"
                    + "".join(f"> {l}".rstrip() + "\n" for l in notes.split("\n")))
        with open(os.path.join(self.hub, "_build", "verify", "examples.out.md"), "w",
                  encoding="utf-8") as f:
            f.write(f"## ex-1-t: T\n\n{checker}\n")
        self.install("compare-notes.py", "compare_notes.py")
        return self.run_script("compare_notes.py", *args)

    def test_correct_notes_pass(self):
        # Each once failed: the letters of a formula whose setup the checker prints, a table with
        # its cost column left out, a citation wrapped over a line, a Result in math or brackets.
        cases = {
            "formula": ("Setup: \\(P = 40\\), \\(Q = 25\\).\nStep 1: \\(P + Q = 65\\).\n**Result:** 65",
                        "P = 40, Q = 25\ntotal = 40 + 25 = 65\n**Result:** 65"),
            "column": ("Setup: `S`-`A` 2, `S`-`B` 5, `A`-`B` 2, `A`-`G` 7, `B`-`G` 5.\n\n"
                       "| Expanded | Frontier |\n| --- | --- |\n| `S` | `A`, `B` |\n"
                       "| `A` | `B`, `G` |\n| `B` | `G` |\n\n**Result:** cost 9",
                       "Edges S-A 2, S-B 5, A-B 2, A-G 7, B-G 5\nTies: A, B, G, S.\n\n"
                       "| Expanded | Frontier |\n| --- | --- |\n| S | A 2, B 5 |\n"
                       "| A | B 4, G 9 |\n| B | G 9 |\n\n**Result:** cost 9"),
            "code": ("```java\nMap<K, V> m\n```\n**Result:** 7", "**Result:** 7"),
            "citation": ("Setup: a rule [D1\np.6].\n**Result:** 7", "**Result:** 7"),
            "step": ("Step 4: go on from Step 2.\n**Result:** 7", "**Result:** 7"),
            "minus": ("**Result:** −3, then 4", "**Result:** −3, then 4"),
            "math": ("**Result:** \\(x_{12} \\le 3\\)", "**Result:** \\(x_{12} \\le 3\\)"),
            "brackets": ("**Result:** [x = 3, y = 4]", "**Result:** [x = 3, y = 4]"),
            "wrapped": ("**Result:** order `S`,\n`A`", "**Result:** order  `S`, `A`"),
            "table after": ("**Result:** 7\n\n| a |\n| --- |\n| 7 |", "**Result:** 7\n| a |\n| --- |\n| 7 |"),
            "figure after": ("**Result:** 7\n<!-- FIG fig-1-t: a drawing -->", "**Result:** 7"),
            "heading": ("**Result:** 7", "### Trace\n```\n# a comment\n```\n**Result:** 7"),
        }
        for name, (notes, checker) in cases.items():
            with self.subTest(name):
                r = self.example(notes, checker)
                self.assertEqual((r.returncode, "CHECK" in r.stdout), (0, False), r.stdout)
                r = self.example(notes, checker, "--self-test")
                self.assertEqual(r.returncode, 0, r.stdout)

    def test_a_constant_or_quoted_code_is_listed_not_failed(self):
        for step in ("\\(P/(k + 3) = 40/5 = 8\\)", "`Map<K, V>`"):
            with self.subTest(step):
                r = self.example(f"Step 1: {step}\n**Result:** 8", "40 / 5 = 8\n**Result:** 8")
                self.assertEqual((r.returncode, r.stdout.count("CHECK notes/")), (0, 1), r.stdout)

    def test_a_result_that_differs_fails(self):
        cases = {
            "after a wrapped citation": ("Setup: a rule [D1\np.6].\n**Result:** 8", "**Result:** 7"),
            "a value printed elsewhere": ("**Result:** 1", "1, then 2\n**Result:** 2"),
            "an order": ("**Result:** `S`, `B`, `A`", "**Result:** `S`, `A`, `B`"),
            "a prime": ("**Result:** `F` = `B'`", "F, B, B'\n**Result:** `F` = `B`"),
            "a word": ("**Result:** not sorted", "**Result:** sorted"),
            "more": ("**Result:** `S`, `A`, `G`", "G\n**Result:** `S`, `A`"),
            "another form": ("**Result:** \\(x \\le 3\\)", "**Result:** x ≤ 3"),
            "no Result": ("Step 1: 7", "**Result:** 7"),
            "a second Result": ("**Result:** 7", "**Result:** 7\n\n**Result:** 8"),
        }
        for name, (notes, checker) in cases.items():
            with self.subTest(name):
                r = self.example(notes, checker)
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn("ex-1-t: the Result reads ", r.stdout)

    def test_a_section_with_no_result_is_listed(self):
        # A label alone, its table under it, is no Result either.
        for checker in ("Order S, A", "Order S, A\n**Result:**\n\n| S | A |"):
            with self.subTest(checker):
                r = self.example("**Result:** `A`, `S`", checker)
                self.assertEqual(r.returncode, 0, r.stdout)
                self.assertIn("CHECK notes/01-t.md:4 §1.1 ex-1-t: the checker's section prints no "
                              "Result", r.stdout)

    def test_a_list_in_code_is_no_citation(self):
        r = self.example("Step 1: `[A 3, B 5]`\n**Result:** 7", "[A 2, B 5]\n**Result:** 7")
        self.assertIn("the notes print 3, which", r.stdout)

    def test_the_self_test_skips_a_hub_with_no_order_to_swap(self):
        r = self.example("\\(P + Q = 65\\)\n**Result:** 65", "40 + 25\n**Result:** 65",
                         "--self-test")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("SKIP  hub: nowhere to plant a reordered sequence", r.stdout)
        self.assertIn("PASS  hub: a changed number at examples.out.md:4 65 to 651: caught", r.stdout)

    def test_units_are_no_names(self):
        r = self.example("**Result:** 25", "25 I/Os for an A+ grade, 1 I/O each\n**Result:** 25")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("the notes leave out 1, which", r.stdout)

    def test_each_result_line_of_a_value_section_is_its_own(self):
        self.edit("_build/verify/examples.out.md", "**Result:** 17576", "**Result:** 17576\n**Result:** 2 × 5 × 7 = 70")
        self.assertIn("doesn't print 2, 5, 7, 70, in that order", self.compare().stdout)
        self.edit("notes/01-counting.md", "To sum a range:", "One case takes \\(N = 2 \\times 5 \\times 7 = 70\\). To sum a range:")
        r = self.compare()
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_an_id_only_section_is_reviewer_checked_not_compared(self):
        # A writer-built example (a proof, a sketch) has nothing for examples.py to compute: its
        # section holds only its id line, so its values are the reviewer's, not the comparison's.
        self.edit("notes/01-counting.md", "## 1.2 Three counting rules",
                  "> **Worked example 1.2: Why pairing works** {#ex-1-why}\n"
                  "> Pair 1 with 7 and 2 with 6: each pair sums to 8, and 3 pairs leave 4.\n\n"
                  "## 1.2 Three counting rules")
        self.edit("_build/verify/examples.out.md", "## value-codes",
                  "## ex-1-why: Why pairing works\n\n## value-codes")
        r = self.compare()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip().splitlines(), [
            "notes/01-counting.md:29 §1.1 ex-1-why: REVIEWER-CHECKED: its examples.out.md section "
            "holds only its id line, so nothing is compared",
            "NOTES MATCH: 3 worked examples (1 reviewer-checked), 1 values"])
        r = self.compare("--self-test")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # A section with any body line is still compared.
        self.edit("_build/verify/examples.out.md", "## ex-1-why: Why pairing works\n",
                  "## ex-1-why: Why pairing works\n\n3 pairs of 8, then 4: 28\n")
        r = self.compare()
        self.assertNotIn("REVIEWER-CHECKED", r.stdout)
        self.assertIn("ex-1-why: the notes print", r.stdout)

    def test_values_todo_and_coverage(self):
        self.install("compare-notes.py", "compare_notes.py")
        r = self.run_script("compare_notes.py")
        self.assertEqual(r.returncode, 1)
        self.assertIn("examples.out.md value-codes: NOT IN FILLED", r.stdout)
        self.edit("notes/01-counting.md", "17576", "17575")
        self.edit("notes/01-counting.md", "To sum a range:", "To sum a range: TODO-VERIFY: n")
        self.edit("notes/01-counting.md", "{#ex-1-range}", "{#ex-1-sum}")
        r = self.compare()
        self.assertEqual(r.returncode, 1)
        self.assertIn("notes/01-counting.md value-codes: the file doesn't print 17576, in that "
                      "order", r.stdout)
        self.assertIn("notes/01-counting.md:13: TODO-VERIFY left", r.stdout)
        self.assertIn("notes/01-counting.md:19 §1.1 ex-1-sum: NO CHECKER SECTION", r.stdout)
        self.assertIn("examples.out.md ex-1-range: NOT IN THE NOTES", r.stdout)

    def test_a_noop_comparison_fails_the_self_test(self):
        self.install("compare-notes.py", "compare_notes.py", FILLED, NOOP_COMPARE)
        r = self.run_script("compare_notes.py", "--self-test")
        self.assertEqual(r.returncode, 1)
        self.assertIn("hub: a changed number at examples.out.md:13 25 to 251: NOT CAUGHT",
                      r.stdout)
        self.assertIn("PASS  the clean sample matches", r.stdout)
        self.assertIn("SELF-TEST FAILED: 4 of the checks", r.stdout)

    def test_a_noop_plant_trips_the_guard(self):
        self.install("compare-notes.py", "compare_notes.py", FILLED, NOOP_SPLICE)
        r = self.run_script("compare_notes.py", "--self-test")
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAIL  sample: PLANT DID NOTHING: a changed number", r.stdout)
        self.assertIn("FAIL  hub: PLANT DID NOTHING: a reordered sequence", r.stdout)
        self.assertIn("SELF-TEST FAILED: 4 of the checks", r.stdout)


class CompareNotesOwnPage(Hub):
    """The own-page layout (FB-183): the finished exam's notes sit in notes/exam1/, while
    examples.out.md, under the kept _build/verify/, still holds its `ex-` and `value-` sections."""
    FIXTURE = OWN_PAGE
    OUT = ("# Worked examples\n\n"
           "## ex-1-range: Summing 3 to 7\n\n5 terms, 3 + 7 = 10, 5 x 10 / 2 = 25\n\n"
           "## ex-4-cut: A two-edge cut\n\ns-a (3), s-b (2)\n3 + 2 = {cut}\n"
           "**Result:** no flow's value exceeds {cut}.\n\n"
           "## value-codes: 3-letter codes\n\n**Result:** 17576\n\n"
           "## value-bound: the cut's bound\n\n**Result:** 5\n")

    def compare(self, codes="notes/01-counting.md", out=None, *args):
        with open(os.path.join(self.hub, "_build", "verify", "examples.out.md"), "w",
                  encoding="utf-8") as f:
            f.write(out or self.OUT.format(cut=5))
        self.install("compare-notes.py", "compare_notes.py",
                     ("FILLED = {}", f'FILLED = {{"value-codes": "{codes}", '
                                     '"value-bound": "notes/04-cuts.md"}'))
        return self.run_script("compare_notes.py", *args)

    def test_the_finished_exams_sections_are_archived_not_compared(self):
        # FILLED names the file where it was, then where it moved to: both are archived.
        for codes in ("notes/01-counting.md", "notes/exam1/01-counting.md"):
            with self.subTest(codes):
                r = self.compare(codes)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(r.stdout, "ARCHIVED ex-1-range: in notes/exam1/\n"
                                           "ARCHIVED value-codes: in notes/exam1/\n"
                                           "NOTES MATCH: 1 worked examples, 1 values, 2 archived\n")

    def test_the_archived_values_are_not_read(self):
        r = self.compare(out=self.OUT.format(cut=5).replace("17576", "1").replace("= 25", "= 26"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_this_exams_example_is_still_compared(self):
        r = self.compare(out=self.OUT.format(cut=6))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("§4.1 ex-4-cut: the notes print 5, which the checker's section doesn't", r.stdout)

    def test_an_id_in_neither_place_still_fails(self):
        self.edit("notes/exam1/01-counting.md", "{#ex-1-range .rv}", "{#ex-1-sum .rv}")
        for codes in ("notes/09-gone.md", "notes/exam1/09-gone.md", "notes/exam2/01-counting.md"):
            with self.subTest(codes):
                r = self.compare(codes)
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertNotIn("ARCHIVED", r.stdout)
                self.assertIn("examples.out.md ex-1-range: NOT IN THE NOTES", r.stdout)
                self.assertIn(f"FILLED value-codes: no notes file {codes}", r.stdout)

    def test_the_self_test_plants_into_this_exams_notes(self):
        r = self.compare("notes/01-counting.md", None, "--self-test")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PASS  hub: a changed number at examples.out.md:11 5 to 51: caught", r.stdout)


class Fidelity(Hub):
    def fidelity(self, *args):
        self.install("fidelity.py", "fidelity.py")
        return self.run_script("fidelity.py", *args)

    def test_the_self_test_passes_and_plants_into_every_fragment(self):
        r = self.fidelity("--self-test")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PASS  the clean sample pair passes", r.stdout)
        for frag in ("sample", "sec1.html", "sec2.html"):
            for what in ("a dropped sentence", "a changed number", "two swapped steps",
                         "a dropped citation"):
                self.assertRegex(r.stdout, rf"PASS  {frag}: {what} \(.*\): caught")
        self.assertTrue(r.stdout.rstrip().endswith("SELF-TEST OK"), r.stdout)

    def test_a_clean_hub_passes_with_step_labels_and_list_numbers_dropped(self):
        r = self.fidelity()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip(), "FIDELITY OK: 2 fragments")
        # A Markdown list number is the renderer's, not content.
        self.edit("notes/02-paths.md", "2. **Ties:**", "7. **Ties:**")
        self.assertEqual(self.fidelity().returncode, 0)

    def test_a_dropped_sentence_fails(self):
        self.edit("_build/frag/sec2.html", "Breadth-first search finds a path with the fewest "
                  "edges. ", "")
        r = self.fidelity()
        self.assertEqual(r.returncode, 1)
        self.assertIn("sec2.html sec-2: text: the fragment drops 'Breadth - first search finds "
                      "a path with the fewest edges'", r.stdout)

    def test_a_changed_number_fails(self):
        self.edit("_build/frag/sec1.html", "<strong>Result:</strong> 25.",
                  "<strong>Result:</strong> 26.")
        r = self.fidelity()
        self.assertEqual(r.returncode, 1)
        self.assertIn("sec1.html sec-1-sums: text: the fragment has '26' where the notes have "
                      "'25'", r.stdout)

    def test_two_swapped_steps_fail(self):
        first = "<li>Put the start on the frontier.</li>"
        second = "<li>Expand the frontier's first node and add its new neighbours.</li>"
        self.edit("_build/frag/sec2.html", first + "\n    " + second, second + "\n    " + first)
        r = self.fidelity()
        self.assertEqual(r.returncode, 1)
        self.assertIn("sec2.html sec-2-bfs: text:", r.stdout)

    def test_a_dropped_citation_fails(self):
        self.edit("_build/frag/sec1.html", ' <a class="slink">D1 p.6</a>', "")
        r = self.fidelity()
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.splitlines()[0],
                         "sec1.html sec-1-rules: citations: the fragment drops D1 p.6")

    def test_a_changed_callout_and_a_missing_fragment_fail(self):
        self.edit("_build/frag/sec2.html", 'class="callout warn"', 'class="callout def"')
        r = self.fidelity()
        self.assertEqual(r.returncode, 1)
        self.assertIn("sec2.html sec-2-bfs: callouts: the fragment drops warn Not on Exam 1",
                      r.stdout)
        # A named section is checked alone.
        self.assertEqual(self.fidelity("sec1").stdout.strip(), "FIDELITY OK: 1 fragments")
        os.remove(os.path.join(self.hub, "_build", "frag", "sec2.html"))
        r = self.fidelity()
        self.assertEqual(r.returncode, 1)
        self.assertIn("notes/02-paths.md: no _build/frag/sec2.html", r.stdout)

    def test_the_self_test_plants_a_dropped_rv(self):
        r = self.fidelity("--self-test")
        self.assertRegex(r.stdout, r"PASS  sample: a dropped \.rv \(.*\): caught \(sample sec-1-order: "
                                   r"callouts: ")
        self.assertIn("SKIP  sec1.html: a dropped .rv: no rv class", r.stdout)

    def test_a_dropped_rv_fails(self):
        self.edit("notes/01-counting.md", "{#ex-1-range}", "{#ex-1-range .rv}")
        self.edit("notes/01-counting.md", "> **Pitfall:** Adding", "> **Pitfall:** {.rv} Adding")
        self.edit("_build/frag/sec1.html", 'class="callout example wex" id="ex-1-range"',
                  'class="callout example wex rv" id="ex-1-range"')
        self.edit("_build/frag/sec1.html", '<div class="callout warn">', '<div class="callout warn rv">')
        self.assertEqual(self.fidelity().stdout.strip(), "FIDELITY OK: 2 fragments")
        self.edit("_build/frag/sec1.html", '<div class="callout warn rv">', '<div class="callout warn">')
        r = self.fidelity()
        self.assertEqual(r.returncode, 1)
        self.assertIn("sec1.html sec-1-rules: callouts: the fragment has warn Pitfall where the notes "
                      "have warn Pitfall rv", r.stdout)
        # Its self-test plants the drop in the hub's own fragment too.
        self.edit("_build/frag/sec1.html", '<div class="callout warn">', '<div class="callout warn rv">')
        self.assertRegex(self.fidelity("--self-test").stdout, r"PASS  sec1\.html: a dropped \.rv \(.*\): caught")

    def test_math_braces_are_text_not_an_attribute_block(self):
        # `x^{.5}` or `y_{#k}` in math, and `x^{.rv}` in a heading, are text: only a block at a
        # line's end or right after a callout's label, after a space, is an attribute block.
        self.edit("notes/01-counting.md", "Step 1: Count its terms: \\(b - a + 1\\).",
                  "Step 1: Count its terms: \\(b - a + 1\\), not \\(x^{.5}\\) or \\(y_{#k}\\).")
        self.edit("_build/frag/sec1.html", "<li>Count its terms: \\(b - a + 1\\).</li>",
                  "<li>Count its terms: \\(b - a + 1\\), not \\(x^{.5}\\) or \\(y_{#k}\\).</li>")
        self.edit("notes/01-counting.md", "## 1.1 Sums of a range {#sec-1-sums}",
                  "## 1.1 Sums of a range, x^{.rv} {#sec-1-sums}")
        self.edit("_build/frag/sec1.html", '<h3 id="sec-1-sums">1.1 Sums of a range</h3>',
                  '<h3 id="sec-1-sums">1.1 Sums of a range, x^{.rv}</h3>')
        r = self.fidelity()
        self.assertEqual(r.stdout.strip(), "FIDELITY OK: 2 fragments", r.stdout + r.stderr)
        self.edit("_build/frag/sec1.html", "\\(x^{.5}\\)", "\\(x^{.7}\\)")
        r = self.fidelity()
        self.assertEqual(r.returncode, 1)
        self.assertIn("sec1.html sec-1-sums: text:", r.stdout)

    def test_a_citation_is_a_manifest_doc_id_outside_code(self):
        # Bare `[D1]` is a citation; `[k - 1]` in code and `[see below]` are text (K68).
        self.edit("notes/01-counting.md", "Step 2: Add the first and the last term.",
                  "Step 2: Add the first and the last term [D1], `xs[k - 1]` [see below].")
        self.edit("_build/frag/sec1.html", "<li>Add the first and the last term.</li>",
                  '<li>Add the first and the last term <a class="slink">D1</a>, '
                  "<code>xs[k - 1]</code> [see below].</li>")
        r = self.fidelity()
        self.assertEqual(r.stdout.strip(), "FIDELITY OK: 2 fragments", r.stdout + r.stderr)
        # A doc id MANIFEST.md lacks is no citation, so its slink is a difference.
        self.edit("MANIFEST.md", "| D1 |", "| L1 |")
        r = self.fidelity()
        self.assertEqual(r.returncode, 1)
        self.assertIn("sec1.html sec-1-sums: citations: the fragment adds D1 p.4", r.stdout)
        os.remove(os.path.join(self.hub, "MANIFEST.md"))
        r = self.fidelity()
        self.assertEqual(r.returncode, 1)
        self.assertIn("no MANIFEST.md", r.stdout)

    def test_a_citation_matches_its_doc_id_in_any_case(self):
        # assemble.py matches a doc id in any case, so `[d1]` against MANIFEST.md's D1 is a
        # citation here too, its slink no added text.
        self.edit("notes/01-counting.md", "Step 2: Add the first and the last term.",
                  "Step 2: Add the first and the last term [d1 p.5].")
        self.edit("_build/frag/sec1.html", "<li>Add the first and the last term.</li>",
                  '<li>Add the first and the last term <a class="slink">d1 p.5</a>.</li>')
        r = self.fidelity()
        self.assertEqual(r.stdout.strip(), "FIDELITY OK: 2 fragments", r.stdout + r.stderr)

    def test_a_wrapped_citation_and_one_in_a_heading_are_citations(self):
        self.edit("notes/01-counting.md", "Step 2: Add the first and the last term.",
                  "Step 2: Add the first and the last term [D1\n  p.5].")
        self.edit("_build/frag/sec1.html", "<li>Add the first and the last term.</li>",
                  '<li>Add the first and the last term <a class="slink">D1 p.5</a>.</li>')
        self.edit("notes/01-counting.md", "> Setup: the range 3 to 7.", "> Setup: the range 3 to 7 [D1\n> p.6].")
        self.edit("_build/frag/sec1.html", "Setup: the range 3 to 7.", 'Setup: the range 3 to 7 <a class="slink">D1 p.6</a>.')
        self.edit("notes/01-counting.md", "To sum a range:", "### To sum a range [D1 p.7]\n\nIn order:")
        self.edit("_build/frag/sec1.html", "<p>To sum a range:</p>",
                  '<h4>To sum a range <a class="slink">D1 p.7</a></h4>\n<p>In order:</p>')
        r = self.fidelity()
        self.assertEqual(r.stdout.strip(), "FIDELITY OK: 2 fragments", r.stdout + r.stderr)
        self.edit("_build/frag/sec1.html", "D1 p.7", "D1 p.8")
        self.assertIn("citations: the fragment has D1 p.8 where the notes have D1 p.7", self.fidelity().stdout)

    def test_a_partial_builds_banners_are_callouts(self):
        for label in ("Under review", "Not written yet"):
            self.edit("notes/01-counting.md", "To sum a range:", f"> **{label}:** back soon.\n\nTo sum a range:")
            self.edit("_build/frag/sec1.html", "<p>To sum a range:</p>",
                      f'<div class="callout warn"><div class="lab">{label}</div><p>back soon.</p></div>\n<p>To sum a range:</p>')
        r = self.fidelity()
        self.assertEqual(r.stdout.strip(), "FIDELITY OK: 2 fragments", r.stdout + r.stderr)

    def test_sub_sup_and_br_are_markup(self):
        self.edit("notes/01-counting.md", "Step 3: Multiply the two and halve the product.",
                  "Step 3: Multiply the two, x<sub>1</sub> times 2<sup>k</sup>,<br>and halve "
                  "the product.")
        self.edit("_build/frag/sec1.html", "<li>Multiply the two and halve the product.</li>",
                  "<li>Multiply the two, x<sub>1</sub> times 2<sup>k</sup>,<br>and halve the "
                  "product.</li>")
        r = self.fidelity()
        self.assertEqual(r.stdout.strip(), "FIDELITY OK: 2 fragments", r.stdout + r.stderr)

    def test_the_in_short_heading_and_a_capital_after_a_label_are_no_change(self):
        self.edit("notes/01-counting.md", "## 1.2 Three counting rules {#sec-1-rules}\n",
                  "## 1.2 Three counting rules {#sec-1-rules}\n\n> **In short:**\n"
                  "> - **Rule:** choices multiply, cases add.\n")
        self.edit("_build/frag/sec1.html", '<h3 id="sec-1-rules">1.2 Three counting rules</h3>',
                  '<h3 id="sec-1-rules">1.2 Three counting rules</h3>\n  <div class="concise">'
                  "<ul><li><strong>Rule:</strong> choices multiply, cases add.</li></ul></div>")
        self.edit("_build/frag/sec1.html", "<p>Adding cases", "<p>adding cases")
        r = self.fidelity()
        self.assertEqual(r.stdout.strip(), "FIDELITY OK: 2 fragments", r.stdout + r.stderr)
        # A capital anywhere else is still a change.
        self.edit("_build/frag/sec1.html", "counts their overlap", "counts Their overlap")
        r = self.fidelity()
        self.assertEqual(r.returncode, 1)
        self.assertIn("the fragment has 'Their' where the notes have 'their'", r.stdout)

    def test_the_planted_dropped_citation_skips_a_figure_caption(self):
        self.edit("notes/01-counting.md", "## 1.1 Sums of a range {#sec-1-sums}\n",
                  "## 1.1 Sums of a range {#sec-1-sums}\n\n<!-- FIG fig-1-pairs: the pairs -->\n")
        self.edit("_build/frag/sec1.html", '<h3 id="sec-1-sums">1.1 Sums of a range</h3>',
                  '<h3 id="sec-1-sums">1.1 Sums of a range</h3>\n  <figure id="fig-1-pairs">'
                  '<svg viewBox="0 0 10 10"></svg><figcaption>Fig 1.1. The pairs. '
                  '<a class="slink">D1 p.5</a></figcaption></figure>')
        r = self.fidelity("--self-test")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PASS  sec1.html: a dropped citation (D1 p.4): caught", r.stdout)

    def test_rv_on_a_not_on_banner_fails(self):
        self.edit("notes/02-paths.md", "> **Not on Exam 1:** bidirectional", "> **Not on Exam 1:** {.rv} bidirectional")
        self.edit("_build/frag/sec2.html", '<div class="callout warn">', '<div class="callout warn rv">')
        r = self.fidelity()
        self.assertEqual(r.returncode, 1)
        self.assertIn("sec2.html sec-2-bfs: the notes put .rv on a line that is no worked example or Pitfall",
                      r.stdout)

    def test_rv_in_a_cut_subsection_fails(self):
        # A subsection whose Depth line reads Not on <exam> leaves the Review view whole, so a .rv
        # in it is misplaced, wherever the Depth line sits; the next subsection is no part of it.
        depth_md = "**Depth:** Not on Exam 1 [D2 p.20].\n\n"
        depth_html = ('<p class="connects"><strong>Depth:</strong> Not on Exam 1 <a class="slink">D2 p.20</a>.'
                      '</p>\n  ')
        self.edit("notes/02-paths.md", "**How it's tested:**", depth_md + "**How it's tested:**")
        self.edit("_build/frag/sec2.html", '<p class="connects"><strong>How it', depth_html
                  + '<p class="connects"><strong>How it')
        self.assertEqual(self.fidelity().returncode, 0, self.fidelity().stdout)
        self.edit("notes/02-paths.md", "{#ex-2-bfs}", "{#ex-2-bfs .rv}")
        self.edit("_build/frag/sec2.html", 'class="callout example wex"', 'class="callout example wex rv"')
        r = self.fidelity()
        self.assertEqual(r.returncode, 1)
        self.assertIn("sec2.html sec-2-bfs: the notes put .rv in sec-2-bfs, whose Depth line (Not on <exam>) "
                      "takes it out of the Review view", r.stdout)

    def test_a_loose_depth_line_cuts_nothing(self):
        # The same pattern as assemble.py, the chassis and verify_page.mjs: `^Depth: Not on \S` on
        # the whitespace-normalised line, so `**Depth:**Not on` (no space) cuts nothing, and a Depth
        # line inside a `>` callout is no subsection's Depth line.
        for md, html in (("**Depth:**Not on Exam 1 [D2 p.20].\n\n",
                          '<p class="connects"><strong>Depth:</strong>Not on Exam 1 <a class="slink">D2 p.20</a>.'
                          '</p>\n  '),
                         ("> **Depth:** Not on Exam 1 [D2 p.20].\n\n",
                          '<div class="callout"><p class="connects"><strong>Depth:</strong> Not on Exam 1 '
                          '<a class="slink">D2 p.20</a>.</p></div>\n  ')):
            with self.subTest(md=md):
                self.setUp()
                self.edit("notes/02-paths.md", "**How it's tested:**", md + "**How it's tested:**")
                self.edit("_build/frag/sec2.html", '<p class="connects"><strong>How it', html
                          + '<p class="connects"><strong>How it')
                self.edit("notes/02-paths.md", "{#ex-2-bfs}", "{#ex-2-bfs .rv}")
                self.edit("_build/frag/sec2.html", 'class="callout example wex"', 'class="callout example wex rv"')
                r = self.fidelity()
                self.assertNotIn("takes it out of the Review view", r.stdout)

    def test_a_noop_rv_plant_trips_the_guard(self):
        self.install("fidelity.py", "fidelity.py",
                     ('        return splice(html, m.start(1), m.end(1), ""), m.group(0)[:40]\n',
                      "        return html, m.group(0)[:40]\n"))
        r = self.run_script("fidelity.py", "--self-test")
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAIL  sample: PLANT DID NOTHING: a dropped .rv", r.stdout)
        self.assertIn("SELF-TEST FAILED: 1 of the checks", r.stdout)

    def test_a_noop_comparison_fails_the_self_test(self):
        self.install("fidelity.py", "fidelity.py", NOOP_PAIR)
        r = self.run_script("fidelity.py", "--self-test")
        self.assertEqual(r.returncode, 1)
        self.assertIn("sample: a dropped sentence ('Search order matters.'): NOT CAUGHT",
                      r.stdout)
        self.assertIn("SELF-TEST FAILED: 13 of the checks", r.stdout)

    def test_a_noop_plant_trips_the_guard(self):
        self.install("fidelity.py", "fidelity.py", NOOP_FRAG_SPLICE)
        r = self.run_script("fidelity.py", "--self-test")
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAIL  sample: PLANT DID NOTHING: a dropped citation", r.stdout)
        self.assertIn("SELF-TEST FAILED: 13 of the checks", r.stdout)


if __name__ == "__main__":
    unittest.main()
