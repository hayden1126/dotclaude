#!/usr/bin/python3 -I
"""Check the cram order (08-practice step 7, FB-157, its short plan FB-197), from the hub root.

  cram_check.py [practice/cram-order.md] [--notes _build/notes.html] [--plain]

The cram order is templates/cram-order.md.tmpl filled: a `# Cram order: <exam>` title, an intro
line naming the tiers' total (`<total> minutes in <N> tiers`), a `## Short plan (M min)` section
right after it, then tiers `## Tier N: <name> (M min)` numbered from 1, rows
`K. [§x.y Title](URL#id) (m min): <depth label>: the one thing` numbered from 1 across the tiers, the depth label (S33) the label's words alone (Know cold,
Use, Recognize or Not on <exam>), without the statement it rests on (a Must-know list's row, its id
ending -must-know or, with --plain, its title Must know, has no Depth line and so no label: it is
exempt from the label rules below; a label on it, as an order written before round 3 has, passes
with one WARN, MUST_KNOW_LABEL, naming the 10-polish box pass that drops it, FB-015), a `**Skip:**` line and a last `## Tonight` section with at
least one `- ` item. The short plan's rows take the tiers' row form and rules, are numbered on
their own from 1 and aren't in the intro's total; its M is at most SHORT_MAX (75) and its rows' sum,
it comes after the intro and before ## Tier 1, once, and holds at least one row, each section once, and a need in it is
an earlier short-plan row or on the Read already line (a tier's need, likewise, an earlier tier
row). It replaces the old `**Out of time?**` line, which must link a Must-know list
(`#sec-N-must-know`): an order with that line and no short plan was written before it and passes,
with one WARN (OLD_OUT_OF_TIME, FB-015) naming the 10-polish box pass that replaces it; one with
both fails, and one with neither. It fails, naming the line, when a tier's minutes aren't its rows' sum or the
intro's total and tier count aren't the tiers' (run B's two copies drifted apart on exactly
this), a tier has no rows, Tonight has no item, a row or tier is out of order or off the format
or outside a tier, a row has no depth label or more than its words while another row has one
(assemble.py's map would refuse it at step 7.4), a row repeats a section, another heading appears, a notes link's id isn't an
id in the assembled notes page, the notes links don't share one https:// base (the published
page), or a `{{` placeholder is left.
A row may end in its prerequisites, ` needs: [§x.y](URL#id), [§p.q](URL#id)` (FB-193): the earlier
subsections it relies on, from the backbone's concept order. Each one must be a section an earlier
row reads (same or earlier tier, earlier position) or one the `**Read already:**` line lists (at most
one such line: `nothing`, or the subsections the student has read, as links); otherwise the row
fails, naming the line and the need, with the fix: a row for it before this one, inside the tier's
budget, or this row starting at it. A need's link is a notes link like any other, so an id the
notes page lacks fails. A row with no needs list is a self-contained subsection, and passes.
An order for a student who learns from the lecture recordings (PLAN.md's `- Study: lectures`,
FB-031) may name the lecture plan in one line, `**Lecture plan:** practice/lecture-plan.md (<M> min
over <D> days)` (lecture_check.py checks that file): at most once, after the intro and before
## Short plan (with no short plan, before ## Tier 1), in that form. It is text the map leaves out.
With more than one day left, day lines sit in that same place, one per day (FB-201): `**Day N
(YYYY-MM-DD, M min):** rows A-B; then <practice paper> (P min)`, the rows (`row A` for one) or the
practice left out when the day has none. Days number from 1, dates rise, the days take the tier rows
in order, each once, from the first row still to read (a day that has passed has no line, so nothing
here tells a skipped first row from a read one) to the last, and M is the day's rows' and practice's
sum. The map leaves them out too.
Each line is checked right-stripped, so trailing whitespace never refuses a line's form.
A cram order in which no row carries a depth label was written before S33: it passes, with one
WARN line (PRE_S33, FB-015) naming 10-polish as the pass that adds the labels, and assemble.py's map shows
its rows without them, so a hub built before the rule still builds.
A notes link is any `](URL#id)` on any line. A title in double quotes after the URL passes only
on a line the map leaves out (the intro, ## Tonight): a line the map renders (a row, a tier or
short-plan heading, the Skip or Out of time line) fails on a titled link, as on any `](` the
map can't render. A practice line (PRACTICE_LINE: `**Then the mock:**` and its mock page, or `**Then timed
practice:** <set name and file or link> (<minutes> minutes, ...)`) links a paper or the mock page,
so no link in its paragraph is one, a fragment such as `#page=1` included: its first line and the
lines it wraps onto, up to a blank line, a heading, a numbered row or another `**Label:**` line
(PARAGRAPH_END). It is text the map leaves out. A link target holding a `#` in
any other form (angle brackets, a title in single quotes or parentheses), a link split across
lines, a raw <a> tag, a bare URL with a `#`, reference-style links and autolinks are refused, and
so is a reading row written as a bullet or indented.
The notes page's map renders the short plan, the tiers' names and rows, and the Skip and Out of
time lines; map_block, here, is the renderer assemble.py places, and check() runs it, so this
refuses exactly what the build would (K02): only text, **bold**, *italics*, `code`, \\( math \\)
and [text](URL#id) render, and a bracket that opens no link (`[D1 p.2]`) is text; any other
Markdown or a raw tag, a link with no `#id`, a MathJax macro that makes HTML (TEX_HTML) in the math,
a TODO-VERIFY, and a Skip or Out of time line that runs on past one line fail, naming the line.

With --plain, for plain-text notes (04-write step 6: no notes page, cross-references as text),
a row names its section as text, `K. §x.y Title (m min): the one thing`, an old Out of time line
names the Must-know lists, no notes link is allowed and no notes page is read; every other check
holds, a need and a Read already item named as text too (`needs: §x.y, §p.q`).

Exit 0 with a CRAM OK line, 1 on any failure, 2 when a file is missing or isn't UTF-8. Stdlib
only."""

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
import html
import html.parser
import os
import re
import sys

