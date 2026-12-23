#!/usr/bin/env python3
r"""The notes against the checker: each worked example's Result compared by script, the rest listed.

exam-prep template compare-notes.py, baseline as of 2026-12-22; changes only via `12-retro`.
Copy it to _build/verify/compare_notes.py and fill the marked part. Run from the hub root:

  python3 -I _build/verify/compare_notes.py --self-test   first: exit 0 only on SELF-TEST OK
  python3 -I _build/verify/compare_notes.py               exit 0 only on NOTES MATCH

A worked example in notes/*.md is the blockquote that opens `> **Worked example N.K: <title>**
{#ex-...}` (class tags such as `.rv` may follow the id). It is compared with the `## ex-...:`
section of _build/verify/examples.out.md that has its id.

Its `**Result:**` paragraph is pasted from the checker, and only it can fail (FB-101, L50): the
example's Result paragraphs must be the checker's, character for character but for line breaks and
runs of spaces. So the checker prints each Result as the notes show it, in Markdown (a name in
backticks, math in LaTeX), and a change to one is made in examples.py and pasted again. A Result ends
at a blank line, a table, a code fence, a FIG marker's line, a heading or the Conclusion. A section that prints no Result
gets a CHECK line.

The rest is read for values and never fails, since a script can't tell a wrong number from a
formula's constant or quoted code. A value the checker's section doesn't print gets a CHECK line, and
whoever runs it settles each one (05-verify step 2). One the example leaves out gets a WARN line: an
example needn't print all the checker worked out. A value the checker prints, put in the wrong
place, gets no line: the section reviewer compares the steps and tables (05-verify step 3).
The values are numbers and names: a word NAME matches (`S`, `G2`), in backticks in the notes and
anywhere in the checker's output, and in math or a code fence only when the checker's section prints
it too. Left out: the heading line, `{#id}` anchors, citations (in the notes), link targets, FIG
markers, a `Step N` mention, a list number, a `§N.K`, "Worked example N.K" or "Fig N.K" mention, a
unit such as I/O, a letter with a plus sign (an A+ grade), and a table's index column (headed Step,
#, i, iteration or round).

An `ex-` section that holds only its id line (a writer-built example, a proof or a sketch, with
nothing for examples.py to compute) is not compared: its example prints as REVIEWER-CHECKED, and
the section reviewer checks its values, redoing its working (05-verify step 3).

A `value-<slug>` section fills a TODO-VERIFY outside any worked example: FILLED names the notes
file each was copied into. Each of the section's `**Result:**` lines (the whole section when it has none)
must appear in that file, its values in the same order, or it fails. A small case's numbers (STYLE S34) are such
a section, one Result line per count. A `value-` section FILLED lacks, an `ex-`
section no worked example carries, a worked example with no section, and a TODO-VERIFY left in
the notes each fail too.

On a page of its own (FB-183) a finished exam's notes sit one level down, in notes/<old-slug>/,
while examples.out.md keeps its sections. An `ex-` section only such a file's worked example
carries, and a `value-` section whose FILLED file is one of them (named by its path there, or by
the top-level path it moved from), is archived: it prints `ARCHIVED <id>: in notes/<slug>/`, is
not compared and never fails. An id in neither place still fails.

--self-test plants the two errors a hand-written comparison once passed, a changed number and
two swapped entries of a visit order, into the checker's Results, in an in-memory copy of a built-in
sample's and of the hub's, so the notes no longer match. It passes only when the clean sample matches
and each plant is caught. A plant that leaves its copy unchanged fails as PLANT DID NOTHING: a no-op
replace once passed vacuously. A hub with nowhere to plant one (no Result that prints a number, or
two values of a kind in a row) prints SKIP."""
import glob
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HUB = os.path.dirname(os.path.dirname(HERE))
OUT_PATH = os.path.join(HERE, "examples.out.md")

# ---- Fill in: each value- section of examples.out.md, with the notes file its value was copied
# into (STATUS's TODO-VERIFY list says which), e.g. {"value-code-count": "notes/01-counting.md"}.
FILLED = {}
# A name in a trace: one capital, then digits or a prime (S, G2, A'). Widen it when the course
# names states otherwise (q0, AB), and keep ordinary words out of it.
NAME = re.compile(r"[A-Z][0-9]*'?")

