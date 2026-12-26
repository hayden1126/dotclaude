"""skills/mocks: the template page and scripts/layout_check.py (stdlib only).

Each mutant is a temp copy of the template with a few exact string edits. It
must fail the check on the assertion it targets, and only on the assertions it
lists, so no assertion passes by being unable to fail. A static test ties every
assertion name in the check to a mutant. Every edit is matched
against the template in a browser-free test, so renaming a rule fails loudly
instead of turning a mutant into a pass. Browser cases skip with the reason
printed to stderr when no chrome-headless-shell is found. fixtures/previous-template.html is
the template from before the corner zoom, fixtures/template-2026-11.html the one from before
saved picks, fixtures/template-2026-12.html the one from before the compact sidebar, and
fixtures/template-2026-12-26.html the last one that drew before its load event: mocks
built from any of them must keep passing. A temp copy gets its own MOCK_ID, as a
mock built from the template does.
"""
import ast
import collections
import http.server
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "skills/mocks/template/mock.html"
CHECK = ROOT / "skills/mocks/scripts/layout_check.py"
# The template as it shipped before the corner zoom: mocks built from it must keep passing.
PREVIOUS_TEMPLATE = ROOT / "tests/mocks/fixtures/previous-template.html"
# The template as it shipped before saved picks, with no MOCK_ID.
NOVEMBER_TEMPLATE = ROOT / "tests/mocks/fixtures/template-2026-11.html"
# The template as it shipped before the compact sidebar (one full-width box a question), with a
# MOCK_ID of its own, as a mock built from it has.
DECEMBER_TEMPLATE = ROOT / "tests/mocks/fixtures/template-2026-12.html"
# The last template that read storage and drew as it was parsed, before its load event.
EARLY_TEMPLATE = ROOT / "tests/mocks/fixtures/template-2026-12-26.html"

spec = importlib.util.spec_from_file_location("layout_check", CHECK)
layout_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(layout_check)

try:
    BROWSER = layout_check.find_browser()
    SKIP_REASON = ""
except layout_check.NoBrowser as exc:
    BROWSER = None
    SKIP_REASON = f"browser cases skipped: {exc}"
    print(SKIP_REASON, file=sys.stderr)

LINE = re.compile(r"^(?P<result>ok  |FAIL) (?P<scope>[^:]+): (?P<kind>[^:]+): (?P<got>.*)$")

BODY_HEIGHT = ("height: calc(100dvh - env(safe-area-inset-top, 0px) "
               "- env(safe-area-inset-bottom, 0px)); ")
MAIN_FLEX = ".m-main { flex: 1 1 0; min-height: 0;"
PANEL_SCROLL = ".m-panel { min-height: 0; overflow-y: auto; padding: 1px;"
FIT_MIN = "Math.min(1, widthLeft / f.width, heightLeft / f.height)"
RESIZE_OBSERVER = 'new ResizeObserver(refit).observe(document.querySelector(".m-main"));\n'
RESIZE_LISTENER = 'addEventListener("resize", refit);\n'
PANEL_COLUMN = "minmax(var(--m-panel-min), 1fr)"
MAIN_ROWS = "grid-template-rows: minmax(0, 1fr);"
CONTROLS_OPEN = "const CONTROLS = [\n"
RENDER_OPEN = "function render(state) {\n"
PILLS_LINE = '  const pills = state.answers[0] === "Pill"'
WIDE_OVERFLOW = "  html { overflow: hidden; }\n"
GUTTER_RULE = "@media (width < 1101px) { html { scrollbar-gutter: stable; } }"
STACKED_COLUMNS = ".m-main { display: grid; grid-template-columns: minmax(0, 1fr);"
STACKED_WIDTH = ": frameEl.parentElement.clientWidth) - 1;"
RENDER_END = "</main></body></html>`;"
# The render's own timer rewrites its page every 4 ms, so it looks changed at any later read.
TICKING_RENDER_END = "</main><script>setInterval(() => { document.body.dataset.t = performance.now(); }, 4)<\\/script></body></html>`;"
def swap(text: str, old: str, new: str) -> str:
    """One exact replacement: a needle that stops matching fails here, not as a fixture left as it was."""
    if text.count(old) != 1:
        raise AssertionError(f"needle matched {text.count(old)} times, not once: {old!r}")
    return text.replace(old, new)


# A mock that keeps one loaded page and flips an attribute on it for each choice. Like any render it
# runs first before that page loads, so the page as it opens carries no look.
IN_PLACE_RENDER = """function render(state) {
  window.page ??= draw(state);
  const look = JSON.stringify([state.mode, state.screen, state.Density, state.answers]);
  document.getElementById("app").contentDocument?.documentElement.setAttribute("data-look", look);
  return window.page;
}
function draw(state) {
"""
# The same mock, with its write to the page put off to a microtask, after the click's own code.
IN_PLACE_DEFERRED_RENDER = """function render(state) {
  window.page ??= draw(state);
  const look = JSON.stringify([state.mode, state.screen, state.Density, state.answers]);
  queueMicrotask(() => document.getElementById("app").contentDocument?.documentElement.setAttribute("data-look", look));
  return window.page;
}
function draw(state) {
"""
# The same mock, with its write put off to a timer.
IN_PLACE_TIMER_RENDER = swap(swap(IN_PLACE_DEFERRED_RENDER, "queueMicrotask(() => document", "setTimeout(() => document"),
                             '"data-look", look));', '"data-look", look), 0);')
# The same mock, with its write put off to its own page's next frame, as a page that batches its writes
# does: those callbacks run after the top page's in each frame.
IN_PLACE_FRAME_RENDER = swap(
    IN_PLACE_RENDER, 'document.getElementById("app").contentDocument?.documentElement.setAttribute("data-look", look);',
    'const win = document.getElementById("app").contentWindow;\n'
    '  win?.requestAnimationFrame(() => win.document.documentElement.setAttribute("data-look", look));')
# The same mock, with its write put off two frames, as a page that writes after it paints does.
IN_PLACE_TWO_FRAME_RENDER = swap(
    IN_PLACE_RENDER, 'document.getElementById("app").contentDocument?.documentElement.setAttribute("data-look", look);',
    'const win = document.getElementById("app").contentWindow;\n'
    '  win?.requestAnimationFrame(() => win.requestAnimationFrame(() => win.document.documentElement.setAttribute("data-look", look)));')
