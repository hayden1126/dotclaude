"""PreToolUse(Bash) guard for excluded commands; hooks/excluded-guard.sh runs it.

Rule: a command that runs outside the sandbox (one matching `sandbox.excludedCommands`) must not
act on anything a sandboxed session can write. For a call that matches, three checks:

  1. The git config the cwd resolves to. A repo at the cwd must be the project's own repository
     (same common git dir as CLAUDE_PROJECT_DIR); a nested repo, a planted gitfile or a repo in a
     temp dir is refused. Every other config file git reads (global, XDG, system, each
     include.path / includeIf.*.path target, recursively, a relative one read from the dir of
     the path git opened and not a symlink target's, each `..` taken after the symlinks
     before it as the OS opens the path (Machine.opened), and a core.hooksPath dir and each file in
     it) must be protected, judged along its symlink chain: each hop and the dir of each. Any
     path that exists is judged; only a regular file is parsed. The project repo's own config
     and hooks/ are trusted (Claude Code protects them for the session), and so is
     config.worktree when the cwd's gitdir is the project's own; another worktree's is judged
     when git reads it (extensions.worktreeConfig on in the common config).
     That trust rests on Claude Code protecting the session's gitfile and its
     worktrees/<name>/commondir, not the main .git/ dir, so the common dir comes from git's real
     layout: a gitdir with a commondir file must sit at <common>/worktrees/<name> with its
     commondir naming that <common>, and <common> must hold no commondir. Any other layout, in
     the cwd's repo or the project's, is refused. Pointer files (commondir, a gitfile, which
     must start exactly `gitdir: `, and a worktree's gitdir) are read as git reads them, only
     trailing LFs and CRs trimmed (read_pointer). A git dir git might look past refuses
     (looks_like_gitdir: a .git dir, or a dir with HEAD and refs/, objects/ or a commondir, that
     fails git's is_git_directory, a HEAD naming refs/... (after `ref:` and git's whitespace,
     which is only space, tab, CR and LF) or an object id and objects/ and refs/), at the
     cwd's walk and each path git's server side tries alike: git would skip it
     and use the next repository it finds. A repo's own <top>/.git (a gitfile or a
     .git hop) is judged along its symlink chain like any other file, at the cwd, a path
     argument or a server path alike, except at the project's top or a worktree top of its
     common dir (worktree_top): one in a writable dir could be repointed after the check. A
     path argument a head runs git in is judged the same way, resolved from the cwd
     (path_arguments: pass-respawn -C, whose -C=<path> spelling argparse reads two ways and is
     refused, lane adopt PATH (each word after `--` too), a local repository for git push,
     fetch, pull and ls-remote,
     relative ones from the repo top too, where git opens them), and such a call must spell its
     words plainly, naming no program for git to run (--receive-pack, --upload-pack, --exec,
     an ext:: remote: check_git_words) and no submodule recursion (check_recursion). git's words are read as
     its parse-options reads them (git_argv, with git 2.43's option tables, which also hold
     fetch's hidden --recurse-submodules-default that `-h` omits; item 7): the
     repository is the first positional or --repo's value (every positional with fetch
     --multiple), the later ones are refspecs, never paths, and an option the tables don't
     list, or an ambiguous prefix, is refused. A refspec or option value may also use git's
     revision spellings zsh hands on unchanged (REFSPEC_WORD, item 10: mid-word ~ and ^, a
     leading ^, @{...} or ^{...} with no comma, `..` or brace, and %); a repository word stays
     a PLAIN_WORD with no %. A repository word naming a remote the config surely defines is
     judged by its URL (G-D); for fetch and pull, one naming a remotes.<group> value is judged
     by each member in turn, as git fetches them, and a member git would read as an option is
     refused. Any other word is a local path to git, judged whether it exists or not (G-E path
     half, item 8), as git's server side finds it: it tries <path>/.git, <path>, <path>.git/.git
     and <path>.git in turn (check_server_repo), each as the OS opens it (each `..` taken after
     the symlinks before it; a relative word's `..` past its base, the repo top or the cwd,
     follows git's own cwd), each that exists is judged along its symlink chain and as the
     cwd's repo is (a gitfile's relative gitdir read from the dir of the path
     git opened, not a symlink target's), and one that is missing, before the first git would
     take, is refused if a sandboxed session could create it. A call naming no repository takes
     the default remote (branch.<b>.pushRemote or remote, remote.pushDefault, else origin): it
     is refused unless each such value in the config chain and origin name a remote the config
     surely defines, since git reads any other name from a legacy remote file planted after the
     check; only a nickname needs that, since git reads no legacy file for `.`, `..` or a value
     holding a `/`, and each value naming no such remote is judged as a path, as a remote URL
     is. lane new, done, park, handover and sync-main (LANE_FETCHES) run their own fetch, so they are
     refused unless origin names such a remote too. A file:// URL must have no host and no %-escape, and a git option before those
     subcommands is refused. GIT_CONFIG_COUNT and GIT_CONFIG_PARAMETERS may set only the
     recursion keys below: any other key refuses, since rule 1 judges config files only.
     GIT_COMMON_DIR, GIT_OBJECT_DIRECTORY and GIT_ALTERNATE_OBJECT_DIRECTORIES refuse while set,
     even empty: they move where git takes config or objects from, which rule 1 doesn't model.
     Known limit: a worktree top is recognised through <common>/worktrees/<n>/gitdir, which
     sits in the writable main git dir, so its trust rests on the same layout checks as the
     cwd's (gitdir_info), not on a protected file. The calls are found the way zsh splits
     the command (ShellLexer): each call of those heads anywhere in a candidate is judged, one
     in a substitution, subshell or later piece too, and a command it can't read is refused.
     `delegation-ledger hook` is refused outright, since its paths come on stdin. A repo
     (the cwd's or a path argument's) whose common dir holds any entry in remotes/ or
     branches/ is refused (G-C): git reads a legacy remote there, outside the judged config.
     Each local-path remote URL in the cwd's config chain, trusted files too (remote.*.url and
     pushurl), is judged too (G-D), as a repository word's path is (check_server_repo), and a
     url.<base>.insteadOf or pushInsteadOf whose base is not a network URL with a host is
     refused (network_base: only <scheme>://<host>... with a scheme other than file, or
     scp-like [user@]<host>:; an empty base, any file: one, an empty host and ext: refuse): git
     appends the rest of the original URL to it. A URL's own repo doesn't have its URLs judged. git
     fetch, pull and push, and gh pr checkout, gh pr merge, gh issue develop and gh pr create
     (which run them; gh's aliases pr co and pr new too), recurse into each submodule's own git dir (G-B). A gh call with a flag word
     other than -R or --repo's spellings before its first word, or before the subcommand of
     the pr or issue group, is refused: cobra takes an unknown flag's next word as its value,
     so the form gh runs could differ from the one read. A git call whose last
     --[no-]recurse-submodules flag (any prefix git takes, as git_argv resolves it; only
     check_recursion decides) turns recursion on is refused, one whose last
     flag turns it off passes, and with no flag it is refused unless the effective config has
     recursion off; fetch's hidden --recurse-submodules-default refuses with any value but a
     false one. For fetch the last fetch.recurseSubmodules or submodule.recurse git reads must be
     false; for pull and gh pr checkout (whose git checkout honours it) submodule.recurse too;
     for push the last push.recurseSubmodules or submodule.recurse, unset counting as off. A
     set but empty GIT_CONFIG_GLOBAL or GIT_CONFIG_SYSTEM names no file, as git reads it. The
     refusal names the key and file that turn recursion on, and a switch-off in a file git may
     not read (an includeIf one) that doesn't count. gh pr checkout's --recurse-submodules is
     refused in every spelling gh takes but a false `=` value. dotclaude's setup.sh sets
     fetch.recurseSubmodules false globally on every run. A cwd, path
     argument or URL's repo below its repo top, or in no repo, is refused when a dir git looks
     in on its way up (to the top, or to / or a ceiling) is writable (G-E): a repo planted
     there after the check would be the one git uses. The refusal names the top to run from.
     A command that is one `lane addr --repo X` call alone skips the cwd's walk: lane then
     resolves only X's lanes repo and runs no git in the cwd (handed_lane_addr).
     In a lanes repo (lanelib's has_lanes), git fetch, pull and push, and the gh forms that run
     them (git_writer), are refused while lanelib.repo_tamper finds anything in the shared git
     dir any lane's sandboxed Bash can write (check_tamper: DA15/DA16, LR3, LR4, LR5): git
     writes there outside the sandbox, through a planted FETCH_HEAD, reflog or worktrees/
     symlink, and serves a replace ref's content. git ls-remote and gh's other forms write
     nothing there. An error in that check refuses.
     A git push (also after git's global options, `git -C . push`) may force only one way:
     `git push <remote> <b>:refs/heads/<b> --force-with-lease=refs/heads/<b>:<sha>`
     (check_push_force; Hayden, 2026-12-01). The remote ref is spelled out, so git looks up
     nothing on the remote side, and the lease pins the commit that branch must still be at, so
     the push can only overwrite what the session has seen on one feature branch. A short
     refspec is refused: git's short-name lookup sent heads/master to master, and a tag, a
     dangling or symbolic local ref, or a ref swapped after the check could redirect it (review
     rounds 3 and 4). The guard passes the same form with the flag first, which Claude Code's
     `git push -*` ask rule prompts for anyway. Refused (rule push-force, the reason naming F1-F5
     and the pinned form): F1 -f, --force or a short bundle holding f; F2 a lease with no value,
     no `:<expect>`, or an expect that isn't 7-40 lowercase hex; F3 a `+refspec` (with or
     without a lease), or with a lease anything but one refspec `<src>:refs/heads/<b>` (src <b>
     or refs/heads/<b>; b of `/`-separated parts of [A-Za-z0-9_.-], none empty, none led by `.`
     or `-` or ending in `.lock`, no `..`) whose lease ref is exactly refs/heads/<b>; F4 b is
     main, master or HEAD, a name in ~/.config/dotclaude/protected-branches (passwd home; a
     file the sandbox can't write, while it can write refs/remotes/<remote>/HEAD), or the remote's default
     branch (refs/remotes/<remote>/HEAD in the common dir, read as text when it is a symbolic
     ref), refused too when that list or default can't be read (a URL remote included), or when
     more than one remote word is given (git pushes to the positional, not --repo); F5 two leases, or a lease with --mirror, --all,
     --branches, --delete or --tags. git's unique prefixes count (`--force-w` is the lease); an
     ambiguous one such as --forc is refused by git_argv, which then names the pinned form too.
     --force-if-includes, --no-force and --no-force-with-lease are harmless. Known limit: a
     forcing refspec git takes from config (remote.<n>.push `+...`) isn't read.
  2. The PATH the head resolves through. Every PATH entry must be protected, not only those
     before the head: its children (git, gh, tmux, the tools claude spawns) search PATH too. An
     empty or relative entry is the cwd: refused. Then the resolved file's symlink chain (each
     hop and the dir of each) and a shebang interpreter (`#!/usr/bin/env X` resolves X through
     PATH), depth capped at 3.
  3. `claude` and `codex` run only from the project root.

Protected means not writable in the machine view. A path (or, if missing, its nearest existing
ancestor, at its target when that ancestor is a symlink) is writable when it sits under a root
($HOME, /tmp, $TMPDIR or an allowWrite entry; realpaths compared), no protecting entry,
~/.claude or ~/.gitconfig covers it, and some component from it up to its root is owned by the
user or writable by the user. A protecting entry is an `Edit(//abs/dir/**)` or `Edit(~/dir/**)`
deny rule with no symlink along its path, which binds sandboxed Bash and the Edit and Write
tools, or a denyWrite line inside
dotclaude's own checkouts (this guard's, and ~/dotclaude): a denyWrite line binds Bash only, and
dotclaude's hooks run outside the sandbox on every call anyway. Permission bits are not
protection: an owner can chmod a dir back, and a writable parent can rename it. Outside every
root is protected (/usr/bin, /etc). ~/.gitconfig counts only as a regular file at that exact
path; a symlink there is judged by its hops and target. PATH dirs are shared by every session,
so "this session can't write it" is not enough.

Which calls are candidates: a pattern's `*` matches any characters, spaces included; the rest is
literal. A call is a candidate when the whole command matches, or any piece does after splitting
on newlines, `;`, `&&`, `||`, `|` and `&` (not quote-aware, so it over-matches: an over-match only
adds checks to a sandboxed call). Claude Code 2.1.316 runs a compound line and a substitution
sandboxed whole (G-A, probed), so only a matching call runs outside and the guard judges those;
re-probe on each Claude Code version. excludedCommands and allowWrite are the union of user, managed,
project and project-local files (more candidates, more writable: both safe). Protecting entries
count only from user and managed files: the machine view stands for every session, and other
sessions don't load this project's settings.

Fails closed for candidates: any error while matching makes the call a candidate, and any error
while checking one refuses it. A non-candidate exits silently. An unreadable payload raises, so
the shim's head-word fallback decides. Denies go to $XDG_STATE_HOME/dotclaude/excluded-guard.log.
"""
import contextlib
import fcntl
import glob
import hashlib
import importlib.util
import json
import os
import re
import shlex
import stat
import subprocess
import sys
import time

# Managed settings' system dir, per code.claude.com/docs/en/managed-settings.md. macOS can also
# deliver them as a configuration profile (com.anthropic.claudecode), which this guard can't
# read: a policy there goes unseen (known limit).
MANAGED_DIRS = {"darwin": "/Library/Application Support/ClaudeCode"}
MANAGED_DIR = MANAGED_DIRS.get(sys.platform, "/etc/claude-code")
MANAGED_ENV = "EXCLUDED_GUARD_MANAGED_DIR"  # tests point this at a temp dir
SPLIT = re.compile(r"\n|&&|\|\||;|\||&")
ASSIGN = re.compile(r"""[A-Za-z_][A-Za-z0-9_]*=("[^"]*"|'[^']*'|\S*)\s*""")
PROJECT_HEADS = {"claude", "codex"}
SHEBANG_DEPTH = 3
INCLUDE_DEPTH = 10


def log(line):
    try:
        d = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"),
                         "dotclaude")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "excluded-guard.log"), "a") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
    except OSError:
        pass


# `Edit(//abs/dir/**)` or `Edit(~/dir/**)`. Claude Code merges an Edit deny rule into the
# sandbox's write denials and its Edit and Write tools refuse the path, so the rule binds both
# routes. Other forms (one file, project-relative, globs mid-path) are not read: a file's dir
# must be protected too, so a one-file rule never clears a refusal.
EDIT_RULE = re.compile(r"Edit\((//|~/)([^*?\[\]]*?)/?/\*\*\)")
# Where to rerun setup after a fix. It never names the lane holding the install when it prints:
# that goes stale once the lead's reinstall releases the hold (a rerun from merged lane
# pass-timeout took the install back, 2026-10-15). install-state.py refuses such a rerun too.
RERUN = ("rerun setup from the main checkout (`./setup.sh`), or, if `lane ls` shows an unmerged "
         "lane holding the install when you rerun, from that lane "
         "(`lane lock install -- ./setup.sh`)")
PROTECT_HINT = ("Add the permissions.deny rule {rule} to user or managed settings (a project's "
                "own don't count): it binds sandboxed Bash and the Edit and Write tools. "
                "dotclaude: ~/.claude/settings.machine.json, then " + RERUN)


def edit_rule_path(rule, home):
    """The dir a deny rule in EDIT_RULE's form covers, with everything under it, or None."""
    m = EDIT_RULE.fullmatch(rule) if isinstance(rule, str) else None
    if not m:
        return None
    # rstrip: a home of / would give //x, which normpath keeps as two slashes.
    return os.path.normpath(("/" if m.group(1) == "//" else home.rstrip("/") + "/") + m.group(2))


def protect_dir(path, roots=()):
    """The real dir an Edit deny rule covers to protect `path`: the dir it is or, for a file or
    a link, the dir holding it. None when that dir is a write root or above one, since the rule
    would cover the whole root, or when its name holds a glob character."""
    home = os.path.realpath(os.path.expanduser("~"))
    leaf = os.path.islink(path) or (os.path.lexists(path) and not os.path.isdir(path))
    d = os.path.realpath(os.path.dirname(path) if leaf else path)
    if any(under(r, d) for r in [*roots, home]) or re.search(r"[*?\[\]]", d):
        return None
    return d


def edit_rule(d):
    """The rule for the real dir `d`: the `~/` form only when $HOME holds no symlink, since a
    `~/` rule counts only then (Machine)."""
    home = os.path.abspath(os.path.expanduser("~"))
    if os.path.realpath(home) == home and under(d, home):
        return f"Edit(~/{os.path.relpath(d, home)}/**)"
    return f"Edit(/{d}/**)"


class Refusal(Exception):
    def __init__(self, rule, path, reason, protect=None):
        # protect: the Machine, when the fix is to write-protect `path`; name the rule that does.
        self.fix_dir = protect_dir(path, getattr(protect, "roots", ())) if protect else None
        self.fix = edit_rule(self.fix_dir) if self.fix_dir else None
        if self.fix:
            reason = f"{reason} {PROTECT_HINT.format(rule=self.fix)}."
        elif protect:
            reason = (f"{reason} Move it into a dir an Edit deny rule can protect (a rule can't "
                      "cover a write root itself or a name with a glob character).")
        super().__init__(reason)
        self.rule, self.path, self.reason = rule, path, reason


# --- Settings ----------------------------------------------------------------------------------

def expand(path, home):
    if path == "~" or path.startswith("~/"):
        return home + path[1:]
    return path