EXAMPLE = re.compile(r"^\s*>\s*\*\*Worked example\s+[\d.]+\s*:.*?\{#(ex-[\w-]+)(?:\s+\.[\w-]+)*\s*\}")
SECTION = re.compile(r"^## ((?:ex|value)-[\w-]+)\s*:")
SUBSECTION = re.compile(r"^##\s+(\d+(?:\.\d+)*)\s")
CONCLUSION = re.compile(r"^(?:\s*>)*\s*\*\*Conclusion:\*\*")
RESULT = re.compile(r"^(?:\s*>)*\s*\*\*Result:\*\*")
SEPARATOR = re.compile(r"^(?:\s*>)*\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?\s*$")
QUOTE = re.compile(r"^(?:\s*>)+")
HEADING = re.compile(r"^(?:\s*>)*\s*#{1,6}\s")
COMMENT = re.compile(r"^(?:\s*>)*\s*<!--")  # a FIG marker's line
TABLE_ROW = re.compile(r"^(?:\s*>)*\s*\|")
PIPE = re.compile(r"(?<!\\)\|")
INDEX_HEADS = {"step", "#", "i", "iter", "iteration", "round"}
TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_']*|(?:(?<![\w)\]}])-)?\d+(?:\.\d+)?")
# Where the notes write a name as a name: backticks. In math or a fence it is loose (counted()).
TICKS = re.compile(r"`[^`]*`")
MATH = re.compile(r"\\\(.*?\\\)|\\\[.*?\\\]")
FENCE = re.compile(r"^(?:\s*>)*\s*(?:```|~~~)")
# A citation, [D5 p.23], wrapped over a line or not; code comes first, so a list in it stays.
CITATION = re.compile(r"(?s:```.*?```)|`[^`\n]*`|"
                      r"(?P<cited>(?<!\\)\[[A-Za-z][\w.-]*\s[^\]\n]*(?:\n[^\]\n]*)?\](?!\())")
QUOTED = re.compile(r"(?<![\w'])'([^'\s]+)'(?!\w)")  # a printed list's 'S', never a prime, A'
# Spans that hold no value, blanked to spaces so every offset still points into the file.
NOT_VALUES = [
    QUOTE,
    re.compile(r"\{#[^}]*\}"),                                # anchors
    re.compile(r"\]\([^)]*\)"),                               # link targets (the text stays)
    re.compile(r"<!--.*?-->"),                                # FIG markers
    re.compile(r"§\s?\d+(?:\.\d+)*"),                         # section mentions
    re.compile(r"\b(?:Worked example|Fig\.?|Figure)\s+\d+(?:\.\d+)*"),
    re.compile(r"\bSteps?\s+\d+"),                            # a Step N label or mention
    re.compile(r"\bI/Os?\b"),                                 # a unit, not the names I and O
    re.compile(r"\b[A-Z]\+(?=[ -][a-z])"),                    # a letter with a plus sign, A+ grade
    re.compile(r"^\s*(?:\d+[.)]|[-*+])\s+"),                  # a list marker
]


class Atom:
    """One value: `n:25` or `w:S`, with where it stands (1-based line, offsets in that line);
    loose is True for a name in math or a fence."""

    def __init__(self, value, line, start, end, loose=False):
        self.value, self.line, self.start, self.end, self.loose = value, line, start, end, loose


def counted(values, want):
    """The atoms that are values: all but a loose name which `want`, the checker's, doesn't hold."""
    return [a for a in values if not a.loose or a.value in want]


def number(tok):
    if "." in tok:
        tok = tok.rstrip("0").rstrip(".")
    return tok


def uncited(text):
    """The notes' `text` with each citation blanked, a wrapped one too, every offset, line and quote
    marker kept."""
    return CITATION.sub(lambda m: re.sub(r"[^\n>]", " ", m.group(0)) if m["cited"] else m.group(0),
                        text)


def blank(line):
    for pat in NOT_VALUES:
        line = pat.sub(lambda m: " " * len(m.group(0)), line)
    return line


