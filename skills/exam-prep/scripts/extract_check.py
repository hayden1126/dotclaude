#!/usr/bin/python3 -I
"""Check stage 02's extracts and solutions files against MANIFEST.md, from the hub root.

  extract_check.py [--root DIR]                check; exit 0 or 1
  extract_check.py --parts [--root DIR]        print the self-test's PARTS and exit 0
  extract_check.py --leak-files [--root DIR]   print the questions check's files; exit 0, 2 when
                                               a doc they must hold isn't extracted or a file
                                               can't be read, 1 on a MANIFEST.md it can't read

MANIFEST's table is read by its header names (Doc id, File, Pages, Scope, Answers, Key, Notes;
any other column, such as the optional By, is ignored); with no Doc id, File or Scope column it
fails. Notes is free text: nothing here reads it. Every row's Scope starts with `in`, `concepts
only`, `reserved`, `pending` or `out`; any other word fails. An in-scope Scope is `in` or `concepts
only`, then nothing, `PDF pp.A-B[, C-D]` or `slides #/A-#/B`, with notes in parentheses (a note
holding a page range fails: it would go unchecked); any other wording fails as SCOPE NOT
UNDERSTOOD. Each in-scope row is checked by its source's kind:
- a PDF (its File ends in .pdf): every in-scope page must be rendered under _build/pages/<doc>/
  and have a block. The in-scope pages are the Scope cell's ranges, else 1 to its Pages.
- a reveal deck (.html holding an element of class `slides`, or any .html the Scope gives a
  `slides #/A-#/B` range): every slide reveal_slice.py finds in the deck (File, under the root),
  or in that range of horizontal slides, must have a block; a range past the deck's last slide,
  one holding no slide, or a file it can't read, fails.
- a course page saved as HTML (.html with no `slides` element): checked as any other text
  source, below.
- the Ed digest (a file under sources/ed/): skipped, since it is read as it is.
- anything else (a Word file, code, an ebook): at least one block, and when it has page blocks
  and a Pages count, every in-scope page.
Blocks are the `### [<doc> <locator>] title` headers in _build/extract/*.md and
_build/solutions/*.md: `p.N` (`p.N-M` for a run of build frames), `#/h` or `#/h/v`, a question
part (`Q` and a digit: `Q3a`, `Q1.2`), a stem (`Q3 stem`) or any other name (a source without
pages; `[CODE Queue.java]` and `[L2 Quiz]` are no question blocks). Inside a question
block, a `[<doc> p.N]` cite covers that page when <doc> is the block's own or an answers file
whose `for` key names the block's doc. In an extract, a cite of another doc's page, or of a key
page of its own doc, covers nothing (that page's block goes in a solutions file). A question block
in a solutions file covers pages that way but counts as no block of its doc.

Answers is read as `yes` when the cell starts with `yes`. The tutor's attempt mark lives in each
set's own row (`no, attempted YYYY-MM-DD`, or `yes, attempted YYYY-MM-DD` for a doc with its own
key), and a separate answers file's row stays `yes`; so `yes, attempted ...` is still an answers
row and `no, attempted ...` still isn't. The mark is read only in those forms, at the cell's start
(any case; ATTEMPTED): any other wording leaves the set unattempted.

Key says where an Answers `yes` doc's answers are, read whole (trimmed, any case; read_key()):
- empty or `-`: no key, as an Answers `no` row has (KEY WITHOUT ANSWERS otherwise).
- `for HW1, HW2 and HW3` (ids joined by `,`, `&`, `and` or `, and`): a separate answers file
  solving those docs; each must be a doc id in MANIFEST (KEY NAMES NO DOC), and none its own
  (KEY NAMES ITS OWN DOC: a doc holding its own key says where; meanwhile every block and cite of
  it reads as answers, failing closed).
- `p.N` or `pp. 7-9, 11` (items N or N-M, hyphen or en dash, ascending, joined as above; a joined
  item may restate `p.`): the doc holds its own key on those pages. Only a PDF is paged: a row
  whose File doesn't end in .pdf (a Word file, a reveal deck, whatever its Pages column holds,
  such as a deck's slide count) has no pages for its locators to name, so it fails PAGES KEY ON
  AN UNPAGED DOC.
- `inline`: the doc holds its own key, each solution under its question; no key pages.
- `sections: Marking scheme, Answers` (names joined by `,`): a source without pages holds its own
  key in the sections whose block locator is one of the names (any case, runs of whitespace as
  one), then, past any spaces, nothing, a character that is no letter or digit (`Marking scheme
  (continued)`, `Marking scheme: Q2`, `Marking scheme, part 2`) or `Q` and a digit (`Marking
  scheme Q1`), whatever page reference the locator or the name carries (`Marking scheme p.2`;
  `Answers p.4` and `Answers` under `sections: Answers p.4`); `Key formulas` under `sections: Key`
  is no key section (key_section()). A deck's solution slides are
  named by fragment (`sections: #/5, #/6`; `#/5/0` is part of `#/5`). A row whose File ends in
  .pdf fails SECTIONS KEY ON A PAGED DOC, and a named section with no block in any of the doc's
  home solutions files (below) fails KEY SECTION NOT FOUND.
- anything else fails UNREAD KEY, and the row's other key checks are left out.
Solved docs: the docs a `for` key names, and every doc whose own key is pages, `inline` or
`sections:`. Answers pages (answers_cite()): every block and page of a `for` answers file; the
key pages; the key sections. Nothing else of a self-answering doc is answers: its cover, rules,
formula sheet or a "Key formulas" section stays in the extract. Extract agents keep every answer
out of _build/extract/<name>.md and write it to _build/solutions/<name>.md, one `### [<doc> Q1a]`
block per question part of a solved doc holding a `Solution [<doc> <loc>]: ...` line or the line
`No official solution.`. Every block in _build/solutions/ holding official text has one home
file (set_homes(), block_home()), and fails WRONG SOLUTIONS FILE anywhere else. A doc's homes are
the solutions files named as the extracts holding any block of it (a page, section, slide or
question block). A finished exam's extract one level down, `_build/extract/<old-slug>/<name>.md` (a
page of its own, FB-183), counts too for the blocks of a shared solutions file, one also holding a
block of a doc some top-level extract holds, since that file can't move to the archive whole. A
file holding the finished exam's blocks alone moves with its extract: left behind, it fails as if
the extract weren't there. An `out` set's question block there also lets an answers file's Key cell
go on naming the set beside one still in scope (KEY NAMES A SET NOT IN SCOPE, below). Nothing else
reads an archived extract: it covers no page and needs no solutions block.
- a part's block: the solutions file named as the extract holding its own question block (either
  one when two extracts hold it).
- a stem's block (`### [<doc> Q3 stem]`, official text a question's parts share): any home of its
  doc.
- a page or section block of an answers file whose `for` key names one doc: any home of that set.
- a page or section block of an answers file whose `for` key names two or more docs:
  _build/solutions/<its doc id in lower case>.md, its own file, holding its pages in full (the
  questions check reads it while any set it solves is unattempted); it needs no set's extract.
- a key page's or key section's block of a doc with its own key: any home of the doc.
A stem's, a single-set answers page's or a key block whose in-scope set has no block in any
extract has no home, so the questions check would never read it: it fails NO HOME FILE, naming
the set to extract first. A set that is pending, reserved or out is never told to be extracted:
an answers file keyed for one fails at MANIFEST (KEY NAMES A SET NOT IN SCOPE, below), and a
stem of one is a block of that row, as in an extract. It fails, naming the file and line:
- NO SOLUTION BLOCK: a question part of a solved doc with a block in an extract and none in any
  solutions file.
- in a solutions file: a part block naming a part no extract has (NO SUCH PART), a part with two
  blocks (TWO SOLUTIONS BLOCKS), a part block holding neither form (EMPTY SOLUTIONS BLOCK), a
  block outside its home file (WRONG SOLUTIONS FILE, above), a block with no home (NO HOME FILE,
  above).
- in an extract: SOLUTION IN AN EXTRACT, a bracketed `Solution [<doc> <loc>]` or bold
  `**Solution:**` line, fenced or not, in a block of a solved doc, or in any block (a lecture's
  too) when a cite on it names a solved doc or an answers doc; CITES AN ANSWERS PAGE, a line
  citing an answers page (answers_cite()), a `Pages:` line holding only cites and the closing
  `Coverage:` line aside; AN ANSWERS PAGE IN AN EXTRACT, a block of a separate answers file, or a
  key page's or key section's block of a doc with its own key, naming its home (above; this
  extract's own solutions file when it is one, or when the block has no home).
- in either directory: ANSWERS FILE ID ON A QUESTION, a question block (a part's or a stem's)
  labelled with a separate answers file's id (`[HW1S Q1 stem]`, `[HW1S Q1a]`): it is told to take
  the id of the set it solves (`[HW1 Q1 stem]`, or `[<set> Q1 stem]` when its Key names several),
  and gets no other failure (answers_question()).
- the lines before a file's first block header (its `# ...` title, `Sources:` and `Every page
  image was viewed.` lines pass): in an extract, a `Solution [` or `**Solution:**` line fails as
  SOLUTION IN AN EXTRACT and an answers cite as CITES AN ANSWERS PAGE, and in a file holding a
  solved doc's block they warn as that block's lines do (below); in either directory, an open
  `UNREADABLE:` flag fails and an illegible or inaudible value is listed, by file and line.
- in MANIFEST, for every in-scope row, one an `Unverified:` line skips (below) too: the Key
  checks above that read the Key cell alone (all but KEY SECTION NOT FOUND); NO KEY, an Answers
  `yes` row with an empty Key cell (or no Key column); KEY NAMES A SET NOT IN SCOPE, a `for` key
  naming a set whose Scope is `pending`, `reserved` or `out` (an answers row that is itself not
  in scope solves nothing and isn't checked): its fix is `drop it from the Key cell and cut its
  pages from <doc>'s Scope, or give <doc> the same Scope`, or only `give <doc> the same Scope`
  when the Key names that set alone (dropping it would leave the Key empty). It isn't said of an
  `out` set whose question blocks an archived extract holds (a finished exam's, FB-183) while the
  Key names a set that isn't `out`: the answers file stays whole at the top level for that set,
  its Key cell and Scope as they are. For an in-scope row the `Unverified:` skip doesn't cover,
  the two that need its blocks too: KEY SECTION NOT FOUND, and ANSWERS WITH NO PAIRING, a doc
  with its own key and no question block in any extract.
It warns, by file and line, outside a code fence in a solved doc's extract block (or before the
first block of a file holding one), for a person to read: on a loose `Solution:` line (a `####
Solution` heading, `Solutions:`), and on an answer line, one starting (after list or quote marks)
`Answer:`, `Answers:`, `Ans:`, `Final answer:`, `*Solution*:` or `Solution (<cite>):` with more than
blanks, underscores, dots or an ellipsis (an answer blank) after it. It warns too on a solutions
block for a stem while one of its parts (`Q3a`, `Q3.1`, not `Q31`) has no solutions block of its
own, or no part of it has a question block.

A doc that STATUS.md names on a line starting `Unverified: <doc>,` (material added at the
student's request without an extract, FB-013) is reported as unverified while the files count
no block for it (its own headers, or a page-less cite of it as an answers file): it fails only on
its Key cell's own checks (UNREAD KEY, NO KEY and the others that read MANIFEST.md alone, above),
gets none that need its blocks and solves nothing (no doc needs solutions blocks for it), yet its
pages and blocks are still answers (a cite of one in an extract fails CITES AN ANSWERS PAGE);
once they count one, its row is checked like any other. A STATUS.md it can't read exempts
nothing.

It prints one line per doc: what is in scope, what has a block, `(image only` entries, and
`UNREADABLE:` flags in either directory (the brief's closing `Coverage:` line, closing(), doesn't
count; a block's own line starting `Coverage:` does), each open flag then named by file and line
with its fix (a re-read at 300 dpi on a crop, or for a recording's block, a doc whose file is audio
or video or a block whose locator is a time such as `[R4 12:30]`, a re-transcribed clip: stage 02
runs unattended, so it never asks; a flag before a file's first block names the crop), and
the values marked `(illegible at 300 dpi: <what>)`, still unreadable after that re-read: counted
on the doc's line and each listed by file and line, never a failure. A value from a lecture
recording still doubtful after its clip is re-transcribed, marked `(inaudible on
re-transcription: <what>)` (01-ingest), is counted and listed the same way. Exit 1 on a page or slide
with no block, an in-scope page not rendered, a doc with no blocks, an open `UNREADABLE:` flag, a
Scope it can't read, any block for a `reserved` doc (FB-023) or for a `pending` one (its file has
arrived: give it a real Scope), or any failure above; 2 with no MANIFEST.md; 0 otherwise. Blocks
for a doc id MANIFEST lacks, or for an `out` row, are warnings.

`--parts` prints the number of question parts whose block in a solutions file holds a `Solution
[<doc> <loc>]` line (the self-test's PARTS, verify-selftest.py), in _build/solutions/*.md and
_build/solutions/*/*.md: a finished exam's archived solutions files (a page of its own, FB-183)
count, since the self-test keeps their assertions, and a part in both counts once. An answers
file's page blocks and a `No official solution.` block never count. With no MANIFEST.md it exits 2 as the check does, so
a wrong root never reads as 0 parts.

`--leak-files` prints the files the questions check (mock_leak.py --hub, which calls
leak_files()) reads, one line each, `questions <path>` or `allow <path>`, the path relative to
the root, sorted by path, each once. The unattempted sets are the in-scope question sets (named
by an in-scope answers row's `for` key, holding their own key, an Answers `yes` row whose Key
cell is empty or unread, since what it solves is unknown (fail closed), or with a question block
in an extract) whose own Answers cell lacks the attempt mark; an `Unverified:` line exempts none.
A known limit: a question set is found by its `Q` blocks, which the Extract brief requires, so an
unsolved question doc extracted only as page blocks (no `Q` block, Answers `no`) is no set, and
its extract is `allow`.
`questions`: every extract holding any block of an unattempted set, every existing home
solutions file of one (the homes above), and each multi-set answers file's own
_build/solutions/<doc id lower>.md, when it exists, while any set it names is unattempted; a file
serving an attempted set too is still listed. Also `questions`, beside its extract: the rendered
text of each unattempted set, and of each in-scope answers file whose `for` key names one, that
has no page or slide coverage (its File is neither a PDF nor a reveal deck, so the main check
can't see an omitted question): a Word file's `_build/text/<doc lower>.md`, else
`_build/text/<doc>.md`, and a course page's own source (File `.html` or `.htm`, not a deck), when
it exists; a missing one adds nothing. `allow`: every other extract. A PDF's `_build/text/<doc>/`
and a deck's source are never listed, and rendered text never stands in for an extract, so every
doc the check must read has to be extracted first. An unattempted set with no
block in any extract (such as a source added unverified by 11-next-exam) prints `no file holds
<doc>, an unattempted set: no extract holds a block of it; extract it, then rerun`, and an
in-scope answers file whose `for` key names an unattempted set, with no block or cite in a listed
solutions file (one added late), prints `no file holds <doc>, the answers to an unattempted set
(<set>[, <set>]): no solutions file holds a block of it; extract it, then rerun`, on stderr, the
reasons joined with `; `, and it exits 2. With no unattempted set it prints nothing. It exits 0;
2 with no MANIFEST.md, one with no rows under a header it knows (the main check's reason, on
stderr), a doc it must read that no file holds (above), or an extract or solutions file that isn't
UTF-8, or a course page it must decide (an unattempted set's, or an answers file's solving one)
that isn't (`can't read the hub: <file> isn't UTF-8 text`, as mock_leak.py --hub says); 1 on a
MANIFEST.md it can't read. The main check fails a doc whose .html source isn't UTF-8 with
`<DOC>: <file> isn't UTF-8 text: save it as UTF-8, then rerun`, never guessing what it holds.
Stdlib only, plus reveal_slice.py from this directory."""

