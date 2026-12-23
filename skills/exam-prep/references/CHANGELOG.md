# Changelog

Baseline as of 2026-12-22; changes only via `12-retro`.

One entry per round, oldest first, each written by that round's retro. A hub's copies of the
templates carry the `Baseline as of` date they were copied at; `11-next-exam` compares it with the
skill's and reads the entries since then to say what changed.

Each entry: `## Round <n> (<date>)`, then

- **Files:** each file the retro changed, with its new baseline date where it carries one;
- **Changes:** one line each, `<id>: <what changed, in a few words> (<evidence ids>)`;
- **Retired:** each id struck through, and why;
- **Backlog:** each row kept, dropped or picked for the next round, with its new status.

No quote, course name, person's name or outcome goes here: those stay private, behind the
evidence ids.

## Round 0 (2026-10-20)

- **Files:** every file of the skill, baseline 2026-10-20.
- **Changes:** the first version, built from two completed runs (sources A and B) and the session
  that planned run B (H): the rules in `feedback-log.md` (FB-001 to FB-190), the tool lessons in
  `lessons.md` (L01 on), and the critique's findings, unapplied, in `backlog.md`.
- **Retired:** none.
- **Backlog:** every row `open` but K42 (`shipped in v1`).

## Round 1 (2026-11-10)

- **Files:** `SKILL.md`, `references/CHANGELOG.md`, `references/backlog.md`,
  `references/feedback-log.md`, `references/lessons.md`, `templates/CHASSIS.md`,
  `templates/CONVERT.md`, `templates/MANIFEST.md.tmpl`, `templates/STYLE.md`,
  `templates/agent-briefs.md`, `templates/backbone.md.tmpl`, `templates/cram-order.md.tmpl`,
  `templates/hub-CLAUDE.md.tmpl`, `templates/notes-chassis.html`, `templates/PLAN.md.tmpl`,
  `workflows/00-intake.md`,
  `workflows/01-ingest.md`, `workflows/03-backbone.md`, `workflows/04-write.md`,
  `workflows/05-verify.md`, `workflows/06-site.md`, `workflows/07-cheatsheet.md`,
  `workflows/08-practice.md`, `workflows/09-tutor.md`, `workflows/10-polish.md`,
  `workflows/11-next-exam.md` and `workflows/12-retro.md`, each baseline 2026-11-10;
  `templates/compare-notes.py` and `templates/fidelity.py`, new, baseline 2026-11-10;
  `templates/verify-mock-key.py`, baseline 2026-11-10;
  `templates/chassis-shots/`, regenerated, with a new `-key` shot at each width and the 12
  `-review` shots of the Review view (`1280-light-review-*` and `390-dark-review-*`: top, map,
  key, wex and two subsections);
  `scripts/assemble.py`, `scripts/cram_check.py`, `scripts/extract_check.py`,
  `scripts/linkcheck.py`, `scripts/mock_leak.py`, `scripts/pw.mjs` and `scripts/verify_page.mjs`,
  which carry no date.
- **Changes:**
  - C1: the rail scrolls itself, never the page, so a long jump lands in WebKit (E1.C12, E1.G13,
    D1.C19). At the page's bottom the scroll-spy marks the last section (the source key) active,
    and `verify_page.mjs`'s `-key` step checks it.
  - L25: `scrollIntoView` cancels a smooth jump in WebKit only; `verify_page.mjs` runs the long
    jump there, and `--no-long-jump` skips it in the skill's own tests (E1.C12, E1.G13, D1.C19).
  - FB-014: a skill-file bug found in a hub is fixed or worked around there, logged in
    `_build/logs/skill-fixes.md` for the retro and offered to the other open hubs; hard rule 13
    (E1.C11, E1.C13, D1 (section 2), F1 (section 2)).
  - FB-109: `05-verify` step 3b, a cold reader per two or three sections, and its brief, counted
    in PLAN.md's 05 roster row (D1.C6, D1.C7, D1.C8, D1.C9, D1.C10, D1.C11, D1.C12, D1.C13,
    D1.C15, D1.C31, E1.C22, E1.C23, E1.C24, E1.C25, E1.C26, E1.C30, F1.C9, F1.C11, F1.C13).
  - FB-123: every citation links to its row in the page's source key, built by `assemble.py` from
    MANIFEST.md's Notes (what it is, up to a `;`), its new optional By column and the file name;
    `linkcheck.py` fails an unlinked citation (E1.C10, E1.C11, D1.C20).
  - FB-143: with no sheet allowed, the notes page's Review view, a toggle that shows the parts
    the notes tag `.rv` within the minutes of reading the student picks at intake, which
    `assemble.py` holds it to; `08-practice`'s "Changing the notes or a sheet" lists each published
    product and what a change does to it (E1.C17, E1.C18, E1.C21, F1.C3, F1.C5, F1.C8).
  - FB-158: the cram night opens with the notes page and mock links, a tier defined, and what is
    already read skipped (E1.C5, E1.C6, D1.C22).
  - FB-159: the cram night offers an Ed re-pull, and a key gate before each attempt (`08-practice`
    step 8.1) sends one background `writer` to recheck the untaken keys when the key checker fails,
    a leak check (the notes, the mock and final sheets, the mock pages, the cram order) hits a leak
    part, or a source or reference changed after the mock's `Key checked:` line; it reports part
    ids only, and skips a part that needs rewording. The student chose opening the keys over the
    spoiler risk a review logged (D1.C23, E1.C15, E1.C19, E1 (section 2)).
  - FB-191: before each publish after a notes change, `mock_leak.py --questions` checks the notes
    against every unattempted question set, and held passages wait in `_build/held.md` until the
    set is attempted (D1.C26, D1.C28, D1 (section 2), E1 (section 4), F1 (section 2)).
  - FB-192: tutor chat writes symbols as Unicode or plain text and coins no label; `09-tutor` step
    5.1 answers a definition from what it knows first, then checks the notes (D1.C14, D1.C16,
    D1.C17).
  - S33: each subsection states its depth label, carried by the notes, the cram order (checked by
    `cram_check.py`) and the exam-day map; a Must-know list ends with what is memorized and what is
    provided; FB-064's Home gains it (F1.C12, D1.C5, D1.C21, E1.C14, E1.C20, E1.C29).
  - FB-043: the exact `sha256sum` command before an original is deleted (D1.C27).
  - FB-089: notation the staff's own sheets use wins over a hub's own conventions, and the
    backbone's Conventions block lists each notation with its staff source (E1.C7).
  - FB-164: the definition-first answer, evidence only (D1.C30, E1.C28).
  - FB-052: `extract_check.py` reads an `.html` source with no slides container as text (D1.G5).
  - FB-154: `mock_leak.py` prints its result lines on stdout, usage errors on stderr (E1.G7).
  - FB-117: `verify_page.mjs` exits 2 on a page with step-throughs and no `--steps` (E1.G10,
    D1.G8).
  - K67, K68: `templates/compare-notes.py` and `templates/fidelity.py`, each with a self-test,
    copied by `05-verify` step 2 and `06-site` step 3; with K67, the Write brief puts trace and
    state names in backticks, as the comparison reads them, so dropping K67 reverts that line (D1
    (section 2), E1 (section 2), F1.G4, F1.G6).
  - K02: `assemble.py` renders the cram order into the notes page's exam-day map on every build,
    the map then open, and refuses a hand-written one; step 7.4 rebuilds and republishes the page
    (E1.C5, E1.C6, D1.C22).
- **Retired:** none.
- **Backlog:** K02, K67, K68 `trying (round 2)`; K70 to K75 `open`.

## Round 2 (2026-11-12)

- **Files:** `SKILL.md`, `references/CHANGELOG.md`, `references/backlog.md`,
  `references/feedback-log.md`, `references/lessons.md`, `templates/CHASSIS.md`,
  `templates/CONVERT.md`, `templates/MANIFEST.md.tmpl`, `templates/PLAN.md.tmpl`,
  `templates/STYLE.md`,
  `templates/agent-briefs.md`, `templates/backbone.md.tmpl`, `templates/cram-order.md.tmpl`,
  `templates/hub-CLAUDE.md.tmpl`, `templates/mock-page.html`, `templates/notes-chassis.html`,
  `workflows/00-intake.md`, `workflows/01-ingest.md`, `workflows/02-extract.md`,
  `workflows/03-backbone.md`,
  `workflows/04-write.md`, `workflows/05-verify.md`, `workflows/06-site.md`,
  `workflows/07-cheatsheet.md`, `workflows/08-practice.md`, `workflows/09-tutor.md`,
  `workflows/10-polish.md`, `workflows/11-next-exam.md`, `workflows/12-retro.md`,
  `templates/verify-selftest.py` and `templates/verify-set-key.py`, each baseline 2026-11-12;
  `templates/WATCH.md` and `templates/videos-addon.html`, new, baseline 2026-11-12;
  `templates/chassis-shots/`, regenerated, with new `-pin` and `-review-pin` shots and two new
  figure shots (`-fig-1-slide`, `-fig-2-triangle`) at each width;
  `scripts/videos.py` and `scripts/verify_videos.mjs`, new, and
  `scripts/assemble.py`, `scripts/coverage_check.py`, `scripts/cram_check.py`,
  `scripts/extract_check.py`, `scripts/mock_leak.py`, `scripts/mockpage.py`,
  `scripts/verify_page.mjs`, which carry no date. Outside the skill, the tests
  `tests/exam_prep/test_agent_briefs.py` and `test_videos.py`, new, and `test_assemble.py`,
  `test_coverage_check.py`, `test_cram_check.py`, `test_extract_check.py`, `test_linkcheck.py`,
  `test_mock_leak.py`, `test_mockpage.py`, `test_set_key.py`, `test_skill_files.py`,
  `test_verify_page.py` and `test_verify_templates.py`, with their fixtures, changed with them.