TITLE = re.compile(r"^# Cram order: \S")
TIER = re.compile(r"^## Tier (\d+): (.+) \((\d+) min\)$")
# The short plan (FB-197): one section right after the intro, its own rows, at most SHORT_MAX
# minutes.
SHORT = re.compile(r"^## Short plan \((\d+) min\)$")
SHORT_MAX = 75
# A practice line: a mock not taken yet, after the tier that prepares it, or the timed practice
# after the last tier: one line, for the first set PLAN.md's Timed practice line names (the staff practice
# papers first, then the sets not attempted, each group the most exam-like first) whose MANIFEST.md
# row isn't `attempted`, and none when none is left. Text, not a reading row: the map leaves it out.
# Any number passes, wherever it sits: an order with one per set still builds.
PRACTICE_LINE = re.compile(r"^\*\*Then (the mock|timed practice):\*\*")
# What ends a practice line's paragraph, a wrapped line's later lines exempt with its first: a blank
# line, a heading, a numbered row or another `**Label:**` line.
PARAGRAPH_END = re.compile(r"^\s*$|#|\d+\. |\*\*[^*]+:\*\*")
ROW = re.compile(r"^(\d+)\. \[§[\d.]+ [^\]]+\]\([^)\s#]*#([^)\s]+)\) \((\d+) min\): \S.*$")
PLAIN_ROW = re.compile(r"^(\d+)\. (§[\d.]+) [^\[\]]+? \((\d+) min\): \S.*$")
TARGET = re.compile(r"\]\(([^)]*)\)")
NOTES_LINK = re.compile(r"""^\s*([^\s#<>"'()]*)#([^\s#<>"'()]+)(?:\s+"[^"]*")?\s*$""")
OTHER_LINK = re.compile(r"\]\[[^\]]*\]|^\s*\[[^\]]+\]:\s*\S|(?<!\]\()<https?://[^>\s]+>")
INTRO = re.compile(r"\b(\d+) minutes in (\d+) tiers?\b")
# A row's text after its minutes: the depth label's words alone, a colon, the one thing (S33).
DEPTH = re.compile(r"(Know cold|Use|Recognize|Not on [^:]+): (\S.*)")
# A Must-know list has no Depth line (S33): its row, its link's id ending -must-know (plain-text
# notes: its section title Must know or Must-know), carries no label: it needs none. An order written
# before round 3 labelled it too: that passes with MUST_KNOW_LABEL, and the map drops the label.
PLAIN_MUST_KNOW = re.compile(r"^\d+\. §[\d.]+ Must[- ]know \(", re.I)


def must_know(t, key):
    """Whether the reading row t, its section key `#id` or (plain-text notes) `§x.y`, is a Must-know
    list's."""
    return key.endswith("-must-know") if key.startswith("#") else bool(PLAIN_MUST_KNOW.match(t))