# macOS: /usr/bin/python3 is Apple's 3.9, too old for this script, so re-run it under Homebrew's
# python. The same block heads every script with this shebang (tests/setup/test_python_preamble.py).
import sys
if sys.platform == "darwin" and sys.version_info < (3, 12):
    import os
    if "dotclaude-reexec" not in sys._xoptions:
        for _py in ("/opt/homebrew/bin/python3", "/usr/local/bin/python3"):
            if os.access(_py, os.X_OK):
                os.execv(_py, [_py, "-I", "-X", "dotclaude-reexec", *sys.argv])
    sys.exit(f"{sys.argv[0]}: needs python3 3.12 or newer (brew install python)")

import argparse
import contextlib
import importlib.util
import io
import os
import re
import sys

# A block header. A question's locator is `Q` and a digit (`Q1`, `Q1a`, `Q1.2`, `Q12b`), with ` stem`
# for a stem (`Q3 stem`); any other name, `Queue.java` or `Quiz` among them, is an `other` block.
HEADER = re.compile(r"^###\s+\[(?P<doc>[A-Za-z0-9_.-]+)\s+(?:p\.(?P<page>\d+)(?:-(?P<end>\d+))?"
                    r"|(?P<frag>#/\d+(?:/\d+)?)|(?P<q>Q\d[\w.]*(?: stem)?)|(?P<other>[^\]]+))\]")
CITE = re.compile(r"\[(?P<doc>[A-Za-z0-9_.-]+)\s+(?P<loc>[^\]]+)\]")
CITE_PAGES = re.compile(r"pp?\.\s*(?P<page>\d+)(?:\s*-\s*(?P<end>\d+))?")
IMAGE_ONLY = re.compile(r"\(image only\b", re.I)
UNREADABLE = re.compile(r"\bUNREADABLE:")
# A value still illegible after the re-read at 300 dpi, marked so (02-extract): counted per doc
# and listed by file and line, never a failure, since stage 02 runs unattended and no further
# read can recover it.
ILLEGIBLE = re.compile(r"\(illegible at 300 dpi:\s*[^)\s][^)]*\)", re.I)
# A recording's value still doubtful after its clip is re-transcribed (01-ingest): the same.
INAUDIBLE = re.compile(r"\(inaudible on re-transcription:\s*[^)\s][^)]*\)", re.I)
MARKED = re.compile(ILLEGIBLE.pattern + "|" + INAUDIBLE.pattern, re.I)
# A recording (01-ingest): a doc whose file is audio or video, or a block whose locator is a time,
# `### [R4 12:30]`. Its open flag is re-read by re-transcribing a clip, not at 300 dpi on a crop.
MEDIA_FILE = re.compile(r"\.(?:mp3|m4a|wav|flac|ogg|opus|aac|mp4|m4v|mkv|webm|mov|avi)$", re.I)
TIME_LOC = re.compile(r"\d{1,2}:\d{2}(?::\d{2})?(?:\s*-\s*\d{1,2}:\d{2}(?::\d{2})?)?")
REREAD = {False: "re-read it at 300 dpi on a crop (02-extract step 3.2)",
          True: "re-read it by re-transcribing a clip of that stretch (01-ingest)"}
