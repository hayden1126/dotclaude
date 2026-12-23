# 06 Site

Baseline as of 2026-12-22; changes only via `12-retro`.

The site is one long notes page, `_build/notes.html`, built from the verified notes and published
as a private artifact (FB-110). Converters turn each notes file into an HTML fragment in parallel;
the main session alone generates the step-throughs, writes the exam-day map, assembles the page,
checks it in a browser and publishes it.

## Step 1: Check the inputs

- `05-verify` is done: everything in its "Done when" holds (`selftest.py` prints `ALL PASS`, no
  `TODO-VERIFY` is left, the findings are settled, `linkcheck.py` exits 0, the fixes are
  committed). For a pilot unit ("A pilot for a new format" below, while STATUS holds no `Pilot:
  <unit> done` line), those hold for its sections,
  with `linkcheck.py --sections <its sections>` exiting 0. The self-test is what vouches for the step-throughs' traces, and `assemble.py`
  refuses a fragment that still holds a `TODO-VERIFY`.
- `_build/CHASSIS.md` and `_build/CONVERT.md` are the hub's copies of the skill's templates.
- `_build/chassis.html` is a copy of `<skill>/templates/notes-chassis.html` with its placeholders
  filled from CLAUDE.md's exam facts (course, exam, the date, time, allowed materials) and
  MANIFEST.md's rows (the scope), and its opening comment dropped. With the title, fill the
  head's `{{SEARCH SUMMARY}}`, the content of its `<meta name="claude:search">` tag (FB-126): two
  to four plain sentences on the course and the exam (what the course is, which exam, its date and
  the scope), with no markup and no double quotes. `assemble.py` refuses a placeholder left in it,
  that one included.
- Plain-text notes (`04-write`, step 6) skip this stage: the student reads the Markdown.

## Step 2: Generate the step-throughs

A figure the backbone's shortlist marks `step-through` is the main session's. A script,
`_build/verify/stepthroughs.py` beside the checker, imports the checker's own functions (the
module `examples.py` runs), runs them on the figure's instance, and writes from that one trace
(FB-117: no frame is typed by hand, so the student steps through the trace the self-test vouches
for):

- `_build/frag/step-<fig-id>.html`: the figure, in CHASSIS.md's step-through form (its SVG,
  caption, `.fig-controls` buttons and status line), showing the first frame;
- `_build/frag/step-figs.js`: every handler, `window.NotesFig['<fig-id>']`, with the frames
  embedded as data, each `<` in it written `\u003c` (`json.dumps(frames).replace("<", "\\u003c")`):
  a `</script>` in a frame would end the page's script, and `assemble.py` refuses one;
- `_build/frag/steps.json`: what the browser check expects of each figure,
  `{"<fig-id>": [{"act": "<mode>", "frames": <presses of Next to the last frame>, "final": "<text
  the last frame shows>"}]}`, one entry per mode (`act` left out for a figure with one).

Start from `<skill>/templates/stepthrough-example/` (a two-mode figure, its handler and its
`steps.json`). Rerun the script whenever the checker changes, so a convention change regenerates
every figure.

## Step 3: Convert, one agent per section

Load the delegation skill first (FB-003). Fill one brief per notes file from
`<skill>/templates/agent-briefs.md`, section "Convert", and spawn them all at once, unnamed (L45),
each writing its own `_build/frag/secN.html`. Each converter draws its section's static figures
(every tree or graph example gets one, never ASCII: FB-115) and leaves step-through markers in
place. Converters use only the chassis's classes (FB-120).

When they return, `git status` names nothing but the fragments and steps 1 and 2's files (a
converter that ran `assemble.py` left a page: delete it; step 5 builds it). Compare each fragment
with its notes file by script, never by eye: copy `<skill>/templates/fidelity.py` to
`_build/verify/fidelity.py`. It reads a citation as one of MANIFEST.md's doc ids in brackets, bare
or with a locator, so it needs the hub root's MANIFEST.md with its Doc id column, and fails without
it. First `python3 -I _build/verify/fidelity.py --self-test` must print
`SELF-TEST OK`: a clean pair passes, and a dropped sentence, a changed number, two swapped steps
and a dropped citation planted into each fragment are caught. `python3 -I
_build/verify/fidelity.py` then compares headings, text, citations, links, callouts and steps as
CONVERT.md maps them, prints one line per difference with its section, and exits 1 on any: fix
the fragment and rerun it. Then read each report's list of bare references: wire each in the
notes (a link with the backbone's id; a mention inside its own subsection stays text, S12), rerun
`linkcheck.py`, and make the same edit in that section's fragment (a larger change: have the section
converted again), then run `fidelity.py` again on the sections touched.

