"""skills/exam-prep/scripts/cram_check.py and templates/cram-order.md.tmpl (08-practice step 7).

The fixture cram order (tests/exam_prep/fixtures/mock/cram-order.md) passes against the sample
hub's assembled notes page, and so does the template with its placeholders filled in order; the
raw template fails on them. The template's intro adds the timed practice and the mocks after the
ranking with "plus" in each combination (a mock never ranks, FB-196), and it gives one timed
practice line after the last tier: for the first set PLAN.md's Timed practice line names (the
staff practice papers first, then the sets not attempted) whose MANIFEST.md row isn't
`attempted`, and none when none is left. Broken one way at a time, the fixture fails naming the line: a
tier's minutes that aren't its rows' sum, a tier with no rows or out of order, a row out of
order, off the format, outside a tier or repeating a section, an id the notes page lacks, two
link bases or one that isn't https://, no Skip line, a tier after Tonight, no Tonight or one with no item, another heading, no title, no
tier at all, an intro whose total or tier count isn't the tiers', and a bad link on any line; a
notes link in angle brackets, with a title in single quotes or parentheses, split across lines,
as a raw <a> or a bare URL is refused by its own name. With --plain (plain-text notes), rows name
their section as text and the same checks hold, no link allowed. An order with no depth label on
any row (written before S33) passes with one WARN; one labelled row makes every row need one but
a Must-know list's (id ending -must-know), which has no Depth line; a label on one (an order written
before round 3) passes with one WARN naming the 10-polish box pass, and the map shows it unlabelled.
A row's needs (K52) pass when an earlier row reads each one, in its tier or an earlier one, or the
Read already line lists it, and fail naming the line, the need and the fix when only a later row
reads it, no row does, or it is the row itself; a need whose id the notes page lacks fails like any
link, and a needs list or Read already line off the format fails by its own name, in both link and
plain-text forms. The sample hub's cram order, whose rows name their needs, passes. The short plan
fails when its minutes aren't its rows' sum or are over 75, it has no rows, it comes before the
intro (named so, not as a missing intro) or after a tier, it appears twice, a row is out of its own numbering or repeats a section in it, or a row's need
is read only by the tiers (and a tier row's only by the short plan). An order with the old Out of
time line and no short plan passes with one WARN naming 10-polish, the line still linking a
Must-know list; one with both fails, and one with neither. A `**Then timed practice:**` line
passes as the mock line does, and the map leaves both out; a link on a later line of either one's
paragraph is no notes link, and one past its blank line is. The map's own renderer (K02) runs here:
*italics* and [bracketed] text pass, and Markdown the map can't render, a link with no #id, a
MathJax macro that makes HTML, a TODO-VERIFY or a Skip line that runs on fail, naming the line (not
with plain-text notes, which have no map). An optional `**Lecture plan:**` line (FB-031) passes
after the intro and before the short plan (before Tier 1 in an order written before it), and the
map leaves it out; a second one, one before the intro or in a section, or one off its form fails,
and the template gives it as an optional slot in that place; trailing whitespace on it or on the
intro line doesn't refuse it. The optional day lines pass in that same place and the map leaves them
out; a day out of order, a date that is none or doesn't rise, minutes that aren't its rows' and
practice's sum, a row skipped, unknown or left over, or a line off its form fails. A tier's or the
short plan's heading with trailing whitespace
keeps every tier and its rows in the map, as unpadded, so a TODO-VERIFY under it still fails. A missing file, or one that isn't UTF-8, is bad usage."""
import contextlib
import importlib.util
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SKILL = os.path.join(REPO, "skills", "exam-prep")
CRAM_CHECK = os.path.join(SKILL, "scripts", "cram_check.py")
TEMPLATE = os.path.join(SKILL, "templates", "cram-order.md.tmpl")
FIXTURE = os.path.join(REPO, "tests", "exam_prep", "fixtures", "mock", "cram-order.md")
SITE = os.path.join(REPO, "tests", "exam_prep", "fixtures", "site")
BASE = "https://claude.ai/artifact/00000000-notes"


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class Cram(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        root = os.path.join(cls.tmp, "site")
        shutil.copytree(SITE, root)
        spec = importlib.util.spec_from_file_location("assemble", os.path.join(SKILL, "scripts", "assemble.py"))
        assemble = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(assemble)
        with contextlib.redirect_stdout(io.StringIO()):
            assert assemble.main(["--root", root]) == 0
        cls.notes = os.path.join(root, "_build", "notes.html")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def run_on(self, text, notes=None):
        path = os.path.join(self.tmp, "cram-order.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        r = subprocess.run([sys.executable, CRAM_CHECK, path, "--notes", notes or self.notes],
                           capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout, r.stderr

    def edited(self, *edits):
        text = read(FIXTURE)
        for old, new in edits:
            self.assertIn(old, text)
            text = text.replace(old, new, 1)
        return text

    def fails(self, text, message, line=None):
        rc, out, err = self.run_on(text)
        self.assertEqual(rc, 1, out + err)
        self.assertIn(message, err)
        self.assertNotIn("CRAM OK", out)
        if isinstance(line, str):  # the line of the first line holding this marker
            line = next(k for k, t in enumerate(text.splitlines(), 1) if line in t)
        if line is not None:
            self.assertIn(f"cram-order.md:{line}: {message}", err)

    def test_the_fixture_passes(self):
        rc, out, err = self.run_on(read(FIXTURE))
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(out.strip(), "CRAM OK: short plan 3 rows, 30 min; 2 tiers, 5 rows, 70 min; 9 links into the notes")

    def test_the_template_filled_in_order_passes(self):
        text = read(TEMPLATE)
        text = text[text.index("-->\n") + 4:]
        read_slot = re.search(r"\{\{NOTHING, OR [^{}]+\}\}", text).group(0)
        fills = {"{{NOTES URL}}": [BASE] * 6,
                 "{{ID}}": ["sec-2-walks", "sec-2-basics", "sec-2-walks", "sec-2-basics", "sec-1-rules"],
                 "{{MUST-KNOW ID}}": ["sec-1-must-know"], "{{SHORT MINUTES}}": ["15", "15"],
                 "{{MINUTES}}": ["10", "5", "30", "10", "20", "15", "15"],
                 "{{N.K}}": ["2.2", "1.3", "2.1", "2.2", "2.1", "1.2"], "{{TOTAL}}": ["45"], "{{TIERS}}": ["2"],
                 "{{DEPTH LABEL}}": ["Use", "Know cold", "Use", "Recognize"], read_slot: ["nothing"]}
        for slot, values in fills.items():
            for v in values:
                self.assertIn(slot, text)
                text = text.replace(slot, v, 1)
        for slot in set(re.findall(r"\{\{[^{}]+\}\}", text)):
            text = text.replace(slot, "x")
        rc, out, err = self.run_on(text)
        self.assertEqual(rc, 0, err)
        self.assertIn("CRAM OK: short plan 2 rows, 15 min; 2 tiers, 3 rows, 45 min", out)
        # Row 2's need is row 1; pointed at row 3's section instead, it fails.
        later = text.replace(f"needs: [§2.1]({BASE}#sec-2-basics)", f"needs: [§1.2]({BASE}#sec-1-rules)")
        self.assertNotEqual(later, text)
        rc, out, err = self.run_on(later)
        self.assertEqual(rc, 1, out)
        self.assertIn("needs §1.2 (#sec-1-rules), which no earlier row reads", err)

    def test_the_raw_template_fails_on_its_placeholders(self):
        self.fails(read(TEMPLATE), "a {{ placeholder is left")

    def test_the_templates_intro_never_says_a_mock_ranks_the_order(self):
        # FB-196: a generated mock never ranks the order. The intro's practice slot adds the timed
        # practice and the mocks after the ranking with "plus", in each combination, and with
        # neither adds nothing.
        text = read(TEMPLATE)
        text = text[text.index("-->\n") + 4:]
        intro = text[text.index("The night before"):text.index("\nRead in order")]
        slot = re.search(r"\{\{ONE OF, BY WHAT FOLLOWS THE TIERS: ([^{}]+)\}\}", intro, re.S)
        self.assertTrue(slot, intro)
        cases = dict(c.split(": ", 1) for c in re.sub(r"\s+", " ", slot.group(1)).split(" | "))
        self.assertEqual(cases, {"A TIMED PRACTICE LINE": ", plus the timed practice below",
                                 "MOCKS": ", plus each mock below",
                                 "BOTH": ", plus the timed practice and each mock below",
                                 "NEITHER": "nothing"})
        ranking = re.search(r"\{\{THE\s+RANKING SOURCE: [^{}]+\}\}", intro).group(0)
        for case, words in cases.items():
            with self.subTest(case):
                line = re.sub(r"\s+", " ", intro.replace(ranking, "points per minute")
                              .replace(slot.group(0), "" if words == "nothing" else words))
                line = line.replace("{{TOTAL}}", "45").replace("{{TIERS}}", "2").replace("{{EXAM}}", "Exam 1")
                self.assertNotIn("{{", line)
                self.assertNotRegex(line, r"ranked by [^,.]*(each mock|timed practice)")
                self.assertTrue(line.endswith("ranked by points per minute" + ("" if words == "nothing" else words) + "."),
                                line)

    def test_the_template_gives_one_timed_practice_line_after_the_last_tier(self):
        # The approved item: the Timed practice line lists the staff practice papers and the sets
        # the student hasn't attempted, staff papers first, each group most exam-like first; ONE
        # line, for the first set on it whose MANIFEST.md row isn't `attempted` (none left, no
        # line), after the last reading tier, its own paragraph.
        text = read(TEMPLATE)
        text = text[text.index("-->\n") + 4:]
        slots = re.findall(r"\{\{ONLY WITH A TIMED PRACTICE LINE IN PLAN\.md[^{}]*\}\}", text)
        self.assertEqual(len(slots), 1, slots)
        slot = re.sub(r"\s+", " ", slots[0])
        self.assertIn("ONE LINE, FOR THE FIRST SET IT NAMES WHOSE MANIFEST.md ROW ISN'T `attempted`", slot)
        self.assertIn("NONE LEFT, NO LINE", slot)
        self.assertIn("THE STAFF PRACTICE PAPERS FIRST", slot)
        self.assertNotIn("ELSE THE SETS", slot)
        self.assertNotIn("PER SET", slot)
        self.assertIn("**Then timed practice:**", slot)
        last_tier = max(m.start() for m in re.finditer(r"^## Tier \d", text, re.M))
        self.assertLess(last_tier, text.index(slots[0]))
        self.assertLess(text.index(slots[0]), text.index("**Skip:**"))

    def test_each_rule(self):
        row4 = f"4. [§1.2 Rules]({BASE}#sec-1-rules) (15 min)"
        row2 = next(k for k, t in enumerate(read(FIXTURE).splitlines(), 1) if t.startswith("3. [§1.1 Sums]"))
        cases = [
            (("## Tier 1: Traces and counts (45 min)", "## Tier 1: Traces and counts (50 min)"),
             "the tier says 50 min, its rows sum to 45", "## Tier 1:"),
            (("## Tier 2: Rules (25 min)", "## Tier 3: Rules (25 min)"), "tier 3 where tier 2 belongs", "## Tier 3:"),
            ((row4, row4.replace("4.", "6.")), "row 6 where row 4 belongs", "[§1.2 Rules]"),
            ((row4, row4.replace(" (15 min)", "")), "a row is K. [§x.y Title]", "[§1.2 Rules]"),
            ((row4, row4.replace("#sec-1-rules", "#sec-1-sums")), f"#sec-1-sums again (line {row2})", "[§1.2 Rules]"),
            ((row4, row4.replace("#sec-1-rules", "#sec-1-ruels")), "#sec-1-ruels isn't an id in the notes page",
             "[§1.2 Rules]"),
            (("## Short plan (30 min)", "## Short plan (35 min)"), "the short plan says 35 min, its rows sum to 30",
             "## Short plan"),
            (("## Short plan (30 min)", "## Short plan (80 min)"), "the short plan is 80 min: at most 75",
             "## Short plan"),
            (("## Short plan (30 min)", "## Shortlist (30 min)"), "no ## Short plan (M min) section", None),
            (("2. [§1.3 Must know]", "4. [§1.3 Must know]"),
             "row 4 where row 2 belongs (the short plan numbers its rows from 1)", "4. [§1.3 Must know]"),
            (("#sec-1-must-know) (5 min)", "#sec-2-walks) (5 min)"),
             "#sec-2-walks again (line 12): read each section once in the short plan", "2. [§1.3 Must know]"),
            (("## Tier 2: Rules (25 min)", "## Tier 2: Rules (25 min)\n\n## Short plan (5 min)"),
             "a second ## Short plan section (line 8): keep one", "## Short plan (5 min)"),
            (("**Skip:** nothing", "Nothing to skip"), "no **Skip:** line", None),
            (("## Tonight", "## Tier 3: Tonight (0 min)"), "the last section is ## Tonight", None),
            (("## Tonight", "## Tonight\n\n## Tier 3: Late (5 min)"), "a tier after ## Tonight", "## Tier 3: Late"),
            (("## Tier 2: Rules (25 min)", "## Tier 2: Rules (25 min)\n\n## Extra"), "a heading that is neither",
             "## Extra"),
            (("# Cram order: GRF101 Midterm 1", "# GRF101 cram"), "the file starts with its # Cram order:", 1),
            (("each mock below.", "each mock below {{TOTAL}}."), "a {{ placeholder is left", "{{TOTAL}}"),
            (("70 minutes in 2 tiers", "90 minutes in 2 tiers"), "the intro says 90 minutes in 2 tiers, the tiers make 70",
             "minutes in"),
            (("70 minutes in 2 tiers", "70 minutes in 3 tiers"), "the intro says 70 minutes in 3 tiers", "minutes in"),
            (("70 minutes in 2 tiers", "seventy minutes"), "no intro line naming the total", None),
            (("**Skip:** nothing", f"**Skip:** [§3]({BASE}#sec-3-gone)"), "#sec-3-gone isn't an id in the notes page",
             "**Skip:**"),
            (("read the loop, don't write it.", f"read the loop; see [§2]({BASE}#sec-2-nope)."),
             "#sec-2-nope isn't an id in the notes page", "#sec-2-nope"),
            (("Read in order and stop", "Read in order, then\n[§3](https://claude.ai/artifact/00000000-notes#sec-3-must-know). Stop"),
             "#sec-3-must-know isn't an id in the notes page", "#sec-3-must-know"),
            (("## Tier 2: Rules (25 min)", "### Aside\n\n## Tier 2: Rules (25 min)"), "a heading that is neither",
             "### Aside"),
            (("**Skip:** nothing", f'**Skip:** [§3]({BASE}#sec-3-gone "gone")'), "#sec-3-gone isn't an id", "**Skip:**"),
            (("**Skip:** nothing", f"**Skip:** [§3]({BASE}#sec-3-gone 'gone')"), "a notes link written", "**Skip:**"),
            (("**Skip:** nothing", f"**Skip:** [§3]({BASE}#sec-3-gone (gone))"), "a notes link written", "**Skip:**"),
            (("**Skip:** nothing", f"**Skip:** [§3](\n{BASE}#sec-3-gone)"), "a notes link written (a link split",
             "**Skip:**"),
            (("**Skip:** nothing", f'**Skip:** <a href="{BASE}#sec-3-gone">§3</a>'), "a notes link written (a raw <a>",
             "**Skip:**"),
            (("**Skip:** nothing", f"**Skip:** §3, {BASE}#sec-3-gone"), "a notes link written (a bare URL", "**Skip:**"),
            (("**Skip:** nothing", "**Skip:** [§3][s3]"), "a reference-style link or an autolink", "**Skip:**"),
            (("**Skip:** nothing", f"**Skip:** <{BASE}#sec-3-gone>"), "a reference-style link or an autolink",
             "**Skip:**"),
            ((f"4. [§1.2 Rules]({BASE}#sec-1-rules)", f"- [§1.2 Rules]({BASE}#sec-1-rules)"),
             "a row is K. [§x.y Title](URL#id) (m min): the one thing, numbered", "[§1.2 Rules]"),
            (("**Skip:** nothing", f"[§2.4 Extra]({BASE}#sec-2-basics) (30 min): more.\n\n**Skip:** nothing"),
             "a row is K. [§x.y Title](URL#id) (m min): the one thing, numbered `K.`", "[§2.4 Extra]"),
            ((f"4. [§1.2 Rules]({BASE}#sec-1-rules)", f"   4. [§1.2 Rules]({BASE}#sec-1-rules)"),
             "a row is K. [§x.y Title](URL#id) (m min): the one thing, numbered", "[§1.2 Rules]"),
        ]
        for case in cases:
            *edits, message, line = case
            with self.subTest(message):
                self.fails(self.edited(*edits), message, line)

    def test_a_notes_link_in_angle_brackets_is_refused_by_its_own_name(self):
        rc, _, err = self.run_on(self.edited(("**Skip:** nothing", f"**Skip:** [§3](<{BASE}#sec-3-gone>)")))
        self.assertEqual(rc, 1)
        self.assertIn("a notes link written", err)
        self.assertNotIn("autolink", err)

    def test_tonight_with_no_item(self):
        text = read(FIXTURE)
        for tail in ("## Tonight\n", "## Tonight\n\nGet some sleep.\n"):
            with self.subTest(tail=tail):
                self.fails(text[:text.index("## Tonight")] + tail, "## Tonight has no - item", None)

    def plain(self):
        return self.plain_of(read(FIXTURE))

    def plain_of(self, text):
        """A cram order as plain-text notes write it: rows and needs name sections as text."""
        text = re.sub(r"^(\d+\. )\[(§[\d.]+ [^\]]+)\]\([^)]*\)", r"\1\2", text, flags=re.M)
        text = re.sub(r"\[(§[\d.]+)\]\([^)]*\)", r"\1", text)  # a needs link, as text
        return text

    def run_plain(self, text):
        path = os.path.join(self.tmp, "cram-order.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        r = subprocess.run([sys.executable, CRAM_CHECK, path, "--plain", "--notes", os.path.join(self.tmp, "none.html")],
                           capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout, r.stderr

    def test_plain_text_notes(self):
        rc, out, err = self.run_plain(self.plain())
        self.assertEqual(rc, 0, err)
        self.assertIn("CRAM OK: short plan 3 rows, 30 min; 2 tiers, 5 rows, 70 min; sections named as text", out)
        rc, out, err = self.run_plain(self.plain().replace("4. §1.2 Rules", "4. §1.2 Rules (counting)", 1))
        self.assertEqual(rc, 0, err)
        for edit, message in (
                (("4. §1.2 Rules", "4. §1.1 Sums"), ": §1.1 again"),
                (("4. §1.2 Rules", f"4. [§1.2 Rules]({BASE}#sec-1-rules)"), "a row is K. §x.y Title (m min)"),
                (("**Skip:** nothing", f"**Skip:** [§3]({BASE}#sec-3-gone)"), "a notes link, with plain-text notes"),
                (("(20 min)", "(25 min)"), "the short plan says 30 min, its rows sum to 35"),
                (("4. §1.2 Rules", "- §1.2 Rules"), "a row is K. §x.y Title (m min): the one thing, numbered"),
                (("4. §1.2 Rules", "4) §1.2 Rules"), "a row is K. §x.y Title (m min): the one thing, numbered")):
            with self.subTest(message):
                text = self.plain()
                self.assertIn(edit[0], text)
                rc, out, err = self.run_plain(text.replace(edit[0], edit[1], 1))
                self.assertEqual(rc, 1, out)
                self.assertIn(message, err)

    def test_a_row_with_no_depth_label_or_more_than_its_words(self):
        # The label's words alone, then a colon (S33), as assemble.py's map reads it: the
        # statement it rests on or an "(inferred: ...)" note after it fails here, at step 7.1.
        message = "no depth label (Know cold, Use, Recognize or Not on <exam>, its words alone, then a colon)"
        for old, new in (("Use: a walk count", "a walk count"),
                         ("Use: a walk count", "Use (inferred: no statement): a walk count"),
                         ("Use: a walk count", "Used: a walk count")):
            with self.subTest(new):
                self.fails(self.edited((old, new)), message, "[§2.2 Walks]")
        rc, out, err = self.run_on(self.edited(("Use: a walk count", "Not on Midterm 1: a walk count")))
        self.assertEqual(rc, 0, err)
        rc, out, err = self.run_plain(self.plain().replace("Use: which rule", "which rule", 1))
        self.assertEqual(rc, 1, out)
        self.assertIn(message, err)

    def test_a_must_know_row_carries_no_depth_label(self):
        # A Must-know list has no Depth line (S33), so its row (id ending -must-know) carries no
        # label while the other rows do; any other row with none still fails, and the map shows the
        # Must-know row with no label.
        text = read(FIXTURE)
        self.assertRegex(text, r"#sec-1-must-know\) \(5 min\): the range sum")
        rc, out, err = self.run_on(text)
        self.assertEqual((rc, err), (0, ""))
        rc, out, err = self.run_plain(self.plain())
        self.assertEqual((rc, err), (0, ""))
        self.fails(self.edited(("Know cold: the degrees sum", "the degrees sum")),
                   "no depth label (Know cold, Use, Recognize or Not on <exam>", "1. [§2.1 Basics]")
        spec = importlib.util.spec_from_file_location("cram_check", CRAM_CHECK)
        cram_check = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cram_check)
        drawn = []
        block = cram_check.map_block(cram_check.numbered(text), drawn)
        self.assertEqual(drawn, [])
        item = next(t for t in block.splitlines() if "#sec-1-must-know" in t)
        self.assertTrue(item.endswith("§1.3 Must know</a></li>"), item)
        self.assertIn("§2.1 Basics</a> (Know cold)</li>", block)

    def test_a_link_title_passes_only_on_a_line_the_map_leaves_out(self):
        link = f'[§1.3]({BASE}#sec-1-must-know "the list")'
        rc, out, err = self.run_on(self.edited(("printed: not yet).", "printed: not yet). " + link)))
        self.assertEqual((rc, err), (0, ""))
        self.fails(self.edited(("on the exam.\n", f"on the exam, but see {link}.\n")),
                   "`](` in", "**Skip:**")

    def test_a_must_know_row_with_a_depth_label_passes_with_one_warn(self):
        # Before round 3 a labelled order labelled every row, Must-know rows included: such an
        # order still passes (FB-015), with one WARN naming the 10-polish box pass that drops the
        # label, and the map drops it too, showing the one thing alone.
        message = "a Must-know list's row carries no depth label: drop it, 10-polish box pass"
        text = self.edited(("#sec-1-must-know) (5 min): the range sum",
                            "#sec-1-must-know) (5 min): Know cold: the range sum"))
        old = text.replace("#sec-2-must-know) (5 min): the degree", "#sec-2-must-know) (5 min): Use: the degree", 1)
        self.assertNotEqual(old, text)  # both Must-know rows labelled, as a pre-round-3 order is
        for order in (text, old):
            rc, out, err = self.run_on(order)
            self.assertEqual(rc, 0, err)
            warns = [line for line in err.splitlines() if "WARN" in line]
            self.assertEqual(len(warns), 1, err)
            self.assertIn(message, warns[0])
        spec = importlib.util.spec_from_file_location("cram_check", CRAM_CHECK)
        cram_check = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cram_check)
        drawn = []
        block = cram_check.map_block(cram_check.numbered(old), drawn)
        self.assertEqual(drawn, [])
        item = next(t for t in block.splitlines() if "#sec-1-must-know" in t)
        self.assertIn("<li><b>the range sum and the three rules</b>", item)
        self.assertTrue(item.endswith("§1.3 Must know</a></li>"), item)
        self.assertNotIn("Know cold: the range sum", block)
        plain = self.plain()
        self.assertRegex(plain, r"Must know \(5 min\): the range sum")
        rc, out, err = self.run_plain(plain.replace("Must know (5 min): the range sum",
                                                    "Must know (5 min): Recognize: the range sum", 1))
        self.assertEqual(rc, 0, err)
        self.assertEqual(err.count("WARN"), 1, err)
        self.assertIn(message, err)

    def test_a_cram_order_written_before_s33_passes_with_one_warn(self):
        # No row carries a label: the order predates S33 and passes, warning once that 10-polish
        # adds them. One labelled row makes every other row need its label again.
        unlabelled = re.sub(r"(\(\d+ min\): )(Know cold|Use|Recognize): ", r"\1", read(FIXTURE))
        self.assertNotRegex(unlabelled, r"min\): (Know cold|Use|Recognize):")
        rc, out, err = self.run_on(unlabelled)
        self.assertEqual(rc, 0, err)
        self.assertIn("CRAM OK: short plan 3 rows, 30 min; 2 tiers, 5 rows, 70 min", out)
        warns = [line for line in err.splitlines() if "WARN" in line]
        self.assertEqual(len(warns), 1, err)
        self.assertIn("no row carries an S33 depth label", warns[0])
        self.assertIn("10-polish", warns[0])
        half = unlabelled.replace("(15 min): count the terms", "(15 min): Know cold: count the terms", 1)
        self.assertNotEqual(half, unlabelled)
        rc, out, err = self.run_on(half)
        self.assertEqual(rc, 1, out)
        self.assertEqual(err.count(": no depth label"), 5, err)  # 8 rows, 2 of them Must-know lists
        self.assertNotIn("WARN", err)
        rc, out, err = self.run_plain(re.sub(r"(\(\d+ min\): )(Know cold|Use|Recognize): ", r"\1", self.plain()))
        self.assertEqual(rc, 0, err)
        self.assertEqual(err.count("WARN"), 1, err)
        # The labelled fixture warns of nothing.
        rc, out, err = self.run_on(read(FIXTURE))
        self.assertEqual((rc, err), (0, ""))

    # ---- a row's needs (K52) ----

    ROW1 = "1. [§2.1 Basics]"
    BASICS = "twice the edges."  # row 1's text ends here, in tier 1
    RULES = "which count."  # row 4's, in tier 2
    CODE = "don't write it."  # row 5's, in tier 2

    def needs(self, text, after, *needs):
        """The fixture's row ending in `after` given a needs list of (number, id)."""
        tail = ", ".join(f"[§{num}]({BASE}#{i})" for num, i in needs)
        self.assertIn(after, text)
        return text.replace(after, f"{after} needs: {tail}", 1)

    def read_already(self, text, line):
        mark = "\n\n## Short plan"
        self.assertIn(mark, text)
        return text.replace(mark, f"\n\n{line}{mark}", 1)

    def test_a_need_an_earlier_row_reads_passes(self):
        text = read(FIXTURE)
        # Row 4 (tier 2) needs row 3 (tier 1); row 5 needs rows 2 and 4, one per tier.
        text = self.needs(text, self.RULES, ("1.1", "sec-1-sums"))
        text = self.needs(text, self.CODE, ("2.2", "sec-2-walks"), ("1.2 Rules", "sec-1-rules"))
        # Row 3 needs row 1, in its own tier, with a full stop after the list.
        self.assertIn("before you add.", text)
        text = text.replace("before you add.", f"before you add. needs: [§2.1]({BASE}#sec-2-basics).", 1)
        rc, out, err = self.run_on(text)
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(out.strip(), "CRAM OK: short plan 3 rows, 30 min; 2 tiers, 5 rows, 70 min; 13 links into the notes")
        # Read as needs, not as the one thing's text: the parser assemble.py shares splits them off.
        spec = importlib.util.spec_from_file_location("cram_check", CRAM_CHECK)
        cram_check = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cram_check)
        row5 = next(t for t in text.splitlines() if t.startswith("5. "))
        self.assertEqual(cram_check.split_needs(row5.split(" min): ", 1)[1]),
                         ("Recognize: read the loop, don't write it.",
                          [("§2.2", "#sec-2-walks"), ("§1.2", "#sec-1-rules")], True))

    def test_a_need_only_a_later_row_reads_fails(self):
        text = self.needs(read(FIXTURE), self.BASICS, ("1.1", "sec-1-sums"))
        later = next(k for k, t in enumerate(text.splitlines(), 1) if t.startswith("3. [§1.1 Sums]"))
        self.fails(text, f"needs §1.1 (#sec-1-sums), which no earlier row reads and the **Read already:** "
                         f"line doesn't list (line {later} reads it later): add a row for §1.1 before it, inside "
                         f"the tier's budget, or start this row at §1.1", self.ROW1)

    def test_a_need_no_row_reads_or_the_row_itself_fails(self):
        for need, message in ((("2.3", "sec-2-must-know"), "needs §2.3 (#sec-2-must-know), which no earlier row "
                                                          "reads and the **Read already:** line doesn't list: add"),
                              (("2.1", "sec-2-basics"), "needs §2.1 (#sec-2-basics), which no earlier row reads")):
            with self.subTest(need):
                text = self.needs(read(FIXTURE), self.BASICS, need)
                self.fails(text, message, self.ROW1)
                self.assertNotIn("reads it later", self.run_on(text)[2])

    def test_a_need_marked_read_passes(self):
        text = self.needs(read(FIXTURE), self.BASICS, ("1.1", "sec-1-sums"))
        for line in (f"**Read already:** [§1.1 Sums]({BASE}#sec-1-sums).",
                     f"**Read already:** [§1.1]({BASE}#sec-1-sums), [§2.1]({BASE}#sec-2-basics)"):
            with self.subTest(line):
                rc, out, err = self.run_on(self.read_already(text, line))
                self.assertEqual((rc, err), (0, ""))
        self.fails(self.read_already(text, "**Read already:** nothing."), "needs §1.1 (#sec-1-sums)", self.ROW1)

    def test_a_need_the_notes_page_lacks_fails(self):
        text = self.needs(read(FIXTURE), self.RULES, ("1.9", "sec-1-gone"))
        self.fails(text, "#sec-1-gone isn't an id in the notes page", "[§1.2 Rules]")
        self.fails(text, "needs §1.9 (#sec-1-gone), which no earlier row reads", "[§1.2 Rules]")

    def test_a_needs_list_or_read_already_line_off_the_format_fails(self):
        sums, basics = f"[§1.1]({BASE}#sec-1-sums)", f"[§2.1]({BASE}#sec-2-basics)"
        for after in (" needs: §1.1", f" Needs: {sums}", f" needs: {sums} and {basics}", f" needs: {sums};"):
            with self.subTest(after):
                self.fails(read(FIXTURE).replace(self.RULES, self.RULES + after, 1),
                           "a needs list is `needs: [§x.y](URL#id), [§p.q](URL#id)`, at the row's end",
                           "[§1.2 Rules]")
        for line, message in (("**Read already:** §2.1.", "the Read already line is **Read already:** nothing, or"),
                              ("**Read already:** nothing.\n**Read already:** nothing.",
                               "a second **Read already:** line")):
            with self.subTest(line):
                self.fails(self.read_already(read(FIXTURE), line), message, None)

    def test_needs_with_plain_text_notes(self):
        ok = self.plain().replace(self.RULES, self.RULES + " needs: §1.1, §2.2", 1)
        rc, out, err = self.run_plain(ok)
        self.assertEqual((rc, err), (0, ""))
        # The sentence's full stop ends the list, not the section number (§1.1. read as unread).
        for listed in (" needs: §1.1, §2.2.", " needs: §2.2."):
            with self.subTest(listed=listed):
                rc, out, err = self.run_plain(self.plain().replace(self.RULES, self.RULES + listed, 1))
                self.assertEqual((rc, err), (0, ""))
        basics = self.plain().replace(self.BASICS, self.BASICS + " needs: §1.1", 1)
        rc, out, err = self.run_plain(basics)
        self.assertEqual(rc, 1, out)
        self.assertIn("needs §1.1, which no earlier row reads", err)
        rc, out, err = self.run_plain(self.read_already(basics, "**Read already:** §1.1."))
        self.assertEqual((rc, err), (0, ""))
        rc, out, err = self.run_plain(basics.replace("needs: §1.1", f"needs: [§1.1]({BASE}#sec-1-sums)"))
        self.assertEqual(rc, 1, out)
        self.assertIn("a needs list is `needs: §x.y, §p.q`", err)

    def test_the_sample_hub_cram_order_passes(self):
        text = read(os.path.join(SITE, "practice", "cram-order.md"))
        rc, out, err = self.run_on(text)
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(out.strip(), "CRAM OK: short plan 4 rows, 25 min; 2 tiers, 5 rows, 70 min; 13 links into the notes")
        # Its needs are live: §2.2 Walks ranked back above the §2.1 it needs, in its short plan (the
        # first such pair), fails.
        lines = text.splitlines()
        a = next(k for k, t in enumerate(lines) if t.startswith("1. [§2.1 Nodes and edges]"))
        self.assertTrue(lines[a + 1].startswith("2. [§2.2 Walks]"))
        lines[a], lines[a + 1] = "1." + lines[a + 1][2:], "2." + lines[a][2:]
        self.fails("\n".join(lines) + "\n", "needs §2.1 (#sec-2-basics), which no earlier row reads", "1. [§2.2 Walks]")

    # ---- what the map renders (K02) ----

    def test_italics_and_bracketed_text_pass(self):
        text = self.edited(("which rule fits which count.", "which *rule* fits which count [D1 p.6]."))
        rc, out, err = self.run_on(text)
        self.assertEqual((rc, err), (0, ""))

    def test_markdown_the_map_cant_render_is_refused_here(self):
        # The build's own renderer runs here, so step 7.1 refuses what the build would.
        row = "[§1.2 Rules]"
        for thing, message in (("a <b>raw</b> tag", "`<b` in"), ("a _stressed_ word", "`_` in"),
                               ("two * three", "`*` in"), ("see [it](https://e.example.com/a)",
                                                         "a link with no #id (https://e.example.com/a)"),
                               ("see [it](a b)", "`](` in"), ("\\(\\href{x}{y}\\)", "MathJax macros that make HTML"),
                               ("TODO-VERIFY the rule", "a TODO-VERIFY is left")):
            with self.subTest(thing=thing):
                self.fails(self.edited(("which rule fits which count", thing)), message, row)
        # A tier's heading reaches the map too, so a TODO-VERIFY there is refused as assemble.py
        # refuses it.
        self.fails(self.edited(("## Tier 2: Rules (25 min)", "## Tier 2: Rules TODO-VERIFY (25 min)")),
                   "a TODO-VERIFY is left", "## Tier 2: Rules TODO-VERIFY")
        self.fails(self.edited(("**Skip:** nothing; both sections are on the exam.",
                                "**Skip:** nothing;\nboth sections are on the exam.")),
                   "the Skip line runs on: keep it to one line", "both sections are on")
        # Plain-text notes have no map: the rule is the map's.
        rc, out, err = self.run_plain(self.plain().replace("which rule fits", "which <b>rule</b> fits", 1))
        self.assertEqual((rc, err), (0, ""))

    # ---- the timed practice line ----

    TIMED = ("**Then timed practice:** Practice exam 2, [practice/pe2.pdf](https://course.example.com/pe2.pdf) "
             "(60 minutes, the exam's 1.2 minutes per point times its 50 points).")

    def test_a_timed_practice_line_passes_as_a_mock_line_does(self):
        # With no mock built (Mocks: none), the timed practice takes the mock line's place, after
        # the tier that prepares it; beside a mock line, or wrapped, it passes the same.
        text = read(FIXTURE)
        mock = text[text.index("**Then the mock:**"):text.index("\n\n## Tier 2:")]
        for name, order in (("in the mock line's place", text.replace(mock, self.TIMED, 1)),
                            ("after the mock line", text.replace(mock, mock + "\n\n" + self.TIMED, 1)),
                            ("wrapped", text.replace(mock, self.TIMED.replace(" (60 minutes", "\n(60 minutes"), 1)),
                            ("in the last tier", text.replace("\n\n**Skip:**", "\n\n" + self.TIMED + "\n\n**Skip:**", 1))):
            with self.subTest(name):
                rc, out, err = self.run_on(order)
                self.assertEqual((rc, err), (0, ""))
                self.assertEqual(out.strip(), "CRAM OK: short plan 3 rows, 30 min; 2 tiers, 5 rows, 70 min; "
                                              "9 links into the notes")
                self.assertTrue(any(t.startswith("**Then timed practice:**") for t in order.splitlines()))
        rc, out, err = self.run_plain(self.plain_of(text.replace(mock, self.TIMED, 1)))
        self.assertEqual((rc, err), (0, ""))
        # The map leaves it out, as it leaves the mock line out.
        spec = importlib.util.spec_from_file_location("cram_check", CRAM_CHECK)
        cram_check = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cram_check)
        parts = cram_check.blocks(cram_check.numbered(text.replace(mock, self.TIMED, 1)))
        shown = [t for _, t in parts["short"][1]] + [t for _, _, rows, _ in parts["tiers"] for _, t in rows]
        self.assertFalse([t for t in shown if "timed practice" in t or "Then the mock" in t])
        self.assertTrue(cram_check.PRACTICE_LINE.match(self.TIMED))
        self.assertTrue(cram_check.PRACTICE_LINE.match(mock))

    def test_a_practice_lines_link_may_hold_a_fragment(self):
        # A practice line links a paper or a mock page, never the notes: a `#page=1` in it is no
        # second notes base and no unknown id.
        text = read(FIXTURE)
        mock = text[text.index("**Then the mock:**"):text.index("\n\n## Tier 2:")]
        timed = "**Then timed practice:** [PE2](https://x.example/pe2.pdf#page=1) (60 minutes, 1.2 a point times 50)."
        for line in (timed, "**Then the mock:** [Mock 1](https://x.example/m1.html#start), timed (50 minutes)."):
            with self.subTest(line):
                rc, out, err = self.run_on(text.replace(mock, line, 1))
                self.assertEqual((rc, err), (0, ""))
                self.assertIn("9 links into the notes", out)

    def test_a_wrapped_practice_lines_link_on_a_later_line_is_no_notes_link(self):
        # The exemption covers the practice line's whole paragraph, to a blank line or the next
        # row or heading: a link wrapped onto its second line passes like one on its first.
        text = read(FIXTURE)
        mock = text[text.index("**Then the mock:**"):text.index("\n\n## Tier 2:")]
        timed = ("**Then timed practice:** Practice exam 2,\n[PE2](https://x.example/pe2.pdf#page=1) "
                 "(60 minutes,\n1.2 a point times 50).")
        for line in (timed, "**Then the mock:** the first mock,\n[Mock 1](https://x.example/m1.html#start), "
                            "timed (50 minutes)."):
            with self.subTest(line):
                rc, out, err = self.run_on(text.replace(mock, line, 1))
                self.assertEqual((rc, err), (0, ""))
                self.assertIn("9 links into the notes", out)
        # Past the paragraph's blank line, a line is read as any line again.
        after = text.replace(mock, timed + "\n\nSee [PE2](https://x.example/pe2.pdf#page=1).", 1)
        self.fails(after, "the notes links use 2 bases")

    # ---- the short plan and the old Out of time line ----

    OUT_OF_TIME = (f"**Out of time?** Read only the Must-know lists: [§1]({BASE}#sec-1-must-know), "
                   f"[§2]({BASE}#sec-2-must-know).")

    def old_form(self):
        """The fixture as a cram order written before the short plan: the Out of time line in its
        place."""
        text = read(FIXTURE)
        return text[:text.index("## Short plan")] + self.OUT_OF_TIME + "\n\n" + text[text.index("## Tier 1:"):]

    # ---- the lecture plan line (FB-031) ----

    LECTURE = "**Lecture plan:** practice/lecture-plan.md (70 min over 2 days)"
    CRAM_OK = "CRAM OK: short plan 3 rows, 30 min; 2 tiers, 5 rows, 70 min; 9 links into the notes"

    def lecture(self, before, line=None, text=None):
        """The fixture (or text) with a lecture plan line put before the first line holding
        `before`, as its own paragraph."""
        text = read(FIXTURE) if text is None else text
        self.assertIn(before, text)
        return text.replace(before, (line or self.LECTURE) + "\n\n" + before, 1)

    def test_a_lecture_plan_line_after_the_intro_passes_and_the_map_leaves_it_out(self):
        for name, text in (("before the short plan", self.lecture("## Short plan")),
                           ("after a Read already line", self.lecture("## Short plan", text=self.lecture(
                               "## Short plan", line="**Read already:** nothing."))),
                           ("one day", self.lecture("## Short plan", line=self.LECTURE.replace("2 days", "1 day"))),
                           ("an order written before the short plan", self.lecture("## Tier 1:", text=self.old_form()))):
            with self.subTest(name):
                rc, out, err = self.run_on(text)
                self.assertEqual(rc, 0, err)
                self.assertNotIn("Lecture plan", err)
        text = self.lecture("## Short plan")
        # The line stays optional here: cram_check.py never reads the plan, so an order naming one
        # that isn't beside it passes (lecture_check.py is the cross-check, from the plan's side).
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "lecture-plan.md")))
        rc, out, err = self.run_on(text)
        self.assertEqual((rc, err, out.strip()), (0, "", self.CRAM_OK))
        rc, out, err = self.run_plain(self.plain_of(text))
        self.assertEqual((rc, err), (0, ""))
        spec = importlib.util.spec_from_file_location("cram_check", CRAM_CHECK)
        cram_check = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cram_check)
        lines = cram_check.numbered(text)
        drawn = []
        block = cram_check.map_block(lines, drawn)
        self.assertEqual(drawn, [])
        self.assertNotIn("Lecture plan", block)
        self.assertNotIn("lecture-plan.md", block)
        self.assertEqual(block, cram_check.map_block(cram_check.numbered(read(FIXTURE)), []))
        parts = cram_check.blocks(lines)
        shown = [t for _, t in parts["short"][1]] + [t for _, _, rows, _ in parts["tiers"] for _, t in rows] \
            + [parts["skip"][1]]
        self.assertFalse([t for t in shown if "Lecture plan" in t])

    def test_trailing_whitespace_never_refuses_the_intro_or_lecture_plan_line(self):
        intro = "70 minutes in 2 tiers of reading, ranked by points per"
        for name, text in (("the intro", self.lecture("## Short plan", text=self.edited((intro, intro + " ")))),
                           ("the lecture plan line", self.lecture("## Short plan", line=self.LECTURE + " "))):
            with self.subTest(name):
                rc, out, err = self.run_on(text)
                self.assertEqual((rc, err, out.strip()), (0, "", self.CRAM_OK))

    PADDED = (("## Short plan (30 min)", "## Short plan (30 min) "), ("## Tier 2: Rules (25 min)", "## Tier 2: Rules (25 min) "))

    def test_a_padded_heading_keeps_its_tier_and_rows_in_the_map(self):
        text = self.edited(*self.PADDED)
        rc, out, err = self.run_on(text)
        self.assertEqual((rc, err, out.strip()), (0, "", self.CRAM_OK))
        spec = importlib.util.spec_from_file_location("cram_check", CRAM_CHECK)
        cram_check = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cram_check)
        parts = cram_check.blocks(cram_check.numbered(text))
        self.assertEqual([(name, minutes, [t[:2] for _, t in rows]) for name, minutes, rows, _ in parts["tiers"]],
                         [("Traces and counts", 45, ["1.", "2.", "3."]), ("Rules", 25, ["4.", "5."])])
        self.assertEqual((parts["short"][0], [t[:2] for _, t in parts["short"][1]]), (30, ["1.", "2.", "3."]))
        drawn = []
        self.assertEqual(cram_check.map_block(cram_check.numbered(text), drawn),
                         cram_check.map_block(cram_check.numbered(read(FIXTURE)), []))
        self.assertEqual(drawn, [])

    def test_a_todo_verify_under_a_padded_heading_fails(self):
        # The map renders the padded heading's group, so its TODO-VERIFY is found as an unpadded one's.
        message = "a TODO-VERIFY is left (05-verify isn't done)"
        self.fails(self.edited(self.PADDED[0], ("the degree sum and the walk count.", "the degree sum TODO-VERIFY.")),
                   message, "the degree sum TODO-VERIFY.")
        self.fails(self.edited(("## Tier 2: Rules (25 min)", "## Tier 2: Rules TODO-VERIFY (25 min) ")),
                   message, "## Tier 2:")

    def test_a_second_lecture_plan_line_fails(self):
        text = self.lecture("## Short plan")
        first = next(k for k, t in enumerate(text.splitlines(), 1) if t.startswith("**Lecture plan:**"))
        for before in ("## Short plan", "## Tier 2:"):
            with self.subTest(before):
                twice = self.lecture(before, text=text)
                second = [k for k, t in enumerate(twice.splitlines(), 1) if t.startswith("**Lecture plan:**")][1]
                self.fails(twice, f"a second **Lecture plan:** line (line {first}): keep one", second)

    def test_a_lecture_plan_line_in_the_wrong_place_fails(self):
        place = "the **Lecture plan:** line comes after the intro line and before ## Short plan"
        title = "# Cram order: GRF101 Midterm 1\n"
        for name, text in (("before the intro", read(FIXTURE).replace(title, title + "\n" + self.LECTURE + "\n", 1)),
                           ("in the short plan", self.lecture("1. [§2.2 Walks]")),
                           ("in a tier", self.lecture("## Tier 2:")),
                           ("in Tonight", self.lecture("- **When:**"))):
            with self.subTest(name):
                self.fails(text, place, "**Lecture plan:**")

    def test_a_lecture_plan_line_off_the_format_fails(self):
        form = "the lecture plan line is **Lecture plan:** practice/lecture-plan.md (<M> min over <D> days)"
        for line in ("**Lecture plan:** practice/lectures.md (70 min over 2 days)",
                     "**Lecture plan:** practice/lecture-plan.md (70 minutes over 2 days)",
                     "**Lecture plan:** [the plan](practice/lecture-plan.md) (70 min over 2 days)",
                     "**Lecture plan:** practice/lecture-plan.md (70 min over 2 days) and the notes"):
            with self.subTest(line):
                self.fails(self.lecture("## Short plan", line=line), form, "**Lecture plan:**")

    def test_the_templates_lecture_plan_line_is_optional_and_after_the_intro(self):
        text = read(TEMPLATE)
        self.assertIn("baseline as of 2026-12-22", text[:200])
        self.assertIn("FB-031", text[:text.index("-->")])
        text = text[text.index("-->\n") + 4:]
        slots = re.findall(r"\{\{ONLY WHEN PLAN\.md's Study LINE SAYS lectures, ONE LINE: ([^{}]+)\}\}", text)
        self.assertEqual(slots, ["**Lecture plan:** practice/lecture-plan.md (<M> min over <D> days)"])
        at = text.index("**Lecture plan:**")
        self.assertLess(text.index("The night before"), at)
        self.assertLess(at, text.index("## Short plan"))
        spec = importlib.util.spec_from_file_location("cram_check", CRAM_CHECK)
        cram_check = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cram_check)
        self.assertEqual(slots[0], cram_check.LECTURE_FORM)
        self.assertTrue(cram_check.LECTURE_PLAN.match(slots[0].replace("<M>", "70").replace("<D>", "2")))

    def test_the_old_out_of_time_line_passes_with_one_warn(self):
        rc, out, err = self.run_on(self.old_form())
        self.assertEqual(rc, 0, err)
        self.assertEqual(out.strip(), "CRAM OK: 2 tiers, 5 rows, 70 min; 8 links into the notes")
        warns = err.splitlines()
        self.assertEqual(len(warns), 1, err)
        self.assertIn("WARN", warns[0])
        self.assertIn("an **Out of time?** line and no ## Short plan section", warns[0])
        self.assertIn("a 10-polish box pass replaces the line with the section", warns[0])
        # It still links a Must-know list, and plain-text notes still name one.
        self.fails(self.old_form().replace("#sec-1-must-know), [§2]", "#sec-1-sums), [§2]")
                   .replace("#sec-2-must-know)", "#sec-2-walks)"),
                   "the Out of time line links no Must-know list", "**Out of time?**")
        plain = re.sub(r"^\*\*Out of time\?\*\* .*$", "**Out of time?** Read only the Must-know lists of §1 and §2.",
                       self.plain_of(self.old_form()), count=1, flags=re.M)
        rc, out, err = self.run_plain(plain)
        self.assertEqual(rc, 0, err)
        self.assertEqual(err.count("WARN"), 1, err)
        rc, out, err = self.run_plain(plain.replace("the Must-know lists of", "the lists of"))
        self.assertEqual(rc, 1, out)
        self.assertIn("the Out of time line names no Must-know list", err)

    def test_both_forms_fail(self):
        text = read(FIXTURE).replace("## Short plan", self.OUT_OF_TIME + "\n\n## Short plan", 1)
        line = next(k for k, t in enumerate(text.splitlines(), 1) if t.startswith("**Out of time?**"))
        self.fails(text, f"an **Out of time?** line beside the ## Short plan section (line {line + 2}), which "
                         "replaces it: drop the line", "**Out of time?**")
        self.assertNotIn("WARN", self.run_on(text)[2])

    def test_neither_form_fails(self):
        text = read(FIXTURE)
        text = text[:text.index("## Short plan")] + text[text.index("## Tier 1:"):]
        self.fails(text, "no ## Short plan (M min) section, M at most 75, right after the intro")

    def test_the_short_plan_comes_before_the_tiers(self):
        text = read(FIXTURE)
        short = text[text.index("## Short plan"):text.index("## Tier 1:")]
        moved = text.replace(short, "", 1).replace("**Skip:**", short + "**Skip:**", 1)
        self.fails(moved, "the short plan after a tier: it comes right after the intro, before ## Tier 1",
                   "## Short plan")

    def test_the_short_plan_before_the_intro_is_named(self):
        # The intro line still names the total; the failure names the order, not a missing intro.
        text = read(FIXTURE)
        short = text[text.index("## Short plan"):text.index("## Tier 1:")]
        moved = text.replace(short, "", 1).replace("\n\n", "\n\n" + short, 1)
        self.assertLess(moved.index("## Short plan"), moved.index("70 minutes in 2 tiers"))
        self.fails(moved, "the short plan comes before the intro", "## Short plan")
        self.assertNotIn("no intro line", self.run_on(moved)[2])

    def test_the_short_plans_needs_are_its_own(self):
        # Two reading lists: a short-plan row's need is an earlier short-plan row (or read
        # already), never a tier's row, and a tier row's never a short-plan row.
        walks = "power of the adjacency matrix.\n2. [§1.3"
        text = read(FIXTURE).replace(walks, walks.replace(".\n", f". needs: [§2.1]({BASE}#sec-2-basics)\n"), 1)
        self.fails(text, "needs §2.1 (#sec-2-basics), which no earlier row reads and the **Read already:** line "
                         "doesn't list: add a row for §2.1 before it, inside the short plan's budget", "1. [§2.2 Walks]")
        rc, _, err = self.run_on(self.read_already(text, f"**Read already:** [§2.1]({BASE}#sec-2-basics)."))
        self.assertEqual((rc, err), (0, ""))
        self.fails(self.needs(read(FIXTURE), self.BASICS, ("2.3", "sec-2-must-know")),
                   "needs §2.3 (#sec-2-must-know), which no earlier row reads", self.ROW1)

    def test_a_short_plan_with_no_rows(self):
        text = read(FIXTURE)
        a, b = text.index("1. [§2.2 Walks]"), text.index("\n## Tier 1:")
        text = text[:a] + text[b:]
        self.fails(text.replace("## Short plan (30 min)", "## Short plan (0 min)"), "a short plan with no rows",
                   "## Short plan")

    def test_a_tier_with_no_rows(self):
        text = self.edited(("## Tier 2: Rules (25 min)", "## Tier 2: Rules (0 min)"))
        start = text.index("4. [§1.2")
        text = text[:start] + text[text.index("**Skip:**"):]
        self.fails(text, "a tier with no rows", "## Tier 2:")

    def test_no_tiers_and_a_row_outside_one(self):
        lines = read(FIXTURE).splitlines()
        no_tiers = "\n".join(l for l in lines if not l.startswith(("## Tier", "1.", "2.", "3.", "4.", "5.")))
        self.fails(no_tiers, "no ## Tier N: <name> (M min) heading")
        row = f"9. [§2.1 Basics]({BASE}#sec-2-basic) (5 min): x."
        self.fails(self.edited(("## Short plan", row + "\n\n## Short plan")),
                   "a reading row outside a tier or the short plan", "9. [§2.1 Basics]")

    def test_one_https_base(self):
        self.fails(self.edited((f"{BASE}#sec-2-basics", "https://claude.ai/artifact/other#sec-2-basics")),
                   "the notes links use 2 bases")
        self.fails(read(FIXTURE).replace(BASE, ""), "the notes links' base (none) isn't the published page's")
        self.fails(read(FIXTURE).replace(BASE, "http://localhost/notes.html"), "isn't the published page's")

    def test_the_title_error_names_its_line(self):
        self.fails("\n\n" + read(FIXTURE).replace("# Cram order: GRF101 Midterm 1", "# GRF101", 1),
                   "the file starts with its # Cram order:", 3)

    DAYS = ("**Day 1 (2026-01-02, 75 min):** rows 1-2; then the review sheet (45 min)\n"
            "**Day 2 (2026-01-03, 15 min):** row 3\n"
            "**Day 3 (2026-01-04, 50 min):** then the practice exam (50 min)\n"
            "**Day 4 (2026-01-05, 25 min):** rows 4-5\n\n")

    def with_days(self, *edits, before="## Short plan"):
        days = self.DAYS
        for old, new in edits:
            self.assertIn(old, days)
            days = days.replace(old, new, 1)
        return read(FIXTURE).replace(before, days + before, 1)

    def test_the_day_lines_pass_and_the_map_leaves_them_out(self):
        rc, out, err = self.run_on(self.with_days())
        self.assertEqual((rc, err), (0, ""))
        self.assertIn("CRAM OK: 4 days; short plan 3 rows", out)
        rc, out, err = self.run_plain(self.plain_of(self.with_days()))
        self.assertEqual((rc, err), (0, ""))
        spec = importlib.util.spec_from_file_location("cram_check", CRAM_CHECK)
        cram_check = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cram_check)
        maps = [cram_check.map_block(cram_check.numbered(t), []) for t in (read(FIXTURE), self.with_days())]
        self.assertEqual(maps[0], maps[1])

    def test_a_passed_day_has_no_line(self):
        left = self.DAYS.split("\n", 1)[1]
        for k in (2, 3, 4):
            left = left.replace(f"**Day {k} ", f"**Day {k - 1} ")
        rc, out, err = self.run_on(read(FIXTURE).replace("## Short plan", left + "## Short plan", 1))
        self.assertEqual((rc, err), (0, ""))
        self.assertIn("CRAM OK: 3 days;", out)

    def test_the_day_lines_broken_one_way_at_a_time(self):
        for edit, message, line in (
                (("Day 2 (", "Day 3 ("), "day 3 where day 2 belongs", "15 min):**"),
                (("2026-01-03", "2026-01-02"), "2026-01-02 isn't after day 1's 2026-01-02", "**Day 2"),
                (("2026-01-03", "2026-02-31"), "2026-02-31 is no date", "**Day 2"),
                (("75 min", "70 min"), "the day says 70 min, its rows and practice sum to 75", "**Day 1"),
                (("15 min):** row 3", "15 min):** row 4"), "the day starts at row 4, where row 3 is next", "**Day 2"),
                (("rows 4-5", "rows 5-4"), "rows 5-4 run backwards", "**Day 4"),
                (("rows 4-5", "rows 4-6"), "row 6 isn't in the tiers, which end at row 5", "**Day 4"),
                (("rows 1-2;", "rows 1 and 2;"), "a day line is **Day N (YYYY-MM-DD, M min):**", "**Day 1"),
                (("**Day 4 (2026-01-05, 25 min):** rows 4-5\n", ""), "the day lines stop at row 3, and the tiers "
                 "end at row 5", "**Day 3")):
            with self.subTest(edit=edit):
                self.fails(self.with_days(edit), message, line)

    def test_the_day_lines_sit_before_the_short_plan(self):
        self.fails(self.with_days(before="## Tier 1:"), "a day line comes after the intro line and before "
                   "## Short plan", "**Day 1")

    def test_a_missing_file_is_bad_usage(self):
        rc, _, err = self.run_on(read(FIXTURE), notes=os.path.join(self.tmp, "none.html"))
        self.assertEqual(rc, 2)
        self.assertIn("no ", err)

    def test_a_file_that_isnt_utf8_is_bad_usage(self):
        latin = os.path.join(self.tmp, "latin.html")
        with open(latin, "wb") as f:
            f.write("<p id=\"sec-1\">caf\xe9</p>".encode("latin-1"))
        rc, _, err = self.run_on(read(FIXTURE), notes=latin)
        self.assertEqual(rc, 2)
        self.assertIn("latin.html isn't UTF-8 text", err)


if __name__ == "__main__":
    unittest.main()