# A control render() ignores.
UNWIRED = (CONTROLS_OPEN, CONTROLS_OPEN + '  { label: "Unwired", options: ["One", "Two"] },\n')
# A render script that throws 300 ms after its page's data-look turns to the corner's Compact.
LOOK_COMPACT_THROWS = """</main><script>new MutationObserver(() => {
  if (document.documentElement.dataset.look?.includes('"Compact"')) setTimeout(() => { throw new Error('x'); }, 300);
}).observe(document.documentElement, { attributes: true })<\\/script></body></html>`;"""
FRAME_HEIGHT = 'frameEl.style.height = Math.min(height, heightLeft + 1) + "px";'
SCALER_HEIGHT = 'scaler.style.height = height + "px";'
ZOOM_SCALE = "parseInt(state.zoom, 10) / 100"
CUSTOMERS_SCREENS = 'screens: ["Customers"] }'
MODES_LINE = 'const MODES = ["Light", "Dark"];'
FRAME_OVERFLOW = ".m-frame { overflow: auto;"
DENSITY_READ = 'compact = state.Density === "Compact"'
PANEL_VARIABLE = "--m-panel-min: 340px; "
FRAMES_BLOCK = """const FRAMES = [
  { label: "Laptop", width: 1440, height: 900 },
  { label: "iPad", width: 1024, height: 768 },
  { label: "Phone", width: 390, height: 844 },
];
"""
FRAME_HOOK = 'id="frame"'
QUESTIONS_OPEN = "const QUESTIONS = [\n"
QUESTIONS_CLOSE = "\n];\nconst ABOUT"
ID_LINE = 'const MOCK_ID = "orders-page-mock";'
RESET_OPEN = "function resetChoices() {\n"
REMOVE_FIXED = "  if (set.fixed) return;\n"
PASTE_OPEN = "function pasteChoices() {\n"
STATUS_TITLE = '{ title: "How should an order\'s status read?"'
OWN_ID = (ID_LINE, 'const MOCK_ID = "layout-test-mock";')


def extra_groups(count: int) -> str:
    """CONTROLS entries that widen the top row."""
    return "".join(f'  {{ label: "Group {n}", options: ["First choice", "Second choice", "Third choice"] }},\n'
                   for n in range(count))


# render_script_throws throws only inside the render one option loads, so it fails
# only while each click waits for that load before the page reopens.
# render_script_throws_late throws 100 ms after the render that the corner's Compact loads,
# a state only the click loop reaches, so it fails only while each click waits past that load.
# render_script_throws_late_at_the_defaults throws 350 ms after the render a viewer opens on
# loads, in the Laptop frame only, so the sizes' checks reload it at iPad first and the click
# loop reads each fresh open sooner: it fails only while the controls' check waits on the page
# as it opens. render_in_place_throws_late keeps one loaded page, and its own script throws
# 300 ms after the corner's Compact flips an attribute on it, so it fails only while a click
# that changes the render without reloading it waits too. render_in_place_throws_late_deferred
# flips it in a microtask after the click's own code, so it fails only while a click counts a
# change its microtasks make. render_in_place_throws_late_timer flips it on a timer, so it fails
# only while a click also counts a change that lands by the next frame, on a render that doesn't
# redraw itself.
# Each mutant: its edits, the assertion it must fail, and any other assertion
# that its break also trips by design (a panel that stops scrolling spills past
# the page, so the page scrolls too).
MUTANTS = {
    # Without the body height, flex: 1 1 0 collapses .m-main to 0 px: nothing scrolls,
    # the render just vanishes. Making the page scroll takes letting .m-main grow too.
    "page_collapses": {
        "edits": [("html { overflow: hidden; }", ""), (BODY_HEIGHT, "")],
        "kind": "render on screen",
        "must": {"page settles"},
        "also": {"page settles", "questions scroll"},
    },
    "page_scrolls": {
        "edits": [("html { overflow: hidden; }", ""), (BODY_HEIGHT, ""), (MAIN_FLEX, ".m-main { flex: none;")],
        "kind": "no page scroll",
        "also": {"page settles", "render fit", "render on screen", "render stays", "width fill"},
    },
    "render_off_screen": {
        "edits": [(FIT_MIN, "Math.min(1, widthLeft / f.width)")],
        "kind": "render on screen",
        "also": {"render fit"},
    },
    "too_many_controls": {
        "edits": [(CONTROLS_OPEN, CONTROLS_OPEN + extra_groups(9))],
        "kind": "top row",
        "also": set(),
    },
    "panel_does_not_scroll": {
        "edits": [(PANEL_SCROLL, ".m-panel { min-height: 0; padding: 1px;")],
        "kind": "questions scroll",
        "also": {"no page scroll"},
    },
    "render_moves_with_questions": {
        "edits": [(PANEL_SCROLL, ".m-panel { min-height: 0; padding: 1px;"),
                  (MAIN_ROWS, "grid-template-rows: auto; overflow-y: auto; scrollbar-width: none;")],
        "kind": "render stays",
        "also": {"questions scroll"},
    },
    "no_refit": {
        "edits": [(RESIZE_OBSERVER, ""), (RESIZE_LISTENER, "")],
        "kind": "render on screen",
        "scope": "resize",
        "also": {"render fit"},
    },
    "columns_do_not_fill": {
        "edits": [(PANEL_COLUMN, "var(--m-panel-min)")],
        "kind": "width fill",
        "also": set(),
    },
    "render_too_small": {
        "edits": [(FIT_MIN, "Math.min(0.2, widthLeft / f.width, heightLeft / f.height)")],
        "kind": "render fit",
        "also": set(),
    },
    "render_throws": {
        "edits": [(RENDER_OPEN, RENDER_OPEN + '  throw new Error("x");\n')],
        "kind": "no script errors",
        "also": {"render fit"},
    },
    "one_option_throws": {
        "edits": [(PILLS_LINE, '  if (state.answers[0] === "Plain text") throw new Error("x");\n' + PILLS_LINE)],
        "kind": "no script errors",
        "scope": "controls",
        "also": set(),
    },
    "option_throws_at_the_defaults_only": {
        "edits": [(PILLS_LINE, '  if (state.frame.label === "Laptop" && state.answers[0] === "Plain text") '
                               'throw new Error("x");\n' + PILLS_LINE)],
        "kind": "no script errors",
        "scope": "controls",
        "also": set(),
    },
    "zoom_cannot_scroll": {
        "edits": [(FRAME_OVERFLOW, ".m-frame { overflow: clip;")],
        "kind": "zoom 100% scrolls",
        "also": {"zoom 200% reaches 2x"},
    },
    # 200% that draws at 100%: the frame can't scroll past the render's own size.
    "zoom_200_stays_1x": {
        "edits": [(ZOOM_SCALE, f"Math.min(1, {ZOOM_SCALE})")],
        "kind": "zoom 200% reaches 2x",
        "also": set(),
    },
    # 200% whose scroll room is right but whose render still paints at 1x.
    "zoom_200_paints_1x": {
        "edits": [("app.style.transform = `scale(${k})`;", "app.style.transform = `scale(${Math.min(1, k)})`;")],
        "kind": "zoom 200% reaches 2x",
        "also": set(),
    },
    # A question's screens names a screen SCREENS lacks: the shell throws once the page is built.
    "screens_typo": {
        "edits": [(CUSTOMERS_SCREENS, 'screens: ["Customer"] }')],
        "kind": "no script errors",
        "also": set(),
    },
    "render_script_throws": {
        "edits": [(RENDER_END, """</main>${!pills && summary ? "<script>throw new Error('x')<\\/script>" : ""}</body></html>`;""")],
        "kind": "no script errors",
        "scope": "controls",
        "also": set(),
    },
    "render_script_throws_late": {
        "edits": [(RENDER_END, """</main>${compact ? "<script>addEventListener('load', () => setTimeout(() => { throw new Error('x'); }, 100))<\\/script>" : ""}</body></html>`;""")],
        "kind": "no script errors",
        "scope": "controls",
        "also": set(),
    },
    "render_script_throws_late_at_the_defaults": {
        "edits": [(RENDER_END, """</main>${state.frame.label === "Laptop" && state.screen === "Orders" && !dark && !compact && pills && summary ? "<script>addEventListener('load', () => setTimeout(() => { throw new Error('x'); }, 350))<\\/script>" : ""}</body></html>`;""")],
        "kind": "no script errors",
        "scope": "controls",
        "also": set(),
    },
    "render_in_place_throws_late": {
        "edits": [(RENDER_OPEN, IN_PLACE_RENDER), (RENDER_END, LOOK_COMPACT_THROWS)],
        "kind": "no script errors",
        "scope": "controls",
        "also": set(),
    },
    "render_in_place_throws_late_deferred": {
        "edits": [(RENDER_OPEN, IN_PLACE_DEFERRED_RENDER), (RENDER_END, LOOK_COMPACT_THROWS)],
        "kind": "no script errors",
        "scope": "controls",
        "also": set(),
    },
    "render_in_place_throws_late_timer": {
        "edits": [(RENDER_OPEN, IN_PLACE_TIMER_RENDER), (RENDER_END, LOOK_COMPACT_THROWS)],
        "kind": "no script errors",
        "scope": "controls",
        "also": set(),
    },
    # A shell control outside the top row, the corner and the questions: its handler only runs when
    # the check clicks every button the shell shows.
    "reset_throws": {
        "edits": [(RESET_OPEN, RESET_OPEN + '  throw new Error("x");\n')],
        "kind": "no script errors",
        "scope": "controls",
        "also": set(),
    },
    # Copy writes the title as it is; the paste's line parser trims the leading space, so the
    # viewer's own choices no longer map back to the question.
    "title_breaks_round_trip": {
        "edits": [(STATUS_TITLE, STATUS_TITLE.replace('"How', '" How'))],
        "kind": "choices round trip",
        "also": set(),
    },
    # Two questions whose title and option line up: Copy writes "Size: Big: Yes" for the second,
    # and the paste's longest-title rule maps it to the first, where it equals the default pick.
    # Nothing is listed as unmatched; only a pasted pick that differs from the viewer's shows it.
    "option_maps_to_another_question": {
        "edits": [(QUESTIONS_OPEN, QUESTIONS_OPEN + '  { title: "Size: Big", options: ["Yes", "No"] },\n'
                                   '  { title: "Size", options: ["Big: Yes", "Small"] },\n')],
        "kind": "choices round trip",
        "also": set(),
    },
    # The paste trims each line, so an option that ends in a space never matches. It isn't a
    # default pick, so only a round trip of the second options reaches it.
    "option_with_a_trailing_space": {
        "edits": [('options: ["Keep it", "Drop it"]', 'options: ["Keep it", "Drop it "]')],
        "kind": "choices round trip",
        "also": set(),
    },
    # A pasted set that stays after its remove button: the round trip's own failure branch.
    "pasted_set_stays": {
        "edits": [(REMOVE_FIXED, "  if (set.fixed || set.name.startsWith(\"Round trip\")) return;\n")],
        "kind": "choices round trip",
        "also": set(),
    },
    # Only the round trip reaches the paste's Add (it sits in a closed <details>): its throw must
    # fail the controls' error line, while the round trip itself only says SKIP.
    "paste_throws": {
        "edits": [(PASTE_OPEN, PASTE_OPEN + '  throw new Error("x");\n')],
        "kind": "no script errors",
        "scope": "controls",
        "also": set(),
    },
    "frame_clips_render": {
        "edits": [(SCALER_HEIGHT, 'scaler.style.height = Math.ceil(height / 2) + "px";'),
                  (FRAME_HEIGHT, 'frameEl.style.height = Math.ceil(height / 2) + "px";')],
        "kind": "render fit",
        "also": {"zoom 100% scrolls", "zoom 200% reaches 2x"},
    },
    "stacked_two_columns": {
        "edits": [(STACKED_COLUMNS, ".m-main { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);")],
        "kind": "one column",
        "also": set(),
    },
    "stacked_sideways_scroll": {
        "edits": [(GUTTER_RULE, GUTTER_RULE + "\n@media (width < 1101px) { .m-panel { min-width: 1400px; } }")],
        "kind": "no sideways scroll",
        "also": set(),
    },
    "stacked_render_too_wide": {
        "edits": [(STACKED_WIDTH, ": 99999) - 1;")],
        "kind": "render in width",
        "also": {"render fit"},
    },
    "stacked_page_cannot_scroll": {
        "edits": [(WIDE_OVERFLOW, ""), (GUTTER_RULE, GUTTER_RULE + "\nhtml { overflow: hidden; }")],
        "kind": "page scrolls",
        "also": set(),
    },
}


