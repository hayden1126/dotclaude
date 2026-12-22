"""PreToolUse(Edit|Write|MultiEdit) guard for lanes records; hooks/lane-guard.sh runs it.

Two rules keep lane status single-writer and absolute (docs/lanes.md, invariants 1 and 2):
  writer    a write to a lane's <lane>/.lane/** is denied unless the session's own checkout is
            that lane, and any write under <common-dir>/lanes/ is denied: the `lane` CLI and the
            hooks write those records, never the Edit tool. Applies only in a repo with lanes
            (<common-dir>/lanes/ exists). The main checkout is a different lane like any other.
  relative  relative-identity phrases ("another session", "this session", "the other lane",
            "my lane"; lanelib.RELATIVE) are denied in the new text of any file under a .lane/,
            and of the root STATUS.md of any checkout (main or a lane, whose copy reaches main on
            merge) when the repo has a lanes config (`lane init`).
            New text is a Write's content, or an Edit's new_string minus the phrases its
            old_string already held (a MultiEdit's edits likewise), so an edit near an old line
            still passes. HTML comments and code are skipped on both sides (lanelib.prose_only),
            the lint handoff-check runs too: a quoted example claims nothing.

A repo with no lanes is untouched. Any failure, git missing or failing under a .git included, is
logged to $XDG_STATE_HOME/dotclaude/lane-guard.log, as is every deny, and exits 3: the shim then
denies a write to one of the files above and passes any other (fail closed).
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                                "skills", "lanes", "scripts"))
import lanelib  # noqa: E402

TOOLS = {"Edit", "Write", "MultiEdit"}


def log(line):
    try:
        d = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"),
                         "dotclaude")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "lane-guard.log"), "a") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
    except OSError:
        pass


def deny(reason, note):
    log(note)
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                             "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}))


def edited(text: str, edits: list) -> str | None:
    """text after the edits, applied in order as the tool does (first occurrence, or every one
    with replace_all); None when an old_string isn't there, so the call can't be replayed."""
    for e in edits:
        old, new = str(e.get("old_string") or ""), str(e.get("new_string") or "")
        if not old or old not in text:
            return None
        text = text.replace(old, new) if e.get("replace_all") else text.replace(old, new, 1)
    return text


def added_text(tool: str, inp: dict, target: str) -> list[str]:
    """The relative phrases this call adds to the file's prose (lanelib.prose_only: comments and
    code quote, they don't claim; the same lint handoff-check runs). An Edit is judged on the
    whole file before and after, since a fragment alone misreads fences (an old_string starting
    at a closing fence reads it as an opener); the fragments are the fallback when the file
    can't be read or replayed."""
    if tool == "Write":
        return lanelib.relative_phrases(lanelib.prose_only(str(inp.get("content") or "")))
    edits = inp.get("edits") if tool == "MultiEdit" else [inp]
    edits = [e for e in edits if isinstance(e, dict)] if isinstance(edits, list) else []
    try:
        with open(target) as f:
            before = f.read()
    except (OSError, UnicodeDecodeError):
        before = None
    after = edited(before, edits) if before is not None else None
    if after is not None:
        return lanelib.added_phrases(lanelib.prose_only(before), lanelib.prose_only(after))
    out = []
    for e in edits:
        out += lanelib.added_phrases(lanelib.prose_only(str(e.get("old_string") or "")),
                                     lanelib.prose_only(str(e.get("new_string") or "")))
    return out


def record_owner(target: str) -> str | None:
    """The checkout whose .lane/ holds target: the dir above the nearest .lane component."""
    parts = target.split(os.sep)
    for i in range(len(parts) - 1, 0, -1):
        if parts[i] == lanelib.RECORD_DIR and i < len(parts) - 1:
            return os.sep.join(parts[:i]) or os.sep
    return None


def linked_record(path: str) -> str | None:
    """The first `.lane` component of an unresolved path that is itself a symlink, or None."""
    parts = path.split(os.sep)
    for i, part in enumerate(parts[:-1]):
        if part == lanelib.RECORD_DIR:
            prefix = os.sep.join(parts[:i + 1]) or os.sep
            if os.path.islink(prefix):
                return prefix
    return None