def load_settings(env, every_scope=False):
    """Union of excludedCommands and allowWrite from user, managed, project and project-local
    settings; denyWrite and Edit deny rules (editDeny, as paths) from user and managed only, or
    with every_scope from all four (what binds this session's sandbox, for
    git_protected_guard.py). Returns (settings, errors): a file that
    exists but can't be read makes the call a candidate (we may have missed a pattern); an empty
    one holds none."""
    home = env.get("HOME") or os.path.expanduser("~")
    managed = env.get(MANAGED_ENV) or MANAGED_DIR
    # (path, machine-wide): only machine-wide files load in every session, so only they protect.
    files = [(os.path.join(home, ".claude", "settings.json"), True),
             (os.path.join(managed, "managed-settings.json"), True)]
    files += [(f, True) for f in sorted(glob.glob(os.path.join(managed, "managed-settings.d",
                                                               "*.json")))]
    project = env.get("CLAUDE_PROJECT_DIR")
    if project:
        files += [(os.path.join(project, ".claude", "settings.json"), False),
                  (os.path.join(project, ".claude", "settings.local.json"), False)]
    out = {"excludedCommands": [], "denyWrite": [], "allowWrite": [], "editDeny": []}
    errors = []
    for path, machine_wide in files:
        try:
            with open(path) as f:
                text = f.read()
            # An empty file is no settings to Claude Code: the sandbox's mount points for
            # protected files it lacks can stay behind as empty files on disk.
            data = json.loads(text) if text.strip() else {}
        except FileNotFoundError:
            continue
        except (OSError, ValueError, RecursionError) as e:   # json recurses on nesting
            errors.append(f"{path}: {type(e).__name__}")
            continue
        perms = data.get("permissions") if isinstance(data, dict) else None
        deny = perms.get("deny") if isinstance(perms, dict) else None
        if (machine_wide or every_scope) and isinstance(deny, list):
            # `~` as Claude Code is likely to expand it: $HOME as given, so a symlinked home
            # fails Machine's no-symlink check rather than counting through the link.
            for parsed in (edit_rule_path(r, os.path.abspath(home)) for r in deny):
                if isinstance(parsed, str):
                    out["editDeny"].append(parsed)
        sandbox = data.get("sandbox") if isinstance(data, dict) else None
        if not isinstance(sandbox, dict):
            continue
        fs = sandbox.get("filesystem") if isinstance(sandbox.get("filesystem"), dict) else {}
        keys = [("excludedCommands", sandbox), ("allowWrite", fs)]
        if machine_wide or every_scope:
            keys.append(("denyWrite", fs))
        for key, src in keys:
            values = src.get(key)
            if isinstance(values, list):
                out[key] += [v for v in values if isinstance(v, str)]
    out["denyWrite"] = [expand(p, home) for p in out["denyWrite"]]
    out["allowWrite"] = [expand(p, home) for p in out["allowWrite"]]
    return out, errors


# --- Matching ----------------------------------------------------------------------------------

def pattern_re(pattern):
    return re.compile("".join(".*" if part == "*" else re.escape(part)
                              for part in re.split(r"(\*)", pattern)), re.S)


def normalize(piece):
    """Strip leading `VAR=value` words and `(`, `{`, `!`, and a closing `)` or `}`."""
    s = piece.strip().rstrip(")} \t")
    while True:
        m = ASSIGN.match(s)
        if m:
            s = s[m.end():]
        elif s[:1] in ("(", "{", "!"):
            s = s[1:].lstrip()
        else:
            return s


def first_word(text):
    try:
        words = shlex.split(text)
    except ValueError:
        words = text.split()
    return words[0] if words else ""


def all_pieces(command):
    return [command.strip(), normalize(command)] + [normalize(p) for p in SPLIT.split(command)]


def matching_pieces(command, patterns):
    """Every piece (whole command first) an excludedCommands pattern matches."""
    regexes = [pattern_re(p) for p in patterns]
    return [p for p in all_pieces(command) if p and any(r.fullmatch(p) for r in regexes)]


def heads_of(pieces):
    heads = []
    for piece in pieces:
        head = first_word(normalize(piece))
        if head and head not in heads:
            heads.append(head)
    return heads


def candidates(command, patterns):
    """The heads of every matching piece (whole command first). Empty: not a candidate."""
    return heads_of(matching_pieces(command, patterns))


# --- Path arguments ----------------------------------------------------------------------------

# Rule 1 judges each path argument a head runs git in (itself or through a child) as it judges
# the cwd: pass-respawn -C (handoff-check runs git status there, then a claude starts there),
# lane adopt PATH, and a local repository for git push, fetch, pull and ls-remote (git runs the
# target's receive-pack or upload-pack). Left unjudged by design (docs/delegation.md): lane addr
# --repo, whose one git lookup there runs under lanelib.HANDED_ENV and starts no repo-local
# program, and codex-delegate run --dir, which the delegation skill sends to any repo.
PATH_HEADS = {"pass-respawn", "lane", "git", "delegation-ledger"}
GIT_PATH_SUBS = {"push", "fetch", "pull", "ls-remote"}
# lane commands that run their own `git fetch ... origin` in the cwd's repo.
LANE_FETCHES = {"new", "done", "park", "handover", "sync-main"}
# Long options of those whose value is a program git runs (git takes any unique prefix), and
# ls-remote's short -u for --upload-pack; an `ext::` remote runs a command too.
GIT_PROGRAM_OPTIONS = ("receive-pack", "upload-pack", "exec")
# --recurse-submodules (any prefix git takes, and its -default form) runs git in each
# submodule's own gitdir, whose config the guard never judges; --no-recurse-submodules is fine.
GIT_RECURSE = "recurse-submodules"
# git 2.43's options of each GIT_PATH_SUBS command, as `git <sub> -h` lists them
# (tests/setup/data/git-help; a test ties the two): `-x,` a short letter, `--[no-]` a long name
# with its `no-` form, `<>` a value git takes as `=v` or the next word (a short letter's glued
# or the next word), `[=]` one it takes only as `=v` (a short letter's only glued). git takes
# any unique prefix of a long name. fetch's last entry is hidden from `-h` (PARSE_OPT_HIDDEN)
# but parsed, so `fetch --no-rec` is ambiguous to git; the test lists such hidden ones.
GIT_OPTION_SPEC = {
    "push": """
        -v,--[no-]verbose -q,--[no-]quiet --[no-]repo<> --[no-]all --[no-]branches --[no-]mirror
        -d,--[no-]delete --[no-]tags -n,--[no-]dry-run --[no-]porcelain -f,--[no-]force
        --[no-]force-with-lease[=] --[no-]force-if-includes --[no-]recurse-submodules<>
        --[no-]thin --[no-]receive-pack<> --[no-]exec<> -u,--[no-]set-upstream --[no-]progress
        --[no-]prune --no-verify --verify --[no-]follow-tags --[no-]signed[=] --[no-]atomic
        -o,--[no-]push-option<> -4,--ipv4 -6,--ipv6""",
    "fetch": """
        -v,--[no-]verbose -q,--[no-]quiet --[no-]all --[no-]set-upstream -a,--[no-]append
        --[no-]atomic --[no-]upload-pack<> -f,--[no-]force -m,--[no-]multiple -t,--[no-]tags -n
        -j,--[no-]jobs<> --[no-]prefetch -p,--[no-]prune -P,--[no-]prune-tags
        --[no-]recurse-submodules[=] --[no-]dry-run --[no-]porcelain --[no-]write-fetch-head
        -k,--[no-]keep -u,--[no-]update-head-ok --[no-]progress --[no-]depth<>
        --[no-]shallow-since<> --[no-]shallow-exclude<> --[no-]deepen<> --unshallow --refetch
        --[no-]update-shallow --refmap<> -o,--[no-]server-option<> -4,--ipv4 -6,--ipv6
        --[no-]negotiation-tip<> --[no-]negotiate-only --[no-]filter<> --[no-]auto-maintenance
        --[no-]auto-gc --[no-]show-forced-updates --[no-]write-commit-graph --[no-]stdin
        --[no-]recurse-submodules-default<>""",
    "pull": """
        -v,--[no-]verbose -q,--[no-]quiet --[no-]progress --[no-]recurse-submodules[=]
        -r,--[no-]rebase[=] -n --[no-]stat --[no-]log[=] --[no-]signoff[=] --[no-]squash
        --[no-]commit --[no-]edit --[no-]cleanup<> --[no-]ff --ff-only --[no-]verify
        --[no-]verify-signatures --[no-]autostash -s,--[no-]strategy<>
        -X,--[no-]strategy-option<> -S,--[no-]gpg-sign[=] --[no-]allow-unrelated-histories
        --[no-]all -a,--[no-]append --[no-]upload-pack<> -f,--[no-]force -t,--[no-]tags
        -p,--[no-]prune -j,--[no-]jobs[=] --[no-]dry-run -k,--[no-]keep --[no-]depth<>
        --[no-]shallow-since<> --[no-]shallow-exclude<> --[no-]deepen<> --unshallow
        --[no-]update-shallow --refmap<> -o,--[no-]server-option<> -4,--[no-]ipv4
        -6,--[no-]ipv6 --[no-]negotiation-tip<> --[no-]show-forced-updates --[no-]set-upstream""",
    "ls-remote": """
        -q,--[no-]quiet --[no-]upload-pack<> -t,--[no-]tags -h,--[no-]heads --[no-]refs
        --[no-]get-url --[no-]sort<> --[no-]exit-code --[no-]symref -o,--[no-]server-option<>""",
}


def option_table(spec):
    """(long, short) from a GIT_OPTION_SPEC entry: long name -> "none", "required" or
    "optional" (a `--[no-]` name's `no-` form taking none); short letter -> (kind, long name or
    None)."""
    long, short = {}, {}
    for token in spec.split():
        letter, neg, name, value = re.fullmatch(
            r"(?:-(\w),?)?(?:--(\[no-\])?([a-z0-9-]+))?(<>|\[=\])?", token).groups()
        kind = {"<>": "required", "[=]": "optional", None: "none"}[value]
        if name:
            long[name] = kind
            if neg:
                long["no-" + name] = "none"
        if letter:
            short[letter] = (kind, name)
    return long, short


GIT_OPTIONS = {sub: option_table(spec) for sub, spec in GIT_OPTION_SPEC.items()}
# zsh's operators, longest first. A redirection takes the next word as its target; any other
# ends a piece.
CONTROL_OPS = (";;&", ";;", ";&", ";|", "&&", "||", "|&", "&|", "&!", ";", "&", "|", "\n")
REDIRECT_OPS = ("&>>|", "&>>!", ">>&|", ">>&!", "<<<", "<<-", "&>>", "&>|", "&>!", ">>|", ">>!",
                ">&|", ">&!", ">>&", "<<", ">>", "<>", ">|", ">!", ">&", "<&", "&>", "<", ">")
SHELL_OPS = sorted(CONTROL_OPS + REDIRECT_OPS, key=len, reverse=True)
WORD_END = " \t\n;&|<>)"
ARITHMETIC = ("arithmetic ($((...)), ((...)) or $[...]), which the guard doesn't read; do the "
              "arithmetic in a separate Bash call")
FD = re.compile(r"[0-9]+")  # ASCII only: str.isdigit() takes ² and other digits zsh doesn't
# Words after which the next word is in command position (a `{` there opens a group).
COMMAND_WORDS = {"{", "!", "if", "then", "else", "elif", "while", "until", "do", "time"}
# A word the shell hands on as typed: no expansion, glob, quote or space. `~` only as $HOME.
PLAIN_WORD = re.compile(r"(~(?=/|$))?[A-Za-z0-9_./:@%+,=-]*")
# A git word other than the repository (a refspec, an option's value) may also use git's revision
# spellings zsh hands on unchanged with the options Claude Code's shell snapshot sets (tested
# against zsh): `~` and `^` anywhere but a leading `~`, and a `{...}` right after `@` or `^`
# holding no `,`, `..` or brace (zsh's brace expansion).
REFSPEC_WORD = re.compile(
    r"(?!~)(?:[A-Za-z0-9_./:@%+,=~^-]|(?<=[@^])\{(?:(?!\.\.)[A-Za-z0-9_./:@%+=~^-])*\})*")


def refspec_word(w):
    """Whether zsh hands a git refspec word on as typed (PLAIN_WORD or REFSPEC_WORD)."""
    return bool(PLAIN_WORD.fullmatch(w) or REFSPEC_WORD.fullmatch(w)) and not w.startswith("=")


def unplain_word(words, targets=()):
    """The first word of a path-taking call (words: its argv; targets: its redirection
    targets) that the shell might rewrite before the head sees it, or None. A git push, fetch,
    pull or ls-remote's other words may be refspec words (refspec_word), and then each
    repository word (git_argv, which refuses an option it can't read) must be a PLAIN_WORD
    with no `%`: git %-decodes a file:// URL's path, so a `%` could spell any path. Every
    other word must be a PLAIN_WORD. No word may start with `=` (zsh's =cmd)."""
    git = os.path.basename(words[0]) == "git" and words[1:2] and words[1] in GIT_PATH_SUBS
    for w in words[1:]:
        if not (refspec_word(w) if git else PLAIN_WORD.fullmatch(w) and w[:1] != "="):
            return w
    for w in (git_argv(words[1], words[2:])[1] if git else []) + list(targets):
        if not PLAIN_WORD.fullmatch(w) or w.startswith("=") or git and "%" in w:
            return w
    return None


def git_argv(sub, args):
    """(options, repositories, refspecs) for `git <sub> args`, read as git 2.43's parse-options
    reads them with GIT_OPTIONS: options as (long name, or `-x` for a letter with none; value
    or None), in order. The repositories are the first positional and each --repo value (push),
    or with fetch --multiple every positional; the other positionals are refspecs (ls-remote's
    patterns). An option in neither table, an ambiguous prefix, or a value git would refuse is
    refused, naming the option (fail closed)."""
    long, short = GIT_OPTIONS[sub]

    def refuse(w, why):
        force = sub == "push" and w.startswith("--") and "force".startswith(w[2:].split("=")[0])
        return Refusal("rule1", w, f"`git {sub}` with {w!r}: {why}, so the guard can't tell which "
                       "word is the repository. It reads the options git 2.43's "
                       f"`git {sub} -h` lists (tests/setup/data/git-help); spell the option out "
                       "in full from that list, or drop it."
                       + (f" To force a push, the one form that runs is {PINNED_PUSH}." if force
                          else ""))
    options, positional, i = [], [], 0
    while i < len(args):
        w = args[i]
        i += 1
        if w in ("--", "--end-of-options"):
            positional += args[i:]
            break
        if w.startswith("--"):
            name, eq, value = w[2:].partition("=")
            match = [name] if name in long else [n for n in long if n.startswith(name)]
            if len(match) != 1:
                raise refuse(w, "an option it doesn't list" if not match else
                             f"an ambiguous prefix ({', '.join('--' + n for n in match[:4])})")
            name, kind = match[0], long[match[0]]
            if kind == "none" and eq:
                raise refuse(w, "an option that takes no value")
            if kind == "required" and not eq:
                if i >= len(args):
                    raise refuse(w, "an option missing its value")
                value, i = args[i], i + 1
            options.append((name, value if kind != "none" and (eq or kind == "required")
                            else None))
        elif w.startswith("-") and w != "-":
            for j, c in enumerate(w[1:], 2):
                if c not in short:
                    raise refuse(w, f"an option letter (-{c}) it doesn't list")
                kind, name = short[c]
                if kind == "none":
                    options.append((name or "-" + c, None))
                    continue
                value = w[j:]
                if kind == "required" and not value:
                    if i >= len(args):
                        raise refuse(w, "an option missing its value")
                    value, i = args[i], i + 1
                options.append((name or "-" + c, value or None))
                break
        else:
            positional.append(w)
    multiple = False
    for name, _ in options:
        if name in ("multiple", "no-multiple"):
            multiple = name == "multiple"
    repos = [v for n, v in options if n == "repo" and v is not None]
    if multiple:
        return options, repos + positional, []
    return options, repos + positional[:1], positional[1:]


def path_arguments(words):
    """(path, existing_only) for each path argument in words, a piece's argv. Every spelling
    counts, every repeat too (argparse keeps the last; the guard judges all). git's repository
    words (git_argv) also name remotes, so only a path that exists counts there; its option
    values and refspecs are never paths."""
    head, args = os.path.basename(words[0]), words[1:]
    out = []
    if head == "pass-respawn":
        for i, w in enumerate(args):
            if w == "-C" and i + 1 < len(args):
                out.append(args[i + 1])
            elif w.startswith("-C="):
                raise Refusal("rule1", w, f"`pass-respawn {w}`: argparse reads `-C=<path>` as "
                              "<path> on Python 3.12 and as `=<path>` on older ones, so the "
                              "guard can't tell which dir it names; use `-C <path>`.")
            elif w.startswith("-C") and w != "-C":
                out.append(w[2:])
        return [(p, False) for p in out]
    if head == "lane" and args[:1] == ["adopt"]:
        # Every word but its options and `--id`'s value (argparse takes `--i` for it too, and
        # the next word whatever it starts with, `-1` say): a missing path a sandboxed session
        # could create is refused (check_below_top). After `--` every word is PATH to
        # argparse, one that looks like an option too.
        out, skip = [], False
        for i, w in enumerate(args[1:], 2):
            if w == "--":
                out += args[i:]
                break
            if skip:
                skip = False
            elif w in ("--i", "--id"):
                skip = True
            elif w not in ("--", "-h", "--help") and not w.startswith(("--id=", "--i=")):
                out.append(w)
        return [(w, False) for w in out]
    if head == "git" and args[:1] and args[0] in GIT_PATH_SUBS:
        return [(p, True) for p in git_argv(args[0], args[1:])[1]]
    return []


