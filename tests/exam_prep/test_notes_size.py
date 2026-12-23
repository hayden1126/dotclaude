"""skills/exam-prep/scripts/notes_size.py (S35, 04-write step 4).

A synthetic hub's notes are measured against the depth caps and the backbone's section ceilings:
each section's words and minutes at assemble.py's READING_RATE (the one constant, imported, not
copied), each subsection over its cap with its id, label, words and cap, a subsection with no Depth
line counted with its cap unknown (a Must-know list neither capped nor listed), a section over its
`Words:` ceiling (a Must-know list and a Not on <exam> subsection outside it), and the total against PLAN.md's `- Notes:` minutes, or caps only when the line
says none or is missing. A subsection runs to the next heading of its level or higher, so a ###
inside it counts; a # line inside a code fence is no heading; comments, attribute blocks and link
targets are no words. --section N limits it to one file and prints no total. It never blocks: exit 0
over every cap, 2 on bad usage (no notes, no file for --section, a file that isn't UTF-8)."""
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPTS = os.path.join(REPO, "skills", "exam-prep", "scripts")
SCRIPT = os.path.join(SCRIPTS, "notes_size.py")


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SCRIPTS, f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def words(n, word="widget"):
    return " ".join([word] * n)


SEC1 = f"""# §1 Widgets

{words(10)}

## 1.1 Nesting {{#sec-1-nest}}

**Depth:** Know cold [D1 p.2]

> **In short:**
> - **Rule:** {words(3)}

{words(950)}

### A worked case

{words(40)}

## 1.2 Labels {{#sec-1-labels}}

**Depth:** Recognize (inferred: one slide)

> **In short:**
> - **Rule:** {words(3)}

{words(90)}
<!-- {words(500)} -->

## 1.3 Loose ends {{#sec-1-loose}}

{words(30)} [see §1.1](#sec-1-nest) {{#set-x-a .rv}}

```
# {words(5)}
```

## 1.4 Must know {{#sec-1-must-know}}

- {words(20)}
"""

SEC2 = f"""# §2 Gadgets

## 2.1 Gears {{#sec-2-gears}}

**Depth:** Use

{words(4)}

> **In short:**
> - **Rule:** {words(3)}

{words(325)}

## 2.2 Old gears {{#sec-2-old}}

**Depth:** Not on Exam 1

{words(140)}
"""

BACKBONE = """# Backbone: WID 101 Exam 1

## §1 Widgets (`sec-1`, file `notes/01-widgets.md`, full)

- Words: 550

## §2 Gadgets (`sec-2`, file `notes/02-gadgets.md`, full)

- Words: 1,200
"""