def apply_edits(source: str, edits: list[tuple[str, str]]) -> str:
    """Apply exact one-match edits; a miss raises instead of leaving a clean copy."""
    for old, new in edits:
        count = source.count(old)
        if count != 1:
            raise AssertionError(f"edit target matched {count} times, not once: {old!r}")
        source = source.replace(old, new)
    return source


def run_check(page: pathlib.Path, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CHECK), str(page)], capture_output=True, text=True,
                          timeout=170, env=env)


def parsed(out: str) -> list[dict]:
    return [m.groupdict() for m in map(LINE.match, out.splitlines()) if m]


class TemporaryPages(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(prefix="mock-layout-test-")
        self.addCleanup(self.dir.cleanup)
        self.template = TEMPLATE.read_text(encoding="utf-8")

    def page(self, edits: list[tuple[str, str]] = (), own_id: bool = True) -> pathlib.Path:
        path = pathlib.Path(self.dir.name, "page.html")
        path.write_text(apply_edits(self.template, [OWN_ID] * own_id + list(edits)), encoding="utf-8")
        return path


class StaticFiles(TemporaryPages):
    def test_every_mutation_string_matches_the_template_once(self):
        for name, mutant in MUTANTS.items():
            with self.subTest(name):
                apply_edits(self.template, mutant["edits"])
        apply_edits(self.template, [OWN_ID])
        apply_edits(self.template, [(FRAMES_BLOCK, ""), (FRAME_HOOK, 'id="x"'),
                                    (QUESTIONS_OPEN, ""), (QUESTIONS_CLOSE, "")])

    def test_the_check_reads_the_template_s_id(self):
        self.assertEqual(layout_check.template_id(), "orders-page-mock")
        self.assertEqual(self.template.count(ID_LINE), 1)

    def test_every_assertion_has_a_mutant(self):
        source = CHECK.read_text(encoding="utf-8")
        kinds = set(re.findall(r'report\.check\(\s*scope,\s*"([^"]+)"', source))
        self.assertGreaterEqual(len(kinds), 12)
        covered = {m["kind"] for m in MUTANTS.values()}
        covered |= {kind for m in MUTANTS.values() for kind in m.get("must", ())}
        self.assertEqual(kinds - covered, set())

    def test_no_name_in_the_check_is_set_twice(self):
        # A second constant of one name replaces the first for every use, the earlier ones included.
        tree = ast.parse(CHECK.read_text(encoding="utf-8"))
        names = collections.Counter(target.id for node in tree.body if isinstance(node, ast.Assign)
                                    for target in node.targets if isinstance(target, ast.Name))
        self.assertEqual([name for name, count in names.items() if count > 1], [])

    def test_an_error_line_counts_the_errors_it_leaves_out(self):
        self.assertEqual(layout_check.error_list([]), "none")
        self.assertEqual(layout_check.error_list(["a", "b"]), "a; b")
        self.assertEqual(layout_check.error_list(["a", "b", "c", "d"]), "a; b; and 2 more")
        self.assertEqual(layout_check.error_list([""]), "an error with no message")

    def test_no_em_dash_in_shipped_files(self):
        for path in (TEMPLATE, CHECK, pathlib.Path(__file__)):
            self.assertNotIn(chr(0x2014), path.read_text(encoding="utf-8"), path.name)

    def test_template_page_contract(self):
        for needle in ('<!doctype html>', '<meta charset="utf-8">',
                       'content="width=device-width, initial-scale=1, viewport-fit=cover"',
                       '<meta name="claude:viewport-fit-sides" content="cover">',
                       '--m-panel-min: 340px', '--m-gap: 12px',
                       'padding-left: max(16px, env(safe-area-inset-left, 0px))',
                       'padding-right: max(16px, env(safe-area-inset-right, 0px))',
                       'top: env(safe-area-inset-top, 0px)',
                       ':root:not([data-theme="light"])', ':root[data-theme="dark"]'):
            self.assertIn(needle, self.template)
        self.assertNotIn("352", self.template)


class MissingInputs(TemporaryPages):
    def test_bad_mock_chrome_exits_2_with_a_hint(self):
        env = {**os.environ, "MOCK_CHROME": str(pathlib.Path(self.dir.name, "no-such-browser"))}
        result = run_check(self.page(), env)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("MOCK_CHROME", result.stderr)
        self.assertIn("npx", result.stderr)

    def test_a_browser_that_never_answers_exits_2(self):
        env = {**os.environ, "MOCK_CHROME": "/bin/false"}
        result = run_check(self.page(), env)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertNotIn("stopped responding", result.stdout)
        self.assertIn("npx", result.stderr.splitlines()[-1])

    def test_no_browser_anywhere_exits_2_with_a_hint(self):
        env = {"HOME": self.dir.name, "PATH": self.dir.name}
        result = run_check(self.page(), env)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("npx", result.stderr)

    def test_missing_page_exits_2(self):
        result = run_check(pathlib.Path(self.dir.name, "absent.html"))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("absent.html", result.stderr)


@unittest.skipUnless(BROWSER, SKIP_REASON or "browser found")
class CleanPages(TemporaryPages):
    def test_template_passes_and_the_scroll_assertion_is_real(self):
        result = run_check(self.page())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.splitlines()[-1], "LAYOUT_OK")
        lines = parsed(result.stdout)
        self.assertEqual([l for l in lines if l["result"] == "FAIL"], [])
        scrolled = [l for l in lines if l["kind"] == "questions scroll" and l["got"].startswith("scrolled ")]
        small = {l["scope"].split()[1] for l in scrolled}
        self.assertLessEqual({"1280x680", "1101x700"}, small, "the template's questions must overflow here")

    def test_a_mock_from_the_previous_template_still_passes(self):
        # Mocks built before the corner zoom have Fit and 100% in the top row and no 200%.
        result = run_check(PREVIOUS_TEMPLATE)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.splitlines()[-1], "LAYOUT_OK")
        self.assertNotIn("zoom 200%", result.stdout)

    def test_a_mock_from_before_saved_picks_still_passes(self):
        result = run_check(NOVEMBER_TEMPLATE)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.splitlines()[-1], "LAYOUT_OK")
        self.assertNotIn("WARN", result.stdout)

    def test_a_mock_from_before_the_compact_sidebar_still_passes(self):
        result = run_check(DECEMBER_TEMPLATE)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.splitlines()[-1], "LAYOUT_OK")
        self.assertNotIn("WARN", result.stdout)

    def test_a_mock_that_draws_before_its_load_event_still_passes(self):
        result = run_check(EARLY_TEMPLATE)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.splitlines()[-1], "LAYOUT_OK")
        self.assertNotIn("WARN", result.stdout)

    def test_a_mock_that_never_draws_fails(self):
        result = run_check(self.page([("setTimeout(startOnce, 1000);\n", ""), ("requestAnimationFrame(startOnce)", "0")]))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("did not finish loading", result.stdout)

    def test_the_template_itself_passes_with_no_warning(self):
        result = run_check(TEMPLATE)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.splitlines()[-1], "LAYOUT_OK")
        self.assertNotIn("WARN", result.stdout)

    def test_a_copy_that_keeps_the_template_s_id_warns(self):
        result = run_check(self.page(own_id=False))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('WARN MOCK_ID is the template\'s own "orders-page-mock"', result.stdout)
        self.assertEqual(result.stdout.splitlines()[-1], "LAYOUT_OK")

    def test_every_wide_assertion_runs_for_every_frame(self):
        lines = parsed(run_check(self.page()).stdout)
        for size in ("1905x960", "1440x800", "1280x680", "1101x700"):
            for frame in ("Laptop", "iPad", "Phone"):
                kinds = {l["kind"] for l in lines if l["scope"] == f"wide {size} {frame}"}
                self.assertEqual(kinds, {"width fill", "render on screen", "render fit", "no script errors",
                                         "no page scroll", "top row", "questions scroll", "render stays"},
                                 f"{size} {frame}")

    def test_every_stacked_assertion_runs_for_every_frame(self):
        lines = parsed(run_check(self.page()).stdout)
        for size in ("1100x800", "900x800", "1024x768", "390x844"):
            for frame in ("Laptop", "iPad", "Phone"):
                kinds = {l["kind"] for l in lines if l["scope"] == f"stacked {size} {frame}"}
                self.assertEqual(kinds, {"one column", "no sideways scroll", "render in width", "render fit",
                                         "no script errors", "page scrolls"}, f"{size} {frame}")

    def test_the_resize_goes_both_ways(self):
        scopes = {l["scope"] for l in parsed(run_check(self.page()).stdout)}
        self.assertLessEqual({"resize 1905x960 to 1280x680", "resize 1280x680 to 1905x960"}, scopes)

    def test_one_custom_frame_passes(self):
        kiosk = 'const FRAMES = [\n  { label: "Kiosk", width: 1080, height: 1920 },\n];\n'
        result = run_check(self.page([(FRAMES_BLOCK, kiosk)]))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        scopes = {l["scope"] for l in parsed(result.stdout)}
        self.assertIn("wide 1440x800 Kiosk", scopes)
        self.assertFalse([s for s in scopes if "Laptop" in s])

    def test_page_missing_frame_exits_2_and_names_it(self):
        result = run_check(self.page([(FRAME_HOOK, 'id="not-frame"')]))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("#frame", result.stderr)

    def test_a_missing_css_variable_exits_2_and_names_it(self):
        result = run_check(self.page([(PANEL_VARIABLE, "")]))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("--m-panel-min", result.stderr)

    def test_a_css_variable_the_check_cannot_read_exits_2(self):
        result = run_check(self.page([(PANEL_VARIABLE, "--m-panel-min: min(340px, 30vw); ")]))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("--m-panel-min", result.stderr)

    def test_a_css_variable_in_other_units_exits_2(self):
        result = run_check(self.page([(PANEL_VARIABLE, "--m-panel-min: 20rem; ")]))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("--m-panel-min", result.stderr)

    def test_a_file_that_is_not_a_page_exits_2(self):
        path = pathlib.Path(self.dir.name, "notes.pdf")
        path.write_text("x")
        result = run_check(path)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("not an HTML page", result.stderr)

    def test_a_browser_killed_mid_run_is_not_the_page_s_failure(self):
        wrapper = pathlib.Path(self.dir.name, "x-headless-shell")
        wrapper.write_text(f'#!/bin/sh\n( sleep 3; kill -9 $$ ) 3>&- 4>&- &\nexec "{BROWSER}" "$@"\n')
        wrapper.chmod(0o755)
        result = run_check(self.page(), {**os.environ, "MOCK_CHROME": str(wrapper)})
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertNotIn("FAIL the page", result.stdout)
        self.assertIn("says nothing about the page", result.stderr)

    def test_a_dead_control_warns_and_a_live_one_does_not(self):
        self.assertNotIn("WARN", run_check(self.page()).stdout)
        result = run_check(self.page([(DENSITY_READ, 'compact = state.density === "Compact"')]))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertRegex(result.stdout, r"WARN controls: Compact \(Density\) changed nothing")
        self.assertEqual(result.stdout.splitlines()[-1], "LAYOUT_OK")

    def test_a_dead_control_warns_on_a_render_that_redraws_itself(self):
        # A render whose timer rewrites its page looks changed at any later read, so there only a
        # change made within the click counts. The wired controls (the corner's Density, every
        # question's options) still change it at once, so the dead one alone warns.
        result = run_check(self.page([UNWIRED, (RENDER_END, TICKING_RENDER_END)]))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.splitlines()[-1], "LAYOUT_OK")
        warnings = [line for line in result.stdout.splitlines() if line.startswith("WARN")]
        self.assertEqual(len(warnings), 1, result.stdout)
        self.assertRegex(warnings[0], r"^WARN controls: Two \(Unwired\) changed nothing")
        self.assertIn("a change put off to a timer, a message or the next frame doesn't count", warnings[0])

    def test_a_mock_s_own_zoom_group_changes_nothing(self):
        own = CONTROLS_OPEN + '  { label: "Zoom", options: ["Near", "Far"] },\n'
        result = run_check(self.page([(CONTROLS_OPEN, own)]))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertRegex(result.stdout, r"WARN controls: Far \(Zoom\) changed nothing")

    def test_a_render_updated_in_place_warns_only_on_a_dead_control(self):
        # Its page as it opens carries no look, so without the pre-click any first click looked like
        # a change, a dead control's included.
        result = run_check(self.page([UNWIRED, (RENDER_OPEN, IN_PLACE_RENDER)]))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        warnings = [line for line in result.stdout.splitlines() if line.startswith("WARN")]
        self.assertEqual(len(warnings), 1, result.stdout)
        self.assertRegex(warnings[0], r"^WARN controls: Two \(Unwired\) changed nothing")
        self.assertNotIn("doesn't count", warnings[0])

    def test_a_render_updated_in_place_on_its_own_frame_warns_only_on_a_dead_control(self):
        # Its writes land after the top page's frame callbacks: a read on the top page's next frame
        # missed every wired control's change (b30eaf0 warned on all seven), and the pre-click's own
        # write landed in time to read as the dead control's change.
        result = run_check(self.page([UNWIRED, (RENDER_OPEN, IN_PLACE_FRAME_RENDER)]))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        warnings = [line for line in result.stdout.splitlines() if line.startswith("WARN")]
        self.assertEqual(len(warnings), 1, result.stdout)
        self.assertRegex(warnings[0], r"^WARN controls: Two \(Unwired\) changed nothing")

    def test_a_render_whose_source_changes_once_after_the_open_warns_on_a_dead_control(self):
        # The shell's first render() runs while its page is still loading, and every later one after,
        # so the pre-click alone changes the source here. The click must not read that reload as its
        # own change.
        once = (RENDER_END, '</main><p>${document.readyState === "complete" ? "after load" : "at load"}</p></body></html>`;')
        result = run_check(self.page([UNWIRED, once]))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        warnings = [line for line in result.stdout.splitlines() if line.startswith("WARN")]
        self.assertEqual(len(warnings), 1, result.stdout)
        self.assertRegex(warnings[0], r"^WARN controls: Two \(Unwired\) changed nothing")

    def test_a_render_updated_in_place_two_frames_later_warns_only_on_a_dead_control(self):
        # The check waits for the page to hold still after the pre-click and after the click, so the
        # pre-click's late write isn't read as the click's change, and a wired one's late write is.
        # Each wait is on the render's own page's frame: on the top page's, the reads see two still
        # frames before the second-frame write lands.
        result = run_check(self.page([UNWIRED, (RENDER_OPEN, IN_PLACE_TWO_FRAME_RENDER)]))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        warnings = [line for line in result.stdout.splitlines() if line.startswith("WARN")]
        self.assertEqual(len(warnings), 1, result.stdout)
        self.assertRegex(warnings[0], r"^WARN controls: Two \(Unwired\) changed nothing")

    def test_a_render_updated_in_place_a_microtask_later_warns_only_on_a_dead_control_while_it_redraws(self):
        # The click's microtasks run before any timer of the render's can, so the change they make
        # counts as the click's own, ticker or not. The one WARN's words show the ticker was seen.
        result = run_check(self.page([UNWIRED, (RENDER_OPEN, IN_PLACE_DEFERRED_RENDER), (RENDER_END, TICKING_RENDER_END)]))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        warnings = [line for line in result.stdout.splitlines() if line.startswith("WARN")]
        self.assertEqual(len(warnings), 1, result.stdout)
        self.assertRegex(warnings[0], r"^WARN controls: Two \(Unwired\) changed nothing")
        self.assertIn("doesn't count", warnings[0])

    def test_a_page_hanging_at_load_is_the_page_s_failure(self):
        result = run_check(self.page([(RENDER_OPEN, RENDER_OPEN + "  for (;;) {}\n")]))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("FAIL the page stopped responding", result.stdout)

    def test_a_hanging_page_is_the_page_s_failure(self):
        hang = RENDER_OPEN + '  if (state.Density === "Compact") for (;;) {}\n'
        result = run_check(self.page([(RENDER_OPEN, hang)]))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("FAIL the page stopped responding", result.stdout)

    def test_a_broken_script_is_named_not_just_its_missing_hooks(self):
        result = run_check(self.page([(RENDER_OPEN, RENDER_OPEN + "  const junk = `<script></scr" + "ipt>`;\n")]))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("its script failed:", result.stderr)

    def test_a_page_that_breaks_the_check_s_own_script_is_the_page_s_failure(self):
        poison = RENDER_OPEN + '  document.querySelector = () => { throw new Error("poisoned"); };\n'
        result = run_check(self.page([(RENDER_OPEN, poison)]))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("FAIL the page broke the check", result.stdout)


