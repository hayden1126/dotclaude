"""The Tray's pane (skills/tray/scripts/traypane.py): its rules on their own, and its life in a tmux
server of the test's own, where `sleep` stands for Claude. The second part needs the Bash sandbox
off, since it blocks tmux's socket, and skips without."""
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[2] / "skills/tray/scripts"
sys.path.insert(0, str(SCRIPTS))
import traydraw  # noqa: E402
import traylife  # noqa: E402
import traypane  # noqa: E402
import traystore  # noqa: E402
import trayterm  # noqa: E402
import trayview  # noqa: E402

TRAY_PANE = str(SCRIPTS / "tray-pane")
KEY = "0123456789ab"
PLACE = traypane.Place(window_width=200, columns=3, beside=(196, "%1"), before=frozenset({"%1"}),
                       after=(), is_active=False, is_zoomed=False, star="", title="", folder="/")


class Rules(unittest.TestCase):
    def test_how_wide_it_is_and_what_he_can_see(self):
        for change, wish, has_items, want in (
                ({}, None, True, (52, "open")),
                ({}, None, False, (3, "empty")),
                ({}, "open", False, (52, "empty")),
                ({}, "strip", True, (3, "strip")),
                ({}, "strip", False, (3, "strip")),  # its first item wouldn't open it
                ({"beside": (96, "%1")}, None, True, (52, "open")),
                ({"beside": (95, "%1")}, None, True, (3, "strip")),
                ({"beside": (95, "%1")}, None, False, (3, "strip")),
                ({"beside": (95, "%1")}, "open", True, (52, "open")),
                ({"beside": (40, "%1")}, "open", True, (42, "open")),  # it leaves that one a column
                ({"beside": (17, "%1")}, "open", True, (3, "strip")),  # too small to show anything
                ({"beside": None, "window_width": 99}, None, True, (3, "strip")),
                ({"is_zoomed": True}, None, True, (52, "strip")),
                ({"is_zoomed": True, "is_active": True}, None, True, (52, "open"))):
            with self.subTest(change=change, wish=wish, has_items=has_items):
                self.assertEqual(traypane.plan(PLACE._replace(**change), wish, 52, has_items), want)

    def test_how_long_the_size_he_chose_lasts(self):
        for wish, was, now, want in (
                ("open", (True, True), (True, True), "open"),
                ("open", (True, True), (False, True), None),   # wide again: as if he had never asked
                ("open", (False, True), (True, True), None),
                ("open", (False, False), (False, True), "open"),
                ("open", (False, True), (False, False), None),  # the last one is gone
                ("strip", (False, True), (True, False), "strip")):
            with self.subTest(wish=wish, was=was, now=now):
                pane = types.SimpleNamespace(wish=wish, was=was)
                traypane.Pane.keep_wish(pane, now)
                self.assertEqual((pane.wish, pane.was), (want, now))

    def test_settings_that_are_wrong_count_as_not_set(self):
        with tempfile.TemporaryDirectory() as home, \
                mock.patch.dict(os.environ, XDG_CONFIG_HOME=home):
            self.assertEqual(traylife.settings(), (None, False))
            os.mkdir(os.path.join(home, "dotclaude"))
            for text, want in (('host = "pc"\nicons = "plain"\n', ("pc", True)),
                               ("host = 5", (None, False)), ("host =", (None, False)),
                               ('icons = "nerd"', (None, False))):
                with open(os.path.join(home, "dotclaude", "tray.toml"), "w") as f:
                    f.write(text)
                self.assertEqual(traylife.settings(), want, text)

    def test_outside_tmux_there_is_no_pane(self):
        for env in ({}, {"TMUX": "/nowhere/sock,1,0"}, {"TMUX_PANE": "%1"},
                    {"TMUX": "/nowhere/sock,1,0", "TMUX_PANE": "%1"},
                    {"TMUX": "/nowhere/sock,1,0", "TMUX_PANE": "-x"}):
            p = subprocess.run([TRAY_PANE, "open", "{}"], capture_output=True, text=True,
                               env={"PATH": "/usr/bin:/bin", **env}, timeout=20)
            self.assertEqual((p.returncode, p.stderr), (traypane.NO_TMUX, ""), env)