## Step 4: The exam-day map

Write `_build/frag/examnav.html` from the backbone's "How it's tested" table (FB-113): a
`<details class="examnav">` whose summary names it, then in its `.ebody` a `.efound` read-first
line (the conventions that change every answer, linked), a `.egrid` of `.eq` groups (an `.eqh`
heading, then one `<li>` per question shape: the shape in `<b>`, its section as an `xref`, its
practice questions), and an `.edrill` line naming what to drill hardest. Every link uses a
backbone id. A shape that tests only what a topic cut takes out (the backbone's Conventions cut
lines) stays out of the map. Each section the map names carries its depth label (S33) beside its
`xref`: the label's words alone (Know cold, Use, Recognize), in parentheses after the link, plain
text, without the statement it rests on: `<a class="xref" href="#sec-2-walks">§2.2 Walks</a> (Use)`.

The fragment holds no cram block and no `open` attribute: `assemble.py` refuses both. Once
`08-practice` step 7 has written `practice/cram-order.md`, `assemble.py` renders the map's cram
block from it on every build (K02) and opens the map, so the cram order shows at the top of the
page: a `div.ecram` at the start of the `.ebody`, the short plan first as its own `.eq` group,
`Short plan (<M> min)`, then one `.eq` group per tier, its `.eqh` the tier's name and minutes, one
`<li>` per row (its one thing in `<b>`, its section as an `xref` to the section's anchor, its
depth label), then the skip list in an `.edrill` line (an older cram order's Out of time line
after it). Its mock and timed practice lines and `## Tonight` stay in the file only. The file is the
one source, and
nothing edits the rendered block. Before the file exists the map stays closed.

## Step 5: Assemble and check

From the hub root:

1. `python3 -I <skill>/scripts/assemble.py` writes `_build/notes.html`. It refuses a missing or
   misnamed fragment, a script, style or unknown class in one, and a FIG marker with no
   step-through. It ends the page with a source key built from `MANIFEST.md` (a row per code the
   page cites, each citation linked to its row), and refuses a citation whose code has no
   `MANIFEST.md` row. A refusal of a citation that "has an href of its own" means the hub has a
   hand-built source key: remove it as `11-next-exam` step 5.2 ("Reconcile the templates") says,
   then rebuild. It renders the map's cram block (step 4), and reads PLAN.md's `Review view:` line
   (`_build/CHASSIS.md`): with minutes, it keeps the Review / Full notes toggle and fails when the
   Review view takes longer to read (both numbers printed); with `none: <why>` or no line, it strips
   the toggle and refuses any `.rv` block (`07-cheatsheet`, "Tag the review"). With the toggle, it
   prints the view's minutes on every build, `Review view: about <m> minutes of reading (<w> words
   at 150 a minute), of PLAN.md's <N>`. A subsection whose Depth line reads `Not on <exam>` leaves
   the Review view whole. An old chassis, copied before that rule, lacks it in its Review view
   script, and `assemble.py` warns so on every build, naming the recopy: `11-next-exam` step 5.2's
   chassis copy, or the same `cat` of `<skill>/templates/notes-chassis.html`, its placeholders
   filled as step 1 says.
2. `python3 -I <skill>/scripts/linkcheck.py --html _build/notes.html`: every in-page link
   resolves, no id repeats, and every citation links to the source key.
