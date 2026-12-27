"""mac/: the Mac side of Alt+V, a key script iTerm2 runs on Ctrl+V and its installer (stdlib only).

The real zsh scripts run from a copy of mac/ whose one PATH line also names stand-ins: `osascript`
runs mac/*.js under node on fake macOS objects (fake_jxa.js) and logs notifications, and `ssh` runs
the remote command here, so uploads go through the real tmux/paste-inbox. That leaves iTerm2 and the
macOS calls themselves unproved: they need a real Mac."""
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.parse

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MAC = os.path.join(REPO, "mac")
FAKE = os.path.join(REPO, "tests", "setup", "fake_jxa.js")
NODE = shutil.which("node")
PATH_LINE = "export PATH=/usr/bin:/bin:/usr/sbin:/sbin"
PNG = "\x89PNG\r\n\x1a\n and the rest"
PASTE = b"\x1bv"        # Option+V, which the PC's tmux turns into the paste
CTRL_V = b"\x16"
HOST = "pc.example"
CTRL_V_KEY = "0x76-0x40000"

STUB_OSASCRIPT = """#!{python}
import json, os, sys
args = sys.argv[1:]
if args[:2] == ["-l", "JavaScript"]:
    os.execv({node!r}, [{node!r}, {fake!r}, *args[2:]])
script = []                     # options as getopt reads them: any leading argument with a dash
while args and args[0].startswith("-"):
    option = args.pop(0)
    if not option.startswith("-e"):
        sys.exit("osascript: illegal option " + option)
    script.append(option[2:] or args.pop(0))
if len(script) != 3:
    sys.exit("osascript: ran a line that isn't the script's: " + repr(script))
with open(os.environ["NOTES"], "a") as f:
    f.write(json.dumps(args[0]) + "\\n")
"""
STUB_LAUNCHCTL = """#!/bin/sh
[ "$*" = "getenv SSH_AUTH_SOCK" ] && echo /launchd/agent
"""
STUB_SSH = """#!{python}
import json, os, sys, time
with open(os.environ["SSH_LOG"], "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
if os.environ.get("AGENT") not in (None, os.environ.get("SSH_AUTH_SOCK")):
    sys.exit("ssh: Permission denied (publickey).")
if os.environ.get("SSH_DOWN"):
    sys.exit("ssh: connect to host pc.example port 22: Operation timed out")
if os.environ.get("SSH_SLOW"):
    time.sleep(1)
if os.environ.get("SSH_SILENT"):
    sys.exit(255)
os.chdir(os.environ["PC_HOME"])
os.execv("/bin/sh", ["/bin/sh", "-c", sys.argv[-1]])
"""


@unittest.skipUnless(shutil.which("zsh") and NODE, "needs zsh and node")
class MacPaste(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        for name in ("home", "scratch", "stubs", "pc/.local/bin", "docs"):
            os.makedirs(self.path(name))
        # the PC's python3 is a new one; a Mac's own /usr/bin/python3 is too old for paste-inbox
        with open(self.path("pc/.local/bin/paste-inbox"), "w") as f:
            f.write("#!/bin/sh\nexec %s -I %s \"$@\"\n" % (
                shlex.quote(sys.executable),
                shlex.quote(os.path.join(REPO, "tmux", "paste-inbox"))))
        os.chmod(self.path("pc/.local/bin/paste-inbox"), 0o755)
        for name, text in (("osascript", STUB_OSASCRIPT), ("ssh", STUB_SSH),
                           ("launchctl", STUB_LAUNCHCTL)):
            with open(self.path("stubs", name), "w") as f:
                f.write(text.format(python=sys.executable, node=NODE, fake=FAKE))
            os.chmod(self.path("stubs", name), 0o755)
        shutil.copytree(MAC, self.path("mac"))
        for name in ("pc-paste-key", "install-pc-paste"):
            with open(self.path("mac", name)) as f:
                text = f.read()
            self.assertEqual(text.count(PATH_LINE + "\n"), 1, name)
            with open(self.path("mac", name), "w") as f:
                f.write(text.replace(PATH_LINE, "export PATH=%s:/usr/bin:/bin"
                                     % self.path("stubs")))
        with open(self.path("mac", "host"), "w") as f:
            f.write(HOST + "\n")
        self.env = {"HOME": self.path("home"), "TMPDIR": self.path("scratch"),
                    "PATH": "/usr/bin:/bin", "HOST": "My_Mac.local",
                    "PC_HOME": self.path("pc"), "PASTE_INBOX_DIR": self.path("inbox"),
                    "NOTES": self.path("notes"), "SSH_LOG": self.path("ssh.log")}

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)

    def lines(self, name):
        try:
            with open(self.path(name)) as f:
                return [json.loads(line) for line in f]
        except FileNotFoundError:
            return []

    def inbox(self):
        """{name: bytes} of what the PC kept."""
        found = {}
        for name in os.listdir(self.path("inbox")) if os.path.isdir(self.path("inbox")) else []:
            with open(self.path("inbox", name), "rb") as f:
                found[name] = f.read()
        return found

    def tree(self, *parts):
        top = self.path(*parts)
        return sorted(os.path.relpath(os.path.join(d, n), top)
                      for d, _, names in os.walk(top) for n in names)


