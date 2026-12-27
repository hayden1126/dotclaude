#!/usr/bin/python3 -I
"""merge-settings.py: print the baseline settings.json with a machine overlay merged in.

setup.sh copies settings.json into ~/.claude/ (see the note there), so a value added by hand to
a key the baseline sets is lost on the next run. What belongs to one machine and not to this repo
goes in ~/.claude/settings.machine.json instead: hooks for local scripts, excludedCommands for
local tools. setup.sh installs baseline + overlay.

Usage: merge-settings.py [--checkout DIR] BASELINE [OVERLAY [LIVE]]
  Prints the merged JSON. A missing OVERLAY (and nothing to keep from LIVE, to protect in DIR or
  to turn into an ask on a Mac) prints BASELINE byte for byte. An overlay or live file that isn't
  a JSON object, or doesn't parse, exits 1 and prints nothing, so setup.sh stops before it touches
  the live file.

Merge rule: objects merge key by key; lists concatenate, dropping any overlay item already
present (so hooks groups and excludedCommands entries append); any other value in the
overlay replaces the baseline's.

LIVE is the installed copy about to be replaced. Every top-level key that neither the baseline
nor the overlay sets belongs to the machine (what /config, /model and auto mode write there:
autoMode, model, modelSettings and the like), so it is kept as is. A key the baseline does set
still takes the baseline's value, and stderr names each one that changes (a scalar with both
values, an object or list by name) plus every live hook command that is dropped, so a reset is
never silent. Move a value into the overlay to keep it. Only top-level keys are kept, so a key
the baseline drops on purpose must be removed from live machines by hand.

DIR is the checkout setup.sh installs from. Code that runs outside the sandbox must not change
before it is reviewed, so the baseline names it as ~/dotclaude/<path> in sandbox.filesystem.denyWrite
(which binds sandboxed Bash) and in an Edit deny rule (which binds the Edit and Write tools too).
setup.sh links the hooks, skills, agents and bin it installs into DIR, so when DIR is another
checkout (a lane's worktree) each such entry and rule gets one for DIR/<path> beside it. The next
install drops them again. A DIR no rule can name (a glob character in its path) exits 1.
The subagent policy adds the live denyWrite to its own list, so delegated agents get it too.

On macOS two of the baseline's deny rules become ask rules (ASK_ON_MACOS), and stderr says so.
Claude Code hands Edit deny rules to the Bash sandbox too, and macOS's applies one with a wildcard.
So a deny on every project's .claude/settings.json also stops git: in a repo that tracks the file a
sandboxed clone, merge or worktree add fails, and a switch leaves the file missing (measured on
Claude Code 2.1.358). With an ask rule git works, and an Edit or Write to those files prompts, in
auto mode too. A deny rule the overlay names is kept.
"""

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

import json
import os
import re
import sys


def merge(base, over):
    if isinstance(base, dict) and isinstance(over, dict):
        out = dict(base)
        for k, v in over.items():
            out[k] = merge(base[k], v) if k in base else v
        return out
    if isinstance(base, list) and isinstance(over, list):
        out = list(base)
        for item in over:
            if item not in out:
                out.append(item)
        return out
    return over


ASK_ON_MACOS = ("Edit(//**/.claude/settings.json)", "Edit(//**/.claude/settings.local.json)")


def for_macos(settings):
    """settings with the deny rules in ASK_ON_MACOS made ask rules, or None when it has none."""
    permissions = settings.get("permissions") or {}
    deny = permissions.get("deny") or []
    moved = [rule for rule in deny if rule in ASK_ON_MACOS]
    if not moved:
        return None
    return dict(settings, permissions=dict(
        permissions, deny=[rule for rule in deny if rule not in moved],
        ask=merge(permissions.get("ask") or [], moved)))


