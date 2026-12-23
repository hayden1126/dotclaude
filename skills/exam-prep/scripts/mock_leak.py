#!/usr/bin/python3 -I
"""The leak check (08-practice, FB-154): a page the student reads before a mock holds no key.

  mock_leak.py [--no-markers] <page> practice/*-key.md

The page is a built mock page, the notes (_build/notes.html, or notes/combined.md when the notes
are plain text), a sheet (its HTML, or the student's .tex) or the cram order
(practice/cram-order.md). A .tex page is read as LaTeX text (its % comments dropped, its known
wrappers unwrapped), and again with every other command dropped, never as HTML; a .md page as
Markdown four ways: its blockquote marks dropped and its links read as their text, then its marks
dropped with and without underscore emphasis, as written, and as HTML (its inline tags and
entities read as a browser shows them; each copy of an answer counts once). Any other page is read as HTML from the file, so every view
counts, the hidden ones too, and so do comments, scripts and every attribute value (an aria-label
is read aloud), each read as text of its own. The page fails when it holds the phrase "answer
key" or "quarantined key" (a key's title and STOP line), or any answer of 8 or more characters in
the keys it is given, as a whole phrase: case, entities and runs of whitespace don't matter, and
neither phrasing tags (<span class=...>, <a href=...>, <em> and the like), soft hyphens and
zero-width characters, nor a Markdown page's emphasis and code marks split a phrase. A
shorter value ("6", "True") would match by chance, so it isn't checked; the last line names those
parts. With --no-markers the page is itself a key (an earlier mock's, which the student reads
before the later attempts), so the two phrases aren't searched. Every key counts, not only the
page's own: all the mock pages publish before any attempt. A
key's answers are its `**(x)** Answer: <value>` lines, each under a `## Question N` heading
(MOCK.md); the values file mock_key.py writes (practice/mock-values-key.md) has `- Q2(a): <value>`
lines. Its row lines (`- Q2(a).3: 3 | S A | 7`, a table answer's rows) aren't searched: a row's
cells don't read as one phrase on a page, and the part's own `Answer:` line is searched.

Its result goes to stdout: one line per leak, naming the key and the part and where the page
holds it (a view and a part id, or none), never the answer (the student may read it before the
attempt), then the LEAK or LEAK OK line. Usage errors go to stderr. Exit 0 clean, 1 on a leak, 2
on bad usage (a missing file, a key with no answers, an Answer: line outside a bare ## Question N
block, or a file that isn't UTF-8). A bare run, or too few arguments, prints every form below
(this one, --questions and --hub) to stderr; --help prints them to stdout and exits 0.

The questions mode (05-verify step 5, FB-191): the notes reproduce no question of a set the
student hasn't attempted, its answer or not.

  mock_leak.py --questions <file or dir>... [--allow <file or dir>...] --pages <page>...

Each page (a notes section, a fragment, the assembled page) is compared with the text of each
question file (a set's extract or solutions file, `_build/extract/<name>.md` or
`_build/solutions/<name>.md`); a directory stands for every .md, .txt, .tex and .html file directly
in it, never a subfolder's (`notes/<old-slug>/` and `_build/extract/<old-slug>/` hold a finished
exam's archive, 11-next-exam, which the new exam's check never reads). A page is read as written (.md, .txt), with its tags, scripts, styles and comments dropped
(.html), or with its % comments and command names dropped (.tex);
every reading keeps its line breaks, so a hit names a line. A hit is either of these:
- 8 words in a row that the question file also holds in a row, after case, whitespace and
  punctuation are dropped (Markdown marks among them). Eight, because a shorter run is common
  phrasing ("the shortest path from s to t"), while a rebuilt question shares a whole clause;
  overlapping runs count as one hit.
- 3 numbers in the same order, one after another, within a sentence of each (a sentence ends at
  ., ! or ? before a space, a blank line, a heading or an HTML block tag). Three, because one
  or two numbers recur by chance, while a copied setup brings its data along. A number is
  digits with an optional decimal part, standing alone: x1, Q3, 10pts and p.17 hold none, and
  3 and 3.0 are the same number. Consecutive matching triples count as one hit.
Citation brackets (`[D4 p.17]`, `[HW1 Q3a]`; with --hub, any of MANIFEST.md's doc ids) are dropped from both sides first, and so are a
question file's note lines, as the extract brief writes them: `Pages:` with nothing but cites
after it, `**Shape:**`, `**Conventions:**`, and the closing `Coverage: <range>; N blocks; K image
only; U flagged unreadable.`: the extract's own notes, not the set's text. Any other line starting
`Pages:` or `Coverage:` is read like the rest. A run or a triple that an --allow file (a source the student may
read, such as a lecture's extract) also holds is boilerplate the set shares with the course, and
doesn't count. Each hit prints the page and its line, how many words or numbers match, and the
question file's line with its part label (the nearest heading's `[HW3 Q2c]` bracket or Q2c-style
label), never the matched text: the main session reads it there, and a log must not spoil the
set. The last line is QUESTIONS OK or QUESTIONS: N found. Exit 0 clean, 1 on a hit, 2 on bad
usage (a missing file, no question file or page, a file that isn't UTF-8).

  mock_leak.py --hub <root> [--pages <page>...]

The same check on the files the hub's own homes give (extract_check.py's leak_files(), the list
`extract_check.py --leak-files` prints): its `questions` files as --questions, its `allow` files
as --allow, so the list never drifts from the homes the extract check computes (a deck's second
part, a stray block's solutions file). Extracts and solutions files are read, and beside them the
rendered text of a set (or an answers file solving one) with no page or slide coverage: a Word
file's _build/text/<doc lower>.md or _build/text/<doc>.md, or a course page's own .html source,
read as a page's HTML is. A PDF's _build/text/<doc>/ and a deck's source never are. With no unattempted set it prints `QUESTIONS OK: no
unattempted set` and exits 0. Output and exit codes otherwise as --questions; bad usage too is a
hub with no MANIFEST.md or one it can't read (a table header it doesn't know, which gives no rows,
among them), --hub with --questions or --allow, and a doc it must read that no file holds: an
unattempted set with no block in any extract (`no file holds <doc>, an unattempted set: no extract
holds a block of it; extract it, then rerun`) or an answers file solving one with no block in a
solutions file (`no file holds <doc>, the answers to an unattempted set (<set>): no solutions file
holds a block of it; extract it, then rerun`). It can't be combined with the other forms. With no
--pages, the pages are the files directly in the hub's
notes/ that a directory stands for above, and the files directly in cheatsheet/ (each folder when
it exists; notes/<old-slug>/ and cheatsheet/<exam-slug>/ are a finished exam's frozen archive and
aren't read), so a cheat
sheet that rebuilds an unattempted set's setup fails as a notes page does; no page is bad usage
(`no page found`). --pages names the pages instead (the tutor checks one passage file).
Stdlib only, plus extract_check.py from this directory (loaded by its path) for --hub."""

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

