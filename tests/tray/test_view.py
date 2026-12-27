"""What the Tray draws and what a key or click on it means (skills/tray/scripts/trayview.py)."""
import re
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills/tray/scripts"))
import trayfile  # noqa: E402
import trayview  # noqa: E402
from traylife import Settings  # noqa: E402
from trayterm import Key, Mouse, Text, width  # noqa: E402

LONG = "Run the order note migration in production, before deploying the new version of the shop app"
SGR = re.compile(r"\x1b\[0(?:;1)?;38;2;[0-9;]+;48;2;[0-9;]+m")
WIDTHS = (44, 52, 60)


def item(number, title="Run it", kind="step", state="open", waits=True, lane="x", new=False,
         answer=None, reason=None, draft="", rev=1, **body):
    return {"id": number, "scope": f"k/{lane}", "kind": kind, "title": title, "body": body,
            "state": state, "answer": answer, "author": f"k/{lane}", "rev": rev, "reason": reason,
            "new": new, "waits": waits, "draft": draft, "seq": number}


def board(*items, closed=(), lanes=None, stopped="no", lane="x"):
    return {"lane": lane, "items": list(items), "closed": list(closed), "attended": True,
            "stopped": stopped, "lanes": [{"lane": n, "items": i} for n, i in (lanes or {}).items()]}


class Drawn(unittest.TestCase):
    """A view, and what is on its screen."""

    def setUp(self):
        self.time = 1000.0
        self.view = trayview.View(Settings(is_plain=True))
        self.view.clock = lambda: self.time
        self.size, self.board = (52, 40), board()

    def draw(self, new_board=None, size=None):
        """The screen as plain text, after a check that each row is exactly as wide as the pane and
        holds nothing but colours and printable text."""
        self.board, self.size = new_board or self.board, size or self.size
        rows = self.view.rows(self.board, *self.size)
        self.text = [SGR.sub("", row) for row in rows]
        self.colours = rows
        self.assertEqual(len(rows), self.size[1])
        for row in self.text:
            self.assertTrue(row.isprintable(), repr(row))
            self.assertEqual(width(row), self.size[0], repr(row))
        self.time += 1
        return "\n".join(self.text)

    def find(self, text, nth=0):
        """The cell where the text is."""
        found = [(m.start(), y) for y, row in enumerate(self.text)
                 for m in re.finditer(re.escape(text), row)]
        self.assertGreater(len(found), nth, f"{text!r} is not on the screen:\n" + "\n".join(self.text))
        x, y = found[nth]
        return width(self.text[y][:x]), y

    def click(self, text, nth=0, shift=0):
        x, y = self.find(text, nth)
        acts = self.view.on(Mouse("press", x + shift, y))
        self.draw()
        return acts

    def press(self, *events):
        acts = []
        for event in events:
            acts += self.view.on(Key(event) if len(event) > 1 else Text(event))
            self.draw()
        return acts

    def take(self, acts):
        """The store takes what a key asked for."""
        for kind, *what in acts:
            if kind == "item":
                self.view.saved(*what[:2])
        self.draw()
        return acts

    def type(self, text):
        for c in text:
            self.view.on(Text(c))
            self.draw()


