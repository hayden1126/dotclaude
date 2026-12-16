"""skills/exam-prep/templates/verify-mock-key.py, the mock key's checker (08-practice, FB-156).

Copied into a temp hub's `_build/verify/mock_key.py` beside a small reference, filled by text
replacement the way a hub fills it, and run as the workflow runs it (`python3 -I` from the hub
root) on the fixture mock and key in `practice/`. Filled, it prints KEY OK with the four computed
parts asserted and the five others listed as reasoned, writes the values under a STOP header to
practice/mock-values-key.md, and shows no answer in the terminal. A mock of proofs alone passes
with no value. It fails, naming the part, on a key answer that differs (emphasis, a final period
and spacing aside), a computable part with no value (a part's own Type: line counts over its
question's; one in a code block or a figure block doesn't), an empty why, a value for a part the
mock lacks or named twice, a value or a mock line holding a line break other than a newline, key
parts that differ from the mock's, an empty answer or one outside a bare `## Question N` block, a
key that drops a lone ** or a __name__'s underscores from the value, a file that isn't UTF-8, a
missing key (the values still written), no slugs, and a value() or reasoned() call whose slug
isn't one or whose part isn't a part id (swapped arguments print no value). A stop in values()
prints an assert's message only when the assert is the checker's own, and an exit's or a
print's never. A run that crashes keeps
the last good values file. SKIP leaves a part out (its value, its answer and its whole computation
under skipped() aside, one that raises included, listed as skipped on the KEY OK line, its answer
the writer's `Skipped tonight:` line or any other) while every other part is still checked; a run
that stops in a part SKIP names says the computation goes under skipped(), one whose line and
message name no part says so as an if, and one in another part says nothing of it; and a SKIP
naming a slug or part the mocks lack fails. A trace's table answer (K04, STYLE S36) is asserted
row by row: rows right under the Answer: line pass (emphasis, spacing, a final period aside) and
land in the values file after their part's line; a row that differs fails naming only its row id,
and so do a row the key lacks, a key row with no value, a row value whose first cell isn't its
step (or with a cell holding | or a line break), rows with no part value, a row twice and a row of
a part the mock lacks, and a key row with a cell dropped or added fails the same way; an answer
table that doesn't open with a Step header and a separator row, or whose steps don't run 1, 2, 3 in
order, fails as one KEY LINE, its cells never printed; a skipped part's rows do nothing,
and a table in a compute part's working or under a reasoned part isn't read. A trace or table
part with a value() fails as KEY TABLE on any table in its block of the key but the answer table
right under its Answer: line (in the working, after a bold **(i)** working line, right under
its Answer: line without leading pipes, or, for a question's first part, between the question's
heading and its Answer: line), with or without row values, and so on a lone row of one: after a
blank line, under the table's last row without leading pipes (a line with no pipe between too), or quoted; a thematic break
isn't a table, nor is a prose line that only starts with |."""
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEMPLATE = os.path.join(REPO, "skills", "exam-prep", "templates", "verify-mock-key.py")
FIXTURE = os.path.join(REPO, "tests", "exam_prep", "fixtures", "mock")
SECRETS = ["dist(T) = 7", "S A B C T"]

REFERENCE = '''import heapq


def edges(degrees):
    assert sum(degrees) % 2 == 0, "an odd degree sum"
    return sum(degrees) // 2


def degree4(n, m):
    y = 2 * m - 3 * n
    assert 0 <= y <= n, "no such graph"
    return y


def dijkstra(graph, start):
    dist, order, heap = {start: 0}, [], [(0, start)]
    while heap:
        d, u = heapq.heappop(heap)
        if u in order:
            continue
        order.append(u)
        for v, w in sorted(graph.get(u, {}).items()):
            if v not in dist or d + w < dist[v]:
                dist[v] = d + w
                heapq.heappush(heap, (d + w, v))
    return order, dist


def closed_walks(adj, length, v):
    m = [row[:] for row in adj]
    for _ in range(length - 1):
        m = [[sum(m[i][k] * adj[k][j] for k in range(len(adj))) for j in range(len(adj))]
             for i in range(len(adj))]
    return m[v][v]
'''

BODY = '''    from reference import closed_walks, degree4, dijkstra, edges
    value("exam1", "Q1(a)", edges([3, 3, 2, 2, 2]))
    value("exam1", "Q1(b)", degree4(5, 9))
    graph = {"S": {"A": 2, "B": 5}, "A": {"B": 1, "C": 4}, "B": {"C": 1, "T": 6}, "C": {"T": 3}}
    order, dist = dijkstra(graph, "S")
    value("exam1", "Q2(a)", f"{' '.join(order)}, dist(T) = {dist['T']}")
    value("exam1", "Q3(a)", closed_walks([[0, 1, 1], [1, 0, 1], [1, 1, 0]], 3, 0))
'''

# K04 (STYLE S36): a trace's answer is a table, one numbered step per row, each row a value() for
# its row id, as a list, a tuple or cells joined by ` | `.
ROWS = BODY + '''    value("exam1", "Q2(a).1", [1, "S", dist["S"]])
    value("exam1", "Q2(a).2", ("2", "A", dist["A"]))
    value("exam1", "Q2(a).3", f"3 | B | {dist['B']} through A")
'''
ANSWER_Q2A = "Answer: S A B C T, dist(T) = 7\n"
KEY_TABLE = ("exam1 KEY TABLE Q2(a): line {}: a table in a trace or table part's key that isn't read as its "
             "answer: the key holds one table, right under the Answer: line, each row a value() (STYLE S36)")
HEADER = "exam1 KEY LINE {}: {}'s answer table needs a header row starting with Step, then a |---| separator row"
STEPS = "exam1 KEY LINE {}: Q2(a)'s steps must run 1, 2, 3, ... in order, one per row"
# Emphasis, spacing, an aligned separator and a final period don't count, as in an Answer: line.
TABLE = ("\n| Step | Vertex | Distance |\n|---|:---:|---|\n| 1 | S | 0 |\n| **2** | _A_ |  2 |\n"
         "| 3 | B | 3  through A. |\n")


