#!/usr/bin/env python3
r"""The mock key's checker: every computable answer in a mock's key comes from the reference.

exam-prep template verify-mock-key.py, baseline as of 2026-12-14; changes only via `12-retro`.
Copy it to _build/verify/mock_key.py and fill the marked part. Run from the hub root:

  python3 -I _build/verify/mock_key.py      exit 0 only with a KEY OK line per mock

MOCKS names each mock by its slug: `practice/mock-<slug>.md`, keyed by
`practice/mock-<slug>-key.md` (templates/MOCK.md). For each part the reference can compute,
`value("exam1-1", "Q2(a)", ...)` gives the answer formatted exactly as the key writes it (a value,
an order, a verdict with its witness). Every value lands in practice/mock-values-key.md, under a
STOP header and quarantined like any key, and the key's `Answer:` lines are copied from there,
never worked by hand (hard rule 3). The key's answer, read as Markdown (with or without
underscore emphasis), must equal the value as written, a final period and runs of whitespace aside. Each instance also gets an assert that it isn't degenerate
(a tie its stated convention doesn't settle, a step that does nothing, an empty result). A
failing assert here prints its line and message, so it tests a property, never compares with an
answer, and its message names the mock and the part, never a value. It sends the question back
for fresh numbers. Any other stop in values() (the reference's own assert or exit among them)
prints only its type and where it was raised, since its message may hold a value, and nothing the
reference prints reaches the terminal. A value() or reasoned() call whose slug isn't in MOCKS or
whose part isn't a part id (arguments swapped) is refused, naming its line, never its arguments.

When the exam's answer is a table (a trace, STYLE S36), the key's answer is that table, right
under the part's `Answer:` line (the next non-blank line starts with |), one numbered step per
row, and no row is worked by hand. Each row is a `value(slug, "Q2(a).N", cells)`, N the row's
Step number: its cells as a list or a tuple, or a string joined by ` | `, the first equal to N
(else the call is refused, naming the row id); a cell holding | or a line break is refused. The
part keeps its own value() for the Answer: line's one-line short form, compared as above; row
values for a part with none fail (ROWS WITHOUT A VALUE). Each row lands in the values file as
`- Q2(a).3: 3 | S A | 7`, after its part's line.

The answer table of a part with a value() has one form: a header row whose first cell is Step (any
case), a |---| separator row, then one row per step, 1, 2, 3 and on in order, up to the first line
not starting with |. A table that opens any other way, a compute part's working table put right
under its Answer: line among them, fails (KEY LINE), naming its first line, and none of its rows is
read. The first row out of order fails (KEY LINE) too, and no row from it on is read. So a row id
printed here is only ever a step number, never a first cell that is an answer. A row's cells are
split on unescaped | and each compared like an answer. Each row value prints PASS or FAIL with its
row id; it fails when the key has no row with its step (KEY LACKS Q2(a).3, not said of a table KEY
LINE fails), and a row with no row value fails as KEY ROW UNCHECKED.

In a trace or table part with a value(), nothing else in the part's block of the key may be a
table or a row of one, whether or not the part has row values: it was worked by hand, and nothing
here would read it. The block runs from the part's Answer: line to the next part's Answer: line or
`## ` heading, a bold **(i)** working line inside it; lines between a `## Question N` heading and
that question's first Answer: line count in the block of the part that line names, else of the
question's (a). Leading > marks and spaces dropped, each of these outside the answer table fails
(KEY TABLE): a separator row holding a |, with or without outer pipes; a line that starts and ends
with |; and a line holding an unescaped | after the answer table's last row, up to the next blank
line, `## ` heading or Answer: line. The check treats every line up to the next blank line as a
row, as Markdown does for a plain line, so a line with no | between them doesn't end the table: a
blank line goes after the table before a list or prose that holds a |. A line in a code block
counts like any other. Consecutive such lines fail once, naming the separator row's line when they
hold one, else their first. A table under Answer: written without leading pipes, or quoted, isn't
the answer table, so it fails there too. A prose line that starts with | and doesn't end with one
passes. A compute part's working may hold a table, after a prose line.

TWICE and NOT IN THE MOCK cover row ids. A skipped part's row values do nothing and its table isn't
compared; a `reasoned()` part's table is a cited working, never compared. reasoned() and SKIP take
part ids only. KEY OK adds the row count when there are rows.

A part whose type is trace, compute or table needs a value (FB-156): an answer that is a number,
an order or a table is always computed here (where the reference lacks the step, an extension
to it, tested in the self-test as 08-practice step 4 says). A
`reasoned(slug, part, why)` stands in only for an answer no arithmetic on the instance gives (a
bound read off a rule, a choice the course leaves open), cited from the notes. With no
checker, each such part is a `reasoned()` naming its cited source. A mock of proofs alone needs
none. Parts with no value are listed as reasoned in the KEY OK line. It fails when a value names
a part the mock lacks or names one twice, and when the key's parts differ from the mock's, a
part's answer is empty, or an Answer: line sits outside a bare `## Question N` block (mock_leak.py
would miss it), and stops, naming the file, at a mock or key that isn't UTF-8 text.
SKIP leaves named parts out of the run: a part whose question would need rewording, which the
key recheck writer may not do (08-practice step 8.1), so KEY OK still holds every other part to its
value. A skipped part's value() and reasoned() calls do nothing, it needs neither, its key answer
isn't compared (the writer replaces it with a `Skipped tonight:` line, which no value would
match), and the KEY OK line lists it as skipped. Python works out a call's arguments before the
call, so value() can't keep a skipped part's computation from running: everything about that part
(the reference's run on its instance, each assert about it, its value() or reasoned() call) goes
under `if not skipped(slug, part):`, else a reference that raises on its degenerate instance stops
the whole run. A run that stops in a part SKIP names (its line or its own assert's message names
it) says so; one whose line names no part says so as an if, and one in another part says nothing
of SKIP. SKIP naming a slug not in MOCKS or a part the mock lacks fails.
KEY OK prints only when the whole run passes. The terminal shows part and row ids, never an answer
or a cell: the student may be watching. With no key written yet it still writes the values (NO
KEY) and exits 1. A run that crashes keeps the last good values file."""
import contextlib
import io
import os
import re
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # -I leaves the script dir out
HUB = os.path.dirname(os.path.dirname(HERE))
OUT_PATH = os.path.join(HUB, "practice", "mock-values-key.md")
COMPUTABLE = {"trace", "compute", "table"}
QUESTION = re.compile(r"^## Question (\d+)\b")
KEY_QUESTION = re.compile(r"^## Question (\d+)$")
PART_ID = re.compile(r"Q[1-9][0-9]*\([a-z]\)")
ROW_ID = re.compile(r"(Q[1-9][0-9]*\([a-z]\))\.([1-9][0-9]*)")
PART = re.compile(r"^\*\*\(([a-z])\) \(\d+ pts?\)\*\*")
TYPE = re.compile(r"^Type:\s*(.*)$")
ANSWER = re.compile(r"^\*\*\(([a-z])\)\*\* Answer:\s*(.*)$")
TABLED = {"trace", "table"}
SEPARATOR = re.compile(r"^\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?$")
PIPE = re.compile(r"(?<!\\)\|")  # an unescaped one: a table's cell boundary
QUOTE = re.compile(r"^[>\s]+")  # a line's leading > marks and spaces
# A line break of any kind str.splitlines() knows: a value holding one would split in the values
# file, and a mock line holding one splits differently here and in mockpage.py.
BREAK = re.compile("[\n\r\x0b\x0c\x1c-\x1e\x85\u2028\u2029]")