class Looks(Drawn):
    def test_every_state_fits_at_every_size(self):
        """draw() checks each row. Down to one row, and with names and text of any length."""
        wide = "你好" * 30
        both = [item(1, LONG, text=wide, copy="ls\n\tcd " + "x" * 200, file="/a/" + "b" * 200),
                item(2, wide, "waiting", new=True), item(3, "x" * 120, "note"),
                item(4, "e\u0301" * 50 + "👩‍👩‍👧 ⚠️", state="answered", answer=wide)]
        shown = board(*both, lane="main", stopped="esc", closed=[item(5, wide, state="closed",
                      reason="no longer applies", draft=wide)],
                      lanes={"a-lane-with-a-very-long-name": [item(6, wide), item(7, state="ticked")]})
        self.view.lanes = 12
        self.view.say(wide, "ssh pc cat " + "y" * 90)
        for target in (("open", 1), ("open", 2), ("open", 3), ("open", 6), ("checked", ""),
                       ("closed",), ("lane", "a-lane-with-a-very-long-name")):
            for columns in (1, 3, 19, 20, *WIDTHS, 200):
                for lines in (1, 2, 5, 12, 40, 120):
                    self.draw(shown, (columns, lines))
            self.view.opened.add(target)
        self.view.act(("type", 1))
        for columns in (20, *WIDTHS):
            for at in (0, 1, 30, 60):
                self.view.drafts[1], self.view.at = wide, at
                self.draw(shown, (columns, 40))
        self.assertIn("▍", "".join(trayview.View(Settings()).rows(board(
            item(1, draft="x")), 52, 40)))

    def test_a_lanes_tray(self):
        text = self.draw(board(
            item(1, "Later", waits=False), item(2, LONG, copy="ls"), item(3, "A freeze", "note"),
            item(4, "Old", state="ticked"), closed=[item(5, state="closed", reason="done")]))
        self.assertTrue(text.startswith("   ⤢  Tray · x "), text)
        for row in ("╭─ For you  2  ───", "│ ☐ ▸ Run the order note migration in      copy  │",
                    "│     production, before deploying the…          │", "│ ☐ ▸ Later  ",
                    "│ ▸ 1 done, the session is checking           ↶  │", "╭─ Keep at hand ──",
                    "│ ▸ A freeze ", "   ▸ 1 recently closed", " ↑↓ move · Tab box · w width"):
            self.assertIn(row, text)
        self.assertLess(self.find("Run the order"), (99, self.find("Later")[1]))  # it waits for that

    def test_what_a_session_waits_for_comes_first(self):
        self.draw(board(item(1, "Later", waits=False), item(2, "Now")))
        self.assertLess(self.find("Now")[1], self.find("Later")[1])

    def test_a_long_title_has_two_rows_until_it_is_opened(self):
        self.draw(board(item(1, LONG)))
        self.assertNotIn("shop app", "\n".join(self.text))
        self.assertEqual(self.click("Run the order"), [])
        self.assertIn("shop app", "\n".join(self.text))
        self.assertNotIn("…", "\n".join(self.text))

    def test_an_opened_item(self):
        self.view.files = {7: trayfile.Seen("db/2.sql", trayfile.File("alter\n  add x;\n", (1,)))}
        self.draw(board(item(7, text="Paste it there.", file="/r/db/2.sql", new=True)))
        self.assertEqual(self.click("Run it"), [("opened", 7, 1)])
        rows = [row.strip("│ ") for row in self.text[4:10]]
        self.assertEqual([r.rstrip() for r in rows],
                         ["Paste it there.", "db/2.sql", "alter", "add x;",
                          "✎ Write the session a note", "T7 · from x" + " " * 29 + "✕"])
        self.assertEqual(self.click("Run it"), [])
        self.assertNotIn("Paste it there.", "\n".join(self.text))

    def test_a_file_that_is_not_shown_says_why(self):
        self.view.files = {7: trayfile.Seen("~/x", None, "outside of it")}
        self.view.opened.add(("open", 7))
        self.assertIn("(outside of it)", self.draw(board(item(7, file="/home/x"))))

    def test_a_lead_sees_who_needs_him(self):
        self.view.lanes = 9
        text = self.draw(board(item(1), lane="lead", lanes={
            "export": [item(2, "First of export"), item(3, "Second")],
            "roles": [item(4, "Only this"), item(5, state="ticked")],
            "quiet": [item(6, "n", "note"), item(7, state="answered", answer="x")]}))
        for row in ("╭─ Lanes ", " 2 need you ╮", "▸ export      First of export ", " 2  │",
                    "▸ roles       Only this ", "  7 more      nothing for you"):
            self.assertIn(row, text)
        self.assertNotIn("quiet", text)
        self.click("roles")
        self.assertIn("│   ☐ ▸ Only this", "\n".join(self.text))
        self.assertEqual(self.click("☐", 1), [("item", "tick", 4, 1), ("leave",)])
        self.assertEqual(self.click("↶"), [("item", "untick", 5, 1), ("leave",)])

    def test_a_lead_sees_which_lanes_have_stopped_on_a_dialog(self):
        self.view.lanes = 9
        self.view.dialogs = {"asks": trayview.Dialog("question", 16), "both": trayview.Dialog("plan", 3),
                             "far": trayview.Dialog("permission", None)}
        shown = board(item(1), lane="lead", lanes={"both": [item(2, "First of both")],
                                                   "roles": [item(4, "Only this")]})
        text = self.draw(shown)
        for row in (" 4 need you ╮", "▸ asks        tab 16 question ", "▸ both        tab 3 plan ",
                    "▸ far         permission ", "▸ roles       Only this ", "  5 more      nothing for you"):
            self.assertIn(row, text)
        self.assertNotIn("First of both", text)
        self.assertRegex(text, r"both .* 2  │")  # its item and the dialog
        self.click("both")
        self.click("far")
        text = "\n".join(self.text)
        self.assertIn("│     Plan: answer it in tab 3 ", text)
        self.assertIn("☐ ▸ First of both", text)
        self.assertIn("│     Permission: answer it in its own tab ", text)
        self.assertEqual(self.click("answer it in tab 3"), [])
        self.assertEqual(self.draw(shown, (3, 5)).splitlines()[1], " 6 ")
        self.view.dialogs = {}
        self.assertNotIn("asks", self.draw(shown, (52, 40)))

    def test_a_dialog_alone_opens_nothing_by_itself(self):
        self.view.dialogs = {"asks": trayview.Dialog("question", 16)}
        self.assertFalse(self.view.has_items(board(lane="lead")))
        self.assertIn("tab 16 question", self.draw(board(lane="lead")))

    def test_items_of_a_lane_follow_each_other_and_the_leads_own_have_a_gap(self):
        self.view.opened.add(("lane", "a"))
        self.draw(board(item(1, "One"), item(2, "Two"), lanes={"a": [item(3, "Three"), item(4, "Four")]}))
        row = lambda text: self.find(text)[1]
        self.assertEqual((row("Two") - row("One"), row("Four") - row("Three")), (2, 1))

    def test_who_filed_it(self):
        self.view.opened |= {("open", 1), ("open", 2)}
        text = self.draw(board(item(1, lane="main"), item(2, lane="other")))
        self.assertIn("T1 · from lead", text)
        self.assertIn("T2 · from other", text)

    def test_the_text_to_copy_goes_before_the_files_own(self):
        self.view.files = {1: trayfile.Seen("a.txt", trayfile.File("of the file", (1,)))}
        self.view.opened.add(("open", 1))
        text = self.draw(board(item(1, copy="to copy", file="/a.txt")))
        self.assertIn("a.txt", text)
        self.assertIn("to copy", text)
        self.assertNotIn("of the file", text)

    def test_a_strip_has_the_count_and_opens_anywhere(self):
        self.draw(board(item(1), item(2, "n", "note"), lanes={"a": [item(3), item(4)]}), (3, 20))
        self.assertEqual(self.text[:3], [" ◂ ", " 3 ", "   "])
        for y in (0, 1, 19):
            self.assertEqual(self.view.on(Mouse("press", 1, y)), [("small",), ("leave",)])
        self.assertEqual(self.draw(board(), (3, 2)), " ◂ \n   ")
        self.draw(board(*(item(n) for n in range(150))))
        self.assertEqual(self.text[1], "99+")

    def test_what_the_tray_says_itself(self):
        self.assertIn(" ! The session has stopped. Send it a message, and", self.draw(
            board(item(1), stopped="esc")))
        self.assertIn("stopped on an error", self.draw(board(item(1), stopped="error")))
        self.assertNotIn(" ! ", self.draw(board(item(1))))
        self.view.trouble = "The store is away"
        self.assertIn(" ! The store is away", self.draw())
        self.assertIn(" ! The store is away", "\n".join(SGR.sub("", r) for r in
                                                          trayview.View.rows(self.view, None, 52, 9)))
        self.assertIn("Nothing for you right now.", self.draw(board()))

    def test_a_new_item_is_tinted_until_it_is_opened(self):
        plain = lambda new: self.draw(board(item(1, new=new))) and self.colours[3]
        self.assertNotEqual(plain(True), plain(False))

    def test_hidden_characters_of_an_item_never_reach_the_terminal(self):
        bad = "a\x1b]52;c;eA==\x07b\u202ec\u200bd\x9be"
        self.view.opened |= {("open", 1), ("checked", ""), ("closed",)}
        self.view.files = {1: trayfile.Seen(bad, None, bad)}
        text = self.draw(board(item(1, bad, text=bad, copy=bad, file=bad, lane=bad, draft=bad),
                               item(2, bad, state="answered", answer=bad, draft=bad), lane=bad,
                               closed=[item(3, bad, state="closed", reason=bad, draft=bad)],
                               lanes={bad: [item(4, bad)]}))  # draw() looks at each row
        self.assertIn("a]52;c;eA==bcde", text)
        self.assertNotIn("\ufe0f", self.draw(board(item(1, "\u26a0\ufe0f careful"))))