class Op(str):
    """An operator outside quotes, as opposed to a word with the same text."""


class ShellLexer:
    """zsh's words and operators for a command, enough to find each call and its arguments.
    Quotes are removed; backslash-newline joins; a comment and a heredoc's body are skipped; a
    redirection's fd number is dropped. A `$(...)`, backtick, `<(...)`, `${...}`, `$'...'` or
    zsh glob group `(...)` stays in its word as a marker no plain word matches, and the commands
    inside (an unquoted heredoc's too) are lexed into `subs`, so their calls are judged as well.
    Raises ValueError where the text doesn't parse (an unclosed quote or substitution) and for
    what it doesn't read: arithmetic (`$((`, `((`, `$[`), a heredoc delimiter holding an
    expansion, and a heredoc with no end line."""

    def __init__(self, text):
        self.s, self.i, self.subs, self.heredocs = text, 0, [], []

    def peek(self, k=0):
        return self.s[self.i + k:self.i + k + 1]

    def nested(self):
        """Lex the command after a `(` up to its `)` into subs."""
        self.subs.append(self.command(nested=True))

    def command(self, nested=False):
        """The tokens up to the end, or with nested, up to the `)` closing a `(` already read."""
        out, cases, braces, delim_for = [], 0, 0, None
        while c := self.peek():
            if c in " \t" or c == "\\" and self.peek(1) == "\n":
                self.i += 1 if c != "\\" else 2
            elif c == "#":  # a word's first character: a comment
                while self.peek() not in ("", "\n"):
                    self.i += 1
            elif c == ")":
                self.i += 1
                if nested and not cases:
                    return out
                out.append(Op(";"))  # a case pattern's end, or a stray
            elif c == "(" or c in "<>" and self.peek(1) == "(":
                if c == "(" and self.peek(1) == "(":
                    raise ValueError(ARITHMETIC)
                self.i += 1 if c == "(" else 2
                self.nested()
                out.append(f"{c if c != '(' else ''}(…)")
            elif op := next((o for o in SHELL_OPS if self.s.startswith(o, self.i)), None):
                self.i += len(op)
                out.append(Op(op))
                if op in ("<<", "<<-"):
                    delim_for = op
                elif op == "\n":
                    self.read_heredocs()
            else:
                at_command = not out or isinstance(out[-1], Op) or out[-1] in COMMAND_WORDS
                word, quoted = self.word()
                if delim_for:
                    if "…" in word:
                        raise ValueError("a heredoc delimiter holding an expansion; use a plain one, like EOF")
                    self.heredocs.append((word, delim_for == "<<-", not quoted))
                    delim_for = None
                elif FD.fullmatch(word) and not quoted and self.peek() in ("<", ">"):
                    continue  # an fd number: 2>&1
                elif not quoted and word == "}" and braces:
                    braces -= 1
                    out.append(Op(";"))  # a group's end, even after arguments
                    continue
                out.append(word)
                if not quoted and word == "{" and at_command:
                    braces += 1
                elif not quoted and word == "case":
                    cases += 1
                elif not quoted and word == "esac" and cases:
                    cases -= 1
        if nested:
            raise ValueError("an unclosed `(`")
        return out

    def word(self):
        """(text, quoted) for the word at self.i."""
        parts, quoted = [], False
        while (c := self.peek()) and c not in WORD_END:
            n = self.peek(1)
            if c == "\\":
                if n != "\n":
                    parts.append(n or "\\")
                    quoted = True
                self.i += 2
            elif c == "'":
                end = self.s.find("'", self.i + 1)
                if end < 0:
                    raise ValueError("an unclosed '")
                parts.append(self.s[self.i + 1:end])
                self.i, quoted = end + 1, True
            elif c == '"':
                self.i += 1
                parts.append(self.expanded('"'))
                quoted = True
            elif c == "$" and n == "'":
                end = self.i + 2
                while end < len(self.s) and self.s[end] != "'":
                    end += 2 if self.s[end] == "\\" else 1
                if end >= len(self.s):
                    raise ValueError("an unclosed $'")
                parts.append("$'…'")
                self.i, quoted = end + 1, True
            elif c == "(":  # glued to the word: a zsh glob group
                if n == "(":
                    raise ValueError(ARITHMETIC)
                self.i += 1
                self.nested()
                parts.append("(…)")
            elif marker := self.expansion():
                parts.append(marker)
            else:
                parts.append(c)
                self.i += 1
        return "".join(parts), quoted

    def expansion(self):
        """At a `$(`, `${` or backtick: lex it into subs and return its marker; else ""."""
        c, n = self.peek(), self.peek(1)
        if c == "$" and (n == "[" or n == "(" and self.peek(2) == "("):
            raise ValueError(ARITHMETIC)
        if c == "$" and n == "(":
            self.i += 2
            self.nested()
            return "$(…)"
        if c == "$" and n == "{":
            self.i += 2
            depth = 0
            while (c := self.peek()) != "}" or depth:
                if not c or c in "'\"":
                    raise ValueError("a ${...} holding a quote; set the value in a separate Bash call")
                if c == "\\":
                    self.i += 2
                elif not self.expansion():
                    depth += {"{": 1, "}": -1}.get(c, 0)
                    self.i += 1
            self.i += 1
            return "${…}"
        if c == "`":
            end, inner = self.i + 1, []
            while end < len(self.s) and self.s[end] != "`":
                if self.s[end] == "\\" and self.s[end + 1:end + 2] == "\n":
                    end += 2  # zsh joins the line before it reads the command inside
                    continue
                if self.s[end] == "\\" and self.s[end + 1:end + 2] in ("`", "\\", "$"):
                    end += 1
                inner.append(self.s[end:end + 1])
                end += 1
            if end >= len(self.s):
                raise ValueError("an unclosed `")
            sub = ShellLexer("".join(inner))
            self.subs += [sub.command()] + sub.subs
            self.i = end + 1
            return "`…`"
        return ""

    def expanded(self, end):
        """Text up to the unescaped `end` (consumed), or to the text's end with end None, read as
        inside double quotes: a backslash quotes $ ` " \\ and joins a newline."""
        parts = []
        while (c := self.peek()) != end:
            if not c:
                raise ValueError('an unclosed "')
            n = self.peek(1)
            if c == "\\":
                parts.append("" if n == "\n" else n if n in '$`"\\' else "\\" + n)
                self.i += 2
            elif marker := self.expansion():
                parts.append(marker)
            else:
                parts.append(c)
                self.i += 1
        self.i += 1
        return "".join(parts)

    def line(self):
        """The physical line at self.i, consumed with its newline."""
        nl = self.s.find("\n", self.i)
        end = len(self.s) if nl < 0 else nl
        line, self.i = self.s[self.i:end], end + (nl >= 0)
        return line

    def read_heredocs(self):
        """After a newline: skip each pending heredoc's body to its delimiter line, lexing an
        unquoted one's substitutions. In an unquoted one a backslash-newline joins lines before
        the delimiter is matched."""
        pending, self.heredocs = self.heredocs, []
        for delim, strip_tabs, expand in pending:
            start = self.i
            while True:
                if self.i >= len(self.s):
                    raise ValueError("a heredoc with no end line; end it with its delimiter line")
                body_end, line = self.i, self.line()
                while expand and (len(line) - len(line.rstrip("\\"))) % 2 and self.i < len(self.s):
                    line = line[:-1] + self.line()
                if (line.lstrip("\t") if strip_tabs else line) == delim:
                    break
            if expand:
                sub = ShellLexer(self.s[start:body_end])
                sub.expanded("")
                self.subs += sub.subs


def shell_pieces(command):
    """(words, redirection targets) for each piece between control operators, the way zsh
    splits the command (ShellLexer), each substitution's pieces after the command's own."""
    lexer = ShellLexer(command)
    streams = [lexer.command()] + lexer.subs
    for tokens in streams:
        pieces, words, targets, i = [], [], [], 0
        while i < len(tokens):
            t = tokens[i]
            i += 1
            if not isinstance(t, Op):
                words.append(t)
            elif t in REDIRECT_OPS:
                if i < len(tokens) and not isinstance(tokens[i], Op):
                    targets.append(tokens[i])
                    i += 1
            else:
                pieces.append((words, targets))
                words, targets = [], []
        pieces.append((words, targets))
        yield from pieces


def path_calls(command, heads=PATH_HEADS):
    """(argv, targets) for each call of a `heads` program in the command (shell_pieces): in
    every piece, each word naming one starts a call running to the piece's end (subshells,
    groups, `if`, `VAR=` prefixes and wrappers like `env` included), less the piece's
    redirections, whose targets are judged as plain words too (a `$(...)` there runs before git
    does)."""
    for words, targets in shell_pieces(command):
        for i, w in enumerate(words):
            if os.path.basename(w) in heads:
                yield words[i:], targets


def handed_lane_addr(command):
    """Whether the command is one `lane addr` call alone, with --repo given in a spelling
    argparse takes (`--repo X`, `--repo=X`, a unique prefix; before any `--`). lane then resolves
    only the lanes repo X names, under lanelib.HANDED_ENV, and runs no git in the cwd, so G-E's
    cwd half doesn't apply to it. A prefix, an `env` wrapper, a second call or a substitution
    each leave the command judged as any other."""
    try:
        pieces = [p for p in shell_pieces(command) if p[0] or p[1]]
    except ValueError:
        return False
    if len(pieces) != 1:
        return False
    words = pieces[0][0]
    if len(words) < 2 or os.path.basename(words[0]) != "lane" or words[1] != "addr":
        return False
    args = words[2:]
    for i, w in enumerate(args):
        if w == "--":
            return False
        name, eq, _ = w.partition("=")
        if len(name) > 2 and "--repo".startswith(name) and (
                eq or i + 1 < len(args) and not args[i + 1].startswith("-")):
            return True
    return False


def check_calls(m, env, cwd, project, command, remotes=frozenset(), groups=None,
                defaults=None):
    """Rule 1 for the path arguments of every PATH_HEADS call in the command, and G-B and the
    lanes tamper check for every git and gh call (check_recursion, check_tamper). remotes, groups and defaults: the remotes, remote groups
    and default-remote keys the cwd's config defines (check_rule1)."""
    try:
        calls = list(path_calls(command, PATH_HEADS | {"gh"}))
    except ValueError as e:
        raise Refusal("rule1", "(command)", "the guard can't read this command as zsh would, so "
                      f"it can't find the path arguments in it: {e}. Or run the excluded command "
                      "as its own plain Bash call.")
    for words, targets in calls:
        if os.path.basename(words[0]) in PATH_HEADS:
            check_path_arguments(m, env, cwd, project, words, targets, remotes, groups,
                                 defaults)
        check_recursion(m, env, cwd, words)
        check_tamper(env, cwd, words)


def check_path_arguments(m, env, cwd, project, words, targets, remotes=frozenset(),
                         groups=None, defaults=None):
    """Rule 1 for each path argument of one call (path_arguments), resolved from cwd; a git
    repository word through check_repository_word. A git call naming no repository takes the
    default remote: each default-remote key's value (defaults: None with no repo) and origin
    must then name a remote the config surely defines, or git could read a legacy remote file
    planted after the check."""
    head = os.path.basename(words[0])
    sub = next((w for w in words[1:] if not w.startswith("-")), None)
    check_push_force(env, cwd, words)  # first: a force spelling is refused whatever else holds
    if head == "git" and words[1:2] and words[1].startswith("-") and any(
            w in GIT_PATH_SUBS for w in words[2:]):
        raise Refusal("rule1", words[1], f"`git` with {words[1]!r} before its subcommand: the "
                      "guard judges git push, fetch, pull and ls-remote only with no git option "
                      "before the subcommand. Run it bare (no option before the subcommand) "
                      "from a session in that repository, or with the sandbox off.")
    if head == "delegation-ledger":
        if sub == "hook":
            raise Refusal("rule1", head, "`delegation-ledger hook` reads the checkout it runs "
                          "git in from its stdin, which the guard can't judge. Claude Code's "
                          "hooks run it directly, never through Bash.")
        return
    if head == "lane" and sub in LANE_FETCHES:
        if defaults is not None and "origin" not in remotes:
            raise Refusal("rule1", "origin", f"`lane {sub}` runs its own `git fetch` of origin, "
                          "which no config git surely reads defines as a remote, so git could "
                          "read a legacy remote file planted after this check, or take it as a "
                          "path. Configure it (`git remote add origin <url>`).")
        return
    if head == "lane" and sub != "adopt" or head == "git" and sub not in GIT_PATH_SUBS:
        return
    name = head if head == "pass-respawn" else f"{head} {sub}"
    if head == "git":
        check_git_words(sub, words[2:])  # first: its refusal names the program option
    w = unplain_word(words, targets)
    if w is not None:
        raise Refusal("rule1", w, f"`{name}` takes a path argument, and {w!r} is not a plain "
                      "word (an expansion, glob, quote, space or %-escape that would be "
                      "rewritten before git sees it). Spell paths and refs as plain words.")
    if head == "git":
        options, repos, _ = git_argv(sub, words[2:])
        multiple = [n for n, _ in options if n in ("multiple", "no-multiple")][-1:] == ["multiple"]
        if not repos and defaults is not None:
            for key, value in list(dict.fromkeys(defaults)) + [(None, "origin")]:
                # git reads a legacy remote file only for a nickname: never for `.` (the repo
                # itself), `..` or a URL or path holding a `/`, each judged as a path elsewhere.
                if value in remotes or value in (".", "..") or "/" in value:
                    continue
                how = (f"{key} names {value!r}" if key else "with none of branch.<b>.remote, "
                       "branch.<b>.pushRemote or remote.pushDefault naming one, git falls back "
                       "to 'origin'")
                raise Refusal("rule1", value, f"`git {sub}` names no repository, so git takes "
                              f"the default remote; {how}, which no config git surely reads "
                              "defines as a remote, so git could read a legacy remote file "
                              "planted after this check, or take it as a path. Name the remote "
                              f"on the command line, or configure it (`git remote add {value} "
                              "<url>`).")
        for word in repos:
            check_repository_word(m, env, cwd, project, sub, word, remotes, groups or {},
                                  multiple)
        return
    for path, _ in path_arguments(words):
        check_rule1(m, env, os.path.join(cwd, os.path.expanduser(path)), project, arg=path)


def check_repository_word(m, env, cwd, project, sub, word, remotes, groups=None,
                          multiple=False, seen=frozenset(), label=None):
    """G-E path half for one repository word of git push, fetch, pull or ls-remote (git_argv).
    For fetch and pull (which runs fetch), a remote group's name (a remotes.<group> value)
    stands for its members, each judged as a repository word in turn: git runs `git fetch
    <member>` for each when the group has two or more (one or more with --multiple), and takes
    the word itself as a remote or a path otherwise. A member git's fetch would read as an
    option, or an ext:: one, is refused. Members from a file git may not read are judged too,
    but never count toward skipping the word itself. A configured remote's name is judged by its
    URL with the cwd's config (G-D) and nothing more, and a network URL passes. Any other word is a path to git, resolved from the repo top (where git opens it) and the cwd,
    whether it exists or not: git's server side tries <path> and then <path>.git and reads a
    file there as a gitfile. Where neither exists, it is refused if a sandboxed session could
    create it; where one does, its symlink chain (each hop, the dir of each, and a gitfile or
    other file at its end) must be protected, and the repo is judged as rule 1 judges the cwd
    (which also finds <dir>/.git)."""
    label = label or word
    if sub in ("fetch", "pull") and word in (groups or {}) and word not in seen:
        members, certain = groups[word]
        for member in members:
            if member.startswith(("-", "ext::")):
                what = "an option" if member.startswith("-") else "a program to run"
                raise Refusal("rule1", member, f"the remote group {word} holds {member!r}, which "
                              f"git hands its own `git fetch` as {what}, outside what the guard "
                              f"judges. Drop it from the group's remotes.{word} value.")
            check_repository_word(m, env, cwd, project, sub, member, remotes, groups,
                                  seen=seen | {word},
                                  label=f"{member} (in the remote group {word})")
        if certain >= (1 if multiple else 2):
            return
    if word in remotes:
        return
    path = local_url_path(word)
    if path is None:
        return
    # git opens a relative one from the repo top it moved to; the cwd too (over-matching only
    # adds checks).
    repo = discover(cwd, env)
    bases = (repo[2], cwd) if repo else (cwd,)
    path = os.path.expanduser(path)
    for base in dict.fromkeys(bases[:1] if os.path.isabs(path) else bases):
        check_server_word(m, env, base, path, project, sub, word, label)


def check_server_word(m, env, base, path, project, sub, word, label):
    """check_server_repo for one base of a repository word, with check_repository_word's
    refusals."""
    full = os.path.join(base, path).rstrip("/") or "/"
    check_server_repo(m, env, base, path, project, word, link=lambda bad: Refusal(
        "rule1", bad, f"`git {sub}`'s repository {label} goes through {bad}, which a sandboxed "
        "session can rewrite to point git at another repository after this check. Name the "
        "repository by its real path in a dir no session can write, or protect that dir.",
        protect=m), missing=lambda tried, bad: Refusal(
        "rule1", bad, f"`git {sub}`'s repository {label} names no configured remote, so git "
        f"takes it as the path {full}, {server_paths(full)}; {tried} is missing and a sandboxed "
        f"session could create it ({bad}): git would run a repository planted there after this "
        "check. Name a configured remote, a network URL or an existing path in the project's "
        "repository, or protect that dir.", protect=m))


