"""The Tray's keys, its screen and the files it reads (skills/tray/scripts/{trayterm,trayfile}.py)."""
import base64
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills/tray/scripts"))
import trayfile  # noqa: E402
import trayterm  # noqa: E402
from trayterm import Key, Mouse, Text  # noqa: E402

TYPED = (
    (b"a", [Text("a")]), ("höh 你".encode(), [Text("höh 你")]),
    (b"\r", [Key("enter")]), (b"\t", [Key("tab")]), (b"\x7f", [Key("backspace")]),
    (b"\x03", [Key("ctrl-c")]), (b"\x04", [Key("ctrl-d")]),
    (b"\x1b[A", [Key("up")]), (b"\x1bOB", [Key("down")]), (b"\x1b[Z", [Key("back tab")]),
    (b"\x1b[I", [Key("focus")]), (b"\x1b[5~", [Key("page up")]),
    (b"\x1b[<0;1;1M", [Mouse("press", 0, 0)]), (b"\x1b[<0;52;40m", [Mouse("release", 51, 39)]),
    (b"\x1b[<35;5;6M", [Mouse("move", 4, 5)]), (b"\x1b[<64;5;6M", [Mouse("wheel up", 4, 5)]),
    (b"\x1b[<65;5;6M", [Mouse("wheel down", 4, 5)]),
    (b"\x1b[<2;5;6M", []), (b"\x1b[<16;5;6M", []),  # the right button, and ctrl with the left
    (b"\x1b[1;5C", []), (b"\x1b[?62;4c", []),       # nothing the Tray knows
    (b"\x1b[200~two\r\nlines\r\x1b[201~", [Text("two\nlines\n", is_paste=True)]),
    (b"\x1b[200~\x1b]52;c;x\x07 \xe2\x80\xae\x1b[201~", [Text("]52;c;x ", is_paste=True)]),
    (b"ab\x1b[Ac\r", [Text("ab"), Key("up"), Text("c"), Key("enter")]),
)


def typed(events):
    """Text that came in pieces, joined, as it is for whoever reads it."""
    out = []
    for e in events:
        if out and isinstance(e, Text) and isinstance(out[-1], Text) and not e.is_paste \
                and not out[-1].is_paste:
            e = Text(out.pop().text + e.text)
        out.append(e)
    return out


class Keys(unittest.TestCase):
    def test_each_key(self):
        for data, want in TYPED:
            with self.subTest(data=data):
                self.assertEqual(trayterm.Keys().feed(data), want)

    def test_cut_anywhere_it_reads_the_same(self):
        data = b"".join(data for data, _ in TYPED)
        want = typed([e for _, events in TYPED for e in events])
        for size in range(1, 12):
            keys = trayterm.Keys()
            got = [e for i in range(0, len(data), size) for e in keys.feed(data[i:i + size])]
            self.assertEqual(typed(got), want, size)

    def test_an_esc_is_the_key_once_nothing_follows(self):
        keys = trayterm.Keys()
        self.assertEqual(keys.feed(b"\x1b"), [])
        self.assertEqual(keys.late(), [Key("esc")])
        self.assertEqual(keys.late(), [])
        self.assertEqual(keys.feed(b"\x1b["), [])
        self.assertEqual(keys.late(), [])  # the start of something that never came
        self.assertEqual(keys.feed(b"a"), [Text("a")])

    def test_alt_with_a_key_is_nothing(self):
        """Not an Esc and the key: from a text he writes, that would end it and use the key on the
        item. Word by word on a Mac, and a Shift+Enter, come like this."""
        keys = trayterm.Keys()
        for data in (b"\x1bb", b"\x1b\x7f", b"\x1b\r", b"\x1b ", "\x1bö".encode(), b"\x1b\x1b[A",
                     b"\x1b\x1bOD"):
            with self.subTest(data=data):
                self.assertEqual(keys.feed(data + b"z"), [Text("z")])
                for cut in range(2, len(data)):
                    self.assertEqual(keys.feed(data[:cut]), [])
                    self.assertEqual(keys.feed(data[cut:] + b"z"), [Text("z")])

    def test_an_esc_goes_before_what_is_no_key(self):
        for data, want in ((b"\x1b[<0;1;1M", Mouse("press", 0, 0)), (b"\x1b[O", Key("blur")),
                           (b"\x1b[200~x\x1b[201~", Text("x", is_paste=True))):
            with self.subTest(data=data):
                self.assertEqual(trayterm.Keys().feed(b"\x1b" + data), [Key("esc"), want])
        keys = trayterm.Keys()
        self.assertEqual(keys.feed(b"\x1b\x1b") + keys.late(), [Key("esc")] * 2)
        self.assertEqual(keys.feed(b"\x1b\x1b\x1b") + keys.late(), [Key("esc")] * 3)

    def test_a_paste_that_pauses_stays_one_paste(self):
        keys = trayterm.Keys()
        self.assertEqual(keys.feed(b"\x1b[200~one \x1b[20"), [])
        self.assertEqual(keys.late(), [])
        self.assertEqual(keys.feed(b"1~x"), [Text("one ", is_paste=True), Text("x")])

    def test_a_huge_paste_is_cut_and_the_next_key_still_works(self):
        got = trayterm.Keys().feed(b"\x1b[200~" + b"x" * 10 ** 6 + b"\x1b[201~\r")
        self.assertEqual([len(got[0].text), got[1]], [trayterm.PASTE_MAX, Key("enter")])


