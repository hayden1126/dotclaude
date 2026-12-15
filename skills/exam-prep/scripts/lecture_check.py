#!/usr/bin/python3 -I
"""Check the lecture plan (08-practice step 7, FB-031), from the hub root.

  lecture_check.py [practice/lecture-plan.md] [--notes _build/notes.html] [--plain]
                   [--cram practice/cram-order.md]

The lecture plan is templates/lecture-plan.md.tmpl filled, for a student who learns from the
lecture recordings (PLAN.md's `- Study: lectures`): a `# Lecture plan: <exam>` title, one intro line
`<N> lectures, <M> min at <speed>x over <D> days.`, then days `## Day D: <YYYY-MM-DD> (m min)`
numbered from 1, dates ascending, rows
`K. <YYYY-MM-DD> <lecture title> (<unit>): watch <start>-<end> (m min) | Depth: <label> | Given: <what the exam provides, or none> | Notes: [§x.y](URL#id)`
numbered from 1 across the days (the Notes field optional, several links joined by `, `), and a
last `## Skip` section with at least one `- <lecture or span>: <why>` item, or `- none`. Notes links
go only in a row's Notes field, and only those are read as notes links: a link in Given or under
## Skip (a formula sheet's PDF with `#page=2`, say) is never checked against the notes page or its
base. It fails, naming the line, when a second line has the intro's form; the intro's N isn't the
row count, its M the days' minutes summed or its D the day count; a day's minutes aren't its rows'
sum, or a day has no rows; a day or row is out of order or off the format, or a day's date isn't
after the one before; a time isn't `mm:ss` under an hour or `h:mm:ss` from an hour on (`62:03` and
`0:45:00` fail: write `1:02:03` and `45:00`), or a span's start isn't before its end; a row's
lecture date is after its day's date (a lecture is watched on or after the day it is given); a row's
minutes differ from its span divided by the speed by more than 1; two rows name the same lecture
(its date and title), on one day or across days, since a lecture has one row (both lines named); the
depth label isn't one of S33's (Know cold, Use, Recognize, Not on <exam>), its words alone (`Not on
Exam 2: skim` fails); Given is empty; a Notes field's link id isn't an id in the notes page, the
Notes fields' links don't share one https:// base (the published page), or a Notes field holds a
link in another form (cram_check.py's notes_links and OTHER_LINK, imported rather than copied, name
which); ## Skip is missing, not last, or holds no item; another heading appears; or a `{{`
placeholder is left.

When a cram order sits beside the plan (cram-order.md in the plan's folder, or the file --cram
names), it must carry the `**Lecture plan:** practice/lecture-plan.md (<M> min over <D> days)` line
(cram_check.py checks its form and place), and that line's M and D must equal the plan's intro: a
missing line, or minutes or days that differ, fails, naming both files' lines. With no cram order
beside it the plan passes alone; a --cram file that doesn't exist is a usage error. Each line of
the plan and the cram order is read right-stripped, so trailing whitespace never refuses a line.

With --plain, for plain-text notes (04-write step 6: no notes page), a row's Notes field names its
sections as text (`Notes: §x.y Title`, several joined by `, `, so a title holds no comma and no §),
a Notes field in another form or holding a link fails and no notes page is read; every other check
holds.

Exit 0 with a LECTURE PLAN OK line, 1 on any failure, 2 when a file is missing or isn't UTF-8, as
cram_check.py. Stdlib only."""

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
import datetime
import os
import re
import sys

# cram_check.py sits beside this script; -I leaves the script's directory off sys.path.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cram_check  # noqa: E402

TITLE = re.compile(r"^# Lecture plan: \S")
INTRO = re.compile(r"^(\d+) lectures?, (\d+) min at (\d+(?:\.\d+)?)x over (\d+) days?\.?$")
DAY = re.compile(r"^## Day (\d+): (\d{4}-\d{2}-\d{2}) \((\d+) min\)$")
# A row's first field: the lecture's date, title and unit, and the span to watch.
ROW = re.compile(r"^(\d+)\. (\d{4}-\d{2}-\d{2}) (\S.*?) \(([^()]+)\): watch (\d+(?::\d\d){1,2})-(\d+(?::\d\d){1,2})"
                 r" \((\d+) min\)$")
ROW_FORM = ("K. <YYYY-MM-DD> <lecture title> (<unit>): watch <start>-<end> (m min) | Depth: <label> | "
            "Given: <what the exam provides, or none> | Notes: [§x.y](URL#id)")
