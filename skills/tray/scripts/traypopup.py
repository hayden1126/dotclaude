"""The big window's life: a tmux popup as big as the tab, which the Tray's pane opens (traypane.Pane) and
traywindow.py draws. It reads and writes the store as the pane does, so closing it loses nothing.

The focus is on the Tray's pane for as long as it is open. A popup hears every key itself, but what he
presses a moment too late goes to the pane under it, and in Claude's three quick Ctrl-C quit it. So the
window gives the focus to Claude only when he closes it by other means than Ctrl-C, as its last act."""
import contextlib
import time

import trayback
import traystore
import trayterm
import traywindow
from traylife import PANE_ID, Program, TmuxFailed, settings, tmux
from traypane import AGAIN, NO_TMUX, Layers

BEHIND = 2.0  # seconds between pictures of the tab behind it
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
        self.picture: trayback.Picture | None = None
        self.read_at = self.pictured = float("-inf")
        self.closed_by: str | None = None  # what he closed it with: "ctrl-c", or anything else

    def look_now(self) -> str | None:
        if self.closed_by:
            return "closed"
        if not self.switch.on():
            return "switched off"
        is_due = traystore.now() - self.read_at >= traystore.BEAT
        self.read_store(is_due)
        if is_due:
            self.read_at = traystore.now()
        with self.trouble():
            tray = traystore.pane_row(self.d, self.at.scope)
            if not tray or not tray["id"].startswith(f"{traystore.pane_here(self.me)} "):
                return "its Tray is gone"
        self.look_at_files(time.monotonic())
        columns, lines = self.screen.size()
        with contextlib.suppress(TmuxFailed, ValueError):
            wide, high = size_of(self.client)
            if wide > columns or high > lines:
                self.open_again()
                return "the terminal has grown"
        if time.monotonic() - self.pictured >= BEHIND:
            self.pictured = time.monotonic()
            with contextlib.suppress(TmuxFailed, ValueError):
                self.picture = picture_of(self.me, self.client, columns, lines)
        return None

    def open_again(self) -> None:
        """Asks the Tray for a new window, at the same place in it."""
        guide = self.view.guide or 0
        layers = Layers(int(self.view.is_whole), guide, self.view.steps.get(guide, 0))
        tmux("set-option", "-p", "-t", self.me, AGAIN, " ".join(map(str, layers)))

    def resized(self) -> None:
        self.pictured = float("-inf")
        super().resized()

    def draw(self) -> None:
        size = self.screen.size()
        if self.board:
            self.screen.draw(self.view.draw(self.board, self.picture or trayback.Picture(*size, [], []), *size))

    def do_shut(self, by: str) -> None:
        self.closed_by = by

    def give_focus(self) -> None:
        """Its last act. After Ctrl-C the focus stays on the Tray, which does nothing on that key, and a zoom
        ends, so that he sees where he is."""
        with contextlib.suppress(TmuxFailed):
            if self.closed_by != "ctrl-c":
                tmux("select-pane", "-Z", "-t", self.claude)
            elif tmux("display-message", "-p", "-t", self.me, "#{window_zoomed_flag}").strip() == "1":
                tmux("resize-pane", "-Z", "-t", self.me)


def draw_window(at_text: str, me: str, claude: str, client: str, layers: Layers) -> int:
    """What runs in the popup."""
    if not (traystore.pane_here(me) and PANE_ID.fullmatch(me) and PANE_ID.fullmatch(claude)):
        return NO_TMUX
    at = traystore.At.read(at_text)
    with contextlib.closing(traystore.connect(traystore.store_path())) as d, trayterm.Screen() as screen:
        window = Window(d, at, me, claude, client, screen, layers)
        if window.run() == "closed":
            window.give_focus()
    return 0