def line_atoms(line, n, names_anywhere, loose=False):
    text = QUOTED.sub(r" \1 ", blank(line.replace("−", "-")))
    ticks = [m.span() for m in TICKS.finditer(text)]
    math = [m.span() for m in MATH.finditer(text)]
    out = []
    for m in TOKEN.finditer(text):
        tok = m.group(0)
        if tok[0].isdigit() or tok[0] == "-":
            out.append(Atom("n:" + number(tok), n, m.start(), m.end()))
        elif NAME.fullmatch(tok):
            if names_anywhere or any(a < m.start() < b for a, b in ticks):
                out.append(Atom("w:" + tok, n, m.start(), m.end()))
            elif loose or any(a < m.start() < b for a, b in math):
                out.append(Atom("w:" + tok, n, m.start(), m.end(), loose=True))
    return out


def blank_cells(line, cols):
    pipes = [m.start() for m in PIPE.finditer(line)]
    spans = [(pipes[k] + 1, pipes[k + 1]) for k in range(len(pipes) - 1)]
    for k in sorted(cols, reverse=True):
        if k < len(spans):
            a, b = spans[k]
            line = line[:a] + " " * (b - a) + line[b:]
    return line


def atoms(lines, first, names_anywhere):
    """The values of consecutive lines, the first numbered `first`; a table's header row and its
    index column left out."""
    out, index_cols, fence, display = [], set(), False, False
    for k, line in enumerate(lines):
        if FENCE.match(line):
            fence = not fence
            continue
        if fence or display or line.rstrip().endswith("\\["):
            display = not fence and "\\]" not in line
            out += line_atoms(line, first + k, names_anywhere, loose=True)
            continue
        if SEPARATOR.match(line):
            continue
        if TABLE_ROW.match(line):
            if k + 1 < len(lines) and SEPARATOR.match(lines[k + 1]):
                pipes = [m.start() for m in PIPE.finditer(line)]
                heads = [line[pipes[j] + 1:pipes[j + 1]].strip().strip("*").lower()
                         for j in range(len(pipes) - 1)]
                index_cols = {j for j, h in enumerate(heads) if h in INDEX_HEADS}
                continue
            line = blank_cells(line, index_cols)
        else:
            index_cols = set()
        out += line_atoms(line, first + k, names_anywhere)
    return out


def results(lines):
    """[(index of its first line, text)] for each Result paragraph that holds any, its label and
    quote marks off and its spacing evened out."""
    out, on = [], False
    for k, line in enumerate(lines):
        text = QUOTE.sub("", line)
        if RESULT.match(line):
            out.append((k, text.split("**Result:**", 1)[1]))
            on = True
        elif on and text.strip() and not any(p.match(line) for p in (CONCLUSION, TABLE_ROW, FENCE, HEADING, COMMENT)):
            out[-1] = (out[-1][0], out[-1][1] + " " + text)
        else:
            on = False
    return [(k, " ".join(text.split())) for k, text in out if text.strip()]


class Block:
    """One worked example in a notes file: its values, and its Result paragraphs."""

    def __init__(self, path, ex_id, sub, line, lines, raw):
        self.path, self.id, self.sub, self.line = path, ex_id, sub, line
        self.values = atoms(lines, line + 1, False)
        self.results = [(line + 1 + k, text) for k, text in results(raw)]


def blocks(path, text):
    raw, lines = text.split("\n"), uncited(text).split("\n")
    sub, i = "?", 0
    while i < len(lines):
        m = SUBSECTION.match(lines[i])
        if m:
            sub = m.group(1)
        m = EXAMPLE.match(lines[i])
        if not m:
            i += 1
            continue
        j = i + 1
        while j < len(lines) and lines[j].lstrip().startswith(">"):
            j += 1
        yield Block(path, m.group(1), sub, i + 1, lines[i + 1:j], raw[i + 1:j])
        i = j


def checker_sections(out_text):
    secs, cur, fence = {}, None, False
    for line in out_text.split("\n"):
        m = SECTION.match(line)
        if m:
            cur, fence = m.group(1), False
            secs[cur] = []
        elif re.match(r"##? ", line) and not fence:
            cur = None
        elif cur:
            fence ^= bool(FENCE.match(line))
            secs[cur].append(line)
    return secs