def git_above(target: str) -> bool:
    """Whether a dir above target holds a .git or is a git dir (its HEAD and objects), so git
    should have found a repo."""
    d = os.path.dirname(target)
    while not (os.path.lexists(os.path.join(d, ".git"))
               or all(os.path.exists(os.path.join(d, name)) for name in ("HEAD", "objects"))):
        if (up := os.path.dirname(d)) == d:
            return False
        d = up
    return True


def main():
    event = json.load(sys.stdin)
    tool = event.get("tool_name")
    if tool not in TOOLS:
        return
    inp = event.get("tool_input") or {}
    raw = inp.get("file_path")
    cwd = event.get("cwd") or os.getcwd()
    if not isinstance(raw, str) or not raw:
        return
    target = os.path.realpath(os.path.join(cwd, raw))
    who = f"session={str(event.get('session_id'))[:8]}" + (
        f" agent={event['agent_id']}" if event.get("agent_id") else "")
    # Checked on the path as given: resolved first, a write through `.lane -> ..` has no .lane
    # part left and may land outside any repo, so neither rule below would see it.
    if (link := linked_record(os.path.normpath(os.path.join(cwd, raw)))) is not None:
        linked_repo = lanelib.resolve(os.path.dirname(link))
        if linked_repo is None and git_above(link):  # the target may lie outside any repo
            raise RuntimeError(f"git can't resolve the repo of {link}")
        if linked_repo is not None and os.path.isdir(linked_repo.lanes_dir):
            deny(f"lane-guard: {link} is a symlink, and a lane's record must be a real dir: a "
                 "write through it lands outside the record. Replace the link with a real "
                 ".lane/ dir.",
                 f"deny linked-record {who} link={link} path={target}")
            return
    # The target's repo. Inside a .git dir --show-toplevel fails, so fall back to the common dir.
    repo = lanelib.resolve_path(target)
    common = repo.common_dir if repo else lanelib.common_dir_of(target)
    if common is None:
        if git_above(target):  # git is missing or failed: no answer, not "no repo"
            raise RuntimeError(f"git can't resolve the repo of {target}")
        return
    lanes_dir = os.path.join(common, lanelib.LANES)
    if not os.path.isdir(lanes_dir):
        return  # a repo with no lanes is untouched

    owner = record_owner(target)
    session = lanelib.resolve(cwd)
    here = session.toplevel if session else os.path.realpath(cwd)

    if lanelib.inside(target, lanes_dir):
        deny(f"lane-guard: {raw} is lanes data under the git common dir, which only the `lane` "
             "CLI and its hooks write. Use `lane claim`, `lane release` or `lane note`, or edit "
             "your own record in <your lane>/.lane/.",
             f"deny cli-data {who} cwd={here} path={target}")
        return
    if owner is not None and os.path.realpath(owner) != here:
        lane = repo.lane_at(owner) if repo else None
        name = f"lane {lane['id']}'s" if lane else f"{owner}'s"
        deny(f"lane-guard: {raw} is {name} record, and only that lane's own sessions write it "
             f"(this session's checkout is {here}). Note it in your own record's \"Not mine\" "
             "section, or ask Hayden to route it to that lane.",
             f"deny other-record {who} cwd={here} path={target}")
        return

    # The root STATUS.md of any checkout: a lane's reaches main when its branch merges.
    is_status = (repo is not None and repo.has_lanes
                 and target == os.path.join(repo.toplevel, "STATUS.md"))
    if owner is None and not is_status:
        return
    if found := added_text(tool, inp, target):
        deny(f"lane-guard: relative identity in {raw} ({', '.join(sorted(set(found)))}). "
             f"{lanelib.RELATIVE_HINT}",
             f"deny relative {who} phrases={sorted(set(found))} path={target}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # no verdict: the shim denies a write to a lane file
        log(f"error {type(e).__name__}: {e}")
        sys.exit(3)
