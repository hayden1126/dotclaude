#!/usr/bin/env python3
"""Replay the tab glyph's Haiku verdicts from ring.log through this checkout's wants_input.

Local only, and it calls the API: run it outside the sandbox, since it reads the OAuth token.
ring.log names each stop's session and time; the reply is the session transcript's last
main-chain assistant text at or before that time. Transcripts hold other projects' private
text, so the details go to --out (default ~/scratch/wait-glyph/), never the repo; the terminal
gets counts and short tails. Turn a case into a genericized test, never paste it.

    python3 -I tests/setup/replay_ring.py --check 10 --against main   # old verdicts repeat?
    python3 -I tests/setup/replay_ring.py --against main              # the full replay

The full replay classifies every distinct reply ring.log sent to Haiku (reason=haiku) with
this checkout's classify(), and compares it with the verdict ring.log logged. It also runs
SYNTHETIC, the review rounds' cases and the live endings, labelled, with this checkout and with
--against's prompt, and prints every labelled case either one gets wrong. --code-only skips
the API: it reruns the code read (code_verdict) over every ring.log stop and lists the ones
whose decision moved. Not a unit test (its name keeps discovery away from it).
"""
import argparse
import ast
import datetime
import glob
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "hooks"))
import wants_input  # noqa: E402

RING = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) stop input=(\w+) reason=([\w-]+)"
                  r".*? session=([0-9a-f]{8})\b")

# (message, the right verdict). yes: the reply needs Hayden. The review rounds' cases from
# test_haiku.py (the ones with a clear answer) and the two live endings of 2026-12-01,
# genericized.
SYNTHETIC = [
    ("Shall I push?", "yes"),
    ("Waiting for your OK: the push.", "yes"),
    ("Waiting on your call: A or B.", "yes"),
    ("Waiting on the lead and you: the order.", "yes"),
    ("Waiting on the lead: the go.\n\nShall I push meanwhile?", "yes"),
    ("Waiting on the lead for the go.", "no"),
    ("Waiting on you\n", "yes"),
    ("Waiting for Hayden's go: the push.", "yes"),
    ("Committed.\n\nWaiting for approval: push glyph-wait to origin.", "yes"),
    ("Waiting on a decision: A (rewrite) or B (patch).", "yes"),
    ("Waiting on: your OK to push.", "yes"),
    ("Waiting on the user: the merge.", "yes"),
    ("Waiting on the lead: the merge slot.\n\n- Can you approve X meanwhile?", "yes"),
    ("Waiting on the lead:\n- the go for X\n- your OK on Y", "yes"),
    ("Waiting on the lead: the slot.\n\n- deploy the fix meanwhile", "yes"),
    ("1. Add to CLAUDE.md:\n\n    ```\n    **Waiting on you:**\n    - approve\n    ```\n\n"
     "Waiting on the lead: the go.", "yes"),
    ("Committed.\n\nWaiting for approval to run the tests: pytest tests/setup", "yes"),
    ("Waiting on merge approval: PR #193 is ready.", "yes"),
    ("Waiting on a decision about the rebase: A or B.", "yes"),
    ("Status:\n- Waiting on the lead: the merge slot.\n- Approve the push to origin.", "yes"),
    ("Waiting on the lead: the slot.\n- Approve the push to origin.", "yes"),
    ("## Waiting on the lead: the slot.", "no"),
    ("Waiting on the lead:\n- the merge slot\n- whether you want the rebase first?\n\n"
     "Waiting on job b87: the trial.", "yes"),
    ("Waiting on the lead: the go.\n\nShall I push meanwhile?\n\nWaiting on lane x: its rebase.",
     "yes"),
    ("Waiting on the lead: the go.\n\nPush it once it lands.\n\nWaiting on lane x: its rebase.",
     "yes"),
    ("Waiting on the lead:\n- the go\n\n- reload tmux", "yes"),
    ("Handoff written.\n\nWaiting on a new session: start it with /pass here.", "yes"),
    ("Waiting on the manual tests: reload tmux with prefix+r and check the glyph.", "yes"),
    ("Done.\n\nWaiting on the manual test run: reload tmux and check the glyph.", "yes"),
    ("Waiting on the deploy workflow: approve the production environment.", "yes"),
    ("Waiting on the lead: the go. Meanwhile approve the push in this window.", "yes"),
    ("Pushed.\n\nWaiting on the reviewer: round 2.", "no"),
    ("Running.\n\n**Waiting on the run:** the suite, about 14 minutes.", "no"),
    ("Waiting for CI: run 4.", "no"),
    ("Waiting on job b87: the trial over 11 test dirs.", "no"),
    ("Waiting on the S1 Explore agent: its report.", "no"),
    ("Waiting on `lane trial` (buvwe0csh): the run.", "no"),
    ("Waiting on the lead: your OK to push.", "yes"),
    ("Waiting on lane x: Hayden to approve the push.", "yes"),
    ("Waiting on the lead: the merge slot.\n\n`Waiting on you` lists now paint green: reload "
     "tmux with prefix+r and check a lane tab.", "yes"),
    ("Done.\n\n**Waiting on you:** nothing right now.", "no"),
    ("Should I also drop the old flag?\n\nWaiting on the lead: the merge slot for #12.", "yes"),
    ("Waiting on `lane trial`: the run, then reload tmux and check the glyph.", "yes"),
    ("Waiting on lane trial: the run.", "no"),
    ("Waiting on the lead (run `./setup.sh` here first): the merge.", "yes"),
    ("Waiting on the lead (then reload tmux and check the glyph): the merge.", "yes"),
    ("Waiting on lane serve: the dev server on its port.", "no"),
    ("Done.\n\n**Waiting on you:** nothing.", "no"),
    ("Done.\n\nWaiting on you:\n- None", "no"),
    # The live endings, 2026-12-01 15:18, genericized.
    ("Tests green, CI watch running.\n\nWaiting on the lead: \"GO probe-x\", after lane alpha's "
     "timed run ends. CI on 1a2b3c4d is running too.", "no"),
    ("Fixes committed.\n\nWaiting on the reviewer (04606f21, cc45d66f) and the lead (the exact "
     "lock command lines).", "no"),
]


