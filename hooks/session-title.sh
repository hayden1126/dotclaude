#!/usr/bin/env bash
# UserPromptSubmit hook: set the Claude Code session title (== terminal tab title)
# to "<repo> · <label>" so tabs are tellable apart. No brackets: ListAgents prints a
# session as "<name> [<ref>]", and a title opening "[repo]" read like a ref there.
#
# The <label> is a short summary of the session. It does NOT come from Claude Code's
# own "ai-title" record any more: as of CC 2.1.237 (Aug 2026) Claude only generates
# that title when no custom session title is set, and this hook sets one on turn 1,
# so reading ai-title would mean suppressing the very record we read. Instead the
# label is ours: session-summary.sh (Stop hook) writes a <=32-char label to
# session-summaries/<session_id>.title.txt, which we read here. Source cascade:
#   1. that Haiku label                          (steady state, turn 2+)
#   2. first line of this prompt                 (turn-1 seed / fallback; keeps the repo)
#   3. repo only                                 (floor)
#
# Emits the SUPPORTED hookSpecificOutput.sessionTitle field (NOT raw OSC escapes):
# it flows through Claude Code's own rename path, has display precedence over the
# AI title (currentSessionTitle ?? aiTitle), and leaves the tab's running/idle
# status icons untouched. terminalTitleFromRename defaults true, so no setting is
# needed for the tab to update.
#
# Contract: reads the event JSON on stdin (cwd, transcript_path, prompt, ...),
# prints EXACTLY the one JSON object below to stdout, exits 0. FAILS OPEN on any
# error (exit 0, NOTHING on stdout) so it can never block or corrupt a prompt.
# Diagnostics go to STDERR only: any stray STDOUT would break Claude Code's
# per-hook JSON parse and be injected into the prompt as context instead.
#
# Uses python3 (jq is not installed here). The repo root is found with no git
# subprocess, by walking up for a .git entry (dir=repo, file=worktree/submodule) from
# CLAUDE_PROJECT_DIR, the dir the session launched in. Not the payload cwd: a Bash
# cd moves that (and $PWD), so a lead that cd'd into an agent worktree was retitled
# after it; CLAUDE_PROJECT_DIR stays put (probed on 2.1.296). Reads only the
# transcript TAIL for the DEDUP check, so cost is flat on any transcript size.
#
# In a lanes repo (skills/lanes) the <repo> part becomes the session's cross-device
# key, the one `lane addr` hands out for a session on another device, whose Remote
# Control name is this title: "<project>/<lane id>" in a lane's worktree, and
# "<project>/lead/<device>" in the main checkout for the session the lead record names,
# device being this machine's coordination name (lanelib.coord_device; "<project>/lead"
# with none). Each device records its own lead, so the device keeps two devices' leads
# apart in ListAgents. Every other session keeps the dir name. lanelib is imported from beside this script's
# real path (<hooks>/../skills/lanes/scripts), the common dir is read from the .git
# entry, and the project name (lanelib.project_name) costs ONE git subprocess, which
# reads the base remote's URL from the common dir's config; it and the machine config's
# read (the lead only) run only once a lane or the recorded lead is found. A key is never clipped, and the summary after it gets
# at least KEY_SUMMARY_MIN characters even past TITLE_MAX: `lane addr` tells senders
# to match a name that starts "<key> · ". Known limit: with no summary at all (no
# cached label and an empty prompt) the title is the bare key, which that match
# misses until the next prompt. Any failure there (no lanelib, a broken config, no
# remote) keeps the dir name.
set -uo pipefail

# The script goes to python3 as -c and the event on stdin: passed as one argv string, an event
# over 128 KiB (a big paste) would fail the exec and silently skip the hook. -I keeps the
# current directory off sys.path, so a project's own json.py can't run here.
IFS= read -r -d '' src <<'PY'
import sys, os, json

# ---- tunables -------------------------------------------------------------
SEP                = " · "       # joins repo and summary: "repo · summary"
TITLE_MAX          = 64          # total chars; terminals truncate long titles anyway
REPO_MAX           = 40          # keep the repo (the disambiguator) always visible
INCLUDE_BRANCH     = False       # append " (branch)" to the repo when in a git repo
DEDUP              = True        # skip emitting if title == the one we last set
KEY_SUMMARY_MIN    = 8           # a key title's least summary, past TITLE_MAX if need be
# ---------------------------------------------------------------------------

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
except Exception:
    pass