# The depth label (S33), its words alone, as cram_check.py reads it: `Not on <exam>` takes no more
# words after a colon (`Not on Exam 2: skim` fails).
DEPTH = re.compile(r"Know cold|Use|Recognize|Not on [^:|\s][^:|]*")
# A Notes field: one or more notes links, each a needs-list item's form (cram_check.py's NEED).
NOTES = re.compile(rf"{cram_check.NEED}(?:, {cram_check.NEED})*")
# With --plain, a Notes field names its sections as text: `§x.y Title` items joined by `, `, so a
# title holds no comma and no §.
PLAIN_NOTE = r"§\d+(?:\.\d+)* [^,§\s](?:[^,§]*[^,§\s])?"
PLAIN_NOTES = re.compile(rf"{PLAIN_NOTE}(?:, {PLAIN_NOTE})*")
SKIP_ITEM = re.compile(r"^- (none|\S.*?: \S.*)$")


def seconds(t):
    """A watch time's seconds: `m:ss` or `mm:ss` under an hour, `h:mm:ss` from an hour on; None for
    any other form."""
    parts = [int(p) for p in t.split(":")]
    if any(p >= 60 for p in parts[1:]):
        return None
    if len(parts) == 2:
        return parts[0] * 60 + parts[1] if parts[0] < 60 else None
    return parts[0] * 3600 + parts[1] * 60 + parts[2] if parts[0] >= 1 else None


def date(s):
    try:
        return datetime.date.fromisoformat(s)
    except ValueError:
        return None


def check_row(n, t, speed, plain, bad, links):
    """The row t's minutes, or None when it is off the format; its problems go to bad, its Notes
    field's notes links to links as (line, base, id). Only the Notes field holds notes links: a
    link in Given (a formula sheet's PDF, say) is not one."""
    fields = t.split(" | ")
    m = ROW.match(fields[0])
    rest = {}
    for f in fields[1:]:
        key, colon, value = f.partition(":")
        if colon and key in ("Depth", "Given", "Notes") and key not in rest:
            rest[key] = value.strip()
        else:
            rest = None
            break
    if not m or rest is None or list(rest)[:2] != ["Depth", "Given"] or len(fields) > 4:
        bad.append(f"{n}: a row is {ROW_FORM} (the Notes field optional)")
        return None
    if date(m.group(2)) is None:
        bad.append(f"{n}: {m.group(2)} isn't a date (YYYY-MM-DD)")
    start, end = seconds(m.group(5)), seconds(m.group(6))
    for raw, got in ((m.group(5), start), (m.group(6), end)):
        if got is None:
            bad.append(f"{n}: the time {raw} is mm:ss under an hour, h:mm:ss from an hour on")
    minutes = int(m.group(7))
    if start is not None and end is not None:
        if start >= end:
            bad.append(f"{n}: the span {m.group(5)}-{m.group(6)} starts at or after its end")
        elif speed and abs(minutes - (end - start) / 60 / speed) > 1:
            bad.append(f"{n}: the row says {minutes} min, its span at {speed:g}x takes "
                       f"{(end - start) / 60 / speed:.1f}")
    if not DEPTH.fullmatch(rest["Depth"].strip()):
        bad.append(f"{n}: the depth label is Know cold, Use, Recognize or Not on <exam>, its words "
                   "alone (S33)")
    if not rest["Given"].strip():
        bad.append(f"{n}: Given is empty: what the exam provides for it, or none")
    if "Notes" in rest:
        notes = rest["Notes"].strip()
        found, odd = cram_check.notes_links(notes)
        links += [(n, base, i) for base, i in found]
        if plain and (found or "](" in notes):
            bad.append(f"{n}: a link, with plain-text notes: name the section as text, §x.y Title")
        elif odd:
            bad.append(f"{n}: a notes link written ({odd[0]}): write [§x.y](URL#id)")
        if cram_check.OTHER_LINK.search(notes):
            bad.append(f"{n}: a reference-style link or an autolink: write [§x.y](URL#id)")
        if not notes:
            bad.append(f"{n}: Notes is empty: drop the field, or name the sections")
        elif plain and not found and "](" not in notes and not PLAIN_NOTES.fullmatch(notes):
            bad.append(f"{n}: Notes is §x.y Title, several joined by `, `, with plain-text notes")
        elif not plain and not NOTES.fullmatch(notes):
            bad.append(f"{n}: Notes is [§x.y](URL#id), several joined by `, `")
    return minutes