def fill(body=BODY, mocks='["exam1"]', skip=None):
    with open(TEMPLATE, encoding="utf-8") as f:
        text = f.read()
    text, n = re.subn(r"    # ---- Fill in: import the reference.*?\n    pass\n", lambda m: body, text, flags=re.S)
    assert n == 1, "the template's fill-in block moved"
    assert "MOCKS = []" in text
    if skip is not None:
        assert "SKIP = {}" in text
        text = text.replace("SKIP = {}", f"SKIP = {skip}", 1)
    return text.replace("MOCKS = []", f"MOCKS = {mocks}", 1)


class SameReading(unittest.TestCase):
    def test_plain_reads_an_answer_as_mock_leak_does(self):
        """The key checker and the leak check read every key answer alike (round 5): code spans
        and math as written, emphasis marks dropped outside them, \\_ as _."""
        def load(name, path):
            spec = importlib.util.spec_from_file_location(name, path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
        key = load("mock_key_template", TEMPLATE)
        leak = load("mock_leak", os.path.join(REPO, "skills", "exam-prep", "scripts", "mock_leak.py"))
        for answer, want in (("`f(*args, **kwargs)` forwards", "f(*args, **kwargs) forwards"),
                             ("**False**: two _disjoint_ triangles.", "False: two disjoint triangles"),
                             ("*True*: a 2*3 grid", "True: a 2*3 grid"),
                             ("x\\_1 and \\(x_1 + 2**k\\)", "x_1 and \\(x_1 + 2**k\\)"),
                             ("__S__ then `__init__`", "S then __init__"),
                             ("n**2 comparisons", "n**2 comparisons"), ("x__1 and y", "x__1 and y")):
            with self.subTest(answer):
                self.assertEqual(key.plain(answer), want)
                self.assertEqual(leak.plain(answer), want)
        for answer, want in (("__S__ then `__init__`", "__S__ then __init__"), ("_x_ and **y**", "_x_ and y")):
            with self.subTest(answer, underscores=False):
                self.assertEqual(key.plain(answer, underscores=False), want)
                self.assertEqual(leak.plain(answer, underscores=False), want)


class MockKey(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.hub = tmp.name
        self.verify = os.path.join(self.hub, "_build", "verify")
        os.makedirs(self.verify)
        os.makedirs(os.path.join(self.hub, "practice"))
        for name in ("mock-exam1.md", "mock-exam1-key.md"):
            shutil.copy(os.path.join(FIXTURE, name), os.path.join(self.hub, "practice", name))
        with open(os.path.join(self.verify, "reference.py"), "w", encoding="utf-8") as f:
            f.write(REFERENCE)
        self.out = os.path.join(self.hub, "practice", "mock-values-key.md")

    def edit(self, name, old, new):
        path = os.path.join(self.hub, "practice", name)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertIn(old, text)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.replace(old, new, 1))

    def run_key(self, script=None):
        with open(os.path.join(self.verify, "mock_key.py"), "w", encoding="utf-8") as f:
            f.write(fill() if script is None else script)
        r = subprocess.run([sys.executable, "-I", os.path.join("_build", "verify", "mock_key.py")],
                           cwd=self.hub, capture_output=True, text=True, timeout=60)
        for secret in SECRETS:
            self.assertNotIn(secret, r.stdout + r.stderr, "the terminal shows an answer")
        return r.returncode, r.stdout + r.stderr

    def fails(self, message, script=None):
        rc, out = self.run_key(script)
        self.assertEqual(rc, 1, out)
        self.assertIn(message, out)
        self.assertNotIn("KEY OK", out)
        return out

    def test_the_filled_checker_passes(self):
        rc, out = self.run_key()
        self.assertEqual(rc, 0, out)
        self.assertIn("PASS  exam1 Q2(a)", out)
        self.assertEqual(out.strip().splitlines()[-1],
                         "KEY OK: exam1: 4 of 9 parts asserted; reasoned: Q2(b), Q4(a), Q4(b), Q4(c), Q4(d)")
        with open(self.out, encoding="utf-8") as f:
            values = f.read()
        self.assertTrue(values.startswith("# KEY VALUES: "), values[:80])
        self.assertIn("> **STOP. Quarantined key.**", values)
        self.assertIn("## exam1\n\n- Q1(a): 6\n- Q1(b): 3\n- Q2(a): S A B C T, dist(T) = 7\n- Q3(a): 2\n", values)

    def key(self):
        with open(os.path.join(self.hub, "practice", "mock-exam1-key.md"), encoding="utf-8") as f:
            return f.read()

    def tabled(self, table=TABLE):
        self.edit("mock-exam1-key.md", ANSWER_Q2A, ANSWER_Q2A + table)

    def test_a_tables_rows_are_asserted(self):
        self.tabled()
        rc, out = self.run_key(fill(ROWS))
        self.assertEqual(rc, 0, out)
        for row in ("Q2(a).1", "Q2(a).2", "Q2(a).3"):
            self.assertIn(f"PASS  exam1 {row}\n", out)
        self.assertNotIn("through A", out)
        self.assertEqual(out.strip().splitlines()[-1],
                         "KEY OK: exam1: 4 of 9 parts asserted, 3 rows; reasoned: Q2(b), Q4(a), Q4(b), Q4(c), Q4(d)")
        with open(self.out, encoding="utf-8") as f:
            self.assertIn("- Q2(a): S A B C T, dist(T) = 7\n- Q2(a).1: 1 | S | 0\n- Q2(a).2: 2 | A | 2\n"
                          "- Q2(a).3: 3 | B | 3 through A\n- Q3(a): 2\n", f.read())

    def test_a_row_that_differs_fails_naming_only_its_row(self):
        self.tabled(TABLE.replace("3  through A.", "4 through A"))
        out = self.fails("FAIL  exam1 Q2(a).3: the key's row isn't the value in practice/mock-values-key.md",
                         fill(ROWS))
        self.assertNotIn("through A", out)
        self.assertIn("PASS  exam1 Q2(a).2", out)
        # A key row with a cell dropped or one added differs too, named by its row id alone.
        for row in ("| 3 | B |\n", "| 3 | B | 3 through A | x |\n"):
            with self.subTest(row=row):
                self.edit("mock-exam1-key.md", re.search(r"\| 3 \|.*\n", self.key()).group(0), row)
                out = self.fails("FAIL  exam1 Q2(a).3: the key's row isn't the value in "
                                 "practice/mock-values-key.md", fill(ROWS))
                self.assertNotIn("through A", out)
                self.assertNotIn("| x", out)

    def test_a_row_the_key_lacks_or_one_with_no_value(self):
        self.tabled(TABLE.replace("| 3 | B | 3  through A. |\n", ""))
        self.fails("exam1 KEY LACKS Q2(a).3", fill(ROWS))
        # A key row with no value would be worked by hand (hard rule 3).
        self.edit("mock-exam1-key.md", "|  2 |\n", "|  2 |\n| 3 | B | 3 through A |\n| 4 | C | 4 |\n")
        out = self.fails("exam1 KEY ROW UNCHECKED Q2(a).4: add a value() for the row", fill(ROWS))
        self.assertNotIn("UNCHECKED Q2(a).3", out)
        # So is every row of a table under a part's Answer: line when it has none.
        out = self.fails("exam1 KEY ROW UNCHECKED Q2(a).1")
        self.assertIn("exam1 KEY ROW UNCHECKED Q2(a).4", out)
        # A row whose first cell is no step number is named by its line, never its cells.
        self.edit("mock-exam1-key.md", "| 4 | C | 4 |", "| C | 4 | x |")
        out = self.fails(STEPS.format(32), fill(ROWS))
        self.assertNotIn("Q2(a).C", out)

    def test_steps_out_of_order_fail_at_the_first(self):
        # "Numbered from 1" wasn't held: rows 1 and 3 with a value each, or rows listed 3, 1, 2,
        # passed KEY OK. The first row out of order is named by its line, and no row from it on is
        # keyed, so its first cell, an answer in a table put there by mistake, never prints.
        one, two, three = "| 1 | S | 0 |\n", "| **2** | _A_ |  2 |\n", "| 3 | B | 3  through A. |\n"
        self.assertTrue(TABLE.endswith(one + two + three))
        head = TABLE[:-len(one + two + three)]
        without_2 = ROWS.replace('    value("exam1", "Q2(a).2", ("2", "A", dist["A"]))\n', "")
        self.tabled()
        table = TABLE
        for name, rows, body, line in (
                ("a gap", one + three, without_2, 30),
                ("3, 1, 2", three + one + two, ROWS, 29),
                ("a step twice", one + two + two + three, ROWS, 31),
                ("from 0", "| 0 | S | 0 |\n" + one + two + three, ROWS, 29),
                ("a second separator row", one + "|---|---|---|\n" + two + three, ROWS, 30),
                ("a step that is an answer", one + "| 4471 | A | 2 |\n", ROWS, 30)):
            with self.subTest(name):
                self.edit("mock-exam1-key.md", table, head + rows)
                table = head + rows
                out = self.fails(STEPS.format(line), fill(body))
                self.assertEqual([l for l in out.splitlines() if l.startswith("mock_key.py: ")],
                                 ["mock_key.py: " + STEPS.format(line)])
                self.assertNotIn("4471", out)

    def test_a_row_value_whose_first_cell_isnt_its_step(self):
        self.tabled()
        out = self.fails("value('exam1', 'Q2(a).3'): the row's first cell isn't its step number 3",
                         fill(ROWS.replace("f\"3 | B", "f\"4 | B")))
        self.assertNotIn("through A", out)
        for cells in ('["3", "B | C", "x"]', '["3", "B", "3\\nthrough A"]', '"3 | B\\r| 3"', "[]"):
            with self.subTest(cells=cells):
                message = "the row's first cell" if cells == "[]" else "a cell holds a | or a line break"
                self.fails(message, fill(BODY + f'    value("exam1", "Q2(a).3", {cells})\n'))
        for call in ('value("exam1", "Q2(a).0", "0")', 'value("exam1", "Q2(a)3", "3")',
                     'reasoned("exam1", "Q2(a).1", "a proof")'):
            with self.subTest(call=call):
                self.fails("second argument isn't a part id like Q2(a)", fill(BODY + f"    {call}\n"))
        self.fails("SKIP: a key that isn't a slug in MOCKS", fill(ROWS, skip='{"exam1": ["Q2(a).1"]}'))

    def test_rows_without_a_part_value(self):
        self.tabled()
        no_part = ROWS.replace('    value("exam1", "Q2(a)", f"', '    0 and value("exam1", "Q2(a)", f"')
        self.fails("exam1 ROWS WITHOUT A VALUE Q2(a)", fill(no_part))
        reasoned = no_part + '    reasoned("exam1", "Q2(a)", "a table")\n'
        out = self.fails("exam1 ROWS WITHOUT A VALUE Q2(a)", fill(reasoned))
        self.assertNotIn("KEY LACKS Q2(a).", out)

    def test_a_row_twice_or_of_a_part_the_mock_lacks(self):
        self.tabled()
        self.fails("exam1 TWICE Q2(a).3", fill(ROWS + '    value("exam1", "Q2(a).3", "3 | B | 3 through A")\n'))
        out = self.fails("exam1 NOT IN THE MOCK Q7(a).1", fill(ROWS + '    value("exam1", "Q7(a).1", "1 | x")\n'))
        self.assertNotIn("ROWS WITHOUT A VALUE", out)

    def test_a_skipped_parts_rows_do_nothing(self):
        # Its rows' value() calls return at once and its table isn't compared, a row that differs
        # and one with no value among them.
        self.tabled(TABLE.replace("3  through A.", "4 through A") + "| 4 | C | 4 |\n")
        self.edit("mock-exam1-key.md", ANSWER_Q2A, "Answer: S A C B T, dist(T) = 7\n")
        guarded = ROWS.replace('    value("exam1", "Q2(a)"', '    if not skipped("exam1", "Q2(a)"):\n'
                               '        value("exam1", "Q2(a)"')
        rc, out = self.run_key(fill(guarded, skip='{"exam1": ["Q2(a)"]}'))
        self.assertEqual(rc, 0, out)
        self.assertNotIn("Q2(a).", out)
        self.assertEqual(out.strip().splitlines()[-1],
                         "KEY OK: exam1: 3 of 9 parts asserted; reasoned: Q2(b), Q4(a), Q4(b), Q4(c), Q4(d); "
                         "skipped: Q2(a)")
        with open(self.out, encoding="utf-8") as f:
            self.assertNotIn("Q2(a)", f.read())

    def test_a_table_in_the_working_or_a_reasoned_parts_isnt_read(self):
        # A compute part's working may hold a table: not the answer, so not read, and the key
        # still passes with no row value.
        working = "The degrees sum to 12, and each edge adds 2 to the sum ([L2 p.3]).\n"
        self.edit("mock-exam1-key.md", working, working + "\n| Vertex | Degree |\n|---|---|\n| A | 3 |\n")
        self.assertEqual(self.run_key()[0], 0)
        # A reasoned() part's table is a cited working: not compared, no row unchecked.
        reasoned = "weight -1 is seen.\n"
        self.edit("mock-exam1-key.md", reasoned, reasoned + "\n| Step | Vertex |\n|---|---|\n| 1 | A |\n")
        rc, out = self.run_key()
        self.assertEqual(rc, 0, out)
        self.assertNotIn("Q2(b).", out)

    def test_an_answer_table_with_no_header_or_no_separator_fails(self):
        # The line after the table's first line was skipped unread as its separator, so a row there
        # with no value() passed, as did a first row read as the header. Each now fails with one
        # line, named by the table's first line, and none of its rows is keyed or reported.
        needs = HEADER.format(27, "Q2(a)")
        header, separator, row = "| Step | Vertex | Distance |\n", "|---|:---:|---|\n", "| 1 | S | 0 |\n"
        whole = "\n" + header + separator + row
        self.assertIn(whole, TABLE)
        self.tabled()
        table = whole
        for name, bad in (("a header, then a row", "\n" + header + row),
                          ("no header", "\n" + row),
                          ("no header, a separator second", "\n" + row + separator),
                          ("a row for a header", "\n| Step 1 | S | 9 |\n" + separator + row)):
            with self.subTest(name):
                self.edit("mock-exam1-key.md", table, bad)
                table = bad
                for body in (ROWS, BODY):
                    out = self.fails(needs, fill(body))
                    self.assertEqual([l for l in out.splitlines() if l.startswith("mock_key.py: ")],
                                     ["mock_key.py: " + needs])
                    self.assertNotIn("Q2(a).1", out)
        # A header with nothing under it has no separator row either; the twin passes.
        self.edit("mock-exam1-key.md", TABLE.replace(whole, table), "\n" + header)
        self.fails(needs)
        self.edit("mock-exam1-key.md", "\n" + header, TABLE)
        self.assertEqual(self.run_key(fill(ROWS))[0], 0)
        # The header's first cell in any case, emphasis aside.
        self.edit("mock-exam1-key.md", "| Step |", "| **STEP** |")
        self.assertEqual(self.run_key(fill(ROWS))[0], 0)

    def test_a_compute_parts_working_table_under_its_answer_prints_no_cell(self):
        # Right under `Answer: 6`, `| Edges | Sum |` over `| 6 | 12 |` printed KEY ROW UNCHECKED
        # Q1(a).6, which shows the answer.
        self.edit("mock-exam1-key.md", "Answer: 6\n", "Answer: 6\n\n| Edges | Sum |\n|---|---|\n| 6 | 12 |\n")
        out = self.fails(HEADER.format(15, "Q1(a)"))
        self.assertEqual([l for l in out.splitlines() if l.startswith("mock_key.py: ")],
                         ["mock_key.py: " + HEADER.format(15, "Q1(a)")])
        self.assertNotIn("Q1(a).6", out)
        # After a prose line it is the part's working, which a compute part may hold.
        self.edit("mock-exam1-key.md", "Answer: 6\n\n| Edges", "Answer: 6\n\nBy the sum:\n\n| Edges")
        self.assertEqual(self.run_key()[0], 0)

    def test_a_row_outside_the_answer_table_fails(self):
        # Three shapes KEY OK passed over: a hand-worked row after a blank line under the answer
        # table, one with no leading pipe right under its last row, and a quoted table in the
        # working. Each fails once, naming its line, never a cell.
        self.tabled()
        working = "S 0; A 2; B 3 through A; C 4 through B; T 7 through C ([L3 p.5]).\n"
        end = TABLE + "\n"
        for name, old, new, line in (
                ("after a blank line", end, end + "| 4 | 4471 | 4 |\n\n", 33),
                ("two after a blank line", end, end + "| 4 | 4471 | 4 |\n| 5 | T | 7 |\n\n", 33),
                ("no leading pipe", end, TABLE + "4 | 4471 | 4\n5 | T | 7\n\n", 32),
                ("quoted under the last row", end, TABLE + "> 4 | 4471 | 4\n\n", 32),
                ("after a line with no pipe", end, TABLE + "...\n4 | 4471 | 4\n\n", 33),
                ("no closing pipe, after a line with no pipe", end, TABLE + "...\n| 4 | 4471 | 4\n\n", 33),
                ("a quoted table", working, working + "\n> | Step | Vertex |\n> |---|---|\n> | 1 | 4471 |\n", 36),
                ("a nested quote's row", working, working + "\n > > | 4 | 4471 | 4 |\n", 35),
                ("a quoted table with no outer pipes", working,
                 working + "\n> Step | Vertex\n> ---|---\n> 1 | 4471\n", 36)):
            with self.subTest(name):
                self.edit("mock-exam1-key.md", old, new)
                out = self.fails(KEY_TABLE.format(line), fill(ROWS))
                self.assertEqual(out.count("KEY TABLE"), 1, out)
                self.assertNotIn("4471", out)
                self.edit("mock-exam1-key.md", new, old)
        # The twins: prose that starts with |, an escaped pipe right under the table, and the next
        # part's Answer: line right under it.
        for name, old, new in (
                ("prose", working, working + "\n|V| = 5, |E| = 6.\n"),
                ("an escaped pipe", end, TABLE + "So dist(T \\| S) holds.\n\n"),
                ("prose after a blank line", end, TABLE + "...\n\nHere |V| = 5 and |E| = 6.\n\n"),
                ("a row after a blank line, unpiped", end, TABLE + "\nSo P(T | S) = 1, as 4 | 8 shows.\n\n")):
            with self.subTest(name):
                self.edit("mock-exam1-key.md", old, new)
                rc, out = self.run_key(fill(ROWS))
                self.assertEqual(rc, 0, out)
                self.edit("mock-exam1-key.md", new, old)
        self.edit("mock-exam1-key.md", end + working + "\n**(b)** Answer: With S",
                  TABLE + "**(b)** Answer: With |V| = 3, S")
        rc, out = self.run_key(fill(ROWS))
        self.assertEqual(rc, 0, out)

    def test_a_compute_parts_rows_outside_its_table_pass(self):
        # KEY TABLE holds a trace or table part alone.
        working = "The degrees sum to 12, and each edge adds 2 to the sum ([L2 p.3]).\n"
        self.edit("mock-exam1-key.md", working, working + "\n| A | 3 |\n\n> | B | 3 |\n")
        self.assertEqual(self.run_key()[0], 0)

    def test_a_reasoned_parts_table_needs_no_header(self):
        # A reasoned() part's table is a cited working, never compared, so its form isn't held.
        answer = re.search(r"\*\*\(b\)\*\* Answer: .*\n", self.key().split("## Question 2")[1]).group(0)
        self.edit("mock-exam1-key.md", answer, answer + "\n| 1 | A |\n| 2 | B |\n")
        rc, out = self.run_key()
        self.assertEqual(rc, 0, out)

    def test_a_trace_parts_table_with_no_row_value_fails(self):
        # A trace or table part with a value() and no row value: a table anywhere in its block of
        # the key was worked by hand (S36). In the working, below the Answer: line's paragraph:
        working = "S 0; A 2; B 3 through A; C 4 through B; T 7 through C ([L3 p.5]).\n"
        self.edit("mock-exam1-key.md", working, working + TABLE.replace("3  through A.", "9"))
        out = self.fails(KEY_TABLE.format(30))
        self.assertNotIn("KEY ROW UNCHECKED", out)
        self.assertNotIn("KEY TABLE Q2(b)", out)

    def test_a_table_beside_the_answer_table_fails(self):
        # The answer table alone passes with its rows asserted.
        self.tabled()
        self.assertEqual(self.run_key(fill(ROWS))[0], 0)
        # A second table, worked by hand after the working line, fails though the part has row
        # values, named by its separator row's line, never a cell.
        working = "S 0; A 2; B 3 through A; C 4 through B; T 7 through C ([L3 p.5]).\n"
        self.edit("mock-exam1-key.md", working, working + "\n| Step | Vertex |\n|---|---|\n| 1 | S |\n")
        out = self.fails(KEY_TABLE.format(36), fill(ROWS))
        self.assertNotIn("line 28", out)
        self.assertNotIn("| S", out)

    def test_a_bold_working_line_doesnt_end_the_block(self):
        # Only the next part's Answer: line or a ## heading ends a part's block: a **(i)** working
        # line before a hand-worked table doesn't.
        working = "S 0; A 2; B 3 through A; C 4 through B; T 7 through C ([L3 p.5]).\n"
        self.edit("mock-exam1-key.md", working,
                  working + "\n**(i)** First pass:\n\n| Step | Vertex |\n|---|---|\n| 1 | S |\n")
        out = self.fails(KEY_TABLE.format(32))
        self.assertNotIn("KEY TABLE Q2(b)", out)

    def test_a_table_above_a_questions_first_answer_counts_in_its_first_part(self):
        # Between `## Question 2` and its first Answer: line, a table is in no part's block by
        # position: it goes to the part that Answer: line names, Q2(a), a trace part with a value.
        self.edit("mock-exam1-key.md", "## Question 2\n", "## Question 2\n| Step | Vertex |\n|---|---|\n| 1 | S |\n")
        out = self.fails(KEY_TABLE.format(25))
        self.assertNotIn("KEY TABLE Q2(b)", out)
        self.assertNotIn("| S", out)

    def test_a_table_above_a_compute_or_skipped_first_part_passes(self):
        # Q1(a) is a compute part: its working may hold a table, above its Answer: line too.
        self.edit("mock-exam1-key.md", "## Question 1\n", "## Question 1\n| Vertex | Degree |\n|---|---|\n| A | 3 |\n")
        self.assertEqual(self.run_key()[0], 0)
        # A skipped trace part's table isn't held either.
        self.edit("mock-exam1-key.md", "## Question 2\n", "## Question 2\n| Step | Vertex |\n|---|---|\n| 1 | S |\n")
        guarded = BODY.replace('    value("exam1", "Q2(a)"', '    if not skipped("exam1", "Q2(a)"):\n'
                               '        value("exam1", "Q2(a)"')
        rc, out = self.run_key(fill(guarded, skip='{"exam1": ["Q2(a)"]}'))
        self.assertEqual(rc, 0, out)

    def test_a_table_with_no_leading_pipes_fails_as_unread(self):
        # Right under the Answer: line but without leading pipes, so it isn't read as the answer.
        self.tabled("\nStep | Vertex | Distance\n--- | --- | ---\n1 | S | 0\n")
        out = self.fails("exam1 KEY TABLE Q2(a): line 28: a table in a trace or table part's key")
        self.assertNotIn("KEY ROW UNCHECKED", out)
        # A thematic break (---) holds no |, so it isn't a table.
        self.edit("mock-exam1-key.md", "--- | --- | ---\n", "---\n")
        self.assertEqual(self.run_key()[0], 0)
        # A part with row values fails the same way, and its unread table's rows are lacking.
        self.edit("mock-exam1-key.md", "---\n1 | S", "--- | --- | ---\n1 | S")
        out = self.fails("exam1 KEY LACKS Q2(a).1", fill(ROWS))
        self.assertIn(KEY_TABLE.format(28), out)

    def test_a_table_part_is_held_the_same_and_a_skipped_one_isnt(self):
        # Q3(a)'s types are compute | table: table counts. Skipped, its table isn't compared.
        working = "The closed 3-walks from vertex 1 are 1 2 3 1 and 1 3 2 1.\n"
        self.edit("mock-exam1-key.md", working, working + "\n| Walk |\n|---|\n| 1 2 3 1 |\n")
        self.fails("exam1 KEY TABLE Q3(a): line 43:")
        guarded = BODY.replace('    value("exam1", "Q3(a)"', '    if not skipped("exam1", "Q3(a)"):\n'
                               '        value("exam1", "Q3(a)"')
        self.edit("mock-exam1-key.md", "**(a)** Answer: 2\n",
                  "**(a)** Answer: Skipped tonight: exam1 Q3(a) needs rewording.\n")
        rc, out = self.run_key(fill(guarded, skip='{"exam1": ["Q3(a)"]}'))
        self.assertEqual(rc, 0, out)

    def test_a_skipped_part_is_left_out_and_the_rest_still_checked(self):
        # The key recheck writer's `question` part (08-practice step 8.1): its answer no longer
        # matches, and even an assert on its instance fails, yet every other part holds.
        self.edit("mock-exam1-key.md", "Answer: S A B C T, dist(T) = 7", "Answer: S A C B T, dist(T) = 7")
        guarded = BODY.replace('    value("exam1", "Q2(a)"', '    if not skipped("exam1", "Q2(a)"):\n'
                               '        assert False, "exam1 Q2(a): a tie"\n    value("exam1", "Q2(a)"')
        rc, out = self.run_key(fill(guarded, skip='{"exam1": ["Q2(a)"]}'))
        self.assertEqual(rc, 0, out)
        self.assertNotIn("Q2(a)", out.replace("skipped: Q2(a)", ""))
        self.assertEqual(out.strip().splitlines()[-1],
                         "KEY OK: exam1: 3 of 9 parts asserted; reasoned: Q2(b), Q4(a), Q4(b), Q4(c), Q4(d); "
                         "skipped: Q2(a)")
        with open(self.out, encoding="utf-8") as f:
            self.assertNotIn("Q2(a)", f.read())
        # Every other part is still held to its value.
        self.edit("mock-exam1-key.md", "**(a)** Answer: 6", "**(a)** Answer: 5")
        self.fails("FAIL  exam1 Q1(a)", fill(guarded, skip='{"exam1": ["Q2(a)"]}'))

    def test_a_skipped_parts_answer_replaced_by_the_skip_line_passes(self):
        # The key recheck writer replaces a `question` part's answer with a fixed line and deletes
        # its working (agent-briefs.md, "Key recheck"): the checker never compares it.
        self.edit("mock-exam1-key.md",
                  "Answer: S A B C T, dist(T) = 7\n\nS 0; A 2; B 3 through A; C 4 through B; T 7 through C ([L3 p.5]).\n",
                  "Answer: Skipped tonight: exam1 Q2(a) needs rewording.\n")
        guarded = BODY.replace('    value("exam1", "Q2(a)"', '    if not skipped("exam1", "Q2(a)"):\n'
                               '        value("exam1", "Q2(a)"')
        rc, out = self.run_key(fill(guarded, skip='{"exam1": ["Q2(a)"]}'))
        self.assertEqual(rc, 0, out)
        self.assertEqual(out.strip().splitlines()[-1],
                         "KEY OK: exam1: 3 of 9 parts asserted; reasoned: Q2(b), Q4(a), Q4(b), Q4(c), Q4(d); "
                         "skipped: Q2(a)")
        # Unskipped, the same key fails on that part: the line is no answer.
        self.fails("FAIL  exam1 Q2(a)")

    def test_a_skipped_part_whose_computation_raises_is_never_run(self):
        # A reference that raises on a skipped part's degenerate instance: under skipped(), the
        # whole computation never runs, and every other part is still checked.
        body = BODY.replace('    value("exam1", "Q1(b)", degree4(5, 9))\n',
                            '    if not skipped("exam1", "Q1(b)"):\n'
                            '        value("exam1", "Q1(b)", degree4(5, 99))\n')
        rc, out = self.run_key(fill(body, skip='{"exam1": ["Q1(b)"]}'))
        self.assertEqual(rc, 0, out)
        self.assertIn("PASS  exam1 Q2(a)", out)
        self.assertEqual(out.strip().splitlines()[-1],
                         "KEY OK: exam1: 3 of 9 parts asserted; reasoned: Q2(b), Q4(a), Q4(b), Q4(c), Q4(d); "
                         "skipped: Q1(b)")
        self.edit("mock-exam1-key.md", "**(a)** Answer: 6", "**(a)** Answer: 5")
        self.fails("FAIL  exam1 Q1(a)", fill(body, skip='{"exam1": ["Q1(b)"]}'))

    def test_an_unguarded_skipped_computation_that_raises_says_where_it_goes(self):
        # value()'s arguments run before value() can drop the part, so the run stops; it says so.
        body = BODY.replace("degree4(5, 9)", "degree4(5, 99)")
        out = self.fails("values() stopped: AssertionError", fill(body, skip='{"exam1": ["Q1(b)"]}'))
        self.assertIn("go under `if not skipped(slug, part):`", out)
        out = self.fails("values() stopped: AssertionError", fill(body))
        self.assertNotIn("skipped(slug, part)", out)

    def test_a_stop_in_a_part_skip_doesnt_name_gives_no_skip_hint(self):
        # Round 7: the hint sends the writer to skipped() only when the stop is in a part SKIP
        # names. An unskipped part's own assert names its part, so no hint prints.
        guarded = BODY.replace('    value("exam1", "Q2(a)"', '    if not skipped("exam1", "Q2(a)"):\n'
                               '        value("exam1", "Q2(a)"')
        body = guarded + '    assert False, "exam1 Q1(a): a tie on distance"\n'
        out = self.fails("assert failed: exam1 Q1(a): a tie on distance", fill(body, skip='{"exam1": ["Q2(a)"]}'))
        self.assertNotIn("skipped(slug, part)", out)
        # A stop whose line names no part may be in a skipped one: the hint is said as an if.
        body = guarded + '    {}["S A B C T, dist(T) = 7"]\n'
        out = self.fails("values() stopped: KeyError", fill(body, skip='{"exam1": ["Q2(a)"]}'))
        self.assertIn("if this stop is in a part SKIP names", out)

    def test_a_skip_naming_no_part_of_the_mock_fails(self):
        self.fails("exam1 SKIP NAMES Q9(a), NOT IN THE MOCK", fill(skip='{"exam1": ["Q9(a)"]}'))
        for skip in ('{"exam2": ["Q1(a)"]}', '{"exam1": "Q1(a)"}', '{"exam1": ["7"]}'):
            with self.subTest(skip=skip):
                self.fails("SKIP: a key that isn't a slug in MOCKS", fill(skip=skip))

    def test_a_key_answer_that_differs_fails(self):
        self.edit("mock-exam1-key.md", "Answer: S A B C T, dist(T) = 7", "Answer: S A C B T, dist(T) = 7")
        self.fails("FAIL  exam1 Q2(a): the key's answer isn't the value in practice/mock-values-key.md")

    def test_emphasis_a_period_and_spacing_dont_count(self):
        self.edit("mock-exam1-key.md", "**(a)** Answer: 6", "**(a)** Answer: **6**.")
        self.edit("mock-exam1-key.md", "**(b)** Answer: 3", "**(b)** Answer: __3__")
        self.edit("mock-exam1-key.md", "**(a)** Answer: 2", "**(a)** Answer: _2_")
        self.edit("mock-exam1-key.md", "Answer: S A B C T, dist(T) = 7", "Answer: `S A  B C T`, dist(T)  = 7")
        self.assertEqual(self.run_key()[0], 0)

    def test_marks_that_are_the_values_own_text_count(self):
        # A lone ** or a __name__ is the value's own text, not emphasis (round 6).
        key = os.path.join(self.hub, "practice", "mock-exam1-key.md")
        with open(key, encoding="utf-8") as f:
            original = f.read()
        walks = 'value("exam1", "Q3(a)", closed_walks([[0, 1, 1], [1, 0, 1], [1, 1, 0]], 3, 0))'
        for computed, answer, rc in (("n**2", "n2", 1), ("n**2", "n**2", 0), ("__init__", "init", 1),
                                     ("__init__", "__init__", 0), ("2", "_2_", 0), ("2.", "2", 0),
                                     ("a  b", "a b", 0)):
            with self.subTest(computed=computed, answer=answer):
                with open(key, "w", encoding="utf-8") as f:
                    f.write(original.replace("**(a)** Answer: 2", f"**(a)** Answer: {answer}", 1))
                got, out = self.run_key(fill(BODY.replace(walks, f'value("exam1", "Q3(a)", {computed!r})')))
                self.assertEqual(got, rc, out)

    def test_a_file_that_isnt_utf8_is_named(self):
        with open(os.path.join(self.hub, "practice", "mock-exam1-key.md"), "ab") as f:
            f.write("caf\xe9".encode("latin-1"))
        self.fails("mock-exam1-key.md isn't UTF-8 text")

    def test_a_computable_part_needs_a_value(self):
        without = fill(BODY.replace('    value("exam1", "Q3(a)"', '    0 and value("exam1", "Q3(a)"'))
        out = self.fails("exam1 UNCHECKED Q3(a) (compute, table): add a value()", without)
        self.assertNotIn("UNCHECKED Q2(b)", out)
        for kind, computable in (("trace", True), ("compute", True), ("table", True), ("classify", False),
                                 ("true-false", False), ("design", False)):
            with self.subTest(kind):
                q3 = "## Question 3: Counting walks (2 points)\n\nType: "
                self.edit("mock-exam1.md", q3 + "compute | table", q3 + kind)
                if computable:
                    self.fails(f"exam1 UNCHECKED Q3(a) ({kind})", without)
                else:
                    self.assertEqual(self.run_key(without)[0], 0)
                self.edit("mock-exam1.md", q3 + kind, q3 + "compute | table")

    def test_a_reasoned_part_is_listed(self):
        rc, out = self.run_key(fill(BODY.replace(
            '    value("exam1", "Q3(a)", closed_walks([[0, 1, 1], [1, 0, 1], [1, 1, 0]], 3, 0))',
            '    reasoned("exam1", "Q3(a)", "drawn by hand")')))
        self.assertEqual(rc, 0, out)
        self.assertIn("3 of 9 parts asserted; reasoned: Q2(b), Q3(a), Q4(a)", out)

    def test_a_reasoned_part_needs_its_why(self):
        self.fails('reasoned(\'exam1\', \'Q3(a)\') needs a why',
                   fill(BODY + '    reasoned("exam1", "Q3(a)", " ")\n'))

    def test_a_part_inherits_its_question_type_unless_it_has_its_own(self):
        self.edit("mock-exam1.md", "Type: justify\nTopic: §2, §3", "Topic: §2, §3")
        self.fails("exam1 UNCHECKED Q2(b) (trace)")

    def test_a_type_line_in_a_code_block_doesnt_count(self):
        self.edit("mock-exam1.md", "**(a) (1 pt)** Every tree", "```\nType: compute\n```\n\n**(a) (1 pt)** Every tree")
        self.edit("mock-exam1.md", "**(b) (1 pt)** Every graph", "**(b) (1 pt)**\n\n```\nType: compute\n```\n\nEvery graph")
        self.assertEqual(self.run_key()[0], 0)

    def test_lines_in_a_figure_block_dont_count(self):
        figure = ('<svg viewBox="0 0 10 10" role="img" aria-label="x">\n<text x="1" y="1">a\nType: compute\n'
                  '## Question 9\n**(z) (1 pt)** z</text>\n</svg>\n\n')
        self.edit("mock-exam1.md", "**(a) (1 pt)** Every tree", figure + "**(a) (1 pt)** Every tree")
        self.assertEqual(self.run_key()[0], 0)
        one_line = '<svg role="img" aria-label="y"><g/></svg>\nType: compute\n\n'
        self.edit("mock-exam1.md", "**(b) (1 pt)** Every graph", one_line + "**(b) (1 pt)** Every graph")
        self.fails("exam1 UNCHECKED Q4(a) (compute)")

    def test_a_line_break_in_the_mock_other_than_a_newline(self):
        # mockpage.py refuses it; split here at newlines alone, the Type: line would hide (round 3).
        self.edit("mock-exam1.md", "**(a) (1 pt)** Every tree", "Some prose.\x0cType: compute\n\n**(a) (1 pt)** Every tree")
        self.fails("a line break other than a newline: run mockpage.py")

    def test_a_value_for_a_part_the_mock_lacks_or_twice(self):
        self.fails("exam1 NOT IN THE MOCK Q5(a)", fill(BODY + '    value("exam1", "Q5(a)", 1)\n'))
        self.fails("exam1 TWICE Q1(a)", fill(BODY + '    value("exam1", "Q1(a)", 6)\n'))
        self.fails("value()'s first argument isn't a slug in MOCKS", fill(BODY + '    value("exam1-2", "Q1(a)", 6)\n'))

    def test_swapped_arguments_print_no_value(self):
        # Swapped, an argument the message would name is an answer (round 9).
        self.fails("value()'s first argument isn't a slug in MOCKS",
                   fill(BODY + '    value("S A B C T, dist(T) = 7", "exam1", "Q4(a)")\n'))
        self.fails("value()'s second argument isn't a part id like Q2(a)",
                   fill(BODY + '    value("exam1", "S A B C T, dist(T) = 7", "Q4(a)")\n'))
        self.fails("reasoned()'s second argument isn't a part id like Q2(a)",
                   fill(BODY + '    reasoned("exam1", "S A B C T", "a proof")\n'))

    def test_a_stop_in_values_prints_no_message_but_its_own_asserts(self):
        out = self.fails("assert failed: exam1 Q4(a): a tie on distance",
                         fill(BODY + '    assert False, "exam1 Q4(a): a tie on distance"\n'))
        self.assertRegex(out, r"mock_key\.py:\d+: assert failed")
        out = self.fails("values() stopped: KeyError at mock_key.py:",
                         fill(BODY + '    {}["S A B C T, dist(T) = 7"]\n'))
        self.assertIn("its message isn't printed", out)
        # Round 10: an exit, and anything the reference prints, stay off the terminal too.
        self.fails("values() stopped: SystemExit at mock_key.py:",
                   fill(BODY + '    raise SystemExit("S A B C T, dist(T) = 7")\n'))
        rc, out = self.run_key(fill(BODY + '    import sys\n    print("S A B C T, dist(T) = 7")\n'
                                           '    print("S A B C T", file=sys.stderr)\n'))
        self.assertEqual(rc, 0, out)

    def test_the_key_and_the_mock_have_the_same_parts(self):
        self.edit("mock-exam1-key.md", "**(d)** Answer: True\n", "")
        self.fails("exam1 KEY LACKS Q4(d)")
        self.edit("mock-exam1-key.md", "**(c)** Answer:", "**(d)** Answer: True\n\n**(e)** Answer: x\n\n**(c)** Answer:")
        self.fails("exam1 KEY HAS Q4(e), NOT IN THE MOCK")

    def test_a_part_twice_in_the_key(self):
        self.edit("mock-exam1-key.md", "**(d)** Answer: True\n", "**(d)** Answer: True\n\n**(d)** Answer: True\n")
        self.fails("exam1 KEY TWICE Q4(d)")

    def test_no_key_yet_still_writes_the_values(self):
        os.remove(os.path.join(self.hub, "practice", "mock-exam1-key.md"))
        self.fails("NO KEY practice/mock-exam1-key.md: write it from practice/mock-values-key.md")
        with open(self.out, encoding="utf-8") as f:
            self.assertIn("- Q2(a): S A B C T, dist(T) = 7", f.read())

    def test_an_empty_checker_fails(self):
        self.fails("NO MOCKS", fill(mocks="[]"))
        self.fails("exam1 UNCHECKED Q1(a)", fill(body="    pass\n"))

    def test_a_mock_of_proofs_alone_needs_no_value(self):
        with open(os.path.join(self.hub, "practice", "mock-proofs.md"), "w", encoding="utf-8") as f:
            f.write("# P\n\n**Time:** 5 minutes. **Total:** 2 points.\n\n---\n\n"
                    "## Question 1: Trees (2 points)\n\nType: prove\nTopic: §2\n\nProve it.\n")
        with open(os.path.join(self.hub, "practice", "mock-proofs-key.md"), "w", encoding="utf-8") as f:
            f.write("# ANSWER KEY: P\n\n## Question 1\n\n**(a)** Answer: by induction on n\n")
        rc, out = self.run_key(fill(body="    pass\n", mocks='["proofs"]'))
        self.assertEqual(rc, 0, out)
        self.assertIn("KEY OK: proofs: 0 of 1 parts asserted; reasoned: Q1(a)", out)
        page = os.path.join(self.hub, "page.html")
        with open(page, "w", encoding="utf-8") as f:
            f.write("<p>Prove it.</p>")
        r = subprocess.run([sys.executable, os.path.join(REPO, "skills", "exam-prep", "scripts", "mock_leak.py"), page,
                            os.path.join(self.hub, "practice", "mock-proofs-key.md"), self.out],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_value_on_two_lines_and_a_mock_called_values(self):
        for broken in ("a\\nb", "a\\rb", "a\\x0cb", "a\\x85b"):
            with self.subTest(broken=broken):
                self.fails("spans lines", fill(BODY + f'    value("exam1", "Q4(a)", "{broken}")\n'))
        self.fails("a mock can't be called 'values'", fill(mocks='["exam1", "values"]'))

    def test_an_empty_answer_or_one_outside_a_question_block(self):
        self.edit("mock-exam1-key.md", "**(d)** Answer: True", "**(d)** Answer:")
        self.fails("exam1 KEY EMPTY Q4(d)")
        self.edit("mock-exam1-key.md", "**(d)** Answer:", "**(d)** Answer: True")
        self.edit("mock-exam1-key.md", "## Question 4\n", "## Question 4: True or false\n")
        self.fails("exam1 KEY LINE ")

    def test_a_crash_keeps_the_last_good_output(self):
        self.assertEqual(self.run_key()[0], 0)
        with open(self.out, encoding="utf-8") as f:
            good = f.read()
        rc, out = self.run_key(fill(BODY + '    value("exam1", "Q4(a)", degree4(5, 20))\n'))
        self.assertNotEqual(rc, 0)
        # The reference's own assert: its message may hold a value, so only where it stopped.
        self.assertIn("values() stopped: AssertionError at reference.py:", out)
        self.assertNotIn("no such graph", out)
        with open(self.out, encoding="utf-8") as f:
            self.assertEqual(f.read(), good)
        self.assertEqual([n for n in os.listdir(os.path.join(self.hub, "practice")) if n.endswith(".tmp")], [])


if __name__ == "__main__":
    unittest.main()