class TheScreen(unittest.TestCase):
    def screen(self):
        screen = trayterm.Screen()
        self.sent = b""

        def write(fd, data):  # a terminal may take a part
            self.sent += bytes(data[:7])
            return len(data[:7])
        patch = mock.patch.object(trayterm.os, "write", write)
        patch.start()
        self.addCleanup(patch.stop)
        return screen

    def test_it_draws_only_what_changed(self):
        screen = self.screen()
        screen.draw(["a", "b"])
        for row in (b"\x1b[1;1H\x1b[0m\x1b[Ka", b"\x1b[2;1H\x1b[0m\x1b[Kb"):
            self.assertIn(row, self.sent)
        self.sent = b""
        screen.draw(["a", "b"])
        self.assertEqual(self.sent, b"")
        screen.draw(["a", "c"])  # his terminal may be far away, and the big window is all of it
        self.assertIn(b"\x1b[2;1H\x1b[0m\x1b[Kc", self.sent)
        self.assertNotIn(b"\x1b[1;1H", self.sent)
        for how in (screen.again, lambda: None):  # after a resize, or with a different number of rows
            how()
            self.sent = b""
            screen.draw(["a", "c"] if how == screen.again else ["a", "c", "d"])
            self.assertIn(b"\x1b[1;1H\x1b[0m\x1b[Ka", self.sent)

    def test_a_copy_names_the_clipboard_and_carries_the_text_whole(self):
        screen = self.screen()
        screen.copy("höh\n" * 900)
        self.assertTrue(self.sent.startswith(b"\x1b]52;c;") and self.sent.endswith(b"\x07"))
        self.assertEqual(base64.b64decode(self.sent[7:-1]).decode(), "höh\n" * 900)

    def test_the_longest_copy_is_under_what_mosh_passes(self):
        text = "ö" * (trayterm.COPY_MAX // 2)
        self.assertTrue(trayterm.fits(text))
        self.assertFalse(trayterm.fits(text + "x"))
        self.assertLess(len(b"\x1b]52;c;" + base64.b64encode(text.encode())), 16_384)

    def test_what_an_item_says_cannot_reach_the_terminal_as_a_command(self):
        for nasty in ("\x1b]52;c;eA==\x07", "\x9b2J", "a\rb", "a\u202eb", "a\u200bb", "\x7f", "\x00"):
            self.assertTrue(trayterm.safe(nasty).isprintable(), nasty)
        self.assertEqual(trayterm.safe("a\n\tb", keep="\n\t"), "a\n\tb")
        self.assertEqual(trayterm.Keys().feed("\x1b[200~Which\xa0plan\u3000b\x1b[201~".encode()), [Text("Which plan b", True)])

    def test_wide_and_combining_characters(self):
        for text, want in (("abc", 3), ("你好", 4), ("e\u0301", 1), ("", 0), ("✍☝🏋", 6), ("㉈䷀", 4),
                           ("\u1112\u1161", 2), ("⚠✓", 2)):
            self.assertEqual(trayterm.width(text), want, text)


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.lane, self.other = os.path.join(self.tmp, "lane"), os.path.join(self.tmp, "lane-b")
        for folder in (self.lane, self.other):
            os.mkdir(folder)
        self.secret = self.write("secret", "KEY", self.other)

    def write(self, name, text, folder=None):
        path = os.path.join(folder or self.lane, name)
        with open(path, "wb") as f:
            f.write(text if isinstance(text, bytes) else text.encode())
        return path

    def why(self, path):
        with self.assertRaises(trayfile.NotShown) as caught:
            trayfile.read(path, [self.lane])
        return str(caught.exception)

    def test_a_file_of_the_lane(self):
        path = self.write("a.sql", "select 1;\r\n\tö\n")
        got = trayfile.read(path, ["/nowhere", self.lane])
        self.assertEqual(got.text, "select 1;\r\n\tö\n")
        self.assertEqual(trayfile.read(path, [self.lane]), got)
        self.write("a.sql", "select 2;\r\n\tö\n")
        self.assertNotEqual(trayfile.read(path, [self.lane]).stamp, got.stamp)

    def test_a_link_inside_the_lane_is_followed_and_one_that_leads_out_is_not(self):
        self.write("a", "x")
        os.symlink("a", os.path.join(self.lane, "in"))
        self.assertEqual(trayfile.read(os.path.join(self.lane, "in"), [self.lane]).text, "x")
        os.symlink(self.secret, os.path.join(self.lane, "out"))
        os.symlink(self.other, os.path.join(self.lane, "dir"))
        for path in ("out", "dir/secret", "../lane-b/secret"):
            self.assertIn("outside", self.why(os.path.join(self.lane, path)), path)

    def test_a_folder_that_becomes_a_link_as_it_is_opened(self):
        os.mkdir(os.path.join(self.lane, "dir"))
        path = self.write("dir/secret", "x")
        real = os.open

        def swap(name, *args, **kw):
            os.rename(os.path.join(self.lane, "dir"), os.path.join(self.lane, "was"))
            os.symlink(self.other, os.path.join(self.lane, "dir"))
            return real(name, *args, **kw)
        with mock.patch.object(trayfile.os, "open", swap):
            self.assertIn("outside", self.why(path))

    def test_what_is_no_text_file(self):
        os.mkfifo(os.path.join(self.lane, "fifo"))
        os.mkdir(os.path.join(self.lane, "folder"))
        for name, why in (("fifo", "not a file"), ("folder", "not a file"), ("none", "no longer")):
            self.assertIn(why, self.why(os.path.join(self.lane, name)), name)
        for text, why in ((b"\xff\xfe", "not text"), (b"a\x1b[2Jb", "don't show"),
                          ("a\u202eb", "don't show"), (b"a\rb", "don't show"),
                          (b"x" * (trayfile.READ_MAX + 1), "too long")):
            self.assertIn(why, self.why(self.write("a", text)), text[:9])

    def test_a_file_it_may_not_read(self):
        path = self.write("a", "x")
        os.chmod(path, 0)
        self.assertIn("can't be read", self.why(path))

    def test_the_copy_command_survives_both_shells(self):
        """bash stands for both: `ssh` joins its arguments and gives them to a shell."""
        bin_dir = os.path.join(self.tmp, "bin")
        os.mkdir(bin_dir)
        for name, script in (("ssh", 'shift; exec bash -c "$*"'), ("pbcopy", "exec cat")):
            with open(os.path.join(bin_dir, name), "w") as f:
                f.write(f"#!/bin/bash\n{script}\n")
            os.chmod(os.path.join(bin_dir, name), 0o755)
        for name in ("plain.sql", "two words", "it's", '"$HOME" `id`', "$(id);x&y|z", "ö *?[a]!~"):
            command = trayfile.copy_command(self.write(name, f"<{name}>"), "pc")
            for shell in ("bash", "zsh"):
                if shutil.which(shell):
                    got = subprocess.run([shell, "-c", command], capture_output=True, text=True,
                                         env={"PATH": f"{bin_dir}:/usr/bin:/bin"})
                    self.assertEqual((got.stdout, got.stderr), (f"<{name}>", ""), command)
        self.assertEqual(trayfile.copy_command("/a/b.sql", "me@pc.lan"),
                         "ssh me@pc.lan cat /a/b.sql | pbcopy")

    def test_no_command_without_a_host_or_for_a_path_that_does_not_show(self):
        for path, host in (("/a", None), ("/a", ""), ("/a", "-oProxyCommand=x"), ("/a", "a b"),
                           ("/a", "a;b"), ("/a\nb", "pc"), ("/a\u202eb", "pc"), ("a", "pc")):
            self.assertIsNone(trayfile.copy_command(path, host), (path, host))


if __name__ == "__main__":
    unittest.main()