def check(lines, ids, plain=False):
    """(problems, summary) for the lecture plan's lines against the notes page's ids; with plain,
    for plain-text notes, whose rows name their sections as text."""
    bad, links, days = [], [], []
    intro, skip, skip_items, section = None, None, 0, None
    rows, seen = 0, {}
    if not lines or not TITLE.match(lines[0][1]):
        bad.append(f"{lines[0][0] if lines else 1}: the file starts with its # Lecture plan: <exam> title")
    for k, (n, t) in enumerate(lines):
        if "{{" in t:
            bad.append(f"{n}: a {{{{ placeholder is left")
        if not k:
            continue
        m = INTRO.match(t)
        if m and intro is not None:
            bad.append(f"{n}: a second intro line (line {intro[0]}): keep one")
            continue
        if m and not days:
            intro = (n, int(m.group(1)), int(m.group(2)), float(m.group(3)), int(m.group(4)))
            if intro[3] <= 0:
                bad.append(f"{n}: a speed of {m.group(3)}x")
            continue
        if t.startswith("#"):
            d = DAY.match(t)
            if d:
                if skip is not None:
                    bad.append(f"{n}: a day after ## Skip")
                if int(d.group(1)) != len(days) + 1:
                    bad.append(f"{n}: day {d.group(1)} where day {len(days) + 1} belongs")
                when = date(d.group(2))
                if when is None:
                    bad.append(f"{n}: {d.group(2)} isn't a date (YYYY-MM-DD)")
                elif days and days[-1]["date"] and when <= days[-1]["date"]:
                    bad.append(f"{n}: day {d.group(1)}'s date {d.group(2)} isn't after day "
                               f"{len(days)}'s ({days[-1]['date'].isoformat()})")
                days.append({"line": n, "minutes": int(d.group(3)), "rows": [], "date": when})
                section = "day"
            elif t.strip() == "## Skip":
                if skip is not None:
                    bad.append(f"{n}: a second ## Skip (line {skip}): keep one")
                skip = skip or n
                section = "skip"
            else:
                bad.append(f"{n}: a heading that is neither ## Day D: <YYYY-MM-DD> (m min) nor ## Skip")
                section = None
            continue
        if re.match(r"^\s*\d+\. ", t):
            if section != "day" or t != t.lstrip():
                bad.append(f"{n}: a row outside a day" if section != "day" else
                           f"{n}: a row is numbered and unindented")
                continue
            rows += 1
            if int(t.split(".", 1)[0]) != rows:
                bad.append(f"{n}: row {t.split('.', 1)[0]} where row {rows} belongs (rows run on across the days)")
            minutes = check_row(n, t, intro[3] if intro else None, plain, bad, links)
            if minutes is not None:
                days[-1]["rows"].append(minutes)
                m = ROW.match(t.split(" | ")[0])
                lecture = (m.group(2), m.group(3))
                given, day = date(m.group(2)), days[-1]
                if given and day["date"] and given > day["date"]:
                    bad.append(f"{n}: the lecture {m.group(2)} is after day {len(days)}'s date "
                               f"({day['date'].isoformat()}): a lecture is watched on or after the "
                               "day it is given")
                if lecture in seen:
                    bad.append(f"{n}: a second row for the lecture {lecture[0]} {lecture[1]} (line "
                               f"{seen[lecture]}): one row per lecture, never split across rows or days")
                seen.setdefault(lecture, n)
        elif section == "skip" and t.startswith("-"):
            if SKIP_ITEM.match(t):
                skip_items += 1
            else:
                bad.append(f"{n}: a Skip item is - <lecture or span>: <why>, or - none")
        elif section == "day" and re.search(r"\(\d+ min\)|\bwatch \d", t):
            bad.append(f"{n}: a row is {ROW_FORM}, numbered `K.`")
    if not days:
        bad.append("no ## Day D: <YYYY-MM-DD> (m min) heading")
    for day in days:
        got = sum(day["rows"])
        if not day["rows"]:
            bad.append(f"{day['line']}: a day with no rows")
        elif got != day["minutes"]:
            bad.append(f"{day['line']}: the day says {day['minutes']} min, its rows sum to {got}")
    total = sum(d["minutes"] for d in days)
    if intro is None:
        bad.append("no intro line (<N> lectures, <M> min at <speed>x over <D> days.) before ## Day 1")
    else:
        n, said_rows, said_min, _, said_days = intro
        if said_rows != rows:
            bad.append(f"{n}: the intro says {said_rows} lectures, the plan has {rows} rows")
        if said_min != total:
            bad.append(f"{n}: the intro says {said_min} min, the days sum to {total}")
        if said_days != len(days):
            bad.append(f"{n}: the intro says {said_days} days, the plan has {len(days)}")
    if skip is None:
        bad.append("no ## Skip section (- none, when nothing is skipped)")
    elif section != "skip":
        bad.append(f"{skip}: ## Skip is the last section")
    elif not skip_items:
        bad.append(f"{skip}: ## Skip has no item (- none, when nothing is skipped)")
    if not plain:
        bases = sorted({base for _, base, _ in links})
        if len(bases) > 1:
            bad.append(f"the notes links use {len(bases)} bases ({', '.join(b or '(none)' for b in bases)}): "
                       "one, the published notes page")
        elif bases and not bases[0].startswith("https://"):
            bad.append(f"the notes links' base {bases[0] or '(none)'} isn't the published page's https:// URL")
        bad += [f"{n}: #{i} isn't an id in the notes page" for n, _, i in links if i not in ids]
    speed = f" at {intro[3]:g}x" if intro else ""
    tail = "sections named as text" if plain else f"{len(links)} links into the notes"
    return bad, f"{rows} lectures, {total} min{speed} over {len(days)} days; {tail}"