@unittest.skipUnless(BROWSER, SKIP_REASON or "browser found")
class Mutants(TemporaryPages):
    def assert_mutant_fails(self, name: str):
        mutant = MUTANTS[name]
        result = run_check(self.page(mutant["edits"]))
        out = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, out)
        failed = [l for l in parsed(result.stdout) if l["result"] == "FAIL"]
        scope = mutant.get("scope", "")
        self.assertTrue([l for l in failed if l["kind"] == mutant["kind"] and l["scope"].startswith(scope)],
                        f"{mutant['kind']!r} did not fail:\n{out}")
        self.assertLessEqual(mutant.get("must", set()), {l["kind"] for l in failed}, out)
        self.assertLessEqual({l["kind"] for l in failed}, {mutant["kind"]} | mutant["also"], out)
        self.assertRegex(result.stdout.splitlines()[-1], r"^\d+ of \d+ assertions FAILED$")
        return result

    def test_page_collapses(self):
        self.assert_mutant_fails("page_collapses")

    def test_page_scrolls(self):
        self.assert_mutant_fails("page_scrolls")

    def test_render_off_screen(self):
        self.assert_mutant_fails("render_off_screen")

    def test_too_many_controls(self):
        self.assert_mutant_fails("too_many_controls")

    def test_panel_does_not_scroll(self):
        self.assert_mutant_fails("panel_does_not_scroll")

    def test_render_moves_with_questions(self):
        self.assert_mutant_fails("render_moves_with_questions")

    def test_no_refit(self):
        self.assert_mutant_fails("no_refit")

    def test_columns_do_not_fill(self):
        self.assert_mutant_fails("columns_do_not_fill")

    def test_render_too_small(self):
        self.assert_mutant_fails("render_too_small")

    def test_render_throws(self):
        # render() throws on every call, so each fresh open in the controls' loop adds errors: the
        # line names two and counts the rest.
        result = self.assert_mutant_fails("render_throws")
        line = [l for l in parsed(result.stdout) if l["scope"].startswith("controls") and l["kind"] == "no script errors"]
        self.assertRegex(line[0]["got"], r"; and \d+ more$", result.stdout)

    def test_one_option_throws(self):
        self.assert_mutant_fails("one_option_throws")

    def test_option_throws_at_the_defaults_only(self):
        self.assert_mutant_fails("option_throws_at_the_defaults_only")

    def test_zoom_cannot_scroll(self):
        self.assert_mutant_fails("zoom_cannot_scroll")

    def test_zoom_200_stays_1x(self):
        self.assert_mutant_fails("zoom_200_stays_1x")

    def test_zoom_200_paints_1x(self):
        self.assert_mutant_fails("zoom_200_paints_1x")

    def test_screens_typo(self):
        self.assert_mutant_fails("screens_typo")

    def test_reset_throws(self):
        self.assert_mutant_fails("reset_throws")

    def test_title_breaks_round_trip(self):
        self.assert_mutant_fails("title_breaks_round_trip")

    def test_option_maps_to_another_question(self):
        self.assert_mutant_fails("option_maps_to_another_question")

    def test_option_with_a_trailing_space(self):
        self.assert_mutant_fails("option_with_a_trailing_space")

    def test_pasted_set_stays(self):
        self.assert_mutant_fails("pasted_set_stays")

    def test_a_throw_during_the_round_trip_skips_it_and_names_the_step(self):
        # one_option_throws: the default is "Pill", and the throw comes when the round trip moves the
        # viewer on to "Plain text". paste_throws: the paste's Add throws.
        for name, step in (("one_option_throws", "moving your own picks one option on"),
                           ("paste_throws", "pasting them back")):
            with self.subTest(name):
                result = run_check(self.page(MUTANTS[name]["edits"]))
                self.assertRegex(result.stdout, rf"(?m)^SKIP round trip [^:]+: a script error stopped it while "
                                                rf"{step}: Uncaught Error: x;")
                self.assertNotIn("choices round trip", result.stdout)

    def test_paste_throws(self):
        self.assert_mutant_fails("paste_throws")

    def test_render_script_throws(self):
        self.assert_mutant_fails("render_script_throws")

    def test_render_script_throws_late(self):
        self.assert_mutant_fails("render_script_throws_late")

    def test_render_script_throws_late_at_the_defaults(self):
        self.assert_mutant_fails("render_script_throws_late_at_the_defaults")

    def test_render_in_place_throws_late(self):
        self.assert_mutant_fails("render_in_place_throws_late")

    def test_render_in_place_throws_late_deferred(self):
        self.assert_mutant_fails("render_in_place_throws_late_deferred")

    def test_render_in_place_throws_late_timer(self):
        self.assert_mutant_fails("render_in_place_throws_late_timer")

    def test_frame_clips_render(self):
        self.assert_mutant_fails("frame_clips_render")

    def test_stacked_two_columns(self):
        self.assert_mutant_fails("stacked_two_columns")

    def test_stacked_sideways_scroll(self):
        self.assert_mutant_fails("stacked_sideways_scroll")

    def test_stacked_render_too_wide(self):
        self.assert_mutant_fails("stacked_render_too_wide")

    def test_stacked_page_cannot_scroll(self):
        self.assert_mutant_fails("stacked_page_cannot_scroll")