MOCKS = []  # ---- Fill in: the slugs of the mocks this hub has, e.g. ["exam1-1", "exam1-2"].
SKIP = {}  # Parts left out of the run, e.g. {"exam1-1": ["Q2(a)"]}: only as 08-practice step 8.1 says.
VALUES = {}
ROWS = {}  # {slug: [(part, step, cells)]}: a table answer's rows, each a value() for Q2(a).N
REASONED = {}


class Refused(Exception):
    """A call this checker refuses; its message names a mock, a part or a line, never a value."""


def called(fn, slug, part, rows=False):
    """Stop at a call whose slug isn't in MOCKS or whose part isn't a part id (or, for value(), a
    row id), naming the call's line, never its arguments: swapped, one of them is an answer."""
    line = sys._getframe(2).f_lineno
    if slug not in MOCKS:
        raise Refused(f"mock_key.py:{line}: {fn}()'s first argument isn't a slug in MOCKS")
    if not (isinstance(part, str) and (PART_ID.fullmatch(part) or rows and ROW_ID.fullmatch(part))):
        raise Refused(f"mock_key.py:{line}: {fn}()'s second argument isn't a part id like Q2(a)"
                      + (" or a row id like Q2(a).3" if rows else ""))


def skipped(slug, part):
    """Whether SKIP leaves this part out of the run."""
    return part in SKIP.get(slug, ())


