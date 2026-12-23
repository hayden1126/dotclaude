# 00 Intake

Baseline as of 2026-12-22; changes only via `12-retro`.

Intake turns "prepare me for this exam" into an approved `PLAN.md` and a hub that a fresh session
can execute without asking anything. It is the only stage that talks to the student before the
build, so it asks everything at once (FB-020) and asks nothing that is already on disk (FB-022).

## Step 1: Pick the entry case and the root

Judge by the files in the session's own directory, never by a `CLAUDE.md` loaded from a parent
directory. The first row that matches wins.

| Case | How to tell | Then |
|---|---|---|
| Resume | `PLAN.md` for this exam reads `Approved: <date>` | Not intake: go to SKILL.md "Where you are". |
| Next exam in progress | `PLAN.md` reads `Approved: not yet` and its Decisions open with a `Reopened from` line | Not intake: go to `workflows/11-next-exam.md`, step 2 (its log says where it stopped). |
| Intake in progress | `PLAN.md` for this exam reads `Approved: not yet` | Reread the drafts and the hub's files, then continue at step 5. |
| Next exam | `MANIFEST.md` and an approved `PLAN.md` exist for an earlier exam | Not intake: go to `workflows/11-next-exam.md`. |
| Own-conventions root | the directory is `<hub>/exam-prep/`, made by the bullet below | `<root>` is this directory. Continue at step 2. |
| Own conventions, set up | the directory has a `CLAUDE.md` exam-prep didn't write, and `exam-prep/PLAN.md` exists | The work belongs to `exam-prep/`: open a session there with the student's request as its prompt (`hq-open --sub exam-prep <name> "<request>"`, with the sandbox off, L78, or by hand), and stop here. |
| Own conventions | the directory has a `CLAUDE.md` exam-prep didn't write (it lacks the line "An exam-prep hub") | `<root>` will be `<hub>/exam-prep/`, a repo of its own: the bullet below. |
| New course | anything else: no hub yet, an empty one, or one made ahead with staged sources and a STATUS.md | `<root>` is the hub. |

**Intake runs in a session rooted in `<root>`.** The Ed pull writes under the session's working
directory, and a sandboxed session commits only to a repo inside its own root. So before step 2:

- **Every case:** `<root>` must be a git repo of its own (`git init` there when
  `git -C <root> rev-parse --show-toplevel` doesn't print `<root>`), and its `.gitignore` gets
  these lines before any source lands, keeping any lines already there: `sources/`,
  `_build/pages/`, `_build/text/`, `_build/slices/`, `_build/media/`, `_build/img/`,
  `_build/shots/`, `node_modules/`, `_build/package*.json`, `_build/videos/`, `__pycache__/`
  (FB-011).
- **New course, no hub yet.** Name it a short subject word plus the course number, all lower case
  (`widgets1001`). With the hq skill: `hq-new <name> code --git` (one bare command), fill its
  `REGISTRY.md` summary as the hq skill says, then
  `hq-open <name> "Load the exam-prep skill and run 00-intake for: <the student's request>"`,
  with the sandbox off (L78, as step 8 says). Without it: make the directory and ask the student to start a session there with that prompt.
  Then stop: intake goes on in the new session.
- **Own conventions.** From the session the student is in (rooted at the hub), make
  `<hub>/exam-prep/` with its repo and `.gitignore` as above, and add the line `exam-prep/` to the
  hub's `.git/info/exclude` when the hub is a git repo (local and untracked, so the hub's own
  files are left as they are). Then open the intake session there:
  `hq-open --sub exam-prep <name> "Load the exam-prep skill and run 00-intake for: <the student's
  request>"`, with the sandbox off (L78). Without hq, or with an hq-open that refuses `--sub`, ask the student to run
  `cd <hub>/exam-prep && claude` and paste that prompt. Then stop: intake goes on in the new
  session. There, Claude Code still loads the hub's `CLAUDE.md` from the directory above: it
  governs, and wins any conflict, except notation the staff's own sheets use, which wins (FB-089;
  `03-backbone` step 4 lists each notation with its staff source). Never edit the hub's files or its workflow; read its sources in
  place (MANIFEST rows give paths relative to `<root>`, such as `../sources/...`). If the hub
  tracks its own course material in git, tell the student once and leave it.