class NestedApp(http.server.BaseHTTPRequestHandler):
    """Pages a render nests from another origin, as a wrapped dev app is: /ok is clean, /boom throws
    as it loads, /app throws only for ?opt=Plain%20text, /slow does the same after a 1.5 s wait, as a
    big dev bundle can, /late throws 100 ms after its own load for ?opt=Compact, as an app's timer or
    late request can, and /outer nests /boom from a third origin. /ok?n=3 or more also waits
    1.5 s: n counts the questions on their second option, which only the round trip reaches."""

    def do_GET(self):
        path, _, query = self.path.partition("?")
        port = self.server.server_address[1]
        if path == "/slow" and "Plain%20text" in query:
            time.sleep(1.5)
        if path == "/ok" and int(dict(p.split("=") for p in query.split("&") if "=" in p).get("n", 0)) >= 3:
            time.sleep(1.5)
        body = {
            "/ok": "<p>app</p>",
            "/boom": "<script>throw new Error('nested boom')</script>",
            "/slow": "<script>if (new URLSearchParams(location.search).get('opt') === 'Plain text') "
                     "throw new Error('nested option boom')</script>",
            "/app": "<script>if (new URLSearchParams(location.search).get('opt') === 'Plain text') "
                    "throw new Error('nested option boom')</script>",
            "/late": "<script>if (new URLSearchParams(location.search).get('opt') === 'Compact') "
                     "addEventListener('load', () => setTimeout(() => { throw new Error('nested late boom'); }, 100))</script>",
            "/outer": f"<iframe src='http://localhost:{port}/boom'></iframe>",
        }.get(path)
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(f"<!doctype html>{body or ''}".encode())

    def log_message(self, *args):
        pass