def fail_open():
    sys.exit(0)  # exit 0, no stdout

try:
    raw = sys.stdin.read()
    data = json.loads(raw) if raw.strip() else {}
    if not isinstance(data, dict):
        fail_open()
except Exception:
    fail_open()

if data.get("agent_id"):
    fail_open()  # a subagent's or teammate's prompt never retitles the lead's tab

cwd        = (data.get("cwd") or "").strip()
transcript = (data.get("transcript_path") or "").strip()
prompt     = data.get("prompt") or ""
if not isinstance(prompt, str):
    prompt = ""

# Injected content (a background task's notice, another agent's message, a slash command's
# echo) arrives as the prompt too, but it isn't the user's: leave the title as it stands. Keep
# in sync with handoff-reminder.sh's rule 1 (tests/setup/test_hook_payloads.py checks).
INJECTED = ("[system notification", "not user input", "<task-notification", "<system-reminder",
            "</system-reminder", "automated background-task", "hook success", "<command-name>",
            "<command-message>", "<local-command", "<agent-message", "[subagent hand-back]",
            "<cross-session-message", "<teammate-message")
if any(m in prompt.lower() for m in INJECTED):
    fail_open()

def find_repo_root(start):
    """(root, is_git). Walk up for a .git entry; dir=repo, file=worktree/submodule."""
    if not start:
        return None, False
    try:
        cur = os.path.abspath(start)
    except Exception:
        return None, False
    if not os.path.isdir(cur):
        cur = os.path.dirname(cur)
    while True:
        if os.path.exists(os.path.join(cur, ".git")):
            return cur, True
        parent = os.path.dirname(cur)
        if parent == cur:
            return None, False
        cur = parent

# The launch dir names the repo; the payload cwd is only the floor (a run outside Claude Code).
project = os.environ.get("CLAUDE_PROJECT_DIR", "").strip()
if not (project and os.path.isdir(project)):
    project = cwd
root, is_git = find_repo_root(project)
if root:
    name = os.path.basename(root)
elif project:
    name = os.path.basename(os.path.abspath(project).rstrip(os.sep))
else:
    name = ""
if not name:
    fail_open()  # nothing meaningful to show; leave the existing title alone

def common_dir(lanelib, root):
    """The checkout's git common dir, no git subprocess: a .git dir is it; a .git file names
    the gitdir, <common>/worktrees/<name> for a linked worktree, whose commondir file gives the
    common dir (relative to the gitdir); a gitdir with no commondir file is its own. Both files
    are read with lanelib.read_head, regular files only: a sandbox can plant a FIFO there, whose
    open() would wait for a writer and hold every prompt to the hook's timeout."""
    gp = os.path.join(root, ".git")
    if os.path.isdir(gp):
        return gp

    def first(path):
        raw = lanelib.read_head(path, 4096)
        return None if raw is None else (raw.decode("utf-8").splitlines() or [""])[0].strip()
    ln = first(gp)
    if not (ln and ln.startswith("gitdir:")):
        return None
    gd = os.path.join(root, ln[len("gitdir:"):].strip())   # join keeps an absolute path
    path = os.path.join(gd, "commondir")
    cd = first(path)
    if cd is None:
        return None if os.path.lexists(path) else gd
    return os.path.join(gd, cd) if cd else None

def lane_key(root, session_id):
    """"<project>/<lane id>" in a lane's worktree, "<project>/lead/<device>" in the main
    checkout for the session the lead record names ("<project>/lead" with no coordination
    device); None otherwise and on any error (fail open)."""
    try:
        hooks = sys.argv[1] if len(sys.argv) > 1 else ""
        if not (hooks and root):
            return None
        sys.path.insert(0, os.path.join(os.path.dirname(hooks), "skills", "lanes", "scripts"))
        import lanelib
        common = common_dir(lanelib, root)
        if not common:
            return None
        repo = lanelib.Repo(root, common)
        kind, lane = repo.identity()
        if kind == "lane":
            suffix = lane["id"]
        elif kind == "main":
            lead = lanelib.read_lead(repo)
            if not (session_id and lead and lead["sessionId"] == session_id):
                return None
            device = lanelib.coord_device()   # raises on a broken machine config: today's title
            suffix = "lead/" + device if device else "lead"
        else:
            return None
        name = lanelib.project_name(repo)   # the one git call, only past the checks above
        return name + "/" + suffix if name else None
    except BaseException:
        return None