## Step 2: Read what is already on disk

Every question this answers is one the student isn't asked.

1. **The hub's own files**: `STATUS.md`, `CLAUDE.md` and any notes (in the own-conventions case,
   the hub's, one directory up). A made-ahead hub's STATUS often holds the exam rules, the scope,
   dates and what to keep from whom. These pre-fill answers and are kept: intake adds to a
   made-ahead hub's STATUS and never overwrites it, and never edits an own-conventions hub's files
   at all.
2. **Sources, by name.** List the files the student named or staged. Never glob a downloads folder:
   it holds unrelated secrets (FB-042). Note each file's type and page count (`pdfinfo` for a PDF).
   A `.pptx` with no reader on the machine (`command -v soffice` prints nothing) can't be
   converted by the build (`01-ingest`'s PowerPoint row): step 3 asks for it with question 3.
3. **The exam-details file** (an instructor's exam announcement, a syllabus), if one exists. Quote
   its rules: they are the strongest source after a staff post.
4. **Ed Discussion**, if the course uses it. Run the Ed pull now (`workflows/01-ingest.md`, "Ed
   Discussion") so `sources/ed/ed-digest.md` exists before the questions. Only staff-authored text
   and endorsed answers or comments can pre-fill an answer. A student's opening post, endorsed or
   not, is a signal, shown as "a student asked X; no staff answer". When two staff posts conflict,
   the later one wins and both are shown.
5. **The profile**, `~/scratch/exam-prep/profile.md` (below). Don't ask what it holds.

Record course logistics as you find them: grade weights, the number of homeworks and exams, the
late policy, the exam dates and the instructor's exam-format statement. A fact you can't find is
written "not recorded", never guessed (FB-025).

## Step 3: Ask once

Ask everything in one round, before the plan: at most three question dialogs back to back, each
of at most four questions (a dialog holds no more), plus one more only for files that arrive while
you wait. Nothing is asked after approval (FB-020). Each
question below is asked only when step 2 left it open. A pre-filled answer still goes to the
student to confirm: put the quote, its date and its source (Ed thread number, file and line) in the
question text, and list the option it supports first.

| # | Ask | Options | Why |
|---|---|---|---|
| 1 | **Scope authority.** Does the graded work (homework, a practice exam, a review sheet) mirror the exam, and which of it? | Mirrors it, naming which (a practice exam, the review sheet, every homework): scope follows it, mocks clone its questions with fresh numbers. / Doesn't: cover the full scope, mock shapes go beyond the review. / Unsure, or no answer: treat as doesn't. | Settles everything after it (FB-021). |
| 2 | **Which files belong to this exam?** Show the proposed split by file name: this exam, reserved for a later exam, out. Ask for the exact last in-scope slide and whether its number is the PDF page or the printed slide number. Ask which files hold answers (official solutions, a past exam's key) and which question sets the student has already attempted in full: each such set's own MANIFEST.md row records it in its Answers cell, `yes, attempted YYYY-MM-DD` for a past exam holding its own key, else `no, attempted YYYY-MM-DD`, while a separate answers file's row stays `yes`, since it may solve several sets. | The proposed split (first). / Other: the student corrects it. | Later material is copied raw and never opened (FB-023); slide and page numbers differ (FB-024, L04). |
| 3 | **Missing sources.** Only when a source type the exam covers (homework, solutions, recitations, the last lectures) isn't on disk, or a `.pptx` step 2 lists has no reader on the machine: the student exports it to PDF with their own PowerPoint (File, Export, PDF) before the build, the PDF staged beside it. With lecture-first (question 8, `Study: lectures`), the in-scope lectures' recordings or their caption files (`.vtt`, `.srt`) when they aren't on disk: the lecture plan's spans come from their transcripts (`01-ingest`). That clause waits for question 8's answer: question 8 goes in the first dialog, or the clause in a dialog after that answer, never beside an open question 8 (as `11-next-exam` asks its question 10 after question 2). | I'll add them now. / They arrive during the build. / Proceed without. / Not examined. | "Add them now": stop, wait for the file, re-list, and ask question 2 for it (FB-029). "During the build": a `pending` MANIFEST row that records its planned scope now, last in-scope slide included, since nothing is asked after approval. |
| 4 | **Exam rules** not found on disk: date and time, length, room (where it is split, the student's by last name), what to bring and what is banned, cheat sheet allowed (its size only when it is, and whether it carries a name and id), calculator, open or closed book, question types. | Pre-filled from the details file or Ed, else open. | Fixes the deliverables (FB-026, FB-158). |
| 5 | **Cheat-sheet preferences, or the Review view.** No sheet allowed: offer the notes page's Review view instead, a toggle that shows the notes' Must-know lists, every subsection's concise box and their tagged worked examples and pitfalls (`07-cheatsheet`, "Tag the review", FB-143), and, on a yes, how many minutes of reading it may take (the lists and boxes, untagged, count first), asked here, and changed only when nothing is left to untag (`07-cheatsheet`'s "Tag the review" opening); none of the sheet questions below is asked. Only when a sheet is allowed and the profile lacks them: font floor in points, color or grayscale print, engine (HTML the session builds and Chromium prints, or LaTeX the student writes and the session checks), and their full name in each form they write it (given and family name in either order, with initials) and their student id, which the sheet check keeps off the sheet (FB-132); a lone name part only when it isn't an ordinary word. | Default: a 6 pt floor, colors that still read in grayscale, HTML printed by Chromium. Save the answers to the profile; the name and id go there only, never in PLAN.md, and only as the student gave them. No sheet: the Review view (first), with its minutes; or none. PLAN.md's `Review view:` line records the answer: `<N> minutes of reading`, `none: a sheet is allowed` or `none: the student declined it`. | Asked once per student, not per exam (FB-131); the Review view per exam, its minutes asked at intake, and changed only when nothing is left to untag (FB-143). |
| 6 | **Watch list.** Build a page of explainer videos per idea of the course, best first, with a notes row where no video is good (`08-practice`, "Watch list", FB-194)? Ask for any video links the student already uses: they are ranked with the rest. | Yes, listed first when the course has its lectures on video or its topics are well covered online. / No, listed first otherwise. The student decides. PLAN.md's `Watch list:` line records the answer: `yes`, `yes, with the student's links: <URL>, ...` or `no`. | It costs a wave of searching agents in stage 08, so the student decides it with the rest, up front (FB-020). |
| 7 | **Reading time.** How many hours will the student spend reading the notes before the exam? | A number of hours, recorded as minutes. / Don't know, or no answer: the caps alone (default). PLAN.md's `Notes:` line records the answer: `<N> minutes of reading`, or `none: caps only`. | Each subsection's word cap holds whatever the answer (STYLE S35); a tight budget lowers each section's word ceiling below its caps (`03-backbone` step 2). The notes stay short in words even with more time. |
| 8 | **Study mode.** How does the student learn this course: from the lecture recordings, or from the slides or notes? When the course has recordings, are they easy to follow (a clear speaker, clean audio, a good pace)? When they are and the student watches them, at what speed? | Notes-first (default): the build as planned, the notes the place to study. / Lecture-first, when the recordings are easy to follow and the student watches them: the notes are the reference, and `08-practice` step 7 writes a lecture plan beside the cram order (each in-scope lecture with its date, unit, the span worth watching and its minutes at the student's speed, split over the days left, with each concept's depth and what the exam provides beside the lecture that teaches it). PLAN.md's `Study:` line records the answer: `notes` or `lectures`, the speed with its source. | How the student learns decides where the study time goes (FB-031). |
| 9 | **A pilot.** Only when the plan uses a format the student hasn't seen (a new layout, a product the skill doesn't ship, or the notes' own form, STYLE S34, while the profile has no `Notes form (S34)` line): build and publish one unit first, then stop for their comments before the other units are written (`06-site`'s "A pilot")? Name the unit and its time, measured or `unmeasured`. | For the notes' form: a pilot of the first section, then a stop for comments (listed first). / No pilot: the build runs as planned. For any other format, no pilot is listed first. The student decides; declining the notes' form's pilot adds the profile's `Notes form (S34)` line, so it isn't offered again. PLAN.md's `Pilot:` line records the answer: `<unit>, then a stop for comments` or `none`. With no new format, the question isn't asked and the line reads `none` (default). | Nothing is asked after approval, so a stop for comments is offered here or never (FB-127). |
| 10 | **What the student already knows.** Which of the languages and notations the course uses do they read easily (name each one the sources use), and which related courses have they taken? | Each language, as a yes or no. / Courses: open. PLAN.md's `Knows:` line records the answer: `<languages read easily>; courses: <names>`, or `not asked`. | The notes and the tutor compare a new idea to what the student knows, and give an unfamiliar language a one-screen primer first (FB-032). |

If the student narrows scope ("only topic X, go deep"), check the narrowed scope against the
sources before committing to it, and say what the check found (FB-021).

**Not questions.** These take the default, and the plan shows each one marked "(default)" so the
student can change it while reviewing:

- Deliverables: topic notes in markdown as the source, one notes page published as a private
  artifact, a cheat sheet when the rules allow one (two sheets once a mock exists, FB-133; with
  none allowed, the Review view question 5 offers, with its minutes of reading on PLAN.md's
  `Review view:` line), and a cram order offered the night before (FB-157), which gives the timed
  practice one line after the last reading tier.
- Timed practice: the staff's practice papers and the question sets the student hasn't
  attempted, named by doc id on PLAN.md's `Timed practice:` line, the staff papers first, then the
  unattempted sets, each group the most exam-like first. The cram order's one line takes the first
  set the line lists whose MANIFEST.md row isn't `attempted` (none left, no line). With neither (no
  staff papers, every set attempted), `none: <why>`, and the cram order has no timed practice
  line.
- Mocks: none. A generated mock exam is built only when the student asks for one (FB-198):
  PLAN.md's `Mocks:` line reads `none: built on request`, or the slugs the student asks for (each
  mock then has its key in a separate file and a three-view mock page, FB-153).
- Depth weighted by how the exam tests: procedures get depth, definitions stay brief (FB-064).
- Figures, diagram first (STYLE S11): a drawn figure where prose can't carry a mechanism, and a
  step-through fed by the checker for every trace of a drilled procedure.
- The reader may have skipped the lectures: assume no prior exposure (FB-030).
- Ship priority if time runs short: notes page, then cheat sheet, then any mock the `Mocks:` line
  names (FB-004), then the watch list when question 6 asked for one.
- Publishing: private artifacts only. A deploy to the student's own site waits for an explicit go
  after review (FB-114).
- Walk-throughs, quizzes, topics taught and questions (`09-tutor`) run on request, during the build too, within
  its limits while STATUS's `Build running` line stands (notes fixes wait for the build's end);
  polish passes (`10-polish`) after the build.

## Step 4: Draft the hub files

Draft all three in `<root>` before showing anything, so the student approves the scope along with
the plan:

- **`MANIFEST.md`** from `<skill>/templates/MANIFEST.md.tmpl`: one row per source file with its
  scope (`in`, a page range ending at the last in-scope slide, `reserved`, `out`, `pending`) and
  whether it holds answers (its Answers cell; its Key cell stays empty until `01-ingest` step 3
  fills it after looking at the file). These rows are the one statement of scope: CLAUDE.md and
  PLAN.md point to them and never restate them (FB-024). `01-ingest` fills the page counts from disk. A staff
  statement that cuts a topic inside an `in` range goes under its Topic cuts.
- **`CLAUDE.md`** from `<skill>/templates/hub-CLAUDE.md.tmpl`: the exam facts, the instructor's
  exam-format statement quoted with its source (the only basis for any claim about what the exam
  will ask, FB-012), the logistics, and the repo rules. A quote that also states scope stays
  verbatim, as evidence: MANIFEST's rows remain the one statement of scope. In the own-conventions
  case it sits in `<root>`, under the hub's own `CLAUDE.md`. Its Tools line records the Playwright
  package directory the browser checks need (`06-site` step 5.3, L22), found once now so no later
  session hunts for it: `EXAM_PREP_PLAYWRIGHT` when the environment sets it, else
  `<npm root -g>/playwright` when `ls` finds its `package.json` there; with neither, the line reads
  "leave EXAM_PREP_PLAYWRIGHT unset: `_build/node_modules/` holds Playwright", and `06-site`
  installs it there.
- **`PLAN.md`** from `<skill>/templates/PLAN.md.tmpl`, still reading `Approved: not yet`. Every
  answer goes in its Decisions block with its source: the student, an Ed thread number, the details
  file, or (default), except question 5's name and id, which only the profile holds, and the
  `Review view:` and `Notes:` lines, which scripts read as written, so they end at their value.
  Its `Study:` line is question 8's answer (FB-031), its `Pilot:` line question 9's, or
  `none` when it wasn't asked (FB-127), and its `Knows:` line question 10's (FB-032). Its Checker line needs the question documents' text: read them
  (`pdftotext`) to decide what is computable.

If plan mode is in use, its file is not durable: the hub's `PLAN.md` is the copy that counts.

## Step 5: Audit the plan

Check that the plan names, for each item, the written rule that governs it (FB-028). Written rules
beat "reuse the look":

- visual design: the hub's `_build/CHASSIS.md`;
- pedagogy and wording: the hub's `_build/STYLE.md`;
- structure and enumeration: STYLE's numbering rules and the backbone;
- cross-references: the id registry, fixed in the backbone before any writer starts (FB-060);
- the mock page's three views and the tags they need, when the `Mocks:` line names a mock (FB-153);
- the checker: what is computable in this course, or a statement that nothing is (`05-verify`).

The hub copies come from this skill's current templates, never from an older hub (FB-010).

## Step 6: Show it and refine

Show the plan, the MANIFEST scope rows and the drafted CLAUDE.md's exam facts, the exam-format
quote included. Expect several rounds: fold each refinement into the files before showing them
again (FB-027).

## Step 7: Finish the setup, then record the approval

On the student's approval:

1. **`<root>/STATUS.md`.** If a made-ahead hub has one, keep everything in it and set its next
   step to stage 01. Otherwise (a new hub, or the own-conventions case, whose own STATUS stays
   untouched) start it from `~/.claude/templates/STATUS.md` when that exists, else with the
   headings the handoff skill uses.
2. **Hub copies** of the skill's current templates into `_build/`:
   `<skill>/templates/STYLE.md`, `<skill>/templates/CHASSIS.md`, `<skill>/templates/CONVERT.md`
   and `<skill>/templates/MOCK.md`.
   `11-next-exam` reconciles these copies against the skill later; hubs never fork them.
3. **The approval line, last.** Replace `Approved: not yet` in `PLAN.md` with
   `Approved: <YYYY-MM-DD> by the student`, and delete the comment under it. Written last, it
   also means the setup is complete: a session that finds it can trust the hub files exist
   (FB-001).
4. **Commit locally**, staging files by name. No remote (FB-011).

## Step 8: Launch the build in its own session

Planning and execution stay in separate sessions. Everything durable is on disk before the planner
stops (FB-007). The launch prompt, with the brackets filled:

```text
Read CLAUDE.md, PLAN.md and STATUS.md, then load the exam-prep skill. The student approved
PLAN.md and every decision in it is final: execute it end to end, stage 01 through [last stage],
without asking anything. Log judgment calls in STATUS.md instead of asking. If a stage's outputs
already exist on disk, resume from the first unfinished stage instead of redoing finished work.
First add the STATUS line `Build running: <date>` (SKILL.md hard rule 1, which says when it comes
out). The exam is [date and time]; if time runs short, ship in PLAN.md's priority order. Leave
reserved material unopened. End each stage with STATUS current, a local commit and
handoff-check, and the session with the handoff skill. Never push.
```

With the hq skill, one bare command: `hq-open <name> "<prompt>"`, or in the own-conventions case
`hq-open --sub exam-prep <name> "<prompt>"` (options go before the name), run with the sandbox
off on the first try: its tmux launcher reaches a socket the Bash sandbox blocks (L78). Without
it: give the student the prompt in a code block and ask them to start a fresh session in `<root>`
with it (or `/clear`, then paste it).

With a pilot on PLAN.md's `Pilot:` line (question 9, `06-site`'s "A pilot", FB-127), say in the same message
what the pilot covers and its time, measured or `unmeasured`. While STATUS holds no `Pilot: <unit>
done` line, add that the build stops for their comments once the pilot is published; on the
relaunch (that line in STATUS), say instead that the remaining units build and publish without
stopping.

Then tell the student, before they leave the build to run: when STATUS's next-step line starts
`08 step 8, the cram night`, go to the build window, type `/clear` and then "start the cram
night", before reading anything else on screen. With PLAN.md's `Study: lectures`, that line also
names the lecture plan's path and its Day 1 date (`08-practice` step 7.5): start watching on that
day, which may come before the cram night. When the line gives the cram order a Day 1 date (more than
one day left, FB-201), do both on that day instead of the night before. When PLAN.md's `Mocks:` line names a mock, tell
them too: once the build reaches stage 08 (the mock exams), don't look at its window, since it
writes the mocks' answer keys; follow its progress in `STATUS.md` instead, whose next-step line
then says so.

To open a file or folder for them (STATUS.md, a printed sheet's PDF), on WSL run
`explorer.exe "$(wslpath -w <path>)"` with the sandbox off, since it starts a Windows program;
it exits 1 even when the window opens, so that status is no failure (L76).

## The profile

`~/scratch/exam-prep/profile.md` holds what holds across courses. Intake reads it and writes any new
answer back, with the Write tool (the Bash sandbox can't write outside the hub):

```markdown
# exam-prep profile
- Cheat-sheet font floor: <pt>
- Print: <color or grayscale>
- Sheet engine: <HTML built by the session, or LaTeX the student writes>
- Name and id on sheets: never printed; a write-in box (FB-132)
- Never print: <each form of the name, the id: one `check_pdf.py --forbid` each>
- Notes form (S34): <seen, or pilot declined> <YYYY-MM-DD>
```

## Common mistakes

| Mistake | Instead |
|---|---|
| Asking what the details file, the hub's STATUS or a staff post already says | Read them first; confirm the pre-fill with its quote |
| Asking a question whose answer is always the default | State the default in the plan |
| Continuing after "I'll add them now" | Wait for the file, re-list, and ask question 2 for it |
| Taking a student's Ed post as scope | Only staff-authored text and endorsed answers set scope |
| Restating scope in CLAUDE.md or PLAN.md | MANIFEST rows hold it; the others point to them |
| Writing `Approved:` with a date before the setup is done | It is the last thing intake writes |
| Overwriting a made-ahead hub's STATUS.md | Keep it and add to it |
| Running the own-conventions case from the hub root | Its session is rooted in `<hub>/exam-prep/` |
| Executing the plan in the session that wrote it | Launch a fresh session in `<root>` |
