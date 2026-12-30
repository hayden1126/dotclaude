"""The settings baseline: the sandbox posture, the teammate pin, the hook wiring and the
permission rules.

A wrong type or a missing suffix here fails silently in Claude Code (an unknown value is
ignored; a hook that exits non-2 doesn't block), so the baseline is pinned by test."""
import contextlib
import fnmatch
import glob
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import tempfile
import unittest
from unittest import mock

import command_inventory as inv
from _paths import REPO, load_script

with open(os.path.join(REPO, "settings.json")) as f:
    S = json.load(f)
POLICY = load_script("subagent-policy").load_policy()
SOURCES = load_script("delegation_checks.py").SESSION_START_SOURCES


def load_hook(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(REPO, "hooks", name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def glob_match(pattern, command):
    """Claude Code matches a Bash rule or an excludedCommands pattern as a glob whose * spans
    spaces (verified live on 2.1.288)."""
    return re.fullmatch(re.escape(pattern).replace(r"\*", ".*"), command) is not None


def matching(kind, command):
    """The permission rules of this kind that match a Bash command."""
    return [rule for rule in S["permissions"][kind] if glob_match(rule[len("Bash("):-1], command)]


def commands(event, matcher=None):
    return [h["command"] for entry in S["hooks"].get(event, [])
            if matcher is None or entry.get("matcher") == matcher for h in entry["hooks"]]

# Where 1Password's and Bitwarden's command line tools keep their state, by default.
VAULT_DIRS = {"~/.config/op", "~/.op", "~/.config/Bitwarden CLI",
              "~/Library/Application Support/Bitwarden CLI"}


class Baseline(unittest.TestCase):
    def test_teammates_stay_in_process(self):
        # Split-pane teammates are separate processes whose hook input has no agent_id, so
        # the subagent policy would never see them.
        self.assertEqual(S["teammateMode"], "in-process")

    def test_peer_messages_arrive_without_approval(self):
        # Lanes on another device message by Remote Control name (docs/lanes.md, "Lanes on
        # several devices"); an approval prompt on each one would stall an unattended lane.
        # isolatePeerMachines would ask before each cross-machine send, so it stays out.
        self.assertEqual(S["crossSessionInbound"], "accept")
        self.assertNotIn("isolatePeerMachines", S)

    def test_sandbox_posture(self):
        sb = S["sandbox"]
        # Booleans, per the 2.1.285 binary schema (the settings reference shows a string enum
        # for allowUnsandboxedCommands; the binary wins).
        self.assertIs(sb["enabled"], True)
        self.assertIs(sb["failIfUnavailable"], True)  # no silent unsandboxed fallback
        self.assertIs(sb["autoAllowBashIfSandboxed"], False)  # keep Hayden's prompts
        self.assertIs(sb["allowUnsandboxedCommands"], True)  # the main thread's escape

    def test_excluded_patterns_have_a_form_claude_code_matches(self):
        # Live probe, 2026-09-30: "cp *" matched `cp a b`, a bare "touch" did not match
        # `touch x`. Multi-word exact forms ("git push") cover the argument-less call.
        # A one-word exact form ("pass-respawn") is allowed only beside its " *" twin, which
        # carries every call with an argument; whether the one-word form matches the bare call
        # is unprobed, so /pass passes an argument.
        excluded = S["sandbox"]["excludedCommands"]
        for pat in excluded:
            self.assertTrue(pat.endswith(" *") or len(pat.split()) >= 2
                            or f"{pat} *" in excluded, pat)

    def test_the_credential_barrier_covers_github(self):
        fs = S["sandbox"]["filesystem"]
        self.assertIn("~/.config/gh", fs["denyRead"])
        excluded = S["sandbox"]["excludedCommands"]
        for pat in ("git push origin *", "git fetch *", "git pull *", "gh pr *", "gh api *"):
            self.assertIn(pat, excluded)
        self.assertNotIn("git clone *", excluded)  # it stays sandboxed: public clones only

    def test_the_ledger_cli_runs_outside_the_sandbox(self):
        # Inside the sandbox no session pid is visible, so `open` and `watch` would call every
        # agent orphaned (A3). A bare call runs outside; the policy denies it to agents.
        self.assertIn("delegation-ledger *", S["sandbox"]["excludedCommands"])

    def test_policy_file_lists_cover_the_sandbox_lists(self):
        # The file tools run outside the sandbox; the policy applies the same lists to them,
        # and keeps its own copy for machines without a sandbox block.
        fs = S["sandbox"]["filesystem"]
        self.assertLessEqual(set(fs["denyRead"]), set(POLICY["protect"]["read_denied"]))
        self.assertLessEqual({p for p in fs["denyWrite"] if p.startswith("~/dotclaude")},
                             set(POLICY["protect"]["write_denied"]))

    def test_code_that_runs_outside_the_sandbox_is_write_protected(self):
        # Sandbox audit, 2026-10-04. ccstatusline and the Notification hook run these unsandboxed
        # on every refresh or toast; setup.sh runs or installs the rest, including the plugins
        # and tools its JSON lists; the canary (an excluded command) runs tests/; bin/chrome-bg
        # runs chrome-bg.ps1 sandbox-off on every start; setup-thermal-log.sh runs sandbox-off and
        # installs thermal-log-win's files into a SYSTEM task.
        deny = S["sandbox"]["filesystem"]["denyWrite"]
        for p in ("statusline", "notify-toast.ps1", "codex", "setup.sh", "merge-settings.py",
                  "install-state.py", "marked-block.py", "setup-chrome-wsl.sh", "sync.sh", "chrome-debug.ps1",
                  "chrome-bg.ps1", "git", "plugins", "tools.json", "tmux", "setup-tmux.sh", "bin",
                  "tests", "setup-thermal-log.sh", "thermal-log-win"):
            self.assertIn("~/dotclaude/" + p, deny)

    def test_the_main_session_s_file_tools_read_no_secret_a_subagent_can_t(self):
        # The sandbox covers Bash and the policy covers agents, which left the main session's
        # Read, Grep and Glob. The rules are the policy's list, so the two can't drift, plus the
        # stores the sandbox hides by itself. A Read rule binds the sandbox too, where /proc must
        # stay readable.
        rules = {m[1] for r in S["permissions"]["deny"] if (m := re.fullmatch(r"Read\((.+)\)", r))}
        builtin = {"~/.gnupg", "~/.okta", "~/.vault-token", "~/.terraform.d/credentials.tfrc.json"}
        self.assertEqual({r.removesuffix("/**") for r in rules},
                         set(POLICY["protect"]["read_denied"]) - {"/proc"} | builtin)
        # A dir's rule needs the /**, and a file's must not have it.
        self.assertEqual({r.removesuffix("/**") for r in rules if r.endswith("/**")},
                         {"~/.config/gh", "~/.ssh", "~/.aws", "~/.google_workspace_mcp",
                          "~/.config/gcloud", "~/.config/.wrangler", "~/.supabase", "~/.azure",
                          "~/.gnupg", "~/.okta", "~/.claude/backups", *VAULT_DIRS})

    def test_tool_credentials_and_shell_history_are_read_protected(self):
        # Sandbox audit, 2026-10-04. `claude` and `codex` run outside the sandbox, so they
        # still reach their own files.
        deny = S["sandbox"]["filesystem"]["denyRead"]
        for p in ("~/.npmrc", "~/.docker/config.json", "~/.config/.wrangler", "~/.supabase",
                  "~/.azure", "~/.claude.json", "~/.codex/config.toml", "~/.zsh_history",
                  "~/.bash_history"):
            self.assertIn(p, deny)

    def test_the_password_managers_folders_are_read_protected(self):
        # outward_guard refuses their tools by name, which a script file gets past.
        self.assertLessEqual(VAULT_DIRS, set(S["sandbox"]["filesystem"]["denyRead"]))

    def test_the_copies_of_claude_json_are_read_protected_too(self):
        # Claude Code keeps rolling backups of ~/.claude.json, a save that is cut off leaves a
        # .tmp file, and people copy it by hand. A pattern in denyRead covers what exists as each
        # sandboxed command starts. The folder is named whole: the backups in it come and go, and
        # a match that vanishes between the listing and the mount stops the command (bwrap).
        deny = S["sandbox"]["filesystem"]["denyRead"]
        for p in ("~/.claude.json?*", "~/.claude/.claude.json", "~/.claude/.claude.json?*",
                  "~/.claude/backups"):
            self.assertIn(p, deny)
            for tool in ("Read", "Edit"):
                rule = p + "/**" if p.endswith("backups") else p
                self.assertIn(f"{tool}({rule})", S["permissions"]["deny"])
        # Each file keeps its own entry beside its pattern, so it stays hidden if patterns stop.
        patterns = [p for p in deny if re.search(r"[*?\[]", p)]
        self.assertEqual(patterns, ["~/.claude.json?*", "~/.claude/.claude.json?*"])
        for pattern in patterns:
            file = pattern.removesuffix("?*")
            self.assertIn(file, deny)
            self.assertFalse(fnmatch.fnmatchcase(file, pattern))
            for end in (".bak-1", ".pre-x", ".tmp.12.ab", "~", "-old"):
                self.assertTrue(fnmatch.fnmatchcase(file + end, pattern), end)

    def test_tmux_state_and_sounds_are_wired_once(self):
        # tmux-state.sh exits at once outside a tab, so every machine carries it. The permission
        # sound lives in notify.sh, gated like stop-ring.sh: an inline one would ring for every
        # session, the canary's `claude -p` runs included.
        # The Stop's state belongs to stop-ring.sh, which knows the turn's background work and
        # guards the classifier's green with the turn token; a second Stop writer would race it.
        # A dialog paints at PermissionRequest (a subagent's names its owner), SubagentStop
        # hands a finished subagent's dialog back, and a fresh or cleared session starts blank
        # (not on compact: an auto-compact fires mid-turn).
        want = {"UserPromptSubmit": "busy", "PreToolUse": "busy", "PostToolUse": "busy",
                "SubagentStop": "busy", "Notification": "wait", "PermissionRequest": "wait",
                "SessionStart": "idle"}
        for event, state in want.items():
            with self.subTest(event=event):
                tmux = [h for e in S["hooks"][event] for h in e["hooks"]
                        if "tmux-state.sh" in h["command"]]
                self.assertEqual([h["command"] for h in tmux],
                                 [f'bash "$HOME/.claude/hooks/tmux-state.sh" {state}'])
                # It runs on every tool call: a stuck tmux server may cost 5 s, not the default.
                self.assertEqual(tmux[0]["timeout"], 5)
        self.assertFalse([h for e in S["hooks"]["Stop"] for h in e["hooks"]
                          if "tmux-state.sh" in h["command"]])
        (start,) = [e for e in S["hooks"]["SessionStart"]
                    if any("tmux-state.sh" in h["command"] for h in e["hooks"])]
        self.assertEqual(start.get("matcher"), "startup|resume|clear|fork")
        every = [c for entries in S["hooks"].values() for e in entries for c in
                 (h["command"] for h in e["hooks"])]
        self.assertFalse([c for c in every if "SoundPlayer" in c])
        self.assertEqual(commands("Notification", "permission_prompt"),
                         ['bash "$HOME/.claude/hooks/notify.sh"'])
        # Both sound hooks ask tmux where a background session is shown; bound them too.
        # stop-ring gets 10 s: it may read a big transcript cold to tell a Monitor from a
        # background Bash (PLAN.md A10; 2.5 s cold for 128 MiB), and a kill drops the ring and
        # the stop record. A normal ring still takes milliseconds.
        for event, script, limit in (("Stop", "stop-ring.sh", 10),
                                     ("Notification", "notify.sh", 5)):
            (h,) = [h for e in S["hooks"][event] for h in e["hooks"] if script in h["command"]]
            self.assertEqual(h["timeout"], limit, script)

    def test_wait_glyph_needs_a_real_ask(self):
        # An unmatched Notification hook painted the green wait glyph on idle_prompt too, so a
        # session that stopped with a shell still running (stop-ring quiet) turned green while
        # waiting on the shell, not on the person (karaoke, 2026-10-06).
        (entry,) = [e for e in S["hooks"]["Notification"]
                    if any("tmux-state.sh" in h["command"] for h in e["hooks"])]
        self.assertEqual(entry.get("matcher"), "permission_prompt|elicitation_dialog")
        self.assertNotIn("idle_prompt", entry["matcher"])

    def test_allow_write_holds_caches_not_bin_dirs(self):
        for p in S["sandbox"]["filesystem"]["allowWrite"]:
            self.assertNotIn("/bin", p, p)
            self.assertTrue(p.startswith("~/"), p)

    def test_policy_hook_filters_main_thread_and_fails_closed(self):
        (cmd,) = commands("PreToolUse", "*")
        self.assertIn('"agent_id"', cmd)
        self.assertIn('"$t" 8 bash "$HOME/.claude/hooks/subagent-policy.sh"', cmd)
        self.assertIn("exit 2", cmd)

    def test_the_deadline_nudge_runs_for_subagents_only_and_fails_open(self):
        # PostToolUse fires on every call, the main thread's too: the same prefilter as the
        # policy hook keeps Python off the main thread's path. A nudge is advice, so nothing
        # here may block a call.
        (entry,) = [e for e in S["hooks"]["PostToolUse"]
                    if any("delegation-ledger" in h["command"] for h in e["hooks"])]
        self.assertEqual(entry["matcher"], "*")
        (h,) = entry["hooks"]
        self.assertIn("""case "$i" in *'"agent_id"'*)""", h["command"])
        self.assertIn('bash "$HOME/.claude/hooks/delegation-ledger.sh"', h["command"])
        self.assertNotIn("exit 2", h["command"])
        self.assertLessEqual(h["timeout"], 5)

    def test_spawn_guard_fails_closed_on_a_missing_link(self):
        (cmd,) = commands("PreToolUse", "Agent|Task")
        self.assertTrue(cmd.endswith("|| exit 2"), cmd)

    def test_report_check_is_wired_and_fails_open(self):
        (cmd,) = commands("PreToolUse", "SubagentHandback")
        self.assertIn("report-check.sh", cmd)
        stops = commands("SubagentStop")
        self.assertTrue(any("report-check.sh" in c for c in stops))
        self.assertTrue(any("delegation-ledger.sh" in c for c in stops))
        for c in [cmd] + [c for c in stops if "report-check" in c]:
            self.assertNotIn("exit 2", c)

    def test_due_checks_run_at_session_start_and_fail_open(self):
        (entry,) = [e for e in S["hooks"]["SessionStart"]
                    if any("delegation-due.sh" in h["command"] for h in e["hooks"])]
        # Every source, so it can name one SESSION_START_SOURCES lacks; hook_main itself skips
        # clear and compact (tests/delegation/test_checks.py, Hook).
        self.assertNotIn("matcher", entry)
        (h,) = entry["hooks"]
        self.assertNotIn("exit 2", h["command"])
        self.assertLessEqual(h["timeout"], 10)  # the first reply waits for SessionStart hooks
        self.assertTrue(os.access(os.path.join(REPO, "hooks", "delegation-due.sh"), os.X_OK))

    def test_the_excluded_check_runs_at_session_start_and_fails_open(self):
        # The guard's own check of the project and PATH, once per change in its findings. Not
        # on compact: nothing it reads changes there. The first reply waits for it.
        (entry,) = [e for e in S["hooks"]["SessionStart"]
                    if any("excluded-check.sh" in h["command"] for h in e["hooks"])]
        self.assertEqual(entry["matcher"], "startup|resume|clear|fork")
        (h,) = entry["hooks"]
        self.assertEqual(h["command"], 'bash "$HOME/.claude/hooks/excluded-check.sh"')
        self.assertLessEqual(h["timeout"], 5)
        self.assertEqual([c for entries in S["hooks"].values() for e in entries
                          for c in (x["command"] for x in e["hooks"]) if "excluded-check" in c],
                         [h["command"]])
        self.assertTrue(os.access(os.path.join(REPO, "hooks", "excluded-check.sh"), os.X_OK))

    def test_the_display_blanker_runs_on_every_session_start_and_fails_open(self):
        # A repo opts in by git config dotclaude.blankDisplay; the hook writes CLAUDE_ENV_FILE,
        # never a settings env entry (Claude Code's own image paste calls xclip and wl-paste).
        # No matcher: CLAUDE_ENV_FILE is per session id, so a source it skipped (a fork, while
        # the matcher listed the other four) left that session's Bash on the display. The first reply waits
        # for SessionStart hooks.
        blank = 'bash "$HOME/.claude/hooks/blank-display.sh"'
        (entry,) = [e for e in S["hooks"]["SessionStart"]
                    if any("blank-display" in h["command"] for h in e["hooks"])]
        self.assertNotIn("matcher", entry)
        (h,) = entry["hooks"]
        self.assertEqual(h["command"], blank)
        self.assertLessEqual(h["timeout"], 5)
        self.assertEqual([c for entries in S["hooks"].values() for e in entries
                          for c in (x["command"] for x in e["hooks"]) if "blank-display" in c],
                         [blank])
        self.assertFalse({"DISPLAY", "WAYLAND_DISPLAY"} & set(S.get("env", {})))
        self.assertTrue(os.access(os.path.join(REPO, "hooks", "blank-display.sh"), os.X_OK))

    def test_sandboxed_package_managers_write_their_own_caches(self):
        # Sandbox gaps N1 and N3 (2026-10-25): plugin MCP servers run unsandboxed from
        # ~/.npm/_npx, which npx reuses without rechecking, and bun's global installs (the status
        # line's ccstatusline) are hardlinks into ~/.bun/install/cache; uv, pip, pnpm, node-gyp
        # and Playwright reuse their caches the same way. All leave allowWrite; the hook points
        # sandboxed Bash at ~/.cache/claude-sandbox through CLAUDE_ENV_FILE, except Playwright,
        # which launches Hayden's browsers read-only. A settings env entry would reach the MCP
        # servers and the status line.
        allow = S["sandbox"]["filesystem"]["allowWrite"]
        for default in ("~/.npm", "~/.bun/install/cache", "~/.cache/uv", "~/.cache/pip",
                        "~/.cache/pnpm", "~/.cache/node-gyp", "~/.cache/ms-playwright",
                        "~/.local/share/uv", "~/.local/share/pnpm"):
            # Neither the dir, anything under it, nor a parent of it (a "~" entry reopens both).
            self.assertFalse([p for p in allow if p == default or p.startswith(default + "/")
                              or default.startswith(p.rstrip("/") + "/")], allow)
        self.assertIn("~/.cache/claude-sandbox", allow)
        with open(os.path.join(REPO, "hooks", "sandbox-caches.sh")) as f:
            self.assertIn('root="$HOME/.cache/claude-sandbox"', f.read())
        cache_vars = ("npm_config_cache", "bun_install_cache_dir", "uv_cache_dir",
                      "uv_python_downloads", "pip_cache_dir", "pnpm_home", "npm_config_devdir",
                      "playwright_browsers_path")
        self.assertFalse([k for k in S.get("env", {}) if k.lower() in cache_vars])
        # Sandboxed installs fetch into their own dirs: gyp headers. Not Pythons or Playwright's
        # browsers: sandboxed uv and Playwright run Hayden's own, read-only, so neither downloads
        # one (Chromium's builds would redirect to storage.googleapis.com, where any
        # public-write bucket takes uploads).
        hosts = S["sandbox"]["network"]["allowedDomains"]
        self.assertIn("nodejs.org", hosts)
        for host in ("releases.astral.sh", "storage.googleapis.com", "cdn.playwright.dev",
                     "playwright.download.prss.microsoft.com"):
            self.assertNotIn(host, hosts)
        self.assertNotIn("~/.local/share/uv", allow)
        hook = 'bash "$HOME/.claude/hooks/sandbox-caches.sh"'
        (entry,) = [e for e in S["hooks"]["SessionStart"]
                    if any("sandbox-caches" in h["command"] for h in e["hooks"])]
        self.assertNotIn("matcher", entry)  # every source, as for blank-display
        (h,) = entry["hooks"]
        self.assertEqual(h["command"], hook)
        self.assertLessEqual(h["timeout"], 5)
        self.assertTrue(os.access(os.path.join(REPO, "hooks", "sandbox-caches.sh"), os.X_OK))

    def test_the_watch_guard_is_wired_on_stop_and_fails_open(self):
        (entry,) = [e for e in S["hooks"]["Stop"]
                    if any("watch-guard.sh" in h["command"] for h in e["hooks"])]
        (h,) = entry["hooks"]
        self.assertEqual(h["command"], 'bash "$HOME/.claude/hooks/watch-guard.sh"')
        self.assertNotIn("exit 2", h["command"])  # it blocks by JSON, never by exit code
        self.assertLessEqual(h["timeout"], 10)  # every stop waits for it
        self.assertTrue(os.access(os.path.join(REPO, "hooks", "watch-guard.sh"), os.X_OK))

    def test_the_stop_check_is_wired_on_stop_and_fails_open(self):
        (entry,) = [e for e in S["hooks"]["Stop"]
                    if any("stop-check.sh" in h["command"] for h in e["hooks"])]
        self.assertNotIn("matcher", entry)
        (h,) = entry["hooks"]
        self.assertEqual(h["command"], 'bash "$HOME/.claude/hooks/stop-check.sh"')
        self.assertNotIn("exit 2", h["command"])  # it blocks by JSON, never by exit code
        self.assertLessEqual(h["timeout"], 10)  # every stop waits for it
        self.assertTrue(os.access(os.path.join(REPO, "hooks", "stop-check.sh"), os.X_OK))

    def test_the_overwrite_guard_is_wired_on_write_and_bash(self):
        # The Write tool's own read-before-write check last fired in 2.1.285. The guard runs
        # on every Write and Bash call, the main thread's included.
        (cmd,) = commands("PreToolUse", "Write|Bash")
        self.assertIn('bash "$HOME/.claude/hooks/overwrite-guard.sh" ||', cmd)
        (entry,) = [e for e in S["hooks"]["PreToolUse"] if e.get("matcher") == "Write|Bash"]
        self.assertLessEqual(entry["hooks"][0]["timeout"], 5)
        self.assertTrue(os.access(os.path.join(REPO, "hooks", "overwrite-guard.sh"), os.X_OK))

    def test_the_ask_check_is_wired_on_askuserquestion_and_fails_open(self):
        # A deny is the only hook output that reaches the model before the dialog; it denies by
        # JSON, and the shim exits 0 on any failure.
        (cmd,) = commands("PreToolUse", "AskUserQuestion")
        self.assertEqual(cmd, 'bash "$HOME/.claude/hooks/ask-check.sh"')
        (entry,) = [e for e in S["hooks"]["PreToolUse"] if e.get("matcher") == "AskUserQuestion"]
        self.assertLessEqual(entry["hooks"][0]["timeout"], 5)
        self.assertTrue(os.access(os.path.join(REPO, "hooks", "ask-check.sh"), os.X_OK))

    def test_the_plan_check_is_wired_on_exitplanmode_and_fails_open(self):
        # The research gate: a deny before the plan dialog, by JSON. The entry runs the shim
        # only when it exists and then exits 0, and the shim exits 0 on any failure.
        check = 'bash "$HOME/.claude/hooks/plan-check.sh"'
        cmd, _ = commands("PreToolUse", "ExitPlanMode")  # beside plan-start's form
        self.assertEqual(cmd, '[ -f "$HOME/.claude/hooks/plan-check.sh" ] && ' + check + "; exit 0")
        (entry,) = [e for e in S["hooks"]["PreToolUse"] if e.get("matcher") == "ExitPlanMode"]
        self.assertLessEqual(entry["hooks"][0]["timeout"], 5)
        self.assertTrue(os.access(os.path.join(REPO, "hooks", "plan-check.sh"), os.X_OK))

    def test_the_practices_check_is_wired_on_edits_bash_and_session_start_and_fails_open(self):
        # One engine for every practices skill: L1 and L2 deny edits by JSON, L4 answers
        # SessionStart(compact), and startup carries its health line. On Bash, PreToolUse runs
        # the push gate and L3r and records HEAD for L3s, and PostToolUse tells L3s's findings.
        # The shim exits 0 on any failure, and every entry runs it only when it exists and then
        # exits 0 (review round 2, low 8: a missing shim exited 127 on every edit). A deny
        # travels as JSON on stdout, so the exit 0 can't swallow it. The engine keeps its own
        # 2 s budget under the 5 s kill. Only exit code 2 blocks, so nothing here can.
        check = 'bash "$HOME/.claude/hooks/practices-check.sh"'
        guarded = '[ -f "$HOME/.claude/hooks/practices-check.sh" ] && ' + check + "; exit 0"
        self.assertEqual(commands("PreToolUse", "Edit|Write|MultiEdit").count(guarded), 1)
        self.assertEqual(commands("SessionStart", "startup|resume|clear|compact|fork").count(guarded), 1)
        self.assertEqual(len(self.practices_bash("PreToolUse")), 1)
        self.assertEqual(len(self.practices_bash("PostToolUse")), 1)
        hooks = [h for entries in S["hooks"].values() for e in entries for h in e["hooks"]
                 if "practices-check" in h["command"]]
        self.assertEqual(len(hooks), 4)
        for h in hooks:
            self.assertIn(check, h["command"])
            self.assertIn('[ -f "$HOME/.claude/hooks/practices-check.sh" ] && ', h["command"])
            self.assertTrue(h["command"].endswith("; exit 0"), h["command"])
            self.assertNotIn("exit 2", h["command"])
            self.assertEqual(h["timeout"], 5)
        self.assertTrue(os.access(os.path.join(REPO, "hooks", "practices-check.sh"), os.X_OK))

    @staticmethod
    def practices_bash(event):
        return [c for c in commands(event, "Bash") if "practices-check" in c]

    def run_prefilter(self, cmd, command, env, stdout=""):
        payload = json.dumps({"session_id": "s", "transcript_path": "/x/s.jsonl", "cwd": "/w",
                              "hook_event_name": "PreToolUse", "tool_name": "Bash",
                              "tool_input": {"command": command}, "tool_use_id": "t1",
                              "tool_response": {"stdout": stdout, "stderr": ""}})
        return subprocess.run(["sh", "-c", cmd], input=payload, capture_output=True, text=True,
                              env=env, timeout=10)

    def stub_home(self, name):
        """A HOME whose practices-check.sh stub records each run in <home>/ran."""
        home = os.path.join(os.environ.get("TMPDIR", "/tmp"), f"{name}-{os.getpid()}")
        hooks = os.path.join(home, ".claude", "hooks")
        os.makedirs(hooks, exist_ok=True)
        self.addCleanup(shutil.rmtree, home, True)
        with open(os.path.join(hooks, "practices-check.sh"), "w") as f:
            f.write(f"cat >/dev/null; touch {os.path.join(home, 'ran')}\n")
        return home

    def test_every_practices_entry_exits_0_when_the_shim_is_missing(self):
        # Review rounds 1 and 2: `bash <missing shim>` exits 127, a hook error on every
        # matching call, the Bash entries first and then the edit and SessionStart ones.
        home = os.path.join(os.environ.get("TMPDIR", "/tmp"), f"pc-noshim-{os.getpid()}")
        os.makedirs(home, exist_ok=True)
        self.addCleanup(shutil.rmtree, home, True)
        entries = [(event, c) for event in ("PreToolUse", "PostToolUse", "SessionStart")
                   for c in commands(event) if "practices-check" in c]
        self.assertEqual(len(entries), 4)
        for event, cmd in entries:
            with self.subTest(event=event, cmd=cmd[:30]):
                p = self.run_prefilter(cmd, "git commit -m x", dict(os.environ, HOME=home))
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))

    def test_the_practices_bash_prefilters_read_only_the_command_in_linear_time(self):
        # Review round 1: bash's `*git*commit*` glob backtracks over every "git" in a large
        # payload, O(git count x length). grep -E's automaton is linear, and the pattern reads
        # only the command string, so git log's output never starts python3.
        home = self.stub_home("pc-linear")
        ran, env = os.path.join(home, "ran"), dict(os.environ, HOME=home)
        big = ".git/objects/pack\n" * ((1 << 20) // 18)
        cases = (("cat <<'EOF'\n" + big + "EOF", ""), ("git log --name-only", big),
                 ("git log -3", "commit 0123abc\nAuthor: x\n\n    git push it\n" * 3))
        for event in ("PreToolUse", "PostToolUse"):
            (cmd,) = self.practices_bash(event)
            for command, stdout in cases:
                with self.subTest(event=event, command=command[:20]):
                    start = time.monotonic()
                    p = self.run_prefilter(cmd, command, env, stdout=stdout)
                    self.assertLess(time.monotonic() - start, 1.0)
                    self.assertEqual(p.returncode, 0, p.stderr)
                    self.assertFalse(os.path.exists(ran))

    def test_the_practices_bash_prefilters_start_python_only_for_their_calls(self):
        # A stub stands in for the shim and records each run: Python must not start for any
        # other Bash call, and no call is blocked either way.
        home = self.stub_home("pc-home")
        ran, env = os.path.join(home, "ran"), dict(os.environ, HOME=home)
        fires = {"PreToolUse": ("git commit -m x", "git add -A && git commit", "git push",
                                "git -C sub push origin x", "gh pr ready 5",
                                "gh pr create --fill"),
                 "PostToolUse": ("git commit -m x", "cd a && git commit --amend")}
        quiet = ("git status", "ls -la", "gh pr view 5", "npm test", "gh issue list",
                 "echo commit")
        for event, positive in fires.items():
            (cmd,) = self.practices_bash(event)
            for command, want in [(c, True) for c in positive] + [(c, False) for c in quiet]:
                with self.subTest(event=event, command=command):
                    if os.path.exists(ran):
                        os.unlink(ran)
                    p = self.run_prefilter(cmd, command, env)
                    self.assertEqual(p.returncode, 0, p.stderr)
                    self.assertEqual(os.path.exists(ran), want)
            with self.subTest(event=event, case="push"):
                if os.path.exists(ran):
                    os.unlink(ran)
                self.run_prefilter(cmd, "git push", env)
                self.assertEqual(os.path.exists(ran), event == "PreToolUse")

    def test_the_practices_bash_hooks_let_the_call_through_without_python(self):
        # The real shim, with python3 missing from PATH: it reports the engine down and exits 0.
        home = os.path.join(os.environ.get("TMPDIR", "/tmp"), f"pc-nopy-{os.getpid()}")
        hooks, bin_ = os.path.join(home, ".claude", "hooks"), os.path.join(home, "bin")
        os.makedirs(hooks, exist_ok=True)
        os.makedirs(bin_, exist_ok=True)
        self.addCleanup(shutil.rmtree, home, True)
        os.symlink(os.path.join(REPO, "hooks", "practices-check.sh"),
                   os.path.join(hooks, "practices-check.sh"))
        for tool in ("sh", "bash", "cat", "readlink", "grep"):
            os.symlink(shutil.which(tool), os.path.join(bin_, tool))
        env = dict(os.environ, HOME=home, PATH=bin_)
        for event in ("PreToolUse", "PostToolUse"):
            (cmd,) = self.practices_bash(event)
            with self.subTest(event=event):
                p = subprocess.run([os.path.join(bin_, "sh"), "-c", cmd], input=json.dumps(
                    {"tool_name": "Bash", "tool_input": {"command": "git commit -m x"}}),
                    capture_output=True, text=True, env=env, timeout=10)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertIn("practices hooks are down", p.stdout)

    def test_every_session_start_hook_decides_every_source(self):
        # SessionStart has a fork source (/branch, --fork-session; seen firing on 2.1.316), and
        # every matcher listed only the other four, so a fork ran none of these hooks: its Bash kept the display and the shared caches.
        # Each hook either has no matcher (a new source can't skip it) or lists exactly the
        # sources not skipped below. A new source in delegation_checks' SESSION_START_SOURCES
        # fails here until each listing hook is decided; delegation-due.sh nudges once a
        # session has started with one that isn't there.
        skips = {
            # a /pass respawn starts as startup; only a compact has a stale count
            "pass-banner.sh": {"resume", "clear", "compact", "fork"},
            "context-watch.sh": {"startup", "resume", "clear", "fork"},
            "disk-free.sh": {"clear", "compact"},  # one C: warning per session
            "improver-due.sh": {"clear", "compact"},  # one check per session
            "excluded-check.sh": {"compact"},  # nothing it reads changes there
            "tmux-state.sh": {"compact"},  # an auto-compact fires mid-turn
        }
        for entry in S["hooks"]["SessionStart"]:
            (h,) = entry["hooks"]
            script = re.search(r"hooks/([\w.-]+\.sh)", h["command"]).group(1)
            with self.subTest(script=script):
                want = set(SOURCES) - skips.get(script, set())
                if "matcher" not in entry:
                    self.assertEqual(want, set(SOURCES))
                    continue
                listed = entry["matcher"].split("|")
                self.assertLessEqual(set(listed), set(SOURCES))  # no typo'd source
                self.assertEqual(set(listed), want)

    def test_the_pass_banner_is_wired_on_startup_only(self):
        # A /pass respawn starts as `startup`; the banner shows what the old session said in its
        # last turn, once. The first reply waits for SessionStart hooks, so the timeout stays
        # short.
        banner = 'bash "$HOME/.claude/hooks/pass-banner.sh"'
        self.assertEqual(commands("SessionStart", "startup"), [banner])
        (h,) = [h for e in S["hooks"]["SessionStart"] for h in e["hooks"]
                if "pass-banner" in h["command"]]
        self.assertEqual(h["timeout"], 5)
        self.assertEqual([c for entries in S["hooks"].values() for e in entries
                          for c in (h["command"] for h in e["hooks"]) if "pass-banner" in c],
                         [banner])
        self.assertTrue(os.access(os.path.join(REPO, "hooks", "pass-banner.sh"), os.X_OK))
        self.assertTrue(os.path.exists(os.path.join(REPO, "hooks", "pass_banner.py")))

    def test_the_context_watcher_is_wired_on_stop_and_main_thread_tool_calls(self):
        # PLAN.md "PR 4": the tiers block a Stop, and reach long autonomous turns through
        # PostToolUse. PostToolUse fires on every call, a subagent's too, so the inline
        # pre-filter skips agent_id payloads before any Python starts. It never blocks by exit
        # code.
        watch = 'bash "$HOME/.claude/hooks/context-watch.sh"'
        self.assertIn(watch, commands("Stop"))
        (entry,) = [e for e in S["hooks"]["PostToolUse"]
                    if any("context-watch" in h["command"] for h in e["hooks"])]
        self.assertEqual(entry["matcher"], "*")
        (h,) = entry["hooks"]
        self.assertEqual(h["command"], "i=$(cat); case \"$i\" in *'\"agent_id\"'*) ;; *) "
                         "printf '%s' \"$i\" | " + watch + " ;; esac")
        # SessionStart(compact) blanks the count, so `lane ls` shows none until a real one lands.
        self.assertEqual(commands("SessionStart", "compact"), [watch])
        hooks = [(event, h) for event in ("Stop", "PostToolUse", "SessionStart")
                 for e in S["hooks"][event] for h in e["hooks"] if "context-watch" in h["command"]]
        self.assertEqual(len(hooks), 3)
        for event, h in hooks:
            # A Stop waits up to 1.5 s for the turn's final reply (spike A8), then may run tmux
            # and git, so it gets more room than a tool call; the first reply waits for
            # SessionStart hooks.
            self.assertEqual(h["timeout"], 10 if event == "Stop" else 5)
            self.assertNotIn("exit 2", h["command"])
        self.assertTrue(os.access(os.path.join(REPO, "hooks", "context-watch.sh"), os.X_OK))
        for f in ("context_watch.py", "autopass_state.py"):
            self.assertTrue(os.path.exists(os.path.join(REPO, "hooks", f)))

    def test_the_pass_notice_is_wired_on_prompts_and_main_thread_tool_calls(self):
        # pass-respawn's waiter leaves a notice when it drops a pass; the session's next turn
        # start (a prompt, an agent's hand-back, a task notice) or main-thread tool call says it
        # once. PostToolUse fires on a subagent's calls too, so the same inline pre-filter as
        # context-watch's skips agent_id payloads before the hook starts. It never blocks by
        # exit code.
        notice = 'bash "$HOME/.claude/hooks/pass-notice.sh"'
        (prompt,) = [e for e in S["hooks"]["UserPromptSubmit"]
                     if any("pass-notice" in h["command"] for h in e["hooks"])]
        self.assertNotIn("matcher", prompt)
        self.assertEqual([h["command"] for h in prompt["hooks"]], [notice])
        (tool,) = [e for e in S["hooks"]["PostToolUse"]
                   if any("pass-notice" in h["command"] for h in e["hooks"])]
        self.assertEqual(tool["matcher"], "*")
        self.assertEqual([h["command"] for h in tool["hooks"]],
                         ["i=$(cat); case \"$i\" in *'\"agent_id\"'*) ;; *) "
                          "printf '%s' \"$i\" | " + notice + " ;; esac"])
        hooks = [(event, h) for event, entries in S["hooks"].items() for e in entries
                 for h in e["hooks"] if "pass-notice" in h["command"]]
        self.assertEqual(sorted(event for event, _ in hooks), ["PostToolUse", "UserPromptSubmit"])
        for _, h in hooks:
            self.assertEqual(h["type"], "command")
            self.assertEqual(h["timeout"], 5)  # every prompt and tool call waits for it
            self.assertNotIn("exit 2", h["command"])
        self.assertTrue(os.access(os.path.join(REPO, "hooks", "pass-notice.sh"), os.X_OK))
        self.assertTrue(os.path.exists(os.path.join(REPO, "hooks", "pass_notice.py")))

    def test_autopass_is_a_mod_command_not_a_prompt_hook(self):
        # skills/autopass is a mod (<name>@skills-dir): it registers /autopass as an immediate
        # command and runs hooks/autopass_toggle.py. A SKILL.md of the same name would make
        # the registration refuse and lose `immediate` (spike 3), and no settings hook answers it.
        self.assertFalse([h for entries in S["hooks"].values() for e in entries
                          for h in e["hooks"] if "autopass" in h["command"]])
        mod = os.path.join(REPO, "skills", "autopass")
        self.assertFalse(os.path.exists(os.path.join(mod, "SKILL.md")))
        with open(os.path.join(mod, ".claude-plugin", "plugin.json")) as f:
            self.assertEqual(json.load(f)["name"], "autopass")
        with open(os.path.join(mod, "hooks", "hooks.json")) as f:
            self.assertEqual(json.load(f), {"modules": ["./register.ts"]})
        with open(os.path.join(mod, "hooks", "register.ts")) as f:
            src = f.read()
        self.assertIn("immediate: true", src)
        self.assertIn('"$HOME/.claude/hooks/autopass_toggle.py"', src)
        self.assertTrue(os.path.exists(os.path.join(REPO, "hooks", "autopass_toggle.py")))

    def test_the_lane_hooks_are_wired_and_only_the_guard_may_block(self):
        # docs/lanes.md: the guard on every file-tool write; identity on every session start (a
        # compact is the net for an unplanned auto-compact, a fork is a new session in the lane),
        # and the mirror on Stop and SessionEnd. Both deny or speak by JSON; the guard's line
        # exits 2 only when its shim is missing or won't start (GuardLinesWithNoShim).
        ident = 'bash "$HOME/.claude/hooks/lane-identity.sh"'
        (guard,) = [c for c in commands("PreToolUse", "Edit|Write|MultiEdit") if "lane-guard" in c]
        self.assertIn('bash "$HOME/.claude/hooks/lane-guard.sh" ||', guard)
        self.assertEqual(commands("SessionStart").count(ident), 1)
        (entry,) = [e for e in S["hooks"]["SessionStart"]
                    if any(h["command"] == ident for h in e["hooks"])]
        self.assertNotIn("matcher", entry)
        for event in ("Stop", "SessionEnd"):
            self.assertEqual(commands(event).count(ident), 1, event)
        lane_hooks = [h for entries in S["hooks"].values() for e in entries for h in e["hooks"]
                      if "lane-" in h["command"]]
        self.assertEqual(len(lane_hooks), 4)
        for h in lane_hooks:
            self.assertEqual("exit 2" in h["command"], h["command"] == guard)
            self.assertLessEqual(h["timeout"], 5)
        for script in ("lane-guard.sh", "lane-identity.sh"):
            self.assertTrue(os.access(os.path.join(REPO, "hooks", script), os.X_OK), script)
        # `lane new`, `ls`, `done` and `park` need the network and gh's credential (spike S3);
        # `ls`, `open`, `done`, `park` and `addr` need to see other processes, and `park` writes
        # its flag in the state dir. `sync-main` asks gh for the merge commit, fetches, and
        # builds the merge in a store under the state dir that sandboxed Bash can't write
        # (DA15/DA16); only the lead runs it, with a PR number, so a bare `lane sync-main`
        # stays sandboxed, where it refuses. `sync` fetches and pushes the coordination repo
        # with the credential and writes its copy in the same stores' dir. Only those run sandbox-off: `lane lock
        # -- <cmd>` must stay sandboxed, or the command it wraps would run outside the sandbox
        # without the dangerouslyDisableSandbox flag the delete guard checks. `new` and `adopt`
        # run the config's `setup` through a shell, so the config lives in the state dir, which
        # sandboxed Bash can't write (docs/lanes.md S3; tests/lanes ConfigTrust).
        excluded = S["sandbox"]["excludedCommands"]
        bare = ["lane init", "lane init *", "lane new *", "lane adopt *", "lane ls", "lane ls *",
                "lane port ls", "lane port ls *", "lane port who *",
                "lane open *", "lane done *", "lane park *", "lane handover *", "lane go *",
                "lane sync",
                "lane sync-main *", "lane addr *", "lane lead"]
        self.assertEqual([p for p in excluded if p.split()[0] == "lane"], bare)
        self.assertNotIn("lane *", excluded)
        for cmd in ("lane lock gate -- true", "lane lock gate -- rm -rf build", "lane whoami",
                    "lane claim 42", "lane note x", "lane sync-main", "lane port claim 1"):
            self.assertEqual([p for p in excluded if glob_match(p, cmd)], [], cmd)
        for cmd in ("lane ls", "lane ls --json", "lane port ls", "lane port ls web",
                    "lane port who 5191", "lane open chart-fix", "lane done chart-fix",
                    "lane park chart-fix", "lane park --self", "lane handover chart-fix",
                    "lane go chart-fix quiet", "lane sync-main 42",
                    "lane sync", "lane addr lead", "lane lead"):
            self.assertTrue(any(glob_match(p, cmd) for p in excluded), cmd)

    def test_pass_respawn_runs_outside_the_sandbox(self):
        # It needs the tmux socket and the session's processes (/pass, spike S6). It is
        # sandbox-off code, so it checks every sandbox-writable input it reads (its docstring);
        # the delegated-agent policy denies it like every excluded command.
        excluded = S["sandbox"]["excludedCommands"]
        self.assertEqual([p for p in excluded if p.split()[0] == "pass-respawn"],
                         ["pass-respawn", "pass-respawn *"])
        self.assertLess(excluded.index("lane addr *"), excluded.index("pass-respawn"))
        for cmd in ("pass-respawn", "pass-respawn --compact", "pass-respawn --print -C /x"):
            self.assertTrue(any(glob_match(p, cmd) for p in excluded), cmd)
        # The allow rule skips the auto-mode classifier, which once refused a bare call as
        # "Create Unsafe Agents" (live run, 2026-10-12); the skill keeps -C first to match it.
        self.assertIn("Bash(pass-respawn -C *)", S["permissions"]["allow"])
        with open(os.path.join(REPO, "skills", "pass", "SKILL.md")) as f:
            skill = f.read()
        self.assertIn("`pass-respawn -C <toplevel> --compact`", skill)
        self.assertIn("Bash(pass-respawn -C *)", skill)
        script = os.path.join(REPO, "skills", "pass", "scripts", "pass-respawn")
        self.assertTrue(os.access(script, os.X_OK))
        with open(os.path.join(REPO, "setup.sh")) as f:
            self.assertIn('"$REPO_DIR"/skills/pass/scripts/pass-respawn', f.read())

    def test_the_delete_guard_runs_on_sandbox_off_bash_only(self):
        # Every Bash call passes the matcher; the prefilter keeps Python off the sandboxed ones,
        # which can only reach the cwd and $TMPDIR.
        (cmd,) = [c for c in commands("PreToolUse", "Bash") if "delete-guard" in c]
        self.assertIn("""*'"dangerouslyDisableSandbox":true'*""", cmd)
        self.assertIn("""*'"dangerouslyDisableSandbox": true'*""", cmd)
        self.assertIn('bash "$HOME/.claude/hooks/delete-guard.sh" ||', cmd)
        self.assertTrue(os.access(os.path.join(REPO, "hooks", "delete-guard.sh"), os.X_OK))

    def test_the_excluded_guard_runs_on_bash_and_fails_closed_for_excluded_heads(self):
        # Every Bash call passes the matcher; the guard itself decides which ones run outside the
        # sandbox. A missing, failing or slow shim falls back to a head check that blocks.
        (entry,) = [e for e in S["hooks"]["PreToolUse"]
                    if any("excluded-guard" in h["command"] for h in e["hooks"])]
        self.assertEqual(entry["matcher"], "Bash")
        (h,) = entry["hooks"]
        self.assertIn('"$t" 4 bash "$HOME/.claude/hooks/excluded-guard.sh"', h["command"])
        self.assertIn("exit 2", h["command"])
        self.assertLessEqual(h["timeout"], 5)
        self.assertTrue(os.access(os.path.join(REPO, "hooks", "excluded-guard.sh"), os.X_OK))

    def test_the_excluded_guard_fallback_blocks_excluded_heads_only(self):
        # Run the real settings.json command with no shim installed (HOME is an empty dir).
        (cmd,) = [h["command"] for e in S["hooks"]["PreToolUse"] for h in e["hooks"]
                  if "excluded-guard" in h["command"]]
        home = os.path.join(os.environ.get("TMPDIR", "/tmp"), f"eg-home-{os.getpid()}")
        os.makedirs(home, exist_ok=True)
        self.addCleanup(shutil.rmtree, home, True)
        env = dict(os.environ, HOME=home)
        cases = (("git push origin feat/x", 2), ("gh pr view 5", 2), ("lane ls", 2),
                 ("  claude --version", 2), ("codex-delegate status", 2), ("tmux ls", 2),
                 ("ls -la", 0), ("gitk", 0), ("echo git push", 0))
        for command, rc in cases:
            for sep in ((",", ":"), (", ", ": ")):
                payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}},
                                     separators=sep)
                with self.subTest(command=command, sep=sep):
                    p = subprocess.run(["sh", "-c", cmd], input=payload, capture_output=True,
                                       text=True, env=env, timeout=10)
                    self.assertEqual(p.returncode, rc, p.stderr)

    def test_the_gh_publish_check_runs_on_gh_calls_and_fails_closed(self):
        # Hayden, 2026-12-01: its own hook, failing closed, since the --body-file ask it replaces
        # used to hold even when hooks broke. A missing shim blocks every call its prefilter
        # passes, and the prefilter starts nothing for any other call.
        (entry,) = [e for e in S["hooks"]["PreToolUse"]
                    if any("gh-publish-check" in h["command"] for h in e["hooks"])]
        self.assertEqual(entry["matcher"], "Bash")
        (h,) = entry["hooks"]
        self.assertIn('"$t" 4 bash "$HOME/.claude/hooks/gh-publish-check.sh"', h["command"])
        self.assertLessEqual(h["timeout"], 5)
        self.assertTrue(os.access(os.path.join(REPO, "hooks", "gh-publish-check.sh"), os.X_OK))
        home = os.path.join(os.environ.get("TMPDIR", "/tmp"), f"gpc-home-{os.getpid()}")
        os.makedirs(home, exist_ok=True)
        self.addCleanup(shutil.rmtree, home, True)
        env = dict(os.environ, HOME=home)
        cases = (("gh pr create --draft -t x --body-file b.md", 2), ("gh issue comment 5 -b x", 2),
                 ("gh api graphql -f query='{viewer{login}}'", 2), ("cd x && gh pr edit 5 -b y", 2),
                 ("ls -la", 0), ("git push origin feat/x", 0), ("gh run list", 0))
        for command, rc in cases:
            for sep in ((",", ":"), (", ", ": ")):
                payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}},
                                     separators=sep)
                with self.subTest(command=command, sep=sep):
                    p = subprocess.run(["sh", "-c", h["command"]], input=payload,
                                       capture_output=True, text=True, env=env, timeout=10)
                    self.assertEqual(p.returncode, rc, p.stderr)

    def test_the_git_protected_guard_runs_on_sandboxed_tree_writes_and_fails_closed(self):
        # A missing shim blocks every call its prefilter passes (git and a guarded subcommand
        # word in the command), and the prefilter starts nothing for any other command. A
        # sandbox-off call passes the prefilter too: sandbox.allowUnsandboxedCommands false
        # runs it sandboxed, and only the module reads the settings that say so.
        (entry,) = [e for e in S["hooks"]["PreToolUse"]
                    if any("git-protected-guard" in h["command"] for h in e["hooks"])]
        self.assertEqual(entry["matcher"], "Bash")
        (h,) = entry["hooks"]
        self.assertIn('"$t" 4 bash "$HOME/.claude/hooks/git-protected-guard.sh"', h["command"])
        self.assertLessEqual(h["timeout"], 5)
        self.assertTrue(os.access(os.path.join(REPO, "hooks", "git-protected-guard.sh"),
                                  os.X_OK))
        home = os.path.join(os.environ.get("TMPDIR", "/tmp"), f"gpg-home-{os.getpid()}")
        os.makedirs(home, exist_ok=True)
        self.addCleanup(shutil.rmtree, home, True)
        env = dict(os.environ, HOME=home)
        cases = (("git rebase origin/main", False, 2), ("cd x && git -C .. switch main", False, 2),
                 ("git stash pop", False, 2), ("git cherry-pick a..b", False, 2),
                 ("git pull", False, 2), ("git\tam p.mbox", False, 2),
                 ("git bisect start a b", False, 2),
                 ("git rebase origin/main", True, 2), ("git status", True, 0),
                 ("git status", False, 0),
                 ("git commit -m x", False, 0), ("ls -la", False, 0),
                 ("git push origin feat/x", False, 0), ("git log --merges", False, 0))
        for command, off, rc in cases:
            for sep in ((",", ":"), (", ", ": ")):
                tool_input = {"command": command, **({"dangerouslyDisableSandbox": True}
                                                     if off else {})}
                payload = json.dumps({"tool_name": "Bash", "tool_input": tool_input},
                                     separators=sep)
                with self.subTest(command=command, off=off, sep=sep):
                    p = subprocess.run(["sh", "-c", h["command"]], input=payload,
                                       capture_output=True, text=True, env=env, timeout=10)
                    self.assertEqual(p.returncode, rc, p.stderr)
                    if rc:
                        self.assertIn("blocked", p.stderr)

    def test_the_handoff_gate_runs_on_gh_calls_and_fails_closed(self):
        # The gate refuses ready, merge and non-draft create while the handoff is stale. Its
        # prefilter passes any command naming the word gh (an alias such as `gh ship 5` names no
        # pr), in either JSON separator shape and after a JSON escape; a missing shim blocks
        # every call the prefilter passes.
        (entry,) = [e for e in S["hooks"]["PreToolUse"]
                    if any("handoff-gate" in h["command"] for h in e["hooks"])]
        self.assertEqual(entry["matcher"], "Bash")
        (h,) = entry["hooks"]
        self.assertIn('"$t" 14 bash "$HOME/.claude/hooks/handoff-gate.sh"', h["command"])
        self.assertIn("t=$(command -v timeout || command -v gtimeout) && ", h["command"])
        self.assertIn("exit 2", h["command"])
        self.assertEqual(h["timeout"], 15)
        self.assertTrue(os.access(os.path.join(REPO, "hooks", "handoff-gate.sh"), os.X_OK))
        home = os.path.join(os.environ.get("TMPDIR", "/tmp"), f"hg-home-{os.getpid()}")
        os.makedirs(home, exist_ok=True)
        self.addCleanup(shutil.rmtree, home, True)
        env = dict(os.environ, HOME=home)
        cases = (("gh pr ready 5", 2), ("gh pr merge 5", 2), ("gh ship 5", 2),
                 ("cd x && gh pr create", 2), ("echo hi\ngh pr ready", 2), ("(gh pr ready)", 2),
                 ("/usr/bin/gh pr ready", 2), ("\\gh pr ready", 2), ('"gh" pr ready', 2),
                 ("gh", 2), ("g''h pr ready", 2), ('g""h pr ready', 2), ("g\\h pr ready", 2),
                 ("g\\\nh pr ready", 2), ("x; g\\\nh pr ready", 2),
                 ("ls -la", 0), ("log high", 0), ("git push origin feat/x", 0), ("gh-pr ready", 0),
                 ("echo high right", 0), ("cat a.gh", 0), ("ghost ready", 0))
        for command, rc in cases:
            for sep in ((",", ":"), (", ", ": ")):
                payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}},
                                     separators=sep)
                with self.subTest(command=command, sep=sep):
                    p = subprocess.run(["sh", "-c", h["command"]], input=payload,
                                       capture_output=True, text=True, env=env, timeout=10)
                    self.assertEqual(p.returncode, rc, p.stderr)

    def test_the_timed_hooks_find_timeout_or_gtimeout(self):
        # macOS has no GNU timeout; Homebrew's coreutils installs it as gtimeout. Each timed hook
        # looks up timeout first (Linux runs as before), then gtimeout, and with neither it
        # takes its fail-closed branch. A guard that outlives the limit is killed and blocks.
        guard_cmd, = [h["command"] for e in S["hooks"]["PreToolUse"] for h in e["hooks"]
                      if "excluded-guard" in h["command"]]
        tree_cmd, = [h["command"] for e in S["hooks"]["PreToolUse"] for h in e["hooks"]
                     if "git-protected-guard" in h["command"]]
        policy_cmd, = commands("PreToolUse", "*")
        for cmd in (guard_cmd, tree_cmd, policy_cmd):
            self.assertIn("t=$(command -v timeout || command -v gtimeout) && ", cmd)
            self.assertNotRegex(cmd, r"(^|[ |;(])timeout [0-9]")
        root = os.path.join(os.environ.get("TMPDIR", "/tmp"), f"eg-timeout-{os.getpid()}")
        self.addCleanup(shutil.rmtree, root, True)
        hooks = os.path.join(root, "home", ".claude", "hooks")
        os.makedirs(hooks)
        for name in ("excluded-guard.sh", "git-protected-guard.sh", "subagent-policy.sh"):
            with open(os.path.join(hooks, name), "w") as f:
                f.write('cat >/dev/null; [ -z "${GUARD_SLEEP:-}" ] || sleep "$GUARD_SLEEP"\n'
                        'echo guard-ran\n')

        def bin_dir(name, timeout_as):
            d = os.path.join(root, name)
            os.makedirs(d)
            for tool in ("bash", "cat", "grep", "sleep"):
                os.symlink(shutil.which(tool), os.path.join(d, tool))
            if timeout_as:  # a wrapper, not a renamed link: multi-call coreutils reads argv[0]
                path = os.path.join(d, timeout_as)
                with open(path, "w") as f:
                    f.write(f'#!/bin/sh\nexec {shutil.which("timeout")} "$@"\n')
                os.chmod(path, 0o755)
            return d

        git = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git push"}})
        sub = json.dumps({"agent_id": "a1", "tool_name": "Bash", "tool_input": {"command": "ls"}})
        ls = json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}})
        rebase = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git rebase main"}})

        def run(cmd, payload, path, **extra):
            env = {"HOME": os.path.join(root, "home"), "PATH": path, **extra}
            return subprocess.run([shutil.which("sh"), "-c", cmd], input=payload,
                                  capture_output=True, text=True, env=env, timeout=20)

        for timeout_as in ("timeout", "gtimeout"):
            path = bin_dir(timeout_as, timeout_as)
            for cmd, payload in ((guard_cmd, git), (tree_cmd, rebase), (policy_cmd, sub)):
                with self.subTest(timeout_as=timeout_as, cmd=cmd[:40]):
                    p = run(cmd, payload, path)
                    self.assertEqual((p.returncode, p.stdout), (0, "guard-ran\n"), p.stderr)
        path = bin_dir("neither", None)
        for cmd, payload, rc in ((guard_cmd, git, 2), (guard_cmd, ls, 0), (tree_cmd, rebase, 2),
                                 (tree_cmd, ls, 0), (policy_cmd, sub, 2)):
            with self.subTest(neither=cmd[:40], payload=payload):
                p = run(cmd, payload, path)
                self.assertEqual((p.returncode, p.stdout), (rc, ""), p.stderr)
                if rc:
                    self.assertIn("blocked", p.stderr)
        for cmd, payload in ((guard_cmd, git), (tree_cmd, rebase)):
            p = run(cmd, payload, os.path.join(root, "gtimeout"), GUARD_SLEEP="9")
            self.assertEqual((p.returncode, p.stdout), (2, ""), p.stderr)

    def test_managed_settings_paths_follow_the_platform(self):
        # code.claude.com/docs/en/managed-settings.md: /etc/claude-code on Linux and WSL,
        # /Library/Application Support/ClaudeCode on macOS. Both readers load at import.
        from unittest import mock
        for platform, want in (("linux", "/etc/claude-code"),
                               ("darwin", "/Library/Application Support/ClaudeCode")):
            with self.subTest(platform=platform), mock.patch("sys.platform", platform):
                self.assertEqual(load_hook("excluded_guard").MANAGED_DIR, want)
                self.assertEqual(load_script("delegation_common.py").MANAGED_SETTINGS,
                                 want + "/managed-settings.json")
        with open(os.path.join(REPO, "skills", "delegation", "scripts", "subagent-policy")) as f:
            policy = f.read()
        self.assertIn("dc.read_settings(dc.MANAGED_SETTINGS)", policy)
        self.assertNotIn("/etc/claude-code", policy)

    def test_the_two_fallbacks_block_the_same_heads(self):
        # The settings command's fallback (shim missing or slow) and the shim's (module crashed)
        # name the excluded heads separately; both must name every excluded head.
        (cmd,) = [h["command"] for e in S["hooks"]["PreToolUse"] for h in e["hooks"]
                  if "excluded-guard" in h["command"]]
        settings_heads = set(re.search(r"\(([a-z|.\[\]-]+)\)\[ ", cmd).group(1)
                             .replace("[.]", ".").split("|"))
        with open(os.path.join(REPO, "hooks", "excluded-guard.sh")) as f:
            shim = f.read()
        shim_heads = set(re.search(r"\n\s+([a-z|.-]+)\)\n\s+printf", shim).group(1).split("|"))
        heads = {p.split()[0] for p in S["sandbox"]["excludedCommands"]}
        self.assertEqual(settings_heads, heads)
        self.assertEqual(shim_heads, heads)

    def test_the_excluded_guard_s_install_dirs_are_write_protected(self):
        # The PATH dirs and install dirs an excluded head resolves through on a stock setup; the
        # machine's own (hq, sdk) go in settings.machine.json. An Edit deny rule binds sandboxed
        # Bash and the Edit and Write tools, so these are not denyWrite lines, which bind Bash
        # only and protect nothing outside dotclaude to the guard. Subagents' file tools too.
        deny = S["permissions"]["deny"]
        sandbox_deny = S["sandbox"]["filesystem"]["denyWrite"]
        for p in ("~/.local/bin", "~/.bun/bin", "~/.cargo/bin", "~/.local/share/claude",
                  "~/.local/lib"):
            self.assertIn(f"Edit({p}/**)", deny)
            self.assertNotIn(p, sandbox_deny)
            self.assertIn(p, POLICY["protect"]["write_denied"])

    def test_the_python_user_site_is_write_protected(self):
        # A usercustomize.py or .pth file in the user site runs in every Python that doesn't
        # pass -I, some of it outside the sandbox (DA17). Sandboxed Bash can't write there; the
        # Edit deny keeps the Edit and Write tools (and subagents') out too. ~/.local/lib also
        # holds npm's global prefix, which excluded heads resolve through.
        deny = S["permissions"]["deny"]
        for p in ("~/.local/lib", "~/Library/Python"):   # Linux, macOS
            self.assertIn(f"Edit({p}/**)", deny)
            self.assertNotIn(p, S["sandbox"]["filesystem"]["denyWrite"])
            self.assertIn(p, POLICY["protect"]["write_denied"])
        self.assertNotIn("Edit(~/.local/lib/node_modules/**)", deny)   # covered by the wider rule

    def test_the_chrome_devtools_config_chrome_and_profile_are_write_protected(self):
        # chrome-devtools-mcp reads ~/.config/cd4a/config.json at every session start and runs
        # its executablePath, ~/chrome/current, on its profile, outside the sandbox
        # (setup-chrome-wsl.sh writes the first two). An Edit deny binds sandboxed Bash and the
        # file tools alike, so these are not denyWrite lines.
        for p in ("~/.config/cd4a", "~/chrome", "~/.cache/chrome-devtools-mcp"):
            self.assertIn(f"Edit({p}/**)", S["permissions"]["deny"])
            self.assertNotIn(p, S["sandbox"]["filesystem"]["denyWrite"])
            self.assertIn(p, POLICY["protect"]["write_denied"])

    def test_lane_sync_main_s_store_is_write_protected_both_ways(self):
        # lane sync-main checks a merge out from its store (DA15/DA16) and refuses to build one
        # unless the live settings hold both rules (store_guard), so like dotclaude's own guard
        # code it is an Edit deny and a denyWrite line at once.
        self.assertIn("Edit(~/.local/state/dotclaude/verified/**)", S["permissions"]["deny"])
        self.assertIn("~/.local/state/dotclaude/verified",
                      S["sandbox"]["filesystem"]["denyWrite"])

    # Home paths that code outside the sandbox runs, sources or trusts (DA12 (a), SW1, SW3, SW4,
    # SW7, SW12, SW14). Each is one Edit deny, which binds the Edit and Write tools, subagents'
    # file tools and sandboxed Bash (the glob: DR3). A deny can't be carved back with an allow, so these are named
    # one by one instead of by a glob over ~/.*, which would also take ~/.claude/projects.
    HOME_DIRS = ("~/.local", "~/.config", "~/.ssh", "~/.bun", "~/.cargo", "~/.rustup", "~/.npm",
                 "~/.pub-cache", "~/.oh-my-zsh", "~/.codex", "~/.agents", "~/.vscode-server",
                 "~/bin", "~/node_modules", "~/.aws", "~/.google_workspace_mcp", "~/.docker",
                 "~/.supabase", "~/.azure", "~/.op",
                 "~/Library/Application Support/Bitwarden CLI")
    CACHES = ("uv", "pip", "pnpm", "node", "node-gyp", "ms-playwright", "go-build", "puppeteer",
              "google-chrome-for-testing-headless", "pipx")
    HOME_FILES = (".zshrc", ".zshenv", ".zprofile", ".zlogin", ".zlogout", ".bashrc",
                  ".bash_profile", ".bash_login", ".bash_logout", ".profile", ".gitconfig",
                  ".tmux.conf", ".inputrc", ".lesskey", ".less", ".zcompdump", ".zcompdump*",
                  "CLAUDE.md", "CLAUDE.local.md", ".mcp.json", ".npm-init.js",
                  ".bash_aliases", ".curlrc", ".wgetrc", ".vimrc", ".exrc", ".pdbrc", ".gdbinit",
                  ".pypirc", ".yarnrc", ".yarnrc.yml", ".bunfig.toml", ".condarc", ".gemrc",
                  ".irbrc", ".Rprofile", ".p10k.zsh", ".fzf.zsh", ".fzf.bash",
                  ".netrc", ".git-credentials", ".secrets.env", ".npmrc", ".claude.json",
                  ".zsh_history", ".bash_history")
    CLAUDE_DIRS = ("agents", "skills", "hooks", "commands", "plugins", "sessions", "rules",
                   "output-styles", "workflows", "routines", "dev-mods", "daemon")
    CLAUDE_FILES = ("CLAUDE.md", ".claude.json", ".credentials.json", "settings.json",
                    "settings.local.json", "notify-toast.ps1", "daemon.json",
                    "scheduled_tasks.json", "launch.json", "loop.md")

    @staticmethod
    def edit_denied(path):
        """Whether an Edit deny rule covers the path (~/ or absolute): a rule's * stays within
        one path part, its **/ spans any number of them, its /** takes everything below, and it
        covers what sits under a dir it matches."""
        home = "/home/x"
        path = path.replace("~", home, 1) if path.startswith("~/") else path
        for rule in S["permissions"]["deny"]:
            m = re.fullmatch(r"Edit\((.+)\)", rule)
            if not m:
                continue
            body = m.group(1)
            body = home + body[1:] if body.startswith("~/") else body[1:]   # // is the root
            tree = body.endswith("/**")
            regex = (re.escape(body[:-3] if tree else body).replace(r"/\*\*/", "/(?:.*/)?")
                     .replace(r"\*", "[^/]*"))
            if re.fullmatch(regex + ("/.*" if tree else "(/.*)?"), path):
                return True
        return False

    def test_the_home_paths_unsandboxed_code_trusts_are_edit_denied(self):
        deny = S["permissions"]["deny"]
        rules = [f"Edit({p}/**)" for p in self.HOME_DIRS]
        rules += [f"Edit(~/.cache/{c}/**)" for c in self.CACHES]
        rules += [f"Edit(~/{f})" for f in self.HOME_FILES]
        rules += [f"Edit(~/.claude/{d}/**)" for d in self.CLAUDE_DIRS]
        rules += [f"Edit(~/.claude/{f})" for f in self.CLAUDE_FILES]
        self.assertEqual([r for r in rules if r not in deny], [])

    def test_real_targets_behind_each_row_are_covered(self):
        # One real path per reader, so a rule that loses its dir or its spelling fails here.
        for path in ("~/.local/state/dotclaude/lanes/x.toml",
                     "~/.local/share/uv/python/cpython/bin/python",
                     "~/.local/aws-cli/v2/current/dist/aws", "~/.local/go/bin/go",
                     "~/.config/git/config", "~/.config/systemd/user/x.service",
                     "~/.bun/install/global/node_modules/ccstatusline/dist/ccstatusline.js",
                     "~/.bun/_bun", "~/.cargo/env", "~/.cargo/registry/src/x/build.rs",
                     "~/.rustup/settings.toml", "~/.npm/_npx/abc/node_modules/.bin/x",
                     "~/.pub-cache/hosted/pub.dev/hooks/x.dart", "~/.oh-my-zsh/lib/git.zsh",
                     "~/.codex/plugins/cache/x", "~/.codex/config.toml",
                     "~/.agents/skills/x/SKILL.md", "~/.vscode-server/server-env-setup",
                     "~/.vscode-server/bin/abc/node", "~/bin/tmux-remote",
                     "~/node_modules/bufferutil/index.js", "~/.cache/uv/x",
                     "~/.cache/node/corepack/v1/pnpm/9/x", "~/.cache/puppeteer/x", "~/.zcompdump",
                     "~/.zcompdump-box-5.9", "~/CLAUDE.md", "~/.claude.json",
                     "~/.claude/.claude.json", "~/.claude/settings.local.json",
                     "~/.claude/skills/new/.claude-plugin/plugin.json", "~/.claude/agents/x.md",
                     "~/.claude/plugins/cache/x/hooks/hooks.json", "~/.claude/sessions/1.json"):
            self.assertTrue(self.edit_denied(path), path)

    def test_what_a_session_must_write_stays_open(self):
        # A deny can't be carved back, so a rule that grows over one of these breaks memory,
        # plan files, background jobs or the sandbox's own caches. Lanes and projects too.
        for path in ("~/.claude/projects/-x/memory/MEMORY.md", "~/.claude/plans/x.md",
                     "~/.claude/jobs/x/tmp/y", "~/.claude/keybindings.json",
                     "~/.cache/claude-sandbox/npm/x", "~/dotclaude/README.md",
                     "~/dotclaude-lanes/x/README.md", "~/code/x/.claude/notes.md",
                     "~/code/x/settings.json", "~/code/x/data.jsonl", "~/scratch/x", "~/Downloads/x", "~/.claude/settings.machine.json"):
            self.assertFalse(self.edit_denied(path), path)

    def test_every_dotclaude_deny_write_path_is_edit_denied_too(self):
        # A denyWrite line binds sandboxed Bash only, and these run outside the sandbox. The
        # denyWrite lines stay beside the rules: pass-respawn reads only those. A dir's rule ends
        # in /**, the one form excluded_guard reads.
        deny = S["permissions"]["deny"]
        paths = [p for p in S["sandbox"]["filesystem"]["denyWrite"] if p.startswith("~/dotclaude/")]
        self.assertIn("~/dotclaude/hooks", paths)
        want = {f"Edit({p}/**)" if os.path.isdir(os.path.join(REPO, p[len("~/dotclaude/"):]))
                else f"Edit({p})" for p in paths}
        self.assertEqual({r for r in deny if r.startswith("Edit(~/dotclaude/")}, want)
        for path in ("hooks/new.py", "skills/x/scripts/y", "tests/setup/test_x.py", "setup.sh"):
            self.assertTrue(self.edit_denied("~/dotclaude/" + path), path)

    def test_the_guard_code_rules_leave_other_checkouts_and_the_docs_open(self):
        # Work goes on in lanes and agent worktrees, and the lead writes the status docs.
        for path in ("~/dotclaude/STATUS.md", "~/dotclaude/PLAN.md", "~/dotclaude/README.md",
                     "~/dotclaude/docs/lanes.md", "~/dotclaude/templates/PLAN.md",
                     "~/dotclaude/.claude/worktrees/agent-x/hooks/y.py",
                     "~/dotclaude/.claude/worktrees/agent-x/setup.sh",
                     "~/dotclaude-lanes/x/hooks/y.py", "~/dotclaude-lanes/x/setup.sh"):
            self.assertFalse(self.edit_denied(path), path)

    def test_project_settings_and_transcripts_are_edit_denied(self):
        # In every project, its lanes and any path on the disk. The rest of a project's .claude,
        # and memory files beside the transcripts, stay open (the test above and here).
        for name in ("settings.json", "settings.local.json"):
            for root in ("~/code/x", "~/code/x-lanes/y", "~/code/x/sub/dir", "/srv/x", ""):
                self.assertTrue(self.edit_denied(f"{root}/.claude/{name}"), f"{root} {name}")
            for path in (f"~/code/x/.claude/{name}.md", f"~/code/x/.claude/my-{name}",
                         f"~/code/x/my.claude/{name}", f"~/code/x/.claude/sub/{name}"):
                self.assertFalse(self.edit_denied(path), path)
        for path in ("-x/1.jsonl", "-x/1/subagents/agent-2.jsonl", "1.jsonl"):
            self.assertTrue(self.edit_denied(f"~/.claude/projects/{path}"), path)
        for path in ("-x/memory/note.md", "-x/1/tool-results/a.txt", "-x/1/subagents/a.meta.json"):
            self.assertFalse(self.edit_denied(f"~/.claude/projects/{path}"), path)

    def test_every_deny_read_entry_is_edit_denied_too(self):
        # A credential or history file a session can't read is one it mustn't replace either.
        for p in S["sandbox"]["filesystem"]["denyRead"]:
            self.assertTrue(self.edit_denied(p) or self.edit_denied(p + "/x"), p)

    def test_every_edit_rule_is_spelled_from_home_or_the_root(self):
        # A single leading / is relative to the settings file, so it would protect nothing.
        for rule in S["permissions"]["deny"] + S["permissions"]["ask"]:
            if rule.startswith("Edit("):
                self.assertRegex(rule, r"^Edit\((//|~/)", rule)

    def test_the_machine_overlay_prompts_and_sandboxed_bash_can_t_write_it(self):
        # setup.sh merges it into the live settings, so a write there becomes hooks that run
        # outside the sandbox after the next install. An ask, so a session can still propose an
        # edit: with the live settings denied, it is the one route left for a settings change.
        self.assertIn("Edit(~/.claude/settings.machine.json)", S["permissions"]["ask"])
        self.assertIn("~/.claude/settings.machine.json", S["sandbox"]["filesystem"]["denyWrite"])

    def test_the_subagent_policy_denies_the_same_home_paths(self):
        # The policy reads realpaths and matches below a listed path, so ~/.claude covers its
        # children and ~/.local its own.
        denied = POLICY["protect"]["write_denied"]
        for p in (*self.HOME_DIRS, *(f"~/.cache/{c}" for c in self.CACHES),
                  *(f"~/{f}" for f in self.HOME_FILES if "*" not in f)):
            self.assertTrue(any(p == d or p.startswith(d + "/") for d in denied), p)

    def test_the_practices_off_switch_s_usual_spellings_are_denied(self):
        # A `!` line goes around permission rules. A sandboxed run can't write the file anyway;
        # these stop the command's usual spellings with the sandbox off (PG4).
        for command in ("practices-gate off . --until 2999-01-01", "practices-gate status",
                        "~/.local/bin/practices-gate off . --until 2999-01-01",
                        "/home/x/dotclaude/bin/practices-gate off . --until 2999-01-01",
                        "./practices-gate off . --until 2999-01-01",
                        "python3 -I practices-gate off . --until 2999-01-01",
                        "python3 -I bin/practices-gate off . --until 2999-01-01",
                        "/usr/bin/python3 -I practices-gate off . --until 2999-01-01"):
            self.assertNotEqual(matching("deny", command), [], command)

    def test_every_allow_rule_on_an_excluded_command_sits_behind_the_guard(self):
        # An allow rule skips the classifier, so an excluded command it covers must meet the
        # guard first.
        samples = [s for e in inv.EXCLUDED for s in e.samples] + inv.NO_ASK
        covered = [r for r in S["permissions"]["allow"]
                   if any(glob_match(r[len("Bash("):-1], s) for s in samples)]
        if covered:
            self.assertTrue(any("excluded-guard.sh" in c for c in commands("PreToolUse", "Bash")),
                            covered)

    def test_the_lane_allow_rules_are_the_ones_the_docs_name(self):
        # The lanes skill and docs/lanes.md name the subcommands that skip the classifier; the
        # allow rules must be exactly those, every one an excluded command behind the guard, and
        # the asks on their raw flags must still catch.
        allowed = {r[len("Bash(lane "):-1].split()[0] for r in S["permissions"]["allow"]
                   if r.startswith("Bash(lane ")}
        for doc in ("skills/lanes/SKILL.md", "docs/lanes.md"):
            with open(os.path.join(REPO, doc)) as f:
                text = " ".join(f.read().split())
            m = re.search(r"((?:`[\w-]+`, )+`[\w-]+` and `[\w-]+`) (?:have|take) allow rules", text)
            self.assertIsNotNone(m, doc)
            self.assertEqual(set(re.findall(r"`([\w-]+)`", m.group(1))), allowed, doc)
        for sub in sorted(allowed):
            # `ls` and `lead` take no argument: `lane lead x` matches neither of its rules.
            # `port` has its verbs, each read-only: `ls` and `who`.
            samples = {"ls": ["lane ls"], "lead": ["lane lead"], "sync": ["lane sync"],
                       "port": ["lane port ls", "lane port ls x", "lane port who 5191"]}
            for sample in samples.get(sub, [f"lane {sub} x"]):
                self.assertTrue(matching("allow", sample), sample)
                self.assertTrue(excluded_by(sample), sample)
        for verb in ("lane port claim 5191", "lane port x"):  # only the read-only verbs
            self.assertFalse(matching("allow", verb), verb)
            self.assertFalse(excluded_by(verb), verb)
        for raw in ("lane done x --abandon", "lane init --setup y", "lane init --root y",
                    "lane init --push-ok", "lane init --cap 3 --push-ok",
                    "lane init --coord-repo https://github.com/o/r",
                    "lane init --device pc --coord-repo=git@github.com:o/r",
                    "lane init --status-limit 0", "lane init --status-limit=120",
                    "lane init --tray", "lane init --cap 3 --tray",
                    "lane init --plan-start", "lane init --cap 3 --plan-start"):
            self.assertTrue(matching("ask", raw), raw)
        # Naming the device or the person sends nothing anywhere new.
        self.assertFalse(matching("ask", "lane init --device pc --person Hayden"))
        self.assertFalse(matching("ask", "lane init --no-push-ok"))  # turning it off is safe
        self.assertFalse(matching("ask", "lane init --no-tray"))
        self.assertFalse(matching("ask", "lane init --no-plan-start"))

    def test_the_tray_needs_no_deny_rule_of_its_own(self):
        # Its plugin and store program run outside the sandbox (docs/tray.md). The links setup.sh
        # makes, their target in the checkout and the store are each under a rule that was here.
        deny = S["permissions"]["deny"]
        self.assertIn("Edit(~/.claude/skills/**)", deny)  # the plugin's link
        self.assertIn("Edit(~/.local/**)", deny)  # the `tray` link, the store, the switch
        deny_write = S["sandbox"]["filesystem"]["denyWrite"]
        for path in ("~/dotclaude/skills", "~/dotclaude/hooks"):
            self.assertIn(path, deny_write)
        # Sandboxed Bash writes only what allowWrite adds to its own folders: never the state dir.
        for path in S["sandbox"]["filesystem"].get("allowWrite", []):
            self.assertFalse(path.startswith("~/.local"), path)

    def test_memory_is_committed_at_session_start_and_stop(self):
        # Every SessionStart source (a /clear too) and every Stop: Bash edits to memory are
        # caught within a turn. Never blocks.
        for event in ("SessionStart", "Stop"):
            with self.subTest(event=event):
                (entry,) = [e for e in S["hooks"][event]
                            if any("memory-git.sh" in h["command"] for h in e["hooks"])]
                self.assertNotIn("matcher", entry)
                (h,) = entry["hooks"]
                self.assertEqual(h["command"], 'bash "$HOME/.claude/hooks/memory-git.sh"')
                self.assertLessEqual(h["timeout"], 5)
        self.assertTrue(os.access(os.path.join(REPO, "hooks", "memory-git.sh"), os.X_OK))

    def test_a_rearm_never_waits_on_a_permission_prompt(self):
        self.assertIn("Bash(delegation-ledger wait *)", S["permissions"]["allow"])

    def test_destructive_git_is_denied_and_anything_that_can_reach_main_asks(self):
        # Claude Code matches a Bash rule as a glob whose * spans spaces, deny beats ask, and
        # ask beats allow (verified live on 2.1.288 in default and auto mode). Each part of a
        # compound command is checked on its own (verified in default mode). Wrappers other than
        # these bash -c forms (bash -lc, sh -c, eval, git -c k=v) are left to auto mode's
        # classifier. A rule can't see the current branch, so every push form that could land
        # on main without naming it (no refspec, HEAD, @, --all, --mirror, a leading flag) asks;
        # the explicit `git push origin <branch>` runs. Merges ask. Leaks, accepted (Hayden,
        # 2026-10-05): a refspec-less push with a flag after the branch-less remote is caught,
        # but `git push origin feat -u`-style trailing flags and other remotes are not checked.
        # Also accepted (Hayden, 2026-10-07): deleting a non-main branch with `origin :feat`,
        # since no rule can catch ` :` without a :* (see the lint test below). A trailing delete
        # flag asks (Hayden, 2026-12-01): `--de` is the shortest prefix git takes for --delete
        # (its only other --d option is --dry-run). Accepted: a short bundle with d after another
        # letter (`feat -ud`), since a glob for it would also match --dry-run.
        denied = ["git push --force origin feat", "git push -f origin feat",
                  "git push origin feat --force", "git push origin feat -f",
                  "git push --force-with-lease origin feat",
                  # Only a lease pinned to the pushed ref and a sha escapes the deny rules
                  # (Hayden, 2026-12-01); excluded_guard.py refuses every other force spelling
                  # these narrow globs can't tell from it (a short refspec, a bare --force-w
                  # prefix, a lease on another ref). Bare forms stay denied here even with hooks off.
                  "git push origin feat --force-with-lease", "git push origin feat --force --no-verify",
                  "git push origin feat --force-with-lease --force-if-includes",
                  "git -C . push origin feat --force-with-lease", "git -C . push --force origin feat",
                  "git push --force", "git push --force-with-lease", "git -C . push --force",
                  "git -C . push --force-with-lease", "git -C . push --force-with-lease origin feat",
                  "git -C . push origin feat --force --no-verify",
                  "git -C . push origin feat --force-with-lease --no-verify",
                  "git -C . push --force origin feat", "git -C . push -f origin feat",
                  "git -C . push origin feat --force", "git -C . push origin feat -f",
                  "git reset --hard", "git reset HEAD --hard",
                  "git -C . reset --hard", "git -C . reset HEAD --hard",
                  # --merge drops a staged change too; --keep refuses to.
                  "git reset --merge", "git reset HEAD --merge",
                  "git -C . reset --merge", "git -C . reset HEAD --merge",
                  "git clean -fd", "git clean -d -f", "git -C . clean -fd",
                  'bash -c "git push --force origin feat"', 'bash -c "git reset --hard"']
        asked = ["git push", "git push origin", "git push --no-verify", "git push -u origin feat",
                 "git push origin --no-verify", "git push origin main", "git push origin feat:main",
                 "git push origin HEAD", "git push origin @", "git push origin feat --all",
                 "git push origin feat --mirror", "git push origin :main",
                 "git -C . push", "git -C . push origin feat",
                 # A force the deny rules miss still asks.
                 "git push origin +feat", "git push -uf origin feat",
                 "git push origin feat --delete", "git push origin feat --de",
                 "git push origin feat -d", "git push origin feat -du",
                 "git push origin feat --no-verify --delete",
                 # A leading flag still asks, pinned lease or not.
                 "git push --force-with-lease=refs/heads/feat:0123abcd origin feat:refs/heads/feat",
                 "git push origin main:refs/heads/main --force-with-lease=refs/heads/main:0123abcd",
                 # master asks as main does (review round 3): with hooks off the narrowed
                 # force globs don't stop a pinned lease on it.
                 "git push origin master",
                 "git push origin master:refs/heads/master --force-with-lease=refs/heads/master:0123abcd",
                 # gh api's merges ask in hooks/gh_publish_check.py instead (inventory HOOK_ASKS).
                 "gh pr merge 5 --squash",
                 # The lanes skill's --admin retry (lane merge-admin) asks like any merge.
                 "gh pr merge 5 --merge --admin --match-head-commit 0123abcd",
                 # --output writes a file, which the read-only git allows below must not cover.
                 "git log --output=README.md", "git diff --output=x"]
        # Pushes to a named branch and the PR lifecycle short of a merge run (Hayden still
        # approves each in words; 2026-10-09 he extended his "perms for PR requests" to ready,
        # edit, comment, close and reopen, after the classifier refused the handoff skill's own
        # `gh pr ready` as an unrequested commit).
        # gh api's file reads ask (the inventory's gh file rules); a pr or issue body file runs,
        # checked by hooks/gh_publish_check.py instead (Hayden, 2026-12-01).
        # Read-only git and pipe filters skip the classifier, which once refused a
        # `git status -sb | head -1` as an unrequested commit. Each part of a pipe needs its
        # own rule (live probe, 2.1.293), hence head, tail, wc and grep.
        allowed = ["git push origin feat/x", "git push origin feat-force-fix",
                   "git push origin fix/x --follow-tags", "git push origin fix/x --tags",
                   "git push origin fix/x --dry-run", "git push origin fix-d",
                   "git push origin feat -ud",  # accepted, see above
                   "git push origin feat:refs/heads/feat --force-with-lease=refs/heads/feat:0123abcd",
                   "git push origin feat:refs/heads/feat --force-with-lease=refs/heads/feat:0123abcd --force-if-includes",
                   "git push origin feat/x:refs/heads/feat/x --force-with-lease=refs/heads/feat/x:0123abcd",
                   "gh pr create --base main --head feat/x",
                   "gh pr ready 5", "gh pr ready 5 --repo o/r", "gh pr edit 5 --body x",
                   "gh pr comment 5 --body x", "gh pr close 5", "gh pr reopen 5",
                   "git push origin :feat",
                   "git status", "git status -sb", "git log", "git log --oneline -5",
                   "git diff", "git diff HEAD", "git show", "git show HEAD:README.md",
                   "git rev-parse HEAD", "head", "head -1", "tail -n 5", "wc -l", "grep -n x a"]
        # No -C forms and no verb prefix: * spans spaces, so `git -C * log*` or `git diff*`
        # would let a commit, a branch delete or difftool through.
        not_allowed = ["git difftool", 'git -C . commit -m "log"', 'git commit -m "git status"',
                       "git branch -D feat", "git -C . status", "git statusx"]
        # rm never asks: the sandbox bounds where it writes, and subagent-policy keeps a
        # delegated rm -r in its root (README has the overlay that brings the asks back).
        neither = ['git commit -am "push --force docs"', "git status",
                   "git reset --keep HEAD~1", "git reset --soft HEAD~1",
                   "rm a.txt", "rm -rf build", "rm -R build", "rm -f a.txt", "rm build -r",
                   "rm -v draft.txt"]
        for c in denied:
            self.assertTrue(matching("deny", c), c)
        for c in asked:
            self.assertFalse(matching("deny", c), c)
            self.assertTrue(matching("ask", c), c)
        for c in neither:
            self.assertFalse(matching("deny", c) + matching("ask", c), c)
        for c in allowed:
            self.assertFalse(matching("deny", c) + matching("ask", c), c)
            self.assertTrue(matching("allow", c), c)
        for c in not_allowed:
            self.assertFalse(matching("allow", c), c)
        for c in asked:  # ask beats allow, so an allow rule may cover these too
            self.assertTrue(matching("ask", c), c)
        # Every Bash rule is the only one of its kind that catches some case, so dropping one
        # fails. The inventory's rules bring their own cases; the Edit deny rules are the
        # excluded guard's (test_the_excluded_guard_s_install_dirs_are_write_protected).
        for kind, cases in (("deny", denied + [s for r in inv.DENIES for s in r.samples]),
                            ("ask", asked + [s for r in inv.ASKS for s in r.samples])):
            for rule in [r for r in S["permissions"][kind] if r.startswith("Bash(")]:
                self.assertIn([rule], [matching(kind, c) for c in cases], rule)

    def test_every_gh_step_the_workflow_names_has_a_rule(self):
        # Hayden's rule (2026-10-05): only merges and pushes to main need his click. The rules
        # covered `gh pr create` alone, so the handoff skill's own `gh pr ready <n>` fell to the
        # classifier, which passed it in one session and refused it in another (2026-10-09).
        # Every `gh pr` or `gh run` verb that CLAUDE.md, a skill or an agent tells Claude to run
        # needs an allow or ask rule, so a new workflow step fails here instead of in a session.
        docs = ([os.path.join(REPO, "CLAUDE.md")]
                + glob.glob(os.path.join(REPO, "skills", "**", "*.md"), recursive=True)
                + glob.glob(os.path.join(REPO, "agents", "*.md")))
        verbs = set()
        for path in docs:
            with open(path) as f:
                verbs |= set(re.findall(r"\bgh (?:pr|run) [a-z]+", f.read()))
        self.assertIn("gh pr ready", verbs)  # the scan still reaches the handoff skill
        for verb in sorted(verbs):
            with self.subTest(verb=verb):
                command = verb + " 5"
                self.assertTrue(matching("allow", command) or matching("ask", command), verb)

    def test_the_merge_step_s_check_read_runs_by_rule(self):
        # The lanes skill has a lane read the required checks before every merge with one bare
        # `gh api graphql` (lane merge-admin, 2026-12-02: Hayden picked a copy-paste command over
        # a script). It must stay a read the allow rule covers: a -F or a query naming mutation
        # would ask on every merge, and an unexcluded form would fail in the sandbox.
        with open(os.path.join(REPO, "skills", "lanes", "SKILL.md")) as f:
            reads = [line.strip() for line in f if line.strip().startswith("gh api graphql ")]
        self.assertEqual(len(reads), 1, reads)
        read = (reads[0].replace("<owner>", "o").replace("<repo>", "r")
                .replace("<n>", "5").replace("<sha>", "0123abcd" * 5))
        self.assertNotIn("<", read.split("--jq")[0])  # every placeholder filled
        self.assertNotIn(" -F", read)
        self.assertNotIn("mutation", read)
        self.assertEqual(matching("allow", read), ["Bash(gh api graphql *)"])
        self.assertFalse(matching("ask", read) + matching("deny", read), read)
        self.assertTrue(excluded_by(read), read)

    def test_the_gh_hook_holds_the_merge_ask_and_reads_pass(self):
        # Hayden moved the merge ask into the gh hook (2026-12-02): `Bash(gh api *merge*)` asked
        # on any call naming merge, reads included. Only `gh pr merge` keeps a settings rule;
        # the hook asks on every merge sample and passes every read, which no rule asks on.
        self.assertEqual([r for r in S["permissions"]["ask"] if "merge" in r.lower()],
                         ["Bash(gh pr merge*)"])
        hook = load_hook("gh_publish_check")
        with tempfile.TemporaryDirectory() as tmp:
            # No index, so the private denylists stay unread; no sample reads a file.
            with mock.patch.object(hook, "INDEX", os.path.join(tmp, "no-index")):
                def judge(command):
                    return hook.judge({"tool_name": "Bash", "cwd": tmp,
                                       "tool_input": {"command": command}})
                for entry in inv.HOOK_ASKS:
                    self.assertEqual(entry.hook, "gh_publish_check")
                    for command in entry.samples:
                        with self.subTest(command=command):
                            self.assertEqual((judge(command) or ("none",))[0], "ask")
                for command in inv.MERGE_READS:
                    with self.subTest(command=command):
                        self.assertIsNone(judge(command))
                        self.assertFalse(matching("ask", command) + matching("deny", command))

    def test_no_rule_uses_the_colon_star_forms(self):
        # The glob model above is only true without a :*. Live probe, 2.1.293: a trailing :* is
        # the legacy prefix form (its other * stays literal, so `git push * :*` never matched),
        # and any other :* prints a warning at every start. `\:*` and `[:]*` don't escape it.
        for kind in ("allow", "ask", "deny"):
            for rule in S["permissions"][kind]:
                self.assertNotIn(":*", rule, f"{kind}: {rule}")

    def test_the_stop_sound_rings_for_the_main_session_only(self):
        # Stop fires for subagents too; an inline sound rang for every one of them.
        stops = commands("Stop")
        self.assertIn('bash "$HOME/.claude/hooks/stop-ring.sh"', stops)
        self.assertFalse(any("powershell.exe" in c for c in stops), stops)
        self.assertTrue(os.access(os.path.join(REPO, "hooks", "stop-ring.sh"), os.X_OK))