def value(slug, part, computed):
    """The reference's answer to one part, formatted as the key writes it, on one line; or, for a
    row id Q2(a).N, one row of the part's table: its cells, as a list or a tuple or joined by
    ` | `, the first the step number N."""
    called("value", slug, part, rows=True)
    row = ROW_ID.fullmatch(part)
    if skipped(slug, row.group(1) if row else part):
        return
    if row:
        line = sys._getframe(1).f_lineno
        cells = [str(c) for c in computed] if isinstance(computed, (list, tuple)) else str(computed).split("|")
        if any("|" in c or BREAK.search(c) for c in cells):
            raise Refused(f"mock_key.py:{line}: value({slug!r}, {part!r}): a cell holds a | or a line break")
        cells = [c.strip() for c in cells]
        if not cells or literal(cells[0]) != row.group(2):
            raise Refused(f"mock_key.py:{line}: value({slug!r}, {part!r}): the row's first cell isn't its "
                          f"step number {row.group(2)}")
        ROWS.setdefault(slug, []).append((row.group(1), row.group(2), cells))
        return
    if BREAK.search(str(computed)):
        raise Refused(f"mock_key.py: value({slug!r}, {part!r}) spans lines: the key's answer is one line")
    VALUES.setdefault(slug, []).append((part, str(computed)))


def reasoned(slug, part, why):
    """A part the reference can't compute, with why (a proof, a choice the course leaves open)."""
    called("reasoned", slug, part)
    if skipped(slug, part):
        return
    if not str(why).strip():
        raise Refused(f"mock_key.py: reasoned({slug!r}, {part!r}) needs a why")
    REASONED.setdefault(slug, []).append(part)


def values():
    # ---- Fill in: import the reference and compute every computable part. -------------------
    # from reference import dijkstra
    # if not skipped("exam1-1", "Q2(a)"):  # the part's whole computation, as SKIP needs
    #     order, dist = dijkstra(GRAPH_Q2, "S", tie="alpha")
    #     assert len(set(dist.values())) == len(dist), "exam1-1 Q2(a): a tie on distance"
    #     value("exam1-1", "Q2(a)", f"{' '.join(order)}, dist(T) = {dist['T']}")
    # reasoned("exam1-1", "Q3(b)", "a proof")
    pass


def plain(s, underscores=True):
    """The answer as mock_leak.py's demark() reads it (code spans and math kept as written,
    emphasis marks dropped in pairs outside them, `__x__` and `_x_` only with underscores, `\\_`
    as `_`), whitespace runs one space."""
    kept = []

    def keep(m):
        kept.append(m.group(1) if m.group(1) is not None else m.group(0))
        return f"\x00{len(kept) - 1}\x00"

    s = re.sub(r"`([^`]+)`|\\\(.+?\\\)|\\\[.+?\\\]", keep, s)
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    if underscores:
        s = re.sub(r"__(.+?)__", r"\1", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", s)
    if underscores:
        s = re.sub(r"(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w_])", r"\1", s)
    s = s.replace("\\_", "_")
    s = re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m.group(1))], s)
    return re.sub(r"\s+", " ", s).strip().rstrip(".").strip()


def literal(s):
    """A value as written: whitespace runs one space, a final period dropped."""
    return re.sub(r"\s+", " ", s).strip().rstrip(".").strip()


def read_lines(path):
    """The file's lines; one that isn't UTF-8 stops the run, named."""
    try:
        with open(path, encoding="utf-8") as f:
            return f.readlines()
    except UnicodeDecodeError:
        raise SystemExit(f"mock_key.py: {path} isn't UTF-8 text") from None


def mock_parts(path):
    """{part id: its types} in the mock: a part's own Type: line, else its question's; a
    question with no parts is one part (a). Lines in a fenced code block or a figure block don't
    count, as mockpage.py reads them."""
    questions, current, inside = [], None, None
    for n, line in enumerate(read_lines(path), 1):
        if BREAK.search(line.rstrip("\n")):
            raise SystemExit(f"mock_key.py: {path}:{n}: a line break other than a newline: run mockpage.py")
        s, end = line.strip(), line.rstrip().endswith("</svg>")
        if inside == "code":
            inside = None if s.startswith("```") else inside
            continue
        if inside == "svg":
            inside = None if end else inside
            continue
        if s.startswith("```") or s.startswith("<svg"):
            inside = "code" if s.startswith("```") else (None if end else "svg")
            continue
        m = QUESTION.match(s)
        if not (m or questions):
            continue
        if m:
            questions.append((m.group(1), [], {}))
            current = None
        elif PART.match(s):
            current = PART.match(s).group(1)
            questions[-1][2][current] = []
        elif TYPE.match(s):
            types = [t.strip() for t in re.split(r"[|,]", TYPE.match(s).group(1)) if t.strip()]
            (questions[-1][2][current] if current else questions[-1][1]).extend(types)
    return {f"Q{n}({letter})": types or qtypes
            for n, qtypes, parts in questions for letter, types in (parts or {"a": []}).items()}