import bisect
import html
import html.parser
import importlib.util
import os
import re
import sys

MARKERS = ("answer key", "quarantined key")
MIN_LEN = 8
QUESTION = re.compile(r"^## Question (\d+)$")
ANSWER = re.compile(r"^\*\*\(([a-z])\)\*\* Answer:\s*(.*)$")
VALUE = re.compile(r"^- (Q\d+\([a-z]\)): (.*)$")
# A true-or-false answer's witness: after the verdict, its punctuation, a lead-in ("e.g.",
# "counterexample") and wrapping parentheses dropped.
VERDICT = re.compile(r"^(?:true|false)\b\W*(?:(?:e\.g\.|(?:for example|for instance|counterexample|because|since)\b)\W*)?"
                     r"(.+?)\W*$", re.I)
# The phrasing tags: a browser shows the text around them as one run, so they don't split a phrase.
INLINE = {"a", "abbr", "acronym", "b", "bdi", "bdo", "big", "button", "cite", "code", "data", "del",
          "dfn", "em", "font", "i", "ins", "kbd", "label", "mark", "nobr", "output", "q", "rb", "rp", "rt",
          "ruby", "s", "samp", "small", "span", "strike", "strong", "sub", "sup", "time", "tspan", "tt", "u",
          "var", "wbr"}
# The places a hit names: only the page's own view and part ids, so no attribute's text is printed.
VIEW = re.compile(r"view-(paper|type|topic)")
PART = re.compile(r"Q\d+\([a-z]\)")
# Characters a browser shows as nothing, so they don't split a phrase: every format character
# (Unicode's Cf: a soft hyphen, the zero-width and bidi controls, the tag characters), the
# combining grapheme joiner, the variation selectors and the Hangul fillers.
INVISIBLE = re.compile("[\xad\u034f\u0600-\u0605\u061c\u06dd\u070f\u0890\u0891\u08e2\u115f\u1160\u180b-\u180f"
                       "\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0"
                       "\ufff9-\ufffb\U000110bd\U000110cd\U00013430-\U0001343f\U0001bca0-\U0001bca3"
                       "\U0001d173-\U0001d17a\U000e0001\U000e0020-\U000e007f\U000e0100-\U000e01ef]")
