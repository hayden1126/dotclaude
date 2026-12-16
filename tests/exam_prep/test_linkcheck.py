"""skills/exam-prep/scripts/linkcheck.py: the notes' cross-references (STYLE S12).

A synthetic hub: a backbone with a registry (sections, an example, a figure, a hyphenated lettered
set and template placeholders that must not count) and two note files. Markdown mode: broken
links, registry ids never defined, duplicates, a `# §N` heading as an implicit id, bare `§N.M`
references (a failure when the backbone numbers the section, skipped inside that section, a
warning otherwise), an id followed by class tags (`{#ex-1-spin .rv}`) defined as `{#id}` is, and
--sections for a pilot unit (only its sections' files and registry rows checked; a link to an
unwritten section outside the list a PILOT line, not a failure; all else fails as before). HTML mode: unresolved and duplicate ids, parsed rather than grepped, and a source citation
(a.slink) with no in-page href."""
import contextlib
import importlib.util
import io
import os
import shutil
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(REPO, "skills", "exam-prep", "scripts", "linkcheck.py")

_spec = importlib.util.spec_from_file_location("linkcheck", SCRIPT)
linkcheck = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(linkcheck)

BACKBONE = """# Backbone

Ids look like `sec-N-<slug>`; placeholders such as `sec-1-{{SLUG}}` and `set-{{NAME}}-a` don't count.

## §1 Widgets (`sec-1`, file `notes/01-widgets.md`, full)

| § | Title | id | Sources | Practice | How it's tested |
|---|---|---|---|---|---|
| 1.1 | Basics | `sec-1-basics` | D1 pp.2-6 | HW1 Q1 | define |
| 1.2 | Must know | `sec-1-must-know` | summary | | checklist |

- Lettered sets: `set-widget-kinds-a` .. `-c`: a) round, b) square, c) flat [D1 p.4].
- Figures: `fig-1-gear` (static) [D1 p.5].
- Worked examples: `ex-1-spin` "Spinning a widget".

## §2 Gadgets (`sec-2`, file `notes/02-gadgets.md`, concise)

| § | Title | id | Sources | Practice | How it's tested |
|---|---|---|---|---|---|
| 2.1 | Levers | `sec-2-levers` | D2 #/1-3 | | |
"""

WIDGETS = """# §1 Widgets

Widgets come in three kinds {#set-widget-kinds-a} {#set-widget-kinds-b} {#set-widget-kinds-c}.

## 1.1 Basics {#sec-1-basics}

Every widget turns; this is the core of §1 and of §1.1. Kind [(a)](#set-widget-kinds-a) spins.

<!-- FIG fig-1-gear -->

> **Worked example 1.1: Spinning a widget** {#ex-1-spin}

Levers come later, in [§2.1 Levers](#sec-2-levers). `§2.1` in code is fine.

## 1.2 Must know {#sec-1-must-know}

- [Basics](#sec-1-basics)
"""

GADGETS = """# §2 Gadgets {#sec-2}

## 2.1 Levers {#sec-2-levers}

A lever is a widget (see [§1](#sec-1)).
"""


