#!/usr/bin/python3 -I
"""Prove a mock page holds the one-screen layout, in a real headless browser.

Usage: layout_check.py <page.html>

Prints one line per assertion, `ok` or `FAIL` with the measured numbers. Exits 0
with a last line of LAYOUT_OK. Exits 1 when the page is at fault: a finished run
with any FAIL, or a page that stops responding or breaks the check. Exits 2 when
the check can't judge the page: the browser is missing, never answers or dies (even
after a FAIL line), the path is no HTML file, or the page lacks a template hook or a
plain px value, as a page not built from the template does, or one whose script
failed before the hooks appeared. A WARN line names a control that changed nothing
in the render, or a copy of the template that kept the template's MOCK_ID; it doesn't
fail. Script errors count from every frame, a frame from another origin inside the
render included (a wrapped dev app). Every button the shell shows is clicked, each from
a fresh open. Before an option is clicked, its group's current option is picked
again: that changes no state the shell holds, and lets a render that updates its page
in place draw the defaults first, unless it draws them later than the click's own wait
allows. Once the page opens, and after
each click that changes the render, the check waits
LATE_ERRORS_MS more for an error that lands after the render loads or changes. One
thrown later can go unseen (the size checks may still catch it, since they read
errors again at each device frame), and so can one in a state only the round trip
reaches. For both that wait and the WARN line, a click counts a change the render
makes before its page holds still for two frames (about LATE_ERRORS_MS at most), or, on a
render that changed its own page during the wait as the page opened (one that redraws
itself on a timer, say), only one made within the click or its microtasks; a WARN on
such a render says so. An error line names the first two errors and how many more
there were. Choices copied with every question on
its first option, then its second and so on, must paste back each to its own
question. A script error during that round trip makes it print a SKIP line, since the
controls' error line fails the page already. Every page opens on empty storage, so a
pick saved by one click never reaches the next open. Fit is judged at the page's
default Zoom. Zoom
200% must scroll to and paint twice the render's size; a page with no 200% button,
built from the template before the corner zoom, skips that assertion. Python
standard library only.
"""
from __future__ import annotations

# macOS: /usr/bin/python3 is Apple's 3.9, too old for this script, so re-run it under Homebrew's
# python. The same block heads every script with this shebang (tests/setup/test_python_preamble.py).
import sys
if sys.platform == "darwin" and sys.version_info < (3, 12):
    import os
    if "dotclaude-reexec" not in sys._xoptions:
        for _py in ("/opt/homebrew/bin/python3", "/usr/local/bin/python3"):
            if os.access(_py, os.X_OK):
                os.execv(_py, [_py, "-I", "-X", "dotclaude-reexec", *sys.argv])
    sys.exit(f"{sys.argv[0]}: needs python3 3.12 or newer (brew install python)")

import argparse
import fcntl
import glob
import itertools
import json
import os
import pathlib
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time

WIDE = ((1905, 960), (1440, 800), (1280, 680), (1101, 700))
STACKED = ((1100, 800), (900, 800), (1024, 768), (390, 844))
RESIZE_FROM, RESIZE_TO = (1905, 960), (1280, 680)
CONTROLS_SIZE = (1440, 800)
ZOOM_SIZE = (1280, 680)
EDGE, GAP, TOLERANCE, FIT_TOLERANCE, TOP_ROW_MAX = 16, 12, 1, 2, 56
WHEEL_DELTA = 100000
# How long a click waits for the render's load, nested frames included: a wrapped dev app's
# bundle can take seconds. The load ends the wait as soon as it comes.
LOAD_WAIT_MS = 10000
# How long the check waits for an error that lands after a render loads or changes, once the page
# opens and after each click that changes the render: a timer's, or one a frame from another
# origin posts across processes. The first one ends the wait, so the wait never sees a later throw.
LATE_ERRORS_MS = 400

CACHE_GLOBS = (
    "~/.cache/puppeteer/chrome-headless-shell/*/chrome-headless-shell-*/chrome-headless-shell",
    "~/.cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell",
)
INSTALL_HINT = ("Install one with: npx @puppeteer/browsers install chrome-headless-shell@stable "
                "--path ~/.cache/puppeteer, or set MOCK_CHROME to its path.")
HOOKS = ("header.m-top", "header.m-top h1", ".m-bar", ".m-ctl", ".m-seg", ".m-main", ".m-stage",
         "#frame.m-frame", "#scaler.m-scaler", "iframe#app", "aside.m-panel", "#caption.m-caption",
         "#c-frame button", "#c-zoom button")
CSS_VARIABLES = ("--m-panel-min", "--m-gap")

# Runs in every frame before the page's own script, so a throw in render(), in a
# click handler or inside the render reaches the top window's list. A frame from another
# origin (a wrapped dev app, a sandboxed frame) can't reach that list, so it posts each
# error to the top window, which adds it. Frames in a process of their own get this script
# through Browser.attached.
ERRORS_JS = """(() => {
  let push;
  try {
    const sink = window.top.__mockErrors ||= [];
    push = (message) => sink.push(message);
    if (window === top) addEventListener("message", (e) => {
      if (typeof e.data?.__mockError === "string") sink.push(e.data.__mockError);
    });
  } catch {
    push = (message) => top.postMessage({ __mockError: message }, "*");
  }
  // Chrome's ResizeObserver notice arrives as an error event but is no script failure.
  addEventListener("error", (e) => { if (!e.message.startsWith("ResizeObserver loop")) push(e.message); });
  addEventListener("unhandledrejection", (e) => push(String(e.reason)));
})()"""

# Every frame the page or a frame in it opens in a process of its own becomes a target that
# waits, before any script, until Browser.attached has given it ERRORS_JS.
AUTO_ATTACH = {"autoAttach": True, "waitForDebuggerOnStart": True, "flatten": True}

READ_ERRORS_JS = "window.__mockErrors || []"

# Runs before the page's own script in the top frame only, so every open starts on the
# defaults a first-time viewer sees and the template's saved picks never carry from one
# open to the next. A render's srcdoc load shares the page's storage and never clears it.
CLEAR_STORAGE_JS = "if (window === top) { try { localStorage.clear(); } catch {} }"