def cram_line(plan, lines, cram, cram_lines):
    """The cram order's problems with its **Lecture plan:** line against the plan's intro."""
    intro = None
    for n, t in lines[1:]:
        if DAY.match(t):
            break
        m = INTRO.match(t)
        if m:
            intro = (n, int(m.group(2)), int(m.group(4)))
            break
    found = [(n, t) for n, t in cram_lines if t.startswith("**Lecture plan:**")]
    if not found:
        return [f"{cram}: no {cram_check.LECTURE_FORM} line, and {plan} is beside it: add the line, "
                "its minutes and days as the plan's intro gives them"]
    n, t = found[0]
    m = cram_check.LECTURE_PLAN.match(t)
    if not m:
        return [f"{cram}:{n}: the lecture plan line is {cram_check.LECTURE_FORM}"]
    if intro is None:
        return []  # the plan's own check names the missing intro
    said = (int(m.group(1)), int(m.group(2)))
    if said != intro[1:]:
        return [f"{cram}:{n}: the **Lecture plan:** line says {said[0]} min over {said[1]} days, "
                f"{plan}:{intro[0]}'s intro {intro[1]} min over {intro[2]} days"]
    return []


def numbered(text):
    """The text's (line number, line) pairs, each line right-stripped: trailing whitespace never
    refuses a line's form."""
    return [(n, t.rstrip()) for n, t in enumerate(text.splitlines(), 1)]


def read_text(path):
    """The file's text, or None after naming the problem (exit 2)."""
    if not os.path.isfile(path):
        print(f"lecture_check: no {path}", file=sys.stderr)
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except UnicodeDecodeError:
        print(f"lecture_check: {path} isn't UTF-8 text", file=sys.stderr)
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check the lecture plan (08-practice, FB-031).")
    ap.add_argument("plan", nargs="?", default=os.path.join("practice", "lecture-plan.md"))
    ap.add_argument("--notes", default=os.path.join("_build", "notes.html"))
    ap.add_argument("--plain", action="store_true",
                    help="plain-text notes (04-write step 6): no notes page; rows name their sections as text")
    ap.add_argument("--cram", help="the cram order whose **Lecture plan:** line must match the plan "
                                   "(default: cram-order.md beside the plan, when it exists)")
    args = ap.parse_args(argv)
    cram = args.cram
    if cram is None and os.path.isfile(os.path.join(os.path.dirname(args.plan), "cram-order.md")):
        cram = os.path.join(os.path.dirname(args.plan), "cram-order.md")
    texts = []
    for path in ((args.plan,) if args.plain else (args.plan, args.notes)) + ((cram,) if cram else ()):
        text = read_text(path)
        if text is None:
            return 2
        texts.append(text)
    lines = numbered(texts[0])
    while lines and not lines[0][1].strip():
        lines.pop(0)
    parser = cram_check.Ids()
    if not args.plain:
        try:
            parser.feed(texts[1])
        except (AssertionError, NotImplementedError):  # html.parser's on a malformed <![ (before 3.10: the latter)
            print(f"lecture_check: {args.notes}: a <![ section html.parser can't read", file=sys.stderr)
            return 2
    bad, summary = check(lines, parser.ids, args.plain)
    if cram:
        bad += cram_line(args.plan, lines, cram, numbered(texts[-1]))
        summary += "; the cram order's Lecture plan line matches"
    for b in bad:
        if cram and b.startswith(cram + ":"):
            print(f"lecture_check: {b}", file=sys.stderr)
        else:
            print(f"lecture_check: {args.plan}:{b}" if b[0].isdigit() else f"lecture_check: {args.plan}: {b}",
                  file=sys.stderr)
    if bad:
        return 1
    print(f"LECTURE PLAN OK: {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
