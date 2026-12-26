"""skills/mocks/template/mock.html: the shell's behaviour in a real browser (stdlib only).

Drives the template through layout_check's Browser and Page: screens and the jumps
questions make, Shows on, the corner controls, drag to pan, Copy choices, the kept
scroll position, picks saved across a reload and a new version, Reset, and the named
config errors. Every tab starts on empty storage of its own, except one opened by
come_back, which stands for the same viewer coming back and shares the first tab's.
Browser cases skip with the reason printed to stderr when no chrome-headless-shell is
found.
"""
import importlib.util
import json
import pathlib
import socket
import sys
import tempfile
import time
import unittest
import uuid

ROOT = pathlib.Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "skills/mocks/template/mock.html"
CHECK = ROOT / "skills/mocks/scripts/layout_check.py"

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

SIZE = (1440, 800)
MAIN_OPEN = "<main>${page}"
SCREENS_LINE = 'const SCREENS = ["Orders", "Customers"];\n'
CUSTOMERS_SCREENS = 'screens: ["Customers"] }'
ORDERS_SCREENS = ', screens: ["Orders"] }'
DENSITY_ENTRY = '{ label: "Density", options: ["Comfortable", "Compact"], corner: true }'
STATUS_QUESTION = "How should an order's status read?"
SUMMARY_QUESTION = "Is the summary strip worth its height?"
LAST_ORDER_QUESTION = "Should a customer's last order show in the list?"
ID_LINE = 'const MOCK_ID = "orders-page-mock";'
DETAIL_ONLY_A = "Which order should the list open with?"
SUMMARY_DETAIL = 'detail: "It answers the first question most people bring to this page, but it pushes the list down on a laptop."'
STATUS_TIPS = 'tips: { Pill: "A gray rounded label behind the word.", "Plain text": "The word alone, in the row\'s own color." }'
DETAILS_LINE = 'const DETAILS = "tip";\n'
SETS_LINE = 'const SETS = [];\n'
COMPARE_KEY = "mocks:compare:orders-page-mock"
DETAIL_ONLY_B = "Should a phone lose the customer's name?"
PICKS_KEY = "mocks:picks:orders-page-mock"
LEAVE_IT_OUT = '["Show it", "Leave it out"]'
FULL_STORAGE = 'Storage.prototype.setItem = () => { throw new DOMException("full", "QuotaExceededError"); };\n'
# Notes how many frames after the page's load storage was first touched: -1 before the load. Its own
# load listener comes before the shell's, so it has counted a frame by the time the shell runs in it.
FIRST_TOUCH = """let framesSinceLoad = -1;
addEventListener("load", () => {
  framesSinceLoad = 0;
  (function count() { requestAnimationFrame(() => { framesSinceLoad += 1; count(); }); })();
});
const realStorage = Object.getOwnPropertyDescriptor(window, "localStorage").get;
Object.defineProperty(window, "localStorage", { get() {
  window.firstTouch ??= framesSinceLoad;
  return realStorage.call(window);
} });
"""
TIMER_LINE = "setTimeout(startOnce, 1000);\n"
THROWING_STORAGE = ('Object.defineProperty(window, "localStorage", '
                    '{ get() { throw new DOMException("denied", "SecurityError"); } });\n')

# Clicks the button labelled `text` among `selector`, then waits for the render to
# load when the click changed it, and for two painted frames either way.
CLICK_JS = """(async (selector, text) => {
  const button = [...document.querySelectorAll(selector)].find((b) => b.textContent.trim() === text);
  if (!button) throw new Error(`no button "${text}" in ${selector}`);
  const app = document.getElementById("app"), before = app.srcdoc;
  const loaded = new Promise((done) => { app.addEventListener("load", done, { once: true }); setTimeout(done, 2000); });
  button.click();
  if (app.srcdoc !== before) await loaded;
  await new Promise(requestAnimationFrame);
  await new Promise(requestAnimationFrame);
})"""

PRESSED_JS = """((selector) => [...document.querySelectorAll(selector)]
  .filter((b) => b.getAttribute("aria-pressed") === "true").map((b) => b.textContent.trim()))"""

HEADING_JS = 'document.getElementById("app").contentDocument.querySelector("main h1").textContent'

FRAMES_JS = "new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))"

SCROLLS_JS = """(() => {
  const frame = document.getElementById("frame"), win = document.getElementById("app").contentWindow;
  return { frameLeft: frame.scrollLeft, frameTop: frame.scrollTop, renderLeft: win.scrollX, renderTop: win.scrollY };
})()"""


def box(n: int) -> str:
    """Question n's box, counted from 1 as the panel numbers them; group headings are h3s."""
    return f"#questions > div.m-box:nth-of-type({n})"


def question(n: int) -> str:
    """The option buttons in question n's box."""
    return f"{box(n)} .m-seg button"


def where(n: int) -> str:
    return f"{box(n)} .m-where button"


def questions_edit(entries: str):
    """An edit that swaps the template's whole QUESTIONS list for `entries`."""
    source = TEMPLATE.read_text(encoding="utf-8")
    start = source.index("const QUESTIONS = [")
    end = source.index("];\n", start) + 3
    return (source[start:end], f"const QUESTIONS = [\n{entries}\n];\n")


# Ten made-up questions about recipe cards, long and short, three groups and two Shows on: the
# sidebar's target is all ten in view at 1440x900 with no scroll.
TEN_QUESTIONS = """
  { title: "Card size", detail: "How much of a recipe shows before a tap.", options: ["Small", "Medium", "Large"], group: "Layout", tips: { Small: "Title and photo only." }, screens: ["Orders"] },
  { title: "Photo crop", detail: "Wide crops lose the plate's edge on a phone.", options: ["Square", "4:3", "Wide"], group: "Layout" },
  { title: "Ingredient list", detail: "", options: ["Bullets", "Two columns", "Inline with each step"], group: "Layout" },
  { title: "Step timers", detail: "A timer can start from the step that names it.", options: ["Off", "Inline chip", "Floating bar"], group: "Layout", screens: ["Customers"] },
  { title: "Swipe between steps", detail: "What a finger does on a step card.", options: ["Follows, then settles", "Moves on lift", "Snaps"], group: "Cooking" },
  { title: "Keep the screen on", detail: "", options: ["Always", "While a timer runs"], group: "Cooking" },
  { title: "Units", detail: "Imported recipes keep their own units under Both.", options: ["Metric", "Imperial", "Both"], group: "Cooking" },
  { title: "Save button", detail: "", options: ["Heart", "Bookmark"], group: "Cooking" },
  { title: "Shopping list", detail: "Where a recipe's Add to list puts its items.", options: ["Per recipe", "One list", "Off"], group: "Scope" },
  { title: "Where else it steps", detail: "Pages that page step by step besides a recipe.", options: ["Recipes only", "+ Meal plans", "+ Search"], group: "Scope" },"""

LONG = '["The first long option", "The second long option", "A third long option here", "And a fourth long option"]'
PAIRING_QUESTIONS = f"""
  {{ title: "A", options: ["Yes", "No"] }},
  {{ title: "B", options: ["On", "Off"] }},
  {{ title: "C", options: {LONG} }},
  {{ title: "D", options: ["Up", "Down"] }},
  {{ title: "E", options: {LONG} }},
  {{ title: "F", options: ["X", "Y"], width: "full" }},
  {{ title: "G", options: ["P", "Q"] }},
  {{ title: "H", options: ["R", "S"], width: "half" }},
  {{ title: "I", options: ["T", "U"], width: "half" }},
  {{ title: "J", options: {LONG} }},"""


def sets_edit(sets) -> tuple:
    """An edit that ships `sets` in the config's SETS."""
    return (SETS_LINE, f"const SETS = {json.dumps(sets)};\n")


def tab_has(tab, selector: str) -> bool:
    return tab.evaluate(f'!!document.getElementById("app").contentDocument.querySelector({selector!r})')


def tab_text(tab, selector: str) -> str:
    return tab.evaluate(f"document.querySelector({selector!r}).textContent")


def apply_edits(source: str, edits) -> str:
    for old, new in edits:
        count = source.count(old)
        if count != 1:
            raise AssertionError(f"edit target matched {count} times, not once: {old!r}")
        source = source.replace(old, new)
    return source


class StaticFiles(unittest.TestCase):
    def test_every_edit_string_matches_the_template_once(self):
        source = TEMPLATE.read_text(encoding="utf-8")
        for target in (MAIN_OPEN, SCREENS_LINE, CUSTOMERS_SCREENS, ORDERS_SCREENS, DENSITY_ENTRY, ID_LINE,
                       f'"{STATUS_QUESTION}"', f'"{SUMMARY_QUESTION}"', LEAVE_IT_OUT, f'"{DETAIL_ONLY_A}"',
                       DETAILS_LINE, SUMMARY_DETAIL, STATUS_TIPS, SETS_LINE, TIMER_LINE):
            with self.subTest(target):
                self.assertEqual(source.count(target), 1)


