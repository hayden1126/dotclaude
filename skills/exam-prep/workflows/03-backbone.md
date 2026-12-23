# 03 Backbone

Baseline as of 2026-12-22; changes only via `12-retro`.

The backbone turns source-ordered extracts into the notes' plan: concept order, every section
number, title and link id, the conventions, the figures, how each part is tested, and a coverage
matrix proving nothing was dropped. Parallel writers start from it, so it is written by the main
session alone and fixed before any writer starts (FB-060, FB-054). The output is
`_build/backbone.md`, from `<skill>/templates/backbone.md.tmpl`.

## Step 1: Read every extract

On a hub with an archived exam (FB-183), read each folder's top level only: a `<slug>/` folder in
it holds that exam's files.

The main session reads all of `_build/extract/` and `_build/solutions/` (a set's conventions
show in its official solutions; the backbone quotes none of their answers), every staff item in
the Ed digest (a convention such as a tie-break may be tagged `scope` or `format`, not only
`hint`) and the practice questions. When an extract or a solutions file got something wrong,
re-check it on the page image, then fix it in that file itself (writers read both), list it at
the top of the backbone, and carry it into the checker. An extract correction gives what the
extract read and what the page reads; a solutions-file correction names its doc, page and part
only, never a value (`HW1S p.2, Q2a: corrected in the solutions file (re-read at 300 dpi)`),
since mock writers and the sheets' gap scan read the backbone. Read MANIFEST.md's topic cuts too: under
the backbone's Conventions block, one line per cut, naming the subsections it reaches and what of
it stays in scope (04-write banners the material it takes out). A cut first seen in the Ed digest during the build goes under MANIFEST.md's Topic
cuts too, logged in STATUS as a judgment call.

## Step 2: Order by concept

Sections follow the order a reader needs: a concept before its first use, a procedure after the
model it runs on. Slide order and lecture boundaries don't decide it (FB-050). Split the notes
into sections of a size one writer can own, one file each (`notes/NN-<slug>.md`).

Weight depth by how the exam tests (FB-064): a procedure the practice traces gets full depth and a
worked example; definitional material stays brief. Mark each section `concise` or `full`.

**Depth labels and word ceilings** (STYLE S33, S35). Give each subsection its depth label in its
row's Depth cell: Know cold, Use, Recognize or Not on <exam>, from CLAUDE.md's exam-format
statement, or `inferred` with the reason; its writer opens the subsection with that label. Each
label has a fixed word cap, whatever the hours: Know cold 550, Use 350, Recognize 120 (S35), Not on
<exam> 150; the Must-know list has none. Two sections rewritten in S34's form set the first two;
how a whole course fits them is unmeasured, and a later retro tunes them. Then write each section's word ceiling on its own line under
its table, `- Words: <W>`, W the smaller of:

- its subsections' caps added up, leaving out the Must-know list and every `Not on <exam>`
  subsection, as `notes_size.py` leaves them out;
- its share of the reading time: 90% of PLAN.md's `Notes: <N> minutes of reading` times 150
  words a minute, times the section's weight over the weight of every section, a subsection
  weighing 3 for Know cold, 2 for Use, 1 for Recognize and nothing for Not on <exam> (nor the
  Must-know list). The other 10% is left for what is read on top of the ceilings: the section
  intros, the Must-know lists and the `Not on <exam>` subsections. The 90% is an unmeasured
  starting value, like the caps, which a later retro tunes. On a reopened hub, an older in-scope subsection with no Depth cell weighs 1 until a `10-polish`
  `length` pass labels it, so the old sections still take their share of the minutes. With
  `Notes: none: caps only` there is no share, and W is the caps' sum.

Round W down to a whole word. `notes_size.py` (`04-write` step 4) reads the first `Words:` in the
section's block, from its `## §N` heading to the next `## ` (`Words: 2,400` reads too), and counts
each subsection from its `##` heading to the next heading of that level or higher. It sets W
against the section's capped subsections' words summed, every `##` subsection but the
`-must-know` one and each one whose Depth line reads `Not on <exam>`, never the whole file: the
Must-know list, which has no cap, counts toward no ceiling, and a `Not on <exam>` subsection, kept
and never cut (FB-121), counts toward none either; its words over its 150 cap are reported as a
note.

**The small cases** (S34). The section's `Small cases:` line names, for each Know cold and Use
subsection, the case it opens on: its data (small enough to count by hand), the methods or steps
it shows, and its `fig-` id, or `table` or `code` where there is nothing to draw. Two subsections
that build on each other use one case. Fresh numbers, as for a worked example (S7).