class OnAStore(unittest.TestCase):
    """The pane with a store of its own and no tmux."""

    def setUp(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        for fake in (mock.patch.dict(os.environ, TMUX="/x,1,0", TMUX_PANE="%1", XDG_CONFIG_HOME=tmp),
                     mock.patch.object(traypane, "look_around", lambda *_: PLACE),
                     mock.patch.object(traypane, "tmux"), mock.patch.object(traylife, "tmux")):
            fake.start()
            self.addCleanup(fake.stop)
        Path(tmp, "lanes.toml").write_text("tray = true\n")
        self.d = traystore.connect(":memory:")
        self.addCleanup(self.d.close)
        at = traystore.At(f"{KEY}/lane-a", f"{tmp}/lanes.toml", f"{tmp}/.git")
        for title in ("Run it", "Then this"):
            traystore.op(self.d, at, "s", {"action": "add", "kind": "step", "title": title})
        screen = mock.Mock()
        screen.size.return_value = (52, 30)
        self.pane = traypane.Pane(self.d, at, "%2", "%1", screen)
        self.pane.look()
        self.pane.draw()

    def does(self, *events):
        for event in events:
            if self.pane.on(event):
                self.pane.look()
            self.pane.draw()

    def test_what_the_store_missed_stays_in_the_field_once_it_is_stored(self):
        """The next key goes on with it, and Enter sends it, before the store is looked at again."""
        self.does(trayterm.Key("down"), trayterm.Text("a"), trayterm.Text("run it"))
        with mock.patch.object(traystore, "keep_draft", side_effect=sqlite3.OperationalError):
            self.does(trayterm.Text(" on staging"))
        self.pane.beat = float("-inf")  # the next look is the one that tries again
        self.pane.look()
        self.pane.draw()
        self.assertEqual(self.pane.view.missed, set())
        self.does(trayterm.Text("!"), trayterm.Key("enter"))
        self.assertEqual([r["data"] for r in self.d.execute("select data from event where what='note'")],
                         ["run it on staging!"])

    def test_words_that_come_while_a_copy_waits_for_tmux_are_words(self):
        traystore.op(self.d, self.pane.at, "s", {"action": "edit", "id": 1, "rev": 1,
                                                "body": {"copy": "ls"}})
        self.pane.stamp = None
        self.pane.look()
        self.pane.draw()
        time.sleep(trayview.STILL)
        self.does(trayterm.Key("down"))

        def slow(*_):
            time.sleep(trayview.STILL + 0.1)
            return "on"
        with mock.patch.object(traylife, "tmux", slow):
            self.does(trayterm.Text("c"), trayterm.Text("an you look"), trayterm.Key("enter"))
        self.assertIsNotNone(self.pane.to_copy)
        self.assertEqual(self.d.execute("select count(*) from event where what='note'").fetchone()[0], 0)

    def test_enter_twice_while_the_store_is_slow_opens_the_field_and_sends_nothing(self):
        traystore.keep_draft(self.d, 1, "maybe not")
        self.pane.stamp = None
        self.pane.look()
        self.pane.draw()
        time.sleep(trayview.STILL)
        opened = traystore.opened

        def slow(*args):
            time.sleep(trayview.STILL + 0.1)
            opened(*args)
        self.does(trayterm.Key("down"), trayterm.Key("down"))
        with mock.patch.object(traystore, "opened", slow):
            self.does(trayterm.Key("enter"), trayterm.Key("enter"))
        self.assertEqual(self.pane.view.field, 1)
        self.assertEqual(self.d.execute("select count(*) from event where what='note'").fetchone()[0], 0)

    def test_a_key_pressed_twice_while_tmux_is_slow_acts_on_one_item(self):
        def slow(*_):
            time.sleep(trayview.STILL + 0.1)
            return PLACE
        time.sleep(trayview.STILL)  # the items have been there for a moment
        self.does(trayterm.Key("down"))
        self.pane.asked = float("-inf")
        with mock.patch.object(traypane, "look_around", slow):
            self.does(trayterm.Text(" "), trayterm.Text(" "))
        self.assertEqual(self.d.execute("select count(*) from event where what='tick'").fetchone()[0], 1)


class InTmux(unittest.TestCase):
    def setUp(self):
        if not shutil.which("tmux"):
            self.skipTest("tmux not installed")
        try:  # a socket's path has room for 108 bytes
            self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="tp-", dir="/tmp"))
        except OSError:
            self.skipTest("the Bash sandbox blocks tmux's socket; run outside it")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.sock = os.path.join(self.tmp, "s")
        self.work = os.path.join(self.tmp, "work")
        os.mkdir(self.work)
        self.config = os.path.join(self.tmp, "lanes.toml")
        self.switch(True)
        self.at = traystore.At(f"{KEY}/lane-a", self.config, os.path.join(self.tmp, ".git"))
        self.env = {"PATH": os.environ["PATH"], "HOME": self.tmp, "TERM": "xterm-256color",
                    "LANG": "C.UTF-8", "XDG_STATE_HOME": os.path.join(self.tmp, "state")}
        p = self.tmux("new-session", "-d", "-s", "t", "-x", "180", "-y", "30", "-c", self.work,
                      "-P", "-F", "#{pane_id}", "sleep", "600", check=False)
        if "Operation not permitted" in p.stderr:
            self.skipTest("the Bash sandbox blocks tmux's socket; run outside it")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.addCleanup(self.tmux, "kill-server", check=False)
        self.claude = p.stdout.strip()
        self.server = f"{self.sock},{self.show('#{pid}')}"
        with mock.patch.dict(os.environ, XDG_STATE_HOME=self.env["XDG_STATE_HOME"]):
            self.d = traystore.connect(traystore.store_path())
        self.addCleanup(self.d.close)
        self.program = TRAY_PANE
        self.attend()

    # ---- the world
    def switch(self, on):
        with open(self.config, "w") as f:
            f.write(f"tray = {str(on).lower()}\n")

    def tmux(self, *args, check=True):
        p = subprocess.run(["tmux", "-u", "-S", self.sock, "-f", "/dev/null", *args], env=self.env,
                           capture_output=True, text=True, timeout=20)
        if check:
            self.assertEqual(p.returncode, 0, (args, p.stderr))
        return p

    def show(self, fmt, pane=None):
        return self.tmux("display-message", "-p", "-t", pane or self.claude, fmt).stdout.strip("\n")

    def attend(self, ahead=0.0):
        """A session reads for the lane, and `ahead` seconds from now still does."""
        with traystore.transaction(self.d):
            self.d.execute("insert or replace into reader(scope,session,beat) values(?,?,?)",
                           (self.at.scope, "s", traystore.now() + ahead))

    def file(self, title="Run it", kind="step", **more):
        self.attend()
        return traystore.op(self.d, self.at, "s", {"action": "add", "kind": kind, "title": title,
                                                   **more})["id"]

    def open(self, claude=None):
        """What the plugin runs, under the Claude in that pane."""
        return subprocess.run([self.program, "open", self.at.text()], capture_output=True, text=True,
                              timeout=20, env={**self.env, "TMUX": f"{self.server},0",
                                               "TMUX_PANE": claude or self.claude})

    def wait(self, check, why, seconds=10.0):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if got := check():
                return got
            time.sleep(0.05)
        err = Path(self.env["XDG_STATE_HOME"], "dotclaude/tray/pane.err")
        self.fail(f"{why}\n{self.tmux('list-panes', '-a').stdout}"
                  f"{err.read_text() if err.exists() else ''}")

    def shows(self, claude=None):
        return traystore.pane_shows(self.d, self.at.scope, f"{self.server} {claude or self.claude}")

    def trays(self):
        rows = self.tmux("list-panes", "-a", "-F", "#{pane_id} #{@tray_of} #{pane_width}").stdout
        return {r.split()[0]: int(r.split()[2]) for r in rows.splitlines() if len(r.split()) == 3}

    def tray(self, *titles):
        """An open Tray with these items: its pane."""
        for title in titles:
            self.file(title)
        self.assertEqual(self.open().returncode, 0)
        want = "open" if titles else "empty"
        self.wait(lambda: self.shows() == want, f"never {want}")
        (pane,) = self.trays()
        return pane

    def screen(self, tray):
        return self.tmux("capture-pane", "-p", "-t", tray).stdout

    def see(self, tray, text):
        self.wait(lambda: text in self.screen(tray), f"{text!r} never showed")

    def keys(self, tray, *keys):
        self.tmux("send-keys", "-t", tray, *keys)

    def click(self, tray, text, nth=0):
        """A press where the text is, once nothing has moved there for a while."""
        time.sleep(trayview.STILL + 0.2)
        found = [(row.index(text) + 1, y + 1)
                 for y, row in enumerate(self.screen(tray).splitlines()) if text in row]
        self.assertGreater(len(found), nth, f"no {text!r}:\n{self.screen(tray)}")
        self.keys(tray, "-l", "\x1b[<0;{};{}M".format(*found[nth]))

    def item(self, number):
        return dict(self.d.execute("select * from item where id=?", (number,)).fetchone())

    def clipboard(self):
        return self.tmux("show-buffer", check=False).stdout


