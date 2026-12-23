# 10 Polish

Baseline as of 2026-12-22; changes only via `12-retro`.

A pass over the verified notes for one kind of failure, or for a scope change that came after the
build: scan, report, then apply exactly what the student approves (FB-170). It runs only when the
student asks (PLAN.md's default: after the build). `_build/STYLE.md` already holds what the past
passes taught (S3 to S7, S24), so a pass checks a skill-built hub against those rules instead of
discovering them again.

A pass changes the notes and the sheets in place, so it runs like a build stage run alone: the
`Build running` line fences it (hard rule 1), and the main session applies every fix, one at a time. It isn't study Q&A (hard rule 9): a question the student asks
meanwhile goes to a tutor tab, which runs within `09-tutor` step 1's limits and whose patches wait
for the pass's end. Before STATUS records `Stage 08 built`, a pass runs in a session of its own;
from then on, in the cram night's session (`08-practice` step 8, its one tab), between attempts.

| Pass | Finds | Scanned by | On |
|---|---|---|---|
| Clarity | where a fresh reader stalls on the pattern (step 2) | one reader per section (FB-174) | every section, or the ones the student names |
| Causation | an effect stated before its cause, an implication that doesn't say which way it runs (S5, FB-173) | one reader per section | the sections the student names |
| Numbering | departures from S3 and the backbone's `set-` registry (FB-172) | one reader, the numbering variant | every section |
| Redundancy | an idea stated more often than S6 allows (FB-171) | the main session | the sections the student names |
| Scope | every product a scope change touches (FB-180) | the main session | the whole hub |
| Box | subsections with no concise box (S34, FB-094) or no Depth line (S33) | the main session | every section, or the ones the student names |
| Figure | mechanisms with no figure, and sections with no `Diagram-taught` line or a `pre-S11` one (S11, FB-115) | the main session, by `03-backbone` step 5's sweep | every section, or the ones the student names |
| Length | subsections over their word caps and sections over their ceilings (S35, FB-096) | the main session, by `notes_size.py` | the sections the student names, by default every in-scope section with no `Words:` line, with a subsection over its cap, or over its ceiling |

The box, figure and length passes bring a hub built before S34, the widened S11 or S35's caps up
to them, a reopened hub's old sections among them (`11-next-exam` otherwise leaves those as
written; `03-backbone` and `04-write` measure and report their lengths, never sending them back,
until a length pass rewrites them). Four build
warnings name them (FB-015): a cram order with no S33 depth label on any row (`cram_check.py` and
`assemble.py` warn `PRE_S33`) gets its labels in a box pass; a cram order with the old `**Out of
time?**` line and no short plan (`cram_check.py` warns `OLD_OUT_OF_TIME`) gets its short plan in a
box pass (FB-197); a cram order whose Must-know list rows carry a depth label, as one written
before round 3 does (`cram_check.py` warns `MUST_KNOW_LABEL`), has the labels dropped in a box
pass; and a backbone section marked
`Diagram-taught: pre-S11` (a reopened hub's older sections, which `11-next-exam` marks, or the
sections an earlier figure pass didn't cover, which step 5 marks), or a backbone with no
`Diagram-taught` line at all (`coverage_check.py` warns on either), gets `yes` or `no` in a
figure pass, which replaces the `pre-S11`.

A direct instruction that names its edit, what and where ("add the cost caveat to §4.6 and where
§3 first gives the cost"), is an approved list of one, the pass `edit`: skip steps 3 and 4, but
show a sheet line it changes, exactly, before making it (FB-137; while a mock is untaken, at step
6's look-back). A fix a question prompts while the student studies is `09-tutor`'s patch instead
(FB-166).

## Step 1: Check the inputs

- `05-verify` is done, and `06-site` is done when the notes have a page. A pass needs verified
  notes to polish.
- STATUS has no `Build running` line. With one, a build or another pass is under way, and this
  pass waits for it (SKILL.md's routing); a pass that stopped partway resumes as "A pass that
  stops" says.
- The hub is free, as `09-tutor` step 5's "One open patch" defines it for a dispatch: no notes
  patch open, and `08-practice` steps 8.3 and 8.4 not under way. Otherwise log in STATUS that the
  pass waits and stop: the patch or the step finishes first, and the student asks again. Step 2
  puts up the fence.
- Whether a mock is untaken: STATUS records each attempt (`08-practice` step 8.2). Until the last
  mock is taken, this pass runs within the limits below, with the untaken mocks' keys (before any
  attempt, `practice/*-key.md`). The set holds for the pass: `08-practice` step 8.1 starts no
  attempt while the `Build running` line stands, and a mock the student takes anyway is recorded
  once the pass ends. Run as `11-next-exam` step 5.3, no mock is untaken, whatever STATUS still
  says: that exam is over and its mocks archived, and that item says what the pass skips.
- MANIFEST.md's Answers cells: a fix quotes a set's official solution only once that set's own row
  says `attempted` (an answers file's row stays `yes`).
- PLAN.md's Checker line: a new number or trace in a fix comes from the checker, or with none from
  a cited source, its working shown (hard rule 3).

While a mock is untaken, the pass keeps `08-practice` step 8's fence, with the cram order and the
lecture plan added: the
session and every reader search only `notes/`, `cheatsheet/`, `_build/frag/`, `_build/extract/`,
`practice/cram-order.md` and `practice/lecture-plan.md`, open nothing under `practice/` but those
two files (the student reads both before the mocks), and never open `_build/verify/mock_key.py` or `_build/mock-plan.md`: a search
over the hub root prints key lines, and the plan holds the mocks' questions. Each write to the
pass's log or to STATUS is followed by `python3 -I <skill>/scripts/mock_leak.py <file> <the untaken
mocks' keys>` until it prints LEAK OK, a hit reworded (`08-practice` step 7.5's check), and the
student reads the report only once the log has passed. From step 5 to the end of step 6 the student
looks away from this window, as `08-practice` step 4 asks: an edit shows its text before the leak
compare clears it.

Every commit in a pass, and its handoff, surveys the tree with `git diff --stat` and `git status`
only and commits with a plain `git commit`, as `08-practice`'s opening says, whether or not a mock
is untaken: a tutor tab's `practice/tutor/` holds values of parts the student hasn't attempted
(`09-tutor` step 7). A handoff saves no memory, for the reason that opening gives.

## Step 2: Pick the pass

From the student's ask: the pass, the sections, and the pattern.

- **The pattern** (clarity, causation): the student's own words and the exemplar that stalled them
  (quote both into the brief), or a `## Patterns` line from `_build/logs/tutor.md` (`09-tutor` step
  5.6). With neither, clarity takes the default list: a construction or worked example with no
  `Conclusion:` line (S4), a cause stated after its effect (S5), a symbol used before it is defined
  (S15), a step whose "why" is missing (S24), and an "it" or "this" whose referent isn't clear;
  causation takes S5 alone.
- **The sections** are this page's, each with its file directly in `notes/`. A section in a
  `notes/<slug>/` folder was archived with a finished exam (FB-183) and is frozen: no pass scans or
  changes it. Say so, and that a cumulative exam's restore brings it back (`11-next-exam` step 5);
  an error the ask names in it is logged as `05-verify` step 5 says.
- **Causation** runs only on an ask: its one past run, four readers, had one real finding.
- **Numbering** reports departures from S3 and from the backbone's `set-` registry (a recipe
  that isn't numbered steps, a fixed set lettered twice or in a section the registry doesn't
  name, a mention that doesn't link to the set's anchor, a worked example whose steps reuse a
  recipe's numbers). It never renumbers a section or subsection: its `sec-N-<slug>` id is what
  the cram order, the exam-day map and the Must-know lines link to.
- **Redundancy** covers only the sections the student names.
- **Scope** starts from the source for the change, quoted: staff-authored text or an endorsed
  answer (hard rule 7), never a student's post alone.
- **Box** and **figure** take no pattern: their rules, S34 and S11, are the pattern.
- **Length** runs only on an ask, and takes no pattern: S35 is the pattern.

Name the pass's log, `_build/logs/polish-<pass>-<date>.md` (`<pass>` one of `clarity`, `causation`,
`numbering`, `redundancy`, `scope`, `box`, `figure`, `length`, `edit`; a second pass of the same kind that day adds `-2`, then
`-3`, before `.md`, and that name is the pass's everywhere, its STATUS line and its baseline file
included). Start it: the ask in the student's words, the pass, the sections, the pattern, and the
hub's head (`git rev-parse HEAD`) as `before <sha>`. The log marks each step's end as it finishes
(`step 2 done`, `step 5 done`) and each of step 7's items, so a resume knows where the pass stopped.
The pass's paths, below, are `notes/ _build/frag/ ':(glob)cheatsheet/*.html'
':(glob)cheatsheet/*.tex' MANIFEST.md _build/backbone.md _build/chassis.html
practice/cram-order.md practice/lecture-plan.md`, and for a length pass also `_build/verify/examples.py
_build/verify/examples.out.md` (a cut example leaves both), as git pathspecs, the globs quoted (zsh stops on a glob that matches
nothing) and marked `:(glob)`, without which a pathspec's `*` also matches a `/` and takes in a
finished exam's archive, `cheatsheet/<exam-slug>/`.

Then put up the fence: add `Build running: <date>` to STATUS, and `Polish: <pass>, started <date>
(<the log>)` in place of any earlier pass's `Polish:` line (STATUS keeps one; the logs keep the
rest), commit them with the log, then check step 1's free hub again. A patch
dispatched or a step 8.3 begun in between means taking both lines out, committed, and stopping as
step 1 says.

## Step 3: Scan

- **Clarity, causation, numbering.** Load the delegation skill first. Spawn readers from
  `<skill>/templates/agent-briefs.md`, section "Polish reader", unnamed, as the `reviewer` role with
  `model: "haiku"` on the Agent call (cheap and fresh; step 4 checks every finding): one per
  section file, all at once; for numbering, one reader over every section, from the numbering
  variant. Each reads its section's `notes/NN-*.md` and, with a page, the figure text in its
  `_build/frag/sec<N>.html` (an SVG label is prose the student reads, and the one real causation
  finding was one), plus `_build/STYLE.md` and, for numbering, the backbone's registry.
- **Redundancy.** The main session alone. Read the section's notes file, then, with a page, its
  fragment, to see what each figure adds. List the section's parts (figures, worked examples,
  prose), then each idea with every place it is stated and how (a derivation, a key-formula callout,
  a figure, a bullet). Tell redundancy (prose that restates a figure) from reinforcement (a figure
  that reuses a worked example's numbers to show what the example computes), and keep every
  back-link and recall (S6). The levers, least to most: trim the prose that restates; drop an
  example or a figure, only when the student asks for it. Worked examples are already collapsed
  (S7).
- **Scope.** The main session alone. List the change to MANIFEST.md first, as rows or a topic cut
  (scope's one home, `templates/MANIFEST.md.tmpl`; step 5 makes it first, after its baseline), then
  what it does to each product. A cut takes out only the material it names: what its Conventions
  line says stays in scope stays, with everything that teaches or tests it. For a cut:
  - the backbone: its Conventions line for the cut, naming the subsections it reaches and what of
    them stays (`03-backbone`); the "How it's tested" rows stay, since every practice part keeps
    one;
  - the cut material goes under a `Not on <exam>` banner, never cut (`04-write`, FB-121), in its
    fragment too; a Must-know line that names only cut material goes, and so does an exam-day map
    shape that tests only cut material, which the map leaves out from then on (`06-site` step 4);
    a Must-know line that names cut and kept material is reworded to the kept part, and the map's
    `.edrill` line, when it names cut material, to the kept part or to the next shape to drill;
  - the chassis's exam line, refilled from MANIFEST.md (`06-site` step 1), and its `.lede` reworded
    when it names cut material;
  - each sheet item on cut material goes, the space left blank for the final sheet while a mock
    is pending, else used as `07-cheatsheet`'s "After shipping" says (FB-140); so does a queued addition on it, a STATUS
    final-sheet item struck with why, or a tutor log `sheet line` dropped on the student's word
    (`09-tutor` step 5, "One open patch");
  - the Review view, when PLAN.md gives it minutes: a `.rv` tag on cut material comes off, in the
    notes and the fragment, since nothing under a `Not on <exam>` banner joins the view
    (`07-cheatsheet`, "Tag the review");
  - a cram order row on cut material moves to its skip list (`08-practice` step 7), and one whose
    one thing names cut and kept material is reworded to the kept part;
  - a lecture plan row (PLAN.md's `Study: lectures`, FB-031) on a lecture the cut takes out moves to
    the plan's `## Skip` with why, its minutes out of its day's total and the intro's, and the rows
    renumbered (a day left with no row goes); a row that names cut and kept material is reworded to
    the kept part, its span and minutes with it. The cram order's `**Lecture plan:**` line takes the
    new totals, STATUS's next-step line a new Day 1 date when it names one, and `lecture_check.py` runs (`08-practice` step 7);
  - an untaken mock isn't opened or edited: the cram order's line for it says the mock predates
    the change, to skip any part on the cut and score out of the points left. A taken mock stays
    as it is.

  A widening puts material back in. When the notes keep it under a banner, the banner goes and each
  product above takes it back by its own stage's rule: the cram order ranks it as `08-practice`
  step 7 ranks every row, from the staff review material, never a mock (FB-196), the lecture plan
  gives a lecture on it its row, place and minutes back (its `## Skip` line goes), and an untaken
  mock's line drops the skip an earlier cut gave it for that material. A widening that needs a
  source the hub never extracted, or material whose sections are archived (`notes/<slug>/`,
  FB-183), isn't this pass's: log it as
  `handed to 11`, leave it out of the pass's list (the report says so), and once step 7.5's closing
  commit is made, run it as `11-next-exam`'s "A source added to this exam" says, from its step 1, in
  place of step 7.5's patches and checks (11 runs them however it ends; its step 1 needs the hub
  free). Step 7.4's report names it, so a student whose session ends first asks again.

- **Box.** The main session alone. In each named section's notes file, list every subsection
  but the Must-know list and a `Not on <exam>` one with no `> **In short:**` box (`notes_size.py` prints `no box`), and every one with no
  Depth line (S33). When `cram_check.py` warns `PRE_S33`, list the cram order's rows too: each
  takes its label from its subsection's Depth line, once that line exists. When it warns
  `OLD_OUT_OF_TIME`, list the cram order's `**Out of time?**` line: the fix writes the `## Short
  plan (<M> min)` section after the intro as `08-practice` step 7 says, from the Must-know lists
  that line links and the staff review material's topics, and deletes the line (`cram_check.py`
  fails a cram order with both). Then the main session runs `08-practice` step 7's items 1 to 3,
  item 3's audit on the new short-plan rows, never item 4 (the pass republishes once, at its step
  7.1), then step 5.4's rebuild. When it warns on a depth label on a row that links a
  `-must-know` id, list that row: the fix deletes the label, which the map already drops.
- **Figure.** The main session alone, as `03-backbone` step 5 runs: the mechanism sweep over the
  named sections' notes and their slides' diagrams (their extract blocks and page images), each
  candidate kept or cut with its reason; each section marked `Diagram-taught: yes` or `no` (in
  place of any `pre-S11`); and
  the kept rows not yet drawn as the proposed shortlist, each with its kind (static, step-through,
  slide image). A figure the section already has counts toward its floor. While STATUS has a
  `Figure shortlist:` line, or when the student asks to cut, the scan also lists the figures
  already drawn in the named sections, from the backbone's Figure shortlist (it holds every drawn
  figure; `_build/logs/figures.md` holds only the sections a recent run swept), each marked
  `waiting for review` when the log holds its row, so the student can cut a figure the build drew
  (`03-backbone` step 5.4). For each drawn figure proposed for a cut, the scan greps the notes for
  its id (`grep -n '<fig-id>' notes/*.md`) and lists every line outside the figure's own FIG
  marker that refers to it, in any section's file: CHASSIS C5 lets any section link a figure, so
  a cut leaves those links dangling and `linkcheck.py` fails until step 5 rewords them.
  A `Diagram-taught: yes` section keeps at least one figure: a cut that would leave it none is
  listed with that note, and applies only with an add this pass makes to the same section.
- **Length.** The main session alone, over the sections the student names (by default every
  in-scope section with no `Words:` line, with a subsection over its cap, or over its ceiling). First, as
  `03-backbone` step 2 sets them, give each subsection with no Depth cell its label (S33), and
  each section with no `Words:` line its ceiling: the labels are a judgment, so the report lists
  each one the scan gave, for the student to change. Nothing in the hub changes before step 5
  (FB-170): copy `notes/`, PLAN.md and `_build/backbone.md` into the session scratchpad, keeping
  their paths under one folder (`notes_size.py` reads `<root>/_build/backbone.md`), write the
  proposed Depth cells, Depth lines and `Words:` lines into the copy, and run `python3 -I
  <skill>/scripts/notes_size.py --root <the copy>`. List each subsection over its cap (id, label,
  words, cap) and each section over its ceiling, with the words to cut from each. A `Not on
  <exam>` subsection over its cap is listed as a note, never cut (FB-121). A cut that takes out a
  worked example (a second example, S35) is listed by its `ex-` id, so the student approves the
  example's removal by name. For each example proposed for a cut, the scan greps the notes for
  links to it (`grep -n '#<ex-id>' notes/*.md`) and lists, with the cut, every line outside the
  example's own section file that links to it: a cut leaves those links dangling and
  `linkcheck.py` fails at step 5.4's rebuild until step 5 rewords them.

## Step 4: Report

1. Check every finding against the file before reporting it (FB-108): open the line it quotes and
   judge the stall yourself. A reader has been wrong, and has overstated. Drop one the file doesn't
   bear out, tone down one it bears out only in part, and log both with why.
2. Rank each one `blocker` (a question shape in the backbone's "How it's tested" table stalls on
   it: name the question), `major` or `minor`, as `05-verify`'s reviewers do, and number them
   across the ranks, blockers first. Numbering and scope report their list instead, each item
   numbered.
3. Write the report into the log: each item's number, where it is (`§N.M`, the line's first
   words), the stall in one sentence and the fix in one line (a fix to a printed sheet gives its
   new line exactly: the student sees a sheet's change before it is made, FB-137); then a
   recommendation (a rank, numbers, or for numbering a scope) and the question: which items to
   apply. While a mock is untaken, the log's leak check passes first. Then show the report in the
   message itself (hard rule 11). A figure pass's report is the proposed shortlist with its cut
   rows, and any drawn rows step 3 lists for cutting (a proposed cut with the lines step 3
   found referring to it), one line each: the student sees it before
   any figure is built (FB-062), as `03-backbone` step 5.4 says for a figure pass. Once the pass
   is approved, the student has reviewed the covered sections' logged rows, so the log records
   two changes for step 5.6 (outside the pass's paths, so a stop before that commit leaves the
   rows still waiting): `_build/logs/figures.md` rewritten without the rows of the sections this
   pass covered, and STATUS's `Figure shortlist:` line (it keeps one) replaced by the recount of
   the rows left, or taken out when none is left (with no line, none is added). A length pass's
   report is each Depth label and `Words:` line the scan gave (say so to change one), then each
   section's and subsection's words against its cap or ceiling with the words to cut, one line
   each, and the sections' reading minutes before the cut.
4. The student answers with a rank, numbers, "your recommendation" or a scope; text they add to an
   item is shown again before it goes in (while a mock is untaken, from the log once it passes).
   Log the answer and commit.

## Step 5: Apply

**A box, figure or length pass applies through writers**, in place of item 3's one-fix edits: the new
text is the notes' own, so it is written the way the build writes it. Item 2's baseline comes
first, as for any pass. For a figure pass the main session then adds to the backbone the Mechanism
sweep table, each covered section's `Diagram-taught` line (`yes` or `no`, in place of any
`pre-S11`), `- Diagram-taught: pre-S11` on every section the pass didn't cover that has no line
(`03-backbone` step 5.2: once one section carries a line, a section with none fails
`coverage_check.py`, and FB-015's warning form never blocks a rebuild), and the approved
shortlist rows; for each approved cut of a drawn figure it takes out its shortlist row and its
entry on the section's Figures line together (`03-backbone` step 5.3) and marks its sweep row cut
with the student's reason. After that `coverage_check.py` exits 0, its only figure warnings the
`pre-S11` sections this pass didn't cover. It crops each approved slide image into
`_build/img/` (`04-write` step 4.5, its `.gitignore` line added first when the hub lacks it).
For a length pass the main session first writes the approved Depth cells and `Words:` lines into
the backbone. Then one writer per section file, spawned at once from the
"Write" brief's "Polish variant", each changing only its own file: a box pass adds the
approved boxes (S34) and missing Depth lines and changes nothing else; a figure pass adds the
approved FIG markers, a diagram-taught section's first figure in its first subsection, before the box, trims
prose that only re-describes a new figure (S11), and takes out the FIG marker of each approved cut,
rewording any text that points at that figure; a length pass adds the approved Depth lines and
cuts each listed subsection to its cap and the section to its ceiling by S35's rule (repeats,
second examples and background; never a definition, a condition, a step or a derivation), keeping
every id but an approved cut example's, every anchor and citation, and never cutting a `Not on
<exam>` subsection (FB-121). After a length pass's writers, the main session runs `notes_size.py`
again: a section or subsection still more than 15% over goes back to its writer, as `04-write`
step 4.7 says. Then, for each approved cut example, the main session takes its id out of its
section's `Worked examples:` line in the backbone, and, in a course with a checker, takes its `ex-`
section out of `_build/verify/examples.py` and reruns `python3 -I _build/verify/examples.py`, which
must exit 0 and write `examples.out.md` again (it refuses while the backbone still lists the id),
since otherwise `compare_notes.py` fails on the id the notes no longer hold. A line step 3 listed in another section's file as
referring to a cut figure or linking to an approved cut example is reworded too: by that file's writer, its brief naming the line, when
this pass spawns one for that file, else by the main session as item 1's forced change; either
way that section's fragment takes the change, and step 7's report names each line. While a mock
is untaken, each brief carries this pass's fence (step 1) as its reading limits. The main session
checks that `git diff` names only those files and only those changes (these rewordings among
them), and runs one fresh section reviewer per changed file from the
"Review" brief (`05-verify`'s), settling its findings as `05-verify` does. Then each changed
section's fragment takes the change in `CONVERT.md`'s forms (its boxes, its new figures drawn as
`06-site` draws them, a cut figure's drawing taken out, a length pass's cut text taken out), and a
box or length pass labels the cram order's rows, and the lecture plan's, from the new Depth lines. Items 4 to 6 run as for any pass.

1. Apply the approved items and nothing else (FB-170). An item the student adds is applied and
   logged with the others. A scope list starts with its MANIFEST.md change (after item 2's
   baseline), and each product follows its own stage's rule, as step 3 lists them. A change an
   approved item forces beyond its own line (a heading the trim leaves empty, a link whose target
   moved) is made, logged, and named in step 7's report.
2. While a mock is untaken, tell the student to look away now, to come back when a reply's only line
   asks for `/clear`, and to type it before reading anything above that line. Then "Changing the
   notes or a sheet" item 1, the baseline, before the first change: its hit lines (part ids only) go
   to the pass's baseline file (its log's name with `.baseline.txt` for `.md`), committed with the
   log, which records `baseline taken`.
3. One fix at a time, in every copy of the fact that `08-practice`'s
   "Changing the notes or a sheet" item 2 searches for (the one list of the published products and
   what a change does to each), a new number or trace as step 1 says, never an answer from a set
   whose own MANIFEST.md row lacks `attempted`. While a mock is untaken, each fix is that section's
   item 2: a method taught in general or with an example of its own, never a mock's instance. A
   fix that changes the reference (`05-verify` step 5) adds `08-practice` step 4's `Reference
   changed:` line once `Stage 08 built` stands, made at item 6 like the other changes outside the
   pass's paths: `08-practice` step 8.1's key gate rechecks the untaken keys against it before the
   next attempt, and no writer runs inside the pass. Change the fragment in its own markup
   (`_build/CONVERT.md`), and a figure label in the fragment's SVG and wherever the notes describe
   it. Use the Edit tool: the notes hold math and
   Unicode that a `sed` rewrite breaks. An added sheet line, while a mock is untaken, goes where
   `08-practice` step 8 sends a one-line addition (the final sheet once its step 8.3 has built it,
   until then STATUS as a final-sheet item). Mark each item's outcome in the log as it lands. A
   change an item makes outside the pass's paths (a STATUS final-sheet item added or struck, a tutor
   log line dropped) is logged with it and made at item 6, just before the commit, so a stop before
   that commit leaves none.
4. Rebuild and check each product the pass touched, as that section's item 3 lists them (the notes
   page with its Review view and the map's cram block, each sheet, the cram order, the lecture
   plan), the touched
   sections' screenshots seen; its republish waits for step 7.1. A rebuild over the Review view's
   minutes with no `.rv` tag left gets new minutes as `07-cheatsheet`'s "Tag the review" opening
   says: set from `assemble.py`'s minutes line and reported, never asked (FB-022). With a Review
   view, a length pass's cuts lower its minutes: its report gives the new minutes from `assemble.py`'s
   line, PLAN.md's `Review view:` line stays as it is, and `07-cheatsheet`'s "Tag the review" item
   2 runs again to fill the freed budget, with its items 3 and 4 (its republish waits for step
   7.1). In a course with a checker, a length pass also
   runs `python3 -I _build/verify/compare_notes.py`, which must print `NOTES MATCH`, its `CHECK` lines settled as `05-verify` step 2 says.
5. That section's item 4: the questions check when the pass changed the notes or a sheet, `python3 -I
   <skill>/scripts/mock_leak.py --hub .` run by the main session (the script
   builds its file list from MANIFEST.md's attempt marks), and while a mock is untaken the leak compare with the pass's baseline file, never a new
   baseline (a `.tex` is read as its source). A questions hit is reworded with fresh numbers and
   setup (S7); a new hit on a number, order or table answer is a leak, reworded. Either reword is
   logged as the item's `changed (how)` (step 6 takes it as the approved text, and the look-back
   shows it), and repeats from item 3.
6. Make the logged changes outside the pass's paths, mark `step 5 done` in the log, and commit it
   all together, only once item 5 passes: a tutor tab reads the notes as committed.

## Step 6: The fidelity review

One fresh `reviewer` (no model set), from the "Polish reader" brief's fidelity variant, checks each
applied fix against its approved item and that nothing else in the change alters what the notes say.
After a length pass it runs on the cut sections, and a cut that drops a definition, a condition,
a step or a derivation (S18), an id, an anchor or a citation is a finding, except the `ex-` id of an
example the student approved cutting, which goes with its example.
Write its input first, into a file in the session scratchpad (written again on a resume): `git diff
<before> HEAD -- <the pass's paths>`. When it reports, log `fidelity review run` and every finding
at once, then each one's outcome as it is settled. Check each finding against the file (step 4.1).
One that an approved item isn't fully in (a copy missed, the text not as approved) is applied as
step 5 applies a fix, the same baseline kept, and committed. One that a fix overreached is put to
the student: keep it, or put the `before` text back. While a mock is untaken, that question is
logged `held for the look-back` and waits for it. Putting the `before` text back needs no new
compare (that text passed the baseline), only step 5.4's rebuild and checks, then a commit.

The look-back, while a mock is untaken, once the last compare has passed, on a clean screen: the
window's scrollback holds edits the compare caught, so log `clear asked`, hand off and commit, and
end the reply with one line, `The pass is checked: type /clear, then "go on with the polish pass".`,
as `08-practice` step 7.5 does; the fresh session finds the look-back as "A pass that stops" says,
and any session that starts fresh there skips the clear. Then the student looks back; show them what
changed on each sheet (FB-137) and each text reworded after a leak hit (step 5.5), ask each held
question and apply its answer as above. A change the student rejects there is reworded by them, and
applied as step 5 applies a fix, logged `redo <item>`: they look away again, and once its compare
passes and it is committed, a new `clear asked` round comes before they see it; or put back the same
way as an overreach: a corrected fact in every copy (FB-106), its item logged as dropped; an
addition, from the sheet alone, its item logged `changed (how)` when the notes keep it, else
dropped. Log `look-back done` once every rejection is settled, before step 7's republish.

## Step 7: Ship and close

1. Republish once for the pass, as `08-practice`'s "Changing the notes or a sheet" item 5 says:
   each changed product that is published, its version bumped on its STATUS line.
2. What the student must redo, as that item 5 lists it (a changed sheet printed again, the final
   sheet included; a changed LaTeX sheet compiled and its PDF checked; plain-text notes' sections
   pasted again; while a mock is untaken, the changed mock sheet and the cram order's next mock
   line), each logged in STATUS until they say it is done.
3. The log: each item applied, changed (how), dropped (why) or beyond the list, and the fidelity
   review's outcome, or that it didn't run.
4. The report to the student: what was applied, anything beyond the list (FB-170; each line
   reworded in another section for a cut figure or a cut example, step 5, among them), anything a stop
   put back, a fidelity review that didn't run, the version, new Review view minutes the pass set
   (step 5.4, with "say so to change it"), and what to print, compile or paste again, and
   where the cram order's day lines came out (`08-practice` step 7), that the next session's opening
   plans the days left.
5. Hand off and commit. In that same commit, the `Build running` line goes (hard rule 1) and
   STATUS's `Polish:` line becomes `Polish: <pass> <date>: <n> applied, <m> dropped (<the log>)`,
   written last, so a stop before it still finds the pass's `started` line. Survey the tree with
   `git diff --stat` and `git status` only, as `08-practice`'s opening says. Then
   the patches and checks that waited: after `Stage 08 built`, this session (the cram night's)
   dispatches the oldest pending patch and offers the waiting checks, as `08-practice` step 8's
   opening does; before it, the one tab that dispatches does (`09-tutor` step 1's Patches and
   Waiting checks bullets: this one when no other tab tutors; ask the student).

## A pass that stops

A session that finds the `Build running` line beside a `Polish: <pass>, started` line reads the
pass's log (the one that line names), `git status` and `git diff --stat`. While a mock is untaken
and the log shows step 4 done (an `edit` pass, which has no step 4: step 2 done) but not the
look-back, the student looks away first; a resume before step 5 needs no look-away, and one that
reaches the look-back has them look back there. The pass's changes are in HEAD when HEAD's copy
of the log (`git show HEAD:<the log>`) shows `step 5 done`.

On their word that it resumes, it goes on at the first step the log doesn't show finished, at the
first item with no outcome: a change on disk the log doesn't mark is checked against its item
first. While a mock is untaken, the compare uses the pass's committed baseline file, never a new
baseline taken from notes that may already hold a change; with no `baseline taken` in the log, no
fix has landed, and step 5.2 runs once `git status` shows nothing changed under the pass's paths.

On their word that it won't resume: steps 5 and 6 commit only after their checks, so every tracked
file `git status` shows changed, but STATUS.md, `_build/logs/`, `practice/tutor/` (a tutor tab's)
and a PDF the student compiled and brought, holds an unchecked change (a rebuilt `_build/notes.html`
or sheet PDF among them). List those files (paths only: the student may read the list) and, on the
student's go, put each back as HEAD has it (`git restore -- <path>`), logging what they held as not
applied: a step 5 item, or a step 6 fix or put-back, its item left as HEAD has it and named in the
report to the student. Without their go, the pass resumes instead: an unchecked change never reaches
a commit. With the pass's changes in HEAD: while a mock is untaken, step 6's look-back runs unless
the log shows it done, the held questions among it; then step 7 from its first item the log doesn't
show done (without `fidelity review run`, the review didn't run, and step 7 says so). Otherwise
nothing the pass applied is in HEAD; the student may look back and is told, by item number from the
log, what was put back, the closing commit takes out the `Build running` line and rewrites the
`Polish:` line as `Polish: <pass> <date>: stopped, nothing applied`, and step 7.5's patches and
checks follow.

## Done when

Each approved item is applied or logged with why not, and nothing else changed; the fidelity
review's findings are settled; each product the pass touched is rebuilt and checked as
`08-practice`'s "Changing the notes or a sheet" item 3 says, with its screenshots seen (plain-text
notes: `notes/combined.md` rebuilt when it exists, the sections to paste again logged), and a
changed LaTeX sheet is logged until its PDF passes; the questions check prints QUESTIONS OK;
while a mock was untaken, the leak compare passed and the log and STATUS print LEAK OK; what is
published is republished once with its version bumped; the log and STATUS's `Polish:` line say what
happened; it is handed off and committed with the `Build running` line gone.