**Worked examples per depth** (S35). The section's `Worked examples:` line lists at most S35's
count for each subsection's label: one for Know cold, at most one for Use, none for Recognize or
`Not on <exam>`. A second example for a Know cold subsection is listed only when the student asked
for it, with the ask logged in STATUS. `compare-notes.py` fails NOT IN THE NOTES on any listed
example the notes leave out, so an example past the count would force its writer past S35.

## Step 3: Fix the ids

Every section, subsection, lettered set member, figure and worked example gets its id now:
`sec-N`, `sec-N-<slug>`, `set-<name>-a`, `fig-N-<slug>`, `ex-N-<slug>`. Writers use them verbatim;
a link names its target in words. Worked examples and figures also get display numbers in section
order ("Worked example 4.3", "Fig 5.1"), so a link from another section can name them. Lettered
sets are lettered once, here, with their source. Each section ends with a "Must know" subsection
(`sec-N-must-know`).

## Step 4: State the conventions once

Every convention an answer depends on (a tie-break order, when a check runs, how a board is
numbered) goes in the Conventions block with the one subsection that states it; every other use
links there (FB-065). Where the slides and the official solutions disagree, say which one the
answers follow, in that same place. The block also holds the Notation table: every symbol,
letter and abbreviation the notes use, one row per meaning (a letter that means two things gets
two rows), with what it means, the sections that use it and its staff source (the staff sheet,
solution or post that writes it so). Notation the staff's own sheets use wins over the slides'
and over a hub's own conventions (FB-089). Each Write brief carries its section's rows, so a
letter another section uses for something else is said where it is first used (S15, FB-072). An erratum (an official
answer that is wrong, settled with the checker or the source: `05-verify` step 1) gets one line
here naming its doc and part only, never a value (`Erratum: HW1S, HW1 Q2a: the official answer is
wrong; the corrected value is on the part's Erratum line in its solutions file`): mock writers and
the sheets' gap scan read the backbone. The corrected value sits only on the `Erratum:` line under
the part's `Solution [` line in its set's solutions file, and STATUS logs the erratum by doc, page
and part.

## Step 5: Shortlist the figures

Diagrams are often faster to learn from than words, and notes with too few get set aside for the
slides; notes that carry every slide diagram bury the ones that teach. So the figures come from a
sweep, then a cut (STYLE S11).

1. **The mechanism sweep.** Section by section, list every candidate in the backbone's Mechanism
   sweep table, one row each: every mechanism whose parts pass data (a pipeline whose stages hand
   values on), every construction whose count or shape matters, every comparison of two
   structures, every trace of a drilled procedure, and every small case to be drawn (step 2); the slides' own diagrams for the section are candidates too
   (FB-062). Each row is kept or cut, with a short reason: a redundant, decorative or out-of-scope
   slide diagram is cut freely, since the slides' diagrams are candidates, not a quota.
2. **Diagram-taught.** Mark each section `Diagram-taught: yes` when its slides teach it through
   diagrams (cite them), else `no`, on the line beside its Figures line. A `yes` section keeps at
   least one figure and leads with it, as its first subsection's small case. An older section this run doesn't sweep (a reopened hub's,
   one `11-next-exam`'s source path leaves as written, or one a `10-polish` figure pass over other
   sections leaves) that has no line gets
   `- Diagram-taught: pre-S11` (FB-015): `coverage_check.py` passes it with a warning naming
   `10-polish`'s figure pass, which sets `yes` or `no`, while a section with no line at all fails
   once any section carries one.
3. **The shortlist.** Every kept row becomes a row of the Figure shortlist, saying why prose isn't
   enough, and its kind: `static` (drawn as SVG), `step-through` (each trace of a drilled
   procedure, fed later by the checker's data, FB-117) or `slide image` (a slide's own picture,
   cropped, only for a reference picture too costly to redraw: a component photo, a dense
   schematic; a mechanism is always redrawn). The shortlist lives in the backbone's Figure
   shortlist table, and STATUS points there; each figure is also on its section's Figures line.
   Every backticked id in the backbone is in the registry `linkcheck.py` checks, so a figure
   dropped later loses both its shortlist row and its Figures line.