def excluded_by(command):
    return [p for p in S["sandbox"]["excludedCommands"] if glob_match(p, command)]


# An option in claude's --help: its names, any values, then its text or the line's end.
OPTION = re.compile(r"\s*(?:(-\w), )?(--[\w-]+)(?:, (--[\w-]+))?(?: <[^>]+>| \[[^]]+\])*(?:  |$)")


def help_options(text):
    """(short, long, second long) of each option in a --help text, "" for none. Every section but
    "Examples:" is read, so a flag under a new heading is seen, and a layout it can't read raises.
    A line indented more than 8 is an option's wrapped text, one not indented is a description's,
    and "- " starts a list item."""
    text = re.sub(r"^Examples:\n(?:[ \t].*\n|\n)*", "", text + "\n", flags=re.M)
    lines = re.findall(r"^[ \t]{1,8}-\S.*", text, re.M)
    found = [OPTION.match(line) for line in lines]
    unread = [line for line, m in zip(lines, found) if not m]
    if unread or ("Options:" in text and not found):  # `claude attach` has neither
        raise AssertionError(f"can't read the options: {unread or text[:200]}")
    return [m.groups("") for m in found]


def help_text(*argv):
    p = subprocess.run(["claude", *argv, "--help"], capture_output=True, text=True, timeout=30)
    return p.stdout