def head_branch(root):
    """Best-effort branch name, no git subprocess. '' on anything odd/detached."""
    try:
        gp = os.path.join(root, ".git")
        if os.path.isfile(gp):                       # worktree/submodule: "gitdir: <path>"
            with open(gp, encoding="utf-8", errors="ignore") as f:
                ln = f.readline().strip()
            gd = ln.split("gitdir:", 1)[1].strip() if ln.startswith("gitdir:") else ""
            if gd and not os.path.isabs(gd):
                gd = os.path.join(root, gd)
        else:
            gd = gp
        with open(os.path.join(gd, "HEAD"), encoding="utf-8", errors="ignore") as f:
            head = f.readline().strip()
        if head.startswith("ref: refs/heads/"):
            return head[len("ref: refs/heads/"):]
        return head[:7] if head else ""             # detached: short sha
    except Exception:
        return ""

def config_dir(tp):
    """The Claude config dir, from the transcript path: <cfg>/projects/<slug>/<id>.jsonl."""
    if tp:
        d = os.path.dirname(tp)
        if os.path.basename(os.path.dirname(d)) == "projects":
            return os.path.dirname(os.path.dirname(d))
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")

def last_custom_title(path, chunk=262144):
    """The last custom-title we set, from the transcript tail (for the DEDUP check)."""
    if not path:
        return None
    if not os.path.isabs(path):
        path = os.path.join(cwd or "", path)
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            if size > chunk:
                f.seek(size - chunk)
            blob = f.read()
    except OSError:
        return None
    for line in reversed(blob.decode("utf-8", "ignore").splitlines()):
        if '"custom-title"' in line:
            try:
                o = json.loads(line)
                if o.get("type") == "custom-title":
                    return o.get("customTitle")   # confirmed key from the binary
            except Exception:
                pass
    return None

def read_cache(path):
    try:
        with open(path, encoding="utf-8") as f:
            return " ".join(f.read().split())
    except OSError:
        return ""

def first_line(s):
    for ln in s.splitlines():
        ln = " ".join(ln.split())
        if ln:
            return ln
    return ""

# resolve transcript to an absolute path, then derive session_id + config dir
tpath = transcript
if tpath and not os.path.isabs(tpath):
    tpath = os.path.join(cwd or "", tpath)
session_id = os.path.basename(tpath)
if session_id.endswith(".jsonl"):
    session_id = session_id[:-len(".jsonl")]

summaries = os.path.join(config_dir(tpath), "session-summaries")
label_cache = read_cache(os.path.join(summaries, session_id + ".title.txt")) if session_id else ""

custom_title = last_custom_title(transcript)

def clip(s, n):
    s = " ".join(s.split())         # collapse whitespace/newlines
    return s if len(s) <= n else s[:max(0, n - 1)].rstrip() + "…"   # …

key = lane_key(root, session_id) if is_git else None
repo = key or clip(name, REPO_MAX)                   # a key is never clipped
if INCLUDE_BRANCH and is_git and not key:
    br = head_branch(root)
    if br:
        repo = "%s (%s)" % (repo, clip(br, 20))

label = repo                                         # "dotclaude", "dotclaude/lead/pc"
if label_cache:
    summary = label_cache                            # (1) our Haiku short label
elif prompt:
    summary = first_line(prompt)                     # (2) this prompt's first line
else:
    summary = ""                                     # (3) repo only
if summary:
    budget = TITLE_MAX - len(label) - len(SEP)
    if key:
        budget = max(budget, KEY_SUMMARY_MIN)
    title = label + SEP + clip(summary, budget) if budget >= 8 else label
else:
    title = label

if DEDUP and custom_title is not None and title == custom_title:
    fail_open()  # unchanged; skip the redundant transcript line + rename event

sys.stdout.write(json.dumps(
    {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "sessionTitle": title}},
    ensure_ascii=False,
))
PY
# The hooks dir goes as argv[1], from this script's real path, so lane_key imports the lanelib
# installed beside it. An empty one (readlink failed) only skips the key.
here=$(readlink -f "${BASH_SOURCE[0]}" 2>/dev/null) || here=""
python3 -I -c "$src" "${here%/*}" 2>/dev/null || exit 0