# Foreign content, where a browser reads a CDATA section as text; elsewhere it is a comment.
FOREIGN = {"svg", "math"}


class PageText(html.parser.HTMLParser):
    """The page as one string, with where each stretch of it sits: the view and the part the
    parser was in when it read it. The text a browser shows runs on in order; attribute values,
    comments and script or style bodies, which it doesn't show inside a phrase, follow as
    stretches of their own (finish)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.text, self.starts, self.places, self.aside = [], [], [], []
        self.size, self.view, self.part, self.views, self.hidden = 0, "", "", False, ""
        self.foreign, self.svgtext = 0, 0
        self.cdata()

    def cdata(self):
        """A CDATA section only in SVG or MathML, as in a browser, where this parser can switch
        (3.12.3 and later); elsewhere it reads `<![CDATA[` as a comment ending at the first >."""
        if hasattr(self, "_set_support_cdata"):
            self._set_support_cdata(self.foreign > 0)

    def here(self):
        return ", ".join(p for p in (self.view, self.part and f"in {self.part}") if p) or "the header"

    def add(self, s, gap=False, place=None):
        s = INVISIBLE.sub("", s)
        if gap:
            s = f" {s} "
        if not s:
            return
        self.starts.append(self.size)
        self.places.append(place or self.here())
        self.text.append(s)
        self.size += len(s)

    def finish(self):
        for s, place in self.aside:
            self.add(s, gap=True, place=place)
        self.joined = "".join(self.text)
        return self

    def handle_starttag(self, tag, attrs):
        self.start(tag, attrs)
        if tag in FOREIGN:
            self.foreign += 1
            self.cdata()
        if tag == "text":
            self.svgtext += 1

    def handle_startendtag(self, tag, attrs):
        self.start(tag, attrs)

    def start(self, tag, attrs):
        a = dict(attrs)
        if VIEW.fullmatch(a.get("id") or ""):
            self.view, self.part, self.views = a["id"], "", True
        if a.get("data-part"):
            self.part = a["data-part"] if PART.fullmatch(a["data-part"]) else "a part"
        # SVG's <text> draws its runs as one line: a child tag adds no gap.
        if tag not in INLINE and not self.svgtext:
            self.add(" ")
        if tag in ("script", "style"):
            self.hidden = tag
        self.aside += [(value, self.here()) for _, value in attrs if value]

    def handle_endtag(self, tag):
        if tag in FOREIGN and self.foreign:
            self.foreign -= 1
            self.cdata()
        if tag == "text" and self.svgtext:
            self.svgtext -= 1
        if tag == "article":
            self.part = ""
        if tag == self.hidden:
            self.hidden = ""
        if tag not in INLINE and not self.svgtext:
            self.add(" ")

    def handle_data(self, data):
        if self.hidden:
            self.aside.append((data, self.here()))
        elif getattr(self, "cdata_elem", None) in ("title", "textarea") and "<" in data:
            # Read as RCDATA here (3.12.3 and later), but inside SVG a browser parses a <title>'s
            # markup, its CDATA sections included: read it again that way.
            inner = PageText()
            inner.foreign = 1
            inner.cdata()
            try:
                inner.feed(data)
                inner.close()
                self.add("".join(inner.text))
                self.aside += [(s, self.here()) for s, _ in inner.aside]
            except (AssertionError, NotImplementedError):  # a malformed <![: the tags dropped instead
                self.add(re.sub(r"<[^>]*>", "", data))
            self.aside.append((data, self.here()))
        else:
            self.add(data)

    def handle_comment(self, data):
        self.aside.append((data, self.here()))

    def unknown_decl(self, data):
        # Inside SVG or MathML a browser shows a CDATA section's text in place; elsewhere it reads
        # `<![CDATA[` as a comment that ends at the first >, and shows the rest, `]]>` too (a
        # parser that can't switch CDATA off, before 3.12.3's backports, still gives it here).
        if not data.startswith("CDATA["):
            self.aside.append((data, self.here()))
        elif self.foreign:
            self.add(data[6:])
        else:
            hidden, gt, shown = data[6:].partition(">")
            self.aside.append((hidden, self.here()))
            if gt:
                self.add(shown + "]]>")

    def handle_decl(self, decl):
        self.aside.append((decl, self.here()))

    def handle_pi(self, data):
        self.aside.append((data, self.here()))

    def where(self, offset):
        """The place of the stretch that holds the original offset; a page with no views (the
        notes, the cram order) is one place."""
        if not self.views:
            return "the page"
        return self.places[max(0, bisect.bisect_right(self.starts, offset) - 1)]


def normalize(s):
    return re.sub(r"\s+", " ", INVISIBLE.sub("", s)).strip().lower()


class KeyFormat(Exception):
    pass


def demark(s, underscores=True):
    """Markdown read as mockpage.py renders it: code spans and math kept as written (their
    backticks dropped), and outside them the emphasis marks (`**x**`, `*x*`, and with underscores
    `__x__` and `_x_`) dropped in pairs, a lone `**` kept, and `\\_` read as `_`. mockpage.py has
    no underscore emphasis while other Markdown does, so a key's answer is searched in both
    readings."""
    kept = []

    def keep(m):
        kept.append(m.group(1) if m.group(1) is not None else m.group(0))
        return f"\x00{len(kept) - 1}\x00"

    s = re.sub(r"`([^`]+)`|\\\(.+?\\\)|\\\[.+?\\\]", keep, s)
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    if underscores:
        s = re.sub(r"__(.+?)__", r"\1", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", s)
    if underscores:
        s = re.sub(r"(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w_])", r"\1", s)
    s = s.replace("\\_", "_")
    return re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m.group(1))], s)


def delatex(s):
    """A LaTeX sheet's text: a % comment dropped with its line's end and the next line's leading
    blanks, \\textbf{x}, {\\bf x}, \\textcolor{c}{x}, {\\color{c} x} and their kin unwrapped, \\-, \\allowbreak and {} dropped, ~,
    \\\\, \\, and the other spacing commands read as spaces, and \\_, \\&, \\%, \\#, \\$, \\{ and
    \\} as the characters they escape."""
    s = re.sub(r"(?<!\\)((?:\\\\)*)%[^\n]*\n?[ \t]*", r"\1", s)
    unwrap = re.compile(r"\\(?:textbf|textit|textsl|textsf|textrm|texttt|textsc|textup|textmd|textnormal|emph"
                        r"|underline|uline|hl|mbox|text)\{([^{}]*)\}"
                        r"|\\(?:textcolor|colorbox)\{[^{}]*\}\{([^{}]*)\}|\\fcolorbox\{[^{}]*\}\{[^{}]*\}\{([^{}]*)\}"
                        r"|\{\\(?:(?:bf|it|em|sl|sf|rm|tt|sc)\s+|color\{[^{}]*\}\s*)([^{}]*)\}")
    while unwrap.search(s):
        s = unwrap.sub(lambda m: next(g for g in m.groups() if g is not None), s)
    s = re.sub(r"\\\\|\\[,;: ]|\\q?quad\b|\\enspace\b|\\thinspace\b", " ", s)
    s = re.sub(r"\\-|\\allowbreak\b|\{\}", "", s)
    s = re.sub(r"\\([_&%#$}{])", r"\1", s)
    return s.replace("~", " ")


def bare_tex(s):
    """delatex's text with every command it doesn't know dropped, and the braces: a wrapper it
    doesn't name (\\foo{x}) leaves its argument."""
    return re.sub(r"[{}]", "", re.sub(r"\\[A-Za-z]+\*?(?:\[[^\]]*\])?", "", s))