# Where git's server side (upload-pack, receive-pack: enter_repo, non-strict) looks for the local
# repository <p>, in this order, taking the first that is a regular file (read as a gitfile) or
# a git dir.
SERVER_SUFFIXES = ("/.git", "", ".git/.git", ".git")


def server_paths(full):
    return ("where git's server side tries " + ", ".join(full + s for s in SERVER_SUFFIXES[:-1])
            + f" and {full}{SERVER_SUFFIXES[-1]} in turn")


def check_server_repo(m, env, base, path, project, arg, link, missing, url=None):
    """G-D and the G-E path half for a local repository path git's server side opens: `path` as
    the word spells it (its trailing slashes dropped as git drops them), a relative one opened
    from `base`. Each of <p> and <p>.git that exists is judged along its symlink chain
    (link(bad) builds the refusal) and the repo there, or at a gitfile's target, as rule 1
    judges the cwd, which finds its <dir>/.git too. A missing path git tries (SERVER_SUFFIXES)
    before the first it would take is refused if a sandboxed session could create it
    (missing(tried, bad)): a repo planted there would win."""
    path = path.rstrip("/") or "/"
    # Each path as the OS opens it: a `..` after a symlink leaves the symlink's target, where a
    # lexical fold would land elsewhere (Machine.opened). The suffix joins the word as written.
    for suffix in ("", ".git"):
        opened = m.opened(path + suffix, "rule1", link, base=base)
        if not os.path.lexists(opened):
            continue
        found = m.chain(opened, "rule1", link, final_dir=False)
        if os.path.isfile(found):
            try:
                # A relative gitdir is read from the dir of the path git opened, not from the
                # symlink target's.
                found = read_gitfile(found, os.path.dirname(opened))
            except Exception:
                continue  # no gitfile (a bundle, say): git reads no config from it
        if os.path.lexists(found):
            check_rule1(m, env, found, project, arg=arg, url=url)
    for suffix in SERVER_SUFFIXES:
        tried = m.opened(path + suffix, "rule1", link, base=base)
        if os.path.isfile(tried) or os.path.isdir(tried) and looks_like_gitdir(
                tried, env, dotgit=tried.endswith("/.git")):
            return
        bad = None if os.path.lexists(tried) else m.exposed(tried)
        if bad:
            raise missing(tried, bad)


def check_git_words(sub, args):
    """Refuse a git push, fetch, pull or ls-remote word naming what rule 1 can't judge: a program
    for git to run (an option of GIT_PROGRAM_OPTIONS by any prefix, ls-remote's -u, an ext::
    remote, also as an option's value). A legacy remote file refuses in check_rule1, whatever
    the call names (G-C), and submodule recursion in check_recursion, which serves gh too. A
    long option counts by the one name git's table resolves it to (`git pull --rec` is
    --recurse-submodules), else by any prefix of a program option."""
    table = GIT_OPTIONS[sub][0]
    for w in args:
        name = w[2:].split("=", 1)[0] if w.startswith("--") else ""
        value = w.split("=", 1)[1] if name and "=" in w else w
        match = [name] if name in table else [n for n in table if n.startswith(name)]
        if (name and (match[0] in GIT_PROGRAM_OPTIONS if len(match) == 1
                      else any(o.startswith(name) for o in GIT_PROGRAM_OPTIONS))
                or sub == "ls-remote" and re.match(r"-[^-]*u", w) or value.startswith("ext::")):
            raise Refusal("rule1", w, f"`git {sub}` with {w!r} names a program for git to run "
                          "outside the sandbox, which the guard can't judge. Run it without that "
                          "option.")


# --- Force pushes ------------------------------------------------------------------------------
# One force form runs: `git push <remote> <b>:refs/heads/<b> --force-with-lease=refs/heads/<b>:<sha>`
# (Hayden, 2026-12-01). The remote ref is spelled out in full, so git looks up nothing on the
# remote side: the push lands on refs/heads/<b> (or on a remote tag literally named
# refs/tags/refs/heads/<b> when no such branch exists there, which git matches too: probed
# 2026-12-01, harmless since only that oddly named tag moves). The lease pins the commit that branch
# must still be at, so it can only overwrite what the session has seen. A short refspec (`feat`)
# is refused: git resolves it through its short-name lookup (heads/master is master, v1 can be a
# tag, a symbolic or dangling local ref redirects it), which review rounds 3 and 4 each found a
# hole in modelling, and a ref swapped between the check and the run would reopen it. The local
# src is <b> or refs/heads/<b>; a wrong one only puts another commit on that same feature branch.
# Claude Code's ask rule `git push -*` prompts for the same form with the flag first, so the
# guard passes that too.

PINNED_PUSH = ("`git push origin <branch>:refs/heads/<branch> "
               "--force-with-lease=refs/heads/<branch>:<sha>`")
LEASE_EXPECT = re.compile(r"[0-9a-f]{7,40}")
# A branch name the pinned form takes: `/`-separated parts of these characters only.
BRANCH_PART = re.compile(r"[A-Za-z0-9_.-]+")
PROTECTED_BRANCHES = {"main", "master", "HEAD"}
# More protected names, one per line (`#` comments and blank lines skipped), in a file only Hayden
# or a prompted sandbox-off command can write: the sandbox can write the repo's
# refs/remotes/<remote>/HEAD, so a default branch read from there alone could be swapped
# (review round 5; Hayden, 2026-12-01). Tests patch PROTECTED_LIST in process.
PROTECTED_LIST = None  # None: <passwd home>/.config/dotclaude/protected-branches
PROTECTED_LIST_REL = os.path.join(".config", "dotclaude", "protected-branches")
# With a lease these push more than the one branch the lease guards (or delete it).
LEASE_EXCLUSIVE = {"mirror", "all", "branches", "delete", "tags"}


def branch_name_ok(b):
    """Whether b is a branch name the pinned form takes: parts of [A-Za-z0-9_.-], none empty,
    none starting with `.` or `-` or ending in `.lock`, and no `..` anywhere."""
    return bool(b) and ".." not in b and all(
        BRANCH_PART.fullmatch(p) and not p.startswith((".", "-")) and not p.endswith(".lock")
        for p in b.split("/"))


def passwd_home():
    """The home in the passwd entry, never $HOME (copied from practices_check.py)."""
    try:
        import pwd  # noqa: PLC0415 (Unix only)
    except ImportError:
        return os.path.expanduser("~")
    try:
        return pwd.getpwuid(os.getuid()).pw_dir
    except KeyError:
        return None


def protected_list_path():
    if PROTECTED_LIST is not None:
        return PROTECTED_LIST
    home = passwd_home()
    return os.path.join(home, PROTECTED_LIST_REL) if home else None


def listed_protected_branches():
    """The branch names the protected-branches list holds: an empty set when the file (or its
    dir) is missing. ValueError when it exists but isn't a regular file, can't be read or
    decoded, holds a line that isn't a comment or one branch name (`trunk  # x` included, so a
    name meant to be protected is never dropped silently), or no passwd home is known: the
    caller refuses (fail closed). A UTF-8 byte-order mark is allowed."""
    path = protected_list_path()
    if not path:
        raise ValueError("no passwd home to find it in")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
    except FileNotFoundError:
        return set()
    except OSError as e:
        raise ValueError(e.strerror or "unreadable") from None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("not a regular file")
        data = os.read(fd, 65537)
    except OSError as e:
        raise ValueError(e.strerror or "unreadable") from None
    finally:
        os.close(fd)
    if len(data) > 65536:
        raise ValueError("over 64 KiB")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("not UTF-8") from None
    names = set()
    for n, line in enumerate(text.splitlines(), 1):
        name = line.strip()
        if not name or name.startswith("#"):
            continue
        if not branch_name_ok(name) and name not in PROTECTED_BRANCHES:
            raise ValueError(f"line {n} is not one branch name or a `#` comment")
        names.add(name)
    return names


_bash_words = None


def bash_words():
    """hooks/bash_words.py beside this file, for git's main-level options (GIT_GLOBAL_VALUE,
    GIT_GLOBAL_FLAG), the one list the hooks share. Loaded by its path and compiled from its
    source, as practices_check.py loads it (no dir joins sys.path, no .pyc is read), once, on
    the first call that needs it."""
    global _bash_words
    if _bash_words is None:
        path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "bash_words.py")
        with open(path, encoding="utf-8") as f:
            source = f.read()
        mod = importlib.util.module_from_spec(importlib.util.spec_from_file_location(
            "_excluded_guard_bash_words", path))
        exec(compile(source, path, "exec"), mod.__dict__)  # noqa: S102 (our own module)
        _bash_words = mod
    return _bash_words


def push_args(words):
    """The words after `push` in a git call's argv (after git's main-level options, so `git -C .
    push` counts), or None when it isn't a git push. An option git doesn't take there gives None:
    git rejects the call, and check_path_arguments refuses any option before push."""
    if os.path.basename(words[0]) != "git":
        return None
    bw = bash_words()
    i = 1
    while i < len(words) and words[i].startswith("-"):
        if words[i] in bw.GIT_GLOBAL_VALUE:
            i += 2
        elif words[i].split("=", 1)[0] in bw.GIT_GLOBAL_VALUE | bw.GIT_GLOBAL_FLAG:
            i += 1
        else:
            return None
    return words[i + 1:] if i < len(words) and words[i] == "push" else None


def remote_default_branch(cwd, env, remote):
    """The branch refs/remotes/<remote>/HEAD names in the cwd's repo, read as text (`ref:
    refs/remotes/<remote>/<b>`), or None when it can't be read so (no repo, missing, not
    symbolic, a reftable repo, a remote word that isn't a plain nickname such as a URL)."""
    if not remote or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", remote):
        return None
    try:
        repo = discover(cwd, env)
        if not repo:
            return None
        with open(os.path.join(repo[1], "refs", "remotes", remote, "HEAD"), "rb") as f:
            text = f.read(4096).decode("utf-8").strip()
    except (OSError, ValueError, Refusal):
        return None
    prefix = f"ref: refs/remotes/{remote}/"
    return text[len(prefix):] or None if text.startswith(prefix) else None


def check_push_force(env, cwd, words):
    """Refuse every force spelling of a git push but the pinned form (PINNED_PUSH), the flag
    before or after the remote: F1 -f, --force or a short bundle holding f (git_argv resolves
    the letters and git's unique prefixes; an ambiguous prefix such as --forc is refused there);
    F2 a lease with no value, no `:<expect>`, or an expect that isn't 7-40 lowercase hex; F3 a
    `+refspec` with or without a lease, or with a lease anything but exactly one refspec
    `<src>:refs/heads/<b>` (src <b> or refs/heads/<b>, b passing branch_name_ok) and the lease
    ref exactly refs/heads/<b>, so a short refspec (`feat`, `heads/master`, `v1`) is refused;
    F4 b is main, master or HEAD, a name in the protected-branches list
    (listed_protected_branches), or the remote's default branch (refs/remotes/<remote>/HEAD,
    read as text), or that list or default can't be read (fail closed), or the push names more
    than one remote word; F5 two leases, or a lease
    with --mirror, --all, --branches, --delete or --tags. --force-if-includes, --no-force and
    --no-force-with-lease are harmless."""
    args = push_args(words)
    if args is None:
        return
    try:
        options, repos, refspecs = git_argv("push", args)
    except Refusal:
        return  # check_path_arguments refuses it on its own, a program option first

    def refuse(rule, word, why):
        return Refusal("push-force", word, f"[{rule}] `git push` with {word!r}: {why}. The one "
                       f"force form that runs is {PINNED_PUSH}: one feature branch, its remote "
                       "ref spelled out in full, the lease on that same ref, and the full or "
                       "short commit id (7-40 lowercase hex) the remote branch must still be at.")
    for name, _ in options:
        if name == "force":
            raise refuse("F1", "--force", "a plain force overwrites whatever the remote holds")
    plus = next((r for r in refspecs if r.startswith("+")), None)
    if plus:
        raise refuse("F3", plus, "a `+` refspec forces that ref")
    leases = [value for name, value in options if name == "force-with-lease"]
    if not leases:
        return
    if len(leases) > 1:
        raise refuse("F5", "--force-with-lease", "more than one lease")
    both = next((n for n, _ in options if n in LEASE_EXCLUSIVE), None)
    if both:
        raise refuse("F5", f"--{both}", "a lease with a flag that pushes or deletes more refs")
    lease = leases[0]
    word = f"--force-with-lease={lease}" if lease is not None else "--force-with-lease"
    ref, colon, expect = (lease or "").partition(":")
    if lease is None or not colon:
        raise refuse("F2", word, "a lease with no expected commit takes whatever the remote "
                     "branch is at now, which a fetch may have moved")
    if not LEASE_EXPECT.fullmatch(expect):
        raise refuse("F2", word, "the expected commit isn't 7-40 lowercase hex")
    if len(refspecs) != 1:
        raise refuse("F3", " ".join(refspecs) or "(none)", "a lease needs exactly one refspec")
    spec = refspecs[0]
    src, sep, dst = spec.partition(":")
    branch = dst[len("refs/heads/"):] if dst.startswith("refs/heads/") else None
    if not sep or branch is None:
        raise refuse("F3", spec, "a short refspec leaves the remote ref to git's short-name "
                     "lookup (heads/master is master, a name can be a tag); spell the remote ref "
                     "out as refs/heads/<branch>")
    if not branch_name_ok(branch):
        raise refuse("F3", spec, "the branch name isn't one the pinned form takes (parts of "
                     "letters, digits, _ . -, none empty, none led by `.` or `-` or ending in "
                     "`.lock`, no `..`)")
    if src not in (branch, dst):
        raise refuse("F3", spec, f"the local side isn't {branch!r} or {dst!r}")
    if ref != dst:
        raise refuse("F3", word, f"the lease guards {ref!r}, not the pushed ref {dst!r}")
    if branch in PROTECTED_BRANCHES:
        raise refuse("F4", spec, "a force push to main, master or HEAD")
    try:
        listed = listed_protected_branches()
    except ValueError as e:
        where = protected_list_path() or "~/.config/dotclaude/protected-branches"
        raise refuse("F4", spec, f"the protected-branches list ({where}) can't be read: {e}"
                     ) from None
    if branch in listed:
        raise refuse("F4", spec, f"{branch!r} is in the protected-branches list "
                     f"({protected_list_path()})")
    if len(repos) != 1:  # git takes the positional over --repo; judge only one remote word
        raise refuse("F4", " ".join(repos) or "(none)", "a lease needs exactly one remote, "
                     "named once (no --repo beside it)")
    remote = repos[0]
    default = remote_default_branch(cwd, env, remote)
    if default is None:
        raise refuse("F4", spec, "the remote's default branch can't be read here, so the guard "
                     f"can't tell it from {branch!r}; ask Hayden to run `git remote set-head "
                     f"{remote} <default branch>` once in this repo")
    if branch == default:
        raise refuse("F4", spec, f"a force push to the remote's default branch ({default})")


def recursion_cli(options):
    """"on", "off" or None (no flag) for the submodule recursion a git fetch, pull or push call's
    options (git_argv's, so any prefix git takes is resolved) set: the last --recurse-submodules
    or --no-recurse-submodules decides, a value that isn't a git false (none, or an empty one)
    turning it on. fetch's hidden --recurse-submodules-default with any value but a false one
    counts as on wherever it sits: the guard doesn't weigh it against the rest."""
    state, default_on = None, False
    for name, value in options:
        if name == "no-" + GIT_RECURSE:
            state = "off"
        elif name == GIT_RECURSE:
            state = "off" if value and value.lower() in GIT_FALSE else "on"
        elif name == GIT_RECURSE + "-default":
            default_on = not (value and value.lower() in GIT_FALSE)
    return "on" if default_on else state


# --- Machine view ------------------------------------------------------------------------------

def under(path, root):
    root = root.rstrip("/") or "/"
    return path == root or path.startswith(root if root == "/" else root + "/")