4. **The student's adds and cuts.** While the build's `Build running` line stands, or
   `11-next-exam`'s "A source added to this exam" runs this stage under its own, nothing is
   asked (hard rule 1, and while a mock is untaken the student has looked away), and the
   figures are built from the shortlist as it stands: write the shortlist rows and the Mechanism
   sweep's cut rows of the sections this run swept, one line each, to `_build/logs/figures.md`.
   While STATUS has a `Figure shortlist:` line, the rows the log already holds are still waiting
   for the student, so they stay and only a section this run swept again has its rows replaced (a
   source path's run doesn't drop the build's rows); with no such line, the rows there were
   reviewed (refused, settled by a figure pass, or a previous exam's), so this run's rows replace
   them. Then put `Figure shortlist: <N> kept, <M> cut, for the student to review
   (_build/logs/figures.md)` in STATUS as a judgment call (hard rule 10), counting only the rows
   the log now holds, in place of any `Figure shortlist:` line already there (STATUS keeps one).
   `08-practice` step 8's opening offers it; after `Stage 08 built`, when that opening has
   passed, the source path's step 5 report to the student offers it instead. The student's adds
   and cuts go in by a `10-polish` figure pass, a cut of a figure the build already drew among
   them. Run alone, which
   means with no `Build running` line, on request with the student present, or as a `10-polish`
   figure pass (which runs this step under its own `Build running` line), name the shortlist and
   the cut rows, one line each, in the run's report before any figure is built (FB-062), ending
   with "say so to change it", and build from the shortlist as it stands without waiting: the
   answer is known, so it isn't asked (FB-022). Apply any add or cut the student then sends.

`coverage_check.py` (step 8) fails a `Diagram-taught: yes` section whose Figures line names no
figure.

## Step 6: Map how it's tested

Every practice question part gets a row in the How it's tested table: its shape and conventions
(from its extract block's `**Shape:**` and `**Conventions:**` lines) and the subsection that
teaches it. Every subsection but the Must-know list lists its practice and a "How it's tested"
line (FB-063). A claim
about the exam itself (what it will ask, its format, what it stresses) cites the instructor's
exam-format statement or an item in the Ed digest's tag sections (staff-authored, or an endorsed
answer), never a student signal or a guess (FB-012).

## Step 7: Generate the worked examples and small cases

Generate only the examples and small cases the backbone lists (step 2).
Worked examples use fresh numbers, not the homework's (FB-071). Their data and every trace come
from the checker (`python3 -I _build/verify/examples.py` writes
`_build/verify/examples.out.md`): a hand-picked input has been unsolvable or degenerate, and hand
traces were wrong seven times in one run (L50). Each example's section prints its `**Result:**` on one
line, in the notes' own Markdown (names in backticks, math in LaTeX, or plain Unicode math in plain-text notes), since the notes
paste it as it stands. A small case with a number in it is a
`value-<slug>` section holding its data and one `**Result:**` line per count, written as the notes
write it (`2 × 5 × 7 = 70`), which `compare_notes.py` then looks for in the notes. If the generator runs for minutes, stop and fix it
(constant-time membership, flushed output; L51). When nothing in the course is computable, the
writers make the examples and `05-verify`'s reviewers check them against the cited sources.

## Step 8: The coverage matrix

Map every extract block to a subsection, or to `skip (why)` for logistics, credits and photos with
no exam content (FB-061). A row's first cell names blocks as `D4 pp.17-20, 23`, `D4 p.1, p.32`,
`D2 #/3-7` (reveal slides by horizontal index), `HW1 Q1-Q3` or `HW1 Q3a-d`; a source without pages
(a Word file, code) is mapped whole by `W1 (all)`. A part range (`HW1 Q3a-d`) covers only those
parts, so a part the row leaves out shows as unmapped. A row's last cell is `skip (why)` or
subsection numbers (`2.3, 2.4`), with any note in parentheses after them. Then run
`python3 -I <skill>/scripts/coverage_check.py`: it lists every block no row covers, every row it
can't parse or whose target isn't a subsection, and every line that looks like a block header
but isn't one.

## Done when

`coverage_check.py` exits 0 (every block mapped, every diagram-taught section with its figure);
every id is in the registry; every subsection of a section this run writes has its Depth cell,
and every such section its `Words:` line (step 2); an older section on a reopened hub without
them is reported, never sent back, until a `10-polish` `length` pass (on the student's ask)
rewrites it; every section this run
writes has its Diagram-taught line, and every
older section without one is marked `pre-S11` (step 5.2, FB-015); the backbone holds the figure
shortlist (logged in STATUS as one `Figure shortlist:` line while the build's or the source
path's `Build running` line stands, named in the report with "say so to change it" when run
alone or in a `10-polish` figure pass); every practice question part has its How it's tested row; `examples.py` exits 0, or PLAN.md's Checker line says nothing in the course
is computable; and the backbone is committed.
