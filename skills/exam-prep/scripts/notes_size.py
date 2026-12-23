#!/usr/bin/python3 -I
"""Measure the notes against their word caps (S35, 04-write step 4), from the hub root.

  notes_size.py [--root DIR] [--section N]

Reads notes/NN-<slug>.md (section N = int(NN)), PLAN.md's `- Notes: <N> minutes of reading` line
(`- Notes: none: caps only`, or no line, sets no total) and each section's `Words: <W>` ceiling in
_build/backbone.md, the first `Words:` in its block (its `## §N ...` heading to the next `## `,
the heading line included). Words are counted as assemble.py counts the Review view's
(reading_words: in math each run of letters or each number, elsewhere each token holding a letter
or digit) once HTML comments, `{#id .class}` attribute blocks and link targets are dropped, and read
at assemble.py's READING_RATE, imported rather than copied. A subsection runs from its `##` heading
to the next heading of that level or higher (a `###` inside it counts toward it; a `#` line inside
a code fence is no heading); its depth label is the first words of its `**Depth:**` line (S33), read
whitespace-normalised with a space after the colon, as the other readers read it,
and its cap is CAPS's for that label, whatever the hours.

Prints, per section, its words and minutes and its ceiling (or `no ceiling`), then each
subsection with no concise box (`no box`, a Must-know list and a Not on <exam> one aside), each
Know cold or Use one whose box comes before any text (`box first`: S34 puts a small case before
it), each subsection over its cap (id, label, words, cap, how far over), each subsection with no Depth line
(`cap unknown`, its words; a Must-know list, id ending -must-know, has no cap and isn't listed),
and the section over its ceiling. The ceiling holds what 03-backbone summed into it: the words of
the section's capped subsections (every `##` subsection but a -must-know one and one whose Depth
line reads `Not on <exam>`, which 04-write keeps uncut, FB-121), not the title, an intro, the
Must-know list or a Not on <exam> subsection, which still count in the section's words and minutes
(a Not on <exam> subsection over its own cap is still listed); last, the total against PLAN.md's
minutes. --section N measures notes file N alone and prints no total.

It warns, never blocks (FB-015): exit 0 whatever it finds, 2 on bad usage (no notes files, no
file for --section, a file that isn't UTF-8). Stdlib only."""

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

import argparse
import os
import re
import sys

# assemble.py sits beside this script; -I leaves the script's directory off sys.path.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import assemble  # noqa: E402

READING_RATE = assemble.READING_RATE  # one rate for the notes and the Review view
# Words a subsection may hold, by its S33 depth label (S35): from two sections rewritten in S34's
# form, which a later retro tunes on a whole course.
CAPS = {"Know cold": 550, "Use": 350, "Recognize": 120, "Not on <exam>": 150}
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")
BOX = re.compile(r"^\s*>\s*\*\*In short\s*:\s*\*\*")
HEAD_ID = re.compile(r"\{#([^\s}]+)[^}]*\}")
# Read on the whitespace-normalised line, a space after the colon, as assemble.py, fidelity.py, the
# chassis and verify_page.mjs read /^Depth: Not on \S/ on the rendered line's text.
DEPTH_LINE = re.compile(r"\*\*Depth:\*\* ((?:Know cold|Use|Recognize)\b|Not on \S)")
ATTR_BLOCK = re.compile(r"\{[#.][^{}\n]*\}")
LINK_TARGET = re.compile(r"\]\([^)\s]*\)")
NOTES_LINE = re.compile(r"^- Notes:(.*)$")
WORDS_LINE = re.compile(r"\bWords:\**\s*(\d[\d,]*)")


def count_words(text):
    """Words to read in Markdown text, counted as the Review view's are."""
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    text = LINK_TARGET.sub("]", ATTR_BLOCK.sub(" ", text))
    return assemble.reading_words(text)


def parse(text):
    """(title, [subsection]) for one notes file; a subsection is {"id", "label", "words", "box"},
    its label a CAPS key or None (no Depth line), its box None (no concise box), "first" (nothing
    but the Depth line before it) or "after"."""
    title, subs, cur, fence = "", [], None, False
    for line in text.splitlines():
        if FENCE.match(line):
            fence = not fence
        h = None if fence else HEADING.match(line)
        if h and len(h.group(1)) <= 2:
            if len(h.group(1)) == 1:
                title = title or HEAD_ID.sub("", h.group(2)).strip()
                cur = None
                continue
            m = HEAD_ID.search(h.group(2))
            cur = {"id": m.group(1) if m else HEAD_ID.sub("", h.group(2)).strip(), "label": None, "lines": []}
            subs.append(cur)
        if cur is None:
            continue
        cur["lines"].append(line)
        d = None if fence or cur["label"] else DEPTH_LINE.match(" ".join(line.split()))
        if d:
            cur["label"] = "Not on <exam>" if d.group(1).startswith("Not on") else d.group(1)
    for s in subs:
        lines = s.pop("lines")
        s["words"] = count_words("\n".join(lines))
        at = next((i for i, line in enumerate(lines) if BOX.match(line)), None)
        before = [line for line in lines[1:at] if line.strip() and not DEPTH_LINE.match(" ".join(line.split()))]
        s["box"] = None if at is None else "after" if before else "first"
    return re.sub(r"^§\d+\s+", "", title), subs