class Clicks(Drawn):
    def test_what_each_target_does(self):
        self.view.opened.add(("open", 1))
        self.draw(board(item(1, copy="ls", rev=3), item(2, state="ticked", rev=5),
                        closed=[item(3, state="closed", reason="done", rev=9)]))
        self.click("recently closed")
        for text, nth, want in ((" copy ", 0, ("copy", 1)), ("✕", 0, ("item", "remove", 1, 3)),
                                ("↶", 0, ("item", "untick", 2, 5)),
                                ("↶", 1, ("item", "untick", 3, 9)), ("↔", 0, ("width",)),
                                ("›", 0, ("small",)), ("☐", 0, ("item", "tick", 1, 3))):
            with self.subTest(text=text, nth=nth):
                self.view.opened.add(("open", 1))
                self.draw()
                self.assertEqual(self.click(text, nth), [want, ("leave",)])
        self.assertEqual(self.click("Tray", shift=1), [])
        self.assertEqual(self.click("For you"), [])

    def test_the_arrow_on_the_count_takes_the_latest_one_back(self):
        early, late = item(8, "Early", state="ticked"), item(2, "Late", state="answered", answer="y")
        late["seq"] = 99
        self.draw(board(early, late))
        self.assertEqual(self.click("↶"), [("item", "untick", 2, 1), ("leave",)])
        self.assertNotIn("not sent", "\n".join(self.text))  # the store may refuse it
        self.assertEqual(self.view.saved("remove", 2), [])
        self.assertEqual(self.view.saved("untick", 2), [("draft", 2, "y")])
        self.draw(board({**late, "draft": "newer"}))
        self.view.drafts.clear()
        self.assertEqual(self.view.saved("untick", 2), [])  # it stays his
        self.draw(board(early, late))
        self.click("2 done")
        self.assertIn("✓ Late · y", "\n".join(self.text))

    def test_a_click_where_something_just_moved_counts_for_nothing(self):
        self.draw(board(item(1, "One"), item(2, "Two")))
        x, y = self.find("☐")
        self.draw(board(item(2, "Two")))
        self.time -= 1  # it was drawn just now
        self.assertEqual(self.view.on(Mouse("press", x, y)), [])
        self.assertEqual(self.view.on(Mouse("press", *self.find("›"))), [("small",), ("leave",)])
        self.time += trayview.STILL + 0.01
        self.assertEqual(self.view.on(Mouse("press", x, y)), [("item", "tick", 2, 1), ("leave",)])

    def test_nor_does_one_after_several_moves_or_new_words(self):
        first = item(1, "One", waits=False)
        self.draw(board(first))
        x, y = self.find("☐")
        for more in ([item(5)], [item(5), item(6)]):  # each draws a frame with 5 under his pointer
            self.draw(board(first, *more))
            self.time -= 0.9
        self.assertEqual(self.view.on(Mouse("press", x, y)), [])
        self.time += 1
        self.draw(board(item(1, "Old words")))
        self.time += 1
        self.draw(board(item(1, "New words", rev=2)))
        self.time -= 0.9
        self.assertEqual(self.view.on(Mouse("press", *self.find("☐"))), [])
        self.view.on(Key("down"))
        self.assertEqual(self.view.on(Text(" ")), [])
        self.time += 1
        self.assertEqual(self.view.on(Text(" ")), [("item", "tick", 1, 2)])

    def test_nor_does_the_second_click_of_two_on_a_row_that_unfolds(self):
        self.draw(board(item(1, "One", text="Details"), item(2, "Two")))
        x, y = self.find("Two")
        self.view.act(("open", 1))
        self.draw()
        self.time -= 1
        self.assertNotEqual(self.view.hit(self.view.hits, x, y), ("open", 2))
        self.assertEqual(self.view.on(Mouse("press", *self.find("☐", 1))), [])

    def test_the_boxes_share_all_the_rows_there_are(self):
        items = [*(item(n, f"Step {n}") for n in range(20)),
                 *(item(n, f"Note {n}", "note") for n in range(20, 40))]
        for lines in range(16, 60):
            self.draw(board(*items), (52, lines))
            self.assertEqual(self.text[-2].strip()[0], "╰", lines)  # down to the row over the hints
        self.draw(board(*items), (52, 13))
        self.assertEqual([size for size, _ in self.view.heights.values()], [3, 2])
        self.draw(board(*items, lanes={f"l{n}": [item(n + 50, lane=f"l{n}")] for n in range(9)}), (52, 17))
        self.assertEqual([size for size, _ in self.view.heights.values()], [2, 2, 2])
        for lines, want in ((14, 3), (13, 2), (10, 2), (9, 1), (6, 1), (5, 0)):
            self.draw(size=(52, lines))
            self.assertEqual(len(self.view.heights), want, lines)

    def test_a_row_scrolled_away_with_the_wheel_is_no_longer_selected(self):
        self.draw(board(*(item(n, f"Item {n:02}") for n in range(20))), (52, 16))
        self.press("down")
        at = self.find("Item 00")
        for _ in range(3):
            self.view.on(Mouse("wheel down", *at))
            self.draw()
        self.assertEqual((self.view.selected, self.press("x")), (None, []))

    def test_typing_brings_the_field_back_on_the_screen(self):
        self.draw(board(*(item(n, f"Item {n:02}") for n in range(20))), (52, 16))
        self.press("down", "a")
        at = self.find("Item 00")
        for _ in range(4):
            self.view.on(Mouse("wheel down", *at))
            self.draw()
        self.assertNotIn("Item 00", "\n".join(self.text))
        self.type("here")
        self.assertIn(" here", "\n".join(self.text))

    def test_the_pointer_lights_what_a_click_would_press(self):
        self.draw(board(item(1, copy="ls")))
        cold = self.colours[3]
        x, y = self.find("copy")
        self.view.on(Mouse("move", x, y))
        self.draw()
        on_chip = self.colours[3]
        self.view.on(Mouse("move", *self.find("Run it")))
        self.draw()
        self.assertEqual(len({cold, on_chip, self.colours[3]}), 3)
        self.view.on(Key("blur"))
        self.draw()
        self.assertEqual(self.colours[3], cold)
        self.press("down")
        self.assertNotEqual(self.colours[3], cold)  # the arrows light it too, until the pointer moves
        self.view.on(Mouse("move", 9, 0))
        self.draw()
        self.assertEqual(self.colours[3], cold)

    def test_the_whole_left_edge_minimizes_and_the_column_beside_it_does_nothing(self):
        self.view.opened.add(("open", 1))
        for columns in WIDTHS:
            for lines in (40, 12):
                self.draw(board(item(1, LONG, text="Details", copy="ls"), stopped="esc"), (columns, lines))
                for y in range(lines):
                    with self.subTest(columns=columns, lines=lines, y=y):
                        for x in (0, 1):
                            self.assertEqual(self.view.on(Mouse("press", x, y)), [("small",), ("leave",)])
                        self.assertNotIn(("small",), [self.view.hit(self.view.hits, x, y)
                                                      for x in range(2, columns)])
                x, y = self.find("☐")
                self.assertEqual((x, self.view.on(Mouse("press", 2, y))), (3, []))

    def test_the_edge_has_its_grip_halfway_down_and_lights_up_as_one(self):
        self.draw(board(item(1)), (52, 21))
        self.assertEqual([y for y, row in enumerate(self.text) if row[0] != " "], [10])
        self.assertEqual(self.text[10][0], trayview.GRIP)
        cold = self.colours
        self.view.on(Mouse("move", 1, 3))
        self.draw()
        first = lambda row: row.split(" ", 1)[0].split("›")[0]  # up to its first cell
        self.assertFalse(any(first(a) == first(b) for a, b in zip(cold, self.colours)))
        self.assertEqual(self.draw(board(item(1)), (3, 5)).splitlines()[0], " ◂ ")

    def test_minimizing_with_the_edge_keeps_what_he_was_typing(self):
        self.draw(board(item(1)))
        self.click("▸")
        self.click("Write the session")
        self.type("half a thou")
        self.assertEqual(self.view.on(Mouse("press", 0, 9)), [("small",), ("leave",)])
        self.draw(size=(3, 40))
        self.draw(size=(52, 40))
        self.assertIn("half a thou", "\n".join(self.text))

    def test_a_row_that_is_no_button_does_not_light_up(self):
        self.view.opened.add(("checked", ""))
        self.draw(board(item(1, "Done", state="ticked")))
        x, y = self.find("Done")
        cold = self.colours[y]
        self.view.on(Mouse("move", x, y))
        self.draw()
        self.assertEqual(self.colours[y], cold)

    def test_a_ticked_item_is_folded_if_it_comes_back(self):
        self.view.opened.add(("open", 1))
        self.draw(board(item(1, text="Details")))
        self.click("☐")
        self.assertNotIn("Details", self.draw())

    def test_the_wheel_moves_the_box_it_is_over(self):
        self.draw(board(*(item(n, f"Item {n}") for n in range(20)), item(30, "Kept", "note")),
                  (52, 24))
        self.assertIn("↓", self.text[2])
        self.assertNotIn("Item 19", "\n".join(self.text))
        at = self.find("Item 0")
        for _ in range(30):
            self.view.on(Mouse("wheel down", *at))
        self.draw()
        self.assertIn("Item 19", "\n".join(self.text))
        self.assertIn("↑", self.text[2])
        self.assertIn("Kept", "\n".join(self.text))
        self.view.on(Mouse("wheel up", *at))
        self.assertNotIn("Item 19", self.draw())