class HelpOptions(unittest.TestCase):
    def test_each_spelling_is_read(self):
        text = ("Usage: claude x\n\nOptions:\n  -d, --debug [filter]  Debug\n"
                "  --allowedTools, --allowed-tools <tools...>  Tools\n      -- wrapped text\n"
                "  --long-one\n                         Its text\n\n  -h, --help  Help\n\n"
                "Examples:\n  claude x \\\n    --debug\n")
        self.assertEqual(help_options(text.replace("      -- wrapped", " " * 24 + "-- wrapped")),
                         [("-d", "--debug", ""), ("", "--allowedTools", "--allowed-tools"),
                          ("", "--long-one", ""), ("-h", "--help", "")])
        self.assertEqual(help_options("Usage: claude attach <id>\n\n  Open it.\n"), [])

    def test_a_flag_outside_the_options_section_is_read(self):
        page = "Usage: claude x\n\nOptions:\n  -h, --help  Help\n"
        for more in ("\nAdvanced options:\n  --zap  Text\n", "\nExamples:\n  claude x\n\n"
                     "Flags:\n  --zap  Text\n", "\t--zap  Text\n"):
            with self.subTest(more=more):
                self.assertEqual(help_options(page + more),
                                 [("-h", "--help", ""), ("", "--zap", "")])
        self.assertEqual(help_options("Usage: claude x\n\nFlags:\n  --zap  Text\n"),
                         [("", "--zap", "")])

    def test_a_dash_in_prose_is_no_option(self):
        self.assertEqual(help_options(
            "Usage: claude x\n\nStarts a session, use\n-p/--print for output\n\nNotes:\n"
            "  - Needs a trusted folder\n\nOptions:\n  -h, --help  Help\n"), [("-h", "--help", "")])

    def test_a_layout_it_cant_read_raises(self):
        for line in ("  --debug, -x  text", "  --model|--zap <v>", "  --a, --b, --c  text",
                     "  --[no-]foo  text", "  -xy, --foo  text", "  --a <v>, --b <v>  text",
                     "                    --far  text", "--flush  text", ""):
            with self.subTest(line=line), self.assertRaises(AssertionError):
                help_options(f"Usage: claude x\n\nOptions:\n{line}\n")