class Key(MacPaste):
    def press(self, clipboard=None, **env):
        """Ctrl+V with this clipboard: what iTerm2 would type. Never a word on stderr (iTerm2
        shows a warning for it), and nothing left in the temp folder."""
        mac = {"clipboard": clipboard or {}, "unwritable": env.pop("unwritable", False)}
        p = subprocess.run([self.path("mac", "pc-paste-key")], capture_output=True, timeout=60,
                           stdin=subprocess.DEVNULL,
                           env={**self.env, "FAKE_MAC": json.dumps(mac), **env})
        self.assertEqual(p.stderr, b"")
        self.assertEqual(os.listdir(self.path("scratch")), [])
        return p.stdout

    def copied(self, name, data=b"%PDF-1.7 body"):
        """A file on the Mac, as the clipboard holds it after Cmd+C in Finder: its URL, plus its
        name as text and its icon as a picture."""
        path = self.path("docs", name)
        with open(path, "wb") as f:
            f.write(data)
        return {"files": ["file://" + urllib.parse.quote(path)],
                "types": {"public.utf8-plain-text": name, "public.png": PNG}}

    def refused(self, clipboard, message, **env):
        """Nothing typed, nothing sent to the PC, one notification that says why."""
        self.assertEqual(self.press(clipboard, **env), b"")
        self.assertEqual(self.inbox(), {})
        notes = self.lines("notes")
        self.assertEqual(len(notes), 1, notes)
        self.assertRegex(notes[0], message)

    def test_a_screenshot_is_uploaded_then_pasted(self):
        self.assertEqual(self.press({"types": {"public.png": PNG}}), PASTE)
        (name, data), = self.inbox().items()
        self.assertRegex(name, r"^\d{8}T\d{6}Z-my-mac-[0-9a-f]{6}\.png$")
        self.assertEqual(data, PNG.encode("latin1"))
        self.assertEqual(self.lines("notes"), [])

    def test_a_picture_with_no_png_is_converted(self):
        self.assertEqual(self.press({"picture": "a photo"}), PASTE)
        (name, data), = self.inbox().items()
        self.assertTrue(name.endswith(".png"), name)
        self.assertIn(b"from tiff:a photo", data)

    def test_a_copied_file_keeps_its_name_and_beats_its_own_icon(self):
        self.assertEqual(self.press(self.copied("caf\u00e9 notes [1] \U0001f600.pdf")), PASTE)
        (name, data), = self.inbox().items()
        self.assertRegex(name, "^[^-]+-my-mac-[0-9a-f]{6}-caf\u00e9-notes-1\\.pdf$")
        self.assertEqual(data, b"%PDF-1.7 body")

    def test_a_long_name_stays_on_one_line(self):
        # GNU base64 wraps at 76 characters, and a line break would cut the remote command
        self.assertEqual(self.press(self.copied("n" * 120 + ".txt")), PASTE)
        self.assertIn("-nnn", next(iter(self.inbox())))

    def test_text_leaves_ctrl_v_as_it_was(self):
        for extra in ({}, {"public.png": PNG}):
            with self.subTest(extra=extra):
                self.assertEqual(self.press({"types": {"public.utf8-plain-text": "hi", **extra}}),
                                 CTRL_V)
        self.assertEqual((self.lines("ssh.log"), self.lines("notes")), ([], []))

    def test_an_empty_clipboard_leaves_ctrl_v_as_it_was(self):
        self.assertEqual(self.press(), CTRL_V)
        self.assertEqual((self.lines("ssh.log"), self.lines("notes")), ([], []))

    def test_several_files(self):
        clipboard = self.copied("a.pdf")
        clipboard["files"] *= 2
        self.refused(clipboard, "one file")

    def test_a_folder(self):
        self.refused({"files": ["file://" + self.path("docs")]}, "Folders")

    def test_a_file_that_is_gone(self):
        self.refused({"files": ["file:///gone.pdf"]}, "no longer there")
        os.unlink(self.path("notes"))
        self.refused({"files": ["file://" + self.path("docs", "missing.pdf")]}, "no longer there")

    def test_an_empty_file(self):
        self.refused(self.copied("a.txt", b""), "a.txt is empty")

    def test_a_name_that_looks_like_an_option_is_only_text(self):
        # osascript would run what follows -e, and refuse -d without showing anything
        for name in ("-eproperty x : (do shell script \"id\") -- ", "-draft.txt"):
            with self.subTest(name=name):
                self.refused(self.copied(name, b""), "is empty")
                os.unlink(self.path("notes"))

    def test_a_file_over_50_mb(self):
        clipboard = self.copied("big.mov")
        os.truncate(self.path("docs", "big.mov"), 50 * 1024 * 1024 + 1)
        self.refused(clipboard, "50 MB")
        self.assertEqual(self.lines("ssh.log"), [])

    @unittest.skipIf(os.geteuid() == 0, "root reads any file")
    def test_a_file_iterm2_may_not_read_names_the_setting(self):
        clipboard = self.copied("a.pdf")
        os.chmod(self.path("docs", "a.pdf"), 0)
        self.refused(clipboard, r"Can't read a\.pdf.*Privacy")

    def test_a_clipboard_that_cannot_be_read(self):
        self.refused({"types": {"public.png": PNG}}, "clipboard", unwritable=True)

    def test_an_unreachable_pc_types_nothing(self):
        self.refused({"types": {"public.png": PNG}}, "Not pasted: .*timed out", SSH_DOWN="1")

    def test_a_silent_ssh_failure_still_says_something(self):
        self.refused({"types": {"public.png": PNG}}, r"Not pasted: ssh.*255", SSH_SILENT="1")

    def test_an_upload_the_pc_refuses_types_nothing(self):
        self.refused(self.copied("fake.png", b"not a picture"), "Not pasted: .*named .png but not")

    def test_an_upload_iterm2_stops_listening_to_cleans_up(self):
        # closing the tab sends TERM; a second Ctrl+V only closes the first one's pipe
        for stop in (lambda p: p.terminate(), lambda p: p.stdout.close()):
            with self.subTest(stop=stop):
                self.stopped_mid_upload(stop)

    def stopped_mid_upload(self, stop):
        mac = {"clipboard": {"types": {"public.png": PNG}}}
        uploads = len(self.lines("ssh.log"))
        p = subprocess.Popen([self.path("mac", "pc-paste-key")], stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             env={**self.env, "FAKE_MAC": json.dumps(mac), "SSH_SLOW": "1"})
        deadline = time.monotonic() + 30
        while len(self.lines("ssh.log")) == uploads and time.monotonic() < deadline:
            time.sleep(0.02)
        stop(p)
        p.wait(timeout=30)
        self.assertEqual(b"" if p.stdout.closed else p.stdout.read(), b"")
        self.assertEqual(p.stderr.read(), b"")
        p.stdout.close()
        p.stderr.close()
        self.assertEqual(os.listdir(self.path("scratch")), [])

    def test_ssh_never_waits_for_a_person_or_a_dead_link(self):
        self.press({"types": {"public.png": PNG}})
        args, = self.lines("ssh.log")
        options = {args[i + 1] for i, a in enumerate(args) if a == "-o"}
        self.assertLessEqual({"BatchMode=yes", "ConnectTimeout=10", "ServerAliveInterval=5",
                              "ServerAliveCountMax=3", "ClearAllForwardings=yes",
                              "RemoteCommand=none", "ControlPath=none"}, options)
        self.assertIn("-T", args)
        self.assertEqual(args[-2], HOST)


