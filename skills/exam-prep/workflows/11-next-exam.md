# 11 Next exam

Baseline as of 2026-12-22; changes only via `12-retro`.

The next exam of a course whose hub this skill built. The hub is reused, never forked: the
finished exam's mocks, keys and sheets are archived, the hub's copies of the skill's templates are
replaced by the current ones (hard rule 12), MANIFEST.md is rewritten for the new exam, and a
build adds the new exam's sections, on the one notes page or on a page of their own (FB-183).
Like intake, it asks everything up front, in the session the student is in, then launches the
build in a session of its own.

A hub this skill didn't build (no `MANIFEST.md` at `<root>`, or a `CLAUDE.md` without the line "An
exam-prep hub") is out of reach: it needs a one-time migration to the skill's layout first, which
this stage doesn't do. Say what it lacks, and stop.

A new source for the exam being prepared, rather than a new exam, is "A source added to this exam"
below; a skip asked for its extract, backbone or reviews, "A source added unverified".

## Step 1: Check the inputs

A reopen already under way (step 2, "A resume") goes straight to its log.

- `<root>` holds the skill's layout (above) and `PLAN.md` reads `Approved: <date>` for the
  finished exam.
- No other session works in the hub (ask the student): this stage moves files a tutor tab or a
  build reads.
- STATUS has no `Build running` line. With one, ask the student whether a build or a pass is still
  under way: beside a `Polish: <pass>, started` line, `10-polish`'s "A pass that stops" first;
  beside a `Source added: <doc>, started` line, this stage's "A source added to this exam", "A
  stop", first; beside an `Unverified add: <doc>, started` line, "A source added unverified", "A
  stop", first; otherwise, on their word that it won't resume, remove the line (hard rule 1) and log
  it.
- The tree is clean. Survey it with `git status` and `git diff --stat` only, as `08-practice`'s
  opening says (`practice/tutor/` holds values of parts the student may not have attempted). A
  change left uncommitted belongs to the session that made it, and may be unchecked: tell the
  student, and wait until it is committed or put back.
- `_build/logs/tutor.md` has no open patch and nothing under `## Pending patches`: dispatch each
  line (`09-tutor` step 1's Patches bullet) or strike it through on the student's word. Lines
  under `## Waiting checks` carry over.
- The finished exam is over: its date in CLAUDE.md has passed, or the student says it is done.
  Before then, a request for the next exam waits, and the cram night (`08-practice` step 8) goes
  on.
- Known errors in the finished exam's notes (a list the student brings, a review's open items)
  are fixed first, as a `10-polish` `edit` pass: the new sections would copy them (FB-106). Then
  come back here. When a finished exam's mock is still untaken (STATUS records no attempt of it),
  that pass would run inside the untaken mocks' fence for an exam that is over: it runs instead
  as step 5.3, once the archive and the reconcile are committed, before STATUS resets, with no
  fence and no page rebuild, as that item says.

## Step 2: Tag the hub and open the log

**A resume.** A reopen is under way when STATUS's next-step line starts `11 step` (set below, and
again at step 5.4, each naming the log), or when PLAN.md reads `Approved: not yet` and its Decisions
open with a `Reopened from ... (tag exam/<old-slug>)` line, whose tag gives the log's name. An
approved PLAN.md with that line, while the next-step line doesn't start `11 step`, is a finished
reopen (the exam before it), never one under way. Read the log, and go on at the first step it
doesn't show done. Never work the old slug out again: step 4 rewrites PLAN.md and step 5.4 takes out
STATUS's lines, so the rule below would then give the new exam's.

**A first run.** The finished exam's slug is the one in STATUS's `Stage 08 built: <exam-slug>`
line, else in PLAN.md's Deliverables row 4, else the exam's name in lower case without spaces
(`midterm1`). A tag `exam/<old-slug>` that exists already is this reopen's own when it points at
HEAD and no log exists yet (a stop between the tag and the log's commit): keep it. Otherwise the
slug was used twice: ask the student for another. Tag the hub, `git tag exam/<old-slug>`: the tag
keeps the finished exam's PLAN, MANIFEST, STATUS, CLAUDE.md and page source as they were.

Start the log, `_build/logs/reopen-<old-slug>.md`: the student's ask in their words, the tag, and
`git rev-parse HEAD`. It marks each step's end as it finishes (`step 3 done`), and each of step
5's items, so a resume knows where this stopped. Set STATUS's next-step line to `11 step 2,
reopening for <exam>: the log says where it stopped (_build/logs/reopen-<old-slug>.md)`, in place
of the finished exam's (the cram night's is over), so a fresh session lands here (SKILL.md's
routing). Commit both.

## Step 3: Read, then ask once

Read what is on disk first, as `00-intake` step 2 does: the hub's STATUS and CLAUDE.md, new
sources the student names or stages (by name, never a downloads glob, FB-042), the exam-details
file, the Ed pull run again (`workflows/01-ingest.md`, "Ed Discussion": its cursor makes it an
update), and the profile. Then MANIFEST.md's rows: each `reserved: <this exam>` row is this exam's
(FB-023), and every other row may or may not be: the finished exam's, and a row that went `out`
at an earlier reopen (a final may cover all of them).

Ask in one round, as `00-intake` step 3 says (at most three question dialogs of at most four
questions each; a pre-filled answer shown with its quote, date and source; options in the
message, hard rule 11), only its per-exam questions, each only when the reading left it open:

1. Scope authority, for this exam (`00-intake` question 1). Before asking which graded work
   mirrors the exam, list the graded work on disk in the question itself: each homework, quiz,
   practice exam and past exam MANIFEST.md holds, by the name the student would use (its title,
   and its term for a past exam) and whether its answers are on disk, never by doc id (FB-192), so
   the student picks from what the hub has.