# The page's MOCK_ID, or null for a page from before saved picks.
MOCK_ID_JS = 'typeof MOCK_ID === "string" ? MOCK_ID : null'

# The template this script ships beside: a copy that keeps its MOCK_ID shares saved picks.
TEMPLATE_PAGE = pathlib.Path(__file__).resolve().parents[1] / "template" / "mock.html"
TEMPLATE_ID = re.compile(r'^const MOCK_ID = "([^"\\]*)";$', re.M)

# A template since 2026-12-26 draws two frames after its load event and marks itself "opening" until
# its first render has loaded. An older one draws before the event and has no mark.
LOADED_JS = ("location.protocol !== 'about:' && document.readyState === 'complete'"
             " && document.documentElement.dataset.mock !== 'opening'")

# Resolves true once the viewport has taken the size, fonts are in, the render has
# loaded and the frame has a size that holds for several painted frames.
SETTLE_JS = """(async (width, height) => {
  await document.fonts.ready;
  const started = performance.now();
  let last = "", same = 0;
  return new Promise((done) => {
    (function tick() {
      const frame = document.getElementById("frame").getBoundingClientRect();
      const doc = document.getElementById("app").contentDocument;
      const ready = innerWidth === width && innerHeight === height && frame.width > 0 && frame.height > 0
        && (!doc || doc.readyState === "complete");
      const now = [frame.left, frame.top, frame.width, frame.height].join();
      same = ready && now === last ? same + 1 : 0;
      last = now;
      if (same >= 3) return done(true);
      if (performance.now() - started > 2000) return done(false);
      requestAnimationFrame(tick);
    })();
  });
})"""

# Resolves once the panel and the frame have held still for several painted frames.
SCROLL_SETTLED_JS = """new Promise((done) => {
  const panel = document.querySelector(".m-panel"), frame = document.getElementById("frame");
  const started = performance.now();
  let last = "", same = 0;
  (function tick() {
    const now = [panel.scrollTop, frame.getBoundingClientRect().top].join();
    same = now === last ? same + 1 : 0;
    last = now;
    if (same >= 6 || performance.now() - started > 2000) return done(true);
    requestAnimationFrame(tick);
  })();
})"""

MEASURE_JS = """(() => {
  const box = (selector) => {
    const r = document.querySelector(selector).getBoundingClientRect();
    return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, height: r.height };
  };
  const root = document.documentElement, frame = document.getElementById("frame");
  const panel = document.querySelector(".m-panel"), top = document.querySelector(".m-top");
  const main = document.querySelector(".m-main"), app = document.getElementById("app");
  const css = getComputedStyle(root);
  return {
    frame: box("#frame"), render: box("#app"), panel: box(".m-panel"), top: box(".m-top"),
    windowWidth: innerWidth, windowHeight: innerHeight,
    pageHeight: root.scrollHeight, pageWidth: root.scrollWidth, clientWidth: root.clientWidth,
    frameScrollX: frame.scrollWidth - frame.clientWidth, frameScrollY: frame.scrollHeight - frame.clientHeight,
    panelOverflow: panel.scrollHeight - panel.clientHeight, panelScrollTop: panel.scrollTop,
    topOverflow: top.scrollWidth - top.clientWidth,
    columns: getComputedStyle(main).gridTemplateColumns.split(" ").length,
    renderWidth: Number(app.width), renderHeight: Number(app.height),
    mainWidth: main.clientWidth, mainHeight: main.clientHeight, stageWidth: frame.parentElement.clientWidth,
    panelMin: parseFloat(css.getPropertyValue("--m-panel-min")), gap: parseFloat(css.getPropertyValue("--m-gap")),
  };
})()"""

ZOOM_PICK_JS = """((label) => [...document.querySelectorAll("#c-zoom button")]
  .find((b) => b.textContent.trim() === label).click())"""

ZOOM_HAS_200_JS = """[...document.querySelectorAll("#c-zoom button")].some((b) => b.textContent.trim() === "200%")"""

# Scrolls the frame to its far corner: how much of the render that reached, and how big the
# render is painted (the scroll room alone can't show a render drawn at the wrong scale).
ZOOM_REACH_JS = """(() => {
  const frame = document.getElementById("frame"), app = document.getElementById("app");
  frame.scrollTo(1e6, 1e6);
  const paint = app.getBoundingClientRect();
  return { width: frame.clientWidth + frame.scrollLeft, height: frame.clientHeight + frame.scrollTop,
           paintWidth: paint.width, paintHeight: paint.height,
           renderWidth: Number(app.width), renderHeight: Number(app.height) };
})()"""

SCROLL_RESET_JS = """(() => {
  for (let e = document.querySelector(".m-panel"); e; e = e.parentElement) e.scrollTop = 0;
})()"""

# A click that changes the render waits for its load: the next srcdoc change would
# cancel a pending one, and any script inside that render with it. Returns the
# button's label when a choice that should reach the render left it unchanged.
# Size and the corner's Zoom act on the frame, so they never need to. The live DOM counts as well
# as srcdoc: a mock may keep one loaded page and flip attributes on it, to hold its
# scroll position between looks. When the pre-click changed the render's source (a reload it
# doesn't wait for), only srcdoc counts for that click (CLICK_JS).
# Every button and toggle the shell shows, by selector, so a control added later is clicked too.
CONTROLS_JS = """[...document.querySelectorAll("button, summary")].filter((b) => b.getClientRects().length)"""

# Resolves once the list holds more than `seen` errors, or after `late` ms. Polled with timers, so
# the messages that frames from another origin post get delivered.
LATE_ERRORS_JS = """((seen, late) => new Promise((done) => {
  const until = performance.now() + late;
  (function poll() {
    if ((window.__mockErrors || []).length > seen || performance.now() >= until) return done();
    setTimeout(poll, 25);
  })();
}))"""

# The wait on the page as it opens, which no click returns to. Resolves true when the render changed
# its own page meanwhile: one that redraws itself on a timer looks changed at any later read.
OPEN_WAIT_JS = """(async (late) => {
  const live = () => document.getElementById("app").contentDocument?.documentElement.outerHTML;
  const before = live();
  // Only a new error ends it: one from the load would cut short the watch on the render.
  await """ + LATE_ERRORS_JS + """((window.__mockErrors || []).length, late);
  return live() !== before;
})"""