def show(values):
    more = " ..." if len(values) > 12 else ""
    return ", ".join(v[2:] for v in values[:12]) + more


def contains(have, want):
    n = len(want)
    return any(have[k:k + n] == want for k in range(len(have) - n + 1))


def compare_example(block, checker_lines, listed):
    """What fails in one worked example, a line each; its CHECK and WARN lines go on `listed`."""
    at = f"§{block.sub} {block.id}"
    line = block.results[0][0] if block.results else block.line
    ours, theirs = [[text for _, text in found] for found in (block.results, results(checker_lines))]
    out = []
    if not theirs:
        listed.append(f"CHECK {block.path}:{line} {at}: the checker's section prints no Result, so "
                      "the example's isn't compared")
    elif ours != theirs:
        out.append(f"{block.path}:{line} {at}: the Result reads \"{' / '.join(ours)}\", where the "
                   f"checker's is \"{' / '.join(theirs)}\": paste it")
    want = [a.value for a in atoms(checker_lines, 1, True)]
    unsure = {}
    for a in counted(block.values, want):
        if a.value not in want:
            unsure.setdefault(a.line, []).append(a.value)
    listed += [f"CHECK {block.path}:{n} {at}: the notes print {show(vs)}, which the checker's "
               "section doesn't" for n, vs in unsure.items()]
    printed = {a.value for a in block.values}
    left = [v for v in dict.fromkeys(want) if v not in printed]
    if left:
        listed.append(f"WARN  {block.path}:{block.line} {at}: the notes leave out {show(left)}, "
                      "which the checker prints")
    return out


def id_only(lines):
    """True for a section that holds only its id line: a writer-built example, nothing computed."""
    return not any(l.strip() for l in lines)


def archived(notes, old_notes, secs, filled):
    """{section id: its notes/<slug>/ folder} for each section of a finished exam, whose notes sit
    in `old_notes` ({path: text}, one level down): an `ex-` id a worked example there carries and
    none in `notes` does, and a `value-` id whose FILLED path is there, or was a top-level file
    that moved there."""
    here = {b.id for path in notes for b in blocks(path, notes[path])}
    out = {}
    for path in sorted(old_notes):
        folder, name = path.rsplit("/", 1)
        ids = {b.id for b in blocks(path, old_notes[path])} - here
        ids |= {sid for sid, at in filled.items()
                if at == path or (at == f"notes/{name}" and at not in notes)}
        for sid in ids & set(secs):
            out.setdefault(sid, folder + "/")
    return out


def compare(notes, out_text, filled, checked=None, old=()):
    """Every failure between the notes ({path: text}) and examples.out.md, a line each. A
    worked example whose section holds only its id line is not compared; it goes on `checked`, with
    the CHECK and WARN lines.
    The sections in `old` (archived()) are skipped."""
    problems = []
    secs = checker_sections(out_text)
    seen = set()
    for path in sorted(notes):
        for n, line in enumerate(notes[path].split("\n"), 1):
            if "TODO-VERIFY" in line:
                problems.append(f"{path}:{n}: TODO-VERIFY left: fill it from a value- section")
        for b in blocks(path, notes[path]):
            seen.add(b.id)
            if b.id not in secs:
                problems.append(f"{path}:{b.line} §{b.sub} {b.id}: NO CHECKER SECTION: "
                                f"examples.out.md has no ## {b.id}")
            elif id_only(secs[b.id]):
                if checked is not None:
                    checked.append(f"{path}:{b.line} §{b.sub} {b.id}: REVIEWER-CHECKED: its "
                                   "examples.out.md section holds only its id line, so nothing "
                                   "is compared")
            else:
                problems += compare_example(b, secs[b.id], [] if checked is None else checked)
    for sid, lines in secs.items():
        if sid in old:
            continue
        if sid.startswith("ex-") and sid not in seen:
            problems.append(f"examples.out.md {sid}: NOT IN THE NOTES: no worked example "
                            f"carries {{#{sid}}}")
        elif sid.startswith("value-"):
            if sid not in filled:
                problems.append(f"examples.out.md {sid}: NOT IN FILLED: name the notes file "
                                "its value was copied into")
                continue
            path = filled[sid]
            if path not in notes:
                problems.append(f"FILLED {sid}: no notes file {path}")
                continue
            printed = atoms(uncited(notes[path]).split("\n"), 1, False)
            for result in [[l] for l in lines if RESULT.match(l)] or [lines]:
                want = [a.value for a in atoms(result, 1, True)]
                if not want:
                    problems.append(f"examples.out.md {sid}: no value to compare")
                elif not contains([a.value for a in counted(printed, want)], want):
                    problems.append(f"{path} {sid}: the file doesn't print {show(want)}, in that "
                                    "order")
    for sid in sorted(set(filled) - set(secs)):
        problems.append(f"FILLED {sid}: examples.out.md has no such section")
    return problems


