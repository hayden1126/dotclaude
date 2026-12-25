"""hooks/delete-guard.sh: deletes in sandbox-off Bash commands (stdlib only).

For a command run with dangerouslyDisableSandbox, a delete (rm, rmdir, shred, unlink, find
-delete) is denied when a path uses a variable the command didn't set (or one built from such), a
command substitution that would widen the path if it came back empty, starts with the output of
a command other than plain mktemp, is a top-level or home tree, or is relative after a cd into
one of those. A sandboxed command and every non-delete pass
untouched; delete_guard.py's docstring has the full rules. The first case
is the slip that prompted it: `rm -rf "$TMPDIR"/...` outside the sandbox, where $TMPDIR is /tmp."""
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import unittest

import _down

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOK = os.path.join(REPO, "hooks", "delete-guard.sh")


class DeleteGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.env = dict(os.environ, XDG_STATE_HOME=self.tmp, HOME="/home/u")

    def fire(self, command, off=True, raw=None):
        event = {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                 "tool_input": {"command": command, "dangerouslyDisableSandbox": off}}
        p = subprocess.run(["bash", HOOK], input=raw or json.dumps(event), capture_output=True,
                           text=True, env=self.env, timeout=10)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else None

    def log(self):
        try:
            with open(os.path.join(self.tmp, "dotclaude", "delete-guard.log")) as f:
                return f.read()
        except FileNotFoundError:
            return ""

    def denied(self, command):
        out = self.fire(command)
        return out is not None and out["permissionDecision"] == "deny"

    def test_the_tmpdir_slip_is_denied_with_the_reason(self):
        out = self.fire('cd /x && rm -rf "$TMPDIR"/replay "$TMPDIR"/fp.py')
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("$TMPDIR is plain /tmp", out["permissionDecisionReason"])
        self.assertIn("deny untrusted rm $TMPDIR/replay", self.log())

    def test_a_sandboxed_command_is_never_judged(self):
        self.assertIsNone(self.fire('rm -rf "$TMPDIR"/x', off=False))
        self.assertIsNone(self.fire("rm -rf ~/*", off=False))

    def test_unset_variables_are_denied(self):
        for command in ("rm -rf $T", "rm -f ${OUT}/a.txt", "git branch -d x && rm -rf $T/y",
                        "for d in a; do rm -rf $NOPE; done", "if true; then rm -rf $Q; fi",
                        "find $X -name '*.pyc' -delete", "rmdir $D", "shred -u $F",
                        "sudo rm -rf $Z", "FOO=1 rm -rf $BAR",
                        "TMPDIR=/x rm -rf \"$TMPDIR\"/y",       # a prefix assignment comes too late
                        "rm -rf \"$1\"/*", "set -- $NOPE; rm -rf $1",
                        "cd ~ && rm -rf \"$PWD\"",             # PWD moves with cd
                        "rm -rf ${HOME%/*}", "rm -rf ${X:-/tmp}/y"):
            with self.subTest(command=command):
                self.assertTrue(self.denied(command))

    def test_a_variable_built_from_an_unset_one_is_denied(self):
        for command in ('D="$TMPDIR/replay"; rm -rf "$D"', 'for f in "$TMPDIR"/*; do rm -rf "$f"; done',
                        'fresh="${TMPDIR:-/tmp}/x"; rm -rf "$fresh"', "X=$(pwd)/a; rm -rf $X",
                        "dir=$(mktemp -d); Y=$dir/a; rm -rf $Y"):
            with self.subTest(command=command):
                self.assertTrue(self.denied(command))

    def test_a_substitution_is_denied_when_empty_would_widen_the_path(self):
        for command in ("rm -rf \"$(mktemp -d)\"/x", "rm -rf $(git rev-parse --show-toplevel)/x",
                        "rm -rf `pwd`/x", "dir=$(mktemp -d); rm -rf \"$dir\"/*",
                        "dir=$(mktemp -d); rm -rf \"$dir\"*", "dir=$(mktemp); rm -rf \"$dir\"/../x"):
            with self.subTest(command=command):
                self.assertTrue(self.denied(command))
        # Empty, these only empty the argument or stay in the working directory.
        for command in ("rm -rf \"$(mktemp -d)\"", "rm -rf $(mktemp -d)",
                        "dir=$(mktemp -d \"$TMPDIR/x-XXXX\"); rm -rf \"$dir\"",
                        "dir=$(mktemp -d); rm -rf \"$dir\".txt"):
            with self.subTest(command=command):
                self.assertFalse(self.denied(command))

    def test_a_path_that_starts_with_a_commands_output_must_come_from_mktemp(self):
        for command in ("d=$(cd \"$(mktemp -d)\" && pwd -P); rm -rf \"$d\"",
                        "d=$(cd \"$X\" && pwd -P); rm -rf \"$d\"", "d=$(pwd); rm -rf \"$d\"",
                        "rm -rf \"$(cd \"$X\" && pwd)\"", "d=`cd \"$X\" && pwd`; rm -rf \"$d\"",
                        "rm -rf `pwd`", "rm -rf \"$(git rev-parse --show-toplevel)\"",
                        "d=$(dirname \"$f\"); rm -rf \"$d\"", "d=$(realpath .); rm -rf \"$d\"",
                        "d=$(echo $PWD); rm -rf \"$d\"", "find \"$(pwd)\" -name x -delete",
                        # The value is followed: a copy, export, a loop, $1, a suffix.
                        "d=$(pwd); e=\"$d\"; rm -rf \"$e\"", "export d=$(pwd); rm -rf \"$d\"",
                        "for d in $(pwd); do rm -rf \"$d\"; done",
                        "for d in $(pwd); do e=$d; rm -rf \"$e\"; done",
                        "d=$(pwd); for e in $d; do rm -rf \"$e\"; done",
                        "set -- $(cmd); rm -rf \"$1\"", "f=$(ls x); rm -f \"${f}_old\"",
                        "f=\"$(ls x)_old\"; rm -f \"$f\"",
                        # ${d:?} stops on an empty value only.
                        "d=$(pwd); rm -rf \"${d:?}\"", "d=$(pwd); rm -rf \"${d:?}\"/*",
                        "d=$(pwd); rm -rf \"${d:?}/build\"",
                        # A later assignment may not run, or ends with its subshell.
                        "d=$(pwd); [ -n \"$d\" ] || d=$(mktemp -d); rm -rf \"$d\"",
                        "if a; then d=$(pwd); else d=/a/b; fi; rm -rf \"$d\"",
                        "d=$(pwd); (d=/tmp/claude-1000/x); rm -rf \"$d\"",
                        "d=; d+=$(pwd); rm -rf \"$d\"", "d=$(pwd); d+=/a; rm -rf \"$d\"",
                        "d=~/code; [ -d x ] && d+=/x; rm -rf \"$d\"",
                        "d=${D:-$(pwd)}; [ -d \"$d\" ] || d=/a/b; rm -rf \"$d\"",
                        "set -- $(pwd); for d; do rm -rf \"$d\"; done",
                        "for d; do rm -rf \"$d\"; done",             # $@, which nothing set
                        # $( and a subshell, not arithmetic.
                        "d=$((git rev-parse --show-toplevel || pwd) 2>/dev/null); rm -rf \"$d\"",
                        "rm -rf \"$((cd \"$X\"; pwd) | head -1)\"",
                        "d=$((mktemp -d 2>/dev/null) || pwd); rm -rf \"$d\"",
                        "cd \"$X\" && d=$((mktemp -d) || pwd); rm -rf \"$d\"",
                        # Under an untrusted cd, a relative path is denied, this form's too.
                        "cd \"$X\"; a=x$((b) | c); rm -rf \"$a\"",
                        "out=$((cd /a && make) && rm -rf ~/code 2>&1)",
                        "d=\"${D:-$((a || b) 2>&1)}\"; [ -d \"$d\" ] || d=/a/b; rm -rf \"$d\"",
                        # What comes before the output can be empty, or is a brace list.
                        "d=\"$X$(pwd)/a\"; [ -d \"$d\" ] || d=/a/b; rm -rf \"$d\"",
                        "e=$X; d=\"$e$(pwd)/a\"; [ -d \"$d\" ] || d=/a/b; rm -rf \"$d\"",
                        "e=; rm -rf \"$e$(pwd)\"", "e=$(mktemp); rm -rf \"$e$(pwd)\"",
                        # ${e?} stops on an unset value only.
                        "e=; rm -rf \"${e?}$(pwd)/x\"", "d=$(mktemp -d); rm -rf \"${d?}$(pwd)\"",
                        "d=$(mktemp -d); rm -rf \"${d?}/x\"", "d=$(mktemp -d); rm -rf \"${d?no}/x\"",
                        "rm -rf \"$(mktemp)$(pwd)\"", "rm -rf {/a/b,$(pwd)}",
                        "e=; for d in $(ls); do rm -rf \"$e$d\"; done",
                        "for d in $(ls); do rm -rf {/a/b,$d}; done",
                        # It can still come back empty and widen a path it ends.
                        "d=$(cmd); e=$d; rm -rf \"$HOME/$e\"", "set -- $(cmd); rm -rf \"$HOME/$1\"",
                        "set -- $(mktemp -d); rm -rf \"$HOME/$1\"",
                        "d=$(cmd); set -- \"$d\"; rm -rf \"$HOME/$1\"",
                        "set -- x$(cmd); rm -rf \"$HOME/$2\"",   # split at its blanks
                        "X=$(cmd)/a; rm -rf \"/b/$X\"",
                        # Every command of the substitution has to be mktemp.
                        "d=$(mktemp -d; pwd); rm -rf \"$d\"", "d=$(mktemp -d || pwd); rm -rf \"$d\"",
                        "d=$(TMPDIR=/x); rm -rf \"$d\"", "d=$(); rm -rf \"$d\"",
                        "d=$(echo mktemp -d); rm -rf \"$d\"",
                        "d=$(pwd # don't\n); rm -rf \"$d\"",
                        "d=`mktemp -d \"x`; rm -rf \"$d\"",         # it won't parse
                        # A cd into one moves the relative deletes after it.
                        "for d in $(ls); do cd \"$d\" && rm -rf *; done",
                        "d=$(pwd); cd \"${d:?}\" && rm -rf build",
                        "d=$(cmd); cd \"x$d\" && rm -rf build"):
            with self.subTest(command=command):
                self.assertTrue(self.denied(command))
        for command in ("d=$(mktemp -d); rm -rf \"$d\"", "d=`mktemp -d`; rm -rf \"$d\"",
                        "d=$(mktemp -d /tmp/x.XXXX 2>/dev/null || mktemp -d); rm -rf \"$d\"",
                        "d=$(TMPDIR=/x /usr/bin/mktemp -d); rm -rf \"$d\"",
                        "d=$(mktemp -d \"$(pwd)/x.XXXX\"); e=$d; rm -rf \"$e\"",
                        "d=$(mktemp -d) && node \"$(cd \"$d\" && pwd -P)/a.mjs\"; rm -rf \"$d\"",
                        "for d in $(mktemp -d); do rm -rf \"$d\"; done",
                        "d=$(pwd); echo \"$d\"; rm -rf /tmp/claude-1000/x",
                        "d=/tmp/claude-1000; d+=/x; rm -rf \"$d\"",
                        "d=/tmp/claude-1000/x; d+=$(date +%s); rm -rf \"$d\"",
                        "set -- /a/b /a/c; for d; do rm -rf \"$d\"; done",
                        "d=$((mktemp -d) 2>/dev/null); rm -rf \"$d\"",
                        "n=$(((1 + 2) * 3)); rm -rf \"/tmp/claude-1000/x$n\"",
                        # Brace lists are expanded only as far as they are judged.
                        "for i in $(seq 3); do J=\"$i " + "{a,b}" * 40 + "\"; done; "
                        "rm -rf /tmp/claude-1000/x",
                        "J='" + '{"a":1,"b":2},' * 1200 + "'; rm -rf /tmp/claude-1000/x",
                        "J='{\"d\":\"$X\",\"i\":[" + '{"a":1,"b":2},' * 1200 + "]}'; "
                        "rm -rf /tmp/claude-1000/x",
                        # A literal start keeps the output inside it.
                        "rm -rf /tmp/claude-1000/x-$(date +%s)",
                        "f=/tmp/claude-1000/x-$(date +%s); rm -rf \"$f\"",
                        "p=/tmp/claude-1000/x-$(date +%s); rm -rf \"$p$(cmd)\"",
                        "f=$(ls x); rm -f \"/a/b/$f.txt\"",
                        "f=\"$HOME$(cmd).txt\"; f=/a/b; rm -f \"$f\"",
                        "d=$(mktemp -d); rm -rf \"${d?}\"", "d=/a/b; rm -rf \"${d?}/x\"",
                        "d=$(mktemp -d); s=$(date +%s); rm -rf \"${d:?}$s\"",
                        "for f in $(ls /a/b); do rm -f \"/a/b/$f\"; done"):
            with self.subTest(command=command):
                self.assertFalse(self.denied(command))

    def test_an_output_deny_names_the_rule_and_shows_the_path_as_written(self):
        out = self.fire('rm -rf "$(git rev-parse --show-toplevel)"')
        self.assertIn("deletes $(...), built from the output of a command other than plain mktemp",
                      out["permissionDecisionReason"])
        self.assertIn("deny untrusted rm $(...)", self.log())
        self.fire("rm -rf $((a; b) | c)")
        self.assertNotIn("%", self.log())

    def test_the_parse_survives_shell_layout(self):
        for command in ("rm -rf \\\n  \"$TMPDIR\"/replay",            # a line continuation
                        "rm -rf \\\n  ~/",
                        "# clean up (don't keep it)\nrm -rf \"$TMPDIR\"/replay",
                        "ls # list\nrm -rf $T",
                        "sudo -u x rm -rf $Q", "env -i rm -rf $Q", "timeout 60 rm -rf $Q",
                        "\\rm -rf $Q", "/bin/rm -rf $Q",
                        "find $Q -exec /bin/rm {} \\;", "find $Q -execdir rm {} +"):
            with self.subTest(command=command):
                self.assertTrue(self.denied(command))
        # Each layout must parse, not fail open: a safe delete passes, and an unsafe one on the
        # next line is still caught.
        for command in ("echo $((1<<3)); rm -rf /tmp/claude-1000/x",
                        "(( y = 1<<3 )); rm -rf /tmp/claude-1000/x",
                        "cat <<< \"$X\"; rm -f /tmp/claude-1000/y",
                        "echo \"# not a comment $X\"; rm -f /tmp/claude-1000/z",
                        "x=$(gh run list --jq '.[] | \"\\(.status)\"'); rm -f /tmp/claude-1000/w",
                        "python3 -c 'print(1<<n)'; rm -f /tmp/claude-1000/v",
                        "printf $'it\\'s\\n'; rm -f /tmp/claude-1000/u; echo don\\'t",
                        "x=$(ls # don't\n); rm -f /tmp/claude-1000/t",
                        "cat <<'EOF' > f\nrm -rf $NOPE\nEOF\nrm -f /tmp/claude-1000/s",
                        # A PR body: a heredoc with apostrophes inside "$(...)".
                        "gh pr create --body \"$(cat <<'EOF'\nthe payload's type\nEOF\n)\"; "
                        "rm -f /tmp/claude-1000/r"):
            with self.subTest(command=command):
                self.assertFalse(self.denied(command))
                self.assertTrue(self.denied(command + "\nrm -rf \"$TMPDIR\"/x"))

    def test_a_wrapper_options_argument_is_never_the_command(self):
        # Review round 1: the shared walk read `sudo -R /x rm -rf ~` as the command /x. After an
        # option the tables don't know, the next word is skipped unless it is a deleter, as
        # before the extraction; an option word is never another option's argument.
        for command in ("sudo -R /x rm -rf ~", "sudo --chroot /x rm -rf ~",
                        "sudo --chroot=/x rm -rf ~", "sudo -c cls rm -rf ~",
                        "sudo --login-class cls rm -rf ~", "sudo -a style rm -rf ~",
                        "sudo -D /d -g grp -h host -p pr -r role -t type -T 5 -U u -C 3 rm -rf ~",
                        "doas -a style rm -rf ~", "doas -C /etc/doas.conf rm -rf ~",
                        "doas -u root rm -rf ~", "env -u X -C /d -S 'a b' rm -rf ~",
                        "sudo --some-new-flag /x rm -rf ~", "sudo -E -u root rm -rf ~",
                        "sudo -Eu root rm -rf ~", "sudo -uroot rm -rf ~", "sudo -E rm -rf ~"):
            with self.subTest(command=command):
                self.assertTrue(self.denied(command))

    def test_values_are_followed_through_loops_braces_cd_and_reassignment(self):
        for command in ("for d in ~/*; do rm -rf \"$d\"; done", "set -- ~; rm -rf \"$1\"",
                        "rm -rf ~/{code,vault}", "rm -rf /{tmp,var}",
                        "set -- $(cmd); job=$1; rm -rf \"$job\"/*",
                        "rm -rf \"$HOME/$(cat name)\"", "d=$(mktemp -d); rm -rf \"$HOME/$d\"",
                        "R=~/code; d=$(cmd); rm -rf \"$R/$d\"", "HOME=$TMPDIR; rm -rf $HOME/x",
                        "cd \"$TMPDIR\" && rm -rf ./*", "cd && rm -rf *", "find -L $Q -delete",
                        "rm -rf \"\" \"$TMPDIR\"/x", "sudo nice rm -rf $Q"):
            with self.subTest(command=command):
                self.assertTrue(self.denied(command))
        for command in ("sudo git rm -r --cached $X",                 # git rm, not rm
                        "p=/tmp/claude-1000/run; rm -rf \"$p$(date +%s)\"",
                        "X=/a; rm -f \"$X$((1))\"", "set -- $(mktemp -d); rm -rf \"$1\"",
                        "cd /tmp/claude-1000/x && rm -rf ./*"):
            with self.subTest(command=command):
                self.assertFalse(self.denied(command))

    def test_common_agent_shapes(self):
        # Final review (2026-10-06): loops after a cd, blank lines from read, prefix cleanups,
        # ${X:?}, arrays and filtered finds.
        for command in ("cd \"$TMPDIR\" && for f in *; do rm -rf \"$f\"; done",
                        "cd /tmp && for f in *; do rm -rf \"$f\"; done",
                        "while read -r d; do rm -rf \"$d\"/*; done < dirs.txt",
                        "cd \"$(mktemp -d)\" && rm -rf *", "timeout 30s rm -rf $X",
                        "rm -rf /mnt/c/Users/hayde", "find ~/code -exec rm -rf {} +",
                        "cd ~ && cd code && rm -rf *"):
            with self.subTest(command=command):
                self.assertTrue(self.denied(command))
        for command in ("rm -rf /tmp/pytest-*", "rm -f /tmp/*.log", "rm -rf ~/scratch/old-*",
                        "cd /tmp && rm -rf claude-test-*", "dir=/x/y; rm -rf \"${dir:?}\"/*",
                        "d=$(mktemp -d); rm -rf \"${d:?}\"/build",
                        "files=(a.txt b.txt); rm -f \"${files[@]}\"",
                        "find /tmp -maxdepth 1 -name 'pytest-*' -exec rm -rf {} +",
                        "find ~/code -name __pycache__ -exec rm -rf {} +",
                        "mkdir -p /x/y && cd $_ && rm -rf z",
                        "cd /tmp/claude-1000/w && for f in *; do rm -rf \"$f\"; done"):
            with self.subTest(command=command):
                self.assertFalse(self.denied(command))

    def test_variables_the_command_sets_are_fine(self):
        for command in ("S=/tmp/claude-1000/x; rm -rf $S/a", "export S=/a/b && rm -rf \"$S\"",
                        "for d in a b; do rm -rf $d; done",
                        "while read f; do rm -f \"$f\"; done < list",
                        "for pair in \"a b\"; do set -- $pair; job=$1; rm -f -- \"/c/$job.done\"; done",
                        "rm -rf $HOME/.cache/foo", "rm -f /tmp/x.$$"):
            with self.subTest(command=command):
                self.assertFalse(self.denied(command))

    def test_catastrophic_targets_are_denied(self):
        for command in ("rm -rf ~", "rm -rf ~/", "rm -rf ~/*", "rm -rf /tmp/*", "rm -rf /",
                        "rm -rf $HOME", "rm -rf ~/.claude", "rm -rf /home/u/code",
                        "S=/tmp; rm -rf $S/*", "rm -rf /mnt/c/Users", "S=/; rm -rf $S/*",
                        "rm -rf ~/.*", "rm -rf ~/**", "rm -rf /tmp/?*", "nice rm -rf ~/*"):
            with self.subTest(command=command):
                self.assertTrue(self.denied(command))

    def test_macos_roots_are_catastrophic_only_on_darwin(self):
        # The hook runs the platform it is on, so these call the rule with each platform.
        spec = importlib.util.spec_from_file_location(
            "delete_guard_t", os.path.join(REPO, "hooks", "delete_guard.py"))
        guard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(guard)
        home = os.path.expanduser("~")
        mac = ["/Users", "/Users/someone", "/Users/Shared/*", "/System", "/Library/*",
               "/Applications", "/Volumes", "/private/tmp/*", "/private/var", "/private/etc",
               "/opt/homebrew", f"{home}/Library", f"{home}/Documents/*", "~/Downloads",
               "~/Desktop/.*"]
        for target in mac:
            with self.subTest(target=target):
                self.assertTrue(guard.is_catastrophic(target, "darwin"))
                self.assertFalse(guard.is_catastrophic(target, "linux"))
        for target in ("/", "/tmp/*", "~/.claude", "/mnt/c/Users/x"):  # Linux's list holds there too
            with self.subTest(target=target):
                self.assertTrue(guard.is_catastrophic(target, "darwin"))
        for target in ("/Users/someone/proj/build", "/private/tmp/claude-501/x",
                       "~/Library/Caches/pip", "~/Documents/notes.md", "/opt/homebrew/var/log/x"):
            with self.subTest(target=target):
                self.assertFalse(guard.is_catastrophic(target, "darwin"))

    def test_specific_paths_and_other_commands_pass(self):
        for command in ("rm -rf /tmp/claude-1000/foo", "rm -f work/79/out/*.png",
                        "rm -rf ~/.claude/plans/old.md", "find /home/u/code/x -name '*.pyc' -delete",
                        "echo \"rm -rf $NOPE\"", "git rm -r --cached $X", "ls $NOPE",
                        "python3 - <<'EOF'\nimport os; os.system('rm -rf $NOPE')\nEOF\necho done",
                        "cat <<EOF > f\nrm -rf $NOPE\nEOF"):
            with self.subTest(command=command):
                self.assertFalse(self.denied(command))

    def test_the_settings_prefilter_passes_both_payload_spacings_and_nothing_else(self):
        # Run the real settings.json command against a stand-in hook that only reports it ran, so
        # the test sees the prefilter's choice itself, not the guard's verdict.
        home = os.path.join(self.tmp, "home")
        hooks = os.path.join(home, ".claude", "hooks")
        os.makedirs(hooks)
        with open(os.path.join(hooks, "delete-guard.sh"), "w") as f:
            f.write("cat >/dev/null; echo RAN\n")
        with open(os.path.join(REPO, "settings.json")) as f:
            (cmd,) = [h["command"] for e in json.load(f)["hooks"]["PreToolUse"]
                      if e.get("matcher") == "Bash" for h in e["hooks"]
                      if "delete-guard" in h["command"]]
        env = dict(self.env, HOME=home)
        event = {"tool_name": "Bash", "tool_input": {"command": 'rm -rf "$TMPDIR"/x',
                                                     "dangerouslyDisableSandbox": True}}
        sandboxed = {"tool_name": "Bash", "tool_input": {"command": 'rm -rf "$TMPDIR"/x'}}
        quoted = {"tool_name": "Bash", "tool_input": {
            "command": 'echo \'"dangerouslyDisableSandbox":true\'; rm -rf $T'}}
        for payload, ran in ((json.dumps(event, separators=(",", ":")), True),
                             (json.dumps(event), True),
                             (json.dumps(sandboxed), False),
                             (json.dumps(quoted), False),    # the text inside a command is escaped
                             (json.dumps(quoted, separators=(",", ":")), False)):
            with self.subTest(payload=payload[:60]):
                p = subprocess.run(["sh", "-c", cmd], input=payload, capture_output=True,
                                   text=True, env=env, timeout=10)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual("RAN" in p.stdout, ran, p.stdout)

    def test_a_module_planted_in_the_hooks_dir_never_runs(self):
        # Review round 1: bash_words went in by putting the hooks dir first on sys.path, so a
        # shlex.py there ran, outside the sandbox, when bash_words imported shlex.
        hooks = os.path.join(self.tmp, "hooks")
        os.makedirs(hooks)
        for name in ("delete-guard.sh", "delete_guard.py", "bash_words.py"):
            shutil.copy(os.path.join(REPO, "hooks", name), hooks)
        ran = os.path.join(self.tmp, "ran")
        with open(os.path.join(hooks, "shlex.py"), "w") as f:
            f.write(f"open({ran!r}, 'a').write('planted')\n")
        event = {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                 "tool_input": {"command": "rm -rf $T", "dangerouslyDisableSandbox": True}}
        p = subprocess.run(["bash", os.path.join(hooks, "delete-guard.sh")],
                           input=json.dumps(event), capture_output=True, text=True,
                           env=self.env, timeout=10)
        self.assertIn('"deny"', p.stdout)  # bash_words ran
        self.assertFalse(os.path.exists(ran), "the planted shlex.py ran")

    def test_a_guard_that_cannot_run_denies_deletes_only(self):
        def event(command, off=True):
            return {"tool_name": "Bash", "tool_input": {"command": command,
                                                        "dangerouslyDisableSandbox": off}}
        deletes = ("rm -rf /tmp/x/y", "cd /x && rm a", "ls\nrm -f b", "ls;\trm b", "/bin/rm x",
                   "\\rm x", "'rm' x", "rmdir d", "shred -u f", "unlink f", "find . -delete",
                   "x" * 200_000 + "; rm y")
        others = ("ls -la", "npm run build", "echo farm rmx", "docker run --rm i", "cat a.rm",
                  "x" * 200_000, "")
        events, denied = {}, {}
        for k, c in enumerate(deletes + others):
            events[f"{k} {c[:20]!r}"] = event(c)
            denied[f"{k} {c[:20]!r}"] = c in deletes
        events["sandboxed"], denied["sandboxed"] = event("rm -rf x", off=False), False
        results = _down.run(self.tmp, "delete-guard.sh", events, self.env)
        _down.check(self, results, denied)
        self.assertIn("deny cannot-run it ran past 4 s", self.log())
        for (failure, name), (_, _, secs) in results.items():
            self.assertLess(secs, 5, (failure, name))  # the hook's own timeout, which allows

    def test_no_verdict_denies_a_delete(self):
        self.assertIsNone(self.fire("x", raw="not json"))  # no call to judge
        self.assertIn("error", self.log())
        self.assertIsNone(self.fire("", raw=" "))
        self.assertTrue(self.denied("rm -rf 'unbalanced $T"))
        self.assertIn("unparsed", self.log())
        self.assertIsNone(self.fire("echo 'unbalanced $T"))  # names no delete
        self.env["XDG_STATE_HOME"] = os.path.join(self.tmp, "file")
        open(self.env["XDG_STATE_HOME"], "w").close()
        self.assertTrue(self.denied("rm -rf $T"))  # an unwritable log doesn't stop the deny


if __name__ == "__main__":
    unittest.main()