3. `node <skill>/scripts/verify_page.mjs _build/notes.html _build/shots --steps
   _build/frag/steps.json` (leave `--steps` out when there are no step-throughs) with
   `allowed_domains` cdnjs.cloudflare.com, fonts.googleapis.com and fonts.gstatic.com (L20 to L22).
   It checks math (TeX errors too), overflow (with the worked examples and the map opened too),
   links, fonts, closed examples, scroll-spy and every step-through's runs, forward and back, at 390
   and 1280 px in light and dark, and saves screenshots to `_build/shots/` (gitignored). Its long
   jump clicks the rail's last entry from the top and its first from the bottom, and checks each
   heading lands at the top, in Chromium and in WebKit, Safari's engine, where a jump the rail cuts
   short shows (C1); without Playwright's WebKit it prints a WARN line naming `npx playwright
   install webkit`, for the user to run in their terminal. On a page with the toggle it runs it all
   again in the Review view, its screenshots named `-review`, and checks what the view shows and
   hides. A build never passes its
   `--no-long-jump`, which is for the skill's own tests. It finds
   Playwright in `_build/node_modules/`, the hub's `node_modules/` or npm's global root, or at the
   package directory `EXAM_PREP_PLAYWRIGHT` names, set from the hub CLAUDE.md's Tools line
   (`00-intake` step 4; a hub without the line gets it the first time Playwright is found, so no
   later session hunts again). With none, it says so and exits 2: install it
   once outside the hub's tracked files (`npm install playwright` in `_build/`, whose
   `node_modules/` and `package*.json` are gitignored), with `allowed_domains` registry.npmjs.org
   (a sandbox denial names any other host it needs). Its browser comes from the user's terminal:
   sandboxed Bash can't write Playwright's browsers dir, so ask them to run `npx
   playwright@<the version _build/ installed> install chromium-headless-shell` there.
4. Look at the screenshots yourself against `<skill>/templates/chassis-shots/`: the checks pass on
   a page that still looks wrong.

Fix a failure at its source (the notes, a fragment, the map), never by editing `notes.html`, and
rerun from step 1.

## Step 6: Publish

- Publish `_build/notes.html` with the Artifact tool, private (FB-110), and put the URL in STATUS.
  Every artifact's STATUS line, this one's and each later one's (a sheet, a mock page, the watch
  list), records its owner account and its sharing beside the URL (`<URL> v2, owner <account>,
  sharing: private`), so a later session knows before it tries whether it can republish there. The
  sharing is copied from what the publish result, or a read of the artifact after it, reports, never from what was asked for
  (FB-118); when neither reports it, write `sharing: not reported`. A page that turns out shared more
  widely than private: tell the student at once, since only they can change it.
- When the URL can't be updated (another account owns it, or the session has no write access to
  it), publish a new private artifact instead, record its sharing as above, and lead the hand-off
  with the new link, first in the message, said to replace the old one. In STATUS the new line
  takes the URL's place, and the old URL stays on a line of its own marked `stale since <date>:
  <why>`, so no session republishes there or sends the student to it (FB-118, L30).
- A republish to a new artifact rewrites every link to the old URL (FB-126): `grep -rlsF '<old
  URL>' notes/ practice/cram-order.md practice/lecture-plan.md practice/videos.json _build/frag/
  STATUS.md` (`-s`: a hub with no watch list has no `practice/videos.json`, and one without
  `Study: lectures` no `practice/lecture-plan.md`) lists the
  files that hold it (the cram order's rows, the lecture plan's `Notes:` links, a cross-link
  between pages, the watch list's
  `notes_url`, from which `videos.py` renders every notes link); replace it with the new URL in
  each, but never in a finished exam's `<slug>/` subfolder, which is frozen (FB-183), the old
  URL's `stale since` line in STATUS kept as it is. Then rebuild each page whose
  files changed (step 5 for the notes page; `python3 -I <skill>/scripts/videos.py` for the watch
  list, `08-practice`'s "Watch list" item 6) and republish it, and with a lecture plan run
  `lecture_check.py` again (`08-practice` step 7). The report lists every republished artifact's
  link, the new one first.
- To open a file or folder for the student (a screenshot, a PDF), on WSL run `explorer.exe
  "$(wslpath -w <path>)"` with the sandbox off, since it starts a Windows program; its exit status
  1 is normal, not a failure (L76).
- A reopen that put the new exam's notes on a page of their own (`11-next-exam` question 10,
  FB-183) publishes that page as a new private artifact, its sharing recorded as above, only while
  STATUS has no notes page line for this exam. Once it has one (the relaunch after a pilot, which
  published the first, or a later patch), the page republishes to that URL, as the first bullet
  says. Never over the earlier exam's page: that page keeps its URL, on STATUS's `Earlier exams:`
  line, and the content its tag holds. The first publish is no republish to a new artifact, so no
  link to the earlier page is rewritten.
- Publish from the session that built the page. A republish from another session must first read
  the whole live copy, in chunks, and diff it against the build (FB-122, L30). If the
  auto-mode classifier refuses an Artifact call once, repeat the identical call once (L31).
- A deploy to the student's own site, if they have one, waits for their explicit go after they
  have reviewed the page (FB-114).
- A screenshot bug report from the student is reproduced with their platform's scrollbars, not
  only headless (FB-119, L12).

## A pilot for a new format

When the build uses a format the student hasn't seen (a new layout, a product the skill doesn't
ship, or the notes' form, STYLE S34, while the profile has no `Notes form (S34)` line), the pilot is offered with the plan's questions (`00-intake` step 3, question 9; at a
reopen, `11-next-exam` step 3, question 11), since nothing is asked after approval (FB-127): one
unit built and published first, then a stop for the student's comments, folded into the format's
rules before the other units' writers start. The student decides; PLAN.md's Decisions log it,
`- Pilot: <unit>, then a stop for comments (<source>)` or `- Pilot: none (<source>)`. Without a
pilot the build runs as planned.

With one, and while STATUS holds no `Pilot: <unit> done` line (below), the build writes, checks
and publishes the pilot unit alone (`04-write` step 3, then
`05-verify` and this stage for it). The other units' registry ids have no notes yet, so the
pilot's link checks run `python3 -I <skill>/scripts/linkcheck.py --sections <its sections>`
(`04-write` step 5): only those sections' notes files and registry rows are checked, and a link
to a section not written yet prints `PILOT: link to unwritten §N` and doesn't fail. This stage's
inputs (step 1) and its "Done when" hold for the pilot's sections alone, with that run in place of
the plain `linkcheck.py`. On the pilot's page, `linkcheck.py --html` and `verify_page.mjs` report
each in-page link to an unwritten section as broken: those failures, each matching a `PILOT:`
line, are expected and logged in STATUS, and any other failure is fixed as step 5 says. The full
checks, `linkcheck.py` with no `--sections` included, run once every unit exists. Then the build
stops: STATUS's next-step line reads `pilot published: waiting for the student's comments`, and
the `Build running` line comes out (hard rule 1).