PAGE_FILE = re.compile(r"p-(\d+)\.png$")
# The Scope cell of an in-scope row, after its parenthetical notes are dropped: `in` or `concepts
# only`, then nothing, `PDF pp.A-B[, C-D]` (or `p.A`) or `slides #/A-#/B`. Anything else is
# refused rather than guessed at, since a misread range would leave pages unchecked.
SCOPE = re.compile(r"(?:in|concepts only)\s*(?:,\s*(?P<rest>.*))?", re.I)
SCOPE_PAGES = re.compile(r"(?:PDF\s+)?pp?\.\s*(?P<r>\d+(?:\s*-\s*\d+)?(?:\s*,\s*\d+(?:\s*-\s*\d+)?)*)")
SCOPE_SLIDES = re.compile(r"slides\s+#/(\d+)\s*-\s*(?:#/)?(\d+)")
# MANIFEST's Key cell, read whole (trimmed, any case; read_key()): a form it doesn't know fails
# UNREAD KEY rather than being read in part, since a joiner a parser stops at would drop a solved
# doc or a key page with exit 0.
# - `for <id>( <join> <id>)*`, a join being `,`, `&`, `and` or `, and`: a separate answers file.
#   Every id must be a doc id in MANIFEST (KEY NAMES NO DOC), and none the row's own (KEY NAMES
#   ITS OWN DOC).
# - `p.N`, `pp. <list>` (items N or N-M, hyphen or en dash, ascending, joined as above; a joined
#   item may restate `p.`, as in `p.3 and p.4`): the doc's own key pages, on a PDF only
#   (PAGES KEY ON AN UNPAGED DOC).
# - `inline`: the doc's own key, each solution under its question; no key page.
# - `sections: <name>(, <name>)*`: a source without pages; its key is the blocks whose locator is
#   one of the names (any case, runs of whitespace as one).
DOC_WORD = r"[A-Za-z0-9_.-]*[A-Za-z0-9_-]"
KEY_JOIN = r"(?:\s*,\s*(?:and\s+)?|\s*&\s*|\s+and\s+)"
KEY_FOR = re.compile(r"for\s+(?P<list>" + DOC_WORD + r"(?:" + KEY_JOIN + DOC_WORD + r")*)", re.I)
KEY_REF = r"\d+(?:\s*[-" + chr(0x2013) + r"]\s*\d+)?"
KEY_PAGES = re.compile(r"pp?\.\s*" + KEY_REF + r"(?:" + KEY_JOIN + r"(?:pp?\.\s*)?" + KEY_REF + r")*",
                       re.I)
KEY_SECTIONS = re.compile(r"sections:\s*(?P<list>[^,\[\]]+(?:,[^,\[\]]+)*)", re.I)
KEY_FORMS = ('"for HW1, HW2", "pp. 7-9, 11", "inline" or "sections: Marking scheme, Answers"')
# The tutor's attempt mark at the start of a set's Answers cell: `no, attempted YYYY-MM-DD` or
# `yes, attempted YYYY-MM-DD`, any case. Any other wording (`not attempted`, `no (attempted
# soon)`) is no mark, so the set stays unattempted (fail closed).
ATTEMPTED = re.compile(r"\s*(?:yes|no)\s*,\s*attempted\b", re.I)
NOTE_RANGE = re.compile(r"\bpp\.\s*\d|\bp\.\s*\d+\s*-\s*\d")
KINDS = ("in", "concepts", "reserved", "pending", "out")
EN_DASH = chr(0x2013)
# STATUS.md's `Unverified: <doc>, <section ids>, <date>` line (11-next-exam, FB-013), as a list
# item or bare; a mention mid-line names nothing.
UNVERIFIED = re.compile(r"^[-*\s]*Unverified:\s*([A-Za-z0-9_.-]*[A-Za-z0-9_-])(?=[,\s]|$)", re.M)
# The extract brief's closing line, whole: `Coverage: <range>; N blocks; K image only (...); U
# flagged unreadable.` Older extracts end it `0 UNREADABLE.` or, with `1 (image only: p.1)`,
# `UNREADABLE: none.`. The flagged count may carry its detail, in parentheses or after a colon
# (`1 flagged UNREADABLE: p.3 weight.`). A `Coverage:` start, even with `; N blocks;` after it,
# is a solution's or a tool's line as often as not (`Coverage: 4/5 statements; 3 blocks; 2 of 3
# branches` lacks the image-only and unreadable parts). mock_leak.py's NOTE_LINE mirrors this.
COVERAGE = re.compile(r"^Coverage:\s.*;\s*\d+\s+blocks?\s*;\s*\d+\s*\(?image\s+only\b.*;\s*"
                      r"(?:\d+\s+(?:flagged\s+)?unreadable(?:\s*\(.*\)|\s*:.*)?"
                      r"|unreadable:\s*none)\.?\s*$", re.I)
# A part's `Pages:` line, and each page list in a cite's locator: `p.2`, `pp. 2-3`, `P.3`, a range
# with an en dash, `pp.2, 5`; `p.2, p.3` is two lists.
PAGES_LINE = re.compile(r"^[-*\s]*Pages:(.*)")
LOC_PAGES = re.compile(r"\bpp?\.\s*(?P<list>\d+(?:\s*[-–]\s*\d+)?"
                       r"(?:\s*,\s*\d+(?:\s*[-–]\s*\d+)?)*)", re.I)
SEPARATORS = re.compile(r"(?:[\s,;&]|and\b)*")
# A question part's locator: HEADER's `q` with no ` stem`.
PART = re.compile(r"Q\d[\w.]*")
# A solution in an extract, either form the extract format has written: the bracketed
# `Solution [<doc> <loc>]` (bold around the word or the whole marker, `Official` before it, a list,
# quote or heading mark first, more cites after it) then a colon or the line's end, so starter code
# such as `solution[i + 1] = best(i)` isn't one; or the bold `**Solution:**`, `**Solution**`,
# `**Official solution:**`. Neither is ever code, so both count inside a fence too.
CITED = r"\[[A-Za-z0-9_.-]+\s+[^\]\s][^\]]*\]"
BRACKETED = re.compile(r"^[-*>#\s]*(?:\*\*)?(?:official\s+)?solutions?(?:\*\*)?\s*" + CITED
                       + r"(?:\s*" + CITED + r")*(?:\*\*)?\s*(?::|$)", re.I)
BOLD = re.compile(r"^[-*>#\s]*\*\*(?:official\s+)?solutions?\s*:?\s*\*\*", re.I)
# A loose `Solution:` line (`Solutions:`, a `#### Solution` heading): question text as often as an
# answer, so a warning, read outside a code fence only.
LOOSE = re.compile(r"^[-*>#\s]*(?:\*\*)?(?:official\s+)?solutions?\b(?:\*\*)?\s*(?:\[|:|\*\*|$)",
                   re.I)
# A solutions block's two forms (the extract brief): `Solution [<doc> <loc>]: ...` (a list mark
# before it, more cites after it, then a colon or the line's end), or the line `No official
# solution.` alone.
SOLVED = re.compile(r"^[-*\s]*Solution \[[A-Za-z0-9_.-]+\s+[^\]\s][^\]]*\](?:\s*" + CITED
                    + r")*\s*(?::|$)")
NO_SOLUTION = "No official solution."
# An answer line in a solved doc's extract block: after any list or quote marks, `Answer:`,
# `Answers:`, `Ans:`, `Final answer:` (bold or not), `*Solution*:` or `Solution (<cite>):`. Question
# text uses these too (`Answer: ____` is the blank the student fills), so a warning, read outside a
# code fence only, and none when what follows is only blanks, underscores, dots or an ellipsis.
ANSWER_LINE = re.compile(r"^(?:\s*(?:[-+*]|\d+[.)])\s+|\s*>\s?)*\s*"
                         r"(?:(?:\*\*)?(?:answers?|ans|final\s+answer)\s*:(?:\*\*)?"
                         r"|\*solution\*\s*:|solution\s*\([^)]*\)\s*:)(?P<rest>.*)$", re.I)
ANSWER_BLANK = re.compile(r"[\s_.\\" + chr(0x2026) + r"]*")
# A file's opening lines that pass as they are: its `# ...` title, `Sources:` and `Every page image
# was viewed.`
PREAMBLE_OK = re.compile(r"^(?:#\s|Sources:|Every page image was viewed\.)")
# CommonMark: an opener is at most 3 spaces in, a run of 3+ backticks or tildes, then an info
# string (a backtick opener's holds no backtick). A closer is at most 3 spaces in, a run of the
# opener's character at least as long, then nothing but blanks. Anything else is fence content.
OPENER = re.compile(r"^ {0,3}(?P<mark>`{3,}(?=[^`]*$)|~{3,})")
CLOSER = re.compile(r"^ {0,3}(?P<mark>`{3,}|~{3,})[ \t]*$")
DIRS = ("extract", "solutions")
# A MANIFEST.md whose table header this reader doesn't know (`| Id | File | ... |`) yields no rows;
# every mode refuses it rather than reading it as a hub with no docs.
NO_ROWS = "MANIFEST.md has no rows under a `| Doc id | File | ... |` header"

def numbers(text):
    """`17-20, 23` -> {17, 18, 19, 20, 23}."""
    out = set()
    for a, b in re.findall(r"(\d+)(?:\s*-\s*(\d+))?", text):
        out.update(range(int(a), int(b or a) + 1))
    return out


def norm(name):
    """A section name or block locator as a key section matches it: any case, runs of whitespace
    as one."""
    return " ".join(name.split()).lower()


def read_key(cell):
    """A Key cell, read whole: {"cell": as written, "form": None (empty or `-`), "for", "pages",
    "inline", "sections" or "unread", "docs": the ids a `for` key names (doc ids or not), "pages":
    the key pages, "names": {norm() of each key section: the name as written, its whitespace
    collapsed}}."""
    cell = cell.strip()
    out = {"cell": cell, "form": None, "docs": set(), "pages": set(), "names": {}}
    if cell in ("", "-"):
        return out
    m = KEY_FOR.fullmatch(cell)
    if m:
        out["form"] = "for"
        out["docs"] = {w for w in re.split(KEY_JOIN, m.group("list"), flags=re.I) if w}
        return out
    if KEY_PAGES.fullmatch(cell):
        last = 0
        for a, b in re.findall(r"(\d+)(?:\s*[-" + EN_DASH + r"]\s*(\d+))?", cell):
            lo, hi = int(a), int(b or a)
            if hi < lo or lo <= last:  # a range running backwards, or items out of order
                out["form"] = "unread"
                return out
            out["pages"].update(range(lo, hi + 1))
            last = hi
        out["form"] = "pages"
        return out
    if cell.lower() == "inline":
        out["form"] = "inline"
        return out
    m = KEY_SECTIONS.fullmatch(cell)
    names = [" ".join(n.split()) for n in m.group("list").split(",")] if m else []
    if names and all(names):
        out["form"] = "sections"
        out["names"] = {norm(n): n for n in names}
        return out
    out["form"] = "unread"
    return out


