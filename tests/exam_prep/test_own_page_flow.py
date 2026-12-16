"""11-next-exam's own-page flow, end to end (FB-183): the real scripts on one hub, in the order the
workflow runs them.

On a temp copy of fixtures/own-page, with the extracts, renders and matrix rows the whole-hub checks
need added, the archived exam's solutions file moved beside its extract as step 5 item 4 says, and
the checker's templates filled the way a hub fills them, the new exam's build runs every script that
reads `notes/`, `_build/frag/`, `_build/extract/` or `_build/solutions/`: `examples.py`,
`compare_notes.py` and `fidelity.py` (each one's self-test first), `selftest.py` (an assertion for
each official part, the archived ones kept, PARTS from `extract_check.py --parts`), `set_key.py` (an
archived set and a new one), `extract_check.py`, `coverage_check.py`, the questions check
(`mock_leak.py --hub .`), `notes_size.py`, `assemble.py` and `linkcheck.py` (the notes and the page).
Each passes, and `examples.out.md` is the one examples.py wrote, never a file the test wrote. One
answers file, HWS, solves the archived set and a kept one, so it stays whole at the top level with
its Key cell as it was. Then the hub is restored for a cumulative exam as "Restore the archive" says
(the files, the backbone's rows from the finished exam's backbone, the links, FILLED), and the same
scripts pass again, with no `ARCHIVED` line. In both states a fault in the new exam's part of the hub
still fails its check.

A second run covers archived material that enters the exam after the own page is built: one archived
extract comes back to the top level with its solutions file, its blocks get matrix rows, and a new
section with new ids teaches from it, while the archived notes stay where they are. The same
scripts pass, then the restore runs on that hub, where the returned files are already at the top
level and a block both sections use names both in its row, and they pass again. `verify_page.mjs`
reads the built page and `--steps`' file alone, and needs a browser, so it isn't run here."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(os.path.dirname(os.path.dirname(HERE)), "skills", "exam-prep")
OWN_PAGE = os.path.join(HERE, "fixtures", "own-page")
SITE = os.path.join(HERE, "fixtures", "site")
EARLIER = "https://claude.ai/artifact/00000000-notes"
FOLDERS = ("notes", "_build/frag", "_build/extract", "_build/solutions")
# Written for the whole page by a build, so a restore deletes them from the archive, never moves them.
REBUILT = re.compile(r"examnav\.html|step-.*\.html|step-figs\.js|steps\.json|combined\.md")

# The archived exam's example, with a value a notes table copied, and this exam's.
EXAMPLES = '''    section("ex-1-range", "Summing 3 to 7")
    a, b = 3, 7
    n, ends = b - a + 1, a + b
    assert n * ends // 2 == sum(range(a, b + 1)), "the pairing rule"
    emit(f"Range {a} to {b}.")
    emit()
    row("Step", "Working")
    row("---", "---")
    row(1, f"{n} terms")
    row(2, f"{a} + {b} = {ends}")
    row(3, f"{n} x {ends} / 2 = {n * ends // 2}")
    emit(f"\\n**Result:** {n * ends // 2}")
    section("value-codes", "3-letter codes over 26 letters")
    emit(f"**Result:** {26 ** 3}")
    section("ex-4-cut", "A two-edge cut")
    cut = {"s-a": 3, "s-b": 2}
    emit(", ".join(f"{e} ({c})" for e, c in cut.items()))
    emit(" + ".join(map(str, cut.values())) + f" = {sum(cut.values())}")
    emit(f"\\n**Result:** {sum(cut.values())}")
'''

# The self-test keeps the archived exam's assertions beside this exam's.
SELF_TEST = '''    check("HW1 Q1a [HWS p.1]", sum(range(3, 8)), 25)
    check("HW1 Q1b [HWS p.1]", 9 * 9, 81)
    check("HW2 Q1 [HWS p.2]", 3 + 2, 5)
    skip("HW2 Q2 [HWS p.2]", "explain")
'''
# set_key.py's SETS holds the archived exam's set and this exam's.
SET_VALUES = '''    value("HW1", "Q1a", str(sum(range(3, 8))))
    value("HW1", "Q1b", str(9 * 9))
    value("HW2", "Q1", str(3 + 2))
'''
QUESTION = "Find the largest flow that the network below can carry from its source to its sink."
HW2 = f"""# HW2