class Machine:
    def __init__(self, env, settings, cwd):
        self.env = env
        self.home = os.path.realpath(env.get("HOME") or os.path.expanduser("~"))
        self.cwd = cwd
        roots = [self.home, "/tmp"] + ([env["TMPDIR"]] if env.get("TMPDIR") else [])
        roots += settings["allowWrite"]
        self.roots = [os.path.realpath(r) for r in roots]
        # An Edit deny rule binds sandboxed Bash and the Edit/Write tools; a denyWrite line binds
        # Bash only, so it protects only inside dotclaude's own checkouts (this guard's, and
        # ~/dotclaude), whose hooks run outside the sandbox on every call anyway.
        own = [os.path.realpath(os.path.join(os.path.dirname(os.path.realpath(__file__)),
                                             os.pardir)),
               os.path.realpath(os.path.join(self.home, "dotclaude"))]
        sandbox_only = [
            d for d in settings["denyWrite"]
            if any(under(os.path.abspath(d), o) or under(os.path.realpath(d), o) for o in own)]
        # An Edit rule counts at its own path only, and only when no symlink sits along it: what
        # a rule through a link binds wasn't probed, and a link's target can change.
        self.deny = ([os.path.abspath(d) for d in settings["editDeny"]
                      if os.path.realpath(d) == os.path.abspath(d)]
                     + [os.path.abspath(d) for d in sandbox_only]
                     + [os.path.realpath(d) for d in sandbox_only]
                     + [self.resolved(os.path.abspath(d)) for d in sandbox_only]
                     + [os.path.join(self.home, ".claude")])
        self.gitconfig = os.path.join(self.home, ".gitconfig")
        # exposed() and chain() by path: every head walks the same PATH entries, and an lstat
        # on a /mnt/c entry (WSL's 9p) costs about a millisecond. Valid while deny stands.
        self.memo = {}

    def protect(self, d):
        """Judge on as if `d` were protected: all_refusals puts a refusal's fix in place. More
        protection can only clear a verdict, so the clean ones stand and every verdict that
        found something exposed is judged again: the memo then holds what a fresh Machine with
        this deny list would find."""
        self.deny.append(d)
        self.memo = {k: v for k, v in self.memo.items()
                     if v is None or (isinstance(v, tuple) and v[0] == "ok")}

    def resolved(self, p):
        """Realpath, but a symlink itself stays itself (it can be replaced by its dir's owner)."""
        if os.path.islink(p):
            return os.path.join(os.path.realpath(os.path.dirname(p)), os.path.basename(p))
        return os.path.realpath(p)

    def always_protected(self, p):
        """~/.gitconfig as a regular file at that exact path: Claude Code protects the name in
        every session. A symlink there is judged by its hops and target instead."""
        return p == self.gitconfig and not os.path.islink(p) and os.path.isfile(p)

    def writable(self, path):
        """Writable in the machine view: the path, or its nearest existing ancestor (at that
        ancestor's target when it is a symlink), sits under a root, no denyWrite entry or always-protected path covers it, and some component from it
        up to its root is the user's own or writable by the user (an owner can chmod it back, a
        writable parent can rename it). Permission bits alone protect nothing inside a root."""
        p = os.path.abspath(os.path.join(self.cwd, path))
        q = p
        while not os.path.lexists(q):
            q = os.path.dirname(q)
        # A missing tail under a symlinked q gets created in q's target, so judge it there; the
        # link itself is judged as an ancestor by exposed() and chain().
        real = os.path.realpath(q) if q != p and os.path.islink(q) else self.resolved(q)
        if not any(under(real, r) for r in self.roots):
            return False
        if self.always_protected(q):
            return False
        # Resolved only: a path reached through a symlink in a denied dir is not in that dir.
        # The missing tail has no symlinks, so a denied name that doesn't exist yet still counts.
        full = os.path.normpath(os.path.join(real, os.path.relpath(p, q)))
        if any(under(full, d) for d in self.deny):
            return False
        uid = os.getuid()
        c = real
        while any(under(c, r) for r in self.roots):
            try:
                st = os.lstat(c)
            except OSError:
                return True  # can't tell: count it writable
            if st.st_uid == uid or (not os.path.islink(c) and os.access(c, os.W_OK)):
                return True
            if c == "/":
                break
            c = os.path.dirname(c)
        return False

    def exposed(self, path):
        """The first writable thing along `path` (a symlinked ancestor, then the path), or None."""
        p = os.path.abspath(os.path.join(self.cwd, path))
        if ("exposed", p) not in self.memo:
            self.memo["exposed", p] = self._exposed(p)
        return self.memo["exposed", p]

    def _exposed(self, p):
        return self.linked(p) or (p if self.writable(p) else None)

    def linked(self, p):
        """The first writable symlinked ancestor of `p`, or None."""
        parts = p.strip("/").split("/")
        for i in range(1, len(parts)):
            a = "/" + "/".join(parts[:i])
            if os.path.islink(a) and self.writable(a):
                return a
        return None

    def opened(self, path, rule, refuse, base=None):
        """`path` as the OS opens it, with no `..` left: each `..` is taken after the symlinks
        before it, where os.path.abspath would fold `a/link/..` to `a` lexically. Each symlink
        before the last `..` is judged along its chain, and a dir a `..` leaves must not be one
        a sandboxed session could swap for a symlink (writable, in a writable dir): both decide
        where the path lands. What follows the last `..` is kept as written, for chain().
        A relative `path` is resolved from the cwd, or from `base`: the dir git opens it from,
        already its cwd. A `..` that climbs the base's own ancestors follows the cwd's inode,
        which no path swap redirects, so only the dirs the word itself spells are judged there
        (the base's symlinked ancestors are judged as chain() judges a repository's dir)."""
        anchored = base is not None and not os.path.isabs(path)
        parts = [x for x in os.path.join(base if anchored else self.cwd, path).split("/")
                 if x not in ("", ".")]
        if ".." not in parts:
            return "/" + "/".join(parts)
        cur = "/"
        if anchored:
            self.chain(base, rule, refuse, final_dir=False)
            cur = os.path.realpath(base)
            parts = [x for x in path.split("/") if x not in ("", ".")]
        last = len(parts) - parts[::-1].index("..")
        for part in parts[:last]:
            if part == "..":
                if not anchored and cur != "/" and self.writable(cur) and self.exposed(
                        os.path.dirname(cur)):
                    raise refuse(cur)
                cur = os.path.dirname(cur)
                continue
            anchored = False
            cur = os.path.join(cur, part)
            if os.path.islink(cur):
                self.chain(cur, rule, refuse, final_dir=False)
                cur = os.path.realpath(cur)
        return os.path.join(cur, *parts[last:])

    def chain(self, path, rule, refuse, final_dir=True):
        """Follow `path`'s symlink chain, raising `refuse(bad)` for the first hop, or dir of a
        hop, that is exposed. Returns the final target. Rules 1 and 2 both judge files this way.
        final_dir False leaves a real dir at the chain's end to rule 1 (a repository's own dir),
        judging only its symlinked ancestors."""
        p = os.path.abspath(os.path.join(self.cwd, path))
        if ("chain", p, final_dir) not in self.memo:
            self.memo["chain", p, final_dir] = self._chain(p, final_dir)
        kind, at = self.memo["chain", p, final_dir]
        if kind == "bad":
            raise refuse(at)
        if kind == "loop":
            raise Refusal(rule, at, f"{path} has a symlink loop at {at}; could not verify it.")
        return at

    def _chain(self, p, final_dir=True):
        """("ok", final target), ("bad", the exposed path) or ("loop", where it gave up)."""
        for _ in range(40):
            if self.always_protected(p):
                return "ok", p
            # A file or symlink is replaced by whoever writes its dir; a real dir stands on its
            # own, as a PATH entry does.
            real_dir = os.path.isdir(p) and not os.path.islink(p)
            if real_dir and not final_dir:
                bad = self.linked(p)
                return ("bad", bad) if bad else ("ok", p)
            for x in (p,) if real_dir else (p, os.path.dirname(p)):
                bad = self.exposed(x)
                if bad:
                    return "bad", bad
            if not os.path.islink(p):
                return "ok", p
            p = os.path.normpath(os.path.join(os.path.dirname(p), os.readlink(p)))
        return "loop", p


# --- Rule 1: git config ------------------------------------------------------------------------

def gitdir_info(gitdir, at_root=False):
    """(gitdir, common) from git's real layout, never from a pointer alone. A gitdir with no
    `commondir` file is its own common dir. One with a `commondir` file must be a linked
    worktree's: it sits at `<common>/worktrees/<name>`, its `commondir` resolves to that
    `<common>`, and `<common>` holds no `commondir` of its own. `at_root` marks a `<top>/.git`
    dir, which is never a linked gitdir. Any break refuses: the main `.git/` is writable from a
    sandboxed session, so a planted `commondir` there must not pick which common dir is trusted.
    This leans on Claude Code protecting the session's own gitfile and its
    `worktrees/<name>/commondir`."""
    gitdir = os.path.realpath(gitdir)
    pointer = os.path.join(gitdir, "commondir")
    if not os.path.lexists(pointer):
        return gitdir, gitdir
    common = os.path.realpath(os.path.join(gitdir, read_pointer(pointer)))
    parent = os.path.dirname(gitdir)
    if (at_root or os.path.basename(parent) != "worktrees"
            or common != os.path.dirname(parent)
            or os.path.lexists(os.path.join(common, "commondir"))):
        raise Refusal("rule1", gitdir, f"the git dir {gitdir} has an unexpected layout; refusing "
                      "an excluded command.")
    return gitdir, common


def read_pointer(path):
    """A git pointer file's text (commondir, a gitfile, a worktree's gitdir) as git 2.43 reads
    it: the whole file, only trailing LFs and CRs trimmed, up to a NUL (git then uses it as a C
    string). Leading and any other whitespace is part of the path."""
    with open(path, "rb") as f:
        data = f.read()
    return os.fsdecode(data.rstrip(b"\r\n").split(b"\0", 1)[0])


def read_gitfile(path, base=None):
    """The gitdir a gitfile names, a relative one joined to `base` (by default the gitfile's own
    dir): git joins it to the dir of the path it opened, a symlink's dir and not its target's.
    git wants exactly `gitdir: ` first and takes the rest as the path (read_pointer)."""
    text = read_pointer(path)
    if not text.startswith("gitdir: ") or text == "gitdir: ":
        raise ValueError(f"invalid gitfile {path}")
    target = text[len("gitdir: "):]
    return os.path.join(os.path.dirname(path) if base is None else base, target)


def worktree_top(top, proj):
    """Whether `top` (a repo top discover found) is the project's own top or a worktree top of
    the project's common dir: its .git a real dir that is the common dir (the main worktree), or
    a gitfile naming <common>/worktrees/<name> whose `gitdir` file names that .git back, as `git
    worktree add` records it. Only these keep their own .git trusted (Claude Code protects the
    session's gitfile); any other .git is judged along its chain (check_rule1)."""
    if proj is None:
        return False
    top = os.path.realpath(top)
    if top == os.path.realpath(proj[2]):
        return True
    dotgit = os.path.join(top, ".git")
    if os.path.islink(dotgit):
        return False
    if os.path.isdir(dotgit):
        return os.path.realpath(dotgit) == proj[1]
    try:
        gitdir = os.path.realpath(read_gitfile(dotgit))
        back = os.path.realpath(os.path.join(gitdir, read_pointer(os.path.join(gitdir, "gitdir"))))
    except (OSError, ValueError):
        return False
    return os.path.dirname(gitdir) == os.path.join(proj[1], "worktrees") and back == dotgit


# git's own isspace (sane_ctype's GIT_SPACE): only these four, never C's \v or \f.
GIT_SPACE = b" \t\n\r"


def valid_head(path):
    """Whether git 2.43's validate_headref takes `path`: a symlink whose text starts `refs/`, or
    a file whose first 255 bytes are `ref:`, optional whitespace (GIT_SPACE) and `refs/...`, or
    start with an object id's 40 hex digits."""
    try:
        if os.path.islink(path):
            return os.readlink(path).startswith("refs/")
        with open(path, "rb") as f:
            data = f.read(255)
    except OSError:
        return False
    if data.startswith(b"ref:") and data[4:].lstrip(GIT_SPACE).startswith(b"refs/"):
        return True
    return re.match(rb"[0-9a-fA-F]{40}", data) is not None


def is_git_directory(d, env, start):
    """git 2.43's is_git_directory: a valid HEAD (valid_head), and objects/ (or
    GIT_OBJECT_DIRECTORY, relative to the cwd `start`) and refs/ that git can search, in the dir
    a `commondir` file names or in d itself. A commondir git can't read refuses (git dies)."""
    if not valid_head(os.path.join(d, "HEAD")):
        return False
    common, pointer = d, os.path.join(d, "commondir")
    if os.path.exists(pointer):
        common = os.path.join(d, read_pointer(pointer))
    objects = env.get("GIT_OBJECT_DIRECTORY")
    objects = os.path.join(start, objects) if objects else os.path.join(common, "objects")
    return os.access(objects, os.X_OK) and os.access(os.path.join(common, "refs"), os.X_OK)


def looks_like_gitdir(d, env=None, start=None, dotgit=False):
    """Whether git takes d as a git dir (is_git_directory). A dir it might reject while some of
    a git dir's parts sit there (any `.git` dir; else HEAD with refs/, objects/ or a commondir)
    refuses: git would look past it, on up or to the next path its server side tries, and the
    guard doesn't mimic that skip. Only a dir no git dir check could pass (no HEAD, or HEAD alone)
    is passed over, as git passes over it."""
    env = env or {}
    if is_git_directory(d, env, start or d):
        return True
    if not dotgit and not (os.path.lexists(os.path.join(d, "HEAD")) and any(
            os.path.lexists(os.path.join(d, n)) for n in ("refs", "objects", "commondir"))):
        return False
    raise Refusal("rule1", os.path.join(d, "HEAD"), f"the git dir {d} looks broken (git wants a "
                  "HEAD naming refs/... or an object id, and objects/ and refs/), so git would "
                  "look past it and use whatever repository it finds next, which the guard "
                  "doesn't judge. Repair or remove it.")


def discover(start, env=None):
    """(gitdir, common, top) for the repo git would use from `start`, or None. A git dir git
    might look past refuses (looks_like_gitdir)."""
    env = env or {}
    start = os.path.realpath(start)
    if env.get("GIT_DIR"):
        gitdir, common = gitdir_info(os.path.join(start, env["GIT_DIR"]))
        top = env.get("GIT_WORK_TREE") or start
        return gitdir, common, os.path.realpath(os.path.join(start, top))
    ceilings = ceiling_dirs(env)
    d = start
    while True:
        dotgit = os.path.join(d, ".git")
        if os.path.isdir(dotgit):
            info = gitdir_info(dotgit, at_root=True)  # first: its refusal names a planted layout
            looks_like_gitdir(dotgit, env, start, dotgit=True)
            return info + (d,)
        if os.path.isfile(dotgit):
            return gitdir_info(read_gitfile(dotgit)) + (d,)
        if looks_like_gitdir(d, env, start):
            return gitdir_info(d) + (d,)
        parent = os.path.dirname(d)
        if parent == d or parent in ceilings:
            return None
        d = parent


def ceiling_dirs(env):
    return {os.path.realpath(c) for c in (env.get("GIT_CEILING_DIRECTORIES") or "").split(":")
            if c}


def searched_dirs(start, env, top):
    """The dirs git's discovery looks in from `start` before it reaches `top` (the top of the
    repo it found), or, with top None, every dir it looked in (up to / or a ceiling). Empty
    with GIT_DIR set: git looks nowhere."""
    if env.get("GIT_DIR"):
        return []
    ceilings, d, out = ceiling_dirs(env), os.path.realpath(start), []
    while d != top:
        out.append(d)
        parent = os.path.dirname(d)
        if parent == d or parent in ceilings:
            break
        d = parent
    return out


def check_below_top(m, env, cwd, project, repo, what, kind):
    """G-E cwd half: git walks up from cwd to the first repo it finds, and a dir it looks in on
    the way that a sandboxed session can write could gain a planted repo after the check.
    Refuse unless cwd is its repo's top, or every dir git looks in from it is protected. kind
    is what check_rule1 judges: "cwd", "arg" or "url"."""
    top = repo[2] if repo else None
    for d in searched_dirs(cwd, env, top):
        bad = m.exposed(d)
        if not bad:
            continue
        if not top:
            proj = discover(project, {k: env[k] for k in ("GIT_CEILING_DIRECTORIES",)
                                      if k in env})
            top_name = "a repository top" + (f" (the project's is {proj[2]})" if proj else "")
        else:
            top_name = f"{top}, the repository top"
        fix = {"cwd": f"Run it from {top_name}", "arg": f"Name {top_name}, instead",
               "url": f"Point the remote at a network URL or {top_name}"}[kind]
        where = (f"is below its repository top {top}" if top else "is in no repository")
        raise Refusal("rule1", bad, f"{what} {where}, and a sandboxed session can write {bad}, "
                      "where git looks for a repository on its way up and would use one "
                      f"planted after this check. {fix}.")


def parse_value(raw):
    out, quoted, i = [], False, 0
    while i < len(raw):
        c = raw[i]
        if c == "\\" and i + 1 < len(raw):
            out.append({"n": "\n", "t": "\t", "b": "\b"}.get(raw[i + 1], raw[i + 1]))
            i += 2
            continue
        if c == '"':
            quoted = not quoted
        elif c in "#;" and not quoted:
            break
        else:
            out.append(c)
        i += 1
    return "".join(out).strip()


# `[section "subsection"]`, the subsection's `\"` and `\\` escaped; or `[section]`/`[section.sub]`.
CONFIG_HEADER = re.compile(r'\[\s*([^\s\]"]*)\s*(?:"((?:[^"\\]|\\.)*)"\s*)?\]')


def config_entries(path):
    """(section, subsection, key, value) for each `key = value` in a git config file. Section and
    key are lowercased; a quoted subsection is kept as written (escapes undone), a deprecated
    `[section.sub]` one lowercased, and "" stands for none: `[includeIf "gitdir:x"]` reads as
    ("includeif", "gitdir:x")."""
    with open(path, errors="replace") as f:
        text = f.read().replace("\\\n", "")
    section, subsection = "", ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            m = CONFIG_HEADER.match(line)
            if m:
                name, quoted = m.group(1), m.group(2)
                if quoted is not None:
                    section, subsection = name.lower(), re.sub(r"\\(.)", r"\1", quoted)
                else:
                    section, _, subsection = name.lower().partition(".")
                line = line[m.end():].strip()
            else:  # a header git would reject: read its section name, as before
                end = line.find("]")
                if end < 0:
                    continue
                section = re.split(r'[\s."]', line[1:end].strip(), 1)[0].lower()
                subsection, line = "", line[end + 1:].strip()
        if not line or line[0] in "#;":
            continue
        key, eq, value = line.partition("=")
        key = key.strip().lower()
        yield section, subsection, key, parse_value(value) if eq else "true"