class Inventory(unittest.TestCase):
    """command_inventory.py is the single source for what runs outside the sandbox and what asks;
    settings.json must say the same, in both directions."""

    def test_excluded_commands_are_the_inventory_in_order(self):
        self.assertEqual(S["sandbox"]["excludedCommands"], [e.pattern for e in inv.EXCLUDED])

    def test_each_sample_matches_its_entry_and_the_rest_stay_sandboxed(self):
        for e in inv.EXCLUDED:
            for s in e.samples:
                self.assertTrue(glob_match(e.pattern, s), (e.pattern, s))
        for s in inv.NO_ASK:
            self.assertTrue(excluded_by(s), s)
        for s in inv.SANDBOXED:
            self.assertEqual(excluded_by(s), [], s)

    def test_the_guard_treats_every_excluded_sample_as_a_candidate(self):
        # The guard matches more broadly than Claude Code; it must never match less.
        guard = load_hook("excluded_guard")
        patterns = S["sandbox"]["excludedCommands"]
        for s in [s for e in inv.EXCLUDED for s in e.samples] + inv.NO_ASK:
            self.assertTrue(guard.candidates(s, patterns), s)

    def test_the_inventory_rules_are_in_settings(self):
        self.assertLessEqual({r.rule for r in inv.ASKS}, set(S["permissions"]["ask"]))
        self.assertLessEqual({r.rule for r in inv.DENIES}, set(S["permissions"]["deny"]))
        # Every other ask is the git and gh baseline that
        # test_destructive_git_is_denied_and_anything_that_can_reach_main_asks covers, and the
        # machine overlay's ask, which test_the_machine_overlay_prompts... covers, and the MCP
        # tools that change a live database or function (tests/setup/test_outward_guard.py).
        others = {"Edit(~/.claude/settings.machine.json)", "mcp__*__apply_migration",
                  "mcp__*__deploy_edge_function"}
        for rule in set(S["permissions"]["ask"]) - {r.rule for r in inv.ASKS} - others:
            self.assertRegex(rule, r"^Bash\((git|gh) ", rule)

    def test_raw_samples_ask_and_the_hot_path_does_not(self):
        for r in inv.ASKS:
            for s in r.samples:
                self.assertIn(r.rule, matching("ask", s), s)
        for r in inv.DENIES:
            for s in r.samples:
                self.assertIn(r.rule, matching("deny", s), s)
        for s in inv.NO_ASK:
            self.assertEqual(matching("ask", s) + matching("deny", s), [], s)

    def test_every_tmux_spelling_asks_unless_read_only(self):
        # tmux takes an alias or any unambiguous prefix of a name, so each spelling of each of
        # the snapshot's commands is checked, bare and with an argument.
        table = inv.tmux_table()
        self.assertEqual(len(table), 91)
        self.assertLessEqual(inv.TMUX_READ_ONLY, {n for n, _ in table})
        for name, _ in table:
            for verb in sorted(inv.tmux_spellings(name, table)):
                self.assertEqual(inv.tmux_resolve(verb, table), name, verb)
                for cmd in (f"tmux {verb}", f"tmux {verb} -t x"):
                    asks = matching("ask", cmd)
                    if name in inv.TMUX_READ_ONLY:
                        self.assertEqual(asks, [], cmd)
                    else:
                        self.assertTrue(asks, cmd)
        # Each excluded tmux entry is a read-only verb.
        for p in S["sandbox"]["excludedCommands"]:
            if p.startswith("tmux "):
                self.assertIn(inv.tmux_resolve(p.split()[1], table), inv.TMUX_READ_ONLY, p)

    def test_each_excluded_tmux_verb_names_the_command_tmux_runs(self):
        # Written out by hand from tmux's cmd_find (exact alias, else a unique prefix), so a
        # slip in tmux_spellings can't hide behind tmux_resolve, which derives from it.
        expect = {"ls": "list-sessions", "list-sessions": "list-sessions",
                  "list-windows": "list-windows", "list-panes": "list-panes",
                  "list-clients": "list-clients", "list-keys": "list-keys",
                  "list-commands": "list-commands", "capture-pane": "capture-pane",
                  "display": "display-message", "show": "show-options",
                  "show-options": "show-options", "show-environment": "show-environment",
                  "show-messages": "show-messages", "show-hooks": "show-hooks"}
        verbs = {p.split()[1] for p in S["sandbox"]["excludedCommands"] if p.startswith("tmux ")}
        self.assertEqual(verbs, set(expect))
        for verb, name in expect.items():
            self.assertEqual(inv.tmux_resolve(verb), name, verb)
            self.assertIn(name, inv.TMUX_READ_ONLY, verb)
        # A default command-alias runs its target: the mutating ones ask, and none is excluded.
        for alias, name in inv.TMUX_DEFAULT_ALIASES.items():
            self.assertEqual(excluded_by(f"tmux {alias} -t x"), [], alias)
            if name not in inv.TMUX_READ_ONLY:
                self.assertTrue(matching("ask", f"tmux {alias} -t x"), alias)

    def test_wrapper_flags_an_ask_names_take_no_abbreviation(self):
        # argparse takes a unique prefix by default (`--aban` for --abandon), which an ask that
        # names the full flag would miss, so the excluded wrappers turn that off.
        lane = load_script("lane", os.path.join(REPO, "skills", "lanes", "scripts"))
        for argv in (["init", "--set", "x"], ["init", "--ro", "/x"], ["done", "x", "--aban"]):
            with self.assertRaises(SystemExit, msg=argv), contextlib.redirect_stderr(io.StringIO()):
                lane.parser().parse_args(argv)
        self.assertTrue(lane.parser().parse_args(["done", "x", "--abandon"]).abandon)
        cd = load_script("codex-delegate")
        cd.cmd_run = lambda a: a.network
        run = ["run", "--model", "m", "--dir", "/x", "--brief", "b.md"]
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            cd.main(run + ["--net"])
        self.assertTrue(cd.main(run + ["--network"]))

    def test_installed_tmux_matches_the_snapshot(self):
        # `tmux -V` needs no server, so a tmux upgrade fails every suite run until the snapshot
        # and the read-only list are redone. The table itself needs a server, which the sandbox
        # blocks, so that half runs where a socket is reachable (the sandbox-off canary).
        if not shutil.which("tmux"):
            self.skipTest("no tmux on PATH")
        v = subprocess.run(["tmux", "-V"], capture_output=True, text=True, timeout=10)
        # The snapshot is the PC's (Linux) tmux, where an upgrade must fail as above. A Mac's
        # tmux follows Homebrew, so a different version there skips instead.
        if sys.platform == "darwin" and v.stdout.strip() != inv.TMUX_VERSION:
            self.skipTest(f"{v.stdout.strip()} here, the snapshot is {inv.TMUX_VERSION}")
        self.assertEqual(v.stdout.strip(), inv.TMUX_VERSION,
                         "re-snapshot `tmux list-commands` into " + inv.TMUX_SNAPSHOT)
        sock = f"dotclaude-inventory-{os.getpid()}"
        p = subprocess.run(["tmux", "-L", sock, "-f", "/dev/null", "start-server", ";",
                            "list-commands", ";", "kill-server"],
                           capture_output=True, text=True, timeout=10)
        if p.returncode != 0:
            self.skipTest("tmux reaches no server here: " + p.stderr.strip()[:80])
        with open(inv.TMUX_SNAPSHOT) as f:
            self.assertEqual(p.stdout, f.read())

    def test_git_program_flag_asks_cover_every_prefix_git_takes(self):
        # git takes any unique prefix of a long option, so each ask names the shortest one the
        # installed git accepts, and no other option of that verb trips it.
        if not shutil.which("git"):
            self.skipTest("no git on PATH")
        for verb, flags in inv.GIT_PROGRAM_FLAGS.items():
            p = subprocess.run(["git", verb, "--git-completion-helper-all"],
                               capture_output=True, text=True, timeout=10)
            opts = {o.rstrip("=") for o in p.stdout.split() if o.startswith("--")}
            self.assertLessEqual(set(flags), opts, verb)
            for flag, prefix in flags.items():
                short = next(flag[:i] for i in range(3, len(flag) + 1)
                             if [o for o in opts if o.startswith(flag[:i])] == [flag])
                self.assertEqual(prefix, short, f"git {verb} {flag}")
                for i in range(len(short), len(flag) + 1):
                    self.assertTrue(matching("ask", f"git {verb} origin {flag[:i]}=x"), flag[:i])
            mine = {r.rule for r in inv.ASKS}  # the baseline's push asks are another test's
            for o in sorted(opts - set(flags) - {"--"}):
                self.assertEqual(set(matching("ask", f"git {verb} origin {o}")) & mine, set(),
                                 f"git {verb} {o}")

    def test_installed_claude_flags_and_subcommands_are_classified(self):
        # A new Claude Code flag or subcommand fails every suite until the inventory classifies
        # it (Hayden accepted the cost, 2026-10-13): an unclassified loosening flag is what the
        # inventory exists to catch. The flags are the top level's and every "ok" leaf's, short
        # aliases included; a leaf that asks as a whole needs no flag list.
        if not shutil.which("claude"):
            self.skipTest("no claude on PATH")
        known = set(inv.CLAUDE_FLAG_ASKS) | inv.CLAUDE_FLAG_OK | set(inv.CLAUDE_LEAF_FLAG_ASKS)
        leaves = [()] + [path + (sub.split("|")[0],) for path, subs in inv.CLAUDE_COMMANDS.items()
                         for sub, cls in subs.items() if cls == "ok" and sub != "help"]
        for argv in leaves:
            text = help_text(*argv)
            self.assertIn("Usage: claude", text, argv)
            if argv:
                self.assertNotIn("\nCommands:\n", text, f"classify the commands under {argv}")
            else:
                self.assertIn("\n  --settings ", text)
            for short, *longs in help_options(text):
                for flag in filter(None, longs):
                    self.assertIn(flag, known, f"classify claude {' '.join(argv)} {flag}")
                if short:
                    self.assertEqual(inv.CLAUDE_SHORT_FLAGS.get(short), longs[0],
                                     f"classify claude {' '.join(argv)} {short}")
        for path, subs in inv.CLAUDE_COMMANDS.items():
            text = help_text(*path)
            listed = re.findall(r"^  ([a-z][\w|-]*)", text.split("\nCommands:\n", 1)[-1], re.M)
            self.assertTrue(listed, path)
            for sub in listed:
                self.assertIn(sub, subs, f"classify claude {' '.join(path)} {sub}")

    def test_claude_classes_match_the_rules(self):
        for flag, glob_ in inv.CLAUDE_FLAG_ASKS.items():
            if glob_:
                self.assertTrue(matching("ask", f"claude -p {flag} x"), flag)
        for flag in inv.CLAUDE_FLAG_OK | inv.CLAUDE_HIDDEN_OK:
            self.assertEqual(matching("ask", f"claude -p {flag} x"), [], flag)
        for short, long_ in inv.CLAUDE_SHORT_FLAGS.items():
            self.assertIn(long_, inv.CLAUDE_FLAG_OK, short)  # an ask-class short needs a rule
            self.assertEqual(matching("ask", f"claude {short} x"), [], short)
        for flag, rule in inv.CLAUDE_LEAF_FLAG_ASKS.items():
            self.assertIn(rule, {r.rule for r in inv.ASKS}, flag)
        for path, subs in inv.CLAUDE_COMMANDS.items():
            for heads in ([path], [("plugins",)] if path == ("plugin",) else []):
                for head in heads:
                    for sub, cls in subs.items():
                        for name in sub.split("|"):
                            cmd = " ".join(["claude", *head, name, "x"])
                            if cls == "ask":
                                self.assertTrue(matching("ask", cmd), cmd)
                            elif cls == "deny":
                                self.assertTrue(matching("deny", cmd), cmd)
                            elif cls == "ok":
                                self.assertEqual(matching("ask", cmd) + matching("deny", cmd),
                                                 [], cmd)

    def test_every_model_run_command_in_skills_asks_nothing(self):
        # What CLAUDE.md, a skill or an agent tells Claude to run stays prompt-free (rule D),
        # and a call with arguments to an excluded wrapper or verb really runs outside.
        docs = ([os.path.join(REPO, "CLAUDE.md")]
                + glob.glob(os.path.join(REPO, "skills", "**", "*.md"), recursive=True)
                + glob.glob(os.path.join(REPO, "agents", "*.md")))
        tools = r"tmux|claude|codex|lane|pass-respawn|delegation-ledger|codex-delegate|gh"
        found = set()
        for path in docs:
            with open(path) as f:
                text = f.read()
            spans = re.findall(rf"`((?:{tools}) [^`]+)`", text)
            for block in re.findall(r"^```[^\n]*\n(.*?)^```", text, re.M | re.S):
                spans += re.findall(rf"^\s*((?:{tools}) .*?)(?:\s+#.*)?$", block, re.M)
            for span in spans:
                # <placeholder> becomes a word; an [--optional] group drops (it may ask).
                span = re.sub(r"\[[^]]*\]", "", re.sub(r"<[^>]*>", "x", span))
                found.add(" ".join(span.split()))
        self.assertIn("tmux capture-pane -p -t x", found)  # the scan still reaches the lanes skill
        self.assertIn("codex-delegate status", found)  # and the fenced blocks
        excluded = S["sandbox"]["excludedCommands"]
        for cmd in sorted(found):
            with self.subTest(cmd=cmd):
                if any(cmd.startswith(k) for k in inv.SKILL_ASKS):
                    self.assertTrue(matching("ask", cmd))
                    continue
                self.assertEqual(matching("ask", cmd) + matching("deny", cmd), [])
                words = cmd.split()
                family = [p for p in excluded if p.split()[:2] == words[:2]
                          or p.split()[0] == words[0] and p.split()[1:] == ["*"]]
                if family and len(words) > 2 or words[0] == "gh":  # gh is an allowlist
                    self.assertTrue(excluded_by(cmd))