### [HW2 Q1] Flows
Pages: [HW2 p.1]
"{QUESTION}"
**Shape:** compute

### [HW2 Q2] Cuts
Pages: [HW2 p.2]
"Explain why no cut of the network has a smaller capacity than the flow you found."
**Shape:** explain
"""
HW2_SOLUTIONS = """# HW2 solutions

### [HW2 Q1] Flows
Solution [HWS p.2]: 5.

### [HW2 Q2] Cuts
Solution [HWS p.2]: every unit of flow crosses each cut.
"""
# The answers file solves the archived HW1 and the kept HW2: its own file holds its pages in full.
HWS = """# HWS

### [HWS p.1] Homework 1
"Q1a: 25. Q1b: 81."

### [HWS p.2] Homework 2
"Q1: 5. Q2: every unit of flow crosses each cut."
"""
HWS_ROW = "| HWS | `sources/homework/hws.pdf` | staff | 2 | in | yes | for HW1, HW2 | yes | both homeworks' solutions |\n"
GRAPHS = """# §2 Graphs

## 2.1 Walks {#sec-2-walks}

A **walk** follows edges from node to node [D8 p.1].

<!-- FIG fig-2-walk: step-through, two walks on a triangle -->
"""
GRAPHS_HTML = """<section class="note" id="sec-2">
  <h2><span class="n">§2</span> Graphs</h2>
  <h3 id="sec-2-walks">2.1 Walks</h3>
  <p>A <strong>walk</strong> follows edges from node to node <a class="slink">D8 p.1</a>.</p>
  <!-- FIG fig-2-walk: step-through, two walks on a triangle -->
</section>
"""

# What `git show exam/exam1:_build/backbone.md` would print: the finished exam's backbone.
TAG_SECTIONS = """## §1 Counting (`sec-1`, file `notes/01-counting.md`, full)

Words: 300

| § | Title | id | Sources | Practice | How it's tested |
|---|---|---|---|---|---|
| 1.1 | Sums of a range | `sec-1-sums` | D1 pp.3-4 | HW1 Q1a | compute a sum |
| 1.2 | Three counting rules | `sec-1-rules` | D1 p.6 | HW1 Q1b | pick a rule |
| 1.3 | Must know | `sec-1-must-know` | summary | | checklist |

- Lettered sets: `set-rules-a` .. `-c`, the counting rules.
- Worked examples: `ex-1-range` Worked example 1.1: "Summing 3 to 7".

## §2 Graphs (`sec-2`, file `notes/02-graphs.md`, full)

Words: 300

| § | Title | id | Sources | Practice | How it's tested |
|---|---|---|---|---|---|
| 2.1 | Walks | `sec-2-walks` | D8 pp.1-3 | | trace a walk |

"""
TAG_ROWS = """| D1 (all) | | 1.1, 1.2 |
| HW1 Q1a | | 1.1 |
| HW1 Q1b | | 1.2 |
| D8 pp.1-3 | | 2.1 |
"""
MATRIX_HEAD = "| Source block range | → | Subsection |\n|---|---|---|\n"

# The section a build adds when the archived HW1 enters the exam after the own page is built: new
# ids, taught from HW1's returned extract, its example's inputs fresh.
RANGES = """# §5 Ranges

A range sum adds consecutive integers.

## 5.1 Summing a range {#sec-5-range}

**Depth:** Use

> **In short:**
> - **Rule:** multiply the count of terms by the sum of the two ends, then halve it.
> - **Trap:** the count includes both ends.

A **range sum** adds every integer from a to b, both ends included [HW1 p.1].