- **Changes:**
  - FB-124 and L26: the theme chrome, CHASSIS C2 (themed scrollbars, an opaque page track), C3
    (a fixed theme icon with no words) and C4 (full screen where granted, the F and T keys), on
    the notes page and the mock page, judged inside a light-scheme parent frame; `verify_page.mjs`
    checks it on both (I3.C9, I3.G10, I2.C32, J1.C5, J1.C6, J1.C7, J1.C9, J1.C10, J1.G6).
  - FB-111: every section's own dark-mode highlight band, set by `assemble.py` (J1.C11, I3.C9).
  - FB-015: a check new to the skill passes an existing hub's form with a warning naming the pass
    that upgrades it: a cram order with no depth labels, a backbone with no `Diagram-taught`
    lines, or a backbone section marked `Diagram-taught: pre-S11` (a reopened hub's older
    sections, which `11-next-exam` marks, or those a partial `10-polish` figure pass leaves, which
    it marks; a covering figure pass sets `yes` or `no`) builds with a WARN
    (I3.C8, I3.G8, J1.G5, I1 (section 2)).
  - FB-123: citation codes now match their MANIFEST.md row in any case, silently, the source key
    keeping the row's spelling (I3.C8).
  - FB-056: official solutions move out of the extracts into `_build/solutions/`,
    `_build/solutions/<name>.md` beside each extract `_build/extract/<name>.md` that needs one,
    holding one block per question part of the set plus an answers doc's page blocks (`02-extract`, "The
    solutions file"). The set's extract agent writes it, or, for an answers file that solves
    several sets, that file's own agent writes each set's part blocks in that set's file, plus its
    own pages, in full, in `_build/solutions/<doc id in lower case>.md` (hard rule 6: an agent may
    write several files, and no file is written by two agents). Every solutions block has one home
    file: a set's part or stem blocks beside its extract, an answers file's page or section blocks
    in the one set's file it solves or, when it solves several, in its own file, and a self-keyed
    doc's key blocks beside its own extract; a set's home is the file beside each extract holding
    any block of it, a page, section or slide block included, and a block whose set no extract
    holds fails `NO HOME FILE`. MANIFEST.md gets a Key column, which
    `01-ingest` writes after looking at the file and `extract_check.py` reads whole: `for HW1,
    HW2` for a separate answers file, `pp. 7-9, 11` or `p.N`, `inline`, or `sections: Marking
    scheme, Answers` for a source without pages, whose key sections are the blocks with exactly
    those locators. Only those pages or sections go to the solutions file, and a past exam's
    cover, rules and formula sheet stay in the extract. Notes are free text that nothing parses.
    `extract_check.py` checks the pairing and fails a solution or answers page left in an
    extract, a block outside its home file (`WRONG SOLUTIONS FILE`), and a Key
    cell that is missing, unread, names no doc, names its own row, sits on a row without
    answers, names sections on a paged doc, pages on an unpaged one or a section with no block
    (`NO KEY`, `UNREAD KEY`, `KEY NAMES NO DOC`, `KEY NAMES ITS OWN DOC`, `KEY WITHOUT ANSWERS`,
    `SECTIONS KEY ON A PAGED DOC`, `PAGES KEY ON AN UNPAGED DOC`, `KEY SECTION NOT FOUND`); a
    locator naming a key section followed, after any spaces, by nothing, a character that is no
    letter or digit, or `Q` and a digit is key material (`Key formulas` under `sections: Key` or
    `Marking scheme 2` is not), and so is one naming a key section whatever page reference it
    carries (`[PE3 Marking scheme p.2]`); a Key name with a page reference (`sections: Answers
    p.4`) matches its block. It warns on an
    `Answer:` line in a solved doc's extract, and `extract_check.py --parts` feeds `05-verify`'s
    PARTS (FB-100). A set's attempt is recorded in that set's own row only, `no, attempted
    YYYY-MM-DD` (no key of its own) or `yes, attempted YYYY-MM-DD` (a doc holding its own key);
    a separate answers file's row stays `yes`, since it may solve several sets, and the notes
    quote a set's official solution only once its own row says `attempted` and every set its
    answers file solves is attempted. `05-verify` step 5's questions check reads every unattempted
    set's official text (its file list is below), and every hit is a blocker. An erratum's corrected value sits in its part's solutions block, and the
    backbone names its doc and part only. Answer-blind briefs read the extracts and never open
    `_build/solutions/`; the writers, section reviewers, checker and tutor read both. An older
    hub's extracts with solutions inline, or its answers notes in Notes, aren't supported
    (I3.C18, I3.G9, I2.G10).
  - FB-055: a value still illegible on a 300 dpi crop is written `(illegible at 300 dpi:
    <what>)` by the main session, which `extract_check.py` lists by file and line without
    failing, noted in STATUS and asked once no `Build running` line stands; the value the
    student gives replaces the mark, then `extract_check.py` and the self-test rerun, and until
    then the self-test skips that part, naming the mark (round 9 and round 10 reviews).
  - FB-191: `mock_leak.py`'s questions mode drops only the extract brief's own note lines (a
    `Pages:` line of cites alone, `**Shape:**`, `**Conventions:**` and the closing `Coverage:`
    line), so question text on any other `Pages:` or `Coverage:` line is checked (round 6 review).
  - FB-056 and FB-191: the questions check is one command at every site, `mock_leak.py --hub .
    --pages <page>...`, which builds its own file list, so no site lists files by hand: the
    question files are every extract holding a block of an unattempted set, every existing home
    solutions file of one, and a multi-set answers file's own file while any set it solves is
    unattempted, and every other extract is allowed. `extract_check.py --leak-files` prints that
    list, and with no unattempted set the check prints `QUESTIONS OK: no unattempted set` (round
    17 review).
  - FB-191 and FB-056: the questions check reads the sheets too: `mock_leak.py --hub .` takes no
    page and reads every page under `notes/` and the files directly in `cheatsheet/` (a finished
    exam's frozen archive, `cheatsheet/<exam-slug>/`, is skipped), so `07-cheatsheet` runs it
    before a sheet is published or printed and a change to a sheet reruns it; a missing or
    unreadable MANIFEST.md makes it exit 2; `09-tutor` checks a held passage alone (`--pages
    _build/held-check.md`) before offering it back (round 18 review).
  - FB-191 and FB-056: the questions check requires an extract: it reads extracts and solutions
    files only (one exception came later, below), and an unattempted set with no block in any extract, or an answers file that
    solves one with no block in any solutions file, makes it exit 2 (`no file holds <DOC>, ...;
    extract it, then rerun`), so `09-tutor` step 6 extracts late official solutions before the
    next check. `11-next-exam`'s "A source added unverified", which can't extract, refuses an
    unattempted set or an answers file that solves one and sends it to "A source added"; it still
    takes lectures, readings and attempted sets. `05-verify` and `08-practice` list every exit 2
    cause with its fix: MANIFEST.md, a file the check reads that isn't UTF-8 (named), `no page
    found` and a set with nothing extracted (round 19 and 20 reviews).
  - FB-013, FB-056 and FB-191: an Unverified row's Key cell gets the Key checks that read
    MANIFEST.md alone, and an Answers `yes` row whose Key cell is empty or unread counts as an
    unattempted set, so the check exits 2 until that cell is fixed and the doc extracted.
    `11-next-exam`'s unverified path judges a doc by the MANIFEST.md row it will write, as
    `extract_check.py` counts sets (a recitation with its solutions inline is one), and any other
    question doc the student hasn't attempted, Answers `no` included, which the script counts only
    once a `Q` block of it is extracted; it refuses such a doc as
    an ending that adds nothing (logged on the `Skip asked` line, the `/clear` line while a mock
    is untaken), and a second ask for a doc the skip isn't open to runs "A source added"; a late
    set's undo runs on that path only for an attempted set (round 21 review).
  - FB-056 and FB-191: the questions check also reads the rendered text of an unattempted set,
    or of an answers file that solves one, whose File is neither a PDF nor a reveal deck (a Word
    file, a plain course page: `_build/text/<doc>.md`, or a non-deck `.html` page's own file),
    beside its extract and never in its place, so it still needs the extract (Hayden,
    2026-11-13).
  - FB-056: an answers file solves only in-scope sets: a Key cell `for ...` naming a `pending`,
    `reserved` or `out` set fails `KEY NAMES A SET NOT IN SCOPE`, fixed by dropping the set from
    the cell and cutting its pages from the answers file's Scope, or by giving the answers file
    the set's Scope (a `pending` set's answers file waits with it); a stem or part block labelled
    with the answers file's id fails `ANSWERS FILE ID ON A QUESTION` (round 17 review).
  - FB-193: each cram row names its needs, and the cram order gets a Read already line, which
    `cram_check.py` checks (J.O, I1.C15, I1.C18).
  - FB-194: the watch list: `templates/WATCH.md`'s rules W1 to W39, `videos.py`,
    `verify_videos.mjs`, `08-practice`'s "Watch list", intake question 6 (and the reopen's
    question 7), PLAN.md's line and three briefs; the rankers search and judge in two parts and
    the main session fetches between them (L07, L02), in a build with `allowed_domains` only,
    into a fetch log started fresh each run; a gap wave writes its own `-gaps` candidate and
    ranking files, which the merge and the cut-loss reviewer read too, and a rerun in the same
    exam takes the last run's candidate, ranking and annotation files and merge log out first,
    so neither reads them as its own; `11-next-exam` step 5
    archives it with the finished exam and lists its URL under `Earlier exams:`, so a new run
    publishes to a new URL; run alone it waits while a `Build running` line stands, a polish
    pass's included, never on a finished pass's `Polish:` line (hard rule 1); L72 to L75 are its tool lessons, which W36 to W39 cite
    (I.O, I1.C5, I1.C6, I1.C7,
    I1.C9, I1.C13, I1.C14, I1.C15, I1.C16, I1.C17, I1.C18, I1.C25, I1.C26, I3.C2, I3.C3, I1.G4,
    I1.G5, I1.G6, I1.G7, I3.G7).
  - FB-144, FB-145, FB-146: the sheet's index, its figure pass with every axis labelled, and its
    prune list, which the stage never asks in any run (hard rule 1): its STATUS line is asked
    once a stage run alone has ended, or at `08-practice` step 8's opening; FB-141 drops the cram order's map of the sheet, which the index replaces (I.O,
    I1.C21, I1.C22, I1.C23, I3.C5).
  - FB-164, FB-192: tutor answers short by default in labelled bullets, symbols defined at first
    use, an overloaded letter named apart, no LaTeX delimiters or HTML tags in chat (J1.C4, I1.C10,
    I1.C24, I1.C25, I1.C27, I1.C28, I2.C13, I2.C14, I3.C3).
  - FB-166, FB-160: a gap goes to the tutor log at once as a `proposed` line, offered with the
    others as one patch every five questions; a pointer names the page's section, never a file
    line (I1 (section 2)).
  - FB-195: a declined mock, `08-practice` step 8 and `07-cheatsheet`'s final sheet; at a reopen,
    `11-next-exam` step 5 moves its STATUS line to the archive with the attempts and takes out
    the round's other lines waiting for the student (the prune list's, the set minutes', the
    figure shortlist's) (I1.C2, I3.C1).
  - FB-158: the cram night names the one sheet to print, and the cram order's Tonight section is
    the exam-morning card; intake question 4 asks the room and what is banned, and so does the
    reopen's (I1.C1, I1.C29, I3.C24).
  - FB-182: the graded previous exam read once into a shape file at a reopen (the one `out` row
    PLAN.md's Sources line lets a session open), and the tutor log's Patterns labelled one-exam
    evidence (I3.C13, I3.C17, I3.C26, I2.C26, I2.C27, I3.C14, I3.C15, I3.C16).
  - FB-071: section reviewers check the notes' wording against the answer files (I3.C20).
  - FB-159: a staff post that states only the exam's format is no source added (I3.C11).
  - FB-118 and L30: STATUS records each artifact's owner and sharing state; a URL that can't be
    updated gets a new private artifact, and the old one is marked stale (I3.C6, I2.C29, I2.C32,
    I2.G1, I2.G2, I3.G5).
  - FB-095: `assemble.py` refuses only tool-call markup, a feedback-log id in parentheses and a
    CHASSIS id right after `CHASSIS` in the notes, and only warns on a bare STYLE, lesson, backlog
    or CHASSIS id, one after `rule` among them, which a course writes for its own things, so a
    rebuild never fails on course text (FB-015); STYLE S16, `04-write` and the Write brief say so
    (J1 (section 2)).
  - FB-094 and FB-075: STYLE S34, the concise box (CONVERT's box, CHASSIS C6, the Review view
    shows each box untagged and counts it toward its minutes, `07-cheatsheet` setting measured
    minutes when the boxes alone pass them, a build's set minutes asked at `08-practice` step 8's
    opening, a stage run alone's once it has ended, a rebuild's after step 8.4 at once, intake question 5 and FB-143 saying so, `10-polish`'s
    box pass, the briefs), and S18 reworded "Concise, never
    compressed" (I1.C10, I3.C3, J1.C4, I2.C13, I2.C14, I2.C15, I1.C24).
  - FB-062, FB-115 and FB-125: STYLE S11 widened to diagram first, `03-backbone` step 5's sweep
    and `Diagram-taught` lines (its shortlist logged in STATUS as one `Figure shortlist:` line,
    and the rows of the sections each run swept in `_build/logs/figures.md`, the rows still
    waiting kept, while the build's or `11-next-exam`'s source
    path's `Build running` line stands, and shown to the student when run alone or in a
    `10-polish` figure pass, offered at `08-practice` step 8's opening or, after `Stage 08 built`, at
    the source path's step 5 report), intake's and
    PLAN.md's Figures default (a step-through for every drilled trace), `coverage_check.py`'s
    figure floor, CONVERT's slide-image figure (its crops in `_build/img/`, gitignored as renders
    under hard rule 5, FB-011, the line added to an older hub's `.gitignore` before the first crop
    at `04-write` step 4.5, a file already tracked under a line `11-next-exam` step 5.2 adds taken
    out of the index, and a stopped source's crops deleted with its renders), `10-polish`'s
    figure pass (which can cut a figure the build drew, and takes the rows it settles out of the
    log and the STATUS line's count), and CHASSIS C5, a linked figure pinned in a panel (F.O,
    J1.C12, I1.C19, I1.C21, I1.C22, I3.C5, F1.C4).
  - FB-061: `coverage_check.py` reads a dotted sub-part (J1.G4).
  - L22: intake records the Playwright path on the hub CLAUDE.md's Tools line (I1.G3, I2.G12,
    I3.G3).
  - L76: on WSL a file opens for the student with `explorer.exe` and `wslpath -w`, sandbox off,
    its exit status 1 normal (I1.C3, I1.G12, I2.C21, I2.G6).
  - K75: `12-retro` step 2 takes a parent folder's transcripts with their own window, filtered by
    content (a shard kept only when it names the hub, each drop logged); step 3 gives a hub with
    long records a records-only reader, spawned beside its shard readers, which then skip the
    records (round 1 retro, I3).
  - The chassis: the column gets room at its foot so the last subsection reaches the spy line,
    and the closed drawer drops its shadow (part of K61).
  - SKILL.md: the watch list in the stage map, `_build/solutions/`, `_build/img/`,
    `_build/watch/` and `_build/videos/` in the hub layout, and the solutions files in hard
    rules 4 and 6.
- **Retired:** none.
- **Backlog:** K26, K52, K70 and K75 `kept (round 2)`; K02, K67 and K68 `trying (round 3)` (no hub
  had them this round); K29 and K61 stay `open`, each partly covered (CHASSIS C3, the drawer's
  shadow); K77 to K83 new and `open` (I1.C20, I3.C4, I1.C19, J1.C12, I1.C11, I3.C7, I3.C25,
  I2.C25, I2.C1, I2.C11, round 1 review, r8-2).

## Round 3 (2026-12-11)

- **Files:** `SKILL.md`, `references/CHANGELOG.md`, `references/backlog.md`,
  `references/feedback-log.md`, `references/lessons.md`, `templates/CHASSIS.md`,
  `templates/CONVERT.md`, `templates/MANIFEST.md.tmpl`, `templates/MOCK.md`,
  `templates/PLAN.md.tmpl`, `templates/STYLE.md`, `templates/WATCH.md`,
  `templates/agent-briefs.md`, `templates/backbone.md.tmpl`, `templates/cheatsheet.html`,
  `templates/cram-order.md.tmpl`, `templates/hub-CLAUDE.md.tmpl`, `templates/mock-page.html`,
  `templates/notes-chassis.html`, `workflows/00-intake.md`, `workflows/01-ingest.md`,
  `workflows/02-extract.md`, `workflows/03-backbone.md`, `workflows/04-write.md`,
  `workflows/05-verify.md`, `workflows/06-site.md`, `workflows/07-cheatsheet.md`,
  `workflows/08-practice.md`, `workflows/09-tutor.md`, `workflows/10-polish.md` and
  `workflows/11-next-exam.md`, each baseline 2026-12-11;
  `templates/compare-notes.py` and `templates/fidelity.py`, baseline 2026-12-11;
  `templates/chassis-shots/`, its 38 shots regenerated;
  `scripts/notes_size.py` and `scripts/watch_fetch.py`, new, and `scripts/assemble.py`,
  `scripts/cram_check.py`, `scripts/extract_check.py`, `scripts/mock_leak.py`,
  `scripts/mockpage.py`, `scripts/verify_page.mjs` and `scripts/videos.py`, which carry no date.
  Outside the skill, the tests `tests/exam_prep/test_notes_size.py` and `test_watch_fetch.py`,
  new, and `test_assemble.py`, `test_cram_check.py`, `test_extract_check.py`,
  `test_mock_leak.py`, `test_mockpage.py`, `test_verify_notes_templates.py`,
  `test_verify_page.py` and `test_videos.py`, with their fixtures, changed with them.
- **Changes:**
  - FB-096 and S35: length follows depth, a word cap per depth label whatever the hours (Know
    cold 900, Use 600, Recognize and Not on <exam> 150) and a section ceiling from the caps and
    PLAN.md's `Notes:` minutes; `notes_size.py` sets the ceiling against the capped subsections'
    summed words, the Must-know list and every `Not on <exam>` subsection left out (the backbone's
    caps sum leaves them out the same way), and reports what runs over; `04-write` step 4 sends
    a section, or a Know cold, Use or Recognize subsection, more than 15% over back to its writer,
    and reports a `Not on <exam>` subsection over its cap as a note (FB-121); the Depth cell,
    `Words:` line and 15% gates hold only for the sections a run writes, an older section on a
    reopened hub measured and reported until `10-polish`'s new `length` pass rewrites it (on the
    student's ask, offered once after a reopen's build: it labels the subsections, sets the
    ceilings, measures a scratch copy and cuts by S35's rule, never a `Not on <exam>` subsection),
    an older unlabelled subsection weighing 1 in the reading-minutes share until then; the
    ceilings share 90% of the `Notes:` minutes' words (Know cold 3, Use 2, Recognize 1, Not on
    <exam> 0), the other 10%, an unmeasured starting value, left for the intros, Must-know lists
    and `Not on <exam>` subsections read on top (`03-backbone` step 2, the backbone template);
    a Recognize subsection is its Depth line, its box and its How it's tested line in FB-094's
    row, S34, S35, the Write brief, the section reviewer and `04-write`, as S9 and S33 require; the backbone lists at most S35's count of
    worked examples per depth label, a second for Know cold only when the student asks; `11-next-exam`
    asks a reopen's reading time for its `Notes:` line, which the plan template's Decisions lead
    names beside intake's question; and `assemble.py` prints the Review view's
    minutes (M.O, N.O, M1.C12, M2.C4, M2.C8, I.O). The length pass lists each worked example it
    would cut by its `ex-` id; for an approved cut the main session takes the id out of the
    backbone's `Worked examples:` line first, then, in a course with a checker, the example out of
    `_build/verify/examples.py`, and reruns it to rewrite `examples.out.md` (it refuses while the
    backbone lists the id); both checker files join the pass's paths, step 5.4 runs
    `compare_notes.py` in a course with a checker, and the fidelity
    reviewer takes the cut id as no finding. The scan greps the notes for `#<ex-id>` and lists
    each line outside the cut example's own section file that links to it; step 5 rewords each
    such line as it does one pointing at a cut figure (by that file's writer, else by the main
    session), and step 7's report names each, so `linkcheck.py` passes at step 5.4's rebuild. The Polish brief's LENGTH variant carries the
    approved Depth labels and adds them. The pass reports the Review view's new minutes from
    `assemble.py`, keeps PLAN.md's `Review view:` line and retags to fill the freed budget; its
    default scope takes a section over its ceiling too (`11-next-exam`'s offer the same); its
    scratch copy keeps the hub's paths, which `notes_size.py` reads. S35, FB-096's row and the
    Write brief's Length line say a Know cold subsection holds its one worked example when the
    backbone lists one, since the backbone lists at most S35's count and a definition may list
    none; and `10-polish` says the checker's rerun is needed since otherwise `compare_notes.py`
    fails on the cut id (it read as the no-checker branch before).
  - FB-196: staff review material ranks the cram order and the Review view's tagging; a
    generated mock never ranks, and a staff review source added later re-ranks both (M.O,
    M2.C16, M2.C2, M2 (skill-fixes)). The cram order's intro and the cram night's tier line name that ranking, and
    a graded exam's shape file only re-weights the How it's tested ranking, never above the staff
    review material (`11-next-exam` row 08); the row's Home gains `t:cram-order`, the template
    whose intro names it (a staff review session's or a staff topic list's topics, a staff practice
    exam's points per minute, else points per minute); the Review view's tags follow the cram
    order's rows once it exists.
  - FB-197: the cram order's short plan, `## Short plan (<M> min)`, M at most 75, replaces the
    `**Out of time?**` line; `cram_check.py` checks it and warns on an order with only the old
    line, `assemble.py` shows it first in the map's cram block, and `10-polish` converts an old
    order, its audit included; FB-157 keeps the tiers. A cram row that links a `-must-know` id
    carries no depth label, and `cram_check.py` warns once on one that carries one
    (`MUST_KNOW_LABEL`), naming `10-polish`'s box pass, and the map drops it; `10-polish`'s
    opening lists it with the other build warnings that name a pass, four of them now; a link title in
    double quotes passes only on a line the map leaves out (the intro, `## Tonight`); CHASSIS.md's cram
    block matches `06-site` step 4, the short plan first (M.O, M2.C15). `10-polish` converts an
    old order by `08-practice` step 7's items 1 to 3 and step 5.4's rebuild, its republish left to
    the pass's step 7.1. The row's Home names `06-site` and the chassis too.
  - FB-198: generated mocks only on request, PLAN.md's `Mocks: none: built on request` by default;
    intake names the timed practice, which gets a `**Then timed practice:**` line in the cram
    order (`Timed practice: none: <why>` drops the line), and with no mock the hub runs as when
    every mock is declined (FB-195); a later ask for mocks runs `08-practice` step 1's open-patch
    check, which adds the stage's `Build running` line, then steps 2 to 6, then step 7's handoff with
    no watch list rerun: PLAN.md's second sheet only with mocks, a reopen's exam gets
    mocks only on request, and space a scope cut frees is refilled with none pending (FB-140).
    PLAN.md's `Timed practice:` line lists both the staff practice papers and the sets the student
    hasn't attempted, the staff papers first, each group the most exam-like first (`none: <why>`
    only when neither exists), and the cram order gives one line, after the last reading tier, to
    the first set the line lists whose MANIFEST.md row isn't `attempted` (none left, no line); the
    plan template gives that rule in its Decisions lead, so a filled line holds only its list or
    `none: <why>`; the cram order's line says to bring the paper and the misses back (`00-intake`,
    the plan and cram order templates, MOCK.md's opening and `08-practice` say so alike). Its Done when asks for the
    line unless PLAN.md's is `none` or every set it lists is attempted; the main session checks
    the line's set and place itself, since `cram_check.py` accepts practice lines anywhere
    (FB-015). The student brings the timed practice's paper and misses back, and on their word
    `08-practice` step 8.6 records the set attempted, moves the sections the misses point at, and
    moves the line on to the next set not `attempted`, in the old line's place after the last
    reading tier or after the new Misses tier when that tier is the last (none left, the line is
    deleted);
    `cram_check.py` skips the notes-link checks over a mock or timed practice line's whole
    paragraph (it ends at a blank line, a heading, a numbered row or another `**Label:**` line,
    and each link stays on one line); step 8.6 runs only item 4's move, the card left
    as it is, since a timed practice builds no final sheet (M.O, N1.C33,
    N1.C37, N2.C14, N2.C30, M2.C25, D.O, E.O, F.O, I.O, J.O).
  - FB-016: the exam-week check opens each session in the exam's last seven days and on the exam
    morning: an Ed re-pull, the `pending` MANIFEST rows, and a question about new files; only
    the unattended build session skips it (`00-intake` step 8's launch, or a reopen's,
    `11-next-exam` step 6's), since it asks nothing, and a polish pass or a stage
    run alone runs it at session open, before its `Build running` line. A tutor session while a
    `Build running` line stands names the `pending` rows and asks its question, but defers the
    `ed-pull` re-pull until the build has ended, as it defers a source added, since the build may
    be reading the digest (SKILL.md "Where you are", `09-tutor` step 1). The row's Home names
    SKILL, `w08` and `w09`, never `w11`, which holds no exam-week text (M2.C10,
    M2.C20, N1.C39, N2.C8, N2.C15).
  - FB-072 and S15: the backbone's Notation table, carried by each Write brief and checked by the
    Cold read and the sheet audit; a letter another section uses differently says so at first use
    (N1.C35, N2.C12, N2.C17 to N2.C21, N2.C24 to N2.C28, M2.C17, M2.C19).
  - FB-147: one layout for every sheet topic block, Formulas, Rules, Steps, Traps, Answer forms,
    each with a `.hd` label; FB-139 points to it (N2.C10, N2.C27, N1.C31, N1.C32, I.O).
  - FB-022, FB-143: a pass that changes the Review view's minutes reports them without asking (the
    tutor's patch path, `assemble.py`'s over-budget message and a resumed polish pass too), and the
    figure shortlist is named in the report, not asked, FB-062's row saying so too; the row's
    Home names `09-tutor` and `assemble.py`, which cite it (M2.C4, M2.C13, N2.C6).
  - K02, K67, K68: the round's hubs had the trials; all three kept (M1.G7, M2 (skill-fixes)). K02's cram block now
    renders `*italics*` and literal brackets, and `cram_check.py` refuses what `assemble.py`
    would, by one shared rule; K67's comparison lists an id-only example as reviewer-checked, and
    `templates/compare-notes.py`'s docstring gives its values to the section reviewer, and the
    Review brief's `{{REVIEWER-CHECKED}}` slot, which `05-verify` step 3 fills from those lines,
    has the reviewer redo each such example from its cited sources;
    K68's checker reads MANIFEST.md doc ids as citations, in any case, and ignores `<sub>`, `<sup>`, `<br>`, the
    box's `**In short:**` heading and a capital after a callout label. `compare-notes.py` skips
    K05's `(recipe step N)` tag, which is no value.
  - FB-180: a subsection whose Depth line reads `Depth: Not on <exam>` leaves the Review view
    whole, in the chassis and in `assemble.py`'s minutes count, `assemble.py` refuses an `rv` tag
    inside one as it does in a banner's section, the `Not on <exam>` banner is quiet (`.callout.warn.offexam`), and a section whose top
    is in view wins the scroll-spy over its subsections (M1.C15, M2.C1, M2.C3, M1.G8, M2.G9).
    `assemble.py` warns when the chassis lacks the view's cut rule, naming the recopy, which
    `06-site` step 5 and `11-next-exam`'s template reconcile say; CONVERT.md says an older hub
    whose `_build/CHASSIS.md` lacks `offexam` writes the banner as plain `callout warn`, or
    recopies the chassis (`11-next-exam` step 5).
  - L27, L28, L29: `verify_page.mjs` scrolls a figure link clear of the pinned panel before the
    click, checks only the fonts some shown text uses, and skips a link in a closed `<details>`
    body; `--views` on a page with no view bar is bad usage (N1.G1, N1.G2, N1.G3, M1.G18, M2.G8).
  - FB-126: a republish to a new artifact rewrites every link to the old URL, the watch list's
    `notes_url` in `practice/videos.json` among them (`grep -rlsF`, so a hub with no watch list
    passes), and lists every republished link; each page's head carries a `claude:search` meta tag (M2.C6, M2.G12, N2.C4, N2 (section 2)).
  - FB-158, FB-144, FB-164, FB-166, FB-192: the cram night's opening adds a map of the tested
    topics; the tutor checks each answer for where the fact sits on the sheet, coined labels and
    undefined symbols before it goes out, answers from a held passage only on the student's go
    (the hub CLAUDE.md's held-passage rule says the same; FB-191's row names it),
    and logs a gap found on the exam morning, whose patch may not land in time (the notes and
    the next exam keep it; FB-166's row says the same) (M2.C9, M2.C11, M2.C17, N2.C11, N2.C18, N2.C23).
  - FB-194, W40, L73, L75: `watch_fetch.py` fetches the watch list's captions and storyboard frames
    with W36 to W39's fixes; W37 and L73 name the four caption languages and retry an HTTP 429,
    W39 and L75 cut storyboard parts by Content-Length, header names in any case, WebP or JPEG
    (N1.G6, N1.G7, M1.G13, M2.G14).
  - FB-146, FB-140: the room a sheet prune frees goes to the final sheet's items while a mock is
    pending, else to an addition, as `07-cheatsheet`'s "After shipping" says (M.O, N1.C33,
    N1.C37, N2.C14, N2.C30, M2.C25).
  - FB-043: a new export zip is unpacked into `sources/incoming/<date>/`, as `01-ingest` says,
    compared file by file by SHA-256, and the zip and its unpacked folder follow `01-ingest`
    step 4: deleted after the match only when the student wants the originals gone, else kept,
    STATUS logging which (N1.C10).
  - FB-040: a `.pptx` with no reader goes to PDF through the student's PowerPoint, asked at
    intake with its missing-sources question when step 2 lists the file; the row's Home gains
    `w00` (M1.C13, M2.C27).
  - FB-021: `11-next-exam` lists the graded work on disk before asking what mirrors the exam;
    the row's Home gains `w11` (M1.C8).
  - FB-106: `11-next-exam` runs the known-errors pass as step 5's item 3 when a finished
    exam's mock is untaken, after committing items 1 and 2 (the archive's moves and the
    reconcile, staged by name), so the pass's diff, commits and any put-back hold only its own
    fixes; step 1 points there, STATUS's reset becomes item 4 and the approval line item 5, which
    commits only what follows item 3, and the citations of them follow; the row's Home gains
    `w11` (N1.C24). For that pass no mock is untaken, whatever STATUS says until item 4 (`10-polish`
    step 1 says so too): no fence, look-away, baseline, leak compare or look-back, its questions
    check `mock_leak.py --hub .` alone, and no page rebuild or republish (`10-polish` steps 5.4
    and 7.1), which the reopened build's "Before 01" row and row 06 do; its fragment edits,
    `fidelity.py`, `linkcheck.py` on the Markdown notes and `compare_notes.py` still run.
  - FB-056: `11-next-exam` row 02 moves an old extract's solution blocks into its solutions file
    first (N1.G9).
  - L09, new: a lecture recording is transcribed locally, a doubtful value marked `(inaudible on
    re-transcription: <what>)`, which `extract_check.py` lists; a local speech-to-text tool can
    fail decoding a recording's own audio format, so `01-ingest` decodes it to 16 kHz mono WAV
    with `ffmpeg` first, into a `_build/media/<doc>/` folder made beforehand (M2.G1, M2.C12).
    `extract_check.py` tells a recording's flag and says to re-transcribe a clip (`02-extract`
    step 3.2 says so); `notes_size.py` reads a Depth line only as `**Depth:** ` with a space, as
    the other readers do (`04-write` step 4.7). `01-ingest`'s Done when takes a recording's row
    as done with its transcript and its length in Notes, or its STATUS line when no local tool
    transcribes it, since its Pages cell is `n/a`.
  - L22, K74: the hub CLAUDE.md's Tools line, with no package directory, leaves
    `EXAM_PREP_PLAYWRIGHT` unset (M2.G7), and a reopen rewrites an older hub's `none` line in
    that form (`11-next-exam` step 5); each parallel agent keeps scratch files in a folder
    named for its section or topic (M1.G9).
  - FB-191: `mock_leak.py --help` and its bare-run usage show the `--hub` form (N1.G5).
  - L77, new: zsh doesn't word-split an unquoted variable, so a command built in one runs as one
    word; build it as an array or split it with `${=var}` (N1.G12).
  - K05: worked examples reuse a recipe's step numbers and a sheet block keeps them (STYLE S7,
    the Write brief's worked-example line, `07-cheatsheet` step 3), on trial (N1.C36, N2.C22).
