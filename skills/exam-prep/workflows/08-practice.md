# 08 Practice

Baseline as of 2026-12-22; changes only via `12-retro`.

The mock exams, their quarantined keys, the mock page and the cram order. A mock is a dress
rehearsal: it reads and scores like the real exam, so the student finds what they can't do yet
while there is time to fix it. Each mock is `practice/mock-<slug>.md` (the slug `<exam-slug>` for
one exam-level mock, `<exam-slug>-<n>` for several, `<exam-slug>-harder` for the harder set), in
`_build/MOCK.md`'s format, and its key is `practice/mock-<slug>-key.md` (FB-154). Then, after the
student's attempt, the final sheet (`07-cheatsheet`).

Generated mocks are built only on request (FB-198). PLAN.md's `- Mocks:` line reads `none: built
on request` by default, or the slugs the student asked for; the exam's timed practice is the staff
practice papers and the sets the student hasn't attempted, which PLAN.md names. With `Mocks:
none`, steps 2 to 6 and step 8.1's key gate are skipped, and the hub runs as when every mock was
declined (FB-195): no mock is untaken, so no rule below that holds while a mock is untaken applies,
the mock sheet is the exam sheet and the card names it. Step 7 still writes the cram order, with
its timed practice line and no mock line. A later ask changes the line to the slugs asked for and
runs step 1's first bullet (the open-patch check, which adds the stage's own `Build running` line,
SKILL.md hard rule 1), then steps 2 to 6 as a build stage run alone: step 4's opening tells the student to look away, as in the build. Then step 7 adds each new
mock's line and runs its items 1 and 2 (a mock line needs no rebuild), then item 5 from "Then hand off and
commit" (no watch list rerun), its `Build running` line taken out and the `Stage 08 built` line
already there kept; from then every mock rule here holds as written. A hub
whose PLAN.md has no `Mocks:`
line was planned before it: its Deliverables row says how many mocks.

Until the student has attempted a mock, its answers live only in its key, in
`practice/mock-values-key.md` (the key script's output) and in the key script that computes them,
`_build/verify/mock_key.py`. STATUS, `_build/logs/`, commit messages and replies to the student
name a part and what changed, never a value: the scripts print part ids only for the same reason.
A handoff in 08 saves no memory: a memory file loads into every later session, the one the student
watches too.
Through stage 08 a commit or a handoff (hard rule 10) surveys the tree with `git diff --stat` and
`git status` only and commits with a plain `git commit`, never a commit command that prints the
diff; a reconcile agent gets file names only, and its brief says to run no diff and quote no line
of `practice/` or `_build/verify/`: a diff of those files prints values.

## Step 1: Check the inputs

- No notes patch is open (`09-tutor` step 5, "One open patch", in `_build/logs/tutor.md`), since its
  hand-back would land inside this stage's build. With one open, take out the `Build running` line,
  log in STATUS that this stage waits for the patch and stop: a tutor tab finishes it, and the
  student starts this stage again. Run alone (STATUS has no `Build running` line, SKILL.md hard rule
  1), add the line now, then check again: a patch dispatched in between takes the line out and stops
  this stage the same way.
- `06-site` is done: `_build/notes.html` is built and the notes page's URL is in STATUS (steps 4
  to 7 need both). Plain-text notes (`04-write` step 6) skip 06: each leak check below on
  `_build/notes.html` reads `notes/combined.md` instead (build it now from the section files), a
  notes change rebuilds that file instead of a page, the cram order names its sections as text
  (`cram_check.py --plain`), and step 6.4's Playwright is installed as `06-site` step 5 says.
- `05-verify` is done, and `07-cheatsheet` is done or logged as skipped. When 07 built a sheet,
  the mock sheet is `cheatsheet/<exam-slug>-mock.pdf` (with the LaTeX engine, the student's PDF
  of it, under that name). Otherwise there is no sheet: 07 was skipped, or it tagged the notes
  page's Review view in a sheet's place (PLAN.md's `Review view:` line). Then leave out every sheet
  item below (the cold solver's sheet, the sheet in the key's STOP line, the cram order's sheet
  items, the sheet at the attempt, step 8.3, the final-sheet items). The Review view is part of the
  notes page, so every check of the notes covers it.
- PLAN.md's `Mocks:` line (the slugs, or `none: built on request`, which skips steps 2 to 6) and
  its "08 practice" row: the question shapes the mocks follow, and the timed practice. Its Scope
  authority line says what the mocks cover (FB-021);
  MANIFEST.md's Scope column and its topic cuts hold the cut.
- `_build/MOCK.md` is the hub's copy of `<skill>/templates/MOCK.md` (`00-intake` step 7, item 2),
  and the hub CLAUDE.md's Repo rules hold the practice keys rule of
  `<skill>/templates/hub-CLAUDE.md.tmpl`. A hub made before either existed copies it now. A hub
  whose `_build/chassis.html` predates MathJax's `ui/safe` and the pinned `loader.paths.mathjax`
  takes the template's `window.MathJax` block now (`verify_page.mjs` fails a page without them),
  and its `_build/CONVERT.md` and `_build/CHASSIS.md` are copied again from the skill's templates
  (`assemble.py` enforces the current rules).
- PLAN.md's Checker line: with a checker, `_build/verify/` holds the reference `05-verify` tested.

## Step 2: Plan the set

Write `_build/mock-plan.md`, one row per question of each mock: the mock, the question, its
points, the source it follows (`[PE1 Q3]`, a How it's tested row, or with full coverage a
section and the type it asks), its type and topic.

- Cover every question of the source the exam copies, which the Scope authority line names
  (FB-150): list each of its questions beside the mock question that clones it. When that line
  says full coverage instead (the graded work doesn't mirror the exam, FB-021), every backbone
  section in scope gets a question, and the shapes go beyond the How it's tested table, which only
  holds the practice's: the question types the instructor's exam-format statement names (hub
  CLAUDE.md; when it names none, MOCK.md's type list), asked of what the section teaches that no
  practice part asks (a trace where the practice only defines, a proof where it only computes).
  Weight the sections by that statement when it gives weights, else evenly, and say which in the
  plan.
- Quote each cloned question's text in the plan, its question part only, from its extract. The
  writers read the extracts of the sets they clone, which hold no answer, and no source file or
  solutions file: a homework's source file holds its solutions beside the questions,
  `_build/solutions/` holds them alone, and a file MANIFEST.md marks `Answers: yes` never reaches
  them (hub CLAUDE.md).
- Clones are at exam difficulty with fresh numbers, plus one harder set, its own mock, flagged as
  harder than the exam (FB-155), unless PLAN.md's priority order drops it for time.
- True or false: for each statement the source tests, list the adjacent variants (swap the
  property, the pair, the direction, the number) and which mock asks each (FB-151); no statement
  goes in two mocks, and the variants that mocks ask of one statement all sit in one mock, since an
  earlier key's witness would settle a later mock's variant. The plan holds statements only; the
  verdict and witness of every variant go in a key (step 4).
- A justify, prove or classify part has an answer fresh numbers don't change: where several mocks
  clone its question, each mock asks it of another claim (another property, pair or direction),
  so no key answers a later mock's part.
- A rule stated for one question type applies to its siblings before the plan goes out
  (FB-152): a convention a trace question must state, a table or compute question states too.
- The header follows the exam: its minutes, its total points, its rules.
- The order the student takes the mocks: the exam-level ones by slug, the harder set last. The
  cram order follows it (step 7), and the last one's key holds the Variants (step 4.3).

The plan holds no answer: the writers read it.

## Step 3: Write the mocks

1. One writer per mock file, from `<skill>/templates/agent-briefs.md`, section "Mock writer",
   all spawned at once (each writes only its own file), its `{{EXTRACT FILES}}` slot filled with
   the extracts under `_build/extract/` (which hold no answer, FB-056) of the sets its rows of the
   plan clone.
2. From the hub root, per mock, `python3 -I <skill>/scripts/mockpage.py practice/mock-<slug>.md
   --out _build/mock-<slug>.html`. It refuses any line off the format and names it: fix each,
   and rerun until it writes the page.
3. A part a writer reports it couldn't make fresh gets fresh numbers now (FB-071).
4. The writers can't see each other's mocks: compare the clones of each source question across the
   mocks and with the notes' worked examples, and give
   any clone with the same instance as another (the same numbers, graph or table) fresh numbers, so
   one mock's key never answers another and no page the student reads first works a mock's instance.
   A justify, prove or classify clone that asks another mock's claim gets another claim (step 2).

A question sent back for fresh numbers (step 4) is reworked in place by the main session, its
shape and wording kept; a larger rewrite goes to a new writer whose brief names that question
alone. Either way, steps 3.2 and 3.4 again.

## Step 4: The key

The main session writes every key; no writer sees one. Its output shows answers from here to
step 7.5, so nobody may watch it. First set STATUS's next-step line to `Stage 08 is writing the
mock keys: don't look at the build window. When this line starts "08 step 8, the cram night", go
to it, type /clear, then "start the cram night", before reading anything else.`: `00-intake`
step 8 told the student to watch STATUS for it. This session asks them nothing (hard rule 1).
The student reads STATUS on disk: from here every write to it, a handoff's too, keeps that line
as it stands until step 7.5 changes it, and once item 2 has written the first key file runs step
7.5's STATUS check at once. Then:

1. Copy `<skill>/templates/verify-mock-key.py` to `_build/verify/mock_key.py` and list the mock
   slugs in MOCKS. With a checker, add per instance an assert that it isn't degenerate (a tie the
   question's stated convention doesn't settle, a step that does nothing, an empty result), testing
   a property and naming the part, never a value, and one `value()` per part the reference can
   compute, formatted as the key will write it. A part whose answer is a table (a trace, STYLE
   S36) also gets one `value()` per row, for its row id (`Q2(a).3`, the Step number), its cells
   with the step first, besides its part value for the Answer: line's short form. A trace or table part (most compute parts too) is a
   run on fresh numbers, which the notes never hold: extend the reference when it can't compute
   one, or send the question back (step 3). An extension is a change to the reference: rerun as
   `05-verify` step 5 says, and before trusting it, test it on a worked example a source solves (a
   lecture's, a solved homework's), added to the self-test, never on the mock's own instance. With
   no source example of that shape, send the question back for one the tested reference covers. An
   answer that is a number, an order or a table is always a `value()` (where the reference lacks
   the step, an extension to it, never plain Python in `mock_key.py`, which the self-test can't
   reach); only an answer no arithmetic on the instance gives (a bound read off a rule, a choice
   the course leaves open) is a `reasoned()` with why, cited from the notes. Without a checker
   (PLAN.md's Checker line), every trace, compute or table part is a `reasoned()` naming the
   source its answer is cited from, and the main session checks each instance for the same
   degenerate cases as it works the answer, sending one back (step 3).
2. `python3 -I _build/verify/mock_key.py` writes every value to `practice/mock-values-key.md`
   and says NO KEY. A failing assert sends that question back for fresh numbers (step 3).
3. Write each key in MOCK.md's key format. Every computed `Answer:`, and each row of a table
   answer (its `- Q2(a).3:` line), is copied from `practice/mock-values-key.md`, never worked by
   hand (hard rule 3). A table answer goes right under its part's `Answer:` line, leading pipes,
   each row a `value()` for `Q2(a).N`: a header row whose first cell is `Step`, a `|---|` separator
   row, then steps 1, 2, 3 and on in order (else `KEY LINE`). In a trace or table part with a part
   `value()`, nothing else in the part's block may be a table or a row of one (`KEY TABLE`). A
   `reasoned()` part keeps its cited-working table, and a compute part's working table goes after a
   prose line, never right under `Answer:`. MOCK.md gives the rule in full. A reasoned part's answer
   comes from the notes, cited (with no checker, from its cited source, the working shown); a
   true-or-false part's is its verdict with its witness. The key of the mock taken last (the
   harder set, or the one mock) ends with the Variants section: every variant the plan lists that
   no mock asks, with its verdict and witness (FB-151). An earlier key never holds one: the
   student opens it before the later mocks.
4. Run it again: each mock's line says KEY OK, with how many parts it asserted and the rest
   listed as reasoned. It also checks that the key's parts are the mock's, with or without a
   checker. At a mock's first KEY OK in this step, add `Key checked: <slug> <date> at <sha>` to
   STATUS, the sha from `git rev-parse --short HEAD`: step 8.1's key gate reads what STATUS gained
   after it. Only this step adds the line, never step 8.1's run of this item: a line added there at
   HEAD would empty the gate's range and skip its fallback (a mock with no line).
5. `python3 -I <skill>/scripts/mock_leak.py <page> practice/*-key.md` on the notes
   (`_build/notes.html`), and with a sheet on the mock sheet (`cheatsheet/<exam-slug>-mock.html`, or its `.tex`): the
   student reads each before the mocks. A hit on a part whose answer comes from the instance's
   numbers (a number, an order, a table) means the page works the mock's instance: give the question
   fresh numbers (the rerun clause below). Any other hit is the page teaching what the part asks (a
   rule, a classification, a verdict and its witness), as a sheet may in the real exam, and the
   phrase "answer key" is the notes naming the course's keys (S32): log each in STATUS by its part.
   An answer under 8 characters isn't searched (the last line names it): step 3.4's comparison of
   instances is what keeps it off the pages. Each key but the last one's is a page too, opened
   before the later mocks: `mock_leak.py --no-markers practice/mock-<slug>-key.md` with the keys of
   the mocks taken after it (step 2's order) prints LEAK OK, or its working answers a later part:
   reword the working, or give that part fresh numbers or another claim (step 3).

Without a checker, the cold solver's agreement settles each cited answer (step 5).

Any later change to a question's numbers or wording updates its instance in `mock_key.py` first;
then rerun this step from item 2, rewrite its answer from the new values, give the changed
question to the cold solver again (step 5), and rerun step 6 from item 1 and, once the cram order
exists, step 7's items 1 and 2. A change to a key alone reruns items 4 and 5, step 6 and step 7's
item 2. A change to the reference at any later point (a `05-verify` step 5 rerun) reruns items 2
and 4: each part item 4 names in a failing line (`FAIL`, `KEY LACKS`, `KEY ROW UNCHECKED`, `KEY
LINE`, `KEY TABLE`; a row id such as `Q2(a).6` counts as its part, `Q2(a)`) has its answer, and its
table's rows, rewritten from the new values.
Once `Stage 08 built` stands, a failing part of a mock not yet taken is left as it is, so its answer
never reaches this session: the change adds `Reference changed: <date> (<what changed, no value>)`
to STATUS, committed with it (by whichever path made it: `05-verify` step 5 inside a `10-polish`
pass or `11-next-exam`'s "A source added", or `09-tutor`), and step 8.1's key gate has the key
recheck writer rewrite it, from its brief's reference-change variant, before that mock's attempt;
for a taken mock, rewrite the answer from that
mock's section of the values file printed alone (`sed -n '/^## <slug>$/,/^## /p'
practice/mock-values-key.md`), never the whole file.

## Step 5: The cold solver

Run `05-verify`, section "The mock": one reviewer per mock, from the "Cold solver" brief, with the
mock, the notes and the mock sheet only (FB-103; with no sheet, the mock and the notes only). Settle
each answer where it and the key disagree with the checker (a new `value()` when it is computable)
or the source, and fix the question (a convention it didn't state) or the key. A part it says the
notes can't answer is outside what the student studied: reword or drop it (a dropped true-or-false
part's statement joins the Variants, step 4.3), or, when the exam does test it, fix the notes as
"Changing the notes or a sheet" says: this session holds the key, so the obvious fix states the
answer. Log each in STATUS by its part and what changed, never a value.

## Step 6: The page

From the hub root, per mock:

1. `python3 -I <skill>/scripts/mockpage.py practice/mock-<slug>.md --out
   _build/mock-<slug>.html`: the header, then every part in three views, by paper, by question
   type and by topic (FB-153).
2. `python3 -I <skill>/scripts/mock_leak.py _build/mock-<slug>.html practice/*-key.md` prints
   LEAK OK: every key, since all the pages publish before any attempt. A hit names the key and
   the part: reword the question, or a reasoned part's answer in its key when it only restates
   the question. A computed part's answer is also in `practice/mock-values-key.md`, so a hit on
   it means the question shows its own answer: reword the question or give it fresh numbers
   (step 4's rerun clause).
3. `python3 -I <skill>/scripts/linkcheck.py --html _build/mock-<slug>.html`.
4. `node <skill>/scripts/verify_page.mjs _build/mock-<slug>.html _build/shots/mock-<slug>
   --views`, with the `allowed_domains` of `06-site` step 5. Each view must show its own parts,
   the same set in each, at both widths and in both themes. Look at the screenshots yourself.
   `--views` is for the mock page alone: on a page with no view bar it exits 2 before any browser
   starts.
5. Publish the page privately as `06-site` step 6 says, and put its URL in STATUS. A key is
   never published.

## Step 7: The cram order

The night before, the student gets a reading list into the verified notes, never new text
(FB-157). Fill `<skill>/templates/cram-order.md.tmpl` into `practice/cram-order.md`:

- Rank the notes' sections by the first of these the hub has (FB-196): a staff review session or a
  staff topic list (MANIFEST.md, or the Ed digest's staff posts), its topics in its order and at
  its depth; a staff practice exam, by points per minute, the points its questions give the
  subsection that teaches them (its How it's tested row) over the minutes the subsection takes to
  read; the How it's tested rows, by points per minute in the same way, each practice part its
  points where its source gives them, else one. A generated mock never ranks, and
  `_build/mock-plan.md` isn't read here. The ranking rests on one exam's evidence (hard rule 8):
  STATUS logs which source ranked it, as a modelling choice. Group them into tiers with minute
  budgets, each row naming its section's depth label (S33) and the one thing to take from it, in
  the notes' own words. The
  label is its words alone (Know cold, Use, Recognize), without the statement it rests on, as
  `06-site` step 4 says: `(15 min): Use: <the one thing>`. `cram_check.py` refuses anything else.
  An older exam's section on a reopened hub has its label from that build (`11-next-exam` step 5
  item 2); a row never makes one up. A row that links a `-must-know` id (a short plan's Must-know
  rows, say) carries no depth label, since the Must-know list has none: `cram_check.py` exempts
  it from the label rule and warns once on one that carries a label, naming `10-polish`'s box
  pass, and the map drops the label (write the one thing alone); every other row keeps its
  section's label. A link title in double quotes passes only on a line the
  map leaves out (the intro, `## Tonight`).
- Ranking ignores what a row relies on, so each row names its needs (FB-193): the earlier subsections
  it uses, from the backbone's concept order (`03-backbone` step 2), its cross-section links into
  the row's subsection and the Conventions subsections it applies, as ` needs: [§x.y](<notes
  URL>#<id>), ...` at the row's end (plain-text notes: `needs: §x.y, §p.q`). A need no earlier row
  reads and the student hasn't read becomes a row before it, inside the tier's budget (the tier's
  lowest-ranked row moves down a tier to make room), or the row starts at it (its link names the
  need, its minutes cover both); never a row that starts in the middle of a topic without its
  prerequisites. A self-contained subsection names no needs. The `**Read already:**` line lists
  the subsections the student has said they have read (STATUS, a tutor session), or `nothing`; a
  need on it is met. A need on an archived section (`notes/<slug>/`, FB-183) is left out, since
  this page has no id for it.
  `cram_check.py` refuses a need that is neither, naming the row and the fix.
- Each row links `<notes URL>#<id>`, the published notes page from STATUS (plain-text notes: it
  names `§x.y Title` as text).
- `## Short plan (<M> min)` comes right after the intro (FB-197): for a night with less time, the
  rows to read instead of the tiers. `M` is at most 75. Its rows take the tiers' row format (the
  link, the minutes, the depth label, the needs) and rules, are numbered on their own from 1 and
  aren't counted in the intro's total or in any tier. Lead with the staff review material's topics
  (the first source of the ranking above, when the hub has one), then the Must-know lists of the
  highest-ranked sections, adding rows while their sum stays within 75; `M` is their sum. A need in
  it is an earlier short-plan row or on the `**Read already:**` line.
- With more than one day left before the exam, one line per day (FB-201), after the `**Read
  already:**` and `**Lecture plan:**` lines and before `## Short plan`: `**Day 1 (YYYY-MM-DD, 120
  min):** rows 1-4; then <practice paper> (75 min)`, which tier rows that day reads, in order, and
  the practice it sits (a staff paper, an unattempted set, a mock), named as the student would name it. A day may
  have only one of the two; its minutes are its rows' and its practice's. The days take the
  rows from the first still to read to the last, each once, in row order. Spread the reading so the
  last day holds the least new material. Only the build and step 8's opening write these lines,
  the opening for the days left. Anything else that adds, moves or drops a tier row or a practice they name, or changes its minutes, takes them out, the
  student is told so, and the next opening writes them again. `cram_check.py`
  checks the sums, the order and the dates, not what the student has read. The map leaves them out.
- The timed practice gets one line, after the last reading tier (FB-198), for the first set
  PLAN.md's `Timed practice:` line lists whose MANIFEST.md row isn't `attempted` (the line lists
  the staff practice papers first, then the sets the student hasn't attempted, each group the most
  exam-like first); with none left, no line:
  `**Then timed practice:** <set name and file or link> (<minutes> minutes, the exam's
  minutes per point times its points). Bring the paper and your misses back to the session.` The
  line says to bring back the paper and the misses: on the student's word the
  session records the set attempted, moves the sections the misses point at, and moves the line on
  to the next set not `attempted`, or deletes it when none is left (step 8.6).
  `cram_check.py` reads it as it reads a mock line: text, not a reading row, exempt from the
  notes-link check over its whole paragraph, so its link may carry a fragment. The paragraph ends
  at a blank line, a heading, a numbered row or another `**Label:**` line; each link stays on one
  line. With `Timed practice: none: <why>`, the cram order has no such line.
- With mocks on PLAN.md's `Mocks:` line, a mock the student hasn't taken yet gets its line after
  the tier that prepares it, the harder set last. The line says to bring the misses back: the
  session moves the sections they point at to just after the line (step 8.4) and, with a sheet,
  builds the final sheet while the student
  reads on.
- The skip list names each section the exam doesn't reach and why, the material a MANIFEST.md topic
  cut takes out and `Not on <exam>` material among them (what the cut's backbone Conventions line
  says stays keeps its row).
- `## Tonight` is the exam-morning card (FB-158), the page the student reads again before leaving: one
  item each for when (the exam's date, time and length), where (its room; where the room is split,
  the student's room by last name), what to bring, what is banned, and, with a sheet, the sheet,
  each ending `(CLAUDE.md, Exam facts)`, the hub's line it comes from, and a fact the hub doesn't
  record written `not recorded: ask the course staff`. The sheet's item names the one sheet to
  print and pack in plain words, its file, its link and whether it is printed yet (the final
  sheet, `cheatsheet/<exam-slug>-final.pdf`, once step 8.3 has built it; until then, or with every
  mock declined, the mock sheet), never "mock sheet" or "final sheet" as a label, and says whether
  name and id go on it: when `07-cheatsheet` found the sheet is collected with a name, write them
  on before handing it in (FB-132). `cram_check.py` checks only that the section has an item, so
  the card needs no format of its own; step 8.4, and any change to which sheet is printed, update
  its sheet item.
- **The lecture plan** (FB-031), only with PLAN.md's `Study: lectures` (`Study: notes`, the
  default, or no line: none). The notes are the reference, and the lectures carry the study: fill
  `<skill>/templates/lecture-plan.md.tmpl` into `practice/lecture-plan.md`, beside the cram order.
  One row per in-scope lecture worth watching, never a lecture split over two rows or two days,
  from its transcript (`01-ingest`): its date, title and unit, the one span worth watching
  (`watch <start>-<end>`, each time `mm:ss` under an hour and `h:mm:ss` from an hour on, as the
  template writes it) and its minutes at the student's speed (PLAN.md's `Study:` line), the rows
  split over the days left before the exam (`## Day <n>: <date> (<m> min)`), never on a day
  before the lecture's own date. The rows name lectures only: a staff review recording is ranked
  in the cram order (FB-196), never a plan row. The intro is one line, before Day 1. A lecture with no
  recording goes under `## Skip` as `- <lecture>: no recording; read <the notes section>`, unless
  `01-ingest` found the staff's replacement recording (FB-045), which gets the row in its place. A
  recording with no audio and no caption file goes there the same way, as `- <lecture>: no audio;
  read <the notes section>`, unless `01-ingest` found the replacement, which gets the row. Only a
  recording with audio but no caption file and no local speech-to-text tool to transcribe it,
  whose length is on disk, keeps a whole-lecture row with no transcript (FB-045). Its span is the whole lecture, and its depth is the depth label of the notes section its slides
  map to (the coverage matrix); the reply that hands the plan over (step 7.5) names each such
  row as having no transcript. Each row carries the depth label of the concept it teaches (S33's
  words, as a cram row's) and `Given:` what the exam provides for it (a formula, a table), from CLAUDE.md's
  exam-format statement, or `none`, and may link the notes subsection that covers it (`Notes:`).
  The lectures and spans not worth watching go under `## Skip`, each with why (`- none` when
  there are none). Only `Notes:` links are notes links: a link in `Given:` or under `## Skip` (a
  formula sheet's PDF, say) is checked against neither the notes page nor its base. Whenever a lecture plan exists, the cram order carries one line after its
  intro, before `## Short plan`: `**Lecture plan:** practice/lecture-plan.md (<M> min over <D>
  days)`, its M and D the plan's intro's; the notes page's map leaves it out. `python3 -I
  <skill>/scripts/lecture_check.py --notes _build/notes.html` (`--plain` with plain-text notes,
  and no `--notes`: a row's `Notes:` names its sections as text, `§x.y Title` items joined by `, `,
  so a title written there holds no comma; only a link in a row's `Notes:` fails, never one in
  `Given:` or under `## Skip`) exits 0: the one intro line and its totals, the day and row numbering, no lecture on a day before its date, each span's minutes, the depth
  labels, a `Given:` on every row, the notes links and the Skip section, and, once
  `practice/cram-order.md` exists, the cram order's `**Lecture plan:**` line, which must be there
  with the plan's M and D (with no cram order yet, it checks the plan alone). It runs with item 1
  below, and again after any change to the plan or that line; item 3's audit takes in the plan
  too (its lecture-plan clause: each row's span against the lecture's extract, its depth against
  the section it links).

Then:

1. `python3 -I <skill>/scripts/cram_check.py` (`--plain` with plain-text notes): the intro's
   total and tier count match the tiers, each tier's minutes equal its rows' sum, the short plan's
   `M` equals its rows' sum and is at most 75, and every link's id is in `_build/notes.html`. A cram
   order written before the short plan, with the old `**Out of time?**` line and no short plan,
   passes with one WARN naming `10-polish`, whose pass replaces the line with the section; one with
   both fails.
2. `python3 -I <skill>/scripts/mock_leak.py practice/cram-order.md practice/*-key.md` prints LEAK
   OK: the student reads the cram order before the mocks, so a row that states a mock's answer
   is reworded. With no key (`Mocks: none`), there is nothing to compare: skip it, here and in
   item 5's STATUS check.
3. A fresh reviewer audits it from the Review brief's "Audit" variant (`05-verify` step 4,
   FB-105), its `{{EXTRACT FILES}}` slot filled as that step says: every row's one thing against
   the section it links. With a lecture plan, the same brief keeps the variant's lecture-plan
   clause (`templates/agent-briefs.md`): its scope opens `practice/lecture-plan.md`, its
   `{{EXTRACT FILES}}` slot adds each plan lecture's extract under `_build/extract/`, and it checks
   each row's span against that extract's timed blocks and its depth against the section it links.
   It never opens `_build/text/`: a transcript keeps a worked homework answer that `02-extract`
   moved out of the extract (FB-056). A finding on a row is fixed in the cram order or the
   lecture plan; one on the notes goes through "Changing the notes or a sheet". Then 1 and 2
   again, and `lecture_check.py` after a fix to the plan.
4. **Rebuild and republish the notes page** (K02). The cram order is published at the top of the
   notes page: `assemble.py` renders the map's cram block from `practice/cram-order.md` on every
   build and opens the map (`06-site` step 4), so the page needs no edit of its own. Run "Changing
   the notes or a sheet" items 1 and 3 to 5 for the notes page (its compare against the keys, the
   rebuild and checks, the republish to the same URL; a rebuild over the Review view's minutes is
   untagged as item 3 says, or with no `.rv` tag left, new minutes set and reported as
   `07-cheatsheet`'s "Tag the review" opening says, never asked). Plain-text notes have no
   page: the cram order stays a file. This item runs on its own: after items 1 to 3 here, and
   after items 1 and 2 for any other later change to the cram order's tiers, rows or skip list
   before the cram night. On the cram night (step 8), a change to the cram order (a Misses tier, a
   lifted hold) is made in the cram order only, and this item runs when the student asks for the
   page (FB-157, "Changing the notes or a sheet"). The one exception is the key gate's leak reword
   (step 8.1): a cram order row reworded so it no longer states an untaken mock's answer is on the
   published page too, so this item runs at once, rebuilding and republishing the page. A
   change to the cram order inside "Changing the notes or a sheet" (a row that quotes the changed
   fact) needs no run of it: that list's item 3 rebuilds the page once, and the rebuild takes in
   the cram order as it stands. A change to a mock line alone needs no rebuild: the map holds
   none.
5. With PLAN.md's `Watch list: yes`, run "Watch list" below first. Then hand off and commit (Done
   when's list, up to here) as this stage's opening says, the next-step line kept as step 4 set
   it. The student acts on the new line, so it comes last, after the handoff's own STATUS edits
   and just before its commit: set the next-step line to `08 step 8, the cram night`, with the
   cram order's path, and with a lecture plan its path and Day 1 date too (`08 step 8, the cram
   night: practice/cram-order.md; lecture plan practice/lecture-plan.md, Day 1 <date>`), and with
   day lines in the cram order their Day 1 date (`practice/cram-order.md, Day 1 <date>`), since
   this is the line the student is told to follow and a first day may come before the cram night; replace
   the `Build running` line with `Stage 08 built: <exam-slug>, <date>` (`09-tutor` step 1 reads the
   build's end from it); run `mock_leak.py STATUS.md practice/*-key.md` until it prints LEAK OK (a mention of the course's
   answer keys is reworded, since the phrase is a key's marker); commit. The last reply is one
   line, nothing above it worth reading: `Stage 08 is built: type /clear, then "start the cram
   night".` With day lines, it says when they start: `Stage 08 is
   built. Your day plan is in practice/cram-order.md and starts <Day 1 date>. Type /clear, then
   "start the cram night", on that day.` With a lecture plan, that line adds its path and its Day 1 date, since its first day
   may come before the cram night: `Stage 08 is built. Your lecture plan, practice/lecture-plan.md,
   starts <Day 1 date>. Type /clear, then "start the cram night".`, and names, after it, each row
   that had no transcript.

## Watch list

A page of explainer videos per idea of the course, best first, with a notes row where no video is
good (FB-194): `practice/videos.html`, built by `<skill>/scripts/videos.py` from `practice/videos.json`
(its docstring holds the JSON's shape and its checks). The rules are `_build/WATCH.md`, ids W1 on.
It runs when PLAN.md's `Watch list:` line reads yes, after the mocks and the cram order and before
the cram night (step 7.5 sends it here); with `no`, or no such line, it is skipped. It also runs on
the student's ask once the notes page is published (its rows link into it). Run alone,
it changes no notes, sheet or mock, so it adds no `Build running` line; but it commits STATUS and
`practice/`, so while a `Build running` line stands (a build, a stage run alone, or a `10-polish`
pass, which adds one while it runs), the ask waits for that run to end (say so, writing nothing:
the student asks again once it has ended). A `Polish:` line alone blocks nothing: a finished pass
keeps it in STATUS. Any student's links on the
`Watch list:` line, or given with the ask, are ranked like the rest (W12).

1. **Set up.** When the hub lacks them, copy `<skill>/templates/WATCH.md` into `_build/WATCH.md`
   (`cat`, hard rule 12) and add the line `_build/videos/` to `.gitignore`, before any transcript
   or frame lands (W35). When `_build/watch/` already holds a run (a rerun in this exam), take that
   run's files out before the first wave, or the merge and the cut-loss slot read a topic's old
   gap-wave ranking or old cuts as this run's: `git rm -q -f --ignore-unmatch '_build/watch/cand-*'
   '_build/watch/rank-*' '_build/watch/annot-*' _build/watch/merge-log.md`, then `rm -f` any of
   them still there (a run cut short before its commit). Git keeps the committed ones in history.
   `fetch-log.md` stays: item 2's first fetch (`--fresh`) starts it empty. Draft the topic list in
   `_build/watch/topics.md`: one topic per notes
   section (its key, name, section label), its ideas in teaching order (W22), each with the notes
   ids it maps to (the backbone's id registry). Load the delegation skill before the first spawn.
2. **The rankers**, in three parts, since a delegated agent can't run `yt-dlp`, a Python program
   (L07), or reach a host the sandbox doesn't list (L02): agents search and judge, and the main
   session fetches. Each part's waves run parallel inside and sequential across (hard rule 6).
   1. **Search.** One "Watch list ranker" (`<skill>/templates/agent-briefs.md`, part `search`) per
      topic, in waves of a few, each writing its candidates with their video ids to its own
      `_build/watch/cand-<topic>.json`.
   2. **Fetch**, by the main session, single-threaded, with the script (W40), never hand-written
      `yt-dlp` calls: `python3 -I <skill>/scripts/watch_fetch.py --fresh` for the run's first
      wave, `python3 -I <skill>/scripts/watch_fetch.py <topic>...` for a later wave or a re-fetch.
      It writes each candidate's info (its chapters among it), captions and storyboard frames into
      `_build/videos/<topic>/`, named by video id, with W36 to W39's fixes, and skips an id already
      on disk. Then open one frame before any is judged (W39). It runs with the video hosts in
      `allowed_domains` (exact hosts, as the sandbox's block names them). In a build that is the
      only way: a sandbox-off call can stop at a permission prompt no one answers (hard rule 1),
      and it would run `yt-dlp` on untrusted pages outside the sandbox. Run alone, with the student
      present, a fetch the sandbox still blocks runs with the sandbox off only when the student
      says so. `--fresh` starts `_build/watch/fetch-log.md` empty, so no earlier run's entry
      reaches the judge; each candidate the script can't fetch gets a line in it with why, and it
      exits 1 while the build goes on (exit 2 is bad usage: fix what it names and rerun). A later
      run replaces the lines of the ids it fetches, so a re-fetch that succeeds takes its
      candidate's line out.
   3. **Judge.** Each topic's ranker, resumed (SendMessage to its id) or a fresh one from the
      same brief, part `judge`, ranks from those files into its own
      `_build/watch/rank-<topic>.json`; a fetch it asks for again goes back through item 2.
   Each gap a ranker flags (W13) gets a search in the next wave, with the brief's GAPS slot, then
   its fetch and judge; that wave writes `_build/watch/cand-<topic>-gaps.json` and
   `rank-<topic>-gaps.json`, beside the first wave's files and never over them. A gap that wave
   leaves empty becomes a notes row (W24).
3. **Merge**, in the main session, single-threaded: build `practice/videos.json` from the
   fragments, both of a topic's ranking files when a gap wave ran (`rank-<topic>.json` and
   `rank-<topic>-gaps.json`), each idea's picks as ranked, with the fragment-only fields (`covers`, `rejected`,
   `gaps`) left out (W19). Then the overlap audit across topics (W14 to W18) and the order check
   (W20 to W23), each fold and cut logged in `_build/watch/merge-log.md`.
4. **The cut-loss reviewers**, after any cut or condensation (W29): one fresh "Watch list cut-loss
   reviewer" per topic that lost a candidate, reading each of the topic's ranking files (its GAP
   WAVE slot). Check each `+ also` item it proposes against the
   notes, then put it in that row's `also`.
5. **The annotators**: one "Watch list annotator" per topic, each writing its own
   `_build/watch/annot-<topic>.json`: the topic's intro, and each row's thread, differs and tested
   lines, glosses and a notes row's concise box (W21, W24 to W28). Merge them into
   `practice/videos.json`, single-threaded.
6. **Build and check.** `python3 -I <skill>/scripts/videos.py` exits 0 (W30): fix each problem it
   names in the JSON and run it again. Then `node <skill>/scripts/verify_page.mjs
   practice/videos.html _build/shots/videos` and, when the page has segments, `node
   <skill>/scripts/verify_videos.mjs practice/videos.html _build/shots/videos` pass, with
   `allowed_domains` as `06-site` step 5.3 gives them; look at the shots (W31). While a mock is
   untaken, `python3 -I <skill>/scripts/mock_leak.py practice/videos.html <keys>` prints LEAK OK,
   `<keys>` the untaken mocks' keys (in the build, `practice/*-key.md`; W32).
7. **Publish** `practice/videos.html` with the Artifact tool, private, and record its sharing
   (W34, FB-118), as `06-site` step 6 says. While STATUS has a `Watch list: <URL>` line,
   the page is this exam's, and a rebuild republishes to that same URL; with none (the first run,
   or a run after `11-next-exam` step 5 moved the finished exam's URL to `Earlier exams:`), it is a
   new artifact. Put a `Watch list: <URL>` line in STATUS (a version after it at each republish,
   as "Changing the notes or a sheet" item 5 says), and commit `practice/videos.json`, `practice/videos.html`,
   `_build/WATCH.md` and `_build/watch/`, never `_build/videos/`.

## Step 8: The cram night

The student types `/clear` when step 7.5's last line asks, before reading anything else on that
screen, so nothing on it shows a key they haven't reached; this fresh session reads STATUS, commits
what step 7.5 left uncommitted (an early `/clear` can cut its commit short; `git status` and `git
diff --stat` only), opens the night (FB-158, FB-159), and then dispatches the patches the build held
and offers the checks it held (`09-tutor` step 1's Patches and Waiting checks bullets). The opening:

- First, the exam-week check (FB-016), which opens every session in the exam's last seven days, the
  exam morning's too (SKILL.md, "Where you are"), but for the unattended build session (`00-intake`
  step 8's launch, or a reopen's, `11-next-exam` step 6's), which asks nothing (hard rule 1) and leaves it to this night; every other run, a
  `10-polish` pass or a stage run alone included, does the check at session open, before it adds
  its `Build running` line: on a course with Ed, a re-pull, `ed-pull pull`
  (`01-ingest`, "Ed Discussion"), since staff answer late questions the night before (FB-159); the
  MANIFEST.md rows still `pending`, named as still missing; and one question: is anything new or
  revised on the course site? A new or revised file goes through `11-next-exam`'s "A source added
  to this exam" (a revised file of a row not in scope, `01-ingest` step 1 alone). A new staff answer that bears on the exam goes through
  `11-next-exam`'s "A source added to this exam", its `Source added:` STATUS line and source log
  included, but for a post that states only the exam's format (its question count, points or
  timing), which is no source added (that section's opening): it updates hub CLAUDE.md's Exam
  facts, quoted with its source, and the cram order's pacing (each mock line's minutes, the card),
  then step 7's items 1 and 2; the notes are swept for a shape or pacing claim it makes stale (a
  question count, a minutes-per-part line), each fixed as "Changing the notes or a sheet" says; no
  key recheck, since no key's answer depends on it.
- **The key recheck** is no part of the opening. A source added (this re-pull's, or one the
  student brings) ends by leaving its `Source added: <doc> <date>: done` line, and a reference
  change its `Reference changed:` line (step 4's rerun clause); step 8.1's key gate, before each
  attempt, rechecks the untaken mocks' keys against them. Nothing else starts a key recheck
  writer, so none starts or settles inside a build.
- Then a map of the tested topics and how they connect, at most five lines: which topics the exam
  tests, in the cram order's order, and which one each builds on (the rows' needs), in the notes'
  own words, with no answer and no new claim.
- Then the links: the notes page's URL from STATUS, whose top now holds the cram order (step 7.4),
  each mock page's URL, the cram order's path, and with a lecture plan its path,
  `practice/lecture-plan.md`, with the day it is on. One line defines a tier: a block of reading rows
  with a minute budget, ranked as step 7 ranks (the staff review material first, FB-196), read in
  order until time runs out.
- With a sheet, one line in plain words names the one sheet to print: its file, its link from
  STATUS, and whether it is printed yet (STATUS logs a reprint owed), never "mock sheet" or "final
  sheet" as a label: the student hears two names as two sheets. Then the exam-morning card, the
  cram order's `## Tonight` (step 7), shown once, to read again on the exam morning. A `Sheet
  prune:` line in STATUS (`07-cheatsheet` step 6, FB-146) gets its question now, before any attempt: the
  prune list shown, the blocks the student cuts taken off as "Changing the notes or a sheet" says.
- The build's other judgment calls, one line each, reported, never asked (FB-022). A `Figure
  shortlist:` line (`03-backbone` step 5.4): the log's path, with "say so to change it"; a change
  the student names runs as a `10-polish` figure pass, and the line comes out once shown. Without
  a sheet, a `Review view: set to` line (`07-cheatsheet`'s "Tag the review"): the minutes the build
  set, with "say so to change it"; new minutes the student names go on PLAN.md's line and the
  Review view is rebuilt as that section's opening says, and the line comes out once shown.
- In every reply tonight, name a paper, a review session or a session as the student would (last
  year's final, the review session, the other window), never by its doc id, a source code or a
  session id (FB-192).
- Ask what the student has already read, and start from there: a row or a tier they say is read is
  skipped tonight, not deleted. A subsection they name that no row reads goes on the cram order's
  `**Read already:**` line, and step 7 item 1 reruns; the map doesn't show that line, so it needs
  no rebuild. Then, on their answer, the day lines (step 7): with more than one day left, write them for
  the days left, whether or not the file has them now; with one day or less left, take them out. Rerun step 7
  item 1, name today's rows and practice, and commit.

One tab runs
the cram night: any later session that resumes it first asks the student whether another tab still
runs it, and if one does, stops before any commit, since two would commit each other's half-done
steps (a step 8.4 that has deleted a mock's line but not yet moved its rows) and dispatch patches,
or key recheck writers, twice. The next-step line stays `08 step 8, the cram night` while a mock
is untaken, and STATUS's check (step 4's opening) uses the untaken mocks' keys only, none once all are taken: a miss logged
after an attempt may state that mock's answer. From here the student is present: a question they
ask, and any patch it prompts, runs `09-tutor` step 5 under this step's rules (hard rule 9), each
question logged in `_build/logs/tutor.md` under the night's `## Questions (<date>)` section, never
in STATUS, its Patterns and Pending lines written as the gaps surface (`09-tutor` step 7, FB-199,
FB-166), and a
polish pass they ask for runs `10-polish` in this session, between attempts; steps 8.3 and 8.4 are
this stage's build, which the main session runs. While a mock is untaken, every notes or sheet
change runs "Changing the notes or a sheet" with the untaken mocks' keys, and a one-line sheet
addition (FB-166) goes into the final sheet once step 8.3 has built it, and until then is logged in
STATUS as a final-sheet item with no mock, for step 8.3. Of the mocks' keys, this session opens only
a taken mock's, never an untaken one's, `practice/mock-values-key.md` or `_build/verify/mock_key.py`
(they hold every mock's answers; the one exception is step 4's rerun clause, which prints a taken
mock's section of the values file alone, and step 8.1's key recheck writer opens them in its own
worktree), and keeps every search inside `notes/`, `cheatsheet/`,
`_build/frag/`, `_build/extract/` and `_build/solutions/` (which hold no mock), and
`practice/cram-order.md`, which
step 7.2 keeps free of answers, and `practice/lecture-plan.md`, which names lectures, spans and
depth labels, never an answer: one over the hub root prints key lines. The writer `09-tutor` step
5 dispatches (the "Notes patch" brief) makes the change of "Changing the notes or a sheet" item 2,
but in the cram order and the lecture plan, which the main session fixes at the merge (`09-tutor`
step 5.5.4), and, for
the notes, item 3's rebuild, fenced from `practice/`, from
`_build/verify/` but `examples.out.md` (its numbers come from there, and it holds no mock instance:
step 3.4) and from any search over the hub root; the main session runs the other items and the
merge, as that step says.

1. Before an attempt, no `10-polish` pass runs (STATUS has no `Build running` line) and no notes
   patch is open (`09-tutor` step 5, "One open patch"), so a sheet either changed is logged, and the
   log's pending lines are offered first, as `09-tutor` step 5.5.9 offers them (the patch now, or
   the mock first with them marked `held: mock first`); a mock sheet STATUS logs as changed is shown
   to the student, changes and all (FB-137), and printed again; with the LaTeX engine, the student
   compiles it first and this session checks the PDF as `07-cheatsheet` checks a LaTeX sheet
   (`check_pdf.py --no-layout`). Last, the key gate below passes for that mock. The student takes
   each mock under exam conditions, its minutes and the mock sheet only (with no sheet, no aid), in
   the cram order's order (the harder set last, since its key holds the Variants), then opens its
   key. A part the student asks about during the sit (FB-199): the mock is still untaken while
   they sit it, so `09-tutor` step 2's untaken-mock rule holds: one line of pushback (answering spends the rehearsal); asked again,
   say the sit is now a learning pass, answer with the method from the notes, cited, as `09-tutor`
   step 5 does, never worked on the mock's numbers, its key closed, and offer the next paper they
   haven't attempted (a mock not taken, else the timed practice line's set) as the clean timed one.
   The part becomes `helped` once that second ask is answered, never a hit or a miss; a sit with no
   `helped` part is clean. The sit is logged in `_build/logs/tutor.md` as `09-tutor` step 7 says: its `## <paper> timed sit
   (<date>)` section holds each `helped` part and each part the student marks themselves, and the
   question goes under that day's `## Questions (<date>)` section.

   **The key gate** (FB-159), for the mock about to be taken. The main session never opens an
   untaken mock's key, so one writer does, from `<skill>/templates/agent-briefs.md`, section "Key
   recheck" (load the delegation skill first), and only this gate spawns it. The gate runs only as
   this item does, never while `Build running` stands: a writer's report that arrives during a
   build waits for it.
   - **A writer first.** While a key recheck writer still runs (`delegation-ledger watch`, the
     delegation skill, shows its Agent call, described `Key recheck`), the attempt waits for its
     report: two at once would both rewrite `practice/mock-values-key.md`. One that has finished is
     settled now, by its report (the last two bullets). With no report in this session (a
     `/clear`, a lost session), its worktree settles it: a branch not in HEAD (`git merge-base
     --is-ancestor <branch> HEAD` fails) whose commit's subject starts `Keys: recheck` (`git log -1
     --format=%s <branch>`) is merged as a `done` report's is, but its `Key checked:` lines stay as
     they are (no report says what it checked), its `question` parts come from the run below (each
     mock's `KEY OK: ...; skipped: <ids>` line), and STATUS logs the report as lost. A recheck
     writer's worktree with no commit of its own is removed as `09-tutor` step 5.5.1 does.
   - **Due or not.** Run, in this order, each with the untaken mocks' keys and printing part ids
     only: step 4's item 4, `python3 -I _build/verify/mock_key.py`, which adds no `Key checked:`
     line here; the leak checks of step 4's item 5, step 6's item 2 and step 7's item 2, and the
     final sheet's (`cheatsheet/<exam-slug>-final.html`, or its `.tex`) once step 8.3 has built it
     (a hit names the key and the part, never the answer); then the source check below. A recheck is due
     when a mock's line isn't KEY OK, when a leak check hits a leak part, or when the source check
     prints a commit. A leak part is a part whose hit's remedy edits an untaken mock or its key
     (fresh numbers for a computed answer, as step 4.5 and step 6.2 give it, a reworded question,
     or a key's working reworded): no edit this session makes on the cram night, so it goes to the
     writer as a `question` part. A hit step 4.5 lets stand (a page teaching what the part asks,
     or the phrase "answer key") is logged in STATUS by its part as there, once, and a cram order
     row that states an answer is reworded (step 7.2, then step 7.4 at once, the cram night's
     "cram order only" rule aside, FB-157): neither makes the gate due.
     Nothing about a leak part is stored: the next gate's leak checks find it again until a writer
     has skipped it. The source check asks whether STATUS gained a finished source or a reference
     change after the mock's `Key checked: <slug> <date> at <sha>` line: `git log --oneline
     <sha>..HEAD -G'Source added: .*: done|Reference changed:' -- STATUS.md` prints a commit.
     The order is git's, never the dates': a source added the day a mock was built
     is still after it. A mock with no `Key checked:` line (a hub built before the line existed)
     takes the sha of the commit that added `Stage 08 built`
     (`git log -1 --format=%h -S'Stage 08 built' -- STATUS.md`). Not due: the gate passes.
   - **Spawn.** Commit everything uncommitted first (`git status` and `git diff --stat` only), as
     `09-tutor` step 5.4 does: a reference change and item 4's run leave the reference and
     `practice/mock-values-key.md` changed, and the writer's worktree starts from the hub's last
     commit, so it would start stale, and its merge would refuse over the dirty file, leaving `git
     merge --abort` nothing to abort. Then note the hub's head, `git rev-parse --short HEAD`, in
     this session: it is the writer's base, the commit its worktree starts from, which a `done`
     report's `Key checked:` lines need (below). The Agent call carries `isolation: "worktree"`,
     `run_in_background: true` and the description `Key recheck`, and the session tells the student
     not to open the writer's transcript: its Read and Edit calls show key text, which a foreground
     subagent would print in this window. One writer covers every untaken mock and every cause in
     any untaken mock's range: with a `Source added` line among them, the new-source brief, each
     such source in it, whose parts take in every part the key checker fails too; with only
     `Reference changed:` lines, failing parts or leak parts, its reference-change variant. With a
     leak part, either brief takes the brief's leak-part case, which names each one by `<slug>
     <part id>`. The attempt waits for its report.
   - **What the writer does.** It opens each untaken mock's key, finds the parts the new sources
     touch (and any part step 4's item 4 now fails), skips each leak part as a `question` part
     unchecked, fixes each other part's key as step 4 says (a
     computed answer copied from the new values), reruns step 4's items 2 and 4, and reports part
     ids, each `changed`, `unchanged` or `question`, never key text: this session's chat is the
     student's, so no answer reaches it. Its whole reply is the brief's JSON block, no text before
     or after it (a background agent's reply reaches this chat as its completion notice), and its
     summary and blocked_actions name part ids and file names only, never a value. A `question`
     part (the question itself would need rewording, which the writer may not do) goes into
     `mock_key.py`'s `SKIP`, so KEY OK still holds every other part, and its key's answer becomes
     `Skipped tonight: <slug> <part id> needs rewording.`, its table and working deleted, so the student
     opens no answer the writer judged no longer fits; the main session merges the rest and puts
     the skip on that mock's cram order line: skip the part and score out of the points left, as a
     scope cut does (`10-polish` step 3).
   - **A `done` report.** First take its base, the hub's head at the spawn, before anything
     merges: the head this session noted at the spawn, or without that note, `git merge-base HEAD
     <sha>`, `<sha>` from the report's `artifacts[0]` `<branch>@<sha>` (when the writer committed
     nothing, it is that head itself: the Agent tool removes a worktree that changed nothing, and
     its branch with it). Never the current HEAD: a line committed while the writer ran (a source
     finished) would drop out of the next range. With neither (a fresh session, a sha git doesn't
     know), no `Key checked:` line is rewritten below, so the gate stays due and spawns again. A
     branch with a commit of its own that changes only `M` lines among the untaken mocks'
     `practice/mock-<slug>-key.md`, `practice/mock-values-key.md` and `_build/verify/mock_key.py`
     (`git diff --no-renames --name-status <hub branch>...<branch>`, file names only) merges, `git
     merge --no-edit <branch>`; with no commit of its own (nothing needed changing), nothing
     merges. Remove its worktree and branch as `09-tutor` step 5.5.3 does, unless the Agent tool
     already did. When the brief named leak parts, run `python3 -I _build/verify/mock_key.py` (part
     ids only): each mock's line must say KEY OK, since a `done` writer leaves it so, and each leak
     part must be in that mock's `skipped:` list; this session never opens `mock_key.py` to look.
     A mock not KEY OK, or a leak part missing (the writer rewrote it, say, as a part that also
     fails), makes the report "Anything else" below from here: the merge stays, no `Key
     checked:` line is rewritten, and the next brief names each missing part in its Purpose as one
     the last writer left unskipped, never a bare respawn, which loops. Otherwise rewrite each untaken mock's line to `Key checked: <slug> <date> at <base>`, or
     add it where the mock has none (an older hub): a line committed after the base stays in the
     next range. Log in STATUS each mock's part ids and what the report says of each, commit, and
     run the gate again from its first check. Its key checker and leak checks are what a change to
     a key reruns (step 4's closing paragraph), now over the merged keys, so a stop or a `/clear`
     after the merge loses nothing: the next gate runs them. It passes, or with a failing part or
     a leak part (a merged answer now on a page), spawns again.
   - **Anything else** merges nothing and rewrites no `Key checked:` line, so the gate stays due.
     A conflict, or a merge git refuses: `git merge --abort` as `09-tutor` step 5.5.3 does, never
     resolving it here (its hunks are key text), then remove the worktree and the branch and run
     the gate again from the hub's head. A report that isn't `done`, or a branch that changes any
     other file: remove them as `09-tutor` step 5.5.1 does and tell the student which mock's key
     waits; a `blocked` report gets the main session's fix first (a change to the reference as step
     4's rerun clause says, say), then the gate again with the brief changed where the report says
     what stopped it, never a bare respawn, which stops the same way.
   **A mock declined.** A student who says they won't take a mock, or the rest of them, gets one
   line of pushback (FB-195), logged in STATUS: what a timed rehearsal finds that reading doesn't. Said
   again, it stands, never argued a second time: add `Mocks declined: <date> (<slugs>)` to STATUS.
   A declined mock stays untaken for every rule here (its key closed, the leak checks run with its
   key), since the student may still take it. With every untaken mock declined, the mock sheet is
   the exam sheet, and the card's sheet item names it. The final-sheet items STATUS holds go on only
   once the student hears which untaken mocks' parts each would spoil (STATUS names each item's
   mock and part, never an answer) and says to add them: then step 8.3 builds the final sheet with
   them, the card names it, and step 7's items 1 and 2 rerun. The Review view's minutes wait on no
   attempt: this step's opening reported them.
2. Record the attempt in STATUS: the mock, then each miss (the part, and why it went wrong), or
   `no misses`, or `misses: from the walk-through` while `09-tutor` walks the student through it
   (its log's misses replace that before step 3). Steps 8.3 and 8.4 read these misses, and the
   sit's `helped` parts from its tutor log section, each labelled `helped`: a part the student
   needed help on is a weak spot, as a miss is. The rest
   of the sit goes in `_build/logs/tutor.md`, never STATUS (`09-tutor` step 7, FB-199): the sit's
   section holds each `helped` part (one answered during the sit: on a mock, after the second ask;
   on a staff paper or a timed-practice set, once the method is given; never a hit or a miss, so
   never in the misses above) and each
   part the student marks themselves against the key, with their verdict and, for a miss, their
   reason; the questions asked during the sit go under the day's Questions section. STATUS keeps
   only its `Tutor:` line for them, in its sit form: `Tutor: <paper> timed sit, learning pass`
   with a `helped` part, else `Tutor: <paper> timed sit, clean` (`09-tutor` step 7). From here the
   mock counts as taken.
3. With a sheet, run `07-cheatsheet`, section "The final sheet", with the misses and the `helped`
   parts (item 2, each labelled `helped`), and the cold
   solver's conventions and final-sheet items STATUS logs for the taken mocks or for no mock: an
   item logged against an untaken mock waits for its attempt. A later mock's misses and items add to
   the final sheet already built. While a mock is untaken, the final sheet's first build and every
   change to it run as "Changing the notes or a sheet" says, with the untaken mocks' keys (before
   the first build, its baseline has no hits). It starts once no polish pass runs and no patch is
   open (`09-tutor` step 5, "One open patch"), and a patch approved meanwhile waits until its work
   is committed.
4. In the cram order, delete the taken mock's line and move a section the misses or the `helped`
   parts (item 2) point at to the first reading rows after it, before the next mock's line (renumbered, its tier's minutes and
   the intro's total adjusted), since the student has read the rows above it. With no reading row there (the next line is another mock's, or the list ends), they go in a new tier in that place,
   `## Tier <n>: Misses (<M> min)`, the tiers after it renumbered and the intro's tier count up by
   one. Take the day lines out (step 7). With a sheet, the card's sheet item names the final sheet now, not printed yet. Then step
   7's item 1 again, and while a mock is untaken item 2 with the untaken mocks' keys. The page
   isn't rebuilt for it: step 7.4 runs when the student asks (FB-157). The reply says the moved
   rows are in `practice/cram-order.md`, that the page's map still shows the earlier order, and
   offers the republish; where day lines came out, it says the next session's opening plans the days
   left.
5. Commit and hand off as this stage's opening says, then clear each `held: mock first` mark
   (`09-tutor` step 5.5.9), its fields kept, and dispatch the oldest pending patch (`09-tutor` step
   1's Patches bullet).
6. **The timed practice** (FB-198), when the student comes back from the set its one line names
   (the first set PLAN.md's `Timed practice:` line lists whose MANIFEST.md row isn't
   `attempted`), with or without mocks: they bring the paper and the misses (the part, and why it went
   wrong), or `no misses`; its `helped` parts, the parts they marked themselves and the questions
   they asked go in `_build/logs/tutor.md`, as item 2 says. A question during the sit follows
   `09-tutor` Step 7's timed-sit rule (FB-199): the method from the notes only, until the set is
   attempted. The part becomes `helped` once the method is given; asked again after it, the student
   decides (FB-163) and the part stays `helped`. A sit with no `helped` part is clean. On their word that they sat it, record the set attempted with today's
   date, as `09-tutor` records an attempt: its own MANIFEST.md row's Answers cell becomes `no,
   attempted YYYY-MM-DD` or `yes, attempted YYYY-MM-DD`, and STATUS logs the attempt and each miss,
   as item 2 does for a mock. From then its official solution may be quoted (S7), and each
   `_build/held.md` entry that names it is offered back as `09-tutor` says. Then, of item 4, only
   the move: the sections the misses or its `helped` parts point at go to the first reading rows after the line (a new
   Misses tier when no reading row follows), and the card is left as it is, since a timed practice
   builds no final sheet. The line then moves on to the next set the `Timed practice:` line lists
   whose MANIFEST.md row isn't `attempted`, in the old line's place after the last reading tier, or
   after the new Misses tier when that tier is the last; with none left, the line is deleted. The day lines come out, as in item 4. Then step 7's items 1 and 2 (step 7.4 when the student asks, FB-157), and the
   reply says what item 4's does: the new rows are in `practice/cram-order.md`, the page's map
   still shows the earlier order, and the republish is offered; then commit as item 5 says.

## Changing the notes or a sheet

This is the one list of the hub's published products and what a change to the notes or a sheet
does to each. Every such change once `05-verify` is done runs it: this stage's own
(step 5, the cram order audit in step 7, the final sheet, a fix or a question on the cram night), a
`09-tutor` patch, a `10-polish` pass, `07-cheatsheet`'s "After shipping", and `11-next-exam`'s "A
source added to this exam" and "A source added unverified". Those flows run it by reference and add
only what is their own: who makes the change, where the baseline is kept, when the commit comes.

Until the last mock is taken, the notes page and the sheets are pages the student reads before an
attempt. So while a mock is untaken, items 1 and 4's leak compare run too, with the keys
of the mocks not yet taken (before any attempt, `practice/*-key.md`). The rest runs on every change.

On the cram night (step 8), a change to the cram order alone (a Misses tier, a lifted hold) is
made in the cram order only, with step 7's items 1 and 2: the notes page is rebuilt and
republished when the student asks (FB-157). The reply that makes the change says the new rows are
in `practice/cram-order.md`, that the page's map still shows the earlier order, and offers the
republish. The key gate's leak reword (step 8.1), a cram order
row reworded so it no longer states an untaken mock's answer, is exempt: the published page
holds that row too, so step 7.4 rebuilds and republishes it then. A notes change that night still
rebuilds the page (item 3), which takes in the cram order as it stands.

The products, each one the hub has:

| Product | Its files | Runs when |
|---|---|---|
| The notes page, its Review view included | `notes/NN-*.md`, `_build/frag/sec<N>.html`, `_build/notes.html` (plain-text notes: `notes/combined.md`) | the notes change, or the cram order's tiers, rows or skip list, which its map renders |
| Each sheet | `cheatsheet/<exam-slug>-mock.html` and `-final.html` (or `.tex`), never a subfolder of `cheatsheet/` | a fact it copies changes, or a line is added |
| The cram order | `practice/cram-order.md`, which `assemble.py` renders into the notes page's map (`06-site` step 4) | a row quotes the changed fact, or its tiers, rows or skip list change |
| The lecture plan | `practice/lecture-plan.md` (PLAN.md's `Study: lectures`, FB-031) | a notes id a row's `Notes:` link names changes or goes, the notes page's URL changes (`06-site` step 6), a depth label a row carries changes, a lecture or its recording enters or leaves scope, a missing recording is replaced (its row leaves `## Skip` and gets its place and minutes, FB-045), or the cram order's `**Lecture plan:**` line changes |
| The watch list | `practice/videos.json`, `practice/videos.html` (PLAN.md's `Watch list: yes`) | a notes id a row links changes or goes, or a How it's tested line a row's tested line comes from (W27) changes |
| The checks | the questions check (FB-191), and the leak compare | the questions check, on a change to the notes or a sheet; the leak compare, on every change while a mock is untaken |

1. **The baseline**, while a mock is untaken: step 4.5's command, run now, on the notes
   (`_build/notes.html`; plain-text notes: `notes/combined.md`) and on each sheet the student
   reads before that attempt. Keep the hit lines.
2. **Make the change** as `05-verify` step 5 says, in every copy of the fact: search `notes/`,
   `_build/frag/`, `cheatsheet/`, `practice/cram-order.md` and, with a lecture plan,
   `practice/lecture-plan.md` for the old phrase, and leave a
   finished exam's whole archive as it is: every `<exam-slug>/` subfolder of `notes/`,
   `_build/frag/`, `_build/extract/`, `_build/solutions/`, `cheatsheet/` and `practice/` is frozen
   (`11-next-exam` step 5, FB-183). A new number or trace comes from the checker (`examples.py`,
   `05-verify` step 2), never by hand. A wrong fact on a sheet is corrected on both sheets. While a
   mock is untaken, the change teaches a method in general or with an example of its own, never a
   mock's instance, and a line the mock prompted goes into the final sheet only (FB-133), logged in
   STATUS as a final-sheet item, with the mock that prompted it (or none), for step 8.3. FB-137
   wants the student to see a draft before a printed sheet changes: with no mock untaken, show it
   before the change is made; before step 8, while they look away, log the change, and step 8.1
   shows it before the reprint; in step 8, show the draft once item 4 passes, before item 5.
3. **Rebuild and recheck** each product item 2 touched:
   - The notes page: each changed section's fragment, in its own markup (`_build/CONVERT.md`), and
     `06-site` step 3's `fidelity.py` compare of it with its notes file, then `06-site` step 5, all
     of it, the changed sections' screenshots seen (in both views when the page has the Review
     view). `assemble.py` holds the Review view to PLAN.md's minutes (the cram block left out):
     over them, the main session untags as `07-cheatsheet`'s "Tag the review" says, lowest-ranked
     first, and rebuilds, before anything else, a redispatch included; once no `.rv` tag is left,
     new minutes on PLAN.md's `Review view:` line, set from `assemble.py`'s minutes line and
     reported, never asked (FB-022), as that section's opening says. `assemble.py` renders the
     map's cram block from `practice/cram-order.md` as item 2 left it, so this one rebuild carries
     a change to the cram order's tiers, rows or skip list too, with or without a notes change, and
     step 7.4 never runs inside this list. Plain-text notes: the touched references checked by eye (`04-write` step 6),
     and `notes/combined.md` rebuilt from the section files when it exists.
   - A sheet: an HTML sheet through `07-cheatsheet` step 5, its audit limited to the change, then
     its step 4; near a full side, new wording is no longer than what it replaces (FB-137). A LaTeX
     sheet changes in its `.tex` only and is read as its source in item 4; the student compiles it
     (item 5).
   - The cram order, once it exists, after the notes page's rebuild (its ids come from it): step
     7's item 1, and while a mock is untaken its item 2. A change to a mock line alone rebuilds no
     page: the map holds none.
   - The lecture plan, once it exists, after the notes page's rebuild: the rows' `Notes:` links
     and depth labels fixed in `practice/lecture-plan.md`, and, as step 7 writes a row, a lecture
     that entered scope or whose missing recording was replaced given its row, place and minutes
     (its `## Skip` line goes), and one that left scope moved to `## Skip` with why, its minutes
     out of its day's total. New totals go on the cram order's `**Lecture plan:**` line too, and a
     new Day 1 date in STATUS's next-step line when it names one. Then
     step 7's `lecture_check.py` run (`--notes _build/notes.html`, or `--plain`), which exits 0,
     and for a row added or moved its item 3's audit, on that row.
   - The watch list, once it exists, after the notes page's rebuild: the rows' ids and tested
     lines fixed in `practice/videos.json`, then "Watch list" item 6 (`videos.py` exits 0, the
     page's checks, and its leak check while a mock is untaken).
4. **The checks.** When the notes or a sheet changed, `05-verify` step 5's questions check
   prints QUESTIONS OK (FB-191): `python3 -I <skill>/scripts/mock_leak.py --hub .`, run from
   `<root>` by the main session; it reads every page directly in `notes/` and the sheets directly in
   `cheatsheet/` (a LaTeX sheet as its `.tex`; a finished exam's frozen archive isn't read), and builds its file list from MANIFEST.md's attempt marks
   (`extract_check.py --leak-files` prints it, for when a hit needs explaining) and prints
   `QUESTIONS OK: no unattempted set` when there is none. An exit 2 checked nothing: fix what
   it names as `05-verify` step 5 says and rerun (MANIFEST.md; a file it reads that isn't UTF-8,
   named in the message: an extract or solutions file rewritten as UTF-8, a page, a sheet
   or a course page's `.html` source in `sources/` saved again as UTF-8; `no page found`, with
   no notes and no sheet yet; or an unattempted set,
   or an answers file that solves one, with nothing extracted: extract it, after fixing its Key
   cell as `templates/MANIFEST.md.tmpl`'s legend says when the message names that cell as empty
   or unread).
   A hit is reworded with fresh numbers and setup (S7) and repeats from item 2. While a mock is untaken, also
   the leak compare: run item 1 again and compare the hit lines with the baseline's (count them,
   since every hit on the notes reads "(the page)" and a second copy of an answer adds one). A new
   hit on a number, order or table answer is a leak: reword the change and repeat from item 2.
   Judge and log any other new hit as step 4.5 does. During the build (steps 2 to 7.5), commit a
   change only once this item passes, and a session that must end first finishes it: a `09-tutor`
   tab running meanwhile reads the notes and the sheets as committed (its step 1).
5. **Republish** what changed and is published, once this item 4 passes: the notes page as
   `06-site` step 6 says (its live read first when this session didn't build the page), the
   mock sheet as `07-cheatsheet` step 6 publishes it, and the watch list as "Watch list" item 7
   says. Bump each one's version on its STATUS
   line (`v2` after its URL at the first republish, then `v3` and on) and tell the student. The
   final sheet isn't published. Then what the student must redo, each logged in STATUS until they
   say it is done: a printed sheet that changed (the final sheet included) is printed again; a
   changed LaTeX sheet is compiled by the student, and its PDF passes `check_pdf.py --no-layout`
   as step 8.1 checks one; with plain-text notes, the changed sections are pasted again. While a
   mock is untaken, a changed mock sheet is logged in STATUS, and the cram order's next mock line
   says to print it again, or with the LaTeX engine to compile it and bring the PDF to the session
   first (step 7 writes it so when the cram order comes later); then step 7's items 1 and 2 once
   the cram order exists.

Log each change in STATUS by its part and what changed, never a value.

## Done when

With `Mocks: none`, the mock items below are skipped: the cram order holds its short plan and,
unless PLAN.md's `Timed practice:` line is `none` or every set it lists is attempted, one timed
practice line (the first set the line lists whose MANIFEST.md row isn't `attempted`: the staff
practice papers first, then the sets the student hasn't attempted; after the
last reading tier), whose set and place the main session checks itself; the order passes
`cram_check.py`, the notes page holds it, with PLAN.md's `Study: lectures` the lecture plan
passes `lecture_check.py`, the cram order's `**Lecture plan:**` line included (FB-031), and it is committed and handed off as step 7.5 says; on the cram night, a timed practice attempt is
recorded as step 8.6 says. Otherwise, each mock's instances are compared across the mocks and with the notes'
worked examples (step
3.4); each mock's `mock_key.py` line says KEY OK (with no checker, every key value cited too); the
cold solver's disagreements are settled and logged, and a changed notes page or mock sheet is
republished; `mockpage.py`, `mock_leak.py`,
`linkcheck.py --html` and `verify_page.mjs --views` pass, and you looked at the screenshots; the
page is published privately and its URL is in STATUS; `cram_check.py` prints CRAM OK; with
PLAN.md's `Study: lectures`, the lecture plan passes `lecture_check.py`, the cram order's
`**Lecture plan:**` line included (FB-031), and is committed with the cram order; `mock_leak.py`
prints LEAK OK on the cram order and STATUS, and on the notes and the mock sheet (each that
exists) every hit is judged and logged (step 4.5); each key but the last one's prints
LEAK OK with `--no-markers` against the keys taken after it; the audit's findings are applied; the
mocks, keys, `practice/mock-values-key.md`, `_build/mock-plan.md`, `_build/verify/mock_key.py`, the
mock pages and the cram order are committed, handed off, STATUS's next-step line starts `08 step 8,
the cram night` and it records `Stage 08 built: <exam-slug>, <date>`, the notes page's exam-day map
holds the cram order and renders open (step 7.4; plain-text notes: no page), and step 7.5's last
line asks for `/clear`. With PLAN.md's `Watch list: yes`, also: `videos.py` exits 0, the page's
checks pass (W30 to W32), it is published privately and its URL is in STATUS. Then, on the cram
night: STATUS LEAK OK against the untaken mocks' keys
after each write; before each attempt the changed mock sheet shown and reprinted (with LaTeX, its
PDF checked first); after it, the attempt and its misses in STATUS, the final sheet (changed as
"Changing the notes or a sheet" says while a mock is untaken), the cram order updated with CRAM OK
(and LEAK OK while a mock is untaken), and a commit and handoff.