def manifest_rows(path):
    """{doc id: {"file", "pages", "scope", "kind", "answers", "attempted", "key"}} for every row
    of the table, `attempted` whether its Answers cell starts with the attempt mark (ATTEMPTED),
    `key` read_key()'s reading of its Key cell. Columns are found by their header names, so an
    older MANIFEST with fewer columns reads (with no Key column, every Key cell is empty)."""
    rows, cols = {}, None
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.lstrip().startswith("|"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if cols is None:
                if cells and cells[0].lower().startswith("doc"):
                    cols = {name.lower(): i for i, name in enumerate(cells)}
                    lacking = [c for c in ("file", "scope") if c not in cols]
                    if lacking:
                        raise ValueError(f"MANIFEST.md's table has no {' or '.join(lacking)} "
                                         "column")
                continue
            if re.fullmatch(r"[\s:-]*", cells[0]):
                continue
            if not re.fullmatch(r"[A-Za-z0-9_.-]+", cells[0]):
                raise ValueError(f"a MANIFEST.md row whose Doc id isn't a bare id: {line.strip()}")

            def cell(name):
                i = cols.get(name)
                return cells[i] if i is not None and i < len(cells) else ""
            scope = cell("scope")
            word = (re.match(r"[a-z]+", scope.lower()) or [""])[0]
            rows[cells[0]] = {"file": cell("file").strip("`"), "pages": cell("pages"),
                              "scope": scope, "kind": word,
                              "answers": cell("answers").lower().startswith("yes"),
                              "attempted": bool(ATTEMPTED.match(cell("answers"))),
                              "key": read_key(cell("key"))}
    return rows


def key_of(row):
    """A row's Key form when it answers (None for any other row)."""
    return (row.get("key") or {}).get("form") if row and row.get("answers") else None


def own_key(row):
    """Whether a row is a doc holding its own key: pages, `inline` or `sections:`."""
    return key_of(row) in ("pages", "inline", "sections")


def solved(rows, idle=frozenset()):
    """The docs with official solutions: each doc an in-scope Answers `yes` row's `for` key names,
    and each such row's own doc when its Key is pages, `inline` or `sections:`. A row that is
    reserved, pending or out, or whose key is missing or unread, solves nothing, nor does a row in
    `idle` (an `Unverified:` line skips it, main()); every other check reads that row as written,
    so a cite of its pages is still an answers cite."""
    out = set()
    for doc, row in rows.items():
        if row.get("kind") not in ("in", "concepts") or doc in idle:
            continue
        if key_of(row) == "for":
            out |= row["key"]["docs"]
        elif own_key(row):
            out.add(doc)
    return out


def rendered(root, doc):
    d = os.path.join(root, "_build", "pages", doc)
    if not os.path.isdir(d):
        return set()
    return {int(m.group(1)) for m in map(PAGE_FILE.search, os.listdir(d)) if m}


def span(m):
    lo = int(m.group("page"))
    return range(lo, max(lo, int(m.group("end") or lo)) + 1)


def closing(lines):
    """The indices of the file's closing `Coverage:` lines: a line of the brief's form (COVERAGE)
    with nothing but blank lines after it up to the next block header or the end of the file. Any
    other line starting `Coverage:` is the block's own text."""
    out, tail = set(), True
    for i in range(len(lines) - 1, -1, -1):
        if HEADER.match(lines[i]):
            tail = True
        elif COVERAGE.match(lines[i]):
            if tail:
                out.add(i)
            tail = False
        elif lines[i].strip():
            tail = False
    return out


def fenced(lines):
    """The indices of the lines in a closed code fence, its fence lines included, paired as
    CommonMark pairs them (OPENER, CLOSER: a line with an info string or 4+ spaces of indent closes
    nothing). A fence still open at the next block header or closing line ends there unclosed.
    With any fence unclosed, or a closed one holding a line that could open a fence (a forgotten
    closer, nested markdown), the pairing can't be trusted: no line counts as fenced there, so
    the loose-marker warning reads every line (fail closed)."""
    spans, unclosed, start, mark = [], False, None, None
    ends = closing(lines)
    for i, line in enumerate(lines):
        line = line.rstrip("\r\n")
        if start is not None and (HEADER.match(line) or i in ends):
            unclosed, start = True, None
        if start is None:
            f = OPENER.match(line)
            if f:
                start, mark = i, f.group("mark")
            continue
        f = CLOSER.match(line)
        if f and f.group("mark")[0] == mark[0] and len(f.group("mark")) >= len(mark):
            spans.append((start, i))
            start = None
    if unclosed or start is not None:
        return set()
    return {i for a, b in spans
            if not any(OPENER.match(line.rstrip("\r\n")) for line in lines[a + 1:b])
            for i in range(a, b + 1)}


def loc_pages(loc):
    """The page numbers a cite's locator names (LOC_PAGES), every list and range in it."""
    out = set()
    for m in LOC_PAGES.finditer(loc):
        for a, b in re.findall(r"(\d+)(?:\s*[-–]\s*(\d+))?", m.group("list")):
            out.update(range(int(a), max(int(a), int(b or a)) + 1))
    return out


def files(root, kind):
    """[(path relative to root, its lines)] for each .md file right under _build/<kind>/, sorted."""
    d = os.path.join(root, "_build", kind)
    out = []
    for name in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if name.lower().endswith(".md"):
            rel = f"_build/{kind}/{name}"
            try:
                with open(os.path.join(d, name), encoding="utf-8") as f:
                    out.append((rel, f.read().splitlines(keepends=True)))
            except UnicodeDecodeError:
                raise ValueError(f"{rel} isn't UTF-8 text") from None
    return out


def archives(root, kind="extract"):
    """files() for each folder right under _build/<kind>/: the finished exams' extracts (or
    solutions files), which 11-next-exam moves there when the next exam gets a page of its own."""
    d = os.path.join(root, "_build", kind)
    return [f for name in (sorted(os.listdir(d)) if os.path.isdir(d) else [])
            if os.path.isdir(os.path.join(d, name)) for f in files(root, f"{kind}/{name}")]


def sections(lines):
    """[(header index, end index, header match)] for each block in the file."""
    heads = [(i, m) for i, m in enumerate(map(HEADER.match, lines)) if m]
    return [(i, heads[k + 1][0] if k + 1 < len(heads) else len(lines), m)
            for k, (i, m) in enumerate(heads)]


def locator(m):
    """A block header's locator, the text after its doc id inside the brackets."""
    return m.group(0).split("[", 1)[1][len(m.group("doc")):].rstrip("]").strip()


def question_docs(extracts):
    """The docs with a question block (a part's or a stem's) in any extract."""
    return {m.group("doc") for _, lines in extracts for _, _, m in sections(lines)
            if m.group("q")}


def set_homes(extracts):
    """{doc: [the names of the extracts holding any block of it (a page, section, slide or
    question block), in file order]}: a doc's home solutions files are _build/solutions/ under
    those names. An archives() extract's name keeps its folder (`exam1/hw1.md`), where its
    solutions file moves with it, and is_home() takes the file left at the top level too."""
    out = {}
    for rel, lines in extracts:
        name = rel.split("/", 2)[2]
        for _, _, m in sections(lines):
            names = out.setdefault(m.group("doc"), [])
            if name not in names:
                names.append(name)
    return out


def is_home(rel, names):
    """Whether the solutions file `rel` is named as one of the extracts in `names` (set_homes())."""
    return rel.rsplit("/", 1)[1] in {name.rsplit("/", 1)[-1] for name in names}


def block_home(m, rows, homes):
    """(the names a block in _build/solutions/ may sit under, why) for a stem's block, a page or
    section block of a `for` answers file, or a key page's or key section's block of a doc with its
    own key; ([], the set) when that set (the stem's doc, a single-set answers file's set, the
    self-keyed doc, each in scope) has no block in any extract, so no home can be named (NO HOME
    FILE); None for a part's block (solutions_check() places it by its own question block), any
    other block, a block of a row that is not in scope (a stem's among them), and a single-set
    answers page whose set is not in scope (its row fails KEY NAMES A SET NOT IN SCOPE, key_check()).
    A multi-set answers file's home is its own file, which no extract decides. `homes` is
    set_homes()."""
    doc, q = m.group("doc"), m.group("q")
    row = rows.get(doc) or {}
    if row.get("kind") not in ("in", "concepts"):
        return None
    if q:
        if PART.fullmatch(q):
            return None
        return (homes[doc], "beside its extract") if doc in homes else ([], doc)
    if key_of(row) == "for":
        docs = row["key"]["docs"]
        if len(docs) > 1:
            return [f"{doc.lower()}.md"], "its own file, since it solves several sets"
        one = next(iter(docs))
        if (rows.get(one) or {}).get("kind") not in ("in", "concepts"):
            return None
        return (homes[one], "beside the one set it solves") if one in homes else ([], one)
    if own_key(row) and answers_cite(doc, locator(m), rows):
        return (homes[doc], "beside its own extract") if doc in homes else ([], doc)
    return None

def key_section(loc, names):
    """Whether a locator is key material under a `sections:` key's names (read_key()), whatever
    page reference either carries (the page lists, LOC_PAGES, are dropped from both first, so
    `Marking scheme p.2` is under `Marking scheme`, and `Answers p.4` and `Answers` are under
    `sections: Answers p.4`): a name (any case, runs of whitespace as one), then, past any spaces,
    nothing, a character that is no letter or digit (`Marking scheme (continued)`, `: Q2`, `- Q2`,
    `, part 2`, a deck's child slide `#/5/0` under `#/5`), or `Q` and a digit (`Marking scheme
    Q1`). Another name that starts with a key name (`Key formulas` under `sections: Key`, `Marking
    scheme 2`) is not. A name that is only a page reference is read as written."""
    loc = " ".join(LOC_PAGES.sub(" ", loc).split())
    for written in names.values():
        written = " ".join(LOC_PAGES.sub(" ", written).split()) or written
        m = re.match(re.escape(written), loc, re.I)
        if not m:
            continue
        rest = loc[m.end():].lstrip(" ")
        if not rest or not rest[0].isalnum() or re.match(r"Q\d", rest):
            return True
    return False


def answers_cite(doc, loc, rows):
    """Whether a `[<doc> <loc>]` cite or block locator points into answers: any of an answers
    file (a `for` key; one naming its own doc fails KEY NAMES ITS OWN DOC, and every block and
    cite of it reads as answers meanwhile, failing closed); for a doc with its own key, one naming
    a key page (`pp. 7-9`) or a key section (`sections: Marking scheme`, key_section(), whatever
    page reference the locator carries). Nothing else of such a doc is answers (its cover, rules,
    formula sheet, a "Key formulas" section), nor anything of a row whose key is missing or unread
    (it fails NO KEY or UNREAD KEY)."""
    row = rows.get(doc) or {}
    form = key_of(row)
    key = row.get("key") or {}
    if form == "for":
        return True
    if form == "pages":
        return bool(loc_pages(loc) & key["pages"])
    if form == "sections":
        return key_section(loc, key["names"])
    return False


def blocks(root, rows):
    """{doc: {"pages", "frags", "blocks", "questions", "image_only", "unreadable",
    "unreadable_at", "illegible", "inaudible", "illegible_at"}} across _build/extract/ and
    _build/solutions/, `unreadable_at` a list of (file, line number, whether it is a recording's,
    by MEDIA_FILE or TIME_LOC) for each open flag,
    `illegible_at` one of (file, line number, the marked value) for each value marked illegible
    at 300 dpi (ILLEGIBLE) or inaudible on re-transcription (INAUDIBLE), in file order. A
    question block in a solutions file counts as no block of its doc; its cites cover pages."""
    out = {}

    def entry(doc):
        return out.setdefault(doc, {"pages": set(), "frags": set(), "blocks": 0, "questions": 0,
                                    "image_only": 0, "unreadable": 0, "unreadable_at": [],
                                    "illegible": 0, "inaudible": 0, "illegible_at": []})

    def answers(cited, own):
        """Whether a question block of `own` may cover pages of `cited`: its own doc, or an
        answers file whose `for` key names it."""
        row = rows.get(cited)
        return cited == own or (key_of(row) == "for" and own in row["key"]["docs"])

    def key_pages(doc):
        """The key pages a doc with its own key names in its Key cell (none for any other)."""
        row = rows.get(doc)
        return row["key"]["pages"] if key_of(row) == "pages" else set()
    for kind in DIRS:
        for rel, lines in files(root, kind):
            ends = closing(lines)
            for start, end, m in sections(lines):
                own = m.group("doc")
                current = entry(own)
                recording = bool(TIME_LOC.fullmatch((m.group("other") or "").strip())
                                 or MEDIA_FILE.search((rows.get(own) or {}).get("file", "")))
                question = bool(m.group("q"))
                if not (question and kind == "solutions"):
                    current["blocks"] += 1
                    if question:
                        current["questions"] += 1
                    elif m.group("frag"):
                        current["frags"].add(m.group("frag"))
                    elif m.group("page"):
                        current["pages"].update(span(m))
                for i in range(start + 1, end):
                    if i in ends:
                        continue
                    line = lines[i]
                    current["image_only"] += bool(IMAGE_ONLY.search(line))
                    flags = len(UNREADABLE.findall(line))
                    current["unreadable"] += flags
                    if flags:
                        current["unreadable_at"].append((rel, i + 1, recording))
                    for v in MARKED.finditer(line):
                        current["inaudible" if INAUDIBLE.fullmatch(v.group(0))
                                else "illegible"] += 1
                        current["illegible_at"].append((rel, i + 1, v.group(0)))
                    if not question:
                        continue
                    for c in CITE.finditer(line):
                        cited = c.group("doc")
                        if not answers(cited, own):
                            continue
                        # In an extract, a cite of another doc (an answers file's page on a
                        # part's `Pages:` line) or of its own key page covers nothing: that
                        # page's block belongs in a solutions file.
                        if kind == "extract" and cited != own:
                            continue
                        p = CITE_PAGES.fullmatch(c.group("loc").strip())
                        if p:
                            entry(cited)["pages"].update(
                                set(span(p)) - (key_pages(cited) if kind == "extract" else set()))
                        elif cited != own:
                            entry(cited)["blocks"] += 1  # an answers file without pages
    return out


def spans(nums):
    """[3, 4, 5, 9] -> "3-5, 9"."""
    out, nums = [], sorted(nums)
    i = 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        out.append(f"{nums[i]}-{nums[j]}" if j > i else str(nums[i]))
        i = j + 1
    return ", ".join(out)


def scope_of(row):
    """("all", None), ("pages", {numbers}), ("slides", (lo, hi)) or ("bad", None)."""
    scope = row["scope"].replace(EN_DASH, "-")
    if any(NOTE_RANGE.search(note) for note in re.findall(r"\([^)]*\)", scope)):
        return "bad", None
    text = re.sub(r"\([^)]*\)", " ", scope).strip()
    m = SCOPE.fullmatch(text)
    if not m:
        return "bad", None
    rest = (m.group("rest") or "").strip()
    if not rest:
        return "all", None
    m = SCOPE_PAGES.fullmatch(rest)
    if m:
        return "pages", numbers(m.group("r"))
    m = SCOPE_SLIDES.fullmatch(rest)
    if m and int(m.group(1)) <= int(m.group(2)):
        return "slides", (int(m.group(1)), int(m.group(2)))
    return "bad", None


def page_scope(row, scope):
    """The in-scope page numbers, or None when the row gives neither a range nor a count."""
    kind, value = scope
    if kind == "pages":
        return value
    if row["pages"].isdigit():
        return set(range(1, int(row["pages"]) + 1))
    return None


def reveal_slice():
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location("reveal_slice",
                                                  os.path.join(here, "reveal_slice.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# The fix the main check names after `<file> isn't UTF-8 text` for a source.
NOT_UTF8_FIX = "save it as UTF-8, then rerun"


def source_text(root, row):
    """The text of a row's source file. It raises OSError when the file can't be opened, and
    ValueError naming the file (`<file> isn't UTF-8 text`) when it isn't UTF-8: what such a file
    holds is never guessed (r22-1 #2)."""
    try:
        with open(os.path.join(root, row["file"]), encoding="utf-8") as f:
            return f.read()
    except UnicodeDecodeError:
        raise ValueError(f"{row['file']} isn't UTF-8 text") from None


def is_deck(root, row, scope):
    """Whether an .html source is a reveal deck: its Scope gives a slide range, or it holds an
    element of class `slides`. One it can't open counts as a deck, whose check says so; one that
    isn't UTF-8 raises source_text()'s ValueError, since either answer would be a guess."""
    if scope[0] == "slides":
        return True
    try:
        source = source_text(root, row)
    except OSError:
        return True
    return reveal_slice().Deck(source).container is not None


def no_coverage(root, row):
    """Whether check() can't see an omitted question of a doc: its File is neither a PDF (checked
    page by page against its renders) nor a reveal deck (is_deck(), checked slide by slide), so a
    Word file or a course page saved as HTML passes with any block at all. check()'s page count
    for such a doc (a numeric Pages cell and page-cited blocks) is not counted as coverage: it
    rests on the extract citing pages. leak_files() lists such a doc's rendered text
    (rendered_text()) when it is an unattempted set or answers one."""
    name = row["file"].lower()
    if name.endswith(".pdf"):
        return False
    return not (name.endswith((".html", ".htm")) and is_deck(root, row, scope_of(row)))


def deck_slides(root, row, scope):
    """The fragments of the deck's in-scope slides, or a string saying why there are none."""
    reveal = reveal_slice()
    try:
        source = source_text(root, row)
    except ValueError as e:
        return f"{e}: {NOT_UTF8_FIX}"
    except OSError as e:
        return f"can't read the deck {row['file']}: {e}"
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            slides = reveal.slides(source)
    except SystemExit as e:
        return f"can't read the deck {row['file']}: {e}"
    last = max((int(frag.split("/")[1]) for frag, _ in slides), default=-1)
    lo, hi = scope[1] if scope[0] == "slides" else (0, last)
    if hi > last:
        return f"the scope ends at #/{hi}, past the deck's last slide #/{last}"
    want = [frag for frag, _ in slides if lo <= int(frag.split("/")[1]) <= hi]
    return want or "no slides in scope"


def check(root, doc, row, b):
    """(line, failed) for one in-scope doc."""
    flags = f"{b['image_only']} image only, {b['unreadable']} UNREADABLE"
    if b["illegible"]:
        flags += f", {b['illegible']} illegible at 300 dpi"
    if b["inaudible"]:
        flags += f", {b['inaudible']} inaudible on re-transcription"
    if b["questions"]:
        flags = f"{b['questions']} question blocks, " + flags
    name = row["file"].lower()
    if name.startswith("sources/ed/"):
        return f"{doc}: the Ed digest, read as it is (not extracted)", False
    scope = scope_of(row)
    if scope[0] == "bad":
        return (f"{doc}: SCOPE NOT UNDERSTOOD: {row['scope']!r}; write `in`, "
                "`in, PDF pp.A-B` or `in, slides #/A-#/B`"), True
    open_flags = b["unreadable"] > 0
    try:
        deck = name.endswith((".html", ".htm")) and is_deck(root, row, scope)
    except ValueError as e:
        return f"{doc}: {e}: {NOT_UTF8_FIX}", True
    if deck:
        if scope[0] == "pages":
            return f"{doc}: a deck's scope is a slide range (`in, slides #/A-#/B`)", True
        want = deck_slides(root, row, scope)
        if isinstance(want, str):
            return f"{doc}: {want}", True
        missing = [f for f in want if f not in b["frags"]]
        line = f"{doc}: {len(want)} slides in scope, {len(want) - len(missing)} with a block, {flags}"
        return (line + (f"; MISSING {', '.join(missing)}" if missing else ""),
                bool(missing) or open_flags)
    if scope[0] == "slides":
        return f"{doc}: a slide range fits only a reveal deck; use `in, PDF pp.A-B`", True
    pages_in = page_scope(row, scope)
    if name.endswith(".pdf"):
        pages = rendered(root, doc)
        if pages_in is None:
            pages_in = pages
            note = " (Pages isn't a number: checked against the renders)"
        else:
            note = ""
        unrendered = pages_in - pages
        missing = pages_in - b["pages"] - unrendered
        line = (f"{doc}: {len(pages_in)} pages in scope, {len(pages_in & pages)} rendered, "
                f"{len(pages_in & b['pages'])} with a block, {flags}{note}")
        if missing:
            line += f"; MISSING {spans(missing)}"
        if unrendered:
            line += f"; NOT RENDERED {spans(unrendered)}"
        return line, bool(missing or unrendered or not pages_in) or open_flags
    # From here on the doc has no page or slide coverage (no_coverage()).
    if not b["blocks"]:
        return f"{doc}: no blocks; MISSING all", True
    if pages_in and b["pages"]:
        missing = pages_in - b["pages"]
        line = f"{doc}: {len(pages_in)} pages in scope, {len(pages_in & b['pages'])} with a block, {flags}"
        return (line + (f"; MISSING {spans(missing)}" if missing else ""),
                bool(missing) or open_flags)
    return f"{doc}: {b['blocks']} blocks, {flags}", open_flags


def solution_blocks(sols):
    """{(doc, part): [(file, line number, holds a `Solution [` line, holds either form)]} for each
    question part's block in the solutions files, and [(file, line number, doc, stem)] for each
    stem's block (`Q3 stem`)."""
    parts, stems = {}, []
    for rel, lines in sols:
        for start, end, m in sections(lines):
            q = m.group("q")
            if not q:
                continue
            if not PART.fullmatch(q):
                stems.append((rel, start + 1, m.group("doc"), q))
                continue
            body = lines[start + 1:end]
            has = any(SOLVED.match(line) for line in body)
            none = any(line.strip() == NO_SOLUTION for line in body)
            parts.setdefault((m.group("doc"), q), []).append((rel, start + 1, has, has or none))
    return parts, stems


def parts_count(root):
    """The self-test's PARTS: the question parts with a block holding a `Solution [<doc> <loc>]`
    line in the solutions files, the archived ones too (the self-test keeps every assertion)."""
    parts, _ = solution_blocks(files(root, "solutions") + archives(root, "solutions"))
    return sum(any(has for _, _, has, _ in found) for found in parts.values())


def answers_block(doc, loc, row):
    """Why a block of an answers doc that answers_cite() reads as answers is one, for AN ANSWERS
    PAGE IN AN EXTRACT."""
    form = key_of(row)
    if form == "for":
        return f"a block of {doc}, a separate answers file (its Key cell is \"{row['key']['cell']}\")"
    if form == "sections":
        return f"a key section of {doc}, as its MANIFEST.md Key cell names it"
    return f"a key page of {doc}, as its MANIFEST.md Key cell names it"


def answers_question(m, rows):
    """ANSWERS FILE ID ON A QUESTION's text for a question block (a part's or a stem's) whose doc
    is a separate answers file (a `for` key), or None. Such a block has no home of its own, so it
    is told the set's id: the one set its Key names, else a `<set>` placeholder."""
    doc, q = m.group("doc"), m.group("q")
    row = rows.get(doc)
    if not q or key_of(row) != "for":
        return None
    sets = sorted(row["key"]["docs"] - {doc})
    label = sets[0] if len(sets) == 1 else "<set>"
    return (f"ANSWERS FILE ID ON A QUESTION: [{doc} {q}] names the answers file {doc}; label it "
            f"with the set it solves ([{label} {q}])")


def preamble(lines):
    """The indices of a file's lines before its first block header (all of them in a file with
    none), its closing line aside."""
    heads = sections(lines)
    ends = closing(lines)
    return [i for i in range(heads[0][0] if heads else len(lines)) if i not in ends]


def solutions_check(root, rows, idle=frozenset()):
    """(lines, failed): the extracts hold no answer and the solutions files hold one block per
    question part of a solved doc (solved(), `idle` the rows an `Unverified:` line skips)."""
    out, bad = [], False
    extracts = files(root, "extract")
    sols = files(root, "solutions")
    named = solved(rows, idle)

    def cites_answers(line):
        return next((c for c in CITE.finditer(line)
                     if answers_cite(c.group("doc"), c.group("loc"), rows)), None)

    def pages_only(line):
        p = PAGES_LINE.match(line)
        return bool(p and SEPARATORS.fullmatch(CITE.sub("", p.group(1))))

    def cites_answer(hit, target):
        return (f"CITES AN ANSWERS PAGE: {hit.group(0)}; an answer goes under its part's block "
                f"in {target}; if this line is the question's text, cite the question's own page")

    def warning(rel, i, line, where, target):
        """The warning for a loose `Solution:` line or an answer line (outside a fence) in a
        solved doc's extract, `where` saying where it sits, or None."""
        if LOOSE.match(line):
            return (f"warning: {rel}:{i + 1}: a loose `Solution:` line {where}; if it gives an "
                    f"answer, move it to {target}; question text stays")
        a = ANSWER_LINE.match(line.rstrip("\r\n"))
        if a and not ANSWER_BLANK.fullmatch(a.group("rest")):
            return (f"warning: {rel}:{i + 1}: an answer line {where}: if it is an answer, move it "
                    f"to its part's block in {target}")
        return None
    # Open flags and illegible or inaudible values before a file's first block, in either directory: no doc's
    # count holds them, so each is named here.
    for rel, lines in extracts + sols:
        for i in preamble(lines):
            if UNREADABLE.search(lines[i]):
                out.append(f"{rel}:{i + 1}: UNREADABLE flag still open; {REREAD[False]} and "
                           "replace the flag with the value")
                bad = True
            for v in MARKED.finditer(lines[i]):
                out.append(f"{rel}:{i + 1}: {v.group(0)}, counted, not a failure")
    have, at, homes = set(), {}, {}
    sethomes = set_homes(extracts)
    for rel, lines in extracts:
        name = rel.rsplit("/", 1)[1]
        target = f"_build/solutions/{name}"
        ends = closing(lines)
        code = fenced(lines)
        # The lines before the first block belong to no part: a solution or an answers cite
        # there fails as it would in a block, and in a file holding a solved doc's blocks a loose
        # `Solution:` line or an answer line warns as it would in one of them.
        solved_here = sorted({m.group("doc") for _, _, m in sections(lines)} & named)
        where = ("before the file's first block, in an extract of "
                 + " and ".join(solved_here)
                 + (", a doc" if len(solved_here) == 1 else ", docs") + " with official solutions")
        for i in preamble(lines):
            line = lines[i]
            if PREAMBLE_OK.match(line):
                continue
            if BRACKETED.match(line) or BOLD.match(line):
                out.append(f"{rel}:{i + 1}: SOLUTION IN AN EXTRACT: a solution before the file's "
                           f"first block; move it to its part's block in {target}")
                bad = True
                continue
            if pages_only(line):
                continue
            hit = cites_answers(line)
            if hit:
                out.append(f"{rel}:{i + 1}: {cites_answer(hit, target)}")
                bad = True
                continue
            w = solved_here and i not in code and warning(rel, i, line, where, target)
            if w:
                out.append(w)
        for start, end, m in sections(lines):
            doc, loc = m.group("doc"), locator(m)
            q = m.group("q")
            misnamed = answers_question(m, rows)
            if misnamed:
                out.append(f"{rel}:{start + 1}: {misnamed}")
                bad = True
                continue
            if q and PART.fullmatch(q):
                have.add((doc, q))
                at.setdefault((doc, q), (rel, start + 1, name))
                homes.setdefault((doc, q), []).append(name)
            row = rows.get(doc) or {}
            if answers_cite(doc, loc, rows):
                # It goes to its home (block_home()): this extract's own solutions file when that
                # is one of them, else the first; with no home, this extract's own.
                home = block_home(m, rows, sethomes)
                dest = target
                if home and home[0]:
                    dest = (f"_build/solutions/{name if name in home[0] else home[0][0]}, "
                            f"{home[1]}")
                out.append(f"{rel}:{start + 1}: AN ANSWERS PAGE IN AN EXTRACT: [{doc} {loc}] is "
                           f"{answers_block(doc, loc, row)}; move it to {dest}")
                bad = True
                continue
            mine = doc in named
            for i in range(start + 1, end):
                line = lines[i]
                if i in ends:
                    continue
                if BRACKETED.match(line) or BOLD.match(line):
                    if mine:
                        out.append(f"{rel}:{i + 1}: SOLUTION IN AN EXTRACT: [{doc} {loc}] is a "
                                   f"block of {doc}, a doc with official solutions; move the "
                                   f"solution to its part's block in {target}")
                        bad = True
                        continue
                    # Any block's solution citing a solved or an answers doc (a lecture's
                    # extract quoting a homework's solution) is that doc's answer.
                    cross = next((c for c in CITE.finditer(line)
                                  if c.group("doc") in named
                                  or (rows.get(c.group("doc")) or {}).get("answers")), None)
                    if cross:
                        kind = ("a doc with official solutions" if cross.group("doc") in named
                                else "an answers doc")
                        out.append(f"{rel}:{i + 1}: SOLUTION IN AN EXTRACT: [{doc} {loc}] holds a "
                                   f"solution citing {cross.group(0)}, {kind}; a solution goes "
                                   "only in its part's block under _build/solutions/")
                        bad = True
                        continue
                if pages_only(line):
                    continue
                hit = cites_answers(line)
                if hit:
                    out.append(f"{rel}:{i + 1}: {cites_answer(hit, target)}")
                    bad = True
                    continue
                if not mine or i in code:
                    continue
                w = warning(rel, i, line, f"in a block of {doc}, a doc with official solutions",
                            target)
                if w:
                    out.append(w)
    # A finished exam's extracts name homes too, for the blocks of a shared file alone: one also
    # holding a block of a doc a top-level extract holds, so it can't move to the archive whole.
    old = archives(root)
    everyhome, oldparts = set_homes(extracts + old), {}
    for rel, lines in old:
        for _, _, m in sections(lines):
            if m.group("q") and PART.fullmatch(m.group("q")):
                oldparts.setdefault((m.group("doc"), m.group("q")), []).append(rel.split("/", 2)[2])
    shared = {rel for rel, lines in sols
              if any(m.group("doc") in sethomes for _, _, m in sections(lines))}

    def part_homes(rel, key):
        return homes.get(key, []) + (oldparts.get(key, []) if rel in shared else [])
    parts, stems = solution_blocks(sols)
    # A question block labelled with an answers file's id fails ANSWERS FILE ID ON A QUESTION
    # alone (below), not as a part or a stem.
    parts = {k: v for k, v in parts.items() if key_of(rows.get(k[0])) != "for"}
    stems = [s for s in stems if key_of(rows.get(s[2])) != "for"]
    for key, found in sorted(parts.items()):
        doc, q = key
        rel, n = found[0][:2]
        if not any(part_homes(f[0], key) for f in found):
            # A finished exam's part, its extract archived: the file is official text that belongs
            # beside it, never to be renamed or deleted.
            fix = (f"move this file to _build/solutions/{oldparts[key][0].rsplit('/', 1)[0]}/, beside "
                   "its archived extract" if key in oldparts else
                   "name the extract's part in the header, or delete the block")
            out.append(f"{rel}:{n}: NO SUCH PART: [{doc} {q}] has no block in any extract; {fix}")
            bad = True
        if len(found) > 1:
            others = ", ".join(f"{r}:{k}" for r, k, _, _ in found[1:])
            out.append(f"{rel}:{n}: TWO SOLUTIONS BLOCKS for [{doc} {q}] (also {others}): keep "
                       "one")
            bad = True
        for r, k, _, ok in found:
            # A part's block sits beside the extract holding its question block.
            names = part_homes(r, key)
            if names and not is_home(r, names):
                out.append(f"{r}:{k}: WRONG SOLUTIONS FILE: [{doc} {q}] belongs in "
                           f"_build/solutions/{names[0]}, beside its extract")
                bad = True
            if not ok:
                out.append(f"{r}:{k}: EMPTY SOLUTIONS BLOCK: [{doc} {q}] holds neither a "
                           f"`Solution [<doc> <loc>]: ...` line nor the line `{NO_SOLUTION}`")
                bad = True
    for rel, n, doc, stem in stems:
        # A stem's block holds the official text its parts share; it warns only while one of its
        # parts (`Q3a`, `Q3.1`, not `Q31`) lacks a block of its own, or no part has a question
        # block.
        base = stem.split()[0]
        mine = [k for k in {**homes, **(oldparts if rel in shared else {})}
                if k[0] == doc and k[1].startswith(base)
                and not k[1][len(base):len(base) + 1].isdigit()]
        if not mine or any(k not in parts for k in mine):
            out.append(f"warning: {rel}:{n}: a solutions block for the stem [{doc} {stem}]: each "
                       "part still needs its own block")
    # Every other block with official text has one home too (block_home()): a stem's, an answers
    # file's page or section, a self-keyed doc's key page or key section. One whose home can't be
    # named fails, since the questions check would never read it.
    for rel, lines in sols:
        for start, _, m in sections(lines):
            misnamed = answers_question(m, rows)
            if misnamed:
                out.append(f"{rel}:{start + 1}: {misnamed}")
                bad = True
                continue
            home = block_home(m, rows, everyhome if rel in shared else sethomes)
            if not home:
                continue
            names, why = home
            block = f"[{m.group('doc')} {locator(m)}]"
            if not names:
                out.append(f"{rel}:{start + 1}: NO HOME FILE: {block} has no home: no extract "
                           f"holds a block of {why}; extract {why} first")
                bad = True
            elif not is_home(rel, names):
                out.append(f"{rel}:{start + 1}: WRONG SOLUTIONS FILE: {block} belongs in "
                           f"_build/solutions/{names[0]}, {why}")
                bad = True
    for key in sorted(have):
        doc, q = key
        if doc in named and key not in parts:
            rel, n, name = at[key]
            out.append(f"{rel}:{n}: NO SOLUTION BLOCK: write its solution or "
                       f"\"{NO_SOLUTION}\" under ### [{doc} {q}] in _build/solutions/{name}")
            bad = True
    return out, bad


def key_check(doc, row, rows, qdocs, keyed, homes, archived, form_only=False):
    """The failures of an in-scope row's Key cell (read_key()). `qdocs` is question_docs(),
    `homes` set_homes(), and `keyed` {doc: the locators of its blocks in any of its home solutions
    files}: a key section is found there only, by its name or a block of it (key_section(),
    `Marking scheme Q1`, a deck's `#/5/0` under `#/5`). `archived` is question_docs() of the
    archives(). `form_only` leaves out the two checks that need the doc's blocks (KEY SECTION NOT FOUND, ANSWERS WITH NO PAIRING), for a row an
    `Unverified:` line skips: every other failure reads MANIFEST.md alone."""
    key = row["key"]
    form = key["form"]
    if not row["answers"]:
        return [] if form is None else [
            f"{doc}: KEY WITHOUT ANSWERS: its Key cell is filled but Answers isn't yes"]
    if form is None:
        return [f"{doc}: NO KEY: an Answers yes row fills its Key cell (\"for HW1, HW2\", "
                "\"pp. 7-9, 11\", \"inline\" or \"sections: <name>, <name>\")"]
    if form == "unread":
        return [f"{doc}: UNREAD KEY: \"{key['cell']}\" isn't a Key form: write {KEY_FORMS}"]
    if form == "for":
        out = [f"{doc}: KEY NAMES NO DOC: \"{word}\" in its Key cell is no doc id in MANIFEST.md"
               for word in sorted(key["docs"] - set(rows))]
        if doc in key["docs"]:
            out.append(f"{doc}: KEY NAMES ITS OWN DOC: \"for\" names the docs an answers file "
                       "solves; a doc holding its own key uses \"pp. N-M\", \"inline\" or "
                       "\"sections: <name>\"")
        # An in-scope answers file solving a set that isn't in scope: its official text would
        # have no home the questions check reads (block_home()). When the Key names only that
        # set, dropping it would leave the Key empty (NO KEY), so the fix is the Scope alone.
        # A finished exam's set, its extract archived, is spared while the Key names a set that
        # isn't out: the file stays whole at the top level for that one (11-next-exam step 5).
        kinds = {word: rows[word]["kind"] for word in key["docs"] & set(rows)}
        spared = {word for word, kind in kinds.items() if kind == "out" and word in archived}
        if all(kind == "out" for word, kind in kinds.items() if word != doc):
            spared = set()
        out += [f"{doc}: KEY NAMES A SET NOT IN SCOPE: {word} is {kinds[word]}: "
                + (f"give {doc} the same Scope" if key["docs"] - {doc} == {word} else
                   f"drop it from the Key cell and cut its pages from {doc}'s Scope, or give "
                   f"{doc} the same Scope")
                for word in sorted(set(kinds) - spared)
                if kinds[word] in ("pending", "reserved", "out")]
        return out
    out = []
    # Only a PDF has pages a locator names; a deck's Pages column holds its slide count.
    paged = row["file"].lower().endswith(".pdf")
    if form == "pages" and not paged:
        out.append(f"{doc}: PAGES KEY ON AN UNPAGED DOC: use \"sections: <name>, <name>\" or "
                   "\"inline\"")
    if form == "sections":
        if paged:
            out.append(f"{doc}: SECTIONS KEY ON A PAGED DOC: use \"pp. N-M\" or \"inline\"")
        elif not form_only:
            where = "files" if len(homes.get(doc, ())) > 1 else "file"
            out += [f"{doc}: KEY SECTION NOT FOUND: no block [{doc} {written}] in its home "
                    f"solutions {where}"
                    for _, written in sorted(key["names"].items())
                    if not any(key_section(loc, {norm(written): written})
                               for loc in keyed.get(doc, ()))]
    if doc not in qdocs and not form_only:
        out.append(f"{doc}: ANSWERS WITH NO PAIRING: a doc with its own key (its Key cell) with no "
                   "question block in any extract; its question parts need blocks in an extract, "
                   "or its Key cell names the sets it solves (\"for HW1, HW2\")")
    return out


def blind_key(row):
    """Whether a row answers (Answers `yes`) with a Key cell that is empty or unread, so what it
    solves is unknown."""
    return bool(row["answers"]) and row["key"]["form"] in (None, "unread")


def unattempted(rows, extracts):
    """The question sets the student hasn't attempted, sorted: each in-scope doc that an in-scope
    answers row's `for` key names, that holds its own key, that answers with a Key cell that is
    empty or unread (blind_key(): what it solves is unknown, so it counts as a set, fail closed),
    or that has a question block in an extract, whose own Answers cell lacks the attempt mark
    (ATTEMPTED). An `Unverified:` line exempts none (fail closed). Known limit: an unsolved doc
    with no `Q` block (only page blocks, against the Extract brief) is no set."""
    inscope = {doc for doc, row in rows.items() if row["kind"] in ("in", "concepts")}
    sets = question_docs(extracts) & inscope
    for doc in inscope:
        row = rows[doc]
        if key_of(row) == "for":
            sets |= row["key"]["docs"] & inscope
        elif own_key(row) or blind_key(row):
            sets.add(doc)
    return sorted(doc for doc in sets if not rows[doc]["attempted"])


def unread(doc, row, solves=()):
    """Why the questions check can't read a doc leak_files() must read that nothing extracted
    holds: an unattempted set (`solves` empty) with no block in any extract, or an answers file
    solving the unattempted sets in `solves` with no block or cite in a solutions file it lists.
    Rendered text is never read in its place: a doc with no page or slide coverage has its
    rendered text listed beside its extract or solutions file (rendered_text()), never instead of
    it. A set that counts as one by its empty or unread Key cell (blind_key()) says so."""
    if solves:
        return (f"no file holds {doc}, the answers to an unattempted set ({', '.join(solves)}): "
                "no solutions file holds a block of it; extract it, then rerun")
    if blind_key(row):
        why = (f"its Key cell \"{row['key']['cell']}\" isn't read" if row["key"]["form"]
               else "its Key cell is empty")
        return (f"no file holds {doc}, an unattempted set ({why}, so it counts as one): no "
                "extract holds a block of it; fix its Key cell and extract it, then rerun")
    return (f"no file holds {doc}, an unattempted set: no extract holds a block of it; extract "
            "it, then rerun")


def rendered_text(root, doc, row):
    """The path, relative to root, of the rendered text leak_files() lists for a doc with no page
    or slide coverage (no_coverage()), or None. A course page (File ends .html or .htm, not a
    reveal deck) is its own source file, the File cell's path; any other such doc's is pandoc's
    _build/text/<doc lower>.md, else _build/text/<doc>.md (01-ingest's, of a Word file). None for
    a PDF or a reveal deck, whose _build/text/<doc>/ and source are never listed, and None when
    the file isn't there: the text only adds to the extract, so its absence costs nothing."""
    if not no_coverage(root, row):
        return None
    if row["file"].lower().endswith((".html", ".htm")):
        names = [row["file"]]
    else:
        names = [f"_build/text/{name}.md" for name in dict.fromkeys((doc.lower(), doc))]
    return next((p for p in names if os.path.isfile(os.path.join(root, p))), None)


def no_text(missing):
    """The reasons the questions check can't run, leak_files()'s third item, as one line."""
    return "; ".join(missing)


def leak_files(root, rows=None):
    """(unattempted(), [(kind, path)], the reasons it can't read a doc it must (unread())) for the
    questions check (mock_leak.py --hub), each path relative to root, sorted by path, each once.
    `questions`: every extract holding any block of an unattempted set (set_homes()), every
    existing home solutions file of one (one named as an archives() extract too), and each
    multi-set answers file's own _build/solutions/<doc id lower>.md, when it exists, while any set it names is unattempted; a
    file serving an attempted set too is listed (fail closed). Also `questions` (r21-1 #1): the
    rendered text (rendered_text()), when it exists, of each unattempted set, and of each in-scope
    answers file whose `for` key names one, with no page or slide coverage (no_coverage(): a Word
    file or a course page, where check() can't see an omitted question), beside its extract or
    solutions file; a PDF's
    _build/text/<doc>/ and a deck's source never are. `allow`: every other extract. With no
    unattempted set the list is empty. The third item names each unattempted set with no block
    in any extract, and each in-scope answers file whose `for` key names one with no block or cite
    in a listed solutions file: rendered text is never read in their place, so its callers refuse
    to run while it names one (no_text()); a missing rendered text names nothing. `rows` is manifest_rows()
    (read from root's MANIFEST.md when None; it raises as that does, and raises ValueError(NO_ROWS)
    on no rows, and files()'s ValueError on a file that isn't UTF-8)."""
    if rows is None:
        rows = manifest_rows(os.path.join(root, "MANIFEST.md"))
    if not rows:
        raise ValueError(NO_ROWS)
    extracts = files(root, "extract")
    sets = unattempted(rows, extracts)
    if not sets:
        return sets, [], []
    homes, every = set_homes(extracts), set_homes(extracts + archives(root))
    questions = set()
    for doc in sets:
        for name in homes.get(doc, ()):
            questions.add(f"_build/extract/{name}")
        for name in every.get(doc, ()):
            questions.add(f"_build/solutions/{name.rsplit('/', 1)[-1]}")
    solving = {}  # {each in-scope answers file whose `for` key names an unattempted set: those sets}
    for doc, row in rows.items():
        named = sorted(row["key"]["docs"] & set(sets)) if key_of(row) == "for" else []
        if named and row["kind"] in ("in", "concepts") and doc not in sets:
            solving[doc] = named
        if named and len(row["key"]["docs"]) > 1:
            questions.add(f"_build/solutions/{doc.lower()}.md")
    questions = {p for p in questions if os.path.isfile(os.path.join(root, p))}
    cited = {c.group("doc") for rel, lines in files(root, "solutions") if rel in questions
             for line in lines for c in CITE.finditer(line)}
    missing = [unread(doc, rows[doc], solving.get(doc, ())) for doc in sorted(set(sets) | set(solving))
               if doc not in (homes if doc in sets else cited)]
    questions |= {text for doc in set(sets) | set(solving)
                  for text in [rendered_text(root, doc, rows[doc])] if text}
    allow = {rel for rel, _ in extracts} - questions
    listed = [("questions", p) for p in questions] + [("allow", p) for p in allow]
    return sets, sorted(listed, key=lambda item: item[1]), missing


def unverified(root):
    """Doc ids STATUS.md's `Unverified:` lines name; none when it can't be read (fail closed)."""
    try:
        with open(os.path.join(root, "STATUS.md"), encoding="utf-8") as f:
            return set(UNVERIFIED.findall(f.read()))
    except (OSError, ValueError):
        return set()


def main(argv=None):
    p = argparse.ArgumentParser(description="Check the extracts and solutions files against "
                                            "MANIFEST.md.")
    p.add_argument("--root", default=".", help="the exam-prep root (default: the cwd)")
    p.add_argument("--parts", action="store_true",
                   help="print the number of question parts whose solutions block holds a "
                        "`Solution [` line (the self-test's PARTS) and exit")
    p.add_argument("--leak-files", action="store_true",
                   help="print the questions check's files, `questions <path>` or `allow <path>` "
                        "per line (nothing with no unattempted set), and exit")
    args = p.parse_args(argv)
    manifest = os.path.join(args.root, "MANIFEST.md")
    if not os.path.exists(manifest):
        print(f"extract_check: no MANIFEST.md in {os.path.abspath(args.root)}", file=sys.stderr)
        return 2
    if args.parts:
        print(parts_count(args.root))
        return 0
    if args.leak_files:
        try:
            rows = manifest_rows(manifest)
        except ValueError as e:
            print(f"extract_check: {e}", file=sys.stderr)
            return 1
        if not rows:
            print(f"extract_check: {NO_ROWS}", file=sys.stderr)
            return 2
        try:
            _, listed, missing = leak_files(args.root, rows)
        except (OSError, ValueError) as e:
            # A file under _build/ it can't read (not UTF-8): the list can't be computed, which
            # is unusable input as a missing MANIFEST.md is, and mock_leak.py --hub, calling the
            # same function, exits 2 on it too.
            print(f"extract_check: can't read the hub: {e}", file=sys.stderr)
            return 2
        if missing:
            print(f"extract_check: {no_text(missing)}", file=sys.stderr)
            return 2
        for kind, path in listed:
            print(f"{kind} {path}")
        return 0
    try:
        rows = manifest_rows(manifest)
    except ValueError as e:
        print(f"extract_check: {e}")
        return 1
    if not rows:
        print(f"extract_check: {NO_ROWS}")
        return 1
    found = blocks(args.root, rows)
    empty = {"pages": set(), "frags": set(), "blocks": 0, "questions": 0, "image_only": 0,
             "unreadable": 0, "unreadable_at": [], "illegible": 0, "inaudible": 0,
             "illegible_at": []}
    skip = unverified(args.root)
    idle = {doc for doc, row in rows.items() if doc in skip and row["kind"] in ("in", "concepts")
            and not (found.get(doc) or empty)["blocks"]}
    # A row an `Unverified:` line skips solves nothing and gets only the Key checks that read
    # MANIFEST.md alone; every other check reads it as written, so its pages are still answers
    # pages.
    lines, bad = solutions_check(args.root, rows, idle)
    extracts = files(args.root, "extract")
    qdocs = question_docs(extracts)
    old = archives(args.root)
    homes, every, archived = set_homes(extracts), set_homes(extracts + old), question_docs(old)
    keyed = {}
    for rel, sol in files(args.root, "solutions"):
        for _, _, m in sections(sol):
            if m.group("doc") in homes and is_home(rel, every[m.group("doc")]):
                keyed.setdefault(m.group("doc"), []).append(locator(m))
    for doc, row in rows.items():
        if row["kind"] not in KINDS:
            print(f"{doc}: SCOPE NOT UNDERSTOOD: {row['scope']!r}; it starts with one of "
                  "in, concepts only, reserved, pending, out")
            bad = True
            continue
        if row["kind"] not in ("in", "concepts"):
            continue
        if doc in idle:
            for line in key_check(doc, row, rows, qdocs, keyed, homes, archived, form_only=True):
                print(line)
                bad = True
            print(f"{doc}: unverified, added without an extract (STATUS `Unverified:` line, "
                  "FB-013): not checked until it has a block")
            continue
        for line in key_check(doc, row, rows, qdocs, keyed, homes, archived):
            print(line)
            bad = True
        b = found.get(doc) or empty
        line, failed = check(args.root, doc, row, b)
        print(line)
        for rel, at, recording in b["unreadable_at"]:
            print(f"{rel}:{at}: UNREADABLE flag still open; {REREAD[recording]} and replace the "
                  "flag with the value")
        for rel, at, value in b["illegible_at"]:
            print(f"{rel}:{at}: {value}, counted, not a failure")
        bad |= failed
    for doc in sorted(found):
        kind = rows[doc]["kind"] if doc in rows else None
        if kind == "reserved":
            print(f"{doc}: RESERVED, yet the extracts hold {found[doc]['blocks']} blocks for it "
                  "(FB-023): delete them and find which agent opened it")
            bad = True
        elif kind == "pending":
            print(f"{doc}: PENDING, yet the extracts hold {found[doc]['blocks']} blocks for it: "
                  "the file has arrived, so give its row a real Scope (01-ingest, step 5) and "
                  "rerun")
            bad = True
        elif kind is None:
            print(f"warning: blocks for {doc}, a doc id MANIFEST.md lacks (a typo in a header?)")
        elif kind not in ("in", "concepts"):
            print(f"warning: blocks for {doc}, whose MANIFEST.md scope is {rows[doc]['scope']!r}")
    for line in lines:
        print(line)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
