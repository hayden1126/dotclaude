"""The big window's life: a tmux popup as big as the tab, which the Tray's pane opens (traypane.Pane) and
traywindow.py draws. It reads and writes the store as the pane does, so closing it loses nothing.

The focus is on the Tray's pane for as long as it is open. A popup hears every key itself, but what he
presses a moment too late goes to the pane under it, and in Claude's three quick Ctrl-C quit it. So the
window gives the focus to Claude only when he closes it by other means than Ctrl-C, as its last act."""
import contextlib
import math
import time

import trayback
import traystore
import trayterm
import traywindow
from traylife import PANE_ID, Program, TmuxFailed, TmuxSlow, settings, tmux
from traypane import AGAIN, DOING, NO_TMUX, UP, Layers

BEHIND = 2.0  # seconds between pictures of the tab behind it
READING = 1.0  # seconds it takes him at least to see that closing would lose words
PANES = "#{pane_id} #{pane_left} #{pane_top} #{pane_width} #{pane_height} #{pane_active} #{window_zoomed_flag}"


def picture_of(me: str, client: str, columns: int, lines: int) -> trayback.Picture:
    """The tab as it is now, under the popup. Raises TmuxFailed."""
    status, place, *rows = tmux(
        "display-message", "-p", "-c", client, "-t", me,
        "\n".join(["#{status}", "#{status-position}", *(f"#{{E:status-format[{n}]}}" for n in range(5))])).split("\n")
    count = int(status) if status.isdigit() else int(status == "on")
    bar = [trayback.bar_row(row, columns) for row in rows[:count]]
    panes = [pane.split() for pane in tmux("list-panes", "-t", me, "-F", PANES).splitlines()]
    shown = [(pane, *map(int, sizes)) for pane, *sizes, active, zoomed in panes if zoomed == "0" or active == "1"]
    captures = [word for pane, *_ in shown for word in ("capture-pane", "-e", "-p", "-t", pane, ";")]
    text, out = tmux(*captures[:-1]).split("\n"), []
    for _, left, top, width, height in shown:
        out.append(trayback.Pane(left, top, width, trayback.captured("\n".join(text[:height]))))
        del text[:height]
    return trayback.Picture(columns, lines, bar, out, place != "bottom")


def size_of(client: str) -> tuple[int, int]:
    """His terminal's. Not by display-message -c, which gives the size of the client that was used last,
    also on a different session. Raises TmuxFailed, or ValueError when it is gone."""
    sizes = dict(row.split(" ", 1)[::-1] for row in tmux(
        "list-clients", "-F", "#{client_width}x#{client_height} #{client_name}").splitlines())
    wide, high = sizes.get(client, "").split("x")
    return int(wide), int(high)