# ---- Self-test ------------------------------------------------------------------------------

SAMPLE_NOTES = {"notes/01-sample.md": r"""# §1 Sample

## 1.1 Breadth-first search {#sec-1-bfs}

> **Worked example 1.1: BFS from `S`** {#ex-1-bfs}
> Setup: edges `S`-`A`, `S`-`B`, `A`-`G`, `B`-`G`; ties alphabetical [D1 p.4].
> Step 1: expand `S`; the frontier is `A`, `B`.
> Step 2: expand `A`; the frontier is `B`, `G`.
> Step 3: expand `B`; `G` is on the frontier already.
> Step 4: expand `G`, the goal.
>
> | Step | Expanded | Depth |
> | --- | --- | --- |
> | 1 | `S` | 0 |
> | 4 | `G` | 2 |
>
> **Result:** visit order `S`, `A`, `B`, `G`; distance 2.
> **Conclusion:** BFS reaches `G` at distance 2.

> **Worked example 1.2: Why BFS finds the fewest edges** {#ex-1-why}
> Every node at depth 1 leaves the frontier before any at depth 2, so `G` first appears at 2.

There are 17576 three-letter codes.
"""}
SAMPLE_OUT = """# Worked examples (generated by examples.py: rerun it, never edit this file)

## ex-1-bfs: BFS from S

Edges S-A, S-B, A-G, B-G; ties alphabetical.

| Step | Expanded | Frontier |
| --- | --- | --- |
| 1 | S | A, B |
| 2 | A | B, G |
| 3 | B | G |
| 4 | G | |

| Step | Expanded | Depth |
| --- | --- | --- |
| 1 | S | 0 |
| 4 | G | 2 |

**Result:** visit order `S`, `A`, `B`, `G`; distance 2.

## ex-1-why: Why BFS finds the fewest edges

## value-codes: three-letter codes

26^3

**Result:** 17576
"""
SAMPLE_FILLED = {"value-codes": "notes/01-sample.md"}


def splice(text, line, start, end, new):
    """`text` with one line's span [start, end) replaced by `new`."""
    lines = text.split("\n")
    lines[line - 1] = lines[line - 1][:start] + new + lines[line - 1][end:]
    return "\n".join(lines)


def plants(notes, out):
    """(line number, line, its values) for each Result line of the checker's that a worked example
    carries."""
    ids, cur = {b.id for path in notes for b in blocks(path, notes[path])}, None
    for n, line in enumerate(out.split("\n"), 1):
        m = SECTION.match(line)
        cur = m.group(1) if m else cur
        if cur in ids and RESULT.match(line):
            yield n, line, line_atoms(line, n, True)


def plant_number(notes, out):
    for n, line, values in plants(notes, out):
        for a in values:
            if a.value.startswith("n:"):
                old = line[a.start:a.end]
                return splice(out, n, a.start, a.end, old + "1"), f"examples.out.md:{n} {old} to {old}1"
    return None, "no Result prints a number"