2. Which files belong to this exam (question 2), the proposed split covering the `reserved` rows
   for this exam, any new files, rows still reserved for a later exam, and every row that is
   `out` or was `in` for the finished exam: on this exam, or not. That answer makes the exam
   cumulative or not: a row counts toward it only when this exam's range covers pages or slides
   the finished exam or any earlier one used, an archived exam's included (its ranges are in `git
   show exam/<slug>:MANIFEST.md`). A deck split across exams, `in` for its later range only, doesn't make
   the exam cumulative. For a row this exam covers only in part, ask for its first and its last
   in-scope slide, each as the PDF page or the printed slide number (FB-024: a deck split
   across exams starts partway). Ask too which question sets the student has attempted in full
   since: each such set's own Answers cell becomes `yes, attempted YYYY-MM-DD` for a past exam
   holding its own key, else `no, attempted YYYY-MM-DD`; a separate answers file's row stays
   `yes`, since it may solve several sets.
3. Missing sources (question 3). A file list exported from the course site may be one page of each
   folder: ask for them all (`01-ingest` step 1) before question 2's split. Its recordings clause waits for question 9's answer (this
   exam's study mode): question 9 goes in the first dialog, or the clause in a dialog after that
   answer, never beside an open question 9, as question 10 waits for question 2.
4. This exam's rules (question 4): date and time, length, room (where it is split, the student's
   by last name), what to bring and what is banned, sheet, calculator, book, question types: the
   cram order's exam-morning card reads them (FB-158).
5. The Review view, the one part of question 5 asked per exam, only when this exam allows no sheet
   (question 4): offer the notes page's Review view and, on a yes, its minutes of reading
   (`00-intake` question 5, FB-143), for PLAN.md's `Review view:` line. A reopen asks it even when the finished exam had one, and even
   when the reading settled the rest.
6. The finished exam as graded (FB-182): ask for the student's marked paper (a scan, a photo, the
   course's PDF of it), asked at every reopen, even when the reading settled the rest. Without
   it the build goes on, and PLAN.md's Decisions log `graded <old exam>: not given`.
7. The watch list, for this exam (`00-intake` question 6, FB-194), with any video links the
   student already uses, for PLAN.md's `Watch list:` line. A reopen asks it even when the finished
   exam had one.
8. Reading time, for this exam (`00-intake` question 7): the hours the student will spend reading
   the notes before this exam, for PLAN.md's `Notes:` line. A reopen asks it even when the
   finished exam had an answer.
9. Study mode, for this exam (`00-intake` question 8, FB-031): lecture-first or notes-first, and
   the speed for lecture-first, for PLAN.md's `Study:` line. Ask it with how the student studied
   the finished exam (the lectures, the notes page, the sheet, the practice papers), since that
   answer shows which mode works; it is asked at every reopen, even when the reading settled the
   rest. The graded paper stays question 6's (FB-182).
10. The page (FB-183), asked only when this exam isn't cumulative (question 2), so it waits for
   question 2's answer: it goes in a dialog after that answer, never beside question 2. When a
   later answer to question 2 (a correction, or a refine at `00-intake` step 6) changes whether
   the exam is cumulative, it is asked again, or dropped when the exam has become cumulative. The new exam's
   notes on a page of their own, numbering continued from the finished exam's last section, or on
   the one page, the old material under `Not on <exam>` banners. Default: a page of their own. A
   cumulative exam always extends the one page (FB-121, FB-180), and the question isn't asked; an
   exam archived when a later one got its own page is put back first (step 5's "Restore the
   archive"). On its own page the finished exam's sections move to `<old-slug>/` subfolders and the backbone
   keeps only the new exam's (step 5 item 4); the new page is a new artifact, and the finished exam's page keeps its URL and the
   content its tag holds, never republished over.
11. A pilot, for this exam (`00-intake` question 9, FB-127), only when this exam's plan uses a
   format the student hasn't seen, as that question lists them (the notes' form, STYLE S34, among
   them): one unit built and published first, then a stop for their comments. The unit is one of this
   exam's new sections. The student decides, for PLAN.md's
   `Pilot:` line; not asked, the line reads `none` (default).

Question 5's sheet preferences are the profile's, never asked again. PLAN.md's `Knows:` line
(`00-intake` question 10, FB-032) carries over; it is asked only when the plan has none or this
exam brings a language it doesn't name. The plan shows these defaults,
each marked "(default)", beside `00-intake` step 3's own:

- The page (FB-183): for an exam that isn't cumulative, question 10's answer, a page of its own
  by default; a cumulative exam always gets the one notes page, extended, with no question (the
  new exam's sections follow on in the same notes and page, same URL, its version bumped), each
  archived exam's sections restored to it first (step 5's "Restore the archive"). Either
  way the new exam gets its own map, sheets
  and cram order, a lecture plan of its own with `Study: lectures` (FB-031), and mocks only on request (PLAN.md's `Mocks:` line, FB-198).
- On the one page, old material this exam doesn't cover stays, under a `Not on <exam>` banner
  (FB-121): a whole section's at its top, part of one at that part. On a page of its own, the old
  material is on the earlier page, and nothing is bannered.
- Old sections aren't rewritten to rules the skill added since they were written; a `10-polish`
  pass does that on request (S35's word caps by its `length` pass, offered once after the build).

Tell the student, with the questions: a mock of the finished exam they never took is archived as
it is (step 5). Its page stays published and they may still take it, but they mark it themselves,
against its key at `practice/<old-slug>/mock-<slug>-key.md`: no session opens an archived key, so
none grades it or walks them through it, and its archived cram order line still names the key's
old path.

## Step 4: Draft the hub files

Draft each of these in `<root>`, as `00-intake` step 4 does, before showing anything:

- **`MANIFEST.md`**, from `<skill>/templates/MANIFEST.md.tmpl`, the rows carried: its title names
  this exam; each row for this exam in an `in` form; new files as new rows with new doc ids (none
  renumbered or reused: citations use them); the finished exam's rows `in` when this exam covers
  them, else `out` with "on <old exam>" as Notes' remark; each carried row's Notes as
  `<what it is>[; <remark>]`, what it is filled where the old row lacks it, and its By; Answers
  and Key cells carried (a row from before the Key column gets its Key cell as `01-ingest` step 3
  writes it, and Notes keep only what it is and a remark), each set the student has attempted
  since marked in its own row's cell, `yes, attempted YYYY-MM-DD` (a past exam holding its own
  key) or `no, attempted YYYY-MM-DD`, an answers file's row left `yes` (question 2), and, with a
  page of its own, the row of an answers file that solves both a set gone `out` and a set kept `in`
  left as it is, `in`, its Key cell and its Scope whole (step 5 item 4); topic cuts
  for this exam only. A
  cumulative exam needs no other scope word: its old rows are `in`.
- **`CLAUDE.md`**: its Exam facts become this exam's, from
  `<skill>/templates/hub-CLAUDE.md.tmpl`, with a line `Earlier exams:` naming each earlier exam,
  its date and its tag (the finished one added to any list already there); its Repo rules become
  the template's current ones, word for word, and its Tools line is kept, or found and written as
  `00-intake` step 4 says when the hub lacks it; a kept line that names no package directory
  (an older hub's `EXAM_PREP_PLAYWRIGHT=none` form) is rewritten in the template's NONE form,
  which leaves the variable unset. Of the course's schedule,
  only this exam's date, time and length are copied: homework due dates and the lecture calendar
  are pointed to at their home, never copied (FB-181).
- **The graded exam** (FB-182), when question 6 brought it: copied into `sources/` by name with a MANIFEST.md
  row `out` (Notes: `graded <old exam>; read once for its shape`), and read once, by the main
  session, into `_build/<old-slug>-shape.md`: each question's shape (its type, its points, the
  minutes it took or would take), and where points were lost and why, knowledge or time, by
  question and topic, never a question's text or answer. Its first line labels it a modelling
  choice from one exam, never an exam-format claim (hard rule 8). It feeds three things, each
  logged as that modelling choice: PLAN.md's depth (a topic that lost points for knowledge gets a
  Decisions line for more depth), the mocks' minute budgets and the cram order's How it's tested
  ranking, never above the staff review material ("The build on a reopened hub", row 08). Nothing
  reads the paper again.
- **`PLAN.md`**, from `<skill>/templates/PLAN.md.tmpl`, reading `Approved: not yet`, with this
  exam's slug (`exam2`, never the finished exam's) and, first in its Decisions, the line
  `- Reopened from <old exam> (tag exam/<old-slug>): every stage also follows 11-next-exam's "The
  build on a reopened hub" (the student)`. That line routes a draft here and tells a resumed build
  what differs. Its `Review view:` line is this exam's: `none: a sheet is allowed`, `<N> minutes
  of reading` from question 5, or `none: the student declined it`, and its Deliverables and 07
  rows follow it. Its `Watch list:` line is question 7's answer, in `00-intake` question 6's
  forms. Its `- Notes:` line is question 8's answer, in `00-intake` question 7's forms: `<N>
  minutes of reading`, or `none: caps only`. Its `- Study:` line is question 9's, in `00-intake`
  question 8's forms. Its `- Pilot:` line is question 11's, in `00-intake` question 9's forms, or
  `none` when it wasn't asked. Its Decisions name question 10's page, after the `Reopened from`
  line: `- Notes page: its own, from §<N+1> (<source>)`, N the finished exam's last section, or
  `- Notes page: the one page, extended (<source>)`. The source is `cumulative` only when question 2's answer made the exam
  cumulative, so question 10 wasn't asked; else it is the student, for question 10's answer, or
  (default). On the one page, add `- Sections by exam: <exam> from §<the page's first section>; <this
  exam> from §<N+1>` (FB-184), every exam the page holds in page order, the earlier ones from the
  finished exam's own line when it has one: the rail then names the exam that added each run of
  sections.

Then `00-intake` steps 5 and 6: audit the plan, show it with the scope rows and the exam facts,
and refine it. Show also what step 5 will do: the files it archives and the template copies it
replaces; and, on the one page, what the build will banner `Not on <exam>`: the old sections and
subsections whose sources now all lie outside this exam's scope (by number and title, from the
coverage matrix: see "The build on a reopened hub" row 03); on a page of its own, the files step
5 item 4 moves and the new page's first section number; on the one page with an older archive, the
extracts that item brings back; for a cumulative exam with archived exams'
folders, the exams step 5's "Restore the archive" puts back, their sections among the old ones the
banner list weighs (their coverage-matrix rows read from `git show
exam/<slug>:_build/backbone.md`).

## Step 5: On approval

In this order, each item logged as it lands:

1. **Archive the finished exam.** List `practice/`, `cheatsheet/` and `_build/` (a glob that matches
   nothing stops zsh), then `git mv` each of the finished exam's products by name, names kept, into
   `practice/<old-slug>/`: every `practice/mock-*.md` (the keys and `mock-values-key.md` among
   them), `practice/cram-order.md`, `practice/lecture-plan.md` when one was written (PLAN.md's `Study:
   lectures`, FB-031), `_build/verify/mock_key.py`, `_build/mock-plan.md` and each
   `_build/mock-<slug>.html`; and into `cheatsheet/<old-slug>/`: every file of its sheets (`.html`,
   `.pdf`, `.tex`, `.layout.json`) and `_build/sheet-outline.md`. A watch list, when one was built,
   goes too: `practice/videos.json` and `practice/videos.html` into `practice/<old-slug>/`, and
   `_build/watch/` whole into `practice/<old-slug>/watch/` (it is tracked, and its topics, picks and
   merge log were the finished exam's), so a new run starts from an empty `_build/watch/`. Delete
   `_build/videos/` (`rm -rf`: gitignored, W35, so the tag can't keep it, and a new run's judge
   must never read the finished exam's fetched files). The Review view's tags were the
   finished exam's: take each `.rv` marker out of `notes/` and each class `rv` out of
   `_build/frag/`, the blocks kept (`07-cheatsheet` tags this exam's afresh, and `assemble.py`
   refuses a tag while PLAN.md's line says `none`). Move STATUS's attempt, miss and
   final-sheet lines and its `Mocks declined:` line into `practice/<old-slug>/attempts.md`. Then the listing shows none of them at
   the top level (`practice/tutor/` and `_build/verify/set_key.py` stay: they are the course's
   homework). Why: every rule that finds the current exam's mocks, keys and sheets reads a top-level
   name (`practice/*-key.md`, `practice/mock-<slug>.md`, `cheatsheet/<exam-slug>-mock.pdf`), and
   once STATUS's lines reset, a mock left there would read as untaken. The archive is frozen:
   nothing edits it, and no session or agent opens a key, the values file, `mock_key.py` or the mock
   plan in it, or searches `practice/<old-slug>/` (the hub CLAUDE.md's Repo rules say so). In
   `_build/logs/tutor.md`, a walk-through or quiz section on one of the finished exam's mocks that
   is still open (its last line `Next: <part>`) gets the line `Closed: archived with
   exam/<old-slug>`, so no tutor session resumes it against a key it may not open.
2. **Reconcile the templates.** First, in the log, put each hub copy's `Baseline as of` date
   beside the skill's (`grep -m1 'Baseline as of'` on both; no line: older than any), before
   anything overwrites the copies, and for a copy that is behind, the entries of
   `<skill>/references/CHANGELOG.md` since its date (what changed, by id). Then for each of
   `STYLE.md`, `CHASSIS.md`, `CONVERT.md` and `MOCK.md`: `diff -uN _build/<file>
   <skill>/templates/<file> >> _build/logs/reopen-<old-slug>.diff` (`-N`: a hub made before a
   template existed has no copy of it, and the copy comes in whole), then, as a command of its
   own, `cat <skill>/templates/<file> > _build/<file>` (hard rule 12): `diff` exits 1 when the
   files differ, the usual case, so a `&&` after it would skip the copy. Then `cmp` each copy
   with its template. In the same way, `_build/verify/fidelity.py` from `templates/fidelity.py` and
   `_build/verify/compare_notes.py` from `templates/compare-notes.py`, its filled part (`FILLED`,
   `NAME`) kept. A difference `fidelity.py` then finds in an old section is a form the notes were
   written to before, normalized in the notes and logged. An old example whose Result
   `compare_notes.py` fails for its form alone, its values the checker's, is fixed in `examples.py`:
   it prints the Result in the notes' Markdown, is rerun, and the notes and the fragment take the
   pasted line, a citation in it moved to the Conclusion (`05-verify` step 2), logged. Then the
   chassis: its diff the same way, then `cat
   <skill>/templates/notes-chassis.html > _build/chassis.html`, its placeholders filled for this
   exam as `06-site` step 1 says: a hub copy older than the skill's takes the new chassis whole
   (the theme chrome, the scrollbars and the keys among it), never a merge into the old one. An
   old chassis lacks the Review view's cut rule (a `Not on <exam>` subsection leaves the view
   whole), and `assemble.py` warns so, naming this copy, until it is made. When
   the hub has `_build/WATCH.md` (a watch list was built), it is reconciled the same way, its diff
   to the same file, then `cat <skill>/templates/WATCH.md > _build/WATCH.md`. A hub-local source
   key goes: a `source_key.py`, the key fragment
   or notes file it wrote, and the hrefs it wrote into `a.slink`s, each removed (`git rm` the files,
   the hrefs taken out of their fragments), logged; `assemble.py` now builds the key from
   MANIFEST.md and refuses a citation with an href of its own. Add any of `00-intake` step 1's
   `.gitignore` lines the hub lacks. A line ignores only untracked files, so for each line added,
   `git ls-files <path>` lists the files already tracked under it: `git rm --cached <file>` each
   one (it stays on disk, out of the index), logged.
   Then list in the log the STYLE rules the diff adds (their `S` numbers): the old sections may
   miss them, and the report offers a `10-polish` pass. S33 is never left to that offer: the
   reopened build's `05-verify` gives each old subsection this exam keeps `in` that has no
   `**Depth:**` line one in S33's inferred form, since `06-site` step 4's map and `08-practice`
   step 7's cram rows need it. The diff is for `12-retro`, which tells the
   skill's own changes from a hub-local edit; hubs never keep their own copy.
3. **Fix the known errors, when a mock went untaken.** Only when step 1 left the finished exam's
   known errors for here (a mock of it untaken, and known errors listed): first commit items 1
   and 2, staging the archive's moves and the files changed by name as item 5 does, and log the
   commit, so the pass starts from a clean tree. Then run the `10-polish` `edit` pass on them
   (FB-106): its diff then holds only its own fixes, and a stop in it puts back only those. The
   finished exam is over and item 1 archived its mocks, so for this pass no mock is untaken,
   whatever STATUS says until item 4: no fence, no look-away, no baseline, leak compare or
   look-back, and no `mock_leak.py` run with a key (the keys are under `practice/<old-slug>/`,
   which nothing opens). Its questions check is `10-polish` step 5.5's `mock_leak.py --hub .`
   alone: it reads MANIFEST.md and the extracts, never a key, and its pages leave out
   `cheatsheet/<old-slug>/`. The pass also skips its page rebuild and its republish (`10-polish`
   step 5.4's rebuild of the notes page, with its Review view minutes, and step 7.1): the chassis
   is already this exam's and the `.rv` tags are gone, so the reopened build rebuilds and checks
   the page in its "Before 01" row and republishes it in row 06 ("The build on a reopened hub").
   The archive took the sheets, the cram order, the lecture plan and the watch list, so nothing else is rebuilt.
   Its checks that need no page still run: each changed section's fragment, changed in its own
   markup, and its `_build/verify/fidelity.py` compare with its notes file (`08-practice`'s
   "Changing the notes or a sheet" item 3), `python3 -I <skill>/scripts/linkcheck.py` on the
   Markdown notes (not `--html`), and in a course with a checker `python3 -I
   _build/verify/compare_notes.py`, which must print `NOTES MATCH`, its `CHECK` lines settled as `05-verify` step 2 says. Log it done, then go on with
   item 4. With no such errors, or none left for here, log the item skipped.
4. **The own page, the return or the restore, then reset STATUS.** With question 10's own page (FB-183; asked
   only for an exam that isn't cumulative), first archive the finished exam's
   sections, after item 3, so its pass ran on them where they were, in this order, each logged:
   - **The files.** `git mv` each top-level file of `notes/*.md`, `_build/frag/*` and
     `_build/extract/*.md`, listed first and moved by name, into an `<old-slug>/` subfolder of its
     own folder (`notes/<old-slug>/`, `_build/frag/<old-slug>/`, `_build/extract/<old-slug>/`).
     Only files move: an earlier exam's `<older-slug>/` folder, from a second own-page reopen, stays
     where it is, never nested inside the new one. An extract of a MANIFEST.md row this exam keeps
     `in` (a deck split across exams, say) stays at the top level, since the new sections read it,
     and an extract inside an `<older-slug>/` folder whose row this exam keeps `in` comes back to
     the top level (`git mv`). The page is built from each folder's top level only, so it holds only
     the new sections.
   - **The solutions files**, by one rule: a file at the top of `_build/solutions/` moves to
     `_build/solutions/<old-slug>/` once no set whose extract stays at the top level has a block in
     it, and stays at the top level whole until then. An answers file's own file
     (`_build/solutions/<doc id in lower case>.md`, which has no extract of its name) counts as
     holding a block of each set its Key cell names. So the rule covers a file named as a moved
     extract, a file shared with a kept set, a file an earlier reopen left shared, and an answers
     file's own file. An extract that comes back counts as staying, and brings back each solutions
     file that holds its blocks, from whichever `_build/solutions/<slug>/` folder has it (`grep -rlF
     '### [<DOC> ' _build/solutions/`, run for the set's id and for its answers file's). For a file
     left shared, `extract_check.py` finds the archived blocks' home in `_build/extract/<old-slug>/`,
     and accepts the answers file's Key cell naming the `out` set, since that archived extract holds
     its blocks: neither the cell nor the Scope is cut.
   - **The checker's scripts**, in a course with a checker. `examples.py` keeps every archived
     section, and accepts an `ex-` id that a worked example in `notes/<slug>/` carries;
     `compare_notes.py` marks an archived exam's examples `ARCHIVED` (row 05); `set_key.py`, the
     tutor's, reads `_build/extract/<slug>/` too, a top-level extract winning when both hold a doc.
     A hub copy made
     before that archive rule, one whose `baseline as of` date is before 2026-12-14 or that has no
     such line, refuses the old sections once the backbone is trimmed (`examples.py` prints `NOT IN
     THE BACKBONE` and never replaces `examples.out.md`), or fails every set once one in its SETS
     is archived (`set_key.py`). So, before the trim below, copy
     `<skill>/templates/verify-examples.py` over such a `_build/verify/examples.py`,
     `<skill>/templates/compare-notes.py` over such a `_build/verify/compare_notes.py` and
     `<skill>/templates/verify-set-key.py` over such a `_build/verify/set_key.py`, when it exists,
     each one's filled part kept: the examples and their imports; `FILLED` and `NAME`; its SETS and
     its calls, with their imports.
   - **The step-throughs.** Take the archived sections' figures out of
     `_build/verify/stepthroughs.py`, when it exists (the tag keeps them), or `06-site` step 2 writes
     them back to the top of `_build/frag/`, where `assemble.py` refuses them.
   - **The backbone.** Trim `_build/backbone.md` to what the new exam keeps: its Conventions and
     Notation, and none of the old sections' registry, coverage matrix or How it's tested rows (the
     tag keeps them), but for the blocks of each extract that stayed at or came back to the top
     level, since it is still read and `coverage_check.py` wants every block mapped (row 03): each
     block any earlier exam's sections used keeps a coverage-matrix row, its last cell `skip (on
     <that exam>'s page)`. A skip row already there stays as it is, naming its own exam. An extract
     that came back has no rows left: write them from the matrix in `git show
     exam/<older-slug>:_build/backbone.md`, its own skip rows copied as they are. A kept
     Conventions line whose stating subsection is archived names it by its number and the earlier page's URL, its
     backticked id taken out, since `linkcheck.py` wants every backticked id of the backbone in the
     notes. The backbone's
     first new section is `§<N+1>`, N the finished exam's last section, numbering continued (row
     03). In a course with a checker, `python3 -I _build/verify/examples.py` then exits 0, every
     archived section kept.
   - **The links.** A link from a new section to an archived one fails `linkcheck.py`: it links the
     earlier page's URL instead.

   With question 10's one page instead, while an earlier exam's files sit in `<slug>/` folders (an
   older own page archived them), the return runs too, and nothing else of the own-page form does:
   an extract in `_build/extract/<slug>/` whose row this exam keeps `in` comes back to the top
   level, with each solutions file that holds its blocks and its backbone skip rows, as "The
   files", "The solutions files" and "The backbone" above say. Nothing is archived, trimmed or
   recopied, and the rest of the archive stays where it is.

   When the new exam is cumulative instead, and `notes/` holds an archived exam's `<slug>/` folder,
   run "Restore the archive" below here, after item 3, so its pass ran on the finished exam's
   sections alone, and before anything extends the page. Then, in every case,
   reset STATUS. Take out every line about the finished exam's build, mocks, sheets and cram
   night: `Stage 08 built`, `Reopened build:`, `Pilot:`, `Tutor:`, `Polish:`, `Source added:`, `Skip asked:`,
   the final-sheet items, a mock sheet logged as changed or to print again, each `Key checked:`
   and `Reference changed:` line, the `Watch list:` line, the key rechecks' part ids, and any of
   the build's judgment calls still waiting for the student: a `Sheet prune:` line (its sheet is
   archived), a `Review view: set to` line (the minutes were the finished exam's; step 3's question 5
   sets this exam's on PLAN.md's line) and a `Figure shortlist:` line (the backbone keeps the shortlist, and a
   `10-polish` figure pass stays on offer). Item 1 moved the attempts and the `Mocks declined:`
   line. An `Unverified:` line stays: its material is still unchecked
   ("A source added unverified"). A `Pending set dropped:` line stays too while its set's row is
   still `pending`: its undo runs when the set arrives (`01-ingest` step 5). On the one page,
   keep the notes page's URL line (same URL from here on). On a page of its own, the notes page's
   URL line moves to the `Earlier exams:` line, marked `never republished`, and the new page's
   line comes when row 06 publishes it. Add the finished exam's sheet, mock page and watch
   list URLs to the `Earlier exams:` line (start it
   when there is none), as `<old exam>: <name> <URL>, ... (tag exam/<old-slug>)`. Set the
   next-step line to `11 step 6, launch the build for <exam> (_build/logs/reopen-<old-slug>.md)`.
5. **The approval line, last**, as `00-intake` step 7 item 3 says. Commit, staging the archive's
   moves, the restore's and the files changed by name (after item 3's commit, only what follows
   it).

### Restore the archive

Item 4 runs this at the reopen of a cumulative exam, and only then: whether an exam is cumulative is
decided once, at its reopen. An earlier reopen that gave its exam a page
of its own left the exams before it in `<slug>/` folders, their backbone rows trimmed. A cumulative
exam extends the one page (FB-183), which must hold those sections again, so each archived exam
comes back whole, whatever part of it this exam covers (the build banners the rest, row 04), oldest first, in
the order CLAUDE.md's `Earlier exams:` line gives. `<slug>` is the folder's name and
`exam/<slug>` its tag. `practice/<slug>/` and `cheatsheet/<slug>/` are never restored: they stay
frozen. For each exam, log each item as it lands (`restored <slug>: files`), so a resume goes on
there:

1. **The files.** List them with `git ls-files notes/<slug>/ _build/frag/<slug>/
   _build/extract/<slug>/ _build/solutions/<slug>/`, which prints nothing for a folder that is empty
   or gone (a return can leave one so), and list the top level of each one's own folder. A name that is
   already at the top level stops the move: move nothing, show the student both paths, and go on
   once they have said what to do with them. Then `git mv` each listed file by name to the top
   level of its own folder, but for the files a build writes for the whole page, which are rebuilt,
   never moved, and don't count as a name already there: `examnav.html` (row 06), each
   `step-<fig-id>.html`, `step-figs.js` and `steps.json` (the "Before 01" row), and with plain-text
   notes `combined.md`. `git rm` those from the `<slug>/` folder (the tag keeps them), so no folder
   still marks the exam as archived. An answers file shared with a kept set never left the top
   level, and its Key cell and Scope were never cut, so nothing in its row is put back. An extract or
   solutions file that came back before (item 4's return) has left the folder, so it isn't listed
   and stays where it is.
2. **The backbone.** From `git show exam/<slug>:_build/backbone.md` (or, when that reopen's log,
   `_build/logs/reopen-<slug>.md`, shows that its item 3 pass changed the backbone after the tag,
   the same file at that pass's last commit), put back in `_build/backbone.md`, in section order before the later sections: each section's whole block
   (its registry table with the Depth cells, its Words, Lettered sets, Figures, Diagram-taught and
   Worked examples lines), and its rows of the cross-section links, the Mechanism sweep, the Figure
   shortlist, How it's tested and the coverage matrix. Numbering was continued across the own
   pages, so nothing is renumbered. Each `skip (on <old exam>'s page)` row for the archived
   exam's blocks is replaced by the tag's row for them; such a row in the tag's own matrix is never
   brought back, since the older exam it names is restored already. A block that a later section also
   uses keeps both sections in its row. Merge the Conventions and the Notation table:
   a line the backbone lacks comes back, and where both state one, the newer wording wins, with the
   id of its stating subsection back in place of the earlier page's URL. The
   tag's cut lines stay out: row 03 writes this exam's.
3. **The links.** In the later sections, each link to the earlier page's URL (on STATUS's `Earlier
   exams:` line; `grep -rnF '<URL>' notes/ _build/frag/`) becomes an in-page link, in the notes
   file (`[text](#id)`) and in its fragment (`<a class="xref" href="#id">text</a>`, CONVERT.md),
   with the restored backbone's id, and wording that sends the reader to the other page is reworded
   in both.
4. **The scripts.** In `_build/verify/`, `stepthroughs.py` writes each restored step-through again:
   a figure step 5 item 4 took out of it comes back from `git show
   exam/<slug>:_build/verify/stepthroughs.py`. An entry of `compare_notes.py`'s `FILLED` that names
   a file under `notes/<slug>/` names it at the top level.

After the last exam, `python3 -I <skill>/scripts/linkcheck.py` exits 0 on the Markdown notes, with
a page `python3 -I _build/verify/fidelity.py` finds no difference, and in a course with a checker
`python3 -I _build/verify/compare_notes.py` prints `NOTES MATCH` with no `ARCHIVED` line. A failure is a file, a row or a
link missed above, or a Result in an old form, fixed as step 5.2 says. `coverage_check.py` waits for row 03, which adds the
`Diagram-taught` line an old section may lack. Two things waited on the archive, and the build this
reopen launches or a later tutor session takes them up now that the sections are back: each line
marked `on a restore of <slug>` under `## Waiting checks` in `_build/logs/tutor.md` (an official
answer that contradicts a note, `09-tutor` step 6; an error found in one, `05-verify` step 5) is fixed at
row 05, as `05-verify` step 5 fixes any finding, and struck through; and each `_build/held.md`
entry of a restored section is offered as a patch again (`09-tutor` step 7), never by the build. Log `restore done`, then go on with item 4's STATUS
reset. From here the restored sections are old sections of the one page like any other: the build
extends it as it does for any cumulative exam and republishes it to the latest page's URL, the one
the STATUS reset keeps. The earlier page stays as published, on STATUS's `Earlier exams:` line,
`never republished`.

## Step 6: Launch the build

On the relaunch after a pilot (STATUS holds a `Pilot: <unit> done` line, `06-site`'s "A pilot for
a new format", FB-127), only the report's pilot clause, what the student is told and the launch prompt below apply: no tag,
archive or reconcile report again, no `step 6 done` log, and STATUS's next-step line stays `04
step 3, the units after the pilot`.

First the report, in the message: the tag, what was archived, the reconcile diff's path and the
STYLE rules the old sections may miss (a `10-polish` pass on request), the earlier exam's URLs,
the exams restored from the archive, and the old sections that will carry a banner. On the one
page, the notes page keeps its URL, so
its republish replaces the finished exam's version; that version stays in the tag (`git show
exam/<old-slug>:_build/notes.html`). On a page of its own, the finished exam's page keeps its URL
and its content, and the new exam's page is a new artifact (row 06). A pilot on PLAN.md's `Pilot:` line
(question 11, `06-site`'s "A pilot", FB-127): say what it covers and its time, measured or `unmeasured`, and, while STATUS
holds no `Pilot: <unit> done` line, that the build stops for their comments once the pilot is
published; on the relaunch (that line in STATUS), that the remaining units build and publish
without stopping, as `00-intake` step 8 says. Tell the student what `00-intake` step 8 tells them (don't
watch the build from stage 08 on; the cram night's `/clear`; with PLAN.md's `Study: lectures`, the
lecture plan's path and its Day 1 date in that line, and to start watching on that day).

Then, except on the relaunch after a pilot, log `step 6 done`, set STATUS's next-step line to stage
01 of this exam, hand off and commit (hard rule 10). Launching is the last act, as in `00-intake` step 8 (its `hq-open` run with the sandbox off on
the first try, L78), so this session writes nothing once the build runs: its prompt with one sentence added after the first, "This hub was
reopened from [old exam]: read the exam-prep skill's `workflows/11-next-exam.md`, section "The
build on a reopened hub", before stage 01, and follow it at every stage." A stop between that
commit and the launch leaves an approved plan for this exam with no build running: SKILL.md's
routing then starts the build at its first unfinished stage, and the plan's `Reopened from` line
sends it to that section.

## The build on a reopened hub

The build runs every stage as its workflow says, with these changes. Old sections, old extracts
and old checker code stay; what this exam adds goes after them.

**Which stage is next.** The finished exam's outputs are still on disk (its backbone, its page,
the notes URL in STATUS), so they can't tell a resumed build which stage is done for this exam.
The build keeps one STATUS line, `Reopened build: <exam-slug>, done through <stage> (<date>)`,
written at the end of the first row below and of each stage, and a resume (the launch prompt's
"first unfinished stage" included) starts at the row after the one it names; with no such line,
at the first row.

**Plain-text notes** (`04-write` step 6): where a row runs `linkcheck.py` or rebuilds the page,
check the references by hand and rebuild `notes/combined.md` from the section files instead.

| Stage | On a reopened hub |
|---|---|
| Before 01 | Rebuild the page as it stands with the reconciled chassis and copies (`06-site` steps 3 and 5): a fragment, a check or a screenshot that fails is fixed at its source, as `06-site` says, and committed. After a restore (step 5's "Restore the archive"), first run `_build/verify/stepthroughs.py` when it exists (`06-site` step 2), so the restored sections' step-throughs are written beside the page's own. On a page of its own (PLAN.md's `Notes page:` line, FB-183) there is no page yet: skip this row; the earlier page stays as its tag holds it. |
| 01 | Only the rows this exam added or changed: copy, render (a row whose range grew renders its new pages, `render_pdf.sh <file> <doc> <first> <last>`). |
| 02 | First, an extract older than `_build/solutions/` (one that still holds a set's solution blocks itself) has those blocks moved into its solutions file, `_build/solutions/<name>.md`, as `02-extract`'s "The solutions file" says, before any agent reads it. Then extract only what has no block yet; `extract_check.py` runs over the whole MANIFEST (its warnings on an `out` row's blocks are expected). |
| 03 | Extend `_build/backbone.md`. Its title names this exam. The Conventions keep the old lines and add this exam's; the old cut lines go, and each part of the old notes this exam doesn't cover gets a cut line as a topic cut does (`03-backbone` step 1): each subsection whose sources in the coverage matrix all lie outside this exam's scope (an `out` row; pages or slides outside an `in` row's range for this exam, as when a deck is split across exams; or this exam's topic cuts), a whole section as `§N (all)`, each with why (MANIFEST's row or range, or the cut's source). On a page of its own, the backbone holds only the new exam's sections (step 5 item 4), numbered on, `§<N+1>` first, N the finished exam's last section, with no cut lines for old material, which isn't on this page; an extract that stayed at or came back to the top level (its MANIFEST.md row `in`, step 5 item 4), a deck split across exams say, holds earlier exams' blocks beside this one's, and each block any earlier exam's sections used is a coverage-matrix row `skip (on <that exam>'s page)`, an older skip row kept, naming its own exam, so `coverage_check.py` passes (on the one page, an extract that came back from an older archive has its skip rows the same way); the cut-line clauses above apply to the one page only. In both forms, new material goes in new sections after the last (`sec-<N+1>`, `notes/<NN+1>-<slug>.md`), no number skipped. On the one page only, a short addition to an old section is a new subsection placed just before its Must know, whose number moves up by one and whose id stays, and each old section with no `Diagram-taught` line gets `- Diagram-taught: pre-S11` (`03-backbone` step 5.2, FB-015): `coverage_check.py` warns on it, naming `10-polish`'s figure pass, which sets `yes` or `no`, and fails a section left with no line once any section carries one. On a page of its own, the reopen's own material all goes in new sections: the old ones are archived, frozen in `notes/<old-slug>/`. A source added after the build ("A source added to this exam", "A source added unverified") may add such a subsection to a section of this page, as on the one page, never to an archived one. In both forms nothing else is renumbered, and no id or file is reused (the cram order, the map and Must-know lines link them); while an earlier exam's sections are archived, check each new `set-` name against the archived exams' registries, `git show exam/<slug>:_build/backbone.md`, which the trimmed backbone no longer lists and a restore brings back. New coverage-matrix and How it's tested rows in both forms; `coverage_check.py` over everything. |
| 04 | Writers for the new sections only, each brief carrying the `## Patterns` lines of `_build/logs/tutor.md` (where this student stalled before), labelled in the brief "evidence from one past exam, never an exam-format claim" (hard rule 8, FB-182). While an earlier exam's sections are archived, a recall of one links the earlier page's URL (STATUS's `Earlier exams:` line), never an in-page id, which `linkcheck.py` would fail (plain-text notes name it as text). On the one page only (a page of its own has no old section to add to while the reopen builds it, row 03), the main session writes a new subsection in an old section itself, in the Write brief's Format, adds its Must-know line, and updates any text that names the moved Must know by number. On the one page, it also banners what each cut line names, `> **Not on <exam>:** <why, cited>`, at the top of a whole section or at the subsection, and judges each old `Not on <old exam>` banner: material this exam covers loses it, material still out gets this exam's name, and one inside a section-level banner goes. In a section cut only in part, its Must-know lines follow `10-polish` step 3's rule for a cut: a line that names only cut material goes, one that names cut and kept material is reworded to the kept part (a section cut whole keeps its list, under its banner). `linkcheck.py` over everything. |
| 05 | The checker grows: this exam's examples added, the self-test extended to its sets' official parts, every old assertion kept: `PARTS` is what `extract_check.py --parts` prints, which counts the solved parts in `_build/solutions/*.md` and in its `<slug>/` folders. On a page of its own, `examples.py` keeps every archived exam's sections though the backbone no longer lists them, and `compare_notes.py` prints `ARCHIVED <id>: in notes/<slug>/` for each example or value of an archived exam, whose notes are in that folder, and neither compares it nor fails on it: the last line still reads `NOTES MATCH`. `set_key.py` reads an archived set's extract in `_build/extract/<slug>/` too. A hub copy of any of the three made before that rule fails on them: step 5 item 4 ("The checker's scripts") copies the current one over it, its filled part kept. After a restore, each `on a restore of <slug>` line in `_build/logs/tutor.md` is fixed and struck through (step 5, "Restore the archive"). Reviewers read the new sections and subsections, and any old text that changed beyond a banner. |
| 06 | The exam-day map is rewritten from this exam's How it's tested rows (a shape on cut material stays out, as `06-site` step 4 says). On a page of its own, the page is built and checked, then published (`06-site` step 6), never over the earlier exam's page: as a new private artifact while STATUS has no notes page line for this exam, its URL then going on that line; once it has one (the relaunch after a pilot, which published the first, or a later patch), republished to that URL, its live read first. No link to the earlier page is rewritten, since that page still holds its exam. On the one page, the whole page is rebuilt and checked, then republished to the notes URL STATUS holds (`06-site` step 6, its live read first), its version bumped. When that URL can't be updated (STATUS's owner for it isn't this account, or the session has no write access), a new private artifact as `06-site` step 6 says: the hand-off leads with the new link, and the old page is marked stale in STATUS (FB-118). |
| 07 | This exam's sheets, `cheatsheet/<exam-slug>-mock.html` and on, from the template, never from the archived ones. With no sheet allowed, the Review view when PLAN.md's `Review view:` line gives minutes, tagged afresh as `07-cheatsheet`'s "Tag the review" says (step 5.1 took the finished exam's tags off). When this exam covers an earlier exam's material, `diff` each archive's mock and final sheets (`cheatsheet/<slug>/`, every earlier exam's): the lines a final sheet added are the student's earlier misses, and each in this exam's scope is a candidate at step 2's picking. |
| 08 | A fresh cram order, ranked as `08-practice` step 7 ranks (this exam's staff review material first, FB-196), whose skip list names the old material the cut lines name, and whose short plan leaves out the sections cut whole; with this exam's `Study: lectures`, a fresh lecture plan beside it, from the template, over this exam's lectures only; with mocks on PLAN.md's `Mocks:` line (FB-198), a fresh `_build/mock-plan.md`, `_build/verify/mock_key.py` from the template and mocks under this exam's slug. With `_build/<old-slug>-shape.md` (step 4), the plan's minutes per question follow the minutes its shapes took against their points, and the cram order keeps `08-practice` step 7's order, the staff review material first: the shape file only re-weights within the rows the How it's tested rows rank, where a topic that lost points for knowledge moves up, each a modelling choice from one exam logged in STATUS (hard rule 8), never a claim about this exam's questions. When this exam covers an earlier exam's material, step 3.4 also compares each clone with every archived mock (`practice/<slug>/mock-<slug>.md`, listed and read by path, never a key), so a new mock doesn't reuse an instance the student has already seen answered. |
| 09, 10 | As written. The tutor log goes on, its old sections kept. |

**The length pass, offered once** (on the one page; a page of its own has no old section). The
build's closing report, after its last stage, names the old in-scope sections that `notes_size.py` measures with no `Words:` line, with a subsection over
its cap, or over its ceiling (`04-write` step 4.7's output), each with its words and reading minutes, and offers
`10-polish`'s `length` pass for them once: it labels their subsections, sets their ceilings and
cuts them to S35's caps. It runs only on the student's ask, never unasked, and the offer isn't
repeated.

## A source added to this exam

A source the approved plan doesn't name, such as a widening `10-polish` can't make because its
material was never extracted or its sections are archived (FB-183), or a file a staff post adds after the build; a revised file of a row in scope (`01-ingest` step 1); and a `pending` row's
file that arrives after the build (one that arrives during it is the build's, `01-ingest` step 5),
whose arrival also undoes any drop STATUS logs for it (step 4).
Not official solutions to a set MANIFEST.md already lists, a corrected copy included: `09-tutor` step 6 takes those. Not a
staff post that states only the exam's format (its question count, points or timing, FB-159): that updates
CLAUDE.md's Exam facts, quoted with its source, and the cram order's pacing (`08-practice` step 8's
re-pull says how), and sweeps the notes for a shape or pacing claim it makes stale, each fixed as
`08-practice`'s "Changing the notes or a sheet" says; no extract, no key recheck. While a
build runs, a new source waits for its end: the student brings it again then.

It runs as a build stage run alone, the way `07` or `08` run on request (hard rule 1), in the
session the student is in: before `Stage 08 built`, a session of its own; from then on, the cram
night's, between attempts (`08-practice` step 8.1 starts no attempt while `Build running` stands).
Each stage it calls runs as its workflow says, its commits, STATUS lines and checks included.
However it ends (closed, stopped, the report declined, the fence check failed), its last act is
`10-polish` step 7.5's patches and checks. Every commit and handoff in it, a stage's included,
surveys the tree with `git status` and `git diff --stat` only, commits with a plain `git commit` and
saves no memory, as `10-polish` step 1 says (`08-practice`'s opening gives why). STATUS's next-step
line stays as it read at step 1 through every write (a stage's handoff edits other lines), but for
a lecture plan's new Day 1 date, and never starts `11 step`. The fence stays until step 3's failed check, "A stop" or step 5 takes it out: a
stage that stops at its step 1 inside this build leaves both lines, since hard rule 1's end of a
build is this build's end, not a stage's.

1. **Check.** As `10-polish` step 1 says: `05-verify` done (and `06-site` with a page), no `Build
   running` line, the hub free, and whether a mock is untaken. While one is, `08-practice` step 8's
   fence binds this session and every agent it spawns: searches only in `notes/`, `cheatsheet/`,
   `_build/frag/`, `_build/extract/` and `_build/solutions/` (an answer-blind brief keeps
   `_build/solutions/` out of its own scope), nothing opened under `practice/` but
   the cram order and the lecture plan, which the student reads before the mocks (and 08 step 8's one exception, its step 4's rerun clause), never `_build/verify/mock_key.py` or
   `_build/mock-plan.md`; each brief it spawns keeps its own scope and adds: nothing opened under
   `practice/` (but the cram order or the lecture plan, for the reviewer that audits it), no `_build/verify/mock_key.py` or `_build/mock-plan.md`, and no search over the hub
   root; each write to the log or STATUS is followed by `mock_leak.py <file> <the untaken mocks'
   keys>` until it prints LEAK OK, as `10-polish` step 1 says. The tree is clean but for
   `_build/logs/` and `practice/tutor/` (a tutor tab's), surveyed as this stage's step 1 says: a
   stop would put back any other change as this build's. Quote the source for the change:
   staff-authored (hard rule 7), or for a `pending` row its MANIFEST.md row and the intake decision
   in PLAN.md that set it.
2. **Report.** Start the log, `_build/logs/source-<doc>-<date>.md` (a second run that day adds
   `-2`, then `-3`, before `.md`, and that name is the run's everywhere, its STATUS line and its
   baseline file included): the ask and the source. The report: the MANIFEST.md row, where the new
   material is planned to go (new sections, or a short addition to an existing section of this
   page, as "The build on a reopened hub" row 03 says), judged from the file's name, size and source (a `reserved` file
   stays unopened until its row changes), and each product the widening touches. Show it in the
   message (hard rule 11); log the student's answer and commit.
3. **Fence.** Check step 1's hub and tree again, then write `before <sha>` (`git rev-parse HEAD`) in
   the log. While a mock is untaken, take the baseline now, before anything changes: `08-practice`'s
   "Changing the notes or a sheet" item 1 (each page it names), and the same command on
   each `notes/*.md` file, which a tutor tab reads from HEAD and which 04 and 05 change before the
   page can be rebuilt; each page's hit lines (part ids only, which the student may read), under a
   line naming the page, go in the log's name with `.baseline.txt` for `.md`, and `baseline taken`
   in the log. Add `Build running: <date>` and `Source added: <doc>, started <date>, before <sha>
   (<the log>)` to STATUS, and commit it all.
   Then check that the fence commit's parent is `<sha>`
   (`git rev-parse <it>~1`, where it is `git log -1 --format=%H -- STATUS.md`, since a tutor tab may
   have committed its log since) and the hub is still free, and log `fence checked`: otherwise
   another tab wrote in between, so take this step's lines out, commit, and stop; the student asks
   again.
4. **Build**, for that source only. While a mock is untaken, the student looks away from this window
   from here to step 5's look-back: tell them first to come back when a reply's only line asks for
   `/clear`, and to type it before reading anything above that line. The MANIFEST.md change first,
   then `01-ingest` steps 1 to 3, `02-extract` (a new set with solutions gets a solutions file
   beside each extract holding its blocks, `_build/solutions/<name>.md` under that extract's name,
   a deck split over two extracts two, from the agent that writes its extract, or from its answers
   file's own agent when that file solves several sets). For a `pending` row's file, when STATUS
   holds a `Pending set dropped: <doc>` line (`01-ingest` step 3), the MANIFEST.md change is
   `01-ingest` step 5's undo: the set back in the answers file's Key cell and its pages back in
   that file's Scope, then the set and the answers file extracted in one wave (`02-extract` step
   1), so the restored pages reach the solutions files, and the drop line taken out in 02's
   commit. Then `03-backbone`
   and `04-write` placing and
   writing the new material as rows 03 and 04 of "The build on a reopened hub" do: new sections
   after the last, or a subsection before an existing section's Must know (on a page of its own,
   one of this page's sections, never an archived one), with their ids,
   coverage-matrix and How it's tested rows. Material whose sections are archived (`notes/<slug>/`,
   FB-183) is treated the same way, and the exam keeps its page: before `02-extract`, its extract and
   solutions files come back to the top level with their skip rows, as step 5 item 4's return says; a new section with new ids is written from it, and the
   blocks it uses are mapped to that section. The archived section stays archived. Nothing else of
   those rows applies: the backbone's
   title stays, its Conventions keep their lines and add any the new material needs (`03-backbone`
   step 4), cut lines and banners change only where the material takes cut material back
   (`10-polish` step 3's widening), and no `Reopened build:` line is written, since the log tracks
   this build. Each old section with no `Diagram-taught` line is marked `pre-S11` as row 03 says,
   since the new sections carry theirs. A placement that differs from the report's is logged, for step 5's report. Then
   `05-verify` on the new material and the sections that use a revised file (`01-ingest` step 1), then the products as `10-polish` step 3's widening says, each
   the hub has, rebuilt and rechecked as `08-practice`'s "Changing the notes or a sheet" items 2 to
   4 say (the one list of the published products and what a change does to each: the notes page
   with its Review view and the map's cram block, each sheet, the cram order, the lecture plan, the
   watch list, and the checks), each
   product's republish left to step 5. What is this path's own: on the page, `06-site` step 1's
   chassis exam line refilled from MANIFEST.md and its `.lede` reworded when it names the scope,
   as `10-polish` step 3 does, step 2's step-throughs, made for a figure 03 shortlisted and rerun
   when 03 or 05 changed the checker, and step 4's exam-day map when 03 added How it's tested rows;
   with a lecture plan, a new lecture, or a recording that replaces a missing one, given its row,
   its place and its minutes as `08-practice` step 7 writes one, its `## Skip` line gone (FB-045),
   and the cram order's `**Lecture plan:**` line its new totals, a new Day 1 date going in STATUS's
   next-step line when it names one;
   the cram order ranking the material as `08-practice` step 7 ranks its rows; a source that is
   staff review material (a review session or its notes, a staff topic list, a staff practice
   exam) ranks before every other evidence there (FB-196), so it re-ranks the whole cram order and
   retags the Review view from `07-cheatsheet`'s "Tag the review" item 1; then the notes page's rebuild,
   which renders the row into the map and checks its id (`assemble.py`), then the row's audit as
   `08-practice` step 7's item 3 says and step 7's items 1 and 2, rebuilding again when the audit
   changes a row (08's "Changing the notes or a sheet" item 3, whose ids come from the page); a
   rebuild over the Review view's minutes with no `.rv` tag left, new minutes set and reported as
   `07-cheatsheet`'s "Tag the review" opening says, never asked (FB-022), and named in step 5's
   report; an
   untaken mock isn't edited (`08-practice` step 8.1's key gate rechecks its keys against this
   source before the next attempt, from step 5's `done` line). The log marks each stage's end once
   its commit is made (`02 done`), each product's (`page done`, `sheets done`, `cram order done`, `lecture plan done`),
   and `step 4 done` after the last. Before
   `step 4 done`, that section's item 4 questions check prints QUESTIONS OK on the notes and the sheets
   as they now stand (FB-191), `python3 -I <skill>/scripts/mock_leak.py --hub .` run
   by the main session (the script builds its file list from MANIFEST.md's attempt marks, a new
   set's included), so
   step 5's republish carries no hit. With no mock untaken, a sheet's change is shown to the
   student before it is made (FB-137). While one is, every change to the notes or a sheet runs
   `08-practice`'s "Changing the notes or a sheet" with the untaken mocks' keys, its item 4
   comparing with step 3's baseline file, never with a new baseline taken from notes that may
   already hold a change: for 04's and 05's commits, on each `notes/*.md` file they change or add (a
   new file has no baseline line, so each of its hits is new), since the page can't be rebuilt
   before 05 is done (`assemble.py` refuses a `TODO-VERIFY`) and 08's item 3 waits for the products;
   for the products, on the pages and the sheets. A text reworded after a leak hit is logged
   `changed (how)`. A sheet's draft waits for step 5's look-back, and a commit that holds the notes or a
   sheet waits until its compare passes (as 08's own build does): a tutor tab reads them as
   committed, so it never sees a change before its check.
5. **Close**, each item logged as it lands. First, while a mock was untaken, the look-back, on a
   clean screen: the window's scrollback holds edits the compare caught, so log `clear asked`, hand
   off and commit, and end the reply with one line, `The change is checked: type /clear, then "go on
   with the source added".`, as `08-practice` step 7.5 does; the fresh session finds this step as "A
   stop" says, and any session that starts fresh at this step skips the clear. Then the student
   looks back; show them each sheet's change (FB-137) and each text logged `changed (how)`. A change
   they reject is reworded by them and made as step 4 makes one, logged `redo <what>`: they look
   away again, and once its compare passes and it is committed, a new `clear asked` round comes
   before they see it; or it is taken out (no new compare, only `10-polish` step 5.4's rebuild and
   checks), logged and committed. Log `look-back done` once every rejection is settled. Then
   republish once, as `08-practice`'s "Changing the notes or a sheet" item 5 says (each changed
   product that is published, its version bumped), and log `republished`. Then the report to the
   student: what was added where (a placement that differs from step 2's report), each text
   reworded, a re-ranked cram order and the source that ranked it, day lines that came out
   (`08-practice` step 7; the next session's opening plans the days left), new Review view minutes step 4
   set (with "say so to change it"), the version, and what they must redo, as that item 5 lists it
   (a changed sheet printed again, the cram order's next mock line). After `Stage 08 built`, a
   `Figure shortlist:` line this path's `03-backbone` step 5.4 wrote is named in the same report
   with "say so to change it", never asked, as `08-practice` step 8's opening names one (FB-022).
   Last, log `step 5 done`, hand off and commit;
   the closing commit takes out the `Build running` line and any `Skip asked:` line for it, and
   rewrites the source's line as `Source added: <doc> <date>: done (<the log>)`. This path
   spawns no key recheck: while a mock is untaken, that line is what `08-practice` step 8.1's key
   gate finds before the next attempt, whichever session runs it. Then the patches and checks that
   waited, as `10-polish` step 7.5 says.

**A stop.** A session that finds `Build running` beside a `Source added: <doc>, started` line reads
the log, then the tree with `git status` and `git diff --stat` only. While a mock is untaken and
the log doesn't show `look-back done`, the student looks away first (a list of paths they may
read).

- Once the log shows `step 4 done`, the change is checked and in HEAD, and nothing is put back:
  step 5 goes on at its first item the log doesn't show done, the look-back first while a mock is
  untaken, whatever the student's word; a look-back change on disk passes its compare before any
  commit, as the next bullet says. Material they want out after all leaves by a `10-polish`
  `scope` pass, once this build has closed.
- Before that, on their word that it resumes: go on at the first step, stage or product the log
  doesn't show done. Step 3 is done once the log shows `fence checked`; before that, with the fence
  in HEAD (`git show HEAD:STATUS.md`), run its parent and hub checks; without it, put STATUS.md back
  as HEAD has it (`git restore --source=HEAD --staged --worktree -- STATUS.md`) and run step 3
  again, its `before <sha>`, its baseline file and `baseline taken` written anew in place of the
  old. A stage stopped partway runs again from its step 1 over what is on disk, and an uncommitted
  change to the notes or a sheet passes its compare, against step 3's committed baseline file,
  before any commit.
- Before that, on their word that it won't: put the hub back as it stood at `before <sha>`, from
  git's own record. First list the paths, never their contents, and the doc ids of the MANIFEST.md
  rows the change added, or changed from a row reading `Rendered: no` at `<sha>` (MANIFEST.md on
  disk against `git show <sha>:MANIFEST.md`, before anything is restored; a row the change didn't
  touch keeps its renders): each file `git diff --no-renames --name-only <sha>` names (without `--no-renames`, a file moved
  back from the archive is listed by its new path only), and each untracked file
  under `notes/`, `_build/extract/`, `_build/solutions/`, `_build/frag/` and `_build/verify/`
  (`git status --porcelain --untracked-files=all`), all but `_build/logs/` and `practice/tutor/`,
  which a tutor tab may write; and each crop in `_build/img/` a slide-image FIG marker on disk names for one of those doc
  ids (`grep -n 'FIG fig-[^:]*: slide image of <doc> ' notes/*.md`: the marker's id is the
  crop's file name). Then, on their go, `git restore --source=<sha> --staged --worktree -- <each
  listed tracked file>`, which also takes a file `<sha>` lacks out of the index and off the disk; `rm` each
  untracked one; and for each listed doc id, delete what `01-ingest` rendered for it:
  `_build/pages/<doc>/` and `<doc>@300dpi/`, `_build/text/<doc>/` or `<doc>.md`,
  `_build/media/<doc>/`, and each crop listed for it in `_build/img/`. STATUS.md is among the
  restored files (only this build wrote it since
  `<sha>`: no attempt starts, no key recheck settles and no tutor tab writes STATUS while `Build
  running` stands), so add
  the line `Source added: <doc> <date>: stopped, nothing applied (<the log>)`, put a revised file's old
  copy back from `sources/superseded/`, render it again (`01-ingest` step 2) and crop its slide images
  again (`04-write` step 4 item 5), and commit it
  all at once. HEAD and the disk then hold the hub as at `<sha>`, but the logs, the raw copy in `sources/`
  and the new pages of a row whose range grew (all ignored by git and outside every row's range).
  The student may look back and is told what was put back; then the patches and checks that waited,
  as `10-polish` step 7.5 says.

## A source added unverified

The student asks to skip the extract, the backbone or the reviews for a source added to this exam
once its plan is approved (SKILL.md hard rule 2, FB-013): a short recitation the night before,
say. They get one pushback; asked again, the material goes in as they ask, unchecked and bannered
so. A `Skip asked: <file>` line in STATUS (the source's file name: it has no doc id yet) makes an
ask the second, in any session. Every commit and handoff this section makes, the pushback's
included, surveys the tree with `git status` and `git diff --stat` only, commits with a plain `git
commit` and saves no memory, as "A source added" says. The first row that fits the session says what
happens:

| Where the ask comes | First ask | Asked again |
|---|---|---|
| A `09-tutor` tab, or a second tab beside the cram night's (`08-practice` step 8: one tab runs it; that tab tutors under its step and is neither) | Nothing written and no pushback: a source is added before `Stage 08 built` in a session of its own, from then on in the cram night's tab, so the student asks there | The same |
| A build under way or unfinished: `Build running` stands (the unattended build, a stage or pass run alone, "A source added" past its fence, an addition under way), or `05-verify` isn't done (`06-site` too, when the notes have a page) | Nothing written and no pushback: the ask waits until no `Build running` line stands and `05-verify` is done (`06-site` too, with a page), and the student brings it then. "A source added" past its fence stops instead on their word that it won't resume ("A stop"), and they ask again once it has | The same |
| "A source added" before its fence, its step 1 checks passed | The pushback, with step 2's report, its `Skip asked` line committed when the report is shown | That build ends declined at step 2 (logged), then the addition; for a doc the skip isn't open to (the pushback says which), that build goes on instead, never declined, the student told why |
| The hub isn't free (`10-polish` step 1: a notes patch open, `08-practice` step 8.3 or 8.4 under way) | The pushback | The addition, once the hub is free: in this session, or at the student's next ask; for a doc the skip isn't open to, "A source added" in its place |
| Any other: before `Stage 08 built`, a session of its own; from then on, the cram night's tab, between attempts | The pushback | The addition; for a doc the skip isn't open to, "A source added" in its place |

**The pushback**, before any notes are written: what the skip costs (the material goes in
unchecked, its values quoted from the source and never computed, under an `Unverified` banner, off
every sheet, out of the mocks, the cram order's reading rows and the lecture plan, and out of `09`'s topics taught, walk-throughs and
quizzes while its STATUS line stands) and about how long "A source added" would take for this
source. For a doc the skip isn't open to (the addition's item 1 gives the test, and refuses it), the pushback
says instead that the skip isn't open to it and why, and offers "A source added".
Then commit `Skip asked: <file>, <date>, pushback given` in STATUS (while a mock is untaken,
after `08-practice` step 4's STATUS check with the untaken mocks' keys, as every STATUS write then), and wait, writing no notes. The full path, if
they take it, is "A source added" from its step 1. The line goes when the source is in: in "A
source added"'s closing commit (step 5), or in the addition's commit, which puts the `Unverified:`
line in its place. It goes too on the student's word that the source won't be added (logged), and
at the next exam's STATUS reset (step 5.4). A stop that puts the hub back to `before <sha>` keeps
it, since the line was committed before the fence.

**The addition**, in the session the table names. However it ends (done, a failed check, a failed
fence check, "A stop" below), its last act is `10-polish` step 7.5's patches and checks, which its
fence held. While a mock is untaken, an ending that adds nothing (a failed check, a failed fence
check, item 1's refusal) logs why in STATUS and ends its reply with one line, `Nothing was added:
type /clear, then "why did the addition stop?"`, since the student, looking away, waits for a
`/clear` line; the fresh session answers from STATUS, then runs step 7.5.

1. **Check and fence.** While a mock is untaken (STATUS records each attempt), the addition's first
   message, before any tool runs, is one line: `Look away from this window now: come back when a
   reply's only line asks for /clear, and type it before reading anything above that line.` The
   student stays away until the look-back (item 6), and `08-practice` step 8's fence binds this
   session: it opens no untaken mock's key, `practice/mock-values-key.md` or
   `_build/verify/mock_key.py`, and searches only `notes/`, `cheatsheet/`, `_build/frag/`,
   `_build/extract/` and `_build/solutions/`. Then check as "A source added" step 1 does: `05-verify`
   done (and `06-site` with a page), no `Build running` line, the hub free, the tree clean but for `_build/logs/` and
   `practice/tutor/`; note `git rev-parse HEAD`. A check that fails ends the addition with nothing
   added, as the opening says: logged in STATUS, and told to the student, or, while a mock is
   untaken, the reply ending with the `Nothing was added` line. Then the doc itself, judged by the MANIFEST.md row item 2 will write
   for it (its Answers and Key cells as the template's legend says): this path takes a lecture, a
   reading or a set the student has attempted, and refuses an unattempted set or an answers file
   that solves one, as `extract_check.py` counts them: a row whose Answers cell is `yes` and whose
   Key cell either is `for` naming a set whose row lacks `attempted`, or is anything else (the
   doc's own pages, `inline`, `sections:`, or empty or unread) with no `attempted` in its own
   Answers cell; or a row with no `attempted` in its Answers cell that an in-scope answers row's
   `for` key names (or will, once item 2's undo puts it back). A recitation with its worked
   solutions inline is one. Its notes would quote such a set, which the questions check blocks,
   and that check exits without a verdict until the doc is extracted, and this path extracts
   only in item 2's undo, for an attempted set. It refuses too any other question doc the student
   hasn't attempted, whatever its row says: a practice set, homework or past exam that no answers
   row names, Answers `no` included, which the script counts as a set only once a `Q` block of it
   is extracted, so its notes here would quote unattempted questions unchecked; and a revised file (`01-ingest`
   step 1). A refused doc goes to "A source added", which extracts it: the addition ends there
   with nothing added, as its opening says, the `Skip asked` line gaining `; refused: <why>, "A
   source added" takes it` (committed, checked as the pushback's STATUS write) and kept until that
   path's closing commit, and the student told so. Pick the
   doc's id now: a `pending` row's file keeps that row's id,
   and any other gets a new one as `01-ingest` gives (none reused); it is `<doc>` from here on, in its MANIFEST.md row and both STATUS lines, and the id
   `extract_check.py` reads. Then add `Build running: <date>` and `Unverified add: <doc>, started
   <date>` to STATUS and commit them (hard rule 1: while they stand a `09-tutor` tab keeps its
   build limits and dispatches no patch, and no attempt or polish pass starts). Check that this
   commit's parent is the HEAD noted (`git rev-parse <it>~1`, where it is `git log -1 --format=%H
   -- STATUS.md`, since a tutor tab may have committed its log since) and the hub is still free;
   otherwise another tab wrote in between: take both lines out, commit, and stop, and the student
   asks again.
2. **Ingest** the doc as `01-ingest` steps 1 to 3 do: copied in by name, rendered, and its
   MANIFEST.md row, `in` with the doc id item 1 picked and its count from disk, its Answers and
   Key cells as the template's legend says, its Notes what the source is, then `;` and who put it
   in scope (a staff post, or the student's word, quoted). A `pending` row's file rewrites that
   row as `01-ingest` step 5 does; when STATUS holds a `Pending set dropped: <doc>` line
   (`01-ingest` step 3; the set is an attempted one, as item 1 requires), `01-ingest` step 5's undo
   runs here too, the one extract this path makes: the set
   back in the answers file's Key cell and its pages back in that file's Scope, then the set and
   the answers file extracted in one wave (`02-extract` step 1, its check included), since the
   restored pages are official solutions and have their home only in the solutions files. The
   drop line goes in item 5's commit. The notes stay unverified all the same.
3. **Write**, the notes only, in the Write brief's Format: a new section after the last, or a
   short subsection just before an existing section's Must know (never an archived section's),
   placed and named as "The build on a reopened hub" row 03 says, any text naming the moved Must know by number updated. Each
   `How it's tested:` line reads `not mapped (unverified)`; a new section ends with its own Must
   know list, as the Format says, and a subsection in an old section adds no line to that
   section's Must know. In `_build/backbone.md` each new heading and its id go in, at the same
   place (and the moved Must know's number), so later material numbers from them. Nothing else
   changes: no coverage-matrix, How it's tested or worked-example row, nothing on a sheet, no `.rv`
   tag, nothing in a mock, the cram order, the lecture plan or the map; a request for one waits until the material is
   verified.
   - The material opens with `> **Unverified:** added <date> from <doc> without extract or review,
     at the student's request; quoted values unchecked.` (CONVERT.md makes it a `callout warn`
     labeled `Unverified`).
   - A value is one `_build/verify/examples.out.md` already holds, or is quoted from `<doc>` with
     its citation; never computed, and the checker isn't extended for it. This is the one exception
     to hard rule 3, to STYLE S7's first two sentences and to "Changing the notes or a sheet" item
     2. An answer to a set's question (the doc's own, when its Answers cell is `yes`) is quoted
     only once that set's own row says `attempted` (S7); until then it is cited by page and left
     out.
4. **Rebuild** the notes page as `08-practice`'s "Changing the notes or a sheet" item 3 says (with
   plain-text notes, `notes/combined.md`); a hub whose `_build/CONVERT.md` lacks the `Unverified`
   callout, made before it, gets that line in the Convert brief, since the copy changes only at a
   reopen. No other product changes (item 3). While a mock is untaken, items 3 and 4 run as that
   section says with the untaken mocks' keys: its baseline (item 1) before the first write, its
   values as item 3 here says, and its compare (item 4) passed before any commit, a hit on a quoted
   value reworded by leaving the value out, its citation kept. Then that section's questions check
   prints QUESTIONS OK (FB-191), `python3 -I <skill>/scripts/mock_leak.py --hub .`
   run by the main session (the script builds its file list from MANIFEST.md's attempt
   marks), a hit reworded the same way, before item 5's commit and republish.
5. **Commit**, once: the material (its notes, fragment and page), its backbone headings, its
   MANIFEST.md row (after item 2's undo, the answers file's row too, with the extracts and
   solutions files that undo wrote, and the drop line out of STATUS) and, in STATUS,
   `Unverified: <doc>, <section ids>, <date>` in place of the `Skip asked` line, with any rewording logged by its part, never a value, as "Changing the notes or a
   sheet" ends (each STATUS write checked as the pushback's). Then republish the notes page as that
   section's item 5 says, its version bumped, and take out the `Build running` and `Unverified
   add:` lines in a commit of their own.
6. **Report.** While a mock was untaken, the look-back first: the screen holds edits the compare
   caught, so hand off and commit, and end the reply with one line, `The change is checked: type
   /clear, then "what was added?"`, as `08-practice` step 7.5 does; the fresh session answers from
   STATUS, then runs `10-polish` step 7.5. The report: what went in and where, any rewording, new
   Review view minutes item 4 set (with "say so to change it", FB-022), the version, and that the
   material stays bannered, off every sheet, out of the mocks, the cram
   order's reading rows and the lecture plan, and out of `09` until verified.

**A stop.** A session that finds `Build running` beside an `Unverified add: <doc>, started` line
first asks the student whether another tab still runs the addition; if one does, it changes nothing.
On their word that it has stopped, it reads the tree with `git status` and `git diff --stat` only;
while a mock is untaken, the student looks away from the earlier work and reads only this session's
questions and its list of paths. Once HEAD's STATUS holds `Unverified: <doc>` (item 5's commit), the
change is checked and in: republish unless the live page already matches the build (`06-site` step
6's live read), take out both lines, commit, and go on at item 6. Before that, nothing the addition
wrote stays: list the paths, never their contents, that `git diff --name-only HEAD` names and the
untracked ones `git status --porcelain --untracked-files=all` names, all but `_build/logs/` and
`practice/tutor/`. Then, on the student's go, restore the tracked ones from HEAD (`git restore
--staged --worktree -- <each>`), `rm` the untracked ones, take out both lines and commit. The doc's
renders and its copy in `sources/` (ignored by git) stay. HEAD still holds the `Skip asked` line, so
the student's next ask runs the addition again. The student may look back and is told what was put
back. Either way, `10-polish` step 7.5's patches and checks come last.

## Common mistakes

| Mistake | Instead |
|---|---|
| Running intake again for the next exam | This stage: the hub's sources, extracts and notes carry over |
| Leaving the finished exam's mocks and sheets in place | Archive them: a reset STATUS would read those mocks as untaken |
| Keeping the hub's old STYLE or chassis because it "works" | Adopt the skill's current copies; the diff goes to the retro |
| Renumbering sections to put the new exam first | New sections follow the last; ids never change |
| Deleting an old section the new exam doesn't cover | On the one page, a section-level `Not on <exam>` banner (FB-121); on a page of its own, step 5 item 4 moves it to `notes/<old-slug>/` |
| Offering a cumulative exam a page of its own | Not asked: a cumulative exam extends the one page (FB-121, FB-180); a deck split across exams, `in` for its later range only, doesn't make it cumulative |
| Publishing the new exam's own page over the earlier one | A new artifact; the earlier page keeps its URL and its tag's content (FB-183) |
| Copying homework due dates into CLAUDE.md | Point to where the course keeps them (FB-181) |
| Editing a file in the archive | It is frozen, and nothing in it is edited: fix the notes and the current sheets. Two moves bring files back to the top level: "Restore the archive", which brings back an archived exam's notes, fragments, extracts and solutions files at a cumulative exam's reopen, and step 5 item 4's return of an extract, with its solutions file, whose row a later exam has `in`, at its reopen or for a source added. One file may be added: a late set's solutions file, beside its archived extract (`09-tutor` step 6) |
| Extending the latest page for a cumulative exam while an earlier exam's sections sit in `notes/<slug>/` | Restore them first (step 5's "Restore the archive"), never write them again as new sections |
| Writing a source's notes at the first "skip the pipeline" | One pushback, a `Skip asked` line, then wait ("A source added unverified") |

## Done when

The hub is tagged `exam/<old-slug>`; the finished exam's products are under `practice/<old-slug>/`
and `cheatsheet/<old-slug>/`, its attempts in `attempts.md` there, and the student knows how an
untaken one is marked; the template copies and the chassis are the skill's current ones, the diff
logged, the `.gitignore` lines present; MANIFEST.md, CLAUDE.md's exam facts and Repo rules, and
PLAN.md are this exam's, the PLAN approved with its `Reopened from` line; STATUS's exam lines are
reset and the earlier exams' URLs kept (on a page of its own, the finished exam's notes page
among them, its sections moved to `<old-slug>/` subfolders); for a cumulative exam, no archived
exam's folder is left under `notes/` or `_build/{frag,extract,solutions}/`, its sections, backbone
rows and links restored to the one page ("Restore the archive"); the build is launched; the log
shows every step done, and it is handed off and committed.

A source added to this exam is done when its log shows each stage, each product, step 4 and step 5
done, STATUS reads `Source added: <doc> <date>: done` with no `Build running` line, and the change
is republished; or, stopped, when the hub is as at `before <sha>` with the stopped line; or,
declined at step 2, when the log says so; or, after a failed fence check, when both lines are out
and committed. In each, STATUS's next-step line reads as at step 1 (but for a new Day 1 date), and `10-polish` step 7.5's
patches and checks ran last.

A source added unverified is done when one commit holds the material under its banner, its backbone
headings, its MANIFEST.md row and the `Unverified:` line in place of the `Skip asked` line, what is
published is republished, the `Build running` and `Unverified add:` lines are out and committed,
and, while a mock was untaken, the compare passed before that commit and the reply ended with the
`/clear` line; or, stopped before item 5's commit, when the hub is as HEAD had it with both lines
out; or, after a failed check or fence check, when nothing was added and both lines, if written,
are out and committed; or, refused at item 1, when the `Skip asked` line names the refusal,
committed. In each, `10-polish` step 7.5's patches and checks ran last.