# How many rounds of microtasks a click's change may take and still count as made within it.
MICROTASK_ROUNDS = 20

# Resolves once the render's own page has run its callbacks for the next frame, the ones a click
# queued there included. In each frame the top page's callbacks run first, so a wait on the top
# page's frame alone ends before them. A render page that paints no frame (one gone or still
# loading) ends the wait after 250 ms, well past a frame of a loaded machine.
NEXT_FRAME_JS = """(() => new Promise((done) => {
  setTimeout(done, 250);
  try { document.getElementById("app").contentWindow.requestAnimationFrame(() => done()); }
  catch { requestAnimationFrame(() => done()); }
}))"""

# How many of its frames in a row the render's page must hold still for before a pick or a click is
# done changing it.
STILL_FRAMES = 2

# Resolves once the render's page has held still for STILL_FRAMES of its frames in a row, or after
# `late` ms: a change put off a frame or two, or to a timer that fires within them, has landed by
# then; one put off longer hasn't. A render that redraws itself never holds still, so it is never
# asked to.
STILL_JS = """(async (late) => {
  const live = () => document.getElementById("app").contentDocument?.documentElement?.outerHTML;
  const until = performance.now() + late;
  for (let last = live(), still = 0; still < """ + str(STILL_FRAMES) + """ && performance.now() < until;) {
    await """ + NEXT_FRAME_JS + """();
    const now = live();
    still = now === last ? still + 1 : 0;
    last = now;
  }
})"""

# Picks the button's group's pressed option again and waits for what that redraws. The shell's first
# render() runs before the render's page loads, so a render that writes its state into that page only
# when render() runs has written nothing there yet, and any first click would look like a change.
# Every click starts from a fresh open, where that pick changes no state the shell holds: no group's
# pick toggles, and a question's pick also clears a shown set, which a fresh open never has. A
# question's pick is saved to storage, which every open clears. Errors it raises stay in the list.
# It waits as a click does (CLICK_JS): on a render that redraws itself, only for its microtasks,
# since only a change made within the click counts there. It returns true when the pick reloads the
# render, whose source then depends on more than its state (the time, or whether the shell has
# loaded). It doesn't wait for that load: on a render that changes on every call the click's own
# load replaces it, and CLICK_JS judges the click by the render's source alone.
PRIME_JS = """(async (button, late, redraws) => {
  const app = document.getElementById("app");
  const pressed = button.closest(".m-seg")?.querySelector('[aria-pressed="true"]');
  if (!pressed || pressed === button) return false;
  const before = app.srcdoc;
  pressed.click();
  for (let round = 0; round < """ + str(MICROTASK_ROUNDS) + """; round++) await null;
  if (app.srcdoc !== before) return true;
  if (!redraws) await """ + STILL_JS + """(late);
  return false;
})"""

CLICK_JS = """(async (index, wait, late, redraws) => {
  const app = document.getElementById("app");
  const button = """ + CONTROLS_JS + """[index];
  const group = button.closest(".m-ctl")?.querySelector("span")?.textContent;
  // Only a choice of the render's own is expected to change it: Copy or an info mark never does.
  const expected = !!button.closest(".m-seg") && !button.closest("#c-frame, #c-zoom")
    && button.getAttribute("aria-pressed") !== "true";
  // True when the pre-click changed the render's source, starting a reload it doesn't wait for.
  // The page read before the click is then the old one, so for this click only the source can
  // show its change.
  const reloading = expected && await """ + PRIME_JS + """(button, late, redraws);
  const live = () => app.contentDocument?.documentElement?.outerHTML;
  const where = group || button.closest(".m-box")?.querySelector("h2")?.textContent;
  const label = `${button.textContent.trim()} (${where})`, before = app.srcdoc, liveBefore = live();
  const errorsBefore = (window.__mockErrors || []).length;
  const loaded = new Promise((done) => { app.addEventListener("load", done, { once: true }); setTimeout(done, wait); });
  button.click();
  // The shell's update() runs render() within the click. The awaits let the microtasks the click
  // queued (a promise callback, say) run, and those they queue in turn, while no timer of the
  // render's can: this evaluation is one task, and a timer needs a task of its own.
  for (let round = 0; round < """ + str(MICROTASK_ROUNDS) + """; round++) await null;
  // On a render that doesn't redraw itself, a change counts until its page holds still, so one put
  // off a frame or two, or to a timer that fires within them, counts too. One that redraws itself
  // never holds still, and a later read would see every click as a change, so only a change made by
  // now counts there. One answer serves the late-error wait and the WARN.
  const reloads = app.srcdoc !== before, changedNow = reloads || (!reloading && live() !== liveBefore);
  if (reloads) await loaded;
  else if (!redraws) await """ + STILL_JS + """(late);
  const changed = changedNow || (!redraws && (app.srcdoc !== before || (!reloading && live() !== liveBefore)));
  // A render the click changed, reloaded or updated in place, can still throw after this.
  if (changed) await """ + LATE_ERRORS_JS + """(errorsBefore, late);
  return expected && !changed ? label : null;
})"""