def ceilings(path):
    """{section number: its Words: ceiling} from the backbone, or None when there is no backbone."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        return None
    out, cur = {}, None
    for line in lines:
        m = re.match(r"^## §(\d+)\b", line)
        if m:
            cur = int(m.group(1))
        elif line.startswith("## "):
            cur = None
        w = WORDS_LINE.search(line) if cur is not None and cur not in out else None
        if w:
            out[cur] = int(w.group(1).replace(",", ""))
    return out


def plan_minutes(path):
    """(minutes or None, what PLAN.md says, in one line)."""
    try:
        with open(path, encoding="utf-8") as f:
            found = [m.group(1).strip() for m in map(NOTES_LINE.match, f.read().splitlines()) if m]
    except FileNotFoundError:
        return None, "no PLAN.md: caps only"
    if len(found) > 1:
        return None, f"PLAN.md has {len(found)} `- Notes:` lines, and one gives the minutes: caps only"
    if not found:
        return None, "PLAN.md has no `- Notes:` line: caps only"
    m = re.fullmatch(r"(\d+) minutes of reading", found[0])
    if m and int(m.group(1)) > 0:
        return int(m.group(1)), f"PLAN.md's Notes: {found[0]}"
    if re.fullmatch(r"none: \S.*", found[0]):
        return None, f"PLAN.md's Notes: {found[0]}"
    return None, (f"PLAN.md's `- Notes: {found[0]}` is neither `<N> minutes of reading` nor "
                  "`none: caps only`: caps only")


def pct(words, limit):
    return f"({round(100 * (words - limit) / limit)}% over)"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Measure the notes against their word caps (S35).")
    ap.add_argument("--root", default=".", help="the exam-prep root (default: the cwd)")
    ap.add_argument("--section", type=int, help="measure notes file N alone")
    args = ap.parse_args(argv)
    notes = os.path.join(args.root, "notes")
    files = sorted((int(m.group(1)), name) for name in (os.listdir(notes) if os.path.isdir(notes) else [])
                   for m in [assemble.NOTE.fullmatch(name)] if m)
    if not files:
        print(f"notes_size: no notes/NN-<slug>.md files under {args.root}", file=sys.stderr)
        return 2
    if args.section is not None:
        files = [f for f in files if f[0] == args.section]
        if not files:
            print(f"notes_size: no notes/{args.section:02d}-<slug>.md", file=sys.stderr)
            return 2
    texts = []
    for n, name in files:
        try:
            with open(os.path.join(notes, name), encoding="utf-8") as f:
                texts.append((n, name, f.read()))
        except UnicodeDecodeError:
            print(f"notes_size: notes/{name} isn't UTF-8 text", file=sys.stderr)
            return 2
    ceil = ceilings(os.path.join(args.root, "_build", "backbone.md"))
    if ceil is None:
        print("no _build/backbone.md: no section ceilings")
        ceil = {}
    total = 0
    for n, name, text in texts:
        title, subs = parse(text)
        words = count_words(text)
        total += words
        limit = ceil.get(n)
        print(f"§{n} {title} (notes/{name}): {words:,} words, {words / READING_RATE:.1f} min; "
              + (f"ceiling {limit:,}" if limit else "no ceiling"))
        for s in subs:
            cap = CAPS.get(s["label"])
            if s["box"] is None and not s["id"].endswith("-must-know") and s["label"] != "Not on <exam>":
                print(f"  no box: {s['id']} has no `> **In short:**` box (S34)")
            elif s["box"] == "first" and s["label"] in ("Know cold", "Use"):
                print(f"  box first: {s['id']}, {s['label']}: its small case comes before the box (S34)")
            if cap is None and not s["id"].endswith("-must-know"):
                print(f"  cap unknown: {s['id']} (no Depth line), {s['words']:,} words")
            elif cap is not None and s["words"] > cap:
                print(f"  over its cap: {s['id']}, {s['label']}, {s['words']:,} words, cap {cap:,} "
                      f"{pct(s['words'], cap)}")
        capped = sum(s["words"] for s in subs
                     if not s["id"].endswith("-must-know") and s["label"] != "Not on <exam>")
        if limit and capped > limit:
            print(f"  over its ceiling: {capped:,} words in its capped subsections, ceiling {limit:,} "
                  f"{pct(capped, limit)}")
    if args.section is None:
        minutes, said = plan_minutes(os.path.join(args.root, "PLAN.md"))
        line = f"Total: {total:,} words, {total / READING_RATE:.1f} min at {READING_RATE} words a minute; {said}"
        if minutes is not None:
            left = minutes - total / READING_RATE
            line += f": {abs(left):.1f} min {'to spare' if left >= 0 else 'over'}"
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