class Markdown(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, "_build"))
        os.makedirs(os.path.join(self.root, "notes"))
        self.write("_build/backbone.md", BACKBONE)
        self.write("notes/01-widgets.md", WIDGETS)
        self.write("notes/02-gadgets.md", GADGETS)

    def write(self, rel, text):
        with open(os.path.join(self.root, rel), "w", encoding="utf-8") as f:
            f.write(text)

    def run_check(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = linkcheck.main(["--root", self.root, *argv])
        return code, out.getvalue()

    def test_clean_notes_pass(self):
        code, out = self.run_check()
        self.assertEqual(code, 0, out)
        self.assertIn("2 files, 10 ids defined, 4 links, registry 10", out)

    def test_the_registry_ignores_placeholders_and_expands_sets(self):
        reg = linkcheck.registry(BACKBONE)
        self.assertIn("set-widget-kinds-c", reg)
        self.assertNotIn("sec-1-", reg)
        self.assertFalse([i for i in reg if "{" in i or "<" in i or i == "sec-N"])

    def test_failures(self):
        self.write("notes/02-gadgets.md", GADGETS.replace("{#sec-2-levers}", "")
                   + "\nSee [the gear](#fig-9-none). Recall §1.1 here.\n"
                   + "\nAgain {#sec-1-basics}.\n")
        code, out = self.run_check()
        self.assertEqual(code, 1)
        for line in ("BROKEN LINK 01-widgets.md: #sec-2-levers",
                     "BROKEN LINK 02-gadgets.md: #fig-9-none",
                     "REGISTRY ID NOT DEFINED: sec-2-levers",
                     "DUPLICATE ID: sec-1-basics",
                     "BARE REFERENCE 02-gadgets.md:7: §1.1 (make it a link)"):
            self.assertIn(line, out)

    def test_an_anchor_with_class_tags_defines_its_id(self):
        # CONVERT writes a review-tagged worked example `{#ex-N-slug .rv}`: the id is defined, as
        # `{#id}` is; a class tag with no id defines nothing.
        self.write("notes/01-widgets.md", WIDGETS.replace("{#ex-1-spin}", "{#ex-1-spin .rv}")
                   + "\nDrill [the spin](#ex-1-spin).\n\n> **Pitfall:** {.rv} Widgets jam.\n")
        code, out = self.run_check()
        self.assertEqual(code, 0, out)
        self.assertIn("2 files, 10 ids defined, 5 links, registry 10", out)
        self.write("notes/01-widgets.md", WIDGETS.replace("{#ex-1-spin}", "{#ex-1-spin .rv .wide}"))
        self.assertEqual(self.run_check()[0], 0)
        self.write("notes/01-widgets.md", WIDGETS.replace("{#ex-1-spin}", "{.rv}"))
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("REGISTRY ID NOT DEFINED: ex-1-spin", out)

    # ---- --sections, a pilot unit written alone ----

    def test_a_pilot_passes_with_a_link_to_an_unwritten_section(self):
        os.unlink(os.path.join(self.root, "notes", "02-gadgets.md"))
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("BROKEN LINK 01-widgets.md: #sec-2-levers", out)
        code, out = self.run_check("--sections", "1")
        self.assertEqual(code, 0, out)
        self.assertIn("1 files, 8 ids defined, 3 links, registry 8 (pilot: §1)", out)
        self.assertIn("PILOT: link to unwritten §2 01-widgets.md: #sec-2-levers", out)
        self.assertNotIn("BROKEN", out)
        self.assertNotIn("REGISTRY ID NOT DEFINED", out)

    def test_a_pilot_owns_a_set_id_by_its_block(self):
        # A lettered set's ids carry no section number: the block that registers them names it.
        os.unlink(os.path.join(self.root, "notes", "01-widgets.md"))
        self.write("notes/02-gadgets.md", GADGETS.replace("(see [§1](#sec-1))", "(kind [(a)](#set-widget-kinds-a))"))
        code, out = self.run_check("--sections", "2")
        self.assertEqual(code, 0, out)
        self.assertIn("PILOT: link to unwritten §1 02-gadgets.md: #set-widget-kinds-a", out)

    def test_a_pilot_checks_only_its_sections_registry_rows(self):
        self.write("notes/01-widgets.md", WIDGETS.replace("in [§2.1 Levers](#sec-2-levers)", "in a later section"))
        self.write("notes/02-gadgets.md", GADGETS.replace("{#sec-2-levers}", ""))
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("REGISTRY ID NOT DEFINED: sec-2-levers", out)
        code, out = self.run_check("--sections", "1")
        self.assertEqual(code, 0, out)
        self.assertIn("1 files, 8 ids defined, 2 links, registry 8 (pilot: §1)", out)
        self.assertEqual(self.run_check("--sections", "1,2")[0], 1)

    def test_a_pilot_fails_everything_else_as_before(self):
        cases = {
            # a written section outside the list: its notes file is read, the id isn't there
            "a written section's missing id": (
                GADGETS.replace("{#sec-2-levers}", ""), "BROKEN LINK 01-widgets.md: #sec-2-levers"),
            # an id no backbone section owns
            "a section the backbone lacks": (
                None, "BROKEN LINK 01-widgets.md: #sec-9-cogs"),
            # an id in the pilot's own section
            "the pilot's own section": (None, "BROKEN LINK 01-widgets.md: #sec-1-none"),
        }
        for name, (gadgets, line) in cases.items():
            with self.subTest(name):
                self.setUp()
                if gadgets is None:
                    os.unlink(os.path.join(self.root, "notes", "02-gadgets.md"))
                    self.write("notes/01-widgets.md", WIDGETS + f"\nSee [it](#{line.rsplit('#', 1)[1]}).\n")
                else:
                    self.write("notes/02-gadgets.md", gadgets)
                code, out = self.run_check("--sections", "1")
                self.assertEqual(code, 1, out)
                self.assertIn(line, out)
                bad_id = line.rsplit(" ", 1)[1]
                self.assertFalse([t for t in out.splitlines() if "PILOT" in t and t.endswith(bad_id)], out)
        # A bare reference to an unwritten section still fails (S12).
        self.setUp()
        os.unlink(os.path.join(self.root, "notes", "02-gadgets.md"))
        self.write("notes/01-widgets.md", WIDGETS + "\nLevers come in §2.1 too.\n")
        code, out = self.run_check("--sections", "1")
        self.assertEqual(code, 1, out)
        self.assertIn("BARE REFERENCE 01-widgets.md:", out)
        # A duplicate between the pilot and a written section outside it still fails.
        self.setUp()
        self.write("notes/02-gadgets.md", GADGETS + "\nAgain {#sec-1-basics}.\n")
        code, out = self.run_check("--sections", "1")
        self.assertEqual(code, 1, out)
        self.assertIn("DUPLICATE ID: sec-1-basics", out)

    def test_sections_usage_errors(self):
        os.unlink(os.path.join(self.root, "notes", "02-gadgets.md"))
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            self.assertEqual(linkcheck.main(["--root", self.root, "--sections", "9"]), 2)
            self.assertEqual(linkcheck.main(["--root", self.root, "--sections", "1,2"]), 2)
            for bad in ("x", "1,", "§1"):
                with self.assertRaises(SystemExit) as cm:
                    linkcheck.main(["--root", self.root, "--sections", bad])
                self.assertEqual(cm.exception.code, 2)
            with self.assertRaises(SystemExit):
                linkcheck.main(["--html", "x.html", "--sections", "1"])
        self.assertIn("--sections 9: the backbone has no ## §9", err.getvalue())
        self.assertIn("--sections 2: no notes/02-*.md", err.getvalue())

    def test_an_explicit_anchor_on_a_section_heading_is_not_counted_twice(self):
        code, out = self.run_check()
        self.assertNotIn("DUPLICATE ID: sec-2", out)

    def test_warnings_dont_fail(self):
        self.write("notes/02-gadgets.md", GADGETS + "\nExtra {#sec-2-extra}. Not covered: §2.7.\n")
        code, out = self.run_check()
        self.assertEqual(code, 0, out)
        self.assertIn("ID NOT IN REGISTRY (allowed, check): sec-2-extra", out)
        self.assertIn("BARE REFERENCE TO AN UNNUMBERED SECTION (allowed, check) "
                      "02-gadgets.md:7: §2.7", out)

    def test_fenced_code_counts_for_nothing(self):
        self.write("notes/02-gadgets.md", GADGETS + "\n```\nsee §1.1\n# §1 again {#sec-1-basics}\n"
                   "```\n\n~~~\n[x](#nowhere) §1.1\n~~~\n")
        code, out = self.run_check()
        self.assertEqual(code, 0, out)
        self.assertNotIn("DUPLICATE", out)

    def test_a_citation_of_another_document_is_not_a_bare_reference(self):
        self.write("notes/02-gadgets.md", GADGETS + "\nThe standard says so [W1 §1.1].\n")
        self.assertEqual(self.run_check()[0], 0)

    def test_a_bracketed_section_with_no_link_is_a_bare_reference(self):
        self.write("notes/02-gadgets.md", GADGETS + "\n- A point ([§1.1]).\n")
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        self.assertIn("BARE REFERENCE 02-gadgets.md:7: §1.1", out)

    def test_a_subsection_heading_sets_the_section_a_line_is_in(self):
        self.write("notes/02-gadgets.md", GADGETS + "\nAs this subsection, §2.1, shows.\n")
        self.assertEqual(self.run_check()[0], 0)

    def test_missing_inputs(self):
        os.remove(os.path.join(self.root, "_build", "backbone.md"))
        self.assertEqual(self.run_check()[0], 2)


class Html(unittest.TestCase):
    def check(self, page):
        with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False) as f:
            f.write(page)
        self.addCleanup(os.remove, f.name)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = linkcheck.main(["--html", f.name])
        return code, out.getvalue()

    def test_resolved_page_passes(self):
        code, out = self.check("<h2 id='sec-1'>A</h2><a href=\"#sec-1\">x</a><a href='#'>top</a>"
                               "<div data-id='sec-9'></div><a href='#sec%2D1'>enc</a>")
        self.assertEqual(code, 0, out)
        self.assertIn("2 in-page links, 1 ids; 0 unresolved; 0 duplicate ids", out)

    def test_a_link_to_another_published_page_is_not_an_in_page_link(self):
        # The review page links each row to its subsection on the notes page (CONVERT.md).
        code, out = self.check('<h2 id="sec-1">A</h2><a href="https://claude.ai/artifact/abc#sec-2-walks" '
                               'target="_blank" rel="noopener">2.1 Walks</a><a class="xref" href="#sec-1">A</a>')
        self.assertEqual(code, 0, out)
        self.assertIn("1 in-page links, 1 ids; 0 unresolved", out)

    def test_every_citation_links_into_the_page(self):
        # assemble.py links each a.slink to its row in the source key (FB-123).
        code, out = self.check('<tr id="src-D1"><td>D1</td></tr><p><a class="slink" href="#src-D1">D1 p.2</a></p>')
        self.assertEqual(code, 0, out)
        self.assertIn("0 citations with no in-page link", out)
        code, out = self.check('<tr id="src-D1"><td>D1</td></tr><p><a class="slink">D1 p.2</a> '
                               '<a class="note slink" href="https://x.example/d1">D1 p.3</a> '
                               '<a class="xref">not a citation</a></p>')
        self.assertEqual(code, 1, out)
        self.assertIn("2 citations with no in-page link", out)
        self.assertIn("CITATION WITH NO IN-PAGE LINK: D1 p.2", out)
        self.assertIn("CITATION WITH NO IN-PAGE LINK: D1 p.3", out)
        code, out = self.check('<p><a class="slink" href="#src-D9">D9 p.1</a></p>')
        self.assertEqual(code, 1, out)
        self.assertIn("UNRESOLVED #src-D9 (defined 0x)", out)

    def test_a_citation_in_another_case_than_its_row_resolves(self):
        # Notes cite the forum as `Ed #12`, MANIFEST's row is ED: the sample hub, so changed,
        # assembles, and its citation's href and the key's row id meet.
        spec = importlib.util.spec_from_file_location(
            "assemble", os.path.join(REPO, "skills", "exam-prep", "scripts", "assemble.py"))
        assemble = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(assemble)
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        root = os.path.join(tmp, "site")
        shutil.copytree(os.path.join(REPO, "tests", "exam_prep", "fixtures", "site"), root)
        sec1 = os.path.join(root, "_build", "frag", "sec1.html")
        with open(sec1, encoding="utf-8") as f:
            text = f.read()
        self.assertIn('<a class="slink">D1 p.4</a>', text)
        with open(sec1, "w", encoding="utf-8") as f:
            f.write(text.replace('<a class="slink">D1 p.4</a>', '<a class="slink">Ed #12</a>', 1))
        with open(os.path.join(root, "MANIFEST.md"), "a", encoding="utf-8") as f:
            f.write("| ED | `sources/forum/posts.md` | staff | n/a | in | no | n/a | Forum posts |\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(assemble.main(["--root", root]), 0, out.getvalue())
        page = os.path.join(root, "_build", "notes.html")
        with open(page, encoding="utf-8") as f:
            self.assertIn('href="#src-ED"', f.read())
        code, out = self.check_file(page)
        self.assertEqual(code, 0, out)
        self.assertIn("0 unresolved; 0 duplicate ids; 0 citations with no in-page link", out)

    def check_file(self, path):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = linkcheck.main(["--html", path])
        return code, out.getvalue()

    def test_a_missing_page_is_a_usage_error(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = linkcheck.main(["--html", os.path.join(tempfile.gettempdir(), "no-such-page.html")])
        self.assertEqual(code, 2)
        self.assertIn("no page at", err.getvalue())

    def test_unresolved_and_duplicates_fail(self):
        code, out = self.check('<p id="a"></p><p id="a"></p><a href="#a">1</a><a href="#b">2</a>'
                               '<script>var s = \'<p id="b"></p>\';</script>')
        self.assertEqual(code, 1)
        self.assertIn("UNRESOLVED #a (defined 2x)", out)
        self.assertIn("UNRESOLVED #b (defined 0x)", out)
        self.assertIn("DUPLICATE id a", out)


if __name__ == "__main__":
    unittest.main()
