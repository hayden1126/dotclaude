"""hooks/delete-guard.sh: deletes in sandbox-off Bash commands (stdlib only).

For a command run with dangerouslyDisableSandbox, a delete (rm, rmdir, shred, unlink, find
-delete) is denied when a path uses a variable the command didn't set (or one built from such), a
command substitution that would widen the path if it came back empty, starts with the output of
a command other than plain mktemp or a line `read` took in, is a top-level or home tree, or is
relative after a cd into one of those. A delete inside a $(...) is judged too. A sandboxed
command and every non-delete pass untouched; delete_guard.py's docstring has the full rules. The first case
is the slip that prompted it: `rm -rf "$TMPDIR"/...` outside the sandbox, where $TMPDIR is /tmp."""
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

import _down

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOK = os.path.join(REPO, "hooks", "delete-guard.sh")


class DeleteGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.env = dict(os.environ, XDG_STATE_HOME=self.tmp, HOME="/home/u")

    def fire(self, command, off=True, raw=None, cwd=None):
        event = {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                 "tool_input": {"command": command, "dangerouslyDisableSandbox": off}}
        if cwd is not None:
            event["cwd"] = cwd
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

    def denied(self, command, cwd=None):
        out = self.fire(command, cwd=cwd)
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
                        "d=${D:-$((a || b) 2>&1)}; rm -rf \"$d\"",     # unquoted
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

    def test_a_delete_inside_a_substitution_is_judged_where_it_sits(self):
        for command in ("out=$(rm -rf ~/code 2>&1)", "echo \"$(rm -rf \"$X\")\"",
                        "x=`rm -rf ~/code`", "a=$(b $(rm -rf ~/code))", "a=$(b `rm -rf ~/code`)",
                        "echo a > \"$(rm -rf ~/code)\"", "> $(rm -rf ~/code)",
                        "d=${D:-$(rm -rf ~/code)}", "a=$((x; rm -rf ~/code) 2>&1)",
                        "a=$((mktemp -d \"$(rm -rf ~/code)\") 2>&1)",
                        "for f in $(rm -rf ~/code); do x; done", "a=($(rm -rf ~/code))",
                        "a=$(x) b=$(y) c=$(rm -rf ~/code)",
                        # The state in force there: the cwd, the variables, their marks.
                        "cd \"$X\"; out=$(rm -rf dist)", "cd ~; out=$(rm -rf code)",
                        "d=$(pwd); out=$(rm -rf \"$d\")", "out=$(rm -rf \"$d\"); d=/a/b",
                        "d=$(x); out=$(rm -rf \"/a/$(rm -rf \"$HOME/$d\")b\")",
                        "cd ~; x=$(y=$(rm -rf code))", "d=~/code; x=$(y=$(rm -rf \"$d\"))",
                        # In double quotes, a backtick body's quotes are escaped.
                        "echo \"`rm -rf \\\"$HOME\\\"`\"", "d=$(pwd); echo \"`rm -rf \\\"$d\\\"`\"",
                        # What a body sets ends with it.
                        "out=$(d=/a/b); rm -rf \"$d\"", "d=~/code; out=$(d=/a/b); rm -rf \"$d\"",
                        # Every kind of substitution before it keeps the count.
                        "a=$(mktemp -d); out=$(rm -rf ~/code)", "a=$(x); out=$(rm -rf ~/code)",
                        "a=$((x; y) | z); out=$(rm -rf ~/code)",
                        "a=$((mktemp -d) 2>&1); out=$(rm -rf ~/code)",
                        "a=$((1 + 2)); out=$(rm -rf ~/code)",
                        "echo $(rm -rf ~/code) %SUBST%"):
            with self.subTest(command=command):
                self.assertTrue(self.denied(command))
        for command in ("d=$(mktemp -d); out=$(rm -rf \"$d\" 2>&1)",
                        "out=$(d=$(mktemp -d); rm -rf \"$d\")",
                        "d=$(mktemp -d); x=$(y=$(rm -rf \"$d\"))",
                        "msg=\"`echo \\\"it's done\\\"`\"; rm -f /tmp/claude-1000/x",
                        "cd \"$X\"; n=\"`rm -rf \\\"/a/b/c\\\"`\"",
                        "d=/a/b; echo \"`rm -rf \\\"$d\\\"`\"",
                        "for f in /a/b /a/c; do n=$(rm -f \"$f\"; echo x); done",
                        "cd /a/b && out=$(rm -rf dist)",
                        "a=$((x; y) | z); b=$(x); c=$((mktemp) 2>&1); rm -f /a/b/c",
                        "out=$(cd \"$X\" && make); rm -rf dist",   # the cd ends with its body
                        "out=$(cd ~; ls); rm -rf code", "x=$(d=$(pwd); ls \"$d\"); d=/a/b; rm -rf $d",
                        "git commit -m \"$(cat <<'EOF'\nrm -rf ~/code\nEOF\n)\"",
                        "echo '$(rm -rf ~/code)'"):
            with self.subTest(command=command):
                self.assertFalse(self.denied(command))

    def test_what_a_subshell_sets_is_not_trusted_after_it(self):
        for command in ("cd ~; (cd /a/b && make); rm -rf code",
                        "d=~/code; (d=/a/b); rm -rf \"$d\"", "d=\"$X\"; (d=/a/b); rm -rf \"$d\"",
                        "cd ~; ((cd /a/b); x); rm -rf code", "cd ~; (cd /a; (cd /b)); rm -rf code",
                        "cd ~; out=$((cd /a/b) && rm -rf code)",
                        "(d=/a/b; make); rm -rf \"$d\"/x",
                        "(cd \"$X\" || cd /a/b; case $k in y) make;; esac; rm -rf build)",
                        "cd ~; (case $k in y) cd /a/b;; (n) x;; esac); rm -rf code",
                        "cd ~; (cd /a; case $k in y) x;; esac; cd /b); rm -rf code",
                        "cd ~; OUT=; (cd /a/b && make); rm -rf code",     # no array
                        "d=~/code; X=; (d=/a/b); rm -rf \"$d\"",
                        "out=$((d=/a/b) && rm -rf \"$d\"/x)",
                        "d=/a/b; d=~/code x=$((a) && rm -rf \"$d\")",
                        # What follows the subshell in $((a; b) | c) counts too.
                        "rm -rf \"$HOME/$((ls a; ls b) | grep \"$X\")\"",
                        "d=\"$((a; b) | grep \"$X\")\"; rm -rf \"$HOME/$d\"",
                        "cd \"$HOME/$((ls a; ls b) | head -n $(n))\" && rm -rf code",
                        "out=$((a) && cd \"$X\"); rm -rf dist",
                        "d=~/code; out=$((d=/a/b) && rm -rf \"$d\")",
                        "d=$(x); out=$((d=/a/b) && rm -rf \"$HOME/$d\")",
                        # Nor is it forgotten: a parenthesis may close something else.
                        "d=/a/b; (d=~/code); rm -rf \"$d\"",
                        "out=$(d=/a/b; (d=~/code); rm -rf \"$d\")",
                        "out=$(cd ~; (cd /a/b && make); rm -rf code)", "(cd ~; rm -rf code)"):
            with self.subTest(command=command):
                self.assertTrue(self.denied(command))
        for command in ("(d=/a/b; rm -rf \"$d\")", "d=/a/b; (d=/a/c; x); rm -rf \"$d\"",
                        "cd /a/b; (cd src && make); rm -rf build",
                        "case $x in a) d=/a/b;; b) d=/a/c;; esac; rm -rf \"$d\"",
                        "(d=/a/b; case $x in y) echo;; esac; rm -rf \"$d\")",
                        "(d=$(mktemp -d); echo x | tr -d ')'; rm -rf \"$d\")",
                        "for ((i=0; i<3; i++)); do rm -f \"/a/b/x$i\"; done",
                        "out=$(for ((i=0; i<3; i++)); do rm -f \"/a/b/x$i\"; done)",
                        "(d=/a/b; tr -d '))' < x | cut -d '|' -f1; rm -rf \"$d\")",
                        "rm -f /a/b/c; echo )",                    # a stray ) ends nothing
                        "((n=5)); rm -f \"/a/b/x$n\"",
                        "n=$(ls /a/b | wc -l); ((n=n+1)); rm -rf \"/a/b/$n\"",
                        "n=$(ls /a/b | wc -l); (( n = 1<<2 ))\nn=7; rm -rf \"/a/b/$n\"",
                        "out=$( ((n=5)); rm -f \"/a/b/x$n\" )",
                        "a=(x y); d=/a/b; rm -rf \"$d\" \"${a[@]}\""):
            with self.subTest(command=command):
                self.assertFalse(self.denied(command))

    def test_bodies_that_cannot_be_read_deny_a_delete_only(self):
        # A placeholder's own text in the command would match a body to the wrong command.
        self.assertTrue(self.denied("echo %SUBST% $(x); rm -f /a/b/y"))
        self.assertFalse(self.denied("echo %SUBST% $(x)"))
        deep = "x" + "$(a " * 12 + ")" * 12
        self.assertTrue(self.denied("rm -f /a/b/c; echo " + deep))
        self.assertFalse(self.denied("echo " + deep))
        self.assertFalse(self.denied("rm -f /a/b/c; echo x" + "$(a " * 5 + ")" * 5))

    def test_an_array_filled_by_a_command_counts_as_its_output(self):
        for command in ("a=($(cmd)); rm -rf \"${a[@]}\"", "a=(/a/b $(cmd)); rm -rf \"${a[@]}\"",
                        "a=(\n  /a/b\n  $(cmd)\n); rm -rf \"${a[@]}\"",
                        "a=(/a/b); a+=($(cmd)); rm -rf \"${a[@]}\"",
                        "declare -a a=($(cmd)); rm -rf \"${a[@]}\"",
                        "d=$(pwd); a=(\"$d\"); rm -rf \"${a[0]}\"",
                        "a=($(cmd)); find \"${a[@]}\" \\( -name x \\) -delete",
                        "declare -A m=([d]=\"$(pwd)\"); rm -rf \"${m[d]}\"",
                        "a=($(cmd)); for p in \"/a/b/${a[@]}\"; do rm -rf \"$p\"; done",
                        "b=($(cmd)); a=(\"/x/${b[@]}\"); rm -rf \"${a[@]}\"",
                        "shopt -s extglob; a=(/a/b/!(keep) $(cmd)); rm -rf \"${a[@]}\"",
                        "a=(/a/b $(cmd)); rm -rf \"/a/b/${a[@]}\"", "a=($(cmd)); rm ./${a[*]}",
                        "a=(); a[0]=$(pwd); rm -rf \"${a[0]}\"",
                        "a=(); a[${#a[@]}]=$(pwd); rm -rf \"${a[@]}\"",
                        "a=(/a/b); a[1]+=$(pwd); rm -rf \"${a[@]}\""):
            with self.subTest(command=command):
                self.assertTrue(self.denied(command))
        for command in ("a=($(mktemp -d)); rm -rf \"${a[@]}\"",
                        "a=(); (cmd \"$(pwd)\"); rm -rf \"/a/b/x${a[@]}\"",
                        "a=(/a/b); (cmd \"$(pwd)\"); rm -rf \"${a[@]}\"",
                        "(a=(/a/b); cmd \"$(pwd)\"; rm -rf \"${a[@]}\")",
                        "a=(/a/b); cmd \"$(pwd)\"; rm -rf \"${a[@]}\"",
                        "a=; x; (\"$(pwd)\"/run); a=/a/b; rm -rf \"$a\"",
                        "a=(/a/b-$(date +%s)); rm -rf \"${a[@]}\"",
                        "a=($(cmd)); b=(/a/b); rm -rf \"${b[@]}\"",
                        "a=($(cmd)); rm -f \"/a/b/x${a[0]}\"",
                        "a=(/a/b); a[1]=/a/c-$(date +%s); rm -rf \"${a[@]}\"",
                        "a=(/a/b); b[0]=$(pwd); rm -rf \"${a[@]}\""):
            with self.subTest(command=command):
                self.assertFalse(self.denied(command))

    def test_a_path_that_starts_with_a_line_read_in_is_denied(self):
        for command in ("while read f; do rm -f \"$f\"; done < list",
                        "read -r d < <(pwd); rm -rf \"$d\"",
                        "find . | while read -r d; do rm -rf \"${d:?}\"; done",
                        "mapfile -t a < list; rm -rf \"${a[@]}\"",
                        "readarray -t a < list; rm -rf \"${a[@]}\"",
                        "while read -r d; do e=$d; rm -rf \"$e\"; done < list"):
            with self.subTest(command=command):
                self.assertTrue(self.denied(command))
        for command in ("while read -r f; do rm -f \"./${f:?}\"; done < list",
                        "while read -r f; do rm -f \"/a/b/${f:?}\"; done < list",
                        "while read -r f; do rm -f \"/a/b/$f.log\"; done < list",
                        "while read -r f; do echo \"$f\"; done < list; rm -f /a/b/c"):
            with self.subTest(command=command):
                self.assertFalse(self.denied(command))
        reason = self.fire("while read f; do rm \"$f\"; done < x")["permissionDecisionReason"]
        self.assertIn("a line `read` took in", reason)
        self.assertIn('"./${p:?}"', reason)
        self.assertNotIn("${p:?}", self.fire("rm -rf \"$X\"")["permissionDecisionReason"])

    def test_a_loop_over_a_quoted_substitution_can_have_an_empty_item(self):
        for command in ("for e in \"$(cmd)\"; do rm -rf \"$HOME/$e\"; done",
                        "for e in a \"$(cmd)\"; do rm -rf \"$HOME/$e\"; done",
                        "for e in $(a) \"$(cmd)\"; do rm -rf \"$HOME/$e\"; done",
                        "for e in \"`cmd`\"; do rm -rf \"/a/b/$e\"; done",
                        "for e in \"$(a)$(b)\"; do rm -rf \"/a/b/$e\"; done"):
            with self.subTest(command=command):
                self.assertTrue(self.denied(command))
        for command in ("for f in $(ls /a/b); do rm -f \"/a/b/$f\"; done",
                        "for f in `ls /a/b`; do rm -f \"/a/b/$f\"; done",
                        "for f in \"x$(cmd)\"; do rm -f \"/a/b/$f\"; done",
                        "for f in $(ls /a/b) \"x$(cmd)\"; do rm -f \"/a/b/$f\"; done",
                        "for f in \"x$(cmd)\" $(ls /a/b); do rm -f \"/a/b/$f\"; done",
                        "for f in \"$(cmd)\"; do rm -f \"/a/b/${f:?}\"; done"):
            with self.subTest(command=command):
                self.assertFalse(self.denied(command))

    def test_an_untrusted_cd_holds_for_the_rest_of_the_command(self):
        for command in ("cd \"$(cmd)\" && (cd /a/b && make); rm -rf dist",
                        "cd \"$X\" || cd /a/b; rm -rf build", "cd \"$X\"; cd /a/b && rm -rf build",
                        "cd \"$X\"; cd -; rm -rf build", "cd /a/b; cd \"$X\"; cd /a/b; rm -rf build",
                        "cd \"$X\" || cd ~; rm -rf /a/b build",
                        # A find that filters what it deletes too.
                        "cd \"$(cmd)\" && find . -name x -delete",
                        "cd \"$X\" && find -name x -delete",
                        "cd \"$X\" && find src -name x -exec rm {} +"):
            with self.subTest(command=command):
                self.assertTrue(self.denied(command))
        for command in ("cd \"$X\"; cd /a/b && rm -rf /a/b/build", "cd /a; cd /a/b && rm -rf build",
                        "(cd \"$X\" && make); cd /a/b && rm -rf build",
                        "d=$(mktemp -d); (cd \"$d\" && npm pack); find . -name '*.tgz' -delete",
                        "cd \"$X\" && find /a/b -name x -delete",
                        "cd ~/code && find . -name __pycache__ -exec rm -rf {} +",
                        "cd ~ && find code -name __pycache__ -exec rm -rf {} +"):
            with self.subTest(command=command):
                self.assertFalse(self.denied(command))

    def test_a_find_filter_after_the_delete_comes_too_late(self):
        for command in ("find ~ -exec rm -rf {} \\; -name x", "find ~ -exec rm -rf {} + -name x",
                        "find ~ -delete -name x", "find ~ -delete \\( -name x \\)",
                        "cd ~; find -delete -name x", "cd ~; find -delete",
                        "find /tmp -type f -exec rm {} \\; -size +100M",
                        "cd ~ && find code -exec rm -rf {} \\; -name x"):
            with self.subTest(command=command):
                self.assertTrue(self.denied(command))
        for command in ("find ~/code -name x -delete -print", "find ~ -exec ls {} \\; -name x -delete",
                        "find ~/code -name d -prune -o -name '*.pyc' -delete",
                        "cd /a/b && find -delete -name x"):
            with self.subTest(command=command):
                self.assertFalse(self.denied(command))

    def test_a_find_filter_counts_in_its_own_branch(self):
        for command in ("find ~/code -name keep -prune -o -exec rm -rf {} +",
                        "find ~/code -name x -or -delete", "find ~/code -name x , -delete",
                        "find ~/code \\( -name x -o -type f \\) -delete",
                        "find ~/code \\( -type f -o -name x \\) -delete",
                        "find ~/code '(' -name x ')' -o -delete",
                        "find ~/code -name x -o \\( -type d \\) -delete",
                        "find ~/code \\( -name x -o \\( -type f \\) \\) -delete",
                        "find ~/code \\( -type f -o \\( -name x \\) \\) -delete",
                        "find ~/code \\( -name x , -delete \\)",
                        "find ~/code -name x -delete -o -delete",
                        "find ~/code -name x -exec rm {} \\; -o -exec rm -rf {} +",
                        "find ~/code -exec grep -name x {} \\; -delete",
                        "find ~/code -type f -exec grep -name x {} + -delete",
                        "find ~/code -exec find {} -delete \\; -name x",
                        "cd ~ && find code -name x -o -delete"):
            with self.subTest(command=command):
                self.assertTrue(self.denied(command))
        for command in ("find ~/code -name d -prune -o -type f -name '*.pyc' -delete",
                        "find ~/code -name d -prune -o \\( -name a -o -name b \\) -delete",
                        "find ~/code \\( \\( -name a -o -name b \\) -o -empty \\) -delete",
                        "find ~/code -name x \\( -type f -o -type l \\) -delete",
                        "find ~/code -name x \\( -type f -o -delete \\)",
                        "find ~/code -name x -exec grep -o y {} \\; -delete",
                        "find ~/code -name x -exec grep + -o {} \\; -delete",
                        "find ~/code -type f -o \\( -name x \\) -delete",
                        "find ~/code -type f -exec grep -o y {} + -name x -delete",
                        "find ~/code -name x -exec cp {} y \\; -exec rm {} \\;",
                        "find /a/b -name x -o -delete"):
            with self.subTest(command=command):
                self.assertFalse(self.denied(command))

    def test_a_negated_find_filter_is_no_filter(self):
        for command in ("find ~/code ! -name x -delete", "find ~/code -not -name x -delete",
                        "find ~/code \\! -name x -exec rm -rf {} +",
                        "find ~/code ! ! -name x -delete", "find ~/code -not ! -name x -delete",
                        "find ~/code ! \\( -name x \\) -delete",
                        "find ~/code -not '(' -type f -name x ')' -delete",
                        "find ~/code ! \\( ! -name x \\) -delete",
                        "find ~/code ! \\( \\( -name x \\) \\) -delete",
                        "find ~/code \\( ! \\( -name x \\) \\) -delete",
                        "find ~/code \\( -type f ! -name x \\) -delete",
                        "find ~/code ! \\( ! -name x -delete \\)",
                        "find ~/code -name y -o ! -name x -delete",
                        "find ~/code \\( -name y -o ! -name x \\) -delete",
                        # GNU find hands the ! on to the test after -daystart.
                        "find ~/code ! -daystart -mtime +7 -delete",
                        "find ~/code ! -daystart \\( -name x \\) -delete",
                        # bfs's -exclude skips what matches and takes the rest.
                        "find ~/code -exclude -name x -delete",
                        "cd ~ && find code ! -name x -delete"):
            with self.subTest(command=command):
                self.assertTrue(self.denied(command))
        for command in ("find ~/code -name y ! -name x -delete",
                        "find ~/code ! -name x -name y -delete",
                        "find ~/code ! \\( -name x \\) -name y -delete",
                        "find ~/code -name y ! \\( -name x \\) -exec rm -rf {} +",
                        "find ~/code ! -type d -name y -delete",
                        "find ~/code ! \\( -type d \\) \\( -name y \\) -delete",
                        "find ~/code ! \\( -name x -delete \\)",
                        "find ~/code -name y ! \\( -type f -delete \\)",
                        "find ~/code ! -name x -o -name y -delete",
                        "find ~/code -daystart -mtime +7 -delete",
                        "find ~/code ! -exec grep -q x {} \\; -name y -delete",
                        "find /a/b ! -name x -delete"):
            with self.subTest(command=command):
                self.assertFalse(self.denied(command))

    def test_a_finds_escaped_operands_are_its_arguments(self):
        for command in ("find ~ \\( -type f -o -type l \\) -delete",
                        "find ~ '(' -type f -o -type l ')' -delete",
                        "find ~ \"(\" -type f \")\" -exec rm {} \\;",
                        "find \\( -type f \\) -delete; cd \"$X\"; find \\( -type f \\) -delete",
                        "cd \"$X\" && find . \\( -name a -o -name b \\) -delete",
                        "find $Q \\( -name a \\) -delete", "find ~ -exec ls {} \\; -delete",
                        "find ~ -exec ls {} ';' -delete", "ls {} \\;;rm -rf ~",
                        "(find ~ \\( -type f \\) -delete)", "x=$(find ~ \\( -type f \\) -delete)"):
            with self.subTest(command=command):
                self.assertTrue(self.denied(command))
        for command in ("find ~/code \\( -name '*.pyc' -o -name __pycache__ \\) -exec rm -rf {} +",
                        "cd /a/b && find . \\( -name a -o -name b \\) -delete",
                        "find /a/b \\( -type f -o -type l \\) -delete",
                        "find \\( -type f \\) -delete",
                        "find ~ \\( -name x \\) -exec ls {} \\; ; rm -f /a/b"):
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

    def test_only_the_systems_mktemp_is_trusted(self):
        for name in ("mktemp", "/usr/bin/mktemp", "/bin/mktemp", "command mktemp", "env mktemp"):
            with self.subTest(name=name):
                self.assertFalse(self.denied(f'd=$({name} -d); rm -rf "$d"'))
        for name in ("./mktemp", "bin/mktemp", "/a/b/mktemp", "~/bin/mktemp", "$D/mktemp",
                     "command ./mktemp"):
            with self.subTest(name=name):
                self.assertTrue(self.denied(f'd=$({name} -d); rm -rf "$d"'))

    def test_a_relative_path_is_judged_from_the_shells_own_folder(self):
        for command, cwd in (("rm -rf ./*", "/home/u"), ("rm -rf code", "/home/u"),
                             ("rm -rf ../code", "/home/u/code"), ("rm -rf .", "/tmp"),
                             ("cd sub && rm -rf ../*", "/home/u"),
                             ("(cd /a/b && make); rm -rf ./*", "/home/u"),
                             ("x=$(rm -rf code)", "/home/u"), ("find . -delete", "/home/u"),
                             ("for d in code; do rm -rf $d; done", "/home/u")):
            with self.subTest(command=command, cwd=cwd):
                self.assertTrue(self.denied(command, cwd))
                self.assertIn(f"inside {cwd}" if "cd" not in command else "inside /",
                              self.fire(command, cwd=cwd)["permissionDecisionReason"])
        for command, cwd in (("rm -rf ./*", "/home/u/code/x"), ("rm -rf build", "/home/u/code/x"),
                             ("rm -f notes.txt", "/home/u"), ("rm -rf code", "/a/b"),
                             ("cd /a/b && rm -rf ./*", "/home/u"),
                             ("find . -name x -delete", "/home/u"),
                             ("rm -rf ./*", None), ("rm -rf ./*", 5), ("rm -rf ./*", "")):
            with self.subTest(command=command, cwd=cwd):
                self.assertFalse(self.denied(command, cwd))

    def test_a_delete_of_many_files_is_judged_well_inside_the_limit(self):
        spec = importlib.util.spec_from_file_location(
            "delete_guard_n", os.path.join(REPO, "hooks", "delete_guard.py"))
        guard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(guard)
        with mock.patch.object(guard.os.path, "realpath", wraps=os.path.realpath) as real:
            self.assertIsNone(guard.judge("rm -f " + " ".join(
                f"/a/b/f{i}" for i in range(500)), "/a/b"))
        # Counted, not timed: a few per target in each of the two walks, never the whole tree list.
        self.assertLess(real.call_count, 500 * 5)

    def test_an_empty_path_is_no_path_to_rm_and_the_folder_to_find(self):
        for command in ('x=""; rm -f $x notes.txt', 'x=; rm -rf "$x"'):
            with self.subTest(command=command):
                self.assertFalse(self.denied(command, "/home/u/code"))
        self.assertTrue(self.denied('x=""; find $x -delete', "/home/u/code"))

    def test_a_path_through_a_link_is_judged_by_where_it_leads(self):
        home = os.path.join(self.tmp, "home")
        os.makedirs(os.path.join(home, "code", "proj", "build"))
        os.makedirs(os.path.join(self.tmp, "data"))
        self.env["HOME"] = home
        link = os.path.join(self.tmp, "l")
        os.symlink(os.path.join(home, "code"), link)
        os.symlink(os.path.join(home, "code", "proj"), os.path.join(self.tmp, "p"))
        os.symlink(os.path.join(self.tmp, "data"), os.path.join(home, "vault"))
        for command, cwd in ((f"rm -rf {link}/*", None), (f"rm -rf {link}/", None),
                             (f"rm -rf {link}/proj/../*", None), (f"rm -rf {self.tmp}/p/..", None),
                             (f"cd {link} && rm -rf ./*", None), ("rm -rf l/*", self.tmp),
                             ("rm -rf ./*", link), (f"find {link}/ -delete", None),
                             (f"find -L {link} -delete", None), ("find -H l -delete", self.tmp),
                             (f'L={link}; find -L "$L" -delete', None),
                             (f"rm -rf {self.tmp}/data/*", None)):  # a home tree that is a link
            with self.subTest(command=command, cwd=cwd):
                self.assertTrue(self.denied(command, cwd))
        self.assertIn(os.path.join(home, "code"),
                      self.fire(f"rm -rf {link}/*")["permissionDecisionReason"])
        # rm on the link itself takes only the link, and a folder below the tree is ordinary.
        for command in (f"rm {link}", f"find {link} -delete", f"rm -rf {link}/proj/build", f"rm -rf {self.tmp}/p/*",
                        f"rm -rf {self.tmp}/data/x"):
            with self.subTest(command=command):
                self.assertFalse(self.denied(command))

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