- **Retired:** none.
- **Backlog:** K02, K67 and K68 `kept (round 3)` (M1.G7); K23 `kept (round 3)`, applied as
  FB-147; K74 `kept (round 3)`; K05 `trying (round 4)`; K07's notation half applied (FB-072), its
  wording half still `open`; K84 to K86 new and `open` (a watch-list merge script, fewer
  `mock_leak.py` false hits, regrade help after a rubric change).

## Round 4 (2026-12-14)

- **Files:** `SKILL.md`, `references/CHANGELOG.md`, `references/backlog.md`,
  `references/feedback-log.md`, `references/lessons.md`, `templates/CHASSIS.md`,
  `templates/CONVERT.md`, `templates/MANIFEST.md.tmpl`, `templates/MOCK.md`,
  `templates/PLAN.md.tmpl`, `templates/STYLE.md`,
  `templates/agent-briefs.md`, `templates/compare-notes.py`, `templates/cram-order.md.tmpl`,
  `templates/hub-CLAUDE.md.tmpl`,
  `templates/notes-chassis.html`, `templates/verify-examples.py`, `templates/verify-mock-key.py`,
  `templates/verify-selftest.py`, `templates/verify-set-key.py`,
  `workflows/00-intake.md`, `workflows/01-ingest.md`, `workflows/02-extract.md`,
  `workflows/03-backbone.md`, `workflows/04-write.md`,
  `workflows/05-verify.md`, `workflows/06-site.md`, `workflows/07-cheatsheet.md`, `workflows/08-practice.md`, `workflows/09-tutor.md`,
  `workflows/10-polish.md` and `workflows/11-next-exam.md`, each baseline 2026-12-14; `templates/lecture-plan.md.tmpl`, new,
  baseline 2026-12-14; `scripts/lecture_check.py`, new, and `scripts/assemble.py`,
  `scripts/cram_check.py`, `scripts/extract_check.py`, `scripts/linkcheck.py`,
  `scripts/mock_leak.py`, `scripts/render_pdf.sh` and `scripts/ed-pull`,
  which carry no date. Outside the skill, the tests
  `tests/exam_prep/test_lecture_check.py` and `test_own_page_flow.py`, new, and
  `test_cram_check.py`, `test_assemble.py`,
  `test_linkcheck.py`, `test_mock_key.py`, `test_mock_leak.py`, `test_verify_page.py`, `test_ed_pull.py`,
  `test_extract_check.py`, `test_ingest_scripts.py`, `test_set_key.py`, `test_verify_templates.py` and
  `test_verify_notes_templates.py`, with a
  new own-page fixture under
  `tests/exam_prep/fixtures/`, a new lecture plan fixture `fixtures/mock/lecture-plan.md`, and
  the fixture chassis `fixtures/site/_build/chassis.html`.