class Window(Program):
    def __init__(self, d, at: traystore.At, me: str, claude: str, client: str, screen: trayterm.Screen,
        layers: Layers,
    ):
        view = traywindow.WindowView(settings(), bool(layers.is_whole), layers.guide or None)
        if layers.step:
            view.steps[layers.guide] = layers.step
        super().__init__(d, at, me, screen, view)
        self.claude, self.client = claude, client
        self.resumes = layers.field, DOING[layers.doing], layers.at, layers.rev
        self.picture: trayback.Picture | None = None
        self.read_at = self.pictured = float("-inf")
        self.closed_by: str | None = None  # what he closed it with: "ctrl-c", or anything else
        # When what it last said of words that closing would lose came on the screen: math.inf until it does
        self.warned: float | None = None

    def look_now(self) -> str | None:
        if self.closed_by:
            return "closed"
        if not self.switch.on():
            return "switched off"
        is_due = traystore.now() - self.read_at >= traystore.BEAT
        self.read_store(is_due)
        if is_due:
            self.read_at = traystore.now()
        if not self.view.unsaved():
            self.warned = None
        if self.is_tray_gone():
            return "its Tray is gone"
        self.look_at_files(time.monotonic())
        columns, lines = self.screen.size()
        with contextlib.suppress(TmuxFailed, ValueError):
            wide, high = size_of(self.client)
            if (wide > columns or high > lines) and not self.view.unsaved():
                self.open_again()
                return "the terminal has grown"
        if time.monotonic() - self.pictured >= BEHIND:
            self.pictured = time.monotonic()
            with contextlib.suppress(TmuxFailed, ValueError):
                self.picture = picture_of(self.me, self.client, columns, lines)
        return None

    def is_tray_gone(self) -> bool:
        """Closed, or a newer one took over. One that has said nothing for a while is there as long as its
        pane is: a store that is locked keeps it from saying so."""
        with self.trouble():
            if tray := traystore.pane_row(self.d, self.at.scope):
                return not tray["id"].startswith(f"{traystore.pane_here(self.me)} ")
        try:
            return tmux("display-message", "-p", "-t", self.me, "#{pane_id}").strip() != self.me
        except TmuxFailed as e:
            return not isinstance(e, TmuxSlow)

    def open_again(self) -> None:
        """Asks the Tray for a new window, at the same place in it."""
        view, guide = self.view, self.view.guide or 0
        field = view.typing_on() or 0
        writing = (field, DOING.index(view.doing), view.at, view.rev) if field else ()
        layers = Layers(int(view.is_whole), guide, view.steps.get(guide, 0), *writing)
        tmux("set-option", "-p", "-t", self.me, AGAIN, " ".join(map(str, layers)))

    def resized(self) -> None:
        self.pictured = float("-inf")
        super().resized()

    def draw(self) -> None:
        size = self.screen.size()
        if self.board and self.resumes[0]:
            self.view.board = self.board
            self.view.resume(*self.resumes)
            self.resumes = (0,)
        self.screen.draw(self.view.draw(self.board, self.picture or trayback.Picture(*size, [], []), *size))
        if self.warned == math.inf:
            self.warned = time.monotonic()

    def do_shut(self, by: str) -> None:
        """Closing it a second time loses what the store didn't take, but not before he can have read that: a
        double click, or Ctrl-C pressed three times, only says it again. A locked store takes its time to say
        no, so what counts is when he closed it. Words that may not be kept are said first too."""
        start = time.monotonic()
        if not all([self.do_draft(*words) for words in self.view.unsaved()]):
            return
        if self.view.unsaved() and (self.warned is None or start - self.warned < READING):
            self.warned = math.inf
            return self.view.say("The store doesn't answer, so your last words aren't saved. Close again to lose them.")
        self.closed_by = by

    def give_focus(self) -> None:
        """Its last act. After Ctrl-C the focus is on the Tray, which does nothing on that key, and a zoom
        ends, so that he sees where he is."""
        with contextlib.suppress(TmuxFailed):
            # He may have moved it meanwhile, on a different terminal.
            tmux("select-pane", "-Z", "-t", self.me if self.closed_by == "ctrl-c" else self.claude)
            is_zoomed = lambda: tmux("display-message", "-p", "-t", self.me, "#{window_zoomed_flag}").strip() == "1"
            if self.closed_by == "ctrl-c" and is_zoomed():
                tmux("resize-pane", "-Z", "-t", self.me)


def draw_window(at_text: str, me: str, claude: str, client: str, layers: Layers) -> int:
    """What runs in the popup."""
    if not (traystore.pane_here(me) and PANE_ID.fullmatch(me) and PANE_ID.fullmatch(claude)):
        return NO_TMUX
    at = traystore.At.read(at_text)
    with contextlib.closing(traystore.connect(traystore.store_path())) as d, trayterm.Screen() as screen:
        window = Window(d, at, me, claude, client, screen, layers)
        with contextlib.suppress(TmuxFailed):
            tmux("set-option", "-p", "-t", me, AGAIN, UP)
        why = window.run()
        if why in ("closed", "switched off", "its Tray is gone"):
            with contextlib.suppress(TmuxFailed):
                tmux("set-option", "-p", "-u", "-t", me, AGAIN)
        if why == "closed":
            window.give_focus()
    return 0