def unquote(s):
    """A Markdown page as rendered: blockquote marks dropped from each line, and a link or image,
    [text](url) or [text][ref], read as its text."""
    s = re.sub(r"(?m)^[ \t]*(?:>[ \t]?)+", "", s)
    return re.sub(r"!?\[([^\]]*)\](?:\([^)]*\)|\[[^\]]*\])", r"\1", s)


def plain(s, underscores=True):
    return demark(s, underscores).rstrip(".").strip()


def answers(path):
    """[(key name, part, value)] from a key's `**(x)** Answer:` lines, each under a `## Question N` heading
    (one outside is refused: it would go unchecked), and from the values file's `- Q2(a): <value>`
    lines under their mock's `## <slug>` heading, each as written (main reads it as demark() does). A key with none is
    refused; the values file (titled `# KEY VALUES:`) may hold none, for mocks of proofs alone."""
    out, q, heading, name, values_file = [], None, "", os.path.basename(path), False
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            t = line.strip()
            if n == 1 and t.startswith("# KEY VALUES:"):
                values_file = True
            if t.startswith("## "):
                m = QUESTION.match(t)
                q, heading = (m.group(1) if m else None), t[3:].strip()
                continue
            m = ANSWER.match(t)
            if m:
                if not q:
                    raise KeyFormat(f"{path}:{n}: an Answer: line outside a bare ## Question N block "
                                    f"(MOCK.md: a key's question headings have no title)")
                out.append((name, f"Q{q}({m.group(1)})", m.group(2)))
                continue
            m = VALUE.match(t)
            if m:
                out.append((name, f"{heading} {m.group(1)}", m.group(2)))
    if not out and not values_file:
        raise KeyFormat(f"{path} has no **(x)** Answer: lines under ## Question N headings")
    return out


