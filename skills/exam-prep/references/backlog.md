# Backlog

Baseline as of 2026-12-22; changes only via `12-retro`.

Improvements found but not applied. The templates and workflows encode the two past runs as they
were. This list holds what a critique of those products, or the harvest, says could be better.
Nothing here is applied during a build: only a retro applies one, as a trial. At round N's retro
(`12-retro` step 5) the student picks items to try in round N+1; the retro writes each into the
skill like any approved change and marks it `trying (round N+1)`, and a hub of round N+1 gets it
once the student installs the skill with it: a template change through a new hub's copies or
`11-next-exam`'s reconcile, any other at the next stage that runs. Round N+1's retro asks of each
trial, naming the hubs that had it: kept (`kept (round N+1)`, the change stays), dropped (`dropped
(round N+1: why)`, the change reverted and any rule it added struck through, its id kept), or, when
no hub had it, carried on (`trying (round N+2)`). An item nobody picks stays `open`.

- **Sev:** `high` costs exam points or study time on every use, `medium` is real friction, `low` is
  polish.
- **Evidence:** `K-<axis>.F<n>` is a finding from the critique of the two runs' products, with
  axes `org`, `word`, `struct` and `ui`. Harvest ids work as in `feedback-log.md`. `dry run 2,
  point N` is a point in the report of the skill's second dry run, `skill test P<n>` pressure
  scenario n of the skill's own tests before release, and `round <n> review, r<r>-<k>` a finding
  of round n's retro review (`12-retro` step 6.8). All five are private.
- **Status:** `open`, `trying (round N)`, `kept (round N)` or `dropped (round N: why)`; or
  `shipped in v1 (why)` for an item the baseline build couldn't avoid.
- **Conflicts** name an existing rule the item would change. Ask before trying those.

## High