- **Changes:**
  - FB-031, new: intake's question 8 asks how the student learns the course (the lecture
    recordings, or the slides or notes) and whether the recordings are easy to follow; PLAN.md's
    `Study:` line records `notes` (the default) or `lectures`, with the speed. Lecture-first,
    `08-practice` step 7 writes `practice/lecture-plan.md` from the new template beside the cram
    order (each in-scope lecture's date, unit, span worth watching and minutes, split over the
    days left, with its concept's depth and what the exam provides), checked by the new
    `lecture_check.py`, and the cram order takes an optional `**Lecture plan:**` line, which
    `cram_check.py` checks and the map leaves out; `09-tutor` answers a question about how deep a
    topic is tested from the plan's row and the exam-format statement; `11-next-exam`'s question 9 asks again at
    every reopen, with how the finished exam was studied (O.O, O1.C9, O1.C20, O1.C21, O1.C27,
    O2.C21, O2.C24).
  - FB-183, new: at a reopen whose new exam isn't cumulative, `11-next-exam`'s question 10 offers
    the new exam's notes on a page of their own, numbering continued, or on the one page under
    `Not on` banners. **This changes a default:** step 3's "One notes page, extended" stays the
    only form for a cumulative exam, with no question; when the exam isn't cumulative, the default
    is a page of its own. On its own page, step 5 item 4
    moves the finished exam's `notes/`, `_build/frag/` and `_build/extract/` files into
    `<old-slug>/` subfolders and trims the backbone to the new exam's sections; `06-site`
    publishes the new page as a new artifact, never over the earlier exam's page, which keeps its
    URL and its tag's content. FB-121 and FB-180 now say they hold for the one-page form. The
    page is built from each folder's top level only, which the new fixture tests (O1.C11, O2.C27,
    O2 (section 2), O1.G7, O1.G9, O2.G11, O1 (skill-fixes)).
  - FB-127, new: a pilot for a format the student hasn't seen, offered with the plan, never
    imposed: one unit built and published, a stop for comments folded into the format's rules,
    then the rest, built, checked and published together (`06-site`'s "A pilot", `04-write`
    step 3, the launches in `00-intake` step 8 and `11-next-exam` step 6, SKILL.md hard rule 1)
    (O1.C10, O1.C18, O2.C26).
  - FB-199, new: a part asked about during a timed sit becomes `helped` once it is answered and the
    sit becomes a learning pass, the next unattempted paper offered as the clean one; questions outside a walk-through
    go under a dated `## Questions (<date>)` section of the tutor log, never STATUS; a part the
    student marks themselves is logged with their verdict and reason (`09-tutor` step 7,
    `08-practice` step 8). FB-166 and K70 gain the gap's evidence: no Patterns or Pending line
    was written after many questions (O1.C37, O1.C43, O1 (section 2)).
  - FB-192: no doc id, source code or session id in chat; a paper, a review session or a session
    is named as the student would (`09-tutor`'s answer form, `08-practice` step 8's opening)
    (O1.C26, O2.C35).
  - FB-045, new: a lecture with no recording or no audio sends the session to the staff's
    replacement on Ed and the course site, and to the student; `ed-pull` keeps the recording
    threads `01-ingest` lists (the round 4 review bullet below) as study logistics (O1.G10,
    O2.G13, O2.C25, O1 (skill-fixes)).
  - FB-046, new: a caption file shipped with a recording is its transcript, marked
    autogenerated, with no speech-to-text run; a staff review recording is read section by
    section, its unclear spans listed as timestamped screenshot asks (`01-ingest`'s source table)
    (O2.C23, O2.C25).
  - FB-157: on the cram night a change to the cram order (a Misses tier, a lifted hold) is made in
    the cram order only, and the page is rebuilt and republished when the student asks
    (`08-practice` steps 7.4, 8.4 and 8.6, "Changing the notes or a sheet") (O1.C25).
  - C5: the figure preview's hover gate moves from `(hover:hover) and (pointer:fine)` to `not
    all and (pointer: coarse)`, the `pointerType` check kept, since a browser with a mouse can
    report no hover and so lost the preview (`templates/CHASSIS.md`, `notes-chassis.html`, the
    fixture chassis) (the project's STATUS, 2026-12-13).
  - L78, new: a tmux launcher or VS Code's `code` fails in the Bash sandbox; run it with the
    sandbox off on the first try (O1.G1, O2.G1). L22 gains O2.G12.
  - K04, picked for round 5: STYLE S36, new, a trace answer as a table, one numbered step per
    row, each row the state after that step, in the worked example (the Write brief's
    worked-example line) and the mock key (MOCK.md's key line, under the one-line `Answer:` that
    `mock_key.py` compares); CONVERT.md converts such an example's steps as a table
    (`tbl-wrap`) inside the example, never as `<ol class="steps">` (round 4 review).
  - FB-127: the pilot is asked, not only described: `00-intake` question 9 and `11-next-exam`
    question 11, only when the plan uses a format the student hasn't seen, record PLAN.md's new
    `Pilot:` line (`<unit>, then a stop for comments` or `none`); the pilot's link check is
    `linkcheck.py --sections <its sections>`, which checks only those sections and prints
    `PILOT:` for a link to an unwritten one, the full checks once every unit exists (`04-write`
    step 5, `06-site`); SKILL.md routes a `pilot published` next-step line to the comments, with
    no stage before them (round 4 review).
  - FB-031: the lecture plan has one row per lecture, its span `mm:ss` under an hour and
    `h:mm:ss` from an hour on; a recording with audio but no caption file and no local
    speech-to-text tool keeps its row, the whole lecture, its depth from the notes section its
    slides map to, named in the reply; intake's question 3 asks
    for the recordings or caption files; the cram order's `**Lecture plan:**` line is required
    whenever a plan exists, and `lecture_check.py` checks its M and D against the plan; the
    Audit brief gains a lecture-plan clause (each row's span and depth against the transcript);
    `08-practice`'s products table gains the plan; step 7.5's reply names the plan and its Day 1
    date; a reopen archives the plan; `09-tutor`'s depth answer keys on PLAN.md's `Study:` line
    (round 4 review).
  - FB-183: a kept extract (a deck split across exams, its row `in`) stays at the top level; a
    second own-page reopen moves only top-level files, and an older folder's extract this exam
    keeps comes back; in a kept or returned extract, each block any earlier exam's sections used is
    mapped `skip (on <that exam>'s page)`, a skip row already there kept, so `coverage_check.py`
    passes for a deck split over three exams too (`11-next-exam` step 5 item 4, row 03) (round 4
    review).
  - FB-199: a sit has one record, `tutor.md`'s timed sit and Questions sections, with STATUS
    keeping its `Tutor:` line and the attempt's misses (`08-practice` step 8.2); a question about
    an untaken mock during its sit keeps `09-tutor` step 2's rule, one pushback, then the method,
    never the mock's numbers, and the part is `helped` (round 4 review).
  - FB-045: `ed-pull` keeps a thread about a lecture's recording or video in any state, any
    mention of Panopto, "the", "this" or "that recording" that isn't up or hasn't been posted (the
    forms with a modifier word or a possessive are in a later bullet), a
    lecture's captions ("lecture captions", "Lecture 5's captions", "captions for" a lecture;
    never "captions of" or "on" a lecture), a bare "no audio" or audio that is missing, silent, gone, cuts out or drops out, replacement
    audio, or a re-recording beside a lecture, a recording or a video; never the student's own
    recording, a demo video, a figure's caption or a bare "audio out", nor every thread that says "recording" or
    "caption" (`01-ingest`, FB-045's rule) (round 4 review).
  - L78: `00-intake`'s `hq-open` launches and `11-next-exam` step 6's say to run with the sandbox
    off (round 4 review).
  - FB-143: in Markdown mode `linkcheck.py` counts an anchor written `{#id .rv}` (an id followed
    by class tags, CONVERT's form for the Review view's marker) as defined, as `{#id}`; a fix, no
    change to the rule (the maintainer, 2026-12-14).
  - FB-127: the pilot's stop is cleared once: on the comments, `06-site` logs STATUS's `Pilot:
    <unit> done, comments folded <date>` line and sets the next-step line to `04 step 3, the units
    after the pilot` (on a reopened hub, `Reopened build:` to `done through 03`); the pilot
    branches of `04-write`, `05-verify` and `06-site` and SKILL.md's `pilot published` route
    apply only while that line is absent, so a relaunched build neither stops again nor asks;
    `11-next-exam` step 5's STATUS reset takes the line out. `05-verify` step 5 and its Done when
    take `linkcheck.py --sections <its sections>` in place of the full run for a pilot unit.
    FB-127's Home gains `w05` and `linkcheck.py`. Per-unit publishing after a pilot is held out
    and goes to the backlog as K88 (round 4 review).
  - FB-183: what counts as cumulative: a row counts only when the new exam's range covers pages or
    slides the finished exam or any earlier one used, so a deck split across exams, `in` for its later range only,
    doesn't make the exam cumulative; question 10 is asked only for an exam that isn't, and a
    cumulative exam always extends the one page (FB-121, FB-180) (`11-next-exam` questions 2 and
    10, the defaults, step 5 item 4, Common mistakes) (round 4 review).
  - FB-045: in a lecture plan, a lecture with no recording goes under `## Skip` with the notes
    section to read, or the replacement recording found gets its row; the whole-lecture span
    holds only for a recording with audio but no caption file and no local speech-to-text tool,
    its length on disk (`08-practice` step 7) (round 4 review).
  - FB-157: the key gate's leak reword, which removes an untaken mock's answer from a cram order
    row, is exempt from the cram night's "cram order only" rule: the page is rebuilt and
    republished then (`08-practice` steps 7.4 and 8.1, "Changing the notes or a sheet") (round 4
    review).
  - FB-031: the lecture plan's path and Day 1 date go in STATUS's next-step line, the line the
    student is told to follow (`08-practice` step 7.5, `00-intake` step 8), and the date there moves
    with the plan's totals (`08-practice`'s "Changing the notes or a sheet", `10-polish` step 3,
    `11-next-exam`'s "A source added to this exam"); with `--plain`, a
    row's `Notes:` title holds no comma, since items join with `, ` (`08-practice` step 7) (round
    4 review).
  - FB-020: a question dialog holds at most four questions, so intake and a reopen ask in at most
    three dialogs, not two (`00-intake` step 3, `11-next-exam` step 3) (round 4 review).
  - FB-192: a reopen's question 1 lists the graded work by title and term, never by doc id
    (`11-next-exam` step 3) (round 4 review).
  - FB-199: STATUS's `Tutor:` line gains a sit form, `Tutor: <paper> timed sit, learning pass` or
    `clean` (`09-tutor` step 7, `08-practice` step 8.2) (round 4 review).
  - FB-183: SKILL.md's hub layout gains the own page's archives, `notes/<old-slug>/` and
    `_build/{frag,extract,solutions}/<old-slug>/` (round 4 review).
  - FB-183: `mock_leak.py` reads only a folder's top level, every directory it is given
    included, so an own page's archived notes never meet the new exam's sets; `05-verify`,
    `07-cheatsheet`, `08-practice` and FB-191 say it reads the pages directly in `notes/` (round 4
    review).
  - FB-183: an own page's archive, `notes/<old-slug>/` and `_build/{frag,extract,solutions}/<old-slug>/`,
    is frozen as `practice/<old-slug>/` is (SKILL.md's hub layout, the hub CLAUDE.md's archive
    rule); the Notes patch writer never writes in a subfolder of `notes/` or `_build/frag/`; a
    tutor answer whose point is only under `notes/<old-slug>/` cites the earlier page's URL from
    STATUS's `Earlier exams:` line and patches nothing (`09-tutor` step 5). FB-183's Home gains
    `w09`, `SKILL`, `t:hub`, `t:briefs` and `mock_leak.py` (round 4 review).
  - FB-183: a reopen's question 10 waits for question 2's answer, in a dialog after it, and is
    asked again, or dropped, when a changed answer to question 2 changes whether the exam is
    cumulative; the Decisions line's source is `cumulative` only when question 2's answer made the
    exam cumulative (`11-next-exam` step 3) (round 4 review).
  - FB-127: a reopen's launch with a pilot says the build stops for the student's comments once
    the pilot is published, while STATUS has no `Pilot: <unit> done` line, as `00-intake` step 8
    does (`11-next-exam` step 6); FB-127's Home gains `t:plan` (round 4 review).
  - FB-031: a reopen's launch, pointing at `00-intake` step 8, names the lecture plan's path and
    Day 1 date too (`11-next-exam` step 6); `08-practice`'s Done when names the lecture plan,
    `lecture_check.py` passing with the cram order's `**Lecture plan:**` line, with mocks and
    without; step 7 says a lecture is never planned on a day before its own date, the plan's intro
    is one line, and only `Notes:` links are notes links (a link in `Given:` or under `## Skip` is
    not checked against the notes page), as `lecture_check.py` now checks (round 4 review).
  - FB-045: a recording with audio but no caption file and no local speech-to-text tool has no
    transcript either, and gets the whole-lecture row from its length on disk (`08-practice` step
    7) (round 4 review).
  - K04: no row of a trace table is worked by hand (hard rule 3, FB-156): a worked example's rows
    are copied from `examples.out.md`, and with no checker for that trace a worked example's or a
    key's rows are a cited working, in the key the part's `reasoned()` (STYLE S36, MOCK.md, the
    Write brief, K04's As tried) (round 4 review).
  - FB-157: a cram-night Misses tier or lifted hold's reply says the new rows are in
    `practice/cram-order.md`, that the page's map still shows the earlier order, and offers the
    republish (`08-practice` steps 8.4 and 8.6, "Changing the notes or a sheet") (round 4 review).
  - K04: with a checker, a key's trace table rows are asserted: `value(slug, "Q2(a).N", cells)`
    per row, the first cell its step, written to `practice/mock-values-key.md` after the part's
    line and copied from there; `mock_key.py` reads the table right under a part's `Answer:`
    line (never one in the working) and fails on a row that differs, a row the key lacks, a key
    row with no value (KEY ROW UNCHECKED) and rows with no part value; a skipped part's rows do
    nothing, a `reasoned()` part's table isn't compared, and `mock_leak.py` doesn't search row
    lines (`templates/verify-mock-key.py`, MOCK.md, STYLE S36, `08-practice` step 4, the key
    recheck brief, K04's As tried) (round 4 review).
  - FB-031: the lecture plan's home moved from a section of the cram order to a file of its own,
    `practice/lecture-plan.md`, with a `**Lecture plan:**` line in the cram order pointing to it
    (`08-practice` step 7, `templates/lecture-plan.md.tmpl`, `templates/cram-order.md.tmpl`)
    (round 4 review).
  - FB-183: an own page is published as a new private artifact only while STATUS has no notes
    page line for this exam; once it has one (the relaunch after a pilot, a later patch), it
    republishes to that URL, never over the earlier exam's page (`06-site` step 6, `11-next-exam`
    row 06) (round 4 review).
  - FB-127: SKILL.md routes a `Pilot: <unit> done` line with the next-step line `04 step 3, the
    units after the pilot` and no `Build running` line to launching the build (`00-intake` step
    8, or `11-next-exam` step 6's prompt on a reopened hub), never to `04` step 3 in the
    student's session; `06-site`'s relaunch names that prompt (round 4 review).
  - FB-199: `08-practice` steps 8.3 and 8.4 also read a sit's `helped` parts, labelled `helped`,
    since a part the student needed help on is a weak spot like a miss (`08-practice` step 8,
    `09-tutor` step 7) (round 4 review).
  - FB-031: intake's question 3 asks for the recordings only after question 8's answer: question
    8 goes in the first dialog, or that clause in a dialog after it (`00-intake` step 3) (round 4
    review).
  - FB-031: the lecture plan's rows name lectures only, a staff review recording ranked in the
    cram order instead; the Audit brief's lecture-plan item never opens a staff review
    recording's transcript, which can work a set the student hasn't attempted (FB-056)
    (`08-practice` step 7, `templates/agent-briefs.md`) (round 4 review).
  - FB-045: a recording with no audio and no caption file goes under `## Skip` as a missing
    recording does, unless the staff's replacement gets its row; only a recording with audio but
    no caption file and no local speech-to-text tool keeps a whole-lecture row (`08-practice`
    step 7, `templates/lecture-plan.md.tmpl`, FB-045's rule) (round 4 review).
  - FB-045: `ed-pull` keeps a lecture's captions as "lecture N('s) captions", "lecture('s)
    captions" and "captions for <a lecture>", never "caption of" or "on" a lecture, so a figure's
    caption stays dropped (`scripts/ed-pull`) (round 4 review).
  - K04: in a trace or table part with a part `value()`, nothing in the part's block but the answer
    table right under `Answer:` may be a table or a row of one, quoted with `>` or not: a separator
    row (with at least one `|`, outer pipes or not, a bare `---` break not counting), a line that
    starts and ends with `|`, or, after the answer table's last row, a line with an unescaped `|` up
    to the next blank line (the check treats it as a row) fails `KEY TABLE`, with or without row values; an answer table row with no row value fails `KEY ROW
    UNCHECKED` (`templates/verify-mock-key.py`, MOCK.md in full, the short rule in STYLE S36,
    `08-practice` step 4 item 3, the Key recheck brief and K04's As tried) (round 4 review).
  - FB-031: `lecture_check.py` and `cram_check.py` read each line right-stripped (the plan's
    intro line, a Day heading, the cram order's `**Lecture plan:**` line), so trailing spaces
    pass (round 4 review).
  - FB-127: a session launched with `00-intake` step 8's or `11-next-exam` step 6's prompt on a
    `Pilot: <unit> done` line is the build itself: it adds its `Build running` line and goes on
    from `04` step 3, never launching another build (SKILL.md, "Where you are") (round 4 review).
  - FB-127: the launch says the build stops for the student's comments once the pilot is
    published only while STATUS holds no `Pilot: <unit> done` line; the relaunch says the
    remaining units build and publish without stopping (`00-intake` step 8, `11-next-exam` step
    6, `06-site`'s "A pilot for a new format") (round 4 review).
  - FB-031: a reopen's question 3 asks for the recordings only after question 9's answer, the
    reopen's study mode, as question 10 waits for question 2 (`11-next-exam` step 3) (round 4
    review).
  - FB-199: during a timed sit on a staff practice paper or a timed-practice set the student
    hasn't attempted, a question gets the method from the notes, never the part's answer or its
    official solution until the set is attempted, and the part is `helped` (`09-tutor` step 7);
    the final sheet adds the sit's `helped` parts, labelled `helped` (`07-cheatsheet` step 2),
    and FB-199's Home gains `w07` (round 4 review).
  - K04: `KEY TABLE` exempts only the answer table right under `Answer:`, so a hand-worked table
    beside an asserted answer table fails, and a part's block ends at the next part's `Answer:`
    line, not at a bold working line such as `**(i)**` (`templates/verify-mock-key.py`,
    MOCK.md, STYLE S36, `08-practice` step 4 item 3, K04's As tried) (round 4 review).
  - FB-045: `ed-pull` drops a caption form that a figure, slide or diagram follows, as a
    possessive or after of, on, for or in ("the captions for lecture 4's figures", "Lecture 4's
    caption on figure 2"), as it drops any figure's caption (`scripts/ed-pull`); FB-045's Home gains
    `t:lecture-plan` (round 4 review).
  - FB-031: a depth question is written "a question about how deep a topic is tested" (`09-tutor`
    step 5, FB-031's rule) (round 4 review).
  - FB-183: `11-next-exam` row 03's own-page clause ends "the cut-line clauses above apply to the
    one page only" (round 4 review).
  - FB-183: in both forms new material goes in new sections after the last, no id or file is
    reused, and new coverage-matrix and How it's tested rows are added; a short addition as a new
    subsection in an old section, the `Diagram-taught: pre-S11` line and row 04's old-section
    subsection apply to the one page only, so on a page of its own the reopen's own material all
    goes in new sections and the old ones stay frozen in `notes/<old-slug>/`; a source added after
    the build may add a subsection to a section of this page, never to an archived one
    (`11-next-exam` rows 03 and 04, "A source added to this exam", "A source added unverified")
    (round 4 review).
  - FB-127: on the relaunch after a pilot (STATUS holds a `Pilot: <unit> done` line), only step
    6's pilot clause and launch prompt apply: no tag, archive or reconcile report again, no `step
    6 done` log, and the next-step line stays `04 step 3, the units after the pilot`
    (`11-next-exam` step 6) (round 4 review).
  - FB-127: PLAN.md's Pilot line says the stop happens once: STATUS's `Pilot: <unit> done` line
    clears it (`templates/PLAN.md.tmpl`, `06-site`'s "A pilot for a new format") (round 4
    review).
  - FB-199: a question during a sit on a staff practice paper or a timed-practice set the student
    hasn't attempted follows `09-tutor` step 7's rule, from step 2's routes and `08-practice` step
    8.6; asked again after the method, the student decides as FB-163 says (one line of pushback,
    then the answer), and the part stays `helped` (`09-tutor` steps 2 and 7) (round 4 review).
  - FB-031: PLAN.md's row 5 Done when adds, with `Study: lectures`, `practice/lecture-plan.md`
    and `lecture_check.py` passing with the cram order beside it, as `08-practice`'s Done when
    says (`templates/PLAN.md.tmpl`) (round 4 review).
  - FB-031: `cram_check.py` and `assemble.py` read the cram order right-stripped once
    (`cram_check.numbered()`, which `lecture_check.py` reuses), so a tier or short plan heading
    with trailing spaces keeps its group and rows in the map, as it passes the check (round 4
    review).
  - FB-031: the lecture-plan audit checks each row's span against the lecture's extract,
    `_build/extract/<name>.md`, whose blocks carry their times, and never opens `_build/text/`,
    whose transcripts keep the worked answers `02-extract` moves out (FB-056); its
    `{{TRANSCRIPTS}}` slot goes (`templates/agent-briefs.md`'s Audit variant, `08-practice` step
    7) (round 4 review).
  - FB-199: `08-practice` step 8.6 and `09-tutor` step 2 end the timed-sit rule as step 7 does:
    asked again after the method, the student decides (FB-163) and the part stays `helped` (round 4
    review).
  - FB-199: on a mock, a mid-sit question gets one line of pushback and, asked again, the method
    from the notes; a part becomes `helped` once it is answered (on a mock, after the second ask),
    and STATUS's sit form keys on a `helped` part, as `08-practice` step 8.2 does (`09-tutor` step
    7) (round 4 review).
  - FB-183: an own page's first new section is `§<N+1>`, N the finished exam's last section, in
    the Decisions line, step 5 and row 03, so it agrees with `sec-<N+1>` (`11-next-exam` steps 4
    and 5, row 03) (round 4 review).
  - K04: `mock_key.py`'s KEY TABLE also fails a table between a question's heading and its first
    `Answer:` line when that first part is a trace or table part with a `value()`
    (`templates/verify-mock-key.py`) (round 4 review).
  - FB-045: `ed-pull` keeps a missing recording named as "lec" or "lecs" and a number, or as
    "the", "this" or "that" recording with one modifier word or a possessive before it
    ("Today's recording isn't up"), and still drops "my demo recording" (`scripts/ed-pull`)
    (round 4 review).
  - FB-183: a cumulative exam after an own-page exam restores the archive before the one page is
    extended: each archived exam's notes, section fragments, extracts and solutions files move back
    to the top level, oldest first, a name already there stopping the move; its backbone rows come
    back from its tag, nothing renumbered, the newer Conventions wording winning and each `skip (on
    <old exam>'s page)` row replaced, a block a later section also uses keeping both sections; links to the earlier page's URL become in-page links; the map
    and the step-throughs are rebuilt, not moved; and the latest page's URL is the one extended.
    Nothing in the archive is edited; two moves bring files back to the top level, this restore and
    step 5 item 4's return of an extract, with its solutions file, whose row a later exam has
    `in`, and a late solutions file may be added (below) (`11-next-exam` step 5's "Restore the archive",
    question 10, the defaults, steps 4 and 6, the "Before 01" row, Common mistakes and Done when;
    SKILL.md's hub layout; the hub CLAUDE.md's archive rule) (round 4 review).
  - FB-183: `compare_notes.py` prints `ARCHIVED <id>: in notes/<slug>/` for an archived exam's
    examples and values, neither comparing them nor failing on them, so an own page's `05-verify`
    reaches `NOTES MATCH` with every old assertion kept. The last line counts the archived ones apart, and a worked
    example with a class tag after its id (`{#ex-... .rv}`) is now read, where it failed `NOT IN THE
    NOTES` (`templates/compare-notes.py`, `05-verify` step 2, `11-next-exam` row 05) (round 4
    review).
  - FB-183: one rule for which solutions files an own page archives: a file at the top of
    `_build/solutions/` moves to `_build/solutions/<old-slug>/` once no set whose extract stays at
    the top level has a block in it (an answers file's own file holds one of each set its Key cell
    names), and stays whole until then; an extract that comes back brings back the files holding its
    blocks. `extract_check.py` finds a shared file's archived blocks' home in
    `_build/extract/<slug>/`, and tells a file left at the top level with only archived blocks to
    move to `_build/solutions/<slug>/`, never to have its blocks deleted. The page is built from each
    folder's top level only (`scripts/extract_check.py`, `11-next-exam` step 5 item 4, `02-extract`'s
    "The solutions file" and step 3, SKILL.md's hub layout) (round 4 review).
  - FB-183: a walk-through of an archived exam's set reads its extract under
    `_build/extract/<slug>/`, finds its solutions file by the block's header, at the top level or in
    any `_build/solutions/<slug>/`, and points to the earlier page (`09-tutor` step 3) (round 4
    review).
  - FB-199: one rule, stated alike everywhere, for when a sit's part becomes `helped`: once it is
    answered, on a staff paper or a timed-practice set when the method is given, on a mock after
    the second ask (the first gets one line of pushback); asked again after the method, the student
    decides (FB-163) and the part stays `helped`; a sit with no `helped` part is clean (`09-tutor`
    steps 2 and 7, `08-practice` step 8 items 1, 2 and 6) (round 4 review).
  - K04: a part's block is stated alike everywhere: from its `Answer:` line to the next part's
    `Answer:` line or a `## ` heading, and for a question's first part also from its `## Question
    N` heading (MOCK.md, STYLE S36, `08-practice` step 4 item 3) (round 4 review).
  - K04: `mock_key.py` fails (`KEY LINE`) the table right under a valued part's `Answer:` line unless
    it opens with a header row whose first cell is `Step`, then a `|---|` separator row, and its
    steps run 1, 2, 3 and on in order, one per row, so a compute part's working table put there is
    refused without its cells being named (`templates/verify-mock-key.py`, MOCK.md, STYLE S36,
    `08-practice` step 4 item 3, the Key recheck brief, K04's As tried) (round 4 review).
  - FB-106: a correction fixes every copy of the fact but leaves a finished exam's whole archive as it
    is: its subfolders of `notes/`, `_build/frag/`, `_build/extract/`, `_build/solutions/`,
    `cheatsheet/` and `practice/` (`05-verify` step 5, `08-practice`'s "Changing the notes or a
    sheet" item 2, which `10-polish` and `09-tutor`'s patches follow) (round 4 review).
  - FB-183: `examples.py` keeps an archived exam's sections on a page of its own: it accepts an `ex-`
    id that a worked example in `notes/<slug>/` carries, where it refused one the trimmed backbone
    lacks and never wrote its output. Before the backbone is trimmed, a hub's older `examples.py` and
    `compare_notes.py` are copied again, their filled parts kept (`templates/verify-examples.py`,
    `11-next-exam` step 5 item 4 and row 05, `05-verify` step 1) (round 4 review).
  - FB-183: an own page takes the archived sections' figures out of `_build/verify/stepthroughs.py`,
    so `06-site` step 2 never writes them back to the top of `_build/frag/`; the restore brings them
    back from the tag (`11-next-exam` step 5 item 4, "Restore the archive" item 4) (round 4 review).
  - FB-183: a test runs the own-page flow and the restore end to end
    (`tests/exam_prep/test_own_page_flow.py`) (round 4 review).
  - FB-045: the recording forms `ed-pull` keeps are written out: a lecture as "lec 5" or "lecs 5",
    and "the", "this" or "that recording" with one modifier word or a possessive before it; never
    "my recording" or another possessive determiner's, while "the demo recording isn't up" is kept
    (`01-ingest`, FB-045's rule) (round 4 review).
  - FB-045: `ed-pull` leaves out the student's own recording ("my recording isn't up", after any
    words) and searches a crafted post of many possessives in linear time (`scripts/ed-pull`)
    (round 4 review).
  - FB-031: the lecture plan is a product wherever the cram order is. A notes page that moves to a
    new URL rewrites the plan's `Notes:` links and reruns `lecture_check.py` (`06-site` step 6,
    FB-126); a session under an untaken mock's fence may open it, as the student reads it before
    the mocks (`08-practice` step 8, `09-tutor` step 1, `10-polish`'s fence, `11-next-exam`'s "A
    source added", the hub CLAUDE.md); a `10-polish` scope cut moves a cut lecture's row to `##
    Skip`, its minutes out of the totals; a lecture that enters scope or a missing recording that is
    replaced gets its row, place and minutes (`08-practice`'s "Changing the notes or a sheet",
    `11-next-exam`'s "A source added", FB-045); material added unverified stays out of it (FB-013).
    FB-031's Home gains `w05`, `w06`, `w10`, `t:hub`, `t:manifest`, `t:style` and `t:briefs`, and
    FB-045's `w11` (round 4 review).
  - FB-159: a skipped key part loses its table as well as its working, and a key recheck takes
    every part a failing line of `mock_key.py` names (`FAIL`, `KEY LACKS`, `KEY ROW UNCHECKED`, `KEY
    LINE`, `KEY TABLE`), a row id counting as its part (the Key recheck brief, `08-practice` steps 4
    and 8.1) (round 4 review).
  - FB-183: `extract_check.py --parts` counts the solved parts in an archived exam's
    `_build/solutions/<slug>/` too, so the self-test keeps every old assertion on a page of its
    own (`05-verify` step 1, `11-next-exam` row 05, `templates/verify-selftest.py`) (round 4
    review).
  - FB-183: the tutor's `set_key.py` reads `_build/extract/<slug>/` too, a top-level extract winning
    when both hold a doc, so one archived set no longer fails every set; an own page recopies a
    hub's older copy, its SETS and calls kept (`templates/verify-set-key.py`, `09-tutor` step 3,
    `11-next-exam` step 5 item 4) (round 4 review).
  - FB-183: an answers file that solves an archived set and a kept one stays whole at the top
    level, its Key cell and Scope as they are: `extract_check.py` accepts an `out` set in a Key
    cell when an archived extract holds its blocks and the cell also names a set in scope
    (`scripts/extract_check.py`, `01-ingest` step 3, `02-extract`, the MANIFEST template,
    `11-next-exam` steps 4 and 5) (round 4 review).
  - FB-183, FB-191: a held passage whose section is archived is shown to the student, not
    dispatched as a patch, and stays in `_build/held.md` until a restore brings the section back
    (`09-tutor` step 7, `05-verify` step 5, "Restore the archive", the hub CLAUDE.md) (round 4
    review).
  - FB-183: on the one page after an older archive, an extract this exam keeps `in` comes back to
    the top level with its solutions files and skip rows, and nothing else of the own-page form
    runs (`11-next-exam` step 5 item 4 and row 03, SKILL.md's hub layout, the hub CLAUDE.md)
    (round 4 review).
  - FB-183, FB-107: official solutions that arrive late for an archived set are written as its
    solutions file alone, `_build/solutions/<slug>/<name>.md`, the answers file's row `out`; the
    self-test gains the parts, and an answer that contradicts an archived note is told to the
    student and logged `on a restore of <slug>`, never patched; the build after the restore fixes it
    (`09-tutor` steps 1 and 6, `05-verify`, `02-extract`, `11-next-exam` row 05) (round 4 review).
  - FB-183: the stages read once on a hub with an archive: `03-backbone` reads each folder's top
    level only; a kept Conventions line stated in an archived subsection names it by the earlier
    page's URL, with no backticked id; a recall of an archived section links that URL; a new `set-`
    name is checked against the archived registries; `10-polish` never scans an archived section; a
    quiz may take an archived set; a republish never rewrites a link inside the archive (`06-site`
    step 6, `09-tutor` step 4, `10-polish` step 2, `11-next-exam` step 5 item 4 and rows 03 to 05).
    FB-183's Home gains `w01`, `w03`, `w04`, `w10`, `t:manifest`, `t:cram-order`,
    `t:verify-set-key` and `t:verify-selftest` (round 4 review).
  - FB-183: three cases the archive left open. A cram order row names no need on an archived
    section (`08-practice` step 7, `templates/cram-order.md.tmpl`, FB-193); a source added or a
    widening after the build into archived material leaves the exam on its page: the extract and its
    solutions files come back to the top level, a new section is written from them, and the archived
    section stays archived, since whether an exam is cumulative is decided once, at its reopen
    (`10-polish` step 3, `11-next-exam`'s "A source added to this exam" step 4, "Restore the
    archive"); an error found in an archived note is told to the student and logged `on a restore
    of <slug>`, as a contradicting official answer is (`05-verify` step 5, `09-tutor` step 5,
    `10-polish` step 2) (round 4 review).
  - FB-045: `ed-pull` keeps a thread that says a lecture has no recording ("lecture 12 has no
    recording", "lecture 12 doesn't have a recording", "lecture 12 is missing a recording", "missing
    recording", "no lecture recording", "was Tuesday's lecture recorded?", "lecture 12 wasn't
    recorded"; a pair of numbers passes too), and still drops "my missing recording" and "the video is missing
    from my submission" (`scripts/ed-pull`, `01-ingest`, FB-045's rule) (round 4 review).
  - K04: after the answer table's last row, `mock_key.py` fails `KEY TABLE` on each line with an
    unescaped `|` up to the next blank line, a `## ` heading or an `Answer:` line, where one line
    with no pipe used to end the check, so a blank line goes after the table before a list or prose
    that holds a pipe (`templates/verify-mock-key.py`, MOCK.md) (round 4 review).
  - FB-105: the audit of the cram order and the lecture plan opens those two files under `practice/`,
    which reviewers otherwise never open; its Home gains `w08` and `t:briefs` (round 4 review).
  - FB-183: while an earlier exam's sections are archived, the Write brief carries each
    archived section's number, title and full link, on its own page, so a writer links one there
    (`templates/agent-briefs.md`, `04-write` steps 3 and 5) (round 4 review).
  - FB-183: "A source added to this exam", "A stop", lists the changed files with `git diff
    --no-renames --name-only`, so a file moved back from the archive is put back at its old path too
    (`11-next-exam`) (round 4 review).
  - FB-043: a revised file of a row in scope that arrives after the plan is approved has every
    section that uses it read against its new extract and corrected, where only new material used to
    be checked, its Scope range moved when its pages shifted and its slide images cropped again;
    corrected official solutions to a listed set go through `09-tutor` step 6, and replace the old
    answers in the self-test; a source added that is stopped puts the old copy, its pages and its
    slide images back; "A source added unverified" refuses a revised file; one of a row not in scope
    only replaces its copy, so FB-016's check doesn't send it to "A source added" (`01-ingest` step 1,
    SKILL.md, `05-verify`, `08-practice`, `09-tutor`, `11-next-exam`). FB-043's Home gains
    `w11`. Material an earlier exam used isn't checked again when a later one brings it back: K89
    (round 4 review).
  - FB-043: `render_pdf.sh` keeps the PDF's hash in `_build/pages/<doc>/.source` and renders a
    changed PDF's pages again, where it used to skip every page on disk; pages with no `.source`
    are compared with the PDF's once, the text and then the images (`scripts/render_pdf.sh`)
    (round 4 review).
  - FB-045: every form in which `ed-pull` names a lecture takes "lec" and a number, or two numbers
    ("lectures 12 and 13"), where some took only "lecture" or one number (`scripts/ed-pull`,
    `01-ingest`, FB-045's rule) (round 4 review).
  - FB-045: the written list of what `ed-pull` keeps names a lecture, recording or video with no
    sound and a replacement recording or video, which the script already kept, and stands once in
    `01-ingest` (FB-045's rule) (round 4 review).
- **Retired:** none.
- **Backlog:** K04 `trying (round 5)`, applied as S36; K05 `trying (round 5)`, no hub of round 4
  had it, its change left in; K85 gains O1.G8; K70 gains O1.C37 and O1 (section 2); K87 new and
  `open` (a slide-guide format; **Conflicts:** S11 and FB-115) (O1.C9, O1.C12 to O1.C15,
  O2.C24, O2.C28 to O2.C32, O2.G16, O1 (skill-fixes)); K88 new and `open` (after a pilot, publish
  each unit as it passes review, held out of FB-127) (O2.C26); K89 new and `open` (old material
  checked against a revised file when a later exam brings it back) (round 4 review).

## Round 5 (2026-12-22)

- **Files:** `SKILL.md`, `references/CHANGELOG.md`, `references/backlog.md`, `references/feedback-log.md`,
  `references/lessons.md`, `templates/CHASSIS.md`, `templates/CONVERT.md`, `templates/MOCK.md`,
  `templates/PLAN.md.tmpl`, `templates/STYLE.md`, `templates/WATCH.md`,
  `templates/agent-briefs.md`, `templates/backbone.md.tmpl`, `templates/cheatsheet.html`,
  `templates/compare-notes.py`, `templates/cram-order.md.tmpl`, `templates/fidelity.py`,
  `templates/notes-chassis.html`,
  `templates/verify-examples.py`, `workflows/00-intake.md`, `workflows/01-ingest.md`, `workflows/03-backbone.md`,
  `workflows/04-write.md`, `workflows/05-verify.md`, `workflows/06-site.md`,
  `workflows/07-cheatsheet.md`, `workflows/08-practice.md`, `workflows/09-tutor.md`,
  `workflows/10-polish.md`, `workflows/11-next-exam.md`, each baseline 2026-12-22;
  `templates/chassis-shots/`, regenerated;
  `scripts/assemble.py`, `scripts/cram_check.py`, `scripts/fix_annots.js`,
  `scripts/mock_leak.py`, `scripts/notes_size.py`, `scripts/render_pdf.sh`,
  `scripts/verify_page.mjs`, `scripts/videos.py`, which carry no date (`scripts/fix_annots.js`
  new). Outside the skill, under `tests/exam_prep/`: the sample hub's §1 and
  chassis (`fixtures/site/`), `test_assemble.py`, `test_cram_check.py`, `test_ingest_scripts.py`, `test_mock_leak.py`,
  `test_notes_size.py`, `test_own_page_flow.py`, `test_verify_notes_templates.py`, `test_verify_page.py`,
  `test_videos.py`.
- **Changes:** every one is for a new hub or a reopened one; a hub mid-exam keeps its copies.
  - FB-094, S34, S6, S18: a subsection teaches its idea once, small case first: the problem, a case
    counted by hand and drawn, a walk-through that says where each number comes from, the formula
    built from it, then the concise box, How it's tested and the worked example. The box used to
    open the subsection. It may now be a table, a Rule line or both, with new labels Letters, Needs
    and Gets, and Trap may repeat. `notes_size.py` reports a box with nothing before it, and
    `04-write` step 4.7 sends that subsection back; a page still builds with it (FB-015). The
    backbone names each subsection's small case (`Small cases:`), and `03-backbone` step 7 gives
    its counts a `value-` section of the checker (P.O, P.O2, P1.C1, P1.C11, P1.C15, P1.C19, P1.C24,
    Q2.C2, Q2.C20, Q1.C6, Q1.C10).
  - FB-096, S35: the word caps are 550 (Know cold), 350 (Use) and 120 (Recognize), where 900, 600
    and 150 left the notes too long (P.O, Q2.C2).
  - FB-078, S21: a Must-know line says what to be able to do and never restates the rule (P1.C1).
  - FB-127: the notes' form counts as a format the student hasn't seen, so a pilot of it is asked
    about and listed first, until the profile's `Notes form (S34)` line (P.O2).
  - FB-032, new: intake asks what the student already knows, for PLAN.md's `Knows:` line (P1.C10,
    Q1.C4, Q1.C5, Q2.C18, Q2.C23).
  - FB-200, new: the tutor's "Teach me a topic" (P1.C2, P1.C10 to P1.C16, P1.C26, Q1.C1 to Q1.C12,
    Q1.C21, Q2.C16, Q2.C17, Q2.C25, Q2.C26).
  - FB-201, new: a day plan in the cram order, checked by `cram_check.py`, written by the build and
    by each opening of the cram night (P1.C8, Q2.C12).
  - FB-184, new: the rail of a page several exams share names the exam that added each run of
    sections (P1.C6).
  - FB-135, FB-136, FB-140, FB-146: the sheet has no fill target, starts from the exam's question
    types, and keeps no blank box for handwriting. With no mock pending, space a cut frees goes to a
    question type that lacks an item, else to a larger body (Q.O, Q2.C1, Q1.C32 to Q1.C40, Q2.C10,
    Q2.C29).
  - FB-108: reviewed fixes may go in with one writer per file, in parallel, while no mock is untaken (P1 (section 2), Q2
    (section 2)).
  - FB-118: STATUS records the sharing the publish result reports (P1.G10, Q2.G7).
  - L52: what to do when a safety classifier stops the work more than once (Q2.C6, Q2.C7, Q2.G2).
  - S10: `assemble.py` refuses a plain-text subscript (`x_i`) outside code and math (P.O2).
  - `compare-notes.py` requires a worked example's Result to be the checker's as pasted, and within an
    example only that can fail. Any other value the checker doesn't print is a CHECK line, which
    `05-verify` step 2 settles, and a value left out is a WARN. The section reviewer compares each
    step and table cell with the checker's (P1.G2, Q2.G9).
  - `fidelity.py` reads a citation wrapped over a line or in a heading, and the banner labels
    `Under review` and `Not written yet` (P1.G3).
  - `mock_leak.py` reads citation ids from MANIFEST.md, so one with no digit counts (Q2.G10).
  - `assemble.py` refuses `</script` in a script file it inlines (Q2.G8).
  - `render_pdf.sh` stops, naming the repair (`scripts/fix_annots.js`, new), on a PDF page poppler
    can't open, where it used to exit 0 with an empty page (P1.G1).
  - `verify_page.mjs` takes its `-top` shot at the page's top. The pinned figure check used to leave
    the page at a figure link, so no shot showed the title (found in this round's review).
  - `11-next-exam` step 5.2 recopies `fidelity.py` and `compare_notes.py` too, and `01-ingest` lists a course
    folder page by page and records the printed slide numbers (P1.G4, P1.G6, P1.G7, Q2.G11).
- **Retired:** none (K05's part of S7 was a trial with no id of its own).
- **Backlog:** K04 `kept (round 5)`; K05 `dropped (round 5)`, its text out of S7, the Write brief,
  `07-cheatsheet`
  step 3, the sheet template's comment and `compare-notes.py`; K06 stays `open`.