def find(page, phrase):
    """The offsets in the page text where the phrase sits as a whole phrase, in any case."""
    phrase = normalize(phrase)
    words = [re.escape(w) for w in phrase.split(" ")]
    pattern = (r"(?<!\w)" if re.match(r"\w", phrase) else "") + r"\s+".join(words) + \
              (r"(?!\w)" if re.search(r"\w$", phrase) else "")
    return [m.start() for m in re.finditer(pattern, page.joined, re.I)]


def search(readings, phrases):
    """Where the phrases sit in the reading of the page that holds them most often: a Markdown
    page is read four ways, and each copy on it counts once."""
    best, page = [], readings[0]
    for reading in readings:
        found = sorted({o for v in phrases for o in find(reading, v)})
        if len(found) > len(best):
            best, page = found, reading
    return [page.where(o) for o in best]


def text_page(s):
    page = PageText()
    page.add(s)
    return page.finish()


def html_page(s):
    """The text read as HTML, or None where html.parser can't read it."""
    page = PageText()
    try:
        page.feed(s)
        page.close()
    except (AssertionError, NotImplementedError):  # html.parser's on a malformed <![ (before 3.10: the latter)
        return None
    return page.finish()


SHINGLE = 8
TUPLE = 3
WORD = re.compile(r"[^\W_]+")
NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?!\w)")
# A citation bracket, its inside in group 1: any code with a digit, and, on a hub, each of
# MANIFEST.md's doc ids in any case (a course's codes may hold no digit: ALPHA).
def cite_pattern(ids=()):
    alts = "|".join([r"[A-Z][A-Za-z]*\d+[A-Za-z]*"]
                    + [f"(?i:{re.escape(i)})" for i in sorted(ids, key=len, reverse=True)])
    return re.compile(r"\[((?:" + alts + r") [^\]\n]{1,40})\]")


# A sentence's end: ., ! or ? before a space, a blank line, the line before a heading, a block tag.
SENTENCE_END = re.compile(r"[.!?](?=\s)|\n[ \t]*\n|\n(?=[ \t]*#)|\x1e")
# A question file's own note lines (the extract brief's forms), dropped whole, as a list item or
# bare: `Pages:` with nothing after it but cites (cite_pattern() has blanked most) and separators;
# a `**Shape:**` or `**Conventions:**` note; the closing `Coverage: <range>; N blocks; K image only
# (...); U flagged unreadable.` (or an older `0 UNREADABLE.` / `UNREADABLE: none.` tail), read as
# extract_check.py's COVERAGE reads it (mirrored here, blanks only within the line, so this file needs
# nothing beside it): any case, any range, the flagged count's detail after it. Any other line
# starting `Pages:` or `Coverage:` is read, so question text can't hide after one.
NOTE_LINE = re.compile(
    r"^[ \t]*(?:[-*][ \t]+)?(?:"
    r"Pages:(?:[ \t,;&]|and\b|\[[A-Za-z][\w.-]*[ \t][^\]\n]{1,40}\])*"
    r"|\*\*(?:Shape|Conventions):\*\*.*"
    r"|(?i:Coverage:[ \t].*;[ \t]*\d+[ \t]+blocks?[ \t]*;[ \t]*\d+[ \t]*\(?image[ \t]+only\b"
    r".*;[ \t]*"
    r"(?:\d+[ \t]+(?:flagged[ \t]+)?unreadable(?:[ \t]*\(.*\)|[ \t]*:.*)?|unreadable:[ \t]*none)"
    r"\.?[ \t]*)"
    r")$", re.M)