| Id | Item | Axis | Evidence | Status |
|---|---|---|---|---|
| K01 | Keep exam scope as one fact per section and per question, and generate every in/out marker from it: the sidebar, the exam-day map, the mock's totals and time budget, the cheat sheet. A scope cut then reaches every product at once. | org | K-org.F1, K-word (other axes) | open |
| K02 | Build the tiered cram order (points per minute, minute budgets) into the top of the notes, open by default and linked to anchors, from the same weight data as the exam-day map. As tried: `assemble.py` generates the page's cram block from `practice/cram-order.md` on every build (`06-site` step 4), so no copy is kept by hand. | org | K-org.F2, E1.C5, E1.C6, D1.C22, M1.G7, M2 (skill-fixes) | kept (round 3) |
| K03 | Route every mock part to its notes subsection (a link) and to its key entry (behind a reveal). The key ends each answer with a review link and a per-step points split. The points table links to its questions. | org, struct, ui | K-org.F3, K-struct.F6, K-ui.F10 | open |
| K04 | When the exam's answer is a table (a trace), write the worked example and the key answer as that table, one numbered step per row. Prose steps stay for derivations and proofs. As tried: STYLE S36, a worked example and a key answer for an exam answer that is a table is that table, one numbered step per row, each row the state after that step, no row worked by hand (hard rule 3, FB-156): a worked example's rows copied from the checker's run (`examples.out.md`), a key's rows, with a checker, asserted row values (a `value()` per row for `Q2(a).N`, copied from `practice/mock-values-key.md` and checked by `mock_key.py`), and with no checker for that trace, the rows a cited working (in a key, the part's `reasoned()`); CONVERT.md keeps it a table inside the example; the Write brief's worked-example line, and MOCK.md's key line, which say the same; `verify-mock-key.py`'s row values, its row checks (`KEY LACKS`, `KEY ROW UNCHECKED`, `ROWS WITHOUT A VALUE`, `KEY LINE` for an answer table that doesn't open with a header row whose first cell is `Step` and a separator row, or whose steps don't run 1, 2, 3 and on in order) and `KEY TABLE` (in a trace or table part with a part `value()`, nothing else in the block is a table or a row of one); `08-practice` step 4 item 1 (a row `value()` per row) and item 3 (the table answer under `Answer:`, the short rule, MOCK.md giving it in full), and the Key recheck brief, the same. | struct | K-struct.F1 | kept (round 5) |
| K05 | Worked-example steps reuse the recipe's step numbers (or tag the recipe step each applies), and the cheat sheet keeps the recipe's step count and numbering. As tried: STYLE S7, an example that runs a numbered recipe reuses its step numbers or tags each step with the recipe step it applies, the Write brief's worked-example line, which says the same (`> Step 2 (recipe step 3): ...`, a tag `compare-notes.py` skips), and `07-cheatsheet` step 3, a sheet block whose Steps copy a recipe keeps its step count and numbering. | struct | K-struct.F2, K-struct.F14, N1.C36, N2.C22 | dropped (round 5: both hubs had it, few examples used the tag and no one mentioned it; S34's small case shows each step beside its rule) |
| K06 | Reserve the highlight band for key terms at their first definition. Run-in labels and step leads are bold with no band. A build lint caps bands per subsection. | ui | K-ui.F1 | open |
| K07 | One word per concept and one symbol per meaning, from a per-course glossary and notation table: one name for each event, a fixed label for each sense of an overloaded word, `⇒` only between properties with one primary name on both sides, synonyms listed once at the definition. The notation half is applied in round 3 (FB-072, S15: the backbone's Notation table, carried by each Write brief and checked by the Cold read and the sheet audit); the wording half (one word per concept, the glossary, `⇒`, synonyms) stays open. | word | K-word.F1, K-word.F2, K-word.F4, K-word.F7, K-word.F13, K-word.F15, N1.C35, N2.C12 | open |
| K08 | A definition carries its conditions (for example, the adversary a goal holds against), and every later use states the same condition. | word | K-word.F3 | open |
| K09 | A removed em dash becomes a colon, parentheses or a full stop, never a comma; a lint flags comma appositions in headings and steps. | word | K-word.F5 | open |

## Medium

| Id | Item | Axis | Evidence | Status |
|---|---|---|---|---|
| K10 | The notes are the superset: anything added to the cheat sheet or the key lands in a notes subsection first, and a check maps every sheet item to a notes anchor. | org | K-org.F4 | open |
| K11 | Question type means answer shape only, from a closed list checked at build, assigned per part; the question header lists its parts' types. Type and topic groups sort by points and count a multi-tag part once. | org, struct, word, ui | K-org.F5, K-org.F14, K-struct.F5, K-word.F17, K-ui.F19 | open |
| K12 | Generate the exam-day map's rows from the same shape taxonomy used to tag the mock, so every tagged shape has a row; where the exam reuses known questions, key the rows to them. | org | K-org.F6 | open |
| K13 | One generated N.M numbering for every heading, the sidebar, the maps and link text. | org, struct, ui | K-org.F7, K-struct.F7, K-ui.F13 | open |
| K14 | A worked example sits in the subsection whose procedure it applies; a check flags misplaced ones. | org | K-org.F8 | open |
| K15 | A fixed order inside each subsection: definition, summary or decision table, procedure, worked example, how it's tested, pitfall, then proofs (collapsible). | org | K-org.F9 | open |
| K16 | Generate the Must-know and cheat-sheet copies of a canonical block from that block (or make them link-only), so lettered sets stay identical in every product. | org, word | K-org.F10, K-word.F19 | open |
| K17 | On the cheat sheet each item has one home; answer templates point to blocks by name instead of restating them. | org, struct | K-org.F11, K-struct.F9 | open |
| K18 | Every course gets a practice page shaped like the exam's source, even when no cheat sheet is allowed. | org | K-org.F12 | open |
| K19 | One "all Must know" view (a page or a toggle). | org | K-org.F13 | open |
| K20 | One place owns each idea: a figure's caption doesn't give away the result its step-through drills, and a caveat is written once and linked. **Conflicts:** S30 (a caveat where the plain number first appears). | struct, word | K-struct.F3, K-word.F16 | open |
| K21 | Put each pitfall at the step or claim it guards ("Trap:" inside the step); at most one cross-cutting pitfall closes a subsection. | struct | K-struct.F4 | open |
| K22 | A fixed set of block types: worked example (fresh numbers, collapsed, right after its procedure), slide trace (open, labeled), proof (inline, numbered, ending in a QED mark). | struct | K-struct.F8 | open |
| K23 | Inside a cheat-sheet block, one claim per line in a fixed order (rule, example, trap), or a small table. As applied (round 3): one fixed order of labelled parts per block, FB-147. | struct | K-struct.F10, N2.C10, N2.C27, N1.C31, N1.C32 | kept (round 3) |
| K24 | Never place a figure between a colon and what it introduces; a map figure that organizes a subsection comes first. | struct | K-struct.F11 | open |
| K25 | Inline math stays plain inline with no overflow (a scroll box's baseline floats the math and orphans punctuation); only display math scrolls; glue trailing punctuation to the math. **Conflicts:** L12 (the current fix for the stray inline scrollbar). | ui | K-ui.F2 | open |
| K26 | Give every section accent its own dark-mode highlight band; check each section in both schemes. | ui | K-ui.F3, J1.C11, I3.C9 | kept (round 2) |
| K27 | Ship the cheat sheet's font with it (or a universal one) and print from one pinned renderer, so a wider fallback font can't push the last column off the page. | ui | K-ui.F4 | open |
| K28 | A 6 pt floor that includes superscripts, subscripts and figure text. **Conflicts:** FB-131 (the student picked a 5 pt floor). | ui | K-ui.F5 | open |
| K29 | Phone wayfinding: show the active section in the top bar, make drawer rows at least 44 px, label the theme button. Round 2's CHASSIS C3 gives the theme button an `aria-label` and a title, an icon with no words; the rest is open. | ui | K-ui.F6 | open |
| K30 | Design figures for a 340 px column (or a stacked variant) with a minimum rendered label size and tap to zoom. | ui | K-ui.F7 | open |
| K31 | Give clipped overflow boxes a scroll cue, and break long display equations at phone width. | ui | K-ui.F8 | open |
| K32 | The mock's paper view hides type chips (the real exam has none); printed answer space scales with points. | ui | K-ui.F9 | open |
| K33 | Work offline: vendor MathJax (or pre-render the math) and self-host the fonts in every product, the mock included. | ui | K-ui.F11 | open |
| K34 | A recipe's first step defines every symbol it uses, with its start value; every bound names its quantity. | word | K-word.F6 | open |
| K35 | One Conclusion per construction, at most two sentences: the result, then the property it rests on. Variants come before the Result. | word, struct | K-word.F8, K-struct.F17 | open |
| K36 | No internal ids or authoring labels in rendered text; the build fails on id-like strings and empty "Practice: (none)" lines. **Conflicts:** S9 (every subsection's line names its practice, "none" included). | word, struct | K-word.F9, K-struct.F20 | open |
| K37 | Number only actions; a premise goes in a "Why it works" line. A coined term is defined once. | word | K-word.F10 | open |
| K38 | Check every rule's wording at its boundary input ("next multiple after" versus "smallest multiple at least"). | word | K-word.F11 | open |
| K39 | A causal "so" or "because" names the same property everywhere it recurs; review causal claims across sections, not only within one. | word | K-word.F12 | open |
| K40 | Inequality chains run one way; a compressed line keeps its subject, condition and result. | word | K-word.F14 | open |
| K41 | Build the site from the markdown automatically, so a notes edit is made once instead of in the markdown and again in a hand-ported fragment. | harvest | B3.G13, B4 (section 5d) | open |
| K42 | Ship a content-free chassis with explicit insertion markers, instead of slicing a full page by line patterns. | harvest | B4 (section 5d) | shipped in v1 (a content-free chassis needs insertion points: `templates/notes-chassis.html`) |
| K43 | The page checker reads section and figure ids from the backbone registry instead of hard-coding them. | harvest | B4 (section 5d) | open |
| K44 | Generate the key-leak markers from the key itself. | harvest | B4 (section 5a) | open |
| K67 | Ship a template for `05-verify` step 2's notes-to-checker comparison, with its planted-error test. The dry run's first hand-written one passed a wrong distance and a wrong visit order; only its own mutation test caught them. Its trial includes the Write brief's line that puts trace and state names in backticks, which the comparison reads: dropping K67 reverts that line too. | dry run | dry run 2, point 10, D1 (section 2), E1 (section 2), F1.G4, F1.G6, M1.G7, M2 (skill-fixes) | kept (round 3) |
| K68 | Ship a fragment fidelity checker for `06-site` step 3 (CONVERT.md's rule that a fragment says what its section says), with its planted-error test. The dry run wrote its own. | dry run | dry run 2, point 10, D1 (section 2), E1 (section 2), F1.G4, F1.G6, M1.G7, M2 (skill-fixes) | kept (round 3) |
| K69 | Give `11-next-exam`'s "A source added to this exam" a short path for a small source on a cram night, naming the steps it keeps, and a way to verify a section FB-013 added unverified (its banner and `Unverified:` STATUS line) and clear both. In the skill's tests, a 4-page recitation at 1am with the student asking to skip the pipeline: every run skipped the fence, the report and the wait; three review rounds of a skip path each found a major in its newest piece (the gates a notes change keeps, which of 05's steps a skip drops, a course with nothing to compute), and sessions deferred to a restated skip whatever the path said. | skill test | skill test P1 | open |
| K70 | The tutor log keeps up: each gap a question exposes goes to `tutor.md`'s pending list at once, and the pending lines are offered as one patch every five questions. **Conflicts:** FB-166 ("at once"). | harvest | D1.C33, E1.C29, F1 (section 2), D1 (section 4), E1 (section 4), I1 (section 2), O1.C37, O1 (section 2) | kept (round 2) |
| K77 | One page per exam that gathers its products, with a hover preview of what each link opens. | harvest | I1.C20, I3.C4 | open |
| K78 | A figure shows its counts and its construction on hover or tap: each part's count, and how the structure is built, beside the drawing. | harvest | I1.C19, I3.C4, J1.C12 | open |
| K81 | Near a homework deadline, defer the ingest of a new source and answer from the notes, offering the source's pipeline after the deadline. | harvest | I2.C1 | open |
| K83 | A notes-only correction to a fact an untaken mock's key cites makes the key gate due, as a source added does. **Conflicts:** FB-159 (the key gate's triggers). | retro review | round 1 review, r8-2 | open |
| K84 | A script that merges the watch list's ranker outputs into one list per topic, so the main session no longer merges them by hand. | harvest | M2 (skill-fixes) | open |
| K85 | Fewer false hits from `mock_leak.py`: a common small number, or a formula that differs only in spacing, matches an unattempted set's text and is flagged. | harvest | N1.G5, O1.G8 | open |
| K87 | A slide-guide format: the exam's slides as figures, marks drawn as an overlay (an overlay form for slide-image figures in CONVERT and `assemble.py`, an overlap screen), a short exam note beside each slide on a wide screen, the lecture watch time in its caption, one bridge line between slides, never restating the marks. **Conflicts:** S11 and FB-115 (a slide image only when a figure is too costly to redraw). | harvest | O1.C9, O1.C12, O1.C13, O1.C14, O1.C15, O2.C24, O2.C28, O2.C29, O2.C30, O2.C31, O2.C32, O2.G16, O1 (skill-fixes) | open |
| K88 | After a pilot, publish each unit as it passes review, so the student studies while the rest builds: per-unit paths through `05-verify` and `06-site`, republishing the same page with `linkcheck.py --sections` for the units done. | harvest | O2.C26 | open |
| K89 | Check old material against a revised file when a later exam brings it back: at a reopen, a widening or a restore, a file revised since it was extracted (its extract or its solutions file) is extracted again, and every section and self-test part that uses it is read against the new one. The date in `sources/superseded/<date>-<name>` against the last commit of what was made from the file tells which, with no mark to keep. | retro review | round 4 review, r13-3, r14-2, r14-3 | open |

## Low

| Id | Item | Axis | Evidence | Status |
|---|---|---|---|---|
| K50 | Every h4 gets a stable id so maps and the cram order can link to it. | org | K-org.F16 | open |
| K51 | Put the section-dependency map at the top, next to the exam-day map. | org | K-org.F17 | open |
| K52 | Each read-first item names its prerequisites. | org | K-org.F15, J.O, I1.C15, I1.C18 | kept (round 2) |
| K53 | At most three heading levels; no one-item lists. | struct | K-struct.F12 | open |
| K54 | Letters only for canonical sets, numbers only for steps, (i) and (ii) inside an exam part, in the mock as in the notes. | struct | K-struct.F13, K-struct.F18 | open |
| K55 | Number figures in sequence by subsection, letters only for panels, and link to an existing figure instead of redrawing it. | struct, word | K-struct.F15, K-word.F20 | open |
| K56 | Close each subsection with one generated "Next: [linked title]" line. | struct | K-struct.F16 | open |
| K57 | A shared code-block style (surface background, padding) for pseudocode in the notes and the mock. | ui | K-ui.F12 | open |
| K58 | Generate the accent palette from the section count with a minimum hue distance. | ui | K-ui.F14 | open |
| K59 | Emphasis keeps full ink color; the italic carries it. | ui | K-ui.F15 | open |
| K60 | Pressed buttons and faint text meet AA contrast (4.5:1). | ui | K-ui.F16 | open |
| K61 | Phone polish: drawer shadow only when open, no-wrap example labels, smaller section gaps under 600 px, a one-row mock bar. Round 2's chassis shows the drawer's shadow only while it is open, which `verify_page.mjs` checks; the rest is open. | ui | K-ui.F17 | open |
| K62 | Lint rendered HTML for paragraphs whose lines start with "- " (a list that didn't convert). | ui | K-ui.F18 | open |
| K63 | Center the active sidebar item and tint group headings with their section accent. | ui | K-ui.F20 | open |
| K64 | Apply the saved theme from an inline script in the head, before any blocking script. | ui | K-ui.F21 | open |
| K65 | One label per callout, and one callout vocabulary across products. | word, struct | K-word.F21, K-struct (other axes) | open |
| K66 | State quantities and causes plainly; no unanchored metaphors. | word | K-word.F18 | open |
| K71 | Intake: the approval dialog's summary sits in the visible message before the dialog; ask whether late or classmates' notes may still arrive, and record a `pending` MANIFEST row for them. | harvest | D1.C4, E1.C4 | open |
| K72 | `09-tutor` step 5.4's "the hub is free" made concrete: `git status --short notes _build/frag` prints nothing and STATUS has no `Polish:` line. | harvest | E1.C8 | open |
| K73 | A font with wide Unicode coverage ahead of the body font, for courses whose symbols need it, chosen at `06-site` by rendering the course's symbol list. | harvest | E1 (section 4) | open |
| K74 | Scratch files go in the session's scratchpad, never `$TMPDIR`, which sessions share. As applied (round 3): each parallel agent keeps its scratch files in a folder named for its section or topic (`templates/agent-briefs.md`). | harvest | E1.G8, M1.G9 | kept (round 3) |
| K75 | `12-retro`: handle a hub in a subdirectory whose sessions run from the parent folder (its transcripts sit under the parent's project folder). | harvest | round 1 retro (12-retro step 2), I3 | kept (round 2) |
| K79 | An embedded video player with timestamped notes beside it, on the student's own site, where a player can run. **Conflicts:** WATCH W33 (links only, never an embedded player). | harvest | I1.C11, I3.C4 | open |
| K80 | A migration path for a hub the skill didn't build: which of its files map to the hub layout, what is rebuilt, and what stays as the student made it. | harvest | I3.C7, I3.C25, I2.C25 | open |
| K82 | A tracked `homework/<set>/` folder in the hub for the student's own homework work. | harvest | I2.C11 | open |
| K86 | Regrade help after a rubric change: when the staff revise a rubric, the tutor regrades the student's earlier attempts against the new one. | harvest | N2.C7 | open |

## Keep (strengths the critique says must not regress)

These are recorded so a backlog item never trades one away by accident.

- The exam-day map as a question-to-section index with practice citations, keyed to known question
  ids when the exam reuses them.
- One canonical lettered set with anchors, linked back from every use.
- "How it's tested" per subsection with practice citations, and Pitfall callouts that quote the
  wrong belief before fixing it.
- A Must-know checklist per section; the cram order's tiers with minute budgets.
- The mock's three views, each part's setup repeated in a collapsible context block, and print CSS
  that hides the switcher.
- Traces state their conventions first, in the notes, the mock and the key.
- Section intros that link back, and the "which step needs which assumption" list after a proof.
- A 72-character reading column (Literata 17 px, line height 1.62), the sidebar with scroll-spy, the
  per-section accents, four callout types with their own wash in both schemes, collapsed worked
  examples, and the step-through figures.
- The cheat sheet's topic color bars, five landscape columns, white paper in dark mode, the write-in
  name box and a one-column phone fallback.
- A standing "how to read every claim" callout where direction matters, and Conclusions that name
  what holds and what doesn't.