class NotesSize(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, "notes"))
        os.makedirs(os.path.join(self.root, "_build"))
        self.write("notes/01-widgets.md", SEC1)
        self.write("notes/02-gadgets.md", SEC2)
        self.write("_build/backbone.md", BACKBONE)
        self.write("PLAN.md", "# Plan\n\n- Notes: 10 minutes of reading\n")

    def write(self, rel, text):
        with open(os.path.join(self.root, rel), "w", encoding="utf-8") as f:
            f.write(text)

    def run_it(self, *args):
        r = subprocess.run([sys.executable, "-I", SCRIPT, "--root", self.root, *args],
                           capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout, r.stderr

    def test_the_rate_is_assembles_own(self):
        self.assertIs(load("notes_size").READING_RATE, load("assemble").READING_RATE)
        with open(SCRIPT, encoding="utf-8") as f:
            text = f.read()
        self.assertNotRegex(text, r"READING_RATE\s*=\s*\d")
        with open(SCRIPT, "rb") as f:
            self.assertTrue(f.readline().startswith(b"#!/usr/bin/python3 -I"))
        self.assertTrue(os.access(SCRIPT, os.X_OK))

    def test_sections_subsections_and_the_total(self):
        rc, out, err = self.run_it()
        self.assertEqual((rc, err), (0, ""), out)
        ns = load("notes_size")
        counted = {k: ns.count_words(v) for k, v in (("1", SEC1), ("2", SEC2))}
        # §1: the heading words and the intro, 1.1 with its ###, 1.2 (its comment no words), 1.3
        # (its link target and attribute block dropped, its fenced # line counted as text), 1.4.
        self.assertIn(f"§1 Widgets (notes/01-widgets.md): {counted['1']:,} words, "
                      f"{counted['1'] / 150:.1f} min; ceiling 550", out)
        nest = ns.count_words(SEC1[SEC1.index("## 1.1"):SEC1.index("## 1.2")])
        self.assertGreater(nest, 990)  # the ### part counts toward 1.1
        self.assertIn(f"  over its cap: sec-1-nest, Know cold, {nest:,} words, cap 550 "
                      f"({round(100 * (nest - 550) / 550)}% over)", out)
        self.assertNotIn("sec-1-labels", out)  # 104 words, under Recognize's 120: the comment isn't read
        self.assertIn("  cap unknown: sec-1-loose (no Depth line), ", out)
        self.assertNotIn("sec-1-must-know", out)
        # The ceiling holds the capped subsections' words: the title, the intro and the Must-know
        # list are read (the section's minutes) but sit under no cap.
        capped = sum(ns.count_words(SEC1[SEC1.index(a):SEC1.index(b)])
                     for a, b in (("## 1.1", "## 1.2"), ("## 1.2", "## 1.3"), ("## 1.3", "## 1.4")))
        self.assertLess(capped, counted["1"])
        self.assertIn(f"  over its ceiling: {capped:,} words in its capped subsections, ceiling 550 "
                      f"({round(100 * (capped - 550) / 550)}% over)", out)
        # §2: 2.1 under Use's 350, 2.2 under Not on <exam>'s 150, the section under 1,200.
        self.assertIn(f"§2 Gadgets (notes/02-gadgets.md): {counted['2']:,} words", out)
        self.assertNotIn("sec-2-", out)
        total = counted["1"] + counted["2"]
        self.assertIn(f"Total: {total:,} words, {total / 150:.1f} min at 150 words a minute; PLAN.md's "
                      f"Notes: 10 minutes of reading: {total / 150 - 10:.1f} min over", out)

    def test_the_ceiling_counts_the_capped_subsections(self):
        # Two Recognize subsections of 110 words each sit under a 240-word ceiling (03-backbone sums
        # the caps); the title, a 20-word intro and a 60-word Must-know list don't count toward it.
        self.write("notes/03-sprockets.md", f"""# §3 Sprockets

{words(20)}

## 3.1 Teeth {{#sec-3-teeth}}

**Depth:** Recognize

{words(107)}

## 3.2 Pitch {{#sec-3-pitch}}

**Depth:** Recognize

{words(107)}

## 3.3 Must know {{#sec-3-must-know}}

- {words(60)}
""")
        self.write("_build/backbone.md", BACKBONE + "\n## §3 Sprockets (`sec-3`, file `notes/03-sprockets.md`, full)\n\n- Words: 240\n")
        rc, out, _ = self.run_it("--section", "3")
        self.assertEqual(rc, 0)
        sec = out.split("§3 Sprockets", 1)[1]
        self.assertNotIn("over its cap", sec)
        self.assertNotIn("over its ceiling", sec)
        whole = load("notes_size").count_words(open(os.path.join(self.root, "notes/03-sprockets.md")).read())
        self.assertGreater(whole, 240)  # the section's whole-file words still print, as its reading time
        self.assertIn(f"(notes/03-sprockets.md): {whole:,} words, {whole / 150:.1f} min; ceiling 240", out)

    def test_a_not_on_subsection_is_no_part_of_the_ceiling(self):
        # 04-write keeps a Not on <exam> subsection uncut (FB-121), so it sits outside the ceiling,
        # as a Must-know list does; over its own 150 cap it is still reported.
        self.write("notes/04-cogs.md", f"""# §4 Cogs

## 4.1 Spokes {{#sec-4-spokes}}

**Depth:** Use

{words(340)}

## 4.2 Old spokes {{#sec-4-old}}

**Depth:** Not on Exam 1

{words(500)}
""")
        self.write("_build/backbone.md", BACKBONE + "\n## §4 Cogs (`sec-4`, file `notes/04-cogs.md`, full)\n\n- Words: 350\n")
        rc, out, _ = self.run_it("--section", "4")
        self.assertEqual(rc, 0)
        self.assertNotIn("over its ceiling", out)
        self.assertIn("  over its cap: sec-4-old, Not on <exam>, ", out)

    def test_a_depth_line_is_read_as_the_other_readers_read_it(self):
        # Whitespace-normalised, a space after the label's colon: `**Depth:**Not on` reads as
        # assemble.py, fidelity.py, the chassis and verify_page.mjs read it, as no Not on line.
        ns = load("notes_size")
        for line, label in (("**Depth:**  Not on   Exam 1", "Not on <exam>"),
                            ("  **Depth:**\tUse", "Use"),
                            ("**Depth:** Know  cold", "Know cold"),
                            ("**Depth:**Not on Exam 1", None),
                            ("**Depth:**Use", None),
                            ("**Depth:** Not on", None),
                            ("**Depth:** Useful", None)):
            with self.subTest(line):
                _, subs = ns.parse(f"# §1 Widgets\n\n## 1.1 Pegs {{#sec-1-pegs}}\n\n{line}\n\n{words(5)}\n")
                self.assertEqual(subs[0]["label"], label)

    def test_a_missing_box_and_a_box_before_its_small_case_are_named(self):
        _, out, _ = self.run_it()
        self.assertIn("  box first: sec-1-nest, Know cold: ", out)
        self.assertNotIn("box first: sec-1-labels", out)  # a Recognize subsection has no small case
        self.assertIn("  no box: sec-1-loose ", out)
        self.assertNotIn("sec-2-gears", out)
        for clean in ("no box: sec-1-must-know", "no box: sec-2-old"):
            self.assertNotIn(clean, out)
        ns = load("notes_size")
        box = "> **In short:**\n> | n | sum |\n> | --- | --- |\n> | 3 | 6 |\n"
        for body, want in ((f"**Depth:** Use\n\n{box}", "first"), (f"**Depth:** Use\n\nA case.\n\n{box}", "after"),
                           (f"**Depth:** Use\n\n<!-- FIG fig-1-peg: three pegs -->\n\n{box}", "after"),
                           ("**Depth:** Use\n\nA case.\n", None)):
            with self.subTest(body):
                self.assertEqual(ns.parse(f"## 1.1 Pegs {{#sec-1-pegs}}\n\n{body}")[1][0]["box"], want)

    def test_each_cap_by_label(self):
        ns = load("notes_size")
        self.assertEqual(ns.CAPS, {"Know cold": 550, "Use": 350, "Recognize": 120, "Not on <exam>": 150})
        self.write("notes/02-gadgets.md", SEC2.replace(words(325), words(700)).replace(words(140), words(300)))
        rc, out, _ = self.run_it()
        self.assertEqual(rc, 0)
        self.assertIn("  over its cap: sec-2-gears, Use, ", out)
        self.assertIn("  over its cap: sec-2-old, Not on <exam>, ", out)

    def test_caps_only_with_no_minutes(self):
        for plan, said in (("- Notes: none: caps only\n", "PLAN.md's Notes: none: caps only"),
                           ("# Plan\n", "PLAN.md has no `- Notes:` line: caps only"),
                           ("- Notes: a while\n", "PLAN.md's `- Notes: a while` is neither")):
            with self.subTest(plan=plan):
                self.write("PLAN.md", plan)
                rc, out, err = self.run_it()
                self.assertEqual(rc, 0, err)
                self.assertIn(said, out)
                self.assertNotIn(" min over", out)
        self.write("PLAN.md", "- Notes: 60 minutes of reading\n")
        rc, out, _ = self.run_it()
        self.assertRegex(out, r"Notes: 60 minutes of reading: \d+\.\d min to spare")

    def test_no_backbone_or_no_words_line_means_no_ceiling(self):
        self.write("_build/backbone.md", BACKBONE.replace("- Words: 1,200\n", ""))
        rc, out, _ = self.run_it()
        self.assertEqual(rc, 0)
        self.assertRegex(out, r"§2 Gadgets \(notes/02-gadgets.md\): [\d,]+ words, \d+\.\d min; no ceiling")
        os.remove(os.path.join(self.root, "_build", "backbone.md"))
        rc, out, _ = self.run_it()
        self.assertEqual(rc, 0)
        self.assertIn("no _build/backbone.md: no section ceilings", out)
        self.assertNotIn("over its ceiling", out)

    def test_one_section(self):
        rc, out, err = self.run_it("--section", "2")
        self.assertEqual((rc, err), (0, ""))
        self.assertIn("§2 Gadgets", out)
        self.assertNotIn("§1 Widgets", out)
        self.assertNotIn("Total:", out)

    def test_bad_usage(self):
        rc, _, err = self.run_it("--section", "7")
        self.assertEqual(rc, 2)
        self.assertIn("no notes/07-<slug>.md", err)
        with open(os.path.join(self.root, "notes", "01-widgets.md"), "wb") as f:
            f.write("caf\xe9".encode("latin-1"))
        rc, _, err = self.run_it()
        self.assertEqual(rc, 2)
        self.assertIn("isn't UTF-8", err)
        with tempfile.TemporaryDirectory() as empty:
            r = subprocess.run([sys.executable, "-I", SCRIPT, "--root", empty], capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)
            self.assertIn("no notes/NN-<slug>.md files", r.stderr)


if __name__ == "__main__":
    unittest.main()