def config_refs(path, home, base=None):
    """Include targets (path, whether an includeIf names it; a relative one joined to `base`,
    by default the file's own dir), core.hooksPath values, remote URLs
    and remote names in one config file. The URLs are each remote.<n>.url and pushurl value. The
    rewrites are (key, base) for each url.<base>.insteadOf or pushInsteadOf: git swaps a
    matching URL's prefix for the base and keeps the rest, so a URL git ends up using starts
    with the base but is not the base itself (check_rule1 refuses all but a network_base). An
    empty base counts too. The names are
    each <n> with a remote.<n>.url: git takes a name with none as a path. The groups are
    (group, members) for each remotes.<group> value, split on space, tab and newline as git
    fetch splits it; a three-level key's group is <subsection>.<key>, as git matches it. The
    defaults are (key, value) for each branch.<b>.remote, branch.<b>.pushRemote and
    remote.pushDefault: the remote git takes when a call names none."""
    includes, hooks, urls, names, groups, defaults, rewrites = [], [], [], [], [], [], []
    for section, subsection, key, value in config_entries(path):
        if section == "branch" and subsection and key in ("remote", "pushremote") and value:
            defaults.append((f"branch.{subsection}.{DEFAULT_KEYS[key]}", value))
        elif section == "remote" and not subsection and key == "pushdefault" and value:
            defaults.append(("remote.pushDefault", value))
        if section == "remotes":
            groups.append((f"{subsection}.{key}" if subsection else key,
                           [w for w in re.split("[ \t\n]", value) if w]))
        if section == "remote" and key in ("url", "pushurl") and value:
            urls.append(value)
            if key == "url":
                names.append(subsection)
        elif section == "url" and key in ("insteadof", "pushinsteadof"):  # an empty base too
            rewrites.append((f"url.{subsection}.{REWRITE_KEYS[key]}", subsection))
        if not value:
            continue
        if section in ("include", "includeif") and key == "path":
            v = expand(value, home)
            includes.append((os.path.join(base or os.path.dirname(path), v),
                             section == "includeif"))
        elif section == "core" and key == "hookspath":
            hooks.append(expand(value, home))
    return includes, hooks, urls, names, groups, defaults, rewrites


DEFAULT_KEYS = {"remote": "remote", "pushremote": "pushRemote"}
REWRITE_KEYS = {"insteadof": "insteadOf", "pushinsteadof": "pushInsteadOf"}


def local_url_path(url):
    """The path a local remote URL names, or None for a network one. Local is `file://` or no
    `<scheme>://` and not scp-like (`[user@]host:path`: a `:` before any `/`), as git tells
    them apart. An ext:: URL, which names a command for git to run, is refused."""
    if url.lower().startswith("ext::"):
        raise Refusal("rule1", url, f"the remote URL {url} is an ext:: URL, which names a command "
                      "for git to run outside the sandbox. Use a network URL instead.")
    if url.lower().startswith("file://"):
        path = url[len("file://"):]
        if not path.startswith("/"):  # git drops a host part: judge no guess at the rest
            raise Refusal("rule1", url, f"the remote URL {url} is a file:// URL with a host part; "
                          "give the repository as a plain path or a network URL.")
        if "%" in path:  # git %-decodes it, so a `%` could spell any path
            raise Refusal("rule1", url, f"the remote URL {url} holds a %-escape, which git "
                          "decodes before it reads the path; spell the path plainly.")
        return path
    if re.match(r"[A-Za-z][A-Za-z0-9+.-]*://", url):
        return None
    colon, slash = url.find(":"), url.find("/")
    if colon >= 0 and (slash < 0 or colon < slash):
        return None
    return url


def network_base(base):
    """Whether a url.<base>.insteadOf or pushInsteadOf base is a network URL with a host:
    `<scheme>://[user@]<host>...` with a scheme other than file, or scp-like `[user@]<host>:`.
    Anything else (an empty base, any file: one, an empty host, a local path) is not, and nor is
    `ext:`, which a rest starting `:` turns into an ext:: URL that runs a command."""
    if base.lower().startswith(("file:", "ext:")):
        return False
    m = re.match(r"[A-Za-z][A-Za-z0-9+.-]*://(?:[^/@]*@)?([^/:]*)", base)
    if m:
        return bool(m.group(1))
    return bool(re.match(r"(?:[^@/:]+@)?[^@/:]+:", base)) and local_url_path(base) is None


def check_rule1(m, env, cwd, project, arg=None, url=None, walk=True):
    """Rule 1 for the repo at cwd: the call's own cwd, or the path argument arg resolved to
    cwd (check_path_arguments), or the repo a local remote URL names (url: the URL as the
    config spells it). Only the call's own cwd has its remote URLs judged (check_remote_url),
    one level deep: a URL's repo doesn't have its own judged. walk False skips G-E's cwd half
    (check_below_top), for a call that runs no git in its cwd (handed_lane_addr). Returns
    (remotes, groups, defaults) for check_repository_word: the names of the remotes git surely
    reads (none from an includeIf file, whose condition the guard doesn't evaluate, or from a
    config.worktree git may not read), for each remote group (members from every file, the
    count of those from files git surely reads), and the default-remote keys (config_refs) from
    every file, or None with no repo. For the call's own cwd, each default naming no remote git
    surely reads is judged as a path, as a remote URL is."""
    repo = discover(cwd, env)
    proj = discover(project, {k: env[k] for k in ("GIT_CEILING_DIRECTORIES",) if k in env})
    kind = "url" if url is not None else "arg" if arg is not None else "cwd"
    what = {"url": f"the remote URL {url}", "arg": f"the path argument {arg}",
            "cwd": "the working directory"}[kind]
    if repo and (proj is None or repo[1] != proj[1]):
        fix = {"url": "Point the remote at a network URL or a path in the project's repository",
               "arg": "Name a path in the project's repository",
               "cwd": "Run it from the project's repository"}[kind]
        raise Refusal("rule1", repo[0],
                      f"{what} is in the repository with git dir {repo[0]}, not the project's. "
                      f"{fix}, or run it from a session launched in that repository.")
    if repo and not env.get("GIT_DIR") and not worktree_top(repo[2], proj):
        dotgit = os.path.join(repo[2], ".git")
        if os.path.lexists(dotgit):
            m.chain(dotgit, "rule1", lambda bad: Refusal(
                "rule1", bad, f"{what} is in a repository found through {dotgit}, which a "
                f"sandboxed session can write ({bad}), so it could point git at another "
                "repository after this check. Name the project's top or one of its lanes, or "
                "protect that dir.", protect=m))
    if walk:
        check_below_top(m, env, cwd, project, repo, what, kind)
    home = m.home
    trusted, files, unsure = [], [], set()
    if repo:
        gitdir, common, top = repo
        check_legacy_remotes(common)
        # Claude Code protects the session's own gitdir, so config.worktree is trusted only there.
        # Another worktree's is judged only when git reads it: the sandbox leaves an empty file
        # where it mounts over a missing protected one.
        trusted = [os.path.join(common, "config")]
        worktree_cfg = os.path.join(gitdir, "config.worktree")
        reads = reads_worktree_config(common)
        if gitdir == proj[0]:
            trusted.append(worktree_cfg)
        elif reads:
            files.append(worktree_cfg)
        if not reads:
            unsure.add(os.path.abspath(os.path.join(cwd, worktree_cfg)))
    files += config_files(env, home)
    seen, urls, remotes, groups, defaults, rewrites = set(), [], set(), {}, [], []
    queue = [(f, True, 0, True) for f in trusted] + [(f, False, 0, True) for f in files]
    hooks_base = repo[2] if repo else cwd
    while queue:
        path, is_trusted, depth, certain = queue.pop(0)
        # As the OS opens it: a lexical fold of `link/..` would judge another file. The key
        # it gives `seen` is canonical for `.`, `..` and repeated slashes, with no hop dropped.
        raw = os.path.join(cwd, path)
        path = m.opened(raw, "rule1", lambda bad, raw=raw: Refusal(
            "rule1", bad, f"git reads the config file {raw}, whose path goes through {bad}, "
            "which a sandboxed session can write.", protect=m))
        certain = certain and path not in unsure
        if path in seen or not os.path.lexists(path):
            continue
        seen.add(path)
        target = path
        if not is_trusted:
            target = m.chain(path, "rule1", lambda bad, path=path: Refusal(
                "rule1", bad, f"git reads the config file {path}, which a sandboxed session can "
                f"write ({bad}).", protect=m))
        if not os.path.isfile(target):
            continue  # judged above; only a regular file is parsed
        # A relative include is read from the dir of the path git opened, not the target's.
        includes, hooks, found, names, members, named, swaps = config_refs(
            target, home, os.path.dirname(path))
        defaults += named
        rewrites += swaps
        if depth < INCLUDE_DEPTH:
            queue += [(i, False, depth + 1, certain and not cond) for i, cond in includes]
        for h in hooks:
            check_hooks_dir(m, os.path.join(hooks_base, h))
        urls += found
        if certain:
            remotes.update(names)
        for group, words in members:
            entry = groups.setdefault(group, ([], [0]))
            entry[0].extend(words)
            entry[1][0] += len(words) if certain else 0
    if arg is None and url is None:
        for key, base in rewrites:
            if not network_base(base):
                raise Refusal("rule1", base, f"the config sets {key}: git rewrites a matching "
                              "remote URL to this base with the rest of the URL appended, and "
                              "a base that isn't a network URL with a host can name a path or "
                              "a program the guard can't judge from the base alone. Use a "
                              "network base (scheme://host/... or [user@]host:) instead.")
        for u in dict.fromkeys(urls):
            check_remote_url(m, env, u, hooks_base, cwd, project)
        for key, value in dict.fromkeys(defaults):
            if value not in remotes:  # git takes it as a path (G-E path half)
                check_remote_url(m, env, value, hooks_base, cwd, project,
                                 label=f"{key} ({value}, no configured remote)")
    return (remotes, {g: (words, n) for g, (words, [n]) in groups.items()},
            defaults if repo else None)


def config_files(env, home):
    """The system, XDG and global config files git reads, in git's order. A set but empty
    GIT_CONFIG_SYSTEM or GIT_CONFIG_GLOBAL names no file (git reads none there), and with
    GIT_CONFIG_GLOBAL set git reads no XDG file either."""
    files = []
    nosystem = env.get("GIT_CONFIG_NOSYSTEM")
    if not nosystem or nosystem.lower() in ("0", "false", "no", "off"):
        if "GIT_CONFIG_SYSTEM" not in env:
            files.append("/etc/gitconfig")
        elif env["GIT_CONFIG_SYSTEM"]:
            files.append(env["GIT_CONFIG_SYSTEM"])
    if "GIT_CONFIG_GLOBAL" not in env:
        xdg = env.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")
        files += [os.path.join(xdg, "git", "config"), os.path.join(home, ".gitconfig")]
    elif env["GIT_CONFIG_GLOBAL"]:
        files.append(expand(env["GIT_CONFIG_GLOBAL"], home))
    return files


def reads_worktree_config(common):
    """Whether git reads a worktree's config.worktree: extensions.worktreeConfig is on in the
    common config itself (its repository format: no includes)."""
    local = os.path.join(common, "config")
    ext = [v for s, sub, k, v in (config_entries(local) if os.path.isfile(local) else [])
           if s == "extensions" and not sub and k == "worktreeconfig"]
    return bool(ext) and ext[-1].lower() not in GIT_FALSE


def check_remote_url(m, env, url, top, cwd, project, label=None):
    """G-D: a local remote URL (local_url_path) names a repo git runs the server side of outside
    the sandbox. A relative one is resolved from both the repo top and the cwd. Each is judged
    as a repository word is (check_server_repo): what exists along its symlink chain and as
    rule 1 judges the cwd, a missing path git tries first by whether a session could create
    it."""
    path = local_url_path(url)
    if path is None:
        return
    path = os.path.expanduser(path) if path.startswith("~") else path
    label = label or f"the remote URL {url}"
    for base in dict.fromkeys((top,) if os.path.isabs(path) else (top, cwd)):
        full = os.path.join(base, path).rstrip("/") or "/"
        check_server_repo(m, env, base, path, project, url, url=url, link=lambda bad: Refusal(
            "rule1", bad, f"{label} goes through {bad}, which a sandboxed session "
            "can rewrite to point git at another repository after this check. Point the remote "
            "at a network URL or a real path in a dir no session can write, or protect that dir.",
            protect=m), missing=lambda tried, bad, full=full: Refusal(
            "rule1", bad, f"{label} names {full}, {server_paths(full)}; {tried} is "
            f"missing and a sandboxed session could create it ({bad}), so git would run a repo "
            "it planted. Point the remote at a network URL or a path in the project's "
            "repository, or protect that dir.", protect=m))


def check_legacy_remotes(common):
    """G-C: git reads a remote it finds in no config from <common>/remotes/<name> or
    <common>/branches/<name>. Those dirs sit in the main git dir, which a sandboxed session can
    write, and any call that resolves a remote reads them (the default remote, gh's own git), so
    any entry there refuses. An empty dir passes (git init makes branches/)."""
    for kind in ("remotes", "branches"):
        d = os.path.join(common, kind)
        try:
            names = sorted(os.listdir(d))
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError as e:
            raise Refusal("rule1", d, f"could not read {d} ({type(e).__name__}), where git finds "
                          "legacy remotes; refusing an excluded command.")
        if names:
            entry = os.path.join(d, names[0])
            raise Refusal("rule1", entry, f"{entry} defines a legacy remote, read from the git "
                          "dir a sandboxed session can write, outside the config the guard "
                          "judges. Define the remote in the config instead (`git remote add "
                          f"<name> <url>`), then remove each entry in {d}.")


# --- G-B: submodule recursion ------------------------------------------------------------------

# git fetch (and pull, through it) reads both keys into one setting, so the later one wins.
RECURSE_KEYS = {"fetch.recursesubmodules", "submodule.recurse"}
# git push reads these two the same way (probed with git 2.43: SubmoduleRecursionMatchesGit),
# unset is off, and check, on-demand and only all run git in each submodule.
PUSH_KEYS = {"push.recursesubmodules", "submodule.recurse"}
GIT_FALSE = {"false", "no", "off", "0", ""}
RECURSE_FIX = ("Run `git config --global fetch.recurseSubmodules false` (dotclaude's ./setup.sh "
               "sets it)")
PUSH_FIX = ("Unset push.recurseSubmodules and submodule.recurse, or set the one git reads last "
            "false (`git config --global push.recurseSubmodules false` when the global config "
            "sets it)")
# gh forms that run git fetch, pull or push inside (gh 2.89): (first, second word) -> (the rule
# that judges it, what git runs). gh pr checkout runs git checkout after its fetch, and checkout
# honours submodule.recurse, so it takes the pull rule.
GH_GIT_FORMS = {("pr", "checkout"): ("pull", "git fetch and git checkout"),
                ("pr", "merge"): ("pull", "git pull"), ("issue", "develop"): ("pull", "git pull"),
                ("pr", "create"): ("push", "git push")}
# gh 2.89's built-in aliases of those forms (`Aliases:` in pkg/cmd/pr and pkg/cmd/issue).
GH_ALIASES = {("pr", "co"): ("pr", "checkout"), ("pr", "new"): ("pr", "create")}
# The groups those forms sit in: a flag before the subcommand there is refused (check_recursion).
GH_GROUPS = {form[0] for form in (*GH_GIT_FORMS, *GH_ALIASES)}
# The values Go's strconv.ParseBool reads as false, as gh's flag parser takes `--flag=v`. Only
# `--recurse-submodules=<one of these>` leaves gh pr checkout's submodule update off; any other
# value is true or an error.
GO_FALSE = {"false", "0", "f", "F", "FALSE", "False"}
# Variables that move where git takes config (the common dir) or objects from (check_env_config).
GIT_LOCATION_VARS = ("GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES")


def env_config_pairs(env):
    """(key, value, source) for each config entry GIT_CONFIG_COUNT and GIT_CONFIG_PARAMETERS set,
    in git's order; refuses what the guard can't read."""
    count = env.get("GIT_CONFIG_COUNT")
    pairs = []
    if count:
        if not re.fullmatch(r"[0-9]+", count):
            raise Refusal("rule1", "GIT_CONFIG_COUNT", f"GIT_CONFIG_COUNT is {count!r}, which the "
                          "guard can't read. Unset it for excluded commands.")
        for i in range(int(count)):
            if f"GIT_CONFIG_KEY_{i}" not in env:
                raise Refusal("rule1", "GIT_CONFIG_COUNT", f"GIT_CONFIG_KEY_{i} is unset under "
                              "GIT_CONFIG_COUNT. Unset GIT_CONFIG_COUNT for excluded commands.")
            pairs.append((env[f"GIT_CONFIG_KEY_{i}"], env.get(f"GIT_CONFIG_VALUE_{i}", ""),
                          "GIT_CONFIG_COUNT"))
    params = env.get("GIT_CONFIG_PARAMETERS")
    if params:
        try:
            words = shlex.split(params)
        except ValueError:
            raise Refusal("rule1", "GIT_CONFIG_PARAMETERS", "the guard can't read "
                          "GIT_CONFIG_PARAMETERS. Unset it for excluded commands.")
        for w in words:
            key, eq, value = w.partition("=")
            pairs.append((key, value if eq else "true", "GIT_CONFIG_PARAMETERS"))
    return pairs