HEADING = re.compile(r"^[ \t]*(?:#{1,6}[ \t]|(?:Question|Problem)[ \t]+\d)")
QLABEL = re.compile(r"\bQ\d+[a-z0-9.]*\b")
SUFFIXES = (".md", ".txt", ".tex", ".html", ".htm")


class Usage(Exception):
    pass


def lines_kept(m):
    return "\n" * m.group(0).count("\n")


def reading(path, raw, cite):
    """The file's text as its reader sees it, with the same line breaks: tags, scripts, styles
    and comments dropped from HTML (a block tag ends a sentence, a phrasing tag joins its
    neighbours), % comments and command names from LaTeX, and citation brackets from both."""
    name = path.lower()
    if name.endswith((".html", ".htm")):
        s = re.sub(r"(?is)<(script|style)\b.*?</\1\s*>|<!--.*?-->", lambda m: " \x1e" + lines_kept(m), raw)
        s = re.sub(r"<\s*/?\s*([A-Za-z][\w-]*)?[^>]*>",
                   lambda m: ("" if (m.group(1) or "").lower() in INLINE else " \x1e ") + lines_kept(m), s)
        s = html.unescape(s)
    elif name.endswith(".tex"):
        s = re.sub(r"(?<!\\)%[^\n]*", "", raw)
        s = re.sub(r"\\[A-Za-z]+\*?|[{}]", " ", s)
    else:
        s = raw
    return cite.sub(" ", INVISIBLE.sub("", s))


class Text:
    """A file's words and its numbers by sentence, each with its line."""

    def __init__(self, path, raw, question=False, cite=cite_pattern()):
        self.path, self.lines, self.cite = path, raw.split("\n"), cite
        s = reading(path, raw, cite)
        if question:
            s = NOTE_LINE.sub("", s)
        breaks = [m.start() for m in re.finditer("\n", s)]
        ends = [m.start() for m in SENTENCE_END.finditer(s)]

        def line(offset):
            return bisect.bisect_left(breaks, offset) + 1

        self.words = [(m.group(0).lower(), line(m.start())) for m in WORD.finditer(s)]
        self.sentences = {}
        for m in NUMBER.finditer(s):
            self.sentences.setdefault(bisect.bisect_left(ends, m.start()), []).append(
                (float(m.group(0)), line(m.start())))

    def shingles(self):
        """(shingle, index, line) for every run of SHINGLE words."""
        for i in range(len(self.words) - SHINGLE + 1):
            yield tuple(w for w, _ in self.words[i:i + SHINGLE]), i, self.words[i][1]

    def triples(self):
        """(triple, sentence, index, line) for every TUPLE numbers in a row within a sentence."""
        for k, nums in sorted(self.sentences.items()):
            for i in range(len(nums) - TUPLE + 1):
                yield tuple(n for n, _ in nums[i:i + TUPLE]), k, i, nums[i][1]

    def label(self, n):
        """The part that line n sits in: its heading's [DOC Q2c] bracket or Q2c-style label, else
        the heading's line; never the heading's words."""
        for k in range(n - 1, -1, -1):
            if HEADING.match(self.lines[k]):
                m = self.cite.search(self.lines[k]) or QLABEL.search(self.lines[k])
                return f" ({m.group(1) if m.re is self.cite else m.group(0)})" if m else f" (under the heading at line {k + 1})"
        return ""


def top_files(d):
    """The page and question files directly in the folder d, never a subfolder's: this
    check reads a named folder's top level alone, so a finished exam's files, which 11-next-exam
    archives a level down in `<old-slug>/`, are read only when that folder is named."""
    return sorted(os.path.join(d, f) for f in os.listdir(d)
                  if f.lower().endswith(SUFFIXES) and os.path.isfile(os.path.join(d, f)))


def expand(paths):
    out = []
    for p in paths:
        if os.path.isdir(p):
            out += top_files(p)
        elif os.path.isfile(p):
            out.append(p)
        else:
            raise Usage(f"{p}: no such file or directory")
    return out