@unittest.skipUnless(BROWSER, SKIP_REASON or "browser found")
class NestedFrames(TemporaryPages):
    """A render that nests a frame from another origin, out of process (http on 127.0.0.1 under a
    file:// page) or in it (a sandboxed srcdoc): that frame's errors count as the page's own."""

    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), NestedApp)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def nesting(self, frame: str) -> pathlib.Path:
        return self.page([(RENDER_END, f"</main>{frame}</body></html>`;")])

    def failed(self, result) -> list[dict]:
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        return [l for l in parsed(result.stdout) if l["result"] == "FAIL"]

    def test_a_clean_nested_page_passes(self):
        result = run_check(self.nesting(f'<iframe src="{self.base}/ok" title="app"></iframe>'))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("WARN", result.stdout)

    def test_a_nested_page_that_throws_fails(self):
        failed = self.failed(run_check(self.nesting(f'<iframe src="{self.base}/boom" title="app"></iframe>')))
        self.assertEqual({l["kind"] for l in failed}, {"no script errors"})
        self.assertTrue(all("nested boom" in l["got"] for l in failed), failed)

    def test_an_error_two_origins_deep_fails(self):
        failed = self.failed(run_check(self.nesting(f'<iframe src="{self.base}/outer" title="app"></iframe>')))
        self.assertEqual({l["kind"] for l in failed}, {"no script errors"})
        self.assertIn("nested boom", failed[0]["got"])

    def test_a_nested_page_that_throws_on_one_option_fails_its_click(self):
        frame = f'<iframe src="{self.base}/app?opt=${{encodeURIComponent(state.answers[0])}}" title="app"></iframe>'
        failed = self.failed(run_check(self.nesting(frame)))
        self.assertEqual([(l["scope"].split()[0], l["kind"]) for l in failed], [("controls", "no script errors")])
        self.assertIn("nested option boom", failed[0]["got"])

    def test_a_slow_nested_page_that_throws_on_one_option_fails_its_click(self):
        frame = f'<iframe src="{self.base}/slow?opt=${{encodeURIComponent(state.answers[0])}}" title="app"></iframe>'
        failed = self.failed(run_check(self.nesting(frame)))
        self.assertEqual([(l["scope"].split()[0], l["kind"]) for l in failed], [("controls", "no script errors")])
        self.assertIn("nested option boom", failed[0]["got"])

    def test_a_nested_page_that_throws_after_its_load_fails_its_click(self):
        # The corner's Compact is a state only the click loop reaches: the sizes keep the defaults and
        # the round trip sets questions only. The error crosses processes as a message, after the load.
        frame = f'<iframe src="{self.base}/late?opt=${{state.Density}}" title="app"></iframe>'
        failed = self.failed(run_check(self.nesting(frame)))
        self.assertEqual([(l["scope"].split()[0], l["kind"]) for l in failed], [("controls", "no script errors")])
        self.assertIn("nested late boom", failed[0]["got"])

    def test_a_slow_wrapped_app_passes_the_round_trip(self):
        # Fifteen two-option questions: the round trip's states with three or more on their second
        # option load slowly, about 26 loads of 1.5 s, more than one 30 s browser call allows.
        extra = "".join(f'  {{ title: "Extra {n}", options: ["A", "B"] }},\n' for n in range(12))
        second = "${QUESTIONS.filter((q, i) => q.options && state.answers[i] === q.options[1]).length}"
        page = self.page([(QUESTIONS_OPEN, QUESTIONS_OPEN + extra),
                          (RENDER_END, f'</main><iframe src="{self.base}/ok?n={second}" title="app"></iframe></body></html>`;')])
        result = run_check(page)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertRegex(result.stdout, r"choices round trip: 2 round trips")

    def test_a_sandboxed_frame_that_throws_fails(self):
        frame = """<iframe sandbox="allow-scripts" srcdoc="<script>throw new Error('sandboxed boom')<\\/script>"></iframe>"""
        failed = self.failed(run_check(self.nesting(frame)))
        self.assertEqual({l["kind"] for l in failed}, {"no script errors"})
        self.assertIn("sandboxed boom", failed[0]["got"])


