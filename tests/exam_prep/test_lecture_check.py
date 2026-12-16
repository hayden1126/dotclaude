"""skills/exam-prep/scripts/lecture_check.py and templates/lecture-plan.md.tmpl (08-practice step 7,
FB-031).

The fixture lecture plan (tests/exam_prep/fixtures/mock/lecture-plan.md), one row with no Notes
field and one whose span crosses the hour, passes against the sample hub's assembled notes page,
and so does the template with its placeholders filled in order; the raw template fails on them.
Broken one way at a time, the fixture fails naming the line: an intro whose lectures aren't the
rows, whose minutes aren't the days' sum or whose days aren't the day count, or a second intro line;
a day whose minutes aren't its rows' sum, a day with no rows, out of order or not after the day
before; a row out of order (rows run on across the days), off the format, indented or outside a day;
a time in the wrong form (`62:03`, `0:45:00`) or a span that doesn't start before its end; minutes
more than 1 off the span divided by the speed (1 off passes); a lecture dated after its day (the
same date passes); a second row for one lecture (its date and title), on the same day or across
days, naming both lines; a depth label that isn't S33's or holds more than its words
(`Not on Exam 2: skim`); an empty Given; in a Notes field, a notes id the page lacks, two link bases
or one that isn't https://, a link in another form (a link in Given, under ## Skip or in the intro's
paragraph is not a notes link and passes); no ## Skip, one with no item or not last (`- none`
passes); another heading; a `{{` left; no title. With --plain, sections named as text (`§x.y Title`,
joined by `, `) pass; any other Notes form or a link in Notes fails. A cram order beside the plan
(or named by --cram) must carry the `**Lecture plan:**` line with the intro's minutes and days: a
missing line or a mismatch fails naming both files; with no cram order the plan passes alone.
Trailing whitespace never refuses a line, the intro's and the cram order's Lecture plan line
among them. Exit 0
with a LECTURE PLAN OK line, 1 on a failure, 2 on bad usage: a missing plan, notes page or --cram
file, one that isn't UTF-8, an unknown flag."""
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
LECTURE_CHECK = os.path.join(SKILL, "scripts", "lecture_check.py")
TEMPLATE = os.path.join(SKILL, "templates", "lecture-plan.md.tmpl")
FIXTURE = os.path.join(REPO, "tests", "exam_prep", "fixtures", "mock", "lecture-plan.md")
SITE = os.path.join(REPO, "tests", "exam_prep", "fixtures", "site")
BASE = "https://claude.ai/artifact/00000000-notes"
OK = "LECTURE PLAN OK: 3 lectures, 70 min at 1.5x over 2 days; 3 links into the notes"


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class LecturePlan(unittest.TestCase):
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

    def run_on(self, text, *flags, notes=None):
        path = os.path.join(self.tmp, "lecture-plan.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        args = [sys.executable, LECTURE_CHECK, path, *flags]
        if "--plain" not in flags:
            args += ["--notes", notes or self.notes]
        r = subprocess.run(args, capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout, r.stderr

    def edited(self, *edits, text=None):
        text = read(FIXTURE) if text is None else text
        for old, new in edits:
            self.assertIn(old, text)
            text = text.replace(old, new, 1)
        return text

    def fails(self, text, message, line=None, *flags):
        rc, out, err = self.run_on(text, *flags)
        self.assertEqual(rc, 1, out + err)
        self.assertIn(message, err)
        self.assertNotIn("LECTURE PLAN OK", out)
        if isinstance(line, str):  # the line of the first line holding this marker
            line = next(k for k, t in enumerate(text.splitlines(), 1) if line in t)
        if line is not None:
            self.assertIn(f"lecture-plan.md:{line}: {message}", err)

    def plain(self, text=None):
        """The fixture with its Notes fields written as text, for plain-text notes."""
        text = read(FIXTURE) if text is None else text
        return re.sub(r"\[(§[\d.]+)\]\([^)]*\)", r"\1 Section", text)

    def test_the_fixture_passes(self):
        rc, out, err = self.run_on(read(FIXTURE))
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(out.strip(), OK)

    def test_trailing_whitespace_never_refuses_a_line(self):
        # Each line is read right-stripped: the intro line with a trailing space, then every line.
        intro = "3 lectures, 70 min at 1.5x over 2 days."
        for name, text in (("the intro", self.edited((intro, intro + " "))),
                           ("every line", re.sub(r"(?m)$", " \t", read(FIXTURE)))):
            with self.subTest(name):
                rc, out, err = self.run_on(text)
                self.assertEqual((rc, err, out.strip()), (0, "", OK))

    def test_the_template_says_one_row_per_lecture_and_how_times_read(self):
        comment = re.sub(r"\s+", " ", read(TEMPLATE)[:read(TEMPLATE).index("-->")])
        self.assertIn("one row per lecture (a lecture is never split across rows or days)", comment)
        self.assertNotIn("span of it", comment)
        self.assertIn("each time `mm:ss` under an hour and `h:mm:ss` from an hour on (`45:00`, `1:02:03`)",
                      comment)
        # The script's rule is the same one: 45:00 and 1:02:03 pass, 0:45:00 and 62:03 don't.
        self.assertIn("`h:mm:ss` from an hour on (`62:03` and `0:45:00` fail: write `1:02:03` and `45:00`)",
                      re.sub(r"\s+", " ", read(LECTURE_CHECK)))

    def test_the_template_filled_in_order_passes(self):
        text = read(TEMPLATE)
        self.assertIn("baseline as of 2026-12-14", text[:200])
        self.assertIn("FB-031", text[:text.index("-->")])
        text = text[text.index("-->\n") + 4:]
        fills = {"{{NOTES URL}}": [BASE] * 3, "{{ID}}": ["sec-1-sums", "sec-2-basics", "sec-2-walks"],
                 "{{N.K}}": ["1.1", "2.1", "2.2"], "{{YYYY-MM-DD}}": ["2026-03-02", "2026-03-03"],
                 "{{LECTURE DATE}}": ["2026-02-03", "2026-02-05", "2026-02-10"],
                 "{{START}}": ["0:00", "5:00", "40:00"], "{{END}}": ["30:00", "35:00", "1:25:00"],
                 "{{MINUTES}}": ["20", "20", "30"], "{{DAY MINUTES}}": ["40", "30"],
                 "{{N}}": ["3"], "{{TOTAL MINUTES}}": ["70"], "{{SPEED}}": ["1.5"], "{{DAYS}}": ["2"],
                 "{{DEPTH LABEL}}": ["Know cold", "Use", "Recognize"]}
        for slot, values in fills.items():
            for v in values:
                self.assertIn(slot, text)
                text = text.replace(slot, v, 1)
            self.assertNotIn(slot, text)
        for slot in set(re.findall(r"\{\{[^{}]+\}\}", text)):
            text = text.replace(slot, "x")
        rc, out, err = self.run_on(text)
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(out.strip(), OK)

    def test_the_raw_template_fails_on_its_placeholders(self):
        self.fails(read(TEMPLATE), "a {{ placeholder is left")

    def test_the_intro_counts(self):
        intro = "3 lectures, 70 min at 1.5x over 2 days."
        for new, message in (("4 lectures, 70 min at 1.5x over 2 days.", "the intro says 4 lectures, the plan has 3 rows"),
                             ("3 lectures, 75 min at 1.5x over 2 days.", "the intro says 75 min, the days sum to 70"),
                             ("3 lectures, 70 min at 1.5x over 3 days.", "the intro says 3 days, the plan has 2")):
            with self.subTest(new):
                self.fails(self.edited((intro, new)), message, 3)
        self.fails(self.edited((intro, "Three lectures to watch.")), "no intro line")

    def test_one_intro_line(self):
        # A second line in the intro's form fails, naming it, before the days or after them.
        intro = "3 lectures, 70 min at 1.5x over 2 days."
        message = "a second intro line (line 3): keep one"
        self.fails(self.edited((intro, intro + "\n\n" + intro.replace("70", "75"))), message, 5)
        text = self.edited(("## Skip", intro + "\n\n## Skip"))
        self.fails(text, message, [k for k, t in enumerate(text.splitlines(), 1) if t == intro][-1])

    def test_each_day_rule(self):
        cases = [
            (("## Day 1: 2026-03-02 (40 min)", "## Day 1: 2026-03-02 (45 min)"),
             "the day says 45 min, its rows sum to 40", "## Day 1:"),
            (("## Day 2: 2026-03-03", "## Day 3: 2026-03-03"), "day 3 where day 2 belongs", "## Day 3:"),
            (("## Day 2: 2026-03-03", "## Day 2: 2026-03-02"),
             "day 2's date 2026-03-02 isn't after day 1's (2026-03-02)", "## Day 2:"),
            (("## Day 2: 2026-03-03", "## Day 2: 2026-03-01"), "day 2's date 2026-03-01 isn't after", "## Day 2:"),
            (("## Day 2: 2026-03-03", "## Day 2: 2026-02-30"), "2026-02-30 isn't a date", "## Day 2:"),
            (("## Day 1: 2026-03-02", "## Day one: 2026-03-02"),
             "a heading that is neither ## Day D: <YYYY-MM-DD> (m min) nor ## Skip", "## Day one:"),
        ]
        for edit, message, line in cases:
            with self.subTest(message):
                self.fails(self.edited(edit), message, line)
        text = read(FIXTURE)
        no_rows = text[:text.index("3. 2026-02-10")] + text[text.index("## Skip"):]
        self.fails(no_rows.replace("70 min at", "40 min at").replace("3 lectures", "2 lectures"),
                   "a day with no rows", "## Day 2:")
        no_days = "\n".join(t for t in text.splitlines() if not t.startswith("## Day"))
        self.fails(no_days, "no ## Day D: <YYYY-MM-DD> (m min) heading")
        # Trailing whitespace on a day heading doesn't count.
        for tail in ("  ", "\t"):
            with self.subTest(tail=repr(tail)):
                rc, out, err = self.run_on(self.edited(("(40 min)\n", f"(40 min){tail}\n")))
                self.assertEqual((rc, out.strip(), err), (0, OK, ""))

    def test_each_row_rule(self):
        row3 = "3. 2026-02-10 Graphs and walks (Unit 2): watch 40:00-1:25:00 (30 min)"
        cases = [
            ((row3, row3.replace("3.", "1.", 1)), "row 1 where row 3 belongs (rows run on across the days)"),
            ((row3, row3.replace("40:00-1:25:00", "1:25:00-40:00")), "the span 1:25:00-40:00 starts at or after its end"),
            ((row3, row3.replace("1:25:00", "85:00")), "the time 85:00 is mm:ss under an hour, h:mm:ss from an hour on"),
            ((row3, row3.replace("40:00", "0:40:00")), "the time 0:40:00 is mm:ss under an hour"),
            ((row3, row3.replace("40:00", "40:75")), "the time 40:75 is mm:ss under an hour"),
            ((row3, row3.replace("(30 min)", "(32 min)")), "the row says 32 min, its span at 1.5x takes 30.0"),
            ((row3, row3.replace("2026-02-10", "2026-13-10")), "2026-13-10 isn't a date"),
            ((row3, row3.replace(" (Unit 2)", "")), "a row is K. <YYYY-MM-DD> <lecture title> (<unit>)"),
            ((row3, "   " + row3), "a row is numbered and unindented"),
            (("| Depth: Use | Given: none | Notes: [§2.1]", "| Depth: Apply | Given: none | Notes: [§2.1]"),
             "the depth label is Know cold, Use, Recognize or Not on <exam>, its words alone (S33)"),
            (("| Depth: Use | Given: none | Notes: [§2.1]", "| Depth: Use: walks | Given: none | Notes: [§2.1]"),
             "the depth label is Know cold"),
            (("| Depth: Use | Given: none | Notes: [§2.1]", "| Depth: Not on Exam 2: skim | Given: none | Notes: [§2.1]"),
             "the depth label is Know cold"),
            (("| Given: none | Notes: [§2.1]", "| Given: | Notes: [§2.1]"),
             "Given is empty: what the exam provides for it, or none"),
            (("| Given: none | Notes: [§2.1]", "| Notes: [§2.1]"), "a row is K. <YYYY-MM-DD>"),
            (("| Depth: Use | Given: none | Notes: [§2.1]", "| Given: none | Depth: Use | Notes: [§2.1]"),
             "a row is K. <YYYY-MM-DD>"),
            (("| Notes: [§2.1]", "| Notes: §2.1 Basics, [§2.1]"), "Notes is [§x.y](URL#id), several joined by `, `"),
        ]
        for edit, message in cases:
            with self.subTest(message):
                self.fails(self.edited(edit), message, "Graphs and walks")
        # One minute off the span over the speed passes; the Notes field is optional on any row.
        rc, out, err = self.run_on(self.edited((row3, row3.replace("(30 min)", "(31 min)")),
                                               ("(30 min)\n\n3.", "(31 min)\n\n3."), ("70 min at", "71 min at")))
        self.assertEqual((rc, err), (0, ""), out)
        # Not on <exam>, its words alone, passes.
        rc, out, err = self.run_on(self.edited(("| Depth: Use | Given: none | Notes: [§2.1]",
                                                "| Depth: Not on Exam 2 | Given: none | Notes: [§2.1]")))
        self.assertEqual((rc, err), (0, ""), out)
        bare = re.sub(r" \| Notes: [^\n]*", "", read(FIXTURE))
        rc, out, err = self.run_on(bare)
        self.assertEqual((rc, err), (0, ""))
        self.assertIn("0 links into the notes", out)

    def test_one_minute_off_passes_at_a_speed_that_divides_unevenly(self):
        # 33:00 at 1.1x is 30 minutes, 29.999... in floating point.
        spec = importlib.util.spec_from_file_location("lecture_check", LECTURE_CHECK)
        lecture_check = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(lecture_check)
        row = "1. 2026-02-10 Graphs and walks (Unit 2): watch 0:00-33:00 ({} min) | Depth: Use | Given: none"
        for minutes, message in ((29, None), (31, None), (28, "the row says 28 min"), (32, "the row says 32 min")):
            with self.subTest(minutes):
                bad = []
                lecture_check.check_row(1, row.format(minutes), 1.1, True, bad, [])
                self.assertEqual(len(bad), 1 if message else 0, bad)
                self.assertIn(message or "", "".join(bad))

    def test_a_lecture_is_not_watched_before_it_is_given(self):
        # A row's lecture date after its day's date fails, naming the row; the same date passes.
        row3 = "3. 2026-02-10 Graphs and walks (Unit 2): watch"
        self.fails(self.edited((row3, row3.replace("2026-02-10", "2026-03-04"))),
                   "the lecture 2026-03-04 is after day 2's date (2026-03-03): a lecture is watched "
                   "on or after the day it is given", "3. 2026-03-04")
        self.fails(self.edited(("1. 2026-02-03", "1. 2026-03-03")),
                   "the lecture 2026-03-03 is after day 1's date (2026-03-02)", "1. 2026-03-03")
        rc, out, err = self.run_on(self.edited((row3, row3.replace("2026-02-10", "2026-03-03"))))
        self.assertEqual((rc, err), (0, ""), out)

    def test_one_row_per_lecture(self):
        # A second row with the same date and title fails, naming both lines, on the same day and
        # across days; the same title on another date is another lecture and passes.
        row2 = "2. 2026-02-05 Counting rules (Unit 1): watch 5:00-35:00 (20 min)"
        row3 = "3. 2026-02-10 Graphs and walks (Unit 2): watch 40:00-1:25:00 (30 min)"
        message = ("a second row for the lecture 2026-02-05 Counting rules (line 10): one row per "
                   "lecture, never split across rows or days")
        across = self.edited((row3, "3. 2026-02-05 Counting rules (Unit 1): watch 35:00-1:20:00 (30 min)"))
        self.fails(across, message, "3. 2026-02-05")
        same_day = self.edited(("## Day 1: 2026-03-02 (40 min)", "## Day 1: 2026-03-02 (60 min)"),
                               ("70 min at", "90 min at"), ("3 lectures", "4 lectures"),
                               (row2, row2.replace("5:00-35:00", "35:00-1:05:00")),
                               ("\n\n## Day 2", "\n" + row2.replace("2.", "3.", 1) + " | Depth: Use | Given: none"
                                + "\n\n## Day 2"), (row3, row3.replace("3.", "4.", 1)))
        self.fails(same_day, message, "3. 2026-02-05")
        self.assertIn("## Day 2", same_day[same_day.index("3. 2026-02-05"):])
        rc, out, err = self.run_on(across.replace("3. 2026-02-05", "3. 2026-02-06"))
        self.assertEqual((rc, err), (0, ""), out)

    def test_a_row_outside_a_day(self):
        row = "9. 2026-02-01 Intro (Unit 0): watch 0:00-15:00 (10 min) | Depth: Recognize | Given: none"
        self.fails(self.edited(("## Day 1:", row + "\n\n## Day 1:")), "a row outside a day", "9. 2026-02-01")
        self.fails(self.edited(("- 2026-02-12", row.replace("9.", "4.") + "\n- 2026-02-12")),
                   "a row outside a day", "4. 2026-02-01")
        self.fails(self.edited(("## Day 2:", "- 2026-02-08 Extra (Unit 1): watch 0:00-15:00 (10 min)\n\n## Day 2:")),
                   "a row is K. <YYYY-MM-DD> <lecture title>", "- 2026-02-08")

    def test_the_notes_links(self):
        self.fails(self.edited(("#sec-2-walks", "#sec-2-walkz")), "#sec-2-walkz isn't an id in the notes page", "3. 2026")
        self.fails(self.edited((f"{BASE}#sec-1-sums", "https://claude.ai/artifact/other#sec-1-sums")),
                   "the notes links use 2 bases")
        self.fails(read(FIXTURE).replace(BASE, "http://localhost/notes.html"),
                   "isn't the published page's https:// URL")
        self.fails(self.edited((f"({BASE}#sec-1-sums)", f"(<{BASE}#sec-1-sums>)")),
                   "a notes link written (<", "1. 2026")
        self.fails(self.edited(("| Notes: [§2.1]", "| Notes: [§2.1][m], [§2.1]")),
                   "a reference-style link or an autolink", "3. 2026")

    def test_only_notes_fields_hold_notes_links(self):
        """A link in Given, under ## Skip or in the intro's paragraph (a formula sheet's PDF with
        #page=2, a reference-style link) isn't a notes link: no id, base or form check reads it,
        with or without --plain. The same link in a Notes field fails."""
        pdf = "[the formula sheet](https://example.edu/sheet.pdf#page=2)"
        text = self.edited(("Given: the three rules' names, on the cover page", f"Given: {pdf}"),
                           ("after the exam's last lecture.", f"after the exam's last lecture; see {pdf}."),
                           ("Watch in order", "See [the map][m] and <https://example.edu/map>. Watch in order"))
        rc, out, err = self.run_on(text)
        self.assertEqual((rc, err), (0, ""), out)
        self.assertIn("3 links into the notes", out)
        rc, out, err = self.run_on(self.plain(text), "--plain")
        self.assertEqual((rc, err), (0, ""), out)
        self.fails(self.edited(("| Notes: [§1.1]", f"| Notes: {pdf}, [§1.1]")),
                   "#page=2 isn't an id in the notes page", "1. 2026")
        self.fails(self.edited(("| Notes: [§1.1]", f"| Notes: {pdf}, [§1.1]")),
                   "the notes links use 2 bases")
        self.fails(self.edited(("Given: none | Notes: [§1.1]", f"Given: none | Notes: {pdf}")),
                   "a link, with plain-text notes", "1. 2026", "--plain")

    def test_plain_text_notes(self):
        rc, out, err = self.run_on(self.plain(), "--plain")
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(out.strip(), "LECTURE PLAN OK: 3 lectures, 70 min at 1.5x over 2 days; sections named as text")
        self.fails(read(FIXTURE), "a link, with plain-text notes: name the section as text", "1. 2026", "--plain")
        self.fails(self.plain().replace("§1.1 Section", "[§1.1](https://example.com/notes)"),
                   "a link, with plain-text notes", "1. 2026", "--plain")
        # Every other check still holds.
        self.fails(self.plain().replace("(20 min) | Depth: Know cold", "(25 min) | Depth: Know cold"),
                   "the row says 25 min", "1. 2026", "--plain")

    def test_plain_notes_are_section_title_items(self):
        # With --plain, a Notes field is `§x.y Title` items joined by `, `; anything else fails.
        rc, out, err = self.run_on(self.plain().replace("§2.2 Section", "§2.2 Walks and paths"), "--plain")
        self.assertEqual((rc, err), (0, ""), out)
        message = "Notes is §x.y Title, several joined by `, `, with plain-text notes"
        for bad in ("see the graphs section", "§1.1", "1.1 Section", "§1.1 Section; §2.1 Basics",
                    "§1.1 Section,§2.1 Basics", "§1.1 Section, ", "§x Section"):
            with self.subTest(notes=bad):
                self.fails(self.plain().replace("Notes: §1.1 Section", f"Notes: {bad}"), message,
                           "1. 2026", "--plain")

    # ---- the cram order's **Lecture plan:** line (FB-031) ----

    LINE = "**Lecture plan:** practice/lecture-plan.md (70 min over 2 days)"

    def with_cram(self, cram, *flags, plan=None, beside=True):
        """Run on the fixture plan in a fresh practice/ folder, a cram order (cram text, or None for
        none) written beside it or, with beside False, elsewhere and named by --cram."""
        hub = tempfile.mkdtemp(dir=self.tmp)
        os.makedirs(os.path.join(hub, "practice"))
        path = os.path.join(hub, "practice", "lecture-plan.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(read(FIXTURE) if plan is None else plan)
        args = [sys.executable, LECTURE_CHECK, path, *flags]
        if cram is not None:
            where = os.path.join(hub, "practice" if beside else "", "cram-order.md")
            with open(where, "w", encoding="utf-8") as f:
                f.write(cram)
            if not beside:
                args += ["--cram", where]
        if "--plain" not in flags:
            args += ["--notes", self.notes]
        r = subprocess.run(args, capture_output=True, text=True, timeout=60, cwd=hub)
        return r.returncode, r.stdout, r.stderr

    def cram(self, line=None):
        text = read(os.path.join(SITE, "practice", "cram-order.md"))
        return text if line == "" else text.replace("## Short plan", (line or self.LINE) + "\n\n## Short plan", 1)

    def test_a_cram_order_beside_the_plan_carries_its_line(self):
        matched = OK + "; the cram order's Lecture plan line matches"
        for name, kwargs in (("beside", {}), ("named by --cram", {"beside": False})):
            with self.subTest(name):
                rc, out, err = self.with_cram(self.cram(), **kwargs)
                self.assertEqual((rc, err, out.strip()), (0, "", matched))
        rc, out, err = self.with_cram(self.cram(), "--plain", plan=self.plain())
        self.assertEqual((rc, err), (0, ""), out)
        # No cram order: the plan passes alone.
        rc, out, err = self.with_cram(None)
        self.assertEqual((rc, err, out.strip()), (0, "", OK))

    def test_a_cram_line_with_trailing_whitespace_matches(self):
        rc, out, err = self.with_cram(self.cram(self.LINE + " "))
        self.assertEqual((rc, err, out.strip()), (0, "", OK + "; the cram order's Lecture plan line matches"))

    def test_a_missing_or_mismatched_cram_line_fails_naming_both(self):
        rc, out, err = self.with_cram(self.cram(""))
        self.assertEqual(rc, 1, out)
        self.assertRegex(err, r"lecture_check: \S*practice/cram-order\.md: no \*\*Lecture plan:\*\* "
                              r"practice/lecture-plan\.md \(<M> min over <D> days\) line, and "
                              r"\S*practice/lecture-plan\.md is beside it")
        line = next(k for k, t in enumerate(self.cram().splitlines(), 1) if t.startswith("**Lecture plan:**"))
        for said, plan in (("75 min over 2 days", "70 min over 2 days"),
                           ("70 min over 3 days", "70 min over 2 days")):
            with self.subTest(said):
                rc, out, err = self.with_cram(self.cram(self.LINE.replace("70 min over 2 days", said)))
                self.assertEqual(rc, 1, out)
                self.assertRegex(err, rf"cram-order\.md:{line}: the \*\*Lecture plan:\*\* line says {said}, "
                                      rf"\S*practice/lecture-plan\.md:3's intro {plan}")
        # A plan that grew (its own sums right) and a cram line left behind.
        grown = self.edited(("70 min at", "75 min at"), ("(40 min)", "(45 min)"),
                            ("watch 0:00-30:00 (20 min)", "watch 0:00-37:30 (25 min)"))
        self.assertEqual(self.run_on(grown)[0], 0)
        rc, out, err = self.with_cram(self.cram(), plan=grown)
        self.assertEqual(rc, 1, out)
        self.assertIn("line says 70 min over 2 days", err)
        self.assertIn("lecture-plan.md:3's intro 75 min over 2 days", err)
        rc, out, err = self.with_cram(self.cram("**Lecture plan:** practice/lecture-plan.md (70 minutes)"))
        self.assertEqual(rc, 1, out)
        self.assertIn(f"cram-order.md:{line}: the lecture plan line is **Lecture plan:** "
                      "practice/lecture-plan.md (<M> min over <D> days)", err)
        r = subprocess.run([sys.executable, LECTURE_CHECK, FIXTURE, "--notes", self.notes, "--cram",
                            os.path.join(self.tmp, "no-cram.md")], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 2)
        self.assertIn("lecture_check: no ", r.stderr)

    def test_the_skip_section(self):
        text = read(FIXTURE)
        rc, out, err = self.run_on(text.replace("- 2026-02-12 Weighted graphs (Unit 2): after the exam's last lecture.",
                                                "- none"))
        self.assertEqual((rc, err), (0, ""))
        self.fails(text[:text.index("## Skip")], "no ## Skip section (- none, when nothing is skipped)")
        self.fails(text[:text.index("- 2026-02-12")], "## Skip has no item", "## Skip")
        self.fails(self.edited(("- 2026-02-12 Weighted graphs (Unit 2): after", "- 2026-02-12 Weighted graphs (Unit 2) after")),
                   "a Skip item is - <lecture or span>: <why>, or - none", "- 2026-02-12")
        skip = text[text.index("## Skip"):]
        moved = text.replace(skip, "").replace("## Day 2:", skip + "\n## Day 2:")
        self.fails(moved, "a day after ## Skip", "## Day 2:")
        self.fails(moved, "## Skip is the last section", "## Skip")

    def test_a_placeholder_and_the_title(self):
        self.fails(self.edited(("Given: none |", "Given: {{WHAT}} |")), "a {{ placeholder is left", "1. 2026")
        self.fails("\n\n" + read(FIXTURE).replace("# Lecture plan: GRF101 Midterm 1", "# GRF101", 1),
                   "the file starts with its # Lecture plan: <exam> title", 3)

    def test_exit_codes(self):
        self.assertEqual(self.run_on(read(FIXTURE))[0], 0)
        self.assertEqual(self.run_on(self.edited(("(40 min)", "(41 min)")))[0], 1)
        rc, _, err = self.run_on(read(FIXTURE), notes=os.path.join(self.tmp, "none.html"))
        self.assertEqual(rc, 2)
        self.assertIn("lecture_check: no ", err)
        latin = os.path.join(self.tmp, "latin.html")
        with open(latin, "wb") as f:
            f.write("<p id=\"sec-1\">caf\xe9</p>".encode("latin-1"))
        rc, _, err = self.run_on(read(FIXTURE), notes=latin)
        self.assertEqual(rc, 2)
        self.assertIn("latin.html isn't UTF-8 text", err)
        r = subprocess.run([sys.executable, LECTURE_CHECK, os.path.join(self.tmp, "absent.md"), "--plain"],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 2)
        r = subprocess.run([sys.executable, LECTURE_CHECK, "--speed", "2"], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 2)

    def test_the_defaults_are_the_hub_roots_paths(self):
        # Run from the hub root with no arguments, it reads practice/lecture-plan.md and
        # _build/notes.html, as cram_check.py reads its own.
        hub = os.path.join(self.tmp, "hub")
        os.makedirs(os.path.join(hub, "practice"))
        os.makedirs(os.path.join(hub, "_build"))
        shutil.copy(FIXTURE, os.path.join(hub, "practice", "lecture-plan.md"))
        shutil.copy(self.notes, os.path.join(hub, "_build", "notes.html"))
        r = subprocess.run([sys.executable, LECTURE_CHECK], cwd=hub, capture_output=True, text=True, timeout=60)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertEqual(r.stdout.strip(), OK)


if __name__ == "__main__":
    unittest.main()