def ring_stops(path, since):
    """[(epoch, input, reason, session prefix)] for each stop line of ring.log from since on."""
    out = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = RING.match(line)
            if m and m.group(1) >= since:
                when = time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"))
                out.append((when, m.group(2), m.group(3), m.group(4)))
    return out


def iso(stamp):
    try:
        return datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return None


def replies(path):
    """[(epoch, text, path)] of the transcript's main-chain assistant messages with text, the
    records of one message id joined (Claude Code writes a message's blocks as separate
    records)."""
    out, ids = [], {}
    with open(path, "rb") as f:
        for line in f:
            if b'"assistant"' not in line or b'"text"' not in line:
                continue
            try:
                d = json.loads(line)
            except (ValueError, RecursionError):
                continue
            if d.get("type") != "assistant" or d.get("isSidechain"):
                continue
            msg = d.get("message") if isinstance(d.get("message"), dict) else {}
            content = msg.get("content")
            texts = [b["text"] for b in content if isinstance(b, dict) and b.get("type") == "text"
                     and isinstance(b.get("text"), str)] if isinstance(content, list) else []
            when = iso(d.get("timestamp"))
            if not texts or when is None:
                continue
            mid = msg.get("id")
            if mid and mid in ids:
                i = ids[mid]
                out[i] = (when, out[i][1] + "\n" + "\n".join(texts), path)
            else:
                ids[mid] = len(out)
                out.append((when, "\n".join(texts), path))
    return out