def check_env_config(env):
    """Rule 1 judges config files, and from the environment only the recursion keys: any other
    key GIT_CONFIG_COUNT or GIT_CONFIG_PARAMETERS sets (a remote URL, an insteadOf, a branch's
    remote, an include) would reach every git the call runs unjudged, so it refuses. So does
    any of GIT_LOCATION_VARS set, even empty: each moves where git takes config or objects
    from, which rule 1 doesn't model."""
    for var in GIT_LOCATION_VARS:
        if var in env:
            raise Refusal("rule1", var, f"{var} is set, which moves where git takes its config "
                          "or objects from, and the guard doesn't judge that; unset it for "
                          "excluded commands.")
    for key, _, source in env_config_pairs(env):
        section, _, rest = key.partition(".")
        sub, _, name = rest.rpartition(".")
        if sub or f"{section}.{name}".lower() not in RECURSE_KEYS | PUSH_KEYS:
            raise Refusal("rule1", source, f"{source} sets the git config key {key!r}, which the "
                          "guard doesn't judge from the environment. Unset it for excluded "
                          "commands, or set the key in a config file.")


def config_occurrences(env, repo, home):
    """(key, value, certain, source) for each fetch.recurseSubmodules, push.recurseSubmodules
    and submodule.recurse git reads (source: the file, or the variable that sets it), in git's
    order: system, XDG, global, the repo's config, its config.worktree, each include
    in place, then GIT_CONFIG_COUNT's keys and GIT_CONFIG_PARAMETERS. A value from an includeIf
    (whose condition the guard doesn't evaluate), or a config.worktree git may not read, is not
    certain."""
    files = [(f, True) for f in config_files(env, home)]
    if repo:
        gitdir, common, _ = repo
        files += [(os.path.join(common, "config"), True),
                  (os.path.join(gitdir, "config.worktree"), reads_worktree_config(common))]
    out = []
    for path, certain in files:
        out += file_occurrences(path, certain, home, 0)
    pairs = env_config_pairs(env)
    for key, value, source in pairs:
        section, _, rest = key.partition(".")
        sub, _, name = rest.rpartition(".")
        if section.lower() in ("include", "includeif") and name.lower() == "path":
            if os.path.isabs(value):  # git refuses a relative one from the command line
                out += file_occurrences(value, section.lower() == "include" and not sub, home, 1)
        elif not sub and f"{section}.{name}".lower() in RECURSE_KEYS | PUSH_KEYS:
            out.append((f"{section}.{name}".lower(), value, True, source))
    return out


def file_occurrences(path, certain, home, depth):
    """config_occurrences for one file, its includes read in place."""
    if depth > INCLUDE_DEPTH or not os.path.isfile(path):
        return []
    out = []
    for section, sub, key, value in config_entries(path):
        if section in ("include", "includeif") and key == "path":
            if value:
                target = os.path.join(os.path.dirname(path), expand(value, home))
                out += file_occurrences(target, certain and section == "include" and not sub,
                                        home, depth + 1)
        elif not sub and f"{section}.{key}" in RECURSE_KEYS | PUSH_KEYS:
            out.append((f"{section}.{key}", value, certain, path))
    return out


KEY_NAMES = {"fetch.recursesubmodules": "fetch.recurseSubmodules",
             "push.recursesubmodules": "push.recurseSubmodules",
             "submodule.recurse": "submodule.recurse"}


def recursion_verdict(occurrences, keys, unset):
    """(key, why) for what turns recursion on, or None when the last of `keys` git reads is
    surely a git false value (`unset` when none is set). A value that is not certain can only
    turn it on. key is the one to switch off; why names the value and file that turn it on (or
    that none is set), and each later switch-off from a file git may not read, which doesn't
    count."""
    off, on_at, ignored = unset, None, []
    for key, value, certain, source in occurrences:
        if key not in keys:
            continue
        false = value.lower() in GIT_FALSE
        if certain:
            off, on_at, ignored = false, None if false else (key, value, source), []
        elif false:
            ignored.append((key, source))
        else:
            off, on_at, ignored = False, (key, value, source), []
    if off:
        return None
    names = " or ".join(KEY_NAMES[k] for k in sorted(keys))
    if on_at:
        key, why = on_at[0], f"{KEY_NAMES[on_at[0]]}={on_at[1]} in {on_at[2]}"
    else:
        key = sorted(keys)[0]
        why = f"none of {names} is set, and git then recurses into changed submodules"
    for k, source in ignored:
        why += (f"; {KEY_NAMES[k]}=false in {source} doesn't count: git may not read that file "
                "(an includeIf, whose condition the guard doesn't evaluate, or a config.worktree "
                "without extensions.worktreeConfig)")
    return KEY_NAMES[key], why


def recursion_on(env, repo, home, sub="fetch"):
    """What turns submodule recursion on for a git fetch, pull or push (sub) from `repo`, as
    recursion_verdict's (key, why) pairs: [] when the effective config surely has it off. pull also updates each submodule after its
    merge when submodule.recurse alone is on. push reads PUSH_KEYS alone, unset counting off."""
    occ = config_occurrences(env, repo, home)
    if sub == "push":
        verdicts = [recursion_verdict(occ, PUSH_KEYS, unset=True)]
    else:
        verdicts = [recursion_verdict(occ, RECURSE_KEYS, unset=False)]
        if sub == "pull":
            verdicts.append(recursion_verdict(occ, {"submodule.recurse"}, unset=True))
    return [v for v in verdicts if v]


def git_writer(words):
    """(sub, name, what git runs) for a call that runs git fetch, pull or push in the cwd's repo:
    git's own (an option before the subcommand refuses in check_path_arguments), or a gh form of
    GH_GIT_FORMS, sub naming the rule that judges it; None for any other call. A gh call with a
    flag before its first word, or before the subcommand of a GH_GROUPS group, other than -R or
    --repo's spellings, refuses: cobra takes an unknown flag's next word as its value."""
    head = os.path.basename(words[0])
    if head == "git" and words[1:2] in (["fetch"], ["pull"], ["push"]):
        return words[1], f"git {words[1]}", f"git {words[1]}"
    if head != "gh":
        return None
    positional, skip = [], False
    for w in words[1:]:
        if skip:
            skip = False
        elif w in ("-R", "--repo"):
            skip = True
        elif not w.startswith("-"):
            positional.append(w)
        elif (len(positional) < 2 and not re.match(r"-R.|--repo=", w)
              and (not positional or positional[0] in GH_GROUPS)):
            # cobra takes an unknown flag's next word as its value, so a flag here could make gh
            # run another form than the positionals read.
            raise Refusal("rule1", w, f"`{' '.join(words)}` puts {w!r} before its gh "
                          "subcommand, where gh may take the next word as its value and run "
                          "another form than the guard reads. Put flags after the subcommand "
                          "(only -R or --repo may come before it).")
    form = GH_ALIASES.get(tuple(positional[:2]), tuple(positional[:2]))
    sub, runs = GH_GIT_FORMS.get(form, (None, None))
    return (sub, f"gh {' '.join(form)}", runs) if sub else None


def check_recursion(m, env, cwd, words):
    """G-B for one call: git fetch, pull or push, or a gh form that runs one (git_writer),
    recurses into each submodule's own git dir, which a sandboxed session can write. Refuse when
    the git call's last recursion flag turns it on (recursion_cli, any prefix git takes), and
    pass when it turns it off; with no flag, refuse unless the effective config has recursion
    off. Args git_argv can't read refuse."""
    found = git_writer(words)
    if found is None:
        return
    sub, name, runs = found
    if name.startswith("git "):
        flag = recursion_cli(git_argv(sub, words[2:])[0])
        if flag == "on":
            raise Refusal("rule1", sub, f"`{name}` turns submodule recursion on on the command "
                          "line, which runs git in each submodule's own git dir, where a "
                          "sandboxed session can write. Run it without submodule recursion.")
        if flag == "off":
            return
        fix = (f"{PUSH_FIX if sub == 'push' else RECURSE_FIX}, or add `--no-recurse-submodules` "
               f"right after `{sub}`"
               + (" (that also skips the submodule update)" if sub == "pull" else ""))
    else:
        recurse = [w for w in words if w.startswith("--recurse-submodules")
                   and w.partition("=")[2] not in GO_FALSE]
        if name == "gh pr checkout" and recurse:
            raise Refusal("rule1", recurse[0], f"`gh pr checkout {recurse[0]}` updates each "
                          "submodule, running git in its own git dir, which a sandboxed session "
                          "can write. Run it without --recurse-submodules.")
        fix = f"{PUSH_FIX if sub == 'push' else RECURSE_FIX}; gh passes git no flag to turn it off"
    on = recursion_on(env, discover(cwd, env), m.home, sub)
    if on:
        keys = [k for k, _ in on]
        raise Refusal("rule1", keys[0], f"`{name}` runs {runs} with submodule recursion on in "
                      f"the effective git config ({'; and '.join(w for _, w in on)}), which runs "
                      "git in each submodule's own git dir, where a sandboxed session can write. "
                      + fix + (". For pull, also set submodule.recurse false"
                               if sub == "pull" and "submodule.recurse" in keys else "") + ".")


# lanelib.py, beside the lane CLI: found from this file's real path, never from the cwd.
LANELIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "skills",
                       "lanes", "scripts", "lanelib.py")
_lanelib = None


def lanelib():
    """skills/lanes/scripts/lanelib.py, loaded by its file alone (LANELIB): the guard runs
    `python3 -I`, and no dir joins sys.path, so nothing in the cwd or beside lanelib shadows a
    module. Loaded once, on the first call that needs it."""
    global _lanelib
    if _lanelib is None:
        spec = importlib.util.spec_from_file_location("_excluded_guard_lanelib", LANELIB)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod
        spec.loader.exec_module(mod)
        _lanelib = mod
    return _lanelib


def check_tamper(env, cwd, words):
    """DA15/DA16, LR3, LR4, LR5 for one call: in a lanes repo every lane's sandboxed Bash can
    write the shared git common dir, and a git fetch, pull or push run outside the sandbox (or a
    gh form running one: git_writer) writes there, following what was planted (a FETCH_HEAD or
    reflog symlink, a worktrees/ link gc prunes through) or serving other content (a replace
    ref). No git setting turns FETCH_HEAD writes off, so such a call is refused while
    lanelib.repo_tamper reports anything, naming each finding (masked there). The repo is the
    one rule 1 judged at the cwd (discover). A plain repo is left alone; any error checking
    refuses."""
    found = git_writer(words)
    repo = discover(cwd, env) if found else None
    if repo is None:
        return
    name = found[1]
    try:
        lib = lanelib()
        lanes = lib.Repo(repo[2], repo[1])
        reasons = lib.repo_tamper(lanes) if lanes.has_lanes else []
    except Exception as e:
        raise Refusal("tamper", repo[1], f"`{name}` writes into the git dir {repo[1]}, and the "
                      "guard couldn't check it for what a lane may have planted (DA15/DA16, LR3, "
                      f"LR4, LR5): {type(e).__name__}: {e}. Refusing until the check runs.")
    if reasons:
        raise Refusal("tamper", repo[1], f"`{name}` writes into the git dir {repo[1]}, which "
                      "every lane's sandboxed Bash can write, and it holds what a lane may have "
                      "planted (DA15/DA16, LR3, LR4, LR5): " + "; ".join(reasons) + ". git would "
                      "follow it outside the sandbox. git fetch, pull and push, and the gh forms "
                      "that run them, stay refused here until someone finds out who planted it "
                      "and removes it (`lane ls` lists the same findings).")


def check_hooks_dir(m, hdir):
    def refuse(bad):
        return Refusal("rule1", bad, f"core.hooksPath points at {hdir}, which a sandboxed "
                       f"session can write ({bad}); a repo's install step (husky and similar) "
                       "often sets it.", protect=m)
    if not os.path.lexists(hdir):
        bad = m.exposed(hdir)
        if bad:
            raise refuse(bad)
        return
    target = m.chain(hdir, "rule1", refuse)
    if os.path.isdir(target):
        for name in sorted(os.listdir(target)):
            m.chain(os.path.join(target, name), "rule1", refuse)


# --- Rule 2: PATH ------------------------------------------------------------------------------

def path_refusal(head, path, m):
    return Refusal("rule2", path, f"`{head}` resolves through {path}, which a sandboxed session "
                   "can write. Drop it from PATH, or protect it.", protect=m)


def which(m, head, path_var, label, depth):
    """Find `head` on PATH. Every entry must be protected, not only those searched before it:
    the head's children (git, gh, tmux, the tools claude spawns) search the same PATH."""
    found = None
    for entry in path_var.split(":"):
        if not entry or not os.path.isabs(entry):
            raise Refusal("rule2", entry or "(empty)",
                          f"PATH holds {entry or 'an empty entry'!r}, which searches the working "
                          f"directory for `{label}`. Drop it from PATH.")
        if os.path.lexists(entry):
            m.chain(entry, "rule2", lambda bad: path_refusal(label, bad, m))
        else:
            bad = m.exposed(entry)
            if bad:
                raise path_refusal(label, bad, m)
        cand = os.path.join(entry, head)
        if found is None and os.path.isfile(cand) and os.access(cand, os.X_OK):
            found = cand
    if found:
        check_file(m, found, path_var, label, depth)