def cells_of(row):
    """A table row's cells, split on unescaped |, its outer pipes dropped."""
    row = row.strip()[1:]
    if row.endswith("|") and not row.endswith("\\|"):
        row = row[:-1]
    return [c.strip() for c in PIPE.split(row)]


def answer_rows(part, table):
    """({step: its cells}, what is wrong with the table's form or None) for an answer table, as
    its [(line, text)]: a header row starting with Step, a separator row, then steps 1, 2, 3 and on
    in order. A table with no such header gives no rows, one out of order the rows before that."""
    n, head = table[0]
    if plain(cells_of(head)[0]).lower() != "step" or len(table) < 2 or not SEPARATOR.match(table[1][1]):
        return {}, (f"KEY LINE {n}: {part}'s answer table needs a header row starting with Step, then a "
                    "|---| separator row")
    rows = {}
    for step, (n, text) in enumerate(table[2:], 1):
        cells = cells_of(text)
        if plain(cells[0]) != str(step):
            return rows, f"KEY LINE {n}: {part}'s steps must run 1, 2, 3, ... in order, one per row"
        rows[str(step)] = cells
    return rows, None


def key_answers(path):
    """{part id: the key's answer as written}, {part id: [(line, text)]} for the answer table right
    under a part's Answer: line (the next non-blank line starts with |), up to the first line not
    starting with |, {part id: [a line]} for each run of table lines in its block outside that table
    (the docstring's KEY TABLE rule), and the key's format problems: a part named twice, an empty
    answer, an Answer: line outside a bare `## Question N` block (mock_leak.py reads the same)."""
    out, tables, stray, bad, q = {}, {}, {}, [], None
    under = None  # the part whose Answer: line is the last non-blank line
    table = None  # the answer table the last line is in
    tail = False  # whether no blank line has come since the answer table's last row
    block = None  # the part whose block this line is in
    # Runs of table lines above a question's first Answer: line, in no part's block yet: they go to
    # the part that line names, or to the question's (a) when no Answer: line follows.
    early = []
    run = None  # [the line that names the run the last line is in, whether it is a separator row]
    for n, line in enumerate(read_lines(path), 1):
        t = line.strip()
        if t.startswith("|") and (under or table is not None):
            if table is None:
                table = tables[under] = []
            table.append((n, t))
            under = None
            continue
        tail, table = bool(t) and (tail or table is not None), None
        if t:
            under = None
        heading, m = t.startswith("## "), ANSWER.match(t)
        if not heading and not m:
            bare = QUOTE.sub("", line).strip()
            separator = "|" in bare and bool(SEPARATOR.match(bare))
            if not (separator or bare.startswith("|") and bare.endswith("|") or tail and PIPE.search(bare)):
                run = None
            elif run is None:
                run = [n, separator]
                (stray.setdefault(block, []) if block else early).append(run)
            elif separator and not run[1]:
                run[:] = [n, True]
            continue
        run = block = None
        tail = False
        if heading:
            if q and early:
                stray.setdefault(f"Q{q}(a)", []).extend(early)
            early = []
            m = KEY_QUESTION.match(t)
            q = m.group(1) if m else None
            continue
        if not q:
            bad.append(f"KEY LINE {n}: an Answer: line outside a bare ## Question N block (no title)")
            continue
        pid = f"Q{q}({m.group(1)})"
        if pid in out:
            bad.append(f"KEY TWICE {pid}")
        if not plain(m.group(2)):
            bad.append(f"KEY EMPTY {pid}: an Answer: line with no answer")
        out[pid] = m.group(2)
        if early:
            stray.setdefault(pid, []).extend(early)
            early = []
        under = block = pid
    if q and early:
        stray.setdefault(f"Q{q}(a)", []).extend(early)
    return out, tables, {p: [n for n, _ in runs] for p, runs in stray.items()}, bad