class GuardLinesWithNoShim(unittest.TestCase):
    """The delete, overwrite and lane guards' real settings.json lines where the shim is missing:
    a call the guard covers is blocked (exit 2), every other passes."""

    def setUp(self):
        self.home = os.path.realpath(tempfile.mkdtemp(prefix="no-shim-"))
        self.addCleanup(shutil.rmtree, self.home, True)
        self.full = os.path.join(self.home, "full.md")
        with open(self.full, "w") as f:
            f.write("x")

    def check(self, guard, cases):
        (cmd,) = [c for c in commands("PreToolUse") if guard in c]
        env = dict(os.environ, HOME=self.home)
        for tool, inp, rc in cases:
            for sep in ((",", ":"), (", ", ": ")):
                with self.subTest(tool=tool, inp=inp, sep=sep):
                    payload = json.dumps({"tool_name": tool, "tool_input": inp}, separators=sep)
                    p = subprocess.run(["sh", "-c", cmd], input=payload, capture_output=True,
                                       text=True, env=env, timeout=10)
                    self.assertEqual(p.returncode, rc, p.stderr)
                    self.assertEqual("blocked" in p.stderr, rc == 2)

    def test_delete_guard(self):
        self.check("delete-guard", [
            ("Bash", {"command": c, "dangerouslyDisableSandbox": off}, rc) for c, off, rc in (
                ("rm -rf x", True, 2), ("ls\nrm x", True, 2), ("find . -delete", True, 2),
                ("rm -rf x", False, 0), ("ls", True, 0), ("docker run --rm i", True, 0))])

    def test_overwrite_guard(self):
        self.check("overwrite-guard", [
            ("Bash", {"command": c}, rc) for c, rc in (
                ("echo x > f", 2), ("ls | tee f", 2), ("tee f < g", 2), ("teeth", 0), ("ls", 0),
                ("make >&1.log", 2), ("a >&2026-12-21", 2), ("a 2>&1-2; b", 2), ("a >&2|tee f", 2),
                ("a >&-|tee f", 2), ("a >&-; b", 0), ("a 2>&1 | b", 0), ("a >&2\nb", 0), ("a >&2; b 2>&1", 0), ("a >> f 2>&1", 0),
                ("a > /dev/null", 0), ("echo committee", 0))] + [
            ("Write", {"file_path": p, "content": 'x "file_path": "/etc/passwd" >'}, rc)
            for p, rc in ((self.full, 2), (self.full + ".new", 0), (self.home + '/a"b', 2))])

    def test_the_lines_read_the_event_with_no_cat_on_path(self):
        # `i=$(cat)` came back empty there, and an empty event passes.
        tools = os.path.join(self.home, "tools")
        os.makedirs(tools)
        for name in ("bash", "sh", "grep", "sed"):
            os.symlink(shutil.which(name), os.path.join(tools, name))
        env = dict(os.environ, HOME=self.home, PATH=tools)
        for guard, event in (
                ("delete-guard", {"tool_name": "Bash", "tool_input": {
                    "command": "rm x", "dangerouslyDisableSandbox": True}}),
                ("overwrite-guard", {"tool_name": "Bash", "tool_input": {"command": "a > b"}}),
                ("lane-guard", {"tool_name": "Edit", "tool_input": {
                    "file_path": "/x/.lane/a.md"}})):
            with self.subTest(guard=guard):
                (cmd,) = [c for c in commands("PreToolUse") if guard in c]
                p = subprocess.run([shutil.which("sh"), "-c", cmd], input=json.dumps(event),
                                   capture_output=True, text=True, env=env, timeout=10)
                self.assertEqual(p.returncode, 2, p.stderr)

    def test_lane_guard(self):
        self.check("lane-guard", [
            (tool, {"file_path": p, "content": "see /x/.lane/STATUS.md"}, rc)
            for tool in ("Edit", "Write") for p, rc in (
                ("/x/.lane/STATUS.md", 2), (".lane/a.md", 2), ("/x/.git/lanes/a/lane.json", 2),
                ("/x/STATUS.md", 2), ("/x/README.md", 0), ("/x/lanes/a.md", 0))])


if __name__ == "__main__":
    unittest.main()