# Round trips through Copy choices and the paste, as a viewer comparing picks does: once for
# each option number k, every question is set to its k-th option and copied, the viewer's own
# picks move one option on, and the text is pasted back as a set and shown. Each question with
# two options or more must then outline exactly its k-th option as the set's pick: a line that
# maps to no question, or to another one, leaves one without. This installs one function per
# step in the page, and round_trip() calls each on its own, so no call waits for more than one
# render load. Returns each question's option count, or null on a page with nothing to copy,
# or from a template before pasted sets.
TRIP_JS = """((wait) => {
  const $ = (id) => document.getElementById(id), app = $("app");
  if (["paste", "paste-name", "paste-add", "paste-note", "compare", "sets", "c-view", "copy"].some((id) => !$(id))
      || !$("copy").getClientRects().length) return null;
  const step = async (act) => {
    const before = app.srcdoc;
    const loaded = new Promise((done) => { app.addEventListener("load", done, { once: true }); setTimeout(done, wait); });
    act();
    await (app.srcdoc === before ? new Promise(requestAnimationFrame) : loaded);
  };
  // Read afresh at each step: a click may redraw the panel.
  const questions = () => [...document.querySelectorAll("#questions .m-box")]
    .map((box) => ({ title: box.querySelector("h2")?.textContent.trim(), options: [...box.querySelectorAll(".m-seg button")] }))
    .filter((q) => q.options.length);
  let text = null, row = null;
  Object.defineProperty(navigator, "clipboard", { configurable: true,
    value: { writeText: (t) => { text = t; return Promise.resolve(); } } });
  window.__mockTrip = {
    pick: async (i, k) => {
      const options = questions()[i]?.options, button = options?.[k % options.length];
      if (button && button.getAttribute("aria-pressed") !== "true") await step(() => button.click());
    },
    copy: () => { text = null; $("copy").click(); return text; },
    add: async (copied) => {
      $("compare").open = true;
      $("paste").value = copied;
      $("paste-name").value = "Round trip";
      await step(() => $("paste-add").click());
      // The last removable row: a shipped set named "Round trip" makes the paste "Round trip 2".
      row = [...$("sets").querySelectorAll(".m-set")]
        .filter((r) => r.querySelector(".m-drop") && r.querySelector("b")?.textContent.startsWith("Round trip")).pop();
      if (!row) return `no set appeared: ${$("paste-note").textContent || "no note"}`;
      const after = row.nextElementSibling;
      return after?.matches(".m-unmatched") ? [...after.querySelectorAll("li")].map((li) => li.textContent).slice(0, 2).join("; ") : "";
    },
    show: async () => {
      const name = row.querySelector("b").textContent;
      const show = [...document.querySelectorAll("#c-view button")].find((b) => b.textContent === name);
      if (!show) return "its Render shows button is missing";
      await step(() => show.click());
      return "";
    },
    wrong: (k) => questions().filter((q) => q.options.length > 1).filter((q) => {
      const outlined = q.options.filter((b) => b.classList.contains("m-theirs"));
      return outlined.length !== 1 || outlined[0] !== q.options[k % q.options.length];
    }).map((q) => q.title),
    remove: async () => {
      const name = row.querySelector("b").textContent;
      await step(() => row.querySelector(".m-drop").click());
      return ![...$("sets").querySelectorAll(".m-set b")].some((b) => b.textContent === name);
    },
  };
  return questions().map((q) => q.options.length);
})"""


class BrowserError(Exception):
    """The browser could not start, or a command to it failed."""


class NoAnswer(BrowserError):
    """A command timed out: a live browser whose page is stuck."""


class Crashed(BrowserError):
    """The browser or the tab's render process died, which says nothing about the page.
    A dead render process's commands would only time out, which reads as a stuck page."""


class NoBrowser(BrowserError):
    """No usable browser binary."""


def find_browser() -> str:
    """Path of a chrome-headless-shell. Full Chrome aborts in the Claude Code
    sandbox, so it is never a fallback; MOCK_CHROME can still name one."""
    configured = os.environ.get("MOCK_CHROME")
    if configured:
        if os.access(configured, os.X_OK) and os.path.isfile(configured):
            return configured
        raise NoBrowser(f"MOCK_CHROME={configured} is not an executable file. {INSTALL_HINT}")

    def version(path: str) -> tuple[int, ...]:
        return tuple(int(n) for n in re.findall(r"\d+", pathlib.Path(path).parents[1].name))

    for pattern in CACHE_GLOBS:
        builds = sorted(glob.glob(os.path.expanduser(pattern)), key=version, reverse=True)
        if builds:
            return builds[0]
    on_path = shutil.which("chrome-headless-shell")
    if on_path:
        return on_path
    raise NoBrowser(f"no chrome-headless-shell found. {INSTALL_HINT}")