class Keys(Drawn):
    def test_letters_do_nothing_to_an_item_until_one_is_selected(self):
        """He may be typing to Claude with the focus still here."""
        self.draw(board(item(1, copy="ls"), item(2, state="ticked")))
        self.assertEqual(self.press("u", "x", " ", "c", "a", "enter", "left", "ctrl-c", "ctrl-d"), [])
        self.assertEqual(self.view.on(Text("mw", is_paste=True)), [])
        self.assertEqual(self.press("m", "w"), [])
        self.assertIn("This isn't Claude's pane · Esc goes there", self.text[-1])
        self.assertIn("This isn't Claude's pane · Esc goes there", self.draw(size=(44, 40)))
        self.assertEqual(self.press("esc", "m", "w"), [("leave",), ("small",), ("width",)])
        self.assertEqual(self.press("esc"), [("leave",)])

    def test_the_keys_on_an_item(self):
        self.draw(board(item(1, copy="ls"), item(2, "Two"), item(3, "n", "note")))
        self.assertEqual(self.press("down", "c"), [("copy", 1)])
        self.assertIn("space tick · c copy · a write · x", self.text[-1])
        self.assertEqual(self.press("right"), [])
        self.press("right")
        self.assertIn(("open", 1), self.view.opened)
        self.press("left", "left")
        self.assertNotIn(("open", 1), self.view.opened)
        self.assertEqual(self.take(self.press(" ")), [("item", "tick", 1, 1)])
        self.assertEqual(self.view.selected, ("open", 2))
        self.assertEqual(self.press("c"), [])  # it has nothing to copy
        self.assertEqual(self.take(self.press("x")), [("item", "remove", 2, 1)])
        self.assertEqual(self.view.selected, ("open", 3))
        self.assertEqual(self.press(" "), [])  # a note
        self.press("esc")
        self.assertIsNone(self.view.selected)

    def test_a_key_pressed_twice_or_held_acts_on_one_item(self):
        shown = board(*(item(n) for n in range(1, 9)))
        for key, do in ((" ", "tick"), ("x", "remove")):
            with self.subTest(key=key):
                self.draw(shown)
                self.press("esc", "down")
                self.assertEqual(self.take(self.press(key)), [("item", do, 1, 1)])
                for _ in range(20):  # over 2 seconds, also with the item gone from the screen
                    self.time += 0.1 - 1
                    self.assertEqual(self.press(key), [])
                self.time += trayview.STILL
                self.assertEqual(self.take(self.press(key)), [("item", do, 2, 1)])
                self.time += trayview.STILL

    def test_a_second_try_after_a_refusal_is_for_the_same_item(self):
        self.draw(board(item(1), item(2)))
        for key, do in ((" ", "tick"), ("x", "remove")):
            self.press("esc", "down")
            self.assertEqual(self.press(key), [("item", do, 1, 1)])
            self.view.said(1, "Not saved, try again")
            self.assertEqual(self.press(key), [])  # too soon after that for him to have read it
            self.assertEqual(self.press(key), [("item", do, 1, 1)])
            self.view.said(1, "Not saved, try again")
            self.time += 1

    def test_a_key_pressed_twice_while_the_store_is_slow_acts_on_one_item(self):
        self.draw(board(item(1), item(2)))
        self.press("down")
        acts = self.view.on(Text("x"))
        self.time += 1.5  # the second x waits in the terminal meanwhile
        self.view.saved(*acts[0][1:3])
        self.assertEqual(self.view.on(Text("x")), [])
        self.draw(board(item(1, state="ticked"), item(2, state="ticked"), item(3)))
        self.press("esc", "down")
        self.view.did = [1, 2]
        ((_, do, number, _),) = self.view.on(Text("u"))
        self.time += 1.5
        self.view.saved(do, number)
        self.draw(board(item(1, state="ticked"), item(2), item(3)))
        self.time += trayview.STILL - 1.05
        self.assertEqual(self.view.on(Text("u")), [])

    def test_the_keys_that_change_no_item_may_come_fast(self):
        self.draw(board(item(1, copy="ls"), closed=[item(4, state="closed", reason="done")]))
        self.press("down")
        got = []
        for text in "wwmmwcc":
            got += self.view.on(Text(text))
            self.time += 0.1
            if text == "w" and len(got) == 5:
                self.time += 1
        self.assertEqual([kind for kind, *_ in got],
                         ["width", "width", "small", "small", "width", "copy", "copy"])
        self.time += 1
        for is_open in (True, False):  # the mm of "hmm" is a part of a word
            self.view.on(Text("h"))
            for text in "mm":
                self.time += 0.1
                self.assertEqual(self.view.on(Text(text)), [])
            self.time += 1
            self.assertEqual(("closed",) in self.view.opened, is_open)

    def test_a_field_opens_whatever_he_did_just_before(self):
        """With none, the words he goes on with would be keys."""
        self.draw(board(item(1, "Old"), item(2)))
        self.press("down", "down")
        self.take(self.view.on(Text(" ")))
        self.time -= 1
        self.assertEqual(self.view.on(Text("a")), [])
        self.assertEqual(self.view.field, 1)
        self.press("esc")
        self.draw(board(item(1, "New", rev=2), item(2, state="ticked", rev=2)))
        self.time -= 1
        self.view.on(Text("arun"))
        self.assertEqual((self.view.field, self.view.drafts[1]), (1, "run"))
        self.draw()
        self.assertEqual(self.press("enter"), [])  # he hasn't read the new words
        self.assertIn("changed while you wrote", "\n".join(self.text))

    def test_a_where_there_is_nothing_to_write_on_says_so_and_ends_the_selection(self):
        shown = board(item(1), item(2, state="ticked"), lanes={"a": [item(3)]},
                      closed=[item(4, state="closed", reason="done")])
        self.view.opened |= {("checked", ""), ("closed",)}
        for number, (text, kind) in enumerate((("a", "checked"), ("ayes", "at"), ("a", "lane"),
                                               ("a", "closed"), ("a", "at"))):
            with self.subTest(kind=kind, number=number):
                self.draw(shown)
                self.press("esc")
                for _ in range(20):
                    self.press("down")
                    if self.view.selected[0] == kind and (kind != "at" or number != 4
                                                          or self.view.selected[1] == 4):
                        break
                self.assertEqual(self.view.selected[0], kind)
                self.assertEqual(self.view.on(Text(text)), [])
                self.assertIn("nothing to write on", self.draw())
                self.assertEqual(self.press("u", " ", "x"), [])

    def test_words_at_the_speed_of_typing_are_no_keys(self):
        """On whatever row he is, or none, also when the first letters are keys that do nothing there."""
        shown = board(item(1), item(2, copy="ls"), item(3, state="ticked"), item(4, "n", "note"),
                      lanes={"a": [item(5)]}, closed=[item(6, state="closed", reason="done")])
        self.view.opened |= {("open", 1), ("checked", ""), ("closed",)}
        self.draw(shown)
        for downs in range(len(self.view.stops) + 1):
            for words in ("cut it down, but use the mocks which show it", "commit success", "now wwu xx uu", "show me the next one", "no, take the mocks"):
                with self.subTest(downs=downs, words=words):
                    self.time += 1
                    self.press("esc", "esc", *["down"] * downs)
                    opened = set(self.view.opened)
                    # The first letter is a key.
                    for n, c in enumerate(words):
                        self.assertLessEqual({kind for kind, *_ in self.view.on(Text(c))},
                                             {"copy"} if n == 0 else set(), (n, c))
                        self.time += 0.2
                    self.assertEqual(self.view.opened, opened)

    def test_words_that_come_in_pieces_are_no_keys(self):
        self.draw(board(item(1), item(2)))
        self.press("down")
        for text in ("xx", "x", " ", "u"):
            self.assertEqual(self.view.on(Text(text)), [], text)
            self.time += 0.1
        self.time += trayview.STILL
        self.assertEqual(self.view.on(Text(" ")), [("item", "tick", 1, 1)])
        for text in ("fi", "x", " ", "u"):
            self.assertEqual(self.view.on(Text(text)), [], text)
            self.time += 1

    def test_a_sentence_for_claude_sends_nothing_whatever_its_pace(self):
        """He ticked something, and the focus is still here."""
        for words in ("yes, go ahead", "can you look at that", "wait a bit", "make it a list", "is that all"):
            for pace in (0.05, 0.2, 0.39, 0.6):
                if pace > trayview.STILL and words[0] in trayview.LETTERS:
                    continue  # its first letters are keys then
                with self.subTest(words=words, pace=pace):
                    self.view.selected, self.view.left, self.view.drafts = None, None, {}
                    self.draw(board(item(1), item(2, kind="waiting", copy="ls"), item(3)))
                    self.take(self.press("down", " "))
                    self.assertEqual(self.view.selected, ("open", 2))
                    acts = []
                    for event in [*map(Text, words), Key("enter")]:
                        acts += self.view.on(event)
                        self.time += pace
                    self.assertLessEqual({kind for kind, *_ in acts}, {"copy", "width", "small"})
                    self.assertEqual(self.view.drafts, {})

    def test_after_words_or_a_paste_no_letter_is_a_key(self):
        shown = board(item(1), item(2, copy="ls"), closed=[item(4, state="closed", reason="done")])
        for first in (Text("s"), Text("so "), Text("https://x/y", is_paste=True), Text("", is_paste=True),
                      Text("a", is_paste=True)):
            for end in ("down", "up", "tab", "back tab", "enter", "esc"):
                with self.subTest(first=first, end=end):
                    self.draw(shown)
                    self.view.selected = ("open", 2)
                    self.assertEqual(self.view.on(first), [])
                    self.draw()
                    self.assertEqual(self.press(*" xucamwh"), [])
                    self.press(end)
                    self.assertEqual(self.press("w"), [("width",)])
                    self.assertEqual(self.view.selected, {"enter": None, "esc": None, "tab": ("open", 1),
                                                          "back tab": ("open", 1)}.get(end, ("open", 2)))
        for end in (lambda: self.click("Run it"), lambda: self.view.on(Key("blur"))):  # he went to Claude
            self.press("s")
            end()
            self.assertEqual(self.press("w"), [("width",)])

    def test_words_that_begin_with_a_are_words_too(self):
        """In one read, or after another letter: with a row to write on, one of no use, and none."""
        shown = board(item(1, copy="ls"), item(2, state="ticked"))
        for row, texts in ((None, ["and so on"]), (("checked", ""), ["and so on"]), (("checked", ""), ["a"]),
                           (("open", 1), ["c", "an you"]), (("open", 1), ["c", "a"])):
            with self.subTest(row=row, texts=texts):
                self.press("esc")
                self.draw(shown)
                self.view.selected = row
                for text in texts:
                    self.view.on(Text(text))
                self.assertIsNone(self.view.field)
                self.assertIn("This isn't Claude's pane", self.draw())
                self.assertEqual(self.press("w", "m", "h"), [])

    def test_no_letter_counts_right_after_words_and_enter(self):
        self.draw(board(item(1)))
        for end in ("enter", "esc"):
            self.view.on(Text("s"))
            self.time += 0.1
            self.view.on(Key(end))
            self.time += 0.1
            self.assertEqual(self.view.on(Text("w")), [])
            self.time += trayview.STILL + 0.1
            self.assertEqual(self.view.on(Text("w")), [("width",)])
            self.time += 1
            for event in (Text("s"), Text("w"), Key(end)):  # nor when it is the last one of them again
                self.time += 0.5 if event == Text("w") else 0.1
                self.view.on(event)
            self.time += 0.1
            self.assertEqual(self.view.on(Text("w")), [])
            self.time += 1

    def test_an_arrow_goes_back_to_the_row_that_words_left(self):
        self.draw(board(item(1), item(2), item(3)))
        self.press("down", "down", "s", "o")
        self.assertIsNone(self.view.selected)
        self.press("up")
        self.assertEqual(self.view.selected, ("open", 2))
        self.press("up")
        self.assertEqual(self.view.selected, ("open", 1))
        self.press("down", "esc", "down")
        self.assertEqual(self.view.selected, ("open", 1))
        self.press("s", "esc")
        self.draw(board(item(2), item(3)))
        self.press("down")
        self.assertEqual(self.view.selected, ("open", 2))

    def test_u_held_or_pressed_twice_takes_back_one(self):
        self.draw(board(item(1), item(2, state="ticked"), item(3, state="ticked")))
        self.press("down")
        self.assertEqual(self.take(self.view.on(Text("u"))), [("item", "untick", 3, 1)])
        self.time -= 1
        self.draw(board(item(1), item(2, state="ticked"), item(3, rev=2)))
        self.time -= 1
        for _ in range(10):
            self.assertEqual(self.view.on(Text("u")), [])
            self.time += 0.1
        self.time += trayview.STILL
        self.assertEqual(self.view.on(Text("u")), [("item", "untick", 2, 1)])

    def test_u_as_the_last_one_is_closed_takes_back_no_other(self):
        for before, after, want in (
                (board(item(1), item(2, state="ticked"), item(3, state="ticked")),
                 board(item(1), item(2, state="ticked")), 2),
                (board(lanes={"a": [item(1), item(2, state="ticked"), item(3, state="ticked")]}),
                 board(lanes={"a": [item(1), item(2, state="ticked")]}), 2)):
            self.draw(before)
            self.press("esc", "tab")
            self.draw(after)
            self.time -= 0.9
            self.assertEqual(self.view.on(Text("u")), [])
            self.time += trayview.STILL + 0.1
            self.assertEqual(self.view.on(Text("u")), [("item", "untick", want, 1)])
            self.time += 1

    def test_u_takes_back_what_he_did_last_wherever_that_left_him(self):
        """A tick may move him to the lanes, to what is closed, or to the row that folds it away."""
        lanes = {"a": [item(8), item(9, state="ticked")]}
        shut = item(7, state="closed", reason="done")
        for key, after in ((" ", item(1, state="ticked", rev=2)),
                           ("x", item(1, state="closed", rev=2, reason="not for the Tray"))):
            for around in ({"lanes": lanes}, {"closed": [shut]}, {}):
                with self.subTest(key=key, around=around):
                    closed = [*around.get("closed", []), *([after] if key == "x" else [])]
                    self.view.selected, self.view.did = None, []
                    self.draw(board(item(1), **around))
                    self.press("down")
                    for kind, do, number, _ in self.view.on(Text(key)):
                        self.view.saved(do, number)
                    self.draw(board(*([after] if key == " " else []), **{**around, "closed": closed}))
                    self.assertEqual(self.take(self.press("u")), [("item", "untick", 1, 2)])
        # Also when the store couldn't be read since: the board as drawn still shows it open.
        self.draw(board(item(1), item(3, state="ticked")))
        self.view.did = []
        self.press("esc", "down")
        self.view.saved("tick", 1)
        self.draw()
        self.draw(board(item(1, state="ticked", rev=2), item(3, state="ticked")))
        self.assertEqual(self.press("tab", "down", "u"), [("item", "untick", 1, 2)])
        # One its session has closed since is still the one he means.
        self.draw(board(item(1), item(2, state="ticked"), item(3, state="ticked")))
        self.press("esc", "down")
        self.view.saved("tick", 2)
        self.draw(board(item(1), item(3, state="ticked"), closed=[item(2, state="closed", rev=3)]))
        self.press("down")
        self.assertEqual(self.take(self.press("u")), [("item", "untick", 2, 3)])
        self.draw(board(item(1), item(2, rev=4), item(3, state="ticked")))
        self.assertEqual(self.press("u"), [("item", "untick", 3, 1)])

    def test_u_keeps_what_is_off_the_list_of_closed_ones_for_a_while(self):
        shut = lambda n: item(n, state="closed", rev=2, reason="done")
        self.view.did = [1, 2]
        self.draw(board(item(3, state="ticked"), item(5), closed=[shut(2)]))
        self.assertEqual(self.take(self.press("down", "u")), [("item", "untick", 2, 2)])
        self.draw(board(item(2, rev=3), item(3, state="ticked"), item(5), closed=[shut(1)]))
        self.assertEqual(self.press("u"), [("item", "untick", 1, 2)])
        self.draw(board(item(2, rev=3), item(3, state="ticked"), item(5)))
        self.assertEqual(self.press("u"), [("item", "untick", 3, 1)])

    def test_u_for_one_that_is_open_again_takes_back_no_other(self):
        ticked = lambda n, **more: item(n, state="ticked", **more)
        self.draw(board(ticked(1), ticked(2), item(3)))
        self.view.did = [1, 2]
        self.press("down")
        self.draw(board(ticked(1), item(2, rev=3), item(3)))
        self.time -= 0.9
        self.assertEqual(self.view.on(Text("u")), [])
        self.time += trayview.STILL + 0.1
        self.assertEqual(self.view.on(Text("u")), [("item", "untick", 1, 1)])
        # And one its session closed itself, after it was open again, isn't his to take back.
        self.draw(board(item(1, rev=3), item(3)))
        self.draw(board(item(3), closed=[item(1, state="closed", rev=4, reason="no longer applies")]))
        self.assertEqual(self.press("down", "u"), [])

    def test_u_goes_back_through_what_he_did_before_it_takes_anything_else(self):
        old = item(9, state="ticked")
        left = {n: item(n) for n in (1, 2, 3, 4)}
        shut = {}

        def show():
            self.draw(board(*left.values(), old, closed=shut.values()))

        def does(key):
            ((_, do, number, _),) = self.press(key)
            self.view.saved(do, number)
            if do == "untick":
                left[number] = shut.pop(number) | {"state": "open"}
            else:  # its session closes what he ticked before he looks again
                shut[number] = left.pop(number) | {"state": "closed", "rev": 2}
            show()
            return number
        show()
        self.press("down")
        self.assertEqual([does(key) for key in "x x"], [1, 2, 3])
        self.assertEqual([does("u"), does("u")], [3, 2])
        left[1] = shut.pop(1) | {"state": "open"}  # opened again by its session
        show()
        self.assertEqual(self.press("u"), [("item", "untick", 9, 1)])
        self.view.saved("tick", 4)
        self.view.saved("untick", 4)
        self.view.saved("note", 4)
        shut[4] = left.pop(4) | {"state": "closed"}  # by its session, long after he took his tick back
        show()
        self.press("down")
        self.assertEqual(self.press("u"), [("item", "untick", 9, 1)])

    def test_u_takes_the_last_one_back_or_the_one_he_is_on(self):
        self.draw(board(item(1), item(2, state="ticked"), item(3, state="ticked"),
                        closed=[item(4, state="closed", reason="done")]))
        self.assertEqual(self.press("down", "u"), [("item", "untick", 3, 1)])
        self.assertEqual(self.press("down", "enter", "down", "u"), [("item", "untick", 2, 1)])
        self.assertEqual(self.press("h", "down", "u"), [("item", "untick", 4, 1)])
        self.draw(board(item(1, state="ticked"), lanes={"a": [item(2), item(3, state="ticked")]}))
        self.press("esc", "tab", "tab")
        self.assertEqual(self.view.selected, ("lane", "a"))
        self.assertEqual(self.press("u"), [("item", "untick", 3, 1)])

    def test_keys_reach_nothing_that_is_not_on_the_screen(self):
        shown = board(item(1), item(2))
        for size in ((3, 40), (52, 5)):
            with self.subTest(size=size):
                self.draw(shown, (52, 40))
                self.press("down")
                self.draw(shown, size)
                self.assertEqual([self.view.on(Text(c)) for c in "x ua"], [[]] * 4)
                self.assertIsNone(self.view.field)
        self.draw(shown, (52, 40))
        self.press("down", "a")
        self.draw(shown, (3, 40))
        self.assertIsNone(self.view.field)  # what he had typed is a draft
        self.assertEqual(self.press("m"), [("draft", 1, "m")])  # and the rest of it goes there too
        self.draw(shown, (52, 40))
        self.press("esc")
        self.assertIsNone(self.view.selected)
        self.press("down", "a")
        self.assertEqual(self.view.field, 1)
        self.draw(shown, (52, 4))
        self.assertIsNone(self.view.field)
        full = board(*(item(n) for n in range(9)), *(item(n, kind="note") for n in range(10, 19)),
                     lanes={"a": [item(20)], "b": [item(21, lane="b")]})
        for lines in range(1, 30):
            self.view.selected = None
            self.draw(full, (52, lines))
            for _ in range(30):
                self.press("down")
                if self.view.selected:
                    self.assertIn(self.view.selected[-1],
                                  [t[-1] for row in self.view.hits for *_, t in row])

    def test_the_h_of_a_word_is_no_way_to_an_undo(self):
        self.draw(board(item(1, state="ticked"), closed=[item(4, state="closed", reason="done")]))
        self.view.on(Text("h"))
        self.time += 0.1
        self.assertEqual(self.view.on(Text("u")), [])
        self.time += 1
        self.assertEqual(self.press("u"), [])  # nor at any other pace: no arrow chose the row
        self.assertEqual(self.press("down", "up", "up", "down", "u"), [("item", "untick", 1, 1)])
        self.assertEqual(self.press("esc", "h", "back tab", "u"), [("item", "untick", 1, 1)])

    def test_keys_that_come_together_start_the_text_he_writes(self):
        self.draw(board(item(1)))
        self.assertEqual(self.view.on(Text("ayes")), [])  # nothing is selected
        self.press("down")
        self.assertEqual(self.view.on(Text("ayes")), [("draft", 1, "yes")])
        self.assertEqual(self.view.field, 1)
        self.press("esc")
        self.assertEqual(self.press("w"), [("width",)])  # they were words for the item, not for Claude
        self.assertEqual(self.view.on(Text("xx")), [])

    def test_the_last_row_names_no_key_for_what_is_only_under_the_pointer(self):
        self.draw(board(item(1, "Run it")))
        self.view.on(Mouse("move", *self.find("Run it")))
        self.assertIn("↑↓ move · Tab box", self.draw())

    def test_the_arrows_between_two_letters_make_them_keys(self):
        self.draw(board(item(1), item(2), item(3), closed=[item(4, state="closed", reason="done")]))
        self.press("down")
        got = []
        for event in (Text(" "), Key("down"), Text(" ")):
            acts = self.view.on(event)
            got += acts
            for _, do, number, _ in acts:
                self.view.saved(do, number)
        self.assertEqual([number for *_, number, _ in got], [1, 3])
        self.view.on(Text("h"))
        self.view.on(Key("tab"))
        self.assertNotEqual(self.view.on(Text(" ")), [])

    def test_an_item_that_has_just_come_is_not_ticked_unread(self):
        self.draw(board(item(1, "A", waits=False)))
        self.press("esc")
        self.draw(board(item(1, "A", waits=False), item(2, "B")))
        self.time -= 1
        self.view.on(Key("down"))
        self.assertEqual(self.view.on(Text(" ")), [])
        self.time += trayview.STILL + 0.1
        self.assertEqual(self.view.on(Text(" ")), [("item", "tick", 2, 1)])

    def test_h_with_nothing_closed_does_nothing(self):
        self.draw(board(item(1)))
        self.press("down", "h")
        self.assertEqual((self.view.selected, self.view.opened), (("open", 1), set()))

    def test_a_selected_item_that_is_gone_is_no_longer_selected(self):
        self.draw(board(item(1), item(2)))
        self.press("down")
        self.draw(board(item(2)))
        self.assertIsNone(self.view.selected)

    def test_a_selected_row_is_scrolled_to(self):
        self.draw(board(*(item(n, f"Item {n:02}") for n in range(20))), (52, 16))
        for n in range(20):
            self.press("down")
            self.assertIn(f"Item {n:02}", "\n".join(self.text))

    def test_arrows_go_through_every_stop_and_back_and_tab_through_the_boxes(self):
        self.draw(board(item(1), item(2), item(3, "n", "note"),
                        closed=[item(4, state="closed", reason="done")]))
        stops = [("open", 1), ("open", 2), ("open", 3), ("closed",)]
        seen = []
        for _ in range(5):
            self.press("down")
            seen.append(self.view.selected)
        self.assertEqual(seen, [*stops, stops[-1]])
        seen = []
        for _ in range(4):
            self.press("up")
            seen.append(self.view.selected)
        self.assertEqual(seen, [*stops[2::-1], stops[0]])
        seen = []
        for key in ("tab", "tab", "tab", "back tab"):
            self.press(key)
            seen.append(self.view.selected)
        self.assertEqual(seen, [("open", 3), ("closed",), ("open", 1), ("closed",)])

    def test_arrows_reach_every_row_of_an_item_longer_than_its_box(self):
        lines = [f"line {n:02}" for n in range(60)]
        self.view.opened.add(("open", 1))
        self.draw(board(item(1, copy="\n".join(lines)), item(2, "Last")), (52, 20))
        seen = set()
        for _ in range(12):
            self.press("down")
            seen |= {line for line in lines if any(line in row for row in self.text)}
        self.assertEqual(seen, set(lines))
        self.assertIn("Last", "\n".join(self.text))
        for _ in range(12):
            self.press("up")
        self.assertIn("Run it", "\n".join(self.text))


