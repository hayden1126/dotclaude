# 04 Write

Baseline as of 2026-12-22; changes only via `12-retro`.

Writing turns the extracts into the topic notes, `notes/NN-<slug>.md`, one file per backbone
section. The notes are the source of truth: the page, the cheat sheet and the mock all derive from
them. Writers work in parallel because the backbone already fixed every section number, title and
link id (FB-054); a wiring pass then joins the files single-threaded (FB-091).

## Step 1: Check the inputs

- `_build/backbone.md` is committed, gives every subsection of a section this run writes its
  Depth cell and every such section its `Words:` ceiling (`03-backbone` step 2), and
  `coverage_check.py` reports 0 unmapped. An older section on a reopened hub, written before
  depth labels, has neither: it is measured and reported (step 4.7), never sent back, until a
  `10-polish` `length` pass (on the student's ask) rewrites it.
- `_build/verify/examples.out.md` holds the data and traces of every worked example and small case the backbone
  lists (`03-backbone`, step 7). When PLAN.md's Checker line says nothing in the course is
  computable there is no such file: writers build the examples from their cited sources, and
  `05-verify`'s reviewers check every value against them.
- `_build/STYLE.md`, the hub's copy of the skill's `templates/STYLE.md`, exists. Writers follow
  all of it; S14 to S32 are the wording rules a cold reader needs (FB-030, FB-072 to FB-089), and
  S33 (each subsection's depth label), S34 (its order: small case first, the concise box after it)
  and S35 (its length) shape every subsection.
- The backbone holds its figure shortlist (`03-backbone` step 5.4: logged in STATUS while the
  build's `Build running` line or `11-next-exam`'s source path's stands; run alone without one,
  or in a `10-polish` figure pass, named in the report with "say so to change it"), and each section carries its
  `Diagram-taught` line: `yes`, `no`, or `pre-S11` for a section written before the widened S11
  (FB-015).

## Step 2: Plan the writers

One writer per backbone section file: with the ids fixed, writing fans out by topic (FB-054). A
course of two or three short sections may be written by the main session alone. For each
writer, list in STATUS before spawning: its file, its backbone section, the extract blocks the
coverage matrix maps into it, and the `examples.out.md` parts it uses.

## Step 3: Spawn one wave

Load the delegation skill first (FB-003). Fill one brief per writer from
`<skill>/templates/agent-briefs.md`, section "Write", and spawn them all at once, unnamed (L45),
each writing its own new file. With a pilot on PLAN.md's `Pilot:` line (`06-site`'s "A pilot",
FB-127) and no `Pilot: <unit> done` line in STATUS yet, the pilot unit's writer goes alone first
(its link check: step 5's `--sections` run), and the other writers start once the student's
comments on its published page are folded into the format's rules (then STATUS gains that line,
and this wave is the other units' writers, launched together). The brief's Format section holds
the Markdown forms `06-site`'s converter reads (headings, steps, lettered sets, worked examples, How it's tested, Pitfall and FIG
lines). What every writer is held to, the main session
writing alone included, beyond STYLE:

- **The backbone is fixed.** Headings, numbers, titles and ids are the backbone's, verbatim: one
  heading per registry row, carrying its id (`## 3.2 <title> {#sec-3-<slug>}` under the file's
  `# §3 <title>`). A link to a section another writer owns uses that section's backbone id; it
  resolves once both files exist. An archived section (FB-183) is linked at the earlier page's URL,
  from the brief's slot for it.
- **No number by hand** (FB-090). A trace, a computed value or a table of results comes from
  `examples.out.md`. When a value isn't there, the writer writes `TODO-VERIFY: <what to compute,
  from which inputs>` and moves on; `05-verify` fills it from the checker. With no checker there
  is nothing to mark: every value comes from a cited source, and a step that derives one shows its
  working for `05-verify`'s reviewers.
- **Fresh numbers** (FB-071). Worked examples use the checker's data (with no checker, an instance
  built from the sources), never a homework's or a recitation's numbers.
- **Answers.** The notes quote a set's official solution only once that set's own MANIFEST row
  says `attempted` (`no, attempted YYYY-MM-DD` or `yes, attempted YYYY-MM-DD`; an answers file's
  row stays `yes`), and, when its answers file solves several sets, once every set that file
  solves is attempted: until then that file's own solutions file stays in the questions check
  (`05-verify` step 5), and a hit from it is a blocker like any other. A set the student hasn't
  attempted is read for its conventions (S32), never quoted, and the mock's key never appears: it lives in `practice/`, quarantined.
- **Tested versus background.** Depth follows the backbone's `concise` or `full` mark and its "How
  it's tested" lines. A slide-only derivation no practice question asks for goes in a
  `> **Background:**` quote that opens with that evidence (FB-077).
- **Out of scope, kept.** Material past the exam's scope cut (a MANIFEST row's Scope, or a topic
  cut listed under the table) that a writer's blocks still hold, or that a later scope change
  cuts, stays under `> **Not on <exam>:** <where the scope ends, cited>` (FB-121); the page shows
  it as a banner.
- **Each section ends with its Must-know checklist** (FB-078), `sec-N-must-know`, one line
  per subsection, linked to it (in plain-text notes, step 6, naming it), saying what to be able to
  do and never restating the rule (S21).
- **Depth labels** (S33). Each subsection opens with its depth, the label in its backbone row's
  Depth cell (`03-backbone` step 2), resting on CLAUDE.md's exam-format statement (the brief
  quotes its lines on what is memorized and what is provided), or marked inferred with the reason; where the statement sorts them, the Must-know list's last two items
  are its `Written from memory:` and `Provided on the exam:` lines, list items like the rest (as
  paragraphs after the list, the Review view would hide them).
- **One pass, small case first** (S34, FB-094). Each subsection but the Must-know list, a Recognize one and a `Not on <exam>` one goes in S34's order: the problem, the small case the backbone names, its
  walk-through, the formula built from it, the concise box, How it's tested, the worked example. Each
  point is made once.
- **Length follows depth** (S35). Each subsection stays within its depth's word cap (Know cold
  550, Use 350, Recognize 120, Not on <exam> 150; the Must-know list has none), and the section's
  capped subsections (all but the Must-know list and any `Not on <exam>` one) within its backbone
  `Words:` ceiling; the brief carries both. Its worked examples are the ones the backbone lists.
  When a cap can't be met without dropping a condition, a step or a derivation, the writer says so
  and the main session splits the subsection in the backbone.
- **What the student knows** (FB-032). A new idea is compared to what PLAN.md's `Knows:` line names,
  where the comparison is exact, and code in a language that line lacks gets a short primer first.
- **Diagram first** (S11, FB-115). A section the backbone marks `Diagram-taught: yes` leads with its
  figure, as the first subsection's small case, and its words annotate the figure. Each figure
  on the section's Figures line gets a marker on its own line where it belongs, with no `<` or `>`
  in its text: `<!-- FIG fig-N-slug: <what it shows, its data> -->` for a figure to be drawn (a
  static one, or a step-through the main session generates), and `<!-- FIG fig-N-slug: slide image
  of <code> <place>: <what the picture shows> -->` (such as `slide image of D5 p.23: ...`) for a
  slide-image figure, which `CONVERT.md` turns into an `img` with its citation in the caption.
- **No rule ids** (S16, FB-095). The student's text never carries a skill rule id, such as (S12) or
  (FB-123): the build refuses an FB id in parentheses and a C id right after `CHASSIS`, and only
  warns on a bare S, L, K or C id, `rule (C3)` among them, since a course writes a state (S1), a
  lecture (L3) or the product rule (C3) the same way, and a rebuild never fails on course text
  (FB-015).

## Step 4: Check what came back

The main session runs these, since delegated agents can't run scripts (L07):

1. Every planned file exists and holds every heading its backbone section lists, and `git
   status` names nothing but the notes files (a writer that changed another section's file or the
   backbone broke its brief: undo that and say so in STATUS).
2. `grep -n TODO-VERIFY notes/*.md`: copy the list into STATUS for `05-verify`.
3. `grep -nE '\b(T[0-9]+|Tree [A-Z])\b' notes/*.md` for coined example labels (S17). Check each
   hit against `_build/extract/` and `_build/solutions/`: a label the course's own sources use
   (T1 for a transaction in a database course) is the course's term and stays (S25); rename only
   labels the notes invented.
4. `grep -n "$(printf '\342\200\224')" notes/*.md` for em dashes (S10): fix every hit.
5. Each slide-image marker (`grep -n 'FIG fig-[^:]*: slide image of' notes/*.md`): the main
   session crops that region of the cited page image (`_build/pages/<doc>/p-NNN.png`) into
   `_build/img/<fig-id>.png` (or `.jpg`, `.webp`; 1 MB at most), the file name the marker's id,
   for the converter to place (`CONVERT.md`'s slide-image figure). Before the first crop, add the
   line `_build/img/` to `.gitignore` when it lacks it (a hub made before round 2, whose other
   `_build/` files are tracked), as `08-practice`'s "Watch list" step 1 does for `_build/videos/`:
   a crop is a render of course material (hard rule 5). This holds wherever this step runs,
   `11-next-exam`'s "A source added to this exam" among them.
6. Each section the backbone marks `Diagram-taught: yes` holds a FIG marker for every figure on
   its Figures line, the first in its first subsection, before the concise box.
7. `python3 -I <skill>/scripts/notes_size.py` from `<root>` (`--section N` for one file). It
   prints each section's words and minutes against its ceiling, each subsection over its cap
   (`over its cap: <id>, <label>, <words> words, cap <cap> (N% over)`), each
   subsection but the Must-know list and a `Not on <exam>` one with no concise box (`no box`), each Know cold or Use one whose box
   comes before any text (`box first`: no small case leads it, S34), each subsection with no
   Depth line (`cap unknown`; it reads a Depth line only as `**Depth:** ` with a space, as the
   other readers do, so `**Depth:**Use` counts as none), each section over its ceiling (`over its ceiling: <W> words in its
   capped subsections, ceiling <C> (<p>% over)`), and the total against PLAN.md's `Notes:`
   minutes. W, set against the ceiling, is the section's capped subsections' words summed (every
   `##` subsection but the `-must-know` one and each one whose Depth line reads `Not on <exam>`),
   never the whole file; the section's own line still
   prints the whole file's words and minutes. It warns and never blocks (FB-015): it exits 0
   whatever it finds. In a section this run writes, a section more than 15% over its ceiling, or a
   Know cold, Use or Recognize subsection more than 15% over its cap, goes back to its writer
   (SendMessage to its id) with those numbers and S35's cuts; one at 15% or less stays. A `Not on
   <exam>` subsection over its cap stays as it is, reported as a note: its material is kept, never
   cut (FB-121). A `cap unknown` subsection in a section this run writes gets its Depth line (S33), and a
   `no box` or `box first` one goes back to its writer.
   An older section on a reopened hub (no `Words:` line, no Depth lines, old lengths) is measured
   and reported, never sent back, until a `10-polish` `length` pass (on the student's ask)
   rewrites it. Save the output to
   `_build/logs/notes_size.txt`.
8. A missing or thin section goes back to its writer (SendMessage to its id) with what is missing.

## Step 5: The wiring pass

After every file exists, the main session alone makes one pass over all of them (FB-091):

- **Links.** Every recall ("Recall from §4"), forward pointer ("used again in §7.3") and the
  backbone's "Cross-section links writers should use" becomes a link that names its target (S12), an archived
  section's at the earlier page's URL (FB-183).
- **Lettering.** The section the backbone names lettered each set, its writer adding an anchor
  per member (`{#set-<name>-a}`, S3). Check that no other section letters it again and that every
  other mention links to the member.
- **Conclusion lines** close every construction and worked example (S4).
- **One reconciliation.** Where the slides' convention and the answer keys' convention differ, the
  subsection the backbone's Conventions block names says which one the answers follow, and every
  other use links there (FB-089, S8, S32).

Then run `python3 -I <skill>/scripts/linkcheck.py` from `<root>` until it exits 0 (plain-text
notes are checked by hand instead, step 6). It fails on a
broken link, a registry id no note defines, an id defined twice and a bare `§N.M` reference to a
numbered section. Its warnings need a decision, not silence: an id outside the registry is added to
the backbone or removed, and a bare reference to an unnumbered section is checked by eye.

A pilot unit (`06-site`'s "A pilot for a new format", FB-127; no `Pilot: <unit> done` line in
STATUS yet) is written alone, so the other units' registry ids have no notes yet and the plain run
fails on them. Its pass runs `python3 -I <skill>/scripts/linkcheck.py --sections <its sections>`
(`--sections 3` or `--sections 3,4`) instead: only those sections' notes files and registry rows are checked, and a link to a section
whose notes file doesn't exist yet prints `PILOT: link to unwritten §N` and doesn't fail; every
other failure fails as above. The plain run, over every section, comes once every unit exists.

## Step 6: Reading in a plain-text tool

When `PLAN.md` says the student reads the notes in a plain-text tool (pasting into a document
editor, say) rather than on the page, write for that tool (FB-092): no LaTeX (plain Unicode math),
pipe tables, no `{#id}` anchors, and cross-references as text ("§4.2 <its title>"). `linkcheck.py`
doesn't apply there: the wiring pass checks by eye that every `§N.M` reference names a section the
backbone numbers. When the student studies from one document, also ship `notes/combined.md`, every
section file in order (FB-093).

## Done when

Every backbone section has its file (a pilot run, while STATUS holds no `Pilot: <unit> done`
line: each of its unit's sections); of the sections this run writes, none is more than 15% over
its ceiling and no Know cold, Use or Recognize subsection more than 15% over its cap (step 4.7),
an older section on a reopened hub measured and reported only; `linkcheck.py` exits 0 (or, for a
plain-text tool, every reference was checked; for a pilot unit written alone, `linkcheck.py
--sections <its sections>` exits 0, step 5); the `TODO-VERIFY` list is in STATUS; the notes are committed.