class Browser:
    """One headless browser over --remote-debugging-pipe: fd 3 takes commands,
    fd 4 returns responses and events, each a JSON message ending in NUL."""

    def __init__(self, binary: str):
        self.profile = tempfile.mkdtemp(prefix="mock-layout-")
        self._log = open(os.path.join(self.profile, "stderr.log"), "wb")
        cmd_r, self._cmd_w = os.pipe()
        self._out_r, out_w = os.pipe()

        def wire():
            # Lift both ends above 3/4 first, so placing one cannot clobber the
            # other, then dup2 onto the numbers Chrome reads. pass_fds must name
            # 3 and 4 themselves: naming the original numbers lets the child
            # close 3 and 4 before exec, and the session hangs.
            a = fcntl.fcntl(cmd_r, fcntl.F_DUPFD, 10)
            b = fcntl.fcntl(out_w, fcntl.F_DUPFD, 10)
            os.dup2(a, 3)
            os.dup2(b, 4)

        # No --hide-scrollbars: a scrollbar's width is part of the layout under test.
        args = [binary, "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
                "--no-first-run", "--no-default-browser-check",
                f"--user-data-dir={self.profile}", "--remote-debugging-pipe"]
        if "headless-shell" not in pathlib.Path(binary).name:
            args.insert(1, "--headless=new")
        try:
            self.proc = subprocess.Popen(args, preexec_fn=wire, pass_fds=(3, 4),
                                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=self._log)
        except OSError as exc:
            self._close_fds(cmd_r, out_w, self._cmd_w, self._out_r)
            self._remove_profile()
            raise BrowserError(f"cannot start {binary}: {exc}") from None
        self._close_fds(cmd_r, out_w)   # the child's ends; ours stay open
        self._buf = b""
        self._ids = itertools.count(1)

    @staticmethod
    def _close_fds(*fds):
        for fd in fds:
            try:
                os.close(fd)
            except OSError:
                pass

    def _remove_profile(self):
        self._log.close()
        shutil.rmtree(self.profile, ignore_errors=True)

    def dead(self) -> bool:
        try:
            self.proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            return False
        return True

    def _died(self, what: str, kind: type = BrowserError) -> BrowserError:
        self._log.flush()
        text = pathlib.Path(self.profile, "stderr.log").read_text(errors="replace")
        tail = "\n".join(text.strip().splitlines()[-5:])
        return kind(what + (f":\n{tail}" if tail else ""))

    def _message(self, deadline: float) -> dict:
        while b"\0" not in self._buf:
            left = deadline - time.monotonic()
            if left <= 0:
                raise self._died("the browser stopped answering", NoAnswer)
            ready, _, _ = select.select([self._out_r], [], [], left)
            if not ready:
                continue
            chunk = os.read(self._out_r, 1 << 20)
            if not chunk:
                raise self._died("the browser exited", Crashed)
            self._buf += chunk
        raw, self._buf = self._buf.split(b"\0", 1)
        return json.loads(raw)

    def send(self, method: str, params: dict | None = None, session: str | None = None) -> int:
        """Send one command without waiting: call() drops its reply with the other events."""
        mid = next(self._ids)
        msg = {"id": mid, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        data = json.dumps(msg).encode() + b"\0"
        try:
            while data:
                data = data[os.write(self._cmd_w, data):]
        except BrokenPipeError:
            raise self._died("the browser exited", Crashed) from None
        return mid

    def attached(self, params: dict):
        """A frame in a process of its own (one from another origin) waits here before any
        script: it gets ERRORS_JS, the same for the frames it opens, and then runs. Page.enable
        comes first: without it the script never runs in that frame (probed, 2026-12-19). A
        reply that fails, for a frame gone since, is dropped like any other."""
        session = params["sessionId"]
        if params["targetInfo"].get("type") == "iframe":
            self.send("Page.enable", session=session)
            self.send("Page.addScriptToEvaluateOnNewDocument", {"source": ERRORS_JS}, session)
            self.send("Target.setAutoAttach", AUTO_ATTACH, session)
        if params.get("waitingForDebugger"):
            self.send("Runtime.runIfWaitingForDebugger", session=session)

    def call(self,
        method: str,
        params: dict | None = None,
        session: str | None = None,
        timeout: float = 30.0,
    ) -> dict:
        """Send one command and wait for its reply. Events are dropped, except that a new
        frame target is set up as it attaches."""
        mid = self.send(method, params, session)
        deadline = time.monotonic() + timeout
        while True:
            reply = self._message(deadline)
            if reply.get("method") == "Inspector.targetCrashed":
                raise Crashed("the page's render process crashed")
            if reply.get("method") == "Target.attachedToTarget":
                self.attached(reply["params"])
            if reply.get("id") != mid:
                continue                 # an event, or a reply nobody waits for
            if "error" in reply:
                raise BrowserError(f"{method}: {reply['error'].get('message', reply['error'])}")
            return reply.get("result", {})

    def close(self):
        try:
            self.call("Browser.close", timeout=5)
        except BrowserError:
            pass
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            # Only the process this run started, by its own handle. Other
            # sessions on the machine run Chrome too.
            self.proc.kill()
            self.proc.wait()
        self._close_fds(self._cmd_w, self._out_r)
        self._remove_profile()


class Page:
    """A tab attached in flat mode; page commands carry its sessionId. Each page it opens
    starts on empty localStorage unless keep_storage is set; a render's srcdoc load inside
    the page leaves it alone. The clearing runs so early that Chromium may cut the tab off
    from storage (mock.html's start() says why), which the check never notices: it wants the
    defaults. A tab whose saved picks matter takes keep_storage and a browser context, whose
    storage starts empty and is shared only with the context's other tabs."""

    def __init__(self, browser: Browser, keep_storage: bool = False, context: str | None = None):
        self.browser = browser
        self.context = context
        where = {"browserContextId": context} if context else {}
        self.target = browser.call("Target.createTarget", {"url": "about:blank", **where})["targetId"]
        self.session = browser.call("Target.attachToTarget",
                                    {"targetId": self.target, "flatten": True})["sessionId"]
        self.call("Page.enable")
        self.call("Inspector.enable")
        self.call("Page.addScriptToEvaluateOnNewDocument", {"source": ERRORS_JS})
        self.call("Target.setAutoAttach", AUTO_ATTACH)
        if not keep_storage:
            self.call("Page.addScriptToEvaluateOnNewDocument", {"source": CLEAR_STORAGE_JS})

    def call(self, method: str, params: dict | None = None) -> dict:
        return self.browser.call(method, params, self.session)

    def evaluate(self, expression: str):
        result = self.call("Runtime.evaluate", {"expression": expression, "awaitPromise": True,
                                                "returnByValue": True})
        if "exceptionDetails" in result:
            details = result["exceptionDetails"]
            raise BrowserError(details.get("exception", {}).get("description") or details.get("text"))
        return result["result"].get("value")

    def set_viewport(self, width: int, height: int):
        self.call("Emulation.setDeviceMetricsOverride",
                  {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False})

    def load(self, url: str, width: int, height: int):
        """Navigate at this viewport and wait for the load event's state and the first render."""
        self.set_viewport(width, height)
        self.call("Page.navigate", {"url": url})
        deadline = time.monotonic() + 15
        while not self.evaluate(LOADED_JS):
            if time.monotonic() > deadline:
                raise BrowserError(f"{url} did not finish loading")
            time.sleep(0.01)

    def settle(self, width: int, height: int) -> bool:
        return self.evaluate(f"{SETTLE_JS}({width}, {height})")

    def open(self, url: str, width: int, height: int) -> bool:
        self.load(url, width, height)
        return self.settle(width, height)

    def resize(self, width: int, height: int) -> bool:
        self.set_viewport(width, height)
        return self.settle(width, height)

    def wheel(self, x: float, y: float):
        """A real wheel gesture: it scrolls whatever a user's wheel would, so a
        scroller that isn't the panel can't hide from the check."""
        self.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
        self.call("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": x, "y": y,
                                               "deltaX": 0, "deltaY": WHEEL_DELTA})
        self.evaluate(SCROLL_SETTLED_JS)

    def close(self):
        self.browser.call("Target.closeTarget", {"targetId": self.target})