def check(slug):
    """(lines to print, its KEY OK line, problems) for one mock."""
    mock = os.path.join(HUB, "practice", f"mock-{slug}.md")
    key = os.path.join(HUB, "practice", f"mock-{slug}-key.md")
    if not os.path.isfile(mock):
        return [], "", [f"NO MOCK {os.path.relpath(mock, HUB)}"]
    parts = mock_parts(mock)
    if not parts:
        return [], "", [f"{slug}: no parts read from {os.path.relpath(mock, HUB)} (templates/MOCK.md's format)"]
    got = VALUES.get(slug, [])
    got_rows = ROWS.get(slug, [])
    skip = list(SKIP.get(slug, []))
    asserted = {p for p, _ in got}
    named = [p for p, _ in got] + REASONED.get(slug, [])
    row_ids = [f"{p}.{step}" for p, step, _ in got_rows]
    bad = [f"{slug} TWICE {p}" for p in sorted({p for p in named + row_ids if (named + row_ids).count(p) > 1})]
    bad += [f"{slug} NOT IN THE MOCK {p}" for p in sorted(set(named) - set(parts))]
    bad += [f"{slug} NOT IN THE MOCK {r}" for r in sorted({f"{p}.{step}" for p, step, _ in got_rows if p not in parts})]
    bad += [f"{slug} ROWS WITHOUT A VALUE {p}: a table's rows go with its part's value(), the Answer: line's "
            "short form" for p in parts if p not in asserted and any(r[0] == p for r in got_rows)]
    bad += [f"{slug} SKIP NAMES {p}, NOT IN THE MOCK" for p in skip if p not in parts]
    bad += [f"{slug} UNCHECKED {p} ({', '.join(t)}): add a value(), or a reasoned() with why"
            for p, t in parts.items() if COMPUTABLE & set(t) and p not in named and p not in skip]
    lines = []
    if not os.path.isfile(key):
        return lines, "", bad + [f"NO KEY {os.path.relpath(key, HUB)}: write it from practice/mock-values-key.md"]
    answers, tables, stray, key_bad = key_answers(key)
    bad += [f"{slug} {b}" for b in key_bad]
    # A trace or table part's answer is computed row by row: the only table its key holds is the
    # answer table right under its Answer: line, whether or not the part has row values.
    bad += [f"{slug} KEY TABLE {p}: line {n}: a table in a trace or table part's key that isn't read as its "
            "answer: the key holds one table, right under the Answer: line, each row a value() (STYLE S36)"
            for p, ns in stray.items() if p in asserted and TABLED & set(parts.get(p, ())) for n in ns]
    bad += [f"{slug} KEY LACKS {p}" for p in parts if p not in answers]
    bad += [f"{slug} KEY HAS {p}, NOT IN THE MOCK" for p in answers if p not in parts]
    for p, computed in got:
        if p in answers:
            ok = literal(computed) in (plain(answers[p]), plain(answers[p], underscores=False))
            lines.append(f"{'PASS' if ok else 'FAIL'}  {slug} {p}" +
                         ("" if ok else ": the key's answer isn't the value in practice/mock-values-key.md"))
            if not ok:
                bad.append(f"{slug} FAIL {p}")
    # A table under a part with a value() is that part's answer, each row asserted; a reasoned()
    # part's table is a cited working, and a skipped part's isn't compared.
    keyed, broken = {}, set()
    for p in sorted(asserted & set(tables)):
        keyed[p], wrong = answer_rows(p, tables[p])
        if wrong:
            broken.add(p)
            bad.append(f"{slug} {wrong}")
    for p, step, cells in got_rows:
        if p not in answers or p not in asserted:
            continue
        if step not in keyed.get(p, {}):
            if p not in broken:
                bad.append(f"{slug} KEY LACKS {p}.{step}")
            continue
        key_cells = keyed[p][step]
        ok = len(cells) == len(key_cells) and all(
            literal(v) in (plain(k), plain(k, underscores=False)) for v, k in zip(cells, key_cells))
        lines.append(f"{'PASS' if ok else 'FAIL'}  {slug} {p}.{step}" +
                     ("" if ok else ": the key's row isn't the value in practice/mock-values-key.md"))
        if not ok:
            bad.append(f"{slug} FAIL {p}.{step}")
    valued = {(p, step) for p, step, _ in got_rows}
    bad += [f"{slug} KEY ROW UNCHECKED {p}.{step}: add a value() for the row, copied from "
            "practice/mock-values-key.md" for p in parts if p in keyed for step in keyed[p] if (p, step) not in valued]
    rest = [p for p in parts if p not in asserted and p not in skip]
    ok = (f"KEY OK: {slug}: {len(asserted)} of {len(parts)} parts asserted"
          + (f", {len(got_rows)} rows" if got_rows else "")
          + (f"; reasoned: {', '.join(rest)}" if rest else "")
          + (f"; skipped: {', '.join(p for p in parts if p in skip)}" if skip else ""))
    return lines, ok, bad