DOTCLAUDE = "~/dotclaude/"
EDIT_DOTCLAUDE = f"Edit({DOTCLAUDE}"
# The lists that name a checkout's paths: denyWrite binds sandboxed Bash, an Edit deny rule the
# Edit and Write tools too.
PROTECTED = (("sandbox", "filesystem", "denyWrite"), ("permissions", "deny"))
# What a rule can't spell: Claude Code reads its path as a gitignore pattern, and documents no escape.
PATTERN = re.compile(r"[*?\[\]\\\x00-\x1f\x7f]")


def copy_for(entry, root):
    """What protects the checkout at root as entry does ~/dotclaude, or None for an entry that
    names no path in ~/dotclaude."""
    if not isinstance(entry, str):
        return None
    if entry.startswith(DOTCLAUDE):
        return f"{root}/{entry[len(DOTCLAUDE):]}"
    if entry.startswith(EDIT_DOTCLAUDE):
        return f"Edit(/{root}/{entry[len(EDIT_DOTCLAUDE):]}"  # // is the filesystem's root
    return None


def rule_root(root):
    """root as an Edit rule spells it. ValueError when none can. A Windows C:\\x is /c/x there."""
    drive = re.fullmatch(r"([A-Za-z]):(\\.*)", root, re.S)
    path = f"/{drive[1].lower()}{drive[2].replace(chr(92), '/')}" if drive else root
    if PATTERN.search(path):
        raise ValueError(f"an Edit deny rule can't name the checkout {root!r}: rename the "
                         "directory so its path holds no * ? [ ] \\ or control character")
    return path


def list_at(settings, keys):
    """The list at keys in settings, or [] when there is none."""
    for k in keys:
        settings = settings.get(k) if isinstance(settings, dict) else None
    return settings if isinstance(settings, list) else []


def nested(keys, value):
    for k in reversed(keys):
        value = {k: value}
    return value


def protect_checkout(settings, checkout, home=None):
    """settings with the checkout's copy of each ~/dotclaude path in PROTECTED's lists added, or
    None when the checkout is ~/dotclaude itself or nothing names it. ValueError for a checkout
    path no Edit rule can name. A ~/dotclaude that is a link needs no copies: Claude Code (2.1.268
    and later) applies a deny rule written through a linked dir at the dir's real place too."""
    home = home or os.path.expanduser("~")
    root = os.path.realpath(checkout)
    if root == os.path.realpath(os.path.join(home, "dotclaude")):
        return None
    out = settings
    for keys in PROTECTED:
        named = [e for e in list_at(settings, keys) if copy_for(e, "")]
        if named:
            at = rule_root(root) if keys[0] == "permissions" else root
            out = merge(out, nested(keys, [copy_for(e, at) for e in named]))
    return out if out is not settings else None


def without_checkout_copies(settings, new):
    """settings minus the entries an earlier install from another checkout added (a root holding
    a copy of every ~/dotclaude path a list names), so a change of checkout isn't reported as a
    reset. One that new names too (the overlay may) stays."""
    out = settings
    for keys in PROTECTED:
        entries = list_at(settings, keys)
        names = [e for e in entries if copy_for(e, "")]
        if not names:
            continue
        before, after = copy_for(names[0], "\0").split("\0")
        copies = []
        for e in entries:
            if isinstance(e, str) and e.startswith(before) and e.endswith(after):
                root = e[len(before):-len(after)]
                own = [copy_for(n, root) for n in names]
                if not root.startswith("~") and all(c in entries for c in own):
                    copies += own
        if copies:
            out = replace_at(out, keys, [e for e in entries
                                         if e not in copies or e in list_at(new, keys)])
    return out


def replace_at(settings, keys, value):
    """settings with the value at keys replaced; the original is left as it is."""
    if not keys:
        return value
    return dict(settings, **{keys[0]: replace_at(settings[keys[0]], keys[1:], value)})


def commands(hooks):
    """Every hook command string in a settings `hooks` object."""
    out = set()
    for groups in (hooks or {}).values() if isinstance(hooks, dict) else ():
        for group in groups if isinstance(groups, list) else ():
            for h in (group.get("hooks") or []) if isinstance(group, dict) else ():
                if isinstance(h, dict) and isinstance(h.get("command"), str):
                    out.add(h["command"])
    return out