class Report:
    """Prints each assertion as it runs and keeps the tally."""

    def __init__(self):
        self.total = self.failed = 0

    def check(self, scope: str, kind: str, passed: bool, got: str):
        self.total += 1
        self.failed += not passed
        print(f"{'ok  ' if passed else 'FAIL'} {scope}: {kind}: {got}", flush=True)


def near(value: float, target: float) -> bool:
    return abs(value - target) <= TOLERANCE


def check_width_fill(report: Report, scope: str, m: dict):
    frame, panel = m["frame"], m["panel"]
    gap = panel["left"] - frame["right"]
    right_edge = m["windowWidth"] - panel["right"]
    report.check(scope, "width fill",
                 near(frame["left"], EDGE) and near(right_edge, EDGE) and near(gap, GAP),
                 f"left {frame['left']:.1f}, gap {gap:.1f}, right {right_edge:.1f}")


def check_render_on_screen(report: Report, scope: str, m: dict):
    render = m["render"]
    on_screen = (render["left"] >= 0 and render["top"] >= 0 and render["right"] <= m["windowWidth"]
                 and render["bottom"] <= m["windowHeight"])
    scrolls = m["frameScrollX"] > TOLERANCE or m["frameScrollY"] > TOLERANCE
    report.check(scope, "render on screen", on_screen and not scrolls,
                 f"right {render['right']:.1f} of {m['windowWidth']}, "
                 f"bottom {render['bottom']:.1f} of {m['windowHeight']}, "
                 f"frame overflow {m['frameScrollX']} x {m['frameScrollY']}")


def check_fit(report: Report, scope: str, m: dict, wide: bool):
    """Worked out here from the page's room, not read from its script. The panel's
    1fr takes up any slack, so width fill alone can't see a render left too small."""
    room_width = m["mainWidth"] - m["panelMin"] - m["gap"] if wide else m["stageWidth"]
    room_height = m["mainHeight"] if wide else float("inf")
    width, height = m["renderWidth"], m["renderHeight"]
    if not width or not height:
        report.check(scope, "render fit", False, "the render has no size, so render() never finished")
        return
    want = width * min(1, room_width / width, room_height / height)
    got = m["render"]["right"] - m["render"]["left"]
    # The frame clips what it can't hold without adding any scrollable overflow.
    clipped = max(m["render"]["right"] - m["frame"]["right"], m["render"]["bottom"] - m["frame"]["bottom"])
    report.check(scope, "render fit", abs(got - want) <= FIT_TOLERANCE and clipped <= FIT_TOLERANCE,
                 f"{got:.1f} px wide, room for {want:.1f}, {max(clipped, 0):.1f} px clipped")


def error_list(errors: list[str]) -> str:
    """The first two errors, and how many more there were."""
    if not errors:
        return "none"
    more = f"; and {len(errors) - 2} more" if len(errors) > 2 else ""
    return "; ".join(error or "an error with no message" for error in errors[:2]) + more


def check_errors(report: Report, tab: Page, scope: str):
    errors = tab.evaluate(READ_ERRORS_JS)
    report.check(scope, "no script errors", not errors, error_list(errors))


def check_page_scrolls(report: Report, tab: Page, scope: str, m: dict):
    """A real wheel in the side gutter, off the render and the questions."""
    if m["pageHeight"] <= m["windowHeight"]:
        report.check(scope, "page scrolls", True, "fits, nothing to scroll")
        return
    tab.wheel(EDGE / 4, m["windowHeight"] / 2)
    moved = tab.evaluate("scrollY")
    tab.evaluate(SCROLL_RESET_JS)
    report.check(scope, "page scrolls", moved > 0, f"scrolled {moved:.0f} of {m['pageHeight'] - m['windowHeight']} px")


def check_scrolling(report: Report, tab: Page, scope: str, m: dict):
    """Wheel over the questions, then compare. An overflowing panel must scroll
    and the render must hold still whatever moved."""
    panel = m["panel"]
    tab.wheel((panel["left"] + panel["right"]) / 2,
              (max(panel["top"], 0) + min(panel["bottom"], m["windowHeight"])) / 2)
    after = tab.evaluate(MEASURE_JS)
    tab.evaluate(SCROLL_RESET_JS)
    moved = after["panelScrollTop"]
    if m["panelOverflow"] > 0:
        report.check(scope, "questions scroll", moved > 0,
                     f"scrolled {moved:.0f} of {m['panelOverflow']} px overflow")
    else:
        report.check(scope, "questions scroll", True, "no overflow, nothing to scroll")
    shift = max(abs(after["render"][side] - m["render"][side]) for side in ("left", "top", "right", "bottom"))
    report.check(scope, "render stays", shift <= TOLERANCE, f"moved {shift:.1f} px")


def check_settled(report: Report, scope: str, settled: bool):
    """A frame that never holds a size is a failure of its own. The assertions
    still measure it, so the report says what the page did."""
    if not settled:
        report.check(scope, "page settles", False, "the frame never held a size within 2 s")


def check_wide(report: Report, tab: Page, scope: str):
    m = tab.evaluate(MEASURE_JS)
    check_width_fill(report, scope, m)
    check_render_on_screen(report, scope, m)
    check_fit(report, scope, m, wide=True)
    check_errors(report, tab, scope)
    report.check(scope, "no page scroll", m["pageHeight"] <= m["windowHeight"],
                 f"page {m['pageHeight']} of {m['windowHeight']}")
    report.check(scope, "top row", m["top"]["height"] <= TOP_ROW_MAX and m["topOverflow"] <= 0,
                 f"{m['top']['height']:.0f} px high, {m['topOverflow']} px over")
    check_scrolling(report, tab, scope, m)


def check_stacked(report: Report, tab: Page, scope: str):
    m = tab.evaluate(MEASURE_JS)
    report.check(scope, "one column", m["columns"] == 1, f"{m['columns']} columns")
    report.check(scope, "no sideways scroll", m["pageWidth"] <= m["clientWidth"],
                 f"page {m['pageWidth']} of {m['clientWidth']}")
    frame, render = m["frame"], m["render"]
    limit = m["clientWidth"] - EDGE + TOLERANCE
    report.check(scope, "render in width",
                 frame["left"] >= EDGE - TOLERANCE and frame["right"] <= limit and render["right"] <= limit,
                 f"{frame['left']:.1f} to {frame['right']:.1f} of {m['clientWidth']}")
    check_fit(report, scope, m, wide=False)
    check_errors(report, tab, scope)
    check_page_scrolls(report, tab, scope, m)