def run_values():
    """None, or where values() stopped: a line to print and the text that names the stop's part,
    which is never printed. The line: a refused call, or an assert of this file's with its message
    (a mock and a part), anything else, an exit too, with its type and place only (its message may
    hold a value). The text: this file's source line where it stopped, with an own assert's
    message; None for a refused call, which no skip explains. What the reference prints goes
    nowhere: a trace may show values."""
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            values()
    except Refused as e:
        return str(e), None
    except BaseException as e:
        frames = traceback.extract_tb(e.__traceback__)
        here = [f for f in frames if os.path.abspath(f.filename) == os.path.abspath(__file__)]
        line, last = here[-1].lineno, frames[-1]
        source = here[-1].line or ""
        if isinstance(e, AssertionError) and last in here:
            return f"mock_key.py:{line}: assert failed: {e}", f"{source}\n{e}"
        return (f"mock_key.py:{line}: values() stopped: {type(e).__name__} at {os.path.basename(last.filename)}:"
                f"{last.lineno} (its message isn't printed: it may hold a value)"), source
    return None


def skip_hint(where):
    """What a stop says of SKIP: that a skipped part's computation goes under skipped() when the
    stop's line or message names a part SKIP names, said as an if when they name no part, and
    nothing when they name another part (an unskipped part's own assert) or SKIP is empty."""
    if not SKIP or where is None:
        return None
    rest = "its whole computation, its asserts and its value() or reasoned() call go under `if not " \
           "skipped(slug, part):`, so they never run"
    named = [f"{slug} {p}" for slug, parts in SKIP.items() for p in parts
             if p in where and re.search(rf"(?<![\w-]){re.escape(slug)}(?![\w-])", where)]
    if named:
        return f"mock_key.py: SKIP names {', '.join(named)}, where this stop is: {rest}"
    if PART_ID.search(where):
        return None
    return f"mock_key.py: if this stop is in a part SKIP names, {rest}"


def main():
    tmp = OUT_PATH + ".tmp"
    try:
        if not MOCKS:
            print("mock_key.py: NO MOCKS: list the hub's mock slugs in MOCKS")
            return 1
        if "values" in MOCKS:
            print("mock_key.py: a mock can't be called 'values': practice/mock-values-key.md is this script's")
            return 1
        for slug, skip in SKIP.items():
            if slug not in MOCKS or isinstance(skip, str) or not all(
                    isinstance(p, str) and PART_ID.fullmatch(p) for p in skip):
                print("mock_key.py: SKIP: a key that isn't a slug in MOCKS, or a value that isn't a list of "
                      "part ids like Q2(a)")
                return 1
        stopped = run_values()
        if stopped:
            line, where = stopped
            print(line)
            hint = skip_hint(where)
            if hint:
                print(hint)
            return 1
        with open(tmp, "w", encoding="utf-8") as out:
            out.write("# KEY VALUES: the mocks' computed answers (written by _build/verify/mock_key.py: "
                      "rerun it, never edit this file)\n\n> **STOP. Quarantined key.** Attempt the mocks "
                      "before opening this file.\n")
            for slug in MOCKS:
                out.write(f"\n## {slug}\n\n")
                rows = ROWS.get(slug, [])
                for p, computed in VALUES.get(slug, []):
                    out.write(f"- {p}: {computed}\n")
                    for _, step, cells in (r for r in rows if r[0] == p):
                        out.write(f"- {p}.{step}: {' | '.join(cells)}\n")
                    rows = [r for r in rows if r[0] != p]
                for p, step, cells in rows:  # a part with no value() (ROWS WITHOUT A VALUE fails)
                    out.write(f"- {p}.{step}: {' | '.join(cells)}\n")
        os.replace(tmp, OUT_PATH)
        problems, oks = [], []
        for slug in MOCKS:
            lines, ok, bad = check(slug)
            for line in lines:
                print(line)
            oks.append(ok)
            problems += bad
        for p in problems:
            print(f"mock_key.py: {p}")
        if problems:
            return 1
        for ok in oks:
            print(ok)
        return 0
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


if __name__ == "__main__":
    sys.exit(main())