On the comments, the session the student gives them in (SKILL.md, "Where you are": no stage runs
before this) writes them into the format's rules (the hub's
file that defines the format, or `_build/STYLE.md` and `_build/CHASSIS.md` for a layout), has the
pilot unit fixed to them, adds `- Notes form (S34): seen <date>` to the profile when the pilot
showed that form (`00-intake`, "The profile"), and clears the stop in STATUS: it adds the line `Pilot: <unit> done,
comments folded <date>` and sets the next-step line to `04 step 3, the units after the pilot`,
and, on a reopened hub, also sets the `Reopened build:` line to `done through 03` (`11-next-exam`'s
"The build on a reopened hub"). Then it commits and launches the build again in its own session, as `00-intake`
step 8 does (on a reopened hub, with `11-next-exam` step 6's prompt): it resumes at the other
units' writers. It never runs `04-write` step 3 itself; a session that finds the line with no
build running launches it (SKILL.md, "Where you are"). With the `Pilot: <unit> done` line in STATUS, the pilot
branches (`04-write` steps 3 and 5, `05-verify` step 5, this section and step 1, SKILL.md's
`pilot published` route) no longer apply, so the relaunched build neither stops nor asks again:
the other units build, check and publish together, with the full checks, as a build without a
pilot does. At this relaunch (`00-intake` step 8, `11-next-exam` step 6), say that the remaining
units build and publish without stopping, never that the build stops for comments.

## Done when

`assemble.py` exits 0; `linkcheck.py --html` and `verify_page.mjs` pass; the screenshots match the
chassis's look; the page is published privately and its URL is in STATUS. For a pilot unit (no
`Pilot: <unit> done` line in STATUS yet), the
same for the page that holds its sections, with `linkcheck.py --sections <its sections>` exiting
0 on the notes and the page's only link failures the ones its `PILOT:` lines name ("A pilot for a
new format"); the full checks wait until every unit exists.