class Typing(Drawn):
    def test_an_answer_and_a_note(self):
        for kind, hint, do in (("waiting", "Answer", "answer"), ("step", "Write the session", "note")):
            with self.subTest(kind=kind):
                self.view.drafts, self.view.opened = {}, {("open", 1)}
                self.draw(board(item(1, kind=kind)))
                self.assertEqual(self.click(hint), [])
                self.type(" mwx uh")
                self.assertIn(" mwx uh", "\n".join(self.text))
                self.assertIn("Enter sends · Esc keeps it for later", "\n".join(self.text))
                self.assertEqual(self.press("enter"), 
                                 [("item", do, 1, 1, "mwx uh"), ("leave",)])
                self.assertIsNone(self.view.field)

    def test_after_a_note_begun_with_a_click_the_next_words_are_claudes(self):
        for end, want in (("enter", [("item", "note", 1, 1, "hi"), ("leave",)]), ("esc", [])):
            with self.subTest(end=end):
                self.view.drafts, self.view.opened = {}, {("open", 1)}
                self.draw(board(item(1), item(2)))
                self.click("Write the session")
                self.type("hi")
                self.assertEqual(self.press(end), want)
                self.assertEqual(self.press(" ", "x", "a", "c"), [])
        self.click("hi")
        self.press("home", "delete", "delete")
        self.assertEqual(self.press("enter"), [("draft", 1, ""), ("leave",)])
        self.press("down", "a")
        self.type("hi")
        self.assertEqual(self.press("enter"), [("item", "note", 1, 1, "hi")])
        self.assertEqual(self.view.selected, ("open", 1))  # begun with a key, he goes on with keys

    def test_each_change_is_to_be_kept(self):
        self.draw(board(item(1)))
        self.press("down", "a")
        self.assertEqual(self.view.on(Text("ab")), [("draft", 1, "ab")])
        self.assertEqual(self.view.on(Text("c\nd", is_paste=True)), [("draft", 1, "abc\nd")])
        self.assertEqual(self.view.on(Key("backspace")), [("draft", 1, "abc\n")])

    def test_typing_on_a_new_item_is_opening_it(self):
        self.draw(board(item(1, new=True)))
        self.assertEqual(self.press("down", "a"), [("opened", 1, 1)])

    def test_a_long_text_shows_where_he_types(self):
        self.draw(board(item(1)))
        self.press("down", "a")
        self.view.on(Text("start " + "x" * 90 + " end"))
        self.assertIn("xx end ", self.draw())
        self.press("home")
        self.assertIn(" start xx", "\n".join(self.text))

    def test_an_empty_one_sends_nothing(self):
        self.draw(board(item(1)))
        self.press("down", "a")
        self.type("  ")
        self.assertEqual(self.press("enter"), [("draft", 1, "")])

    def test_sent_words_are_gone_and_words_the_store_missed_are_not(self):
        self.draw(board(item(1, draft="sent")))
        self.press("down", "a", "enter")
        self.view.saved("note", 1)
        self.assertNotIn("not sent", self.draw())
        self.assertNotIn("not sent", self.draw(board(item(1, rev=2))))
        self.press("a")
        self.type("kept")
        self.view.missed[1] = "kept"  # the store was locked, say
        self.press("esc")
        self.assertIn("✎ kept", self.draw(board(item(1, rev=2))))
        self.draw(board())  # also with the item off the Tray, where the store still takes them
        self.assertEqual(self.view.unsaved(), [(1, "kept", "")])
        self.view.keep(1, "kept")
        self.assertEqual(self.view.unsaved(), [])
        self.draw(board(item(1, rev=2, draft="kept")))
        self.assertIn("✎ from elsewhere", self.draw(board(item(1, rev=2, draft="from elsewhere"))))

    def test_he_goes_on_with_a_text_in_a_different_tray(self):
        """A lane's items are on the lead's Tray too, and the field here is still open."""
        for more, state, message in (("abc and more", "open", False), ("", "answered", True)):
            with self.subTest(state=state):
                self.view.field, self.view.drafts = None, {}
                self.draw(board(item(1)))
                self.press("esc", "down", "a")
                self.type("abc")
                self.view.on(Key("blur"))
                self.draw(board(item(1, draft="abc")))
                text = self.draw(board(item(1, state=state, draft=more, rev=2)))
                self.assertEqual(self.view.unsaved(), [])
                self.assertEqual("it was answered while you wrote" in " ".join(text.split()), message)
                self.assertNotIn("Your words are kept", " ".join(text.split()))
                self.view.on(Key("focus"))
                if state == "open":
                    self.assertEqual(self.view.on(Text("!")), [("draft", 1, "abc and more!")])
                else:
                    self.assertEqual(self.view.on(Text("m")), [("small",)])

    def test_words_kept_before_stay_when_the_item_goes_before_he_types(self):
        self.draw(board(item(1, draft="before")))
        self.press("down", "a")
        self.draw(board())
        self.assertEqual(self.view.on(Text("!")), [("draft", 1, "before!")])

    def test_what_he_typed_stays_until_the_store_is_read_again(self):
        self.draw(board(item(1)))
        self.press("down", "a")
        self.type("abc")
        self.press("esc")
        self.assertIn("✎ abc", self.draw())

    def test_enter_twice_on_the_row_with_his_words_opens_it_and_sends_nothing(self):
        self.draw(board(item(1, draft="maybe not")))
        self.press("down", "down")
        for _ in range(20):
            self.assertEqual(self.view.on(Key("enter")), [])
            self.time += 0.1
        self.assertEqual(self.view.field, 1)
        self.assertNotIn("changed while", self.draw())
        self.assertEqual(self.press("enter"), [("item", "note", 1, 1, "maybe not")])

    def test_enter_that_opens_the_field_on_new_words_warns_as_a_does(self):
        self.draw(board(item(1, "Old", draft="ok")))
        self.press("down", "down")
        self.draw(board(item(1, "New", rev=2, draft="ok")))
        self.time -= 0.9
        self.view.on(Key("enter"))
        self.time += 1
        self.assertEqual(self.press("enter"), [])
        self.assertIn("changed while you wrote", "\n".join(self.text))

    def test_an_answer_he_takes_back_is_there_to_change_also_once_it_was_closed(self):
        done = item(1, "Q", "waiting", state="closed", answer="long words", reason="done")
        for shown in (board(closed=[done]), board(item(1, "Q", "waiting", state="answered",
                                                       answer="long words"))):
            self.view.drafts = {}
            self.draw(shown)
            self.assertEqual(self.view.saved("untick", 1), [("draft", 1, "long words")])
        self.draw(board(closed=[item(2, state="closed", reason="done")]))
        self.assertEqual(self.view.saved("untick", 2), [])

    def test_editing_in_the_middle(self):
        self.draw(board(item(1)))
        self.press("down", "a")
        self.type("bcd")
        self.press("home", "left", "backspace", "delete")
        self.assertEqual(self.view.drafts[1], "cd")
        self.type("a你")
        self.press("right", "backspace", "left", "backspace", "end", "backspace", "right")
        self.type("!")
        self.assertEqual(self.view.drafts[1], "你!")
        self.press("right", "right", "left", "backspace")
        self.assertEqual(self.view.drafts[1], "!")

    def test_esc_keeps_it_and_says_so_until_it_is_sent_or_cleared(self):
        self.draw(board(item(1, kind="waiting")))
        self.press("down", "a")
        self.type("the first")
        for key in ("esc", "ctrl-c"):
            self.assertEqual(self.press(key), [])
            self.assertIsNone(self.view.field)
            self.assertIn("✎ the first", "\n".join(self.text))
            self.assertIn("not sent", "\n".join(self.text))
            self.press("a")
        self.press("esc")
        self.assertEqual(self.click(" clear "), [("draft", 1, ""), ("leave",)])
        self.assertNotIn("not sent", "\n".join(self.text))

    def test_what_the_store_kept_is_there_again(self):
        self.assertIn("✎ from before", self.draw(board(item(1, draft="from before"))))
        self.press("down", "a")
        self.assertEqual(self.press("enter"), [("item", "note", 1, 1, "from before")])

    def test_words_that_changed_meanwhile_are_read_again_first(self):
        self.draw(board(item(1, "Old words")))
        self.press("down", "a")
        self.type("ok")
        self.draw(board(item(1, "New words", rev=2, draft="ok")))
        for _ in range(20):  # held down, or pressed twice
            self.assertEqual(self.view.on(Key("enter")), [])
            self.time += 0.1
        self.assertIn("changed while you wrote", self.draw())
        self.assertEqual(self.press("enter"), [("item", "note", 1, 2, "ok")])

    def test_an_item_closed_as_he_types_keeps_his_words(self):
        self.draw(board(item(1)))
        self.press("down", "a")
        self.type("wait, no")
        gone = board(closed=[item(1, state="closed", reason="done", rev=2, draft="wait, no")])
        self.assertTrue(self.view.has_items(gone))
        text = self.draw(gone)
        self.assertIsNone(self.view.field)
        self.assertIn("closed while you wrote. Your words are kept", " ".join(text.split()))
        self.assertIn("1 recently closed · 1 not sent", text)
        for text in ("h", "m", " x\n"):  # he hasn't seen it yet, and goes on
            self.assertEqual([a for a, *_ in self.view.on(Text(text, is_paste="\n" in text))],
                             ["draft"])
            text = self.draw(gone)
        self.press("backspace", "backspace", "backspace", "backspace", "backspace")
        self.assertIn("closed while you wrote", text)
        self.assertIn("Esc stop writing", text)
        self.press("enter")
        self.assertEqual(self.press("x", " "), [])
        self.click("recently closed")
        self.assertIn("not sent: wait, no", "\n".join(self.text))
        self.assertEqual(self.click(" copy "), [("text", "wait, no", ("copy draft", 1)), ("leave",)])

    def test_words_for_an_item_that_is_gone_wait_for_it(self):
        """As one its lane closed and handed to the lead: the board no longer has it."""
        self.draw(board(item(1)))
        self.press("down", "a")
        self.type("one")
        self.draw(board())
        self.assertEqual(self.press("m"), [("draft", 1, "onem")])
        self.assertEqual(self.press("s"), [("draft", 1, "onems")])
        for end in (lambda: self.view.on(Key("blur")), lambda: self.click("Nothing for you")):
            self.draw(board(item(1)))
            self.press("esc", "down", "a")
            self.draw(board())
            self.assertEqual([a for a, *_ in self.press("m")], ["draft"])
            end()
            self.assertEqual(self.press("m"), [("small",)])

    def test_a_click_elsewhere_ends_the_typing_and_keeps_the_text(self):
        self.draw(board(item(1), item(2, "Two")))
        self.press("down", "a")
        self.type("half")
        self.assertEqual(self.click("Two"), [])
        self.assertIsNone(self.view.field)
        self.assertIn("✎ half", "\n".join(self.text))