def for_each_frame(report: Report, browser: Browser, url: str, mode: str, size: tuple[int, int], check):
    """Open the page at one viewport and run `check` for every button in #c-frame."""
    width, height = size
    tab = Page(browser)
    tab.load(url, width, height)
    labels = tab.evaluate('[...document.querySelectorAll("#c-frame button")].map((b) => b.textContent.trim())')
    for index, label in enumerate(labels):
        tab.evaluate(f'document.querySelectorAll("#c-frame button")[{index}].click()')
        scope = f"{mode} {width}x{height} {label}"
        check_settled(report, scope, tab.settle(width, height))
        check(report, tab, scope)
    tab.close()


def check_resize(report: Report, browser: Browser, url: str):
    """Shrink, then grow back, with no reload: the render refits both ways."""
    tab = Page(browser)
    tab.open(url, *RESIZE_FROM)
    for start, end in ((RESIZE_FROM, RESIZE_TO), (RESIZE_TO, RESIZE_FROM)):
        scope = "resize {}x{} to {}x{}".format(*start, *end)
        check_settled(report, scope, tab.resize(*end))
        m = tab.evaluate(MEASURE_JS)
        check_render_on_screen(report, scope, m)
        check_width_fill(report, scope, m)
        check_fit(report, scope, m, wide=True)
    tab.close()


def check_zoom(report: Report, browser: Browser, url: str):
    """At 100% the render may pass the room it has, so all of it must be reachable,
    and at 200% the frame must reach twice the render's extents. Tries the scroll,
    since the sizes alone can't show a frame that clips."""
    tab = Page(browser)
    tab.open(url, *ZOOM_SIZE)
    labels = tab.evaluate('[...document.querySelectorAll("#c-frame button")].map((b) => b.textContent.trim())')
    for index, label in enumerate(labels):
        scope = "zoom {}x{} {}".format(*ZOOM_SIZE, label)
        tab.open(url, *ZOOM_SIZE)
        tab.evaluate(f'document.querySelectorAll("#c-frame button")[{index}].click()')
        tab.evaluate(f"{ZOOM_PICK_JS}('100%')")
        check_settled(report, scope, tab.settle(*ZOOM_SIZE))
        reach = tab.evaluate(ZOOM_REACH_JS)
        report.check(scope, "zoom 100% scrolls",
                     reach["width"] >= reach["renderWidth"] - TOLERANCE
                     and reach["height"] >= reach["renderHeight"] - TOLERANCE,
                     f"reaches {reach['width']:.0f} x {reach['height']:.0f} "
                     f"of {reach['renderWidth']} x {reach['renderHeight']}")
        # A mock from the template before the corner zoom has only Fit and 100%.
        if not tab.evaluate(ZOOM_HAS_200_JS):
            continue
        tab.evaluate(f"{ZOOM_PICK_JS}('200%')")
        check_settled(report, scope, tab.settle(*ZOOM_SIZE))
        reach = tab.evaluate(ZOOM_REACH_JS)
        report.check(scope, "zoom 200% reaches 2x",
                     min(reach["width"], reach["paintWidth"]) >= 2 * reach["renderWidth"] - TOLERANCE
                     and min(reach["height"], reach["paintHeight"]) >= 2 * reach["renderHeight"] - TOLERANCE,
                     f"reaches {reach['width']:.0f} x {reach['height']:.0f}, "
                     f"painted {reach['paintWidth']:.0f} x {reach['paintHeight']:.0f}, "
                     f"of {2 * reach['renderWidth']} x {2 * reach['renderHeight']}")
    tab.close()


def round_trip(tab: Page, counts: list[int]) -> dict:
    """Drives the steps TRIP_JS installed, one browser call each, for every option number.
    A script error during it stops it with "stopped", naming the step: the controls' own
    error line already fails the page, so the round trip adds no FAIL of its own."""
    before = len(tab.evaluate(READ_ERRORS_JS))

    def stopped(doing: str) -> dict | None:
        errors = tab.evaluate(READ_ERRORS_JS)
        if len(errors) > before:
            return {"stopped": f"a script error stopped it while {doing}: {errors[before]}"}
        return None

    def at(k: int, problem: str) -> dict:
        return {"problem": f"option {k + 1} of each question, pasted back: {problem}"}

    lines = 0
    for k in range(max(counts, default=0)):
        for i in range(len(counts)):
            tab.evaluate(f"__mockTrip.pick({i}, {k})")
        if stop := stopped(f"putting every question on option {k + 1}"):
            return stop
        text = tab.evaluate("__mockTrip.copy()")
        if stop := stopped("copying the choices"):
            return stop
        if not isinstance(text, str):
            return {"problem": "Copy choices wrote nothing"}
        lines += text.count("\n")
        for i in range(len(counts)):
            tab.evaluate(f"__mockTrip.pick({i}, {k + 1})")
        if stop := stopped("moving your own picks one option on"):
            return stop
        problem = tab.evaluate(f"__mockTrip.add({json.dumps(text)})")
        if stop := stopped("pasting them back"):
            return stop
        if problem.startswith("no set appeared"):
            return {"problem": problem}
        if not problem:
            problem = tab.evaluate("__mockTrip.show()")
            if stop := stopped("showing the pasted set"):
                return stop
        wrong = tab.evaluate(f"__mockTrip.wrong({k})")
        removed = tab.evaluate("__mockTrip.remove()")
        if stop := stopped("removing the pasted set"):
            return stop
        if problem or wrong:
            return at(k, problem or "; ".join(f'"{title}" doesn\'t show the pasted pick' for title in wrong[:2]))
        if not removed:
            return {"problem": "a pasted set could not be removed"}
    return {"problem": "", "lines": lines, "trips": max(counts, default=0)}