def plant_swap(notes, out):
    """Two values of a kind in a row swapped, two names (a visit order's S, A) first."""
    for kind in ("w:", "n:"):
        for n, line, values in plants(notes, out):
            for x, y in zip(values, values[1:]):
                if x.value != y.value and x.value.startswith(kind) and y.value.startswith(kind):
                    left, right = line[x.start:x.end], line[y.start:y.end]
                    swapped = splice(out, n, y.start, y.end, left)
                    return (splice(swapped, n, x.start, x.end, right),
                            f"examples.out.md:{n} {left}, {right} to {right}, {left}")
    return None, "no Result prints two values of a kind in a row"


def self_test(hub_notes, hub_out):
    fails = []

    def report(ok, msg):
        print(f"{'PASS' if ok else 'FAIL'}  {msg}", flush=True)
        if not ok:
            fails.append(msg)

    clean = compare(SAMPLE_NOTES, SAMPLE_OUT, SAMPLE_FILLED)
    report(not clean, "the clean sample matches its checker output"
           + ("" if not clean else ": " + "; ".join(clean[:3])))
    corpora = [("sample", SAMPLE_NOTES, SAMPLE_OUT, SAMPLE_FILLED)]
    if hub_notes and hub_out is not None:
        corpora.append(("hub", hub_notes, hub_out, FILLED))
    else:
        print("SKIP  the hub: no notes/*.md or no examples.out.md yet")
    for name, notes, out, filled in corpora:
        base = set(compare(notes, out, filled))
        for what, planter in (("a changed number", plant_number),
                              ("a reordered sequence", plant_swap)):
            planted, where = planter(notes, out)
            if planted is None and name == "hub":
                print(f"SKIP  hub: nowhere to plant {what}: {where}", flush=True)
            elif planted is None:
                report(False, f"{name}: nowhere to plant {what}: {where}")
            elif planted == out:
                report(False, f"{name}: PLANT DID NOTHING: {what} at {where} left the copy "
                              "as it was")
            else:
                new = [p for p in compare(notes, planted, filled) if p not in base]
                report(bool(new), f"{name}: {what} at {where}: "
                       + (f"caught ({new[0]})" if new else "NOT CAUGHT"))
    print("SELF-TEST OK" if not fails else f"SELF-TEST FAILED: {len(fails)} of the checks")
    return 1 if fails else 0


def read_notes(*pattern):
    notes = {}
    for p in sorted(glob.glob(os.path.join(HUB, "notes", *pattern))):
        with open(p, encoding="utf-8") as f:
            notes[os.path.relpath(p, HUB).replace(os.sep, "/")] = f.read()
    return notes


def load():
    """(this exam's notes, the finished exams' one level down, examples.out.md or None)."""
    out = None
    if os.path.isfile(OUT_PATH):
        with open(OUT_PATH, encoding="utf-8") as f:
            out = f.read()
    return read_notes("*.md"), read_notes("*", "*.md"), out


def main(argv):
    notes, old_notes, out = load()
    if argv == ["--self-test"]:
        return self_test(notes, out)
    if argv:
        print("usage: compare_notes.py [--self-test]", file=sys.stderr)
        return 2
    if out is None:
        print("compare_notes.py: no _build/verify/examples.out.md: run examples.py first")
        return 1
    if not notes:
        print("compare_notes.py: no notes/*.md")
        return 1
    checked = []
    secs = checker_sections(out)
    old = archived(notes, old_notes, secs, FILLED)
    problems = compare(notes, out, FILLED, checked, old)
    for p in [f"ARCHIVED {sid}: in {old[sid]}" for sid in secs if sid in old] + checked + problems:
        print(p)
    n_ex = sum(s.startswith("ex-") for s in secs if s not in old)
    n_val = sum(s.startswith("value-") for s in secs if s not in old)
    to_check = sum(c.startswith("CHECK") for c in checked)
    id_onlys = len(checked) - to_check - sum(c.startswith("WARN") for c in checked)
    by_hand = f" ({id_onlys} reviewer-checked)" if id_onlys else ""
    kept = f", {len(old)} archived" if old else ""
    kept += f", {to_check} CHECK lines to settle" if to_check else ""
    print(f"NOTES MATCH: {n_ex} worked examples{by_hand}, {n_val} values{kept}" if not problems
          else f"{len(problems)} DIFFERENCES")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