@unittest.skipUnless(BROWSER, SKIP_REASON or "browser found")
class Template(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.browser = layout_check.Browser(BROWSER)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(prefix="mock-template-test-")
        self.addCleanup(self.dir.cleanup)

    def write(self, edits=(), path=None) -> pathlib.Path:
        """The template with edits, as a new page or over `path`, as a new version of it."""
        path = path or pathlib.Path(self.dir.name, f"page-{len(list(pathlib.Path(self.dir.name).iterdir()))}.html")
        path.write_text(apply_edits(TEMPLATE.read_text(encoding="utf-8"), edits), encoding="utf-8")
        return path

    def open_path(self, path, size=SIZE, context=None) -> layout_check.Page:
        """A first-time viewer's tab, or one more tab in `context`, which shares its storage."""
        if not context:
            context = self.browser.call("Target.createBrowserContext")["browserContextId"]
            self.addCleanup(self.browser.call, "Target.disposeBrowserContext", {"browserContextId": context})
        tab = layout_check.Page(self.browser, keep_storage=True, context=context)
        self.addCleanup(tab.close)
        self.assertTrue(tab.open(path.as_uri(), *size), "the page never settled")
        return tab

    def open(self, edits=(), size=SIZE) -> layout_check.Page:
        return self.open_path(self.write(edits), size)

    def navigate(self, path, size) -> layout_check.Page:
        """A tab on its way to the page: unlike open(), it doesn't wait for the load."""
        tab = layout_check.Page(self.browser)
        self.addCleanup(tab.close)
        tab.set_viewport(*size)
        tab.call("Page.navigate", {"url": path.as_uri()})
        return tab

    def wait_for(self, tab, condition: str, failure: str):
        deadline = time.monotonic() + 10
        while True:
            try:
                if tab.evaluate(condition):
                    return
            except layout_check.BrowserError as exc:   # a page that navigates drops the call in flight
                failure = f"{failure} (last error: {exc})"
            self.assertLess(time.monotonic(), deadline, failure)
            time.sleep(0.02)

    def wait_stored(self, writer, reader):
        """Until `reader` sees everything `writer` has stored so far. A write reaches other tabs a
        moment later, in the order the writer made it, so a fresh mark stored last arrives last."""
        isolates = [tab.call("Runtime.getIsolateId")["id"] for tab in (writer, reader)]
        self.assertNotEqual(*isolates, "tabs in one process share a copy, so seeing the mark proves nothing")
        mark = uuid.uuid4().hex
        writer.evaluate(f"localStorage.setItem('test:mark', {mark!r})")
        deadline = time.monotonic() + 10
        while reader.evaluate("localStorage.getItem('test:mark')") != mark:
            if time.monotonic() > deadline:
                self.fail("what the first tab stored never reached another tab: one of them is cut off from storage")
            time.sleep(0.01)

    def come_back(self, path, after) -> layout_check.Page:
        """The same viewer opening the page again, once what they did in the tab `after` is stored. The
        mock reads storage only as it opens, so a blank tab does the waiting."""
        blank = pathlib.Path(self.dir.name, "blank.html")
        blank.write_text("<!doctype html><title>blank</title>", encoding="utf-8")
        reader = layout_check.Page(self.browser, keep_storage=True, context=after.context)
        try:
            reader.load(blank.as_uri(), *SIZE)
            reader.evaluate(FRAMES_JS)   # as the mock does, before the first touch of storage
            self.wait_stored(after, reader)
        finally:
            reader.close()
        return self.open_path(path, context=after.context)

    def click(self, tab, selector: str, text: str):
        tab.evaluate(f"{CLICK_JS}({selector!r}, {text!r})")

    def pressed(self, tab, selector: str) -> list:
        return tab.evaluate(f"{PRESSED_JS}({selector!r})")

    def errors(self, tab) -> list:
        return tab.evaluate(layout_check.READ_ERRORS_JS)

    def mouse(self, tab, kind: str, x: float, y: float, buttons: int):
        tab.call("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left",
                                              "buttons": buttons, "clickCount": 1})

    def test_a_question_jumps_to_its_screen_and_moves_the_top_row(self):
        tab = self.open()
        self.assertEqual(self.pressed(tab, "#c-screen button"), ["Orders"])
        self.click(tab, question(3), "Leave it out")
        self.assertEqual(self.pressed(tab, "#c-screen button"), ["Customers"])
        self.assertEqual(self.pressed(tab, question(3)), ["Leave it out"])
        self.assertEqual(self.pressed(tab, where(3)), ["Customers"])
        self.assertEqual(self.pressed(tab, where(1)), [])
        self.assertEqual(tab.evaluate(HEADING_JS), "Customers")
        self.click(tab, question(1), "Plain text")
        self.assertEqual(self.pressed(tab, "#c-screen button"), ["Orders"])
        self.assertEqual(tab.evaluate(HEADING_JS), "Orders")
        self.assertEqual(self.errors(tab), [])

    def test_an_answer_on_a_screen_it_shows_on_stays_put(self):
        tab = self.open()
        self.click(tab, question(1), "Plain text")
        self.assertEqual(self.pressed(tab, "#c-screen button"), ["Orders"])
        self.click(tab, question(2), "Drop it")   # no screens: never jumps
        self.click(tab, "#c-screen button", "Customers")
        self.click(tab, question(2), "Keep it")
        self.assertEqual(self.pressed(tab, "#c-screen button"), ["Customers"])

    def test_shows_on_jumps_and_presses(self):
        tab = self.open()
        self.assertEqual(self.pressed(tab, where(1)), ["Orders"])
        self.click(tab, where(3), "Customers")
        self.assertEqual(self.pressed(tab, "#c-screen button"), ["Customers"])
        self.assertEqual(self.pressed(tab, where(3)), ["Customers"])
        self.assertEqual(self.pressed(tab, where(1)), [])
        self.assertEqual(tab.evaluate(HEADING_JS), "Customers")
        self.assertEqual(self.pressed(tab, question(3)), ["Show it"], "Shows on changes no answer")

    def test_a_corner_control_changes_the_render(self):
        tab = self.open()
        self.assertEqual(tab.evaluate('[...document.querySelectorAll("#corner .m-ctl > span")].map((s) => s.textContent)'),
                         ["Zoom", "Density"])
        self.assertFalse(tab.evaluate('[...document.querySelectorAll("#bar .m-ctl > span")]'
                                      '.some((s) => s.textContent === "Density")'))
        self.assertIn("--pad: 13px", tab.evaluate('document.getElementById("app").srcdoc'))
        self.click(tab, "#corner .m-seg button", "Compact")
        self.assertIn("--pad: 7px", tab.evaluate('document.getElementById("app").srcdoc'))
        self.assertEqual(self.pressed(tab, "#corner .m-seg button"), ["Fit", "Compact"])

    def test_the_corner_sits_on_the_frame_s_bottom_left_at_every_zoom(self):
        tab = self.open()
        for zoom in ("Fit", "100%", "200%", "300%"):
            self.click(tab, "#c-zoom button", zoom)
            box = tab.evaluate("""(() => {
              const f = document.getElementById("frame"), r = f.getBoundingClientRect();
              const c = document.getElementById("corner").getBoundingClientRect();
              return { left: c.left - r.left, bottom: r.top + f.clientHeight - c.bottom, right: r.right - c.right,
                       height: c.height };
            })()""")
            with self.subTest(zoom):
                self.assertAlmostEqual(box["left"], 8, delta=1)
                self.assertAlmostEqual(box["bottom"], 8, delta=1)
                self.assertGreater(box["right"], 0)
                self.assertLess(box["height"], 40, "one row at the laptop frame")
        self.assertEqual(self.errors(tab), [])

    def test_a_drag_pans_the_frame_and_the_render_s_own_button_still_clicks(self):
        button = '<button id="hit" onclick="this.textContent = \'pressed\'">Press</button>'
        tab = self.open([(MAIN_OPEN, "<main>" + button + "${page}")])
        self.click(tab, "#c-zoom button", "200%")
        hit = tab.evaluate("""(() => {
          const app = document.getElementById("app"), a = app.getBoundingClientRect(), k = a.width / app.width;
          const r = app.contentDocument.getElementById("hit").getBoundingClientRect();
          return { x: a.left + (r.left + r.width / 2) * k, y: a.top + (r.top + r.height / 2) * k };
        })()""")
        self.mouse(tab, "mousePressed", hit["x"], hit["y"], 1)
        self.mouse(tab, "mouseReleased", hit["x"], hit["y"], 0)
        tab.evaluate(FRAMES_JS)
        self.assertEqual(tab.evaluate('document.getElementById("app").contentDocument.getElementById("hit").textContent'),
                         "pressed")
        self.assertEqual(tab.evaluate(SCROLLS_JS)["frameLeft"], 0)
        self.assertEqual(tab.evaluate('getComputedStyle(document.getElementById("app").contentDocument'
                                      '.documentElement).cursor'), "grab")

        frame = tab.evaluate('(() => { const r = document.getElementById("frame").getBoundingClientRect();'
                             ' return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; })()')
        x, y = frame["x"], frame["y"]
        self.mouse(tab, "mousePressed", x, y, 1)
        self.mouse(tab, "mouseMoved", x - 2, y - 2, 1)
        tab.evaluate(FRAMES_JS)
        self.assertEqual(tab.evaluate(SCROLLS_JS)["frameLeft"], 0, "a 2 px move is still a click")
        for step in range(1, 11):
            self.mouse(tab, "mouseMoved", x - 20 * step, y - 15 * step, 1)
        self.mouse(tab, "mouseReleased", x - 200, y - 150, 0)
        tab.evaluate(FRAMES_JS)
        scrolls = tab.evaluate(SCROLLS_JS)
        self.assertAlmostEqual(scrolls["frameLeft"], 200, delta=2)
        self.assertAlmostEqual(scrolls["frameTop"], 150, delta=2)
        self.assertEqual(self.errors(tab), [])

    def test_no_grab_while_the_frame_fits(self):
        tab = self.open()
        cursor = 'getComputedStyle(document.getElementById("app").contentDocument.documentElement).cursor'
        self.assertEqual(tab.evaluate(cursor), "auto")
        frame = tab.evaluate('(() => { const r = document.getElementById("frame").getBoundingClientRect();'
                             ' return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; })()')
        self.mouse(tab, "mousePressed", frame["x"], frame["y"], 1)
        self.mouse(tab, "mouseMoved", frame["x"] - 100, frame["y"] - 100, 1)
        self.mouse(tab, "mouseReleased", frame["x"] - 100, frame["y"] - 100, 0)
        self.assertEqual(tab.evaluate(SCROLLS_JS)["frameTop"], 0)

    def copy_with(self, tab, clipboard_js: str) -> dict:
        tab.evaluate(f'Object.defineProperty(navigator, "clipboard", {{ value: {clipboard_js}, configurable: true }})')
        tab.evaluate('document.getElementById("copy").click()')
        tab.evaluate(FRAMES_JS)
        return tab.evaluate("""(() => {
          const area = document.getElementById("copy-text");
          return { copied: window.__copied, note: document.getElementById("copied").textContent,
                   shown: !area.hidden, value: area.value, focused: document.activeElement === area,
                   selected: area.selectionStart === 0 && area.selectionEnd === area.value.length };
        })()""")

    def expected_choices(self, status: str, summary: str, last: str) -> str:
        return "\n".join(["Orders page mock", f"1. {STATUS_QUESTION}: {status}", f"2. {SUMMARY_QUESTION}: {summary}",
                          f"3. {LAST_ORDER_QUESTION}: {last}"])

    def test_copy_choices_copies_the_picks(self):
        tab = self.open()
        self.assertFalse(tab.evaluate('document.getElementById("choices").hidden'))
        self.assertEqual(tab.evaluate('document.getElementById("copy").closest(".m-seg")'), None)
        self.click(tab, question(1), "Plain text")
        self.click(tab, question(3), "Leave it out")
        got = self.copy_with(tab, "{ writeText: (t) => { window.__copied = t; return Promise.resolve(); } }")
        self.assertEqual(got["copied"], self.expected_choices("Plain text", "Keep it", "Leave it out"))
        self.assertEqual(got["note"], "Copied.")
        self.assertFalse(got["shown"])

    def test_copy_choices_falls_back_to_a_selected_textarea(self):
        for name, clipboard in (("rejects", '{ writeText: () => Promise.reject(new Error("denied")) }'),
                                ("absent", "undefined")):
            with self.subTest(name):
                tab = self.open()
                self.click(tab, question(2), "Drop it")
                got = self.copy_with(tab, clipboard)
                self.assertTrue(got["shown"])
                self.assertEqual(got["value"], self.expected_choices("Pill", "Drop it", "Show it"))
                self.assertTrue(got["focused"] and got["selected"], got)
                self.assertEqual(got["note"], "Press Ctrl+C to copy.")
                self.assertEqual(self.errors(tab), [])

    def test_no_options_hides_the_choices_box(self):
        source = TEMPLATE.read_text(encoding="utf-8")
        edits = [(f', options: {o}', "") for o in ('["Pill", "Plain text"]', '["Keep it", "Drop it"]',
                                                    '["Show it", "Leave it out"]')]
        self.assertTrue(all(source.count(old) == 1 for old, _ in edits))
        tab = self.open(edits)
        self.assertTrue(tab.evaluate('document.getElementById("choices").hidden'))

    def test_an_answer_keeps_both_scroll_positions_and_a_new_view_resets_them(self):
        tab = self.open([(MAIN_OPEN, MAIN_OPEN + '<div style="height: 2400px"></div>')])
        self.click(tab, "#c-zoom button", "200%")
        tab.evaluate("""(() => {
          const frame = document.getElementById("frame");
          frame.scrollTo((frame.scrollWidth - frame.clientWidth) / 2, (frame.scrollHeight - frame.clientHeight) / 2);
          document.getElementById("app").contentWindow.scrollTo(0, 600);
        })()""")
        tab.evaluate(FRAMES_JS)
        before = tab.evaluate(SCROLLS_JS)
        self.assertGreater(before["frameLeft"], 100)
        self.assertGreater(before["frameTop"], 100)
        self.assertEqual(before["renderTop"], 600)
        self.click(tab, question(2), "Drop it")
        self.click(tab, "#bar button", "Dark")
        self.click(tab, "#corner .m-seg button", "Compact")
        self.assertEqual(tab.evaluate(SCROLLS_JS), before, "same frame and screen: both scrollers hold")

        self.click(tab, "#c-screen button", "Customers")
        self.assertEqual(tab.evaluate(SCROLLS_JS), {"frameLeft": 0, "frameTop": 0, "renderLeft": 0, "renderTop": 0})

        tab.evaluate('document.getElementById("frame").scrollTo(300, 300);'
                     'document.getElementById("app").contentWindow.scrollTo(0, 400)')
        tab.evaluate(FRAMES_JS)
        self.click(tab, question(1), "Plain text")   # jumps back to Orders
        self.assertEqual(tab.evaluate(SCROLLS_JS), {"frameLeft": 0, "frameTop": 0, "renderLeft": 0, "renderTop": 0})

        tab.evaluate('document.getElementById("frame").scrollTo(300, 300);'
                     'document.getElementById("app").contentWindow.scrollTo(0, 400)')
        tab.evaluate(FRAMES_JS)
        self.click(tab, "#c-frame button", "iPad")
        self.assertEqual(tab.evaluate(SCROLLS_JS), {"frameLeft": 0, "frameTop": 0, "renderLeft": 0, "renderTop": 0})
        self.assertEqual(self.errors(tab), [])

    def test_a_size_change_that_keeps_the_html_still_keeps_the_scroll(self):
        # The template's render never reads state.frame, so a Size click doesn't reload it: the
        # scroll that follows must be saved under the new view, not the one the page loaded with.
        tab = self.open([(MAIN_OPEN, MAIN_OPEN + '<div style="height: 2400px"></div>')])
        self.click(tab, "#c-frame button", "iPad")
        tab.evaluate('document.getElementById("app").contentWindow.scrollTo(0, 400)')
        tab.evaluate(FRAMES_JS)
        self.click(tab, question(2), "Drop it")
        self.assertEqual(tab.evaluate(SCROLLS_JS)["renderTop"], 400)
        self.assertEqual(self.errors(tab), [])

    def test_numeric_options_press_like_names(self):
        tab = self.open([('options: ["Pill", "Plain text"]', "options: [14, 16]"), (STATUS_TIPS, 'tips: { 14: "Fourteen." }'),
                         (DENSITY_ENTRY, '{ label: "Density", options: [1, 2], corner: true }')])
        self.assertEqual(self.errors(tab), [])
        self.assertEqual(self.pressed(tab, question(1)), ["14"])
        self.assertEqual(tab.evaluate(f'document.querySelector("{question(1)}").dataset.tip'), "Fourteen.")
        self.assertEqual(self.pressed(tab, "#corner .m-seg button"), ["Fit", "1"])
        self.click(tab, question(1), "16")
        self.assertEqual(self.pressed(tab, question(1)), ["16"])

    def test_a_press_on_the_render_s_other_clickables_never_pans(self):
        # A summary and a role=button div, pressed with a jitter past the pan threshold.
        extras = ('<details id="more"><summary id="s">More</summary>Hidden</details>'
                  '<div id="d" role="button" onclick="this.textContent = \'pressed\'">Press</div>')
        tab = self.open([(MAIN_OPEN, "<main>" + extras + "${page}")])
        self.click(tab, "#c-zoom button", "200%")
        for target in ("s", "d"):
            with self.subTest(target):
                p = tab.evaluate(f"""(() => {{
                  const app = document.getElementById("app"), a = app.getBoundingClientRect(), k = a.width / app.width;
                  const r = app.contentDocument.getElementById("{target}").getBoundingClientRect();
                  return {{ x: a.left + (r.left + 4) * k, y: a.top + (r.top + r.height / 2) * k }};
                }})()""")
                self.mouse(tab, "mousePressed", p["x"], p["y"], 1)
                self.mouse(tab, "mouseMoved", p["x"] + 6, p["y"], 1)
                self.mouse(tab, "mouseReleased", p["x"] + 6, p["y"], 0)
                tab.evaluate(FRAMES_JS)
                self.assertEqual(tab.evaluate(SCROLLS_JS)["frameLeft"], 0)
        doc = 'document.getElementById("app").contentDocument'
        self.assertTrue(tab.evaluate(f'{doc}.getElementById("more").open'))
        self.assertEqual(tab.evaluate(f'{doc}.getElementById("d").textContent'), "pressed")

    def test_a_press_on_a_widget_wired_by_script_never_pans(self):
        # Clicks wired with addEventListener: a tab with tabindex, a div with its own pointer
        # cursor, and a plain div its author marked data-no-pan.
        extras = ('<div id="t" role="tab" tabindex="0">Tab</div>'
                  '<div id="c" style="cursor: pointer">Card</div>'
                  '<div id="n" data-no-pan>Knob</div>'
                  '<script>for (const id of ["t", "c", "n"]) document.getElementById(id)'
                  '.addEventListener("click", (e) => { e.currentTarget.textContent = "pressed"; });<\\/script>')
        tab = self.open([(MAIN_OPEN, "<main>" + extras + "${page}")])
        self.click(tab, "#c-zoom button", "200%")
        doc = 'document.getElementById("app").contentDocument'
        for target in ("t", "c", "n"):
            with self.subTest(target):
                p = tab.evaluate(f"""(() => {{
                  const app = document.getElementById("app"), a = app.getBoundingClientRect(), k = a.width / app.width;
                  const r = app.contentDocument.getElementById("{target}").getBoundingClientRect();
                  return {{ x: a.left + (r.left + 4) * k, y: a.top + (r.top + r.height / 2) * k }};
                }})()""")
                self.mouse(tab, "mousePressed", p["x"], p["y"], 1)
                self.mouse(tab, "mouseMoved", p["x"] + 6, p["y"], 1)
                self.mouse(tab, "mouseReleased", p["x"] + 6, p["y"], 0)
                tab.evaluate(FRAMES_JS)
                self.assertEqual(tab.evaluate(SCROLLS_JS)["frameLeft"], 0)
                self.assertEqual(tab.evaluate(f'{doc}.getElementById("{target}").textContent'), "pressed")

    def test_a_render_that_scrolls_inside_keeps_and_resets_that_scroll(self):
        # An app shell: the page is fixed and <main> scrolls.
        shell = '<main style="height: 600px; overflow: auto">${page}<div style="height: 2400px"></div>'
        tab = self.open([(MAIN_OPEN, shell)])
        main = 'document.getElementById("app").contentDocument.querySelector("main")'
        tab.evaluate(f"{main}.scrollTop = 400")
        tab.evaluate(FRAMES_JS)
        self.click(tab, question(2), "Drop it")
        self.click(tab, "#bar button", "Dark")
        self.assertEqual(tab.evaluate(f"{main}.scrollTop"), 400, "same view: the inner scroll holds")
        self.click(tab, "#c-frame button", "iPad")
        self.assertEqual(tab.evaluate(f"{main}.scrollTop"), 0, "a new frame starts at the top")
        tab.evaluate(f"{main}.scrollTop = 300")
        tab.evaluate(FRAMES_JS)
        self.click(tab, question(2), "Keep it")
        self.assertEqual(tab.evaluate(f"{main}.scrollTop"), 300)
        self.assertEqual(self.errors(tab), [])

    def test_a_scroller_with_an_id_survives_an_answer_that_moves_it(self):
        # "Drop it" removes the stats strip, so every later child of <main> moves up one place.
        box = 'style="height: 200px; overflow: auto"><div style="height: 2400px"></div>'
        pane = (f'<main>${{page}}<div class="first" {box}</div><div class="plain" {box}</div>'
                f'<div id="pane" {box}</div>')
        tab = self.open([(MAIN_OPEN, pane)])
        doc = 'document.getElementById("app").contentDocument'
        tab.evaluate(f'{doc}.querySelector(".first").scrollTop = 300; {doc}.getElementById("pane").scrollTop = 500')
        tab.evaluate(FRAMES_JS)
        self.click(tab, question(2), "Drop it")
        self.assertEqual(tab.evaluate(f'{doc}.getElementById("pane").scrollTop'), 500, "found by its id")
        self.assertEqual(tab.evaluate(f'{doc}.querySelector(".plain").scrollTop'), 0,
                         "the first scroller's old place now holds another div: it isn't given that scroll")
        self.assertEqual(self.errors(tab), [])

    def test_a_scroll_cut_short_by_a_shorter_render_comes_back_in_full(self):
        shell = '<main style="height: 600px; overflow: auto">${page}<div style="height: 1200px"></div>'
        tab = self.open([(MAIN_OPEN, shell)])
        main = 'document.getElementById("app").contentDocument.querySelector("main")'
        tab.evaluate(f"{main}.scrollTop = 1e6")
        tab.evaluate(FRAMES_JS)
        bottom = tab.evaluate(f"{main}.scrollTop")
        self.click(tab, question(2), "Drop it")
        self.assertLess(tab.evaluate(f"{main}.scrollTop"), bottom, "the shorter render can't scroll as far")
        self.click(tab, question(2), "Keep it")
        self.assertEqual(tab.evaluate(f"{main}.scrollTop"), bottom)

    def test_a_focusable_wrapper_still_pans(self):
        tab = self.open([(MAIN_OPEN, '<main><div tabindex="0">${page}</div>')])
        self.click(tab, "#c-zoom button", "200%")
        p = tab.evaluate("""(() => {
          const app = document.getElementById("app"), a = app.getBoundingClientRect(), k = a.width / app.width;
          const r = app.contentDocument.querySelector("tbody td").getBoundingClientRect();
          return { x: a.left + (r.left + r.width / 2) * k, y: a.top + (r.top + r.height / 2) * k };
        })()""")
        self.mouse(tab, "mousePressed", p["x"], p["y"], 1)
        for step in range(1, 6):
            self.mouse(tab, "mouseMoved", p["x"] - 20 * step, p["y"], 1)
        self.mouse(tab, "mouseReleased", p["x"] - 100, p["y"], 0)
        tab.evaluate(FRAMES_JS)
        self.assertAlmostEqual(tab.evaluate(SCROLLS_JS)["frameLeft"], 100, delta=2)

    def test_a_press_on_the_render_s_own_scrollbar_never_pans(self):
        tab = self.open([(MAIN_OPEN, MAIN_OPEN + '<div style="height: 2400px"></div>')])
        self.click(tab, "#c-zoom button", "200%")
        p = tab.evaluate("""(() => {
          const app = document.getElementById("app"), a = app.getBoundingClientRect(), k = a.width / app.width;
          const root = app.contentDocument.documentElement;
          return { gutter: app.width - root.clientWidth, x: a.left + (root.clientWidth + 2) * k, y: a.top + 200 * k };
        })()""")
        self.assertGreater(p["gutter"], 0, "the render needs its own scrollbar for this case")
        before = tab.evaluate(SCROLLS_JS)
        self.mouse(tab, "mousePressed", p["x"], p["y"], 1)
        self.mouse(tab, "mouseMoved", p["x"] - 40, p["y"] + 40, 1)
        self.mouse(tab, "mouseReleased", p["x"] - 40, p["y"] + 40, 0)
        tab.evaluate(FRAMES_JS)
        after = tab.evaluate(SCROLLS_JS)
        self.assertEqual((after["frameLeft"], after["frameTop"]), (before["frameLeft"], before["frameTop"]))

    def has_pills(self, tab) -> bool:
        return tab.evaluate('!!document.getElementById("app").contentDocument.querySelector(".pill")')

    def picks(self, tab) -> list:
        return [self.pressed(tab, question(n)) for n in (1, 2, 3)]

    def test_a_pick_survives_a_reload(self):
        path = self.write()
        tab = self.open_path(path)
        self.assertTrue(tab.evaluate('!document.getElementById("kept").hidden'), "says picks are kept")
        self.click(tab, question(1), "Plain text")
        self.click(tab, question(2), "Drop it")
        again = self.come_back(path, after=tab)
        self.assertEqual(self.picks(again), [["Plain text"], ["Drop it"], ["Show it"]])
        self.assertFalse(self.has_pills(again), "the render shows the kept pick")
        self.assertEqual(self.errors(again), [])

    def test_a_pick_survives_a_new_version_of_the_render(self):
        path = self.write()
        tab = self.open_path(path)
        self.click(tab, question(1), "Plain text")
        self.write([(MAIN_OPEN, MAIN_OPEN + '<p id="v2">Version 2</p>')], path)
        again = self.come_back(path, after=tab)
        self.assertTrue(tab_has(again, "#v2"), "the new version loaded")
        self.assertEqual(self.pressed(again, question(1)), ["Plain text"])
        self.assertFalse(self.has_pills(again))

    def test_a_reworded_question_or_a_gone_option_starts_on_its_first_option(self):
        path = self.write()
        tab = self.open_path(path)
        self.click(tab, question(1), "Plain text")
        self.click(tab, question(2), "Drop it")
        self.click(tab, question(3), "Leave it out")
        self.write([(f'"{STATUS_QUESTION}"', '"How should a status read?"'),
                    (LEAVE_IT_OUT, '["Show it", "Hide it"]')], path)
        again = self.come_back(path, after=tab)
        self.assertEqual(self.picks(again), [["Pill"], ["Drop it"], ["Show it"]])
        self.assertTrue(self.has_pills(again))
        self.assertEqual(self.errors(again), [])

    def test_reset_clears_the_picks(self):
        path = self.write()
        tab = self.open_path(path)
        self.click(tab, question(1), "Plain text")
        self.click(tab, question(3), "Leave it out")
        self.click(tab, "#choices button", "Reset choices")
        self.assertEqual(self.picks(tab), [["Pill"], ["Keep it"], ["Show it"]])
        self.click(tab, "#c-screen button", "Orders")   # the last pick jumped to Customers
        self.assertTrue(self.has_pills(tab))
        self.assertEqual(tab.evaluate(f"localStorage.getItem({PICKS_KEY!r})"), None)
        self.assertEqual(tab.evaluate('document.getElementById("copied").textContent'), "Cleared.")
        self.assertEqual(self.picks(self.come_back(path, after=tab)), [["Pill"], ["Keep it"], ["Show it"]])

    def test_two_mocks_keep_their_own_picks(self):
        first = self.write()
        tab = self.open_path(first)
        self.click(tab, question(1), "Plain text")
        # Every file:// page shares one storage, so only the id keeps two mocks apart.
        same_id = self.write()
        self.assertEqual(self.pressed(self.come_back(same_id, after=tab), question(1)), ["Plain text"])
        other = self.write([(ID_LINE, 'const MOCK_ID = "another-mock";')])
        self.assertEqual(self.pressed(self.come_back(other, after=tab), question(1)), ["Pill"])
        self.assertEqual(self.pressed(self.come_back(first, after=tab), question(1)), ["Plain text"])

    def test_two_tabs_keep_each_other_s_picks(self):
        # Also two versions of one mock open side by side: they share the id.
        path = self.write()
        first = self.open_path(path)
        second = self.come_back(path, after=first)
        self.click(first, question(1), "Plain text")
        self.wait_stored(first, second)
        self.click(second, question(2), "Drop it")
        self.assertEqual(self.picks(self.come_back(path, after=second)), [["Plain text"], ["Drop it"], ["Show it"]])

    def test_storage_is_first_touched_two_frames_after_the_load(self):
        # Sooner, and Chromium may cut the tab off from storage: mock.html's start() says why.
        # Without the timer, which starts the mock first when an open takes over a second.
        tab = self.open([(SCREENS_LINE, SCREENS_LINE + FIRST_TOUCH), (TIMER_LINE, "")])
        self.assertGreaterEqual(tab.evaluate("window.firstTouch"), 2)

    def test_the_mock_draws_with_no_frames_and_with_no_load_event(self):
        # A background tab runs no frames; an image that never arrives holds the load event back.
        ready = f"!!document.querySelector({question(1)!r}) && !document.documentElement.dataset.mock"
        with socket.create_server(("127.0.0.1", 0)) as silent:
            image = f'<img src="http://127.0.0.1:{silent.getsockname()[1]}/x.png" alt="" hidden>'
            for name, edit, state in (
                    ("no frames", (SCREENS_LINE, SCREENS_LINE + "window.requestAnimationFrame = () => 0;\n"), "complete"),
                    ("no load event", ("</aside>", f"</aside>{image}"), "interactive")):
                with self.subTest(name):
                    tab = self.navigate(self.write([edit]), SIZE)
                    self.wait_for(tab, f"{ready} && document.readyState === {state!r}", "the mock never drew")
                    self.assertTrue(self.has_pills(tab))
                    self.assertEqual(self.errors(tab), [])

    def test_a_reload_keeps_the_page_s_scroll_on_a_narrow_window(self):
        tab = self.open_path(self.write(), size=(390, 844))
        tab.evaluate("scrollTo(0, 300)")
        tab.evaluate(FRAMES_JS)
        tab.evaluate("window.old = true; setTimeout(() => location.reload(), 0)")
        self.wait_for(tab, f"!window.old && {layout_check.LOADED_JS}", "the page never came back")
        self.assertTrue(tab.settle(390, 844))
        self.assertEqual(tab.evaluate("scrollY"), 300)

    def test_the_page_takes_its_own_height_once_drawn(self):
        # The render's image never arrives, so the render is still loading.
        with socket.create_server(("127.0.0.1", 0)) as silent:
            image = f'<img src="http://127.0.0.1:{silent.getsockname()[1]}/x.png" alt="">'
            tab = self.navigate(self.write([(MAIN_OPEN, MAIN_OPEN + image)]), (390, 844))
            self.wait_for(tab, f"!!document.querySelector({question(1)!r})", "the mock never drew")
            self.assertLess(tab.evaluate("document.documentElement.scrollHeight"), 5000)
            self.assertEqual(tab.evaluate("document.documentElement.dataset.mock"), "loading")

    def test_storage_that_throws_only_loses_the_picks(self):
        tab = self.open([(SCREENS_LINE, SCREENS_LINE + THROWING_STORAGE)])
        self.assertTrue(tab.evaluate('document.getElementById("kept").hidden'), "never claims picks are kept")
        self.click(tab, question(1), "Plain text")
        self.assertFalse(self.has_pills(tab))
        self.click(tab, "#choices button", "Reset choices")
        self.assertEqual(self.pressed(tab, question(1)), ["Pill"])
        self.assertEqual(self.errors(tab), [])

    def test_storage_that_reads_but_cannot_write_takes_back_its_claim(self):
        path = self.write([(SCREENS_LINE, SCREENS_LINE + FULL_STORAGE)])
        tab = self.open_path(path)
        self.assertTrue(tab.evaluate('!document.getElementById("kept").hidden'), "reads work, so it starts shown")
        self.click(tab, question(1), "Plain text")
        self.assertTrue(tab.evaluate('document.getElementById("kept").hidden'), "the failed save takes it back")
        self.assertFalse(self.has_pills(tab))
        self.assertEqual(self.errors(tab), [])

    def test_the_check_s_tabs_open_on_the_defaults(self):
        path = self.write()
        tab = layout_check.Page(self.browser)
        self.addCleanup(tab.close)
        self.assertTrue(tab.open(path.as_uri(), *SIZE))
        self.click(tab, question(1), "Plain text")
        self.assertTrue(tab.open(path.as_uri(), *SIZE))
        self.assertEqual(self.pressed(tab, question(1)), ["Pill"])

    def test_config_mistakes_are_named(self):
        cases = {
            "no MOCK_ID": ([(ID_LINE, "")], "MOCK_ID must be a name"),
            "blank MOCK_ID": ([(ID_LINE, 'const MOCK_ID = " ";')], "MOCK_ID must be a name"),
            "a question with options and no title": ([(f'{{ title: "{SUMMARY_QUESTION}", ', "{ ")],
                                                     "QUESTIONS[1] needs a title"),
            "two questions, one title": ([(f'"{SUMMARY_QUESTION}"', f'"{STATUS_QUESTION}"')],
                                         f'QUESTIONS[1] ("{STATUS_QUESTION}") has the title of QUESTIONS[0]'),
            "screens typo": ([(CUSTOMERS_SCREENS, 'screens: ["Customer"] }')],
                             f'QUESTIONS[2] ("{LAST_ORDER_QUESTION}"): screens names "Customer"'),
            "screens without SCREENS": ([(SCREENS_LINE, "")],
                                        f'QUESTIONS[0] ("{STATUS_QUESTION}") has screens, but the config has no SCREENS'),
            "control without options": ([(DENSITY_ENTRY, '{ label: "Density", corner: true }')],
                                        'CONTROLS[0] ("Density") needs options'),
            "control without a label": ([(DENSITY_ENTRY, '{ options: ["Comfortable", "Compact"] }')],
                                        "CONTROLS[0] needs a label"),
            "control named like state": ([(DENSITY_ENTRY, '{ label: "screen", options: ["A", "B"] }')],
                                         'CONTROLS[0] ("screen")'),
        }
        for name, (edits, needle) in cases.items():
            with self.subTest(name):
                tab = self.open(edits)
                errors = self.errors(tab)
                self.assertTrue(any(needle in e for e in errors), errors)
                self.assertTrue(tab.evaluate('!!document.querySelector("#c-frame button")'),
                                "the page still builds, so the check can measure it")

    def test_questions_without_options_may_share_a_title(self):
        tab = self.open([(f'"{DETAIL_ONLY_A}"', f'"{DETAIL_ONLY_B}"')])
        self.assertEqual(self.errors(tab), [])

    def test_a_config_may_use_plain_names_the_shell_avoids(self):
        names = ("const screens = {}, controls = [], where = 0, groups = 0, pan = 0, corner = 0, problems = 0,"
                 " app = 0, main = 0, scale = 0, frameEl = 0, topRow = 0;\nfunction update() {}\nfunction refit() {}\n")
        tab = self.open([(SCREENS_LINE, SCREENS_LINE + names)])
        self.assertEqual(self.errors(tab), [])
        self.click(tab, question(3), "Leave it out")
        self.assertEqual(self.pressed(tab, "#c-screen button"), ["Customers"])

    def test_no_screens_is_today_s_page(self):
        edits = [(SCREENS_LINE, ""), (", " + CUSTOMERS_SCREENS, " }"), (ORDERS_SCREENS, " }")]
        tab = self.open(edits)
        self.assertEqual(self.errors(tab), [])
        self.assertFalse(tab.evaluate('!!document.querySelector("#c-screen, .m-where")'))
        self.click(tab, question(3), "Leave it out")
        self.assertEqual(self.errors(tab), [])

    def test_one_screen_hides_the_group(self):
        tab = self.open([(SCREENS_LINE, 'const SCREENS = ["Orders"];\n'),
                         (", " + CUSTOMERS_SCREENS, " }")])
        self.assertEqual(self.errors(tab), [])
        self.assertFalse(tab.evaluate('!!document.querySelector("#c-screen")'))
        self.assertEqual(self.pressed(tab, where(1)), ["Orders"])


    # The compact sidebar: detail forms, tips, pairing, groups, Shows on chips.

    def shown(self, tab, selector: str) -> bool:
        return tab.evaluate(f'(() => {{ const e = document.querySelector({selector!r});'
                            ' return !!e && getComputedStyle(e).display !== "none"; })()')

    def mouse_rule(self, tab, selector: str) -> str:
        """The declarations a (hover: hover) block gives `selector`: what a mouse sees and a touch screen
        never does. Headless Chromium reports no hover, and CDP can't emulate the feature (measured
        2026-12-05), so these rules are read from the sheet."""
        return tab.evaluate(f"""(() => {{
          for (const r of document.styleSheets[0].cssRules) if (r.conditionText === "(hover: hover)")
            for (const c of r.cssRules) if (c.selectorText === {selector!r}) return c.style.cssText;
          return "";
        }})()""")

    def hover(self, tab, selector: str):
        at = tab.evaluate(f'(() => {{ const r = document.querySelector({selector!r}).getBoundingClientRect();'
                          ' return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; })()')
        tab.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": at["x"], "y": at["y"]})
        tab.evaluate(FRAMES_JS)

    def test_a_tip_detail_opens_on_hover_and_on_a_tap(self):
        tab = self.open()
        info, pop = f"{box(1)} .m-info", f"{box(1)} .m-pop"
        self.assertFalse(tab.evaluate(f'!!document.querySelector("{box(1)} p.m-detail")'), "no paragraph in tip form")
        self.assertEqual(tab.evaluate(f'document.querySelector("{pop}").textContent'),
                         "Pills stand out in a long list; plain text keeps the row quiet.")
        self.assertFalse(self.shown(tab, pop))
        self.assertIn("display: block", self.mouse_rule(tab, ".m-info:hover:not(.m-shut) + .m-pop"))
        self.hover(tab, info)
        self.assertFalse(self.shown(tab, pop), "a touch screen's hover shows nothing")
        self.assertEqual(tab.evaluate(f'document.querySelector("{info}").getAttribute("aria-describedby")'),
                         tab.evaluate(f'document.querySelector("{pop}").id'), "a screen reader reads the detail")
        tab.evaluate(f'document.querySelector("{info}").click()')
        self.assertTrue(self.shown(tab, pop), "a tap opens it and it stays")
        self.assertEqual(tab.evaluate(f'document.querySelector("{info}").getAttribute("aria-expanded")'), "true")
        tab.evaluate(f'document.querySelector("{box(2)} .m-info").click()')
        self.assertFalse(self.shown(tab, pop), "opening another closes it")
        tab.evaluate('document.getElementById("caption").click()')
        self.assertFalse(self.shown(tab, f"{box(2)} .m-pop"), "a tap elsewhere closes it")
        tab.evaluate(f'document.querySelector("{info}").click()')
        tab.evaluate('document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }))')
        self.assertFalse(self.shown(tab, pop), "Escape closes it")
        tab.evaluate(f'document.querySelector("{info}").click()')
        tab.evaluate(f'document.querySelector("{info}").click()')
        self.assertFalse(self.shown(tab, pop), "a second tap closes it")
        self.assertEqual(self.errors(tab), [])

    def test_escape_shuts_a_tip_that_focus_opened(self):
        tab = self.open()
        info, pop = f"{box(1)} .m-info", f"{box(1)} .m-pop"
        tab.call("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Tab", "code": "Tab", "windowsVirtualKeyCode": 9})
        tab.evaluate(f'document.querySelector("{info}").focus()')
        self.assertTrue(tab.evaluate(f'document.querySelector("{info}").matches(":focus-visible")'))
        self.assertTrue(self.shown(tab, pop), "keyboard focus opens it")
        tab.evaluate('document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }))')
        self.assertFalse(self.shown(tab, pop), "Escape shuts it while focus stays")
        self.assertEqual(tab.evaluate('document.querySelectorAll(".m-info.m-shut").length'), 1, "only the one shown")
        tab.evaluate(f'document.querySelector("{box(2)} .m-info").focus()')
        self.assertTrue(self.shown(tab, f"{box(2)} .m-pop"), "another mark still opens on focus")
        tab.evaluate(f'document.querySelector("{info}").blur()')
        tab.evaluate(f'document.querySelector("{info}").focus()')
        self.assertTrue(self.shown(tab, pop), "coming back opens it again")

    def test_a_config_without_details_gets_tips(self):
        tab = self.open([(DETAILS_LINE, "")])
        self.assertEqual(self.errors(tab), [])
        self.assertTrue(tab.evaluate(f'!!document.querySelector("{box(1)} .m-info")'))

    def test_collapsed_details_open_on_their_toggle(self):
        tab = self.open([(DETAILS_LINE, 'const DETAILS = "collapsed";\n')])
        detail, more = f"{box(1)} p.m-detail", f"{box(1)} .m-more"
        self.assertFalse(self.shown(tab, detail))
        self.assertFalse(tab.evaluate(f'!!document.querySelector("{box(1)} .m-info")'))
        tab.evaluate(f'document.querySelector("{more}").click()')
        self.assertTrue(self.shown(tab, detail))
        self.assertEqual(tab.evaluate(f'document.querySelector("{more}").getAttribute("aria-expanded")'), "true")
        tab.evaluate(f'document.querySelector("{more}").click()')
        self.assertFalse(self.shown(tab, detail))

    def test_inline_details_show_under_the_title(self):
        tab = self.open([(DETAILS_LINE, 'const DETAILS = "inline";\n')])
        self.assertTrue(self.shown(tab, f"{box(1)} p.m-detail"))
        self.assertFalse(tab.evaluate('!!document.querySelector("#questions .m-info, #questions .m-more")'))

    def test_an_empty_detail_draws_nothing(self):
        for mode in ("tip", "collapsed", "inline"):
            with self.subTest(mode):
                tab = self.open([(DETAILS_LINE, f'const DETAILS = "{mode}";\n'), (SUMMARY_DETAIL, 'detail: ""')])
                self.assertEqual(tab.evaluate(f'document.querySelectorAll("{box(2)} p, {box(2)} .m-info,'
                                              f' {box(2)} .m-more, {box(2)} .m-pop").length'), 0)
                self.assertEqual(self.errors(tab), [])
        tab = self.open([questions_edit('  { title: "No detail key", options: ["a", "b"] },')])
        self.assertEqual(self.errors(tab), [], "a question may have no detail key at all")
        self.assertEqual(tab.evaluate(f'document.querySelectorAll("{box(1)} p, {box(1)} .m-info").length'), 0)

    def test_an_option_s_tip_shows_on_hover_and_under_the_row_on_touch(self):
        # Headless Chromium has no hover, (hover: none), and CDP can't emulate the feature (measured
        # 2026-12-05), so the tab stands for a touch screen and the mouse's rule is read from the sheet.
        tab = self.open()
        plain = f'[...document.querySelectorAll("{question(1)}")].find((b) => b.textContent === "Plain text")'
        tip = tab.evaluate(f'{plain}.dataset.tip')
        self.assertTrue(tip)
        self.assertIn("attr(data-tip)", self.mouse_rule(tab, ".m-box .m-seg button[data-tip]:not(.m-shut):hover::after"))
        self.hover(tab, f"{question(1)}:nth-child(2)")
        self.assertEqual(tab.evaluate(f'getComputedStyle({plain}, "::after").content'), "none",
                         "a touch screen's sticky hover shows no overlay")
        self.assertEqual(self.mouse_rule(tab, ".m-ptip"), "display: none;", "a mouse never sees the line")
        self.assertTrue(self.shown(tab, f"{box(1)} .m-ptip"))
        self.assertNotIn(tip, tab.evaluate(f'document.querySelector("{box(1)} .m-ptip").textContent'))
        self.click(tab, question(1), "Plain text")
        self.assertEqual(tab.evaluate(f'document.querySelector("{box(1)} .m-ptip").textContent'), f"Plain text: {tip}")
        self.assertFalse(self.shown(tab, f"{box(2)} .m-ptip"), "no tips, no line")

    def halves(self, tab) -> list:
        return tab.evaluate('[...document.querySelectorAll("#questions > .m-box")]'
                            '.filter((b) => b.classList.contains("m-half")).map((b) => b.querySelector("h2").textContent)')

    def test_short_questions_pair_and_a_lone_one_stays_full(self):
        tab = self.open([questions_edit(PAIRING_QUESTIONS)])
        self.assertEqual(self.errors(tab), [])
        self.assertEqual(self.halves(tab), ["1. A", "2. B", "7. G", "8. H", "9. I"])
        rows = tab.evaluate('[...document.querySelectorAll("#questions > .m-box")].map((b) => Math.round(b.offsetTop))')
        self.assertEqual(rows[0], rows[1], "a pair shares a row")
        self.assertLess(rows[2], rows[3], "a long question takes a row of its own")

    def test_group_headings_print_where_groups_start(self):
        entries = """
  { title: "One", options: ["a", "b"], group: "First" },
  { title: "Two", options: ["a", "b"], group: "First" },
  { title: "Three", options: ["a", "b"], group: "Second" },
  { title: "Four", detail: "No group: it follows the one before." },"""
        tab = self.open([questions_edit(entries)])
        self.assertEqual(self.errors(tab), [])
        self.assertEqual(tab.evaluate('[...document.querySelectorAll("#questions > *")].map((e) => e.textContent'
                                      '.startsWith("Four") ? "Four" : e.matches("h3") ? "# " + e.textContent'
                                      ' : e.querySelector("h2").textContent)'),
                         ["# First", "1. One", "2. Two", "# Second", "3. Three", "4. Four"])
        self.assertEqual(self.pressed(tab, question(3)), ["a"])

    def test_a_group_heading_starts_a_new_pair(self):
        entries = """
  { title: "A", options: ["a", "b"], group: "First" },
  { title: "B", options: ["a", "b"], group: "Second" },
  { title: "C", options: ["a", "b"], group: "Second" },"""
        tab = self.open([questions_edit(entries)])
        self.assertEqual(self.halves(tab), ["2. B", "3. C"], "A is alone in its group, so it stays full")

    def test_the_template_pairs_within_its_groups(self):
        tab = self.open()
        self.assertEqual(self.halves(tab), ["1. How should an order's status read?",
                                            "2. Is the summary strip worth its height?",
                                            "4. Which order should the list open with?",
                                            "5. Should a phone lose the customer's name?",
                                            "6. Does the side menu need labels on an iPad?",
                                            "7. What should an empty list say?"])

    def test_answering_low_in_a_long_panel_keeps_its_scroll(self):
        # Long options keep every box full width, so measuring at half width halves the panel's height.
        # Chromium keeps the scroll across that measuring layout on its own (probed 2026-12-05); this pins
        # the behaviour for the shell's own restore and its measure-on-width-change rule.
        entries = "\n".join(f'  {{ title: "Question {n}", options: {LONG} }},' for n in range(1, 21))
        for size, scroller in (((1300, 700), 'document.querySelector(".m-panel")'),
                               ((900, 700), "document.scrollingElement")):
            with self.subTest(size):
                tab = self.open([questions_edit(entries)], size=size)
                top = tab.evaluate(f"(() => {{ const s = {scroller}; s.scrollTop = 1e6; return s.scrollTop; }})()")
                self.assertGreater(top, 0)
                self.click(tab, question(20), "The second long option")
                self.assertEqual(tab.evaluate(f"{scroller}.scrollTop"), top)

    def test_shows_on_sits_on_the_title_line(self):
        tab = self.open()
        self.assertTrue(tab.evaluate(f'!!document.querySelector("{box(1)} .m-qt .m-where")'))
        self.assertNotIn("Shows on", tab.evaluate(f'document.querySelector("{box(1)}").textContent'))
        self.assertEqual(tab.evaluate(f'document.querySelector("{where(1)}").title'), "Shows on Orders")

    def test_ten_questions_fit_at_1440x900(self):
        tab = self.open([questions_edit(TEN_QUESTIONS)], size=(1440, 900))
        self.assertEqual(self.errors(tab), [])
        gap = tab.evaluate("""(() => {
          const panel = document.querySelector(".m-panel").getBoundingClientRect();
          const boxes = document.querySelectorAll("#questions > .m-box");
          return panel.bottom - boxes[boxes.length - 1].getBoundingClientRect().bottom;
        })()""")
        self.assertGreaterEqual(gap, 0, "the tenth question ends inside the panel's view")

    def test_an_old_config_runs_in_the_new_shell(self):
        old = (ROOT / "tests/mocks/fixtures/template-2026-11.html").read_text(encoding="utf-8")
        new = TEMPLATE.read_text(encoding="utf-8")
        cut = lambda page: page[page.index("/* ==== MOCK CONFIG"):page.index("/* ==== END OF MOCK CONFIG")]
        path = pathlib.Path(self.dir.name, "old-config.html")
        path.write_text(new.replace(cut(new), cut(old)), encoding="utf-8")
        tab = self.open_path(path)
        errors = self.errors(tab)
        self.assertEqual([e for e in errors if "MOCK_ID" not in e], [], "only the id it never had")
        self.assertTrue(tab.evaluate(f'!!document.querySelector("{box(1)} .m-info")'), "compact by default")
        self.click(tab, question(1), "Plain text")
        self.assertFalse(self.has_pills(tab))

    # Compare with pasted choices.

    def paste(self, tab, text: str, name: str = ""):
        tab.evaluate(f"""(() => {{
          document.getElementById("compare").open = true;
          document.getElementById("paste").value = {text!r};
          document.getElementById("paste-name").value = {name!r};
          document.getElementById("paste-add").click();
        }})()""")
        tab.evaluate(FRAMES_JS)
        tab.evaluate(FRAMES_JS)

    def outlined(self, tab, n: int) -> list:
        return tab.evaluate(f'[...document.querySelectorAll("{question(n)}.m-theirs")].map((b) => b.textContent)')

    def theirs(self, status="Plain text", summary="Drop it", last="Show it") -> str:
        return self.expected_choices(status, summary, last)

    def test_pasted_choices_show_in_the_render_and_outline_in_the_panel(self):
        tab = self.open()
        self.paste(tab, self.theirs(), "Ann")
        self.assertEqual(self.pressed(tab, "#c-view button"), ["Ann"], "a paste shows their picks")
        self.assertFalse(self.has_pills(tab))
        self.assertEqual(self.pressed(tab, question(1)), ["Pill"], "the panel keeps mine pressed")
        self.assertEqual(self.outlined(tab, 1), ["Plain text"])
        self.assertEqual(self.outlined(tab, 3), [], "the same pick has no outline")
        self.assertIn("3 of 3 lines match", tab.evaluate('document.getElementById("sets").textContent'))
        self.click(tab, "#c-view button", "Mine")
        self.assertTrue(self.has_pills(tab))
        self.assertEqual(self.outlined(tab, 1), ["Plain text"], "the outline stays while comparing")
        self.assertEqual(self.errors(tab), [])

    def test_pasted_lines_that_no_longer_match_are_listed(self):
        tab = self.open()
        text = "\n".join(["An older title of this mock", f"1. {STATUS_QUESTION}: Plain text",
                          f"2. {SUMMARY_QUESTION}: Maybe", "3. A question since dropped: Yes", "Thanks!"])
        self.paste(tab, text, "Ann")
        items = tab.evaluate('[...document.querySelectorAll("#sets li")].map((li) => li.textContent)')
        self.assertEqual(len(items), 3, items)
        self.assertIn(f'2. {SUMMARY_QUESTION}: Maybe', items[0])
        self.assertIn('"Maybe" is not one of its options now', items[0])
        self.assertIn("no question has this title now", items[1])
        self.assertIn("Thanks!", items[2])
        self.assertIn("1 of 3 lines match", tab.evaluate('document.getElementById("sets").textContent'))
        self.assertFalse(self.has_pills(tab), "the line that matched still counts")

    def test_a_title_with_a_colon_still_matches(self):
        title = "Status: pill or text?"
        tab = self.open([(f'"{STATUS_QUESTION}"', f'"{title}"')])
        self.paste(tab, f"x\n1. {title}: Plain text", "Ann")
        self.assertEqual(self.outlined(tab, 1), ["Plain text"])
        self.assertEqual(tab.evaluate('document.querySelectorAll("#sets li").length'), 0)

    def test_the_longest_matching_title_wins(self):
        tab = self.open([(f'"{STATUS_QUESTION}"', '"Status"'), (f'"{SUMMARY_QUESTION}"', '"Status: summary"')])
        self.paste(tab, "x\n2. Status: summary: Drop it", "Ann")
        self.assertEqual(self.outlined(tab, 2), ["Drop it"])
        self.assertEqual(self.outlined(tab, 1), [])
        self.assertIn("1 of 1 lines match", tab_text(tab, "#sets"))

    def test_escape_shuts_an_option_s_tip_that_focus_shows(self):
        tab = self.open()
        pill = f"{question(1)}:nth-child(1)"
        tab.call("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Tab", "code": "Tab", "windowsVirtualKeyCode": 9})
        tab.evaluate(f'document.querySelector("{pill}").focus()')
        after = f'getComputedStyle(document.querySelector("{pill}"), "::after").content'
        self.assertIn("gray rounded label", tab.evaluate(after))
        tab.evaluate('document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }))')
        self.assertEqual(tab.evaluate(after), "none")

    def test_a_shut_tip_stays_shut_until_the_next_visit(self):
        tab = self.open()
        pill = f"{question(1)}:nth-child(1)"
        after = f'getComputedStyle(document.querySelector("{pill}"), "::after").content'
        at = tab.evaluate(f'(() => {{ const r = document.querySelector("{pill}").getBoundingClientRect();'
                          ' return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; })()')
        self.mouse(tab, "mousePressed", at["x"], at["y"], 1)
        self.mouse(tab, "mouseReleased", at["x"], at["y"], 0)
        tab.call("Input.dispatchKeyEvent", {"type": "rawKeyDown", "key": "Escape", "code": "Escape",
                                            "windowsVirtualKeyCode": 27})
        self.hover(tab, "#caption")
        tab.evaluate(FRAMES_JS)
        self.assertEqual(tab.evaluate(after), "none", "leaving with focus still on it keeps it shut")
        tab.evaluate(f'document.querySelector("{pill}").blur()')
        tab.call("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Tab", "code": "Tab", "windowsVirtualKeyCode": 9})
        tab.evaluate(f'document.querySelector("{pill}").focus()')
        self.assertIn("gray rounded label", tab.evaluate(after), "a new visit opens it")

    def test_a_tab_that_failed_a_write_never_wipes_another_tab_s_sets(self):
        tab = self.open()
        tab.evaluate("window.__setItem = Storage.prototype.setItem;"
                     ' Storage.prototype.setItem = () => { throw new DOMException("full", "QuotaExceededError"); };')
        self.paste(tab, self.theirs(), "Ann")
        bob = [{"name": "Bob", "text": self.theirs(last="Leave it out")}]
        tab.evaluate(f"Storage.prototype.setItem = window.__setItem;"
                     f" localStorage.setItem({'mocks:compare:orders-page-mock'!r}, {json.dumps(json.dumps(bob))})")
        tab.evaluate('document.querySelector(\'#sets .m-drop[aria-label="Remove Ann"]\').click()')
        self.assertIn("Bob", tab.evaluate("localStorage.getItem('mocks:compare:orders-page-mock')") or "")

    def test_after_a_failed_write_later_changes_still_store(self):
        tab = self.open()
        key = "mocks:compare:orders-page-mock"
        self.paste(tab, self.theirs(), "Ann")
        tab.evaluate("window.__setItem = Storage.prototype.setItem;"
                     ' Storage.prototype.setItem = () => { throw new DOMException("full", "QuotaExceededError"); };')
        self.paste(tab, self.theirs(last="Leave it out"), "Bob")
        tab.evaluate("Storage.prototype.setItem = window.__setItem")
        self.assertEqual(tab_text(tab, "#c-view .m-seg"), "MineAnnBob", "the tab keeps what it couldn't store")
        tab.evaluate('document.querySelector(\'#sets .m-drop[aria-label="Remove Bob"]\').click()')
        tab.evaluate('document.querySelector(\'#sets .m-drop[aria-label="Remove Ann"]\').click()')
        self.assertIsNone(tab.evaluate(f"localStorage.getItem({key!r})"), "the removal sticks")
        self.paste(tab, self.theirs(), "Carol")
        self.assertIn("Carol", tab.evaluate(f"localStorage.getItem({key!r})"), "a later paste stores")

    def test_removing_an_old_copy_keeps_another_tab_s_newer_set(self):
        tab = self.open()
        key = "mocks:compare:orders-page-mock"
        self.paste(tab, self.theirs(), "Ann")
        newer = [{"name": "Ann", "text": self.theirs(last="Leave it out")}]
        tab.evaluate(f"localStorage.setItem({key!r}, {json.dumps(json.dumps(newer))})")
        tab.evaluate('document.querySelector(\'#sets .m-drop[aria-label="Remove Ann"]\').click()')
        self.assertIn("Leave it out", tab.evaluate(f"localStorage.getItem({key!r})") or "")

    def test_a_stored_value_that_is_not_a_list_is_replaced(self):
        path = self.write()
        key = "mocks:compare:orders-page-mock"
        tab = self.open_path(path)
        for bad in ("{}", "not json"):
            with self.subTest(bad):
                tab.evaluate(f"localStorage.setItem({key!r}, {bad!r})")
                again = self.come_back(path, after=tab)
                self.assertEqual(self.errors(again), [])
                self.assertTrue(again.evaluate('document.getElementById("c-view").hidden'))
                self.paste(again, self.theirs(), "Carol")
                self.assertIn("Carol", again.evaluate(f"localStorage.getItem({key!r})"))
                self.wait_stored(again, tab)   # so the next bad value lands after Carol's set

    def test_a_first_line_that_names_a_gone_question_is_listed(self):
        tab = self.open()
        self.paste(tab, f"1. A gone question: x\n2. {STATUS_QUESTION}: Plain text", "Ann")
        self.assertIn("1 of 2 lines match", tab_text(tab, "#sets"))
        self.assertIn("1. A gone question: x", tab_text(tab, "#sets li"))

    def test_sets_stay_in_the_tab_when_storage_cannot_write(self):
        tab = self.open([(SCREENS_LINE, SCREENS_LINE + FULL_STORAGE)])
        self.paste(tab, self.theirs(), "Ann")
        self.paste(tab, self.theirs(last="Leave it out"), "Bob")
        self.assertEqual(tab_text(tab, "#c-view .m-seg"), "MineAnnBob")
        self.assertEqual(self.errors(tab), [])

    def test_a_title_that_starts_with_a_number_is_still_the_title(self):
        tab = self.open([("<title>Orders page mock</title>", "<title>2. Checkout</title>")])
        self.paste(tab, self.theirs().replace("Orders page mock", "2. Checkout"), "Ann")
        self.assertIn("3 of 3 lines match", tab_text(tab, "#sets"))
        self.assertEqual(tab.evaluate('document.querySelectorAll("#sets li").length'), 0)

    def test_two_tabs_keep_each_other_s_pasted_sets(self):
        path = self.write()
        first = self.open_path(path)
        second = self.come_back(path, after=first)
        self.paste(first, self.theirs(), "Ann")
        self.wait_stored(first, second)
        self.paste(second, self.theirs(last="Leave it out"), "Bob")
        self.assertEqual(tab_text(self.come_back(path, after=second), "#c-view .m-seg"), "MineAnnBob")

    def test_their_outline_keeps_the_focus_ring_and_is_named(self):
        tab = self.open()
        self.paste(tab, self.theirs(), "Ann")
        theirs = f"{question(1)}.m-theirs"
        tab.call("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Tab", "code": "Tab", "windowsVirtualKeyCode": 9})
        tab.evaluate(f'document.querySelector("{theirs}").focus()')
        self.assertEqual(tab.evaluate(f'getComputedStyle(document.querySelector("{theirs}")).outlineStyle'), "solid")
        self.assertIn("Ann's pick", tab.evaluate(f'document.querySelector("{theirs}").getAttribute("aria-description")'))

    def test_text_copied_from_an_older_mock_pastes(self):
        # The Copy choices format every shell since saved picks has written, pinned here.
        tab = self.open()
        self.paste(tab, f"Orders page mock\n1. {STATUS_QUESTION}: Plain text\n3. {LAST_ORDER_QUESTION}: Leave it out")
        self.assertEqual(self.pressed(tab, "#c-view button"), ["Pasted 1"], "no name gets one")
        self.assertEqual(self.outlined(tab, 3), ["Leave it out"])
        self.assertEqual(self.outlined(tab, 2), [], "a question their text skips shows mine")

    def test_several_sets_and_removing_one(self):
        tab = self.open()
        self.paste(tab, self.theirs(), "Ann")
        self.paste(tab, self.theirs(summary="Drop it", last="Leave it out"), "Ann")
        self.paste(tab, self.theirs(status="Pill"), "Mine")
        self.assertEqual(tab.evaluate('[...document.querySelectorAll("#c-view button")].map((b) => b.textContent)'),
                         ["Mine", "Ann", "Ann 2", "Mine 2"])
        self.click(tab, "#c-view button", "Ann 2")
        self.assertEqual(self.outlined(tab, 3), ["Leave it out"])
        tab.evaluate('document.querySelector(\'#sets .m-drop[aria-label="Remove Ann 2"]\').click()')
        tab.evaluate(FRAMES_JS)
        self.assertEqual(self.pressed(tab, "#c-view button"), ["Mine"], "removing the shown set shows mine")
        self.assertEqual(tab.evaluate('[...document.querySelectorAll("#c-view button")].map((b) => b.textContent)'),
                         ["Mine", "Ann", "Mine 2"])
        self.assertEqual(self.errors(tab), [])

    def test_a_pick_while_showing_theirs_goes_back_to_mine(self):
        tab = self.open()
        self.paste(tab, self.theirs(), "Ann")
        self.click(tab, question(2), "Drop it")
        self.assertEqual(self.pressed(tab, "#c-view button"), ["Mine"])
        self.assertEqual(self.pressed(tab, question(2)), ["Drop it"])
        got = self.copy_with(tab, "{ writeText: (t) => { window.__copied = t; return Promise.resolve(); } }")
        self.assertEqual(got["copied"], self.expected_choices("Pill", "Drop it", "Show it"), "Copy copies mine")

    def test_copy_while_showing_theirs_copies_mine(self):
        tab = self.open()
        self.paste(tab, self.theirs(), "Ann")
        got = self.copy_with(tab, "{ writeText: (t) => { window.__copied = t; return Promise.resolve(); } }")
        self.assertEqual(got["copied"], self.expected_choices("Pill", "Keep it", "Show it"))

    def test_pasted_sets_survive_a_reload_and_match_the_new_version(self):
        path = self.write()
        tab = self.open_path(path)
        self.paste(tab, self.theirs(last="Leave it out"), "Ann")
        self.write([(LEAVE_IT_OUT, '["Show it", "Hide it"]')], path)
        again = self.come_back(path, after=tab)
        self.assertEqual(tab_text(again, "#c-view"), "Render showsMineAnn")
        self.assertEqual(self.pressed(again, "#c-view button"), ["Mine"], "a reload opens on mine")
        self.assertIn('"Leave it out" is not one of its options now', tab_text(again, "#sets"))
        self.assertEqual(self.errors(again), [])

    def test_a_paste_with_no_choice_lines_adds_nothing(self):
        tab = self.open()
        self.paste(tab, "hello there", "Ann")
        self.assertTrue(tab.evaluate('document.getElementById("c-view").hidden'))
        self.assertIn("no numbered choice lines", tab_text(tab, "#paste-note"))

    def test_compare_works_when_storage_throws(self):
        tab = self.open([(SCREENS_LINE, SCREENS_LINE + THROWING_STORAGE)])
        self.paste(tab, self.theirs(), "Ann")
        self.assertFalse(self.has_pills(tab))
        self.assertEqual(self.errors(tab), [])

    # Sets shipped in the config's SETS.

    def view_buttons(self, tab) -> list:
        return tab.evaluate('[...document.querySelectorAll("#c-view button")].map((b) => b.textContent)')

    def test_a_shipped_set_shows_beside_mine_and_outlines_once_clicked(self):
        tab = self.open([sets_edit([{"name": "Ann", "text": self.theirs()}])])
        self.assertEqual(self.view_buttons(tab), ["Mine", "Ann"])
        self.assertEqual(self.pressed(tab, "#c-view button"), ["Mine"], "the page opens on mine")
        self.assertTrue(self.has_pills(tab))
        self.assertEqual(self.outlined(tab, 1), [], "no outline before the viewer asks for one")
        self.assertIn("3 of 3 lines match", tab_text(tab, "#sets"))
        self.assertIn("in this mock", tab_text(tab, "#sets"))
        self.assertEqual(tab.evaluate('document.querySelectorAll("#sets .m-drop").length'), 0, "no viewer removes it")
        self.click(tab, "#c-view button", "Ann")
        self.assertFalse(self.has_pills(tab))
        self.assertEqual(self.outlined(tab, 1), ["Plain text"])
        self.click(tab, "#c-view button", "Mine")
        self.assertEqual(self.outlined(tab, 1), ["Plain text"], "the outline stays while comparing")
        self.assertIsNone(tab.evaluate(f"localStorage.getItem({COMPARE_KEY!r})"), "nothing stored for it")
        self.assertEqual(self.errors(tab), [])

    def test_a_shipped_set_stays_after_a_reload_and_lists_lines_that_no_longer_map(self):
        text = self.theirs().replace(": Drop it", ": Maybe")
        path = self.write([sets_edit([{"name": "Ann", "text": text}])])
        again = self.come_back(path, after=self.open_path(path))
        self.assertEqual(self.view_buttons(again), ["Mine", "Ann"])
        self.assertIn('"Maybe" is not one of its options now', tab_text(again, "#sets"))
        self.assertIn("2 of 3 lines match", tab_text(again, "#sets"))

    def test_a_paste_named_like_a_shipped_set_gets_the_next_name(self):
        tab = self.open([sets_edit([{"name": "Ann", "text": self.theirs()}])])
        self.paste(tab, self.theirs(last="Leave it out"), "Ann")
        self.assertEqual(self.view_buttons(tab), ["Mine", "Ann", "Ann 2"])
        self.assertEqual(self.pressed(tab, "#c-view button"), ["Ann 2"])

    def test_a_shown_shipped_set_outlines_again_when_a_later_paste_goes(self):
        tab = self.open([sets_edit([{"name": "Ann", "text": self.theirs()}])])
        self.click(tab, "#c-view button", "Ann")
        self.paste(tab, self.theirs(status="Pill", last="Leave it out"), "Bob")
        tab.evaluate('document.querySelector(\'#sets .m-drop[aria-label="Remove Bob"]\').click()')
        tab.evaluate(FRAMES_JS)
        self.assertEqual(self.outlined(tab, 1), ["Plain text"], "Ann's, which the viewer showed before")

    def test_a_stored_copy_of_a_shipped_set_is_hidden(self):
        same = {"name": "Ann", "text": self.theirs()}
        other = {"name": "Ann", "text": self.theirs(last="Leave it out")}
        path = self.write([sets_edit([same])])
        tab = self.open_path(path)
        tab.evaluate(f"localStorage.setItem({COMPARE_KEY!r}, {json.dumps(json.dumps([same, other]))})")
        again = self.come_back(path, after=tab)
        self.assertEqual(self.view_buttons(again), ["Mine", "Ann", "Ann 2"], "the copy hides, the other text shows")
        self.assertEqual(self.outlined(again, 3), ["Leave it out"], "a pasted set outlines on load, as before")
        again.evaluate('document.querySelector(\'#sets .m-drop[aria-label="Remove Ann 2"]\').click()')
        self.assertEqual(json.loads(again.evaluate(f"localStorage.getItem({COMPARE_KEY!r})")), [same],
                         "removing it removes its own stored entry, and the hidden copy stays")
        self.assertEqual(self.view_buttons(again), ["Mine", "Ann"])
        self.assertEqual(self.outlined(again, 1), [], "the shipped set still waits for a click")

    def test_a_renamed_stored_set_never_takes_another_stored_set_s_name(self):
        # Pasted before SETS existed: Ann's older text as "Ann", her newer one as "Ann 2".
        older = {"name": "Ann", "text": self.theirs(summary="Keep it")}
        newer = {"name": "Ann 2", "text": self.theirs(last="Leave it out")}
        path = self.write([sets_edit([{"name": "Ann", "text": self.theirs()}])])
        tab = self.open_path(path)
        tab.evaluate(f"localStorage.setItem({COMPARE_KEY!r}, {json.dumps(json.dumps([older, newer]))})")
        again = self.come_back(path, after=tab)
        self.assertEqual(self.view_buttons(again), ["Mine", "Ann", "Ann 3", "Ann 2"])
        self.click(again, "#c-view button", "Ann 2")
        self.assertEqual(self.outlined(again, 3), ["Leave it out"], "Ann 2 is still the viewer's newer set")

    def test_shipped_sets_show_without_storage_or_an_id(self):
        ann = sets_edit([{"name": "Ann", "text": self.theirs()}])
        cases = {"storage throws": [ann, (SCREENS_LINE, SCREENS_LINE + THROWING_STORAGE)],
                 "no MOCK_ID": [ann, (ID_LINE, "")]}
        for name, edits in cases.items():
            with self.subTest(name):
                tab = self.open(edits)
                self.assertEqual(self.view_buttons(tab), ["Mine", "Ann"])
                self.click(tab, "#c-view button", "Ann")
                self.assertFalse(self.has_pills(tab))
                self.assertEqual([e for e in self.errors(tab) if "MOCK_ID" not in e], [])

    def test_a_config_without_sets_shows_no_compare_buttons(self):
        tab = self.open([(SETS_LINE, "")])
        self.assertTrue(tab.evaluate('document.getElementById("c-view").hidden'))
        self.assertEqual(self.errors(tab), [])

    def test_new_config_mistakes_are_named(self):
        cases = {
            "DETAILS value": ([(DETAILS_LINE, 'const DETAILS = "hover";\n')], 'DETAILS must be "tip", "collapsed" or "inline"'),
            "width value": ([(LEAVE_IT_OUT, LEAVE_IT_OUT + ', width: "wide"')],
                            f'QUESTIONS[2] ("{LAST_ORDER_QUESTION}"): width must be "half" or "full"'),
            "tips for no option": ([(LEAVE_IT_OUT, LEAVE_IT_OUT + ', tips: { "Show": "x" }')],
                                   f'QUESTIONS[2] ("{LAST_ORDER_QUESTION}"): tips names "Show", which is not one of its options'),
            "tips not an object": ([(LEAVE_IT_OUT, LEAVE_IT_OUT + ', tips: ["x"]')],
                                   f'QUESTIONS[2] ("{LAST_ORDER_QUESTION}"): tips must be an object'),
            "a tip that isn't text": ([(LEAVE_IT_OUT, LEAVE_IT_OUT + ', tips: { "Show it": 3 }')],
                                      'the tip for "Show it" must be text'),
            "an empty options list": ([questions_edit('  { title: "One", options: [] },')],
                                      'QUESTIONS[0] ("One") has an empty options list; give it options, or leave options out'),
            "group not a name": ([questions_edit('  { title: "One", options: ["a"], group: 3 },')],
                                 'QUESTIONS[0] ("One"): group must be a name'),
            "a group split": ([questions_edit('  { title: "One", options: ["a"], group: "G" },\n'
                                              '  { title: "Two", options: ["a"], group: "H" },\n'
                                              '  { title: "Three", options: ["a"], group: "G" },')],
                              'QUESTIONS[2] ("Three"): group "G" started earlier'),
            "SETS not a list": ([(SETS_LINE, "const SETS = {};\n")], "SETS must be a list of { name, text }"),
            "a set with no text": ([sets_edit([{"name": "Ann"}])], "SETS[0] needs a name and the text Copy choices gave"),
            "a set named Mine": ([sets_edit([{"name": "Mine", "text": f"1. {STATUS_QUESTION}: Pill"}])],
                                 'SETS[0]: "Mine" names the viewer\'s own picks'),
            "two sets with one name": ([sets_edit([{"name": "Ann", "text": f"1. {STATUS_QUESTION}: Pill"},
                                                   {"name": "Ann", "text": f"1. {SUMMARY_QUESTION}: Keep it"}])],
                                       'SETS[1] ("Ann") has the name of SETS[0]'),
            "a set with no choice lines": ([sets_edit([{"name": "Ann", "text": "hello"}])],
                                           'SETS[0] ("Ann") has no numbered choice lines'),
        }
        for name, (edits, needle) in cases.items():
            with self.subTest(name):
                tab = self.open(edits)
                errors = self.errors(tab)
                self.assertTrue(any(needle in e for e in errors), errors)
                self.assertTrue(tab.evaluate('!!document.querySelector("#c-frame button")'))


if __name__ == "__main__":
    unittest.main()