class Life(InTmux):
    def test_a_click_ticks_it_and_the_next_words_go_to_claude(self):
        item = self.file("Run it")
        tray = self.tray("Two")
        self.see(tray, "Run it")
        self.tmux("select-pane", "-t", tray)
        self.click(tray, trayview.NERD.box)
        self.wait(lambda: self.item(item)["state"] == "ticked", "not ticked")
        self.see(tray, "1 done, the session is checking")
        self.wait(lambda: self.show("#{pane_active}") == "1", "the focus stayed on the Tray")
        self.click(tray, trayview.NERD.undo)
        self.wait(lambda: self.item(item)["state"] == "open", "not taken back")

    def test_what_he_types_outlives_the_pane_until_it_is_sent(self):
        item = self.file("Which one?", kind="waiting")
        tray = self.tray("Two")
        self.see(tray, "Which one?")
        self.keys(tray, "Down", "a")
        self.keys(tray, "-l", "the secnd")
        self.see(tray, "the secnd")
        self.tmux("kill-pane", "-t", tray)
        self.assertEqual(self.open().returncode, 0)
        self.wait(lambda: self.trays() and self.shows() == "open", "no new one")
        (tray,) = self.trays()
        self.see(tray, "not sent")
        self.keys(tray, "Down", "a", "BSpace", "BSpace")
        self.keys(tray, "-l", "ond")
        self.see(tray, "the second")
        self.keys(tray, "Enter")
        self.wait(lambda: self.item(item)["state"] == "answered", "no answer")
        self.assertEqual(self.item(item)["answer"], "the second")

    def test_copying(self):
        long = Path(self.tmp, "long.txt")
        long.write_text("x\n" * 7000)
        self.file("Short", body={"copy": "ls -l\n"})
        self.file("Long file", body={"file": str(long)})
        self.file("Outside", body={"file": "/etc/hostname"})
        config = Path(self.tmp, "config/dotclaude")
        config.mkdir(parents=True)
        self.env["XDG_CONFIG_HOME"] = str(config.parent)
        tray = self.tray("Two")
        self.see(tray, "Outside")
        self.click(tray, "copy")
        self.see(tray, "set-clipboard")
        self.assertEqual(self.clipboard(), "")
        self.tmux("set-option", "-s", "set-clipboard", "on")
        self.click(tray, "copy")
        self.wait(lambda: self.clipboard() == "ls -l\n", "not copied")
        self.see(tray, "copied")
        self.click(tray, "copy", 1)  # the first one says copied
        self.wait(lambda: self.clipboard() == "/etc/hostname", "its path")
        self.click(tray, "copy", 1)
        self.see(tray, "With host in")
        (config / "tray.toml").write_text('host = "pc"\n')  # as it says, and then again
        self.click(tray, " copy ", 2)  # after the message's own and the first item's
        self.click(tray, "copy the command")
        self.wait(lambda: self.clipboard() == f"ssh pc cat {long} | pbcopy", "the command")
        long.write_text("short now\n")
        self.click(tray, " copy ", 1)
        self.wait(lambda: self.clipboard() == "short now\n", "the file")

    def test_a_file_that_changes_is_drawn_again_and_not_copied_unseen(self):
        path = Path(self.tmp, "a.sql")
        path.write_text("first")
        self.file("With a file", body={"file": str(path)})
        d, at = self.d, self.at._replace(common=os.path.join(self.tmp, ".git"))
        with mock.patch.dict(os.environ, TMUX=f"{self.server},0", TMUX_PANE=self.claude,
                             XDG_CONFIG_HOME=self.tmp):
            pane = traypane.Pane(d, at, self.claude, self.claude, mock.Mock())
            pane.board = traystore.board(d, at)
            pane.view.opened.add(("open", 1))
            pane.look_at_files(0)
            self.assertIn("first", "".join(pane.view.rows(pane.board, 52, 30)))
            self.tmux("set-option", "-s", "set-clipboard", "on")
            path.write_text("second")
            pane.do_copy(1)
            self.assertIsNone(pane.to_copy)
            self.assertIn("has just changed", pane.view.message)
            pane.look_at_files(0)
            self.assertIn("second", "".join(pane.view.rows(pane.board, 52, 30)))
            pane.do_copy(1)  # pressed twice: he can't have read it yet
            self.assertIsNone(pane.to_copy)
            path.unlink()
            pane.look_at_files(0)
            pane.changed.clear()
            path.write_text("third")  # drawn as gone, and there again
            pane.do_copy(1)
            self.assertIsNone(pane.to_copy)
            pane.look_at_files(0)  # this time it changed before he pressed
            pane.do_copy(1)
            self.assertIsNone(pane.to_copy)
            time.sleep(trayview.STILL)
            pane.do_copy(1)
            self.assertEqual(pane.to_copy[1], "third")

    def test_what_there_is_nothing_of_is_not_copied(self):
        path = Path(self.tmp, "empty")
        path.write_text("")
        self.file("With a file", body={"file": str(path)})
        with mock.patch.dict(os.environ, TMUX=f"{self.server},0", TMUX_PANE=self.claude,
                             XDG_CONFIG_HOME=self.tmp):
            pane = traypane.Pane(self.d, self.at, self.claude, self.claude, mock.Mock())
            pane.view.rows(traystore.board(self.d, self.at), 52, 30)
            pane.do_copy(1)
            self.assertIn("is empty", pane.view.message)
            pane.do_text("x" * 13_000, ("command",))
            self.assertIn("too long", pane.view.message)
            pane.too_long(1, "x", "ssh pc cat " + "y" * 13_000, True)
            self.assertIsNone(pane.view.command)
        self.assertIsNone(pane.to_copy)
        pane.screen.copy.assert_not_called()

    def test_what_the_store_missed_as_he_typed_is_stored_later(self):
        item = self.file("Run it")
        tray = self.tray("Two")
        self.see(tray, "Run it")
        self.keys(tray, "Down", "a")
        time.sleep(0.5)
        self.d.execute("begin immediate")
        self.keys(tray, "-l", "late")
        time.sleep(2.5)
        self.d.execute("rollback")
        self.attend()
        self.wait(lambda: self.d.execute("select text from draft where item=?", (item,)).fetchone(),
                  "it was never stored", 12)

    def test_a_strip_opens_with_a_click_and_shows_what_was_closed(self):
        item = self.file("Old thing")
        tray = self.tray("x")
        self.tmux("resize-window", "-t", "t", "-x", "90")
        self.wait(lambda: self.trays() == {tray: 3}, "not a strip")
        time.sleep(trayview.STILL + 0.2)
        self.keys(tray, "-l", "\x1b[<0;2;9M")
        self.wait(lambda: self.trays() == {tray: 52} and self.shows() == "open", "not open")
        self.tmux("resize-window", "-t", "t", "-x", "180")
        for number in (item, item + 1):
            self.attend()
            traystore.op(self.d, self.at, "s", {"action": "withdraw", "id": number, "rev": 1,
                                                "reason": "done"})
        self.wait(lambda: self.trays() == {tray: 3} and self.shows() == "empty", "not a strip again")
        self.keys(tray, "m")
        self.see(tray, "2 recently closed")
        time.sleep(trayview.STILL)
        self.keys(tray, "-l", "h\x1b[B\x1b[Bu")  # all in one read
        self.wait(lambda: self.item(item)["state"] == "open", "the older one wasn't opened again")

    def test_it_opens_beside_claude_and_leaves_him_there(self):
        tray = self.tray("Run it")
        self.wait(lambda: self.trays() == {tray: 52}, "not 52 wide")
        self.assertEqual(self.show("#{pane_active}"), "1")
        self.assertEqual(self.show("#{pane_current_path}", tray), "/")
        self.assertEqual(self.show("#{@tray_cwd}", tray), self.work)
        self.assertIn("Run it", self.tmux("capture-pane", "-p", "-t", tray).stdout)

    def test_the_first_item_opens_it_and_a_new_one_shows(self):
        tray = self.tray()
        self.wait(lambda: self.trays() == {tray: 3}, "an empty one is not a strip")
        self.file("First")
        self.wait(lambda: self.trays() == {tray: 52} and self.shows() == "open", "it stayed a strip")
        self.wait(lambda: "First" in self.tmux("capture-pane", "-p", "-t", tray).stdout, "not drawn")

    def test_it_copies_what_the_tab_bar_and_the_menus_read(self):
        tray = self.tray("x")
        self.tmux("select-pane", "-t", tray)
        ran = Path(self.tmp, "ran")
        with open(self.show("#{pane_tty}"), "w") as claude:  # as Claude sets it
            claude.write(f"\x1b]2;✳ export · #{{pane_id}} #(touch {ran}) x\x1b\\")
        self.wait(lambda: "export" in self.show("#{pane_title}"), "Claude's own title")
        self.tmux("set-option", "-p", "-t", self.claude, "@claude_star", "1")
        self.wait(lambda: self.show("#{pane_title}|#{@claude_star}", tray)
                  == self.show("#{pane_title}|1"), "title and star")
        self.assertIn("export", self.show("#{pane_title}", tray))
        self.assertFalse(ran.exists())
        self.tmux("set-option", "-pu", "-t", self.claude, "@claude_star")
        self.wait(lambda: self.show("#{@claude_star}", tray) == "", "the star stayed")
        self.assertEqual(self.show("#{@tray_of}", tray), self.claude)

    def test_a_narrow_window_makes_it_a_strip_and_a_wide_one_brings_it_back(self):
        tray = self.tray("x")
        self.wait(lambda: self.trays() == {tray: 52}, "not 52 wide")
        for columns, want in ((90, (3, "strip")), (140, (52, "open")), (100, (52, "open")),
                              (99, (3, "strip")), (220, (52, "open"))):
            self.tmux("resize-window", "-t", "t", "-x", str(columns))
            self.wait(lambda: (self.trays()[tray], self.shows()) == want, (columns, want))

    def columns(self):
        rows = self.tmux("list-panes", "-t", self.claude, "-F", "#{pane_id} #{pane_width}").stdout
        return {pane: int(size) for pane, size in map(str.split, rows.splitlines())}

    def gives_to_the_right(self) -> bool:
        """Whether this tmux gives a closed pane's columns to its right neighbour (layout.c,
        layout_destroy_cell). Up to 3.7 the left one gets them."""
        found = re.search(r"(\d+)\.(\d+)", self.tmux("-V").stdout)
        return tuple(map(int, found.groups())) >= (3, 8)

    def test_a_pane_to_the_right_of_it_keeps_its_columns(self):
        """And Claude gets its own back: from a strip that opens and closes, and from one killed."""
        self.tmux("resize-window", "-t", "t", "-x", "240")
        shell = self.tmux("split-window", "-dh", "-P", "-F", "#{pane_id}", "-t", self.claude,
                          "sleep", "600").stdout.strip()
        before = self.columns()
        room = before[self.claude]
        for _ in range(2):
            tray = self.tray()
            want = {self.claude: room - 4, tray: 3, shell: before[shell]}
            self.wait(lambda: self.columns() == want, (want, self.columns()))
            item = self.file("x")
            want = {self.claude: room - 53, tray: 52, shell: before[shell]}
            self.wait(lambda: self.columns() == want, (want, self.columns()))
            self.keys(tray, "w")
            want = {self.claude: room - 61, tray: 60, shell: before[shell]}
            self.wait(lambda: self.columns() == want, (want, self.columns()))
            traystore.op(self.d, self.at, "s", {"action": "withdraw", "id": item, "rev": 1,
                                                "reason": "done"})
            self.wait(lambda: self.columns()[tray] == 3, "not a strip again")
            self.tmux("kill-pane", "-t", tray)
            if self.gives_to_the_right():
                self.assertEqual(self.columns(), {self.claude: room - 4, shell: before[shell] + 4})
                self.tmux("resize-pane", "-t", self.claude, "-x", str(room))
            self.assertEqual(self.columns(), before)
        tray = self.tray("y")
        self.wait(lambda: self.columns()[tray] == 52, "not open")
        self.tmux("kill-pane", "-t", shell)  # its columns go to the Tray, which passes them on
        self.wait(lambda: self.columns() == {self.claude: 187, tray: 52}, "not back at 52")

    def split(self, *how):
        """Another pane, made from Claude's."""
        return self.tmux("split-window", "-d", *how, "-P", "-F", "#{pane_id}", "-t", self.claude,
                         "sleep", "600").stdout.strip()

    def test_claude_split_while_the_tray_is_there(self):
        """The Tray's columns are then the new pane's, and the pane to the right still keeps its own."""
        self.tmux("resize-window", "-t", "t", "-x", "240")
        shell = self.split("-h")
        tray = self.tray("x")
        self.wait(lambda: self.columns()[tray] == 52, "not open")
        kept = self.columns()[shell]
        new = self.split("-h")
        self.wait(lambda: self.columns()[tray] == 3, "too little room for Claude, and no strip", 15)
        self.assertEqual(self.columns()[shell], kept)
        self.keys(tray, "m")
        self.wait(lambda: self.columns()[tray] == 52, "not open")
        self.assertEqual(self.columns()[shell], kept)
        self.tmux("kill-pane", "-t", new)
        self.tmux("resize-window", "-t", "t", "-x", "241")
        self.wait(lambda: self.columns()[tray] == 52 and self.columns()[self.claude] > 60, "no room")

    def test_a_pane_that_closes_to_its_left_leaves_its_columns_to_claude(self):
        self.tmux("resize-window", "-t", "t", "-x", "180")
        tray = self.tray("x")
        self.wait(lambda: self.columns() == {self.claude: 127, tray: 52}, "not open")
        # Closed and widened in one go: what tmux 3.8 makes of the close alone, on any version.
        new = self.split("-h")
        time.sleep(traylife.ASK_IDLE + 1)  # the Tray has seen it
        self.tmux("kill-pane", "-t", new, ";", "resize-pane", "-t", tray, "-x", "116")
        self.wait(lambda: self.columns() == {self.claude: 127, tray: 52}, self.columns())
        self.tmux("resize-pane", "-t", tray, "-x", "70")  # his to drag, also when he then splits
        self.wait(lambda: self.columns()[tray] == 70, "not dragged")
        self.split("-v")
        time.sleep(traylife.ASK_IDLE + 1)
        self.assertEqual(self.columns()[tray], 70)

    def test_it_settles_in_every_layout(self):
        """Its own width decides nothing about how wide it should be."""
        self.file("x")
        for columns, where in ((240, ("-v", "-h")), (240, ("-v", "-hb")), (200, ("-h", "-v")),
                               (130, None), (110, ("-h",))):
            with self.subTest(columns=columns, where=where):
                self.tmux("resize-window", "-t", "t", "-x", str(columns))
                self.assertEqual(self.open().returncode, 0)
                self.wait(lambda: self.shows() in ("open", "strip"), "never up")
                (tray,) = self.trays()
                if where is None:  # to Claude's left
                    self.tmux("swap-pane", "-d", "-s", tray, "-t", self.claude)
                for how in where or ():
                    self.split(how)
                time.sleep(6)
                seen = set()
                for _ in range(40):
                    seen.add(self.columns()[tray])
                    time.sleep(0.05)
                self.assertEqual(len(seen), 1, seen)
                self.assertIn(self.shows(), ("open", "strip"))
                self.tmux("kill-pane", "-a", "-t", self.claude)
                self.wait(lambda: not self.trays(), "still there")

    def test_the_columns_of_a_pane_that_closes_to_its_right_are_passed_on(self):
        self.tmux("resize-window", "-t", "t", "-x", "300")
        self.split("-h")
        near = self.split("-h")
        self.assertEqual(self.open().returncode, 0)
        self.wait(lambda: self.shows() == "strip", "not a strip")
        (tray,) = self.trays()
        self.tmux("kill-pane", "-t", near)
        if self.gives_to_the_right():  # so there is nothing to pass on
            self.assertEqual(self.columns()[tray], 3)
        else:
            self.wait(lambda: self.columns()[tray] == 3 and self.columns()[self.claude] > 100,
                      "it kept them")
        self.assertEqual(sum(self.columns().values()), 300 - 2)

    def test_claude_in_a_row_of_its_own_beside_the_tray(self):
        """Claude split downwards and then sideways: its size moves the border to its left."""
        self.tmux("resize-window", "-t", "t", "-x", "240")
        shell = self.split("-h")
        tray = self.tray()
        self.wait(lambda: self.columns()[tray] == 3, "not a strip")
        below, left = self.split("-v"), self.split("-hb")
        before = self.columns()
        self.keys(tray, "m")
        self.wait(lambda: self.columns()[tray] == 52, "not open")
        got = self.columns()
        self.assertEqual((got[shell], got[below]), (before[shell], before[below] - 49))
        self.keys(tray, "m")
        self.wait(lambda: self.columns()[tray] == 3, "not a strip again")
        self.assertEqual(self.columns(), before | {left: self.columns()[left],
                                                   self.claude: self.columns()[self.claude]})

    def test_it_takes_nothing_from_a_pane_beyond_claude(self):
        self.tmux("resize-window", "-t", "t", "-x", "144")
        other = self.split("-hb", "-l", "100")
        self.assertEqual(self.open().returncode, 0)
        self.wait(lambda: self.shows() == "strip", "not a strip")
        (tray,) = self.trays()
        before = self.columns()
        self.assertEqual(before[tray], 3)
        self.keys(tray, "m")
        self.wait(lambda: self.columns()[self.claude] == 1, self.columns())
        self.assertEqual(self.columns()[other], before[other])
        self.keys(tray, "m")
        self.wait(lambda: self.columns() == before, (before, self.columns()))

    def test_a_narrow_claude_in_a_wide_window_gets_a_strip(self):
        self.tmux("split-window", "-dh", "-t", self.claude, "sleep", "600")
        self.file("x")
        self.assertEqual(self.open().returncode, 0)
        self.wait(lambda: self.shows() == "strip", "not a strip")
        self.assertEqual(self.columns()[self.claude], 86)

    def test_an_item_just_after_he_zoomed_leaves_his_zoom_alone(self):
        tray = self.tray()
        self.wait(lambda: self.trays() == {tray: 3}, "not a strip")
        for _ in range(3):  # wherever its looks at tmux are
            self.tmux("resize-pane", "-Z", "-t", self.claude)
            item = self.file("x")
            time.sleep(1.5)
            self.assertEqual(self.show("#{window_zoomed_flag}"), "1")
            self.tmux("resize-pane", "-Z", "-t", self.claude)
            self.wait(lambda: self.trays() == {tray: 52}, "not open")
            traystore.op(self.d, self.at, "s", {"action": "withdraw", "id": item, "rev": 1,
                                                "reason": "done"})
            self.wait(lambda: self.trays() == {tray: 3}, "not a strip again")

    def test_a_width_he_dragged_stays_until_the_window_changes(self):
        tray = self.tray("x")
        self.wait(lambda: self.trays() == {tray: 52}, "not 52 wide")
        self.tmux("resize-pane", "-t", tray, "-x", "70")
        time.sleep(1.5)
        self.assertEqual(self.trays(), {tray: 70})
        self.tmux("resize-window", "-t", "t", "-x", "200")
        self.wait(lambda: self.trays() == {tray: 52}, "not back at 52")

    def test_the_keys_that_change_its_size_and_the_ones_that_never_close_it(self):
        tray = self.tray("x")
        for key, want in (("w", 60), ("w", 44), ("w", 52), ("m", 3), ("m", 52)):
            self.tmux("send-keys", "-t", tray, key)
            self.wait(lambda: self.trays() == {tray: want}, (key, want))
        self.tmux("send-keys", "-t", tray, "C-c", "C-d", "C-z", "C-\\", "Escape", "q")
        time.sleep(1.2)
        self.assertEqual(self.trays(), {tray: 52})
        self.assertEqual(self.shows(), "open")

    def test_a_click_on_the_left_edge_makes_it_a_strip_at_every_width(self):
        item = self.file("Which one?", kind="waiting")
        tray = self.tray("x")
        self.see(tray, "Which one?")
        self.keys(tray, "Down", "a")
        self.keys(tray, "-l", "half a th")
        self.see(tray, "half a th")
        self.keys(tray, "Escape")

        def press(column, row):
            time.sleep(trayview.STILL + 0.2)
            self.keys(tray, "-l", f"\x1b[<0;{column};{row}M")
        for width, column, row in ((52, 1, 1), (60, 2, 30), (44, 1, 16)):
            with self.subTest(width=width):
                if width != 52:
                    self.keys(tray, "w")
                self.wait(lambda: self.trays() == {tray: width}, f"not {width} wide")
                press(traydraw.EDGE + 1, row)  # right beside the edge
                time.sleep(0.5)
                self.assertEqual(self.trays(), {tray: width})
                press(column, row)
                self.wait(lambda: self.trays() == {tray: 3}, "not a strip")
                press(2, row)
                self.wait(lambda: self.trays() == {tray: width}, "not open again")
        self.see(tray, "half a th")
        self.assertEqual(self.item(item)["state"], "open")

    def test_the_number_of_a_tab_by_its_window(self):
        other = self.tmux("new-window", "-d", "-t", "t:7", "-P", "-F", "#{window_id}", "sleep", "600")
        self.tmux("new-session", "-d", "-s", "elsewhere", "sleep", "600")
        with mock.patch.dict(os.environ, TMUX=f"{self.server},0"):
            self.assertEqual(traylife.tab_numbers(self.claude),
                             {self.show("#{window_id}"): 0, other.stdout.strip(): 7})
            self.assertEqual(traylife.tab_numbers("%99"), {})

    def test_claude_zoomed_hides_it(self):
        tray = self.tray("x")
        self.tmux("resize-pane", "-Z", "-t", self.claude)
        self.wait(lambda: self.shows() == "strip", "still counts as seen")
        self.tmux("resize-pane", "-Z", "-t", self.claude)
        self.wait(lambda: self.shows() == "open", "not seen again")
        self.assertEqual(self.trays(), {tray: 52})

    def test_opening_it_leaves_his_zoom_alone(self):
        self.tmux("split-window", "-d", "-t", self.claude, "sleep", "600")
        self.tmux("resize-pane", "-Z", "-t", self.claude)
        self.file("x")
        self.assertEqual(self.open().returncode, 0)
        self.wait(lambda: self.shows() == "strip", "never up")
        self.assertEqual(self.show("#{window_zoomed_flag} #{pane_active}"), "1 1")
        self.tmux("resize-pane", "-Z", "-t", self.claude)
        self.wait(lambda: self.shows() == "open" and list(self.trays().values()) == [52], "not open")

    def test_the_size_button_goes_by_what_he_sees(self):
        """After he dragged the border, too."""
        tray = self.tray("x")
        for dragged, want in ((15, 52), (3, 52)):
            self.tmux("resize-pane", "-t", tray, "-x", str(dragged))
            self.wait(lambda: self.trays() == {tray: dragged}, "not dragged")
            self.wait(lambda: self.shows() == "strip", "it says he sees more than the count")
            time.sleep(1)
            self.keys(tray, "m")
            self.wait(lambda: self.trays() == {tray: want}, (dragged, want))
        self.keys(tray, "m")
        self.wait(lambda: self.trays() == {tray: 3}, "not a strip")
        self.tmux("resize-pane", "-t", tray, "-x", "40")
        time.sleep(1)  # tmux passes a new size on a moment later
        self.see(tray, "For you")
        self.keys(tray, "m")
        self.wait(lambda: self.trays() == {tray: 3}, "it grew")

    def test_an_undo_that_is_refused_leaves_no_unsent_words(self):
        item = self.file("Pick", kind="waiting")
        traystore.hayden(self.d, KEY, {"do": "answer", "id": item, "rev": 1, "text": "Tabs"})
        pane = traypane.Pane(self.d, self.at, "%9", self.claude, mock.Mock())
        pane.board = traystore.board(self.d, self.at)
        pane.view.rows(pane.board, 52, 30)
        drafts = lambda: [tuple(r) for r in self.d.execute("select * from draft")]
        traystore.op(self.d, self.at, "s", {"action": "withdraw", "id": item, "rev": 2,
                                            "reason": "done"})
        pane.do_item("untick", item, 2)
        self.assertIn("Not saved", pane.view.message)
        self.assertEqual((drafts(), pane.view.drafts), ([], {}))
        pane.do_item("untick", item, 3)
        self.assertEqual(drafts(), [(item, "Tabs")])

    def test_a_character_of_a_width_nobody_expected_moves_no_row(self):
        """tmux counts some as wider than others do, and a click has to land on the row he sees."""
        with mock.patch.object(trayterm, "cell", lambda c: 1):
            rows = ["你" * 40, "second", *[""] * 27, "last"]
            screen = trayterm.Screen()
            with mock.patch.object(screen, "write", mock.Mock()) as write:
                screen.draw(rows)
        path = Path(self.tmp, "drawn")
        path.write_bytes(trayterm.ON + write.call_args[0][0])
        pane = self.tmux("new-window", "-P", "-F", "#{pane_id}", "-t", "t:",
                         f"stty raw; cat {path}; sleep 600").stdout.strip()
        self.tmux("resize-window", "-t", pane, "-x", "52", "-y", "30")
        self.tmux("respawn-pane", "-k", "-t", pane, f"stty raw; cat {path}; sleep 600")
        self.see(pane, "last")
        got = self.screen(pane).splitlines()
        self.assertEqual((got[1], got[29]), ("second", "last"))

    def test_it_closes_with_claude_and_the_tab_with_it(self):
        """What Shelve does, and an exit."""
        self.tmux("new-window", "-d", "-t", "t:", "sleep", "600")
        self.tray("x")
        self.tmux("kill-pane", "-t", self.claude)
        self.wait(lambda: not self.trays(), "it stayed", 3)
        self.assertEqual(len(self.tmux("list-windows", "-t", "t").stdout.splitlines()), 1)
        self.assertEqual(self.d.execute("select count(*) from pane").fetchone()[0], 0)

    def test_it_closes_when_claude_moves_to_another_window(self):
        self.tray("x")
        self.tmux("break-pane", "-d", "-s", self.claude)
        self.wait(lambda: not self.trays(), "it stayed")

    def test_it_closes_at_once_when_the_tray_is_switched_off(self):
        self.tray("x")
        self.switch(False)
        self.wait(lambda: not self.trays(), "it stayed", 3)

    def test_killed_it_is_gone_and_opens_again(self):
        tray = self.tray("x")
        self.tmux("kill-pane", "-t", tray)
        self.assertEqual(self.open().returncode, 0)
        self.wait(lambda: self.shows() == "open" and self.trays(), "no new one")
        self.assertNotIn(tray, self.trays())

    def test_one_that_hangs_is_started_again_in_its_place(self):
        tray = self.tray("x")
        self.tmux("respawn-pane", "-k", "-t", tray, "sleep", "600")  # it says nothing any more
        self.wait(lambda: self.shows() == "gone", "it still counts", 20)
        self.assertEqual(self.open().returncode, 0)
        self.wait(lambda: self.shows() == "open", "not open")
        self.assertEqual(list(self.trays()), [tray])

    def test_one_that_is_well_is_left_alone(self):
        """After a sleep of the machine it may look gone for a moment."""
        tray = self.tray("x")
        pid = self.show("#{pane_pid}", tray)
        self.assertEqual(self.open().returncode, 0)
        time.sleep(0.5)
        self.assertEqual(self.show("#{pane_pid}", tray), pid)

    def test_an_old_process_leaves_the_place_of_the_new_one_alone(self):
        """Both run in the same pane, since a respawn keeps its id."""
        with mock.patch.dict(os.environ, TMUX=f"{self.server},0", TMUX_PANE=self.claude):
            old, new = (mock.Mock(pid=n) for n in (1, 2))
            old, new = (traypane.place_name(self.claude, p.pid) for p in (old, new))
        self.assertTrue(traystore.pane_beat(self.d, self.at.scope, old, "b", "open", True))
        self.assertTrue(traystore.pane_beat(self.d, self.at.scope, new, "b", "open", True))
        traystore.pane_left(self.d, self.at.scope, old)
        self.assertIsNotNone(traystore.pane_row(self.d, self.at.scope))

    def test_a_folder_with_an_odd_name(self):
        work = os.path.join(self.tmp, "a #{pane_id};")
        os.mkdir(work)
        self.tmux("respawn-pane", "-k", "-t", self.claude, "-c", work.replace("#", "##")[:-1] + "\\;",
                  "sleep", "600")
        self.wait(lambda: self.show("#{pane_current_path}") == work, "the test's own folder")
        tray = self.tray("x")
        self.wait(lambda: self.show("#{@tray_cwd}", tray) == work, self.show("#{@tray_cwd}", tray))

    def test_the_lane_moves_to_another_tab_and_the_old_tray_closes(self):
        old = self.tray("x")
        other = self.tmux("new-window", "-d", "-t", "t:", "-c", self.work, "-P", "-F", "#{pane_id}",
                          "sleep", "600").stdout.strip()
        self.assertEqual(self.shows(other), "gone")
        self.assertEqual(self.open(other).returncode, 0)
        self.wait(lambda: self.shows(other) == "open" and old not in self.trays(), "two Trays", 15)
        self.assertEqual([self.show("#{@tray_of}", p) for p in self.trays()], [other])

    def test_a_narrow_window_opens_a_strip(self):
        self.tmux("resize-window", "-t", "t", "-x", "80")
        self.file("x")
        self.assertEqual(self.open().returncode, 0)
        self.wait(lambda: self.shows() == "strip", "not a strip")
        self.assertEqual(list(self.trays().values()), [3])

    def test_no_room_for_a_pane_is_a_failure_and_not_the_end_of_trying(self):
        self.tmux("resize-window", "-t", "t", "-x", "2")
        self.assertEqual(self.open().returncode, 1)

    def test_a_locked_store_neither_ends_it_nor_loses_its_place(self):
        tray = self.tray("x")
        self.d.execute("begin immediate")
        time.sleep(4)
        self.d.execute("rollback")
        self.attend()
        self.wait(lambda: self.shows() == "open", "it didn't come back")
        self.assertEqual(list(self.trays()), [tray])

    def test_nobody_reads_for_the_lane(self):
        """Through a /pass it stays, and then it closes. With 6 seconds here for its 30."""
        self.assertGreater(traypane.UNREAD, 2 * traystore.LEASE - 1)
        self.program = os.path.join(self.tmp, "tray-pane")
        with open(self.program, "w") as f:
            f.write(f"#!{sys.executable} -I\nimport sys\nsys.path.insert(0, {str(SCRIPTS)!r})\n"
                    f"import traypane\ntraypane.UNREAD, traypane.SELF = 6.0, {self.program!r}\n"
                    "sys.exit(traypane.main(sys.argv[1:]))\n")
        os.chmod(self.program, 0o755)
        tray = self.tray("x")
        for _ in range(2):
            self.attend(ahead=-traystore.LEASE - 1)
            time.sleep(4)
            self.assertEqual(list(self.trays()), [tray])
            self.attend()
            time.sleep(1)
        self.attend(ahead=-traystore.LEASE - 1)
        self.wait(lambda: not self.trays(), "it stayed", 12)


if __name__ == "__main__":
    unittest.main()