def load(paths, question=False, cite=cite_pattern()):
    texts = []
    for p in expand(paths):
        try:
            with open(p, encoding="utf-8") as f:
                texts.append(Text(p, f.read(), question, cite))
        except UnicodeDecodeError:
            raise Usage(f"{p} isn't UTF-8 text")
        except OSError as e:
            raise Usage(str(e))
    return texts


def runs(marks):
    """Marked indexes grouped into runs: a mark within reach of the last joins its run."""
    out = []
    for i, reach, hit in marks:
        if out and i <= out[-1][1]:
            out[-1][1] = i + reach
        else:
            out.append([i, i + reach, hit])
    return out


QUESTIONS_USAGE = ("usage: mock_leak.py --questions <file or dir>... [--allow <file or dir>...] --pages <page>...\n"
                   "       mock_leak.py --hub <root> [--pages <page>...]")
# Every form, for a bare run and --help: the key check first, then the questions mode's two.
USAGE = ("usage: mock_leak.py [--no-markers] <page> <key.md>...\n"
         "       " + QUESTIONS_USAGE.split("usage: ", 1)[1])
# The hub's pages when --hub has no --pages: the notes and the cheat sheets.
HUB_PAGES = ("notes", "cheatsheet")


def hub_pages(root):
    """--hub's default pages: the files directly in notes/ and in cheatsheet/, since their
    subfolders (notes/<old-slug>/, cheatsheet/<exam-slug>/) are finished exams' archives, frozen,
    which no fix may edit and the new exam's unattempted sets never meet."""
    return [f for d in HUB_PAGES if os.path.isdir(os.path.join(root, d))
            for f in top_files(os.path.join(root, d))]


