"""The macOS re-launch block in every `#!/usr/bin/python3` script. On a Mac that path is Apple's
python 3.9, which can't run these scripts (tomllib is 3.11, `X | None` annotations 3.10, the
subagent policy needs 3.12). The block, placed before any other import, re-runs the script
under Homebrew's python; `-X dotclaude-reexec` marks the second run, so an old Homebrew python
stops with a message instead of looping. Off macOS it is one false comparison.

The block has to parse and run on 3.9, and so does everything before it. Python parses the
whole file first, so the scripts can't use 3.10+ syntax (match, except*) anywhere: checked here
on the AST, which the running 3.12 parser builds."""
import ast
import glob
import os
import sys
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

BLOCK = '''\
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
'''

# Scripts that keep the shebang without the block, and why: by file, and by dir for the lane
# tool and the tmux scripts, which macos-port PR 2 ports with the /proc readers (a dir, so a
# script another lane adds there, such as lock-guard's heavyguard.py, waits for PR 2 too).
EXEMPT = {
    "bin/chrome-bg": "WSL only (powershell.exe, wslpath)",
    "skills/pass/scripts/pass-respawn": "macos-port PR 2, with the /proc readers",
}
EXEMPT_DIRS = {
    "skills/lanes/scripts/": "macos-port PR 2, with the /proc readers",
    "tmux/": "macos-port PR 2, with the tmux scripts",
}


def exempt(rel):
    return rel in EXEMPT or rel.startswith(tuple(EXEMPT_DIRS))
PATTERNS = ("bin/*", "skills/*/scripts/*", "statusline/*", "hooks/*.py", "codex/*.py", "git/*.py",
            "*.py", "tmux/*")


def system_python_scripts():
    out = []
    for pat in PATTERNS:
        for path in glob.glob(os.path.join(REPO, pat)):
            if os.path.isfile(path):
                with open(path, "rb") as f:
                    if f.readline().startswith(b"#!/usr/bin/python3"):
                        out.append(os.path.relpath(path, REPO))
    return sorted(out)


def run_block(platform, version, present=(), xoptions=None, argv=("/x/tool", "a b")):
    """Exec BLOCK as a script's top would, with the platform, version, the Homebrew pythons
    that exist and the -X options faked. Returns (execv call or None, exit message or None)."""
    calls = []
    with mock.patch("sys.platform", platform), \
            mock.patch("sys.version_info", version), \
            mock.patch("sys._xoptions", dict(xoptions or {})), \
            mock.patch("sys.argv", list(argv)), \
            mock.patch("os.access", lambda p, mode: p in present), \
            mock.patch("os.execv", lambda p, args: calls.append((p, args))):
        try:
            exec(compile(BLOCK, "block", "exec"), {"__name__": "__main__"})
        except SystemExit as e:
            return (calls[0] if calls else None), str(e.code)
    return (calls[0] if calls else None), None


class Block(unittest.TestCase):
    def test_every_system_python_script_carries_the_block_first(self):
        scripts = system_python_scripts()
        self.assertGreater(len(scripts), 30)
        for rel in EXEMPT:
            self.assertIn(rel, scripts, "an exempt script moved or lost its shebang")
        for d in EXEMPT_DIRS:
            self.assertTrue(any(rel.startswith(d) for rel in scripts), d)
        for rel in scripts:
            if exempt(rel):
                continue
            with self.subTest(rel), open(os.path.join(REPO, rel), encoding="utf-8") as f:
                src = f.read()
                self.assertEqual(src.count(BLOCK), 1)
                body = ast.parse(src).body
                i = 0
                if body and isinstance(body[0], ast.Expr) and isinstance(
                        getattr(body[0], "value", None), ast.Constant):
                    i = 1  # the docstring
                while i < len(body) and isinstance(body[i], ast.ImportFrom) \
                        and body[i].module == "__future__":
                    i += 1
                first = ast.get_source_segment(src, body[i])
                self.assertEqual(first, "import sys", "the block must come before other code")
                self.assertIsInstance(body[i + 1], ast.If)
                self.assertIn("dotclaude-reexec", ast.get_source_segment(src, body[i + 1]))

    def test_no_script_uses_syntax_newer_than_3_9(self):
        for rel in system_python_scripts():
            with self.subTest(rel), open(os.path.join(REPO, rel), encoding="utf-8") as f:
                tree = ast.parse(f.read())
            newer = {type(n).__name__ for n in ast.walk(tree)
                     if type(n).__name__ in ("Match", "TryStar")}
            self.assertEqual(newer, set())

    def test_off_macos_or_on_a_new_python_nothing_happens(self):
        for platform, version in (("linux", (3, 9, 6)), ("linux", (3, 12, 3)),
                                  ("darwin", (3, 12, 0)), ("darwin", (3, 13, 1))):
            with self.subTest(platform=platform, version=version):
                self.assertEqual(run_block(platform, version, present=("/opt/homebrew/bin/python3",)),
                                 (None, None))

    def test_apple_s_python_re_runs_under_homebrew_s(self):
        brew, intel = "/opt/homebrew/bin/python3", "/usr/local/bin/python3"
        for present, want in (((brew, intel), brew), ((intel,), intel)):
            with self.subTest(present=present):
                call, _ = run_block("darwin", (3, 9, 6), present=present)
                self.assertEqual(call, (want, [want, "-I", "-X", "dotclaude-reexec",
                                               "/x/tool", "a b"]))

    def test_no_homebrew_python_stops_with_the_fix(self):
        call, msg = run_block("darwin", (3, 9, 6))
        self.assertIsNone(call)
        self.assertEqual(msg, "/x/tool: needs python3 3.12 or newer (brew install python)")

    def test_an_old_homebrew_python_stops_instead_of_looping(self):
        call, msg = run_block("darwin", (3, 11, 9), present=("/opt/homebrew/bin/python3",),
                              xoptions={"dotclaude-reexec": True})
        self.assertIsNone(call)
        self.assertIn("needs python3 3.12 or newer", msg)


if __name__ == "__main__":
    unittest.main()
