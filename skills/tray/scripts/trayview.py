"""What the Tray looks like: its items in, rows of text out, and what a key or click on them means.
Nothing here touches the terminal, the store or tmux.

limit: a plain list for now, one row for each item, with no click targets."""
from trayterm import Key, Text, safe, width


def cut(text: str, columns: int) -> str:
    if width(text) <= columns:
        return text
    out = ""
    for c in text:
        if width(out + c) > columns - 1:
            break
        out += c
    return out + "…" if columns > 0 else ""


class View:
    def __init__(self, settings):
        self.settings = settings
        self.trouble = ""  # why the store can't be read, for as long as it can't
        self.notes: dict[int, str] = {}

    def rows(self, board: dict | None, columns: int, lines: int) -> list[str]:
        items = board["items"] if board else []
        out = [f" Tray · {board['lane']}" if board else " Tray", self.trouble,
               *(f" T{i['id']} {safe(i['title'])} {self.notes.get(i['id'], '')}" for i in items)]
        return [cut(row, columns) for row in out if row][:lines]

    def said(self, item: int, text: str) -> None:
        self.notes[item] = text

    def saved(self, do: str, item: int) -> None:
        self.notes.pop(item, None)

    def on(self, event, board: dict | None) -> list[tuple]:
        return {Text("m"): [("small",)], Text("w"): [("width",)], Key("ctrl-c"): []}.get(event, [])