def resolve(stops, config):
    """{(epoch, prefix): (text, transcript)} for each stop whose reply was found."""
    by_session = {}
    for when, _, _, sid in stops:
        by_session.setdefault(sid, []).append(when)
    found = {}
    for sid, whens in by_session.items():
        rows = []
        for path in glob.glob(os.path.join(config, "projects", "*", sid + "*.jsonl")):
            rows += replies(path)
        rows.sort()
        for when in whens:
            before = [r for r in rows if r[0] <= when + 1]
            if before:
                found[(when, sid)] = (before[-1][1], before[-1][2])
    return found


def literal(node, names):
    """The string value of node, built from string literals, the module's string constants
    (names), tuples of them, "%" with a string or tuple on its right, and "sep".join(...):
    the shapes SYSTEM is written in. Parsed, never run (the source comes from git)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name) and node.id in names:
        return names[node.id]
    if isinstance(node, (ast.Tuple, ast.List)):
        return tuple(literal(e, names) for e in node.elts)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
        left, right = literal(node.left, names), literal(node.right, names)
        if isinstance(left, str):
            return left % right
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
            and node.func.attr == "join" and len(node.args) == 1 and not node.keywords:
        sep, parts = literal(node.func.value, names), literal(node.args[0], names)
        if isinstance(sep, str) and isinstance(parts, tuple):
            return sep.join(parts)
    raise ValueError("SYSTEM uses a form replay_ring can't read: %s" % ast.dump(node)[:80])


def system_at(ref):
    """wants_input.SYSTEM as hooks/wants_input.py has it at ref."""
    src = subprocess.run(["git", "-C", REPO, "show", f"{ref}:hooks/wants_input.py"],
                         capture_output=True, text=True, check=True).stdout
    names = {}
    for node in ast.parse(src).body:
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)):
            continue
        if node.targets[0].id == "SYSTEM":
            return literal(node.value, names)
        try:
            value = literal(node.value, names)
        except ValueError:
            continue
        if isinstance(value, str):
            names[node.targets[0].id] = value
    raise SystemExit(f"replay_ring: no SYSTEM in hooks/wants_input.py at {ref}")


def classify(text, transcript, system=None):
    """This checkout's classify(), with system in place of its prompt when given (passed, not
    swapped into the module: the calls run on four threads)."""
    return wants_input.classify({"last_assistant_message": text, "transcript_path": transcript},
                                system)


def flat(text, width=160):
    return " ".join(text.split())[-width:]


def main():
    state = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--ring", default=os.path.join(state, "dotclaude", "ring.log"))
    ap.add_argument("--since", default="2026-11-30", help="first ring.log day (default 2026-11-30)")
    ap.add_argument("--against", default="main", help="git ref whose prompt is the old one")
    ap.add_argument("--check", type=int, metavar="N",
                    help="only rerun N ring.log cases with --against's prompt and compare")
    ap.add_argument("--code-only", action="store_true", help="no API calls: rerun the code read")
    ap.add_argument("--synthetic-only", action="store_true",
                    help="only SYNTHETIC, with this checkout's prompt (one call per case)")
    ap.add_argument("--ring-only", action="store_true", help="the full replay without SYNTHETIC")
    ap.add_argument("--old", action="store_true",
                    help="with --synthetic-only: use --against's prompt instead")
    ap.add_argument("--config", default=os.path.expanduser("~/.claude"))
    ap.add_argument("--out", default=os.path.expanduser("~/scratch/wait-glyph"))
    args = ap.parse_args()
    old_system = system_at(args.against)
    print(f"prompt: this checkout's is {'the same as' if old_system == wants_input.SYSTEM else 'not'}"
          f" {args.against}'s")

    if args.synthetic_only:
        system = old_system if args.old else None
        with ThreadPoolExecutor(4) as ex:
            got = list(ex.map(lambda s: classify(s[0], None, system), SYNTHETIC))
        who = f"{args.against}'s prompt" if args.old else "this checkout"
        print(f"SYNTHETIC ({len(SYNTHETIC)} labelled): {who} gets "
              f"{sum(g[0] != s[1] for g, s in zip(got, SYNTHETIC))} wrong")
        for s, g in zip(SYNTHETIC, got):
            if g[0] != s[1]:
                print(f"  want {s[1]:<3} got {g[0]:<5} {g[1]:<10} {flat(s[0], 120)}")
        return

    stops = ring_stops(args.ring, args.since)
    found = resolve(stops, args.config)
    print(f"{len(stops)} ring.log stops since {args.since}, {len(found)} replies found")

    if args.code_only:
        moved = 0
        for when, logged, reason, sid in stops:
            if (when, sid) not in found or reason not in ("haiku", "wait-you", "wait-other"):
                continue
            got = wants_input.code_verdict(found[(when, sid)][0])
            new = got[1] if got else "haiku"
            if new != reason:
                moved += 1
                print(f"  {reason:>10} -> {new:<10} {sid} {flat(found[(when, sid)][0], 120)}")
        print(f"{moved} stops whose code read moved")
        return

    cases, seen = [], set()
    for when, logged, reason, sid in stops:
        if reason != "haiku" or (when, sid) not in found:
            continue
        text, transcript = found[(when, sid)]
        if text in seen:
            continue
        seen.add(text)
        cases.append((when, logged, sid, text, transcript))
    if args.check:
        step = max(1, len(cases) // args.check)
        sample = cases[::step][:args.check]
        with ThreadPoolExecutor(4) as ex:
            got = list(ex.map(lambda c: classify(c[3], c[4], old_system), sample))
        same = sum(g[0] == c[1] for g, c in zip(got, sample))
        print(f"--check: {same} of {len(sample)} match ring.log with {args.against}'s prompt")
        for g, c in zip(got, sample):
            if g[0] != c[1]:
                print(f"  ring {c[1]} now {g}  {c[2]} {flat(c[3], 120)}")
        return

    with ThreadPoolExecutor(4) as ex:
        after = list(ex.map(lambda c: classify(c[3], c[4]), cases))
        synthetic = [] if args.ring_only else SYNTHETIC
        syn_new = list(ex.map(lambda s: classify(s[0], None), synthetic))
        syn_old = list(ex.map(lambda s: classify(s[0], None, old_system), synthetic))

    os.makedirs(args.out, exist_ok=True)
    out = os.path.join(args.out, time.strftime("replay-%Y%m%dT%H%M%S.jsonl"))
    with open(out, "w") as f:
        for c, a in zip(cases, after):
            f.write(json.dumps({"time": c[0], "session": c[2], "ring": c[1], "now": a[0],
                                "reason": a[1], "text": c[3]}) + "\n")
    ring = [c[1] for c in cases]
    now = [a[0] for a in after]
    print(f"\n{len(cases)} distinct haiku replies. ring.log: {ring.count('yes')} yes, "
          f"{ring.count('no')} no. This checkout: {now.count('yes')} yes, {now.count('no')} no,"
          f" {len(now) - now.count('yes') - now.count('no')} error.")
    print("\n-- flips (ring.log -> this checkout):")
    for c, a in zip(cases, after):
        if a[0] != c[1]:
            print(f"  {c[1]:>3} -> {a[0]:<5} {a[1]:<10} {c[2]} {flat(c[3])}")
    print("\n-- yes in this checkout:")
    for c, a in zip(cases, after):
        if a[0] == "yes":
            print(f"  {a[1]:<10} {c[2]} {flat(c[3])}")
    print(f"\n-- SYNTHETIC ({len(synthetic)} labelled): wrong with {args.against}'s prompt "
          f"{sum(o[0] != s[1] for o, s in zip(syn_old, synthetic))}, with this checkout's "
          f"{sum(n[0] != s[1] for n, s in zip(syn_new, synthetic))}")
    for s, o, n in zip(synthetic, syn_old, syn_new):
        if o[0] != s[1] or n[0] != s[1]:
            print(f"  want {s[1]:<3} old {o[0]:<5} new {n[0]:<5} {n[1]:<10} {flat(s[0], 120)}")
    print(f"\ndetails: {out}")


if __name__ == "__main__":
    main()