def read_object(path, what):
    """The JSON object at path; {} for a missing or empty file; None (with a message) if bad."""
    if not path or not os.path.exists(path):
        return {}
    try:
        with open(path) as f:
            text = f.read()
        obj = json.loads(text) if text.strip() else {}
    except (OSError, ValueError, RecursionError) as e:   # json recurses on nesting
        sys.stderr.write(f"merge-settings: {what} {path} does not parse: {e}\n")
        return None
    if not isinstance(obj, dict):
        sys.stderr.write(f"merge-settings: {what} {path} must be a JSON object\n")
        return None
    return obj


def main(argv):
    checkout = None
    if argv[1:2] == ["--checkout"] and len(argv) > 2:
        checkout, argv = argv[2], argv[:1] + argv[3:]
    if len(argv) not in (2, 3, 4) or any(a.startswith("--") for a in argv[1:]):
        sys.stderr.write(__doc__)
        return 2
    with open(argv[1]) as f:
        text = f.read()
    overlay_path = argv[2] if len(argv) > 2 else None
    overlay = read_object(overlay_path, "overlay")
    live = read_object(argv[3] if len(argv) > 3 else None, "live settings")
    if overlay is None or live is None:
        return 1
    base = json.loads(text)
    adapted = for_macos(base) if sys.platform == "darwin" else None
    if adapted:
        base = adapted
        sys.stderr.write("merge-settings: macOS: the deny rules on a project's "
                         ".claude/settings.json and settings.local.json become ask rules, since "
                         "they would stop sandboxed git in a repo that tracks one\n")
    keep = {k: v for k, v in live.items() if k not in base and k not in overlay}
    out = merge(base, overlay)
    if keep:
        sys.stderr.write(f"merge-settings: kept the live-only keys {', '.join(sorted(keep))}\n")
    # On the verbatim path too, so a reset is never silent. A checkout's copies, added before or
    # now, are named on their own line instead.
    report_resets(without_checkout_copies(live, out), out)
    try:
        protected = protect_checkout(out, checkout) if checkout else None
    except ValueError as e:
        sys.stderr.write(f"merge-settings: {e}\n")
        return 1
    if protected:
        out = protected
        sys.stderr.write(f"merge-settings: installing from {os.path.realpath(checkout)}, so its "
                         "copies of the ~/dotclaude paths join denyWrite and the Edit deny rules. "
                         "While this install is live, no Claude session can edit them. To fix one "
                         "from a lane, ask the lead to reinstall from the main checkout, then "
                         "edit, commit and install again. When this is your only checkout, edit "
                         "in another git worktree and merge\n")
    verbatim = (not keep and not protected and not adapted
                and not (overlay_path and os.path.exists(overlay_path)))
    if verbatim:
        sys.stdout.write(text)  # verbatim, so a machine without an overlay installs the file as is
        return 0
    json.dump(dict(out, **keep), sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


def report_resets(live, out):
    """Name on stderr each live value the installed file `out` changes, and each live hook
    command it drops."""
    changed = sorted(k for k in live if k in out and k != "hooks" and live[k] != out[k])
    if changed:
        sys.stderr.write("merge-settings: the baseline resets "
                         + ", ".join(f"{k} ({live[k]!r} -> {out[k]!r})"
                                     if not isinstance(out[k], (dict, list)) else k
                                     for k in changed)
                         + "; put a value in settings.machine.json to keep it\n")
    # Hooks are compared by command, since the overlay reorders hook groups harmlessly.
    lost = sorted(commands(live.get("hooks")) - commands(out.get("hooks")))
    if lost:
        sys.stderr.write("merge-settings: these live hook commands are not in the baseline or "
                         "the overlay and are dropped: " + "; ".join(lost) + "\n")


if __name__ == "__main__":
    sys.exit(main(sys.argv))