def check_controls(report: Report, browser: Browser, url: str):
    """Click each button the shell shows on a fresh page, so each option runs from the
    defaults a viewer opens on, not after every earlier click. render() runs per click,
    so a throw on one option shows only here. Then the round trips through Copy and the
    paste (TRIP_JS). The page as it opens gets the late-error wait first: no click returns
    to its defaults, and the sizes' own checks can reload its render before a late throw.
    That wait also shows whether the render redraws itself, which decides what a click
    counts as a change (CLICK_JS), both for its late-error wait and for its WARN."""
    tab = Page(browser)
    tab.open(url, *CONTROLS_SIZE)
    count = tab.evaluate(f"{CONTROLS_JS}.length")
    redraws = tab.evaluate(f"{OPEN_WAIT_JS}({LATE_ERRORS_MS})")
    errors, unchanged = tab.evaluate(READ_ERRORS_JS), []
    for index in range(count):
        tab.open(url, *CONTROLS_SIZE)
        unchanged.append(tab.evaluate(f"{CLICK_JS}({index}, {LOAD_WAIT_MS}, {LATE_ERRORS_MS}, {json.dumps(redraws)})"))
        errors += tab.evaluate(READ_ERRORS_JS)
    tab.open(url, *CONTROLS_SIZE)
    counts = tab.evaluate(f"{TRIP_JS}({LOAD_WAIT_MS})")
    trip = None if counts is None else round_trip(tab, counts)
    errors += tab.evaluate(READ_ERRORS_JS)
    tab.close()
    scope = "controls {}x{}, {} buttons".format(*CONTROLS_SIZE, count)
    report.check(scope, "no script errors", not errors, error_list(errors))
    scope = "round trip {}x{}".format(*CONTROLS_SIZE)
    if trip and "stopped" in trip:
        print(f"SKIP {scope}: {trip['stopped']}; the controls' error line above fails the page for it", flush=True)
    elif trip is not None:
        report.check(scope, "choices round trip", not trip["problem"],
                     trip["problem"] or f"{trip['trips']} round trips, {trip['lines']} lines pasted back, every one matched")
    own_page = ("; this render changed its own page as it opened, so a change put off to a timer, a "
                "message or the next frame doesn't count") if redraws else ""
    for label in filter(None, unchanged):
        print(f"WARN controls: {label} changed nothing in the render; fine if it only shows beside another "
              f"option or on another screen{own_page}")


def template_id() -> str | None:
    """The MOCK_ID the shipped template carries, or None when it can't be read."""
    try:
        match = TEMPLATE_ID.search(TEMPLATE_PAGE.read_text(encoding="utf-8"))
    except OSError:
        return None
    return match and match.group(1)


def preflight(browser: Browser, url: str) -> tuple[list[str], list[str], str | None]:
    """The hooks the page lacks, any script error, which is usually why, and its MOCK_ID."""
    tab = Page(browser)
    tab.load(url, *WIDE[0])
    missing = tab.evaluate(f"{json.dumps(HOOKS)}.filter((s) => !document.querySelector(s))")
    missing += tab.evaluate(f"""{json.dumps(CSS_VARIABLES)}.filter((v) =>
      !/^\\s*[\\d.]+px\\s*$/.test(getComputedStyle(document.documentElement).getPropertyValue(v)))""")
    errors = tab.evaluate(READ_ERRORS_JS)
    mock_id = tab.evaluate(MOCK_ID_JS)
    tab.close()
    return missing, errors, mock_id


def run(browser: Browser, url: str, shared_id: str | None = None) -> int:
    """shared_id: the template's MOCK_ID when the page is a copy of it, not the template itself."""
    missing, errors, mock_id = preflight(browser, url)
    if missing:
        print(f"the page lacks required hooks or a plain px value: {', '.join(missing)}", file=sys.stderr)
        for error in errors:
            print(f"its script failed: {error}", file=sys.stderr)
        return 2
    if shared_id and mock_id == shared_id:
        print(f'WARN MOCK_ID is the template\'s own "{shared_id}": give this mock a name no other mock '
              "uses, or its saved picks mix with theirs")
    report = Report()
    for size in WIDE:
        for_each_frame(report, browser, url, "wide", size, check_wide)
    check_resize(report, browser, url)
    check_zoom(report, browser, url)
    check_controls(report, browser, url)
    for size in STACKED:
        for_each_frame(report, browser, url, "stacked", size, check_stacked)
    if report.failed:
        print(f"{report.failed} of {report.total} assertions FAILED")
        return 1
    print("LAYOUT_OK")
    return 0


def verdict(browser: Browser, exc: BrowserError) -> int:
    """Whose fault a run that stopped early was: the last line says, and so does the exit."""
    if isinstance(exc, Crashed) or browser.dead():
        print(exc, file=sys.stderr)
        print("the browser died during the check, so this says nothing about the page: run it again; "
              "if it repeats, look for runaway memory in the render", file=sys.stderr)
        return 2
    if isinstance(exc, NoAnswer):
        print("FAIL the page stopped responding: look for a loop in render() or the render's own script")
    else:
        print(f"FAIL the page broke the check: {str(exc).splitlines()[0]}")
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Prove a mock page holds the one-screen layout.")
    parser.add_argument("page", type=pathlib.Path)
    page = parser.parse_args().page
    if not page.is_file():
        print(f"no such page: {page}", file=sys.stderr)
        return 2
    if page.suffix.lower() not in (".html", ".htm"):
        print(f"not an HTML page: {page}", file=sys.stderr)
        return 2
    browser = None
    try:
        browser = Browser(find_browser())
        browser.call("Browser.getVersion")   # Popen succeeding proves nothing: this answer does
    except BrowserError as exc:
        print(exc, file=sys.stderr)
        if browser:
            browser.close()
        if not isinstance(exc, NoBrowser):
            print(INSTALL_HINT, file=sys.stderr)
        return 2
    try:
        shared_id = None if page.resolve() == TEMPLATE_PAGE else template_id()
        return run(browser, page.resolve().as_uri(), shared_id)
    except BrowserError as exc:
        return verdict(browser, exc)
    finally:
        browser.close()


if __name__ == "__main__":
    sys.exit(main())