def extract_check():
    """extract_check.py from this script's own directory, loaded by its path: under `python3 -I`
    that directory isn't on sys.path."""
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location("extract_check", os.path.join(here, "extract_check.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def questions_main(argv):
    lists, flag = {"--questions": [], "--allow": [], "--pages": [], "--hub": []}, None
    for a in argv:
        if a in lists:
            flag = a
        elif flag is None or a.startswith("--"):
            raise Usage(f"unexpected argument {a}")
        else:
            lists[flag].append(a)
    if "--hub" in argv:
        # --pages is optional here, but a --pages naming nothing (a glob that matched no file) is refused.
        if (len(lists["--hub"]) != 1 or lists["--questions"] or lists["--allow"]
                or ("--pages" in argv and not lists["--pages"])):
            raise Usage(QUESTIONS_USAGE)
        return hub_main(lists["--hub"][0], lists["--pages"])
    if not lists["--questions"] or not lists["--pages"]:
        raise Usage(QUESTIONS_USAGE)
    questions, allowed, pages = (load(lists["--questions"], True), load(lists["--allow"]), load(lists["--pages"]))
    if not questions or not pages:
        raise Usage("no question file or no page found")
    return compare(questions, allowed, pages)


def hub_main(root, page_paths):
    """The questions check on the files extract_check.leak_files() lists for the hub at root, for
    the pages given, or with none every page under the hub's notes/ and cheatsheet/ (HUB_PAGES)."""
    if not os.path.isfile(os.path.join(root, "MANIFEST.md")):
        raise Usage(f"no MANIFEST.md in {os.path.abspath(root)}")
    if not page_paths:
        page_paths = hub_pages(root)
    checker = extract_check()
    try:
        cite = cite_pattern(checker.manifest_rows(os.path.join(root, "MANIFEST.md")))
        sets, listed, missing = checker.leak_files(root)
    except (OSError, ValueError) as e:
        raise Usage(f"can't read the hub {os.path.abspath(root)}: {e}")
    pages = load(page_paths, cite=cite)
    if not pages:
        raise Usage("no page found")
    if not sets:
        print("QUESTIONS OK: no unattempted set")
        return 0
    if missing:
        raise Usage(checker.no_text(missing))
    paths = {kind: [os.path.normpath(os.path.join(root, p)) for k, p in listed if k == kind]
             for kind in ("questions", "allow")}
    return compare(load(paths["questions"], True, cite), load(paths["allow"], cite=cite), pages)


def compare(questions, allowed, pages):
    """Each page against the question files, less what the allowed files share: the hits and
    the QUESTIONS line on stdout, 1 on a hit, else 0."""
    allow_sh = {sh for t in allowed for sh, _, _ in t.shingles()}
    allow_tr = {tr for t in allowed for tr, _, _, _ in t.triples()}
    q_sh, q_tr = {}, {}
    for q in questions:
        for sh, _, n in q.shingles():
            q_sh.setdefault(sh, (q, n))
        for tr, _, _, n in q.triples():
            q_tr.setdefault(tr, (q, n))
    hits = []
    for page in pages:
        marks = [(i, SHINGLE, (n, q_sh[sh])) for sh, i, n in page.shingles() if sh in q_sh and sh not in allow_sh]
        for start, end, (n, (q, qn)) in runs(marks):
            hits.append(f"{page.path}:{n}: {end - start} words in a row match {q.path}:{qn}{q.label(qn)}")
        marks = [(k * 10**6 + i, TUPLE - 1, (n, q_tr[tr])) for tr, k, i, n in page.triples()
                 if tr in q_tr and tr not in allow_tr]
        for start, end, (n, (q, qn)) in runs(marks):
            hits.append(f"{page.path}:{n}: {end - start + 1} numbers in the same order match {q.path}:{qn}{q.label(qn)}")
    for h in hits:
        print(f"mock_leak: {h}")
    tail = f"{len(pages)} pages checked against {len(questions)} question files"
    if hits:
        print(f"QUESTIONS: {len(hits)} found; {tail}")
        return 1
    print(f"QUESTIONS OK: {tail}")
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv in (["--help"], ["-h"]):
        print(USAGE)
        return 0
    if "--questions" in argv or "--hub" in argv:
        try:
            return questions_main(argv)
        except Usage as e:
            print(f"mock_leak: {e}", file=sys.stderr)
            return 2
    markers = not (argv and argv[0] == "--no-markers")
    argv = argv if markers else argv[1:]
    if len(argv) < 2:
        print(USAGE, file=sys.stderr)
        return 2
    page_path, key_paths = argv[0], argv[1:]
    reading = page_path
    try:
        with open(page_path, encoding="utf-8") as f:
            raw = f.read()
        keyed = []
        for reading in key_paths:
            keyed += answers(reading)
    except UnicodeDecodeError:
        print(f"mock_leak: {reading} isn't UTF-8 text", file=sys.stderr)
        return 2
    except (OSError, KeyFormat) as e:
        print(f"mock_leak: {e}", file=sys.stderr)
        return 2
    # Text, not HTML: a < in math would open a "tag". Markdown is read both ways and as written.
    if page_path.lower().endswith(".tex"):
        readings = [text_page(delatex(raw)), text_page(bare_tex(delatex(raw)))]
    elif page_path.lower().endswith(".md"):
        md = unquote(raw)
        readings = [text_page(demark(md)), text_page(demark(md, underscores=False)), text_page(raw)]
        # Inline HTML a renderer passes through (a <br> in a table cell, &shy;) as a browser shows it.
        readings += [r for r in [html_page(demark(md))] if r]
    else:
        page = html_page(raw)
        if not page:
            print(f"mock_leak: {page_path}: a <![ section html.parser can't read", file=sys.stderr)
            return 2
        readings = [page]

    hits = []
    for marker in MARKERS if markers else ():
        hits += [f'the key\'s phrase "{marker}" is in the page ({w})' for w in search(readings, [marker])]
    short = {}
    for name, part, raw_value in keyed:
        # Its Markdown read both ways, and as written (a page may show the marks themselves).
        forms = {plain(raw_value), plain(raw_value, underscores=False), raw_value.strip().rstrip(".").strip()}
        long = [v for v in forms if len(normalize(v)) >= MIN_LEN]
        if not long:
            short.setdefault(name, []).append(part)
            continue
        found = search(readings, long)
        hits += [f"{name} {part}: its answer is in the page ({w})" for w in found]
        witnesses = [w.group(1) for w in map(VERDICT.match, forms) if w and len(normalize(w.group(1))) >= MIN_LEN]
        if not found and witnesses:
            hits += [f"{name} {part}: its answer's witness is in the page ({w})" for w in search(readings, witnesses)]
    for h in hits:
        print(f"mock_leak: {h}")
    checked = len(keyed) - sum(len(v) for v in short.values())
    tail = (f"; under {MIN_LEN} characters, not checked: " + "; ".join(f"{k} {', '.join(v)}" for k, v in short.items())
            if short else "")
    if hits:
        print(f"LEAK: {len(hits)} found; {checked} answers checked{tail}")
        return 1
    print(f"LEAK OK: {checked} answers checked{tail}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