class Says(Drawn):
    def test_a_message_goes_with_his_next_act(self):
        self.view.said(4, "not saved")
        self.assertIn(" ! T4: not saved", self.draw(board(item(1))))
        self.click("Run it")
        self.assertNotIn("T4", "\n".join(self.text))

    def test_the_command_for_a_long_file_can_be_copied(self):
        command = "ssh pc cat ''\"'\"'/a b'\"'\"'' | pbcopy"
        self.view.said(4, "too long", command)
        self.draw(board(item(1)))
        self.assertIn("│ ssh pc cat", "\n".join(self.text))
        self.assertEqual(self.click("copy the command"), [("text", command, ("command",)), ("leave",)])
        self.view.copied("command")
        self.assertIn(" copied ", self.draw())

    def test_copied_shows_until_the_next_act(self):
        self.draw(board(item(1, copy="a"), item(2, copy="b")))
        self.view.copied("copy", 1)
        self.assertEqual(self.draw().count(" copied "), 1)
        self.click(" copy ")
        self.assertNotIn(" copied ", "\n".join(self.text))

    def test_a_list_with_nothing_in_it_is_nothing_to_copy(self):
        self.assertNotIn("copy", self.draw(board(item(1, copy=[""]), item(2, copy=""))))
        self.assertIn("copy", self.draw(board(item(1, copy=["a", "b"]))))

    def test_rows_are_filled_to_their_end(self):
        self.assertEqual(trayview.chop("x" * 92, 46), ["x" * 46] * 2)
        self.assertEqual(trayview.chop("你" * 5, 5), ["你你", "你你", "你"])

    def test_long_texts_do_not_hold_it_up(self):
        """0.1 s at most here takes under 10 ms on the PC it was written on."""
        self.view.opened.add(("open", 1))
        for text in ("x" * 200_000 + "é", "é" * 200_000, "a\n" * 100_000, "é b " * 50_000):
            self.draw(board(item(1, text=text[:20_000], copy=text)))
            took = []
            for _ in range(5):  # the best one, in time of its own: the machine may be busy
                start = time.process_time()
                self.draw()
                took.append(time.process_time() - start)
            self.assertLess(min(took), 0.1)

    def test_a_closed_item_of_a_lane_says_whose_it_was(self):
        self.view.opened.add(("closed",))
        text = self.draw(board(lane="lead", closed=[
            item(1, "Its own", state="closed", reason="done", lane="main"),
            item(2, "Theirs", state="closed", reason="done", lane="roles")]))
        self.assertIn("   Its own", text)
        self.assertIn("   roles: Theirs", text)

    def test_what_the_store_missed_is_named(self):
        self.draw(board(item(1), item(2, draft="same")))
        self.view.keep(1, "missed")
        self.view.missed[1] = "missed"
        self.view.keep(2, "other")
        self.assertEqual(self.view.unsaved(), [(1, "missed", "")])

    def test_the_lines_of_an_answer_are_not_glued_together(self):
        self.view.opened.add(("checked", ""))
        self.assertIn("yes use", self.draw(board(item(1, state="answered", answer="yes\nuse it"))))

    def test_what_makes_it_wide(self):
        for shown, want in ((board(), False), (None, False), (board(item(1)), True),
                            (board(item(1, "n", "note")), True), (board(item(1, state="ticked")), True),
                            (board(closed=[item(1, state="closed")]), False),
                            (board(lanes={"a": [item(1)]}), True),
                            (board(lanes={"a": [item(1, "n", "note"), item(2, state="ticked")]}), False)):
            self.assertEqual(self.view.has_items(shown), want, shown)


if __name__ == "__main__":
    unittest.main()