> **Worked example 5.1: Summing 4 to 9** {#ex-5-range .rv}
> Setup: the range 4 to 9.
> Step 1: The range has 6 terms.
> Step 2: The ends sum to 4 + 9 = 13.
> Step 3: The sum is 6 x 13 / 2 = 39.
> **Result:** 39.

**How it's tested:** compute a range sum. Practice: [HW1 Q1a].

## 5.2 Must know {#sec-5-must-know}

- **Range sum:** the count times the sum of the ends, halved ([§5.1](#sec-5-range))
"""
RANGES_HTML = """<section class="note" id="sec-5">
  <h2><span class="n">§5</span> Ranges</h2>
  <p>A range sum adds consecutive integers.</p>
  <h3 id="sec-5-range">5.1 Summing a range</h3>
  <p class="connects"><strong>Depth:</strong> Use</p>
  <div class="concise"><ul>
    <li><strong>Rule:</strong> multiply the count of terms by the sum of the two ends, then halve it.</li>
    <li><strong>Trap:</strong> the count includes both ends.</li>
  </ul></div>
  <p>A <strong>range sum</strong> adds every integer from a to b, both ends included <a class="slink">HW1 p.1</a>.</p>
  <details class="callout example wex rv" id="ex-5-range">
  <summary><span class="lab">Worked example 5.1</span><span class="wex-t">Summing 4 to 9</span></summary>
  <p>Setup: the range 4 to 9.</p>
  <ol class="steps"><li>The range has 6 terms.</li><li>The ends sum to 4 + 9 = 13.</li><li>The sum is 6 x 13 / 2 = 39.</li></ol>
  <p><strong>Result:</strong> 39.</p>
  </details>
  <p class="connects"><strong>How it's tested:</strong> compute a range sum. Practice: <a class="slink">HW1 Q1a</a>.</p>
  <h3 id="sec-5-must-know">5.2 Must know</h3>
  <ul>
    <li><strong>Range sum:</strong> the count times the sum of the ends, halved (<a class="xref" href="#sec-5-range">§5.1</a>)</li>
  </ul>
</section>
"""
RANGES_REGISTRY = """## §5 Ranges (`sec-5`, file `notes/05-ranges.md`, full)

Words: 300

| § | Title | id | Sources | Practice | How it's tested |
|---|---|---|---|---|---|
| 5.1 | Summing a range | `sec-5-range` | HW1 p.1 | HW1 Q1a | compute a sum |
| 5.2 | Must know | `sec-5-must-know` | summary | | checklist |

- Worked examples: `ex-5-range` Worked example 5.1: "Summing 4 to 9".

"""
RANGES_EXAMPLE = '''    section("ex-5-range", "Summing 4 to 9")
    a, b = 4, 9
    n, ends = b - a + 1, a + b
    assert n * ends // 2 == sum(range(a, b + 1)), "the pairing rule"
    emit(f"Range {a} to {b}.")
    emit(f"{n} terms")
    emit(f"{a} + {b} = {ends}")
    emit(f"{n} x {ends} / 2 = {n * ends // 2}")
    emit(f"\\n**Result:** {n * ends // 2}")
'''


def blocks(doc, pages):
    """An extract of a paged doc, one block a page."""
    return f"# {doc}\n\n" + "".join(f"### [{doc} p.{p}] Page {p}\nText.\n\n" for p in range(1, pages + 1))


class OwnPageFlow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.hub = os.path.join(tmp.name, "hub")
        shutil.copytree(OWN_PAGE, self.hub)
        # The fixture holds one extract of each kind; extract_check.py reads every in-scope row.
        self.write("_build/extract/d9.md", blocks("D9", 10))
        self.write("_build/extract/d10.md", blocks("D10", 8))
        self.write("_build/extract/hw2.md", HW2)
        self.write("_build/solutions/hw2.md", HW2_SOLUTIONS)
        # One answers file solves the archived set and the kept one, so it stays at the top level.
        self.write("_build/solutions/hws.md", HWS)
        self.write("_build/solutions/hw1.md", self.read("_build/solutions/hw1.md").replace("[HW1 p.2]", "[HWS p.1]"))
        self.edit("MANIFEST.md", "| 2 | out (Exam 1) | yes | inline |", "| 2 | out (Exam 1) | no, attempted | |")
        self.write("MANIFEST.md", self.read("MANIFEST.md") + HWS_ROW)
        self.write("_build/extract/exam1/d1.md", blocks("D1", 8))
        self.edit("_build/extract/exam1/hw1.md", "### [HW1 Q1a] A range sum\n",
                  "### [HW1 Q1a] A range sum\nPages: [HW1 p.1]\n")
        self.edit("_build/extract/exam1/hw1.md", "### [HW1 Q1b] Counting\n",
                  "### [HW1 Q1b] Counting\nPages: [HW1 p.2]\n")
        for doc, pages in (("D1", 8), ("D8", 6), ("D9", 10), ("D10", 8), ("HW1", 2), ("HW2", 2), ("HWS", 2)):
            for p in range(1, pages + 1):
                self.write(f"_build/pages/{doc}/p-{p}.png", "")
        self.edit("_build/backbone.md", "| D8 pp.4-6 | | 3.1 |\n",
                  "| D8 pp.4-6 | | 3.1 |\n| D9 (all) | | 3.1 |\n| D10 (all) | | 4.1 |\n"
                  "| HW2 Q1 | | 3.1 |\n| HW2 Q2 | | 4.1 |\n")
        self.write("notes/exam1/02-graphs.md", GRAPHS)
        self.write("_build/frag/exam1/sec2.html", GRAPHS_HTML)
        shutil.copytree(os.path.join(SITE, "_build", "img"), self.path("_build/img"))
        # The fixture's fragments have In short boxes its notes lack: fidelity.py compares the two.
        for rel, after, items in (
                ("notes/exam1/01-counting.md", "## 1.1 Sums of a range {#sec-1-sums}\n",
                 "> - **Rule:** the first n integers sum to \\(\\frac{n(n+1)}{2}\\).\n"
                 "> - **Why:** pairing the first term with the last gives pairs of equal sums.\n"
                 "> - **Trap:** a range from a to b has \\(b - a + 1\\) terms, not \\(b - a\\).\n"),
                ("notes/03-flows.md", "**Depth:** Use\n",
                 "> - **Rule:** every node but s and t passes on all the flow it takes in.\n"
                 "> - **Trap:** an edge into s takes value away from the flow.\n"),
                ("notes/04-cuts.md", "**Depth:** Know cold\n",
                 "> - **Rule:** a cut's capacity sums the capacities of the edges from S to T.\n"
                 "> - **Why:** all flow from s to t crosses the cut on those edges.\n")):
            self.edit(rel, after, f"{after}\n> **In short:**\n{items}")
        self.edit("notes/04-cuts.md", "Step 1: the cut's", "Step 1: The cut's")
        # Step 5 item 4: the solutions file of a set whose extract is archived moves beside it, and
        # a new section links an archived one by the earlier page's URL.
        os.makedirs(self.path("_build/solutions/exam1"))
        os.rename(self.path("_build/solutions/hw1.md"), self.path("_build/solutions/exam1/hw1.md"))
        self.edit("notes/04-cuts.md", "It builds on [§3.1](#sec-3-networks).",
                  f"It builds on [§3.1](#sec-3-networks). Sums come from [§1.1]({EARLIER}#sec-1-sums).")
        built = 'It builds on <a class="xref" href="#sec-3-networks">§3.1</a>.'
        self.edit("_build/frag/sec4.html", built,
                  built + f' Sums come from <a href="{EARLIER}#sec-1-sums">§1.1</a>.')
        self.install("verify-examples.py", "examples.py", r"    # ---- Fill in: one block.*?\n    pass\n", EXAMPLES)
        self.install("compare-notes.py", "compare_notes.py", r"^FILLED = \{\}\n",
                     'FILLED = {"value-codes": "notes/exam1/01-counting.md"}\n')
        fill = r"    # ---- Fill in: import the reference.*?\n    pass\n"
        self.install("verify-selftest.py", "selftest.py", fill, SELF_TEST)
        self.edit("_build/verify/selftest.py", "\nPARTS = None ", "\nPARTS = " + self.script("extract_check.py", "--parts").strip() + " ")
        self.install("verify-set-key.py", "set_key.py", fill, SET_VALUES)
        self.edit("_build/verify/set_key.py", "\nSETS = [] ", '\nSETS = ["HW1", "HW2"] ')
        self.install("fidelity.py", "fidelity.py", r"\A", "")

    def path(self, rel):
        return os.path.join(self.hub, rel)

    def read(self, rel):
        with open(self.path(rel), encoding="utf-8") as f:
            return f.read()

    def write(self, rel, text):
        os.makedirs(os.path.dirname(self.path(rel)), exist_ok=True)
        with open(self.path(rel), "w", encoding="utf-8") as f:
            f.write(text)

    def edit(self, rel, old, new):
        text = self.read(rel)
        self.assertEqual(text.count(old), 1, old)
        self.write(rel, text.replace(old, new))

    def install(self, template, name, marker, filled):
        with open(os.path.join(SKILL, "templates", template), encoding="utf-8") as f:
            text, n = re.subn(marker, lambda m: filled, f.read(), flags=re.S | re.M)
        self.assertEqual(n, 1, marker)
        self.write(f"_build/verify/{name}", text)

    def run_one(self, script, *args):
        """(exit code, output) of one script, run from the hub root as the workflow runs it."""
        r = subprocess.run(["python3", "-I", script, *args], cwd=self.hub, capture_output=True, text=True,
                           timeout=60)
        return r.returncode, r.stdout + r.stderr

    def passes(self, script, *args):
        rc, out = self.run_one(script, *args)
        self.assertEqual(rc, 0, f"{script}\n{out}")
        return out

    def script(self, name, *args):
        """passes() for a script of the skill's scripts/ folder."""
        return self.passes(os.path.join(SKILL, "scripts", name), *args)

    def run_scripts(self, docs, unread, sections, examples=("ex-1-range", "value-codes", "ex-4-cut")):
        """Every check the flow runs, each passing, with each doc of `docs` checked against its
        extract, none of `unread` named, and the page, the fragments and the notes read for
        `sections` alone, and the checker's output holding `examples`; compare_notes.py's output."""
        out = self.path("_build/verify/examples.out.md")
        if os.path.exists(out):
            os.remove(out)
        self.assertIn(f"wrote examples.out.md, {len(examples)} sections", self.passes("_build/verify/examples.py"))
        self.assertEqual(re.findall(r"^## ([\w-]+):", self.read("_build/verify/examples.out.md"), re.M),
                         list(examples))
        self.assertIn("SELF-TEST OK", self.passes("_build/verify/compare_notes.py", "--self-test"))
        compared = self.passes("_build/verify/compare_notes.py")
        extracts = self.passes(os.path.join(SKILL, "scripts", "extract_check.py"))
        for doc in docs:
            self.assertRegex(extracts, rf"(?m)^{doc}: (\d+) pages in scope, \1 rendered, \1 with a block")
        for doc in unread:
            self.assertNotIn(doc, extracts)
        self.assertIn(" 0 unmapped", self.passes(os.path.join(SKILL, "scripts", "coverage_check.py")))
        self.assertIn(f"{len(sections)} files, ", self.script("linkcheck.py"))
        self.assertEqual(self.script("extract_check.py", "--parts"), "4\n")
        self.assertIn("3 checks, 1 skipped, 0 course examples: ALL PASS\n", self.passes("_build/verify/selftest.py"))
        keyed = self.passes("_build/verify/set_key.py")
        self.assertIn("SET OK: HW1: 2 of 2 parts computed\n", keyed)
        self.assertIn("SET OK: HW2: 1 of 2 parts computed; from the notes: Q2\n", keyed)
        self.assertEqual(self.script("mock_leak.py", "--hub", "."),
                         f"QUESTIONS OK: {len(sections)} pages checked against 3 question files\n")
        self.assertEqual(re.findall(r"^§(\d+) ", self.script("notes_size.py"), re.M), sections)
        self.assertIn("SELF-TEST OK", self.passes("_build/verify/fidelity.py", "--self-test"))
        self.assertEqual(self.passes("_build/verify/fidelity.py"), f"FIDELITY OK: {len(sections)} fragments\n")
        self.script("assemble.py")
        self.assertEqual(re.findall(r'<section class="note" id="sec-(\d+)"', self.read("_build/notes.html")),
                         [*sections, str(int(sections[-1]) + 1)])  # the source key is the last section
        self.script("linkcheck.py", "--html", "_build/notes.html")
        return compared

    def faults_fail(self, *more):
        """In this state too, a real fault fails its check: a kept set's part with no solutions
        block, an archived part the self-test or set_key.py no longer asserts, a kept set's
        question copied into the notes, and each of `more` in the same form."""
        scripts = os.path.join(SKILL, "scripts")
        for rel, old, new, run, message in (
                ("_build/solutions/hw2.md", HW2_SOLUTIONS[HW2_SOLUTIONS.index("### [HW2 Q2]"):], "",
                 [os.path.join(scripts, "extract_check.py")], "NO SOLUTION BLOCK: write its solution or"),
                ("_build/verify/selftest.py", '    check("HW1 Q1b [HWS p.1]", 9 * 9, 81)\n', "",
                 ["_build/verify/selftest.py"], "COVERS 3 OF 4 OFFICIAL PARTS"),
                ("_build/verify/set_key.py", '    value("HW1", "Q1b", str(9 * 9))\n', "",
                 ["_build/verify/set_key.py"], "HW1 NO SHAPE Q1b"),
                ("notes/03-flows.md", "# §3 Flows\n", f"# §3 Flows\n\n{QUESTION}\n",
                 [os.path.join(scripts, "mock_leak.py"), "--hub", "."], "notes/03-flows.md"),
                *more):
            with self.subTest(rel, message=message):
                good = self.read(rel)
                self.edit(rel, old, new)
                rc, out = self.run_one(*run)
                self.assertEqual(rc, 1, out)
                self.assertIn(message, out)
                self.write(rel, good)

    def restore(self):
        """"Restore the archive" for the one archived exam, its items 1 to 4, then the step-through
        the next build writes again (06-site step 2). A file an earlier return brought back is at the
        top level already, and a folder it emptied is gone, as git leaves it."""
        for folder in FOLDERS:
            old = f"{folder}/exam1"
            if not os.path.isdir(self.path(old)):
                continue
            for name in sorted(os.listdir(self.path(old))):
                if REBUILT.fullmatch(name):
                    os.remove(self.path(f"{old}/{name}"))
                    continue
                self.assertFalse(os.path.lexists(self.path(f"{folder}/{name}")), name)
                os.rename(self.path(f"{old}/{name}"), self.path(f"{folder}/{name}"))
            os.rmdir(self.path(old))
        self.edit("_build/backbone.md", "## §3 Flows", TAG_SECTIONS + "## §3 Flows")
        self.restore_rows()
        self.edit("notes/04-cuts.md", f"({EARLIER}#sec-1-sums)", "(#sec-1-sums)")
        self.edit("_build/frag/sec4.html", f'<a href="{EARLIER}#sec-1-sums">', '<a class="xref" href="#sec-1-sums">')
        self.edit("_build/verify/compare_notes.py", '"notes/exam1/01-counting.md"', '"notes/01-counting.md"')
        for name in ("step-fig-2-walk.html", "step-figs.js", "steps.json"):
            shutil.copy(os.path.join(SITE, "_build", "frag", name), self.path(f"_build/frag/{name}"))
        # Step 4: the cumulative exam's MANIFEST.md takes the old rows back in.
        self.write("MANIFEST.md", self.read("MANIFEST.md").replace("| out (Exam 1) |", "| in |"))

    def restore_rows(self):
        """The tag's matrix rows put back: one replaces a skip row for its blocks, and joins its
        sections to those of a later section's row for them."""
        for row in reversed(TAG_ROWS.splitlines(keepends=True)):
            blocks_cell, sections = re.fullmatch(r"\| (.+) \| \| (.+) \|\n", row).groups()
            now = re.search(rf"(?m)^\| {re.escape(blocks_cell)} \| \| (.+) \|\n", self.read("_build/backbone.md"))
            if now is None:
                self.edit("_build/backbone.md", MATRIX_HEAD, MATRIX_HEAD + row)
            elif now.group(1).startswith("skip "):
                self.edit("_build/backbone.md", now.group(0), row)
            else:
                self.edit("_build/backbone.md", now.group(0), f"| {blocks_cell} | | {sections}, {now.group(1)} |\n")

    def return_hw1(self):
        """The archived HW1 enters the exam after the own page is built: its extract comes back
        with its solutions file (step 5 item 4's return) and its row goes back `in`, its blocks get
        matrix rows, and a new section teaches from it. The archived notes stay."""
        for folder in ("_build/extract", "_build/solutions"):
            os.rename(self.path(f"{folder}/exam1/hw1.md"), self.path(f"{folder}/hw1.md"))
        os.rmdir(self.path("_build/solutions/exam1"))
        self.edit("MANIFEST.md", "| 2 | out (Exam 1) | no, attempted |", "| 2 | in | no, attempted |")
        self.edit("_build/backbone.md", "| D8 pp.1-3 |",
                  "| HW1 Q1a | | 5.1 |\n| HW1 Q1b | | skip (on Exam 1's page) |\n| D8 pp.1-3 |")
        self.edit("_build/backbone.md", "## Cross-section links", RANGES_REGISTRY + "## Cross-section links")
        self.write("notes/05-ranges.md", RANGES)
        self.write("_build/frag/sec5.html", RANGES_HTML)
        self.edit("_build/verify/examples.py", EXAMPLES, EXAMPLES + RANGES_EXAMPLE)

    def test_the_own_page_then_the_restore(self):
        new, old = ["D8", "D9", "D10", "HW2", "HWS"], ["D1", "HW1"]
        self.assertEqual(self.run_scripts(new, ["D1:", "HW1"], ["3", "4"]),
                         "ARCHIVED ex-1-range: in notes/exam1/\n"
                         "ARCHIVED value-codes: in notes/exam1/\n"
                         "NOTES MATCH: 1 worked examples, 0 values, 2 archived\n")
        self.faults_fail()
        self.restore()
        self.assertEqual(self.run_scripts(new + old, [], ["1", "2", "3", "4"]),
                         "NOTES MATCH: 2 worked examples, 1 values\n")
        self.faults_fail()

    def test_archived_material_enters_after_the_build_then_the_restore(self):
        examples = ["ex-1-range", "value-codes", "ex-4-cut", "ex-5-range"]
        # The new section is compared with the checker like any other, though it teaches what an
        # archived one does.
        wrong = ("notes/05-ranges.md", "> **Result:** 39.", "> **Result:** 38.",
                 ["_build/verify/compare_notes.py"], "ex-5-range: the notes print 38 where the checker has 39")
        coverage = [os.path.join(SKILL, "scripts", "coverage_check.py")]
        docs = ["D8", "D9", "D10", "HW1", "HW2", "HWS"]
        self.return_hw1()
        self.assertEqual(self.run_scripts(docs, ["D1:"], ["3", "4", "5"], examples),
                         "ARCHIVED ex-1-range: in notes/exam1/\n"
                         "ARCHIVED value-codes: in notes/exam1/\n"
                         "NOTES MATCH: 2 worked examples, 0 values, 2 archived\n")
        self.assertEqual(sorted(os.listdir(self.path("notes/exam1"))), ["01-counting.md", "02-graphs.md"])
        # A returned block needs its row, the ones the new section leaves out too.
        self.faults_fail(wrong, ("_build/backbone.md", "| HW1 Q1b | | skip (on Exam 1's page) |\n", "",
                                 coverage, "HW1 Q1b"))
        with self.subTest("the extract came back without its solutions file"):
            os.makedirs(self.path("_build/solutions/exam1"))
            os.rename(self.path("_build/solutions/hw1.md"), self.path("_build/solutions/exam1/hw1.md"))
            rc, out = self.run_one(os.path.join(SKILL, "scripts", "extract_check.py"))
            self.assertEqual(rc, 1, out)
            self.assertIn("NO SOLUTION BLOCK", out)
            os.rename(self.path("_build/solutions/exam1/hw1.md"), self.path("_build/solutions/hw1.md"))
            os.rmdir(self.path("_build/solutions/exam1"))
        self.restore()
        self.assertIn("\n| HW1 Q1a | | 1.1, 5.1 |\n| HW1 Q1b | | 1.2 |\n", self.read("_build/backbone.md"))
        self.assertEqual(self.run_scripts(["D1", *docs], [], ["1", "2", "3", "4", "5"], examples),
                         "NOTES MATCH: 3 worked examples, 1 values\n")
        self.faults_fail(wrong, ("_build/backbone.md", "| HW1 Q1a | | 1.1, 5.1 |\n", "", coverage, "HW1 Q1a"))

    def test_an_archived_example_is_compared_again_once_restored(self):
        # The archive's values aren't read; after the restore a wrong one fails.
        self.edit("notes/exam1/01-counting.md", "> **Result:** 25.", "> **Result:** 26.")
        self.passes("_build/verify/examples.py")
        self.assertIn("ARCHIVED ex-1-range", self.passes("_build/verify/compare_notes.py"))
        self.restore()
        self.passes("_build/verify/examples.py")
        r = subprocess.run(["python3", "-I", "_build/verify/compare_notes.py"], cwd=self.hub,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("ex-1-range: the notes print 26 where the checker has 25", r.stdout)


if __name__ == "__main__":
    unittest.main()