# A row's prerequisites (FB-193), at its end after the one thing: `needs: ` and a list, a full stop
# allowed after it. A need is a notes link, its text the section number alone or with its title
# (plain-text notes: the number alone).
NEED = r"\[(§[\d.]+)(?: [^\]]+)?\]\([^)\s#]*#([^)\s]+)\)"
PLAIN_NEED = r"(§\d+(?:\.\d+)*)()"  # a full stop after the list ends the sentence, not the number
NEEDS = {False: re.compile(rf"(.*?\S)\s+needs: ({NEED}(?:, {NEED})*)\.?"),
         True: re.compile(rf"(.*?\S)\s+needs: ({PLAIN_NEED}(?:, {PLAIN_NEED})*)\.?")}
# What reads as a needs list, so one off the format is refused rather than read as the one thing.
NEEDS_HINT = re.compile(r"\bneeds:\s*\[?§", re.I)
READ = re.compile(r"^\*\*Read already:\*\*\s*(.*)$")
# The lecture plan line (FB-031): after the intro, before the short plan, once; text the map leaves
# out (blocks() never reads it).
LECTURE_PLAN = re.compile(r"^\*\*Lecture plan:\*\* practice/lecture-plan\.md \((\d+) min over (\d+) days?\)\.?$")
LECTURE_FORM = "**Lecture plan:** practice/lecture-plan.md (<M> min over <D> days)"
# A day line (FB-201): the tier rows and the practice paper of one day, in the lecture plan line's place.
DAY = re.compile(r"^\*\*Day (\d+) \((\d{4}-\d\d-\d\d), (\d+) min\):\*\* (?=\S)"
                 r"(?:rows? (\d+)(?:-(\d+))?)?(?:(?:(?<=\d); )?then (\S.*) \((\d+) min\))?\.?$")
DAY_FORM = "**Day N (YYYY-MM-DD, M min):** rows A-B; then <practice paper> (P min)"
NEEDS_FORM = {False: "needs: [§x.y](URL#id), [§p.q](URL#id)", True: "needs: §x.y, §p.q"}
# A cram order written before S33 carries no label on any row; it builds, with this warning.
PRE_S33 = ("no row carries an S33 depth label (Know cold, Use, Recognize or Not on <exam>): a cram "
           "order written before S33, so the map shows its rows without labels; a 10-polish pass "
           "adds them")
# A labelled cram order written before round 3 labelled its Must-know rows too; it builds, with this
# warning, and the map shows such a row's one thing alone.
MUST_KNOW_LABEL = ("a Must-know list's row carries no depth label: drop it, 10-polish box pass (line {}); "
                   "the map shows the row's one thing alone")
# A cram order written before the short plan carries the **Out of time?** line instead; it builds,
# with this warning.
OLD_OUT_OF_TIME = ("an **Out of time?** line and no ## Short plan section: a cram order written before "
                   "the short plan, which still builds; a 10-polish box pass replaces the line with "
                   "the section")

# The map's cram block, which assemble.py builds with map_block below (K02); check() runs the same
# renderer, so it refuses exactly what the build would. A row as the map reads it: its section's
# link text, its id and its text after the minutes.
CRAM_ROW = re.compile(r"^\d+\. \[(§[\d.]+ [^\]]+)\]\([^)\s#]*#([^)\s]+)\) \(\d+ min\): (.*)$")
# What one line may hold besides text: math, code, bold, a notes link and italics (bold tried
# first). A bracket not opening a link, `[D1 p.2]`, is text.
INLINE = re.compile(r"\\\((.*?)\\\)|`([^`]+)`|\*\*(.+?)\*\*|\[([^\[\]]+)\]\(([^)\s]*)\)"
                    r"|\*(?![\s*])([^*]*?[^\s*])\*")
UNRENDERED = re.compile(r"[*`\\]|\]\(|(?<!\w)_|_(?!\w)|<[A-Za-z/!?]")
# MathJax's html extension, autoloaded, turns these into links, styles, classes and ids that a tag
# walk never sees (assemble.py refuses them on the whole page; here, in a line's math).
TEX_HTML = re.compile(r"\\(?:href|style|class|cssId|data|mmlToken|require|bbox)(?![A-Za-z])")


def split_needs(text, plain=False):
    """(text, needs, ok) for a row's text after its minutes: the text before its needs list, the
    list as [(section number, key)], the key `#id` (plain-text notes: the number), or None when
    the row names none, and False when it holds a needs list off the format."""
    m = NEEDS[plain].fullmatch(text.strip())
    if m:
        items = re.findall(PLAIN_NEED if plain else NEED, m.group(2))
        return m.group(1), [(num, num if plain else f"#{i}") for num, i in items], True
    return text.strip(), None, not NEEDS_HINT.search(text)