def check_file(m, path, path_var, label, depth):
    if depth > SHEBANG_DEPTH:
        raise Refusal("rule2", path, f"`{label}` runs through more than {SHEBANG_DEPTH} "
                      "interpreters; could not verify it.")
    p = m.chain(path, "rule2", lambda bad: path_refusal(label, bad, m))
    try:
        # Never waiting on a FIFO: judging on past a refusal reaches files in writable dirs.
        fd = os.open(p, os.O_RDONLY | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                return  # no regular file: it can't run as a script
            line = f.readline(512)
    except OSError:
        return  # unreadable: it can't run as a script
    if not line.startswith(b"#!"):
        return
    words = line[2:].decode(errors="replace").split()
    if not words:
        return
    interp, args = words[0], words[1:]
    check_file(m, interp, path_var, label, depth + 1)
    if os.path.basename(interp) == "env":
        rest = []
        for a in args:
            rest += a.split() if a.startswith("-S") else [a]
        prog = next((a for a in rest if not a.startswith("-") and "=" not in a), None)
        if prog:
            if "/" in prog:
                check_file(m, prog, path_var, label, depth + 1)
            else:
                which(m, prog, path_var, label, depth + 1)


def check_rule2(m, head, path_var):
    if "/" in head:
        p = os.path.join(m.cwd, head)
        if os.path.lexists(p):
            check_file(m, p, path_var, head, 0)
        else:
            bad = m.exposed(p)
            if bad:
                raise path_refusal(head, bad, m)
    else:
        which(m, head, path_var, head, 0)


# --- Rule 3 and the verdict --------------------------------------------------------------------

def check_rule3(head, cwd, project):
    if os.path.basename(head) in PROJECT_HEADS and \
            os.path.realpath(cwd) != os.path.realpath(project):
        raise Refusal("rule3", cwd, f"`{os.path.basename(head)}` reads the working directory's "
                      f"project config, and {cwd} is not the project root. Run claude/codex from "
                      "the project root.")


def judge(heads, cwd, env, settings, command=""):
    project = env.get("CLAUDE_PROJECT_DIR")
    if not project:
        raise Refusal("project", "(unset)", "CLAUDE_PROJECT_DIR is unset, so the guard can't tell "
                      "the project's repository; refusing an excluded command.")
    check_env_config(env)
    m = Machine(env, settings, cwd)
    remotes, groups, defaults = check_rule1(m, env, cwd, project,
                                            walk=not handed_lane_addr(command))
    check_calls(m, env, cwd, project, command, remotes, groups, defaults)
    for head in heads:
        check_rule2(m, head, env.get("PATH", ""))
        check_rule3(head, cwd, project)


# --- Every refusal ----------------------------------------------------------------------------------

def all_refusals(check, m, entries=None):
    """Every refusal `check(m)` gives in turn, so one run lists every rule: after each, judge on
    as if its fix were in place (its dir added to m.deny, or its empty or relative entry dropped
    from `entries`, the PATH list `check` reads) until the check passes or a refusal can't be
    cleared. Returns (refusals, the error that stopped it or None)."""
    found = []
    while True:
        try:
            check(m)
            return found, None
        except Refusal as r:
            found.append(r)
            bad = "" if r.path == "(empty)" else r.path
            if r.fix_dir and r.fix_dir not in m.deny:
                m.protect(r.fix_dir)
            elif entries is not None and bad in entries and not os.path.isabs(bad):
                entries.remove(bad)
            else:
                return found, None
        except Exception as e:
            return found, e


def project_refusals(env, cwd, project=None):
    """What rule 1 refuses for an excluded call from `cwd` in a session rooted at `project` (by
    default `cwd` itself: a lane's own session), every one: (refusals, error or None)."""
    project = project or cwd
    env = dict(env, CLAUDE_PROJECT_DIR=project)
    settings, _ = load_settings(env)
    return all_refusals(lambda m: check_rule1(m, env, cwd, project),
                        Machine(env, settings, cwd))


def path_refusals(m, heads, path_var):
    """What rule 2 refuses for each head on the full PATH, as the hook runs it, every one:
    (refusals, errors). One Machine for all heads, so a dir is listed once."""
    found, errors, entries = [], [], path_var.split(":")
    for head in heads:
        refusals, error = all_refusals(lambda m, head=head: check_rule2(m, head, ":".join(entries)),
                                       m, entries)
        # One that can't be cleared stops every head at the same place: list it once.
        found += [r for r in refusals if (r.rule, r.path) not in {(f.rule, f.path) for f in found}]
        if error:
            errors.append(error)
    return found, errors


def excluded_heads(settings):
    return sorted({first_word(normalize(p)) for p in settings["excludedCommands"]} - {""})


# An Edit rule's path, read looser than EDIT_RULE: its glob tail is cut back to a whole dir,
# since a rule over a removed dir names nothing whatever its form.
EDIT_ANY = re.compile(r"Edit\((//|~/)([^)]*)\)")


def rules_naming(path, env):
    """(settings file, rule) for each Edit deny rule inside `path` in the machine overlay
    (~/.claude/settings.machine.json, which dotclaude's setup.sh merges into settings.json),
    the user's settings.json and the managed files, in that order. `lane done` prints them for
    a closed lane's worktree: the guard reads no glob, so a lane's dir gets a rule of its own
    (a relative core.hooksPath), and closing the lane leaves that rule naming nothing. A file
    that can't be read is skipped."""
    home = env.get("HOME") or os.path.expanduser("~")
    managed = env.get(MANAGED_ENV) or MANAGED_DIR
    files = [os.path.join(home, ".claude", "settings.machine.json"),
             os.path.join(home, ".claude", "settings.json"),
             os.path.join(managed, "managed-settings.json")]
    files += sorted(glob.glob(os.path.join(managed, "managed-settings.d", "*.json")))
    targets = {os.path.abspath(path), os.path.realpath(path)}
    out = []
    for f in files:
        try:
            with open(f) as fh:
                text = fh.read()
            data = json.loads(text) if text.strip() else {}
        except (OSError, ValueError, RecursionError):   # json recurses on nesting
            continue
        perms = data.get("permissions") if isinstance(data, dict) else None
        deny = perms.get("deny") if isinstance(perms, dict) else None
        for rule in deny if isinstance(deny, list) else []:
            m = EDIT_ANY.fullmatch(rule) if isinstance(rule, str) else None
            if not m:
                continue
            # The literal dirs before the first glob. A glob mid-name (`lanes/x*/**`) widens to
            # its parent dir, which covers sibling lanes too, so such a rule never reads as inside.
            rest = m.group(2)
            g = re.search(r"[*?\[]", rest)
            literal = rest[:rest.rfind("/", 0, g.start()) + 1] if g else rest
            d = os.path.normpath(("/" if m.group(1) == "//" else home.rstrip("/") + "/")
                                 + literal)
            if any(under(p, t) for p in (d, os.path.realpath(d)) for t in targets):
                out.append((f, rule))
    return out


# --- Scan ----------------------------------------------------------------------------------------

SCAN_DEPTH = 4
SYSTEM_GITS = ("/usr/bin/git", "/usr/local/bin/git", "/opt/homebrew/bin/git")


def repos_under(root, depth=SCAN_DEPTH):
    """Dirs holding a .git entry, `root` and `depth` levels below it. Hidden dirs, node_modules
    and symlinks are not walked: no session is rooted there, and a link can loop."""
    found = []

    def walk(d, left):
        if os.path.lexists(os.path.join(d, ".git")):
            found.append(d)
        if left == 0:
            return
        try:
            names = sorted(os.listdir(d))
        except OSError:
            return
        for name in names:
            p = os.path.join(d, name)
            if name.startswith(".") or name == "node_modules" or os.path.islink(p) \
                    or not os.path.isdir(p):
                continue
            walk(p, left - 1)

    walk(os.path.abspath(root), depth)
    return found


def scan(roots, env):
    """What judge() would refuse for an excluded call from each repo's root: rule 2 once per
    excluded head, rule 1 per repo. Only machine-wide settings load, as for any project.
    One run lists what the next would, so a single paste clears PATH. Returns
    [(where, Refusal)], [(where, error)] for what it couldn't check, and the settings errors."""
    env = {k: v for k, v in env.items() if k != "CLAUDE_PROJECT_DIR"}
    settings, errors = load_settings(env)
    heads = excluded_heads(settings)
    found, unchecked = [], []
    cwd = env.get("HOME") or os.getcwd()
    m = Machine(env, settings, cwd)
    # Each entry on its own names every writable one.
    path_var = env.get("PATH", "")
    for p in path_var.split(":"):
        for head in heads:
            try:
                check_rule2(m, head, p)
            except Refusal as r:
                found.append(("PATH", r))
            except Exception as e:
                unchecked.append((p or "(empty PATH entry)", e))
    # The full PATH, as the hook runs it, catches an interpreter one entry's head resolves
    # through another.
    refusals, path_errors = path_refusals(Machine(env, settings, cwd), heads, path_var)
    found += [("PATH", r) for r in refusals]
    unchecked += [("PATH", e) for e in path_errors]
    for root in roots:
        for repo in repos_under(root):
            refusals, error = all_refusals(lambda m, repo=repo: check_rule1(m, env, repo, repo),
                                           Machine(env, settings, repo))
            found += [(repo, r) for r in refusals]
            if error:
                unchecked.append((repo, error))
    return found, unchecked, errors


def git_read(cwd, *args):
    """A git command that reads objects only. The scan runs outside the sandbox in repos whose
    config it hasn't judged, so it runs no command a config can attach a program to (status
    runs fsmonitor and filters, diff runs drivers), and skips the global and system config."""
    # A system git only: PATH's may be one the scan just found writable. No transport, so a
    # partial clone can't fetch a missing object through a program its config names.
    git = next((g for g in SYSTEM_GITS if os.path.isfile(g)), None)
    if not git:
        return None
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_OPTIONAL_LOCKS="0",
               GIT_ALLOW_PROTOCOL="none", GIT_NO_LAZY_FETCH="1")
    try:
        p = subprocess.run([git, "--no-pager", *args], cwd=cwd, env=env, capture_output=True,
                           text=True, errors="surrogateescape", timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout if p.returncode == 0 else None


def evidence(path, limit=12):
    """What `path` holds now, newest first, so its rule follows a look rather than a stamp: each
    entry's mtime and, inside a repo, whether it matches HEAD."""
    if not os.path.lexists(path):
        return ["    (missing: nothing there yet)"]
    d = path if os.path.isdir(path) else os.path.dirname(path)
    names = sorted(os.listdir(d)) if d == path else [os.path.basename(path)]
    top = (git_read(d, "rev-parse", "--show-toplevel") or "").strip()
    head = {}
    if top:
        for entry in (git_read(top, "ls-tree", "-r", "-z", "HEAD", "--",
                               os.path.relpath(d, top)) or "").split("\0"):
            meta, _, name = entry.partition("\t")
            if name:
                head[os.path.join(top, name)] = meta.split()[-1]
    rows = []
    for name in names:
        p = os.path.join(d, name)
        try:
            st = os.lstat(p)
        except OSError:
            continue
        state = ""
        if top and not stat.S_ISDIR(st.st_mode):  # ls-tree -r lists blobs, not dirs
            oid = head.get(p)
            if oid is None:
                state = "  not in HEAD"
            elif stat.S_ISREG(st.st_mode):
                with open(p, "rb") as f:
                    data = f.read()
                blob = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
                state = "  same as HEAD" if blob == oid else "  differs from HEAD"
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))
        kind = "/" if stat.S_ISDIR(st.st_mode) else "@" if stat.S_ISLNK(st.st_mode) else ""
        rows.append((st.st_mtime, f"    {when}  {name}{kind}{state}"))
    rows.sort(reverse=True)
    lines = [r for _, r in rows[:limit]]
    if len(rows) > limit:
        lines.append(f"    ... and {len(rows) - limit} older")
    return lines or ["    (empty)"]


def run_scan(roots):
    """Print each refusal once per path with what the path holds now, then settings.machine.json
    with the Edit deny rules that would clear them. Exits 1 when anything would be refused."""
    home = os.path.expanduser("~")
    found, unchecked, errors = scan(roots or [home], os.environ)
    for e in errors:
        print(f"settings not read: {e}")
    for line in dict.fromkeys(f"{w}: could not check ({type(e).__name__}: {e})"
                              for w, e in unchecked):
        print(line)
    first = {}
    for where, r in found:
        first.setdefault(r.path, (where, r))
    rules = []
    for where, r in first.values():
        print(f"{where}: excluded-guard ({r.rule}): {r.reason}")
        if r.fix:
            print(f"  {r.fix_dir} holds, before you protect it:")
            try:
                print("\n".join(evidence(r.fix_dir)))
            except Exception as e:
                print(f"    (could not read it: {type(e).__name__}: {e})")
            if r.fix not in rules:
                rules.append(r.fix)
    if rules:
        print_paste(os.path.join(home, ".claude", "settings.machine.json"), rules)
    if not (first or unchecked or errors):
        return 0
    print(f"Then {RERUN}.")  # last, where setup.sh's warning points
    return 1


def print_paste(machine, rules):
    """Print machine with the rules added to its permissions.deny, ready to paste; or, when it
    can't be read or has no usable deny list, the rules to add by hand."""
    try:
        with open(machine) as f:
            text = f.read()
        data = json.loads(text) if text.strip() else {}
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError, RecursionError) as e:   # json recurses on nesting
        print(f"{machine} not read ({type(e).__name__}); add these to its permissions.deny:")
        print("\n".join(f"  {json.dumps(r)}," for r in rules))
        return
    perms = data.setdefault("permissions", {}) if isinstance(data, dict) else None
    deny = perms.setdefault("deny", []) if isinstance(perms, dict) else None
    if not isinstance(deny, list):
        print(f"{machine} has no usable permissions.deny; add these to it:")
        print("\n".join(f"  {json.dumps(r)}," for r in rules))
        return
    deny += [r for r in rules if r not in deny]
    print(f"After a look at each dir above, {machine} with the rules added:")
    print(json.dumps(data, indent=2))


# --- SessionStart check (hooks/excluded-check.sh) ----------------------------------------------

SESSION_STATE = "excluded-check.json"
MACHINE_KEY = "machine"
MACHINE_KEYS = 8  # PATH keys kept: a PATH a tab started with, or that PATH and a project


def finding(r):
    return f"{r.path}: add {r.fix}" if r.fix else r.reason


def session_findings(env, project):
    """{key: [line]}: what the live guard would refuse an excluded call from the project's root
    (rule 3 aside: only a call's cwd decides it). PATH judged with the machine-wide settings
    alone is what every session shares: keyed MACHINE_KEY plus the PATH's hash, it shows once
    across projects and lanes, and a tab with another PATH gets its own key. What the project's
    own settings add to that (heads, write roots) and its git config are keyed by the project's
    path: its repo names its own includes and hooks dir, and each worktree has its own."""
    shared_env = {k: v for k, v in env.items() if k != "CLAUDE_PROJECT_DIR"}
    env = dict(env, CLAUDE_PROJECT_DIR=project)
    path_var = env.get("PATH", "")
    shared, unread = load_settings(shared_env)
    settings, _ = load_settings(env)

    def path_lines(s):
        refusals, errors = path_refusals(Machine(env, s, project), excluded_heads(s), path_var)
        return [finding(r) for r in refusals] + [
            f"PATH: could not check ({type(e).__name__}: {e})" for e in errors]

    # An unread project file only widens what the guard judges. An unread user or managed file
    # also takes its deny rules with it, so the guard may refuse what they would clear.
    machine = [f"settings not read: {e}: the guard misses its rules and patterns" for e in unread]
    machine += path_lines(shared)
    key = f"{MACHINE_KEY}:{hashlib.sha256(path_var.encode()).hexdigest()[:16]}"
    out = {key: machine}
    if any(settings[k] != shared[k] for k in ("excludedCommands", "allowWrite")):
        # PATH too decides these, so they go under this PATH's key for this project.
        out[f"{key}:{project}"] = [line for line in path_lines(settings) if line not in machine]
    refusals, error = all_refusals(lambda m: check_rule1(m, env, project, project),
                                   Machine(env, settings, project))
    mine = [finding(r) for r in refusals]
    if error:
        mine.append(f"its git config: could not check ({type(error).__name__}: {error})")
    out[project] = mine
    return out


def unseen(findings):
    """The findings whose key changed since the last start that showed them, and store the new
    ones. A key going to none is dropped, never shown. State that can't be read counts as none
    seen and one that can't be written is logged: a finding then shows at every start rather
    than never."""
    d = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"),
                     "dotclaude")
    path = os.path.join(d, SESSION_STATE)
    # Starts that race (a tmux restore resumes every tab) take turns, so one shows a finding.
    with state_lock(path + ".lock"):
        try:
            with regular(path, os.O_RDONLY) as f:
                seen = json.load(f)
            if not isinstance(seen, dict):
                seen = {}
        except FileNotFoundError:
            seen = {}
        except (OSError, ValueError, RecursionError) as e:   # json recurses on nesting
            log(f"excluded-check state not read ({type(e).__name__}: {e})")
            seen = {}
        out = {}
        for key, lines in findings.items():
            digest = hashlib.sha256(json.dumps(sorted(lines)).encode()).hexdigest()
            if lines and seen.get(key) != digest:
                out[key] = lines
            seen.pop(key, None)
            if lines:  # none and no key read the same, and an empty key would take a slot
                seen[key] = digest  # last, so the newest keys stay
        # A closed lane's key goes with its dir and a PATH key past the newest few with its
        # tab, so the file stays small.
        paths = [k for k in seen if k.startswith(MACHINE_KEY + ":")]
        keep = set(paths[-MACHINE_KEYS:])
        seen = {k: v for k, v in seen.items()
                if k in keep or (k not in paths and os.path.isdir(k))}
        tmp = f"{path}.{os.getpid()}.tmp"
        try:
            os.makedirs(d, exist_ok=True)
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
            with os.fdopen(fd, "w") as f:
                json.dump(seen, f)
            os.replace(tmp, path)
        except OSError as e:
            log(f"excluded-check state not written ({type(e).__name__}: {e})")
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return out


def regular(path, flags):
    """`path` opened never waiting (a FIFO there) and never through a link, as a regular file,
    or OSError. The state dir is any session's to write."""
    fd = os.open(path, flags | os.O_NONBLOCK | os.O_NOFOLLOW, 0o644)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise OSError(f"{path} is no regular file")
    os.set_blocking(fd, True)
    return os.fdopen(fd, "r" if flags == os.O_RDONLY else "a")


@contextlib.contextmanager
def state_lock(path, wait=2.0):
    """An flock on `path` for up to `wait` seconds; past that, or when it can't be taken at all,
    on without it (a finding then may show twice, never not at all)."""
    f = None
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        f = regular(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
        end = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > end:
                    log("excluded-check state lock busy: going on without it")
                    break
                time.sleep(0.05)
    except OSError as e:
        log(f"excluded-check state lock not taken ({type(e).__name__}: {e})")
    try:
        yield
    finally:
        if f:
            f.close()


def session_message(shown):
    lines = [line for key in sorted(shown, key=lambda k: not k.startswith(MACHINE_KEY + ":"))
             for line in shown[key]]
    screen = ("excluded-guard: an excluded command (git push, gh, lane and the rest of "
              "sandbox.excludedCommands) from this session would be refused:\n"
              + "\n".join(f"  {line}" for line in lines)
              + "\nLook at each dir first: `python3 -I ~/.claude/hooks/excluded_guard.py --scan`"
              " (sandbox off) lists what it holds. Then add the rules to permissions.deny in "
              f"~/.claude/settings.machine.json, then {RERUN}.")
    context = ("excluded-guard will refuse excluded commands (git push, gh, lane and the rest) "
               "from this session until the user fixes: " + "; ".join(lines) + ". The fix is "
               "theirs (deny rules in their own settings): name it to them, and don't work "
               "around a refusal.")
    return {"systemMessage": screen,
            "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}}


def run_session():
    """The SessionStart check. Fails open: any error is logged and prints nothing. Skips a
    subagent's start and an unattended one: no one would see it, and it would use up the once."""
    try:
        event = json.load(sys.stdin)
        if not isinstance(event, dict) or event.get("agent_id") or \
                os.environ.get("CLAUDE_CODE_SESSION_ATTENDED") == "0":
            return 0
        project = os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd")
        if not isinstance(project, str) or not os.path.isdir(project):
            return 0
        shown = unseen(session_findings(os.environ, os.path.realpath(project)))
        if shown:
            print(json.dumps(session_message(shown)))
    except Exception as e:
        log(f"excluded-check error {type(e).__name__}: {e}")
    return 0


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                             "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}))


def main():
    event = json.load(sys.stdin)  # unreadable: raise, and the shim's fallback decides
    if event.get("tool_name") != "Bash":
        return
    command = (event.get("tool_input") or {}).get("command")
    if not isinstance(command, str):
        return
    env = os.environ
    cwd = event.get("cwd") if isinstance(event.get("cwd"), str) else os.getcwd()
    session = str(event.get("session_id"))[:8]
    try:
        settings, errors = load_settings(env)
        heads = heads_of(matching_pieces(command, settings["excludedCommands"]))
        if errors and not heads:
            log(f"unread settings {errors}: treating as a candidate")
            heads = [first_word(normalize(command)) or "(unknown)"]
    except Exception as e:
        log(f"match error {type(e).__name__}: {e}: treating as a candidate")
        settings = {"excludedCommands": [], "denyWrite": [], "allowWrite": [], "editDeny": []}
        heads = [first_word(normalize(command)) or "(unknown)"]
    if not heads:
        return
    try:
        judge(heads, cwd, env, settings, command)
    except Refusal as r:
        log(f"deny {r.rule} {r.path} head={heads[0]} session={session}")
        deny(f"excluded-guard ({r.rule}): {r.reason}")
    except Exception as e:
        log(f"deny error {type(e).__name__}: {e} head={heads[0]} session={session}")
        deny(f"excluded-guard: could not verify `{heads[0]}` ({type(e).__name__}: {e}); refusing "
             "an excluded command it can't check.")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--scan"]:
        sys.exit(run_scan(sys.argv[2:]))
    if sys.argv[1:2] == ["--session"]:
        sys.exit(run_session())
    main()