class Install(MacPaste):
    DEST = "home/.local/share/pc-paste"
    PROFILES = "home/Library/Application Support/iTerm2/DynamicProfiles"
    DEFAULTS = {"Default Bookmark Guid": "D", "New Bookmarks": [
        {"Guid": "other", "Keyboard Map": {"0x1-0x0": {"Action": 1, "Text": ""}}},
        {"Guid": "D", "Keyboard Map": {"0xd-0x20000-0x24": {"Action": 11, "Text": "0xa"}}}]}

    def install(self, *args, version="3.7.10", defaults=None, **env):
        mac = {"version": version, "defaults": self.DEFAULTS if defaults is None else defaults}
        return subprocess.run([self.path("mac", "install-pc-paste"), *args], capture_output=True,
                              text=True, timeout=60, stdin=subprocess.DEVNULL,
                              env={**self.env, "FAKE_MAC": json.dumps(mac), **env})

    def installed(self, *args, **kw):
        """Install, and the one profile it wrote."""
        p = self.install(*args, **kw)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(os.listdir(self.path("scratch")), [])
        with open(self.path(self.PROFILES, "pc-paste.json")) as f:
            profile, = json.load(f)["Profiles"]
        return p, profile

    def refused(self, message, *args, **kw):
        p = self.install(*args, **kw)
        self.assertNotEqual(p.returncode, 0)
        self.assertRegex(p.stderr, message)
        self.assertEqual(self.tree("home"), [])
        return p

    def test_it_installs_copies_and_a_profile(self):
        p, profile = self.installed(HOST)
        self.assertEqual(self.tree("home"), [
            ".local/share/pc-paste/clipboard.js", ".local/share/pc-paste/host",
            ".local/share/pc-paste/pc-paste-key",
            "Library/Application Support/iTerm2/DynamicProfiles/pc-paste.json"])
        self.assertFalse(os.path.islink(self.path(self.DEST, "pc-paste-key")))
        self.assertEqual((profile["Name"], profile["Initial Text"], profile["Custom Command"],
                          profile["Shortcut"]), ("PC", "ssh " + HOST, "No", ""))
        self.assertIn("menu bar: Profiles > PC", p.stdout)
        self.assertEqual(self.inbox(), {})        # the check upload isn't kept
        self.assertIn("receive --check", self.lines("ssh.log")[0][-1])

    def test_the_key_runs_the_installed_script(self):
        # through sh -c, as iTerm2 runs it, from a home whose name needs quoting
        self.env["HOME"] = self.path("home", "it's me")
        os.mkdir(self.env["HOME"])
        self.assertEqual(self.install(HOST).returncode, 0)
        with open(os.path.join(self.env["HOME"], "Library/Application Support/iTerm2",
                               "DynamicProfiles/pc-paste.json")) as f:
            action = json.load(f)["Profiles"][0]["Keyboard Map"][CTRL_V_KEY]
        self.assertEqual(action["Action"], 35)    # iTerm2's Run Coprocess
        mac = {"clipboard": {"types": {"public.png": PNG}}}
        p = subprocess.run(["/bin/sh", "-c", action["Text"]], capture_output=True, timeout=60,
                           stdin=subprocess.DEVNULL,
                           env={**self.env, "FAKE_MAC": json.dumps(mac)})
        self.assertEqual((p.stdout, p.stderr), (PASTE, b""))
        self.assertEqual(self.lines("ssh.log")[-1][-2], HOST)

    def test_the_default_profiles_keys_come_along_without_its_ctrl_v(self):
        for old in ("0x76-0x40000", "0x76-0x40000-0x9", "0x76-0x40000-0x9-0x1", ":0x76:0x40000",
                    ":0x16:0x40000"):
            with self.subTest(old=old):
                keep = {"0xd-0x20000-0x24": {"Action": 11, "Text": "0xa"},
                        "0x76-0x100000-0x9": {"Action": 12, "Text": "Cmd+V"}}
                defaults = {"Default Bookmark Guid": "D", "New Bookmarks": [
                    {"Guid": "D", "Keyboard Map": {**keep, old: {"Action": 35, "Text": "/old"}}}]}
                p, profile = self.installed(HOST, defaults=defaults)
                ours = profile["Keyboard Map"].pop(CTRL_V_KEY)
                self.assertIn("pc-paste/pc-paste-key", ours["Text"])
                self.assertEqual(profile["Keyboard Map"], keep)
                self.assertRegex(p.stderr, "default profile.*Ctrl\\+V")

    def test_the_fonts_are_left_to_the_default_profile(self):
        # iTerm2 fills a missing key from the default profile, and a copy would win over a later
        # change there.
        fonts = {"Special Font Config": '{"version":2,"entries":[]}', "Use Non-ASCII Font": True,
                 "Normal Font": "Monaco 12"}
        _, profile = self.installed(HOST, defaults={"Default Bookmark Guid": "D",
                                                    "New Bookmarks": [{"Guid": "D", **fonts}]})
        self.assertEqual(set(profile), {"Name", "Guid", "Shortcut", "Custom Command",
                                        "Initial Text", "Keyboard Map"})

    def test_a_ctrl_v_in_the_keys_for_all_profiles_is_named(self):
        p, _ = self.installed(HOST, defaults={**self.DEFAULTS, "GlobalKeyMap": {
            "0x76-0x40000-0x9": {"Action": 35, "Text": "/old"}}})
        self.assertRegex(p.stderr, "Settings > Keys.*Ctrl\\+V")
        self.assertEqual(self.installed(HOST)[0].stderr, "")

    def test_a_default_profile_with_no_keys_of_its_own(self):
        _, profile = self.installed(HOST, defaults={"Default Bookmark Guid": "D",
                                                    "New Bookmarks": [{"Guid": "D"}]})
        self.assertEqual(list(profile["Keyboard Map"]), [CTRL_V_KEY])

    def test_a_rerun_changes_the_command_on_the_same_profile(self):
        _, first = self.installed(HOST, "--open", "ssh pc")
        _, second = self.installed("me@other", "--open", 'mosh --ssh="ssh -p 22" pc', "--name",
                                   "Work PC")
        self.assertEqual((second["Name"], second["Initial Text"]),
                         ("Work PC", 'mosh --ssh="ssh -p 22" pc'))
        self.assertEqual(first["Guid"], second["Guid"])
        with open(self.path(self.DEST, "host")) as f:
            self.assertEqual(f.read(), "me@other\n")

    def test_iterm2_never_sees_a_half_written_profile(self):
        # it reads every file in the folder but dotfiles, so the new one waits under a dot
        with open(self.path("stubs", "mv"), "w") as f:
            f.write('#!/bin/sh\nprintf \'"%s"\\n\' "$2" >> "$MV_LOG"\nexec /bin/mv "$@"\n')
        os.chmod(self.path("stubs", "mv"), 0o755)
        self.installed(HOST, MV_LOG=self.path("mv.log"))
        self.assertIn(self.path(self.PROFILES, ".pc-paste.json.new"), self.lines("mv.log"))

    @unittest.skipIf(os.geteuid() == 0, "root writes anywhere")
    def test_a_write_that_fails_changes_nothing(self):
        os.makedirs(self.path(self.PROFILES))
        os.chmod(self.path(self.PROFILES), 0o555)
        self.refused("can't write", HOST)
        os.chmod(self.path(self.PROFILES), 0o755)
        self.installed(HOST)
        before = self.tree("home")
        os.chmod(self.path(self.PROFILES), 0o555)
        p = self.install("other")
        os.chmod(self.path(self.PROFILES), 0o755)
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(self.tree("home"), before)
        with open(self.path(self.DEST, "host")) as f:
            self.assertEqual(f.read(), HOST + "\n")

    def test_an_interrupted_install_leaves_nothing_half_done(self):
        def stub(name, text):
            with open(self.path("stubs", name), "w") as f:
                f.write("#!/bin/sh\n" + text)
            os.chmod(self.path("stubs", name), 0o755)
        # while the new files are being written: as if it had not run
        stub("chmod", 'kill -TERM $PPID; exec /bin/chmod "$@"\n')
        self.assertNotEqual(self.install(HOST).returncode, 0)
        self.assertEqual((self.tree("home"), os.listdir(self.path("scratch"))), ([], []))
        # while they are being renamed: all of them land
        os.unlink(self.path("stubs", "chmod"))
        stub("mv", 'kill -TERM $PPID; exec /bin/mv "$@"\n')
        self.install(HOST)
        self.assertEqual(len(self.tree("home")), 4)
        self.assertEqual([n for n in self.tree("home") if n.endswith(".new")], [])

    def test_a_signal_during_the_cleanup_leaves_nothing(self):
        # Ctrl+C reaches the whole foreground group: the script and the rm it is running
        with open(self.path("stubs", "rm"), "w") as f:
            f.write('#!/bin/sh\n[ -e "$2/pc-paste.json" ] && kill -TERM $PPID $$\n'
                    'exec /bin/rm "$@"\n')
        os.chmod(self.path("stubs", "rm"), 0o755)
        self.install(HOST)
        self.assertEqual(os.listdir(self.path("scratch")), [])

    def test_output_nobody_reads_leaves_no_temp_folder(self):
        read, write = os.pipe()
        os.close(read)
        mac = {"version": "3.7.10", "defaults": self.DEFAULTS}
        with os.fdopen(write, "w") as out:
            subprocess.run([self.path("mac", "install-pc-paste"), HOST], stdout=out, timeout=60,
                           stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                           env={**self.env, "FAKE_MAC": json.dumps(mac)})
        self.assertEqual(os.listdir(self.path("scratch")), [])
        self.assertEqual(len(self.tree("home")), 4)

    def test_changing_the_host_says_to_close_open_tabs(self):
        # an open tab's key reads the new Host at once, while the tab still shows the old PC
        self.assertNotIn("Close", self.installed(HOST)[0].stdout)
        self.assertNotIn("Close", self.installed(HOST)[0].stdout)
        self.assertIn("Close", self.installed("other")[0].stdout)

    def test_bad_arguments(self):
        for args in ([], ["-oProxyCommand=x"], ["a b"], ["a;b"], [HOST, "extra"], [HOST, "--open"],
                     [HOST, "--open", ""], [HOST, "--open", "a\\(b)"], [HOST, "--open", "a\nb"],
                     [HOST, "--name", "a\\b"], [HOST, "--name", ""], [HOST, "--bogus"],
                     ["--uninstall", HOST]):
            with self.subTest(args=args):
                self.refused("install-pc-paste", *args)
        self.assertEqual(self.lines("ssh.log"), [])

    def test_a_pc_that_does_not_answer_installs_nothing(self):
        self.refused("timed out", HOST, SSH_DOWN="1")

    def test_the_check_uses_the_agent_iterm2_will_have(self):
        # not one that only this shell knows: the key would then fail on every press
        self.refused("Permission denied", HOST, AGENT="/shell/agent", SSH_AUTH_SOCK="/shell/agent")
        self.installed(HOST, AGENT="/launchd/agent", SSH_AUTH_SOCK="/shell/agent")

    def test_it_shows_a_notification_so_a_blocked_one_is_noticed_now(self):
        p, _ = self.installed(HOST)
        self.assertEqual(len(self.lines("notes")), 1)
        self.assertIn("Script Editor", p.stdout)

    def test_a_pc_without_paste_inbox_installs_nothing(self):
        os.unlink(self.path("pc/.local/bin/paste-inbox"))
        self.refused("setup-tmux.sh", HOST)

    def test_iterm2_missing_or_too_old_installs_nothing(self):
        self.refused("iTerm2 isn't installed", HOST, version=None)
        self.refused("3.5 or later", HOST, version="3.4.23")
        self.refused("Open iTerm2 once", HOST, defaults={})
        for version in ("3.5.0", "3.10.1", "4.0", "3.6.20261224-nightly"):
            self.assertEqual(self.install(HOST, version=version).returncode, 0, version)

    def test_our_own_profile_as_the_default_is_refused(self):
        _, profile = self.installed(HOST)
        self.install("--uninstall")
        self.refused("your default profile", HOST, defaults={
            "Default Bookmark Guid": profile["Guid"],
            "New Bookmarks": [{"Guid": profile["Guid"]}]})

    def test_uninstall_leaves_nothing_and_touches_nothing_else(self):
        os.makedirs(self.path(self.PROFILES))
        neighbour = os.path.join(self.PROFILES, "mine.json")
        with open(self.path(neighbour), "w") as f:
            f.write("{}")
        self.installed(HOST)
        for _ in range(2):                        # a second run finds nothing, and says so quietly
            p = self.install("--uninstall")
            self.assertEqual((p.returncode, p.stderr), (0, ""))
            self.assertEqual(self.tree("home"), [os.path.relpath(neighbour, "home")])
        self.assertFalse(os.path.exists(self.path(self.DEST)))
        self.assertIn("Close", p.stdout)


class Shipped(unittest.TestCase):
    def test_the_scripts_are_executable_and_parse(self):
        for name in ("pc-paste-key", "install-pc-paste"):
            path = os.path.join(MAC, name)
            self.assertTrue(os.access(path, os.X_OK), name)
            if shutil.which("zsh"):
                p = subprocess.run(["zsh", "-fn", path], capture_output=True, text=True)
                self.assertEqual((p.returncode, p.stderr), (0, ""), name)

    def test_no_tailnet_name_or_address_ships(self):
        for name in sorted(os.listdir(MAC)):
            with open(os.path.join(MAC, name), encoding="utf-8") as f:
                text = f.read()
            self.assertIsNone(re.search(r"ts\.net|\b\d+\.\d+\.\d+\.\d+\b", text), name)


if __name__ == "__main__":
    unittest.main()