@unittest.skipUnless(BROWSER, SKIP_REASON or "browser found")
class LivePage(TemporaryPages):
    def open(self, page: pathlib.Path, width: int, height: int):
        browser = layout_check.Browser(BROWSER)
        self.addCleanup(browser.close)
        tab = layout_check.Page(browser)
        tab.open(page.as_uri(), width, height)
        return tab

    def test_fit_top_steps_fire_in_order_and_only_when_needed(self):
        steps = ["m-fit-1", "m-fit-2", "m-fit-3"]
        # Wide enough that every step fires between 1,905 and 1,101 px, and step 3 still fits at 1,101.
        short_group = '  { label: "Short", options: ["One", "Two", "Three"] },\n'
        pair_group = '  { label: "Pair", options: ["Comfortable", "Compact"] },\n'
        page = self.page([(CONTROLS_OPEN, CONTROLS_OPEN + extra_groups(1) + short_group + pair_group)])
        tab = self.open(page, 1905, 800)
        # The row's fit, measured here, not read from the shell, whose names are private to it: one
        # line, nothing past the row's right edge.
        state = """(() => {
          const top = document.querySelector(".m-top");
          const rowFits = () => {
            const groups = [...top.querySelectorAll(".m-ctl")], first = groups[0];
            return top.scrollWidth <= top.clientWidth && groups.every((g) => g.offsetTop < first.offsetTop + first.offsetHeight);
          };
          const on = [...top.classList].filter((c) => c.startsWith("m-fit-")).sort();
          const fits = rowFits();
          let neededLast = true;
          if (on.length) {
            const last = on[on.length - 1];
            top.classList.remove(last); neededLast = !rowFits(); top.classList.add(last);
          }
          return { on, fits, neededLast };
        })()"""
        seen = []
        for width in range(1905, 1100, -16):
            self.assertTrue(tab.resize(width, 800), f"page never settled at {width}")
            now = tab.evaluate(state)
            self.assertEqual(now["on"], steps[:len(now["on"])], f"steps out of order at {width}")
            self.assertTrue(now["neededLast"], f"{now['on'][-1:]} was not needed at {width}")
            if len(now["on"]) < 3:
                self.assertTrue(now["fits"], f"row does not fit at {width} with {now['on']}")
            if not seen or seen[-1] != now["on"]:
                seen.append(now["on"])
        self.assertEqual(seen, [steps[:n] for n in range(4)], "every step must fire, in order")
        self.assertTrue(tab.resize(1905, 800))
        self.assertEqual(tab.evaluate(state)["on"], [], "a wide window clears the steps again")

    def test_a_click_that_changes_nothing_never_waits_on_a_render_that_redraws_itself(self):
        # A render whose own timer rewrites its page looks changed at any later read. The wait on the
        # page as it opens tells so, and then only a change made within a click waits for late errors.
        ticking = TICKING_RENDER_END
        tab = self.open(self.page([(RENDER_END, ticking)]), 1440, 800)
        self.assertTrue(tab.evaluate(f"{layout_check.OPEN_WAIT_JS}({layout_check.LATE_ERRORS_MS})"),
                        "the open wait didn't see the render redraw itself")
        fit = tab.evaluate(f'{layout_check.CONTROLS_JS}.findIndex((b) => b.closest("#c-zoom") && b.textContent.trim() === "Fit")')
        self.assertGreaterEqual(fit, 0)
        started = time.monotonic()
        tab.evaluate(f"{layout_check.CLICK_JS}({fit}, {layout_check.LOAD_WAIT_MS}, 5000, true)")
        self.assertLess(time.monotonic() - started, 2.5, "a 5 s late-error wait ran for a click that changed nothing")
        # The template's own render keeps still, so a change that lands after a click counts there.
        still = self.open(self.page(), 1440, 800)
        self.assertFalse(still.evaluate(f"{layout_check.OPEN_WAIT_JS}({layout_check.LATE_ERRORS_MS})"))
        # An error from before the wait doesn't end it, so the render is still watched for its length.
        throwing = ticking.replace("</main>", "</main><script>throw new Error('at load')<\\/script>", 1)
        broken = self.open(self.page([(RENDER_END, throwing)]), 1440, 800)
        self.assertIn("at load", " ".join(broken.evaluate(layout_check.READ_ERRORS_JS)), "no error before the wait")
        self.assertTrue(broken.evaluate(f"{layout_check.OPEN_WAIT_JS}({layout_check.LATE_ERRORS_MS})"),
                        "an error at load cut the open wait short")

    def test_the_pre_click_changes_no_state_on_a_fresh_open(self):
        # PRIME_JS picks a group's pressed option again. From a fresh open, where every click starts,
        # that changes nothing the shell shows, on today's template and on the three before it. A
        # shipped set shows Render shows, so its pressed Mine is picked again too. Storage isn't
        # compared: a question's pick is saved again there, and every open clears it.
        titles = re.findall(r'\{ title: "([^"]+)"', self.template)
        text = "\n".join(["Orders page mock"] + [f"{i}. {t}: {o}" for i, (t, o) in
                                                  enumerate(zip(titles, ["Plain text", "Drop it", "Show it"]), 1)])
        shipped = ("const SETS = [];\n", f"const SETS = {json.dumps([{'name': 'Ann', 'text': text}])};\n")
        snapshot = """(() => ({
          srcdoc: document.getElementById("app").srcdoc,
          live: document.getElementById("app").contentDocument?.documentElement.outerHTML,
          buttons: [...document.querySelectorAll("button, summary")].map((b) => [b.textContent.trim(), b.getAttribute("aria-pressed"), b.className]),
        }))()"""
        primed = f"""{layout_check.CONTROLS_JS}.filter((b) => b.closest(".m-seg") && b.getAttribute("aria-pressed") !== "true"
          && b.closest(".m-seg").querySelector('[aria-pressed="true"]')).length"""
        for page in (self.page([shipped]), PREVIOUS_TEMPLATE, NOVEMBER_TEMPLATE, DECEMBER_TEMPLATE, EARLY_TEMPLATE):
            with self.subTest(page.name):
                tab = self.open(page, 1440, 800)
                if page.name == "page.html":
                    self.assertFalse(tab.evaluate('document.getElementById("c-view").hidden'), "the shipped set isn't shown")
                self.assertGreaterEqual(tab.evaluate(primed), 5, "too few options get the pre-click")
                before = tab.evaluate(snapshot)
                for index in range(tab.evaluate(f"{layout_check.CONTROLS_JS}.length")):
                    tab.evaluate(f"{layout_check.PRIME_JS}({layout_check.CONTROLS_JS}[{index}], {layout_check.LATE_ERRORS_MS}, false)")
                    self.assertEqual(tab.evaluate(snapshot), before, f"the pre-click for button {index} changed the page")
                self.assertEqual(tab.evaluate(layout_check.READ_ERRORS_JS), [])

    def test_a_render_that_differs_on_every_call_loads_once_a_click(self):
        # Its source changes on the pre-click too. The pre-click doesn't wait for that load, and the
        # click's own source change replaces it, so the render loads once a click.
        tab = self.open(self.page([(RENDER_END, "</main><p>${Math.random()}</p></body></html>`;")]), 1440, 800)
        compact = tab.evaluate(f'{layout_check.CONTROLS_JS}.findIndex((b) => b.textContent.trim() === "Compact")')
        self.assertGreaterEqual(compact, 0)
        tab.evaluate('window.loads = 0; document.getElementById("app").addEventListener("load", () => loads++)')
        tab.evaluate(f"{layout_check.CLICK_JS}({compact}, {layout_check.LOAD_WAIT_MS}, {layout_check.LATE_ERRORS_MS}, false)")
        self.assertEqual(tab.evaluate("loads"), 1)

    def test_an_error_the_pre_click_raises_is_counted(self):
        # render() throws only on the default Density, which only the pre-click for Compact picks.
        armed = RENDER_OPEN + '  if (window.armed && state.Density === "Comfortable") throw new Error("pre-click");\n'
        tab = self.open(self.page([(RENDER_OPEN, armed)]), 1440, 800)
        compact = tab.evaluate(f'{layout_check.CONTROLS_JS}.findIndex((b) => b.textContent.trim() === "Compact")')
        self.assertGreaterEqual(compact, 0)
        tab.evaluate("window.armed = true")
        tab.evaluate(f"{layout_check.CLICK_JS}({compact}, {layout_check.LOAD_WAIT_MS}, {layout_check.LATE_ERRORS_MS}, false)")
        self.assertIn("pre-click", " ".join(tab.evaluate(layout_check.READ_ERRORS_JS)))

    def test_a_crashed_render_process_is_told_apart_at_once(self):
        browser = layout_check.Browser(BROWSER)
        self.addCleanup(browser.close)
        tab = layout_check.Page(browser)
        tab.open(self.page().as_uri(), 1440, 800)
        with self.assertRaises(layout_check.Crashed) as caught:
            tab.call("Page.crash")
        self.assertEqual(layout_check.verdict(browser, caught.exception), 2)

    def test_a_closed_pipe_counts_as_a_dead_browser(self):
        browser = layout_check.Browser(BROWSER)
        self.addCleanup(browser.close)
        browser.proc.kill()
        with self.assertRaises(layout_check.Crashed) as caught:
            browser.call("Browser.getVersion")

        class StillRunning:
            def dead(self):
                return False
        self.assertEqual(layout_check.verdict(StillRunning(), caught.exception), 2)

    def test_one_mode_hides_the_mode_buttons(self):
        groups = '[...document.querySelectorAll(".m-ctl > span")].map((s) => s.textContent)'
        self.assertIn("Mode", self.open(self.page(), 1440, 800).evaluate(groups))
        page = self.page([(MODES_LINE, 'const MODES = ["Light"];')])
        self.assertNotIn("Mode", self.open(page, 1440, 800).evaluate(groups))
        self.assertEqual(run_check(page).returncode, 0)

    def worst_resizing(self, source: str) -> int:
        """A short panel puts the page height where a scrollbar's width changes the
        scale enough to remove the scrollbar again, the worst case for that loop."""
        start = source.index(QUESTIONS_OPEN) + len(QUESTIONS_OPEN)
        source = source[:start] + source[source.index(QUESTIONS_CLOSE):]
        page = pathlib.Path(self.dir.name, "short.html")
        page.write_text(source, encoding="utf-8")
        tab = self.open(page, 1024, 3000)
        tall = round(tab.evaluate("document.body.getBoundingClientRect().bottom"))
        self.assertLess(tall, 2000, "the short page must end above the window's bottom")
        watch = """new Promise((done) => {
          let changes = 0;
          const seen = new MutationObserver(() => { changes += 1; });
          seen.observe(document.getElementById("frame"), { attributes: true, attributeFilter: ["style"] });
          setTimeout(() => { seen.disconnect(); done(changes); }, 400);
        })"""
        worst = 0
        for height in range(tall - 12, tall + 1, 2):
            tab.set_viewport(1024, height)
            worst = max(worst, tab.evaluate(watch))
        return worst

    def test_stacked_page_has_no_scrollbar_feedback_loop(self):
        self.assertLessEqual(self.worst_resizing(self.template), 2)

    def test_the_feedback_loop_shows_without_the_gutter(self):
        self.assertGreater(self.worst_resizing(apply_edits(self.template, [(GUTTER_RULE, "")])), 2)


if __name__ == "__main__":
    unittest.main()