def read_already(text, plain=False):
    """[(section number, key)] for a `**Read already:**` line's text after the label, or None when
    it is off the format: `nothing`, or the subsections as a needs list writes them."""
    text = text.strip().rstrip(".")
    if text == "nothing":
        return []
    _, needs, ok = split_needs(f"x needs: {text}", plain)
    return needs if ok and needs else None


class Ids(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        for k, v in attrs:
            if k == "id" and v:
                self.ids.add(v)


def notes_links(t):
    """[(base, id)] for the line's notes links, and what would hide one from that check: a link
    target holding a # in another form (angle brackets, a title in single quotes or parentheses),
    a link split across lines, a raw <a> tag, a bare URL with a #."""
    found, odd = [], []
    for target in TARGET.findall(t):
        if "#" in target:
            m = NOTES_LINK.match(target)
            if m:
                found.append(m.groups())
            else:
                odd.append(target)
    rest = TARGET.sub("]", t)
    if "](" in rest:
        odd.append("a link split across lines")
    if re.search(r"<a\b", rest, re.I):
        odd.append("a raw <a> tag")
    if re.search(r"(?<!<)https?://\S*#", rest):
        odd.append("a bare URL")
    return found, odd


def check_days(days, minutes):
    """The problems of the day lines [(line, DAY's match)] against the tier rows' minutes, in order."""
    bad, taken, last = [], None, None
    for k, (n, m) in enumerate(days, 1):
        day, date, total, first, end, _, practice = m.groups()
        if int(day) != k:
            bad.append(f"{n}: day {day} where day {k} belongs")
        try:
            at = datetime.date.fromisoformat(date)
        except ValueError:
            bad.append(f"{n}: {date} is no date")
        else:
            if last and at <= last:
                bad.append(f"{n}: {date} isn't after day {k - 1}'s {last}")
            last = at
        got = int(practice or 0)
        if first:
            a, b = int(first), int(end or first)
            if b < a:
                return bad + [f"{n}: rows {a}-{b} run backwards"]
            if b > len(minutes):
                return bad + [f"{n}: row {b} isn't in the tiers, which end at row {len(minutes)}"]
            if taken is not None and a != taken + 1:
                bad.append(f"{n}: the day starts at row {a}, where row {taken + 1} is next")
            got += sum(minutes[a - 1:b])
            taken = b
        if got != int(total):
            bad.append(f"{n}: the day says {total} min, its rows and practice sum to {got}")
    if taken is not None and taken < len(minutes):
        bad.append(f"{days[-1][0]}: the day lines stop at row {taken}, and the tiers end at row {len(minutes)}")
    return bad


def check(lines, ids, plain=False, warnings=None):
    """(problems, summary) for the cram order's lines against the notes page's ids; with plain,
    for plain-text notes, whose rows name their section as text. When no row carries a depth
    label (a cram order written before S33), PRE_S33 is appended to warnings (a list) instead of
    a problem per row; when some rows carry one, each row without one is a problem. A cram order
    with the old **Out of time?** line and no short plan appends OLD_OUT_OF_TIME to warnings, and one
    whose Must-know rows carry a label (written before round 3) MUST_KNOW_LABEL, once. lines are
    numbered()'s, right-stripped, as blocks() and map_block() take them too."""
    row_re, row_form = (PLAIN_ROW, "K. §x.y Title (m min): the one thing") if plain else \
        (ROW, "K. [§x.y Title](URL#id) (m min): the one thing")
    bad, links, tiers, short = [], [], [], None
    section, out_of_time, skip, intro, tonight = None, None, False, None, 0
    labelled, unlabelled, must_labelled = 0, [], []
    practice = False  # inside a practice line's paragraph
    read, read_line = {}, None
    lecture_line = None
    days = []
    # The short plan's rows and the tiers' are two reading lists: each numbers its rows from 1,
    # reads each section once, and meets a row's needs from its own earlier rows.
    lists = {"short": {"rows": 0, "seen": {}, "wants": []}, "tier": {"rows": 0, "seen": {}, "wants": []}}
    if not lines or not TITLE.match(lines[0][1]):
        bad.append(f"{lines[0][0] if lines else 1}: the file starts with its # Cram order: <exam> title")
    for k, (n, t) in enumerate(lines):
        if "{{" in t:
            bad.append(f"{n}: a {{{{ placeholder is left")
        # A practice line links a paper or the mock page, not the notes, so a `#` in its link
        # (`pe2.pdf#page=1`) is no notes link, on any line of its paragraph.
        if PRACTICE_LINE.match(t):
            practice = True
        elif PARAGRAPH_END.match(t):
            practice = False
        found, odd = ([], []) if practice else notes_links(t)
        links += [(n, base, i) for base, i in found]
        if plain and found:
            bad.append(f"{n}: a notes link, with plain-text notes: name the section as text, §x.y Title")
        if odd:
            bad.append(f"{n}: a notes link written ({odd[0]}): write [text](URL#id), a title only "
                       f'in double quotes')
        if OTHER_LINK.search(t):
            bad.append(f"{n}: a reference-style link or an autolink: write [text](URL#id)")
        if not tiers and intro is None and INTRO.search(t):
            intro = (n, int(INTRO.search(t).group(1)), int(INTRO.search(t).group(2)))
            if short is not None:  # the intro, read in the short plan's place: name the order
                bad.append(f"{short['line']}: the short plan comes before the intro (line {n}): it "
                           "comes right after the intro line")
        if t.startswith("**Out of time?**"):
            out_of_time = n
            if plain and "Must-know" not in t:
                bad.append(f"{n}: the Out of time line names no Must-know list")
            elif not plain and not any(i.endswith("-must-know") for _, i in found):
                bad.append(f"{n}: the Out of time line links no Must-know list (#sec-N-must-know)")
            continue
        if t.startswith("**Skip:**"):
            skip = True
        if t.startswith("**Lecture plan:**"):
            if lecture_line is not None:
                bad.append(f"{n}: a second **Lecture plan:** line (line {lecture_line}): keep one")
            elif not LECTURE_PLAN.match(t):
                bad.append(f"{n}: the lecture plan line is {LECTURE_FORM}")
            elif intro is None or short is not None or tiers or section is not None:
                bad.append(f"{n}: the **Lecture plan:** line comes after the intro line and before "
                           "## Short plan")
            lecture_line = lecture_line or n
            continue
        if t.startswith("**Day "):
            m = DAY.match(t)
            if not m:
                bad.append(f"{n}: a day line is {DAY_FORM}, the rows or the practice left out when the day has none")
            elif intro is None or short is not None or tiers or section is not None:
                bad.append(f"{n}: a day line comes after the intro line and before ## Short plan")
            else:
                days.append((n, m))
            continue
        r = READ.match(t)
        if r:
            items = read_already(r.group(1), plain)
            if read_line is not None:
                bad.append(f"{n}: a second **Read already:** line (line {read_line}): keep one")
            elif items is None:
                bad.append(f"{n}: the Read already line is **Read already:** nothing, or "
                           f"{NEEDS_FORM[plain].split(': ', 1)[1]}")
            else:
                read = {key: num for num, key in items}
            read_line = n if read_line is None else read_line
            continue
        if t.startswith("#") and k:
            m, s = TIER.match(t), SHORT.match(t)
            if m:
                if section == "tonight":
                    bad.append(f"{n}: a tier after ## Tonight")
                if int(m.group(1)) != len(tiers) + 1:
                    bad.append(f"{n}: tier {m.group(1)} where tier {len(tiers) + 1} belongs")
                tiers.append({"line": n, "minutes": int(m.group(3)), "rows": []})
                section = "tier"
            elif s:
                if short is not None:
                    bad.append(f"{n}: a second ## Short plan section (line {short['line']}): keep one")
                elif tiers or section == "tonight":
                    bad.append(f"{n}: the short plan after a tier: it comes right after the intro, "
                               "before ## Tier 1")
                if int(s.group(1)) > SHORT_MAX:
                    bad.append(f"{n}: the short plan is {s.group(1)} min: at most {SHORT_MAX}")
                short = short or {"line": n, "minutes": int(s.group(1)), "rows": []}
                section = "short"
            elif t.strip() == "## Tonight":
                section = "tonight"
            else:
                bad.append(f"{n}: a heading that is neither ## Short plan (M min), ## Tier N: <name> "
                           "(M min) nor ## Tonight")
                section = None
            continue
        if section == "tonight" and re.match(r"^- \S", t):
            tonight += 1
        if re.match(r"^\d+\. ", t) and section in ("tier", "short"):
            m = row_re.match(t)
            if not m:
                bad.append(f"{n}: a row is {row_form}")
                continue
            own = lists[section]
            own["rows"] += 1
            if int(m.group(1)) != own["rows"]:
                bad.append(f"{n}: row {m.group(1)} where row {own['rows']} belongs"
                           + (" (the short plan numbers its rows from 1)" if section == "short" else ""))
            text, needs, ok = split_needs(t.split(" min): ", 1)[1], plain)
            if not ok:
                bad.append(f"{n}: a needs list is `{NEEDS_FORM[plain]}`, at the row's end")
            name = m.group(2) if plain else f"#{m.group(2)}"
            if must_know(t, name):
                if DEPTH.fullmatch(text):  # an order written before round 3: warned, the map drops it
                    must_labelled.append(n)
            elif DEPTH.fullmatch(text):
                labelled += 1
            else:
                unlabelled.append(n)
            if name in own["seen"]:
                bad.append(f"{n}: {name} again (line {own['seen'][name][0]}): read each section once"
                           + (" in the short plan" if section == "short" else ""))
            own["wants"] += [(n, num, key, own["rows"]) for num, key in needs or []]
            own["seen"].setdefault(name, (n, own["rows"]))
            (short if section == "short" else tiers[-1])["rows"].append(int(m.group(3)))
        elif row_re.match(t):
            bad.append(f"{n}: a reading row outside a tier or the short plan")
        elif section in ("tier", "short") and (found or odd or "§" in t) and re.match(r"^\s*([-*+]|\d+\.)\s", t):
            bad.append(f"{n}: a row is {row_form}, numbered and unindented")
        elif section in ("tier", "short") and re.search(r"\(\d+ min\)", t):
            bad.append(f"{n}: a row is {row_form}, numbered `K.`")
    for which, own in lists.items():
        for n, num, key, row in own["wants"]:
            at = own["seen"].get(key)
            if key in read or (at and at[1] < row):
                continue
            what = num if plain else f"{num} ({key})"
            later = f" (line {at[0]} reads it later)" if at and at[1] > row else ""
            where = "the short plan's" if which == "short" else "the tier's"
            bad.append(f"{n}: needs {what}, which no earlier row reads and the **Read already:** line "
                       f"doesn't list{later}: add a row for {num} before it, inside {where} budget, or "
                       f"start this row at {num}")
    if labelled:
        bad += [f"{n}: no depth label (Know cold, Use, Recognize or Not on <exam>, its words alone, then "
                "a colon) before the one thing (S33), which the order's other rows carry" for n in unlabelled]
    elif unlabelled and warnings is not None:
        warnings.append(PRE_S33)
    if must_labelled and warnings is not None:
        warnings.append(MUST_KNOW_LABEL.format(", ".join(map(str, must_labelled))))
    if not tiers:
        bad.append("no ## Tier N: <name> (M min) heading")
    for tier in tiers:
        got = sum(tier["rows"])
        if not tier["rows"]:
            bad.append(f"{tier['line']}: a tier with no rows")
        elif got != tier["minutes"]:
            bad.append(f"{tier['line']}: the tier says {tier['minutes']} min, its rows sum to {got}")
    if short is not None:
        got = sum(short["rows"])
        if not short["rows"]:
            bad.append(f"{short['line']}: a short plan with no rows")
        elif got != short["minutes"]:
            bad.append(f"{short['line']}: the short plan says {short['minutes']} min, its rows sum to {got}")
    bad += check_days(days, [m for tier in tiers for m in tier["rows"]])
    total = sum(t["minutes"] for t in tiers)
    if intro is None:
        bad.append("no intro line naming the total and the tiers (<total> minutes in <N> tiers)")
    elif (intro[1], intro[2]) != (total, len(tiers)):
        bad.append(f"{intro[0]}: the intro says {intro[1]} minutes in {intro[2]} tiers, the tiers make "
                   f"{total} minutes in {len(tiers)}")
    if short is not None and out_of_time is not None:
        bad.append(f"{out_of_time}: an **Out of time?** line beside the ## Short plan section (line "
                   f"{short['line']}), which replaces it: drop the line")
    elif out_of_time is not None and warnings is not None:
        warnings.append(OLD_OUT_OF_TIME)
    elif short is None and out_of_time is None:
        bad.append(f"no ## Short plan (M min) section, M at most {SHORT_MAX}, right after the intro")
    if not skip:
        bad.append("no **Skip:** line (write **Skip:** nothing, when nothing is skipped)")
    if section != "tonight":
        bad.append("the last section is ## Tonight")
    elif not tonight:
        bad.append("## Tonight has no - item")
    bases = sorted({base for _, base, _ in links})
    if len(bases) > 1:
        bad.append(f"the notes links use {len(bases)} bases ({', '.join(b or '(none)' for b in bases)}): one, "
                   f"the published notes page")
    elif bases and not bases[0].startswith("https://"):
        bad.append(f"the notes links' base {bases[0] or '(none)'} isn't the published page's https:// URL")
    bad += [f"{n}: #{i} isn't an id in the notes page" for n, _, i in links if i not in ids]
    if not plain:
        map_block(lines, bad)  # what the notes page's map can't render, by the build's own renderer
    tail = "sections named as text" if plain else f"{len(links)} links into the notes"
    head = f"{len(days)} days; " if days else ""
    head += f"short plan {len(short['rows'])} rows, {short['minutes']} min; " if short else ""
    return bad, f"{head}{len(tiers)} tiers, {lists['tier']['rows']} rows, {total} min; {tail}"


def numbered(text):
    """The text's (line number, line) pairs, each line right-stripped, as check(), blocks() and
    map_block() read them: trailing whitespace never refuses a line's form, nor drops a heading's
    rows from the map."""
    return [(n, t.rstrip()) for n, t in enumerate(text.splitlines(), 1)]


def blocks(lines):
    """The parts the notes page's exam-day map shows, from a cram order check() passed (assemble.py
    renders them): {"short": (minutes, [(line, row text)], heading line) or None, "tiers": [(name,
    minutes, [(line, row text)], heading line)], "skip": (line, text) or None, "out_of_time": (line,
    text) or None}. A
    row's text is the whole `K. [...](...) (m min): ...` line; mock and timed-practice lines, the
    intro and ## Tonight are left out."""
    short, tiers, skip, out_of_time, section = None, [], None, None, None
    for n, t in lines:
        if t.startswith("**Out of time?**"):
            out_of_time = (n, t)
            continue
        if t.startswith("**Skip:**"):
            skip = (n, t)
            continue
        if PRACTICE_LINE.match(t):
            continue
        m, s = TIER.match(t), SHORT.match(t)
        if m:
            tiers.append((m.group(2), int(m.group(3)), [], n))
            section = "tier"
            continue
        if s:
            short = (int(s.group(1)), [], n)
            section = "short"
            continue
        if t.strip() == "## Tonight":
            section = "tonight"
            continue
        if section in ("tier", "short") and ROW.match(t):
            (short if section == "short" else tiers[-1])[1 if section == "short" else 2].append((n, t))
    return {"short": short, "tiers": tiers, "skip": skip, "out_of_time": out_of_time}


def inline(text, where, problems):
    """One cram-order line's Markdown as the map's HTML: text escaped, **bold**, *italics*, `code`,
    \\( math \\) and [text](URL#id) (as <a class="xref" href="#id">) rendered and a bracket not
    opening a link kept as text; anything else is appended to problems, naming where."""
    out, last = [], 0

    def plain(s):
        bad = UNRENDERED.search(s)
        if bad:
            problems.append(f"{where}: `{bad.group(0)}` in {s.strip()[:40]!r}: the map renders only "
                            "text, **bold**, *italics*, `code`, \\( math \\), [text](URL#id) links and "
                            "[bracketed] text")
        return html.escape(s, quote=False)
    for m in INLINE.finditer(text):
        out.append(plain(text[last:m.start()]))
        math, code, bold, label, target, italic = m.groups()
        if math is not None:
            tex = TEX_HTML.findall(math)
            if tex:
                problems.append(f"{where}: MathJax macros that make HTML: {', '.join(sorted(set(tex)))}")
            out.append("\\(" + html.escape(math, quote=False) + "\\)")
        elif code is not None:
            out.append("<code>" + html.escape(code, quote=False) + "</code>")
        elif bold is not None:
            out.append("<strong>" + inline(bold, where, problems) + "</strong>")
        elif italic is not None:
            out.append("<em>" + inline(italic, where, problems) + "</em>")
        elif "#" in target:
            ref = target.split("#", 1)[1]
            out.append(f'<a class="xref" href="#{html.escape(ref, quote=True)}">'
                       + inline(label, where, problems) + "</a>")
        else:
            problems.append(f"{where}: a link with no #id ({target}): the map links only into the notes")
        last = m.end()
    out.append(plain(text[last:]))
    return "".join(out)


def map_item(t, where, labels, problems):
    """One reading row's <li> in the map: the one thing in <b>, the section as an a.xref, the depth
    label in parentheses, its needs (FB-193) after it; None for a row check() refuses (no label
    while others carry one)."""
    m = CRAM_ROW.match(t)
    if not m:
        return None
    text, needs, _ = split_needs(m.group(3))
    d = DEPTH.fullmatch(text)
    if m.group(2).endswith("-must-know"):  # a Must-know list's row shows no label; an old one drops
        label, thing = None, d.group(2) if d else text
    elif not labels:
        label, thing = None, text
    elif d:
        label, thing = d.group(1), d.group(2)
    else:
        return None
    thing = thing[:-1] if thing.endswith(".") else thing
    return (f'        <li><b>{inline(thing, where, problems)}</b> → <a class="xref" '
            f'href="#{html.escape(m.group(2), quote=True)}">{inline(m.group(1), where, problems)}'
            "</a>" + (f" ({html.escape(label, quote=False)})" if label else "")
            + (" · needs " + ", ".join(f'<a class="xref" href="#{html.escape(k[1:], quote=True)}">'
                                       f"{html.escape(num, quote=False)}</a>" for num, k in needs)
               if needs else "") + "</li>")


def map_block(lines, problems):
    """The map's cram block (assemble.py places it): a div.ecram holding the short plan's .eq, then
    one .eq per tier, and an .edrill with the Skip line (and the Out of time line of an order
    written before the short plan). What it can't render goes to problems by line: Markdown beyond
    inline()'s, a TODO-VERIFY (in a row, a tier's heading or the Skip or Out of time line), and a
    Skip or Out of time line that runs on past one line."""
    parts = blocks(lines)
    following = dict(lines)
    every = [t for _, t in (parts["short"] or (0, [], 0))[1]] + [t for _, _, rows, _ in parts["tiers"] for _, t in rows]
    # Written before S33: no row has a label, and the map shows none (check() warned).
    labels = any(DEPTH.fullmatch(split_needs(m.group(3))[0]) for m in map(CRAM_ROW.match, every)
                 if m and not m.group(2).endswith("-must-know"))

    def group(head, line, rows):
        if "TODO-VERIFY" in head:
            problems.append(f"{line}: a TODO-VERIFY is left (05-verify isn't done)")
        items = []
        for n, t in rows:
            if "TODO-VERIFY" in t:
                problems.append(f"{n}: a TODO-VERIFY is left (05-verify isn't done)")
            item = map_item(t, str(n), labels, problems)
            if item:
                items.append(item)
        return (f'      <div class="eq"><div class="eqh">{inline(head, str(line), problems)}</div><ul>\n'
                + "\n".join(items) + "</ul></div>")
    groups = []
    if parts["short"]:
        minutes, rows, line = parts["short"]
        groups.append(group(f"Short plan ({minutes} min)", line, rows))
    for k, (name, minutes, rows, line) in enumerate(parts["tiers"], 1):
        groups.append(group(f"Tier {k}: {name} ({minutes} min)", line, rows))
    drill = []
    for key in ("skip", "out_of_time"):
        if parts[key]:
            n, t = parts[key]
            if following.get(n + 1, "").strip():
                problems.append(f"{n + 1}: the {'Skip' if key == 'skip' else 'Out of time'} line runs on: "
                                "keep it to one line, so the map shows all of it")
            if "TODO-VERIFY" in t:
                problems.append(f"{n}: a TODO-VERIFY is left (05-verify isn't done)")
            drill.append(inline(t, str(n), problems))
    return ('<div class="ecram">\n    <div class="egrid">\n' + "\n".join(groups) + "\n    </div>\n"
            f'    <p class="edrill">{" ".join(drill)}</p>\n  </div>\n  ')


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check the cram order (08-practice).")
    ap.add_argument("cram", nargs="?", default=os.path.join("practice", "cram-order.md"))
    ap.add_argument("--notes", default=os.path.join("_build", "notes.html"))
    ap.add_argument("--plain", action="store_true",
                    help="plain-text notes (04-write step 6): no notes page; rows name their section as text")
    args = ap.parse_args(argv)
    texts = []
    for path in (args.cram,) if args.plain else (args.cram, args.notes):
        if not os.path.isfile(path):
            print(f"cram_check: no {path}", file=sys.stderr)
            return 2
        try:
            with open(path, encoding="utf-8") as f:
                texts.append(f.read())
        except UnicodeDecodeError:
            print(f"cram_check: {path} isn't UTF-8 text", file=sys.stderr)
            return 2
    lines = numbered(texts[0])
    while lines and not lines[0][1].strip():
        lines.pop(0)
    parser = Ids()
    if not args.plain:
        try:
            parser.feed(texts[1])
        except (AssertionError, NotImplementedError):  # html.parser's on a malformed <![ (before 3.10: the latter)
            print(f"cram_check: {args.notes}: a <![ section html.parser can't read", file=sys.stderr)
            return 2
    warnings = []
    bad, summary = check(lines, parser.ids, args.plain, warnings)
    for w in warnings:
        print(f"cram_check: WARN: {args.cram}: {w}", file=sys.stderr)
    for b in bad:
        print(f"cram_check: {args.cram}:{b}" if b[0].isdigit() else f"cram_check: {args.cram}: {b}",
              file=sys.stderr)
    if bad:
        return 1
    print(f"CRAM OK: {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
